# How it works

Only one program can own the radio and the LCD at a time.

```
power on -> mesh-ui.service (menu)
              |- Meshtastic -> closes the LCD, starts meshtasticd
              '- MeshCore   -> starts meshcore-node.service, keeps the LCD for the chat app
```

| File | Job |
|---|---|
| `app/mesh_ui.py` | LCD and touch driver, start menu |
| `app/mesh_app.py` | MeshCore app: home, contacts, channels, chats, map, settings |
| `app/meshcore_node.py` | MeshCore node on the Ra-02, phone app server on port 5000 |
| `app/ui_api.py` | Message history (SQLite) and the local socket the LCD app uses |
| `app/mesh-switch` | Command-line switch |
| `app/touch_reset.py` | Wakes the touch chip before Meshtastic starts |
| `app/run_meshtastic.sh`, `on_reboot.sh`, `after_meshtastic.sh` | Make Meshtastic's Reboot and Shutdown buttons open the menu |

## The two stand-in pins

Both programs drive the radio's select pin (GPIO 16) and the touch select pin (GPIO 7) themselves. The kernel also wants
a select pin for each SPI device, and a pin can have only one owner. So the kernel is given two unused pins: GPIO 12
for the radio bus and GPIO 6 for touch.

## Meshtastic's Reboot and Shutdown buttons

- **Shutdown** ends the program. systemd then runs `after_meshtastic.sh`, which opens the menu. A normal
  `systemctl stop` kills the program instead, so the menu does not open.
- **Reboot** makes Meshtastic run its own program name again. `run_meshtastic.sh` starts it under the name
  `on_reboot.sh`, so Reboot runs that small script, which ends, and the menu opens.

## Where things are stored on the Pi

| Path | Contents |
|---|---|
| `/etc/meshtasticd/config.d/node.yaml` | Meshtastic radio, LCD and touch settings |
| `/var/lib/meshtasticd/.portduino/default/prefs` | Meshtastic settings, keys and touch calibration |
| `/var/lib/meshtasticd/.portduino/default/maps/osm-bright/z/x/y.png` | Offline maps, used by both |
| `/etc/meshcore-node.json` | MeshCore pins, first-start name and radio settings |
| `/var/lib/meshcore` | MeshCore key, contacts, channels and messages |
| `/var/lib/mesh-ui` | Last network, map position, LCD rotation |
