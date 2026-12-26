"""Lightweight pure-PySide6 Washi & Moss window & system tray for OpenFantech."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QCursor, QIcon, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from backend.camera_bridge import CameraBridge
from backend.device_discovery import inspect_windows_hardware
from backend.device_registry import build_hub_summary
from ui.hub_view import DeviceHubPage
from ui.theme import (
    StatusPill,
    apply_studio_theme,
    apply_windows_titlebar_theme,
    build_window_qss,
    get_palette,
    is_dark_theme,
    make_button,
    ui_font,
)


def _trim_working_set() -> None:
    """Release unused physical pages back to Windows when minimized to tray."""
    try:
        psapi = ctypes.WinDLL("psapi")
        k32 = ctypes.WinDLL("kernel32")
        k32.GetCurrentProcess.restype = wt.HANDLE
        psapi.EmptyWorkingSet.argtypes = [wt.HANDLE]
        psapi.EmptyWorkingSet(k32.GetCurrentProcess())
    except Exception:
        pass


def _build_tray_icon(icon_path: Path) -> QIcon:
    if icon_path.is_file():
        ic = QIcon(str(icon_path))
        if not ic.isNull():
            return ic
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#F5F2EB"))
    p.drawRoundedRect(4, 4, 56, 56, 14, 14)
    p.setPen(QPen(QColor("#1C1B18"), 5.0))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(32, 32), 16, 16)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#2B594B"))
    p.drawEllipse(QPointF(42, 20), 6, 6)
    p.end()
    return QIcon(pix)


def _make_nav_icon(kind: str, color_hex: str, online: bool = False) -> QIcon:
    """Crisp HiDPI QPainter nav icon with optional live connection dot."""
    dpr = 2.0
    pix = QPixmap(int(16 * dpr), int(16 * dpr))
    pix.setDevicePixelRatio(dpr)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(QPen(QColor(color_hex), 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)

    if kind == "hub":
        for x, y in ((2, 2), (9, 2), (2, 9), (9, 9)):
            p.drawRoundedRect(QRectF(x, y, 5, 5), 1.4, 1.4)
    elif kind == "gamepad":
        body = QPainterPath()
        body.moveTo(5.2, 4.0)
        body.cubicTo(3.4, 4.0, 2.2, 5.6, 1.5, 9.6)
        body.cubicTo(1.1, 11.9, 2.3, 12.8, 3.8, 11.5)
        body.lineTo(5.5, 9.9)
        body.quadTo(8.0, 9.4, 10.5, 9.9)
        body.lineTo(12.2, 11.5)
        body.cubicTo(13.7, 12.8, 14.9, 11.9, 14.5, 9.6)
        body.cubicTo(13.8, 5.6, 12.6, 4.0, 10.8, 4.0)
        body.quadTo(8.0, 4.6, 5.2, 4.0)
        body.closeSubpath()
        p.drawPath(body)
        # D-pad cross on left
        p.drawLine(QPointF(3.9, 7.1), QPointF(6.1, 7.1))
        p.drawLine(QPointF(5.0, 6.0), QPointF(5.0, 8.2))
        # Filled face dots on right
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color_hex))
        p.drawEllipse(QPointF(10.6, 6.4), 0.78, 0.78)
        p.drawEllipse(QPointF(11.9, 7.7), 0.78, 0.78)
    elif kind == "mouse":
        p.drawRoundedRect(QRectF(4, 1.5, 8, 13), 4, 4)
        p.drawLine(QPointF(8, 1.5), QPointF(8, 6.5))
    elif kind == "camera":
        p.drawRoundedRect(QRectF(1.5, 3.5, 13, 8.5), 2.5, 2.5)
        p.drawEllipse(QPointF(8, 7.7), 2.3, 2.3)
        p.drawLine(QPointF(5, 13.5), QPointF(11, 13.5))
    elif kind == "theme":
        p.drawEllipse(QPointF(8, 8), 3.2, 3.2)
        for dx, dy in ((0, -5.5), (0, 5.5), (-5.5, 0), (5.5, 0)):
            p.drawLine(QPointF(8 + dx * 0.78, 8 + dy * 0.78), QPointF(8 + dx, 8 + dy))
    else:
        p.drawEllipse(QPointF(8, 8), 5.8, 5.8)
        p.drawLine(QPointF(8, 7.2), QPointF(8, 11.0))
        p.drawPoint(QPointF(8, 5.2))

    if online and kind in ("gamepad", "mouse", "camera"):
        pal = get_palette()
        p.setPen(QPen(QColor(pal["card"]), 1.2))
        p.setBrush(QColor(pal["green"]))
        p.drawEllipse(QPointF(13.0, 3.0), 2.7, 2.7)

    p.end()
    return QIcon(pix)


class _AsyncDispatch(QObject):
    done = Signal(object, object)


class MainWindow(QMainWindow):
    """OpenFantech desktop window with calm sidebar, lazy workspaces, and system tray."""

    _show_requested = Signal()

    def __init__(
        self,
        root_dir: Path,
        xinput_bridge: Any,
        gamepad_hid: Any,
        gamepad_ble: Any,
        mouse_bridge: Any,
        camera_bridge: Any | None = None,
        on_quit_callback: Callable[[], None] | None = None,
        start_minimized: bool = False,
        enable_tray: bool = True,
    ) -> None:
        apply_studio_theme(False)
        super().__init__()

        self.root_dir = root_dir
        self.xinput = xinput_bridge
        self.gamepad_hid = gamepad_hid
        self.gamepad_ble = gamepad_ble
        self.mouse = mouse_bridge
        self.camera = camera_bridge or CameraBridge(captures_dir=root_dir / "captures")
        self._on_quit_callback = on_quit_callback
        self._enable_tray = enable_tray
        self._force_quit = False
        self._closing = False
        self._sidebar_collapsed = False
        self._scanning = False
        self._online_map: dict[str, bool] = {}

        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="OpenFantechWorker")
        self._dispatch = _AsyncDispatch(self)
        self._dispatch.done.connect(self._on_async_result, Qt.ConnectionType.QueuedConnection)
        self._show_requested.connect(self._restore_window, Qt.ConnectionType.QueuedConnection)

        self._latest_hw: dict[str, Any] = {}
        self._last_ctx_badge = ("", "")
        self._active_key = "hub"
        self._timer_interval_ms = 500

        self.setWindowTitle("OpenFantech")
        self.resize(1320, 840)
        self.setMinimumSize(1020, 680)

        icon_path = self.root_dir / "assets" / "app.ico"
        app_icon = _build_tray_icon(icon_path)
        self.setWindowIcon(app_icon)

        root = QWidget(self)
        root.setObjectName("centralRoot")
        self.setCentralWidget(root)
        shell = QHBoxLayout(root)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)

        # Quiet sidebar with whitespace grouping
        self.sidebar = QWidget(root)
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(204)
        sb_lay = QVBoxLayout(self.sidebar)
        sb_lay.setContentsMargins(12, 18, 12, 16)
        sb_lay.setSpacing(4)

        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(4, 0, 0, 0)
        brand_row.setSpacing(9)
        self.brand_icon_lbl = QLabel(self.sidebar)
        self.brand_icon_lbl.setPixmap(app_icon.pixmap(24, 24))
        self.brand_icon_lbl.setFixedSize(24, 24)
        brand_row.addWidget(self.brand_icon_lbl)

        self.brand_txt_host = QWidget(self.sidebar)
        brand_txt_col = QVBoxLayout(self.brand_txt_host)
        brand_txt_col.setContentsMargins(0, 0, 0, 0)
        brand_txt_col.setSpacing(0)
        self.lbl_brand = QLabel("OpenFantech", self.brand_txt_host)
        self.lbl_brand.setFont(ui_font(12, bold=True))
        brand_txt_col.addWidget(self.lbl_brand)
        brand_row.addWidget(self.brand_txt_host, 1)

        self.btn_collapse = make_button("≡", "ghost", self.sidebar)
        self.btn_collapse.setFixedSize(28, 28)
        self.btn_collapse.setStyleSheet("padding: 0px; font-size: 14px; border-color: transparent;")
        self.btn_collapse.setAccessibleName("Toggle sidebar")
        self.btn_collapse.setToolTip("Collapse sidebar")
        self.btn_collapse.clicked.connect(self._toggle_sidebar)
        brand_row.addWidget(self.btn_collapse)
        sb_lay.addLayout(brand_row)
        sb_lay.addSpacing(22)

        self._nav_buttons: dict[str, QPushButton] = {}
        sb_lay.addWidget(self._create_nav_btn("hub", "Devices", "hub", "Ctrl+1"))
        sb_lay.addSpacing(14)

        for key, title, icon_kind, shortcut in (
            ("eos_pro_ii_s", "EOS PRO II S", "gamepad", "Ctrl+2"),
            ("crypto_wgc3", "Crypto WGC3", "mouse", "Ctrl+3"),
            ("luminous_c30", "Luminous C30", "camera", "Ctrl+4"),
        ):
            sb_lay.addWidget(self._create_nav_btn(key, title, icon_kind, shortcut))

        sb_lay.addStretch(1)

        divider = QFrame(self.sidebar)
        divider.setObjectName("SidebarDivider")
        sb_lay.addWidget(divider)
        sb_lay.addSpacing(8)

        self.btn_theme = QPushButton("Dark Mode", self.sidebar)
        self.btn_theme.setObjectName("NavBtn")
        self.btn_theme.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_theme.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.btn_theme.setAccessibleName("Toggle color theme")
        self.btn_theme.setToolTip("Switch between Light and Dark mode")
        self.btn_theme.setIconSize(QSize(16, 16))
        self.btn_theme.clicked.connect(self.toggle_theme)
        sb_lay.addWidget(self.btn_theme)

        sb_lay.addWidget(self._create_nav_btn("system", "System", "system", "Ctrl+5"))
        shell.addWidget(self.sidebar)

        # Main column: calm header bar + lazy page stack
        right_col = QWidget(root)
        right_lay = QVBoxLayout(right_col)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(0)

        self.top_header = QWidget(right_col)
        self.top_header.setObjectName("TopHeader")
        self.top_header.setFixedHeight(56)
        hdr_lay = QHBoxLayout(self.top_header)
        hdr_lay.setContentsMargins(28, 0, 28, 0)
        hdr_lay.setSpacing(10)

        self.btn_back = make_button("← Devices", "back", self.top_header)
        self.btn_back.setAccessibleName("Back to Devices")
        self.btn_back.setToolTip("Back to Devices (Ctrl+1)")
        self.btn_back.clicked.connect(lambda: self.switch_to_key("hub"))
        self.btn_back.setVisible(False)
        hdr_lay.addWidget(self.btn_back)

        self.lbl_view = QLabel("Devices", self.top_header)
        self.lbl_view.setFont(ui_font(11, bold=True))
        hdr_lay.addWidget(self.lbl_view)
        hdr_lay.addStretch(1)

        self.combo_slot = QComboBox(self.top_header)
        self.combo_slot.setAccessibleName("Controller slot")
        self.combo_slot.addItems(["Player 1", "Player 2", "Player 3", "Player 4"])
        self.combo_slot.setFixedWidth(100)
        self.combo_slot.currentIndexChanged.connect(lambda idx: self.xinput.set_active_slot(idx))
        self.combo_slot.setVisible(False)
        hdr_lay.addWidget(self.combo_slot)

        self.badge_active = StatusPill("Checking", "idle", self.top_header)
        hdr_lay.addWidget(self.badge_active)

        self.btn_rescan = make_button("Refresh", "ghost", self.top_header)
        self.btn_rescan.setToolTip("Check connected devices (F5)")
        self.btn_rescan.clicked.connect(self.rescan_hardware)
        self.btn_rescan.setVisible(False)
        hdr_lay.addWidget(self.btn_rescan)
        right_lay.addWidget(self.top_header)

        self.stackedWidget = QStackedWidget(right_col)
        right_lay.addWidget(self.stackedWidget, 1)
        shell.addWidget(right_col, 1)

        for seq, key in (
            ("Ctrl+1", "hub"),
            ("Ctrl+2", "eos_pro_ii_s"),
            ("Ctrl+3", "crypto_wgc3"),
            ("Ctrl+4", "luminous_c30"),
            ("Ctrl+5", "system"),
        ):
            sc = QShortcut(QKeySequence(seq), self)
            sc.activated.connect(lambda k=key: self.switch_to_key(k))
        sc_scan = QShortcut(QKeySequence("F5"), self)
        sc_scan.activated.connect(self.rescan_hardware)

        # Lazy page registry: only DeviceHubPage instantiated at launch
        self._pages: dict[str, QWidget] = {}
        self.page_hub = DeviceHubPage(self.rescan_hardware, self.stackedWidget)
        self.page_hub.openDeviceRequested.connect(self._open_device_workspace)
        self.page_hub.openSystemRequested.connect(lambda: self.switch_to_key("system"))
        self._pages["hub"] = self.page_hub
        self.stackedWidget.addWidget(self.page_hub)

        self._apply_window_styles()
        self._refresh_nav_icons()
        self._nav_buttons["hub"].setChecked(True)

        if enable_tray:
            self._init_tray(app_icon)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(self._timer_interval_ms)

        self.rescan_hardware()

        if not start_minimized:
            self.show()
            apply_windows_titlebar_theme(int(self.winId()), is_dark_theme())
        else:
            self._timer.stop()

    def _create_nav_btn(self, key: str, title: str, icon_kind: str, shortcut: str = "") -> QPushButton:
        btn = QPushButton(title, self.sidebar)
        btn.setObjectName("NavBtn")
        btn.setCheckable(True)
        btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        btn.setIconSize(QSize(16, 16))
        btn.setAccessibleName(title)
        btn.setProperty("fullLabel", title)
        btn.setProperty("iconKind", icon_kind)
        btn.setToolTip(f"{title} ({shortcut})" if shortcut else title)
        btn.clicked.connect(lambda _=False, k=key: self.switch_to_key(k))
        self._nav_buttons[key] = btn
        return btn

    def _toggle_sidebar(self) -> None:
        self._sidebar_collapsed = not self._sidebar_collapsed
        self.sidebar.setFixedWidth(58 if self._sidebar_collapsed else 204)
        self.brand_txt_host.setVisible(not self._sidebar_collapsed)
        self.brand_icon_lbl.setVisible(not self._sidebar_collapsed)
        for btn in self._nav_buttons.values():
            btn.setText("" if self._sidebar_collapsed else str(btn.property("fullLabel")))
        self.btn_theme.setText("" if self._sidebar_collapsed else ("Light Mode" if is_dark_theme() else "Dark Mode"))
        self.btn_collapse.setToolTip("Expand sidebar" if self._sidebar_collapsed else "Collapse sidebar")

    def _refresh_nav_icons(self) -> None:
        col = get_palette()["text"]
        for key, btn in self._nav_buttons.items():
            kind = str(btn.property("iconKind") or "system")
            btn.setIcon(_make_nav_icon(kind, col, online=bool(self._online_map.get(key))))
        self.btn_theme.setIcon(_make_nav_icon("theme", col))
        if not self._sidebar_collapsed:
            self.btn_theme.setText("Light Mode" if is_dark_theme() else "Dark Mode")

    def _get_or_create_page(self, key: str) -> QWidget:
        if key in self._pages:
            return self._pages[key]
        if key == "eos_pro_ii_s":
            from ui.gamepad_view import GamepadWorkspacePage
            w = GamepadWorkspacePage(self.xinput, self.gamepad_ble, self.run_async, self.rescan_hardware, self.stackedWidget)
        elif key == "crypto_wgc3":
            from ui.mouse_view import MouseWorkspacePage
            w = MouseWorkspacePage(self.mouse, self.run_async, self.rescan_hardware, self.stackedWidget)
        elif key == "luminous_c30":
            from ui.camera_view import CameraWorkspacePage
            w = CameraWorkspacePage(self.camera, self.run_async, self.stackedWidget)
        elif key == "system":
            from ui.gamepad_view import DiagnosticsPage
            w = DiagnosticsPage(self.rescan_hardware, self.toggle_theme, self.stackedWidget)
            if self._latest_hw:
                w.update_report(self._latest_hw)
        else:
            return self.page_hub
        self._pages[key] = w
        self.stackedWidget.addWidget(w)
        return w

    @property
    def page_gp(self):
        return self._get_or_create_page("eos_pro_ii_s")

    @property
    def page_gp_mon(self):
        return self.page_gp.page_mon

    @property
    def page_gp_lab(self):
        return self.page_gp.page_lab

    @property
    def page_gp_ble(self):
        return self.page_gp.page_ble

    @property
    def page_mouse(self):
        return self._get_or_create_page("crypto_wgc3")

    @property
    def page_mouse_mon(self):
        return self.page_mouse.page_mon

    @property
    def page_mouse_cfg(self):
        return self.page_mouse.page_cfg

    @property
    def page_camera(self):
        return self._get_or_create_page("luminous_c30")

    @property
    def page_diag(self):
        return self._get_or_create_page("system")

    def switchTo(self, widget: QWidget) -> None:
        for k, w in self._pages.items():
            if w is widget:
                self.switch_to_key(k)
                return

    def switch_to_key(self, key: str) -> None:
        page = self._get_or_create_page(key)
        self._active_key = key
        self.stackedWidget.setCurrentWidget(page)
        for k, b in self._nav_buttons.items():
            b.setChecked(k == key)

        titles = {
            "hub": "Devices",
            "eos_pro_ii_s": "EOS PRO II S",
            "crypto_wgc3": "Crypto WGC3",
            "luminous_c30": "Luminous C30",
            "system": "System",
        }
        self.lbl_view.setText(titles.get(key, "Devices"))
        self.btn_back.setVisible(key != "hub")
        self.btn_rescan.setVisible(key != "hub")
        self.combo_slot.setVisible(key == "eos_pro_ii_s")
        if key == "luminous_c30":
            self.run_async(self.camera.refresh_uvc_state, lambda _r: None)
        self._tick()

    def _open_device_workspace(self, device_id: str) -> None:
        if device_id in ("eos_pro_ii_s", "crypto_wgc3", "luminous_c30"):
            self.switch_to_key(device_id)

    def _apply_window_styles(self) -> None:
        self.setStyleSheet(build_window_qss())
        apply_windows_titlebar_theme(int(self.winId()), is_dark_theme())

    def _init_tray(self, icon: QIcon) -> None:
        self._tray = QSystemTrayIcon(icon, self)
        self._tray.setToolTip("OpenFantech")
        menu = QMenu(self)
        act_show = QAction("Open", menu)
        act_show.triggered.connect(self._restore_window)
        act_scan = QAction("Refresh Devices", menu)
        act_scan.triggered.connect(self.rescan_hardware)
        act_quit = QAction("Quit", menu)
        act_quit.triggered.connect(self.quit_app)
        menu.addAction(act_show)
        menu.addAction(act_scan)
        menu.addSeparator()
        menu.addAction(act_quit)
        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._on_tray_activated)
        self._tray.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self._restore_window()

    def toggle_theme(self) -> None:
        apply_studio_theme(not is_dark_theme())
        self._apply_window_styles()
        self._refresh_nav_icons()
        self._last_ctx_badge = ("", "")
        self.badge_active.set_tone(self.badge_active._tone)
        self.page_hub.refresh_theme()
        if "eos_pro_ii_s" in self._pages:
            self._pages["eos_pro_ii_s"].refresh_theme()
        if "crypto_wgc3" in self._pages:
            self._pages["crypto_wgc3"].refresh_theme()
        if "luminous_c30" in self._pages:
            self._pages["luminous_c30"].refresh_theme()
        self._tick()

    def run_async(self, fn: Callable[[], Any], callback: Callable[[Any], None] | None = None) -> None:
        def _job() -> None:
            try:
                res = fn()
            except Exception as exc:
                res = {"ok": False, "error": str(exc)}
            if not self._closing and callback is not None:
                self._dispatch.done.emit(callback, res)

        self._executor.submit(_job)

    def _on_async_result(self, callback: Any, result: Any) -> None:
        if not self._closing and callable(callback):
            callback(result)

    def rescan_hardware(self) -> None:
        if self._scanning:
            return
        self._scanning = True
        self.btn_rescan.setEnabled(False)
        self.btn_rescan.setText("Refreshing...")
        self.page_hub.set_scanning(True)

        def _on_hw(hw: dict[str, Any]) -> None:
            self._scanning = False
            self.btn_rescan.setEnabled(True)
            self.btn_rescan.setText("Refresh")
            self.page_hub.set_scanning(False)
            self._latest_hw = hw or {}
            if "system" in self._pages:
                self._pages["system"].update_report(self._latest_hw)
            if "luminous_c30" in self._pages:
                self._pages["luminous_c30"].page_studio.populate_media_devices()
            self._tick()

        self.run_async(inspect_windows_hardware, _on_hw)

    def show_from_tray(self) -> None:
        if not self._closing:
            self._show_requested.emit()

    def _restore_window(self) -> None:
        if self._closing:
            return
        self.show()
        apply_windows_titlebar_theme(int(self.winId()), is_dark_theme())
        self.setWindowState((self.windowState() & ~Qt.WindowState.WindowMinimized) | Qt.WindowState.WindowActive)
        self.raise_()
        self.activateWindow()
        if not self._timer.isActive():
            self._timer.start(self._timer_interval_ms)
        self._tick()

    def closeEvent(self, event) -> None:
        if self._enable_tray and not self._force_quit:
            if "luminous_c30" in self._pages:
                self._pages["luminous_c30"].stop_media()
            self._timer.stop()
            self.xinput.set_high_rate(False)
            self.mouse.set_raw_input_active(False)
            event.ignore()
            self.hide()
            _trim_working_set()
            return
        self._cleanup()
        super().closeEvent(event)

    def quit_app(self) -> None:
        self._force_quit = True
        self._cleanup()
        self.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def _cleanup(self) -> None:
        if self._closing:
            return
        self._closing = True
        self._timer.stop()
        self.xinput.set_high_rate(False)
        self.mouse.set_raw_input_active(False)
        if "luminous_c30" in self._pages:
            try:
                self._pages["luminous_c30"].stop_media()
            except Exception:
                pass
        if hasattr(self, "_tray") and self._tray is not None:
            self._tray.hide()
        try:
            self._executor.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        if self._on_quit_callback is not None:
            try:
                self._on_quit_callback()
            except Exception:
                pass

    def _set_tick_rate(self, interval_ms: int) -> None:
        if self._timer_interval_ms != interval_ms:
            self._timer_interval_ms = interval_ms
            if self._timer.isActive():
                self._timer.setInterval(interval_ms)

    def _update_nav_online_dots(self, online_map: dict[str, bool]) -> None:
        if online_map != self._online_map:
            self._online_map = dict(online_map)
            self._refresh_nav_icons()

    def _tick(self) -> None:
        if self._closing:
            return
        if not self.isVisible():
            self._timer.stop()
            self.xinput.set_high_rate(False)
            self.mouse.set_raw_input_active(False)
            return

        key = self._active_key
        gp_high = key == "eos_pro_ii_s" and "eos_pro_ii_s" in self._pages and self._pages["eos_pro_ii_s"].is_high_rate_needed()
        ms_raw = key == "crypto_wgc3" and "crypto_wgc3" in self._pages and self._pages["crypto_wgc3"].is_raw_needed()

        self.xinput.set_high_rate(gp_high)
        self.mouse.set_raw_input_active(ms_raw)
        self._set_tick_rate(16 if (gp_high or ms_raw) else 500)

        x_snap = self.xinput.get_snapshot()
        h_snap = self.gamepad_hid.get_snapshot()
        m_snap = self.mouse.get_snapshot()
        c_snap = self.camera.get_snapshot()

        if key == "hub":
            b_snap = self.gamepad_ble.get_status()
            hub_sum = build_hub_summary(
                hardware=self._latest_hw,
                xinput=x_snap,
                gamepad_hid=h_snap,
                gamepad_ble=b_snap,
                mouse=m_snap,
                camera=c_snap,
            )
            self.page_hub.refresh(hub_sum)
            self._update_nav_online_dots({d["id"]: bool(d.get("connected")) for d in hub_sum["devices"]})
            ctx_pair = (
                f"{hub_sum['connectedCount']} connected",
                "ok" if hub_sum["connectedCount"] > 0 else "idle",
            )
        elif key == "eos_pro_ii_s":
            b_snap = self.gamepad_ble.get_status()
            gp_page = self._pages["eos_pro_ii_s"]
            if x_snap.get("connected"):
                st = x_snap.get("state") or {}
                gp_page.page_lab.record_sample(st.get("leftStick") or {}, st.get("rightStick") or {})
                ctx_pair = (f"Player {int(x_snap.get('activeSlot', 0)) + 1}", "ok")
            elif h_snap.get("connected"):
                gp_page.page_lab.record_sample(h_snap.get("leftStick") or {}, h_snap.get("rightStick") or {})
                ctx_pair = ("Switch Mode", "ok")
            else:
                ctx_pair = ("Standby", "idle")
            self._update_nav_online_dots({
                "eos_pro_ii_s": bool(x_snap.get("connected") or h_snap.get("connected") or b_snap.get("connected")),
                "crypto_wgc3": bool(m_snap.get("connected")),
                "luminous_c30": bool(c_snap.get("connected")),
            })
            gp_page.refresh(x_snap, h_snap, b_snap)
        elif key == "crypto_wgc3":
            self._pages["crypto_wgc3"].refresh(m_snap)
            self._update_nav_online_dots({
                "eos_pro_ii_s": bool(x_snap.get("connected") or h_snap.get("connected")),
                "crypto_wgc3": bool(m_snap.get("connected")),
                "luminous_c30": bool(c_snap.get("connected")),
            })
            if m_snap.get("connected"):
                pct = (m_snap.get("battery") or {}).get("pct")
                dpi = (m_snap.get("config") or {}).get("activeDpi")
                parts = [f"{dpi} DPI"] if dpi else ["Connected"]
                if pct is not None:
                    parts.append(f"{pct}%")
                ctx_pair = (" · ".join(parts), "ok")
            else:
                ctx_pair = ("Standby", "idle")
        elif key == "luminous_c30":
            self._pages["luminous_c30"].refresh(c_snap)
            self._update_nav_online_dots({
                "eos_pro_ii_s": bool(x_snap.get("connected") or h_snap.get("connected")),
                "crypto_wgc3": bool(m_snap.get("connected")),
                "luminous_c30": bool(c_snap.get("connected")),
            })
            if c_snap.get("recording"):
                ctx_pair = ("Recording", "warn")
            elif c_snap.get("previewActive"):
                ctx_pair = ("Live", "ok")
            elif c_snap.get("connected"):
                ctx_pair = ("Ready", "ok")
            else:
                ctx_pair = ("Standby", "idle")
        else:
            ctx_pair = ("System", "idle")

        if ctx_pair != self._last_ctx_badge and hasattr(self, "badge_active"):
            self._last_ctx_badge = ctx_pair
            self.badge_active.set_status(*ctx_pair)
