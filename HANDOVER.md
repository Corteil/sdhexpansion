# Handover: SD Hexpansion fork (23 December 2026)

Brian's fork of [hairymnstr/sdhexpansion](https://github.com/hairymnstr/sdhexpansion) by
Nathan Dumont, with an alternative app/driver: auto mount, quiet start, SD 1-bit mode, two
hexpansions at once, card size and free space.

## State

- SD 1-bit mode and mode switching passed on a badge on 2026-12-21
  ([sd-max `PLAN.md`](https://github.com/Corteil/tildagon-sd-max/blob/main/PLAN.md)).
- Later changes (the card details display) have no badge result recorded here.
- [tildagon-sd-driver](https://github.com/Corteil/tildagon-sd-driver) is meant to replace
  this app, but is untested on a badge. Put new features there.

## Take care

- `app/app.mpy` is what goes on the EEPROM: rebuild it after changing `app/app.py`.
- The hardware design and original firmware are Nathan's. Don't open anything on his repo
  without Brian.
- Two hexpansions at once with two of this board has not been tested.
- Licence: CERN-OHL-P v2.
