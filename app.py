"""Lightweight native Windows 11 desktop launcher for OpenFantech."""

from __future__ import annotations

import ctypes
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from backend.camera_bridge import CameraBridge
from backend.gamepad_hid_bridge import GamepadHidBridge
from backend.keylinker_ble import KeyLinkerBleManager
from backend.mouse_bridge import MouseBridge
from backend.xinput_bridge import XInputBridge

EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


def _setup_gui_streams(log_path: Path) -> None:
    """Ensure stdout/stderr are valid when launched via pythonw.exe without a console."""
    if sys.stdout is None or sys.stderr is None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(log_path, "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = fh
        if sys.stderr is None:
            sys.stderr = fh


def _set_app_user_model_id() -> None:
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("OpenFantech.Desktop")
    except Exception:
        pass


def _find_edge() -> str | None:
    for path in EDGE_CANDIDATES:
        if os.path.isfile(path):
            return path
    return shutil.which("msedge")


def _launch_web_window(url: str, profile_dir: Path) -> subprocess.Popen | None:
    edge = _find_edge()
    if edge:
        return subprocess.Popen(
            [
                edge,
                f"--app={url}",
                f"--user-data-dir={profile_dir}",
                "--window-size=1340,900",
                "--disable-features=msEdgeSidebarV2",
            ]
        )
    webbrowser.open(url)
    return None


def _compute_code_stamp(root: Path) -> int:
    mtimes: list[float] = []
    for p in (
        root / "app.py",
        *(root / "backend").glob("*.py"),
        *(root / "ui").glob("*.py"),
        *(root / "frontend").glob("*"),
    ):
        try:
            mtimes.append(p.stat().st_mtime)
        except OSError:
            pass
    return int(max(mtimes) * 1000) if mtimes else 0


def _terminate_pid(pid: int) -> None:
    if not pid or pid == os.getpid():
        return
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, creationflags=creationflags)
    except Exception:
        pass


