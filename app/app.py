# Modified version of Nathan Dumont's SD Hexpansion app (https://github.com/hairymnstr/sdhexpansion),
# licensed under CERN-OHL-P v2 (see LICENSE.txt).
# Modified by Brian Corteil, October to December 2026: added auto mount, quiet start, SD 1-bit mode and support for two SD hexpansions, among other menu and mounting changes.
#
import vfs
import app
import os
import settings
import sys
import time
from machine import SDCard
from system.hexpansion.config import HexpansionConfig
from system.eventbus import eventbus
from system.hexpansion.events import HexpansionAppLauncherAddEvent
from system.launcher.app import InstallNotificationEvent
from system.launcher.app import AppDirAddedNotificationEvent, AppDirRemovedNotificationEvent
from app_components import Menu, Notification, clear_background
from system.scheduler.events import RequestForegroundPushEvent

# default location to mount the main flash device; a second SD hexpansion mounts at
# MOUNTPATH + "_" + its port (e.g. /sdcard_3)
MOUNTPATH = "/sdcard"
APPDIR = "/sdcard_apps"

# menu item text: the first item mounts or removes the card, whichever applies, and the
# options are toggles whose labels show their state
MOUNT = "Card: Mount"
REMOVE = "Card: Remove"
FORMAT = "Format card"
AUTOMOUNT_LABEL = "Auto mount: "
QUIET_LABEL = "Quiet start: "
MODE_LABEL = "Mode: "
# keys for the persistent badge settings
AUTOMOUNT_KEY = "sdhexp_automount"
QUIET_KEY = "sdhexp_quiet"
MODE_KEY = "sdhexp_sdmode"
# SD 1-bit mode clock: 40 MHz uses the card's High Speed mode (nearly every card has it)
SD_FREQ = 40_000_000

def sdmmc():
    # Shared with other SD drivers (e.g. the dual micro SD hexpansion): SD/MMC slots in
    # use, and card objects kept open. Closing (or garbage-collecting) any SD/MMC SDCard
    # stops the whole host, cutting off the other slot, so the host is only closed when
    # the last user goes.
    r = sys.modules.get("_sdmmc")
    if r is None:
        r = sys.modules["_sdmmc"] = {"used": {}, "keep": []}
    return r

