# -*- coding: utf-8 -*-
"""
Zero-dependency monochrome Lucide-style vector icon loader for PyQt5.
Uses PyQt5.QtSvg when available and falls back to a pure QPainter vector
renderer (using only QtCore/QtGui) so Linux/Ubuntu systems without
python3-pyqt5.qtsvg never fail to start.
"""

from functools import lru_cache
from PyQt5.QtCore import QByteArray, QPointF, QRectF, QSize, Qt
from PyQt5.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

try:
    from PyQt5.QtSvg import QSvgRenderer as _QSvgRenderer
except ImportError:
    _QSvgRenderer = None

# 24x24 Lucide-style stroke SVG inner elements (stroke="{color}")
_SVG_PATHS = {
    "video": (
        '<path d="m16 13 5.223 3.482a.5.5 0 0 0 .777-.416V7.87a.5.5 0 0 0-.752-.432L16 10.5"/>'
        '<rect x="2" y="6" width="14" height="12" rx="2"/>'
    ),
    "history": (
        '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/>'
        '<path d="M3 3v5h5"/>'
        '<path d="M12 7v5l4 2"/>'
    ),
    "activity": (
        '<path d="M22 12h-2.48a2 2 0 0 0-1.93 1.46l-2.35 8.36a.25.25 0 0 1-.48 0L9.24 2.18a.25.25 0 0 0-.48 0l-2.35 8.36A2 2 0 0 1 4.49 12H2"/>'
    ),
    "shield-check": (
        '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>'
        '<path d="m9 12 2 2 4-4"/>'
    ),
    "lock": (
        '<rect width="18" height="11" x="3" y="11" rx="2" ry="2"/>'
        '<path d="M7 11V7a5 5 0 0 1 10 0v4"/>'
    ),
    "key": (
        '<path d="m15.5 7.5 2.3 2.3a1 1 0 0 0 1.4 0l2.1-2.1a1 1 0 0 0 0-1.4L19 4"/>'
        '<path d="m21 2-9.6 9.6"/>'
        '<circle cx="7.5" cy="15.5" r="5.5"/>'
    ),
    "camera": (
        '<path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z"/>'
        '<circle cx="12" cy="13" r="3"/>'
    ),
    "disc": (
        '<circle cx="12" cy="12" r="9"/>'
        '<circle cx="12" cy="12" r="3" fill="{color}"/>'
    ),
    "square": (
        '<rect width="14" height="14" x="5" y="5" rx="2"/>'
    ),
    "play": (
        '<polygon points="6 4 20 12 6 20 6 4"/>'
    ),
    "pause": (
        '<rect x="6" y="4" width="4" height="16" rx="1"/>'
        '<rect x="14" y="4" width="4" height="16" rx="1"/>'
    ),
    "skip-forward": (
        '<polygon points="5 4 15 12 5 20 5 4"/>'
        '<line x1="19" x2="19" y1="5" y2="19"/>'
    ),
    "maximize": (
        '<path d="M8 3H5a2 2 0 0 0-2 2v3"/>'
        '<path d="M21 8V5a2 2 0 0 0-2-2h-3"/>'
        '<path d="M3 16v3a2 2 0 0 0 2 2h3"/>'
        '<path d="M16 21h3a2 2 0 0 0 2-2v-3"/>'
    ),
    "minimize": (
        '<path d="M8 3v3a2 2 0 0 1-2 2H3"/>'
        '<path d="M21 8h-3a2 2 0 0 1-2-2V3"/>'
        '<path d="M3 16h3a2 2 0 0 1 2 2v3"/>'
        '<path d="M16 21v-3a2 2 0 0 1 2-2h3"/>'
    ),
    "crosshair": (
        '<circle cx="12" cy="12" r="9"/>'
        '<line x1="22" x2="18" y1="12" y2="12"/>'
        '<line x1="6" x2="2" y1="12" y2="12"/>'
        '<line x1="12" x2="12" y1="6" y2="2"/>'
        '<line x1="12" x2="12" y1="22" y2="18"/>'
    ),
    "search": (
        '<circle cx="11" cy="11" r="8"/>'
        '<path d="m21 21-4.3-4.3"/>'
    ),
    "refresh": (
        '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/>'
        '<path d="M21 3v5h-5"/>'
        '<path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/>'
        '<path d="M8 16H3v5"/>'
    ),
    "plus": (
        '<path d="M5 12h14"/>'
        '<path d="M12 5v14"/>'
    ),
    "upload": (
        '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
        '<polyline points="17 8 12 3 7 8"/>'
        '<line x1="12" x2="12" y1="3" y2="15"/>'
    ),
    "download": (
        '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
        '<polyline points="7 10 12 15 17 10"/>'
        '<line x1="12" x2="12" y1="15" y2="3"/>'
    ),
    "save": (
        '<path d="M15.2 3a2 2 0 0 1 1.4.6l3.8 3.8a2 2 0 0 1 .6 1.4V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/>'
        '<path d="M17 21v-7a1 1 0 0 0-1-1H8a1 1 0 0 0-1 1v7"/>'
        '<path d="M7 3v4a1 1 0 0 0 1 1h7"/>'
    ),
    "clock": (
        '<circle cx="12" cy="12" r="10"/>'
        '<polyline points="12 6 12 12 16 14"/>'
    ),
    "check": (
        '<path d="M20 6 9 17l-5-5"/>'
    ),
    "check-circle": (
        '<circle cx="12" cy="12" r="10"/>'
        '<path d="m9 12 2 2 4-4"/>'
    ),
    "x": (
        '<path d="M18 6 6 18"/>'
        '<path d="m6 6 12 12"/>'
    ),
    "tag": (
        '<path d="M12.586 2.586A2 2 0 0 0 11.172 2H4a2 2 0 0 0-2 2v7.172a2 2 0 0 0 .586 1.414l8.704 8.704a2.426 2.426 0 0 0 3.42 0l6.58-6.58a2.426 2.426 0 0 0 0-3.42z"/>'
        '<circle cx="7.5" cy="7.5" r=".5" fill="{color}"/>'
    ),
    "edit": (
        '<path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/>'
    ),
    "trash": (
        '<path d="M3 6h18"/>'
        '<path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/>'
        '<path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>'
    ),
    "zap": (
        '<path d="M4 14a1 1 0 0 1-.78-1.63l9.9-10.2a.5.5 0 0 1 .86.46l-1.92 6.02A1 1 0 0 0 13 10h7a1 1 0 0 1 .78 1.63l-9.9 10.2a.5.5 0 0 1-.86-.46l1.92-6.02A1 1 0 0 0 11 14z"/>'
    ),
    "globe": (
        '<circle cx="12" cy="12" r="10"/>'
        '<path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/>'
        '<path d="M2 12h20"/>'
    ),
    "monitor": (
        '<rect width="20" height="14" x="2" y="3" rx="2"/>'
        '<line x1="8" x2="16" y1="21" y2="21"/>'
        '<line x1="12" x2="12" y1="17" y2="21"/>'
    ),
    "copy": (
        '<rect width="14" height="14" x="8" y="8" rx="2" ry="2"/>'
        '<path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>'
    ),
    "folder": (
        '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>'
    ),
    "calendar": (
        '<rect width="18" height="18" x="3" y="4" rx="2"/>'
        '<line x1="16" x2="16" y1="2" y2="6"/>'
        '<line x1="8" x2="8" y1="2" y2="6"/>'
        '<line x1="3" x2="21" y1="10" y2="10"/>'
    ),
    "chevron-down": (
        '<path d="m6 9 6 6 6-6"/>'
    ),
}


