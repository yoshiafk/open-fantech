"""Install or remove Windows Desktop and Start Menu shortcuts for OpenFantech."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

APP_NAME = "OpenFantech"
LEGACY_APP_NAMES = (
    "Fantech Control Center",
    "Fantech EOS PRO II S Control Center",
)


def _find_pythonw() -> Path:
    exe = Path(sys.executable)
    candidate = exe.with_name("pythonw.exe")
    if candidate.is_file():
        return candidate
    return exe


def _create_shortcut(lnk_path: Path, target: Path, arguments: str, work_dir: Path, icon_path: Path) -> None:
    lnk_path.parent.mkdir(parents=True, exist_ok=True)
    ps = f"""
$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut('{str(lnk_path).replace("'", "''")}')
$sc.TargetPath = '{str(target).replace("'", "''")}'
$sc.Arguments = '{arguments.replace("'", "''")}'
$sc.WorkingDirectory = '{str(work_dir).replace("'", "''")}'
$sc.IconLocation = '{str(icon_path).replace("'", "''")},0'
$sc.Description = 'OpenFantech: local peripheral utility for EOS PRO II S, Crypto WGC3, and Luminous C30'
$sc.Save()
"""
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
        check=True,
    )


def _get_windows_folder(known_name: str) -> Path:
    ps = f"[Environment]::GetFolderPath('{known_name}')"
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        check=True,
        capture_output=True,
        text=True,
    )
    return Path(res.stdout.strip())


def main() -> int:
    parser = argparse.ArgumentParser(description="Install or remove Windows desktop/Start Menu shortcuts.")
    parser.add_argument("--uninstall", action="store_true", help="Remove existing shortcuts.")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent
    desktop_dir = _get_windows_folder("Desktop")
    programs_dir = _get_windows_folder("Programs")
    desktop_lnk = desktop_dir / f"{APP_NAME}.lnk"
    start_menu_lnk = programs_dir / f"{APP_NAME}.lnk"
    legacy_lnks = (
        *(desktop_dir / f"{name}.lnk" for name in LEGACY_APP_NAMES),
        *(programs_dir / f"{name}.lnk" for name in LEGACY_APP_NAMES),
    )

    if args.uninstall:
        for p in (desktop_lnk, start_menu_lnk, *legacy_lnks):
            if p.is_file():
                p.unlink()
                print(f"Removed: {p}")
            else:
                print(f"Not found: {p}")
        return 0

    for old in legacy_lnks:
        if old.is_file():
            old.unlink()
            print(f"Removed legacy shortcut: {old}")

    icon_path = root / "assets" / "app.ico"
    if not icon_path.is_file():
        from assets.generate_icon import build_icons
        build_icons(root / "assets")

    # Cache the icon locally so shortcuts keep rendering even before WSL starts.
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        cached_icon_dir = Path(local_app_data) / APP_NAME
        cached_icon_dir.mkdir(parents=True, exist_ok=True)
        cached_icon_path = cached_icon_dir / "app.ico"
        shutil.copy2(icon_path, cached_icon_path)
        shortcut_icon_path = cached_icon_path
    else:
        shortcut_icon_path = icon_path

    pythonw = _find_pythonw()
    app_script = root / "app.py"
    arguments = f'"{app_script}"'

    for lnk in (desktop_lnk, start_menu_lnk):
        _create_shortcut(lnk, pythonw, arguments, root, shortcut_icon_path)
        print(f"Created shortcut: {lnk}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
