# -*- coding: utf-8 -*-
"""
Live View Video Surveillance Widget.
Features:
- Dynamic multi-screen grid layout (1, 4, 9, 16 splits).
- Direct X11 window embedding for zero-overhead decoding.
- Double-click to maximize/restore viewport.
- PTZ control panel (8 directions, zoom, focus, iris, speed).
"""

import os
from datetime import datetime
from typing import List, Optional
from PyQt5.QtCore import Qt, pyqtSignal, QPoint, QTimer
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QPushButton, QComboBox, QSlider, QLabel, QGroupBox,
    QFileDialog, QMessageBox, QSplitter, QFrame
)
from ui.video_widget import VideoWidget
from ui.icons import apply_icon
from core.player_controller import PlayerController
from core.base_adapter import PTZCommand
from core.i18n import tr, msg_box_exec


class LiveViewWidget(QWidget):
    """Real-time multi-channel video monitoring view."""

    fullscreen_requested = pyqtSignal()

    def __init__(self, player_controller: PlayerController, parent=None):
        super().__init__(parent)
        self.player_controller = player_controller

        self.max_slots = 32
        self.video_slots: List[VideoWidget] = []
        self.active_slot_id = 0
        self.current_layout_count = 1  # Default 1-split
        self.saved_layout_count = 1
        self.is_single_maximized = False

        self._init_ui()

        # 1-second periodic stream stats (FPS & bitrate) updater for active slots
        self._stats_timer = QTimer(self)
        self._stats_timer.setInterval(1000)
        self._stats_timer.timeout.connect(self._update_stream_stats)
        self._stats_timer.start()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(4, 4, 4, 4)
        main_layout.setSpacing(4)
        self._main_layout = main_layout

        # 1. Top Control Bar
        top_bar = QFrame(self)
        self.top_bar = top_bar
        top_bar.setFixedHeight(40)
        top_bar.setStyleSheet(
            "QFrame { background-color: #131C2E; border: 1px solid #1E293B; border-radius: 8px; } "
            "QPushButton { background-color: #0B111E; color: #94A3B8; border: 1px solid #1E293B; height: 26px; padding: 0 8px; border-radius: 6px; font-size: 12px; font-weight: 600; } "
            "QPushButton:hover { color: #F8FAFC; border-color: #3B82F6; } "
            "QPushButton:checked { background-color: #3B82F6; color: #FFFFFF; border: 1px solid #3B82F6; } "
            "QComboBox { height: 28px; padding: 0 8px; font-size: 12px; }"
        )
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(8, 5, 8, 5)
        top_layout.setSpacing(6)

        def _make_sep() -> QFrame:
            sep = QFrame(top_bar)
            sep.setFrameShape(QFrame.VLine)
            sep.setFixedSize(1, 20)
            sep.setStyleSheet("background-color: #30363d;")
            return sep

        # Split screen buttons (uniform segmented group)
        self.lbl_split = QLabel(tr("live.split_label"), top_bar)
        self.lbl_split.setStyleSheet("color: #a0aab8; font-weight: 500; font-size: 12px;")
        top_layout.addWidget(self.lbl_split)

        split_group = QHBoxLayout()
        split_group.setContentsMargins(0, 0, 0, 0)
        split_group.setSpacing(4)

        self._split_buttons = {}
        for cnt, attr_name in [
            (1, "btn_1_split"),
            (4, "btn_4_split"),
            (9, "btn_9_split"),
            (16, "btn_16_split"),
            (25, "btn_25_split"),
            (32, "btn_32_split"),
        ]:
            btn = QPushButton(str(cnt), top_bar)
            btn.setToolTip(tr("live.split_tooltip", count=cnt))
            btn.setCheckable(True)
            btn.setFixedSize(34, 26)
            btn.setStyleSheet("padding: 0; font-family: 'JetBrains Mono', 'Consolas', monospace;")
            btn.clicked.connect(lambda _chk=False, c=cnt: self.switch_layout(c))
            setattr(self, attr_name, btn)
            self._split_buttons[cnt] = btn
            split_group.addWidget(btn)
        top_layout.addLayout(split_group)

        top_layout.addWidget(_make_sep())

        # Stream & GPU decode selectors
        self.lbl_stream = QLabel(tr("live.stream_label"), top_bar)
        self.lbl_stream.setStyleSheet("color: #a0aab8; font-size: 12px;")
        top_layout.addWidget(self.lbl_stream)

        self.combo_stream = QComboBox(top_bar)
        self.combo_stream.setMinimumWidth(116)
        self.combo_stream.setFixedHeight(28)
        self.combo_stream.addItem(tr("live.stream_main"), 0)
        self.combo_stream.addItem(tr("live.stream_sub"), 1)
        self.combo_stream.currentIndexChanged.connect(self._on_stream_type_changed)
        top_layout.addWidget(self.combo_stream)

        self.lbl_hw = QLabel(tr("live.decode_label"), top_bar)
        self.lbl_hw.setStyleSheet("color: #a0aab8; font-size: 12px;")
        top_layout.addWidget(self.lbl_hw)

        self.combo_hw_decode = QComboBox(top_bar)
        self.combo_hw_decode.setMinimumWidth(110)
        self.combo_hw_decode.setFixedHeight(28)
        self.combo_hw_decode.addItem(tr("live.hw_auto"), "auto")
        self.combo_hw_decode.addItem("D3D11VA", "d3d11va")
        self.combo_hw_decode.addItem("DXVA2", "dxva2")
        self.combo_hw_decode.addItem(tr("live.hw_cpu"), "none")
        self.combo_hw_decode.setToolTip(tr("live.hw_tooltip"))
        self.combo_hw_decode.currentIndexChanged.connect(self._on_hw_decode_changed)
        top_layout.addWidget(self.combo_hw_decode)

        top_layout.addStretch()
        top_layout.addWidget(_make_sep())

        # Action shortcuts (uniform height & crisp vector icons)
        self.btn_snap = QPushButton(tr("live.btn_snap"), top_bar)
        apply_icon(self.btn_snap, "camera", "#CBD5E1", 14)
        self.btn_snap.setFixedHeight(28)
        self.btn_snap.clicked.connect(self._on_snapshot_clicked)
        top_layout.addWidget(self.btn_snap)

        self.btn_record = QPushButton(tr("live.btn_record"), top_bar)
        apply_icon(self.btn_record, "disc", "#F87171", 14)
        self.btn_record.setFixedHeight(28)
        self.btn_record.clicked.connect(self._on_record_clicked)
        top_layout.addWidget(self.btn_record)

        self.btn_stop_all = QPushButton(tr("live.btn_stop_all"), top_bar)
        apply_icon(self.btn_stop_all, "square", "#F87171", 13)
        self.btn_stop_all.setProperty("class", "dangerBtn")
        self.btn_stop_all.setFixedHeight(28)
        self.btn_stop_all.clicked.connect(self.stop_all_slots)
        top_layout.addWidget(self.btn_stop_all)

        self.btn_fullscreen = QPushButton(tr("live.btn_fullscreen"), top_bar)
        apply_icon(self.btn_fullscreen, "maximize", "#CBD5E1", 14)
        self.btn_fullscreen.setFixedHeight(28)
        self.btn_fullscreen.clicked.connect(self.toggle_fullscreen)
        top_layout.addWidget(self.btn_fullscreen)

        self.btn_ptz_toggle = QPushButton(tr("live.btn_ptz"), top_bar)
        apply_icon(self.btn_ptz_toggle, "crosshair", "#60A5FA", 14)
        self.btn_ptz_toggle.setFixedHeight(28)
        self.btn_ptz_toggle.setCheckable(True)
        self.btn_ptz_toggle.setChecked(False)
        self.btn_ptz_toggle.toggled.connect(self._toggle_ptz_panel)
        top_layout.addWidget(self.btn_ptz_toggle)

        main_layout.addWidget(top_bar)

        # 2. Main Content (Center Split-Screen Grid + Right PTZ Panel)
        content_splitter = QSplitter(Qt.Horizontal, self)

        # Center Grid Container
        self.grid_container = QWidget(content_splitter)
        self.grid_layout = QGridLayout(self.grid_container)
        self.grid_layout.setContentsMargins(0, 0, 0, 0)
        self.grid_layout.setSpacing(2)

        # Initially create only the visible 4 slots for instant startup; extra slots are created lazily on split switch
        self._ensure_slots(self.current_layout_count)

        content_splitter.addWidget(self.grid_container)

        # Right PTZ Control Panel (collapsed by default)
        self.ptz_panel = self._create_ptz_panel(content_splitter)
        self.ptz_panel.setVisible(False)
        content_splitter.addWidget(self.ptz_panel)

        content_splitter.setStretchFactor(0, 1)
        content_splitter.setStretchFactor(1, 0)
        main_layout.addWidget(content_splitter, 1)

        # Apply initial 1-screen layout
        self.switch_layout(1)
        self.select_slot(0)

    def _create_ptz_panel(self, parent) -> QWidget:
        panel = QWidget(parent)
        panel.setMaximumWidth(280)
        panel.setMinimumWidth(210)
        panel.setStyleSheet("background-color: #131C2E; border-left: 1px solid #1E293B;")
        p_layout = QVBoxLayout(panel)
        p_layout.setContentsMargins(12, 12, 12, 12)
        p_layout.setSpacing(12)

        # Title
        self.ptz_title = QLabel(tr("live.ptz_title"), panel)
        self.ptz_title.setStyleSheet("color: #60A5FA; font-weight: 700; font-size: 13px;")
        p_layout.addWidget(self.ptz_title)

        # Direction Pad Grid
        self.dir_group = QGroupBox(tr("live.ptz_dir_group"), panel)
        dir_layout = QGridLayout(self.dir_group)
        dir_layout.setContentsMargins(6, 12, 6, 8)
        dir_layout.setSpacing(4)

        # 8-direction buttons
        btn_ul = self._create_ptz_btn("↖", PTZCommand.UP_LEFT)
        btn_u  = self._create_ptz_btn("↑", PTZCommand.UP)
        btn_ur = self._create_ptz_btn("↗", PTZCommand.UP_RIGHT)
        btn_l  = self._create_ptz_btn("←", PTZCommand.LEFT)
        btn_c  = QPushButton("●", self.dir_group)
        btn_c.setEnabled(False)
        btn_c.setProperty("class", "ptzBtn")
        btn_r  = self._create_ptz_btn("→", PTZCommand.RIGHT)
        btn_dl = self._create_ptz_btn("↙", PTZCommand.DOWN_LEFT)
        btn_d  = self._create_ptz_btn("↓", PTZCommand.DOWN)
        btn_dr = self._create_ptz_btn("↘", PTZCommand.DOWN_RIGHT)

        dir_layout.addWidget(btn_ul, 0, 0)
        dir_layout.addWidget(btn_u,  0, 1)
        dir_layout.addWidget(btn_ur, 0, 2)
        dir_layout.addWidget(btn_l,  1, 0)
        dir_layout.addWidget(btn_c,  1, 1)
        dir_layout.addWidget(btn_r,  1, 2)
        dir_layout.addWidget(btn_dl, 2, 0)
        dir_layout.addWidget(btn_d,  2, 1)
        dir_layout.addWidget(btn_dr, 2, 2)

        p_layout.addWidget(self.dir_group)

        # Optics (Zoom, Focus, Iris)
        self.opt_group = QGroupBox(tr("live.ptz_optics_group"), panel)
        opt_layout = QGridLayout(self.opt_group)
        opt_layout.setContentsMargins(6, 12, 6, 8)
        opt_layout.setSpacing(6)

        self.btn_zin = self._create_ptz_btn(tr("live.ptz_zoom_in"), PTZCommand.ZOOM_IN)
        self.btn_zout = self._create_ptz_btn(tr("live.ptz_zoom_out"), PTZCommand.ZOOM_OUT)
        self.btn_fnear = self._create_ptz_btn(tr("live.ptz_focus_near"), PTZCommand.FOCUS_NEAR)
        self.btn_ffar = self._create_ptz_btn(tr("live.ptz_focus_far"), PTZCommand.FOCUS_FAR)
        self.btn_iopen = self._create_ptz_btn(tr("live.ptz_iris_open"), PTZCommand.IRIS_OPEN)
        self.btn_iclose = self._create_ptz_btn(tr("live.ptz_iris_close"), PTZCommand.IRIS_CLOSE)

        self.lbl_zoom = QLabel(tr("live.ptz_zoom_label"))
        self.lbl_focus = QLabel(tr("live.ptz_focus_label"))
        self.lbl_iris = QLabel(tr("live.ptz_iris_label"))

        opt_layout.addWidget(self.lbl_zoom, 0, 0)
        opt_layout.addWidget(self.btn_zin, 0, 1)
        opt_layout.addWidget(self.btn_zout, 0, 2)

        opt_layout.addWidget(self.lbl_focus, 1, 0)
        opt_layout.addWidget(self.btn_fnear, 1, 1)
        opt_layout.addWidget(self.btn_ffar, 1, 2)

        opt_layout.addWidget(self.lbl_iris, 2, 0)
        opt_layout.addWidget(self.btn_iopen, 2, 1)
        opt_layout.addWidget(self.btn_iclose, 2, 2)

        p_layout.addWidget(self.opt_group)

        # PTZ Speed Slider
        self.speed_group = QGroupBox(tr("live.ptz_speed_group"), panel)
        speed_layout = QVBoxLayout(self.speed_group)
        speed_layout.setContentsMargins(8, 12, 8, 8)

        self.speed_slider = QSlider(Qt.Horizontal, self.speed_group)
        self.speed_slider.setRange(1, 7)
        self.speed_slider.setValue(4)
        self.speed_slider.setTickPosition(QSlider.TicksBelow)
        self.speed_slider.setTickInterval(1)

        self.lbl_speed_val = QLabel(tr("live.ptz_speed_val", speed=4), self.speed_group)
        self.lbl_speed_val.setAlignment(Qt.AlignCenter)
        self.speed_slider.valueChanged.connect(lambda v: self.lbl_speed_val.setText(tr("live.ptz_speed_val", speed=v)))

        speed_layout.addWidget(self.speed_slider)
        speed_layout.addWidget(self.lbl_speed_val)
        p_layout.addWidget(self.speed_group)

        p_layout.addStretch()
        return panel

    def _create_ptz_btn(self, text: str, command: PTZCommand) -> QPushButton:
        btn = QPushButton(text)
        btn.setProperty("class", "ptzBtn")
        btn.setStyleSheet("QPushButton { font-weight: bold; min-height: 28px; }")

        # Press to start moving, release to stop moving
        btn.pressed.connect(lambda: self._send_ptz_command(command, stop=False))
        btn.released.connect(lambda: self._send_ptz_command(command, stop=True))
        return btn

    def _send_ptz_command(self, command: PTZCommand, stop: bool):
        speed = self.speed_slider.value() if hasattr(self, "speed_slider") else 4
        slot_id = self.active_slot_id
        slot_state = self.player_controller.get_slot_state(slot_id)
        if not (slot_state and slot_state.is_live and slot_state.channel_no > 0):
            # If current active slot is not live, check if any slot is playing live
            for s_id, st in self.player_controller.slots.items():
                if st.is_live and st.channel_no > 0:
                    slot_id = s_id
                    break

        self.player_controller.ptz_control(
            slot_id=slot_id,
            command=command,
            stop=stop,
            speed=speed
        )

    def _toggle_ptz_panel(self, checked: bool):
        self.ptz_panel.setVisible(checked)

    def _ensure_slots(self, count: int):
        """Lazily instantiate VideoWidget slots up to `count` so startup stays fast."""
        target = min(count, self.max_slots)
        while len(self.video_slots) < target:
            i = len(self.video_slots)
            slot = VideoWidget(slot_id=i, parent=self.grid_container)
            slot.clicked.connect(self._on_slot_clicked)
            slot.double_clicked.connect(self._on_slot_double_clicked)
            slot.close_requested.connect(self._on_slot_close_requested)
            slot.capture_requested.connect(self._on_slot_capture)
            slot.record_toggle_requested.connect(self._on_slot_record_toggle)
            slot.resized.connect(self._on_slot_resized)
            slot.swap_requested.connect(self._on_slot_swap_requested)
            slot.channel_dropped.connect(self._on_slot_channel_dropped)
            self.video_slots.append(slot)

    def switch_layout(self, count: int):
        """Switch grid layout: 1, 4, 9, 16, 25, or 32 screens."""
        self.current_layout_count = count
        if hasattr(self, "_split_buttons"):
            for c, b in self._split_buttons.items():
                b.setChecked(c == count)
        self._ensure_slots(count)
        self.is_single_maximized = False

        # In 25 or 32 screen split mode, automatically hide PTZ panel to maximize viewing area
        if count >= 25:
            if hasattr(self, "btn_ptz_toggle") and hasattr(self, "ptz_panel"):
                self.btn_ptz_toggle.setChecked(False)
                self.ptz_panel.setVisible(False)

        # For >= 9 screens (9, 16, 25, or 32 split), automatically switch default stream selector to sub-stream (fluent)
        # and downgrade any already-playing main-stream slots to sub-stream to avoid CPU/GPU saturation.
        if count >= 9 and hasattr(self, "combo_stream"):
            self.combo_stream.blockSignals(True)
            sub_idx = self.combo_stream.findData(1)
            if sub_idx >= 0:
                self.combo_stream.setCurrentIndex(sub_idx)
            self.combo_stream.blockSignals(False)
            for i in range(min(count, len(self.video_slots))):
                st = self.player_controller.get_slot_state(i)
                if st and st.is_live and st.stream_type == 0:
                    w_id = self.video_slots[i].get_win_id()
                    if self.player_controller.reopen_live_play(i, win_id=w_id, stream_type=1):
                        self.video_slots[i].set_stream_info(st.channel_name, tr("live.status_sub_stream"))

        if count == 1:
            rows, cols = 1, 1
        elif count == 4:
            rows, cols = 2, 2
        elif count == 9:
            rows, cols = 3, 3
        elif count == 16:
            rows, cols = 4, 4
        elif count == 25:
            rows, cols = 5, 5
        elif count == 32:
            rows, cols = 4, 8  # 4 rows x 8 cols optimal for 16:9 widescreen
        else:
            rows, cols = 4, 4

        # 1. Hide only slots outside the new count (never hide active visible slots to prevent tearing/flickering)
        for i in range(count, len(self.video_slots)):
            slot = self.video_slots[i]
            self.grid_layout.removeWidget(slot)
            slot.setVisible(False)

        # 2. Position the required slots in the grid layout with uniform stretch
        for c in range(8):
            self.grid_layout.setColumnStretch(c, 1 if c < cols else 0)
        for r in range(8):
            self.grid_layout.setRowStretch(r, 1 if r < rows else 0)
        for i in range(count):
            r = i // cols
            c = i % cols
            slot = self.video_slots[i]
            self.grid_layout.addWidget(slot, r, c)
            if not slot.isVisible():
                slot.setVisible(True)

        # Ensure active slot is within range
        if self.active_slot_id >= count:
            self.select_slot(0)
        else:
            self.select_slot(self.active_slot_id)

        # Refresh idle slots to clean away any leftover screen artifacts
        for i in range(count):
            slot = self.video_slots[i]
            if not getattr(slot, "is_playing", False):
                slot.refresh_idle_surface()

        # Notify SDK after layout finishes resizing surfaces (debounced)
        QTimer.singleShot(100, lambda: self._refresh_active_slots(count))


    def select_slot(self, slot_id: int):
        """Highlight specified slot."""
        self.active_slot_id = slot_id
        for slot in self.video_slots:
            slot.set_selected(slot.slot_id == slot_id)

        # Sync stream combo box with active slot's stream type if playing
        slot_state = self.player_controller.get_slot_state(slot_id)
        if slot_state and slot_state.is_live:
            self.combo_stream.blockSignals(True)
            idx = self.combo_stream.findData(slot_state.stream_type)
            if idx >= 0:
                self.combo_stream.setCurrentIndex(idx)
            self.combo_stream.blockSignals(False)

    def _on_stream_type_changed(self, index: int):
        """Called immediately when user changes the stream selector (main vs sub)."""
        stream_type = self.combo_stream.currentData()
        if stream_type is None:
            stream_type = 0

        slot = self.player_controller.get_slot_state(self.active_slot_id)
        if slot and slot.is_live:
            # If the active slot is currently playing, immediately switch its stream
            w_id = self.video_slots[self.active_slot_id].get_win_id()
            ok = self.player_controller.reopen_live_play(
                slot_id=self.active_slot_id,
                win_id=w_id,
                stream_type=stream_type
            )
            slot_widget = self.video_slots[self.active_slot_id]
            st_text = tr("live.status_main_stream") if stream_type == 0 else tr("live.status_sub_stream")
            if ok:
                slot_widget.set_stream_info(slot.channel_name, st_text)
            else:
                slot_widget.set_stream_info(slot.channel_name, tr("live.status_switch_failed"))

    def _on_hw_decode_changed(self, index: int):
        """Apply selected GPU hardware decoding mode and reopen active live streams."""
        mode = self.combo_hw_decode.currentData() or "auto"
        self.player_controller.set_hw_decode_mode(mode)
        self.player_controller.reopen_all_live_slots()

    def toggle_fullscreen(self):
        """Request true OS fullscreen mode for the surveillance viewport."""
        self.fullscreen_requested.emit()

    def set_fullscreen_mode(self, enabled: bool):
        """Hide/restore internal chrome when main window enters or exits fullscreen."""
        if hasattr(self, "top_bar"):
            self.top_bar.setVisible(not enabled)
        if hasattr(self, "ptz_panel"):
            if enabled:
                self.ptz_panel.setVisible(False)
            else:
                ptz_checked = self.btn_ptz_toggle.isChecked() if hasattr(self, "btn_ptz_toggle") else True
                self.ptz_panel.setVisible(ptz_checked)
        if hasattr(self, "_main_layout"):
            if enabled:
                self._main_layout.setContentsMargins(0, 0, 0, 0)
                self._main_layout.setSpacing(0)
            else:
                self._main_layout.setContentsMargins(4, 4, 4, 4)
                self._main_layout.setSpacing(4)
        if hasattr(self, "btn_fullscreen"):
            self.btn_fullscreen.setText(tr("live.btn_exit_fullscreen") if enabled else tr("live.btn_fullscreen"))
            apply_icon(self.btn_fullscreen, "minimize" if enabled else "maximize", "#CBD5E1", 14)

    def _reopen_slot_if_playing(self, slot_id: int):
        """Reopen playing stream on slot to force SDK hardware decoder to re-bind to new dimensions."""
        slot = self.player_controller.get_slot_state(slot_id)
        if slot and slot.is_live:
            w_id = self.video_slots[slot_id].get_win_id()
            self.player_controller.reopen_live_play(slot_id, win_id=w_id)

    def _on_slot_swap_requested(self, src_slot_id: int, dst_slot_id: int):
        """Move or swap live video stream when user drags one video tile onto another."""
        if src_slot_id == dst_slot_id:
            return
        if not (0 <= src_slot_id < len(self.video_slots) and 0 <= dst_slot_id < len(self.video_slots)):
            return

        src_widget = self.video_slots[src_slot_id]
        dst_widget = self.video_slots[dst_slot_id]
        ok_dst, ok_src = self.player_controller.move_or_swap_live_slots(
            src_slot_id=src_slot_id,
            dst_slot_id=dst_slot_id,
            src_win_id=src_widget.get_win_id(),
            dst_win_id=dst_widget.get_win_id(),
        )

        dst_state = self.player_controller.get_slot_state(dst_slot_id)
        if ok_dst and dst_state.is_live:
            st_text = tr("live.status_main_stream") if dst_state.stream_type == 0 else tr("live.status_sub_stream")
            dst_widget.set_stream_info(dst_state.channel_name, st_text)
        elif not dst_state.is_live:
            dst_widget.clear_stream()

        src_state = self.player_controller.get_slot_state(src_slot_id)
        if ok_src and src_state.is_live:
            st_text = tr("live.status_main_stream") if src_state.stream_type == 0 else tr("live.status_sub_stream")
            src_widget.set_stream_info(src_state.channel_name, st_text)
        else:
            src_widget.clear_stream()

        self.select_slot(dst_slot_id)

    def _on_slot_channel_dropped(self, slot_id: int, device_id: str, channel_no: int, channel_name: str):
        """Play a channel dragged from the left device tree directly into the target slot."""
        self.play_channel_in_slot(
            device_id=device_id,
            channel_no=channel_no,
            channel_name=channel_name,
            slot_id=slot_id,
            advance_focus=False,
        )

    def play_channel_in_slot(
        self,
        device_id: str,
        channel_no: int,
        channel_name: str,
        slot_id: Optional[int] = None,
        advance_focus: bool = True,
    ):
        """Start playing channel in the active or specified slot."""
        target_slot_id = slot_id if slot_id is not None else self.active_slot_id
        slot_widget = self.video_slots[target_slot_id]
        win_id = slot_widget.get_win_id()

        # If current layout is > 16 screens (25 or 32), default to sub-stream (1) for performance
        if self.current_layout_count > 16:
            stream_type = 1
            if hasattr(self, "combo_stream"):
                self.combo_stream.blockSignals(True)
                sub_idx = self.combo_stream.findData(1)
                if sub_idx >= 0:
                    self.combo_stream.setCurrentIndex(sub_idx)
                self.combo_stream.blockSignals(False)
        else:
            stream_type = self.combo_stream.currentData() or 0

        ok = self.player_controller.start_live_play(
            slot_id=target_slot_id,
            device_id=device_id,
            channel_no=channel_no,
            win_id=win_id,
            stream_type=stream_type,
            channel_name=channel_name
        )

        if ok:
            slot_widget.set_stream_info(channel_name, tr("live.status_main_stream") if stream_type == 0 else tr("live.status_sub_stream"))
            if advance_focus and not self.is_single_maximized and self.current_layout_count > 1:
                next_slot = (target_slot_id + 1) % self.current_layout_count
                self.select_slot(next_slot)
        else:
            slot_widget.set_stream_info(channel_name, tr("live.status_connect_failed"))

    def play_device_channels(self, device_id: str, channels: list) -> int:
        """Batch-load up to current_layout_count enabled channels of a device into split slots."""
        if self.is_single_maximized:
            self.switch_layout(self.saved_layout_count)

        enabled_chs = [ch for ch in channels if getattr(ch, "is_enabled", True)]
        if not enabled_chs:
            return 0

        target_chs = enabled_chs[:self.current_layout_count]
        for idx, ch in enumerate(target_chs):
            self.play_channel_in_slot(
                device_id=device_id,
                channel_no=ch.channel_no,
                channel_name=ch.name,
                slot_id=idx,
                advance_focus=False,
            )

        if self.current_layout_count > 1:
            self.select_slot(len(target_chs) % self.current_layout_count)
        return len(target_chs)

    def _on_slot_clicked(self, slot_id: int):
        self.select_slot(slot_id)

    def _on_slot_double_clicked(self, slot_id: int):
        """Double click to toggle between single-slot maximized and multi-split layout."""
        if self.is_single_maximized:
            # Restore saved layout
            self.switch_layout(self.saved_layout_count)
            self.select_slot(slot_id)
            # Re-open stream at restored geometry
            QTimer.singleShot(80, lambda: self._reopen_slot_if_playing(slot_id))
        else:
            # Maximize this single slot
            self.saved_layout_count = self.current_layout_count
            self.is_single_maximized = True

            for slot in self.video_slots:
                self.grid_layout.removeWidget(slot)
                slot.setVisible(False)

            slot = self.video_slots[slot_id]
            self.grid_layout.addWidget(slot, 0, 0)
            slot.setVisible(True)

            self.select_slot(slot_id)
            # Re-open stream at maximized geometry so decoder scales 100%
            QTimer.singleShot(80, lambda: self._reopen_slot_if_playing(slot_id))

        # Notify SDK that slot dimensions changed (maximize or restore)
        QTimer.singleShot(60, lambda: self._refresh_active_slots(1 if self.is_single_maximized else self.saved_layout_count))

    def _on_slot_resized(self, slot_id: int):
        """Called when a video slot changes size (debounced to prevent flicker & resize loops)."""
        slot = self.player_controller.get_slot_state(slot_id)
        if not (slot and slot.is_live):
            return

        if not hasattr(self, "_slot_resize_timers"):
            self._slot_resize_timers = {}

        timer = self._slot_resize_timers.get(slot_id)
        if timer is not None:
            timer.stop()
        else:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda sid=slot_id: self._do_refresh_slot(sid))
            self._slot_resize_timers[slot_id] = timer

        timer.start(120)

    def _do_refresh_slot(self, slot_id: int):
        slot = self.player_controller.get_slot_state(slot_id)
        if slot and slot.is_live:
            win_id = self.video_slots[slot_id].get_win_id()
            self.player_controller.refresh_slot(slot_id, win_id=win_id)

    def _refresh_active_slots(self, count: int):
        """Notify SDK for all currently visible active playing slots."""
        for i in range(count):
            slot = self.player_controller.get_slot_state(i)
            if slot and slot.is_live:
                win_id = self.video_slots[i].get_win_id()
                self.player_controller.refresh_slot(i, win_id=win_id)

    def _update_stream_stats(self):
        """Refresh FPS and bitrate OSD on all visible active slots."""
        if not self.isVisible():
            return
        for i, slot_widget in enumerate(self.video_slots):
            if slot_widget.isVisible() and slot_widget.is_playing:
                fps, bitrate_kbps = self.player_controller.get_slot_stats(i)
                slot_widget.set_stream_stats(fps, bitrate_kbps)

    def _on_slot_close_requested(self, slot_id: int):
        self.player_controller.stop_slot(slot_id)
        self.video_slots[slot_id].clear_stream()

    def _on_slot_capture(self, slot_id: int, save_path: str):
        ok = self.player_controller.capture_slot(slot_id, save_path)
        if ok:
            msg_box_exec(self, QMessageBox.Information, tr("live.snap_success_title"), tr("live.snap_success_msg", path=save_path))
        else:
            msg_box_exec(self, QMessageBox.Warning, tr("live.snap_fail_title"), tr("live.snap_fail_msg"))

    def _on_slot_record_toggle(self, slot_id: int):
        slot = self.video_slots[slot_id]
        state = self.player_controller.get_slot_state(slot_id)

        if state.is_recording:
            self.player_controller.toggle_record_slot(slot_id, "")
            slot.set_recording(False)
            msg_box_exec(self, QMessageBox.Information, tr("live.rec_saved_title"), tr("live.rec_saved_msg", path=state.record_path))
        else:
            now_str = datetime.now().strftime("%Y%m%d_%H%M%S")
            default_name = f"record_slot{slot_id + 1}_{now_str}.mp4"
            save_path, _ = QFileDialog.getSaveFileName(self, tr("live.rec_save_dialog"), default_name, "MP4 Video (*.mp4)")
            if save_path:
                ok, is_rec = self.player_controller.toggle_record_slot(slot_id, save_path)
                slot.set_recording(is_rec)
                if not ok:
                    msg_box_exec(self, QMessageBox.Warning, tr("live.rec_fail_title"), tr("live.rec_fail_msg"))

    def _on_snapshot_clicked(self):
        slot = self.video_slots[self.active_slot_id]
        now_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_name = f"snapshot_slot{self.active_slot_id + 1}_{now_str}.jpg"
        save_path, _ = QFileDialog.getSaveFileName(self, tr("live.snap_save_dialog"), default_name, "JPEG Images (*.jpg)")
        if save_path:
            self._on_slot_capture(self.active_slot_id, save_path)

    def retranslate_ui(self):
        """Update all toolbar, PTZ, and video slot texts on live language switch."""
        self.lbl_split.setText(tr("live.split_label"))
        for cnt, btn in self._split_buttons.items():
            btn.setToolTip(tr("live.split_tooltip", count=cnt))

        self.lbl_stream.setText(tr("live.stream_label"))
        self.combo_stream.blockSignals(True)
        idx_main = self.combo_stream.findData(0)
        if idx_main >= 0:
            self.combo_stream.setItemText(idx_main, tr("live.stream_main"))
        idx_sub = self.combo_stream.findData(1)
        if idx_sub >= 0:
            self.combo_stream.setItemText(idx_sub, tr("live.stream_sub"))
        self.combo_stream.blockSignals(False)

        self.lbl_hw.setText(tr("live.decode_label"))
        self.combo_hw_decode.setToolTip(tr("live.hw_tooltip"))
        self.combo_hw_decode.blockSignals(True)
        idx_auto = self.combo_hw_decode.findData("auto")
        if idx_auto >= 0:
            self.combo_hw_decode.setItemText(idx_auto, tr("live.hw_auto"))
        idx_none = self.combo_hw_decode.findData("none")
        if idx_none >= 0:
            self.combo_hw_decode.setItemText(idx_none, tr("live.hw_cpu"))
        self.combo_hw_decode.blockSignals(False)

        self.btn_snap.setText(tr("live.btn_snap"))
        self.btn_record.setText(tr("live.btn_record"))
        self.btn_stop_all.setText(tr("live.btn_stop_all"))
        self.btn_fullscreen.setText(tr("live.btn_fullscreen"))
        self.btn_ptz_toggle.setText(tr("live.btn_ptz"))

        self.ptz_title.setText(tr("live.ptz_title"))
        self.dir_group.setTitle(tr("live.ptz_dir_group"))
        self.opt_group.setTitle(tr("live.ptz_optics_group"))
        self.btn_zin.setText(tr("live.ptz_zoom_in"))
        self.btn_zout.setText(tr("live.ptz_zoom_out"))
        self.btn_fnear.setText(tr("live.ptz_focus_near"))
        self.btn_ffar.setText(tr("live.ptz_focus_far"))
        self.btn_iopen.setText(tr("live.ptz_iris_open"))
        self.btn_iclose.setText(tr("live.ptz_iris_close"))
        self.lbl_zoom.setText(tr("live.ptz_zoom_label"))
        self.lbl_focus.setText(tr("live.ptz_focus_label"))
        self.lbl_iris.setText(tr("live.ptz_iris_label"))
        self.speed_group.setTitle(tr("live.ptz_speed_group"))
        self.lbl_speed_val.setText(tr("live.ptz_speed_val", speed=self.speed_slider.value()))

        for slot_widget in self.video_slots:
            if hasattr(slot_widget, "retranslate_ui"):
                slot_widget.retranslate_ui()

    def _on_record_clicked(self):
        self._on_slot_record_toggle(self.active_slot_id)

    def stop_all_slots(self):
        for i in range(len(self.video_slots)):
            self.player_controller.stop_slot(i)
            self.video_slots[i].clear_stream()
