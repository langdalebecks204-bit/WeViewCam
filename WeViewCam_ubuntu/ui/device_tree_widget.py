# -*- coding: utf-8 -*-
"""
Device & Channel Navigation Tree.
Lists configured devices and their camera channels with quick double-click-to-play support.
"""

import json
import logging
import os
from typing import Optional, List, Set

from PyQt5.QtCore import Qt, pyqtSignal, QSize, QTimer, QThread, QSettings, QMimeData
from PyQt5.QtWidgets import (
    QAbstractItemView, QWidget, QVBoxLayout, QHBoxLayout, QTreeWidget, QTreeWidgetItem,
    QPushButton, QLabel, QMenu, QMessageBox, QDialog, QListWidget,
    QListWidgetItem, QFileDialog, QApplication
)
from PyQt5.QtGui import QIcon, QColor, QBrush, QPixmap, QPainter, QPen, QDrag
from ui.icons import apply_icon
from core.i18n import tr, msg_box_exec

_CHANNEL_MIME_TYPE = "application/x-weviewcam-channel"


class DraggableChannelTree(QTreeWidget):
    """QTreeWidget that serializes channel items as custom MIME data for drag-to-play."""

    def startDrag(self, supportedActions):
        item = self.currentItem()
        if not item:
            return
        data = item.data(0, Qt.UserRole)
        if not data or data.get("type") != "channel":
            return
        payload = json.dumps({
            "device_id": data.get("device_id", ""),
            "channel_no": int(data.get("channel_no", 0)),
            "channel_name": data.get("channel_name", ""),
        }, ensure_ascii=False).encode("utf-8")
        mime = QMimeData()
        mime.setData(_CHANNEL_MIME_TYPE, payload)
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec_(Qt.CopyAction)
from core.base_adapter import DeviceInfo, ChannelInfo, ProtocolType
from core.device_manager import DeviceManager


logger = logging.getLogger("VMS.DeviceTree")

_STATUS_ICONS = {}


def get_status_icon(color_hex: str, size: int = 14) -> QIcon:
    """Create or return cached high-DPI crisp circular status badge icon."""
    key = (color_hex, size)
    if key in _STATUS_ICONS:
        return _STATUS_ICONS[key]

    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)

    # Outer border
    pen = QPen(QColor(color_hex).darker(115))
    pen.setWidthF(1.2)
    painter.setPen(pen)

    # Circle fill
    painter.setBrush(QBrush(QColor(color_hex)))
    painter.drawEllipse(1, 1, size - 2, size - 2)
    painter.end()

    icon = QIcon(pixmap)
    _STATUS_ICONS[key] = icon
    return icon


def icon_online() -> QIcon:
    return get_status_icon("#22C55E", 14)


def icon_offline() -> QIcon:
    return get_status_icon("#EF4444", 14)


def icon_disconnected() -> QIcon:
    return get_status_icon("#64748B", 14)


