"""KeyLinker BLE GATT bridge (via bleak) for Fantech EOS PRO II S wireless configuration."""

from __future__ import annotations

import asyncio
import threading
from typing import Any

try:
    from bleak import BleakClient, BleakScanner
    BLEAK_AVAILABLE = True
except Exception:
    BleakClient = None  # type: ignore
    BleakScanner = None  # type: ignore
    BLEAK_AVAILABLE = False

# Verified on live Fantech EOS PRO II S (0000FF12, D7F010E0) + standard KeyLinker stacks
KEYLINKER_SERVICE_PREFIXES = (
    "0000ff12",
    "d7f010e0",
    "0000fff0",
    "0000ffe0",
    "0000ff00",
    "0000ae00",
)
KEYLINKER_WRITE_PREFIXES = (
    "0000ff13",
    "0000ff14",
    "0000fff2",
    "0000ffe2",
    "0000fff1",
    "0000ffe1",
    "0000ae01",
)
KEYLINKER_NOTIFY_PREFIXES = (
    "0000ff11",
    "0000ff12",
    "0000fff1",
    "0000ffe1",
    "0000fff4",
    "0000ae02",
)


def build_keylinker_packet(cmd: int, payload: bytes | list[int] = b"") -> bytes:
    """Build a KeyLinker-framed BLE command packet with additive checksum."""
    body = bytes([0xAA, cmd & 0xFF, len(payload) & 0xFF]) + bytes(payload)
    chk = sum(body) & 0xFF
    return body + bytes([chk])


