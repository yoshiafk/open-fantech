"""End-to-end verification tests for OpenFantech (EOS PRO II S, Crypto WGC3, Luminous C30)."""

from __future__ import annotations

import json
import sys
import threading
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.camera_bridge import CameraBridge
from backend.device_discovery import inspect_windows_hardware
from backend.device_registry import build_hub_summary, get_registered_devices
from backend.gamepad_hid_bridge import GamepadHidBridge, parse_switch_report_30, parse_switch_report_3f
from backend.keylinker_ble import KeyLinkerBleManager, build_keylinker_packet
from backend.mouse_bridge import (
    MouseBridge,
    build_compx_packet,
    dpi_to_reg,
    parse_compx_battery,
    parse_wgc3_eeprom,
    reg_to_dpi,
)
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from backend.server import start_server
from backend.xinput_bridge import XInputBridge
from ui.main_window import MainWindow, _build_tray_icon
from ui.theme import DARK_PALETTE, LIGHT_PALETTE, CollapsibleSection, StateDiff, contrast_text_for, is_dark_theme
from ui.widgets import (
    CameraPreviewWidget,
    CircularityPlotWidget,
    ControllerCanvasWidget,
    DeviceHubCardWidget,
    GyroAttitudeWidget,
    MicLevelMeterWidget,
    MouseCanvasWidget,
    PollingSparklineWidget,
)


class ControlCenterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.bridge = XInputBridge()
        cls.gamepad_hid = GamepadHidBridge()
        cls.gamepad_ble = KeyLinkerBleManager()
        cls.mouse_bridge = MouseBridge()
        cls.camera_bridge = CameraBridge(captures_dir=ROOT / "captures")

        cls.bridge.start()
        cls.gamepad_hid.start()
        cls.mouse_bridge.start()
        cls.camera_bridge.start()
        time.sleep(1.0)

        cls.server, cls.port = start_server(
            ROOT / "frontend",
            cls.bridge,
            port=0,
            gamepad_hid=cls.gamepad_hid,
            gamepad_ble=cls.gamepad_ble,
            mouse_bridge=cls.mouse_bridge,
            camera_bridge=cls.camera_bridge,
        )
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.bridge.stop()
        cls.gamepad_hid.stop()
        cls.mouse_bridge.stop()
        cls.camera_bridge.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def test_hardware_discovery(self) -> None:
        hw = inspect_windows_hardware()
        self.assertIn("devices", hw)
        self.assertNotIn("error", hw, f"PnP discovery returned error: {hw}")
        self.assertTrue(hw["mouseHardware"]["wgc3Detected"], f"Expected Crypto WGC3 in PnP: {hw}")
        self.assertIn("cameraHardware", hw)
        self.assertTrue(hw["cameraHardware"]["c30Detected"], f"Expected Luminous C30 in PnP: {hw}")

    def test_device_registry(self) -> None:
        devs = get_registered_devices()
        ids = [d.id for d in devs]
        self.assertEqual(ids, ["eos_pro_ii_s", "crypto_wgc3", "luminous_c30"])
        for dev in devs:
            self.assertTrue(dev.connect_hint, f"Missing connect_hint on {dev.id}")
        hub = build_hub_summary(
            hardware={"cameraHardware": {"c30Detected": True}},
            camera=self.camera_bridge.get_snapshot(),
        )
        self.assertEqual(hub["totalCount"], 3)
        self.assertGreaterEqual(hub["connectedCount"], 1)

    def test_theme_tokens_and_no_em_dashes(self) -> None:
        self.assertEqual(LIGHT_PALETTE["accent"], "#2B594B")
        self.assertEqual(DARK_PALETTE["accent"], "#2F6B59")
        self.assertEqual(contrast_text_for("#FFFFFF"), "#1C1B18")
        self.assertEqual(contrast_text_for("#1C1B18"), "#FFFFFF")

        targets = [
            ROOT / "README.md",
            ROOT / "DESIGN.md",
            ROOT / "install_shortcuts.py",
            ROOT / "backend" / "device_registry.py",
            ROOT / "backend" / "device_discovery.py",
            *(ROOT / "ui").glob("*.py"),
            *(ROOT / "frontend").glob("*"),
        ]
        offenders = [str(p.relative_to(ROOT)) for p in targets if "\u2014" in p.read_text(encoding="utf-8")]
        self.assertEqual(offenders, [], f"Found forbidden em dashes in: {offenders}")

    def test_camera_bridge_uvc(self) -> None:
        res = self.camera_bridge.refresh_uvc_state()
        self.assertTrue(res.get("ok"), f"Expected DirectShow UVC access on Luminous C30: {res}")
        snap = self.camera_bridge.get_snapshot()
        self.assertTrue(snap["connected"])
        controls = {c["key"]: c for c in snap["uvcControls"]}
        self.assertIn("brightness", controls)
        self.assertIn("whiteBalance", controls)
        orig = controls["brightness"]
        test_val = orig["default"] if orig["value"] != orig["default"] else min(orig["max"], orig["value"] + 1)
        wres = self.camera_bridge.set_uvc_control("brightness", value=test_val, auto=False)
        self.assertTrue(wres.get("ok"), f"UVC write failed: {wres}")
        # Restore original brightness value
        rres = self.camera_bridge.set_uvc_control("brightness", value=orig["value"], auto=orig["auto"])
        self.assertTrue(rres.get("ok"))

    def test_xinput_snapshot(self) -> None:
        snap = self.bridge.get_snapshot()
        self.assertIn("dll", snap)
        self.assertIn("polling", snap)
        self.assertTrue(snap["guideSupported"])
        if snap["connected"]:
            self.assertIsNotNone(snap["state"])
            self.assertIn("leftStick", snap["state"])
            self.assertIn("rightStick", snap["state"])
            self.assertIn("triggers", snap["state"])

    def test_wgc3_live_compx_and_protocol_helpers(self) -> None:
        # Verify CompX packet checksum & battery decode against real capture
        pkt = build_compx_packet(0x04)
        self.assertEqual(len(pkt), 17)
        self.assertEqual(sum(pkt) & 0xFF, 0x55)

        bat = parse_compx_battery(bytes.fromhex("08 04 00 00 00 02 50 00 0f b0 00 00 00 00 00 00 38"))
        self.assertIsNotNone(bat)
        self.assertEqual(bat["pct"], 80)
        self.assertEqual(bat["voltageMv"], 4016)
        self.assertFalse(bat["charging"])

        # Verify PAW3325 DPI scaling roundtrip
        for reg, expected in ((0x08, 800), (0x12, 1600), (0x2B, 3800), (0x37, 4800), (0x49, 6400), (0x73, 10000)):
            self.assertEqual(reg_to_dpi(reg), expected)
            self.assertEqual(dpi_to_reg(expected), reg)

        # Verify live WGC3 read from hardware
        snap = self.mouse_bridge.get_snapshot()
        self.assertTrue(snap["connected"], f"Expected live WGC3 CompX connection: {snap}")
        self.assertIn("pct", snap["battery"])
        self.assertGreaterEqual(snap["config"].get("stageCount", 0), 1)

    def test_wgc3_eeprom_parser(self) -> None:
        mem = bytearray(0xA0)
        mem[0x00] = 0x01  # 1000Hz
        mem[0x02] = 0x05  # 5 stages
        mem[0x04] = 0x02  # active stage 3
        mem[0x0C] = 0x08  # stage 1 = 800 DPI
        mem[0x2C:0x2F] = b"\xff\x00\x00"
        mem[0x4C] = 0x02
        mem[0x4E] = 0x80
        mem[0x50] = 0x03
        mem[0x52] = 0x01
        mem[0x60:0x63] = b"\x01\x01\x00"
        mem[0x90] = 0x08
        parsed = parse_wgc3_eeprom(bytes(mem))
        self.assertEqual(parsed["pollingHz"], 1000)
        self.assertEqual(parsed["stageCount"], 5)
        self.assertEqual(parsed["activeStage"], 2)
        self.assertEqual(parsed["stages"][0]["dpi"], 800)
        self.assertEqual(parsed["stages"][0]["color"], "#ff0000")
        self.assertEqual(parsed["rgb"]["mode"], 2)
        self.assertEqual(parsed["rgb"]["brightness"], 128)
        self.assertEqual(parsed["rgb"]["speed"], 3)
        self.assertTrue(parsed["rgb"]["wirelessEnabled"])
        self.assertEqual(parsed["debounceMs"], 8)
        self.assertEqual(parsed["buttons"][0]["actionId"], "left")

    def test_switch_pro_hid_and_keylinker_packet(self) -> None:
        rep = bytearray(64)
        rep[0] = 0x30
        rep[2] = 0x90  # battery nibble 9 (full + charging bit 0x10)
        rep[3] = 0x80  # RT (ZR)
        rep[4] = 0x20  # Capture / SHARE button
        rep[5] = 0x80  # LT (ZL)
        rep[6:12] = bytes([0x00, 0x08, 0x80, 0x00, 0x08, 0x80])  # centered sticks
        rep[17:19] = bytes([0x00, 0x10])  # +1g on Z
        rep[19:21] = bytes([0x64, 0x00])  # GX = 100 raw
        decoded = parse_switch_report_30(bytes(rep))
        self.assertIn("SHARE", decoded["buttons"])
        self.assertIn("LT", decoded["buttons"])
        self.assertIn("RT", decoded["buttons"])
        self.assertTrue(decoded["battery"]["charging"])
        self.assertIsNotNone(decoded["imu"])
        self.assertGreater(decoded["imu"]["gx"], 0)

        rep3f = bytearray(12)
        rep3f[0] = 0x3F
        rep3f[1] = 0xC0  # LT + RT
        rep3f[2] = 0x20  # SHARE
        rep3f[3] = 0x08  # neutral hat
        decoded3f = parse_switch_report_3f(bytes(rep3f))
        self.assertIn("LT", decoded3f["buttons"])
        self.assertIn("RT", decoded3f["buttons"])
        self.assertIn("SHARE", decoded3f["buttons"])

        kp = build_keylinker_packet(0x10, [1, 34, 211, 238, 100])
        self.assertEqual(kp[0], 0xAA)
        self.assertEqual(kp[-1], sum(kp[:-1]) & 0xFF)

    def test_http_endpoints_and_static_assets(self) -> None:
        for asset in ("/index.html", "/styles.css", "/app.js", "/favicon.ico", "/app.png"):
            with urllib.request.urlopen(f"{self.base_url}{asset}", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                body = resp.read()
                self.assertGreater(len(body), 100)

        with urllib.request.urlopen(f"{self.base_url}/api/status", timeout=15) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertIn("xinput", data)
            self.assertIn("hardware", data)
            self.assertIn("camera", data)
            self.assertIn("deviceHub", data)
            self.assertTrue(data["mouse"]["connected"])
            self.assertTrue(data["camera"]["connected"])
            self.assertEqual(data["profile"]["modelCode"], "WGP15V2S")
            self.assertEqual(data["mouseProfile"]["modelCode"], "WGC3")
            self.assertEqual(data["cameraProfile"]["modelCode"], "C30")

        with urllib.request.urlopen(f"{self.base_url}/api/camera/captures", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            cap = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(cap["ok"])
            self.assertIsInstance(cap["captures"], list)

    def test_sse_stream_and_apis(self) -> None:
        with urllib.request.urlopen(f"{self.base_url}/api/stream", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            line = resp.readline().decode("utf-8").strip()
            self.assertTrue(line.startswith("data: "), f"Unexpected SSE line: {line}")
            payload = json.loads(line[6:])
            self.assertIn("polling", payload)
            self.assertIn("mouse", payload)
            self.assertIn("gamepadHid", payload)
            self.assertIn("camera", payload)

        snap = self.bridge.get_snapshot()
        active_slot = snap["activeSlot"]
        endpoints = [
            ("/api/diagnostics/reset", {}),
            ("/api/gamepad/trigger-threshold", {"pct": 1}),
            ("/api/mouse/metrics/reset", {}),
            ("/api/mouse/cpi/reset", {}),
            ("/api/mouse/refresh", {}),
            ("/api/camera/refresh", {}),
        ]
        if snap["connected"]:
            endpoints.insert(0, ("/api/rumble", {"slot": active_slot, "left": 0, "right": 0, "durationMs": 0}))
        for ep, body in endpoints:
            req = urllib.request.Request(
                f"{self.base_url}{ep}",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                res = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(res["ok"], f"Endpoint {ep} failed: {res}")

    def test_native_ui_smoke(self) -> None:
        self.assertIn("accent", DARK_PALETTE)
        diff = StateDiff()
        self.assertTrue(diff.changed("k", 1))
        self.assertFalse(diff.changed("k", 1))

        qt_app = QApplication.instance() or QApplication([])
        icon = _build_tray_icon(ROOT / "assets" / "app.ico")
        self.assertFalse(icon.isNull())

        win = MainWindow(
            root_dir=ROOT,
            xinput_bridge=self.bridge,
            gamepad_hid=self.gamepad_hid,
            gamepad_ble=self.gamepad_ble,
            mouse_bridge=self.mouse_bridge,
            camera_bridge=self.camera_bridge,
            start_minimized=True,
            enable_tray=False,
        )
        try:
            # Verify lazy workspace loading and Washi & Moss Light default at startup
            self.assertEqual(list(win._pages.keys()), ["hub"])
            self.assertFalse(is_dark_theme())

            hub = build_hub_summary(
                xinput=self.bridge.get_snapshot(),
                gamepad_hid=self.gamepad_hid.get_snapshot(),
                gamepad_ble=self.gamepad_ble.get_status(),
                mouse=self.mouse_bridge.get_snapshot(),
                camera=self.camera_bridge.get_snapshot(),
            )
            win.page_hub.refresh(hub)
            win._open_device_workspace("eos_pro_ii_s")
            self.assertFalse(win.page_gp_mon.advanced_section.is_expanded())
            win.page_gp_mon.advanced_section.toggle_btn.click()
            self.assertTrue(win.page_gp_mon.advanced_section.is_expanded())
            win.page_gp_mon.advanced_section.toggle_btn.click()
            self.assertFalse(win.page_gp_mon.advanced_section.is_expanded())
            win.page_gp_mon.refresh(self.bridge.get_snapshot(), self.gamepad_hid.get_snapshot())
            win.page_gp_lab.refresh(self.bridge.get_snapshot(), self.gamepad_hid.get_snapshot())
            win.page_gp_ble.refresh(self.gamepad_ble.get_status())
            win._open_device_workspace("crypto_wgc3")
            self.assertFalse(win.page_mouse_mon.advanced_section.is_expanded())
            win.page_mouse_mon.refresh(self.mouse_bridge.get_snapshot())
            win.page_mouse_cfg.refresh(self.mouse_bridge.get_snapshot())
            win._open_device_workspace("luminous_c30")
            win.page_camera.refresh(self.camera_bridge.get_snapshot())
            win.switch_to_key("system")
            self.assertFalse(win.btn_back.isHidden())
            self.assertFalse(win.page_diag.advanced_section.is_expanded())
            win._toggle_sidebar()
            self.assertTrue(win._sidebar_collapsed)
            win._toggle_sidebar()
            self.assertFalse(win._sidebar_collapsed)
            win.switch_to_key("hub")
            self.assertTrue(win.btn_back.isHidden())
            win.toggle_theme()
            self.assertTrue(is_dark_theme())
            win.toggle_theme()
            self.assertFalse(is_dark_theme())

            # Exercise anti-aliased QPainter QPixmap rendering on custom hardware canvases
            hub_card = DeviceHubCardWidget(hub["devices"][2])
            hub_card.resize(360, 200)
            self.assertFalse(hub_card.grab().isNull())

            cam_prev = CameraPreviewWidget()
            cam_prev.resize(480, 320)
            img = QImage(320, 180, QImage.Format.Format_RGB32)
            img.fill(0x2563EB)
            cam_prev.set_frame(img)
            cam_prev.set_view_options(mirror=True, grid=True, zoom=1.2)
            cam_prev.set_hud(active=True, recording=True, res_text="1920×1080", fps=30.0)
            self.assertFalse(cam_prev.grab().isNull())

            mic_w = MicLevelMeterWidget()
            mic_w.resize(260, 28)
            mic_w.set_level(0.65)
            self.assertFalse(mic_w.grab().isNull())
            pad_w = ControllerCanvasWidget()
            pad_w.resize(620, 380)
            pad_w.set_telemetry(["A", "LEFT_THUMB", "LT"], 0.4, -0.3, 0.0, 0.0, 45.0, 0.0)
            self.assertFalse(pad_w.grab().isNull())

            mouse_w = MouseCanvasWidget()
            mouse_w.resize(340, 360)
            mouse_w.set_telemetry(["LMB", "FWD_X2"], "UP", "#3B82F6")
            self.assertFalse(mouse_w.grab().isNull())

            spark_w = PollingSparklineWidget()
            spark_w.resize(360, 82)
            spark_w.set_history([500.0, 998.0, 1000.0])
            self.assertFalse(spark_w.grab().isNull())

            gyro_w = GyroAttitudeWidget()
            gyro_w.resize(220, 160)
            gyro_w.set_attitude(12.5, -8.0, True)
            self.assertFalse(gyro_w.grab().isNull())

            circ_w = CircularityPlotWidget()
            circ_w.resize(280, 280)
            circ_w.set_data([0.98] * 72, 0.5, 0.5)
            self.assertFalse(circ_w.grab().isNull())

            qt_app.processEvents()
        finally:
            win.quit_app()
            qt_app.processEvents()


if __name__ == "__main__":
    unittest.main(verbosity=2)
