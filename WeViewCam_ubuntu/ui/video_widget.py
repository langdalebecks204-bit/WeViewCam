# -*- coding: utf-8 -*-
"""
Single Video Tile Widget.
Hosts native X11 window surface for direct hardware rendering, OSD overlay, and user interaction.
"""

import json
import os
from datetime import datetime
from typing import Optional
from PyQt5.QtCore import Qt, pyqtSignal, QPoint, QTimer, QMimeData
from PyQt5.QtWidgets import (
    QApplication, QFrame, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QMenu, QWidget, QSizePolicy, QFileDialog, QMessageBox
)
from PyQt5.QtGui import QMouseEvent, QColor, QPalette, QPainter, QFont, QImage, QDrag
from core.i18n import tr

_SLOT_MIME_TYPE = "application/x-weviewcam-slot"
_CHANNEL_MIME_TYPE = "application/x-weviewcam-channel"


class VideoSurface(QWidget):
    """
    Dedicated video rendering surface widget.
    Hosts native X11 window (winId) for SDK direct hardware rendering.
    Also supports direct QImage frame rendering for OpenCV/pure-Python fallback decoding.
    """
    frame_ready = pyqtSignal(QImage)

    def __init__(self, slot_id: int, parent=None):
        super().__init__(parent)
        self.slot_id = slot_id
        self._is_playing = False
        self._current_frame = None

        # Connect thread-safe frame delivery signal to GUI thread slot
        self.frame_ready.connect(self._on_frame_received, Qt.QueuedConnection)

        # Native window for SDK direct hardware rendering (Win32 / X11 Window ID)
        self.setAttribute(Qt.WA_NativeWindow, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self.setAcceptDrops(True)
        self.setStyleSheet("background-color: #060911;")
        self._win_id = int(self.winId())

        # Defer RtspPlayerManager import/registration until after initial window paint
        QTimer.singleShot(150, self._register_surface_callback)

    def _register_surface_callback(self):
        try:
            from adapters.onvif.player import RtspPlayerManager
            RtspPlayerManager.register_window_surface(self._win_id, self.update_frame)
        except Exception:
            pass

    def get_win_id(self) -> int:
        return self._win_id

    def _on_frame_received(self, q_img: QImage):
        """Executed strictly in the GUI main thread to safely trigger paint update."""
        if not self._is_playing:
            return
        self._current_frame = q_img
        self.update()

    def update_frame(self, q_img: QImage):
        """Called by software/OpenCV RTSP decoding background thread. Emits thread-safe Qt signal."""
        if self._is_playing:
            self.frame_ready.emit(q_img)

    def set_playing(self, playing: bool):
        self._is_playing = playing
        self.setAttribute(Qt.WA_OpaquePaintEvent, playing)
        if playing:
            # Clear background style so Qt does not paint over native hardware video
            self.setStyleSheet("background-color: transparent;")
        else:
            self._current_frame = None
            self.setStyleSheet("background-color: #060911;")
            self.update()
            self.repaint()

    def mousePressEvent(self, event: QMouseEvent):
        if self.parent() is not None:
            self.parent().mousePressEvent(event)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        if self.parent() is not None:
            self.parent().mouseMoveEvent(event)
        super().mouseMoveEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent):
        if self.parent() is not None:
            self.parent().mouseDoubleClickEvent(event)
        super().mouseDoubleClickEvent(event)

    def dragEnterEvent(self, event):
        if self.parent() is not None:
            self.parent().dragEnterEvent(event)
        else:
            super().dragEnterEvent(event)

    def dropEvent(self, event):
        if self.parent() is not None:
            self.parent().dropEvent(event)
        else:
            super().dropEvent(event)

    def paintEvent(self, event):
        # 1. If we have active software/OpenCV decoded frames, paint frame keeping aspect ratio
        if self._current_frame is not None and self._is_playing:
            painter = QPainter(self)
            rect = self.rect()
            painter.fillRect(rect, QColor(10, 12, 16))
            scaled_img = self._current_frame.scaled(rect.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            x = (rect.width() - scaled_img.width()) // 2
            y = (rect.height() - scaled_img.height()) // 2
            painter.drawImage(x, y, scaled_img)
            painter.end()
            return

        # 2. If idle, draw placeholder
        if not self._is_playing:
            painter = QPainter(self)
            rect = self.rect()
            # Clean dark background to erase any previous artifacts completely
            painter.fillRect(rect, QColor(10, 12, 16))

            # Draw subtle placeholder for idle slot
            w, h = rect.width(), rect.height()
            if w > 70 and h > 50:
                painter.setRenderHint(QPainter.Antialiasing, True)
                painter.setPen(QColor(80, 88, 102, 140))
                font = painter.font()
                font.setPointSize(10)
                font.setWeight(QFont.Medium)
                painter.setFont(font)
                painter.drawText(rect, Qt.AlignCenter, tr("video.slot_idle", num=self.slot_id + 1))
            painter.end()
        else:
            # 3. For hardware rendering (VLC / Hikvision C SDK direct X11 output), leave window unpainted
            event.accept()


class VideoWidget(QFrame):
    """Interactive video slot supporting native SDK HW rendering and OSD overlay."""

    clicked = pyqtSignal(int)           # Emits slot_id
    double_clicked = pyqtSignal(int)    # Emits slot_id for maximize/restore
    close_requested = pyqtSignal(int)   # Emits slot_id to close stream
    capture_requested = pyqtSignal(int, str)  # slot_id, save_path
    record_toggle_requested = pyqtSignal(int) # slot_id
    resized = pyqtSignal(int)                 # Emits slot_id when resized
    swap_requested = pyqtSignal(int, int)     # Emits (src_slot_id, dst_slot_id) on drag-drop
    channel_dropped = pyqtSignal(int, str, int, str)  # slot_id, device_id, channel_no, channel_name


    def __init__(self, slot_id: int, parent=None):
        super().__init__(parent)
        self.slot_id = slot_id
        self.is_playing = False
        self._is_selected = False
        self._is_recording = False
        self._channel_name = ""
        self._status_text = tr("video.idle")
        self._drag_start_pos: Optional[QPoint] = None

        self.setObjectName("videoSlot")
        self.setProperty("class", "videoSlot")
        self.setFrameShape(QFrame.StyledPanel)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(64, 48)
        self.setAcceptDrops(True)
        self.setStyleSheet("QFrame#videoSlot { border: 2px solid #1E293B; background-color: #060911; border-radius: 4px; }")

        self._init_ui()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(1, 1, 1, 1)
        main_layout.setSpacing(0)

        # 1. Top OSD Bar
        self.top_osd = QFrame(self)
        self.top_osd.setStyleSheet("background-color: rgba(11, 17, 30, 0.85); min-height: 24px;")
        top_layout = QHBoxLayout(self.top_osd)
        top_layout.setContentsMargins(6, 2, 6, 2)
        top_layout.setSpacing(6)

        # Recording dot
        self.rec_dot = QLabel("● REC", self.top_osd)
        self.rec_dot.setStyleSheet("color: #EF4444; font-weight: 700; font-size: 11px;")
        self.rec_dot.setVisible(False)
        top_layout.addWidget(self.rec_dot)

        # Channel name (Ignored horizontal policy prevents long names from pushing 32-split grid columns)
        self.title_label = QLabel(tr("video.window_title", num=self.slot_id + 1), self.top_osd)
        self.title_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.title_label.setStyleSheet("color: #F8FAFC; font-weight: 600; font-size: 12px;")
        top_layout.addWidget(self.title_label, 1)

        # Slot close button
        self.btn_close = QPushButton("✕", self.top_osd)
        self.btn_close.setFixedSize(18, 18)
        self.btn_close.setStyleSheet(
            "QPushButton { background: transparent; color: #8b949e; border: none; font-size: 11px; } "
            "QPushButton:hover { color: #f85149; background: rgba(255,255,255,0.1); border-radius: 2px; }"
        )
        self.btn_close.clicked.connect(lambda: self.close_requested.emit(self.slot_id))
        top_layout.addWidget(self.btn_close)

        main_layout.addWidget(self.top_osd)

        # 2. Native Video Surface (Hosts X11 winId for SDK HW acceleration, clean auto-erase)
        self.surface = VideoSurface(slot_id=self.slot_id, parent=self)
        self.surface.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        main_layout.addWidget(self.surface, 1)

        # 3. Bottom Status Bar (OSD)
        self.bottom_osd = QFrame(self)
        self.bottom_osd.setStyleSheet("background-color: rgba(11, 17, 30, 0.85); min-height: 20px;")
        bottom_layout = QHBoxLayout(self.bottom_osd)
        bottom_layout.setContentsMargins(6, 1, 6, 1)

        self.status_label = QLabel(tr("video.no_signal"), self.bottom_osd)
        self.status_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.status_label.setStyleSheet("color: #94A3B8; font-size: 11px;")
        bottom_layout.addWidget(self.status_label, 1)

        self.fps_label = QLabel("", self.bottom_osd)
        self.fps_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.fps_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.fps_label.setStyleSheet("color: #60A5FA; font-size: 11px; font-family: 'JetBrains Mono', 'Consolas', monospace;")
        bottom_layout.addWidget(self.fps_label, 1)

        main_layout.addWidget(self.bottom_osd)

    def get_win_id(self) -> int:
        """Returns the native window id of the inner video surface."""
        return self.surface.get_win_id()

    def set_selected(self, selected: bool):
        """Set visual highlight border without re-polishing unchanged slots or resizing inner HWND."""
        if self._is_selected == bool(selected):
            return
        self._is_selected = bool(selected)
        if self._is_selected:
            self.setStyleSheet(
                "QFrame#videoSlot { border: 2px solid #3B82F6; background-color: #060911; border-radius: 4px; }"
            )
        else:
            self.setStyleSheet(
                "QFrame#videoSlot { border: 2px solid #1E293B; background-color: #060911; border-radius: 4px; }"
            )

    def set_stream_info(self, channel_name: str, status: str = ""):
        if not status:
            status = tr("video.previewing")
        self.is_playing = True
        self._channel_name = channel_name
        self.title_label.setText(channel_name if channel_name else tr("video.window_title", num=self.slot_id + 1))
        self.status_label.setText(status)
        self.status_label.setStyleSheet("color: #22C55E; font-size: 11px;")
        self.fps_label.setText("")
        self.surface.set_playing(True)

    def set_recording(self, is_recording: bool):
        self._is_recording = is_recording
        self.rec_dot.setVisible(is_recording)

    def set_stream_stats(self, fps: Optional[float], bitrate_kbps: Optional[float]):
        """Update bottom OSD with live/playback frame rate and bitrate."""
        parts = []
        if fps is not None and fps > 0:
            parts.append(f"{fps:.0f} fps" if fps >= 1.0 else f"{fps:.1f} fps")
        if bitrate_kbps is not None and bitrate_kbps >= 0:
            if bitrate_kbps >= 1024.0:
                parts.append(f"{bitrate_kbps / 1024.0:.2f} Mbps")
            else:
                parts.append(f"{bitrate_kbps:.0f} kbps")
        self.fps_label.setText(" | ".join(parts))

    def clear_stream(self):
        self.is_playing = False
        self._channel_name = ""
        self._is_recording = False
        self.rec_dot.setVisible(False)
        self.title_label.setText(tr("video.window_title", num=self.slot_id + 1))
        self.status_label.setText(tr("video.idle"))
        self.status_label.setStyleSheet("color: #94A3B8; font-size: 11px;")
        self.fps_label.setText("")
        # Force surface redraw to clean dark background
        self.surface.set_playing(False)

    def retranslate_ui(self):
        if not self.is_playing:
            self.title_label.setText(tr("video.window_title", num=self.slot_id + 1))
            self.status_label.setText(tr("video.idle"))
            self.surface.update()
        else:
            if not self._channel_name:
                self.title_label.setText(tr("video.window_title", num=self.slot_id + 1))

    def refresh_idle_surface(self):
        """Force clean repaint of idle surface on layout switch or window resize."""
        if not self.is_playing:
            self.surface.set_playing(False)

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.LeftButton:
            self._drag_start_pos = event.pos()
            self.clicked.emit(self.slot_id)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        if (
            self.is_playing
            and (event.buttons() & Qt.LeftButton)
            and self._drag_start_pos is not None
            and (event.pos() - self._drag_start_pos).manhattanLength() >= QApplication.startDragDistance()
        ):
            drag = QDrag(self)
            mime = QMimeData()
            mime.setData(_SLOT_MIME_TYPE, str(self.slot_id).encode("utf-8"))
            drag.setMimeData(mime)
            self._drag_start_pos = None
            drag.exec_(Qt.MoveAction)
            return
        super().mouseMoveEvent(event)

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(_CHANNEL_MIME_TYPE):
            event.acceptProposedAction()
            return
        if event.mimeData().hasFormat(_SLOT_MIME_TYPE):
            src_bytes = bytes(event.mimeData().data(_SLOT_MIME_TYPE)).decode("utf-8", errors="ignore")
            if src_bytes.isdigit() and int(src_bytes) != self.slot_id:
                event.acceptProposedAction()
                return
        event.ignore()

    def dropEvent(self, event):
        if event.mimeData().hasFormat(_CHANNEL_MIME_TYPE):
            try:
                raw = bytes(event.mimeData().data(_CHANNEL_MIME_TYPE)).decode("utf-8")
                info = json.loads(raw)
                dev_id = str(info.get("device_id") or "")
                ch_no = int(info.get("channel_no") or 0)
                ch_name = str(info.get("channel_name") or "")
                if dev_id and ch_no > 0:
                    self.channel_dropped.emit(self.slot_id, dev_id, ch_no, ch_name)
                    event.acceptProposedAction()
                    return
            except Exception:
                pass
        if event.mimeData().hasFormat(_SLOT_MIME_TYPE):
            src_bytes = bytes(event.mimeData().data(_SLOT_MIME_TYPE)).decode("utf-8", errors="ignore")
            if src_bytes.isdigit():
                src_id = int(src_bytes)
                if src_id != self.slot_id:
                    self.swap_requested.emit(src_id, self.slot_id)
                    event.acceptProposedAction()
                    return
        event.ignore()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size() == event.oldSize():
            return
        if not self.is_playing:
            self.surface.update()
        else:
            self.resized.emit(self.slot_id)


    def mouseDoubleClickEvent(self, event: QMouseEvent):

        if event.button() == Qt.LeftButton:
            self.double_clicked.emit(self.slot_id)
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event):
        from ui.icons import svg_icon
        menu = QMenu(self)

        act_snap = menu.addAction(svg_icon("camera", "#CBD5E1", 14), tr("video.ctx_snapshot"))
        act_rec = menu.addAction(
            svg_icon("square" if self._is_recording else "disc", "#F87171", 14),
            tr("video.ctx_stop_record") if self._is_recording else tr("video.ctx_start_record"),
        )
        menu.addSeparator()
        act_close = menu.addAction(svg_icon("x", "#94A3B8", 14), tr("video.ctx_close"))

        action = menu.exec_(self.mapToGlobal(event.pos()))
        if action == act_snap:
            now_str = datetime.now().strftime("%Y%m%d_%H%M%S")
            default_name = f"snapshot_slot{self.slot_id + 1}_{now_str}.jpg"
            save_path, _ = QFileDialog.getSaveFileName(self, tr("video.save_snapshot_title"), default_name, "JPEG Images (*.jpg)")
            if save_path:
                self.capture_requested.emit(self.slot_id, save_path)
        elif action == act_rec:
            self.record_toggle_requested.emit(self.slot_id)
        elif action == act_close:
            self.close_requested.emit(self.slot_id)
