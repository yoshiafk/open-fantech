"""Washi & Moss theme tokens, pure PySide6 controls, and state diffing."""

from __future__ import annotations

import ctypes
from typing import Any, Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCursor, QFont, QFontMetrics
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

# Verified WCAG AA pairings (see DESIGN.md and contrast-check.py).
LIGHT_PALETTE: dict[str, str] = {
    "bg": "#F5F2EB",
    "card": "#FDFCF9",
    "surface": "#EDE8DF",
    "surface_alt": "#E3DDD2",
    "border": "#DFD9CE",
    "border_strong": "#868076",
    "text": "#1C1B18",
    "muted": "#5E5A52",
    "accent": "#2B594B",
    "accent_hover": "#21473C",
    "accent_text": "#255043",
    "accent_glow": "#2B594B",
    "accent_bg": "#E6EFEA",
    "cyan": "#8C5B1A",
    "purple": "#255043",
    "green": "#1E5631",
    "green_bg": "#E2F0E6",
    "amber": "#7C4A03",
    "amber_bg": "#F9EEDB",
    "red": "#8C2318",
    "red_bg": "#F9E4E1",
    "canvas_bg": "#F0ECE3",
    "shell_fill": "#ECE7DD",
    "shell_stroke": "#9A9488",
}

DARK_PALETTE: dict[str, str] = {
    "bg": "#151716",
    "card": "#1C1F1D",
    "surface": "#242826",
    "surface_alt": "#2E3330",
    "border": "#313734",
    "border_strong": "#6B736E",
    "text": "#EFECE4",
    "muted": "#A6A298",
    "accent": "#2F6B59",
    "accent_hover": "#397E69",
    "accent_text": "#84C3AE",
    "accent_glow": "#84C3AE",
    "accent_bg": "#1D2D27",
    "cyan": "#D7A964",
    "purple": "#84C3AE",
    "green": "#7BD89E",
    "green_bg": "#182C21",
    "amber": "#F0BE6B",
    "amber_bg": "#2E2514",
    "red": "#F28B82",
    "red_bg": "#311B1A",
    "canvas_bg": "#181B19",
    "shell_fill": "#232725",
    "shell_stroke": "#59615C",
}

_IS_DARK = False


def isDarkTheme() -> bool:
    return _IS_DARK


def is_dark_theme() -> bool:
    return _IS_DARK


def get_palette() -> dict[str, str]:
    return DARK_PALETTE if _IS_DARK else LIGHT_PALETTE


def apply_studio_theme(dark: bool = False) -> None:
    global _IS_DARK
    _IS_DARK = bool(dark)


def _linearize_channel(val: int) -> float:
    c = val / 255.0
    if c <= 0.03928:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def contrast_text_for(hex_color: str) -> str:
    """Return #1C1B18 or #FFFFFF with the higher WCAG contrast against hex_color."""
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(ch * 2 for ch in cleaned)
    if len(cleaned) != 6:
        return "#FFFFFF"
    try:
        r = int(cleaned[0:2], 16)
        g = int(cleaned[2:4], 16)
        b = int(cleaned[4:6], 16)
    except ValueError:
        return "#FFFFFF"
    lum = (
        0.2126 * _linearize_channel(r)
        + 0.7152 * _linearize_channel(g)
        + 0.0722 * _linearize_channel(b)
    )
    white_ratio = 1.05 / (lum + 0.05)
    dark_lum = 0.0110  # #1C1B18
    dark_ratio = (lum + 0.05) / (dark_lum + 0.05)
    return "#FFFFFF" if white_ratio >= dark_ratio else "#1C1B18"


def apply_windows_titlebar_theme(hwnd: int, dark: bool) -> None:
    """Sync Windows 11 native DWM caption bar with Light/Dark mode."""
    if not hwnd:
        return
    try:
        dwmapi = ctypes.WinDLL("dwmapi")
        val = ctypes.c_int(1 if dark else 0)
        dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(int(hwnd)), 20, ctypes.byref(val), ctypes.sizeof(val))
    except Exception:
        pass


