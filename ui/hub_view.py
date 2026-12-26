"""Calm editorial Devices gallery landing page for OpenFantech."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from backend.device_registry import get_registered_devices
from ui.theme import SegmentedControl, StateDiff, make_banner, make_button
from ui.widgets import DeviceHubCardWidget


class DeviceHubPage(QScrollArea):
    """Home screen displaying registered Fantech peripherals as calm gallery tiles."""

    openDeviceRequested = Signal(str)
    openSystemRequested = Signal()

    def __init__(self, on_rescan: Callable[[], None], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("deviceHubPage")
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self._on_rescan = on_rescan
        self._filter = "all"
        self._diff = StateDiff()
        self._latest_hub: dict[str, Any] = {}
        self._cards: dict[str, DeviceHubCardWidget] = {}
        self._has_loaded_once = False

        self.container = QWidget(self)
        self.container.setObjectName("scrollContainer")
        self.setWidget(self.container)

        self.page_layout = QVBoxLayout(self.container)
        self.page_layout.setContentsMargins(34, 28, 34, 32)
        self.page_layout.setSpacing(24)

        hdr = QHBoxLayout()
        hdr.setSpacing(12)
        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        self.lbl_title = QLabel("Devices", self.container)
        self.lbl_title.setObjectName("PageTitle")
        self.lbl_sub = QLabel("Checking devices...", self.container)
        self.lbl_sub.setObjectName("MutedLabel")
        title_col.addWidget(self.lbl_title)
        title_col.addWidget(self.lbl_sub)
        hdr.addLayout(title_col, 1)

        self.seg_filter = SegmentedControl(self.container)
        self.seg_filter.addItem("all", "All", onClick=lambda: self._set_filter("all"))
        self.seg_filter.addItem("connected", "Connected", onClick=lambda: self._set_filter("connected"))
        self.seg_filter.addItem("standby", "Standby", onClick=lambda: self._set_filter("standby"))
        self.seg_filter.setCurrentItem("all")
        hdr.addWidget(self.seg_filter)

        self.btn_hub_rescan = make_button("Refresh", "primary", self.container)
        self.btn_hub_rescan.clicked.connect(self._on_rescan)
        hdr.addWidget(self.btn_hub_rescan)
        self.page_layout.addLayout(hdr)

        self.banner_none_online = make_banner(
            "No devices connected",
            "Plug in a device and click Refresh.",
            action_text="Refresh",
            on_action=self._on_rescan,
            secondary_text="System",
            on_secondary=self.openSystemRequested.emit,
            parent=self.container,
        )
        self.banner_none_online.setVisible(False)
        self.page_layout.addWidget(self.banner_none_online)

        self.grid_host = QWidget(self.container)
        self.grid_layout = QGridLayout(self.grid_host)
        self.grid_layout.setContentsMargins(0, 0, 0, 0)
        self.grid_layout.setSpacing(20)
        self.page_layout.addWidget(self.grid_host)

        for desc in get_registered_devices():
            card = DeviceHubCardWidget(
                {
                    "id": desc.id,
                    "name": desc.name,
                    "shortName": desc.short_name,
                    "modelCode": desc.model_code,
                    "category": desc.category,
                    "accentHex": desc.accent_hex,
                    "summary": desc.summary,
                    "connectHint": desc.connect_hint,
                    "connected": False,
                    "statusLabel": "Standby",
                    "statusTone": "idle",
                    "transport": desc.transports[0] if desc.transports else "USB",
                },
                self.grid_host,
            )
            card.openRequested.connect(self.openDeviceRequested.emit)
            self._cards[desc.id] = card

        self.banner_empty_filter = make_banner(
            "No devices match this filter",
            "Switch back to All to see every device.",
            action_text="Show All",
            on_action=self._reset_filter,
            parent=self.container,
        )
        self.banner_empty_filter.setVisible(False)
        self.page_layout.addWidget(self.banner_empty_filter)

        self._relayout_cards()
        self.page_layout.addStretch(1)

    def _reset_filter(self) -> None:
        self.seg_filter.setCurrentItem("all")
        self._set_filter("all")

    def _set_filter(self, flt: str) -> None:
        self._filter = flt
        self._relayout_cards()

    def set_scanning(self, scanning: bool) -> None:
        self.btn_hub_rescan.setEnabled(not scanning)
        self.btn_hub_rescan.setText("Refreshing..." if scanning else "Refresh")

    def _relayout_cards(self) -> None:
        while self.grid_layout.count():
            self.grid_layout.takeAt(0)

        dev_states = {d["id"]: d for d in (self._latest_hub.get("devices") or [])}
        visible: list[tuple[bool, DeviceHubCardWidget]] = []
        for dev_id, card in self._cards.items():
            st = dev_states.get(dev_id) or {}
            is_conn = bool(st.get("connected"))
            show = (
                self._filter == "all"
                or (self._filter == "connected" and is_conn)
                or (self._filter == "standby" and not is_conn)
            )
            card.setVisible(show)
            if show:
                visible.append((is_conn, card))

        visible.sort(key=lambda pair: (0 if pair[0] else 1))

        self.banner_empty_filter.setVisible(len(visible) == 0)
        cols = 3 if len(visible) >= 3 else max(1, len(visible))
        for idx, (_conn, card) in enumerate(visible):
            self.grid_layout.addWidget(card, idx // cols, idx % cols)
        for c in range(3):
            self.grid_layout.setColumnStretch(c, 1 if c < cols else 0)

    def refresh_theme(self) -> None:
        self._diff.reset()
        for card in self._cards.values():
            card.artwork.update()
            card.pill_status.set_tone(card.pill_status._tone)

    def refresh(self, hub_summary: dict[str, Any]) -> None:
        self._latest_hub = hub_summary
        self._has_loaded_once = True
        devices = hub_summary.get("devices") or []
        total = int(hub_summary.get("totalCount", len(devices)))
        online = int(hub_summary.get("connectedCount", 0))

        sub_txt = f"{online} of {total} connected"
        if self._diff.changed("sum", sub_txt):
            self.lbl_sub.setText(sub_txt)

        show_offline_banner = self._has_loaded_once and online == 0 and self._filter == "all"
        if self._diff.changed("offline_banner", show_offline_banner):
            self.banner_none_online.setVisible(show_offline_banner)

        vis_sig = []
        for d in devices:
            did = d.get("id", "")
            card = self._cards.get(did)
            if card is not None:
                card.update_data(d)
            vis_sig.append((did, bool(d.get("connected"))))
        if self._diff.changed("vis", (self._filter, tuple(vis_sig))):
            self._relayout_cards()
