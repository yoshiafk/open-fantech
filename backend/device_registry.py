"""Extensible device registry for OpenFantech."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class DeviceDescriptor:
    """Metadata describing a Fantech peripheral integrated into OpenFantech."""

    id: str
    name: str
    short_name: str
    model_code: str
    category: str
    accent_hex: str
    summary: str
    transports: tuple[str, ...] = field(default_factory=tuple)
    connect_hint: str = ""


DEVICE_CATALOG: list[DeviceDescriptor] = [
    DeviceDescriptor(
        id="eos_pro_ii_s",
        name="Fantech EOS PRO II S",
        short_name="EOS PRO II S",
        model_code="WGP15V2S",
        category="gamepad",
        accent_hex="#2B594B",
        summary="Wireless Gamepad",
        transports=("USB / Wireless", "Switch Mode", "Bluetooth"),
        connect_hint="Plug in the receiver or a USB-C cable to start.",
    ),
    DeviceDescriptor(
        id="crypto_wgc3",
        name="Fantech Crypto Wireless",
        short_name="Crypto WGC3",
        model_code="WGC3",
        category="mouse",
        accent_hex="#2B594B",
        summary="Wireless Mouse",
        transports=("Wireless", "Wired"),
        connect_hint="Plug in the receiver or a USB-C cable to start.",
    ),
    DeviceDescriptor(
        id="luminous_c30",
        name="Fantech Luminous C30",
        short_name="Luminous C30",
        model_code="C30",
        category="camera",
        accent_hex="#2B594B",
        summary="2K Webcam",
        transports=("USB",),
        connect_hint="Plug the webcam into a USB port to start.",
    ),
]


def get_registered_devices() -> list[DeviceDescriptor]:
    """Return ordered list of registered peripheral descriptors."""
    return list(DEVICE_CATALOG)


def register_device(descriptor: DeviceDescriptor) -> None:
    """Register or replace a peripheral descriptor dynamically for future devices."""
    for idx, existing in enumerate(DEVICE_CATALOG):
        if existing.id == descriptor.id:
            DEVICE_CATALOG[idx] = descriptor
            return
    DEVICE_CATALOG.append(descriptor)


def _plain_mouse_link(raw_link: Any, connected: bool) -> str:
    if not connected:
        return "Offline"
    txt = str(raw_link or "").lower()
    if "wire" in txt and "wireless" not in txt:
        return "Wired"
    if "usb" in txt:
        return "Wired"
    if "2.4" in txt or "wireless" in txt or "rf" in txt:
        return "Wireless"
    return "Connected"


def build_hub_summary(
    hardware: dict[str, Any] | None = None,
    xinput: dict[str, Any] | None = None,
    gamepad_hid: dict[str, Any] | None = None,
    gamepad_ble: dict[str, Any] | None = None,
    mouse: dict[str, Any] | None = None,
    camera: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble live status cards for every registered device."""
    hw = hardware or {}
    x_snap = xinput or {}
    h_snap = gamepad_hid or {}
    b_snap = gamepad_ble or {}
    m_snap = mouse or {}
    c_snap = camera or {}

    gp_hw = hw.get("gamepadHardware") or {}
    ms_hw = hw.get("mouseHardware") or {}
    cm_hw = hw.get("cameraHardware") or {}

    cards: list[dict[str, Any]] = []
    for dev in DEVICE_CATALOG:
        if dev.id == "eos_pro_ii_s":
            x_conn = bool(x_snap.get("connected"))
            h_conn = bool(h_snap.get("connected"))
            b_conn = bool(b_snap.get("connected"))
            pnp = bool(gp_hw.get("xinputDetected") or gp_hw.get("switchHidDetected") or gp_hw.get("receiverDetected"))
            connected = x_conn or h_conn
            if x_conn:
                transport = "USB / Wireless"
                hz = f"{(x_snap.get('polling') or {}).get('currentHz', 0):.0f} Hz"
                tone = "ok"
                status = "Connected"
            elif h_conn:
                transport = "Switch Mode" if h_snap.get("mode") == "switch_pro" else "Wired"
                hz = f"{h_snap.get('pollingHz', 0)} Hz"
                tone = "ok"
                status = "Connected"
            elif b_conn:
                transport = "Bluetooth"
                hz = "-"
                tone = "warn"
                status = "Bluetooth"
                connected = True
            elif gp_hw.get("receiverDetected"):
                transport = "Receiver Ready"
                hz = "-"
                tone = "warn"
                status = "Ready"
            else:
                transport = "Offline"
                hz = "-"
                tone = "idle"
                status = "Standby"

            bat_pct = b_snap.get("batteryPct")
            if bat_pct is None:
                bat_pct = (h_snap.get("battery") or {}).get("pct")
            bat_str = f"{bat_pct}%" if bat_pct is not None else ("Powered" if x_conn else "-")
            cards.append({
                "id": dev.id,
                "name": dev.name,
                "shortName": dev.short_name,
                "modelCode": dev.model_code,
                "category": dev.category,
                "accentHex": dev.accent_hex,
                "summary": dev.summary,
                "connectHint": dev.connect_hint,
                "connected": connected,
                "pnpDetected": pnp,
                "statusLabel": status,
                "statusTone": tone,
                "transport": transport,
                "metrics": [
                    {"label": "Speed", "value": hz},
                    {"label": "Battery", "value": bat_str},
                ],
            })

        elif dev.id == "crypto_wgc3":
            m_conn = bool(m_snap.get("connected"))
            pnp = bool(ms_hw.get("wgc3Detected"))
            cfg = m_snap.get("config") or {}
            bat = m_snap.get("battery") or {}
            dpi = cfg.get("activeDpi")
            pct = bat.get("pct")
            cards.append({
                "id": dev.id,
                "name": dev.name,
                "shortName": dev.short_name,
                "modelCode": dev.model_code,
                "category": dev.category,
                "accentHex": dev.accent_hex,
                "summary": dev.summary,
                "connectHint": dev.connect_hint,
                "connected": m_conn,
                "pnpDetected": pnp,
                "statusLabel": "Connected" if m_conn else ("Ready" if pnp else "Standby"),
                "statusTone": "ok" if m_conn else ("warn" if pnp else "idle"),
                "transport": _plain_mouse_link(bat.get("link"), m_conn),
                "metrics": [
                    {"label": "DPI", "value": f"{dpi} DPI" if dpi else "-"},
                    {"label": "Battery", "value": f"{pct}%" if pct is not None else "-"},
                ],
            })

        elif dev.id == "luminous_c30":
            c_conn = bool(c_snap.get("connected") or cm_hw.get("c30Detected"))
            uvc_count = len(c_snap.get("uvcControls") or [])
            res_str = c_snap.get("activeResolution") or "2K"
            preview_on = bool(c_snap.get("previewActive"))
            rec_on = bool(c_snap.get("recording"))
            if rec_on:
                status = "Recording"
                tone = "warn"
            elif preview_on:
                status = "Live"
                tone = "ok"
            elif c_conn:
                status = "Ready"
                tone = "ok"
            else:
                status = "Standby"
                tone = "idle"
            cards.append({
                "id": dev.id,
                "name": dev.name,
                "shortName": dev.short_name,
                "modelCode": dev.model_code,
                "category": dev.category,
                "accentHex": dev.accent_hex,
                "summary": dev.summary,
                "connectHint": dev.connect_hint,
                "connected": c_conn,
                "pnpDetected": bool(cm_hw.get("c30Detected")) or c_conn,
                "statusLabel": status,
                "statusTone": tone,
                "transport": "USB" if c_conn else "Offline",
                "metrics": [
                    {"label": "Resolution", "value": res_str if c_conn else "-"},
                ],
            })

        else:
            cards.append({
                "id": dev.id,
                "name": dev.name,
                "shortName": dev.short_name,
                "modelCode": dev.model_code,
                "category": dev.category,
                "accentHex": dev.accent_hex,
                "summary": dev.summary,
                "connectHint": dev.connect_hint,
                "connected": False,
                "pnpDetected": False,
                "statusLabel": "Standby",
                "statusTone": "idle",
                "transport": dev.transports[0] if dev.transports else "USB",
                "metrics": [],
            })

    online_count = sum(1 for c in cards if c["connected"])
    return {
        "devices": cards,
        "totalCount": len(cards),
        "connectedCount": online_count,
    }
