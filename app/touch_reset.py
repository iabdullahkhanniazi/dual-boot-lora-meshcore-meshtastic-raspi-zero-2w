#!/usr/bin/env python3
# Wake the XPT2046 touch signal and keep its select pin high before Meshtastic starts.
import subprocess, time
import spidev
def pin(*a): subprocess.run(["pinctrl", "set", *a], check=True)
pin("17", "ip", "pu")
pin("7", "op", "pu", "dh")
s = spidev.SpiDev(); s.open(0, 1); s.max_speed_hz = 1000000; s.mode = 0
for _ in range(3):
    pin("7", "dl"); s.xfer2([0x90, 0, 0]); pin("7", "dh"); time.sleep(0.01)
s.close()
