"""High-FPS QPixmap-cached, anti-aliased QPainter telemetry and hardware widgets."""

from __future__ import annotations

import math
from typing import Any, Iterable

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from ui.theme import StatusPill, get_palette, isDarkTheme, mono_font, ui_font


def _scale_rect(w: float, h: float, vw: float, vh: float, pad: float = 10.0) -> tuple[float, float, float]:
    avail_w = max(10.0, w - pad * 2)
    avail_h = max(10.0, h - pad * 2)
    scale = min(avail_w / vw, avail_h / vh)
    ox = (w - vw * scale) * 0.5
    oy = (h - vh * scale) * 0.5
    return scale, ox, oy


class MetricTileWidget(QFrame):
    """Compact high-contrast numeric telemetry tile with built-in value diffing."""

    def __init__(self, label: str, initial: str = "-", accent_key: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SubCard")
        self._last_text = initial
        self._accent_key = accent_key
        self.setMinimumHeight(64)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(2)

        self.lbl_title = QLabel(label, self)
        self.lbl_title.setObjectName("MutedLabel")
        self.lbl_title.setFont(ui_font(9))
        self.lbl_val = QLabel(initial, self)
        self.lbl_val.setFont(mono_font(15, bold=True))
        self._apply_color()

        layout.addWidget(self.lbl_title)
        layout.addWidget(self.lbl_val)

    def _apply_color(self) -> None:
        pal = get_palette()
        col = pal.get(self._accent_key, pal["text"]) if self._accent_key else pal["text"]
        self.lbl_val.setStyleSheet(f"color: {col}; background: transparent;")

    def refresh_theme(self) -> None:
        self._apply_color()

    def set_value(self, text: str) -> None:
        if text != self._last_text:
            self._last_text = text
            self.lbl_val.setText(text)


class ControllerCanvasWidget(QWidget):
    """Sculpted bezier Fantech EOS PRO II S visualizer with 2x QPixmap static cache."""

    VIEW_W = 720.0
    VIEW_H = 440.0

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(460, 290)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._cache = QPixmap()
        self._cache_dark = isDarkTheme()
        self._pressed: frozenset[str] = frozenset()
        self._lx = 0.0
        self._ly = 0.0
        self._rx = 0.0
        self._ry = 0.0
        self._lt_pct = 0.0
        self._rt_pct = 0.0
        self._last_state_key: tuple | None = None

    def set_telemetry(
        self,
        pressed: Iterable[str],
        lx: float,
        ly: float,
        rx: float,
        ry: float,
        lt_pct: float,
        rt_pct: float,
    ) -> None:
        # Normalize both XInput LEFT_THUMB/RIGHT_THUMB and HID L3/R3 names
        norm = set(pressed)
        if "LEFT_THUMB" in norm:
            norm.add("L3")
        if "RIGHT_THUMB" in norm:
            norm.add("R3")
        fset = frozenset(norm)
        key = (
            fset,
            round(lx, 3),
            round(ly, 3),
            round(rx, 3),
            round(ry, 3),
            round(lt_pct, 1),
            round(rt_pct, 1),
        )
        if key == self._last_state_key:
            return
        self._last_state_key = key
        self._pressed = fset
        self._lx = lx
        self._ly = ly
        self._rx = rx
        self._ry = ry
        self._lt_pct = lt_pct
        self._rt_pct = rt_pct
        self.update()

    def invalidate_cache(self) -> None:
        self._cache = QPixmap()
        self.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._cache = QPixmap()

    @staticmethod
    def _chassis_path() -> QPainterPath:
        p = QPainterPath()
        p.moveTo(175, 104)
        p.cubicTo(130, 104, 95, 142, 74, 225)
        p.cubicTo(54, 304, 54, 388, 92, 414)
        p.cubicTo(126, 436, 164, 384, 198, 334)
        p.cubicTo(222, 300, 248, 296, 360, 296)
        p.cubicTo(472, 296, 498, 300, 522, 334)
        p.cubicTo(556, 384, 594, 436, 628, 414)
        p.cubicTo(666, 388, 666, 304, 646, 225)
        p.cubicTo(625, 142, 590, 104, 545, 104)
        p.cubicTo(488, 104, 454, 114, 360, 114)
        p.cubicTo(266, 114, 232, 104, 175, 104)
        p.closeSubpath()
        return p

    def _build_static_cache(self, width: int, height: int) -> QPixmap:
        dpr = max(1.0, float(self.devicePixelRatioF()))
        pix = QPixmap(int(width * dpr), int(height * dpr))
        pix.setDevicePixelRatio(dpr)
        pix.fill(Qt.GlobalColor.transparent)

        pal = get_palette()
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        scale, ox, oy = _scale_rect(width, height, self.VIEW_W, self.VIEW_H, pad=8.0)
        painter.translate(ox, oy)
        painter.scale(scale, scale)

        # Ambient under-chassis shadow
        chassis = self._chassis_path()
        painter.save()
        painter.translate(0, 8)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 75 if isDarkTheme() else 28))
        painter.drawPath(chassis)
        painter.restore()

        # Sculpted controller ceramic gradient
        grad = QLinearGradient(360, 96, 360, 420)
        if isDarkTheme():
            grad.setColorAt(0.0, QColor("#292E2B"))
            grad.setColorAt(0.55, QColor("#212523"))
            grad.setColorAt(1.0, QColor("#1A1D1B"))
        else:
            grad.setColorAt(0.0, QColor("#FDFCF9"))
            grad.setColorAt(1.0, QColor("#EBE5D9"))

        painter.setPen(QPen(QColor(pal["shell_stroke"]), 2.2))
        painter.setBrush(grad)
        painter.drawPath(chassis)

        # Recessed thumbstick wells
        well_fill = QColor("#141715" if isDarkTheme() else "#E1DBD0")
        well_pen = QPen(QColor(pal["border_strong"]), 1.5)
        painter.setPen(well_pen)
        painter.setBrush(well_fill)
        painter.drawEllipse(QPointF(204, 198), 46, 46)
        painter.drawEllipse(QPointF(442, 274), 46, 46)

        # D-Pad circular housing
        painter.setPen(QPen(QColor(pal["border"]), 1.4))
        painter.setBrush(QColor("#1A1E1C" if isDarkTheme() else "#E5DFD4"))
        painter.drawEllipse(QPointF(272, 274), 42, 42)

        # Trigger outlines
        painter.setPen(QPen(QColor(pal["border_strong"]), 1.5))
        painter.setBrush(QColor(pal["surface"]))
        painter.drawRoundedRect(QRectF(135, 20, 118, 30), 8, 8)
        painter.drawRoundedRect(QRectF(467, 20, 118, 30), 8, 8)

        painter.end()
        return pix

    def paintEvent(self, event) -> None:
        dark_now = isDarkTheme()
        if self._cache.isNull() or self._cache_dark != dark_now:
            self._cache_dark = dark_now
            self._cache = self._build_static_cache(self.width(), self.height())

        painter = QPainter(self)
        painter.drawPixmap(0, 0, self._cache)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        scale, ox, oy = _scale_rect(self.width(), self.height(), self.VIEW_W, self.VIEW_H, pad=8.0)
        painter.translate(ox, oy)
        painter.scale(scale, scale)

        pal = get_palette()
        accent = QColor(pal["accent"])
        cyan = QColor(pal["cyan"])
        purple = QColor(pal["purple"])
        surf = QColor(pal["surface"])
        surf_alt = QColor(pal["surface_alt"])
        border = QColor(pal["border_strong"])
        txt = QColor(pal["text"])
        muted = QColor(pal["muted"])

        def draw_pill_btn(x: float, y: float, w: float, h: float, label: str, key: str, r: float = 8.0) -> None:
            active = key in self._pressed
            rect = QRectF(x, y, w, h)
            if active:
                painter.setPen(QPen(QColor(pal["accent_glow"]), 2.0))
                painter.setBrush(accent)
            else:
                painter.setPen(QPen(border, 1.4))
                painter.setBrush(surf_alt)
            painter.drawRoundedRect(rect, r, r)
            painter.setFont(QFont("Consolas", 9, QFont.Weight.Bold))
            painter.setPen(QColor("#FFFFFF") if active else muted)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)

        # LT / RT Dynamic Progress Bars
        for x, pct, lbl, col in [
            (135.0, self._lt_pct, f"LT {pct_i(self._lt_pct)}%", accent),
            (467.0, self._rt_pct, f"RT {pct_i(self._rt_pct)}%", purple),
        ]:
            fill_w = max(0.0, min(1.0, pct / 100.0)) * 116.0
            if fill_w > 1.0:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(col)
                painter.drawRoundedRect(QRectF(x + 1, 21, fill_w, 28), 7, 7)
            painter.setFont(QFont("Consolas", 10, QFont.Weight.Bold))
            painter.setPen(QColor("#FFFFFF") if pct > 35 else txt)
            painter.drawText(QRectF(x, 20, 118, 30), Qt.AlignmentFlag.AlignCenter, lbl)

        # LB / RB Bumpers
        for key, lbl, cx in [("LB", "LB", 194.0), ("RB", "RB", 526.0)]:
            draw_pill_btn(cx - 56, 72, 112, 26, lbl, key, r=9.0)

        # Rear Paddles M1 / M2
        draw_pill_btn(150, 348, 76, 25, "M1", "M1", r=7.0)
        draw_pill_btn(494, 348, 76, 25, "M2", "M2", r=7.0)

        # Center Menu / Guide / Share / Turbo
        draw_pill_btn(288, 152, 38, 22, "SEL", "BACK", r=10.0)
        draw_pill_btn(394, 152, 38, 22, "STA", "START", r=10.0)
        draw_pill_btn(310, 214, 46, 21, "SHR", "SHARE", r=7.0)
        draw_pill_btn(364, 214, 46, 21, "TRB", "TURBO", r=7.0)

        # Guide / Home
        home_active = "GUIDE" in self._pressed
        painter.setPen(QPen(QColor(pal["accent_glow"]) if home_active else border, 2.0))
        painter.setBrush(accent if home_active else surf_alt)
        painter.drawEllipse(QPointF(360, 163), 21, 21)
        painter.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        painter.setPen(QColor("#FFFFFF") if home_active else txt)
        painter.drawText(QRectF(339, 142, 42, 42), Qt.AlignmentFlag.AlignCenter, "HOME")

        # D-Pad directions
        dpad_map = [
            ("DPAD_UP", 259, 236, 26, 28, "▲"),
            ("DPAD_DOWN", 259, 284, 26, 28, "▼"),
            ("DPAD_LEFT", 235, 260, 28, 26, "◀"),
            ("DPAD_RIGHT", 281, 260, 28, 26, "▶"),
        ]
        for key, dx, dy, dw, dh, sym in dpad_map:
            active = key in self._pressed
            painter.setPen(QPen(QColor(pal["accent_glow"]) if active else border, 1.3))
            painter.setBrush(accent if active else surf)
            painter.drawRoundedRect(QRectF(dx, dy, dw, dh), 5, 5)
            painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            painter.setPen(QColor("#FFFFFF") if active else muted)
            painter.drawText(QRectF(dx, dy, dw, dh), Qt.AlignmentFlag.AlignCenter, sym)

        # Face Buttons A / B / X / Y
        abxy = [
            ("Y", 516, 152, "#F59E0B"),
            ("X", 476, 192, "#3B82F6"),
            ("B", 556, 192, "#EF4444"),
            ("A", 516, 232, "#22C55E"),
        ]
        for name, cx, cy, col_hex in abxy:
            active = name in self._pressed
            col = QColor(col_hex)
            if active:
                aura = QRadialGradient(QPointF(cx, cy), 28)
                aura.setColorAt(0.0, QColor(col.red(), col.green(), col.blue(), 120))
                aura.setColorAt(1.0, QColor(col.red(), col.green(), col.blue(), 0))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(aura)
                painter.drawEllipse(QPointF(cx, cy), 28, 28)
                painter.setPen(QPen(QColor("#FFFFFF"), 2.0))
                painter.setBrush(col)
            else:
                painter.setPen(QPen(col, 2.0))
                painter.setBrush(surf_alt)
            painter.drawEllipse(QPointF(cx, cy), 17, 17)
            painter.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
            painter.setPen(QColor("#FFFFFF") if active else col)
            painter.drawText(QRectF(cx - 17, cy - 17, 34, 34), Qt.AlignmentFlag.AlignCenter, name)

        # Thumbsticks L3 / R3 with directional vector stems
        for cx, cy, nx, ny, key, lbl, stick_col in [
            (204.0, 198.0, self._lx, self._ly, "L3", "L3", QColor(pal["accent_text"])),
            (442.0, 274.0, self._rx, self._ry, "R3", "R3", cyan),
        ]:
            px = cx + nx * 24.0
            py = cy - ny * 24.0
            active = key in self._pressed
            # Vector line
            painter.setPen(QPen(QColor(stick_col.red(), stick_col.green(), stick_col.blue(), 165), 2.5))
            painter.drawLine(QPointF(cx, cy), QPointF(px, py))

            # Stick cap radial gradient
            cap_grad = QRadialGradient(QPointF(px - 4, py - 4), 26)
            if active:
                cap_grad.setColorAt(0.0, stick_col.lighter(125))
                cap_grad.setColorAt(1.0, accent)
            else:
                cap_grad.setColorAt(0.0, QColor("#353B38" if isDarkTheme() else "#FDFCF9"))
                cap_grad.setColorAt(1.0, QColor("#202422" if isDarkTheme() else "#DAD3C6"))

            painter.setPen(QPen(QColor("#FFFFFF") if active else stick_col, 2.2))
            painter.setBrush(cap_grad)
            painter.drawEllipse(QPointF(px, py), 24, 24)
            painter.setFont(QFont("Consolas", 9, QFont.Weight.Bold))
            painter.setPen(QColor("#FFFFFF") if (active or isDarkTheme()) else txt)
            painter.drawText(QRectF(px - 20, py - 12, 40, 24), Qt.AlignmentFlag.AlignCenter, lbl)


