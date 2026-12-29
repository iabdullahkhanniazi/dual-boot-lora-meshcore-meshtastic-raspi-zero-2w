# Dual Boot LoRa: MeshCore + Meshtastic on Raspberry Pi Zero 2 W

A Raspberry Pi Zero 2 W with a 3.5" touch LCD and one Ra-02 LoRa radio. A touch menu chooses
which network uses the radio. No phone needed.

| | Meshtastic | MeshCore |
|---|---|---|
| Program | `meshtasticd` with its own touch interface | openHop driver + the LCD app in this project |
| On the LCD | Full Meshtastic interface | Home, contacts, channels, chats, map, settings |
| Phone app | Wi-Fi, port 4403 | Wi-Fi, port 5000 |

![MeshCore app, with made-up contacts](docs/images/meshcore-app.png)

**Status:** the LCD, touch, maps, menu and radio start-up work on the real device, and Meshtastic has
transmitted. Receiving over the air has **not** been tested yet, because that needs a second 433 MHz node.
MeshCore messaging was tested between two simulated nodes.

## On the real device

Private details (Wi-Fi name, address, node name, channel code and location) are blurred.

**Start menu and MeshCore**

<table>
<tr><td align="center"><img src="docs/images/screens/08-start-menu.jpg" width="180" alt="Start menu"><br>Start menu</td><td align="center"><img src="docs/images/screens/09-meshcore-home.jpg" width="180" alt="Home"><br>Home</td><td align="center"><img src="docs/images/screens/10-meshcore-contacts.jpg" width="180" alt="Contacts"><br>Contacts</td><td align="center"><img src="docs/images/screens/11-meshcore-channels.jpg" width="180" alt="Channels"><br>Channels</td></tr>
<tr><td align="center"><img src="docs/images/screens/12-meshcore-chats.jpg" width="180" alt="Chats"><br>Chats</td><td align="center"><img src="docs/images/screens/13-meshcore-map.jpg" width="180" alt="Map"><br>Map</td><td align="center"><img src="docs/images/screens/14-meshcore-settings.jpg" width="180" alt="Settings"><br>Settings</td></tr>
</table>

**Meshtastic**

<table>
<tr><td align="center"><img src="docs/images/screens/01-meshtastic-start.jpg" width="180" alt="Start"><br>Start</td><td align="center"><img src="docs/images/screens/02-meshtastic-home.jpg" width="180" alt="Home"><br>Home</td><td align="center"><img src="docs/images/screens/03-meshtastic-nodes.jpg" width="180" alt="Nodes"><br>Nodes</td><td align="center"><img src="docs/images/screens/04-meshtastic-chats.jpg" width="180" alt="Chats"><br>Chats</td></tr>
<tr><td align="center"><img src="docs/images/screens/05-meshtastic-map.jpg" width="180" alt="Map"><br>Map</td><td align="center"><img src="docs/images/screens/06-meshtastic-settings.jpg" width="180" alt="Settings"><br>Settings</td><td align="center"><img src="docs/images/screens/07-meshtastic-reboot-option.jpg" width="180" alt="Reboot option"><br>Reboot option</td></tr>
</table>

The region and preset in these photos (`MY_433`, Long Moderate) are just the settings in use that day. Choose your own in step 6.

## Parts

- Raspberry Pi Zero 2 W and a microSD card
- 3.5" SPI LCD, 480x320, ILI9486 + XPT2046 touch, 26-pin socket ("MPI3501" style)
- Ai-Thinker Ra-02 (SX1278, 433 MHz) and a **433 MHz antenna**

## Before you transmit

- **Never power the radio without its antenna.**
- Check that 433 MHz LoRa is allowed where you live, and at what power. This project uses 10 dBm.
- The Ra-02 is **3.3 V only**. Pi pins 2 and 4 are 5 V and will destroy it.

## Wiring

The LCD plugs onto pins 1-26. The Ra-02 uses the pins it leaves free, plus 3.3 V from pin 17
(solder it to the underside of the Pi).

![Wiring, seen from the back of the Pi](docs/images/wiring.png)

| Ra-02 | Pi pin | GPIO | | LCD signal | GPIO |
|---|---|---|---|---|---|
| 3.3V | 17 | 3.3 V | | LCD CS | 8 |
| GND | 39 | GND | | LCD DC | 24 |
| SCK | 40 | 21 | | LCD reset | 25 |
| MISO | 35 | 19 | | Touch CS | 7 |
| MOSI | 38 | 20 | | Touch signal | 17 |
| NSS | 36 | 16 | | MOSI / MISO / SCK | 10 / 9 / 11 |
| RST | 37 | 26 | | | |
| DIO0 | 33 | 13 | | | |