def ui_font(size: int = 10, bold: bool = False) -> QFont:
    f = QFont("Segoe UI", size)
    if bold:
        f.setWeight(QFont.Weight.DemiBold)
    return f


def mono_font(size: int = 10, bold: bool = False) -> QFont:
    f = QFont("Consolas", size)
    f.setStyleHint(QFont.StyleHint.Monospace)
    if bold:
        f.setWeight(QFont.Weight.Bold)
    return f


def build_window_qss() -> str:
    p = get_palette()
    return f"""
    QMainWindow, QWidget#centralRoot {{
        background-color: {p['bg']};
        color: {p['text']};
        font-family: "Segoe UI", sans-serif;
        font-size: 12px;
    }}
    QWidget#Sidebar {{
        background-color: {p['card']};
        border-right: 1px solid {p['border']};
    }}
    QWidget#TopHeader {{
        background-color: {p['bg']};
        border-bottom: 1px solid {p['border']};
    }}
    QFrame#SidebarDivider {{
        background-color: {p['border']};
        border: none;
        max-height: 1px;
        min-height: 1px;
    }}
    QScrollArea, QWidget#scrollContainer {{
        background-color: {p['bg']};
        border: none;
    }}
    QFrame#StudioCard {{
        background-color: {p['card']};
        border: 1px solid {p['border']};
        border-radius: 14px;
    }}
    QFrame#SubCard {{
        background-color: {p['surface']};
        border: 1px solid {p['border']};
        border-radius: 10px;
    }}
    QFrame#HubCard {{
        background-color: {p['card']};
        border: 1px solid {p['border']};
        border-radius: 14px;
    }}
    QFrame#HubCard[connected="true"] {{
        background-color: {p['card']};
        border: 1px solid {p['border_strong']};
    }}
    QFrame#HubCard:hover {{
        background-color: {p['surface']};
        border: 1px solid {p['border_strong']};
    }}
    QFrame#HubCard:focus {{
        border: 2px solid {p['accent_glow']};
    }}
    QFrame#NoticeBanner {{
        background-color: {p['surface']};
        border: 1px solid {p['border']};
        border-left: 3px solid {p['accent']};
        border-radius: 12px;
    }}
    QLabel {{
        color: {p['text']};
        background: transparent;
    }}
    QLabel#PageTitle {{
        font-size: 22px;
        font-weight: 600;
        color: {p['text']};
    }}
    QLabel#CardTitle {{
        font-size: 13px;
        font-weight: 600;
        color: {p['text']};
    }}
    QLabel#MutedLabel {{
        font-size: 12px;
        color: {p['muted']};
    }}
    QLabel#CardAction {{
        font-size: 12px;
        font-weight: 600;
        color: {p['accent_text']};
    }}
    QPushButton {{
        background-color: {p['surface']};
        color: {p['text']};
        border: 1px solid {p['border_strong']};
        border-radius: 10px;
        padding: 7px 14px;
        min-height: 22px;
        font-size: 12px;
        font-weight: 500;
    }}
    QPushButton:hover {{
        background-color: {p['surface_alt']};
        border-color: {p['text']};
    }}
    QPushButton:pressed {{
        background-color: {p['border']};
    }}
    QPushButton:checked {{
        background-color: {p['accent']};
        color: #FFFFFF;
        border-color: {p['accent']};
    }}
    QPushButton:focus {{
        border: 2px solid {p['accent_glow']};
    }}
    QPushButton:disabled {{
        color: {p['muted']};
        background-color: {p['card']};
        border-color: {p['border']};
    }}
    QPushButton#PrimaryBtn {{
        background-color: {p['accent']};
        color: #FFFFFF;
        border: 1px solid {p['accent']};
        font-weight: 600;
    }}
    QPushButton#PrimaryBtn:hover {{
        background-color: {p['accent_hover']};
        border-color: {p['accent_hover']};
    }}
    QPushButton#PrimaryBtn:focus {{
        border: 2px solid {p['text']};
    }}
    QPushButton#BackBtn {{
        background-color: transparent;
        color: {p['muted']};
        border: 1px solid transparent;
        border-radius: 10px;
        padding: 5px 10px;
        font-weight: 500;
    }}
    QPushButton#BackBtn:hover {{
        background-color: {p['surface']};
        color: {p['text']};
        border-color: {p['border']};
    }}
    QPushButton#BackBtn:focus {{
        border: 2px solid {p['accent_glow']};
    }}
    QPushButton#DangerBtn {{
        background-color: {p['red_bg']};
        color: {p['red']};
        border: 1px solid {p['red']};
        font-weight: 600;
    }}
    QPushButton#NavBtn {{
        background-color: transparent;
        color: {p['muted']};
        border: none;
        border-left: 3px solid transparent;
        border-radius: 10px;
        padding: 9px 12px;
        text-align: left;
        font-weight: 500;
    }}
    QPushButton#NavBtn:hover {{
        background-color: {p['surface']};
        color: {p['text']};
    }}
    QPushButton#NavBtn:checked {{
        background-color: {p['surface']};
        color: {p['text']};
        border-left: 3px solid {p['accent']};
        font-weight: 600;
    }}
    QPushButton#NavBtn:focus {{
        border: 2px solid {p['accent_glow']};
    }}
    QPushButton#DisclosureBtn {{
        background-color: transparent;
        color: {p['muted']};
        border: 1px solid {p['border']};
        border-radius: 10px;
        padding: 8px 14px;
        text-align: left;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton#DisclosureBtn:hover {{
        background-color: {p['surface']};
        color: {p['text']};
        border-color: {p['border_strong']};
    }}
    QPushButton#DisclosureBtn:checked {{
        background-color: {p['surface']};
        color: {p['text']};
        border-color: {p['border_strong']};
    }}
    QPushButton#DisclosureBtn:focus {{
        border: 2px solid {p['accent_glow']};
    }}
    QFrame#SegmentedHost {{
        background-color: {p['surface']};
        border: 1px solid {p['border']};
        border-radius: 10px;
    }}
    QPushButton#SegItem {{
        background-color: transparent;
        color: {p['muted']};
        border: 1px solid transparent;
        border-radius: 8px;
        padding: 5px 14px;
        font-size: 12px;
        font-weight: 500;
    }}
    QPushButton#SegItem:hover {{
        color: {p['text']};
    }}
    QPushButton#SegItem:checked {{
        background-color: {p['card']};
        color: {p['text']};
        border: 1px solid {p['border']};
        font-weight: 600;
    }}
    QPushButton#SegItem:focus {{
        border: 2px solid {p['accent_glow']};
    }}
    QComboBox {{
        background-color: {p['card']};
        color: {p['text']};
        border: 1px solid {p['border_strong']};
        border-radius: 10px;
        padding: 5px 12px;
        min-height: 22px;
        font-size: 12px;
    }}
    QComboBox:hover {{
        border-color: {p['text']};
    }}
    QComboBox:focus {{
        border: 2px solid {p['accent_glow']};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 22px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {p['card']};
        color: {p['text']};
        border: 1px solid {p['border_strong']};
        selection-background-color: {p['surface']};
        selection-color: {p['text']};
        outline: none;
    }}
    QSlider::groove:horizontal {{
        height: 4px;
        background: {p['border_strong']};
        border-radius: 2px;
    }}
    QSlider::sub-page:horizontal {{
        background: {p['accent']};
        border-radius: 2px;
    }}
    QSlider::handle:horizontal {{
        background: {p['card']};
        border: 2px solid {p['accent']};
        width: 14px;
        height: 14px;
        margin: -6px 0;
        border-radius: 7px;
    }}
    QProgressBar {{
        background-color: {p['surface']};
        border: 1px solid {p['border']};
        border-radius: 4px;
        height: 8px;
        text-align: center;
    }}
    QProgressBar::chunk {{
        background-color: {p['accent']};
        border-radius: 3px;
    }}
    QCheckBox {{
        color: {p['text']};
        spacing: 8px;
    }}
    QCheckBox::indicator {{
        width: 16px;
        height: 16px;
        border-radius: 5px;
        border: 1px solid {p['border_strong']};
        background-color: {p['card']};
    }}
    QCheckBox::indicator:checked {{
        background-color: {p['accent']};
        border: 2px solid {p['accent']};
    }}
    QPlainTextEdit {{
        background-color: {p['canvas_bg']};
        color: {p['text']};
        border: 1px solid {p['border']};
        border-radius: 10px;
        padding: 10px;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 7px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {p['border_strong']};
        border-radius: 3px;
        min-height: 28px;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    """


