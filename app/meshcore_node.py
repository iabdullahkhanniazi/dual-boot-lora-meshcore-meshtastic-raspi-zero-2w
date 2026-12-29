#!/usr/bin/env python3
"""MeshCore chat node on a Ra-02 (SX1278). The MeshCore phone app connects over TCP."""
import asyncio, json, logging, os, signal
from pathlib import Path

import ui_api
from openhop_core import LocalIdentity
from openhop_core.companion.companion_radio import CompanionRadio
from openhop_core.companion.constants import DEFAULT_PUBLIC_CHANNEL_SECRET
from openhop_core.companion.frame_server.server import CompanionFrameServer
from openhop_core.companion.models import Channel

CONF = Path(os.environ.get("MESHCORE_CONF", "/etc/meshcore-node.json"))
DATA = Path(os.environ.get("STATE_DIRECTORY", "/var/lib/meshcore"))
RUN = Path(os.environ.get("RUNTIME_DIRECTORY", "/run/meshcore"))
log = logging.getLogger("meshcore-node")
RADIO_PREFS = ("frequency_hz", "bandwidth_hz", "spreading_factor", "coding_rate", "tx_power_dbm")
PREFS = RADIO_PREFS + ("node_name", "latitude", "longitude", "advert_loc_policy", "multi_acks",
                       "manual_add_contacts", "autoadd_config", "autoadd_max_hops", "path_hash_mode")


def write(path, data, mode=0o600):
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "wb") as f:
        f.write(data); f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)


def load_identity():
    key = DATA / "identity.key"
    if not key.exists():
        while True:                         # MeshCore reserves keys starting 00 and FF
            seed = os.urandom(32)
            if LocalIdentity(seed).get_public_key()[0] not in (0x00, 0xFF):
                break
        write(key, seed)
    seed = key.read_bytes()
    if len(seed) not in (32, 64):
        raise SystemExit(f"{key} is damaged; restore it from a backup")
    return LocalIdentity(seed)


class Node(CompanionRadio):
    saved = None

    def snapshot(self):
        return json.dumps({
            "prefs": {k: getattr(self.prefs, k) for k in PREFS},
            "contacts": self.contacts.to_dicts(),
            "channels": [[i, c.name, bytes(c.secret).hex()] for i in range(self.channels.max_channels)
                         if (c := self.channels.get(i)) is not None],
        }, sort_keys=True)

    def save(self):
        if self.saved is None:              # not restored yet: never overwrite good data
            return
        data = self.snapshot()
        if data != self.saved:
            write(DATA / "state.json", data.encode()); self.saved = data

    def _save_prefs(self):
        self.save()

    def restore(self, state):
        for k, v in state.get("prefs", {}).items():
            if k in PREFS:
                setattr(self.prefs, k, v)
        self.contacts.load_from_dicts(state.get("contacts", []))
        channels = state.get("channels", [[0, "Public", DEFAULT_PUBLIC_CHANNEL_SECRET.hex()]])
        for i, name, secret in channels:
            self.channels.set(i, Channel(name=name, secret=bytes.fromhex(secret)))
        self.saved = ""
        self.save()


class Server(CompanionFrameServer):
    async def _persist_contact(self, contact):
        self.bridge.save()

    async def _save_contacts(self):
        self.bridge.save()

    async def _save_channels(self):
        self.bridge.save()


def make_radio(cfg):
    from openhop_core.hardware.sx1276_wrapper import SX1276Radio
    return SX1276Radio(**cfg)


async def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    conf = json.loads(CONF.read_text())
    path = DATA / "state.json"
    state = json.loads(path.read_text()) if path.exists() else {}   # damaged file: stop, don't wipe
    p = state.get("prefs", {})
    r = conf["radio"]
    sf = p.get("spreading_factor", r["spreading_factor"])
    radio = make_radio(dict(
        conf["pins"], frequency=p.get("frequency_hz", r["frequency"]),
        bandwidth=p.get("bandwidth_hz", r["bandwidth"]), spreading_factor=sf,
        coding_rate=p.get("coding_rate", r["coding_rate"]),
        tx_power=p.get("tx_power_dbm", r["tx_power"]),
        preamble_length=32 if sf <= 8 else 16))
    node = Node(radio, load_identity(), node_name=p.get("node_name", conf["name"]), radio_config={
        "frequency": radio.frequency, "bandwidth": radio.bandwidth,
        "spreading_factor": radio.spreading_factor, "coding_rate": radio.coding_rate,
        "tx_power": radio.tx_power})
    node.restore(state)
    server = Server(node, node.get_public_key()[:1].hex(), port=conf["port"],
                    bind_address=conf["bind"], device_model="Pi Zero 2 W Ra-02",
                    client_idle_timeout_sec=None)
    api = ui_api.UiApi(node, ui_api.History(DATA / "messages.db"), lambda: server._client_writer is not None)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for s in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(s, stop.set)
    if not radio.begin():
        raise SystemExit("Ra-02 did not start")
    try:
        await node.start()
        await server.start()
        await api.start(str(RUN / "ui.sock"))
        log.info("MeshCore ready: %s on %.3f MHz, app port %d", node.prefs.node_name,
                 node.prefs.frequency_hz / 1e6, conf["port"])
        while not stop.is_set():
            if not node.is_running or node._dispatcher_task.done():
                raise SystemExit("MeshCore radio loop stopped")
            q = node.prefs
            write(RUN / "status.json", json.dumps({
                "name": q.node_name, "freq": q.frequency_hz, "bw": q.bandwidth_hz,
                "sf": q.spreading_factor, "contacts": len(node.contacts.to_dicts()),
                "client": server._client_writer is not None, "port": conf["port"]}).encode(), 0o644)
            node.save()
            try:
                await asyncio.wait_for(stop.wait(), 5)
            except asyncio.TimeoutError:
                pass
    finally:
        node.save()
        await api.stop()
        await server.stop()
        await node.stop()
        radio.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
