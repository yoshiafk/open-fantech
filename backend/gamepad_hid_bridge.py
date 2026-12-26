"""Win32 HID reader for Switch Pro / DirectInput gamepads & 6-Axis IMU telemetry."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import math
import threading
import time
from typing import Any

setupapi = ctypes.WinDLL("setupapi")
hid = ctypes.WinDLL("hid")
kernel32 = ctypes.WinDLL("kernel32")

DIGCF_PRESENT = 0x02
DIGCF_DEVICEINTERFACE = 0x10
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x01
FILE_SHARE_WRITE = 0x02
OPEN_EXISTING = 0x03
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

SWITCH_VID = 0x057E
SWITCH_PRO_PID = 0x2009
XBOX_360_VID = 0x045E
XBOX_360_PID = 0x028E


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wt.DWORD),
        ("Data2", wt.WORD),
        ("Data3", wt.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("InterfaceClassGuid", GUID),
        ("Flags", wt.DWORD),
        ("Reserved", ctypes.POINTER(wt.ULONG)),
    ]


class HIDD_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("Size", wt.DWORD),
        ("VendorID", wt.USHORT),
        ("ProductID", wt.USHORT),
        ("VersionNumber", wt.USHORT),
    ]


class HIDP_CAPS(ctypes.Structure):
    _fields_ = [
        ("Usage", wt.USHORT),
        ("UsagePage", wt.USHORT),
        ("InputReportByteLength", wt.USHORT),
        ("OutputReportByteLength", wt.USHORT),
        ("FeatureReportByteLength", wt.USHORT),
        ("Reserved", wt.USHORT * 17),
        ("NumberLinkCollectionNodes", wt.USHORT),
        ("NumberInputButtonCaps", wt.USHORT),
        ("NumberInputValueCaps", wt.USHORT),
        ("NumberInputDataIndices", wt.USHORT),
        ("NumberOutputButtonCaps", wt.USHORT),
        ("NumberOutputValueCaps", wt.USHORT),
        ("NumberOutputDataIndices", wt.USHORT),
        ("NumberFeatureButtonCaps", wt.USHORT),
        ("NumberFeatureValueCaps", wt.USHORT),
        ("NumberFeatureDataIndices", wt.USHORT),
    ]


class HIDP_VALUE_CAPS(ctypes.Structure):
    _fields_ = [
        ("UsagePage", wt.USHORT),
        ("ReportID", wt.BYTE),
        ("IsAlias", wt.BOOLEAN),
        ("BitField", wt.USHORT),
        ("LinkCollection", wt.USHORT),
        ("LinkUsage", wt.USHORT),
        ("LinkUsagePage", wt.USHORT),
        ("IsRange", wt.BOOLEAN),
        ("IsStringRange", wt.BOOLEAN),
        ("IsDesignatorRange", wt.BOOLEAN),
        ("IsAbsolute", wt.BOOLEAN),
        ("HasNull", wt.BOOLEAN),
        ("Reserved", wt.BYTE),
        ("BitSize", wt.USHORT),
        ("ReportCount", wt.USHORT),
        ("Reserved2", wt.USHORT * 5),
        ("UnitsExp", wt.ULONG),
        ("Units", wt.ULONG),
        ("LogicalMin", ctypes.c_long),
        ("LogicalMax", ctypes.c_long),
        ("PhysicalMin", ctypes.c_long),
        ("PhysicalMax", ctypes.c_long),
        ("UsageMin", wt.USHORT),
        ("UsageMax", wt.USHORT),
        ("StringMin", wt.USHORT),
        ("StringMax", wt.USHORT),
        ("DesignatorMin", wt.USHORT),
        ("DesignatorMax", wt.USHORT),
        ("DataIndexMin", wt.USHORT),
        ("DataIndexMax", wt.USHORT),
    ]


hid.HidD_GetHidGuid.argtypes = [ctypes.POINTER(GUID)]
setupapi.SetupDiGetClassDevsW.restype = wt.HANDLE
setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(GUID), wt.LPCWSTR, wt.HWND, wt.DWORD]
setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
    wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(GUID), wt.DWORD, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA)
]
setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
    wt.HANDLE, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA), ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p
]
setupapi.SetupDiDestroyDeviceInfoList.argtypes = [wt.HANDLE]
kernel32.CreateFileW.restype = wt.HANDLE
kernel32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
kernel32.ReadFile.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
kernel32.WriteFile.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
kernel32.CloseHandle.argtypes = [wt.HANDLE]
hid.HidD_GetAttributes.argtypes = [wt.HANDLE, ctypes.POINTER(HIDD_ATTRIBUTES)]
hid.HidD_GetProductString.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.ULONG]
hid.HidD_GetPreparsedData.argtypes = [wt.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDP_CAPS)]
hid.HidP_GetUsages.argtypes = [
    ctypes.c_int, wt.USHORT, wt.USHORT, ctypes.POINTER(wt.USHORT),
    ctypes.POINTER(wt.ULONG), ctypes.c_void_p, ctypes.c_char_p, wt.ULONG
]
hid.HidP_GetValueCaps.argtypes = [
    ctypes.c_int, ctypes.POINTER(HIDP_VALUE_CAPS), ctypes.POINTER(wt.USHORT), ctypes.c_void_p
]
hid.HidP_GetUsageValue.argtypes = [
    ctypes.c_int, wt.USHORT, wt.USHORT, wt.USHORT,
    ctypes.POINTER(wt.ULONG), ctypes.c_void_p, ctypes.c_char_p, wt.ULONG
]


def _s16(b0: int, b1: int) -> int:
    val = b0 | (b1 << 8)
    return val - 65536 if val >= 32768 else val


def parse_switch_report_30(report: bytes) -> dict[str, Any]:
    """Decode a Nintendo Switch Pro Controller 0x30 full HID report (buttons, sticks, battery, 6-axis IMU)."""
    if len(report) < 25 or report[0] not in (0x30, 0x21):
        return {}

    bat_byte = report[2]
    bat_nibble = (bat_byte >> 4) & 0x0F
    charging = bool(bat_nibble & 0x01)
    bat_level = (bat_nibble >> 1) * 25  # 0, 25, 50, 75, 100 approx

    b3, b4, b5 = report[3], report[4], report[5]
    buttons: list[str] = []
    # Right Joy-Con / Pro face + RB/RT
    if b3 & 0x01:
        buttons.append("Y")
    if b3 & 0x02:
        buttons.append("X")
    if b3 & 0x04:
        buttons.append("B")
    if b3 & 0x08:
        buttons.append("A")
    if b3 & 0x40:
        buttons.append("RB")
    if b3 & 0x80:
        buttons.append("RT")
    # Shared
    if b4 & 0x01:
        buttons.append("BACK")
    if b4 & 0x02:
        buttons.append("START")
    if b4 & 0x04:
        buttons.append("RIGHT_THUMB")
    if b4 & 0x08:
        buttons.append("LEFT_THUMB")
    if b4 & 0x10:
        buttons.append("GUIDE")
    if b4 & 0x20:
        buttons.append("SHARE")
    # Left D-pad + LB/LT
    if b5 & 0x01:
        buttons.append("DPAD_DOWN")
    if b5 & 0x02:
        buttons.append("DPAD_UP")
    if b5 & 0x04:
        buttons.append("DPAD_RIGHT")
    if b5 & 0x08:
        buttons.append("DPAD_LEFT")
    if b5 & 0x40:
        buttons.append("LB")
    if b5 & 0x80:
        buttons.append("LT")

    # 12-bit packed sticks (bytes 6..11)
    lx_raw = report[6] | ((report[7] & 0x0F) << 8)
    ly_raw = (report[7] >> 4) | (report[8] << 4)
    rx_raw = report[9] | ((report[10] & 0x0F) << 8)
    ry_raw = (report[10] >> 4) | (report[11] << 4)

    lx_n = max(-1.0, min(1.0, (lx_raw - 2048) / 1600.0))
    ly_n = max(-1.0, min(1.0, (ly_raw - 2048) / 1600.0))
    rx_n = max(-1.0, min(1.0, (rx_raw - 2048) / 1600.0))
    ry_n = max(-1.0, min(1.0, (ry_raw - 2048) / 1600.0))

    imu = None
    if report[0] == 0x30 and len(report) >= 25:
        # First of 3 IMU samples at bytes 13..24 (ax, ay, az, gx, gy, gz)
        ax = _s16(report[13], report[14]) * 0.000244  # ~g
        ay = _s16(report[15], report[16]) * 0.000244
        az = _s16(report[17], report[18]) * 0.000244
        gx = _s16(report[19], report[20]) * 0.06103   # ~deg/s
        gy = _s16(report[21], report[22]) * 0.06103
        gz = _s16(report[23], report[24]) * 0.06103
        pitch = math.degrees(math.atan2(ax, math.hypot(ay, az) or 1e-6))
        roll = math.degrees(math.atan2(ay, math.hypot(ax, az) or 1e-6))
        imu = {
            "ax": round(ax, 3),
            "ay": round(ay, 3),
            "az": round(az, 3),
            "gx": round(gx, 2),
            "gy": round(gy, 2),
            "gz": round(gz, 2),
            "pitchDeg": round(pitch, 1),
            "rollDeg": round(roll, 1),
        }

    return {
        "mode": "switch_pro",
        "buttons": buttons,
        "leftStick": {
            "x": int(lx_n * 32767),
            "y": int(ly_n * 32767),
            "nx": round(lx_n, 4),
            "ny": round(ly_n, 4),
            "magnitude": round(min(1.5, math.hypot(lx_n, ly_n)), 4),
            "angleDeg": round((math.degrees(math.atan2(ly_n, lx_n)) + 360.0) % 360.0, 1) if (lx_n or ly_n) else 0.0,
        },
        "rightStick": {
            "x": int(rx_n * 32767),
            "y": int(ry_n * 32767),
            "nx": round(rx_n, 4),
            "ny": round(ry_n, 4),
            "magnitude": round(min(1.5, math.hypot(rx_n, ry_n)), 4),
            "angleDeg": round((math.degrees(math.atan2(ry_n, rx_n)) + 360.0) % 360.0, 1) if (rx_n or ry_n) else 0.0,
        },
        "triggers": {
            "lt": 255 if "LT" in buttons else 0,
            "rt": 255 if "RT" in buttons else 0,
            "ltPct": 100.0 if "LT" in buttons else 0.0,
            "rtPct": 100.0 if "RT" in buttons else 0.0,
        },
        "battery": {
            "pct": min(100, max(0, bat_level)),
            "charging": charging,
        },
        "imu": imu,
    }


def parse_switch_report_3f(report: bytes) -> dict[str, Any]:
    """Decode Nintendo Switch Pro 0x3F simple HID report."""
    if len(report) < 12 or report[0] != 0x3F:
        return {}
    b1, b2, hat = report[1], report[2], report[3] & 0x0F
    buttons: list[str] = []
    for mask, name in (
        (0x01, "B"), (0x02, "A"), (0x04, "Y"), (0x08, "X"),
        (0x10, "LB"), (0x20, "RB"), (0x40, "LT"), (0x80, "RT"),
    ):
        if b1 & mask:
            buttons.append(name)
    for mask, name in (
        (0x01, "BACK"), (0x02, "START"), (0x04, "LEFT_THUMB"), (0x08, "RIGHT_THUMB"),
        (0x10, "GUIDE"), (0x20, "SHARE"),
    ):
        if b2 & mask:
            buttons.append(name)
    if hat in (0, 1, 7):
        buttons.append("DPAD_UP")
    if hat in (1, 2, 3):
        buttons.append("DPAD_RIGHT")
    if hat in (3, 4, 5):
        buttons.append("DPAD_DOWN")
    if hat in (5, 6, 7):
        buttons.append("DPAD_LEFT")

    lx_n = max(-1.0, min(1.0, ((report[4] | (report[5] << 8)) - 32768) / 32768.0))
    ly_n = max(-1.0, min(1.0, (32768 - (report[6] | (report[7] << 8))) / 32768.0))
    rx_n = max(-1.0, min(1.0, ((report[8] | (report[9] << 8)) - 32768) / 32768.0))
    ry_n = max(-1.0, min(1.0, (32768 - (report[10] | (report[11] << 8))) / 32768.0))
    return {
        "mode": "switch_pro",
        "buttons": buttons,
        "leftStick": {
            "x": int(lx_n * 32767), "y": int(ly_n * 32767),
            "nx": round(lx_n, 4), "ny": round(ly_n, 4),
            "magnitude": round(min(1.5, math.hypot(lx_n, ly_n)), 4),
            "angleDeg": round((math.degrees(math.atan2(ly_n, lx_n)) + 360.0) % 360.0, 1) if (lx_n or ly_n) else 0.0,
        },
        "rightStick": {
            "x": int(rx_n * 32767), "y": int(ry_n * 32767),
            "nx": round(rx_n, 4), "ny": round(ry_n, 4),
            "magnitude": round(min(1.5, math.hypot(rx_n, ry_n)), 4),
            "angleDeg": round((math.degrees(math.atan2(ry_n, rx_n)) + 360.0) % 360.0, 1) if (rx_n or ry_n) else 0.0,
        },
        "triggers": {
            "lt": 255 if "LT" in buttons else 0, "rt": 255 if "RT" in buttons else 0,
            "ltPct": 100.0 if "LT" in buttons else 0.0, "rtPct": 100.0 if "RT" in buttons else 0.0,
        },
    }


def _enumerate_non_xinput_gamepads() -> list[dict[str, Any]]:
    guid = GUID()
    hid.HidD_GetHidGuid(ctypes.byref(guid))
    hdev = setupapi.SetupDiGetClassDevsW(ctypes.byref(guid), None, None, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE)
    if hdev == INVALID_HANDLE_VALUE:
        return []

    found: list[dict[str, Any]] = []
    try:
        idx = 0
        while True:
            did = SP_DEVICE_INTERFACE_DATA()
            did.cbSize = ctypes.sizeof(SP_DEVICE_INTERFACE_DATA)
            if not setupapi.SetupDiEnumDeviceInterfaces(hdev, None, ctypes.byref(guid), idx, ctypes.byref(did)):
                break
            idx += 1
            req = wt.DWORD(0)
            setupapi.SetupDiGetDeviceInterfaceDetailW(hdev, ctypes.byref(did), None, 0, ctypes.byref(req), None)
            if req.value == 0:
                continue
            buf = ctypes.create_string_buffer(req.value)
            ctypes.cast(buf, ctypes.POINTER(wt.DWORD))[0] = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            if not setupapi.SetupDiGetDeviceInterfaceDetailW(hdev, ctypes.byref(did), buf, req.value, None, None):
                continue
            path = ctypes.wstring_at(ctypes.addressof(buf) + 4)

            fh = kernel32.CreateFileW(path, 0, FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None)
            if fh == INVALID_HANDLE_VALUE:
                continue
            attr = HIDD_ATTRIBUTES(Size=ctypes.sizeof(HIDD_ATTRIBUTES))
            hid.HidD_GetAttributes(fh, ctypes.byref(attr))
            prod_buf = ctypes.create_unicode_buffer(128)
            hid.HidD_GetProductString(fh, prod_buf, 256)
            pp = ctypes.c_void_p()
            caps = HIDP_CAPS()
            if hid.HidD_GetPreparsedData(fh, ctypes.byref(pp)):
                hid.HidP_GetCaps(pp, ctypes.byref(caps))
                hid.HidD_FreePreparsedData(pp)
            kernel32.CloseHandle(fh)

            # Skip standard Xbox 360 XInput (handled by XInputBridge)
            if attr.VendorID == XBOX_360_VID and attr.ProductID == XBOX_360_PID:
                continue
            if caps.UsagePage == 0x0001 and caps.Usage in (0x0004, 0x0005):
                plower = path.lower()
                found.append(
                    {
                        "path": path,
                        "vid": attr.VendorID,
                        "pid": attr.ProductID,
                        "product": prod_buf.value or "HID Gamepad",
                        "inLen": caps.InputReportByteLength,
                        "outLen": caps.OutputReportByteLength,
                        "isSwitch": attr.VendorID == SWITCH_VID and attr.ProductID == SWITCH_PRO_PID,
                        "isBluetooth": "bthenum" in plower or "00001124" in plower,
                    }
                )
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(hdev)
    return found


class GamepadHidBridge:
    """Monitors Switch Pro / DirectInput HID gamepads when not in XInput mode."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._state: dict[str, Any] = {
            "connected": False,
            "mode": None,
            "product": "",
            "vid": None,
            "pid": None,
            "buttons": [],
            "imu": None,
            "battery": None,
            "rawHex": "",
            "lastPacketTs": 0.0,
        }

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="gamepad-hid", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)

    def get_snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._state)

    def _send_switch_subcmd(
        self, fh: wt.HANDLE, counter: int, subcmd: int, args: bytes = b"", out_len: int = 64
    ) -> None:
        pkt = bytearray(max(49, out_len))
        pkt[0] = 0x01
        pkt[1] = counter & 0x0F
        # Neutral rumble data (bytes 2..9)
        pkt[2:10] = bytes([0x00, 0x01, 0x40, 0x40, 0x00, 0x01, 0x40, 0x40])
        pkt[10] = subcmd & 0xFF
        for i, b in enumerate(args[:38]):
            pkt[11 + i] = b
        w = wt.DWORD(0)
        kernel32.WriteFile(fh, bytes(pkt), len(pkt), ctypes.byref(w), None)

    def _init_switch_device(self, fh: wt.HANDLE, is_bt: bool, out_len: int) -> int:
        cnt = 0
        if not is_bt:
            # Complete USB Switch Pro handshake (Handshake -> 3M Baud -> Handshake -> USB HID only)
            for sub in (bytes([0x80, 0x02]), bytes([0x80, 0x03]), bytes([0x80, 0x02]), bytes([0x80, 0x04])):
                pkt = sub + bytes(max(64, out_len) - len(sub))
                w = wt.DWORD(0)
                kernel32.WriteFile(fh, pkt, len(pkt), ctypes.byref(w), None)
                time.sleep(0.03)
        # Enable IMU (0x40=1) + Standard Full 60Hz Mode (0x03=0x30) + Player 1 LED (0x30=1)
        for sc, args in ((0x40, b"\x01"), (0x03, b"\x30"), (0x30, b"\x01")):
            self._send_switch_subcmd(fh, cnt, sc, args, out_len=out_len)
            cnt = (cnt + 1) & 0x0F
            time.sleep(0.035)
        return cnt

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            devices = _enumerate_non_xinput_gamepads()
            if not devices:
                with self._lock:
                    self._state["connected"] = False
                    self._state["mode"] = None
                self._stop_event.wait(1.0)
                continue

            dev = devices[0]
            fh = kernel32.CreateFileW(
                dev["path"],
                GENERIC_READ | GENERIC_WRITE,
                FILE_SHARE_READ | FILE_SHARE_WRITE,
                None,
                OPEN_EXISTING,
                0,
                None,
            )
            if fh == INVALID_HANDLE_VALUE:
                fh = kernel32.CreateFileW(
                    dev["path"], GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None
                )
            if fh == INVALID_HANDLE_VALUE:
                self._stop_event.wait(1.0)
                continue

            pp = ctypes.c_void_p()
            has_pp = bool(hid.HidD_GetPreparsedData(fh, ctypes.byref(pp)))
            out_len = max(49, int(dev.get("outLen") or 64))
            bt_cnt = 0
            last_keepalive = time.time()
            if dev["isSwitch"]:
                try:
                    bt_cnt = self._init_switch_device(fh, bool(dev.get("isBluetooth")), out_len=out_len)
                except Exception:
                    pass

            in_len = max(16, int(dev["inLen"] or 64))
            buf = ctypes.create_string_buffer(in_len)
            pkt_win_start = time.perf_counter()
            pkt_win_count = 0
            try:
                with self._lock:
                    self._state.update(
                        {
                            "connected": True,
                            "mode": "switch_pro" if dev["isSwitch"] else "directinput_hid",
                            "transport": "bluetooth" if dev.get("isBluetooth") else "usb",
                            "product": dev["product"],
                            "vid": f"0x{dev['vid']:04X}",
                            "pid": f"0x{dev['pid']:04X}",
                        }
                    )
                while not self._stop_event.is_set():
                    if dev["isSwitch"] and dev.get("isBluetooth") and (time.time() - last_keepalive) >= 4.0:
                        try:
                            self._send_switch_subcmd(fh, bt_cnt, 0x30, b"\x01", out_len=out_len)
                            bt_cnt = (bt_cnt + 1) & 0x0F
                            last_keepalive = time.time()
                        except Exception:
                            pass
                    rn = wt.DWORD(0)
                    ok = kernel32.ReadFile(fh, buf, in_len, ctypes.byref(rn), None)
                    if not ok or rn.value == 0:
                        break
                    raw = bytes(buf[: rn.value])
                    parsed: dict[str, Any] = {}
                    if dev["isSwitch"] and raw[0] in (0x30, 0x21):
                        parsed = parse_switch_report_30(raw)
                    elif dev["isSwitch"] and raw[0] == 0x3F:
                        parsed = parse_switch_report_3f(raw)
                    elif has_pp:
                        parsed = self._parse_generic_hid(pp, raw)
                    pkt_win_count += 1
                    now_pc = time.perf_counter()
                    hz_val = None
                    if (now_pc - pkt_win_start) >= 0.25:
                        hz_val = round(pkt_win_count / (now_pc - pkt_win_start), 1)
                        pkt_win_count = 0
                        pkt_win_start = now_pc
                    with self._lock:
                        self._state["rawHex"] = raw[:24].hex(" ")
                        self._state["lastPacketTs"] = time.time()
                        if hz_val is not None:
                            self._state["pollingHz"] = hz_val
                        if parsed:
                            self._state["buttons"] = parsed.get("buttons", [])
                            if "imu" in parsed:
                                self._state["imu"] = parsed["imu"]
                            if "battery" in parsed:
                                self._state["battery"] = parsed["battery"]
                            if "leftStick" in parsed:
                                self._state["leftStick"] = parsed["leftStick"]
                            if "rightStick" in parsed:
                                self._state["rightStick"] = parsed["rightStick"]
                            if "triggers" in parsed:
                                self._state["triggers"] = parsed["triggers"]
            finally:
                if has_pp:
                    hid.HidD_FreePreparsedData(pp)
                kernel32.CloseHandle(fh)
                with self._lock:
                    self._state["connected"] = False

    def _parse_generic_hid(self, pp: ctypes.c_void_p, raw: bytes) -> dict[str, Any]:
        # Read all active HID button usages (Page 0x09)
        usage_len = wt.ULONG(64)
        usages = (wt.USHORT * 64)()
        raw_buf = ctypes.create_string_buffer(raw, len(raw))
        res = hid.HidP_GetUsages(0, 0x0009, 0, usages, ctypes.byref(usage_len), pp, raw_buf, len(raw))
        buttons: list[str] = []
        if res == 0x00110000:  # HIDP_STATUS_SUCCESS
            buttons = [f"BTN_{usages[i]}" for i in range(usage_len.value)]

        # Read Hat Switch (0x39)
        hat_val = wt.ULONG(0)
        if hid.HidP_GetUsageValue(0, 0x0001, 0, 0x0039, ctypes.byref(hat_val), pp, raw_buf, len(raw)) == 0x00110000:
            hv = hat_val.value
            if hv in (0, 1, 7):
                buttons.append("DPAD_UP")
            if hv in (1, 2, 3):
                buttons.append("DPAD_RIGHT")
            if hv in (3, 4, 5):
                buttons.append("DPAD_DOWN")
            if hv in (5, 6, 7):
                buttons.append("DPAD_LEFT")

        def _read_axis(usage_id: int, default: float = 0.0) -> float:
            v = wt.ULONG(0)
            if hid.HidP_GetUsageValue(0, 0x0001, 0, usage_id, ctypes.byref(v), pp, raw_buf, len(raw)) == 0x00110000:
                val = int(v.value)
                if val <= 255:
                    return max(-1.0, min(1.0, (val - 128) / 127.0))
                return max(-1.0, min(1.0, (val - 32768) / 32768.0))
            return default

        lx_n = _read_axis(0x0030)
        ly_n = -_read_axis(0x0031)
        rx_n = _read_axis(0x0032)
        ry_n = -_read_axis(0x0035)
        return {
            "mode": "directinput_hid",
            "buttons": buttons,
            "leftStick": {
                "x": int(lx_n * 32767), "y": int(ly_n * 32767),
                "nx": round(lx_n, 4), "ny": round(ly_n, 4),
                "magnitude": round(min(1.5, math.hypot(lx_n, ly_n)), 4),
                "angleDeg": round((math.degrees(math.atan2(ly_n, lx_n)) + 360.0) % 360.0, 1) if (lx_n or ly_n) else 0.0,
            },
            "rightStick": {
                "x": int(rx_n * 32767), "y": int(ry_n * 32767),
                "nx": round(rx_n, 4), "ny": round(ry_n, 4),
                "magnitude": round(min(1.5, math.hypot(rx_n, ry_n)), 4),
                "angleDeg": round((math.degrees(math.atan2(ry_n, rx_n)) + 360.0) % 360.0, 1) if (rx_n or ry_n) else 0.0,
            },
        }
