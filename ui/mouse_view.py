"""Calm Washi & Moss pages for Fantech Crypto Wireless (WGC3)."""

from __future__ import annotations

import json
from typing import Any, Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from backend.mouse_bridge import MOUSE_BUTTON_ACTIONS
from ui.theme import (
    CollapsibleSection,
    SegmentedControl,
    StateDiff,
    StatusPill,
    StudioSwitch,
    contrast_text_for,
    make_banner,
    make_button,
    make_card,
    mono_font,
)
from ui.widgets import MetricTileWidget, MouseCanvasWidget, PollingSparklineWidget

WGC3_RGB_MODES: list[tuple[int, str]] = [
    (0, "Off"),
    (1, "Rainbow"),
    (2, "Steady"),
    (3, "Breathing"),
    (4, "Tail"),
    (5, "Neon"),
    (6, "Response"),
    (7, "Stream"),
    (8, "Wave"),
    (9, "Blink"),
    (10, "Spectrum"),
]

BUTTON_LABELS = [
    "Left Click",
    "Right Click",
    "Middle Click",
    "Side Forward",
    "Side Back",
    "DPI Button",
]


class _FluentScrollPage(QScrollArea):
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


class MouseMonitorPage(_FluentScrollPage):
    """Mouse visual and everyday summary with technical tools inside Advanced."""

    def __init__(self, mouse_bridge: Any, parent: QWidget | None = None) -> None:
        super().__init__("mouseMonitorPage", parent)
        self.mouse = mouse_bridge
        self._diff = StateDiff()
        self._last_pressed: set[str] = set()
        self._last_wheel: str | None = None
        self._events: list[str] = []

        main_row = QHBoxLayout()
        main_row.setSpacing(18)
        self.page_layout.addLayout(main_row)

        m_card, m_lay, m_hdr = make_card("Mouse")
        self.badge_bat = StatusPill("Standby", "idle", m_card)
        if m_hdr is not None:
            m_hdr.addWidget(self.badge_bat, 0, Qt.AlignmentFlag.AlignVCenter)

        self.mouse_canvas = MouseCanvasWidget(m_card)
        self.mouse_canvas.setMinimumHeight(340)
        m_lay.addWidget(self.mouse_canvas)

        self.lbl_active = _muted("No buttons pressed", m_card)
        m_lay.addWidget(self.lbl_active)
        main_row.addWidget(m_card, 3)

        summary_col = QVBoxLayout()
        summary_col.setSpacing(16)
        main_row.addLayout(summary_col, 2)

        sum_card, sum_lay, _ = make_card("Status")
        tiles = QVBoxLayout()
        tiles.setSpacing(10)
        self.tile_dpi = MetricTileWidget("Active DPI", "-", "accent_text", sum_card)
        self.tile_bat = MetricTileWidget("Battery", "-", "", sum_card)
        self.tile_hz = MetricTileWidget("Speed (Hz)", "0", "cyan", sum_card)
        for t in (self.tile_dpi, self.tile_bat, self.tile_hz):
            tiles.addWidget(t)
        sum_lay.addLayout(tiles)
        summary_col.addWidget(sum_card)
        summary_col.addStretch(1)

        # Technical polling, distance check, and event log tucked in Advanced
        self.advanced_section = CollapsibleSection("Advanced", self.container, expanded=False)
        adv_lay = self.advanced_section.body_layout

        poll_card, poll_lay, poll_hdr = make_card("Polling Graph")
        if poll_hdr is not None:
            btn_reset = make_button("Reset", "ghost", poll_card)
            btn_reset.clicked.connect(lambda: self.mouse.reset_metrics())
            poll_hdr.addWidget(btn_reset, 0, Qt.AlignmentFlag.AlignRight)

        tiles_row = QHBoxLayout()
        tiles_row.setSpacing(10)
        self.tile_avg = MetricTileWidget("Average Hz", "0", "", poll_card)
        self.tile_peak = MetricTileWidget("Peak Hz", "0", "cyan", poll_card)
        self.tile_jit = MetricTileWidget("Jitter (ms)", "0.00", "", poll_card)
        for t in (self.tile_avg, self.tile_peak, self.tile_jit):
            tiles_row.addWidget(t)
        poll_lay.addLayout(tiles_row)

        self.sparkline = PollingSparklineWidget("accent_text", poll_card)
        poll_lay.addWidget(self.sparkline)
        self.lbl_detail = _muted("Packets: 0", poll_card)
        self.lbl_detail.setFont(mono_font(9))
        poll_lay.addWidget(self.lbl_detail)
        adv_lay.addWidget(poll_card)

        adv_bottom = QHBoxLayout()
        adv_bottom.setSpacing(16)

        cpi_card, cpi_lay, cpi_hdr = make_card("DPI Check")
        if cpi_hdr is not None:
            btn_cpi = make_button("Reset", "ghost", cpi_card)
            btn_cpi.clicked.connect(lambda: self.mouse.reset_cpi_counter())
            cpi_hdr.addWidget(btn_cpi, 0, Qt.AlignmentFlag.AlignRight)
        cpi_lay.addWidget(_muted("Reset, then move the mouse 1 inch to compare counts against DPI.", cpi_card))
        self.lbl_cpi = QLabel("X: 0  ·  Y: 0  ·  Total: 0.0", cpi_card)
        self.lbl_cpi.setFont(mono_font(10, bold=True))
        cpi_lay.addWidget(self.lbl_cpi)
        adv_bottom.addWidget(cpi_card, 1)

        log_card, log_lay, log_hdr = make_card("Input Log")
        if log_hdr is not None:
            btn_clr = make_button("Clear", "ghost", log_card)
            btn_clr.clicked.connect(self._clear_log)
            log_hdr.addWidget(btn_clr, 0, Qt.AlignmentFlag.AlignRight)
        self.txt_log = QPlainTextEdit(log_card)
        self.txt_log.setReadOnly(True)
        self.txt_log.setFont(mono_font(9))
        self.txt_log.setFixedHeight(110)
        log_lay.addWidget(self.txt_log)
        adv_bottom.addWidget(log_card, 1)
        adv_lay.addLayout(adv_bottom)

        self.page_layout.addWidget(self.advanced_section)
        self.page_layout.addStretch(1)

    def _clear_log(self) -> None:
        self._events.clear()
        self.txt_log.clear()

    def refresh_theme(self) -> None:
        self._diff.reset()
        self.mouse_canvas.invalidate_cache()
        for t in (self.tile_dpi, self.tile_bat, self.tile_hz, self.tile_avg, self.tile_peak, self.tile_jit):
            t.refresh_theme()
        self.sparkline.update()

    def refresh(self, snap: dict[str, Any]) -> None:
        live = snap.get("live") or {}
        polling = snap.get("polling") or {}
        cfg = snap.get("config") or {}
        bat = snap.get("battery") or {}
        connected = bool(snap.get("connected"))

        buttons = list(live.get("buttons") or [])
        pressed_set = set(buttons)
        wheel = live.get("wheelDirection")

        stages = cfg.get("stages") or []
        act_idx = int(cfg.get("activeStage", 0))
        stage_hex = str(stages[act_idx].get("color", "#2B594B")) if 0 <= act_idx < len(stages) else "#2B594B"
        self.mouse_canvas.set_telemetry(pressed_set, wheel, stage_hex)

        pct = bat.get("pct")
        bat_txt = f"{pct}%" if connected and pct is not None else ("Connected" if connected else "Standby")
        if self._diff.changed("bat", (bat_txt, connected)):
            self.badge_bat.set_status(bat_txt, "ok" if connected else "idle")

        act_txt = f"Pressed: {', '.join(buttons)}" if buttons else "No buttons pressed"
        if self._diff.changed("btns", act_txt):
            self.lbl_active.setText(act_txt)

        dpi_val = cfg.get("activeDpi")
        self.tile_dpi.set_value(f"{dpi_val}" if dpi_val else "-")
        self.tile_bat.set_value(f"{pct}%" if pct is not None else "-")
        self.tile_hz.set_value(f"{polling.get('currentHz', 0.0):.0f}")
        self.tile_avg.set_value(f"{polling.get('avgHz', 0.0):.0f}")
        self.tile_peak.set_value(f"{polling.get('peakHz', 0.0):.0f}")
        self.tile_jit.set_value(f"{polling.get('jitterMs', 0.0):.2f}")
        self.sparkline.set_history(polling.get("hzHistory") or [])

        detail = f"Packets: {polling.get('totalPackets', 0)}  ·  dX: {live.get('dx', 0)}  dY: {live.get('dy', 0)}"
        if self._diff.changed("detail", detail):
            self.lbl_detail.setText(detail)

        cpi = f"X: {live.get('cpiCountsX', 0)}  ·  Y: {live.get('cpiCountsY', 0)}  ·  Total: {live.get('cpiMagnitude', 0.0)}"
        if self._diff.changed("cpi", cpi):
            self.lbl_cpi.setText(cpi)

        newly = pressed_set - self._last_pressed
        if newly or (wheel and wheel != self._last_wheel):
            parts = [f"Press {b}" for b in sorted(newly)]
            if wheel and wheel != self._last_wheel:
                parts.append(f"Scroll {wheel.lower()}")
            self._events.insert(0, " · ".join(parts))
            self._events = self._events[:35]
            self.txt_log.setPlainText("\n".join(self._events))
        self._last_pressed = pressed_set
        self._last_wheel = wheel