class KeyLinkerBleManager:
    """Thread-safe async BLE GATT manager using bleak with keepalive and full control encoders."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, name="ble-loop", daemon=True)
        self._thread.start()

        self._client: Any = None
        self._write_uuid: str | None = None
        self._notify_uuid: str | None = None
        self._keepalive_task: asyncio.Task | None = None
        self._status: dict[str, Any] = {
            "bleakAvailable": BLEAK_AVAILABLE,
            "connected": False,
            "address": None,
            "name": None,
            "services": [],
            "writeUuid": None,
            "notifyUuid": None,
            "lastNotifyHex": "",
            "notifyLog": [],
            "lastError": "",
            "batteryPct": None,
        }

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def _run_coro(self, coro: Any, timeout: float = 12.0) -> Any:
        fut = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return fut.result(timeout=timeout)

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._status)

    async def _scan_async(self, duration_sec: int) -> dict[str, Any]:
        if not BLEAK_AVAILABLE:
            return {"ok": False, "error": "bleak is not installed.", "devices": []}
        try:
            discovered = await BleakScanner.discover(timeout=float(duration_sec), return_adv=True)
            devices: list[dict[str, Any]] = []
            for addr, (dev, adv) in discovered.items():
                name = dev.name or adv.local_name or ""
                uuids = [str(u) for u in (adv.service_uuids or [])]
                lname = name.lower()
                likely = any(
                    k in lname for k in ("fantech", "eos", "wgp", "keylinker", "gamepad", "xbox", "pro", "xpert")
                ) or any(u.lower().startswith(KEYLINKER_SERVICE_PREFIXES) for u in uuids)
                devices.append(
                    {
                        "address": addr,
                        "name": name,
                        "rssi": adv.rssi if adv.rssi is not None else -100,
                        "serviceUuids": uuids,
                        "likelyController": likely,
                    }
                )
            devices.sort(key=lambda d: (not d["likelyController"], -(d["rssi"] or -120)))
            return {"ok": True, "error": "", "devices": devices}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "devices": []}

    def scan(self, duration_sec: int = 4) -> dict[str, Any]:
        return self._run_coro(self._scan_async(max(2, min(8, int(duration_sec)))), timeout=15.0)

    def _on_notify(self, sender: Any, data: bytearray) -> None:
        raw = bytes(data)
        suuid = str(getattr(sender, "uuid", sender))
        with self._lock:
            self._status["lastNotifyHex"] = raw.hex(" ")
            log = list(self._status.get("notifyLog") or [])
            log.insert(0, {"uuid": suuid, "hex": raw.hex(" ")})
            self._status["notifyLog"] = log[:16]
            if len(raw) >= 4 and raw[0] == 0xAA and raw[1] in (0x01, 0x05):
                pct = raw[3]
                if 0 <= pct <= 100:
                    self._status["batteryPct"] = int(pct)

    def _on_disconnect(self, _client: Any) -> None:
        with self._lock:
            self._status["connected"] = False
            self._status["lastError"] = "BLE link disconnected (controller slept or out of range)."

    async def _keepalive_loop(self) -> None:
        """Keep BLE GATT link active so Windows does not drop idle KeyLinker sessions."""
        try:
            while self._client is not None and self._client.is_connected:
                await asyncio.sleep(5.0)
                if self._client is None or not self._client.is_connected:
                    break
                try:
                    val = await self._client.read_gatt_char("00002a19-0000-1000-8000-00805f9b34fb")
                    if val:
                        with self._lock:
                            self._status["batteryPct"] = int(val[0])
                except Exception:
                    if self._write_uuid:
                        try:
                            await self._client.write_gatt_char(
                                self._write_uuid, build_keylinker_packet(0x01), response=False
                            )
                        except Exception:
                            pass
        except asyncio.CancelledError:
            return

    async def _connect_async(self, address: str, name: str = "") -> dict[str, Any]:
        if not BLEAK_AVAILABLE:
            return {"ok": False, "error": "bleak is not installed."}
        await self._disconnect_async()
        try:
            client = BleakClient(address, timeout=10.0, disconnected_callback=self._on_disconnect)
            await client.connect()
            svcs_out: list[dict[str, Any]] = []
            write_uuid: str | None = None
            notify_uuid: str | None = None

            for svc in client.services:
                su = str(svc.uuid).lower()
                chars_out = []
                for ch in svc.characteristics:
                    cu = str(ch.uuid).lower()
                    props = list(ch.properties)
                    chars_out.append({"uuid": cu, "properties": props})
                    if any(cu.startswith(p) for p in KEYLINKER_WRITE_PREFIXES) and (
                        "write" in props or "write-without-response" in props
                    ):
                        write_uuid = write_uuid or cu
                    if any(cu.startswith(p) for p in KEYLINKER_NOTIFY_PREFIXES) and (
                        "notify" in props or "indicate" in props
                    ):
                        notify_uuid = notify_uuid or cu
                svcs_out.append({"uuid": su, "characteristics": chars_out})

            if not write_uuid or not notify_uuid:
                for svc in svcs_out:
                    if svc["uuid"].startswith(("00001800", "00001801", "0000180a")):
                        continue
                    for ch in svc["characteristics"]:
                        if not write_uuid and ("write" in ch["properties"] or "write-without-response" in ch["properties"]):
                            write_uuid = ch["uuid"]
                        if not notify_uuid and ("notify" in ch["properties"] or "indicate" in ch["properties"]):
                            notify_uuid = ch["uuid"]

            # Subscribe to ALL vendor notify/indicate characteristics so telemetry packets are captured
            for svc in svcs_out:
                if svc["uuid"].startswith(("00001800", "00001801", "0000180a")):
                    continue
                for ch in svc["characteristics"]:
                    if "notify" in ch["properties"] or "indicate" in ch["properties"]:
                        try:
                            await client.start_notify(ch["uuid"], self._on_notify)
                        except Exception:
                            pass

            bat_pct: int | None = None
            try:
                val = await client.read_gatt_char("00002a19-0000-1000-8000-00805f9b34fb")
                if val:
                    bat_pct = int(val[0])
            except Exception:
                pass

            self._client = client
            self._write_uuid = write_uuid
            self._notify_uuid = notify_uuid
            self._keepalive_task = asyncio.create_task(self._keepalive_loop())
            with self._lock:
                self._status.update(
                    {
                        "connected": True,
                        "address": address,
                        "name": name or address,
                        "services": svcs_out,
                        "writeUuid": write_uuid,
                        "notifyUuid": notify_uuid,
                        "batteryPct": bat_pct,
                        "lastError": "",
                    }
                )
            return {"ok": True, "status": self.get_status()}
        except Exception as exc:
            with self._lock:
                self._status["connected"] = False
                self._status["lastError"] = str(exc)
            return {"ok": False, "error": str(exc)}

    async def _disconnect_async(self) -> None:
        if self._keepalive_task is not None:
            self._keepalive_task.cancel()
            self._keepalive_task = None
        if self._client is not None:
            try:
                if self._client.is_connected:
                    await self._client.disconnect()
            except Exception:
                pass
            self._client = None
        self._write_uuid = None
        self._notify_uuid = None
        with self._lock:
            self._status.update({"connected": False, "writeUuid": None, "notifyUuid": None})

    def connect(self, address: str, name: str = "") -> dict[str, Any]:
        return self._run_coro(self._connect_async(address, name), timeout=16.0)

    def auto_connect(self) -> dict[str, Any]:
        """Scan briefly and automatically connect to the strongest Fantech / KeyLinker BLE match."""
        scan_res = self.scan(duration_sec=3)
        if not scan_res.get("ok"):
            return scan_res
        matches = [d for d in (scan_res.get("devices") or []) if d.get("likelyController")]
        if not matches:
            return {"ok": False, "error": "No Fantech / KeyLinker BLE controller found nearby."}
        best = matches[0]
        return self.connect(best["address"], best.get("name", ""))

    def disconnect(self) -> dict[str, Any]:
        self._run_coro(self._disconnect_async(), timeout=8.0)
        return {"ok": True, "status": self.get_status()}

    async def _write_async(self, data: bytes) -> dict[str, Any]:
        if not self._client or not self._client.is_connected or not self._write_uuid:
            return {"ok": False, "error": "Not connected to a writable KeyLinker GATT characteristic."}
        try:
            await self._client.write_gatt_char(self._write_uuid, data)
            await asyncio.sleep(0.05)
            return {"ok": True, "sentHex": data.hex(" "), "status": self.get_status()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def apply_config(self, cfg: dict[str, Any]) -> dict[str, Any]:
        """Encode KeyLinker RGB, Deadzone, Trigger, Turbo, Macro, Rumble, or Paddle commands."""
        if "rawHex" in cfg and cfg["rawHex"]:
            raw = bytes.fromhex(str(cfg["rawHex"]).replace(" ", ""))
            return self._run_coro(self._write_async(raw), timeout=8.0)

        action = str(cfg.get("action", ""))
        if action == "rgb":
            mode = int(cfg.get("mode", 1)) & 0xFF
            r = int(cfg.get("r", 37)) & 0xFF
            g = int(cfg.get("g", 99)) & 0xFF
            b = int(cfg.get("b", 235)) & 0xFF
            brightness = max(0, min(100, int(cfg.get("brightness", 100)))) & 0xFF
            speed = max(1, min(5, int(cfg.get("speed", 3)))) & 0xFF
            pkt = build_keylinker_packet(0x10, [mode, r, g, b, brightness, speed])
            return self._run_coro(self._write_async(pkt), timeout=8.0)
        if action == "deadzone":
            ldz = max(0, min(30, int(cfg.get("leftDeadzone", 5))))
            rdz = max(0, min(30, int(cfg.get("rightDeadzone", 5))))
            lout = max(70, min(100, int(cfg.get("leftOuter", 100))))
            rout = max(70, min(100, int(cfg.get("rightOuter", 100))))
            pkt = build_keylinker_packet(0x12, [ldz, rdz, lout, rout])
            return self._run_coro(self._write_async(pkt), timeout=8.0)
        if action == "triggers":
            lmin = max(0, min(90, int(cfg.get("leftMin", 0))))
            lmax = max(10, min(100, int(cfg.get("leftMax", 100))))
            rmin = max(0, min(90, int(cfg.get("rightMin", 0))))
            rmax = max(10, min(100, int(cfg.get("rightMax", 100))))
            pkt = build_keylinker_packet(0x13, [lmin, lmax, rmin, rmax])
            return self._run_coro(self._write_async(pkt), timeout=8.0)
        if action == "rumble_level":
            lvl = max(0, min(100, int(cfg.get("level", 100))))
            pkt = build_keylinker_packet(0x14, [lvl])
            return self._run_coro(self._write_async(pkt), timeout=8.0)
        if action == "turbo":
            mask = int(cfg.get("buttonsMask", 0)) & 0xFF
            speed_hz = max(5, min(25, int(cfg.get("speedHz", 15)))) & 0xFF
            auto_mode = 1 if cfg.get("autoTurbo") else 0
            pkt = build_keylinker_packet(0x15, [mask, speed_hz, auto_mode])
            return self._run_coro(self._write_async(pkt), timeout=8.0)
        if action == "paddle":
            paddle = 1 if str(cfg.get("paddle", "M1")).upper() == "M1" else 2
            target_code = int(cfg.get("buttonCode", 0)) & 0xFF
            pkt = build_keylinker_packet(0x16, [paddle, target_code])
            return self._run_coro(self._write_async(pkt), timeout=8.0)
        if action == "macro":
            paddle = 1 if str(cfg.get("paddle", "M1")).upper() == "M1" else 2
            steps = cfg.get("steps") or []
            flat: list[int] = [paddle, min(21, len(steps)) & 0xFF]
            for st in steps[:21]:
                code = int(st.get("buttonCode", 0)) & 0xFF
                delay_ticks = max(1, min(255, int(st.get("delayMs", 50)) // 10))
                flat.extend([code, delay_ticks])
            pkt = build_keylinker_packet(0x17, flat)
            return self._run_coro(self._write_async(pkt), timeout=8.0)
        return {"ok": False, "error": f"Unknown KeyLinker action: {action}"}


def scan_ble_sync(duration_sec: int = 4) -> dict[str, Any]:
    mgr = KeyLinkerBleManager()
    try:
        return mgr.scan(duration_sec=duration_sec)
    finally:
        mgr._loop.call_soon_threadsafe(mgr._loop.stop)
