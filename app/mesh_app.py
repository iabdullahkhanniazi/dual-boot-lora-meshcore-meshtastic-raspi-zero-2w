"""MeshCore on the LCD: chats, contacts, channels, map."""
import json, math, re, socket, subprocess, time
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H, TOP, SIDE = 320, 480, 40, 46      # SIDE: icon bar on the left
SOCK = "/run/meshcore/ui.sock"
MAPS = Path("/var/lib/meshtasticd/.portduino/default/maps")
VIEW = Path("/var/lib/mesh-ui/map.json")
BG, FG, DIM, BAR, CARD, LINE = (24, 26, 28), (255, 255, 255), (180, 186, 188), (44, 48, 50), (56, 62, 64), (84, 92, 94)
HEAD, HOT = (30, 92, 96), (110, 235, 150)
OUT, ACC, RED = (0, 90, 0), (0, 150, 0), (170, 0, 0)
TYPES = {1: "Chat", 2: "Repeater", 3: "Room", 4: "Sensor"}
QUICK = ["OK", "On my way", "Call me"]
ROWS = {"abc": ["qwertyuiop", "asdfghjkl", "zxcvbnm"], "123": ["1234567890", "@#%&*-+()", "!?\"':;/"]}
MAX_BYTES = 120


@lru_cache(None)
def font(size, bold=True):
    return ImageFont.truetype(f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf", size)


@lru_cache(4000)
def width(text, size, bold=True):
    return font(size, bold).getlength(text)


def fit(text, size, w, bold=True):
    if width(text, size, bold) <= w:
        return text
    while text and width(text + "…", size, bold) > w:
        text = text[:-1]
    return text + "…"


def wrap(text, size, w, bold=False):
    lines, cur = [], ""
    for word in text.split(" "):
        while width(word, size, bold) > w:             # a single very long word
            n = len(word)
            while n > 1 and width(word[:n], size, bold) > w:
                n -= 1
            if cur:
                lines.append(cur); cur = ""
            lines.append(word[:n]); word = word[n:]
        t = f"{cur} {word}" if cur else word
        if width(t, size, bold) <= w:
            cur = t
        else:
            lines.append(cur); cur = word
    return lines + [cur] if cur or not lines else lines


def ago(t):
    s = time.time() - t
    if t <= 0 or s < -86400:
        return ""
    return "now" if s < 60 else f"{int(s // 60)}m" if s < 3600 else f"{int(s // 3600)}h" if s < 86400 else f"{int(s // 86400)}d"


class Api:
    """One request, one answer, over the node's local socket."""
    def __init__(self, path=SOCK):
        self.path, self.f = path, None

    def __call__(self, op, **kw):
        try:
            if self.f is None:
                s = socket.socket(socket.AF_UNIX); s.settimeout(15); s.connect(self.path)
                self.f = s.makefile("rwb"); s.close()
            self.f.write(json.dumps({"op": op, **kw}).encode() + b"\n"); self.f.flush()
            line = self.f.readline()
            if not line:
                raise OSError("closed")
            return json.loads(line)
        except (OSError, ValueError):
            if self.f:
                try:
                    self.f.close()
                except OSError:
                    pass
            self.f = None
            return None


class Map:
    def __init__(self):
        self.lat, self.lon, self.z = 30.4, 69.3, 5       # Pakistan
        self.moved, self.cache, self.root, self.maxz = False, OrderedDict(), None, 14
        try:
            v = json.loads(VIEW.read_text()); self.lat, self.lon, self.z = v; self.moved = True
        except (OSError, ValueError, TypeError):
            pass
        try:
            self.root = next((d for d in sorted(MAPS.iterdir()) if any(c.name.isdigit() for c in d.iterdir())), None)
        except OSError:
            pass

    @staticmethod
    def px(lat, lon, z):
        n = 256 * 2 ** z
        s = math.sin(math.radians(max(-85, min(85, lat))))
        return (lon + 180) / 360 * n, (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n

    def move(self, dx, dy):
        n = 256 * 2 ** self.z
        x, y = self.px(self.lat, self.lon, self.z)
        x, y = (x + dx) % n, max(0, min(n - 1, y + dy))
        self.lon = x / n * 360 - 180
        self.lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
        self.moved = True

    def zoom(self, d):
        self.z = max(2, min(self.maxz, self.z + d)); self.moved = True

    def save(self):
        try:
            VIEW.parent.mkdir(parents=True, exist_ok=True)
            VIEW.write_text(json.dumps([self.lat, self.lon, self.z]))
        except OSError:
            pass

    def load(self, z, x, y):
        k = (z, x, y)
        if k in self.cache:
            self.cache.move_to_end(k); return self.cache[k]
        im = None
        try:
            with Image.open(self.root / str(z) / str(x) / f"{y}.png") as f:
                im = f.convert("RGB")
        except (OSError, TypeError, ValueError, SyntaxError):
            pass
        self.cache[k] = im
        if len(self.cache) > 24:
            self.cache.popitem(last=False)
        return im

    def tile(self, z, x, y):
        for up in range(0, 5):                           # no tile here: enlarge a wider one
            if z - up < 1:
                break
            im = self.load(z - up, x >> up, y >> up)
            if im:
                if not up:
                    return im
                s = 256 >> up
                a, b = (x % (1 << up)) * s, (y % (1 << up)) * s
                return im.crop((a, b, a + s, b + s)).resize((256, 256), Image.BILINEAR)
        return None

    def draw(self, im, box):
        x0, y0, x1, y1 = box
        w, h = x1 - x0, y1 - y0
        cx, cy = self.px(self.lat, self.lon, self.z)
        left, top, n = int(cx - w / 2), int(cy - h / 2), 2 ** self.z
        view, found = Image.new("RGB", (w, h), (70, 70, 70)), False
        for ty in range(top // 256, (top + h - 1) // 256 + 1):
            for tx in range(left // 256, (left + w - 1) // 256 + 1):
                t = self.tile(self.z, tx % n, ty) if 0 <= ty < n else None
                if t:
                    view.paste(t, (tx * 256 - left, ty * 256 - top)); found = True
        im.paste(view, (x0, y0))
        return found, lambda lat, lon: tuple(int(v - o) + s for v, o, s in
                                             zip(self.px(lat, lon, self.z), (left, top), (x0, y0)))


class App:
    def __init__(self, scr, api=None, node_ok=lambda: True, ip=lambda: ""):
        self.scr, self.api, self.node_ok, self.ip = scr, api or Api(), node_ok, ip
        self.tab, self.chat, self.back, self.scroll, self.page = "home", None, "chats", 0, 0
        self.x0, self.max_scroll = SIDE, 0
        self.st, self.msgs, self.map, self.toast, self.confirm = None, [], Map(), ("", 0), None
        self.kb = None                                   # {"text","mode","shift","title","done"}
        self.hits, self.exit, self.addr, self.addr_t = [], None, "", 0

    # ---------- helpers ----------
    def say(self, text):
        self.toast = (text, time.monotonic() + 3)

    def ask(self, op, **kw):
        r = self.api(op, **kw)
        if r is None:
            self.say("MeshCore is not answering")
        elif r.get("error"):
            self.say(r["error"])
        else:
            return r
        return None

    def refresh(self):
        self.st = self.api("state")
        if self.st and self.chat:
            r = self.api("msgs", chat=self.chat)
            self.msgs = r["msgs"] if r and "msgs" in r else []
            if any(c["chat"] == self.chat and c["unread"] for c in self.st["chats"]):
                self.api("read", chat=self.chat)

    def title_of(self, chat):
        if chat[0] == "c":
            return next((c["name"] for c in self.st["channels"] if f"c{c['i']}" == chat), "Removed channel")
        return next((c["name"] for c in self.st["contacts"] if "p" + c["key"] == chat), chat[1:9])

    def open(self, chat):
        self.back, self.chat, self.scroll, self.kb = self.tab, chat, 0, None
        self.refresh()

    def hit(self, box, fn):
        self.hits.append((box, fn))

    def button(self, d, box, text, fn, fill=CARD, size=15):
        d.rounded_rectangle(box, 8, fill=fill, outline=LINE)
        d.text(((box[0] + box[2]) // 2, (box[1] + box[3]) // 2), fit(text, size, box[2] - box[0] - 8),
               font=font(size), fill=FG, anchor="mm")
        self.hit(box, fn)

    def set_tab(self, tab):
        if self.tab == "map":
            self.map.save()
        self.tab, self.chat, self.kb, self.page = tab, None, None, 0

    # ---------- screens ----------
    def render(self):
        im = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(im)
        self.hits, self.x0 = [], 0 if self.kb else SIDE
        if not self.st:
            d.text((160, 200), "Starting MeshCore..." if self.node_ok() else "MeshCore stopped",
                   font=font(20), fill=FG, anchor="mm")
            self.button(d, (30, 390, 290, 450), "Switch to Meshtastic", lambda: self.leave("meshtastic"), size=19)
        elif self.confirm:
            text, fn = self.confirm
            for i, l in enumerate(wrap(text, 19, 280, True)):
                d.text((160, 150 + 28 * i), l, font=font(19), fill=FG, anchor="mm")
            self.button(d, (20, 260, 150, 320), "Cancel", lambda: setattr(self, "confirm", None), size=19)
            self.button(d, (170, 260, 300, 320), "Yes", lambda: (setattr(self, "confirm", None), fn()), RED, 19)
        elif self.chat:
            self.draw_chat(d)
            if not self.kb:
                self.sidebar(d)
        elif self.kb:
            self.header(d, self.kb["title"], self.close_kb)
            self.keyboard(d, "Save")
        else:
            getattr(self, "tab_" + self.tab)(im, d)
            self.sidebar(d)
        if self.toast[1] > time.monotonic():
            d.rounded_rectangle((12, 50, 308, 92), 8, fill=(90, 60, 0), outline=FG)
            d.text((160, 71), fit(self.toast[0], 14, 284), font=font(14), fill=FG, anchor="mm")
        return im

    def header(self, d, title, back=None, right=None, icon=None):
        x = self.x0
        d.rectangle((x, 0, W, TOP - 1), fill=HEAD)
        if back:
            d.text((x + 16, 18), "‹", font=font(32), fill=FG, anchor="mm")
            self.hit((x, 0, x + 50, TOP), back); x += 30
        elif icon:
            self.icon(d, icon, x + 20, 20, FG, HEAD); x += 38
        else:
            x += 10
        if right:
            text, fn = right
            w = int(width(text, 13)) + 16
            self.button(d, (W - w - 5, 6, W - 5, TOP - 7), text, fn, BAR, 13); end = W - w - 10
        else:
            d.text((W - 8, 20), time.strftime("%H:%M"), font=font(14), fill=FG, anchor="rm"); end = W - 58
        d.text((x, 20), fit(title, 17, end - x), font=font(17), fill=FG, anchor="lm")

    def sidebar(self, d):
        d.rectangle((0, 0, SIDE - 1, H), fill=BAR)
        unread = sum(c["unread"] for c in self.st["chats"])
        now, step = self.back if self.chat else self.tab, 62
        for i, k in enumerate(("home", "contacts", "channels", "chats", "map", "settings")):
            y, on = 54 + i * step, k == now
            self.icon(d, k, SIDE // 2, y + step // 2, HOT if on else FG, BAR)
            if on:
                d.rectangle((SIDE - 4, y + 6, SIDE - 1, y + step - 7), fill=HOT)
            d.line((4, y + step - 1, SIDE - 6, y + step - 1), fill=LINE)
            if k == "chats" and unread:
                d.ellipse((24, y + 4, 44, y + 24), fill=(210, 0, 0))
                d.text((34, y + 14), str(min(unread, 99)), font=font(11), fill=FG, anchor="mm")
            self.hit((0, y, SIDE - 1, y + step - 1), lambda k=k: self.set_tab(k))

    @staticmethod
    def icon(d, k, x, y, c, bg):
        if k == "home":
            d.polygon((x, y - 13, x - 14, y, x + 14, y), fill=c); d.rectangle((x - 10, y, x + 10, y + 11), fill=c)
            d.rectangle((x - 3, y + 3, x + 3, y + 11), fill=bg)
        elif k == "contacts":
            d.ellipse((x - 6, y - 13, x + 6, y - 1), outline=c, width=3)
            d.arc((x - 12, y + 2, x + 12, y + 26), 180, 360, fill=c, width=3)
        elif k == "channels":
            d.text((x, y), "#", font=font(27), fill=c, anchor="mm")
        elif k == "chats":
            d.rounded_rectangle((x - 13, y - 11, x + 13, y + 7), 5, outline=c, width=3)
            d.polygon((x - 7, y + 6, x + 1, y + 6, x - 7, y + 14), fill=c)
        elif k == "map":
            d.polygon((x, y + 14, x - 9, y, x + 9, y), fill=c); d.ellipse((x - 10, y - 13, x + 10, y + 5), fill=c)
            d.ellipse((x - 4, y - 8, x + 4, y), fill=bg)
        elif k == "settings":
            for dy, kx in ((-9, 5), (0, -5), (9, 3)):
                d.line((x - 13, y + dy, x + 13, y + dy), fill=c, width=2)
                d.ellipse((x + kx - 4, y + dy - 4, x + kx + 4, y + dy + 4), fill=c)
        elif k == "radio":
            d.line((x, y - 4, x, y + 12), fill=c, width=3); d.ellipse((x - 3, y - 8, x + 3, y - 2), fill=c)
            for rr in (8, 13):
                d.arc((x - rr, y - 5 - rr, x + rr, y - 5 + rr), 135, 225, fill=c, width=2)
                d.arc((x - rr, y - 5 - rr, x + rr, y - 5 + rr), -45, 45, fill=c, width=2)
        elif k == "phone":
            d.rounded_rectangle((x - 8, y - 13, x + 8, y + 13), 3, outline=c, width=2); d.line((x - 2, y + 9, x + 2, y + 9), fill=c, width=2)

    def listing(self, d, rows, empty, bottom=H):
        """rows: (title, subtitle, right text, badge, action)"""
        if not rows:
            for i, l in enumerate(wrap(empty, 15, 250)):
                d.text(((SIDE + W) // 2, 170 + 24 * i), l, font=font(15, False), fill=DIM, anchor="mm")
            return
        rh, avail = 58, bottom - TOP
        per = avail // rh
        if len(rows) > per:
            per = (avail - 40) // rh
        pages = (len(rows) - 1) // per + 1
        self.page = max(0, min(self.page, pages - 1))
        for i, (a, b, r, badge, fn) in enumerate(rows[self.page * per:(self.page + 1) * per]):
            y = TOP + i * rh
            rw = width(r, 12, False) + 12 if r else 0
            d.text((SIDE + 10, y + 19), fit(a, 17, 252 - rw), font=font(17), fill=FG, anchor="lm")
            d.text((SIDE + 10, y + 41), fit(b, 14, 252 - (30 if badge else 0), False), font=font(14, False), fill=DIM, anchor="lm")
            if r:
                d.text((312, y + 19), r, font=font(12, False), fill=DIM, anchor="rm")
            if badge:
                d.ellipse((286, y + 30, 308, y + 52), fill=(210, 0, 0))
                d.text((297, y + 41), str(min(badge, 99)), font=font(11), fill=FG, anchor="mm")
            d.line((SIDE, y + rh - 1, W, y + rh - 1), fill=LINE)
            self.hit((SIDE, y, W, y + rh - 1), fn)
        if pages > 1:
            y = bottom - 38
            self.button(d, (SIDE + 8, y, SIDE + 88, y + 34), "▲", lambda: self.turn(-1))
            d.text(((SIDE + W) // 2, y + 17), f"{self.page + 1} / {pages}", font=font(14), fill=DIM, anchor="mm")
            self.button(d, (232, y, 312, y + 34), "▼", lambda: self.turn(1))

    def turn(self, n):
        self.page += n

    def tab_chats(self, im, d):
        self.header(d, "Chats", icon="chats")
        rows = [(self.title_of(c["chat"]), ("You: " if c["out"] else c["who"] + ": " if c["chat"][0] == "c" else "") + c["text"],
                 ago(c["t"]), c["unread"], lambda c=c: self.open(c["chat"])) for c in self.st["chats"]]
        self.listing(d, rows, "No messages yet. Open Channels and tap Public, or pick someone in Contacts.")

    def tab_contacts(self, im, d):
        self.header(d, f"Contacts ({len(self.st['contacts'])})", right=("Advert", self.advert), icon="contacts")
        def tap(c):
            if c["type"] in (1,):
                self.open("p" + c["key"])
            else:
                self.say(f"{TYPES.get(c['type'], 'This')} nodes can't be chatted with here")
        rows = []
        for c in sorted(self.st["contacts"], key=lambda c: -c["seen"]):
            hops = c["hops"]
            route = "" if hops < 0 else "  direct" if hops & 63 == 0 else f"  {hops & 63} hop" + ("s" if hops & 63 > 1 else "")
            rows.append((c["name"], TYPES.get(c["type"], "Node") + route, ago(c["seen"]), 0, lambda c=c: tap(c)))
        self.listing(d, rows, "Nobody yet. Tap Advert so nearby MeshCore nodes can find you. "
                              "They appear here when they advertise too.")

    def tab_channels(self, im, d):
        self.header(d, "Channels", right=("+ Add", lambda: self.open_kb("New channel name", "", self.add_channel)), icon="channels")
        un = {c["chat"]: c["unread"] for c in self.st["chats"]}
        self.listing(d, [(c["name"], "Everyone nearby" if c["i"] == 0 else "Open channel" if c["name"][:1] == "#" else "Private channel",
                          "", un.get(f"c{c['i']}", 0), lambda c=c: self.open(f"c{c['i']}")) for c in self.st["channels"]],
                     "No channels")

    def tab_map(self, im, d):
        box = (SIDE, TOP, W, H)
        found, xy = self.map.draw(im, box)
        pts = [(c["lat"], c["lon"], c["name"], c["type"], c) for c in self.st["contacts"] if c["lat"] or c["lon"]]
        for lat, lon, name, typ, c in pts:
            x, y = xy(lat, lon)
            if SIDE <= x < W and TOP <= y < H:
                col = (0, 60, 200) if typ == 1 else (170, 0, 0)
                d.ellipse((x - 8, y - 8, x + 8, y + 8), fill=col, outline=FG, width=2)
                self.label(d, x, y - 18, name)
                if typ == 1:
                    self.hit((x - 18, y - 18, x + 18, y + 18), lambda c=c: self.open("p" + c["key"]))
        if self.st["lat"] or self.st["lon"]:
            x, y = xy(self.st["lat"], self.st["lon"])
            if SIDE <= x < W and TOP <= y < H:
                d.ellipse((x - 9, y - 9, x + 9, y + 9), fill=ACC, outline=FG, width=3)
                self.label(d, x, y - 19, "Me")
        cx, cy = (SIDE + W) // 2, (TOP + H) // 2
        d.line((cx - 8, cy, cx + 8, cy), fill=(200, 0, 0), width=2); d.line((cx, cy - 8, cx, cy + 8), fill=(200, 0, 0), width=2)
        if not found:
            self.label(d, cx, cy + 40, "No map downloaded here" if self.map.root else "No maps found")
        d.text((SIDE + 6, H - 10), "© OpenStreetMap", font=font(10), fill=(60, 60, 60), anchor="lm")
        self.header(d, f"Map  z{self.map.z}", right=("I'm here", self.set_pos), icon="map")
        self.button(d, (268, 50, 312, 94), "+", lambda: self.map.zoom(1), size=24)
        self.button(d, (268, 100, 312, 144), "-", lambda: self.map.zoom(-1), size=24)
        self.button(d, (268, 150, 312, 194), "Me", self.go_me)
        self.hits.reverse()                              # buttons win over markers

    @staticmethod
    def label(d, x, y, text):
        text = fit(text, 12, 130); w = width(text, 12) / 2 + 4
        x = max(SIDE + w, min(W - w, x))
        d.rectangle((x - w, y - 9, x + w, y + 9), fill=BG); d.text((x, y), text, font=font(12), fill=FG, anchor="mm")

    def tab_home(self, im, d):
        s = self.st
        self.header(d, s["name"], icon="home")
        if time.monotonic() - self.addr_t > 15:
            self.addr, self.addr_t = self.ip(), time.monotonic()
        unread = sum(c["unread"] for c in s["chats"])
        heard = sum(1 for c in s["contacts"] if time.time() - c["seen"] < 7200)
        rows = (("chats", f"{unread} new message" + ("" if unread == 1 else "s"), "", "chats"),
                ("contacts", f"{heard} of {len(s['contacts'])} nodes", "heard in the last 2 hours", "contacts"),
                ("radio", f"{s['freq'] / 1e6:.3f} MHz", f"SF{s['sf']}  BW{s['bw'] / 1000:g}  CR{s['cr']}  {s['power']} dBm", "settings"),
                ("phone", "Phone app connected" if s["client"] else "No phone connected",
                 f"{self.addr}:5000" if self.addr else "no Wi-Fi", "settings"))
        d.text(((SIDE + W) // 2, 84), time.strftime("%H:%M"), font=font(44), fill=FG, anchor="mm")
        d.text(((SIDE + W) // 2, 122), time.strftime("%a %d %b %Y"), font=font(15, False), fill=DIM, anchor="mm")
        for i, (ic, a, b, go) in enumerate(rows):
            y = 146 + 66 * i
            d.rounded_rectangle((SIDE + 8, y, W - 8, y + 58), 8, fill=BAR)
            self.icon(d, ic, SIDE + 32, y + 29, HOT, BAR)
            d.text((SIDE + 58, y + (20 if b else 29)), fit(a, 15, 200), font=font(15), fill=FG, anchor="lm")
            d.text((SIDE + 58, y + 41), fit(b, 12, 200, False), font=font(12, False), fill=DIM, anchor="lm")
            self.hit((SIDE + 8, y, W - 8, y + 58), lambda go=go: self.set_tab(go))
        self.button(d, (SIDE + 8, 418, W - 8, 468), "Advertise me", self.advert, ACC, 17)

    def tab_settings(self, im, d):
        s = self.st
        self.header(d, "Settings", icon="settings")
        for i, (t, fn, col) in enumerate((("Change my name", lambda: self.open_kb("My name", s["name"], self.rename), CARD),
                                          ("Advertise me", self.advert, CARD),
                                          ("Switch to Meshtastic", lambda: self.leave("meshtastic"), CARD),
                                          ("Shut down", lambda: setattr(self, "confirm", ("Shut down the Pi?", lambda: self.leave("off"))), RED))):
            self.button(d, (SIDE + 10, 58 + 66 * i, W - 10, 112 + 66 * i), t, fn, col, 17)
        for i, l in enumerate(("Radio settings can be changed", "in the MeshCore phone app.")):
            d.text(((SIDE + W) // 2, 345 + 20 * i), l, font=font(13, False), fill=DIM, anchor="mm")

    def draw_chat(self, d):
        self.header(d, self.title_of(self.chat), self.close_chat,
                    ("Remove", self.remove_channel) if self.chat[0] == "c" and self.chat != "c0" and not self.kb else None)
        bottom = H - 246 if self.kb else H - 54
        y = bottom - 6 + self.scroll
        if not self.msgs:
            d.text(((self.x0 + W) // 2, (TOP + bottom) // 2), "No messages yet", font=font(15, False), fill=DIM, anchor="mm")
        for m in reversed(self.msgs):
            lines = wrap(m["text"], 15, 200)
            who = m["who"] if not m["out"] and self.chat[0] == "c" else ""
            h = 19 * len(lines) + 24 + (17 if who else 0)
            y -= h + 6
            if y > bottom:
                continue
            if y + h < TOP:
                break
            foot = time.strftime("%H:%M", time.localtime(m["t"]))
            if m["out"]:
                foot += {"sending": "  sending", "sent": "  sent", "delivered": "  ✓ delivered",
                         "failed": "  not confirmed" if self.chat[0] == "p" else "  failed"}.get(m["status"], "")
            w = min(218, max([width(l, 15, False) for l in lines] + [width(foot, 11, False), width(who, 13)]) + 18)
            x = W - 8 - w if m["out"] else self.x0 + 8
            d.rounded_rectangle((x, y, x + w, y + h), 9, fill=OUT if m["out"] else CARD)
            ty = y + 5
            if who:
                d.text((x + 9, ty), fit(who, 13, 200), font=font(13), fill=(120, 220, 120)); ty += 17
            for l in lines:
                d.text((x + 9, ty), l, font=font(15, False), fill=FG); ty += 19
            d.text((x + 9, ty + 1), foot, font=font(11, False), fill=DIM)
        self.max_scroll = max(0, self.scroll + TOP + 6 - y) if y < TOP else self.scroll
        # cover anything drawn over the header or under the input area
        n = len(self.hits)
        self.header(d, self.title_of(self.chat), self.close_chat,
                    ("Remove", self.remove_channel) if self.chat[0] == "c" and self.chat != "c0" and not self.kb else None)
        del self.hits[n:]
        d.rectangle((0, bottom, W, H), fill=BAR)
        if self.kb:
            self.keyboard(d, "Send")
        else:
            d.rounded_rectangle((SIDE + 8, H - 46, W - 8, H - 8), 8, fill=BG, outline=LINE)
            d.text((SIDE + 20, H - 27), "Type a message", font=font(15, False), fill=DIM, anchor="lm")
            self.hit((SIDE, H - 54, W, H), lambda: self.open_kb("", "", self.send))

    # ---------- keyboard ----------
    def open_kb(self, title, text, done):
        self.kb = {"text": text, "mode": "abc", "shift": False, "title": title, "done": done}

    def close_kb(self):
        self.kb = None

    def key(self, k):
        kb = self.kb
        if k == "del":
            kb["text"] = kb["text"][:-1]
        elif k == "shift":
            kb["shift"] = not kb["shift"]
        elif k == "mode":
            kb["mode"] = "123" if kb["mode"] == "abc" else "abc"
        elif k == "done":
            text = kb["text"].strip()
            if text and kb["done"](text) is not False:
                self.kb = None
        elif len((kb["text"] + k).encode()) > MAX_BYTES:
            self.say("Message is full")
        else:
            kb["text"] += k; kb["shift"] = False

    def keyboard(self, d, action):
        kb, y0 = self.kb, H - 246
        d.rounded_rectangle((6, y0 + 4, W - 6, y0 + 38), 6, fill=BG, outline=FG)
        text = kb["text"] + "|"
        while width(text, 16, False) > 290:
            text = text[1:]
        d.text((14, y0 + 21), text, font=font(16, False), fill=FG, anchor="lm")
        if not kb["text"] and action == "Send":
            for i, q in enumerate(QUICK):
                self.button(d, (6 + 104 * i, y0 + 43, 104 + 104 * i, y0 + 71), q, lambda q=q: self.key(q), size=11)
        else:
            left = MAX_BYTES - len(kb["text"].encode())
            d.text((W - 10, y0 + 57), f"{left} left", font=font(12, False), fill=DIM, anchor="rm")
            if action == "Send":
                self.button(d, (6, y0 + 43, 104, y0 + 71), "Close", self.close_kb, size=12)
        y, kh = y0 + 75, 42
        def cap(x0, x1, y, text, k, fill=CARD, size=19):
            d.rounded_rectangle((x0 + 1, y + 1, x1 - 2, y + kh - 2), 5, fill=fill)
            d.text(((x0 + x1) // 2, y + kh // 2), text, font=font(size), fill=FG, anchor="mm")
            self.hit((x0, y, x1 - 1, y + kh - 1), lambda: self.key(k))
        for r, row in enumerate(ROWS[kb["mode"]]):
            x = {0: 0, 1: 16, 2: 48}[r]
            for i, ch in enumerate(row):
                ch = ch.upper() if kb["shift"] else ch
                cap(x + 32 * i, x + 32 * i + 32, y + kh * r, ch, ch)
        cap(0, 48, y + kh * 2, "⇧", "shift", ACC if kb["shift"] else LINE)
        cap(272, 320, y + kh * 2, "Del", "del", LINE, 14)
        yb = y + kh * 3
        cap(0, 56, yb, "123" if kb["mode"] == "abc" else "abc", "mode", LINE, 14)
        cap(56, 88, yb, ",", ","); cap(88, 208, yb, "space", " ", size=13); cap(208, 240, yb, ".", ".")
        cap(240, 320, yb, action, "done", ACC, 16)

    # ---------- actions ----------
    def close_chat(self):
        if self.kb:
            self.kb = None
        else:
            self.chat, self.tab, self.msgs = None, self.back, []

    def send(self, text):
        self.scroll = 0
        ok = self.ask("send", chat=self.chat, text=text) is not None
        self.refresh()
        return ok

    def advert(self):
        if self.ask("advert") is not None:
            self.say("Advert sent")

    def rename(self, name):
        ok = self.ask("rename", name=name) is not None; self.refresh(); return ok

    def add_channel(self, name):
        r = self.ask("add_channel", name=name)
        if r is None:
            return False
        self.refresh(); self.kb = None; self.open(f"c{r['i']}")

    def remove_channel(self):
        i = int(self.chat[1:])
        def go():
            self.ask("del_channel", i=i); self.chat, self.tab = None, "channels"; self.refresh()
        self.confirm = (f"Remove {self.title_of(self.chat)} and its messages?", go)

    def set_pos(self):
        def go():
            if self.ask("setpos", lat=self.map.lat, lon=self.map.lon) is not None:
                self.refresh(); self.say("Position saved on this Pi")
        self.confirm = ("Set your position to the middle of the map?", go)

    def go_me(self):
        if self.st["lat"] or self.st["lon"]:
            self.map.lat, self.map.lon, self.map.z = self.st["lat"], self.st["lon"], max(self.map.z, 10)
        else:
            self.say("Centre the map on you, tap I'm here")

    def leave(self, where):
        if self.tab == "map":
            self.map.save()
        self.exit = where

    # ---------- input ----------
    def is_key(self, x, y):
        return bool(self.kb) and not self.confirm and y >= H - 246

    def gesture(self, g):
        kind, x0, y0, x1, y1 = g
        self.toast = ("", 0)
        if kind == "drag" and self.st and not self.confirm:
            if self.chat and y0 < (H - 246 if self.kb else H - 54):
                self.scroll = max(0, min(self.max_scroll, self.scroll + int(y1 - y0))); return
            if not self.chat and not self.kb and y0 > TOP and x0 > SIDE:
                if self.tab == "map":
                    self.map.move(x0 - x1, y0 - y1)
                    return
                if self.tab in ("chats", "contacts", "channels"):
                    self.turn(1 if y1 < y0 else -1)
                    return
        for box, fn in self.hits:
            if box[0] <= x0 <= box[2] and box[1] <= y0 <= box[3]:
                fn(); return

    def run(self):
        """Returns 'meshtastic' or 'off'."""
        due = 0
        while not self.exit:
            if time.monotonic() >= due:
                self.refresh(); due = time.monotonic() + 2
            self.scr.show(self.render())
            g = self.scr.gesture(max(0.05, due - time.monotonic()), self.is_key)
            if g:
                self.gesture(g)
        return self.exit