GPIO 6 and 12 must stay unconnected. They are stand-ins, explained in
[docs/how-it-works.md](docs/how-it-works.md).

## Setup

**0. Flash the card.** In Raspberry Pi Imager choose **Raspberry Pi OS Lite (32-bit)** (Debian 13 "Trixie").
Set the hostname, user, Wi-Fi and SSH. Do **not** run the LCD maker's `LCD35-show` script.

```bash
sudo apt update && sudo apt install -y git
git clone https://github.com/iabdullahkhanniazi/dual-boot-lora-meshcore-meshtastic-raspi-zero-2w.git
cd dual-boot-lora-meshcore-meshtastic-raspi-zero-2w
```

If the repository is private, GitHub asks you to sign in with a token. You can also copy the folder over with `scp`.

**1. Turn on both SPI buses**

```bash
sudo bash setup/1-boot-config.sh
sudo reboot
```

After the reboot, check the radio wiring. This only reads the chip ID and does not transmit:

```bash
cd ~/dual-boot-lora-meshcore-meshtastic-raspi-zero-2w
sudo apt install -y python3-spidev python3-gpiozero python3-lgpio
python3 setup/test-lora.py        # 0x12 means the Ra-02 is working
```

**2. Install Meshtastic**

```bash
sudo bash setup/2-install-meshtastic.sh
```

**3. Calibrate touch.** The LCD turns white or freezes meanwhile. Follow the prompts in the terminal and
press the four corners. This also turns off the screen timeout, because this LCD's backlight can't be switched off.

```bash
sudo python3 setup/3-calibrate-touch.py
```

**4. Offline maps (optional).** Download a ZIP of map tiles for your area, for example from
<https://download.tiles.coalition.space>, then:

```bash
sudo bash setup/4-add-maps.sh ~/area.zip
sudo systemctl restart meshtasticd
```

**5. Install MeshCore and the start menu**

```bash
sudo bash setup/5-install-meshcore.sh
sudo mesh-switch menu
```

If the menu is upside down or mirrored: `sudo python3 setup/fix-rotation.py`

**6. Set the region.** In Meshtastic, set the name and a 433 MHz region that is legal for you (this build uses `EU_433`).

## Using it

![Start menu](docs/images/menu.png)

The menu appears at every start and opens the last network used after 10 seconds.

| To do this | Do that |
|---|---|
| MeshCore to Meshtastic | Settings, **Switch to Meshtastic** |
| Meshtastic to MeshCore | Settings, Reboot/Shutdown, then **Reboot** or **Shutdown**. The menu opens |
| Turn the Pi off | **Shut down** in the menu or in MeshCore's settings |
| Switch over SSH | `sudo mesh-switch meshtastic`, `meshcore`, `menu` or `status` |

Meshtastic also restarts after some settings changes, so the menu can appear then too.

MeshCore starts on 433.650 MHz, SF11, BW250, CR5, 10 dBm. Every node must use the same values. Change them in the
phone app, or in `/etc/meshcore-node.json` before the first start.

## Good to know

- **No password on port 5000.** Anyone on the same Wi-Fi can use the MeshCore node. On a network you don't trust, set
  `"bind": "127.0.0.1"` in `/etc/meshcore-node.json`; the LCD app keeps working.
- The Pi has no battery-backed clock. Without Wi-Fi the time can be wrong after a restart, and other nodes may then
  ignore your messages. A DS3231 clock module would help.
- For private MeshCore messages, both nodes must advertise first.
- Your keys and messages are in `/var/lib/meshcore` and `/var/lib/meshtasticd`. Back them up, and never publish them.

## More

- [How it works](docs/how-it-works.md)
- [Troubleshooting](docs/troubleshooting.md)
- [Ideas and next steps](docs/next-steps.md)

Remove MeshCore and the menu, and go back to Meshtastic only: `sudo bash setup/uninstall-meshcore.sh`

## Credits

- [Meshtastic](https://meshtastic.org) and [MeshCore](https://github.com/meshcore-dev/MeshCore)
- [openHop Core](https://github.com/openhop-dev/openhop_core), and the SX1276/SX1278 driver by DIYEveryday
  ([pull request 176](https://github.com/openhop-dev/openhop_core/pull/176)), downloaded at a fixed version during setup
- Map data © OpenStreetMap contributors

This is a personal project. It is not affiliated with Meshtastic or MeshCore.
