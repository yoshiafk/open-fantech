"""High-precision XInput telemetry and rumble bridge for Windows."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import math
import statistics
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

BUTTON_MASKS: list[tuple[str, int]] = [
    ("DPAD_UP", 0x0001),
    ("DPAD_DOWN", 0x0002),
    ("DPAD_LEFT", 0x0004),
    ("DPAD_RIGHT", 0x0008),
    ("START", 0x0010),
    ("BACK", 0x0020),
    ("LEFT_THUMB", 0x0040),
    ("RIGHT_THUMB", 0x0080),
    ("LB", 0x0100),
    ("RB", 0x0200),
    ("GUIDE", 0x0400),
    ("A", 0x1000),
    ("B", 0x2000),
    ("X", 0x4000),
    ("Y", 0x8000),
]

BATTERY_TYPE_MAP = {
    0x00: "Disconnected",
    0x01: "Wired / 2.4GHz Dongle",
    0x02: "Alkaline",
    0x03: "NiMH",
    0xFF: "Unknown",
}

BATTERY_LEVEL_MAP = {
    0x00: "Empty",
    0x01: "Low",
    0x02: "Medium",
    0x03: "Full",
}

SUBTYPE_MAP = {
    0x01: "Gamepad",
    0x02: "Wheel",
    0x03: "Arcade Stick",
    0x04: "Flight Stick",
    0x05: "Dance Pad",
    0x06: "Guitar",
    0x08: "Drum Kit",
    0x13: "Arcade Pad",
}


class XINPUT_GAMEPAD(ctypes.Structure):
    _fields_ = [
        ("wButtons", wt.WORD),
        ("bLeftTrigger", wt.BYTE),
        ("bRightTrigger", wt.BYTE),
        ("sThumbLX", ctypes.c_short),
        ("sThumbLY", ctypes.c_short),
        ("sThumbRX", ctypes.c_short),
        ("sThumbRY", ctypes.c_short),
    ]


class XINPUT_STATE(ctypes.Structure):
    _fields_ = [
        ("dwPacketNumber", wt.DWORD),
        ("Gamepad", XINPUT_GAMEPAD),
    ]


class XINPUT_VIBRATION(ctypes.Structure):
    _fields_ = [
        ("wLeftMotorSpeed", wt.WORD),
        ("wRightMotorSpeed", wt.WORD),
    ]


class XINPUT_CAPABILITIES(ctypes.Structure):
    _fields_ = [
        ("Type", wt.BYTE),
        ("SubType", wt.BYTE),
        ("Flags", wt.WORD),
        ("Gamepad", XINPUT_GAMEPAD),
        ("Vibration", XINPUT_VIBRATION),
    ]


class XINPUT_BATTERY_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BatteryType", wt.BYTE),
        ("BatteryLevel", wt.BYTE),
    ]


def _normalize_axis(value: int) -> float:
    if value < 0:
        return max(-1.0, value / 32768.0)
    return min(1.0, value / 32767.0)


def _load_xinput():
    for dll_name in ("xinput1_4", "xinput1_3", "xinput9_1_0"):
        try:
            dll = ctypes.WinDLL(dll_name)
            return dll, dll_name
        except OSError:
            continue
    raise RuntimeError("No XInput DLL (xinput1_4/1_3/9_1_0) found on Windows.")


@dataclass
class SlotMetrics:
    intervals_ms: deque[float] = field(default_factory=lambda: deque(maxlen=400))
    hz_history: deque[float] = field(default_factory=lambda: deque(maxlen=90))
    last_packet_number: int = -1
    last_change_ts: float = 0.0
    total_packets: int = 0
    window_changes: int = 0
    window_start_ts: float = field(default_factory=time.perf_counter)
    current_hz: float = 0.0


class XInputBridge:
    """Thread-safe XInput poller, telemetry analyzer, and vibration controller."""

    def __init__(self) -> None:
        self._dll, self._dll_name = _load_xinput()
        self._state_ex = self._resolve_state_ex()
        self._winmm = self._load_winmm()
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._high_rate = False
        self._winmm_active = False

        self._active_slot = 0
        self._trigger_threshold = 2
        self._peak_lt_raw: dict[int, int] = {i: 0 for i in range(4)}
        self._peak_rt_raw: dict[int, int] = {i: 0 for i in range(4)}
        self._slots_connected: dict[int, bool] = {i: False for i in range(4)}
        self._latest_states: dict[int, dict[str, Any]] = {}
        self._capabilities: dict[int, dict[str, Any]] = {}
        self._batteries: dict[int, dict[str, Any]] = {}
        self._metrics: dict[int, SlotMetrics] = {i: SlotMetrics() for i in range(4)}
        self._rumble_state: dict[int, dict[str, Any]] = {
            i: {"left": 0, "right": 0, "expires_at": 0.0} for i in range(4)
        }
        self._preset_cancel: dict[int, threading.Event] = {}

    def _load_winmm(self):
        try:
            return ctypes.WinDLL("winmm")
        except OSError:
            return None

    def _resolve_state_ex(self):
        try:
            k32 = ctypes.windll.kernel32
            k32.GetProcAddress.restype = ctypes.c_void_p
            k32.GetProcAddress.argtypes = [wt.HMODULE, ctypes.c_void_p]
            addr = k32.GetProcAddress(self._dll._handle, 100)
            if addr:
                fn = ctypes.WINFUNCTYPE(wt.DWORD, wt.DWORD, ctypes.POINTER(XINPUT_STATE))(addr)
                return fn
        except Exception:
            pass
        return None

    def _read_state_raw(self, slot: int) -> tuple[int, XINPUT_STATE]:
        state = XINPUT_STATE()
        if self._state_ex is not None:
            res = self._state_ex(slot, ctypes.byref(state))
        else:
            res = self._dll.XInputGetState(slot, ctypes.byref(state))
        return int(res), state

    def _read_capabilities(self, slot: int) -> dict[str, Any]:
        cap = XINPUT_CAPABILITIES()
        res = self._dll.XInputGetCapabilities(slot, 0, ctypes.byref(cap))
        if res != 0:
            return {}
        return {
            "type": int(cap.Type),
            "subType": SUBTYPE_MAP.get(int(cap.SubType), f"Other ({cap.SubType})"),
            "flags": int(cap.Flags),
            "wirelessFlag": bool(cap.Flags & 0x0002),
            "vibrationSupported": bool(
                cap.Vibration.wLeftMotorSpeed or cap.Vibration.wRightMotorSpeed
            ),
        }

    def _read_battery(self, slot: int) -> dict[str, Any]:
        if not hasattr(self._dll, "XInputGetBatteryInformation"):
            return {"batteryType": "Unsupported", "batteryLevel": "Unknown", "rawType": -1, "rawLevel": -1}
        bat = XINPUT_BATTERY_INFORMATION()
        res = self._dll.XInputGetBatteryInformation(slot, 0, ctypes.byref(bat))
        if res != 0:
            return {"batteryType": "Unavailable", "batteryLevel": "Unknown", "rawType": -1, "rawLevel": -1}
        b_type = int(bat.BatteryType)
        b_level = int(bat.BatteryLevel)
        return {
            "batteryType": BATTERY_TYPE_MAP.get(b_type, f"Code {b_type}"),
            "batteryLevel": BATTERY_LEVEL_MAP.get(b_level, f"Level {b_level}"),
            "rawType": b_type,
            "rawLevel": b_level,
            "note": (
                "2.4GHz XInput dongles typically report Wired/Full over USB; "
                "use controller LEDs or Bluetooth mode for exact cell percentage."
                if b_type == 0x01
                else ""
            ),
        }

    def _set_timer_period(self, enable: bool) -> None:
        if not self._winmm:
            return
        if enable and not self._winmm_active:
            try:
                self._winmm.timeBeginPeriod(1)
                self._winmm_active = True
            except Exception:
                pass
        elif not enable and self._winmm_active:
            try:
                self._winmm.timeEndPeriod(1)
                self._winmm_active = False
            except Exception:
                pass

    def set_high_rate(self, enabled: bool) -> None:
        """Toggle 1000 Hz high-precision polling vs low-CPU idle standby polling."""
        with self._lock:
            self._high_rate = bool(enabled)
        if not enabled:
            self._set_timer_period(False)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._poll_loop, name="xinput-poller", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        for slot in range(4):
            self.set_rumble(slot, 0, 0, duration_ms=0)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._set_timer_period(False)

    def set_active_slot(self, slot: int) -> None:
        if slot in (0, 1, 2, 3):
            with self._lock:
                self._active_slot = slot

    def set_trigger_threshold(self, threshold: int) -> int:
        val = max(1, min(200, int(threshold)))
        with self._lock:
            self._trigger_threshold = val
        return val

    def reset_metrics(self, slot: int | None = None) -> None:
        with self._lock:
            targets = [slot] if slot in (0, 1, 2, 3) else [0, 1, 2, 3]
            now = time.perf_counter()
            for s in targets:
                m = self._metrics[s]
                m.intervals_ms.clear()
                m.hz_history.clear()
                m.total_packets = 0
                m.window_changes = 0
                m.window_start_ts = now
                m.current_hz = 0.0
                m.last_change_ts = 0.0
                self._peak_lt_raw[s] = 0
                self._peak_rt_raw[s] = 0

    def set_rumble(self, slot: int, left: int, right: int, duration_ms: int = 2000) -> bool:
        if slot not in (0, 1, 2, 3):
            return False
        left_clamped = max(0, min(65535, int(left)))
        right_clamped = max(0, min(65535, int(right)))
        vib = XINPUT_VIBRATION(wLeftMotorSpeed=left_clamped, wRightMotorSpeed=right_clamped)
        res = self._dll.XInputSetState(slot, ctypes.byref(vib))
        expires_at = (
            time.perf_counter() + (duration_ms / 1000.0)
            if (left_clamped > 0 or right_clamped > 0) and duration_ms > 0
            else 0.0
        )
        with self._lock:
            self._rumble_state[slot] = {
                "left": left_clamped,
                "right": right_clamped,
                "expires_at": expires_at,
            }
        return res == 0

    def trigger_preset(self, slot: int, preset: str) -> None:
        if slot not in (0, 1, 2, 3):
            return
        with self._lock:
            old_evt = self._preset_cancel.get(slot)
            if old_evt:
                old_evt.set()
            cancel_evt = threading.Event()
            self._preset_cancel[slot] = cancel_evt

        if preset == "stop":
            self.set_rumble(slot, 0, 0, duration_ms=0)
            return

        def run_sequence() -> None:
            steps: list[tuple[int, int, float]] = []
            if preset == "pulse":
                steps = [(45000, 35000, 0.22), (0, 0, 0.14), (45000, 35000, 0.22), (0, 0, 0.0)]
            elif preset == "heartbeat":
                steps = [
                    (52000, 15000, 0.14),
                    (0, 0, 0.12),
                    (65535, 30000, 0.18),
                    (0, 0, 0.45),
                    (52000, 15000, 0.14),
                    (0, 0, 0.12),
                    (65535, 30000, 0.18),
                    (0, 0, 0.0),
                ]
            elif preset == "ramp":
                for pct in (20, 40, 65, 85, 100, 60, 25, 0):
                    val = int(65535 * (pct / 100.0))
                    steps.append((val, val, 0.16))
            elif preset == "burst":
                steps = [(65535, 65535, 0.35), (0, 0, 0.0)]

            for l_val, r_val, dur in steps:
                if cancel_evt.is_set() or self._stop_event.is_set():
                    break
                self.set_rumble(slot, l_val, r_val, duration_ms=1500)
                if dur > 0:
                    cancel_evt.wait(dur)
            self.set_rumble(slot, 0, 0, duration_ms=0)

        threading.Thread(target=run_sequence, daemon=True).start()

    def get_snapshot(self, slot: int | None = None) -> dict[str, Any]:
        with self._lock:
            target = slot if slot in (0, 1, 2, 3) else self._active_slot
            connected_slots = [s for s, ok in self._slots_connected.items() if ok]
            state = self._latest_states.get(target)
            caps = self._capabilities.get(target, {})
            bat = self._batteries.get(target, {})
            rumble = self._rumble_state.get(target, {"left": 0, "right": 0})
            metrics = self._metrics[target]
            intervals = list(metrics.intervals_ms)
            hz_hist = list(metrics.hz_history)
            current_hz = metrics.current_hz
            total_packets = metrics.total_packets

        if intervals:
            avg_ms = sum(intervals) / len(intervals)
            min_ms = min(intervals)
            max_ms = max(intervals)
            jitter_ms = statistics.pstdev(intervals) if len(intervals) > 1 else 0.0
            avg_hz = 1000.0 / avg_ms if avg_ms > 0 else 0.0
            peak_hz = 1000.0 / min_ms if min_ms > 0 else 0.0
        else:
            avg_ms = min_ms = max_ms = jitter_ms = avg_hz = peak_hz = 0.0

        return {
            "dll": self._dll_name,
            "guideSupported": self._state_ex is not None,
            "triggerThreshold": self._trigger_threshold,
            "activeSlot": target,
            "connectedSlots": connected_slots,
            "connected": self._slots_connected.get(target, False),
            "state": state,
            "capabilities": caps,
            "battery": bat,
            "rumble": {
                "left": rumble["left"],
                "right": rumble["right"],
                "leftPct": round(rumble["left"] / 65535 * 100),
                "rightPct": round(rumble["right"] / 65535 * 100),
            },
            "polling": {
                "currentHz": round(current_hz, 1),
                "avgHz": round(avg_hz, 1),
                "peakHz": round(min(1000.0, peak_hz), 1),
                "avgIntervalMs": round(avg_ms, 2),
                "minIntervalMs": round(min_ms, 2),
                "maxIntervalMs": round(max_ms, 2),
                "jitterMs": round(jitter_ms, 2),
                "totalPackets": total_packets,
                "hzHistory": [round(x, 1) for x in hz_hist],
            },
        }

    def _poll_loop(self) -> None:
        last_meta_refresh = 0.0
        last_slot_scan = 0.0

        while not self._stop_event.is_set():
            now = time.perf_counter()

            # Periodically check all 4 slots and refresh capabilities/battery
            if now - last_slot_scan >= 0.5:
                last_slot_scan = now
                for s in range(4):
                    res, _ = self._read_state_raw(s)
                    is_ok = res == 0
                    with self._lock:
                        prev_ok = self._slots_connected[s]
                        self._slots_connected[s] = is_ok
                    if is_ok and (not prev_ok or now - last_meta_refresh >= 4.0):
                        caps = self._read_capabilities(s)
                        bat = self._read_battery(s)
                        with self._lock:
                            self._capabilities[s] = caps
                            self._batteries[s] = bat
                if now - last_meta_refresh >= 4.0:
                    last_meta_refresh = now

            # Check rumble auto-expiry
            for s in range(4):
                with self._lock:
                    r = self._rumble_state[s]
                    exp = r["expires_at"]
                    active_vib = r["left"] > 0 or r["right"] > 0
                if active_vib and exp > 0 and now >= exp:
                    self.set_rumble(s, 0, 0, duration_ms=0)

            with self._lock:
                slot = self._active_slot
                connected = self._slots_connected.get(slot, False)

            if not connected:
                # Auto-switch to first connected slot if active slot is empty
                with self._lock:
                    for s in range(4):
                        if self._slots_connected[s]:
                            self._active_slot = s
                            slot = s
                            connected = True
                            break

            if not connected:
                self._set_timer_period(False)
                self._stop_event.wait(0.15)
                continue

            res, raw = self._read_state_raw(slot)
            if res != 0:
                with self._lock:
                    self._slots_connected[slot] = False
                self._set_timer_period(False)
                self._stop_event.wait(0.15)
                continue

            gp = raw.Gamepad
            pkt = int(raw.dwPacketNumber)
            buttons_mask = int(gp.wButtons)
            pressed = [name for name, mask in BUTTON_MASKS if buttons_mask & mask]

            lx = int(gp.sThumbLX)
            ly = int(gp.sThumbLY)
            rx = int(gp.sThumbRX)
            ry = int(gp.sThumbRY)
            lt = int(gp.bLeftTrigger)
            rt = int(gp.bRightTrigger)
            with self._lock:
                thresh = self._trigger_threshold
                if lt > self._peak_lt_raw[slot]:
                    self._peak_lt_raw[slot] = lt
                if rt > self._peak_rt_raw[slot]:
                    self._peak_rt_raw[slot] = rt
                peak_lt_raw = self._peak_lt_raw[slot]
                peak_rt_raw = self._peak_rt_raw[slot]
            if lt >= thresh:
                pressed.append("LT")
            if rt >= thresh:
                pressed.append("RT")

            lx_n, ly_n = _normalize_axis(lx), _normalize_axis(ly)
            rx_n, ry_n = _normalize_axis(rx), _normalize_axis(ry)

            parsed_state = {
                "packetNumber": pkt,
                "buttonsMask": buttons_mask,
                "buttons": pressed,
                "leftStick": {
                    "x": lx,
                    "y": ly,
                    "nx": round(lx_n, 4),
                    "ny": round(ly_n, 4),
                    "magnitude": round(min(1.5, math.hypot(lx_n, ly_n)), 4),
                    "angleDeg": round((math.degrees(math.atan2(ly_n, lx_n)) + 360.0) % 360.0, 1)
                    if (lx or ly)
                    else 0.0,
                },
                "rightStick": {
                    "x": rx,
                    "y": ry,
                    "nx": round(rx_n, 4),
                    "ny": round(ry_n, 4),
                    "magnitude": round(min(1.5, math.hypot(rx_n, ry_n)), 4),
                    "angleDeg": round((math.degrees(math.atan2(ry_n, rx_n)) + 360.0) % 360.0, 1)
                    if (rx or ry)
                    else 0.0,
                },
                "triggers": {
                    "lt": lt,
                    "rt": rt,
                    "ltPct": round(lt / 255.0 * 100.0, 1),
                    "rtPct": round(rt / 255.0 * 100.0, 1),
                    "peakLtRaw": peak_lt_raw,
                    "peakRtRaw": peak_rt_raw,
                    "threshold": thresh,
                },
            }

            with self._lock:
                self._latest_states[slot] = parsed_state
                m = self._metrics[slot]
                if m.last_packet_number != -1 and pkt != m.last_packet_number:
                    if m.last_change_ts > 0:
                        dt_ms = (now - m.last_change_ts) * 1000.0
                        if 0.2 <= dt_ms <= 250.0:
                            m.intervals_ms.append(dt_ms)
                    m.last_change_ts = now
                    m.total_packets += 1
                    m.window_changes += 1
                elif m.last_packet_number == -1:
                    m.last_change_ts = now
                m.last_packet_number = pkt

                elapsed = now - m.window_start_ts
                if elapsed >= 0.25:
                    hz = m.window_changes / elapsed
                    m.current_hz = hz
                    m.hz_history.append(hz)
                    m.window_changes = 0
                    m.window_start_ts = now

            with self._lock:
                high_rate = self._high_rate

            if high_rate:
                self._set_timer_period(True)
                time.sleep(0.0005)
            else:
                self._set_timer_period(False)
                self._stop_event.wait(0.05)
