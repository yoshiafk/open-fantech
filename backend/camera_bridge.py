"""Fantech Luminous C30 (VID_1D6C&PID_1278) DirectShow UVC controller, presets & capture manager."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import threading
import time
import uuid
from pathlib import Path
from typing import Any

LUMINOUS_C30_VID = 0x1D6C
LUMINOUS_C30_PID = 0x1278

# DirectShow Property Flags
DS_FLAG_AUTO = 0x0001
DS_FLAG_MANUAL = 0x0002

# VideoProcAmp property definitions (index matches DirectShow VideoProcAmpProperty enum)
VPA_PROPERTIES: list[tuple[int, str, str, str]] = [
    (0, "brightness", "Brightness", ""),
    (1, "contrast", "Contrast", ""),
    (2, "hue", "Hue", "°"),
    (3, "saturation", "Saturation", ""),
    (4, "sharpness", "Sharpness", ""),
    (5, "gamma", "Gamma", ""),
    (7, "whiteBalance", "White Balance", "K"),
    (8, "backlightComp", "Backlight Comp", ""),
    (9, "gain", "Gain", ""),
    (13, "powerlineFreq", "Anti-Flicker (Hz)", ""),
]

# CameraControl property definitions (index matches DirectShow CameraControlProperty enum)
CC_PROPERTIES: list[tuple[int, str, str, str]] = [
    (0, "pan", "Pan", "°"),
    (1, "tilt", "Tilt", "°"),
    (2, "roll", "Roll", "°"),
    (3, "zoom", "Optical Zoom", "x"),
    (4, "exposure", "Exposure", "EV"),
    (5, "iris", "Iris", ""),
    (6, "focus", "Focus", ""),
]

CAMERA_PRESETS: dict[str, dict[str, Any]] = {
    "default": {
        "label": "Hardware Default",
        "description": "Restore every UVC setting to factory defaults with Auto White Balance.",
        "relative": False,
    },
    "studio_bright": {
        "label": "Studio Crisp",
        "description": "Balanced boost to brightness, contrast, sharpness & daylight 5200K tone.",
        "values": {
            "brightness": ("pct_of_range", 0.56),
            "contrast": ("pct_of_range", 0.56),
            "saturation": ("pct_of_range", 0.54),
            "sharpness": ("pct_of_range", 0.62),
            "gain": ("pct_of_range", 0.42),
            "whiteBalance": ("abs", 5200, False),
        },
    },
    "low_light": {
        "label": "Low-Light Boost",
        "description": "Lifts shadow brightness and sensor gain for dim desk environments.",
        "values": {
            "brightness": ("pct_of_range", 0.65),
            "contrast": ("pct_of_range", 0.52),
            "saturation": ("pct_of_range", 0.50),
            "sharpness": ("pct_of_range", 0.50),
            "gain": ("pct_of_range", 0.72),
            "whiteBalance": ("abs", 4400, True),
        },
    },
    "vivid": {
        "label": "Vivid Stream",
        "description": "Punchy contrast and color saturation for streaming and content creation.",
        "values": {
            "brightness": ("pct_of_range", 0.52),
            "contrast": ("pct_of_range", 0.62),
            "saturation": ("pct_of_range", 0.66),
            "sharpness": ("pct_of_range", 0.64),
            "gain": ("pct_of_range", 0.48),
            "whiteBalance": ("abs", 4800, True),
        },
    },
}


# --- Pure-ctypes DirectShow COM bindings ---

class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _VARIANT(ctypes.Structure):
    _fields_ = [
        ("vt", ctypes.c_ushort),
        ("wReserved1", ctypes.c_ushort),
        ("wReserved2", ctypes.c_ushort),
        ("wReserved3", ctypes.c_ushort),
        ("val", ctypes.c_uint64),
        ("pad", ctypes.c_uint64),
    ]


def _make_guid(guid_str: str) -> _GUID:
    u = uuid.UUID(guid_str)
    g = _GUID()
    ctypes.memmove(ctypes.byref(g), u.bytes_le, 16)
    return g


def _vt(obj_ptr: ctypes.c_void_p, index: int, restype: Any, argtypes: list[Any], *args: Any) -> Any:
    vtbl = ctypes.cast(obj_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtbl[index])
    return fn(obj_ptr, *args)


_ole32 = ctypes.WinDLL("ole32")
_oleaut32 = ctypes.WinDLL("oleaut32")

_CLSID_SystemDeviceEnum = _make_guid("{62BE5D10-60EB-11d0-BD3B-00A0C911CE86}")
_IID_ICreateDevEnum = _make_guid("{29840822-5B84-11D0-BD3B-00A0C911CE86}")
_CLSID_VideoInputDeviceCategory = _make_guid("{860BB310-5D01-11d0-BD3B-00A0C911CE86}")
_IID_IPropertyBag = _make_guid("{55272A00-42CB-11CE-8135-00AA004BB851}")
_IID_IBaseFilter = _make_guid("{56a86895-0ad4-11ce-b03a-0020af0ba770}")
_IID_IAMVideoProcAmp = _make_guid("{C6E13360-30AC-11D0-A18C-00A0C9118956}")
_IID_IAMCameraControl = _make_guid("{C6E13340-30AC-11D0-A18C-00A0C9118956}")


class _ComScope:
    """Thread-safe COM apartment context that tolerates pre-initialized STA/MTA threads."""

    def __init__(self) -> None:
        self._should_uninit = False

    def __enter__(self) -> "_ComScope":
        hr = _ole32.CoInitializeEx(None, 0x2)  # COINIT_APARTMENTTHREADED
        # S_OK (0) or S_FALSE (1) mean we incremented COM init count
        self._should_uninit = hr in (0, 1)
        return self

    def __exit__(self, *_exc: Any) -> None:
        if self._should_uninit:
            try:
                _ole32.CoUninitialize()
            except Exception:
                pass


def _score_camera_candidate(name: str, devpath: str) -> int:
    low_name = (name or "").lower()
    low_path = (devpath or "").lower()
    if "vid_1d6c" in low_path and "pid_1278" in low_path:
        return 100
    if "luminous" in low_name or "c30" in low_name:
        return 90
    if "fantech" in low_name:
        return 80
    return 10


def _open_directshow_filter() -> tuple[str, str, ctypes.c_void_p | None]:
    """Locate the highest-priority UVC video capture IBaseFilter (preferring Luminous C30)."""
    dev_enum = ctypes.c_void_p()
    hr = _ole32.CoCreateInstance(
        ctypes.byref(_CLSID_SystemDeviceEnum),
        None,
        1,
        ctypes.byref(_IID_ICreateDevEnum),
        ctypes.byref(dev_enum),
    )
    if hr != 0 or not dev_enum:
        return "", "", None

    enum_mon = ctypes.c_void_p()
    best: tuple[int, str, str, ctypes.c_void_p | None] = (-1, "", "", None)
    try:
        hr_e = _vt(
            dev_enum,
            3,
            ctypes.c_long,
            [ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p), wt.DWORD],
            ctypes.byref(_CLSID_VideoInputDeviceCategory),
            ctypes.byref(enum_mon),
            0,
        )
        if hr_e != 0 or not enum_mon:
            return "", "", None

        while True:
            mon = ctypes.c_void_p()
            fetched = wt.ULONG(0)
            hr_n = _vt(
                enum_mon,
                3,
                ctypes.c_long,
                [wt.ULONG, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wt.ULONG)],
                1,
                ctypes.byref(mon),
                ctypes.byref(fetched),
            )
            if hr_n != 0 or fetched.value != 1 or not mon:
                break

            name = ""
            devpath = ""
            bag = ctypes.c_void_p()
            if (
                _vt(
                    mon,
                    9,
                    ctypes.c_long,
                    [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)],
                    None,
                    None,
                    ctypes.byref(_IID_IPropertyBag),
                    ctypes.byref(bag),
                )
                == 0
                and bag
            ):
                for prop_name in ("FriendlyName", "DevicePath"):
                    v = _VARIANT()
                    _oleaut32.VariantInit(ctypes.byref(v))
                    if (
                        _vt(
                            bag,
                            3,
                            ctypes.c_long,
                            [wt.LPCWSTR, ctypes.POINTER(_VARIANT), ctypes.c_void_p],
                            prop_name,
                            ctypes.byref(v),
                            None,
                        )
                        == 0
                        and v.val
                    ):
                        txt = ctypes.wstring_at(v.val)
                        if prop_name == "FriendlyName":
                            name = txt
                        else:
                            devpath = txt
                    _oleaut32.VariantClear(ctypes.byref(v))
                _vt(bag, 2, ctypes.c_ulong, [])

            score = _score_camera_candidate(name, devpath)
            if score > best[0]:
                flt = ctypes.c_void_p()
                hr_o = _vt(
                    mon,
                    8,
                    ctypes.c_long,
                    [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)],
                    None,
                    None,
                    ctypes.byref(_IID_IBaseFilter),
                    ctypes.byref(flt),
                )
                if hr_o == 0 and flt:
                    if best[3] is not None:
                        _vt(best[3], 2, ctypes.c_ulong, [])
                    best = (score, name, devpath, flt)
            _vt(mon, 2, ctypes.c_ulong, [])
    finally:
        if enum_mon:
            _vt(enum_mon, 2, ctypes.c_ulong, [])
        _vt(dev_enum, 2, ctypes.c_ulong, [])

    return best[1], best[2], best[3]


def _query_iface_controls(
    flt: ctypes.c_void_p,
    iid: _GUID,
    iface_name: str,
    prop_defs: list[tuple[int, str, str, str]],
) -> list[dict[str, Any]]:
    iface = ctypes.c_void_p()
    if (
        _vt(
            flt,
            0,
            ctypes.c_long,
            [ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)],
            ctypes.byref(iid),
            ctypes.byref(iface),
        )
        != 0
        or not iface
    ):
        return []

    controls: list[dict[str, Any]] = []
    try:
        for prop_id, key, label, unit in prop_defs:
            mn, mx, step, df, caps = (
                ctypes.c_long(),
                ctypes.c_long(),
                ctypes.c_long(),
                ctypes.c_long(),
                ctypes.c_long(),
            )
            hr_r = _vt(
                iface,
                3,
                ctypes.c_long,
                [
                    ctypes.c_long,
                    ctypes.POINTER(ctypes.c_long),
                    ctypes.POINTER(ctypes.c_long),
                    ctypes.POINTER(ctypes.c_long),
                    ctypes.POINTER(ctypes.c_long),
                    ctypes.POINTER(ctypes.c_long),
                ],
                prop_id,
                ctypes.byref(mn),
                ctypes.byref(mx),
                ctypes.byref(step),
                ctypes.byref(df),
                ctypes.byref(caps),
            )
            if hr_r != 0:
                continue
            val, flg = ctypes.c_long(), ctypes.c_long()
            hr_g = _vt(
                iface,
                5,
                ctypes.c_long,
                [ctypes.c_long, ctypes.POINTER(ctypes.c_long), ctypes.POINTER(ctypes.c_long)],
                prop_id,
                ctypes.byref(val),
                ctypes.byref(flg),
            )
            if hr_g != 0:
                continue
            controls.append(
                {
                    "key": key,
                    "label": label,
                    "unit": unit,
                    "iface": iface_name,
                    "propId": prop_id,
                    "min": int(mn.value),
                    "max": int(mx.value),
                    "step": max(1, int(step.value)),
                    "default": int(df.value),
                    "caps": int(caps.value),
                    "supportsAuto": bool(int(caps.value) & DS_FLAG_AUTO),
                    "supportsManual": bool(int(caps.value) & DS_FLAG_MANUAL),
                    "value": int(val.value),
                    "auto": bool(int(flg.value) & DS_FLAG_AUTO),
                }
            )
    finally:
        _vt(iface, 2, ctypes.c_ulong, [])
    return controls


def _set_iface_control(
    flt: ctypes.c_void_p,
    iid: _GUID,
    prop_id: int,
    value: int,
    auto: bool,
) -> bool:
    iface = ctypes.c_void_p()
    if (
        _vt(
            flt,
            0,
            ctypes.c_long,
            [ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)],
            ctypes.byref(iid),
            ctypes.byref(iface),
        )
        != 0
        or not iface
    ):
        return False
    try:
        flag = DS_FLAG_AUTO if auto else DS_FLAG_MANUAL
        hr = _vt(
            iface,
            4,
            ctypes.c_long,
            [ctypes.c_long, ctypes.c_long, ctypes.c_long],
            prop_id,
            int(value),
            flag,
        )
        return hr == 0
    finally:
        _vt(iface, 2, ctypes.c_ulong, [])


class CameraBridge:
    """Manages Fantech Luminous C30 DirectShow UVC tuning, presets, runtime state & captures."""

    def __init__(self, captures_dir: Path | None = None) -> None:
        self._lock = threading.Lock()
        self._com_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._poll_thread: threading.Thread | None = None

        self.captures_dir = captures_dir or (Path(__file__).resolve().parent.parent / "captures")
        self.captures_dir.mkdir(parents=True, exist_ok=True)

        self._connected: bool = False
        self._device_name: str = ""
        self._device_path: str = ""
        self._uvc_controls: list[dict[str, Any]] = []
        self._last_error: str = ""

        # Live runtime state updated by QtMultimedia Studio (or web stream)
        self._preview_active: bool = False
        self._recording: bool = False
        self._active_resolution: str = "2560×1440"
        self._active_fps: float = 25.0
        self._mic_name: str = ""
        self._mic_level: float = 0.0
        self._active_preset: str = "default"

    def start(self) -> None:
        if self._poll_thread and self._poll_thread.is_alive():
            return
        self._stop_event.clear()
        self._poll_thread = threading.Thread(target=self._poll_loop, name="camera-uvc", daemon=True)
        self._poll_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._poll_thread and self._poll_thread.is_alive():
            self._poll_thread.join(timeout=1.5)

    def _poll_loop(self) -> None:
        # One-shot initial DirectShow UVC probe; subsequent refreshes happen on-demand
        self.refresh_uvc_state()

    def update_runtime_state(
        self,
        *,
        preview_active: bool | None = None,
        recording: bool | None = None,
        active_resolution: str | None = None,
        active_fps: float | None = None,
        mic_name: str | None = None,
        mic_level: float | None = None,
    ) -> None:
        with self._lock:
            if preview_active is not None:
                self._preview_active = bool(preview_active)
            if recording is not None:
                self._recording = bool(recording)
            if active_resolution is not None:
                self._active_resolution = active_resolution
            if active_fps is not None:
                self._active_fps = float(active_fps)
            if mic_name is not None:
                self._mic_name = mic_name
            if mic_level is not None:
                self._mic_level = max(0.0, min(1.0, float(mic_level)))

    def refresh_uvc_state(self) -> dict[str, Any]:
        """Enumerate Luminous C30 via DirectShow COM and read all supported UVC controls."""
        try:
            with self._com_lock, _ComScope():
                name, devpath, flt = _open_directshow_filter()
                if not flt:
                    with self._lock:
                        self._connected = False
                        self._device_name = ""
                        self._device_path = ""
                        self._uvc_controls = []
                        self._last_error = "No UVC camera detected via DirectShow."
                    return {"ok": False, "error": self._last_error}
                try:
                    vpa = _query_iface_controls(flt, _IID_IAMVideoProcAmp, "vpa", VPA_PROPERTIES)
                    cc = _query_iface_controls(flt, _IID_IAMCameraControl, "cc", CC_PROPERTIES)
                    controls = vpa + cc
                finally:
                    _vt(flt, 2, ctypes.c_ulong, [])

            with self._lock:
                self._connected = True
                self._device_name = name or "Fantech Luminous C30"
                self._device_path = devpath
                self._uvc_controls = controls
                self._last_error = ""
            return {"ok": True, "deviceName": self._device_name, "controls": controls}
        except Exception as exc:
            with self._lock:
                self._last_error = str(exc)
            return {"ok": False, "error": str(exc)}

    def set_uvc_control(self, key: str, value: int | None = None, auto: bool | None = None) -> dict[str, Any]:
        """Update one UVC property in hardware and refresh the cached state."""
        with self._lock:
            target = next((c for c in self._uvc_controls if c["key"] == key), None)
        if target is None:
            refreshed = self.refresh_uvc_state()
            if not refreshed.get("ok"):
                return refreshed
            with self._lock:
                target = next((c for c in self._uvc_controls if c["key"] == key), None)
        if target is None:
            return {"ok": False, "error": f"Unsupported UVC control: {key}"}

        new_auto = bool(target["auto"]) if auto is None else bool(auto)
        if new_auto and not target["supportsAuto"]:
            new_auto = False
        if not new_auto and not target["supportsManual"] and target["supportsAuto"]:
            new_auto = True

        new_val = int(target["value"]) if value is None else int(value)
        new_val = max(int(target["min"]), min(int(target["max"]), new_val))

        iid = _IID_IAMVideoProcAmp if target["iface"] == "vpa" else _IID_IAMCameraControl
        with self._com_lock, _ComScope():
            _name, _path, flt = _open_directshow_filter()
            if not flt:
                return {"ok": False, "error": "Camera disconnected."}
            try:
                ok = _set_iface_control(flt, iid, int(target["propId"]), new_val, new_auto)
            finally:
                _vt(flt, 2, ctypes.c_ulong, [])

        if not ok:
            return {"ok": False, "error": f"Failed to write UVC property {key}"}

        with self._lock:
            self._active_preset = "custom"
        self.refresh_uvc_state()
        return {"ok": True, "key": key, "value": new_val, "auto": new_auto, "snapshot": self.get_snapshot()}

    def reset_defaults(self) -> dict[str, Any]:
        """Restore every supported UVC property to its hardware default."""
        with self._lock:
            controls = list(self._uvc_controls)
        if not controls:
            res = self.refresh_uvc_state()
            if not res.get("ok"):
                return res
            with self._lock:
                controls = list(self._uvc_controls)

        with self._com_lock, _ComScope():
            _name, _path, flt = _open_directshow_filter()
            if not flt:
                return {"ok": False, "error": "Camera disconnected."}
            try:
                for c in controls:
                    iid = _IID_IAMVideoProcAmp if c["iface"] == "vpa" else _IID_IAMCameraControl
                    # Prefer Auto mode by default for WhiteBalance/Exposure when supported
                    auto_def = bool(c["supportsAuto"] and c["key"] in ("whiteBalance", "exposure", "focus"))
                    _set_iface_control(flt, iid, int(c["propId"]), int(c["default"]), auto_def)
            finally:
                _vt(flt, 2, ctypes.c_ulong, [])

        with self._lock:
            self._active_preset = "default"
        self.refresh_uvc_state()
        return {"ok": True, "preset": "default", "snapshot": self.get_snapshot()}

    def apply_preset(self, preset_id: str) -> dict[str, Any]:
        """Apply a curated camera image profile."""
        if preset_id == "default":
            return self.reset_defaults()
        preset = CAMERA_PRESETS.get(preset_id)
        if not preset:
            return {"ok": False, "error": f"Unknown preset: {preset_id}"}

        with self._lock:
            controls = {c["key"]: c for c in self._uvc_controls}
        if not controls:
            self.refresh_uvc_state()
            with self._lock:
                controls = {c["key"]: c for c in self._uvc_controls}
        if not controls:
            return {"ok": False, "error": "No UVC controls available."}

        with self._com_lock, _ComScope():
            _name, _path, flt = _open_directshow_filter()
            if not flt:
                return {"ok": False, "error": "Camera disconnected."}
            try:
                for key, spec in (preset.get("values") or {}).items():
                    c = controls.get(key)
                    if not c:
                        continue
                    mode = spec[0]
                    if mode == "pct_of_range":
                        frac = float(spec[1])
                        val = int(round(c["min"] + (c["max"] - c["min"]) * frac))
                        auto = False
                    else:
                        val = max(int(c["min"]), min(int(c["max"]), int(spec[1])))
                        auto = bool(spec[2]) if len(spec) > 2 else False
                    if auto and not c["supportsAuto"]:
                        auto = False
                    iid = _IID_IAMVideoProcAmp if c["iface"] == "vpa" else _IID_IAMCameraControl
                    _set_iface_control(flt, iid, int(c["propId"]), val, auto)
            finally:
                _vt(flt, 2, ctypes.c_ulong, [])

        with self._lock:
            self._active_preset = preset_id
        self.refresh_uvc_state()
        return {"ok": True, "preset": preset_id, "snapshot": self.get_snapshot()}

    def new_capture_path(self, prefix: str = "c30", ext: str = "png") -> Path:
        self.captures_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        return self.captures_dir / f"{prefix}_{stamp}.{ext.lstrip('.')}"

    def list_captures(self) -> list[dict[str, Any]]:
        self.captures_dir.mkdir(parents=True, exist_ok=True)
        items: list[dict[str, Any]] = []
        for p in sorted(self.captures_dir.iterdir(), key=lambda f: f.stat().st_mtime, reverse=True):
            if not p.is_file():
                continue
            ext = p.suffix.lower()
            if ext not in (".png", ".jpg", ".jpeg", ".mp4", ".mkv", ".avi"):
                continue
            st = p.stat()
            items.append(
                {
                    "name": p.name,
                    "path": str(p),
                    "kind": "video" if ext in (".mp4", ".mkv", ".avi") else "image",
                    "sizeBytes": st.st_size,
                    "mtime": st.st_mtime,
                }
            )
        return items[:60]

    def delete_capture(self, filename: str) -> bool:
        target = (self.captures_dir / Path(filename).name).resolve()
        if target.parent == self.captures_dir.resolve() and target.is_file():
            target.unlink()
            return True
        return False

    def get_snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "connected": self._connected,
                "deviceName": self._device_name or "Fantech Luminous C30",
                "devicePath": self._device_path,
                "vid": f"0x{LUMINOUS_C30_VID:04X}",
                "pid": f"0x{LUMINOUS_C30_PID:04X}",
                "previewActive": self._preview_active,
                "recording": self._recording,
                "activeResolution": self._active_resolution,
                "activeFps": self._active_fps,
                "micName": self._mic_name,
                "micLevel": round(self._mic_level, 3),
                "activePreset": self._active_preset,
                "presets": [
                    {"id": pid, "label": p["label"], "description": p["description"]}
                    for pid, p in CAMERA_PRESETS.items()
                ],
                "uvcControls": [dict(c) for c in self._uvc_controls],
                "capturesDir": str(self.captures_dir),
                "capturesCount": len(self.list_captures()),
                "lastError": self._last_error,
            }