def _poly(pts):
    return QPolygonF([QPointF(x, y) for x, y in pts])


def _render_qpainter_fallback(painter: QPainter, name: str, color: str, px: float):
    """Pure QPainter vector fallback on a 24x24 logical canvas (no QtSvg needed)."""
    painter.save()
    painter.scale(px / 24.0, px / 24.0)
    qcolor = QColor(color)
    pen = QPen(qcolor, 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)

    if name == "video":
        painter.drawRoundedRect(QRectF(2, 6, 14, 12), 2, 2)
        painter.drawPolygon(_poly([(16, 10.5), (22, 7.5), (22, 16.5), (16, 13.5)]))
    elif name == "history":
        painter.drawArc(QRectF(3, 3, 18, 18), 160 * 16, -290 * 16)
        painter.drawPolyline(_poly([(3, 3), (3, 8), (8, 8)]))
        painter.drawPolyline(_poly([(12, 7), (12, 12), (16, 14)]))
    elif name == "activity":
        painter.drawPolyline(_poly([(2, 12), (5, 12), (9, 3), (15, 21), (19, 12), (22, 12)]))
    elif name == "shield-check":
        painter.drawPolygon(_poly([(12, 2), (20, 5), (20, 12), (12, 21), (4, 12), (4, 5)]))
        painter.drawPolyline(_poly([(9, 12), (11, 14), (15, 10)]))
    elif name == "lock":
        painter.drawRoundedRect(QRectF(3, 11, 18, 11), 2, 2)
        painter.drawArc(QRectF(7, 3, 10, 14), 0, 180 * 16)
    elif name == "key":
        painter.drawEllipse(QPointF(7.5, 15.5), 5.0, 5.0)
        painter.drawLine(QPointF(11.5, 11.5), QPointF(21, 2))
        painter.drawPolyline(_poly([(16, 7), (19, 10), (21, 8)]))
    elif name == "camera":
        painter.drawPolygon(_poly([(2, 8), (7, 8), (9, 4), (15, 4), (17, 8), (22, 8), (22, 20), (2, 20)]))
        painter.drawEllipse(QPointF(12, 13.5), 3.2, 3.2)
    elif name == "disc":
        painter.drawEllipse(QPointF(12, 12), 9, 9)
        painter.setBrush(qcolor)
        painter.drawEllipse(QPointF(12, 12), 3, 3)
    elif name == "square":
        painter.drawRoundedRect(QRectF(5, 5, 14, 14), 2, 2)
    elif name == "play":
        painter.drawPolygon(_poly([(6, 4), (20, 12), (6, 20)]))
    elif name == "pause":
        painter.drawRoundedRect(QRectF(6, 4, 4, 16), 1, 1)
        painter.drawRoundedRect(QRectF(14, 4, 4, 16), 1, 1)
    elif name == "skip-forward":
        painter.drawPolygon(_poly([(5, 4), (15, 12), (5, 20)]))
        painter.drawLine(QPointF(19, 5), QPointF(19, 19))
    elif name == "maximize":
        painter.drawPolyline(_poly([(3, 8), (3, 3), (8, 3)]))
        painter.drawPolyline(_poly([(16, 3), (21, 3), (21, 8)]))
        painter.drawPolyline(_poly([(3, 16), (3, 21), (8, 21)]))
        painter.drawPolyline(_poly([(16, 21), (21, 21), (21, 16)]))
    elif name == "minimize":
        painter.drawPolyline(_poly([(8, 3), (8, 8), (3, 8)]))
        painter.drawPolyline(_poly([(21, 8), (16, 8), (16, 3)]))
        painter.drawPolyline(_poly([(3, 16), (8, 16), (8, 21)]))
        painter.drawPolyline(_poly([(16, 21), (16, 16), (21, 16)]))
    elif name == "crosshair":
        painter.drawEllipse(QPointF(12, 12), 9, 9)
        painter.drawLine(QPointF(22, 12), QPointF(18, 12))
        painter.drawLine(QPointF(6, 12), QPointF(2, 12))
        painter.drawLine(QPointF(12, 6), QPointF(12, 2))
        painter.drawLine(QPointF(12, 22), QPointF(12, 18))
    elif name == "search":
        painter.drawEllipse(QPointF(10.5, 10.5), 7.5, 7.5)
        painter.drawLine(QPointF(21, 21), QPointF(16, 16))
    elif name == "refresh":
        painter.drawArc(QRectF(3, 3, 18, 18), 30 * 16, 140 * 16)
        painter.drawArc(QRectF(3, 3, 18, 18), 210 * 16, 140 * 16)
        painter.drawPolyline(_poly([(21, 3), (21, 8), (16, 8)]))
        painter.drawPolyline(_poly([(3, 21), (3, 16), (8, 16)]))
    elif name == "plus":
        painter.drawLine(QPointF(5, 12), QPointF(19, 12))
        painter.drawLine(QPointF(12, 5), QPointF(12, 19))
    elif name == "upload":
        painter.drawPolyline(_poly([(21, 15), (21, 19), (3, 19), (3, 15)]))
        painter.drawPolyline(_poly([(17, 8), (12, 3), (7, 8)]))
        painter.drawLine(QPointF(12, 3), QPointF(12, 15))
    elif name == "download":
        painter.drawPolyline(_poly([(21, 15), (21, 19), (3, 19), (3, 15)]))
        painter.drawPolyline(_poly([(7, 10), (12, 15), (17, 10)]))
        painter.drawLine(QPointF(12, 15), QPointF(12, 3))
    elif name == "save":
        painter.drawPolygon(_poly([(3, 3), (17, 3), (21, 7), (21, 21), (3, 21)]))
        painter.drawRect(QRectF(7, 14, 10, 7))
        painter.drawRect(QRectF(7, 3, 8, 5))
    elif name == "clock":
        painter.drawEllipse(QPointF(12, 12), 9.5, 9.5)
        painter.drawPolyline(_poly([(12, 6), (12, 12), (16, 14)]))
    elif name == "check":
        painter.drawPolyline(_poly([(20, 6), (9, 17), (4, 12)]))
    elif name == "check-circle":
        painter.drawEllipse(QPointF(12, 12), 9.5, 9.5)
        painter.drawPolyline(_poly([(8.5, 12), (11, 14.5), (15.5, 9.5)]))
    elif name == "x":
        painter.drawLine(QPointF(18, 6), QPointF(6, 18))
        painter.drawLine(QPointF(6, 6), QPointF(18, 18))
    elif name == "tag":
        painter.drawPolygon(_poly([(2, 2), (11, 2), (21, 12), (12, 21), (2, 11)]))
        painter.setBrush(qcolor)
        painter.drawEllipse(QPointF(7, 7), 1.2, 1.2)
    elif name == "edit":
        painter.drawPolygon(_poly([(17, 3), (21, 7), (7, 21), (3, 21), (3, 17)]))
    elif name == "trash":
        painter.drawLine(QPointF(3, 6), QPointF(21, 6))
        painter.drawPolyline(_poly([(19, 6), (18, 20), (6, 20), (5, 6)]))
        painter.drawPolyline(_poly([(9, 6), (9, 3), (15, 3), (15, 6)]))
    elif name == "zap":
        painter.drawPolygon(_poly([(13, 2), (4, 14), (12, 14), (11, 22), (20, 10), (12, 10)]))
    elif name == "globe":
        painter.drawEllipse(QPointF(12, 12), 9.5, 9.5)
        painter.drawEllipse(QPointF(12, 12), 4.2, 9.5)
        painter.drawLine(QPointF(2.5, 12), QPointF(21.5, 12))
    elif name == "monitor":
        painter.drawRoundedRect(QRectF(2, 3, 20, 14), 2, 2)
        painter.drawLine(QPointF(8, 21), QPointF(16, 21))
        painter.drawLine(QPointF(12, 17), QPointF(12, 21))
    elif name == "copy":
        painter.drawRoundedRect(QRectF(8, 8, 13, 13), 2, 2)
        painter.drawPolyline(_poly([(5, 16), (3, 16), (3, 3), (16, 3), (16, 5)]))
    elif name == "folder":
        painter.drawPolygon(_poly([(2, 4), (9, 4), (11, 7), (22, 7), (22, 20), (2, 20)]))
    elif name == "calendar":
        painter.drawRoundedRect(QRectF(3, 4, 18, 17), 2, 2)
        painter.drawLine(QPointF(16, 2), QPointF(16, 6))
        painter.drawLine(QPointF(8, 2), QPointF(8, 6))
        painter.drawLine(QPointF(3, 10), QPointF(21, 10))
    elif name == "chevron-down":
        painter.drawPolyline(_poly([(6, 9), (12, 15), (18, 9)]))

    painter.restore()


