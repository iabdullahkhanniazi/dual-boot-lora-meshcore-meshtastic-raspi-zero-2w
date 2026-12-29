"""Message history and a small local API (Unix socket) for the LCD app."""
import asyncio, hashlib, json, logging, os, sqlite3, time

from openhop_core.companion.models import Channel

log = logging.getLogger("ui-api")
KEEP = 300            # messages kept per chat
MAX_BYTES = 120       # longest text the LCD app sends


def clean(text):
    return "".join(c if c.isprintable() else " " for c in text).strip()[:400]


class History:
    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS msgs(id INTEGER PRIMARY KEY, chat TEXT, who TEXT,
            text TEXT, ts INTEGER, t INTEGER, out INTEGER, status TEXT, unread INTEGER)""")
        self.db.execute("CREATE INDEX IF NOT EXISTS chat ON msgs(chat, id)")
        self.db.execute("UPDATE msgs SET status='failed' WHERE status='sending'")

    def add(self, chat, who, text, ts, out=False, status=""):
        cur = self.db.execute("INSERT INTO msgs(chat,who,text,ts,t,out,status,unread) VALUES(?,?,?,?,?,?,?,?)",
                              (chat, who, clean(text), ts, int(time.time()), int(out), status, int(not out)))
        self.db.execute("""DELETE FROM msgs WHERE chat=? AND id <=
            (SELECT id FROM msgs WHERE chat=? ORDER BY id DESC LIMIT 1 OFFSET ?)""", (chat, chat, KEEP))
        return cur.lastrowid

    def find_out(self, chat, ts, text):
        r = self.db.execute("SELECT id FROM msgs WHERE chat=? AND ts=? AND text=? AND out=1 ORDER BY id DESC",
                            (chat, ts, clean(text))).fetchone()
        return r[0] if r else None

    def status(self, mid, status):
        self.db.execute("UPDATE msgs SET status=? WHERE id=? AND status!='delivered'", (status, mid))

    def get_status(self, mid):
        r = self.db.execute("SELECT status FROM msgs WHERE id=?", (mid,)).fetchone()
        return r[0] if r else ""

    def messages(self, chat, n=60):
        rows = self.db.execute("SELECT id,who,text,t,out,status FROM msgs WHERE chat=? ORDER BY id DESC LIMIT ?",
                               (chat, n)).fetchall()
        return [dict(zip(("id", "who", "text", "t", "out", "status"), r)) for r in reversed(rows)]

    def chats(self):
        rows = self.db.execute("""SELECT m.chat, m.who, m.text, m.t, m.out,
            (SELECT COUNT(*) FROM msgs u WHERE u.chat=m.chat AND u.unread=1)
            FROM msgs m JOIN (SELECT MAX(id) i FROM msgs GROUP BY chat) x ON x.i=m.id
            ORDER BY m.id DESC""").fetchall()
        return [dict(zip(("chat", "who", "text", "t", "out", "unread"), r)) for r in rows]

    def read(self, chat):
        self.db.execute("UPDATE msgs SET unread=0 WHERE chat=? AND unread=1", (chat,))

    def drop(self, chat):
        self.db.execute("DELETE FROM msgs WHERE chat=?", (chat,))


class UiApi:
    RETRY_WAIT = 12

    def __init__(self, node, history, client_connected):
        self.node, self.h, self.client_connected = node, history, client_connected
        self.acks, self.tasks, self.srv = {}, set(), None
        node.on_message_event(self.on_dm)
        node.on_channel_message_event(self.on_channel)
        node.on_message_sent(self.on_sent)
        node.on_send_confirmed(self.on_ack)

    # ----- events from the radio (these also cover messages sent from the phone app) -----
    async def on_dm(self, e):
        c = self.node.get_contact_by_key(e.sender_key)
        self.h.add("p" + e.sender_key.hex(), c.name if c else e.sender_key.hex()[:8], e.text, e.timestamp)

    async def on_channel(self, e):
        text, who = e.text, e.sender_name or "?"
        if text.startswith(who + ": "):
            text = text[len(who) + 2:]
        self.h.add(f"c{e.channel_idx}", clean(who)[:32], text, e.timestamp)

    async def on_sent(self, e):
        chat = f"c{e.channel_idx}" if e.recipient_key is None else "p" + e.recipient_key.hex()
        mid = self.h.find_out(chat, e.timestamp, e.text)
        if mid is None:
            mid = self.h.add(chat, "", e.text, e.timestamp, out=True, status="sent")
        if e.expected_ack:
            self.acks[e.expected_ack] = mid
            while len(self.acks) > 200:
                self.acks.pop(next(iter(self.acks)))

    async def on_ack(self, crc, trip_ms=0):
        mid = self.acks.pop(crc, None)
        if mid is not None:
            self.h.status(mid, "delivered")

    # ----- requests from the LCD app -----
    async def _deliver(self, mid, chat, text, ts):
        try:
            if chat[0] == "c":
                ok = await self.node.send_channel_message(int(chat[1:]), text, timestamp=ts)
                self.h.status(mid, "sent" if ok else "failed")
                return
            key = bytes.fromhex(chat[1:])
            for attempt in range(3):
                if attempt == 2:                       # last try: flood instead of the known route
                    self.node.reset_path(key)
                r = await self.node.send_text_message(key, text, attempt=attempt, wait_for_ack=False, timestamp=ts)
                if r:
                    self.h.status(mid, "sent")
                for _ in range(self.RETRY_WAIT * 2):
                    if self.h.get_status(mid) == "delivered":
                        return
                    await asyncio.sleep(0.5)
            self.h.status(mid, "failed")
        except Exception:
            log.exception("sending failed")
            self.h.status(mid, "failed")

    def _spawn(self, coro):
        t = asyncio.create_task(coro)
        self.tasks.add(t); t.add_done_callback(self.tasks.discard)

    def _channels(self):
        return [{"i": i, "name": clean(c.name)} for i in range(self.node.channels.max_channels)
                if (c := self.node.channels.get(i)) is not None]

    async def handle(self, q):
        op, n = q["op"], self.node
        if op == "state":
            p = n.prefs
            contacts = [{"key": c.public_key_bytes.hex(), "name": clean(c.name) or c.public_key_bytes.hex()[:8],
                         "type": c.adv_type, "lat": c.gps_lat, "lon": c.gps_lon,
                         "seen": c.lastmod, "hops": c.out_path_len}
                        for c in n.contacts.get_all() if c.adv_type]
            return {"name": p.node_name, "freq": p.frequency_hz, "bw": p.bandwidth_hz, "sf": p.spreading_factor,
                    "cr": p.coding_rate, "power": p.tx_power_dbm, "lat": p.latitude, "lon": p.longitude,
                    "client": self.client_connected(), "contacts": contacts,
                    "channels": self._channels(), "chats": self.h.chats()}
        if op == "msgs":
            return {"msgs": self.h.messages(q["chat"])}
        if op == "read":
            self.h.read(q["chat"]); return {}
        if op == "send":
            chat, text = q["chat"], clean(q["text"])
            if not text or len(text.encode()) > MAX_BYTES:
                return {"error": "Message is empty or too long"}
            known = (n.channels.get(int(chat[1:])) if chat[0] == "c"
                     else n.get_contact_by_key(bytes.fromhex(chat[1:])))
            if known is None:
                return {"error": "No longer in your list"}
            ts = n.get_time()
            self._spawn(self._deliver(self.h.add(chat, "", text, ts, out=True, status="sending"), chat, text, ts))
            return {}
        if op == "advert":
            return {} if await n.advertise() else {"error": "Radio could not send"}
        if op == "rename":
            name = clean(q["name"]).encode()[:31].decode("utf-8", "ignore")
            if not name:
                return {"error": "Name is empty"}
            n.set_advert_name(name); n.save(); return {}
        if op == "setpos":                     # stored on this Pi only; not shared unless enabled in the app
            n.prefs.latitude, n.prefs.longitude = float(q["lat"]), float(q["lon"])
            n.save(); return {}
        if op == "add_channel":
            name = "#" + clean(q["name"]).lstrip("#").strip().lower()[:30]
            if len(name) < 2 or " " in name:
                return {"error": "Use one word"}
            if any(c["name"] == name for c in self._channels()):
                return {"error": "Already added"}
            for i in range(1, n.channels.max_channels):
                if n.channels.get(i) is None:
                    self.h.drop(f"c{i}")
                    n.channels.set(i, Channel(name=name, secret=hashlib.sha256(name.encode()).digest()[:16]))
                    n.save(); return {"i": i}
            return {"error": "Channel list is full"}
        if op == "del_channel":
            i = int(q["i"])
            if i == 0:
                return {"error": "Public can't be removed here"}
            n.channels.remove(i); self.h.drop(f"c{i}"); n.save(); return {}
        return {"error": "Unknown request"}

    async def _client(self, reader, writer):
        try:
            while line := await reader.readline():
                try:
                    r = await self.handle(json.loads(line))
                except Exception as e:
                    log.exception("request failed"); r = {"error": type(e).__name__}
                writer.write(json.dumps(r).encode() + b"\n")
                await writer.drain()
        except (ConnectionError, asyncio.CancelledError, ValueError):
            pass
        finally:
            writer.close()

    async def start(self, path):
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        old = os.umask(0o177)
        try:
            self.srv = await asyncio.start_unix_server(self._client, path)
        finally:
            os.umask(old)

    async def stop(self):
        if self.srv:
            self.srv.close()
        for t in list(self.tasks):
            t.cancel()