class MouseConfigPage(_FluentScrollPage):
    """Plain-language settings page for Crypto Wireless WGC3."""

    def __init__(
        self,
        mouse_bridge: Any,
        run_async: Callable[[Callable[[], Any], Callable[[Any], None] | None], None],
        on_rescan: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__("mouseConfigPage", parent)
        self.mouse = mouse_bridge
        self.run_async = run_async
        self._loaded_once = False
        self._syncing = False

        self.banner_offline = make_banner(
            "Mouse not connected",
            "Plug in the receiver or a USB-C cable, then click Reload.",
            action_text="Reload",
            on_action=self._refresh_eeprom,
            secondary_text="Refresh" if on_rescan else "",
            on_secondary=on_rescan,
            parent=self.container,
        )
        self.banner_offline.setVisible(False)
        self.page_layout.addWidget(self.banner_offline)

        top = QHBoxLayout()
        btn_refresh = make_button("Reload", "primary", self)
        btn_refresh.clicked.connect(self._refresh_eeprom)
        btn_export = make_button("Save Profile", "ghost", self)
        btn_export.clicked.connect(self._export_profile)
        self.lbl_status = _muted("Ready", self)
        top.addWidget(btn_refresh)
        top.addWidget(btn_export)
        top.addStretch(1)
        top.addWidget(self.lbl_status)
        self.page_layout.addLayout(top)

        perf_card, perf_lay, perf_hdr = make_card("Performance")
        self.page_layout.addWidget(perf_card)
        self.lbl_power = StatusPill("Standby", "idle", perf_card)
        if perf_hdr is not None:
            perf_hdr.addWidget(self.lbl_power, 0, Qt.AlignmentFlag.AlignRight)

        p_row = QHBoxLayout()
        p_row.addWidget(QLabel("Polling Rate", perf_card))
        self.seg_poll = SegmentedControl(perf_card)
        for hz in ("125", "250", "500", "1000"):
            self.seg_poll.addItem(hz, f"{hz} Hz", onClick=lambda _=False, h=int(hz): self._on_poll_click(h))
        self.seg_poll.setCurrentItem("1000")
        p_row.addWidget(self.seg_poll)
        p_row.addStretch(1)
        perf_lay.addLayout(p_row)

        d_row = QHBoxLayout()
        d_row.addWidget(QLabel("Click Delay", perf_card))
        self.lbl_deb = QLabel("4 ms", perf_card)
        self.lbl_deb.setFont(mono_font(10, bold=True))
        self.sl_deb = QSlider(Qt.Orientation.Horizontal, perf_card)
        self.sl_deb.setRange(1, 30)
        self.sl_deb.setValue(4)
        self.sl_deb.valueChanged.connect(lambda v: self.lbl_deb.setText(f"{v} ms"))
        btn_deb = make_button("Apply", "primary", perf_card)
        btn_deb.clicked.connect(lambda: self._apply({"debounceMs": self.sl_deb.value()}, "Click delay"))
        d_row.addWidget(self.lbl_deb)
        d_row.addWidget(self.sl_deb, 1)
        d_row.addWidget(btn_deb)
        perf_lay.addLayout(d_row)

        rgb_card, rgb_lay, _ = make_card("Lighting")
        self.page_layout.addWidget(rgb_card)

        rgb_grid = QGridLayout()
        rgb_grid.setSpacing(12)
        rgb_grid.addWidget(QLabel("Effect", rgb_card), 0, 0)
        self.combo_rgb = QComboBox(rgb_card)
        self.combo_rgb.addItems([nm for _i, nm in WGC3_RGB_MODES])
        rgb_grid.addWidget(self.combo_rgb, 0, 1)

        rgb_grid.addWidget(QLabel("Brightness", rgb_card), 1, 0)
        self.sl_bright = QSlider(Qt.Orientation.Horizontal, rgb_card)
        self.sl_bright.setRange(0, 255)
        self.sl_bright.setValue(128)
        rgb_grid.addWidget(self.sl_bright, 1, 1)

        rgb_grid.addWidget(QLabel("Speed", rgb_card), 2, 0)
        self.sl_speed = QSlider(Qt.Orientation.Horizontal, rgb_card)
        self.sl_speed.setRange(1, 5)
        self.sl_speed.setValue(3)
        rgb_grid.addWidget(self.sl_speed, 2, 1)
        rgb_lay.addLayout(rgb_grid)

        self.sw_wireless_rgb = StudioSwitch("Keep lights on while wireless", rgb_card)
        btn_apply_rgb = make_button("Apply Lighting", "primary", rgb_card)
        btn_apply_rgb.clicked.connect(self._apply_rgb)
        rgb_bot = QHBoxLayout()
        rgb_bot.addWidget(self.sw_wireless_rgb, 1)
        rgb_bot.addWidget(btn_apply_rgb)
        rgb_lay.addLayout(rgb_bot)

        dpi_card, dpi_lay, dpi_hdr = make_card("DPI Stages")
        self.page_layout.addWidget(dpi_card)
        if dpi_hdr is not None:
            btn_dpi = make_button("Apply DPI", "primary", dpi_card)
            btn_dpi.clicked.connect(self._apply_dpi)
            dpi_hdr.addWidget(btn_dpi, 0, Qt.AlignmentFlag.AlignRight)

        cnt_row = QHBoxLayout()
        cnt_row.addWidget(_muted("Stages:", dpi_card))
        self.combo_stage_cnt = QComboBox(dpi_card)
        self.combo_stage_cnt.addItems(["1", "2", "3", "4", "5", "6"])
        self.combo_stage_cnt.setCurrentIndex(5)
        cnt_row.addWidget(self.combo_stage_cnt)
        cnt_row.addSpacing(12)
        cnt_row.addWidget(_muted("Active:", dpi_card))
        self.combo_active_stage = QComboBox(dpi_card)
        self.combo_active_stage.addItems(["1", "2", "3", "4", "5", "6"])
        self.combo_active_stage.setCurrentIndex(1)
        cnt_row.addWidget(self.combo_active_stage)
        cnt_row.addStretch(1)
        dpi_lay.addLayout(cnt_row)

        self._stages: list[dict[str, Any]] = []
        default_dpis = [400, 800, 1600, 2400, 3200, 6400]
        default_cols = ["#8C2318", "#2B594B", "#8C5B1A", "#5A4E7C", "#366375", "#4B5563"]
        for i in range(6):
            row = QHBoxLayout()
            lbl_s = QLabel(f"Stage {i + 1}", dpi_card)
            lbl_s.setFixedWidth(64)
            lbl_v = QLabel(f"{default_dpis[i]} DPI", dpi_card)
            lbl_v.setFont(mono_font(10, bold=True))
            lbl_v.setFixedWidth(84)
            sl = QSlider(Qt.Orientation.Horizontal, dpi_card)
            sl.setRange(2, 100)
            sl.setValue(default_dpis[i] // 100)
            sl.valueChanged.connect(lambda v, lv=lbl_v: lv.setText(f"{v * 100} DPI"))
            btn_col = QPushButton(default_cols[i], dpi_card)
            btn_col.setFixedWidth(92)
            btn_col.setStyleSheet(
                f"background-color: {default_cols[i]}; color: {contrast_text_for(default_cols[i])}; border-radius: 8px;"
            )
            btn_col.clicked.connect(lambda _=False, idx=i: self._pick_stage_color(idx))
            row.addWidget(lbl_s)
            row.addWidget(lbl_v)
            row.addWidget(sl, 1)
            row.addWidget(btn_col)
            dpi_lay.addLayout(row)
            self._stages.append({"slider": sl, "label": lbl_v, "btn": btn_col, "color": default_cols[i]})

        btn_card, btn_lay, btn_hdr = make_card("Buttons")
        self.page_layout.addWidget(btn_card)
        if btn_hdr is not None:
            btn_save_map = make_button("Apply Buttons", "primary", btn_card)
            btn_save_map.clicked.connect(self._apply_buttons)
            btn_hdr.addWidget(btn_save_map, 0, Qt.AlignmentFlag.AlignRight)

        b_grid = QGridLayout()
        b_grid.setSpacing(12)
        action_labels = [a["label"] for a in MOUSE_BUTTON_ACTIONS]
        defaults = ["Left Click", "Right Click", "Middle Click", "Side Forward (X2)", "Side Back (X1)", "DPI Loop"]
        self._btn_combos: list[QComboBox] = []
        for i in range(6):
            box = QVBoxLayout()
            box.addWidget(_muted(BUTTON_LABELS[i], btn_card))
            cb = QComboBox(btn_card)
            cb.addItems(action_labels)
            cb.setCurrentText(defaults[i])
            box.addWidget(cb)
            b_grid.addLayout(box, i // 2, i % 2)
            self._btn_combos.append(cb)
        btn_lay.addLayout(b_grid)
        self.page_layout.addStretch(1)

    def _on_poll_click(self, hz: int) -> None:
        if not self._syncing:
            self._apply({"pollingHz": hz}, f"{hz} Hz")

    def _pick_stage_color(self, idx: int) -> None:
        c = QColorDialog.getColor(QColor(self._stages[idx]["color"]), self.window(), f"Stage {idx + 1} Color")
        if c.isValid():
            self._set_stage_color(idx, c.name())

    def _set_stage_color(self, idx: int, hex_c: str) -> None:
        self._stages[idx]["color"] = hex_c
        btn = self._stages[idx]["btn"]
        btn.setText(hex_c)
        btn.setStyleSheet(f"background-color: {hex_c}; color: {contrast_text_for(hex_c)}; border-radius: 8px;")

    def _refresh_eeprom(self) -> None:
        self.lbl_status.setText("Loading...")
        self.run_async(self.mouse.refresh_wgc3_state, self._on_refresh_done)

    def _on_refresh_done(self, res: dict[str, Any]) -> None:
        if res.get("ok"):
            self._loaded_once = False
            self.lbl_status.setText("Synced")
        else:
            self.lbl_status.setText("Could not load settings")

    def _apply(self, body: dict[str, Any], label: str) -> None:
        self.lbl_status.setText(f"Saving {label.lower()}...")
        self.run_async(lambda: self.mouse.apply_config(body), lambda r: self._on_write_done(r, label))

    def _on_write_done(self, res: dict[str, Any], label: str) -> None:
        if res.get("ok"):
            self._loaded_once = False
            self.lbl_status.setText(f"Saved: {label}")
        else:
            self.lbl_status.setText(f"Could not save {label.lower()}")

    def _apply_rgb(self) -> None:
        self._apply(
            {
                "rgb": {
                    "mode": self.combo_rgb.currentIndex(),
                    "brightness": self.sl_bright.value(),
                    "speed": self.sl_speed.value(),
                    "wirelessEnabled": self.sw_wireless_rgb.isChecked(),
                }
            },
            "Lighting",
        )

    def _apply_dpi(self) -> None:
        stages = [{"index": i, "dpi": st["slider"].value() * 100, "color": st["color"]} for i, st in enumerate(self._stages)]
        self._apply(
            {
                "stageCount": int(self.combo_stage_cnt.currentText()),
                "activeStage": int(self.combo_active_stage.currentText()) - 1,
                "stages": stages,
            },
            "DPI",
        )

    def _apply_buttons(self) -> None:
        label_to_id = {a["label"]: a["id"] for a in MOUSE_BUTTON_ACTIONS}
        items = [{"buttonIndex": i, "actionId": label_to_id.get(cb.currentText(), "disabled")} for i, cb in enumerate(self._btn_combos)]
        self._apply({"buttons": items}, "Buttons")

    def _export_profile(self) -> None:
        snap = self.mouse.get_snapshot()
        path, _ = QFileDialog.getSaveFileName(self, "Save Mouse Profile", "crypto_wgc3_profile.json", "JSON (*.json)")
        if path:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(snap.get("config") or {}, fh, indent=2)

    def refresh(self, snap: dict[str, Any]) -> None:
        connected = bool(snap.get("connected"))
        self.banner_offline.setVisible(not connected)
        bat = snap.get("battery") or {}
        if connected and bat.get("pct") is not None:
            self.lbl_power.set_status(f"Battery {bat['pct']}%", "ok")
        elif not connected:
            self.lbl_power.set_status("Standby", "idle")

        cfg = snap.get("config") or {}
        if cfg and not self._loaded_once:
            self._loaded_once = True
            self._syncing = True
            try:
                self.seg_poll.setCurrentItem(str(cfg.get("pollingHz", 1000)))
                deb = max(1, min(30, int(cfg.get("debounceMs", 4))))
                self.sl_deb.setValue(deb)
                self.lbl_deb.setText(f"{deb} ms")

                rgb = cfg.get("rgb") or {}
                self.combo_rgb.setCurrentIndex(max(0, min(10, int(rgb.get("mode", 1)))))
                self.sl_bright.setValue(max(0, min(255, int(rgb.get("brightness", 128)))))
                self.sl_speed.setValue(max(1, min(5, int(rgb.get("speed", 3)))))
                self.sw_wireless_rgb.setChecked(bool(rgb.get("wirelessEnabled")))

                cnt = max(1, min(6, int(cfg.get("stageCount", 6))))
                act = max(0, min(cnt - 1, int(cfg.get("activeStage", 0))))
                self.combo_stage_cnt.setCurrentIndex(cnt - 1)
                self.combo_active_stage.setCurrentIndex(act)

                for i, st in enumerate((cfg.get("stages") or [])[:6]):
                    dpi = max(200, min(10000, int(st.get("dpi", 800))))
                    col = str(st.get("color", "#2B594B"))
                    self._stages[i]["slider"].setValue(dpi // 100)
                    self._stages[i]["label"].setText(f"{dpi} DPI")
                    self._set_stage_color(i, col)

                id_to_lbl = {a["id"]: a["label"] for a in MOUSE_BUTTON_ACTIONS}
                for b in cfg.get("buttons") or []:
                    idx = int(b.get("buttonIndex", -1))
                    if 0 <= idx < 6:
                        self._btn_combos[idx].setCurrentText(id_to_lbl.get(str(b.get("actionId", "")), "Disabled"))
            finally:
                self._syncing = False


class MouseWorkspacePage(QWidget):
    """Crypto Wireless WGC3 workspace with Overview and Settings tabs."""

    def __init__(
        self,
        mouse_bridge: Any,
        run_async: Callable[[Callable[[], Any], Callable[[Any], None] | None], None],
        on_rescan: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("mouseWorkspacePage")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 14, 24, 0)
        layout.setSpacing(6)

        bar = QHBoxLayout()
        self.seg = SegmentedControl(self)
        self.stack = QStackedWidget(self)

        self.page_mon = MouseMonitorPage(mouse_bridge, self.stack)
        self.page_cfg = MouseConfigPage(mouse_bridge, run_async, on_rescan, self.stack)

        self.stack.addWidget(self.page_mon)
        self.stack.addWidget(self.page_cfg)

        self.seg.addItem("monitor", "Overview", onClick=lambda: self.stack.setCurrentWidget(self.page_mon))
        self.seg.addItem("config", "Settings", onClick=lambda: self.stack.setCurrentWidget(self.page_cfg))
        self.seg.setCurrentItem("monitor")

        bar.addWidget(self.seg)
        bar.addStretch(1)
        layout.addLayout(bar)
        layout.addWidget(self.stack, 1)

    def is_raw_needed(self) -> bool:
        return self.stack.currentWidget() is self.page_mon

    def refresh_theme(self) -> None:
        self.page_mon.refresh_theme()

    def refresh(self, snap: dict[str, Any]) -> None:
        cur = self.stack.currentWidget()
        if cur is self.page_mon:
            self.page_mon.refresh(snap)
        elif cur is self.page_cfg:
            self.page_cfg.refresh(snap)
