import os, re, struct, subprocess, sys, time

CONF = "/etc/meshtasticd/config.d/node.yaml"
PREFS = "/var/lib/meshtasticd/.portduino/default/prefs"
UI = PREFS + "/uiconfig.proto"
CORNERS = ["TOP-LEFT", "BOTTOM-LEFT", "TOP-RIGHT", "BOTTOM-RIGHT"]

def check(pts):
    """Opposite edges must be far apart on one axis, and the two axes must differ."""
    tl, bl, tr, br = pts
    across = [(tr[i] + br[i] - tl[i] - bl[i]) / 2 for i in (0, 1)]
    down = [(bl[i] + br[i] - tl[i] - tr[i]) / 2 for i in (0, 1)]
    a = 0 if abs(across[0]) > abs(across[1]) else 1
    return abs(across[a]) > 1500 and abs(down[1 - a]) > 1500 and abs(down[a]) < 800

def payload(pts):
    flat = [v for p in pts for v in p]
    # version=1, screen_timeout=0 (never), calibration_data=8 x uint16
    return b"\x08\x01\x18\x00\x72\x10" + struct.pack("<8H", *flat)

def set_rotate(text):
    text = re.sub(r"(?m)^(Touchscreen:\n(?:  .*\n)*?)  Rotate:.*\n", r"\1", text)
    return re.sub(r"(?m)^Touchscreen:\n", "Touchscreen:\n  Rotate: 2\n", text, count=1)

def main():
    import spidev
    from gpiozero import InputDevice, OutputDevice
    if os.geteuid() != 0:
        sys.exit("Run it with sudo")
    subprocess.run(["systemctl", "stop", "meshtasticd"], check=True)
    irq = InputDevice(17, pull_up=True)
    cs = OutputDevice(7, initial_value=True)
    spi = spidev.SpiDev(); spi.open(0, 1); spi.max_speed_hz = 1000000; spi.mode = 0

    def rd(cmd):
        cs.off(); r = spi.xfer2([cmd, 0, 0]); cs.on()
        return ((r[1] << 8) | r[2]) >> 3

    # Commands must end in power-down bits 00 (0xD0/0x90): with 01 the chip
    # switches its touch signal (PENIRQ) off. This read also switches it back on.
    rd(0x90)
    time.sleep(0.05)

    def corner(name):
        print(f"\nPress and HOLD the {name} corner of the lit screen area...", flush=True)
        got, end, hits, last = [], time.time() + 30, 0, None
        while len(got) < 40:
            if time.time() > end:
                sys.exit("No steady touch in 30 seconds. Nothing was changed.\n"
                         f"Details: touch signal seen {hits} times, last reading {last}, "
                         f"idle reading {(rd(0xD0), rd(0x90))}")
            if irq.is_active:
                p = (rd(0xD0), rd(0x90))
                hits, last = hits + 1, p
                time.sleep(0.001)
                if irq.is_active and all(20 < v < 4075 for v in p):
                    got.append(p)
            else:
                got = []
            time.sleep(0.01)
        got = got[10:]
        p = tuple(sorted(v[i] for v in got)[len(got) // 2] for i in (0, 1))
        print(f"  OK {p} - now let go", flush=True)
        while irq.is_active:
            time.sleep(0.05)
        time.sleep(0.4)
        return p

    pts = [corner(c) for c in CORNERS]
    print("\nReadings:", pts)
    if not check(pts):
        sys.exit("Those readings don't look like four corners. Nothing was changed; run it again.")
    text = open(CONF).read()
    open(CONF + ".bak", "w").write(text)
    open(CONF, "w").write(set_rotate(text))
    new = not os.path.exists(UI)
    with open(UI, "ab") as f:
        f.write((b"\x10\x99\x01" if new else b"") + payload(pts))
    if new:
        st = os.stat(PREFS); os.chown(UI, st.st_uid, st.st_gid)
    print("Saved.")

if __name__ == "__main__":
    try:
        main()
    finally:
        subprocess.run(["systemctl", "reset-failed", "meshtasticd"])
        subprocess.run(["systemctl", "start", "meshtasticd"])
