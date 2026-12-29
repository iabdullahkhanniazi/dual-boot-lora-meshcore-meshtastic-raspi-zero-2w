# Troubleshooting

```bash
mesh-switch status
sudo journalctl -u mesh-ui -u meshcore-node -u meshtasticd -b --no-pager | tail -50
```

| Problem | Cause and fix |
|---|---|
| LCD stays white | Normal until Meshtastic or the menu runs. Otherwise check the log |
| Editing `/boot/config.txt` changes nothing | The real file is `/boot/firmware/config.txt`. `sed -i` on the shortcut replaces it with a separate copy |
| `Failed to request reset GPIO`, error -16 | Another overlay owns the pin. Do not add an `ads7846`, `tft35a` or `fbtft` overlay |
| Meshtastic crashes with `gpiod_line_request... Assertion` | The kernel owns GPIO 7. Check the `spi0-2cs,cs1_pin=6` line |
| Meshtastic "start request repeated too quickly" | `sudo systemctl reset-failed meshtasticd`, then start it again |
| Touch wakes the screen but taps land elsewhere | `Rotate: 2` is missing under `Touchscreen`. Run `setup/3-calibrate-touch.py` |
| Touch sometimes dead in Meshtastic | The touch chip's signal was switched off. `touch_reset.py` fixes it at each start. Run `sudo mesh-switch meshtastic` |
| Map shows labels like `(3/3/2)` | No tile there. Tiles must be in `maps/osm-bright/z/x/y.png`, with the style folder |
| `test-lora.py` prints `0x0` or `0xff` | Check 3.3 V, GND, MISO and NSS, and stop both programs first |
| No "Completed sending" in the Meshtastic log | It is only logged at `LogLevel: debug`. If it is still missing, check the DIO0 wire |
| Private message "not confirmed" | The other node is out of range, or has not heard your advert |
| Phone app times out | Same Wi-Fi? Not a guest network? On iPhone allow Local Network for the app |
| `PyUSB is required` | `sudo apt install python3-usb` |
