"""Windows PnP USB/HID/Bluetooth hardware discovery and Fantech device profiles."""

from __future__ import annotations

import json
import subprocess
from typing import Any

EOS_PRO_II_S_PROFILE: dict[str, Any] = {
    "model": "Fantech EOS PRO II S",
    "modelCode": "WGP15V2S",
    "layout": "Xbox Asymmetric",
    "features": [
        "K-Silver TMR Hall-Effect Anti-Drift Thumbsticks",
        "Hall-Effect Analog Triggers with Physical Hair-Trigger Locks",
        "Mechanical ABXY Face Buttons & Mechanical D-Pad",
        "1000Hz Polling Rate (2.4GHz StrikeSpeed Dongle & Wired USB-C)",
        "1000mAh Li-ion Battery (up to ~26h depending on RGB/rumble)",
        "Dual Rear Macro Paddles (M1 / M2) + Share + Turbo + 6-Axis Gyroscope",
        "4-Zone RGB Thumbstick & Accent Lighting",
    ],
    "transports": {
        "xinput_usb_24g": {
            "name": "PC XInput (Wired USB-C / 2.4GHz StrikeSpeed Receiver)",
            "protocol": "XInput (VID_045E&PID_028E / xusb22)",
            "pollingRateHz": 1000,
            "supportedInApp": [
                "15 XInput buttons: A, B, X, Y, LB, RB, Select, Start, Home/Guide, L3, R3, D-Pad",
                "Dual Hall-effect triggers (LT/RT) & TMR sticks (LX/LY/RX/RY)",
                "Real-time 1000Hz polling rate, jitter analyzer, circularity error %",
                "Dual vibration motors & haptic presets",
            ],
            "hardwareCeiling": [
                "Share, Turbo, unmapped M1/M2 paddles, 6-axis Gyro, and RGB are not carried in Microsoft's XInput packet.",
                "Flip the controller's rear mode switch to NS (Switch) for native USB/BT Capture + 6-Axis Gyro, or turn on Bluetooth for KeyLinker BLE config.",
            ],
        },
        "hid_switch_dinput": {
            "name": "Switch Pro / DirectInput HID Mode",
            "protocol": "USB / Bluetooth HID (VID_057E&PID_2009 or HID Gamepad)",
            "supportedInApp": [
                "All face/shoulder/stick buttons + Capture/Share button",
                "Live 6-Axis Gyroscope & Accelerometer (Pitch / Roll / Yaw)",
                "HID battery level & charging indicator",
            ],
        },
        "ble_keylinker": {
            "name": "KeyLinker BLE GATT Channel",
            "protocol": "Bluetooth LE GATT (ShenZhen ZhiXu KeyLinker stack)",
            "supportedInApp": [
                "RGB lighting mode, color, brightness",
                "M1 / M2 rear paddle remapping & macros",
                "Turbo speed, stick/trigger deadzones, rumble intensity & battery %",
            ],
        },
    },
    "shortcuts": [
        {
            "category": "Calibration",
            "title": "TMR Stick & Trigger Calibration",
            "combo": "Turbo + Home + Start",
            "steps": "Hold Turbo + Home + Start together, slowly rotate both sticks full 360° and pull LT/RT fully 3 times, then press Select to save & exit.",
        },
        {
            "category": "Input Swap",
            "title": "Left Stick ↔ D-Pad Swap",
            "combo": "Share (Double Tap)",
            "steps": "Press Share twice to swap the Left Thumbstick to act as D-Pad; double-tap Share again to revert.",
        },
        {
            "category": "Lighting",
            "title": "Cycle RGB Lighting Mode",
            "combo": "Start + Left D-Pad",
            "steps": "Cycles through Running RGB, Wake, Breathing, and Static lighting modes.",
        },
        {
            "category": "Lighting",
            "title": "Change Static RGB Color",
            "combo": "Start + Right D-Pad",
            "steps": "While in Static lighting mode, cycles through preset colors.",
        },
        {
            "category": "Lighting",
            "title": "Adjust RGB Brightness",
            "combo": "Select + Up / Down D-Pad",
            "steps": "Steps LED brightness up or down (including off).",
        },
        {
            "category": "Macros",
            "title": "Record Rear Paddle Macro (M1 / M2)",
            "combo": "Turbo + Rear Paddle (M1 or M2)",
            "steps": "Hold Turbo + target paddle until LEDs 2 & 3 blink, press up to 21 inputs, then tap the paddle again to save.",
        },
        {
            "category": "Macros",
            "title": "Erase Rear Paddle Macro",
            "combo": "Turbo + Rear Paddle (twice)",
            "steps": "Hold Turbo + target paddle to enter record mode, then tap the paddle immediately with no inputs to clear.",
        },
        {
            "category": "Turbo",
            "title": "Assign / Speed / Clear Turbo",
            "combo": "Turbo + Button (or R-Stick Up/Down)",
            "steps": "Hold Turbo + button for Turbo (repeat for Auto-Turbo). Hold Turbo + Right Stick Up/Down for speed; hold Turbo 5s to clear.",
        },
        {
            "category": "System",
            "title": "Factory Reset",
            "combo": "Hold Home (10 seconds)",
            "steps": "Restores onboard profiles, mappings, and settings to factory defaults if the controller becomes unresponsive.",
        },
    ],
}

