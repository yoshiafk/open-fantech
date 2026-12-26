"""Calm Washi & Moss pages for Fantech EOS PRO II S (WGP15V2S)."""

from __future__ import annotations

import json
import math
from typing import Any, Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from backend.device_registry import get_registered_devices
from ui.theme import (
    CollapsibleSection,
    SegmentedControl,
    StateDiff,
    StatusPill,
    StudioSwitch,
    make_banner,
    make_button,
    make_card,
    mono_font,
)
from ui.widgets import (
    CircularityPlotWidget,
    ControllerCanvasWidget,
    GyroAttitudeWidget,
    MetricTileWidget,
    PollingSparklineWidget,
)

SECTOR_COUNT = 72

KEYLINKER_BUTTON_CODES: list[tuple[str, int]] = [
    ("Default", 0x00),
    ("A", 0x01),
    ("B", 0x02),
    ("X", 0x03),
    ("Y", 0x04),
    ("LB", 0x05),
    ("RB", 0x06),
    ("L3", 0x07),
    ("R3", 0x08),
    ("Back", 0x09),
    ("Start", 0x0A),
]

RGB_PRESETS: list[tuple[str, int, int, int]] = [
    ("Moss", 43, 89, 75),
    ("Sage", 132, 195, 174),
    ("Ochre", 140, 91, 26),
    ("Slate", 94, 106, 120),
    ("Clay", 140, 35, 24),
    ("Warm White", 239, 236, 228),
]