def _wake_existing_native(ipc_port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", ipc_port), timeout=0.6) as conn:
            conn.sendall(b"SHOW\n")
            resp = conn.recv(64)
            return resp.startswith(b"OK")
    except Exception:
        return False


def _check_existing_instance(
    lock_file: Path,
    current_stamp: int,
    want_web: bool,
    force_restart: bool = False,
) -> dict | None:
    if not lock_file.is_file():
        return None
    try:
        info = json.loads(lock_file.read_text(encoding="utf-8"))
        pid = int(info.get("pid") or 0)
        stamp = int(info.get("codeStamp") or 0)
        mode = info.get("mode", "web")
        if force_restart or stamp != current_stamp or (want_web and mode != "web") or (not want_web and mode != "native"):
            _terminate_pid(pid)
            return None
        if mode == "native" and info.get("ipcPort"):
            if _wake_existing_native(int(info["ipcPort"])):
                return info
        elif mode == "web" and info.get("url"):
            base = str(info["url"]).rsplit("/", 1)[0]
            with urllib.request.urlopen(f"{base}/api/device-guide", timeout=0.6) as resp:
                if resp.status == 200:
                    return info
    except Exception:
        pass
    return None


def _start_ipc_listener(on_show) -> tuple[socket.socket, int, threading.Event]:
    stop_evt = threading.Event()
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(4)
    srv.settimeout(0.5)
    port = int(srv.getsockname()[1])

    def _loop() -> None:
        while not stop_evt.is_set():
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                try:
                    data = conn.recv(64)
                    if b"SHOW" in data:
                        on_show()
                        conn.sendall(b"OK\n")
                except Exception:
                    pass

    threading.Thread(target=_loop, daemon=True, name="OpenFantechIPC").start()
    return srv, port, stop_evt


def _run_native(root: Path, lock_file: Path, code_stamp: int, start_minimized: bool) -> int:
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QApplication

    from ui.main_window import MainWindow

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    qt_app = QApplication(sys.argv)
    qt_app.setQuitOnLastWindowClosed(False)

    bridge = XInputBridge()
    gamepad_hid = GamepadHidBridge()
    gamepad_ble = KeyLinkerBleManager()
    mouse_bridge = MouseBridge()
    camera_bridge = CameraBridge(captures_dir=root / "captures")

    bridge.start()
    gamepad_hid.start()
    mouse_bridge.start()
    camera_bridge.start()

    win_ref: list[MainWindow] = []

    def _stop_bridges() -> None:
        try:
            if lock_file.is_file():
                lock_file.unlink()
        except OSError:
            pass
        bridge.stop()
        gamepad_hid.stop()
        mouse_bridge.stop()
        camera_bridge.stop()

    ipc_sock, ipc_port, ipc_stop = _start_ipc_listener(
        lambda: win_ref[0].show_from_tray() if win_ref else None
    )

    win = MainWindow(
        root_dir=root,
        xinput_bridge=bridge,
        gamepad_hid=gamepad_hid,
        gamepad_ble=gamepad_ble,
        mouse_bridge=mouse_bridge,
        camera_bridge=camera_bridge,
        on_quit_callback=_stop_bridges,
        start_minimized=start_minimized,
    )
    win_ref.append(win)

    lock_file.write_text(
        json.dumps({"pid": os.getpid(), "mode": "native", "ipcPort": ipc_port, "codeStamp": code_stamp}),
        encoding="utf-8",
    )

    stop_sig = False

    def _handle_sig(_signum, _frame) -> None:
        nonlocal stop_sig
        stop_sig = True

    signal.signal(signal.SIGINT, _handle_sig)
    signal.signal(signal.SIGTERM, _handle_sig)

    sig_timer = QTimer()
    sig_timer.timeout.connect(lambda: win.quit_app() if stop_sig else None)
    sig_timer.start(250)

    try:
        return qt_app.exec()
    finally:
        ipc_stop.set()
        try:
            ipc_sock.close()
        except OSError:
            pass
        _stop_bridges()


def _run_web_mode(root: Path, runtime_dir: Path, lock_file: Path, code_stamp: int, headless: bool) -> int:
    from backend.server import start_server

    frontend_dir = root / "frontend"
    bridge = XInputBridge()
    gamepad_hid = GamepadHidBridge()
    gamepad_ble = KeyLinkerBleManager()
    mouse_bridge = MouseBridge()
    camera_bridge = CameraBridge(captures_dir=root / "captures")

    bridge.start()
    gamepad_hid.start()
    mouse_bridge.start()
    camera_bridge.start()

    server, port = start_server(
        frontend_dir=frontend_dir,
        bridge=bridge,
        port=0,
        gamepad_hid=gamepad_hid,
        gamepad_ble=gamepad_ble,
        mouse_bridge=mouse_bridge,
        camera_bridge=camera_bridge,
    )
    url = f"http://127.0.0.1:{port}/index.html"
    lock_file.write_text(
        json.dumps({"pid": os.getpid(), "mode": "web", "port": port, "url": url, "codeStamp": code_stamp}),
        encoding="utf-8",
    )

    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"OpenFantech (web mode) running at {url}")

    edge_proc: subprocess.Popen | None = None
    if not headless:
        edge_proc = _launch_web_window(url, runtime_dir)

    stop_requested = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop_requested.set())
    signal.signal(signal.SIGTERM, lambda *_: stop_requested.set())

    try:
        while not stop_requested.is_set():
            if edge_proc is not None and edge_proc.poll() is not None:
                break
            time.sleep(0.35)
    finally:
        try:
            if lock_file.is_file():
                lock_file.unlink()
        except OSError:
            pass
        bridge.stop()
        gamepad_hid.stop()
        mouse_bridge.stop()
        camera_bridge.stop()
        server.shutdown()
        server.server_close()

    return 0


def main() -> int:
    root = Path(__file__).resolve().parent
    runtime_dir = root / ".runtime"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    lock_file = runtime_dir / "instance.json"

    _setup_gui_streams(runtime_dir / "app.log")
    _set_app_user_model_id()

    headless = "--no-window" in sys.argv
    web_mode = "--web" in sys.argv or headless
    force_restart = "--restart" in sys.argv
    start_minimized = "--minimized" in sys.argv or "--tray" in sys.argv
    code_stamp = _compute_code_stamp(root)

    existing = _check_existing_instance(lock_file, code_stamp, want_web=web_mode, force_restart=force_restart)
    if existing:
        if web_mode and not headless and existing.get("url"):
            _launch_web_window(existing["url"], runtime_dir)
        return 0

    if web_mode:
        return _run_web_mode(root, runtime_dir, lock_file, code_stamp, headless=headless)
    return _run_native(root, lock_file, code_stamp, start_minimized=start_minimized)


if __name__ == "__main__":
    raise SystemExit(main())
