"""Fantech Crypto Wireless WGC3 mouse telemetry (Raw Input) and CompX 0x3554 HID configurator."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import statistics
import threading
import time
from collections import deque
from typing import Any

WGC3_VID = 0x3554
WGC3_PID = 0xF501
COMPX_USAGE_PAGE = 0xFF02
COMPX_USAGE = 0x0002

# Polling rate index <-> Hz
POLL_INDEX_TO_HZ = {0x01: 1000, 0x02: 500, 0x04: 250, 0x08: 125}
HZ_TO_POLL_INDEX = {v: k for k, v in POLL_INDEX_TO_HZ.items()}

# Common button action presets in CompX EEPROM
MOUSE_BUTTON_ACTIONS: list[dict[str, Any]] = [
    {"id": "left", "label": "Left Click", "bytes": [0x01, 0x01, 0x00]},
    {"id": "right", "label": "Right Click", "bytes": [0x01, 0x02, 0x00]},
    {"id": "middle", "label": "Middle Click", "bytes": [0x01, 0x04, 0x00]},
    {"id": "back", "label": "Side Back (X1)", "bytes": [0x01, 0x08, 0x00]},
    {"id": "forward", "label": "Side Forward (X2)", "bytes": [0x01, 0x10, 0x00]},
    {"id": "dpi_loop", "label": "DPI Loop", "bytes": [0x02, 0x01, 0x00]},
    {"id": "dpi_up", "label": "DPI +", "bytes": [0x02, 0x02, 0x00]},
    {"id": "dpi_down", "label": "DPI -", "bytes": [0x02, 0x03, 0x00]},
    {"id": "disabled", "label": "Disabled", "bytes": [0x00, 0x00, 0x00]},
]

PAW3325_STEP = 10000.0 / 116.0


def reg_to_dpi(reg: int) -> int:
    """Convert PixArt PMW3325 CompX register (0..115) to DPI (200..10000)."""
    r = max(0, min(115, int(reg)))
    raw = (r + 1) * PAW3325_STEP
    rounded = int(round(raw / 100.0) * 100)
    return max(200, min(10000, rounded))


def dpi_to_reg(dpi: int) -> int:
    """Convert DPI (200..10000) to PixArt PMW3325 CompX register (0..115)."""
    clamped = max(200, min(10000, int(dpi)))
    return max(0, min(115, int(round(clamped / PAW3325_STEP)) - 1))


def build_compx_packet(cmd: int, payload: bytes | list[int] = b"") -> bytes:
    """Build a 17-byte CompX HID packet with Report ID 0x08 and mod-256 sum == 0x55."""
    pkt = bytearray(17)
    pkt[0] = 0x08
    pkt[1] = cmd & 0xFF
    for idx, b in enumerate(payload[:14]):
        pkt[2 + idx] = b & 0xFF
    pkt[16] = (0x55 - sum(pkt[:16])) & 0xFF
    return bytes(pkt)


def compx_pair(val: int) -> list[int]:
    v = val & 0xFF
    return [v, (0x55 - v) & 0xFF]


def compx_quad(a: int, b: int, c: int) -> list[int]:
    a, b, c = a & 0xFF, b & 0xFF, c & 0xFF
    return [a, b, c, (0x55 - a - b - c) & 0xFF]


def parse_compx_battery(resp: bytes) -> dict[str, Any] | None:
    """Parse 17-byte CompX 0x04 battery response."""
    if len(resp) < 17 or resp[0] != 0x08 or resp[1] != 0x04:
        return None
    if (sum(resp) & 0xFF) != 0x55:
        return None
    pct = int(resp[6])
    charging = bool(resp[7])
    mv = (int(resp[8]) << 8) | int(resp[9])
    return {
        "pct": max(0, min(100, pct)),
        "charging": charging,
        "voltageMv": mv,
        "link": "Wired / Charging" if charging else "2.4GHz Wireless",
    }


def parse_wgc3_eeprom(mem: bytes) -> dict[str, Any]:
    """Decode WGC3 EEPROM block 0x0000..0x009F into structured settings."""
    if len(mem) < 0x94:
        return {}
    poll_idx = mem[0x00]
    polling_hz = POLL_INDEX_TO_HZ.get(poll_idx, 1000)
    stage_count = max(1, min(8, int(mem[0x02])))
    active_stage = max(0, min(stage_count - 1, int(mem[0x04])))

    stages: list[dict[str, Any]] = []
    for i in range(8):
        off_d = 0x0C + i * 4
        off_c = 0x2C + i * 4
        dpi_val = reg_to_dpi(mem[off_d])
        r, g, b = int(mem[off_c]), int(mem[off_c + 1]), int(mem[off_c + 2])
        stages.append(
            {
                "index": i,
                "dpi": dpi_val,
                "reg": int(mem[off_d]),
                "color": f"#{r:02x}{g:02x}{b:02x}",
                "enabled": i < stage_count,
            }
        )

    rgb_mode = int(mem[0x4C])
    rgb_brightness = int(mem[0x4E])
    rgb_speed = int(mem[0x50])
    rgb_wireless = bool(mem[0x52])
    debounce_ms = int(mem[0x90])

    action_lookup = {tuple(a["bytes"]): a["id"] for a in MOUSE_BUTTON_ACTIONS}
    buttons_map: list[dict[str, Any]] = []
    btn_names = ["Left Click", "Right Click", "Middle / Wheel", "Side Back", "Side Forward", "Top DPI"]
    for i in range(6):
        off_b = 0x60 + i * 4
        triple = (int(mem[off_b]), int(mem[off_b + 1]), int(mem[off_b + 2]))
        buttons_map.append(
            {
                "buttonIndex": i,
                "physicalName": btn_names[i],
                "actionId": action_lookup.get(triple, "custom"),
                "rawHex": bytes(triple).hex(" "),
            }
        )

    return {
        "pollingHz": polling_hz,
        "stageCount": stage_count,
        "activeStage": active_stage,
        "activeDpi": stages[active_stage]["dpi"] if stages else 800,
        "stages": stages,
        "rgb": {
            "mode": rgb_mode,
            "brightness": rgb_brightness,
            "speed": rgb_speed,
            "wirelessEnabled": rgb_wireless,
        },
        "debounceMs": debounce_ms,
        "buttons": buttons_map,
    }


# --- Win32 HID + Raw Input Bindings ---

setupapi = ctypes.WinDLL("setupapi")
hid = ctypes.WinDLL("hid")
kernel32 = ctypes.WinDLL("kernel32")
user32 = ctypes.WinDLL("user32")

DIGCF_PRESENT = 0x02
DIGCF_DEVICEINTERFACE = 0x10
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x01
FILE_SHARE_WRITE = 0x02
OPEN_EXISTING = 0x03
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

WM_INPUT = 0x00FF
WM_QUIT = 0x0012
WM_APP_RAW_TOGGLE = 0x8001
RID_INPUT = 0x10000003
RIM_TYPEMOUSE = 0
RIDEV_REMOVE = 0x00000001
RIDEV_INPUTSINK = 0x00000100
HWND_MESSAGE = ctypes.c_void_p(-3)

RI_MOUSE_LEFT_BUTTON_DOWN = 0x0001
RI_MOUSE_LEFT_BUTTON_UP = 0x0002
RI_MOUSE_RIGHT_BUTTON_DOWN = 0x0004
RI_MOUSE_RIGHT_BUTTON_UP = 0x0008
RI_MOUSE_MIDDLE_BUTTON_DOWN = 0x0010
RI_MOUSE_MIDDLE_BUTTON_UP = 0x0020
RI_MOUSE_BUTTON_4_DOWN = 0x0040
RI_MOUSE_BUTTON_4_UP = 0x0080
RI_MOUSE_BUTTON_5_DOWN = 0x0100
RI_MOUSE_BUTTON_5_UP = 0x0200
RI_MOUSE_WHEEL = 0x0400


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
        ("Reserved", wt.USHORT * 29),
    ]


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [
        ("usUsagePage", wt.USHORT),
        ("usUsage", wt.USHORT),
        ("dwFlags", wt.DWORD),
        ("hwndTarget", wt.HWND),
    ]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [
        ("dwType", wt.DWORD),
        ("dwSize", wt.DWORD),
        ("hDevice", wt.HANDLE),
        ("wParam", wt.WPARAM),
    ]


class RAWMOUSE_BUTTONS_STRUCT(ctypes.Structure):
    _fields_ = [("usButtonFlags", wt.USHORT), ("usButtonData", wt.USHORT)]


class RAWMOUSE_BUTTONS_UNION(ctypes.Union):
    _fields_ = [("ulButtons", wt.ULONG), ("s", RAWMOUSE_BUTTONS_STRUCT)]


class RAWMOUSE(ctypes.Structure):
    _fields_ = [
        ("usFlags", wt.USHORT),
        ("buttons", RAWMOUSE_BUTTONS_UNION),
        ("ulRawButtons", wt.ULONG),
        ("lLastX", ctypes.c_long),
        ("lLastY", ctypes.c_long),
        ("ulExtraInformation", wt.ULONG),
    ]


class RAWINPUT(ctypes.Structure):
    _fields_ = [("header", RAWINPUTHEADER), ("mouse", RAWMOUSE)]


WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_longlong, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.UINT),
        ("style", wt.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wt.HINSTANCE),
        ("hIcon", wt.HICON),
        ("hCursor", wt.HANDLE),
        ("hbrBackground", wt.HBRUSH),
        ("lpszMenuName", wt.LPCWSTR),
        ("lpszClassName", wt.LPCWSTR),
        ("hIconSm", wt.HICON),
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
kernel32.WriteFile.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
kernel32.ReadFile.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.GetModuleHandleW.restype = wt.HMODULE
hid.HidD_GetAttributes.argtypes = [wt.HANDLE, ctypes.POINTER(HIDD_ATTRIBUTES)]
hid.HidD_GetPreparsedData.argtypes = [wt.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDP_CAPS)]

user32.DefWindowProcW.restype = ctypes.c_longlong
user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.CreateWindowExW.restype = wt.HWND
user32.CreateWindowExW.argtypes = [
    wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID,
]
user32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE), wt.UINT, wt.UINT]
user32.GetRawInputData.argtypes = [wt.HANDLE, wt.UINT, ctypes.c_void_p, ctypes.POINTER(wt.UINT), wt.UINT]
user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
user32.TranslateMessage.argtypes = [ctypes.POINTER(wt.MSG)]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
user32.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.DestroyWindow.argtypes = [wt.HWND]


def _find_wgc3_compx_path() -> str | None:
    guid = GUID()
    hid.HidD_GetHidGuid(ctypes.byref(guid))
    hdev = setupapi.SetupDiGetClassDevsW(ctypes.byref(guid), None, None, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE)
    if hdev == INVALID_HANDLE_VALUE:
        return None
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
            if "vid_3554" not in path.lower():
                continue
            fh = kernel32.CreateFileW(path, 0, FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None)
            if fh == INVALID_HANDLE_VALUE:
                continue
            attr = HIDD_ATTRIBUTES(Size=ctypes.sizeof(HIDD_ATTRIBUTES))
            hid.HidD_GetAttributes(fh, ctypes.byref(attr))
            pp = ctypes.c_void_p()
            caps = HIDP_CAPS()
            if hid.HidD_GetPreparsedData(fh, ctypes.byref(pp)):
                hid.HidP_GetCaps(pp, ctypes.byref(caps))
                hid.HidD_FreePreparsedData(pp)
            kernel32.CloseHandle(fh)
            if (
                attr.VendorID == WGC3_VID
                and attr.ProductID == WGC3_PID
                and caps.UsagePage == COMPX_USAGE_PAGE
                and caps.Usage == COMPX_USAGE
                and caps.OutputReportByteLength == 17
            ):
                return path
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(hdev)
    return None


class MouseBridge:
    """Combines Win32 Raw Input mouse telemetry with CompX 0x3554 WGC3 HID read/write config."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hid_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._raw_thread: threading.Thread | None = None
        self._hid_thread: threading.Thread | None = None
        self._raw_tid: int = 0
        self._hwnd: wt.HWND | None = None
        self._wndproc_ref: Any = None
        self._raw_active: bool = False

        # Live Raw Input state
        self._pressed: set[str] = set()
        self._last_dx: int = 0
        self._last_dy: int = 0
        self._cpi_counts_x: int = 0
        self._cpi_counts_y: int = 0
        self._wheel_delta: int = 0
        self._wheel_ts: float = 0.0
        self._intervals_ms: deque[float] = deque(maxlen=400)
        self._hz_history: deque[float] = deque(maxlen=90)
        self._last_pkt_ts: float = 0.0
        self._window_start_ts: float = time.perf_counter()
        self._window_pkts: int = 0
        self._current_hz: float = 0.0
        self._total_pkts: int = 0
        self._cached_stats: tuple[float, float, float, float, float, float] = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

        # WGC3 CompX HID state
        self._wgc3_connected: bool = False
        self._battery: dict[str, Any] = {}
        self._config: dict[str, Any] = {}
        self._last_hid_error: str = ""

    def start(self) -> None:
        if self._raw_thread and self._raw_thread.is_alive():
            return
        self._stop_event.clear()
        self._raw_thread = threading.Thread(target=self._raw_input_loop, name="mouse-rawinput", daemon=True)
        self._hid_thread = threading.Thread(target=self._hid_poll_loop, name="mouse-compx", daemon=True)
        self._raw_thread.start()
        self._hid_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._raw_tid:
            try:
                user32.PostThreadMessageW(self._raw_tid, WM_QUIT, 0, 0)
            except Exception:
                pass
        if self._raw_thread and self._raw_thread.is_alive():
            self._raw_thread.join(timeout=1.5)
        if self._hid_thread and self._hid_thread.is_alive():
            self._hid_thread.join(timeout=1.5)

    def reset_metrics(self) -> None:
        with self._lock:
            self._intervals_ms.clear()
            self._hz_history.clear()
            self._total_pkts = 0
            self._window_pkts = 0
            self._window_start_ts = time.perf_counter()
            self._current_hz = 0.0
            self._cpi_counts_x = 0
            self._cpi_counts_y = 0

    def reset_cpi_counter(self) -> None:
        with self._lock:
            self._cpi_counts_x = 0
            self._cpi_counts_y = 0

    def _compx_xfer(self, pkt: bytes) -> bytes | None:
        path = _find_wgc3_compx_path()
        if not path:
            return None
        with self._hid_lock:
            fh = kernel32.CreateFileW(
                path,
                GENERIC_READ | GENERIC_WRITE,
                FILE_SHARE_READ | FILE_SHARE_WRITE,
                None,
                OPEN_EXISTING,
                0,
                None,
            )
            if fh == INVALID_HANDLE_VALUE:
                return None
            try:
                w = wt.DWORD(0)
                if not kernel32.WriteFile(fh, pkt, 17, ctypes.byref(w), None):
                    return None
                rb = ctypes.create_string_buffer(17)
                rn = wt.DWORD(0)
                if not kernel32.ReadFile(fh, rb, 17, ctypes.byref(rn), None):
                    return None
                return bytes(rb[: rn.value])
            finally:
                kernel32.CloseHandle(fh)

    def refresh_wgc3_state(self) -> dict[str, Any]:
        """Read WGC3 battery + full EEPROM config (0x0000..0x009F)."""
        try:
            bat_resp = self._compx_xfer(build_compx_packet(0x04))
            if not bat_resp:
                with self._lock:
                    self._wgc3_connected = False
                return {"ok": False, "error": "WGC3 CompX vendor channel not found."}

            bat = parse_compx_battery(bat_resp) or {}
            mem = bytearray(0xA0)
            for addr in range(0, 0xA0, 10):
                req = build_compx_packet(0x08, [0x00, (addr >> 8) & 0xFF, addr & 0xFF, 10])
                resp = self._compx_xfer(req)
                if resp and len(resp) >= 16 and resp[1] == 0x08:
                    mem[addr : addr + 10] = resp[6:16]

            cfg = parse_wgc3_eeprom(bytes(mem))
            with self._lock:
                self._wgc3_connected = True
                if bat:
                    self._battery = bat
                if cfg:
                    self._config = cfg
                self._last_hid_error = ""
            return {"ok": True, "battery": bat, "config": cfg}
        except Exception as exc:
            with self._lock:
                self._last_hid_error = str(exc)
            return {"ok": False, "error": str(exc)}

    def _write_eeprom(self, addr: int, data: list[int]) -> bool:
        if not data or len(data) > 10:
            raise ValueError("CompX EEPROM write chunk must be 1..10 bytes")
        payload = [0x00, (addr >> 8) & 0xFF, addr & 0xFF, len(data), *data]
        pkt = build_compx_packet(0x07, payload)
        resp = self._compx_xfer(pkt)
        return bool(resp and len(resp) >= 17 and resp[1] == 0x07)

    def apply_config(self, body: dict[str, Any]) -> dict[str, Any]:
        """Safely write validated WGC3 settings to verified CompX EEPROM registers."""
        try:
            wrote = False
            if "pollingHz" in body:
                hz = int(body["pollingHz"])
                if hz not in HZ_TO_POLL_INDEX:
                    return {"ok": False, "error": f"Unsupported polling rate: {hz}"}
                wrote |= self._write_eeprom(0x0000, compx_pair(HZ_TO_POLL_INDEX[hz]))

            if "stageCount" in body:
                cnt = max(1, min(8, int(body["stageCount"])))
                wrote |= self._write_eeprom(0x0002, compx_pair(cnt))

            if "activeStage" in body:
                idx = max(0, min(7, int(body["activeStage"])))
                wrote |= self._write_eeprom(0x0004, compx_pair(idx))

            if "stages" in body and isinstance(body["stages"], list):
                for st in body["stages"][:8]:
                    idx = max(0, min(7, int(st.get("index", 0))))
                    if "dpi" in st:
                        reg = dpi_to_reg(int(st["dpi"]))
                        wrote |= self._write_eeprom(0x000C + idx * 4, compx_quad(reg, reg, 0x00))
                    if "color" in st and isinstance(st["color"], str) and st["color"].startswith("#") and len(st["color"]) == 7:
                        hex_c = st["color"][1:]
                        r, g, b = int(hex_c[0:2], 16), int(hex_c[2:4], 16), int(hex_c[4:6], 16)
                        wrote |= self._write_eeprom(0x002C + idx * 4, compx_quad(r, g, b))

            if "rgb" in body and isinstance(body["rgb"], dict):
                rgb = body["rgb"]
                if "mode" in rgb:
                    wrote |= self._write_eeprom(0x004C, compx_pair(max(0, min(10, int(rgb["mode"])))))
                if "brightness" in rgb:
                    wrote |= self._write_eeprom(0x004E, compx_pair(max(0, min(255, int(rgb["brightness"])))))
                if "speed" in rgb:
                    wrote |= self._write_eeprom(0x0050, compx_pair(max(1, min(5, int(rgb["speed"])))))
                if "wirelessEnabled" in rgb:
                    wrote |= self._write_eeprom(0x0052, compx_pair(1 if rgb["wirelessEnabled"] else 0))

            if "debounceMs" in body:
                db = max(1, min(30, int(body["debounceMs"])))
                wrote |= self._write_eeprom(0x0090, compx_quad(db, 0x00, 0x00))

            if "buttons" in body and isinstance(body["buttons"], list):
                action_map = {a["id"]: a["bytes"] for a in MOUSE_BUTTON_ACTIONS}
                for item in body["buttons"]:
                    bidx = int(item.get("buttonIndex", -1))
                    aid = str(item.get("actionId", ""))
                    if 0 <= bidx <= 5 and aid in action_map:
                        b0, b1, b2 = action_map[aid]
                        wrote |= self._write_eeprom(0x0060 + bidx * 4, compx_quad(b0, b1, b2))

            refreshed = self.refresh_wgc3_state()
            return {"ok": bool(wrote or refreshed.get("ok")), "snapshot": self.get_snapshot()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def set_raw_input_active(self, enabled: bool) -> None:
        """Enable or disable OS-wide WM_INPUT mouse hook to eliminate background CPU wakes."""
        flag = bool(enabled)
        with self._lock:
            if self._raw_active == flag:
                return
            self._raw_active = flag
            hwnd = self._hwnd
        if hwnd:
            try:
                user32.PostMessageW(hwnd, WM_APP_RAW_TOGGLE, 1 if flag else 0, 0)
            except Exception:
                pass

    def _register_raw_input(self, hwnd: wt.HWND, enable: bool) -> None:
        rid = RAWINPUTDEVICE(
            usUsagePage=0x01,
            usUsage=0x02,
            dwFlags=RIDEV_INPUTSINK if enable else RIDEV_REMOVE,
            hwndTarget=hwnd if enable else None,
        )
        user32.RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(RAWINPUTDEVICE))

    def _hid_poll_loop(self) -> None:
        while not self._stop_event.is_set():
            self.refresh_wgc3_state()
            wait_sec = 5.0 if self._raw_active else 15.0
            self._stop_event.wait(wait_sec)

    def _raw_input_loop(self) -> None:
        self._raw_tid = kernel32.GetCurrentThreadId()
        hinst = kernel32.GetModuleHandleW(None)
        cls_name = f"FantechMouseRaw_{id(self)}"

        def _wndproc(hwnd: wt.HWND, msg: int, wparam: int, lparam: int) -> int:
            if msg == WM_INPUT:
                self._handle_wm_input(lparam)
                return 0
            if msg == WM_APP_RAW_TOGGLE:
                self._register_raw_input(hwnd, bool(wparam))
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wndproc_ref = WNDPROC(_wndproc)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinst
        wc.lpszClassName = cls_name
        user32.RegisterClassExW(ctypes.byref(wc))

        hwnd = user32.CreateWindowExW(
            0, cls_name, "MouseRawSink", 0, 0, 0, 0, 0, HWND_MESSAGE, None, hinst, None
        )
        self._hwnd = hwnd
        if hwnd and self._raw_active:
            self._register_raw_input(hwnd, True)

        msg = wt.MSG()
        while not self._stop_event.is_set():
            ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if ret <= 0:
                break
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        if hwnd:
            user32.DestroyWindow(hwnd)
            self._hwnd = None

    def _handle_wm_input(self, hraw: int) -> None:
        sz = wt.UINT(0)
        hdr_sz = ctypes.sizeof(RAWINPUTHEADER)
        user32.GetRawInputData(wt.HANDLE(hraw), RID_INPUT, None, ctypes.byref(sz), hdr_sz)
        if sz.value == 0 or sz.value > 512:
            return
        buf = ctypes.create_string_buffer(sz.value)
        if user32.GetRawInputData(wt.HANDLE(hraw), RID_INPUT, buf, ctypes.byref(sz), hdr_sz) != sz.value:
            return
        ri = ctypes.cast(buf, ctypes.POINTER(RAWINPUT)).contents
        if ri.header.dwType != RIM_TYPEMOUSE:
            return

        m = ri.mouse
        flags = int(m.buttons.s.usButtonFlags)
        bdata = ctypes.c_short(m.buttons.s.usButtonData).value
        dx = int(m.lLastX)
        dy = int(m.lLastY)
        now = time.perf_counter()

        with self._lock:
            if flags & RI_MOUSE_LEFT_BUTTON_DOWN:
                self._pressed.add("LMB")
            if flags & RI_MOUSE_LEFT_BUTTON_UP:
                self._pressed.discard("LMB")
            if flags & RI_MOUSE_RIGHT_BUTTON_DOWN:
                self._pressed.add("RMB")
            if flags & RI_MOUSE_RIGHT_BUTTON_UP:
                self._pressed.discard("RMB")
            if flags & RI_MOUSE_MIDDLE_BUTTON_DOWN:
                self._pressed.add("MMB")
            if flags & RI_MOUSE_MIDDLE_BUTTON_UP:
                self._pressed.discard("MMB")
            if flags & RI_MOUSE_BUTTON_4_DOWN:
                self._pressed.add("BACK_X1")
            if flags & RI_MOUSE_BUTTON_4_UP:
                self._pressed.discard("BACK_X1")
            if flags & RI_MOUSE_BUTTON_5_DOWN:
                self._pressed.add("FWD_X2")
            if flags & RI_MOUSE_BUTTON_5_UP:
                self._pressed.discard("FWD_X2")

            if flags & RI_MOUSE_WHEEL:
                self._wheel_delta = bdata
                self._wheel_ts = time.time()

            self._last_dx = dx
            self._last_dy = dy
            self._cpi_counts_x += dx
            self._cpi_counts_y += dy

            if self._last_pkt_ts > 0:
                dt_ms = (now - self._last_pkt_ts) * 1000.0
                if 0.2 <= dt_ms <= 250.0:
                    self._intervals_ms.append(dt_ms)
            self._last_pkt_ts = now
            self._total_pkts += 1
            self._window_pkts += 1

            elapsed = now - self._window_start_ts
            if elapsed >= 0.25:
                hz = self._window_pkts / elapsed
                self._current_hz = hz
                self._hz_history.append(hz)
                self._window_pkts = 0
                self._window_start_ts = now
                if self._intervals_ms:
                    iv = list(self._intervals_ms)
                    avg_ms = sum(iv) / len(iv)
                    min_ms = min(iv)
                    max_ms = max(iv)
                    jitter_ms = statistics.pstdev(iv) if len(iv) > 1 else 0.0
                    avg_hz = 1000.0 / avg_ms if avg_ms > 0 else 0.0
                    peak_hz = 1000.0 / min_ms if min_ms > 0 else 0.0
                    self._cached_stats = (avg_ms, min_ms, max_ms, jitter_ms, avg_hz, peak_hz)
                else:
                    self._cached_stats = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

    def get_snapshot(self) -> dict[str, Any]:
        with self._lock:
            avg_ms, min_ms, max_ms, jitter_ms, avg_hz, peak_hz = self._cached_stats
            hz_hist = list(self._hz_history)
            current_hz = self._current_hz
            total_pkts = self._total_pkts
            pressed = sorted(self._pressed)
            dx = self._last_dx
            dy = self._last_dy
            cpi_x = self._cpi_counts_x
            cpi_y = self._cpi_counts_y
            wheel_delta = self._wheel_delta
            wheel_recent = (time.time() - self._wheel_ts) < 0.25
            wgc3_conn = self._wgc3_connected
            battery = dict(self._battery)
            config = dict(self._config)
            err = self._last_hid_error

        return {
            "connected": wgc3_conn,
            "battery": battery,
            "config": config,
            "buttonActions": MOUSE_BUTTON_ACTIONS,
            "lastError": err,
            "live": {
                "buttons": pressed,
                "dx": dx,
                "dy": dy,
                "cpiCountsX": cpi_x,
                "cpiCountsY": cpi_y,
                "cpiMagnitude": round((cpi_x ** 2 + cpi_y ** 2) ** 0.5, 1),
                "wheelDirection": ("UP" if wheel_delta > 0 else "DOWN") if wheel_recent and wheel_delta else None,
            },
            "polling": {
                "currentHz": round(current_hz, 1),
                "avgHz": round(avg_hz, 1),
                "peakHz": round(min(1000.0, peak_hz), 1),
                "avgIntervalMs": round(avg_ms, 2),
                "minIntervalMs": round(min_ms, 2),
                "maxIntervalMs": round(max_ms, 2),
                "jitterMs": round(jitter_ms, 2),
                "totalPackets": total_pkts,
                "hzHistory": [round(x, 1) for x in hz_hist],
            },
        }
