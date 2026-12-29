#!/usr/bin/env python3
"""Touch menu for a Pi Zero 2 W + 3.5" ILI9486 LCD: choose Meshtastic or MeshCore.

Only one program may own the Ra-02 (and the LCD) at a time. While MeshCore runs,
this program keeps the LCD and runs the chat app in mesh_app.py.
"""
import os, struct, subprocess, sys, time
from pathlib import Path

STATE = Path("/var/lib/mesh-ui/last")            # last network used
NEXT = Path("/run/mesh-ui-next")                 # one-off request from mesh-switch
MADCTL = Path("/var/lib/mesh-ui/madctl")         # LCD orientation, e.g. C9
UICONF = Path("/var/lib/meshtasticd/.portduino/default/prefs/uiconfig.proto")
W, H, TIMEOUT = 320, 480, 10
UNITS = {"meshtastic": "meshtasticd", "meshcore": "meshcore-node"}


# ---------- touch calibration (saved by Meshtastic / calibrate_touch.py) ----------
def read_calibration(raw):
    """Return the 8 calibration numbers (protobuf field 14, last one wins) or None."""
    def varint(i):
        n = s = 0
        while True:
            b = raw[i]; i += 1
            n |= (b & 127) << s; s += 7
            if b < 128:
                return n, i
    i, cal = 0, None
    try:
        while i < len(raw):
            tag, i = varint(i)
            kind = tag & 7
            if kind == 0:
                _, i = varint(i)
            elif kind == 1:
                i += 8
            elif kind == 5:
                i += 4
            elif kind == 2:
                n, i = varint(i)
                if tag >> 3 == 14 and n == 16:
                    cal = struct.unpack("<8H", raw[i:i + 16])
                i += n
            else:
                return None
    except (IndexError, struct.error):
        return None
    return cal if cal and any(cal) else None


def make_mapper(c):
    """Fit raw touch -> screen from the corners TL, BL, TR, BR (least squares)."""
    pts = [(c[i], c[i + 1]) for i in range(0, 8, 2)]
    want = [(0, 0), (0, H - 1), (W - 1, 0), (W - 1, H - 1)]
    mx, my = sum(p[0] for p in pts) / 4, sum(p[1] for p in pts) / 4
    sxx = sum((p[0] - mx) ** 2 for p in pts)
    syy = sum((p[1] - my) ** 2 for p in pts)
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pts)
    det = sxx * syy - sxy * sxy
    if det < 1e6:
        raise ValueError("unusable touch calibration")
    fit = []
    for k in (0, 1):
        mt = sum(t[k] for t in want) / 4
        a = sum((p[0] - mx) * (t[k] - mt) for p, t in zip(pts, want))
        b = sum((p[1] - my) * (t[k] - mt) for p, t in zip(pts, want))
        u, v = (a * syy - b * sxy) / det, (b * sxx - a * sxy) / det
        fit.append((u, v, mt - u * mx - v * my))
    return lambda x, y: tuple(u * x + v * y + w for u, v, w in fit)


# ---------- drawing ----------
def font(size):
    from PIL import ImageFont
    return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", size)