@lru_cache(maxsize=256)
def svg_icon(name: str, color: str = "#E2E8F0", size: int = 16) -> QIcon:
    """Render an embedded monochrome vector icon as a HiDPI-crisp QIcon."""
    inner = _SVG_PATHS.get(name)
    if not inner:
        return QIcon()
    dpr = 2
    px = size * dpr
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.Antialiasing, True)
    if _QSvgRenderer is not None:
        svg_str = (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
            f'viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="2.2" '
            f'stroke-linecap="round" stroke-linejoin="round">'
            f'{inner.format(color=color)}'
            f'</svg>'
        )
        renderer = _QSvgRenderer(QByteArray(svg_str.encode("utf-8")))
        renderer.render(painter, QRectF(0, 0, px, px))
    else:
        _render_qpainter_fallback(painter, name, color, float(px))
    painter.end()
    pm.setDevicePixelRatio(dpr)
    return QIcon(pm)


def apply_icon(btn, name: str, color: str = "#E2E8F0", size: int = 16):
    """Attach a crisp vector icon with consistent icon size to a QPushButton or QAction."""
    btn.setIcon(svg_icon(name, color=color, size=size))
    if hasattr(btn, "setIconSize"):
        btn.setIconSize(QSize(size, size))


def _write_mono_png(path: str, rows, rgb=(148, 163, 184)):
    """Write a tiny crisp RGBA PNG from an ASCII art bitmap without requiring QApplication."""
    import os
    import struct
    import zlib

    h = len(rows)
    w = len(rows[0])
    r, g, b = rgb
    raw = bytearray()
    for row in rows:
        raw.append(0)
        for ch in row:
            if ch == "#":
                raw.extend((r, g, b, 255))
            elif ch == "+":
                raw.extend((r, g, b, 150))
            else:
                raw.extend((0, 0, 0, 0))

    def _chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + _chunk(b"IEND", b"")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not os.path.exists(path) or os.path.getsize(path) != len(png):
        with open(path, "wb") as f:
            f.write(png)