CRYPTO_WGC3_PROFILE: dict[str, Any] = {
    "model": "Fantech Crypto Wireless",
    "modelCode": "WGC3",
    "vid": "0x3554",
    "pid": "0xF501",
    "sensor": "PixArt PMW3325 Optical Sensor",
    "maxDpi": 10000,
    "maxPollingHz": 1000,
    "buttonsCount": 6,
    "batteryMah": 300,
    "features": [
        "PixArt PMW3325 Sensor (200 – 10,000 DPI, 100 IPS, 20G)",
        "1000 Hz StrikeSpeed 2.4GHz Wireless & Wired USB-C",
        "Huano 20M Mechanical Switches (6 Programmable Buttons)",
        "300 mAh Li-ion Battery (up to ~40h) + Eco Mode Toggle",
        "CompX 0x3554 Vendor HID Channel (UP:FF02_U:0002) for Live Battery & EEPROM Config",
    ],
}

LUMINOUS_C30_PROFILE: dict[str, Any] = {
    "model": "Fantech Luminous C30",
    "modelCode": "C30",
    "vid": "0x1D6C",
    "pid": "0x1278",
    "sensor": "4MP Quad HD CMOS",
    "maxResolution": "2560 × 1440 (25 fps)",
    "maxFps": 30,
    "fovDeg": 106,
    "focusType": "Fixed Focus (5-Layer Glass Lens)",
    "audio": "Built-in Dual Omnidirectional Microphones",
    "features": [
        "Quad HD 1440p (2560 × 1440 @ 25 fps) & 1080p Full HD (@ 30 fps) UVC Video",
        "106° Ultra-Wide Field of View with 5-Layer Anti-Glare Glass Lens",
        "DirectShow UVC Image Tuning (Brightness, Contrast, Saturation, Sharpness, White Balance, Gain)",
        "Built-in Dual Omnidirectional USB Microphones (MI_02)",
        "Plug-and-Play USB 2.0 UVC + Snapshot & Video Capture Studio",
    ],
}


def _run_ps_json(script: str, timeout: float = 8.0) -> Any:
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True,
        text=True,
        timeout=timeout,
        creationflags=creationflags,
    )
    out = proc.stdout.strip()
    if not out:
        return None
    return json.loads(out)


