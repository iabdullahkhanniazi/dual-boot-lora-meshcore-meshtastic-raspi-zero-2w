#!/bin/bash
# sudo bash setup/4-add-maps.sh area.zip   (a ZIP of z/x/y.png tiles)
set -euo pipefail
[ "$(id -u)" = 0 ] && [ -f "${1:-}" ] || { echo "Usage: sudo bash $0 area.zip"; exit 1; }
ZIP=$(realpath "$1"); D=/var/lib/meshtasticd/.portduino/default/maps/osm-bright
command -v unzip >/dev/null || apt-get install -y unzip
T=$(mktemp -d /var/tmp/maps.XXXX); trap 'rm -rf "$T"' EXIT
unzip -q "$ZIP" -d "$T"
P=$(find "$T" -name '*.png' -print -quit)
[ -n "$P" ] || { echo "No .png tiles in that ZIP"; exit 1; }
BASE=$(dirname "$(dirname "$(dirname "$P")")")          # the folder that holds the zoom numbers
mkdir -p "$D"; cp -r "$BASE"/. "$D"/
chown -R meshtasticd:meshtasticd "$(dirname "$D")"
echo "Zoom levels installed: $(ls "$D" | sort -n | tr '\n' ' ')"
