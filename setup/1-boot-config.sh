#!/bin/bash
# Turns on both SPI buses. Run once, then reboot.
set -euo pipefail
cd "$(dirname "$0")/.."
[ "$(id -u)" = 0 ] || { echo "Run it with sudo"; exit 1; }
F=/boot/firmware/config.txt
if grep -q "dual-boot-lora-meshcore-meshtastic-raspi-zero-2w" $F; then echo "Already set up"; exit 0; fi
if grep -qE '^dtoverlay=(tft35a|ads7846|fbtft|piscreen)' $F; then
  echo "An LCD overlay is active in $F. Remove it first: Meshtastic drives the LCD itself."; exit 1
fi
cp -n $F $F.before-handheld
sed -i -E 's/^(dtoverlay=spi[01]-[123]cs.*)/#\1/' $F
cat config/boot-config.txt >> $F
echo "Done. Now run: sudo reboot"