def pct_i(val: float) -> int:
    return int(round(max(0.0, min(100.0, val))))


class MouseCanvasWidget(QWidget):
    """Sculpted bezier Crypto Wireless WGC3 mouse visualizer with RGB stage glow."""

    VIEW_W = 420.0
    VIEW_H = 440.0

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(300, 320)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._cache = QPixmap()
        self._cache_dark = isDarkTheme()
        self._pressed: frozenset[str] = frozenset()
        self._wheel: str | None = None
        self._stage_hex = get_palette()["accent"]
        self._last_key: tuple | None = None

    def set_telemetry(self, pressed: Iterable[str], wheel: str | None, stage_hex: str) -> None:
        fset = frozenset(pressed)
        key = (fset, wheel, stage_hex)
        if key == self._last_key:
            return
        self._last_key = key
        self._pressed = fset
        self._wheel = wheel
        self._stage_hex = stage_hex or get_palette()["accent"]
        self.update()

    def invalidate_cache(self) -> None:
        self._cache = QPixmap()
        self.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._cache = QPixmap()

    @staticmethod
    def _mouse_shell_path() -> QPainterPath:
        p = QPainterPath()
        p.moveTo(135, 58)
        p.cubicTo(135, 28, 285, 28, 285, 58)
        p.lineTo(304, 195)
        p.cubicTo(314, 290, 292, 412, 210, 416)
        p.cubicTo(128, 412, 106, 290, 116, 195)
        p.closeSubpath()
        return p

    def _build_static_cache(self, width: int, height: int) -> QPixmap:
        dpr = max(1.0, float(self.devicePixelRatioF()))
        pix = QPixmap(int(width * dpr), int(height * dpr))
        pix.setDevicePixelRatio(dpr)
        pix.fill(Qt.GlobalColor.transparent)

        pal = get_palette()
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        scale, ox, oy = _scale_rect(width, height, self.VIEW_W, self.VIEW_H, pad=8.0)
        painter.translate(ox, oy)
        painter.scale(scale, scale)

        shell = self._mouse_shell_path()
        painter.save()
        painter.translate(0, 8)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 85 if isDarkTheme() else 30))
        painter.drawPath(shell)
        painter.restore()

        grad = QLinearGradient(210, 32, 210, 418)
        if isDarkTheme():
            grad.setColorAt(0.0, QColor("#2A2F2C"))
            grad.setColorAt(0.55, QColor("#212523"))
            grad.setColorAt(1.0, QColor("#191C1A"))
        else:
            grad.setColorAt(0.0, QColor("#FDFCF9"))
            grad.setColorAt(1.0, QColor("#EBE5D9"))

        painter.setPen(QPen(QColor(pal["shell_stroke"]), 2.5))
        painter.setBrush(grad)
        painter.drawPath(shell)

        painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        painter.setPen(QColor(pal["text"]))
        painter.drawText(QRectF(120, 305, 180, 24), Qt.AlignmentFlag.AlignCenter, "CRYPTO WGC3")
        painter.setFont(QFont("Segoe UI", 9))
        painter.setPen(QColor(pal["muted"]))
        painter.drawText(QRectF(120, 328, 180, 20), Qt.AlignmentFlag.AlignCenter, "Wireless Mouse")

        painter.end()
        return pix

    def paintEvent(self, event) -> None:
        dark_now = isDarkTheme()
        if self._cache.isNull() or self._cache_dark != dark_now:
            self._cache_dark = dark_now
            self._cache = self._build_static_cache(self.width(), self.height())

        painter = QPainter(self)
        painter.drawPixmap(0, 0, self._cache)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        scale, ox, oy = _scale_rect(self.width(), self.height(), self.VIEW_W, self.VIEW_H, pad=8.0)
        painter.translate(ox, oy)
        painter.scale(scale, scale)

        pal = get_palette()
        accent = QColor(pal["accent"])
        surf_alt = QColor(pal["surface_alt"])
        border = QColor(pal["border_strong"])
        muted = QColor(pal["muted"])

        # LMB sculpted plate
        lmb = QPainterPath()
        lmb.moveTo(136, 62)
        lmb.cubicTo(136, 38, 184, 34, 204, 36)
        lmb.lineTo(204, 162)
        lmb.lineTo(120, 162)
        lmb.closeSubpath()

        rmb = QPainterPath()
        rmb.moveTo(216, 36)
        rmb.cubicTo(236, 34, 284, 38, 284, 62)
        rmb.lineTo(300, 162)
        rmb.lineTo(216, 162)
        rmb.closeSubpath()

        for key, path, lbl, tx in [("LMB", lmb, "LMB", 162), ("RMB", rmb, "RMB", 258)]:
            active = key in self._pressed
            painter.setPen(QPen(QColor(pal["accent_glow"]) if active else border, 1.6))
            painter.setBrush(accent if active else surf_alt)
            painter.drawPath(path)
            painter.setFont(QFont("Consolas", 10, QFont.Weight.Bold))
            painter.setPen(QColor("#FFFFFF") if active else muted)
            painter.drawText(QRectF(tx - 30, 88, 60, 24), Qt.AlignmentFlag.AlignCenter, lbl)

        # Scroll Wheel / MMB + wheel chevron
        mmb_active = "MMB" in self._pressed
        painter.setPen(QPen(QColor(pal["accent_glow"]) if mmb_active else border, 1.8))
        painter.setBrush(accent if mmb_active else QColor(pal["surface"]))
        painter.drawRoundedRect(QRectF(197, 62, 26, 60), 9, 9)
        sym = "▲" if self._wheel == "UP" else ("▼" if self._wheel == "DOWN" else "•")
        painter.setFont(QFont("Consolas", 11, QFont.Weight.Bold))
        painter.setPen(QColor("#FFFFFF") if (mmb_active or self._wheel) else accent)
        painter.drawText(QRectF(197, 62, 26, 60), Qt.AlignmentFlag.AlignCenter, sym)

        # DPI Cycle button
        dpi_active = "DPI" in self._pressed
        painter.setPen(QPen(QColor(pal["accent_glow"]) if dpi_active else border, 1.5))
        painter.setBrush(accent if dpi_active else surf_alt)
        painter.drawRoundedRect(QRectF(199, 132, 22, 25), 6, 6)
        painter.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        painter.setPen(QColor("#FFFFFF") if dpi_active else muted)
        painter.drawText(QRectF(199, 132, 22, 25), Qt.AlignmentFlag.AlignCenter, "DPI")

        # Side X2 (Forward) / X1 (Back)
        for key, y, lbl in [("FWD_X2", 168.0, "FWD"), ("BACK_X1", 226.0, "BACK")]:
            active = key in self._pressed
            painter.setPen(QPen(QColor(pal["accent_glow"]) if active else border, 1.5))
            painter.setBrush(accent if active else surf_alt)
            painter.drawRoundedRect(QRectF(95, y, 20, 48), 6, 6)
            painter.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
            painter.setPen(muted)
            painter.drawText(QRectF(42, y, 48, 48), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, lbl)

        # Rear Stage RGB Underglow Arc + soft radial halo
        rgb_col = QColor(self._stage_hex)
        if not rgb_col.isValid():
            rgb_col = accent
        halo = QRadialGradient(QPointF(210, 384), 66)
        halo.setColorAt(0.0, QColor(rgb_col.red(), rgb_col.green(), rgb_col.blue(), 85))
        halo.setColorAt(1.0, QColor(rgb_col.red(), rgb_col.green(), rgb_col.blue(), 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(QPointF(210, 384), 66, 30)

        arc_path = QPainterPath()
        arc_path.moveTo(150, 372)
        arc_path.quadTo(210, 404, 270, 372)
        rgb_pen = QPen(rgb_col, 4.5)
        rgb_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(rgb_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(arc_path)


class PollingSparklineWidget(QWidget):
    """Anti-aliased telemetry sparkline chart that adapts to the active theme."""

    def __init__(self, accent_hex: str = "accent_text", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(82)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._accent_spec = accent_hex
        self._history: list[float] = []

    def _resolve_accent(self) -> QColor:
        pal = get_palette()
        if self._accent_spec in pal:
            return QColor(pal[self._accent_spec])
        c = QColor(self._accent_spec)
        return c if c.isValid() else QColor(pal["accent_text"])

    def set_history(self, history: list[float]) -> None:
        trimmed = [float(x) for x in history[-90:]]
        if trimmed == self._history:
            return
        self._history = trimmed
        self.update()

    def paintEvent(self, event) -> None:
        pal = get_palette()
        accent = self._resolve_accent()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, max(1.0, self.width() - 1.0), max(1.0, self.height() - 1.0))
        painter.setPen(QPen(QColor(pal["border"]), 1.0))
        painter.setBrush(QColor(pal["canvas_bg"]))
        painter.drawRoundedRect(rect, 8, 8)

        painter.setPen(QPen(QColor(pal["border"]), 1.0, Qt.PenStyle.DotLine))
        for frac in (0.25, 0.5, 0.75):
            y = rect.height() * frac
            painter.drawLine(QPointF(8, y), QPointF(rect.width() - 8, y))

        if len(self._history) < 2:
            painter.setFont(QFont("Consolas", 9))
            painter.setPen(QColor(pal["muted"]))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "Waiting for report stream...")
            return

        peak = max(125.0, max(self._history) * 1.1)
        pad_x = 8.0
        pad_y = 8.0
        w = max(1.0, rect.width() - pad_x * 2)
        h = max(1.0, rect.height() - pad_y * 2)
        step = w / max(1, len(self._history) - 1)

        line_path = QPainterPath()
        fill_path = QPainterPath()
        for i, val in enumerate(self._history):
            x = pad_x + i * step
            y = rect.height() - pad_y - min(1.0, max(0.0, val / peak)) * h
            if i == 0:
                line_path.moveTo(x, y)
                fill_path.moveTo(x, rect.height() - pad_y)
                fill_path.lineTo(x, y)
            else:
                line_path.lineTo(x, y)
                fill_path.lineTo(x, y)

        fill_path.lineTo(pad_x + (len(self._history) - 1) * step, rect.height() - pad_y)
        fill_path.closeSubpath()

        fill_grad = QLinearGradient(0, pad_y, 0, rect.height())
        fill_grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 75))
        fill_grad.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill_grad)
        painter.drawPath(fill_path)

        stroke_pen = QPen(accent, 2.0)
        stroke_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        stroke_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(stroke_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(line_path)


class GyroAttitudeWidget(QWidget):
    """Circular anti-aliased artificial horizon for 6-Axis IMU telemetry."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(190, 150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._pitch = 0.0
        self._roll = 0.0
        self._active = False
        self._last_key: tuple | None = None

    def set_attitude(self, pitch: float, roll: float, active: bool) -> None:
        key = (round(pitch, 1), round(roll, 1), active)
        if key == self._last_key:
            return
        self._last_key = key
        self._pitch = pitch
        self._roll = roll
        self._active = active
        self.update()

    def paintEvent(self, event) -> None:
        pal = get_palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w, h = float(self.width()), float(self.height())
        cx, cy = w * 0.5, h * 0.5
        rad = min(w, h) * 0.42

        painter.setPen(QPen(QColor(pal["border_strong"]), 2.0))
        painter.setBrush(QColor(pal["canvas_bg"]))
        painter.drawEllipse(QPointF(cx, cy), rad, rad)

        if not self._active:
            painter.setPen(QPen(QColor(pal["border"]), 1.2, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(cx - rad * 0.75, cy), QPointF(cx + rad * 0.75, cy))
            painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
            painter.setPen(QColor(pal["muted"]))
            painter.drawText(QRectF(cx - rad, cy - 22, rad * 2, 20), Qt.AlignmentFlag.AlignCenter, "IMU Standby")
            painter.setFont(QFont("Segoe UI", 8))
            painter.drawText(QRectF(cx - rad, cy + 4, rad * 2, 20), Qt.AlignmentFlag.AlignCenter, "NS Mode Required")
            return

        clip = QPainterPath()
        clip.addEllipse(QPointF(cx, cy), rad - 2, rad - 2)
        painter.save()
        painter.setClipPath(clip)

        painter.translate(cx, cy)
        painter.rotate(-max(-60.0, min(60.0, self._roll)))
        pitch_y = max(-45.0, min(45.0, self._pitch)) * (rad / 50.0)

        painter.setPen(Qt.PenStyle.NoPen)
        sky = QColor(pal["cyan"])
        gnd = QColor(pal["accent"])
        painter.setBrush(QColor(sky.red(), sky.green(), sky.blue(), 42))
        painter.drawRect(QRectF(-rad * 1.4, -rad * 1.5, rad * 2.8, rad * 1.5 + pitch_y))
        painter.setBrush(QColor(gnd.red(), gnd.green(), gnd.blue(), 38))
        painter.drawRect(QRectF(-rad * 1.4, pitch_y, rad * 2.8, rad * 1.5))

        painter.setPen(QPen(QColor(pal["cyan"]), 2.5))
        painter.drawLine(QPointF(-rad * 1.2, pitch_y), QPointF(rad * 1.2, pitch_y))
        painter.restore()

        # Fixed aircraft crosshair reticle
        painter.setPen(QPen(QColor(pal["text"]), 2.0))
        painter.drawLine(QPointF(cx - 20, cy), QPointF(cx - 7, cy))
        painter.drawLine(QPointF(cx + 7, cy), QPointF(cx + 20, cy))
        painter.drawEllipse(QPointF(cx, cy), 4, 4)


class CircularityPlotWidget(QWidget):
    """QPixmap-cached 72-sector radial circularity analyzer for thumbsticks."""

    def __init__(self, accent_hex: str = "accent_text", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(270, 270)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._accent_spec = accent_hex
        self._cache = QPixmap()
        self._cache_dark = isDarkTheme()
        self._sectors: list[float] = [0.0] * 72
        self._nx = 0.0
        self._ny = 0.0
        self._last_key: tuple | None = None

    def _resolve_accent(self) -> QColor:
        pal = get_palette()
        if self._accent_spec in pal:
            return QColor(pal[self._accent_spec])
        c = QColor(self._accent_spec)
        return c if c.isValid() else QColor(pal["accent_text"])

    def invalidate_cache(self) -> None:
        self._cache = QPixmap()
        self.update()

    def set_data(self, sectors: list[float], nx: float, ny: float) -> None:
        rounded = tuple(round(v, 3) for v in sectors)
        key = (rounded, round(nx, 3), round(ny, 3))
        if key == self._last_key:
            return
        self._last_key = key
        self._sectors = list(sectors)
        self._nx = nx
        self._ny = ny
        self.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._cache = QPixmap()

    def _build_cache(self, width: int, height: int) -> QPixmap:
        dpr = max(1.0, float(self.devicePixelRatioF()))
        pix = QPixmap(int(width * dpr), int(height * dpr))
        pix.setDevicePixelRatio(dpr)
        pix.fill(Qt.GlobalColor.transparent)

        pal = get_palette()
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = width * 0.5, height * 0.5
        rad = min(width, height) * 0.39

        painter.setPen(QPen(QColor(pal["border_strong"]), 1.8, Qt.PenStyle.DashLine))
        painter.setBrush(QColor(pal["canvas_bg"]))
        painter.drawEllipse(QPointF(cx, cy), rad, rad)

        painter.setPen(QPen(QColor(pal["border"]), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), rad * 0.5, rad * 0.5)
        painter.drawLine(QPointF(cx - rad - 12, cy), QPointF(cx + rad + 12, cy))
        painter.drawLine(QPointF(cx, cy - rad - 12), QPointF(cx, cy + rad + 12))

        painter.end()
        return pix

    def paintEvent(self, event) -> None:
        dark_now = isDarkTheme()
        if self._cache.isNull() or self._cache_dark != dark_now:
            self._cache_dark = dark_now
            self._cache = self._build_cache(self.width(), self.height())

        painter = QPainter(self)
        painter.drawPixmap(0, 0, self._cache)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        cx, cy = self.width() * 0.5, self.height() * 0.5
        rad = min(self.width(), self.height()) * 0.39
        n = max(1, len(self._sectors))

        accent = self._resolve_accent()
        if any(v > 0.05 for v in self._sectors):
            poly = QPolygonF()
            for idx, mag in enumerate(self._sectors):
                ang = (idx / n) * math.tau
                r = min(1.22, mag) * rad
                poly.append(QPointF(cx + math.cos(ang) * r, cy - math.sin(ang) * r))
            painter.setPen(QPen(accent, 2.0))
            painter.setBrush(QBrush(QColor(accent.red(), accent.green(), accent.blue(), 46)))
            painter.drawPolygon(poly)

        px = cx + max(-1.15, min(1.15, self._nx)) * rad
        py = cy - max(-1.15, min(1.15, self._ny)) * rad
        painter.setPen(QPen(QColor("#FFFFFF"), 2.0))
        painter.setBrush(accent)
        painter.drawEllipse(QPointF(px, py), 6.5, 6.5)


class DeviceArtworkWidget(QWidget):
    """Editorial gallery mat illustration for each peripheral tile."""

    def __init__(self, category: str, accent_hex: str = "#2B594B", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._category = category
        self._accent = QColor(accent_hex)
        self._connected = False
        self.setFixedHeight(112)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_state(self, connected: bool, accent_hex: str | None = None) -> None:
        changed = (connected != self._connected) or (accent_hex is not None and QColor(accent_hex) != self._accent)
        if not changed:
            return
        self._connected = connected
        if accent_hex:
            self._accent = QColor(accent_hex)
        self.update()

    def paintEvent(self, event) -> None:
        pal = get_palette()
        accent = QColor(pal["accent_text"]) if isDarkTheme() else QColor(pal["accent"])
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        bg_rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        painter.setPen(QPen(QColor(pal["border"]), 1.0))
        painter.setBrush(QColor(pal["surface"]))
        painter.drawRoundedRect(bg_rect, 11, 11)

        cx = self.width() * 0.5
        cy = self.height() * 0.5
        painter.translate(cx, cy)

        stroke = accent if self._connected else QColor(pal["border_strong"])
        body_fill = QColor(pal["card"])

        if self._category == "gamepad":
            detail = accent if self._connected else QColor(pal["muted"])
            # Subtle shoulder bumper arcs
            painter.setPen(QPen(stroke, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for sx in (-1.0, 1.0):
                b = QPainterPath()
                b.moveTo(sx * 36, -28)
                b.quadTo(sx * 26, -33, sx * 16, -29)
                painter.drawPath(b)

            # Balanced ergonomic controller silhouette
            p = QPainterPath()
            p.moveTo(-28, -26)
            p.cubicTo(-43, -26, -53, -12, -57, 13)
            p.cubicTo(-60, 31, -48, 37, -36, 25)
            p.cubicTo(-28, 17, -23, 12, -16, 12)
            p.lineTo(16, 12)
            p.cubicTo(23, 12, 28, 17, 36, 25)
            p.cubicTo(48, 37, 60, 31, 57, 13)
            p.cubicTo(53, -12, 43, -26, 28, -26)
            p.quadTo(0, -21, -28, -26)
            p.closeSubpath()
            painter.setPen(QPen(stroke, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(body_fill)
            painter.drawPath(p)

            # Concentric thumbstick rings (offset pro layout)
            for tx, ty in ((-27, -9), (13, 4)):
                painter.setPen(QPen(detail, 1.5))
                painter.setBrush(QColor(pal["surface"]))
                painter.drawEllipse(QPointF(tx, ty), 8.2, 8.2)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(detail)
                painter.drawEllipse(QPointF(tx, ty), 3.6, 3.6)

            # Crisp D-pad cross on lower left
            painter.setPen(QPen(detail, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(-18.5, 4), QPointF(-7.5, 4))
            painter.drawLine(QPointF(-13, -1.5), QPointF(-13, 9.5))

            # Symmetrical ABXY diamond on upper right
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(detail)
            for bx, by in ((27, -15.5), (33.5, -9), (27, -2.5), (20.5, -9)):
                painter.drawEllipse(QPointF(bx, by), 2.35, 2.35)

            # Quiet center Home dot
            painter.setBrush(QColor(pal["border_strong"]))
            painter.drawEllipse(QPointF(0, -11), 2.4, 2.4)

        elif self._category == "mouse":
            p = QPainterPath()
            p.moveTo(-21, -30)
            p.cubicTo(-21, -40, 21, -40, 21, -30)
            p.lineTo(26, -2)
            p.cubicTo(28, 22, 19, 38, 0, 38)
            p.cubicTo(-19, 38, -28, 22, -26, -2)
            p.closeSubpath()
            painter.setPen(QPen(stroke, 2.0))
            painter.setBrush(body_fill)
            painter.drawPath(p)
            painter.setPen(QPen(stroke, 1.5))
            painter.drawLine(QPointF(0, -35), QPointF(0, -8))
            painter.setBrush(accent if self._connected else QColor(pal["muted"]))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(QRectF(-3.8, -27, 7.6, 15), 3.8, 3.8)

        elif self._category == "camera":
            painter.setPen(QPen(QColor(pal["border_strong"]), 1.8))
            painter.setBrush(body_fill)
            painter.drawRoundedRect(QRectF(-24, 18, 48, 12), 4, 4)
            painter.drawLine(QPointF(0, 12), QPointF(0, 18))
            painter.setPen(QPen(stroke, 2.0))
            painter.setBrush(body_fill)
            painter.drawRoundedRect(QRectF(-56, -24, 112, 36), 11, 11)
            painter.setPen(QPen(accent if self._connected else QColor(pal["muted"]), 2.0))
            painter.setBrush(QColor(pal["canvas_bg"]))
            painter.drawEllipse(QPointF(0, -6), 13.5, 13.5)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(accent if self._connected else QColor(pal["muted"]))
            painter.drawEllipse(QPointF(0, -6), 5.8, 5.8)
            painter.setBrush(QColor(pal["muted"]))
            painter.drawEllipse(QPointF(-38, -6), 2.2, 2.2)
            painter.drawEllipse(QPointF(38, -6), 2.2, 2.2)
            if self._connected:
                painter.setBrush(QColor(pal["green"]))
                painter.drawEllipse(QPointF(22, -15), 3.0, 3.0)

        else:
            painter.setPen(QPen(stroke, 2.0))
            painter.setBrush(body_fill)
            painter.drawRoundedRect(QRectF(-44, -22, 88, 44), 10, 10)


class DeviceHubCardWidget(QFrame):
    """Calm editorial gallery tile for the Devices view."""

    openRequested = Signal(str)

    def __init__(self, descriptor_dict: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("HubCard")
        self.device_id = str(descriptor_dict.get("id", ""))
        self._connect_hint = str(descriptor_dict.get("connectHint", ""))
        self._last_key: tuple | None = None
        is_conn = bool(descriptor_dict.get("connected"))
        self.setProperty("connected", is_conn)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(str(descriptor_dict.get("name", "Device")))
        self.setMinimumHeight(236)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 18)
        root.setSpacing(12)

        self.artwork = DeviceArtworkWidget(
            str(descriptor_dict.get("category", "gamepad")),
            str(descriptor_dict.get("accentHex", "#2B594B")),
            self,
        )
        root.addWidget(self.artwork)

        info_row = QHBoxLayout()
        info_row.setSpacing(8)
        name_col = QVBoxLayout()
        name_col.setSpacing(2)
        self.lbl_name = QLabel(str(descriptor_dict.get("name", "")), self)
        self.lbl_name.setFont(ui_font(12, bold=True))
        self.lbl_summary = QLabel(str(descriptor_dict.get("summary", "")), self)
        self.lbl_summary.setObjectName("MutedLabel")
        name_col.addWidget(self.lbl_name)
        name_col.addWidget(self.lbl_summary)
        info_row.addLayout(name_col, 1)

        self.pill_status = StatusPill(
            str(descriptor_dict.get("statusLabel", "Standby")),
            str(descriptor_dict.get("statusTone", "idle")),
            self,
        )
        info_row.addWidget(self.pill_status, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(info_row)

        root.addStretch(1)

        foot = QHBoxLayout()
        foot.setContentsMargins(0, 2, 0, 0)
        foot.setSpacing(8)
        self.lbl_meta = QLabel(self._connect_hint, self)
        self.lbl_meta.setObjectName("MutedLabel")
        self.lbl_meta.setWordWrap(True)
        foot.addWidget(self.lbl_meta, 1)

        self.lbl_action = QLabel("Open" if is_conn else "Setup", self)
        self.lbl_action.setObjectName("CardAction")
        foot.addWidget(self.lbl_action, 0, Qt.AlignmentFlag.AlignBottom)
        root.addLayout(foot)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.openRequested.emit(self.device_id)
            return
        super().keyPressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self.openRequested.emit(self.device_id)

    def update_data(self, data: dict[str, Any]) -> None:
        metrics = data.get("metrics") or []
        parts = [f"{m['value']}" for m in metrics if m.get("value") and m.get("value") != "-"]
        is_conn = bool(data.get("connected"))
        hint = str(data.get("connectHint", self._connect_hint))
        transport = str(data.get("transport", ""))
        status_label = str(data.get("statusLabel", "Standby"))
        status_tone = str(data.get("statusTone", "idle"))

        if is_conn:
            meta_txt = " · ".join([transport, *parts]) if parts else transport
        else:
            meta_txt = hint

        key = (is_conn, status_label, status_tone, meta_txt)
        if key == self._last_key:
            return
        self._last_key = key

        if bool(self.property("connected")) != is_conn:
            self.setProperty("connected", is_conn)
            self.style().unpolish(self)
            self.style().polish(self)

        self.artwork.set_state(is_conn, str(data.get("accentHex", "#2B594B")))
        self.pill_status.set_status(status_label, status_tone)
        self.lbl_meta.setText(meta_txt)
        self.lbl_action.setText("Open" if is_conn else "Setup")


class CameraPreviewWidget(QWidget):
    """High-FPS QVideoSink preview canvas with mirror, flip, digital zoom, 3x3 grid & privacy veil."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(480, 310)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._frame_img: QImage | None = None
        self._mirror: bool = False
        self._flip: bool = False
        self._grid: bool = False
        self._zoom: float = 1.0
        self._privacy: bool = False
        self._active: bool = False
        self._recording: bool = False
        self._res_text: str = "Standby"
        self._fps: float = 0.0

    def set_frame(self, img: QImage | None) -> None:
        self._frame_img = img
        self.update()

    def set_view_options(
        self,
        *,
        mirror: bool | None = None,
        flip: bool | None = None,
        grid: bool | None = None,
        zoom: float | None = None,
        privacy: bool | None = None,
    ) -> None:
        if mirror is not None:
            self._mirror = mirror
        if flip is not None:
            self._flip = flip
        if grid is not None:
            self._grid = grid
        if zoom is not None:
            self._zoom = max(1.0, min(2.5, float(zoom)))
        if privacy is not None:
            self._privacy = privacy
        self.update()

    def set_hud(self, *, active: bool, recording: bool, res_text: str, fps: float) -> None:
        self._active = active
        self._recording = recording
        self._res_text = res_text
        self._fps = fps
        self.update()

    def render_processed_image(self) -> QImage | None:
        """Return the currently displayed frame with mirror/flip/zoom applied for WYSIWYG snapshot."""
        if self._frame_img is None or self._frame_img.isNull() or self._privacy:
            return None
        img = self._frame_img
        if self._mirror or self._flip:
            if hasattr(img, "flipped"):
                orient = Qt.Orientation(0)
                if self._mirror:
                    orient |= Qt.Orientation.Horizontal
                if self._flip:
                    orient |= Qt.Orientation.Vertical
                img = img.flipped(orient)
            else:
                img = img.mirrored(self._mirror, self._flip)
        if self._zoom > 1.01:
            w, h = img.width(), img.height()
            cw = max(1, int(round(w / self._zoom)))
            ch = max(1, int(round(h / self._zoom)))
            cx = (w - cw) // 2
            cy = (h - ch) // 2
            img = img.copy(cx, cy, cw, ch)
        return img

    def paintEvent(self, event) -> None:
        pal = get_palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        rect = QRectF(0.5, 0.5, max(1.0, self.width() - 1.0), max(1.0, self.height() - 1.0))
        clip = QPainterPath()
        clip.addRoundedRect(rect, 12, 12)
        painter.save()
        painter.setClipPath(clip)

        painter.fillRect(rect, QColor("#0E0E11" if isDarkTheme() else "#17171A"))

        img = self.render_processed_image() if self._active else None
        if img is not None and not img.isNull():
            iw, ih = float(img.width()), float(img.height())
            scale = min(rect.width() / max(1.0, iw), rect.height() / max(1.0, ih))
            dw, dh = iw * scale, ih * scale
            dx = (rect.width() - dw) * 0.5
            dy = (rect.height() - dh) * 0.5
            target = QRectF(dx, dy, dw, dh)
            painter.drawImage(target, img)

            if self._grid:
                painter.setPen(QPen(QColor(255, 255, 255, 95), 1.0, Qt.PenStyle.DashLine))
                for frac in (1.0 / 3.0, 2.0 / 3.0):
                    gx = dx + dw * frac
                    gy = dy + dh * frac
                    painter.drawLine(QPointF(gx, dy), QPointF(gx, dy + dh))
                    painter.drawLine(QPointF(dx, gy), QPointF(dx + dw, gy))
                # Center reticle
                cx, cy = dx + dw * 0.5, dy + dh * 0.5
                ret_col = QColor(pal["accent_text"])
                ret_col.setAlpha(190)
                painter.setPen(QPen(ret_col, 1.4))
                painter.drawLine(QPointF(cx - 10, cy), QPointF(cx + 10, cy))
                painter.drawLine(QPointF(cx, cy - 10), QPointF(cx, cy + 10))
        else:
            title = "Privacy active" if self._privacy else "Camera off"
            sub = "Video and mic are paused" if self._privacy else "Click Start to preview"
            painter.setPen(QColor("#EFECE4"))
            painter.setFont(QFont("Segoe UI", 13, QFont.Weight.DemiBold))
            painter.drawText(QRectF(0, rect.height() * 0.42, rect.width(), 28), Qt.AlignmentFlag.AlignCenter, title)
            painter.setPen(QColor("#A6A298"))
            painter.setFont(QFont("Segoe UI", 10))
            painter.drawText(QRectF(0, rect.height() * 0.42 + 30, rect.width(), 24), Qt.AlignmentFlag.AlignCenter, sub)

        # Top-left HUD badge (only shown during active stream)
        if self._active and not self._privacy:
            hud_txt = f"{self._res_text} · {self._fps:.1f} fps"
            hud_rect = QRectF(14, 14, min(220.0, rect.width() - 28), 26)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(15, 23, 42, 185))
            painter.drawRoundedRect(hud_rect, 6, 6)
            painter.setPen(QColor("#F8FAFC"))
            painter.setFont(mono_font(9, bold=True))
            painter.drawText(hud_rect.adjusted(10, 0, -10, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, hud_txt)

        if self._recording:
            rec_rect = QRectF(rect.width() - 96, 14, 82, 26)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(220, 38, 38, 220))
            painter.drawRoundedRect(rec_rect, 8, 8)
            painter.setPen(QColor("#FFFFFF"))
            painter.setFont(mono_font(9, bold=True))
            painter.drawText(rec_rect, Qt.AlignmentFlag.AlignCenter, "● REC")

        painter.restore()
        painter.setPen(QPen(QColor(pal["border_strong"]), 1.4))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, 12, 12)


