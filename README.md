# SD Hexpansion

![A hexagonal PCB with MicroSD card socket](./sdhexpansion.png)

A Hexpansion for the [EMFCamp Tildagon badge](https://tildagon.badge.emfcamp.org/) which adds a MicroSD card socket in SPI mode.  The Hexpansion has an 8kB EEPROM and has a load switch for the SD card (there are a bunch of reasons SD cards can get "stuck" and are only recoverable by power cycling).  Details of the hardware design can be found in [the hardware docs](HARDWARE.md).

## Using your SD Hexpansion

To make use of the hexpansion right away without writing any of your own code, get an micro SD card
and plug it into a computer.  The card needs to be formatted as a FAT filesystem, that's what most
cards will be.

1. Make a folder on the SD card called `sdcard_apps`
2. Inside this folder you can place standard [Tildagon apps](https://tildagon.badge.emfcamp.org/tildagon-apps/)
3. Safely remove the SD card from your computer
4. Plug it into your hexpansion
5. Power up the badge
6. The hexpansion app for your SD card reader should pop up with menu items "Card: Mount" and "Format card" (plus the options described below).  Select "Card: Mount" then exit the app (button F on the badge front-panel).
7. Now look at the bottom of the list of apps on the launcher, the apps on your SD card should be there and ready to go!

Once the card is mounted, the first menu item becomes "Card: Remove". Select it before you take the card out.

### Auto mount and quiet start

"Format card" erases the card, so it asks you to select it a second time. It unmounts the card first, and mounts it again afterwards if it was mounted.

Below those two items the menu has two toggles. Select one to switch it between On and Off. The choices are saved in the badge settings (`sdhexp_automount` and `sdhexp_quiet`), so they survive a reboot.

- **Auto mount**: when On, the card is mounted as soon as the hexpansion app starts, so the apps on it show up in the launcher without you having to select "Card: Mount". If the mount fails, the app comes to the foreground and shows the error.
- **Quiet start**: when On, the app no longer pops up when the hexpansion is detected. It runs in the background and is listed in the launcher as "SD Card" (with the hexpansion symbol and slot number in front), so you can still open it to change settings, remove or format the card.

Turning on both gives a hands-off setup: plug in the hexpansion and the card's apps appear in the launcher without any menus.

### Mode: SPI or SD 1-bit

The last menu item switches how the badge talks to the card, saved as `sdhexp_sdmode`:

- **SPI** (the default, as before): SPI mode at 20 MHz on the ESP32-S3's SPI2 bus.
- **SD 1-bit**: the card's own SD protocol on the same wires (CMD = MOSI, CLK = SCK, DAT0 = MISO),
  at 40 MHz, on the chip's SD/MMC host. Measured on a badge (Corteil/tildagon-sd-max, 2026-12-21):
  reads about 1.5 MB/s against 0.8 MB/s in SPI mode on a SanDisk Ultra, writes about 30% faster,
  no data errors. It also leaves SPI2 free, so the HDMI mirror (which needs SPI2) works with the
  card mounted.

Switching mode unmounts the card, turns its power off and on (a card that has been in SPI mode
stays in it until its power goes), and mounts it again if it was mounted.

If a card doesn't answer in SD 1-bit mode, the driver uses SPI for it, whatever the menu says: the message after mounting shows the mode in use, with the card's size and free space. Those two are also shown at the top of the screen. SPI mode needs SPI2, so it can't start
while the HDMI mirror or another SD board in SPI mode is using it. The bus is only taken while the
card is mounted.

### Two SD hexpansions

The SD/MMC host has two slots, so two of these hexpansions can work at once when both are in
**SD 1-bit** mode (or one SD 1-bit and one SPI). Two in SPI mode can't: the screen has the
ESP32-S3's other SPI bus. The first card mounted gets `/sdcard`; another mounts at
`/sdcard_<port>` (e.g. `/sdcard_3`). Known limit: apps on the second card are in a folder also
called `sdcard_apps`, and the first card's `sdcard_apps` comes first on the import path, so
apps on the second card may not start from the launcher. Files on it work normally.

### Why "sdcard_apps"?
There's a [bug in micropython](https://github.com/emfcamp/badge-2024-software/issues/334) which means that `import` doesn't work properly if it includes the mount point of a FAT filesystem.  To work around this the driver EEPROM adds the mount-point (`sdcard` which is the name of the folder on the badge where all the files on your card will appear) to the system path.  That means that when `import` is run it searches in the SD card for micropython code.  If the folder where all the apps were installed on the SD card was just called `apps` it would have the same name as the default location on the badge itself and the software wouldn't know which of the two `apps` folders to look in.  The paths discussed here aren't magic, they are all defined in the EEPROM app which is run when the hexpansion is plugged in.

## Driver EEPROM

### Driver Hacking

If you want to modify the code that is in the driver app, you will need to follow the steps
here to get the modified code onto the hexpansion.

To squeeze the most out of the 8kB EEPROM on the hexpansion I've been compiling to
a `*.mpy` file, I've done this already but if you want to modify it you'll need to
do this step.  You need the [mpy-cross](https://pypi.org/project/mpy-cross/) tool
then you can simply run

    mpy-cross app.py

To setup a blank SD Hexpansion you need to plug it in to your badge and connect to the badge using [mpremote](https://docs.micropython.org/en/latest/reference/mpremote.html).

On the host change into the `app` directory of a checkout of this repository and run:

    mpremote mount .

This will connect to the running micropython system on your badge, hit `Ctrl-C` to
interrupt the normal OS and get a Python prompt.  Make sure the SDHexpansion is in port 2 (the right hand side) and short out the write-protect pins to allow the EEPROM to be overwritten (I normally use a pair of tweezers, but a jumper wire or even a bent paperclip will probably do).  Then on the mpremote terminal type:

    import prepare_eeprom

And that's it, the code runs on import and should have set up the EEPROM and copied the app.  Reboop the badge and you should get a new app offering to let you mount or format the SD card.

## Licence and changes

This app/driver is an alternative to, and based on, the original firmware in [Nathan Dumont's SD Hexpansion](https://github.com/hairymnstr/sdhexpansion). It is licensed under the CERN Open Hardware Licence Version 2 - Permissive (see [LICENSE.txt](LICENSE.txt)).

Modified by Brian Corteil, October to December 2026: added auto mount, quiet start, SD 1-bit mode and support for two SD hexpansions, among other menu and mounting changes.
