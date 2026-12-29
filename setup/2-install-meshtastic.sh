#!/bin/bash
# Installs Meshtastic on 32-bit Raspberry Pi OS (Trixie) and applies the LCD + Ra-02 settings.
set -euo pipefail
cd "$(dirname "$0")/.."
[ "$(id -u)" = 0 ] || { echo "Run it with sudo"; exit 1; }
. /etc/os-release
case "$NAME" in Raspbian*) ;; *) echo "This needs 32-bit Raspberry Pi OS"; exit 1 ;; esac
[ "$VERSION_ID" = 13 ] || { echo "This needs Raspberry Pi OS based on Debian 13"; exit 1; }
for d in 0.0 0.1 1.0; do [ -e /dev/spidev$d ] || { echo "/dev/spidev$d is missing. Run step 1 and reboot"; exit 1; }; done
URL=http://download.opensuse.org/repositories/network:/Meshtastic:/beta/Raspbian_13/
echo "deb $URL /" > /etc/apt/sources.list.d/network:Meshtastic:beta.list
curl -fsSL https://download.opensuse.org/repositories/network:Meshtastic:beta/Raspbian_13/Release.key \
  | gpg --dearmor > /etc/apt/trusted.gpg.d/network_Meshtastic_beta.gpg
mkdir -p /etc/meshtasticd/config.d
[ -e /etc/meshtasticd/config.d/node.yaml ] || install -m 644 config/meshtasticd-node.yaml /etc/meshtasticd/config.d/node.yaml
apt-get update
apt-get install -y meshtasticd python3-spidev python3-gpiozero python3-lgpio
systemctl enable meshtasticd
systemctl reset-failed meshtasticd || true
systemctl restart meshtasticd
echo "Done. The LCD should show Meshtastic. Next: sudo python3 setup/3-calibrate-touch.py"
