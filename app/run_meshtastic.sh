#!/bin/bash
# Meshtastic's Reboot button re-runs its own program name. Giving it this name
# makes Reboot close Meshtastic instead, so the network menu opens.
( exec -a /opt/meshboot/on_reboot.sh /usr/bin/meshtasticd )
exit 0