class _FluentScrollPage(QScrollArea):
    """Spacious scroll surface for device pages."""

    def __init__(self, obj_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName(obj_name)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.container = QWidget(self)
        self.container.setObjectName("scrollContainer")
        self.setWidget(self.container)

        self.page_layout = QVBoxLayout(self.container)
        self.page_layout.setContentsMargins(28, 18, 28, 28)
        self.page_layout.setSpacing(18)


def _muted(text: str, parent: QWidget | None = None) -> QLabel:
    lbl = QLabel(text, parent)
    lbl.setObjectName("MutedLabel")
    return lbl


class GamepadMonitorPage(_FluentScrollPage):
    """Controller visual, sticks, triggers, and vibration upfront; polling & motion in Advanced."""

    def __init__(
        self,
        xinput_bridge: Any,
        on_rescan: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__("gamepadMonitorPage", parent)
        self.xinput = xinput_bridge
        self._diff = StateDiff()

        self.banner_offline = make_banner(
            "Controller not connected",
            "Plug in the receiver or a USB-C cable. Switch to NS on the back for motion controls.",
            action_text="Refresh" if on_rescan else "",
            on_action=on_rescan,
            parent=self.container,
        )
        self.banner_offline.setVisible(False)
        self.page_layout.addWidget(self.banner_offline)

        main_row = QHBoxLayout()
        main_row.setSpacing(18)
        self.page_layout.addLayout(main_row)

        pad_card, pad_lay, pad_hdr = make_card("Controller")
        main_row.addWidget(pad_card, 3)
        self.badge_source = StatusPill("Standby", "idle", pad_card)
        if pad_hdr is not None:
            pad_hdr.addWidget(self.badge_source, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.pad_canvas = ControllerCanvasWidget(pad_card)
        self.pad_canvas.setMinimumHeight(330)
        pad_lay.addWidget(self.pad_canvas)

        self.lbl_pressed = _muted("No buttons pressed", pad_card)
        pad_lay.addWidget(self.lbl_pressed)

        right_col = QVBoxLayout()
        right_col.setSpacing(16)
        main_row.addLayout(right_col, 2)

        vec_card, vec_lay, _ = make_card("Sticks & Triggers")
        right_col.addWidget(vec_card)

        self.lbl_lstick = QLabel("Left: X +0.00  Y +0.00", vec_card)
        self.lbl_lstick.setFont(mono_font(10))
        self.lbl_rstick = QLabel("Right: X +0.00  Y +0.00", vec_card)
        self.lbl_rstick.setFont(mono_font(10))
        vec_lay.addWidget(self.lbl_lstick)
        vec_lay.addWidget(self.lbl_rstick)

        lt_row = QHBoxLayout()
        self.lbl_lt = QLabel("LT: 0%", vec_card)
        self.lbl_lt.setFont(mono_font(10, bold=True))
        self.lbl_lt_peak = _muted("Peak 0", vec_card)
        lt_row.addWidget(self.lbl_lt)
        lt_row.addStretch(1)
        lt_row.addWidget(self.lbl_lt_peak)
        vec_lay.addLayout(lt_row)
        self.bar_lt = QProgressBar(vec_card)
        self.bar_lt.setTextVisible(False)
        self.bar_lt.setRange(0, 255)
        vec_lay.addWidget(self.bar_lt)

        rt_row = QHBoxLayout()
        self.lbl_rt = QLabel("RT: 0%", vec_card)
        self.lbl_rt.setFont(mono_font(10, bold=True))
        self.lbl_rt_peak = _muted("Peak 0", vec_card)
        rt_row.addWidget(self.lbl_rt)
        rt_row.addStretch(1)
        rt_row.addWidget(self.lbl_rt_peak)
        vec_lay.addLayout(rt_row)
        self.bar_rt = QProgressBar(vec_card)
        self.bar_rt.setTextVisible(False)
        self.bar_rt.setRange(0, 255)
        vec_lay.addWidget(self.bar_rt)

        th_row = QHBoxLayout()
        th_row.addWidget(QLabel("Trigger Sensitivity", vec_card))
        self.lbl_thresh = QLabel("2", vec_card)
        self.lbl_thresh.setFont(mono_font(10, bold=True))
        th_row.addStretch(1)
        th_row.addWidget(self.lbl_thresh)
        vec_lay.addLayout(th_row)

        self.slider_thresh = QSlider(Qt.Orientation.Horizontal, vec_card)
        self.slider_thresh.setRange(1, 30)
        self.slider_thresh.setValue(2)
        self.slider_thresh.valueChanged.connect(self._on_thresh_changed)
        vec_lay.addWidget(self.slider_thresh)

        hap_card, hap_lay, _ = make_card("Vibration")
        right_col.addWidget(hap_card)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        for lbl, preset in [
            ("Pulse", "pulse"),
            ("Strong", "strong"),
            ("Left", "left"),
            ("Right", "right"),
            ("Stop", "stop"),
        ]:
            btn = make_button(lbl, "ghost", hap_card)
            btn.clicked.connect(lambda _=False, p=preset: self.xinput.trigger_preset(None, p))
            preset_row.addWidget(btn)
        hap_lay.addLayout(preset_row)

        custom_row = QHBoxLayout()
        self.sl_rumble_l = QSlider(Qt.Orientation.Horizontal, hap_card)
        self.sl_rumble_l.setRange(0, 100)
        self.sl_rumble_l.setValue(60)
        self.sl_rumble_r = QSlider(Qt.Orientation.Horizontal, hap_card)
        self.sl_rumble_r.setRange(0, 100)
        self.sl_rumble_r.setValue(60)
        btn_send_rumble = make_button("Test", "primary", hap_card)
        btn_send_rumble.clicked.connect(
            lambda: self.xinput.set_rumble(None, self.sl_rumble_l.value(), self.sl_rumble_r.value(), duration_ms=1800)
        )
        custom_row.addWidget(_muted("L", hap_card))
        custom_row.addWidget(self.sl_rumble_l)
        custom_row.addWidget(_muted("R", hap_card))
        custom_row.addWidget(self.sl_rumble_r)
        custom_row.addWidget(btn_send_rumble)
        hap_lay.addLayout(custom_row)
        right_col.addStretch(1)

        # Collapsible Advanced section for polling telemetry and motion sensor
        self.advanced_section = CollapsibleSection("Advanced", self.container, expanded=False)
        adv_row = QHBoxLayout()
        adv_row.setSpacing(18)

        poll_card, poll_lay, poll_hdr = make_card("Polling & Timing")
        if poll_hdr is not None:
            btn_reset = make_button("Reset", "ghost", poll_card)
            btn_reset.clicked.connect(lambda: self.xinput.reset_metrics())
            poll_hdr.addWidget(btn_reset, 0, Qt.AlignmentFlag.AlignRight)

        tiles_row = QHBoxLayout()
        tiles_row.setSpacing(10)
        self.tile_hz = MetricTileWidget("Speed Hz", "0", "accent_text", poll_card)
        self.tile_avg = MetricTileWidget("Average", "0", "", poll_card)
        self.tile_peak = MetricTileWidget("Peak", "0", "cyan", poll_card)
        self.tile_jit = MetricTileWidget("Jitter ms", "0.00", "", poll_card)
        for t in (self.tile_hz, self.tile_avg, self.tile_peak, self.tile_jit):
            tiles_row.addWidget(t)
        poll_lay.addLayout(tiles_row)

        self.sparkline = PollingSparklineWidget("accent_text", poll_card)
        poll_lay.addWidget(self.sparkline)
        self.lbl_poll_detail = _muted("Packets: 0", poll_card)
        self.lbl_poll_detail.setFont(mono_font(9))
        poll_lay.addWidget(self.lbl_poll_detail)
        adv_row.addWidget(poll_card, 3)

        gyro_card, gyro_lay, gyro_hdr = make_card("Motion")
        self.badge_imu = StatusPill("Standby", "idle", gyro_card)
        if gyro_hdr is not None:
            gyro_hdr.addWidget(self.badge_imu, 0, Qt.AlignmentFlag.AlignRight)
        self.gyro_widget = GyroAttitudeWidget(gyro_card)
        gyro_lay.addWidget(self.gyro_widget)
        self.lbl_gyro_vals = _muted("Switch to NS mode to read tilt and motion.", gyro_card)
        self.lbl_gyro_vals.setWordWrap(True)
        gyro_lay.addWidget(self.lbl_gyro_vals)
        adv_row.addWidget(gyro_card, 2)

        self.advanced_section.body_layout.addLayout(adv_row)
        self.page_layout.addWidget(self.advanced_section)
        self.page_layout.addStretch(1)

    def _on_thresh_changed(self, value: int) -> None:
        self.lbl_thresh.setText(str(value))
        self.xinput.set_trigger_threshold(value)

    def refresh_theme(self) -> None:
        self._diff.reset()
        self.pad_canvas.invalidate_cache()
        self.sparkline.update()
        self.gyro_widget.update()
        for t in (self.tile_hz, self.tile_avg, self.tile_peak, self.tile_jit):
            t.refresh_theme()

    def refresh(self, x_snap: dict[str, Any], h_snap: dict[str, Any]) -> None:
        x_conn = bool(x_snap.get("connected"))
        h_conn = bool(h_snap.get("connected"))
        if x_conn:
            st = x_snap.get("state") or {}
            pressed = list(st.get("buttons") or [])
            ls = st.get("leftStick") or {}
            rs = st.get("rightStick") or {}
            tr = st.get("triggers") or {}
            polling = x_snap.get("polling") or {}
            src_txt = f"Player {int(x_snap.get('activeSlot', 0)) + 1}"
            src_state = "ok"
        elif h_conn:
            pressed = list(h_snap.get("buttons") or [])
            ls = h_snap.get("leftStick") or {}
            rs = h_snap.get("rightStick") or {}
            tr = h_snap.get("triggers") or {}
            polling = {"currentHz": h_snap.get("pollingHz", 0.0), "avgHz": h_snap.get("pollingHz", 0.0), "peakHz": h_snap.get("pollingHz", 0.0)}
            src_txt = "Switch Mode"
            src_state = "ok"
        else:
            pressed, ls, rs, tr, polling = [], {}, {}, {}, {}
            src_txt = "Standby"
            src_state = "idle"

        lx, ly = float(ls.get("nx", 0.0)), float(ls.get("ny", 0.0))
        rx, ry = float(rs.get("nx", 0.0)), float(rs.get("ny", 0.0))
        lt_raw, rt_raw = int(tr.get("lt", 0)), int(tr.get("rt", 0))
        lt_pct, rt_pct = float(tr.get("ltPct", 0.0)), float(tr.get("rtPct", 0.0))
        peak_lt, peak_rt = int(tr.get("peakLtRaw", 0)), int(tr.get("peakRtRaw", 0))

        self.pad_canvas.set_telemetry(pressed, lx, ly, rx, ry, lt_pct, rt_pct)

        show_off = not (x_conn or h_conn)
        if self._diff.changed("off_banner", show_off):
            self.banner_offline.setVisible(show_off)

        if self._diff.changed("src", (src_txt, src_state)):
            self.badge_source.set_status(src_txt, "ok" if src_state == "ok" else "idle")
        pressed_str = f"Pressed: {', '.join(pressed)}" if pressed else "No buttons pressed"
        if self._diff.changed("pressed", pressed_str):
            self.lbl_pressed.setText(pressed_str)

        self.tile_hz.set_value(f"{polling.get('currentHz', 0.0):.0f}")
        self.tile_avg.set_value(f"{polling.get('avgHz', 0.0):.0f}")
        self.tile_peak.set_value(f"{polling.get('peakHz', 0.0):.0f}")
        self.tile_jit.set_value(f"{polling.get('jitterMs', 0.0):.2f}")
        self.sparkline.set_history(polling.get("hzHistory") or [])

        detail = (
            f"Packets: {polling.get('totalPackets', 0)}  ·  "
            f"Interval: {polling.get('minIntervalMs', 0.0):.2f} / "
            f"{polling.get('avgIntervalMs', 0.0):.2f} / {polling.get('maxIntervalMs', 0.0):.2f} ms"
        )
        if self._diff.changed("poll_detail", detail):
            self.lbl_poll_detail.setText(detail)

        l_str = f"Left:  X {lx:+.2f}   Y {ly:+.2f}"
        r_str = f"Right: X {rx:+.2f}   Y {ry:+.2f}"
        if self._diff.changed("ls", l_str):
            self.lbl_lstick.setText(l_str)
        if self._diff.changed("rs", r_str):
            self.lbl_rstick.setText(r_str)

        lt_str = f"LT: {lt_pct:.0f}%"
        rt_str = f"RT: {rt_pct:.0f}%"
        if self._diff.changed("lt", (lt_str, lt_raw)):
            self.lbl_lt.setText(lt_str)
            self.bar_lt.setValue(max(0, min(255, lt_raw)))
        if self._diff.changed("rt", (rt_str, rt_raw)):
            self.lbl_rt.setText(rt_str)
            self.bar_rt.setValue(max(0, min(255, rt_raw)))
        if self._diff.changed("pk_lt", peak_lt):
            self.lbl_lt_peak.setText(f"Peak {peak_lt}")
        if self._diff.changed("pk_rt", peak_rt):
            self.lbl_rt_peak.setText(f"Peak {peak_rt}")

        imu = h_snap.get("imu")
        if imu:
            pitch, roll = float(imu.get("pitchDeg", 0.0)), float(imu.get("rollDeg", 0.0))
            self.gyro_widget.set_attitude(pitch, roll, True)
            imu_txt = f"Pitch {pitch:+.1f}°  ·  Roll {roll:+.1f}°"
            if self._diff.changed("imu_txt", imu_txt):
                self.badge_imu.set_status("Active", "ok")
                self.lbl_gyro_vals.setText(imu_txt)
        else:
            self.gyro_widget.set_attitude(0.0, 0.0, False)
            if self._diff.changed("imu_off", x_conn):
                self.badge_imu.set_status("NS mode only" if x_conn else "Standby", "idle")
                self.lbl_gyro_vals.setText("Switch to NS mode to read tilt and motion.")


class StickTriggerLabPage(_FluentScrollPage):
    """Plain-language stick accuracy and trigger range calibration."""

    def __init__(self, xinput_bridge: Any, parent: QWidget | None = None) -> None:
        super().__init__("stickTriggerLabPage", parent)
        self.xinput = xinput_bridge
        self._left_sectors = [0.0] * SECTOR_COUNT
        self._right_sectors = [0.0] * SECTOR_COUNT
        self._diff = StateDiff()

        hdr = QHBoxLayout()
        hdr.addWidget(_muted("Rotate both sticks in a full circle to check accuracy.", self), 1)
        btn_reset = make_button("Reset", "ghost", self)
        btn_reset.clicked.connect(self._reset)
        btn_export = make_button("Save Report", "primary", self)
        btn_export.clicked.connect(self._export_json)
        hdr.addWidget(btn_reset)
        hdr.addWidget(btn_export)
        self.page_layout.addLayout(hdr)

        row = QHBoxLayout()
        row.setSpacing(18)
        self.page_layout.addLayout(row)

        l_card, l_lay, _ = make_card("Left Stick")
        self.plot_l = CircularityPlotWidget("accent_text", l_card)
        self.lbl_l_stat = QLabel("Error: 0.0%  ·  Reach: 0.0%", l_card)
        self.lbl_l_stat.setFont(mono_font(10))
        l_lay.addWidget(self.plot_l)
        l_lay.addWidget(self.lbl_l_stat)
        row.addWidget(l_card)

        r_card, r_lay, _ = make_card("Right Stick")
        self.plot_r = CircularityPlotWidget("cyan", r_card)
        self.lbl_r_stat = QLabel("Error: 0.0%  ·  Reach: 0.0%", r_card)
        self.lbl_r_stat.setFont(mono_font(10))
        r_lay.addWidget(self.plot_r)
        r_lay.addWidget(self.lbl_r_stat)
        row.addWidget(r_card)

        t_card, t_lay, _ = make_card("Trigger Range")
        self.page_layout.addWidget(t_card)
        self.lbl_trig_lab = QLabel("LT: 0 (Peak 0)   ·   RT: 0 (Peak 0)", t_card)
        self.lbl_trig_lab.setFont(mono_font(10))
        self.bar_lab_lt = QProgressBar(t_card)
        self.bar_lab_lt.setTextVisible(False)
        self.bar_lab_lt.setRange(0, 255)
        self.bar_lab_rt = QProgressBar(t_card)
        self.bar_lab_rt.setTextVisible(False)
        self.bar_lab_rt.setRange(0, 255)
        t_lay.addWidget(self.lbl_trig_lab)
        t_lay.addWidget(self.bar_lab_lt)
        t_lay.addWidget(self.bar_lab_rt)
        self.page_layout.addStretch(1)

    def refresh_theme(self) -> None:
        self._diff.reset()
        self.plot_l.invalidate_cache()
        self.plot_r.invalidate_cache()

    def _reset(self) -> None:
        self._left_sectors = [0.0] * SECTOR_COUNT
        self._right_sectors = [0.0] * SECTOR_COUNT
        self.xinput.reset_metrics()
        self._diff.reset()

    @staticmethod
    def _calc_err(sectors: list[float]) -> float:
        samples = [v for v in sectors if v > 0.2]
        if not samples:
            return 0.0
        return round(sum(abs(v - 1.0) for v in samples) / len(samples) * 100.0, 2)

    def _export_json(self) -> None:
        snap = self.xinput.get_snapshot()
        path, _ = QFileDialog.getSaveFileName(self, "Save Calibration Report", "eos_pro_ii_s_calibration.json", "JSON (*.json)")
        if path:
            payload = {
                "device": "Fantech EOS PRO II S",
                "leftStickAvgErrorPct": self._calc_err(self._left_sectors),
                "rightStickAvgErrorPct": self._calc_err(self._right_sectors),
                "leftSectors": [round(v, 4) for v in self._left_sectors],
                "rightSectors": [round(v, 4) for v in self._right_sectors],
                "snapshot": snap,
            }
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)

    def record_sample(self, ls: dict[str, Any], rs: dict[str, Any]) -> None:
        for st, secs in ((ls, self._left_sectors), (rs, self._right_sectors)):
            nx, ny = float(st.get("nx", 0.0)), float(st.get("ny", 0.0))
            mag = float(st.get("magnitude", math.hypot(nx, ny)))
            if mag > 0.35:
                ang = math.atan2(ny, nx)
                if ang < 0:
                    ang += math.tau
                idx = int((ang / math.tau) * SECTOR_COUNT) % SECTOR_COUNT
                if mag > secs[idx]:
                    secs[idx] = mag

    def refresh(self, x_snap: dict[str, Any], h_snap: dict[str, Any]) -> None:
        if x_snap.get("connected"):
            st = x_snap.get("state") or {}
            ls, rs, tr = st.get("leftStick") or {}, st.get("rightStick") or {}, st.get("triggers") or {}
        elif h_snap.get("connected"):
            ls, rs, tr = h_snap.get("leftStick") or {}, h_snap.get("rightStick") or {}, h_snap.get("triggers") or {}
        else:
            ls, rs, tr = {}, {}, {}

        self.plot_l.set_data(self._left_sectors, float(ls.get("nx", 0.0)), float(ls.get("ny", 0.0)))
        self.plot_r.set_data(self._right_sectors, float(rs.get("nx", 0.0)), float(rs.get("ny", 0.0)))

        l_txt = f"Error: {self._calc_err(self._left_sectors):.1f}%  ·  Reach: {max(self._left_sectors) * 100.0:.1f}%"
        r_txt = f"Error: {self._calc_err(self._right_sectors):.1f}%  ·  Reach: {max(self._right_sectors) * 100.0:.1f}%"
        if self._diff.changed("l_stat", l_txt):
            self.lbl_l_stat.setText(l_txt)
        if self._diff.changed("r_stat", r_txt):
            self.lbl_r_stat.setText(r_txt)

        lt_raw, rt_raw = int(tr.get("lt", 0)), int(tr.get("rt", 0))
        t_txt = f"LT: {lt_raw} (Peak {tr.get('peakLtRaw', 0)})   ·   RT: {rt_raw} (Peak {tr.get('peakRtRaw', 0)})"
        if self._diff.changed("trig_lab", t_txt):
            self.lbl_trig_lab.setText(t_txt)
            self.bar_lab_lt.setValue(max(0, min(255, lt_raw)))
            self.bar_lab_rt.setValue(max(0, min(255, rt_raw)))


class BleConfiguratorPage(_FluentScrollPage):
    """Plain-language Bluetooth settings for EOS PRO II S."""

    def __init__(
        self,
        gamepad_ble: Any,
        run_async: Callable[[Callable[[], Any], Callable[[Any], None] | None], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__("bleConfiguratorPage", parent)
        self.ble = gamepad_ble
        self.run_async = run_async
        self._devices: list[dict[str, Any]] = []
        self._rgb = (43, 89, 75)
        self._last_log_len = -1

        conn_card, conn_lay, conn_hdr = make_card("Bluetooth Connection")
        self.page_layout.addWidget(conn_card)
        self.badge_ble = StatusPill("Disconnected", "warn", conn_card)
        if conn_hdr is not None:
            conn_hdr.addWidget(self.badge_ble, 0, Qt.AlignmentFlag.AlignRight)

        btn_row = QHBoxLayout()
        btn_auto = make_button("Connect", "primary", conn_card)
        btn_auto.clicked.connect(self._auto_connect)
        btn_scan = make_button("Scan", "ghost", conn_card)
        btn_scan.clicked.connect(self._scan)
        btn_disc = make_button("Disconnect", "ghost", conn_card)
        btn_disc.clicked.connect(self._disconnect)
        btn_row.addWidget(btn_auto)
        btn_row.addWidget(btn_scan)
        btn_row.addWidget(btn_disc)
        btn_row.addStretch(1)
        conn_lay.addLayout(btn_row)

        dev_row = QHBoxLayout()
        self.combo_ble = QComboBox(conn_card)
        self.combo_ble.addItem("No scan results yet")
        btn_conn_sel = make_button("Connect Selected", "ghost", conn_card)
        btn_conn_sel.clicked.connect(self._connect_selected)
        dev_row.addWidget(self.combo_ble, 1)
        dev_row.addWidget(btn_conn_sel)
        conn_lay.addLayout(dev_row)

        self.lbl_ble_fb = _muted("Turn on Bluetooth to change wireless settings.", conn_card)
        conn_lay.addWidget(self.lbl_ble_fb)

        grid = QGridLayout()
        grid.setSpacing(18)
        self.page_layout.addLayout(grid)

        rgb_card, rgb_lay, _ = make_card("Lighting")
        self.combo_rgb_mode = QComboBox(rgb_card)
        self.combo_rgb_mode.addItems(["Off", "Static", "Breathing", "Rainbow", "Neon"])
        self.combo_rgb_mode.setCurrentIndex(1)
        rgb_lay.addWidget(self.combo_rgb_mode)

        sw_row = QHBoxLayout()
        sw_row.setSpacing(6)
        for name, r, g, b in RGB_PRESETS:
            btn = QPushButton("", rgb_card)
            btn.setFixedSize(28, 24)
            btn.setToolTip(name)
            btn.setStyleSheet(f"background-color: rgb({r},{g},{b}); border-radius: 6px; border: 1px solid #868076;")
            btn.clicked.connect(lambda _=False, col=(r, g, b), nm=name: self._pick_preset(col, nm))
            sw_row.addWidget(btn)
        btn_pick = make_button("Custom", "ghost", rgb_card)
        btn_pick.clicked.connect(self._pick_custom_color)
        sw_row.addWidget(btn_pick)
        sw_row.addStretch(1)
        rgb_lay.addLayout(sw_row)

        self.lbl_rgb = _muted("Color: Moss (#2B594B)", rgb_card)
        rgb_lay.addWidget(self.lbl_rgb)

        rgb_lay.addWidget(_muted("Brightness", rgb_card))
        self.sl_ble_bright = QSlider(Qt.Orientation.Horizontal, rgb_card)
        self.sl_ble_bright.setRange(0, 100)
        self.sl_ble_bright.setValue(100)
        rgb_lay.addWidget(self.sl_ble_bright)

        rgb_lay.addWidget(_muted("Speed", rgb_card))
        self.sl_ble_speed = QSlider(Qt.Orientation.Horizontal, rgb_card)
        self.sl_ble_speed.setRange(1, 5)
        self.sl_ble_speed.setValue(3)
        rgb_lay.addWidget(self.sl_ble_speed)

        btn_apply_rgb = make_button("Apply Lighting", "primary", rgb_card)
        btn_apply_rgb.clicked.connect(self._apply_rgb)
        rgb_lay.addWidget(btn_apply_rgb)
        grid.addWidget(rgb_card, 0, 0)

        dz_card, dz_lay, _ = make_card("Deadzones")
        dz_lay.addWidget(_muted("Left Stick", dz_card))
        self.sl_ldz = QSlider(Qt.Orientation.Horizontal, dz_card)
        self.sl_ldz.setRange(0, 30)
        self.sl_ldz.setValue(5)
        dz_lay.addWidget(self.sl_ldz)

        dz_lay.addWidget(_muted("Right Stick", dz_card))
        self.sl_rdz = QSlider(Qt.Orientation.Horizontal, dz_card)
        self.sl_rdz.setRange(0, 30)
        self.sl_rdz.setValue(5)
        dz_lay.addWidget(self.sl_rdz)

        dz_lay.addWidget(_muted("Trigger Start", dz_card))
        self.sl_tmin = QSlider(Qt.Orientation.Horizontal, dz_card)
        self.sl_tmin.setRange(0, 50)
        self.sl_tmin.setValue(0)
        dz_lay.addWidget(self.sl_tmin)

        dz_btn_row = QHBoxLayout()
        btn_dz = make_button("Apply Sticks", "primary", dz_card)
        btn_dz.clicked.connect(self._apply_deadzones)
        btn_tr = make_button("Apply Triggers", "ghost", dz_card)
        btn_tr.clicked.connect(self._apply_triggers)
        dz_btn_row.addWidget(btn_dz)
        dz_btn_row.addWidget(btn_tr)
        dz_lay.addLayout(dz_btn_row)
        grid.addWidget(dz_card, 0, 1)

        extra_card, extra_lay, _ = make_card("Back Paddles & Turbo")
        self.page_layout.addWidget(extra_card)

        top_ex = QHBoxLayout()
        self.seg_paddle = SegmentedControl(extra_card)
        self.seg_paddle.addItem("M1", "M1")
        self.seg_paddle.addItem("M2", "M2")
        self.seg_paddle.setCurrentItem("M1")
        self.combo_paddle_target = QComboBox(extra_card)
        self.combo_paddle_target.addItems([lbl for lbl, _ in KEYLINKER_BUTTON_CODES])
        self.combo_paddle_target.setCurrentIndex(1)
        btn_paddle = make_button("Save Paddle", "primary", extra_card)
        btn_paddle.clicked.connect(self._apply_paddle)
        top_ex.addWidget(self.seg_paddle)
        top_ex.addWidget(self.combo_paddle_target, 1)
        top_ex.addWidget(btn_paddle)
        extra_lay.addLayout(top_ex)

        turbo_row = QHBoxLayout()
        self.turbo_checks: list[tuple[int, QCheckBox]] = []
        for bit, lbl in [(1, "A"), (2, "B"), (4, "X"), (8, "Y"), (16, "LB"), (32, "RB"), (64, "LT"), (128, "RT")]:
            cb = QCheckBox(lbl, extra_card)
            self.turbo_checks.append((bit, cb))
            turbo_row.addWidget(cb)
        self.sw_auto_turbo = StudioSwitch("Auto", extra_card)
        self.sl_turbo_hz = QSlider(Qt.Orientation.Horizontal, extra_card)
        self.sl_turbo_hz.setRange(5, 25)
        self.sl_turbo_hz.setValue(15)
        self.sl_turbo_hz.setFixedWidth(110)
        btn_turbo = make_button("Apply Turbo", "primary", extra_card)
        btn_turbo.clicked.connect(self._apply_turbo)
        turbo_row.addStretch(1)
        turbo_row.addWidget(self.sw_auto_turbo)
        turbo_row.addWidget(self.sl_turbo_hz)
        turbo_row.addWidget(btn_turbo)
        extra_lay.addLayout(turbo_row)

        rumble_row = QHBoxLayout()
        rumble_row.addWidget(QLabel("Vibration Strength", extra_card))
        self.sl_ble_rumble = QSlider(Qt.Orientation.Horizontal, extra_card)
        self.sl_ble_rumble.setRange(0, 100)
        self.sl_ble_rumble.setValue(100)
        btn_rum = make_button("Save", "ghost", extra_card)
        btn_rum.clicked.connect(self._apply_rumble_level)
        rumble_row.addWidget(self.sl_ble_rumble, 1)
        rumble_row.addWidget(btn_rum)
        extra_lay.addLayout(rumble_row)

        # Bluetooth log hidden under Advanced
        self.advanced_section = CollapsibleSection("Advanced", self.container, expanded=False)
        log_card, log_lay, _ = make_card("Bluetooth Log")
        self.txt_log = QPlainTextEdit(log_card)
        self.txt_log.setReadOnly(True)
        self.txt_log.setFont(mono_font(9))
        self.txt_log.setFixedHeight(130)
        log_lay.addWidget(self.txt_log)
        self.advanced_section.body_layout.addWidget(log_card)
        self.page_layout.addWidget(self.advanced_section)
        self.page_layout.addStretch(1)

    def _pick_preset(self, col: tuple[int, int, int], name: str) -> None:
        self._rgb = col
        self.lbl_rgb.setText(f"Color: {name} (#{col[0]:02X}{col[1]:02X}{col[2]:02X})")

    def _pick_custom_color(self) -> None:
        c = QColorDialog.getColor(QColor(*self._rgb), self.window(), "Pick Color")
        if c.isValid():
            self._pick_preset((c.red(), c.green(), c.blue()), "Custom")

    def _auto_connect(self) -> None:
        self.lbl_ble_fb.setText("Connecting...")
        self.run_async(self.ble.auto_connect, self._on_res)

    def _scan(self) -> None:
        self.lbl_ble_fb.setText("Scanning...")
        self.run_async(lambda: self.ble.scan(duration_sec=4), self._on_scan)

    def _disconnect(self) -> None:
        self.run_async(self.ble.disconnect, self._on_res)

    def _connect_selected(self) -> None:
        idx = self.combo_ble.currentIndex()
        if 0 <= idx < len(self._devices):
            d = self._devices[idx]
            self.lbl_ble_fb.setText(f"Connecting to {d.get('name') or d.get('address')}...")
            self.run_async(lambda dev=d: self.ble.connect(dev["address"], dev.get("name", "")), self._on_res)

    def _on_scan(self, res: dict[str, Any]) -> None:
        if not res.get("ok"):
            self.lbl_ble_fb.setText("Scan failed. Check Bluetooth is turned on.")
            return
        devices = res.get("devices") or []
        self._devices = devices
        self.combo_ble.clear()
        if not devices:
            self.combo_ble.addItem("No devices found")
            self.lbl_ble_fb.setText("No Bluetooth devices found.")
            return
        self.combo_ble.addItems([f"{d.get('name') or 'Device'} ({d.get('address')})" for d in devices])
        self.lbl_ble_fb.setText(f"Found {len(devices)} device(s).")

    def _on_res(self, res: dict[str, Any]) -> None:
        if res.get("ok"):
            self.lbl_ble_fb.setText("Saved." if res.get("sentHex") else "Connected.")
        else:
            self.lbl_ble_fb.setText("Could not update settings.")

    def _apply_rgb(self) -> None:
        mode = self.combo_rgb_mode.currentIndex()
        r, g, b = self._rgb
        cfg = {"action": "rgb", "mode": mode, "r": r, "g": g, "b": b, "brightness": self.sl_ble_bright.value(), "speed": self.sl_ble_speed.value()}
        self.run_async(lambda: self.ble.apply_config(cfg), self._on_res)

    def _apply_deadzones(self) -> None:
        cfg = {"action": "deadzone", "leftDeadzone": self.sl_ldz.value(), "rightDeadzone": self.sl_rdz.value(), "leftOuter": 100, "rightOuter": 100}
        self.run_async(lambda: self.ble.apply_config(cfg), self._on_res)

    def _apply_triggers(self) -> None:
        v = self.sl_tmin.value()
        cfg = {"action": "triggers", "leftMin": v, "leftMax": 100, "rightMin": v, "rightMax": 100}
        self.run_async(lambda: self.ble.apply_config(cfg), self._on_res)

    def _apply_paddle(self) -> None:
        paddle = self.seg_paddle.currentRouteKey() or "M1"
        idx = max(0, self.combo_paddle_target.currentIndex())
        code = KEYLINKER_BUTTON_CODES[idx][1]
        self.run_async(lambda: self.ble.apply_config({"action": "paddle", "paddle": paddle, "buttonCode": code}), self._on_res)

    def _apply_turbo(self) -> None:
        mask = sum(bit for bit, cb in self.turbo_checks if cb.isChecked())
        cfg = {"action": "turbo", "buttonsMask": mask, "speedHz": self.sl_turbo_hz.value(), "autoTurbo": self.sw_auto_turbo.isChecked()}
        self.run_async(lambda: self.ble.apply_config(cfg), self._on_res)

    def _apply_rumble_level(self) -> None:
        self.run_async(lambda: self.ble.apply_config({"action": "rumble_level", "level": self.sl_ble_rumble.value()}), self._on_res)

    def refresh(self, ble_status: dict[str, Any]) -> None:
        conn = bool(ble_status.get("connected"))
        txt = f"{ble_status.get('name') or 'Connected'}" if conn else "Disconnected"
        self.badge_ble.set_status(txt, "ok" if conn else "warn")
        logs = ble_status.get("notifyLog") or []
        if len(logs) != self._last_log_len:
            self._last_log_len = len(logs)
            self.txt_log.setPlainText("\n".join(str(x) for x in logs[-40:]) if logs else "No messages yet.")


class GamepadWorkspacePage(QWidget):
    """EOS PRO II S workspace with Overview, Calibration, and Wireless tabs."""

    def __init__(
        self,
        xinput_bridge: Any,
        ble_manager: Any,
        run_async: Callable[[Callable[[], Any], Callable[[Any], None] | None], None],
        on_rescan: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("gamepadWorkspacePage")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 14, 24, 0)
        layout.setSpacing(6)

        bar = QHBoxLayout()
        self.seg = SegmentedControl(self)
        self.stack = QStackedWidget(self)

        self.page_mon = GamepadMonitorPage(xinput_bridge, on_rescan, self.stack)
        self.page_lab = StickTriggerLabPage(xinput_bridge, self.stack)
        self.page_ble = BleConfiguratorPage(ble_manager, run_async, self.stack)

        self.stack.addWidget(self.page_mon)
        self.stack.addWidget(self.page_lab)
        self.stack.addWidget(self.page_ble)

        self.seg.addItem("monitor", "Overview", onClick=lambda: self.stack.setCurrentWidget(self.page_mon))
        self.seg.addItem("lab", "Calibration", onClick=lambda: self.stack.setCurrentWidget(self.page_lab))
        self.seg.addItem("ble", "Wireless", onClick=lambda: self.stack.setCurrentWidget(self.page_ble))
        self.seg.setCurrentItem("monitor")

        bar.addWidget(self.seg)
        bar.addStretch(1)
        layout.addLayout(bar)
        layout.addWidget(self.stack, 1)

    def is_high_rate_needed(self) -> bool:
        return self.stack.currentWidget() in (self.page_mon, self.page_lab)

    def refresh_theme(self) -> None:
        self.page_mon.refresh_theme()
        self.page_lab.refresh_theme()

    def refresh(self, x_snap: dict[str, Any], h_snap: dict[str, Any], ble_status: dict[str, Any]) -> None:
        cur = self.stack.currentWidget()
        if cur is self.page_mon:
            self.page_mon.refresh(x_snap, h_snap)
        elif cur is self.page_lab:
            self.page_lab.refresh(x_snap, h_snap)
        elif cur is self.page_ble:
            self.page_ble.refresh(ble_status)


class DiagnosticsPage(_FluentScrollPage):
    """Quiet System page with theme switch and collapsible Hardware Details."""

    def __init__(
        self,
        on_rescan: Callable[[], None],
        on_toggle_theme: Callable[[], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__("diagnosticsPage", parent)
        self._on_rescan = on_rescan

        spec_card, spec_lay, spec_hdr = make_card("System")
        self.page_layout.addWidget(spec_card)
        if spec_hdr is not None:
            btn_theme = make_button("Dark / Light", "ghost", spec_card)
            btn_theme.clicked.connect(on_toggle_theme)
            btn_scan = make_button("Refresh Devices", "primary", spec_card)
            btn_scan.clicked.connect(on_rescan)
            spec_hdr.addWidget(btn_theme)
            spec_hdr.addWidget(btn_scan)

        reg_lines = [f"• {d.name} ({d.summary})" for d in get_registered_devices()]
        lbl_modes = QLabel("\n".join(reg_lines), spec_card)
        lbl_modes.setWordWrap(True)
        spec_lay.addWidget(lbl_modes)

        self.advanced_section = CollapsibleSection("Hardware Details", self.container, expanded=False)
        pnp_card, pnp_lay, pnp_hdr = make_card("Connected Interfaces")
        if pnp_hdr is not None:
            self.btn_copy_report = make_button("Copy Report", "ghost", pnp_card)
            self.btn_copy_report.clicked.connect(self._copy_report)
            pnp_hdr.addWidget(self.btn_copy_report, 0, Qt.AlignmentFlag.AlignRight)
        self.txt_pnp = QPlainTextEdit(pnp_card)
        self.txt_pnp.setReadOnly(True)
        self.txt_pnp.setFont(mono_font(9))
        self.txt_pnp.setMinimumHeight(260)
        self.txt_pnp.setPlainText("Checking devices...")
        pnp_lay.addWidget(self.txt_pnp)
        self.advanced_section.body_layout.addWidget(pnp_card)
        self.page_layout.addWidget(self.advanced_section)
        self.page_layout.addStretch(1)

    def _copy_report(self) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self.txt_pnp.toPlainText())
        self.btn_copy_report.setText("Copied")

    def update_report(self, hw: dict[str, Any]) -> None:
        lines = [
            f"[{d.get('Status') or d.get('status') or '?'}] "
            f"{d.get('FriendlyName') or d.get('friendlyName') or 'Unknown'} | "
            f"{d.get('Class') or d.get('category') or ''} | "
            f"{d.get('InstanceId') or d.get('instanceId') or ''}"
            for d in (hw.get("devices") or [])
        ]
        self.txt_pnp.setPlainText("\n".join(lines) if lines else "No matching devices found.")
