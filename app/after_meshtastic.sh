#!/bin/sh
# Meshtastic closed by itself (its Shutdown button): show the network menu.
# A normal "systemctl stop" kills it instead, and then nothing happens here.
[ "$EXIT_CODE" = exited ] && systemctl start --no-block mesh-ui
exit 0
