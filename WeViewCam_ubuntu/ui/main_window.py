# -*- coding: utf-8 -*-
"""
Main Application Window.
Surveillance Operations Center Shell: Top Navigation, Central Multi-View Stack, Status Bar.
"""

import os
import sys
from datetime import datetime
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QIcon, QPixmap, QKeySequence
from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QStackedWidget, QPushButton, QLabel, QFrame,
    QSplitter, QStatusBar, QMessageBox, QShortcut, QApplication, QComboBox
)
from core import __version__
from core.i18n import tr, set_language, get_language_mode, get_language_signal
from core.device_manager import DeviceManager
from core.player_controller import PlayerController
from core.system_monitor import SystemMonitor, format_metrics_text
from ui.device_tree_widget import DeviceTreeWidget
from ui.device_dialog import DeviceDialog
from ui.live_view_widget import LiveViewWidget
from ui.styles import DARK_THEME_QSS
from core.logger import get_logger

logger = get_logger("MainWindow")


class MainWindow(QMainWindow):
    """Main Surveillance Operations Center Window."""

    def __init__(self):
        super().__init__()
        self._platform_name = "Windows x64" if sys.platform.startswith("win") else "Linux x86_64"
        self.setWindowTitle(tr("main.window_title", version=__version__, platform=self._platform_name))
        self.resize(1280, 800)
        self.setMinimumSize(960, 600)

        # Set Window Icon
        search_dirs = []
        if getattr(sys, "frozen", False):
            if hasattr(sys, "_MEIPASS"):
                search_dirs.append(sys._MEIPASS)
            search_dirs.append(os.path.dirname(sys.executable))
        search_dirs.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

        self._icon_path = None
        for d in search_dirs:
            for fname in ["icon.png", "icon.ico", "图标.jpg"]:
                cand = os.path.join(d, fname)
                if os.path.exists(cand):
                    self._icon_path = cand
                    break
            if self._icon_path:
                break

        if self._icon_path and os.path.exists(self._icon_path):
            self.setWindowIcon(QIcon(self._icon_path))

        # Core controllers (defer device loading until after main window is visible)
        self.device_manager = DeviceManager(auto_load=False)
        self.player_controller = PlayerController(self.device_manager)
        self.system_monitor = SystemMonitor(interval_sec=2.0)
        self.device_manager.register_before_disconnect_callback(self._on_before_device_disconnect)

        self._pre_fullscreen_maximized = False
        self._is_video_fullscreen = False
        self._init_ui()
        self._init_fullscreen_overlay_and_shortcuts()
        self._init_clock_timer()
        get_language_signal().connect(self.retranslate_ui)
        QTimer.singleShot(30, self._post_show_init)

    def _init_ui(self):
        # Apply dark theme
        self.setStyleSheet(DARK_THEME_QSS)

        central_widget = QWidget(self)
        self.setCentralWidget(central_widget)

        root_layout = QVBoxLayout(central_widget)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # 1. Top Navigation Bar
        top_bar = QFrame(self)
        top_bar.setObjectName("topNavBar")
        self.top_bar = top_bar
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(12, 0, 16, 0)
        top_layout.setSpacing(10)

        # Logo Icon & Title
        if hasattr(self, "_icon_path") and os.path.exists(self._icon_path):
            icon_label = QLabel(top_bar)
            pix = QPixmap(self._icon_path).scaled(28, 28, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            icon_label.setPixmap(pix)
            top_layout.addWidget(icon_label)

        logo = QLabel(f"WeViewCam v{__version__}", top_bar)
        logo.setObjectName("appLogo")
        top_layout.addWidget(logo)

        top_layout.addSpacing(24)

        # Nav Switcher Buttons
        from ui.icons import apply_icon, svg_icon
        self.btn_nav_live = QPushButton(tr("main.nav_live"), top_bar)
        apply_icon(self.btn_nav_live, "video", "#60A5FA", 15)
        self.btn_nav_live.setProperty("class", "navBtn")
        self.btn_nav_live.setCheckable(True)
        self.btn_nav_live.setChecked(True)
        self.btn_nav_live.clicked.connect(lambda: self.switch_view(0))
        top_layout.addWidget(self.btn_nav_live)

        self.btn_nav_playback = QPushButton(tr("main.nav_playback"), top_bar)
        apply_icon(self.btn_nav_playback, "history", "#94A3B8", 15)
        self.btn_nav_playback.setProperty("class", "navBtn")
        self.btn_nav_playback.setCheckable(True)
        self.btn_nav_playback.clicked.connect(lambda: self.switch_view(1))
        top_layout.addWidget(self.btn_nav_playback)

        top_layout.addStretch()

        # Language Switcher (Auto / zh_CN / en_US)
        self.combo_lang = QComboBox(top_bar)
        self.combo_lang.setToolTip(tr("main.lang_tooltip"))
        globe_icon = svg_icon("globe", "#60A5FA", 14)
        self.combo_lang.addItem(globe_icon, tr("common.lang_auto"), "auto")
        self.combo_lang.addItem(globe_icon, tr("common.lang_zh"), "zh_CN")
        self.combo_lang.addItem(globe_icon, tr("common.lang_en"), "en_US")
        cur_mode = get_language_mode()
        idx_mode = self.combo_lang.findData(cur_mode)
        if idx_mode >= 0:
            self.combo_lang.setCurrentIndex(idx_mode)
        self.combo_lang.setStyleSheet("""
            QComboBox {
                background-color: #1A253D;
                color: #CBD5E1;
                border: 1px solid #334155;
                border-radius: 6px;
                padding: 3px 10px;
                font-size: 12px;
                min-width: 118px;
            }
            QComboBox:hover { border-color: #60A5FA; }
            QComboBox::drop-down { border: none; width: 18px; }
        """)
        self.combo_lang.currentIndexChanged.connect(self._on_language_combo_changed)
        top_layout.addWidget(self.combo_lang)

        top_layout.addSpacing(12)

        # Clock
        self.lbl_clock = QLabel("", top_bar)
        self.lbl_clock.setStyleSheet("color: #94A3B8; font-size: 12px; font-family: 'JetBrains Mono', 'Consolas', monospace;")
        top_layout.addWidget(self.lbl_clock)

        root_layout.addWidget(top_bar)

        # 2. Main Stacked Pages
        self.stacked_widget = QStackedWidget(self)

        # Page 0: Live View (Left Device Tree + Right Multi-screen Grid)
        page_live = QWidget(self.stacked_widget)
        page_live_layout = QHBoxLayout(page_live)
        page_live_layout.setContentsMargins(0, 0, 0, 0)
        page_live_layout.setSpacing(0)

        live_splitter = QSplitter(Qt.Horizontal, page_live)

        # Left Tree (defer rendering until after window is shown)
        self.device_tree = DeviceTreeWidget(self.device_manager, live_splitter, defer_load=True)
        self.device_tree.setMinimumWidth(220)
        self.device_tree.setMaximumWidth(320)
        self.device_tree.channel_double_clicked.connect(self._on_channel_double_clicked)
        self.device_tree.device_double_clicked.connect(self._on_device_double_clicked)
        self.device_tree.add_device_requested.connect(self._show_add_device_dialog)
        self.device_tree.edit_device_requested.connect(self._show_edit_device_dialog)
        self.device_tree.delete_device_requested.connect(self._on_delete_device)
        live_splitter.addWidget(self.device_tree)

        # Right Live View
        self.live_view = LiveViewWidget(self.player_controller, live_splitter)
        self.live_view.fullscreen_requested.connect(self.toggle_video_fullscreen)
        live_splitter.addWidget(self.live_view)

        live_splitter.setStretchFactor(0, 0)
        live_splitter.setStretchFactor(1, 1)
        page_live_layout.addWidget(live_splitter)

        self.stacked_widget.addWidget(page_live)

        # Page 1: Playback (created lazily on switch_view(1) or post-show init)
        self.playback_placeholder = QWidget(self.stacked_widget)
        self.playback_view = None
        self.stacked_widget.addWidget(self.playback_placeholder)

        root_layout.addWidget(self.stacked_widget, 1)

        # 3. Status Bar
        self.status_bar = QStatusBar(self)
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage(tr("main.status_ready"))

        self.lbl_sys_perf = QLabel(tr("main.sys_perf_init"), self.status_bar)
        self.lbl_sys_perf.setStyleSheet(
            "color: #94A3B8; font-size: 12px; font-family: 'JetBrains Mono', 'Consolas', monospace; padding: 0 8px;"
        )
        self.status_bar.addPermanentWidget(self.lbl_sys_perf)

    def _init_clock_timer(self):
        self.clock_timer = QTimer(self)
        self.clock_timer.setInterval(1000)
        self.clock_timer.timeout.connect(self._update_clock)
        self.clock_timer.start()
        self._update_clock()

    def _post_show_init(self):
        """Load devices and render device tree after the main window is visible."""
        try:
            self.device_manager.load_devices()
            self.device_tree.refresh_devices()
            QTimer.singleShot(400, self.device_tree.start_async_refresh)
        except Exception as e:
            logger.error(f"延迟加载设备列表失败: {e}")
        try:
            self.system_monitor.start()
        except Exception as e:
            logger.debug(f"启动系统性能监控异常: {e}")
        QTimer.singleShot(100, self._ensure_playback_view)

    def _ensure_playback_view(self):
        """Lazily construct PlaybackWidget after first paint."""
        if getattr(self, "playback_view", None) is None:
            from ui.playback_widget import PlaybackWidget
            self.playback_view = PlaybackWidget(self.player_controller, self.device_manager, self.stacked_widget)
            idx = self.stacked_widget.indexOf(self.playback_placeholder)
            if idx >= 0:
                self.stacked_widget.removeWidget(self.playback_placeholder)
                self.playback_placeholder.deleteLater()
                self.stacked_widget.insertWidget(idx, self.playback_view)

    def _update_clock(self):
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.lbl_clock.setText(now_str)
        if hasattr(self, "lbl_sys_perf") and hasattr(self, "system_monitor"):
            metrics = self.system_monitor.get_latest_metrics()
            active = self.player_controller.get_active_stream_count()
            self.lbl_sys_perf.setText(format_metrics_text(metrics, active))
            high_load = metrics.cpu_percent >= 85.0 or (metrics.gpu_decode_percent or 0.0) >= 90.0
            color = "#F59E0B" if high_load else "#94A3B8"
            self.lbl_sys_perf.setStyleSheet(
                f"color: {color}; font-size: 12px; font-family: 'JetBrains Mono', 'Consolas', monospace; padding: 0 8px;"
            )

    def switch_view(self, index: int):
        """Switch between Live View (0) and Playback View (1)."""
        if index == 1:
            self._ensure_playback_view()
        self.stacked_widget.setCurrentIndex(index)
        self.btn_nav_live.setChecked(index == 0)
        self.btn_nav_playback.setChecked(index == 1)

        if index == 1 and self.playback_view is not None:
            self.playback_view.refresh_devices_combo()

    def _on_before_device_disconnect(self, device_id: str):
        """Stop all live/playback streams bound to device_id before SDK logout/reconnect."""
        stopped_ids = self.player_controller.stop_device_slots(device_id)
        if hasattr(self, "live_view") and self.live_view is not None:
            for sid in stopped_ids:
                if 0 <= sid < len(self.live_view.video_slots):
                    self.live_view.video_slots[sid].clear_stream()

    def _on_channel_double_clicked(self, device_id: str, channel_no: int, channel_name: str):
        """Play channel in active slot."""
        self.switch_view(0)
        self.live_view.play_channel_in_slot(device_id, channel_no, channel_name)
        self.status_bar.showMessage(tr("main.status_play_requested", channel_name=channel_name, channel_no=channel_no), 3000)

    def _on_device_double_clicked(self, device_id: str):
        """Batch-load enabled channels of the double-clicked device up to current split count."""
        self.switch_view(0)
        dev = self.device_manager.get_device(device_id)
        if not dev:
            return
        if not dev.channels:
            self.status_bar.showMessage(tr("main.status_device_no_channels", name=dev.name), 3000)
            return
        loaded = self.live_view.play_device_channels(device_id, dev.channels)
        if loaded > 0:
            self.status_bar.showMessage(
                tr("main.status_device_batch_loaded", name=dev.name, loaded=loaded, layout=self.live_view.current_layout_count),
                4000,
            )
        else:
            self.status_bar.showMessage(tr("main.status_device_no_enabled_channels", name=dev.name), 3000)

    def _show_add_device_dialog(self):
        dlg = DeviceDialog(self.device_manager, parent=self)
        if dlg.exec_():
            self.device_tree.refresh_devices()
            if getattr(self, "playback_view", None) is not None:
                self.playback_view.refresh_devices_combo()
            self.status_bar.showMessage(tr("main.status_device_added"), 3000)

    def _show_edit_device_dialog(self, device_id: str):
        dev = self.device_manager.get_device(device_id)
        if not dev:
            return
        dlg = DeviceDialog(self.device_manager, device_info=dev, parent=self)
        if dlg.exec_():
            self.device_tree.refresh_devices()
            if getattr(self, "playback_view", None) is not None:
                self.playback_view.refresh_devices_combo()
            self.status_bar.showMessage(tr("main.status_device_updated", name=dev.name), 3000)

    def _on_delete_device(self, device_id: str):
        self.device_manager.remove_device(device_id)
        self.device_tree.refresh_devices()
        if getattr(self, "playback_view", None) is not None:
            self.playback_view.refresh_devices_combo()
        self.status_bar.showMessage(tr("main.status_device_deleted"), 3000)

    def _init_fullscreen_overlay_and_shortcuts(self):
        """Initialize global F11/Esc shortcuts and floating exit-fullscreen button."""
        self._shortcut_f11 = QShortcut(QKeySequence(Qt.Key_F11), self)
        self._shortcut_f11.setContext(Qt.WindowShortcut)
        self._shortcut_f11.activated.connect(self.toggle_video_fullscreen)

        self._shortcut_esc = QShortcut(QKeySequence(Qt.Key_Escape), self)
        self._shortcut_esc.setContext(Qt.WindowShortcut)
        self._shortcut_esc.activated.connect(self.exit_video_fullscreen)

        self._exit_fs_btn = QPushButton(tr("main.exit_fullscreen"))
        self._exit_fs_btn.setWindowFlags(
            Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
        )
        self._exit_fs_btn.setStyleSheet("""
            QPushButton {
                background-color: rgba(15, 23, 42, 210);
                color: #f8fafc;
                border: 1px solid #475569;
                border-radius: 6px;
                padding: 6px 14px;
                font-size: 12px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: rgba(220, 38, 38, 230);
                border-color: #f87171;
            }
        """)
        self._exit_fs_btn.adjustSize()
        self._exit_fs_btn.clicked.connect(self.exit_video_fullscreen)
        self._exit_fs_btn.hide()

    def _position_exit_fs_button(self):
        if not hasattr(self, "_exit_fs_btn"):
            return
        screen = self.screen() if hasattr(self, "screen") and self.screen() else QApplication.primaryScreen()
        if screen:
            geo = screen.geometry()
            self._exit_fs_btn.adjustSize()
            x = geo.right() - self._exit_fs_btn.width() - 20
            y = geo.top() + 16
            self._exit_fs_btn.move(x, y)

    def toggle_video_fullscreen(self):
        """Toggle true OS fullscreen mode for the video surveillance viewport."""
        self.set_video_fullscreen(not self._is_video_fullscreen)

    def exit_video_fullscreen(self):
        """Exit true OS fullscreen mode if currently active."""
        if self._is_video_fullscreen or self.isFullScreen():
            self.set_video_fullscreen(False)

    def set_video_fullscreen(self, enabled: bool):
        """Enter or exit true OS fullscreen mode, hiding/restoring all chrome."""
        if enabled == self._is_video_fullscreen and self.isFullScreen() == enabled:
            return

        if enabled:
            self._pre_fullscreen_maximized = self.isMaximized()
            self._is_video_fullscreen = True
            self.top_bar.setVisible(False)
            self.status_bar.setVisible(False)
            self.device_tree.setVisible(False)
            self.live_view.set_fullscreen_mode(True)
            if getattr(self, "playback_view", None) is not None and hasattr(self.playback_view, "left_panel"):
                self.playback_view.left_panel.setVisible(False)
            self.showFullScreen()
            QTimer.singleShot(50, self._show_exit_fs_btn)
        else:
            self._is_video_fullscreen = False
            if hasattr(self, "_exit_fs_btn"):
                self._exit_fs_btn.hide()
            self.top_bar.setVisible(True)
            self.status_bar.setVisible(True)
            self.device_tree.setVisible(True)
            self.live_view.set_fullscreen_mode(False)
            if getattr(self, "playback_view", None) is not None and hasattr(self.playback_view, "left_panel"):
                self.playback_view.left_panel.setVisible(not getattr(self.playback_view, "is_fullscreen", False))
            if self._pre_fullscreen_maximized:
                self.showMaximized()
            else:
                self.showNormal()

    def _show_exit_fs_btn(self):
        if self._is_video_fullscreen and hasattr(self, "_exit_fs_btn"):
            self._position_exit_fs_button()
            self._exit_fs_btn.show()
            self._exit_fs_btn.raise_()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_F11:
            self.toggle_video_fullscreen()
            event.accept()
            return
        elif event.key() == Qt.Key_Escape:
            if self._is_video_fullscreen or self.isFullScreen():
                self.exit_video_fullscreen()
                event.accept()
                return
        super().keyPressEvent(event)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == event.WindowStateChange:
            QTimer.singleShot(120, self._on_window_state_changed)

    def _on_window_state_changed(self):
        """Called when main window is maximized, restored or set to full screen."""
        if hasattr(self, "live_view"):
            self.live_view._refresh_active_slots(self.live_view.current_layout_count)
            if self.live_view.is_single_maximized:
                self.live_view._reopen_slot_if_playing(self.live_view.active_slot_id)

    def _on_language_combo_changed(self, index: int):
        mode = self.combo_lang.itemData(index)
        if mode:
            set_language(mode, persist=True)

    def retranslate_ui(self, _lang: str = ""):
        """Retranslate MainWindow and all child views immediately on language change."""
        self.setWindowTitle(tr("main.window_title", version=__version__, platform=self._platform_name))
        self.btn_nav_live.setText(tr("main.nav_live"))
        self.btn_nav_playback.setText(tr("main.nav_playback"))

        if hasattr(self, "combo_lang"):
            self.combo_lang.blockSignals(True)
            self.combo_lang.setToolTip(tr("main.lang_tooltip"))
            auto_idx = self.combo_lang.findData("auto")
            if auto_idx >= 0:
                self.combo_lang.setItemText(auto_idx, tr("common.lang_auto"))
            self.combo_lang.blockSignals(False)

        if hasattr(self, "_exit_fs_btn"):
            self._exit_fs_btn.setText(tr("main.exit_fullscreen"))
            self._position_exit_fs_button()

        self.status_bar.showMessage(tr("main.status_ready"))
        self._update_clock()

        for child in (getattr(self, "device_tree", None), getattr(self, "live_view", None), getattr(self, "playback_view", None)):
            if child is not None and hasattr(child, "retranslate_ui"):
                try:
                    child.retranslate_ui()
                except Exception as e:
                    logger.debug(f"retranslate_ui child error: {e}")

    def closeEvent(self, event):
        """Clean up on window close."""
        if hasattr(self, "_exit_fs_btn"):
            self._exit_fs_btn.hide()
            self._exit_fs_btn.close()
        logger.info("应用程序正在退出，清理流资源...")
        try:
            self.system_monitor.stop()
        except Exception:
            pass
        self.player_controller.stop_all()
        try:
            from adapters.hikvision.driver import HCNetSDKLibrary
            HCNetSDKLibrary.get_instance().cleanup()
        except Exception:
            pass
        try:
            from adapters.dahua.driver import DahuaSDKLibrary
            DahuaSDKLibrary.get_instance().cleanup()
        except Exception:
            pass
        event.accept()