class DeviceExportDialog(QDialog):
    """Dialog allowing users to selectively choose which devices to export."""

    def __init__(self, devices: List[DeviceInfo], preselected_ids: Optional[List[str]] = None, parent=None):
        super().__init__(parent)
        self.devices = devices
        self.preselected_ids = set(preselected_ids) if preselected_ids is not None else None
        self.export_action: Optional[str] = None  # "file" or "clipboard"

        self.setWindowTitle(tr("devtree.export_dlg_title"))
        self.resize(540, 480)
        self.setStyleSheet("""
            QDialog {
                background-color: #161b22;
                color: #c9d1d9;
            }
            QLabel {
                color: #c9d1d9;
            }
            QListWidget {
                background-color: #0d1117;
                border: 1px solid #30363d;
                border-radius: 6px;
                padding: 4px;
                color: #c9d1d9;
            }
            QListWidget::item {
                padding: 8px 6px;
                border-bottom: 1px solid #21262d;
            }
            QListWidget::item:hover {
                background-color: #21262d;
            }
            QPushButton {
                background-color: #21262d;
                border: 1px solid #30363d;
                border-radius: 6px;
                color: #c9d1d9;
                padding: 6px 12px;
                font-size: 12px;
            }
            QPushButton:hover {
                background-color: #30363d;
                border-color: #8b949e;
            }
            QPushButton#btn_primary {
                background-color: #238636;
                border-color: #2ea043;
                color: #ffffff;
                font-weight: bold;
            }
            QPushButton#btn_primary:hover {
                background-color: #2ea043;
            }
            QPushButton#btn_accent {
                background-color: #1f6feb;
                border-color: #388bfd;
                color: #ffffff;
                font-weight: bold;
            }
            QPushButton#btn_accent:hover {
                background-color: #388bfd;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # Header
        lbl_title = QLabel(tr("devtree.export_dlg_header"))
        lbl_title.setStyleSheet("font-size: 15px; font-weight: bold; color: #58a6ff;")
        layout.addWidget(lbl_title)

        lbl_desc = QLabel(tr("devtree.export_dlg_desc"))
        lbl_desc.setStyleSheet("color: #8b949e; font-size: 12px;")
        layout.addWidget(lbl_desc)

        # Quick actions row
        tools_layout = QHBoxLayout()
        btn_all = QPushButton(tr("devtree.select_all"))
        btn_all.setFixedHeight(28)
        btn_all.clicked.connect(self._select_all)
        tools_layout.addWidget(btn_all)

        btn_none = QPushButton(tr("devtree.select_none"))
        btn_none.setFixedHeight(28)
        btn_none.clicked.connect(self._select_none)
        tools_layout.addWidget(btn_none)

        btn_invert = QPushButton(tr("devtree.select_invert"))
        btn_invert.setFixedHeight(28)
        btn_invert.clicked.connect(self._invert_selection)
        tools_layout.addWidget(btn_invert)

        tools_layout.addStretch()

        self.lbl_count = QLabel("")
        self.lbl_count.setStyleSheet("color: #58a6ff; font-size: 12px; font-weight: bold;")
        tools_layout.addWidget(self.lbl_count)
        layout.addLayout(tools_layout)

        # Device list
        self.list_widget = QListWidget()
        layout.addWidget(self.list_widget)

        for dev in self.devices:
            proto_name = dev.protocol.value if hasattr(dev.protocol, "value") else str(dev.protocol)
            item_text = tr("devtree.export_item_fmt", name=dev.name, ip=dev.ip, port=dev.port, proto=proto_name, count=len(dev.channels))
            item = QListWidgetItem(item_text)
            item.setData(Qt.UserRole, dev.device_id)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)

            # Check state
            if self.preselected_ids is not None:
                is_checked = dev.device_id in self.preselected_ids
            else:
                is_checked = True
            item.setCheckState(Qt.Checked if is_checked else Qt.Unchecked)
            self.list_widget.addItem(item)

        self.list_widget.itemChanged.connect(self._update_count)
        self._update_count()

        # Action buttons
        bottom_layout = QHBoxLayout()
        bottom_layout.setSpacing(10)

        btn_file = QPushButton(tr("devtree.btn_save_json"))
        btn_file.setObjectName("btn_primary")
        btn_file.setFixedHeight(34)
        btn_file.clicked.connect(self._on_export_file)
        bottom_layout.addWidget(btn_file)

        btn_clip = QPushButton(tr("devtree.btn_copy_clip"))
        btn_clip.setObjectName("btn_accent")
        btn_clip.setFixedHeight(34)
        btn_clip.clicked.connect(self._on_export_clipboard)
        bottom_layout.addWidget(btn_clip)

        btn_cancel = QPushButton(tr("common.cancel"))
        btn_cancel.setFixedHeight(34)
        btn_cancel.clicked.connect(self.reject)
        bottom_layout.addWidget(btn_cancel)

        layout.addLayout(bottom_layout)

    def _select_all(self):
        for i in range(self.list_widget.count()):
            self.list_widget.item(i).setCheckState(Qt.Checked)
        self._update_count()

    def _select_none(self):
        for i in range(self.list_widget.count()):
            self.list_widget.item(i).setCheckState(Qt.Unchecked)
        self._update_count()

    def _invert_selection(self):
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            item.setCheckState(Qt.Unchecked if item.checkState() == Qt.Checked else Qt.Checked)
        self._update_count()

    def _update_count(self):
        total = self.list_widget.count()
        selected = len(self.get_selected_device_ids())
        self.lbl_count.setText(tr("devtree.selected_count", selected=selected, total=total))

    def get_selected_device_ids(self) -> List[str]:
        ids = []
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            if item.checkState() == Qt.Checked:
                ids.append(item.data(Qt.UserRole))
        return ids

    def _on_export_file(self):
        if not self.get_selected_device_ids():
            msg_box_exec(self, QMessageBox.Warning, tr("common.info"), tr("devtree.select_one_warn"))
            return
        self.export_action = "file"
        self.accept()

    def _on_export_clipboard(self):
        if not self.get_selected_device_ids():
            msg_box_exec(self, QMessageBox.Warning, tr("common.info"), tr("devtree.select_one_warn"))
            return
        self.export_action = "clipboard"
        self.accept()


class RefreshWorker(QThread):
    finished_signal = pyqtSignal(dict)

    def __init__(self, device_manager: DeviceManager):
        super().__init__()
        self.device_manager = device_manager

    def run(self):
        try:
            results = self.device_manager.refresh_all_devices_status()
            self.finished_signal.emit(results)
        except Exception:
            self.finished_signal.emit({})


class DeviceTreeWidget(QWidget):
    """Sidebar tree view of surveillance devices and camera channels."""

    channel_double_clicked = pyqtSignal(str, int, str)  # device_id, channel_no, channel_name
    device_double_clicked = pyqtSignal(str)              # device_id
    add_device_requested = pyqtSignal()
    edit_device_requested = pyqtSignal(str)              # device_id
    delete_device_requested = pyqtSignal(str)            # device_id

    def __init__(self, device_manager: DeviceManager, parent=None, defer_load: bool = False):
        super().__init__(parent)
        self.device_manager = device_manager
        self._refresh_worker: Optional[RefreshWorker] = None
        self._init_ui(defer_load=defer_load)
        self._init_timer()
        if not defer_load:
            # 启动后延迟 1.2s 在后台异步探测设备最新通道在线状态，避免阻塞首屏渲染
            QTimer.singleShot(1200, self.start_async_refresh)

    def _init_ui(self, defer_load: bool = False):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        # Header bar
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(8, 6, 8, 4)

        self.title_label = QLabel(tr("devtree.title"), self)
        self.title_label.setStyleSheet("font-weight: 600; color: #94A3B8; font-size: 12px;")
        header_layout.addWidget(self.title_label)
        header_layout.addStretch()

        self.btn_add = QPushButton("", self)
        apply_icon(self.btn_add, "plus", "#60A5FA", 15)
        self.btn_add.setProperty("class", "iconBtn")
        self.btn_add.setFixedSize(26, 26)
        self.btn_add.setToolTip(tr("devtree.tip_add"))
        self.btn_add.clicked.connect(self.add_device_requested.emit)
        header_layout.addWidget(self.btn_add)

        self.btn_auto_refresh = QPushButton("", self)
        apply_icon(self.btn_auto_refresh, "clock", "#E2E8F0", 15)
        self.btn_auto_refresh.setProperty("class", "iconBtn")
        self.btn_auto_refresh.setFixedSize(26, 26)
        self.btn_auto_refresh.clicked.connect(self._show_auto_refresh_menu)
        header_layout.addWidget(self.btn_auto_refresh)

        self.btn_export = QPushButton("", self)
        apply_icon(self.btn_export, "upload", "#E2E8F0", 15)
        self.btn_export.setProperty("class", "iconBtn")
        self.btn_export.setFixedSize(26, 26)
        self.btn_export.setToolTip(tr("devtree.tip_export"))
        self.btn_export.clicked.connect(self.on_export_clicked)
        header_layout.addWidget(self.btn_export)

        self.btn_import = QPushButton("", self)
        apply_icon(self.btn_import, "download", "#E2E8F0", 15)
        self.btn_import.setProperty("class", "iconBtn")
        self.btn_import.setFixedSize(26, 26)
        self.btn_import.setToolTip(tr("devtree.tip_import"))
        self.btn_import.clicked.connect(self.on_import_clicked)
        header_layout.addWidget(self.btn_import)

        self.btn_discover = QPushButton("", self)
        apply_icon(self.btn_discover, "search", "#60A5FA", 15)
        self.btn_discover.setProperty("class", "iconBtn")
        self.btn_discover.setFixedSize(26, 26)
        self.btn_discover.setToolTip(tr("devtree.tip_discover"))
        self.btn_discover.clicked.connect(self._open_discovery_dialog)
        header_layout.addWidget(self.btn_discover)

        self.btn_refresh = QPushButton("", self)
        apply_icon(self.btn_refresh, "refresh", "#E2E8F0", 15)
        self.btn_refresh.setProperty("class", "iconBtn")
        self.btn_refresh.setFixedSize(26, 26)
        self.btn_refresh.setToolTip(tr("devtree.tip_refresh"))
        self.btn_refresh.clicked.connect(self.start_async_refresh)
        header_layout.addWidget(self.btn_refresh)

        layout.addLayout(header_layout)

        # Tree Widget
        self.tree = DraggableChannelTree(self)
        self.tree.setHeaderHidden(True)
        self.tree.setAnimated(True)
        self.tree.setIconSize(QSize(14, 14))
        self.tree.setDragEnabled(True)
        self.tree.setDragDropMode(QAbstractItemView.DragOnly)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_context_menu)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.tree.itemExpanded.connect(self._on_item_expanded)
        layout.addWidget(self.tree)

        if defer_load:
            placeholder = QTreeWidgetItem(self.tree, [tr("devtree.loading_placeholder")])
            placeholder.setFlags(Qt.NoItemFlags)
        else:
            self.refresh_devices()

    def _init_timer(self):
        settings = QSettings("WeViewCam", "Client")
        self.auto_refresh_sec = int(settings.value("channel_refresh_interval_sec", 60))
        self._auto_refresh_timer = QTimer(self)
        self._auto_refresh_timer.timeout.connect(self.start_async_refresh)
        self._apply_timer_interval()

    def _apply_timer_interval(self):
        if self.auto_refresh_sec > 0:
            self._auto_refresh_timer.start(self.auto_refresh_sec * 1000)
            tip = tr("devtree.tip_auto_refresh_on", sec=self.auto_refresh_sec)
        else:
            self._auto_refresh_timer.stop()
            tip = tr("devtree.tip_auto_refresh_off")
        self.btn_auto_refresh.setToolTip(tip)

    def set_auto_refresh_interval(self, sec: int):
        self.auto_refresh_sec = sec
        settings = QSettings("WeViewCam", "Client")
        settings.setValue("channel_refresh_interval_sec", sec)
        self._apply_timer_interval()

    def start_async_refresh(self):
        if self._refresh_worker and self._refresh_worker.isRunning():
            return
        apply_icon(self.btn_auto_refresh, "refresh", "#60A5FA", 14)
        self._refresh_worker = RefreshWorker(self.device_manager)
        self._refresh_worker.finished_signal.connect(self._on_async_refresh_finished)
        self._refresh_worker.start()

    def _on_async_refresh_finished(self, results):
        apply_icon(self.btn_auto_refresh, "clock", "#94A3B8", 14)
        self.refresh_devices(keep_expanded=True)

    def _show_auto_refresh_menu(self):
        menu = QMenu(self)

        intervals = [
            (0, tr("devtree.refresh_disabled")),
            (30, tr("devtree.refresh_30s")),
            (60, tr("devtree.refresh_60s")),
            (120, tr("devtree.refresh_120s")),
            (300, tr("devtree.refresh_300s")),
        ]
        for sec, text in intervals:
            prefix = "● " if self.auto_refresh_sec == sec else "○ "
            act = menu.addAction(prefix + text)
            act.triggered.connect(lambda checked=False, s=sec: self.set_auto_refresh_interval(s))

        menu.addSeparator()
        act_now = menu.addAction(tr("devtree.refresh_now"))
        act_now.triggered.connect(self.start_async_refresh)

        menu.exec_(self.btn_auto_refresh.mapToGlobal(self.btn_auto_refresh.rect().bottomLeft()))

    def _open_lan_discovery_dialog(self):
        from ui.device_discovery_dialog import DeviceDiscoveryDialog

        dlg = DeviceDiscoveryDialog(self.device_manager, self)
        dlg.devices_updated.connect(lambda: self.refresh_devices(keep_expanded=True))
        dlg.exec_()

    def refresh_devices(self, expanded_device_id: Optional[str] = None, keep_expanded: bool = False):
        """Populate tree with current devices and channels (collapsed by default)."""
        expanded_ids = set()
        if keep_expanded:
            for i in range(self.tree.topLevelItemCount()):
                item = self.tree.topLevelItem(i)
                data = item.data(0, Qt.UserRole)
                if data and item.isExpanded():
                    expanded_ids.add(data.get("device_id"))
        if expanded_device_id:
            expanded_ids.add(expanded_device_id)

        self.tree.clear()
        devices = self.device_manager.list_devices()

        for dev in devices:
            # Device root item
            dev_item = QTreeWidgetItem(self.tree)
            proto_name = {
                ProtocolType.HIKVISION: tr("proto.hikvision"),
                ProtocolType.DAHUA: tr("proto.dahua"),
                ProtocolType.ONVIF: "ONVIF",
                ProtocolType.CUSTOM_RTSP: "RTSP"
            }.get(dev.protocol, tr("proto.hikvision"))

            dev_item.setIcon(0, icon_online() if dev.is_connected else icon_disconnected())
            ch_summary = ""
            if dev.channels:
                enabled_chs = [c for c in dev.channels if getattr(c, "is_enabled", True)]
                online_cnt = sum(1 for c in enabled_chs if c.is_online)
                ch_summary = tr("devtree.ch_summary", online=online_cnt, total=len(enabled_chs))
            dev_item.setText(0, f"[{proto_name}] {dev.name} ({dev.ip}){ch_summary}")
            dev_item.setData(0, Qt.UserRole, {"type": "device", "device_id": dev.device_id})
            # 默认全部折叠，仅在明确指定或保持状态时展开
            dev_item.setExpanded(dev.device_id in expanded_ids)

            # Channels
            channels = dev.channels
            if not channels and dev.is_connected:
                # If connected but no channels cached, try query
                adapter = self.device_manager.get_adapter(dev.device_id)
                if adapter:
                    channels = adapter.get_channels()
                    dev.channels = channels

            if channels:
                visible_chs = [ch for ch in channels if getattr(ch, "is_enabled", True)]
                if not visible_chs:
                    visible_chs = channels
                logger.info(
                    f"[DeviceTree] 渲染设备 [{dev.name}] (ID:{dev.device_id}): "
                    f"总通道数={len(channels)}, 过滤后可见通道数={len(visible_chs)}"
                )

                for ch in visible_chs:
                    ch_item = QTreeWidgetItem(dev_item)
                    if ch.is_online:
                        ch_item.setIcon(0, icon_online())
                        st_suffix = ""
                        ch_item.setForeground(0, QBrush(QColor("#e6edf3")))
                    else:
                        ch_item.setIcon(0, icon_offline())
                        st_suffix = tr("playback.ch_offline_suffix")
                        ch_item.setForeground(0, QBrush(QColor("#8b949e")))

                    ch_item.setText(0, f"{ch.name} (CH{ch.channel_no}){st_suffix}")
                    ch_item.setData(0, Qt.UserRole, {
                        "type": "channel",
                        "device_id": dev.device_id,
                        "channel_no": ch.channel_no,
                        "channel_name": ch.name,
                        "is_online": ch.is_online
                    })
            else:
                empty_item = QTreeWidgetItem(dev_item)
                empty_item.setIcon(0, icon_disconnected())
                empty_item.setText(0, tr("devtree.double_click_hint"))
                empty_item.setForeground(0, QBrush(QColor("#7d8590")))
                empty_item.setData(0, Qt.UserRole, {"type": "hint", "device_id": dev.device_id})

    def _on_item_expanded(self, item: QTreeWidgetItem):
        data = item.data(0, Qt.UserRole)
        if data and data.get("type") == "device":
            logger.info(f"[DeviceTree] 设备节点展开: {item.text(0)}, 包含子节点数: {item.childCount()}")

    def _on_item_double_clicked(self, item: QTreeWidgetItem, column: int):
        data = item.data(0, Qt.UserRole)
        if not data:
            return

        item_type = data.get("type")
        if item_type == "channel":
            self.channel_double_clicked.emit(
                data["device_id"],
                data["channel_no"],
                data["channel_name"]
            )
        elif item_type in ("device", "hint"):
            # Connect device if needed, expand, and emit device_double_clicked for batch live-view loading
            dev_id = data["device_id"]
            dev = self.device_manager.get_device(dev_id)
            if dev and not dev.is_connected:
                self.device_manager.connect_device(dev_id)
                self.refresh_devices(expanded_device_id=dev_id)
                dev = self.device_manager.get_device(dev_id)
            if dev and (dev.is_connected or dev.channels):
                self.device_double_clicked.emit(dev_id)

    def _show_context_menu(self, pos):
        item = self.tree.itemAt(pos)
        if not item:
            menu = QMenu(self)
            menu.setStyleSheet("QMenu { background-color: #21262d; border: 1px solid #30363d; color: #c9d1d9; }")
            act_add = menu.addAction(tr("devtree.ctx_add"))
            act_add.triggered.connect(self.add_device_requested.emit)
            menu.addSeparator()
            act_import = menu.addAction(tr("devtree.ctx_import"))
            act_import.triggered.connect(self.on_import_clicked)
            act_export = menu.addAction(tr("devtree.ctx_export"))
            act_export.triggered.connect(self.on_export_clicked)
            menu.addSeparator()
            act_refresh = menu.addAction(tr("devtree.ctx_refresh_all"))
            act_refresh.triggered.connect(self.start_async_refresh)
            menu.addSeparator()
            act_timer = menu.addAction(tr("devtree.ctx_timer_settings"))
            act_timer.triggered.connect(self._show_auto_refresh_menu)
            menu.exec_(self.tree.mapToGlobal(pos))
            return

        data = item.data(0, Qt.UserRole)
        if not data:
            return

        item_type = data.get("type")
        device_id = data.get("device_id")

        menu = QMenu(self)
        menu.setStyleSheet("QMenu { background-color: #21262d; border: 1px solid #30363d; color: #c9d1d9; }")

        if item_type == "device":
            dev = self.device_manager.get_device(device_id)
            if dev and dev.is_connected:
                act_conn = menu.addAction(tr("devtree.ctx_disconnect"))
                act_conn.triggered.connect(lambda: self._toggle_connect(device_id, False))
            else:
                act_conn = menu.addAction(tr("devtree.ctx_connect"))
                act_conn.triggered.connect(lambda: self._toggle_connect(device_id, True))

            from ui.icons import svg_icon
            menu.addSeparator()
            act_channels = menu.addAction(svg_icon("monitor", "#CBD5E1", 14), tr("devtree.ctx_channels"))
            act_channels.triggered.connect(lambda: self._open_channel_management(device_id))

            act_export_dev = menu.addAction(svg_icon("upload", "#CBD5E1", 14), tr("devtree.ctx_export_dev"))
            act_export_dev.triggered.connect(lambda: self.on_export_clicked(device_id=device_id))

            menu.addSeparator()
            act_refresh = menu.addAction(svg_icon("refresh", "#CBD5E1", 14), tr("devtree.ctx_refresh_ch"))
            act_refresh.triggered.connect(lambda: self._refresh_device_channels(device_id))

            menu.addSeparator()
            act_edit = menu.addAction(svg_icon("edit", "#CBD5E1", 14), tr("devtree.ctx_edit_dev"))
            act_edit.triggered.connect(lambda: self.edit_device_requested.emit(device_id))

            act_del = menu.addAction(svg_icon("trash", "#F87171", 14), tr("devtree.ctx_del_dev"))
            act_del.triggered.connect(lambda: self._confirm_delete(device_id))

        elif item_type == "channel":
            from ui.icons import svg_icon
            act_play = menu.addAction(svg_icon("play", "#22C55E", 14), tr("devtree.ctx_play_ch"))
            act_play.triggered.connect(lambda: self.channel_double_clicked.emit(
                data["device_id"],
                data["channel_no"],
                data["channel_name"]
            ))

            menu.addSeparator()
            act_rename = menu.addAction(svg_icon("edit", "#CBD5E1", 14), tr("devtree.ctx_rename_ch"))
            act_rename.triggered.connect(lambda: self._rename_channel_prompt(
                data["device_id"],
                data["channel_no"],
                data["channel_name"]
            ))

            act_disable = menu.addAction(svg_icon("x", "#F59E0B", 14), tr("devtree.ctx_disable_ch"))
            act_disable.triggered.connect(lambda: self._disable_channel(
                data["device_id"],
                data["channel_no"],
                data["channel_name"]
            ))

            menu.addSeparator()
            act_manage = menu.addAction(svg_icon("monitor", "#CBD5E1", 14), tr("devtree.ctx_open_ch_mgr"))
            act_manage.triggered.connect(lambda: self._open_channel_management(data["device_id"]))

        menu.exec_(self.tree.mapToGlobal(pos))

    def _open_channel_management(self, device_id: str):
        from ui.channel_management_dialog import ChannelManagementDialog
        dlg = ChannelManagementDialog(self.device_manager, device_id, self)
        dlg.exec_()
        self.refresh_devices()

    def _open_discovery_dialog(self):
        self._open_lan_discovery_dialog()

    def _rename_channel_prompt(self, device_id: str, channel_no: int, current_name: str):
        from PyQt5.QtWidgets import QInputDialog
        new_name, ok = QInputDialog.getText(
            self,
            tr("devtree.rename_ch_title"),
            tr("devtree.rename_ch_prompt", channel_no=channel_no),
            text=current_name
        )
        if ok and new_name.strip():
            self.device_manager.update_channel_name(device_id, channel_no, new_name.strip())
            self.refresh_devices()

    def _disable_channel(self, device_id: str, channel_no: int, channel_name: str):
        reply = msg_box_exec(
            self,
            QMessageBox.Question,
            tr("devtree.disable_ch_title"),
            tr("devtree.disable_ch_msg", channel_name=channel_name, channel_no=channel_no),
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            self.device_manager.set_channel_enabled(device_id, channel_no, False)
            self.refresh_devices()

    def _refresh_device_channels(self, device_id: str):
        dev = self.device_manager.get_device(device_id)
        if not dev:
            return
        if not dev.is_connected:
            self.device_manager.connect_device(device_id, force_refresh=True)
        else:
            adapter = self.device_manager.get_adapter(device_id)
            if adapter:
                probed = adapter.get_channels()
                dev.channels = self.device_manager._merge_channels_preserving_custom(dev.channels, probed)
                self.device_manager.save_devices()
        self.refresh_devices()

    def _toggle_connect(self, device_id: str, connect: bool):
        if connect:
            self.device_manager.connect_device(device_id)
        else:
            self.device_manager.disconnect_device(device_id)
        self.refresh_devices()

    def _confirm_delete(self, device_id: str):
        dev = self.device_manager.get_device(device_id)
        name = dev.name if dev else device_id
        reply = msg_box_exec(
            self,
            QMessageBox.Question,
            tr("devtree.delete_confirm_title"),
            tr("devtree.delete_confirm_msg", name=name),
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            self.delete_device_requested.emit(device_id)
            self.refresh_devices()

    def on_export_clicked(self, device_id: Optional[str] = None):
        """Handle export devices action, supporting selective device export."""
        devices = self.device_manager.list_devices()
        if not devices:
            msg_box_exec(self, QMessageBox.Information, tr("common.info"), tr("devtree.no_devices_to_export"))
            return

        preselected = [device_id] if device_id else None
        dlg = DeviceExportDialog(devices, preselected_ids=preselected, parent=self)
        if dlg.exec_() != QDialog.Accepted or not dlg.export_action:
            return

        selected_ids = dlg.get_selected_device_ids()
        if not selected_ids:
            return

        if dlg.export_action == "clipboard":
            import json
            data = self.device_manager.get_devices_export_data(selected_ids)
            json_str = json.dumps(data, ensure_ascii=False, indent=2)
            QApplication.clipboard().setText(json_str)
            msg_box_exec(
                self,
                QMessageBox.Information,
                tr("devtree.copy_success_title"),
                tr("devtree.copy_success_msg", count=len(selected_ids)),
            )
            return

        # Export to file
        default_name = "weviewcam_devices_backup.xlsx"
        if len(selected_ids) == 1:
            dev = self.device_manager.get_device(selected_ids[0])
            if dev and dev.name:
                safe_name = "".join(c for c in dev.name if c.isalnum() or c in ("-", "_", " ")).strip()
                if safe_name:
                    default_name = f"weviewcam_backup_{safe_name}.xlsx"

        file_path, selected_filter = QFileDialog.getSaveFileName(
            self,
            tr("devtree.export_save_title"),
            default_name,
            tr("devtree.export_file_filter"),
        )
        if not file_path:
            return

        success = self.device_manager.export_devices(file_path, device_ids=selected_ids)
        if success:
            msg_box_exec(
                self,
                QMessageBox.Information,
                tr("devtree.export_success_title"),
                tr("devtree.export_success_msg", count=len(selected_ids), path=file_path),
            )
        else:
            msg_box_exec(self, QMessageBox.Critical, tr("devtree.export_fail_title"), tr("devtree.export_fail_msg"))

    def on_download_template_clicked(self):
        """Allow users to download standard Excel/CSV batch import templates."""
        from core.device_excel_helper import DeviceExcelHelper
        default_path = "weviewcam_import_template.xlsx"
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            tr("devtree.template_save_title"),
            default_path,
            tr("devtree.template_file_filter"),
        )
        if not file_path:
            return

        ext = os.path.splitext(file_path)[1].lower()
        if ext == ".csv":
            ok = DeviceExcelHelper.generate_template_csv(file_path)
        else:
            ok = DeviceExcelHelper.generate_template_excel(file_path)

        if ok:
            msg_box_exec(
                self,
                QMessageBox.Information,
                tr("devtree.template_success_title"),
                tr("devtree.template_success_msg", path=file_path),
            )
        else:
            msg_box_exec(self, QMessageBox.Warning, tr("devtree.template_fail_title"), tr("devtree.template_fail_msg"))

    def _ask_import_mode(self, prompt_text: str) -> Optional[bool]:
        """Prompt user to choose merge vs overwrite import mode. Returns None if cancelled."""
        msg_box = QMessageBox(self)
        msg_box.setWindowTitle(tr("devtree.import_mode_title"))
        msg_box.setText(prompt_text)
        msg_box.setInformativeText(tr("devtree.import_mode_info"))
        btn_merge = msg_box.addButton(tr("devtree.import_mode_merge"), QMessageBox.ActionRole)
        btn_overwrite = msg_box.addButton(tr("devtree.import_mode_overwrite"), QMessageBox.DestructiveRole)
        btn_cancel = msg_box.addButton(tr("common.cancel"), QMessageBox.RejectRole)
        msg_box.setDefaultButton(btn_merge)

        msg_box.exec_()
        clicked = msg_box.clickedButton()
        if clicked == btn_cancel or clicked is None:
            return None
        return clicked == btn_overwrite

    def on_import_clicked(self):
        """Handle import devices action."""
        from PyQt5.QtWidgets import QFileDialog, QMenu
        menu = QMenu(self)
        menu.setStyleSheet("QMenu { background-color: #21262d; border: 1px solid #30363d; color: #c9d1d9; }")
        act_file = menu.addAction(tr("devtree.import_menu_file"))
        act_clip = menu.addAction(tr("devtree.import_menu_clip"))
        act_template = menu.addAction(tr("devtree.import_menu_template"))
        chosen = menu.exec_(self.btn_import.mapToGlobal(self.btn_import.rect().bottomLeft()))
        if not chosen:
            return

        if chosen == act_template:
            self.on_download_template_clicked()
            return

        if chosen == act_clip:
            self.on_paste_import_clicked()
            return

        file_path, _ = QFileDialog.getOpenFileName(
            self,
            tr("devtree.import_open_title"),
            "",
            tr("devtree.import_open_filter"),
        )
        if not file_path:
            return

        is_overwrite = self._ask_import_mode(tr("devtree.import_mode_file_prompt"))
        if is_overwrite is None:
            return

        success, message, count = self.device_manager.import_devices(file_path, overwrite=is_overwrite)
        if success:
            self.refresh_devices()
            msg_box_exec(self, QMessageBox.Information, tr("devtree.import_done_title"), tr("devtree.import_done_msg", message=message))
        else:
            msg_box_exec(self, QMessageBox.Warning, tr("devtree.import_warn_title"), message)

    def on_paste_import_clicked(self):
        """Import configuration directly from clipboard."""
        from PyQt5.QtWidgets import QApplication, QInputDialog
        clipboard = QApplication.clipboard()
        text = clipboard.text().strip()
        if not text:
            text, ok = QInputDialog.getMultiLineText(
                self,
                tr("devtree.paste_import_title"),
                tr("devtree.paste_import_prompt"),
                ""
            )
            if not ok or not text.strip():
                return
            text = text.strip()

        is_overwrite = self._ask_import_mode(tr("devtree.import_mode_clip_prompt"))
        if is_overwrite is None:
            return

        success, message, count = self.device_manager.import_devices_from_text(text, overwrite=is_overwrite)
        if success:
            self.refresh_devices()
            msg_box_exec(self, QMessageBox.Information, tr("devtree.import_done_title"), tr("devtree.import_done_msg", message=message))
        else:
            msg_box_exec(self, QMessageBox.Warning, tr("devtree.import_warn_title"), message)

    def retranslate_ui(self):
        """Update device tree header, tooltips, and tree items on live language switch."""
        self.title_label.setText(tr("devtree.title"))
        self.btn_add.setToolTip(tr("devtree.tip_add"))
        self.btn_export.setToolTip(tr("devtree.tip_export"))
        self.btn_import.setToolTip(tr("devtree.tip_import"))
        self.btn_discover.setToolTip(tr("devtree.tip_discover"))
        self.btn_refresh.setToolTip(tr("devtree.tip_refresh"))
        self._apply_timer_interval()
        self.refresh_devices(keep_expanded=True)