def canvas(title):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (W, H), (16, 16, 16))
    d = ImageDraw.Draw(im)
    d.text((W // 2, 40), title, font=font(26), fill="white", anchor="mm")
    return im, d


def button(d, box, text, sub="", active=False, size=25):
    d.rounded_rectangle(box, 14, fill=(0, 110, 0) if active else (60, 60, 60),
                        outline="white", width=2)
    cx, cy = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
    d.text((cx, cy - (12 if sub else 0)), text, font=font(size), fill="white", anchor="mm")
    if sub:
        d.text((cx, cy + 20), sub, font=font(14), fill=(210, 210, 210), anchor="mm")


MENU = {"meshtastic": (20, 74, 300, 184), "meshcore": (20, 200, 300, 310)}
OFF_BOX = (20, 330, 300, 384)


def draw_menu(last, left):
    im, d = canvas("Choose network")
    button(d, MENU["meshtastic"], "MESHTASTIC", "last used" if last == "meshtastic" else "",
           last == "meshtastic")
    button(d, MENU["meshcore"], "MESHCORE", "last used" if last == "meshcore" else "",
           last == "meshcore")
    button(d, OFF_BOX, "Shut down", size=19)
    d.text((W // 2, 415), "Starting last used", font=font(16), fill="white", anchor="mm")
    d.text((W // 2, 442), f"in {left} s", font=font(16), fill="white", anchor="mm")
    return im


def draw_message(title, *lines):
    im, d = canvas(title)
    for i, line in enumerate(lines):
        d.text((W // 2, 200 + 32 * i), line, font=font(18), fill="white", anchor="mm")
    return im


def to_rgb565(im):
    import numpy as np
    a = np.asarray(im, dtype=np.uint16)
    return ((a[..., 0] & 0xF8) << 8 | (a[..., 1] & 0xFC) << 3 | a[..., 2] >> 3).astype(">u2")


# ---------- hardware ----------
class Screen:
    INIT = [(0xC0, 0x17, 0x15), (0xC1, 0x41), (0xC5, 0x00, 0x12, 0x80), (0xB1, 0xA0), (0xB4, 0x02),
            (0xB6, 0x02, 0x22, 0x3B), (0xB7, 0xC6), (0xF7, 0xA9, 0x51, 0x2C, 0x82),
            (0xE0, 0x0F, 0x1F, 0x1C, 0x0C, 0x0F, 0x08, 0x48, 0x98, 0x37, 0x0A, 0x13, 0x04, 0x11, 0x0D, 0),
            (0xE1, 0x0F, 0x32, 0x2E, 0x0B, 0x0D, 0x05, 0x47, 0x75, 0x37, 0x06, 0x10, 0x03, 0x24, 0x20, 0),
            (0x3A, 0x55)]

    def __init__(self):
        import spidev
        from gpiozero import InputDevice, OutputDevice
        self.dc, self.rst = OutputDevice(24), OutputDevice(25, initial_value=True)
        self.tcs, self.irq = OutputDevice(7, initial_value=True), InputDevice(17, pull_up=True)
        self.lcd, self.touch = spidev.SpiDev(), spidev.SpiDev()
        self.lcd.open(0, 0); self.lcd.max_speed_hz = 16000000; self.lcd.mode = 0
        self.touch.open(0, 1); self.touch.max_speed_hz = 1000000; self.touch.mode = 0
        cal = read_calibration(UICONF.read_bytes()) if UICONF.exists() else None
        if not cal:
            raise RuntimeError("no touch calibration found")
        self.map = make_mapper(cal)
        self.rst.off(); time.sleep(0.05); self.rst.on(); time.sleep(0.15)
        for c, *data in self.INIT:
            self.cmd(c, *data)
        try:
            self.cmd(0x36, int(MADCTL.read_text(), 16))
        except (OSError, ValueError):
            self.cmd(0x36, 0x49)
        self.cmd(0x11); time.sleep(0.15)
        self.last, self.held = None, False
        self.show(draw_message("Mesh", "Loading..."))
        self.cmd(0x29)
        self._rd(0x90)                      # leaves the touch signal switched on

    def cmd(self, c, *data):
        self.dc.off(); self.lcd.writebytes([0, c]); self.dc.on()
        if data:
            self.lcd.writebytes([v for b in data for v in (0, b)])

    def show(self, im):
        """Send only the rectangle that changed."""
        import numpy as np
        a = to_rgb565(im)
        y0, y1, x0, x1 = 0, H - 1, 0, W - 1
        if self.last is not None:
            diff = a != self.last
            rows = np.flatnonzero(diff.any(axis=1))
            if not len(rows):
                return
            cols = np.flatnonzero(diff.any(axis=0))
            y0, y1, x0, x1 = (int(v) for v in (rows[0], rows[-1], cols[0], cols[-1]))
        self.cmd(0x2A, x0 >> 8, x0 & 255, x1 >> 8, x1 & 255)
        self.cmd(0x2B, y0 >> 8, y0 & 255, y1 >> 8, y1 & 255)
        self.cmd(0x2C)
        self.lcd.writebytes2(a[y0:y1 + 1, x0:x1 + 1].tobytes())
        self.last = a

    def _rd(self, c):
        self.tcs.off(); r = self.touch.xfer2([c, 0, 0]); self.tcs.on()
        return ((r[1] << 8) | r[2]) >> 3

    def tap(self, wait):
        """Position of a steady press within `wait` seconds, or None."""
        end = time.monotonic() + wait
        while time.monotonic() < end:
            got = []
            while self.irq.is_active and len(got) < 9:
                got.append((self._rd(0xD0), self._rd(0x90)))
                time.sleep(0.004)
            if len(got) == 9:
                x, y = (sorted(p[i] for p in got)[4] for i in (0, 1))
                return self.map(x, y)
            time.sleep(0.02)
        return None

    def point(self, n=5):
        """Median of n readings while pressed, or None."""
        got = []
        for _ in range(n):
            if not self.irq.is_active:
                return None
            got.append((self._rd(0xD0), self._rd(0x90)))
            time.sleep(0.002)
        if not self.irq.is_active:
            return None
        return self.map(*(sorted(p[i] for p in got)[n // 2] for i in (0, 1)))

    def gesture(self, wait, instant=lambda x, y: False):
        """('tap'|'drag', x0, y0, x1, y1) or None. Keyboard keys answer on press."""
        if self.held:
            self.wait_release(); self.held = False
        end = time.monotonic() + wait
        while time.monotonic() < end:
            a = self.point(7)
            if a is None:
                time.sleep(0.01); continue
            if instant(*a):
                self.held = True
                return ("tap", *a, *a)
            track, stop = [a], time.monotonic() + 5
            while time.monotonic() < stop:
                p = self.point()
                if p:
                    track.append(p)
                elif not self.irq.is_active:
                    time.sleep(0.03)
                    if not self.irq.is_active:
                        break
            b = track[-2] if len(track) > 2 else track[0]      # the last reading is often noise
            far = abs(b[0] - a[0]) + abs(b[1] - a[1]) > 28
            return ("drag" if far else "tap", *a, *b)
        return None

    def wait_release(self):
        end = time.monotonic() + 3
        while self.irq.is_active and time.monotonic() < end:
            time.sleep(0.05)

    def close(self):
        for dev in (self.lcd, self.touch, self.dc, self.rst, self.tcs, self.irq):
            dev.close()


def inside(p, box):
    return p is not None and box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3]


# ---------- services ----------
def systemctl(*args):
    return subprocess.run(["systemctl", *args], capture_output=True, text=True)


def active(net):
    return systemctl("is-active", UNITS[net]).stdout.strip() == "active"


def remember(net):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp"); tmp.write_text(net); os.replace(tmp, STATE)


def last_used():
    try:
        net = STATE.read_text().strip()
    except OSError:
        net = ""
    return net if net in UNITS else "meshtastic"


def my_ip():
    out = subprocess.run(["hostname", "-I"], capture_output=True, text=True).stdout.split()
    return next((a for a in out if "." in a), "")


def start_meshtastic(scr):
    remember("meshtastic")
    if scr:
        scr.show(draw_message("Meshtastic", "Starting..."))
        scr.close()                         # Meshtastic needs the LCD pins
    systemctl("stop", UNITS["meshcore"])
    systemctl("reset-failed", UNITS["meshtastic"])
    systemctl("start", "--no-block", UNITS["meshtastic"])


def power_off(scr):
    scr.show(draw_message("Goodbye", "Shutting down...", "Wait for the green light", "to stop, then unplug"))
    systemctl("poweroff")
    time.sleep(60)


def menu(scr):
    last, end = last_used(), time.monotonic() + TIMEOUT
    while (left := end - time.monotonic()) > 0:
        scr.show(draw_menu(last, int(left) + 1))
        p = scr.tap(min(0.5, left))
        for net, box in MENU.items():
            if inside(p, box):
                scr.wait_release()
                return net
        if inside(p, OFF_BOX):
            power_off(scr)
    return last


def run_meshcore(scr):
    remember("meshcore")
    scr.show(draw_message("MeshCore", "Starting..."))
    systemctl("reset-failed", UNITS["meshcore"])
    systemctl("start", "--no-block", UNITS["meshcore"])
    from mesh_app import App
    if App(scr, node_ok=lambda: active("meshcore"), ip=my_ip).run() == "off":
        scr.show(draw_message("Goodbye", "Shutting down...", "Wait for the green light", "to stop, then unplug"))
        systemctl("poweroff")
        time.sleep(60)


def main():
    want = ""
    try:
        want = NEXT.read_text().strip(); NEXT.unlink()
    except OSError:
        pass
    scr = None
    try:
        if want != "meshtastic":
            scr = Screen()
            if want != "meshcore":
                want = menu(scr)
            if want == "meshcore":
                run_meshcore(scr)
    except Exception as e:                  # never leave the device without a working radio app
        print(f"LCD menu failed ({e!r})", file=sys.stderr, flush=True)
        if scr is None and want == "meshcore":
            remember("meshcore")
            systemctl("start", "--no-block", UNITS["meshcore"])
            return
    start_meshtastic(scr)


if __name__ == "__main__":
    main()