def inspect_windows_hardware() -> dict[str, Any]:
    """Discover EOS PRO II S gamepad, Crypto WGC3 mouse, Luminous C30 camera, and Bluetooth state."""
    ps_script = r"""
$ErrorActionPreference = 'SilentlyContinue'
$devs = Get-PnpDevice -PresentOnly | Where-Object {
    $_.InstanceId -match 'VID_045E&PID_028E|VID_1A34&PID_F517|VID_057E&PID_2009|VID_3554&PID_F501|VID_1D6C&PID_1278' -or
    $_.Class -in @('XnaComposite','XboxComposite','Bluetooth') -or
    ($_.Class -in @('Camera','Image','MEDIA','AudioEndpoint') -and $_.FriendlyName -match 'Fantech|Luminous|C30') -or
    ($_.Class -eq 'HIDClass' -and $_.FriendlyName -match 'game controller|Xbox|Gamepad|Fantech|Pro Controller|Receiver Update')
} | Select-Object Status, Class, FriendlyName, InstanceId, Manufacturer

$btRadio = $null
try {
    $btStatus = (Get-PnpDevice -Class Bluetooth -PresentOnly | Select-Object -First 1).Status
    $btRadio = $btStatus
} catch {}

@{
    devices = @($devs)
    bluetoothAdapterStatus = $btRadio
} | ConvertTo-Json -Depth 4
"""
    try:
        data = _run_ps_json(ps_script, timeout=12.0) or {}
    except Exception as exc:
        return {
            "devices": [],
            "detectedModel": "Unknown",
            "dongleDetected": False,
            "gamepadHardware": {"xinputDetected": False, "receiverDetected": False, "switchHidDetected": False},
            "mouseHardware": {"wgc3Detected": False, "vendorChannelDetected": False},
            "cameraHardware": {
                "c30Detected": False,
                "videoInterfaceDetected": False,
                "audioInterfaceDetected": False,
                "audioEndpointActive": False,
                "detectedModel": "Not Detected",
            },
            "bluetoothAdapterStatus": "Unknown",
            "error": str(exc),
        }

    devices = data.get("devices") or []
    if isinstance(devices, dict):
        devices = [devices]

    xinput_detected = any("VID_045E&PID_028E" in (d.get("InstanceId") or "") for d in devices)
    receiver_detected = any("VID_1A34&PID_F517" in (d.get("InstanceId") or "") for d in devices)
    switch_detected = any("VID_057E&PID_2009" in (d.get("InstanceId") or "") for d in devices)
    ble_paired = any("BTHLE\\DEV_" in (d.get("InstanceId") or "").upper() and "EOS" in (d.get("FriendlyName") or "").upper() for d in devices)
    ble_paired_only = ble_paired and not xinput_detected and not switch_detected
    wgc3_detected = any("VID_3554&PID_F501" in (d.get("InstanceId") or "") for d in devices)
    wgc3_vendor = any(
        "VID_3554&PID_F501" in (d.get("InstanceId") or "") and "COL05" in (d.get("InstanceId") or "").upper()
        for d in devices
    )
    c30_devs = [
        d for d in devices
        if "VID_1D6C&PID_1278" in (d.get("InstanceId") or "").upper()
        or "LUMINOUS" in (d.get("FriendlyName") or "").upper()
    ]
    c30_detected = bool(c30_devs)
    c30_video = any(
        (d.get("Class") or "") in ("Camera", "Image") or "MI_00" in (d.get("InstanceId") or "").upper()
        for d in c30_devs
    )
    c30_audio = any(
        (d.get("Class") or "") == "MEDIA" or "MI_02" in (d.get("InstanceId") or "").upper()
        for d in c30_devs
    )
    c30_audio_ep = any(
        (d.get("Class") or "") == "AudioEndpoint" and (d.get("Status") or "") == "OK"
        for d in c30_devs
    )
    bt_adapters = [d for d in devices if (d.get("Class") or "") == "Bluetooth"]

    if xinput_detected and receiver_detected:
        gp_model = "Fantech EOS PRO II S (Wired XInput + 2.4GHz Receiver)"
    elif xinput_detected:
        gp_model = "Fantech EOS PRO II S (XInput Mode)"
    elif switch_detected:
        gp_model = "Fantech EOS PRO II S (Switch Pro HID Mode)"
    elif ble_paired_only:
        gp_model = "Fantech EOS PRO II S (BLE Config Paired: pair 'Pro Controller' for HID)"
    elif receiver_detected:
        gp_model = "Fantech 2.4GHz Receiver (Idle / Waiting for Link)"
    else:
        gp_model = "No Gamepad Detected"

    return {
        "devices": devices,
        "dongleDetected": xinput_detected or receiver_detected or switch_detected,
        "detectedModel": gp_model,
        "gamepadHardware": {
            "xinputDetected": xinput_detected,
            "receiverDetected": receiver_detected,
            "switchHidDetected": switch_detected,
            "blePairedOnly": ble_paired_only,
            "detectedModel": gp_model,
        },
        "mouseHardware": {
            "wgc3Detected": wgc3_detected,
            "vendorChannelDetected": wgc3_vendor,
            "detectedModel": "Fantech Crypto Wireless WGC3 (VID_3554&PID_F501)" if wgc3_detected else "Not Detected",
        },
        "cameraHardware": {
            "c30Detected": c30_detected,
            "videoInterfaceDetected": c30_video,
            "audioInterfaceDetected": c30_audio,
            "audioEndpointActive": c30_audio_ep,
            "detectedModel": "Fantech Luminous C30 (VID_1D6C&PID_1278)" if c30_detected else "Not Detected",
        },
        "bluetoothAdapterStatus": data.get("bluetoothAdapterStatus") or "Unavailable",
        "bluetoothAdapters": [d.get("FriendlyName") for d in bt_adapters if d.get("FriendlyName")],
    }


