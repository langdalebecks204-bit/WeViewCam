# -*- coding: utf-8 -*-
"""
Recording Playback Widget.
Provides search by device/channel/date, recorded file list, interactive 24h timeline and playback control.
"""

import sys
import time as py_time
from datetime import datetime, date, time as dt_time, timedelta
from typing import List, Optional
from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
    QPushButton, QDateEdit, QTreeWidget, QTreeWidgetItem,
    QHeaderView, QSplitter, QSlider, QFrame, QMessageBox, QFileDialog,
    QApplication
)
from ui.video_widget import VideoWidget
from ui.timeline_bar import TimelineBar
from ui.icons import apply_icon
from core.player_controller import PlayerController
from core.device_manager import DeviceManager
from core.base_adapter import RecordSegment, PlaybackCommand
from core.logger import get_logger
from core.i18n import tr, msg_box_exec
from ui.device_tree_widget import icon_online, icon_offline, icon_disconnected

logger = get_logger("PlaybackWidget")


class PlaybackWidget(QWidget):
    """Historical video playback view with date search, list and 24h timeline scrubbing."""

    def __init__(self, player_controller: PlayerController, device_manager: DeviceManager, parent=None):
        super().__init__(parent)
        self.player_controller = player_controller
        self.device_manager = device_manager

        self.playback_slot_id = 99  # Dedicated slot id for playback session
        self.current_records: List[RecordSegment] = []
        self.is_playing = False
        self.is_paused = False
        self.current_speed_mult = 1.0
        self._is_switching = False

        self._init_ui()
        self._init_timer()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(4, 4, 4, 4)
        main_layout.setSpacing(4)

        # Main horizontal splitter: Left query panel + Right video & timeline
        splitter = QSplitter(Qt.Horizontal, self)

        self.splitter = splitter

        # 1. Left Query & File List Panel
        self.left_panel = QFrame(splitter)
        left_panel = self.left_panel
        left_panel.setObjectName("playbackLeftPanel")
        self.left_panel.setMinimumWidth(260)
        self.left_panel.setMaximumWidth(320)
        self.left_panel.setStyleSheet("QFrame#playbackLeftPanel { background-color: #131C2E; border-right: 1px solid #1E293B; }")
        left_layout = QVBoxLayout(self.left_panel)
        left_layout.setContentsMargins(10, 10, 10, 10)
        left_layout.setSpacing(8)

        self.left_title = QLabel(tr("playback.left_title"), left_panel)
        self.left_title.setStyleSheet("color: #60A5FA; font-weight: bold; font-size: 14px;")
        left_layout.addWidget(self.left_title)

        # Device selector
        self.lbl_select_dev = QLabel(tr("playback.select_device"), left_panel)
        left_layout.addWidget(self.lbl_select_dev)
        self.combo_device = QComboBox(left_panel)
        self.combo_device.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo_device.setMinimumContentsLength(12)
        self.combo_device.currentIndexChanged.connect(self._on_device_changed)
        left_layout.addWidget(self.combo_device)

        # Channel selector
        self.lbl_select_ch = QLabel(tr("playback.select_channel"), left_panel)
        left_layout.addWidget(self.lbl_select_ch)
        self.combo_channel = QComboBox(left_panel)
        self.combo_channel.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo_channel.setMinimumContentsLength(12)
        left_layout.addWidget(self.combo_channel)

        # Date picker
        self.lbl_search_date = QLabel(tr("playback.search_date"), left_panel)
        left_layout.addWidget(self.lbl_search_date)
        self.date_picker = QDateEdit(left_panel)
        self.date_picker.setCalendarPopup(True)
        self.date_picker.setDate(date.today())
        left_layout.addWidget(self.date_picker)

        # Search button
        self.btn_search = QPushButton(tr("playback.btn_search"), left_panel)
        apply_icon(self.btn_search, "search", "#FFFFFF", 14)
        self.btn_search.setProperty("class", "primaryBtn")
        self.btn_search.setMinimumHeight(30)
        self.btn_search.clicked.connect(self.search_records)
        left_layout.addWidget(self.btn_search)

        left_layout.addSpacing(6)
        self.lbl_record_list = QLabel(tr("playback.record_list_label"), left_panel)
        left_layout.addWidget(self.lbl_record_list)

        # Records Tree (Flat multi-column table view, 100% crash-free on Python 3.12)
        self.record_table = QTreeWidget(left_panel)
        self.record_table.setColumnCount(3)
        self.record_table.setHeaderLabels([
            tr("playback.col_start"),
            tr("playback.col_end"),
            tr("playback.col_size"),
        ])
        self.record_table.setRootIsDecorated(False)
        self.record_table.setAllColumnsShowFocus(True)
        self.record_table.header().setSectionResizeMode(QHeaderView.Stretch)
        self.record_table.itemDoubleClicked.connect(self._on_table_row_double_clicked)
        left_layout.addWidget(self.record_table, 1)

        splitter.addWidget(left_panel)

        # 2. Right Video & Timeline Area
        right_panel = QWidget(splitter)
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(4)

        # Video Viewport
        self.video_slot = VideoWidget(slot_id=self.playback_slot_id, parent=right_panel)
        self.video_slot.title_label.setText(tr("playback.video_window_title"))
        self.video_slot.status_label.setText(tr("playback.video_idle"))
        self.video_slot.double_clicked.connect(self._toggle_fullscreen_playback)
        self.video_slot.resized.connect(
            lambda sid: QTimer.singleShot(80, lambda: self.player_controller.refresh_slot(sid, win_id=self.video_slot.get_win_id()))
        )
        right_layout.addWidget(self.video_slot, 1)

        # Timeline Zoom Bar
        zoom_bar = QHBoxLayout()
        zoom_bar.setContentsMargins(6, 0, 6, 0)
        self.lbl_zoom = QLabel(tr("playback.zoom_label"), right_panel)
        self.lbl_zoom.setStyleSheet("color: #94A3B8; font-size: 12px;")
        zoom_bar.addWidget(self.lbl_zoom)

        self._zoom_buttons = []
        for key, hours in [("playback.zoom_24h", 24.0), ("playback.zoom_12h", 12.0), ("playback.zoom_4h", 4.0), ("playback.zoom_1h", 1.0)]:
            btn = QPushButton(tr(key), right_panel)
            btn.setFixedSize(62, 24)
            btn.setStyleSheet("font-size: 11px; padding: 0 4px;")
            btn.clicked.connect(lambda _, h=hours: self.timeline.set_zoom_duration(h))
            self._zoom_buttons.append((btn, key))
            zoom_bar.addWidget(btn)

        zoom_bar.addStretch()
        self.lbl_time_display = QLabel(tr("playback.current_time", time="00:00:00"), right_panel)
        self.lbl_time_display.setStyleSheet("color: #60A5FA; font-weight: 700; font-size: 13px; font-family: 'JetBrains Mono', 'Consolas', monospace;")
        zoom_bar.addWidget(self.lbl_time_display)

        right_layout.addLayout(zoom_bar)

        # 24-hour interactive timeline
        self.timeline = TimelineBar(right_panel)
        self.timeline.time_selected.connect(self._on_timeline_time_selected)
        right_layout.addWidget(self.timeline)

        # Playback Control Bar
        ctrl_bar = QFrame(right_panel)
        ctrl_bar.setObjectName("playbackCtrlBar")
        ctrl_bar.setStyleSheet("QFrame#playbackCtrlBar { background-color: #131C2E; border: 1px solid #1E293B; border-radius: 8px; padding: 4px; }")
        ctrl_layout = QHBoxLayout(ctrl_bar)
        ctrl_layout.setContentsMargins(8, 4, 8, 4)
        ctrl_layout.setSpacing(10)

        self.btn_play = QPushButton(tr("playback.btn_play"), ctrl_bar)
        apply_icon(self.btn_play, "play", "#FFFFFF", 14)
        self.btn_play.setMinimumWidth(76)
        self.btn_play.setStyleSheet("background-color: #3B82F6; color: #FFFFFF; border: 1px solid #3B82F6; font-weight: 600;")
        self.btn_play.clicked.connect(self._toggle_play_pause)
        ctrl_layout.addWidget(self.btn_play)

        self.btn_stop = QPushButton(tr("playback.btn_stop"), ctrl_bar)
        apply_icon(self.btn_stop, "square", "#F87171", 13)
        self.btn_stop.setProperty("class", "dangerBtn")
        self.btn_stop.clicked.connect(self.stop_playback)
        ctrl_layout.addWidget(self.btn_stop)

        self.btn_slow = QPushButton(tr("playback.btn_slow"), ctrl_bar)
        self.btn_slow.clicked.connect(self._slow_down)
        ctrl_layout.addWidget(self.btn_slow)

        self.btn_normal = QPushButton("1x", ctrl_bar)
        self.btn_normal.clicked.connect(self._normal_speed)
        ctrl_layout.addWidget(self.btn_normal)

        self.btn_fast = QPushButton(tr("playback.btn_fast"), ctrl_bar)
        self.btn_fast.clicked.connect(self._speed_up)
        ctrl_layout.addWidget(self.btn_fast)

        self.btn_step = QPushButton(tr("playback.btn_step"), ctrl_bar)
        apply_icon(self.btn_step, "skip-forward", "#CBD5E1", 14)
        self.btn_step.clicked.connect(self._step_frame)
        ctrl_layout.addWidget(self.btn_step)

        ctrl_layout.addSpacing(12)

        # Progress slider
        self.slider_pos = QSlider(Qt.Horizontal, ctrl_bar)
        self.slider_pos.setRange(0, 100)
        self.slider_pos.sliderMoved.connect(self._on_slider_moved)
        ctrl_layout.addWidget(self.slider_pos, 1)

        self.lbl_speed = QLabel(tr("playback.speed_label", speed="1"), ctrl_bar)
        self.lbl_speed.setStyleSheet("color: #60A5FA; font-weight: 600; font-family: 'JetBrains Mono', 'Consolas', monospace;")
        ctrl_layout.addWidget(self.lbl_speed)

        # Snapshot & download
        self.btn_snap = QPushButton(tr("playback.btn_snap"), ctrl_bar)
        apply_icon(self.btn_snap, "camera", "#CBD5E1", 14)
        self.btn_snap.clicked.connect(self._snapshot)
        ctrl_layout.addWidget(self.btn_snap)

        # Fullscreen toggle button
        self.btn_fullscreen = QPushButton(tr("playback.btn_fullscreen"), ctrl_bar)
        apply_icon(self.btn_fullscreen, "maximize", "#CBD5E1", 14)
        self.btn_fullscreen.clicked.connect(self._toggle_fullscreen_playback)
        ctrl_layout.addWidget(self.btn_fullscreen)

        right_layout.addWidget(ctrl_bar)
        splitter.addWidget(right_panel)

        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        main_layout.addWidget(splitter)

        self.refresh_devices_combo()

    def _init_timer(self):
        """Timer to tick playback time and update slider."""
        self.play_timer = QTimer(self)
        self.play_timer.setInterval(1000)
        self.play_timer.timeout.connect(self._on_timer_tick)

    def refresh_devices_combo(self):
        """Update device dropdown from DeviceManager."""
        self.combo_device.clear()
        devices = self.device_manager.list_devices()
        for dev in devices:
            icon = icon_online() if dev.is_connected else icon_disconnected()
            self.combo_device.addItem(icon, f"{dev.name} ({dev.ip})", dev.device_id)

    def _on_device_changed(self, index: int):
        self.combo_channel.clear()
        dev_id = self.combo_device.currentData()
        if not dev_id:
            return

        dev = self.device_manager.get_device(dev_id)
        if not dev:
            return

        channels = dev.channels
        if not channels:
            adapter = self.device_manager.get_adapter(dev_id)
            if adapter:
                channels = adapter.get_channels()
                dev.channels = channels

        for ch in channels:
            icon = icon_online() if ch.is_online else icon_offline()
            st_suffix = "" if ch.is_online else tr("playback.ch_offline_suffix")
            self.combo_channel.addItem(icon, f"{ch.name} (CH{ch.channel_no}){st_suffix}", ch.channel_no)

    def search_records(self):
        """Execute record search for selected channel and date."""
        dev_id = self.combo_device.currentData()
        ch_no = self.combo_channel.currentData()
        if not dev_id or ch_no is None:
            msg_box_exec(self, QMessageBox.Warning, tr("common.info"), tr("playback.select_device_channel_warn"))
            return

        target_date = self.date_picker.date().toPyDate()
        start_time = datetime.combine(target_date, dt_time(0, 0, 0))
        end_time = datetime.combine(target_date, dt_time(23, 59, 59))

        adapter = self.device_manager.get_adapter(dev_id)
        if not adapter:
            return

        self.btn_search.setEnabled(False)
        self.btn_search.setText(tr("playback.searching"))

        records = adapter.find_records(ch_no, start_time, end_time)

        self.btn_search.setEnabled(True)
        self.btn_search.setText(tr("playback.btn_search"))

        self.current_records = records
        self.timeline.set_date(target_date)
        self.timeline.set_records(records)

        # Fill tree table
        self.record_table.clear()
        for row, r in enumerate(records):
            s_str = r.start_time.strftime("%H:%M:%S")
            e_str = r.end_time.strftime("%H:%M:%S")
            size_mb = f"{r.file_size / (1024 * 1024):.1f}"

            item = QTreeWidgetItem([s_str, e_str, size_mb])
            self.record_table.addTopLevelItem(item)

        if not records:
            msg_box_exec(self, QMessageBox.Information, tr("common.info"), tr("playback.no_records_found", date=target_date))

    def _on_table_row_double_clicked(self, item: QTreeWidgetItem, column: int = 0):
        row = self.record_table.indexOfTopLevelItem(item)
        if 0 <= row < len(self.current_records):
            seg = self.current_records[row]
            logger.info(f"[PlaybackWidget] 用户双击录像列表第 {row} 行: {seg.start_time} 至 {seg.end_time}, 文件={seg.file_name}")
            if sys.stdout and hasattr(sys.stdout, "flush"):
                sys.stdout.flush()
            self.start_playback_at(seg.start_time, seg.end_time)

    def _on_timeline_time_selected(self, target_dt: datetime):
        self.lbl_time_display.setText(tr("playback.current_time", time=target_dt.strftime("%H:%M:%S")))
        logger.info(f"[PlaybackWidget] 用户在时间轴上点击选择时间: {target_dt}")
        if sys.stdout and hasattr(sys.stdout, "flush"):
            sys.stdout.flush()
        self.start_playback_at(target_dt)

    def start_playback_at(self, target_time: datetime, target_end_time: Optional[datetime] = None):
        """Start playback at specific time with re-entrance and crash prevention."""
        if getattr(self, "_is_switching", False):
            logger.warning("[PlaybackWidget] 正在切换回放中，忽略快速重复点击")
            return
        self._is_switching = True
        try:
            self.play_timer.stop()
            # 严格确保“先退旧线程与注销旧会话，再启新回放”
            if self.is_playing:
                try:
                    self.player_controller.stop_slot(self.playback_slot_id)
                    self.is_playing = False
                    self.is_paused = False
                except Exception as stop_err:
                    logger.debug(f"[PlaybackWidget] 预先停止旧回放槽位: {stop_err}")
                # 释放缓冲区平滑等待，给底层网络与 X11 线程平稳销毁时间 (对齐快速切片测试的稳定性)
                QApplication.processEvents()
                py_time.sleep(0.15)

            dev_id = self.combo_device.currentData()
            ch_no = self.combo_channel.currentData()
            ch_name = self.combo_channel.currentText()
            if not dev_id or ch_no is None:
                logger.warning("[PlaybackWidget] 未选择设备或通道，无法启动回放")
                return

            end_time = target_end_time if target_end_time is not None else datetime.combine(target_time.date(), dt_time(23, 59, 59))
            win_id = self.video_slot.get_win_id()
            logger.info(
                f"[PlaybackWidget] 发起回放: dev_id={dev_id}, 通道={ch_no}({ch_name}), "
                f"win_id={win_id}, 时间范围=[{target_time} 至 {end_time}]"
            )
            if sys.stdout and hasattr(sys.stdout, "flush"):
                sys.stdout.flush()

            ok = self.player_controller.start_playback(
                slot_id=self.playback_slot_id,
                device_id=dev_id,
                channel_no=ch_no,
                start_time=target_time,
                end_time=end_time,
                win_id=win_id,
                channel_name=ch_name
            )
            logger.info(f"[PlaybackWidget] player_controller.start_playback 执行结果: {ok}")
            if sys.stdout and hasattr(sys.stdout, "flush"):
                sys.stdout.flush()

            if ok:
                self.is_playing = True
                self.is_paused = False
                self.btn_play.setText(tr("playback.btn_pause"))
                apply_icon(self.btn_play, "pause", "#FFFFFF", 14)
                self.btn_play.setStyleSheet("background-color: #D97706; color: #FFFFFF; border: 1px solid #F59E0B; font-weight: 600;")
                self.video_slot.set_stream_info(ch_name, tr("playback.status_playing", time=target_time.strftime("%H:%M:%S")))
                self.timeline.set_current_time(target_time)
                self.play_timer.start()
            else:
                self.video_slot.set_stream_info(ch_name, tr("playback.status_failed"))
        except Exception as e:
            logger.error(f"[PlaybackWidget] start_playback_at 发生异常: {e}", exc_info=True)
            if sys.stdout and hasattr(sys.stdout, "flush"):
                sys.stdout.flush()
        finally:
            self._is_switching = False

    def _toggle_play_pause(self):
        if not self.is_playing:
            # Try start from timeline current time
            logger.info(f"[PlaybackWidget] 点击播放按钮，从时间轴当前时间启动: {self.timeline._current_time}")
            if sys.stdout and hasattr(sys.stdout, "flush"):
                sys.stdout.flush()
            self.start_playback_at(self.timeline._current_time)
            return

        if self.is_paused:
            # Resume
            self.player_controller.control_playback(self.playback_slot_id, PlaybackCommand.RESTART)
            self.is_paused = False
            self.btn_play.setText(tr("playback.btn_pause"))
            apply_icon(self.btn_play, "pause", "#FFFFFF", 14)
            self.btn_play.setStyleSheet("background-color: #D97706; color: #FFFFFF; border: 1px solid #F59E0B; font-weight: 600;")
            self.play_timer.start()
        else:
            # Pause
            self.player_controller.control_playback(self.playback_slot_id, PlaybackCommand.PAUSE)
            self.is_paused = True
            self.btn_play.setText(tr("playback.btn_resume"))
            apply_icon(self.btn_play, "play", "#FFFFFF", 14)
            self.btn_play.setStyleSheet("background-color: #3B82F6; color: #FFFFFF; border: 1px solid #3B82F6; font-weight: 600;")
            self.play_timer.stop()

    def stop_playback(self):
        self.player_controller.stop_slot(self.playback_slot_id)
        self.video_slot.clear_stream()
        self.is_playing = False
        self.is_paused = False
        self.btn_play.setText(tr("playback.btn_play"))
        apply_icon(self.btn_play, "play", "#FFFFFF", 14)
        self.btn_play.setStyleSheet("background-color: #3B82F6; color: #FFFFFF; border: 1px solid #3B82F6; font-weight: 600;")
        self.play_timer.stop()
        self.slider_pos.setValue(0)

    def _speed_up(self):
        if not self.is_playing:
            return
        self.player_controller.control_playback(self.playback_slot_id, PlaybackCommand.FAST)
        self.current_speed_mult = min(16.0, self.current_speed_mult * 2)
        self.lbl_speed.setText(tr("playback.speed_label", speed=f"{self.current_speed_mult:g}"))

    def _slow_down(self):
        if not self.is_playing:
            return
        self.player_controller.control_playback(self.playback_slot_id, PlaybackCommand.SLOW)
        self.current_speed_mult = max(0.125, self.current_speed_mult / 2)
        self.lbl_speed.setText(tr("playback.speed_label", speed=f"{self.current_speed_mult:g}"))

    def _normal_speed(self):
        if not self.is_playing:
            return
        self.player_controller.control_playback(self.playback_slot_id, PlaybackCommand.NORMAL)
        self.current_speed_mult = 1.0
        self.lbl_speed.setText(tr("playback.speed_label", speed="1"))

    def _step_frame(self):
        if not self.is_playing:
            return
        self.player_controller.control_playback(self.playback_slot_id, PlaybackCommand.STEP_FRAME)

    def _on_slider_moved(self, pos: int):
        if self.is_playing:
            self.player_controller.control_playback(self.playback_slot_id, PlaybackCommand.SET_POS, pos)

    def _on_timer_tick(self):
        if self.is_playing and not self.is_paused:
            # Advance playback needle by current speed
            next_time = self.timeline._current_time + timedelta(seconds=1 * self.current_speed_mult)
            self.timeline.set_current_time(next_time)
            self.lbl_time_display.setText(tr("playback.current_time", time=next_time.strftime("%H:%M:%S")))

            # Query real pos from SDK
            pos = self.player_controller.get_playback_pos(self.playback_slot_id)
            if pos > 0:
                self.slider_pos.setValue(pos)

            # Query playback FPS & bitrate for bottom OSD
            fps, bitrate_kbps = self.player_controller.get_slot_stats(self.playback_slot_id)
            self.video_slot.set_stream_stats(fps, bitrate_kbps)

    def _snapshot(self):
        now_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_name = f"playback_snap_{now_str}.jpg"
        save_path, _ = QFileDialog.getSaveFileName(self, tr("playback.save_snap_dialog"), default_name, "JPEG Images (*.jpg)")
        if save_path:
            ok = self.player_controller.capture_slot(self.playback_slot_id, save_path)
            if ok:
                msg_box_exec(self, QMessageBox.Information, tr("live.snap_success_title"), tr("playback.snap_success_msg", path=save_path))
            else:
                msg_box_exec(self, QMessageBox.Warning, tr("live.snap_fail_title"), tr("playback.snap_fail_msg"))

    def _toggle_fullscreen_playback(self):
        """Toggle fullscreen mode for playback video slot."""
        self.is_fullscreen = not getattr(self, "is_fullscreen", False)
        self.left_panel.setVisible(not self.is_fullscreen)
        if hasattr(self, "btn_fullscreen"):
            self.btn_fullscreen.setText(tr("playback.btn_restore") if self.is_fullscreen else tr("playback.btn_fullscreen"))
            apply_icon(self.btn_fullscreen, "minimize" if self.is_fullscreen else "maximize", "#CBD5E1", 14)

        def _reopen_or_refresh():
            w_id = self.video_slot.get_win_id()
            if self.is_playing:
                cur_t = self.timeline._current_time
                self.player_controller.reopen_playback(self.playback_slot_id, current_time=cur_t, win_id=w_id)
            else:
                self.player_controller.refresh_slot(self.playback_slot_id, win_id=w_id)

        QTimer.singleShot(80, _reopen_or_refresh)

    def retranslate_ui(self):
        """Update playback panel labels and controls on live language switch."""
        self.left_title.setText(tr("playback.left_title"))
        self.lbl_select_dev.setText(tr("playback.select_device"))
        self.lbl_select_ch.setText(tr("playback.select_channel"))
        self.lbl_search_date.setText(tr("playback.search_date"))
        self.btn_search.setText(tr("playback.btn_search"))
        self.lbl_record_list.setText(tr("playback.record_list_label"))
        self.record_table.setHeaderLabels([
            tr("playback.col_start"),
            tr("playback.col_end"),
            tr("playback.col_size"),
        ])
        if not self.is_playing:
            self.video_slot.title_label.setText(tr("playback.video_window_title"))
            self.video_slot.status_label.setText(tr("playback.video_idle"))
        self.lbl_zoom.setText(tr("playback.zoom_label"))
        for btn, key in self._zoom_buttons:
            btn.setText(tr(key))
        t_str = self.timeline._current_time.strftime("%H:%M:%S")
        self.lbl_time_display.setText(tr("playback.current_time", time=t_str))
        if not self.is_playing:
            self.btn_play.setText(tr("playback.btn_play"))
        elif self.is_paused:
            self.btn_play.setText(tr("playback.btn_resume"))
        else:
            self.btn_play.setText(tr("playback.btn_pause"))
        self.btn_stop.setText(tr("playback.btn_stop"))
        self.btn_slow.setText(tr("playback.btn_slow"))
        self.btn_fast.setText(tr("playback.btn_fast"))
        self.btn_step.setText(tr("playback.btn_step"))
        self.lbl_speed.setText(tr("playback.speed_label", speed=f"{self.current_speed_mult:g}"))
        self.btn_snap.setText(tr("playback.btn_snap"))
        self.btn_fullscreen.setText(
            tr("playback.btn_restore") if getattr(self, "is_fullscreen", False) else tr("playback.btn_fullscreen")
        )

