#!/usr/bin/env python3
"""Reads the Ra-02 chip ID. It never transmits. Stop Meshtastic and MeshCore first."""
import time, spidev
from gpiozero import OutputDevice
cs, rst = OutputDevice(16, initial_value=True), OutputDevice(26, initial_value=True)
rst.off(); time.sleep(0.01); rst.on(); time.sleep(0.05)
spi = spidev.SpiDev(); spi.open(1, 0); spi.max_speed_hz = 1000000; spi.mode = 0
cs.off(); v = spi.xfer2([0x42, 0x00])[1]; cs.on()
print(hex(v), "- Ra-02 found!" if v == 0x12 else "- not detected, check the wiring")
