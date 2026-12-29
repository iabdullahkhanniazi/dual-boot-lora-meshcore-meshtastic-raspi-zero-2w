#!/bin/bash
# Back to Meshtastic only. Your MeshCore key and contacts stay in /var/lib/meshcore.
[ "$(id -u)" = 0 ] || { echo "Run: sudo bash setup/uninstall-meshcore.sh"; exit 1; }
systemctl disable --now mesh-ui meshcore-node 2>/dev/null
rm -f /etc/systemd/system/meshtasticd.service.d/mesh-menu.conf
rm -rf /opt/meshboot /usr/local/bin/mesh-switch /etc/systemd/system/mesh-ui.service /etc/systemd/system/meshcore-node.service
systemctl daemon-reload
systemctl enable meshtasticd
systemctl restart meshtasticd
echo "Done: Meshtastic starts by itself again."
