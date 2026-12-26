"""Local HTTP + SSE server for OpenFantech."""

from __future__ import annotations

import json
import mimetypes
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from backend.camera_bridge import CameraBridge
from backend.device_discovery import (
    CRYPTO_WGC3_PROFILE,
    EOS_PRO_II_S_PROFILE,
    LUMINOUS_C30_PROFILE,
    inspect_windows_hardware,
    scan_ble_advertisements,
)
from backend.device_registry import build_hub_summary
from backend.gamepad_hid_bridge import GamepadHidBridge
from backend.keylinker_ble import KeyLinkerBleManager
from backend.mouse_bridge import MouseBridge
from backend.xinput_bridge import XInputBridge


class AppContext:
    def __init__(
        self,
        frontend_dir: Path,
        bridge: XInputBridge,
        gamepad_hid: GamepadHidBridge | None = None,
        gamepad_ble: KeyLinkerBleManager | None = None,
        mouse_bridge: MouseBridge | None = None,
        camera_bridge: CameraBridge | None = None,
    ) -> None:
        self.frontend_dir = frontend_dir
        self.bridge = bridge
        self.gamepad_hid = gamepad_hid or GamepadHidBridge()
        self.gamepad_ble = gamepad_ble or KeyLinkerBleManager()
        self.mouse_bridge = mouse_bridge or MouseBridge()
        self.camera_bridge = camera_bridge or CameraBridge()
        self._hw_lock = threading.Lock()
        self._hw_cache: dict[str, Any] = {}
        self._hw_cached_at: float = 0.0
        self._sse_lock = threading.Lock()
        self._sse_clients = 0

    def enter_sse(self) -> None:
        with self._sse_lock:
            self._sse_clients += 1
            if self._sse_clients == 1:
                self.bridge.set_high_rate(True)
                self.mouse_bridge.set_raw_input_active(True)

    def leave_sse(self) -> None:
        with self._sse_lock:
            self._sse_clients = max(0, self._sse_clients - 1)
            if self._sse_clients == 0:
                self.bridge.set_high_rate(False)
                self.mouse_bridge.set_raw_input_active(False)

    def get_hardware(self, force: bool = False) -> dict[str, Any]:
        now = time.time()
        with self._hw_lock:
            if not force and self._hw_cache and (now - self._hw_cached_at) < 15.0:
                return self._hw_cache
        hw = inspect_windows_hardware()
        with self._hw_lock:
            self._hw_cache = hw
            self._hw_cached_at = now
        return hw

    def build_stream_payload(self) -> dict[str, Any]:
        xinput_snap = self.bridge.get_snapshot()
        hid_snap = self.gamepad_hid.get_snapshot()
        ble_snap = self.gamepad_ble.get_status()
        mouse_snap = self.mouse_bridge.get_snapshot()
        camera_snap = self.camera_bridge.get_snapshot()
        # Keep top-level XInput keys for backward compatibility + unified device blocks
        return {
            **xinput_snap,
            "gamepadHid": hid_snap,
            "gamepadBle": ble_snap,
            "mouse": mouse_snap,
            "camera": camera_snap,
        }