class MicLevelMeterWidget(QWidget):
    """Smooth audio RMS + peak-hold bar meter for the C30 Dual Omni Microphone."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(28)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._level: float = 0.0
        self._peak: float = 0.0

    def set_level(self, level: float) -> None:
        clamped = max(0.0, min(1.0, float(level)))
        self._peak = max(clamped, self._peak * 0.94)
        if abs(clamped - self._level) < 0.008 and abs(self._peak - clamped) < 0.01:
            return
        self._level = clamped
        self.update()

    def paintEvent(self, event) -> None:
        pal = get_palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, max(1.0, self.width() - 1.0), max(1.0, self.height() - 1.0))
        painter.setPen(QPen(QColor(pal["border"]), 1.0))
        painter.setBrush(QColor(pal["canvas_bg"]))
        painter.drawRoundedRect(rect, 7, 7)

        inner = rect.adjusted(4, 4, -4, -4)
        if self._level > 0.005:
            grad = QLinearGradient(inner.left(), 0, inner.right(), 0)
            grad.setColorAt(0.0, QColor(pal["green"]))
            grad.setColorAt(0.72, QColor(pal["amber"]))
            grad.setColorAt(1.0, QColor(pal["red"]))
            fill_w = inner.width() * self._level
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(grad)
            painter.drawRoundedRect(QRectF(inner.left(), inner.top(), fill_w, inner.height()), 4, 4)

        if self._peak > 0.02:
            px = inner.left() + inner.width() * min(1.0, self._peak)
            painter.setPen(QPen(QColor(pal["text"]), 2.0))
            painter.drawLine(QPointF(px, inner.top()), QPointF(px, inner.bottom()))