class SDHexpApp(app.App):
    def __init__(self, config=None):
        # if this is run from the EEPROM then config will be a HexpansionConfig for whatever slot it's plugged into
        # if not then we assume it's plugged into slot 2 (right hand side) for testing the app
        if config == None:
            config = HexpansionConfig(2)
        self.config = config

        # user preferences, kept in the badge settings so they survive a reboot
        self.automount = bool(settings.get(AUTOMOUNT_KEY, False))
        self.quiet = bool(settings.get(QUIET_KEY, False))
        self.sdmode = bool(settings.get(MODE_KEY, False))

        # Make a menu GUI widget with the mount, unmount, format and preference options
        items = [MOUNT, FORMAT, self.toggle_label(AUTOMOUNT_LABEL, self.automount), self.toggle_label(QUIET_LABEL, self.quiet), self.mode_label()]
        self.menu = Menu(self, items, select_handler=self.select_handler, back_handler=self.back_handler)

        # create a handle for the notification
        self.notification = None

        # create a flag to request foreground exactly once
        self.foregrounded = False

        # set up the power control pin, setting this to low (off) disables the card
        # this can be used to reset the card if it got into a bad state
        self.config.ls_pin[0].init(self.config.ls_pin[0].OUT)
        self.config.ls_pin[0].on()

        # Format was selected once: selecting it again right after erases the card
        self.armed = False

        self.mounted = False
        self.mountpath = MOUNTPATH
        self.sd = None
        self.sd_slot = None

        # the automount is done from update() once the app is running
        self.automount_pending = self.automount

        # list the app in the launcher so it can still be opened when it starts quietly
        eventbus.emit(HexpansionAppLauncherAddEvent(self.config.port, "SD Card"))

        # run the app class init
        super().__init__()

    def start_card(self):
        # Start the card afresh (it may have been swapped) and check that it answers. If
        # it doesn't in SD 1-bit mode, it is used in SPI mode instead.
        for sdmode in (True, False) if self.sdmode else (False,):
            if self.sd:
                self.drop_sd()
            try:
                self.make_sd(sdmode)
                self.sd.info()
                return
            except Exception as e:
                err = e
        if self.sd:
            self.drop_sd()
        if err.args and err.args[0] == -259:  # ESP_ERR_INVALID_STATE
            raise OSError("needs SPI, in use by HDMI or another SD board" if self.sdmode
                          else "SPI in use by HDMI or another SD board")
        raise OSError("no answer, is a card in?")

    def make_sd(self, sdmode=None):
        # Power-cycle the card first: a card that has been in SPI mode stays in it
        # until its power goes, so it couldn't start in SD mode otherwise.
        c = self.config
        for p in c.pin:
            p.init(p.IN)
        c.ls_pin[0].off()
        time.sleep_ms(100)
        c.ls_pin[0].on()
        time.sleep_ms(100)
        if self.sdmode if sdmode is None else sdmode:
            # SD 1-bit mode on the same wires (CMD = MOSI, CLK = SCK, DAT0 = MISO), on
            # the ESP32-S3's SD/MMC host, which can use any pins. CS (DAT3) stays an
            # input: the board's pull-up holds it high. It leaves SPI2 free (for the
            # HDMI mirror or another hexpansion). The host has two slots, so two SD
            # hexpansions can both run in this mode: take one that is free.
            used = sdmmc()["used"]
            slot = 0 if 1 in used else 1
            if slot in used:
                raise OSError("both SD/MMC slots in use")
            self.sd = SDCard(slot=slot, width=1, sck=c.pin[2], cmd=c.pin[1],
                             data=(c.pin[3],), freq=SD_FREQ)
            used[slot] = self
            self.sd_slot = slot
        else:
            # SPI mode: slot 3 is SPI2 (the screen has SPI3), so only one card at a
            # time can use this mode, and not while the HDMI mirror is attached
            self.sd_slot = None
            self.sd = SDCard(slot=3, sck=c.pin[2], cs=c.pin[0], mosi=c.pin[1], miso=c.pin[3])

    def drop_sd(self):
        sd, slot, self.sd, self.sd_slot = self.sd, self.sd_slot, None, None
        if slot is None:
            sd.deinit()  # SPI mode: closes only this card's SPI bus
            return
        r = sdmmc()
        r["used"].pop(slot, None)
        r["keep"].append(sd)  # closing it now would stop the other slot too
        if not r["used"]:
            for k in r["keep"]:
                k.deinit()
            del r["keep"][:]

    def deinit(self):
        if self.mounted:
            vfs.umount(self.mountpath)
            if self.mountpath in sys.path:
                del sys.path[sys.path.index(self.mountpath)]
            eventbus.emit(AppDirRemovedNotificationEvent(self.mountpath+APPDIR))
            self.mounted = False
            self.menu.menu_items[0] = MOUNT
        if self.sd:
            self.drop_sd()

    def toggle_label(self, label, value):
        return label + ("On" if value else "Off")

    def details(self):
        # the mounted card's size and free space
        try:
            s = os.statvfs(self.mountpath)
        except OSError:
            return ""  # e.g. pulled out while mounted
        return "%.1f GB, %.1f free" % (s[1] * s[2] / 1e9, s[1] * s[3] / 1e9)

    def mode_label(self):
        return MODE_LABEL + ("SD 1-bit" if self.sdmode else "SPI")

    def mount(self):
        if self.mounted:
            # a second mount of the same card would be left behind by Remove, and the
            # launcher reading it then restarts the badge
            return
        self.start_card()
        # mounts the device at the default location, or at /sdcard_<port> when another
        # SD hexpansion already has it
        self.mountpath = MOUNTPATH
        if MOUNTPATH[1:] in os.listdir("/"):
            self.mountpath = MOUNTPATH + "_" + str(self.config.port)
        vfs.mount(self.sd, self.mountpath)
        sys.path.append(self.mountpath)
        eventbus.emit(AppDirAddedNotificationEvent(self.mountpath+APPDIR))
        self.mounted = True
        self.menu.menu_items[0] = REMOVE

    def switch_mode(self, item_idx):
        # flip SPI / SD 1-bit, store it, and restart the card in the new mode
        was_mounted = self.mounted
        self.deinit()
        self.sdmode = not self.sdmode
        settings.set(MODE_KEY, self.sdmode)
        settings.save()
        self.menu.menu_items[item_idx] = self.mode_label()
        if was_mounted:
            self.mount()

    def toggle(self, key, label, value, item_idx):
        # flip a preference, store it and update the menu text
        value = not value
        settings.set(key, value)
        settings.save()
        self.menu.menu_items[item_idx] = self.toggle_label(label, value)
        return value

    def select_handler(self, item, item_idx):
        # menu handler we try catch this whole thing to keep the code small for embedding in the EEPROM
        armed, self.armed = self.armed, False
        try:
            if item == MOUNT:
                self.mount()
                item = "%s mounted (%s) %s" % (self.mountpath, "SPI" if self.sd_slot is None else "SD 1-bit",
                                                self.details())
            elif item == REMOVE:
                # unmounts (safely removes) the storage
                self.deinit()
                item = "Card removed: safe to take out"
            elif item == FORMAT and not armed:
                self.armed = True
                item = "Select again to ERASE the card"
            elif item == FORMAT:
                # Format the drive as FAT: unmounted first, so nothing uses the old filesystem
                was_mounted = self.mounted
                self.deinit()
                self.start_card()
                vfs.VfsFat.mkfs(self.sd)
                if was_mounted:
                    self.mount()
                else:
                    self.deinit()  # leaves the bus free
                item = "Card formatted"
            elif item.startswith(AUTOMOUNT_LABEL):
                self.automount = self.toggle(AUTOMOUNT_KEY, AUTOMOUNT_LABEL, self.automount, item_idx)
                item = self.menu.menu_items[item_idx]
            elif item.startswith(QUIET_LABEL):
                self.quiet = self.toggle(QUIET_KEY, QUIET_LABEL, self.quiet, item_idx)
                item = self.menu.menu_items[item_idx]
            elif item.startswith(MODE_LABEL):
                self.switch_mode(item_idx)
                item = self.mode_label()
            # if the try-catch hasn't jumped out yet then what we tried to do must have succeeded
            self.notification = Notification(item)
        except Exception as err:
            # let the user know something went wrong
            if not self.mounted:
                self.deinit()  # leaves the bus free
            self.notification = Notification(f"{item} failed: {err}")

    def back_handler(self):
        # no state is saved in the app just minimise when the user is done with their choices
        self.armed = False
        self.minimise()

    # ctx GUI stuff just taken from the examples
    def draw(self, ctx):
        clear_background(ctx)
        self.menu.draw(ctx)
        if self.mounted:
            # the card's details in a strip at the top, over the menu lines that scroll up
            # there; the badge keeps the free space count in memory, so this doesn't read
            # the card each time
            ctx.save()
            ctx.rectangle(-120, -120, 240, 40).clip()
            clear_background(ctx)
            ctx.font_size = 14
            ctx.rgb(1, 1, 1).move_to(0, -92).text(self.details())
            ctx.restore()
        if self.notification:
            self.notification.draw(ctx)

    def update(self, delta):
        failed = False
        if self.automount_pending:
            self.automount_pending = False
            try:
                self.mount()
            except Exception as err:
                # a failed automount is worth interrupting for, even in quiet mode
                failed = True
                self.deinit()  # leaves the bus free
                self.notification = Notification(f"Mount failed: {err}")
        if not self.foregrounded: # Bring the app to the foreground on first run unless quiet
            if failed or not self.quiet:
                eventbus.emit(RequestForegroundPushEvent(self))
            self.foregrounded = True

        self.menu.update(delta)
        if self.notification:
            self.notification.update(delta)

__app_export__ = SDHexpApp