def make_handler(ctx: AppContext):
    class ControlCenterHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def handle(self) -> None:
            try:
                super().handle()
            except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, OSError):
                pass

        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, payload: Any, status: int = 200) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))

        def _serve_static(self, rel_path: str) -> None:
            clean = rel_path.lstrip("/") or "index.html"
            target = (ctx.frontend_dir / clean).resolve()
            if not str(target).startswith(str(ctx.frontend_dir.resolve())) or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND, "Not found")
                return
            mime, _ = mimetypes.guess_type(str(target))
            data = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", f"{mime or 'application/octet-stream'}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path

            if path == "/api/status":
                force = "refresh=1" in (parsed.query or "")
                hw = ctx.get_hardware(force=force)
                stream = ctx.build_stream_payload()
                x_snap = ctx.bridge.get_snapshot()
                hub = build_hub_summary(
                    hardware=hw,
                    xinput=x_snap,
                    gamepad_hid=stream["gamepadHid"],
                    gamepad_ble=stream["gamepadBle"],
                    mouse=stream["mouse"],
                    camera=stream["camera"],
                )
                self._send_json(
                    {
                        "xinput": x_snap,
                        "gamepadHid": stream["gamepadHid"],
                        "gamepadBle": stream["gamepadBle"],
                        "mouse": stream["mouse"],
                        "camera": stream["camera"],
                        "hardware": hw,
                        "deviceHub": hub,
                        "profile": EOS_PRO_II_S_PROFILE,
                        "mouseProfile": CRYPTO_WGC3_PROFILE,
                        "cameraProfile": LUMINOUS_C30_PROFILE,
                    }
                )
                return

            if path == "/api/camera/captures":
                self._send_json({"ok": True, "captures": ctx.camera_bridge.list_captures()})
                return

            if path == "/api/device-guide":
                self._send_json(EOS_PRO_II_S_PROFILE)
                return

            if path == "/api/stream":
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.end_headers()
                ctx.enter_sse()
                try:
                    while True:
                        payload = ctx.build_stream_payload()
                        chunk = f"data: {json.dumps(payload)}\n\n".encode("utf-8")
                        self.wfile.write(chunk)
                        self.wfile.flush()
                        time.sleep(0.016)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    return
                finally:
                    ctx.leave_sse()

            if path == "/favicon.ico":
                ico = ctx.frontend_dir.parent / "assets" / "app.ico"
                if ico.is_file():
                    data = ico.read_bytes()
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "image/x-icon")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return

            if path == "/app.png":
                png = ctx.frontend_dir.parent / "assets" / "app.png"
                if png.is_file():
                    data = png.read_bytes()
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return

            self._serve_static(path)

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            try:
                body = self._read_json()
            except Exception as exc:
                self._send_json({"ok": False, "error": f"Invalid JSON: {exc}"}, status=400)
                return

            if path == "/api/slot":
                slot = int(body.get("slot", 0))
                ctx.bridge.set_active_slot(slot)
                self._send_json({"ok": True, "activeSlot": slot})
                return

            if path == "/api/rumble":
                slot = int(body.get("slot", ctx.bridge.get_snapshot()["activeSlot"]))
                left = int(body.get("left", 0))
                right = int(body.get("right", 0))
                duration_ms = int(body.get("durationMs", 2500))
                ok = ctx.bridge.set_rumble(slot, left, right, duration_ms=duration_ms)
                self._send_json({"ok": ok, "slot": slot, "left": left, "right": right})
                return

            if path == "/api/rumble/preset":
                slot = int(body.get("slot", ctx.bridge.get_snapshot()["activeSlot"]))
                preset = str(body.get("preset", "stop"))
                ctx.bridge.trigger_preset(slot, preset)
                self._send_json({"ok": True, "slot": slot, "preset": preset})
                return

            if path == "/api/diagnostics/reset":
                slot = body.get("slot")
                ctx.bridge.reset_metrics(int(slot) if slot is not None else None)
                self._send_json({"ok": True})
                return

            if path == "/api/gamepad/trigger-threshold":
                if "pct" in body:
                    raw_th = max(1, round((float(body["pct"]) / 100.0) * 255.0))
                else:
                    raw_th = int(body.get("threshold", 2))
                applied = ctx.bridge.set_trigger_threshold(raw_th)
                self._send_json({"ok": True, "threshold": applied})
                return

            if path == "/api/ble/scan":
                dur = int(body.get("durationSec", 4))
                result = ctx.gamepad_ble.scan(duration_sec=dur)
                if not result.get("ok") and not result.get("devices"):
                    result = scan_ble_advertisements(duration_sec=dur)
                self._send_json(result)
                return

            if path == "/api/gamepad/ble/autoconnect":
                self._send_json(ctx.gamepad_ble.auto_connect())
                return

            if path == "/api/gamepad/ble/connect":
                addr = str(body.get("address", ""))
                name = str(body.get("name", ""))
                if not addr:
                    self._send_json({"ok": False, "error": "Missing BLE address"}, status=400)
                    return
                self._send_json(ctx.gamepad_ble.connect(addr, name))
                return

            if path == "/api/gamepad/ble/disconnect":
                self._send_json(ctx.gamepad_ble.disconnect())
                return

            if path == "/api/gamepad/keylinker/config":
                self._send_json(ctx.gamepad_ble.apply_config(body))
                return

            if path == "/api/mouse/metrics/reset":
                ctx.mouse_bridge.reset_metrics()
                self._send_json({"ok": True})
                return

            if path == "/api/mouse/cpi/reset":
                ctx.mouse_bridge.reset_cpi_counter()
                self._send_json({"ok": True})
                return

            if path == "/api/mouse/refresh":
                self._send_json(ctx.mouse_bridge.refresh_wgc3_state())
                return

            if path == "/api/mouse/config":
                self._send_json(ctx.mouse_bridge.apply_config(body))
                return

            if path == "/api/camera/refresh":
                self._send_json(ctx.camera_bridge.refresh_uvc_state())
                return

            if path == "/api/camera/uvc":
                key = str(body.get("key", ""))
                if not key:
                    self._send_json({"ok": False, "error": "Missing UVC control key"}, status=400)
                    return
                val = body.get("value")
                auto = body.get("auto")
                self._send_json(
                    ctx.camera_bridge.set_uvc_control(
                        key,
                        int(val) if val is not None else None,
                        bool(auto) if auto is not None else None,
                    )
                )
                return

            if path == "/api/camera/preset":
                preset_id = str(body.get("preset", "default"))
                self._send_json(ctx.camera_bridge.apply_preset(preset_id))
                return

            if path == "/api/camera/reset":
                self._send_json(ctx.camera_bridge.reset_defaults())
                return

            self.send_error(HTTPStatus.NOT_FOUND, "Unknown endpoint")

    return ControlCenterHandler


def start_server(
    frontend_dir: Path,
    bridge: XInputBridge,
    port: int = 0,
    gamepad_hid: GamepadHidBridge | None = None,
    gamepad_ble: KeyLinkerBleManager | None = None,
    mouse_bridge: MouseBridge | None = None,
    camera_bridge: CameraBridge | None = None,
) -> tuple[ThreadingHTTPServer, int]:
    ctx = AppContext(
        frontend_dir=frontend_dir,
        bridge=bridge,
        gamepad_hid=gamepad_hid,
        gamepad_ble=gamepad_ble,
        mouse_bridge=mouse_bridge,
        camera_bridge=camera_bridge,
    )
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(ctx))
    server.daemon_threads = True
    actual_port = server.server_address[1]
    return server, actual_port
