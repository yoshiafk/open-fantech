# OpenFantech

Local Windows desktop utility for Fantech peripherals without vendor bloat or background telemetry. Built with `PySide6` on the calm **Washi & Moss** theme (Light default with Slate-Sage Dark mode toggle), a system tray, and an optional loopback web mode (`--web`). Technical diagnostics stay tucked inside collapsible **Advanced** sections.

Suggested GitHub repository name: `open-fantech`

## Supported Peripherals

| Device | Model | Transports | Capabilities |
| :--- | :--- | :--- | :--- |
| Fantech EOS PRO II S | `WGP15V2S` | XInput 2.4GHz / USB-C, Switch Pro HID, KeyLinker BLE | Live button/axis visualizer, polling rate & jitter sparkline, 72-sector stick circularity lab, hair-trigger peak tester, dual rumble test, 6-axis gyro (NS mode), BLE GATT config (RGB, deadzones, M1/M2 paddles, turbo) |
| Fantech Crypto Wireless | `WGC3` | 2.4GHz StrikeSpeed, USB-C wired, CompX `0x3554:0xF501` HID | Raw Input 125-1000 Hz polling rate, 6-button visualizer, CPI distance calibrator, live battery/voltage, 6-stage DPI & RGB editor, debounce (1-30 ms), wireless RGB toggle, onboard EEPROM button remapping |
| Fantech Luminous C30 | `C30` | USB 2.0 UVC Video, DirectShow ProcAmp, USB Audio | Preview up to 2560x1440 @ 25 fps or 1920x1080 @ 30 fps, mirror/flip/3x3 framing grid, digital zoom (1.0x-2.5x), privacy shutter, local PNG snapshots & MP4 recordings in `captures/`, live UVC image controls, dual omni mic VU meter |

## Quick Start (Windows 11 / 10)

```powershell
pip install -r requirements.txt
python app.py
```

### Launch Modes

```powershell
python app.py              # Native PySide6 window + system tray (default)
python app.py --minimized  # Start quietly in the Windows system tray
python app.py --web        # Launch local HTTP/SSE server + Edge app window
python app.py --no-window  # Run headless local HTTP/SSE server only
python app.py --restart    # Replace any existing running instance
```

You can also double-click `Launch OpenFantech.vbs` (console-free) or `Launch OpenFantech.bat`.

### Desktop & Start Menu Shortcuts

```powershell
python install_shortcuts.py
python install_shortcuts.py --uninstall
```

Installing creates `OpenFantech` shortcuts on the Desktop and Start Menu and removes legacy shortcuts named `Fantech Control Center` or `Fantech EOS PRO II S Control Center`.

## Architecture

- `app.py`: Single-instance launcher with IPC wake-up, native PySide6 mode, and `--web` mode.
- `backend/device_registry.py`: Extensible `DeviceDescriptor` catalog and live status summary builder.
- `backend/device_discovery.py`: Windows PnP, Bluetooth, and USB interface inspection.
- `backend/xinput_bridge.py`: High-rate XInput polling and dual vibration motor control.
- `backend/gamepad_hid_bridge.py`: Switch Pro / DirectInput HID parser (including 6-axis IMU).
- `backend/keylinker_ble.py`: Async `bleak` BLE GATT configurator for EOS PRO II S.
- `backend/mouse_bridge.py`: Windows `WM_INPUT` telemetry and CompX `0x3554` EEPROM read/write driver for WGC3.
- `backend/camera_bridge.py`: DirectShow `IAMVideoProcAmp` UVC controls and capture management for C30.
- `backend/server.py`: Loopback HTTP + Server-Sent Events server backing `--web`.
- `ui/`: Pure `PySide6` views with lazy workspace loading (`theme.py`, `widgets.py`, `main_window.py`, `hub_view.py`, `gamepad_view.py`, `mouse_view.py`, `camera_view.py`).
- `frontend/`: Optional `--web` interface sharing the same tokens defined in [DESIGN.md](DESIGN.md).
- `assets/generate_icon.py`: Zero-dependency generator for `assets/app.ico` and `assets/app.png`.

### Keyboard Shortcuts (Native UI)

- `Ctrl+1`: Device Hub
- `Ctrl+2`: EOS PRO II S
- `Ctrl+3`: Crypto WGC3
- `Ctrl+4`: Luminous C30
- `Ctrl+5`: System & PnP Diagnostics
- `F5`: Rescan hardware

### Adding Another Device

1. Append a `DeviceDescriptor` entry to `DEVICE_CATALOG` in `backend/device_registry.py` (or call `register_device()`).
2. Add its live status branch inside `build_hub_summary()`.
3. Create a workspace page under `ui/` and register it in `MainWindow._get_or_create_page()`.

## Design System

Visual tokens, typography, WCAG AA contrast verification, and dial choices live in [DESIGN.md](DESIGN.md).

## Verification

```powershell
python -m unittest tests/test_app.py -v
```

Note: Hardware-specific assertions (`test_hardware_discovery`, `test_wgc3_live_compx_and_protocol_helpers`, `test_camera_bridge_uvc`) check live USB/HID peripherals currently attached to the machine.