def ensure_indicator_assets():
    """Return forward-slash paths to (chevron_down_png, calendar_png) for QSS image: url(...)."""
    import os
    import tempfile

    base_dir = os.path.join(tempfile.gettempdir(), "weviewcam_ui_assets")
    chevron_path = os.path.join(base_dir, "chevron_down_v1.png")
    calendar_path = os.path.join(base_dir, "calendar_v1.png")

    _CHEVRON_12 = [
        "............",
        "............",
        "............",
        ".+#......#+.",
        ".+##....##+.",
        "..+##..##+..",
        "...+####+...",
        "....+##+....",
        ".....++.....",
        "............",
        "............",
        "............",
    ]
    _CALENDAR_13 = [
        "...#.....#...",
        "...#.....#...",
        ".###########.",
        ".#.........#.",
        ".###########.",
        ".#.........#.",
        ".#.##.#.##.#.",
        ".#.........#.",
        ".#.##.#.##.#.",
        ".#.........#.",
        ".#.##.#....#.",
        ".###########.",
        ".............",
    ]
    _write_mono_png(chevron_path, _CHEVRON_12, rgb=(148, 163, 184))
    _write_mono_png(calendar_path, _CALENDAR_13, rgb=(96, 165, 250))
    return chevron_path.replace("\\", "/"), calendar_path.replace("\\", "/")