def scan_ble_advertisements(duration_sec: int = 4) -> dict[str, Any]:
    """Scan nearby BLE advertisements via bleak (WinRT) with PowerShell fallback."""
    dur = max(2, min(8, int(duration_sec)))
    try:
        from backend.keylinker_ble import scan_ble_sync
        return scan_ble_sync(duration_sec=dur)
    except Exception:
        pass

    ps_script = rf"""
$ErrorActionPreference = 'Stop'
try {{
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    [Windows.Devices.Bluetooth.Advertisement.BluetoothLEAdvertisementWatcher,Windows.Devices.Bluetooth,ContentType=WindowsRuntime] | Out-Null
    $watcher = New-Object Windows.Devices.Bluetooth.Advertisement.BluetoothLEAdvertisementWatcher
    $watcher.ScanningMode = 'Active'
    $seen = @{{}}
    $handler = [Windows.Foundation.TypedEventHandler[Windows.Devices.Bluetooth.Advertisement.BluetoothLEAdvertisementWatcher,Windows.Devices.Bluetooth.Advertisement.BluetoothLEAdvertisementReceivedEventArgs]]{{
        param($s, $e)
        $addr = ('{{0:X12}}' -f $e.BluetoothAddress)
        $name = $e.Advertisement.LocalName
        $uuids = @($e.Advertisement.ServiceUuids | ForEach-Object {{ $_.ToString() }})
        if (-not $seen.ContainsKey($addr) -or ($name -and -not $seen[$addr].name)) {{
            $seen[$addr] = @{{
                address = $addr
                rssi = $e.RawSignalStrengthInDBm
                name = $name
                serviceUuids = $uuids
            }}
        }}
    }}
    $null = $watcher.add_Received($handler)
    $watcher.Start()
    Start-Sleep -Seconds {dur}
    $watcher.Stop()
    @{{ ok = $true; devices = @($seen.Values) }} | ConvertTo-Json -Depth 4
}} catch {{
    @{{ ok = $false; error = $_.Exception.Message; devices = @() }} | ConvertTo-Json -Depth 4
}}
"""
    try:
        res = _run_ps_json(ps_script, timeout=dur + 6.0)
        if not res:
            return {"ok": False, "error": "Empty response from BLE watcher.", "devices": []}
        devices = res.get("devices") or []
        if isinstance(devices, dict):
            devices = [devices]
        for d in devices:
            name = (d.get("name") or "").lower()
            d["likelyController"] = any(
                k in name for k in ("fantech", "eos", "wgp", "keylinker", "gamepad", "xbox", "controller", "pro", "xpert")
            )
        devices.sort(key=lambda x: (not x["likelyController"], -(x.get("rssi") or -120)))
        return {"ok": bool(res.get("ok")), "error": res.get("error", ""), "devices": devices}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "devices": []}
