#!/bin/bash
# Adds MeshCore and a touch start menu next to an existing Meshtastic setup.
set -euo pipefail
cd "$(dirname "$0")/.."
[ "$(id -u)" = 0 ] || { echo "Run: sudo bash setup/5-install-meshcore.sh"; exit 1; }
command -v meshtasticd >/dev/null || { echo "Meshtastic is not installed"; exit 1; }
[ -e /dev/spidev1.0 ] || { echo "/dev/spidev1.0 is missing"; exit 1; }
COMMIT=476c53c6ce2af0ad0bdbbbca488a74ef872d522b   # openHop SX1276/SX1278 driver, the version tested

echo "== 1/4 Packages"
apt-get update -q
apt-get install -y -q git python3-venv python3-pil fonts-dejavu-core python3-numpy python3-gpiozero python3-lgpio \
  python3-spidev python3-usb python3-nacl python3-yaml

echo "== 2/4 MeshCore software (several minutes)"
mkdir -p /opt/meshboot
rm -rf /opt/meshboot/src
git init -q /opt/meshboot/src
git -C /opt/meshboot/src fetch -q --depth 1 https://github.com/openhop-dev/openhop_core.git "$COMMIT"
git -C /opt/meshboot/src checkout -q FETCH_HEAD
python3 -m venv --system-site-packages /opt/meshboot/venv
TMPDIR=/var/tmp /opt/meshboot/venv/bin/pip install --no-cache-dir /opt/meshboot/src python-periphery
/opt/meshboot/venv/bin/python -c "from openhop_core.hardware.sx1276_wrapper import SX1276Radio; from openhop_core.hardware.transports.spidev_transport import SPIDevTransport; import spidev, periphery"

echo "== 3/4 Files"
# keep a rotation that an older version stored inside mesh_ui.py
mkdir -p /var/lib/mesh-ui
old=$(grep -oE '0x36, 0x[0-9A-Fa-f]{2}\)' /opt/meshboot/mesh_ui.py 2>/dev/null | head -1 | grep -oE '[0-9A-Fa-f]{2}\)$' | tr -d ')' || true)
if [ -n "$old" ] && [ ! -e /var/lib/mesh-ui/madctl ]; then echo "$old" > /var/lib/mesh-ui/madctl; fi
(cd app && install -m 755 mesh_ui.py meshcore_node.py touch_reset.py after_meshtastic.sh run_meshtastic.sh on_reboot.sh /opt/meshboot/)
install -m 644 app/mesh_app.py app/ui_api.py /opt/meshboot/
install -D -m 644 systemd/meshtasticd-mesh-menu.conf /etc/systemd/system/meshtasticd.service.d/mesh-menu.conf
install -m 755 app/mesh-switch /usr/local/bin/
[ -e /etc/meshcore-node.json ] || install -m 644 config/meshcore-node.json /etc/
install -m 644 systemd/mesh-ui.service systemd/meshcore-node.service /etc/systemd/system/
id meshcore >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin meshcore
systemctl daemon-reload

echo "== 4/4 Start menu"
systemctl disable meshtasticd
systemctl enable mesh-ui
echo; echo "Installed. Show the menu now with:  sudo mesh-switch menu"