def make_button(text: str, variant: str = "ghost", parent: QWidget | None = None) -> QPushButton:
    btn = QPushButton(text, parent)
    btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
    btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    if variant == "primary":
        btn.setObjectName("PrimaryBtn")
    elif variant == "back":
        btn.setObjectName("BackBtn")
    elif variant == "danger":
        btn.setObjectName("DangerBtn")
    return btn


class StatusPill(QLabel):
    """Quiet semantic status indicator marking real connection states only."""

    def __init__(self, text: str = "", tone: str = "idle", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._raw_text = text
        self._tone = tone
        self._theme_dark = is_dark_theme()
        self.setFont(ui_font(9, bold=True))
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.set_status(text, tone)

    def _sync_width(self) -> None:
        fm = QFontMetrics(self.font())
        self.setFixedWidth(max(58, fm.horizontalAdvance(self.text()) + 22))
        self.setFixedHeight(25)
        self.updateGeometry()

    def set_tone(self, tone: str) -> None:
        self._tone = tone
        self._theme_dark = is_dark_theme()
        p = get_palette()
        if tone == "ok":
            fg, bg, br = p["green"], p["green_bg"], p["border"]
        elif tone == "warn":
            fg, bg, br = p["amber"], p["amber_bg"], p["border"]
        elif tone == "error":
            fg, bg, br = p["red"], p["red_bg"], p["border"]
        elif tone == "accent":
            fg, bg, br = "#FFFFFF", p["accent"], p["accent"]
        else:
            fg, bg, br = p["muted"], p["surface"], p["border"]
        self.setStyleSheet(
            f"color: {fg}; background-color: {bg}; border: 1px solid {br}; "
            "border-radius: 8px; padding: 0 7px;"
        )

    def set_status(self, text: str, tone: str) -> None:
        prefix = "● " if tone in ("ok", "warn", "error") else ""
        disp = f"{prefix}{text}" if text else ""
        if self.text() != disp:
            self.setText(disp)
            self._sync_width()
        if tone != self._tone or self._theme_dark != is_dark_theme():
            self.set_tone(tone)


class SegmentedControl(QFrame):
    """Minimalist pure-PySide6 segmented tab switcher."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SegmentedHost")
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(4, 4, 4, 4)
        self._lay.setSpacing(2)
        self._buttons: dict[str, QPushButton] = {}
        self._current: str = ""

    def addItem(self, key: str, label: str, onClick: Callable[[], None] | None = None) -> None:
        btn = QPushButton(label, self)
        btn.setObjectName("SegItem")
        btn.setCheckable(True)
        btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        def _handle() -> None:
            self.setCurrentItem(key)
            if onClick is not None:
                onClick()

        btn.clicked.connect(_handle)
        self._buttons[key] = btn
        self._lay.addWidget(btn)

    def setCurrentItem(self, key: str) -> None:
        self._current = key
        for k, b in self._buttons.items():
            b.setChecked(k == key)

    def currentRouteKey(self) -> str:
        return self._current


class CollapsibleSection(QWidget):
    """Disclosure section keeping technical panels collapsed until requested."""

    toggled = Signal(bool)

    def __init__(self, title: str = "Advanced", parent: QWidget | None = None, expanded: bool = False) -> None:
        super().__init__(parent)
        self._title = title
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 4, 0, 0)
        root.setSpacing(12)

        self.toggle_btn = QPushButton(self)
        self.toggle_btn.setObjectName("DisclosureBtn")
        self.toggle_btn.setCheckable(True)
        self.toggle_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.toggle_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.toggle_btn.toggled.connect(self.set_expanded)
        root.addWidget(self.toggle_btn)

        self.body = QWidget(self)
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(14)
        root.addWidget(self.body)

        self.set_expanded(expanded)

    def is_expanded(self) -> bool:
        return bool(self.toggle_btn.isChecked())

    def set_expanded(self, expanded: bool) -> None:
        flag = bool(expanded)
        if self.toggle_btn.isChecked() != flag:
            self.toggle_btn.blockSignals(True)
            self.toggle_btn.setChecked(flag)
            self.toggle_btn.blockSignals(False)
        arrow = "▾" if flag else "▸"
        self.toggle_btn.setText(f"{arrow}  {self._title}")
        self.body.setVisible(flag)
        self.toggled.emit(flag)


class StudioSwitch(QCheckBox):
    """Minimalist pure-PySide6 toggle switch compatible with checkedChanged signal."""

    checkedChanged = Signal(bool)

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.toggled.connect(self.checkedChanged.emit)


def make_card(
    title: str = "",
    subtitle: str = "",
    parent: QWidget | None = None,
) -> tuple[QFrame, QVBoxLayout, QHBoxLayout | None]:
    """Create a calm porcelain mat container card with generous breathing room."""
    card = QFrame(parent)
    card.setObjectName("StudioCard")
    card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    root_layout = QVBoxLayout(card)
    root_layout.setContentsMargins(22, 18, 22, 18)
    root_layout.setSpacing(12)

    hdr_row: QHBoxLayout | None = None
    if title:
        hdr_row = QHBoxLayout()
        hdr_row.setContentsMargins(0, 0, 0, 2)
        hdr_row.setSpacing(10)

        txt_col = QVBoxLayout()
        txt_col.setContentsMargins(0, 0, 0, 0)
        txt_col.setSpacing(2)
        lbl_t = QLabel(title, card)
        lbl_t.setObjectName("CardTitle")
        txt_col.addWidget(lbl_t)
        if subtitle:
            lbl_s = QLabel(subtitle, card)
            lbl_s.setObjectName("MutedLabel")
            lbl_s.setWordWrap(True)
            txt_col.addWidget(lbl_s)
        hdr_row.addLayout(txt_col, 1)
        root_layout.addLayout(hdr_row)

    return card, root_layout, hdr_row


def make_banner(
    title: str,
    body: str,
    action_text: str = "",
    on_action: Callable[[], None] | None = None,
    secondary_text: str = "",
    on_secondary: Callable[[], None] | None = None,
    parent: QWidget | None = None,
) -> QFrame:
    """Contextual empty, offline, or error banner with plain next-step actions."""
    banner = QFrame(parent)
    banner.setObjectName("NoticeBanner")
    lay = QHBoxLayout(banner)
    lay.setContentsMargins(18, 14, 18, 14)
    lay.setSpacing(14)

    txt_col = QVBoxLayout()
    txt_col.setContentsMargins(0, 0, 0, 0)
    txt_col.setSpacing(2)
    lbl_t = QLabel(title, banner)
    lbl_t.setObjectName("CardTitle")
    lbl_b = QLabel(body, banner)
    lbl_b.setObjectName("MutedLabel")
    lbl_b.setWordWrap(True)
    txt_col.addWidget(lbl_t)
    txt_col.addWidget(lbl_b)
    lay.addLayout(txt_col, 1)

    if secondary_text and on_secondary is not None:
        btn_sec = make_button(secondary_text, "ghost", banner)
        btn_sec.clicked.connect(on_secondary)
        lay.addWidget(btn_sec)

    if action_text and on_action is not None:
        btn_act = make_button(action_text, "primary", banner)
        btn_act.clicked.connect(on_action)
        lay.addWidget(btn_act)

    return banner


class StateDiff:
    """Tracks previously rendered values to avoid redundant Qt widget repaints."""

    def __init__(self) -> None:
        self._cache: dict[str, Any] = {}

    def changed(self, key: str, value: Any) -> bool:
        if key in self._cache and self._cache[key] == value:
            return False
        self._cache[key] = value
        return True

    def reset(self) -> None:
        self._cache.clear()
