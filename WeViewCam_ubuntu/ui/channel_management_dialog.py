# -*- coding: utf-8 -*-
"""
Channel Management Modal Dialog for Ubuntu VMS.
Supports custom channel naming, individual channel enabling/disabling, adding custom channels, and batch operations.
"""

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTreeWidget, QTreeWidgetItem, QHeaderView, QCheckBox, QInputDialog,
    QMessageBox, QSpinBox, QLineEdit, QFormLayout
)
from PyQt5.QtGui import QColor, QFont
from core.base_adapter import DeviceInfo, ChannelInfo
from core.device_manager import DeviceManager
from core.i18n import tr, msg_box_exec


class AddChannelDialog(QDialog):
    """Sub-dialog for manually adding a channel to NVR / DVR / RTSP device."""

    def __init__(self, device_id: str, default_channel_no: int, parent=None):
        super().__init__(parent)
        self.device_id = device_id
        self.setWindowTitle(tr("chmgr.add_dlg_title"))
        self.setFixedSize(380, 220)
        self.setModal(True)
        self._init_ui(default_channel_no)

    def _init_ui(self, default_no: int):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)

        self.spin_no = QSpinBox(self)
        self.spin_no.setRange(1, 256)
        self.spin_no.setValue(default_no)
        form.addRow(tr("chmgr.label_ch_no"), self.spin_no)

        self.edit_name = QLineEdit(self)
        self.edit_name.setPlaceholderText(tr("chmgr.ch_name_placeholder"))
        self.edit_name.setText(tr("chmgr.default_ch_name", num=default_no))
        form.addRow(tr("chmgr.label_ch_name"), self.edit_name)

        self.check_ptz = QCheckBox(tr("chmgr.check_ptz"), self)
        form.addRow("", self.check_ptz)

        layout.addLayout(form)
        layout.addStretch()

        btn_box = QHBoxLayout()
        btn_cancel = QPushButton(tr("common.cancel"), self)
        btn_cancel.clicked.connect(self.reject)
        btn_box.addWidget(btn_cancel)

        btn_ok = QPushButton(tr("chmgr.btn_confirm_add"), self)
        btn_ok.setStyleSheet("background-color: #0e78ff; color: white; font-weight: bold;")
        btn_ok.clicked.connect(self.accept)
        btn_box.addWidget(btn_ok)

        layout.addLayout(btn_box)

    def get_result(self):
        return self.spin_no.value(), self.edit_name.text().strip(), self.check_ptz.isChecked()


class ChannelManagementDialog(QDialog):
    """Modal dialog for managing camera channels of a surveillance device."""

    def __init__(self, device_manager: DeviceManager, device_id: str, parent=None):
        super().__init__(parent)
        self.device_manager = device_manager
        self.device_id = device_id
        self.dev = self.device_manager.get_device(device_id)

        title = tr("chmgr.title", name=self.dev.name if self.dev else device_id)
        self.setWindowTitle(title)
        self.setMinimumSize(780, 500)
        self.resize(840, 540)
        self.setModal(True)

        self._init_ui()
        self._load_channels()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        # Header bar
        header_box = QHBoxLayout()
        self.lbl_title = QLabel(tr("chmgr.header_list", ip=self.dev.ip, port=self.dev.port) if self.dev else "", self)
        self.lbl_title.setStyleSheet("font-size: 14px; font-weight: bold; color: #58a6ff;")
        header_box.addWidget(self.lbl_title)

        header_box.addStretch()

        self.lbl_summary = QLabel("", self)
        self.lbl_summary.setStyleSheet("color: #8b949e; font-size: 13px;")
        header_box.addWidget(self.lbl_summary)

        layout.addLayout(header_box)

        # Action bar
        from ui.icons import apply_icon
        act_box = QHBoxLayout()
        act_box.setSpacing(8)

        self.btn_add = QPushButton(tr("chmgr.btn_add"), self)
        apply_icon(self.btn_add, "plus", "#FFFFFF", 14)
        self.btn_add.setStyleSheet("background-color: #15803D; color: #FFFFFF; border: 1px solid #22C55E; font-weight: 600;")
        self.btn_add.clicked.connect(self._on_add_channel)
        act_box.addWidget(self.btn_add)

        self.btn_enable_all = QPushButton(tr("chmgr.btn_enable_all"), self)
        apply_icon(self.btn_enable_all, "check", "#CBD5E1", 14)
        self.btn_enable_all.clicked.connect(lambda: self._on_batch_toggle(True))
        act_box.addWidget(self.btn_enable_all)

        self.btn_enable_online = QPushButton(tr("chmgr.btn_enable_online"), self)
        apply_icon(self.btn_enable_online, "check-circle", "#22C55E", 14)
        self.btn_enable_online.setToolTip(tr("chmgr.tip_enable_online"))
        self.btn_enable_online.clicked.connect(self._on_enable_online_only)
        act_box.addWidget(self.btn_enable_online)

        self.btn_disable_all = QPushButton(tr("chmgr.btn_disable_all"), self)
        apply_icon(self.btn_disable_all, "x", "#F87171", 14)
        self.btn_disable_all.clicked.connect(lambda: self._on_batch_toggle(False))
        act_box.addWidget(self.btn_disable_all)

        act_box.addStretch()

        layout.addLayout(act_box)

        # Channels Tree (Flat Table View, Python 3.12 100% 杜绝 SIGSEGV)
        self.table = QTreeWidget(self)
        self.table.setColumnCount(6)
        self.table.setHeaderLabels([
            tr("chmgr.col_ch_no"),
            tr("chmgr.col_name"),
            tr("chmgr.col_online"),
            "PTZ",
            tr("chmgr.col_enabled"),
            tr("chmgr.col_action"),
        ])
        self.table.setRootIsDecorated(False)
        self.table.setAllColumnsShowFocus(True)
        self.table.setAlternatingRowColors(True)
        self.table.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.header().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.header().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.header().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.header().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table.header().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.table.setStyleSheet(
            "QTreeWidget { background-color: #0F172A; alternate-background-color: #131C2E; "
            "border: 1px solid #1E293B; border-radius: 8px; } "
            "QTreeWidget::item { padding: 0px 6px; height: 38px; } "
            "QHeaderView::section { background-color: #131C2E; color: #94A3B8; border: 1px solid #1E293B; padding: 6px 8px; font-weight: 600; }"
        )
        # 兼容性代理：提供 rowCount 方法供上层和测试无缝调用
        self.table.rowCount = lambda: self.table.topLevelItemCount()
        layout.addWidget(self.table)

        # Footer
        footer_box = QHBoxLayout()
        tip_lbl = QLabel(tr("chmgr.footer_tip"), self)
        tip_lbl.setStyleSheet("color: #8b949e; font-size: 12px;")
        footer_box.addWidget(tip_lbl)
        footer_box.addStretch()

        btn_close = QPushButton(tr("chmgr.btn_done_close"), self)
        btn_close.setProperty("class", "primaryBtn")
        btn_close.setStyleSheet("background-color: #1f6feb; color: white; font-weight: bold; min-width: 100px;")
        btn_close.clicked.connect(self.accept)
        footer_box.addWidget(btn_close)

        layout.addLayout(footer_box)

    def _load_channels(self):
        """Populate the channels table with current device channels."""
        self.dev = self.device_manager.get_device(self.device_id)
        if not self.dev:
            return

        channels = list(self.dev.channels)
        channels.sort(key=lambda c: c.channel_no)

        enabled_cnt = sum(1 for c in channels if getattr(c, "is_enabled", True))
        self.lbl_summary.setText(tr("chmgr.summary", total=len(channels), enabled=enabled_cnt))

        self.table.clear()
        for row, ch in enumerate(channels):
            is_online = getattr(ch, "is_online", True)
            is_ptz = getattr(ch, "is_ptz", False)
            item = QTreeWidgetItem([
                f"CH {ch.channel_no}",
                ch.name,
                tr("chmgr.status_online") if is_online else tr("chmgr.status_offline"),
                tr("chmgr.type_ptz") if is_ptz else tr("chmgr.type_bullet"),
                "",
                ""
            ])
            item.setTextAlignment(0, Qt.AlignCenter)
            item.setTextAlignment(1, Qt.AlignLeft | Qt.AlignVCenter)
            item.setTextAlignment(2, Qt.AlignCenter)
            item.setTextAlignment(3, Qt.AlignCenter)
            item.setForeground(2, QColor("#22C55E" if is_online else "#64748B"))
            item.setForeground(3, QColor("#60A5FA" if is_ptz else "#CBD5E1"))
            from PyQt5.QtCore import QSize
            item.setSizeHint(0, QSize(0, 38))

            self.table.addTopLevelItem(item)

            # 4. Enabled checkbox
            chk_widget = QWidget()
            chk_widget.setFixedHeight(38)
            chk_layout = QHBoxLayout(chk_widget)
            chk_layout.setContentsMargins(6, 0, 6, 0)
            chk_layout.setAlignment(Qt.AlignCenter)
            chk = QCheckBox(chk_widget)
            is_en = getattr(ch, "is_enabled", True)
            chk.setChecked(is_en)
            chk.setToolTip(tr("chmgr.tip_toggle_ch"))
            chk.toggled.connect(lambda checked, c_no=ch.channel_no: self._on_toggle_enabled(c_no, checked))
            chk_layout.addWidget(chk)
            self.table.setItemWidget(item, 4, chk_widget)

            # 5. Operations
            op_widget = QWidget()
            op_widget.setFixedHeight(38)
            op_layout = QHBoxLayout(op_widget)
            op_layout.setContentsMargins(6, 0, 6, 0)
            op_layout.setSpacing(6)
            op_layout.setAlignment(Qt.AlignVCenter)

            from ui.icons import apply_icon
            btn_rename = QPushButton(tr("chmgr.btn_rename"), op_widget)
            apply_icon(btn_rename, "edit", "#CBD5E1", 13)
            btn_rename.setFixedHeight(26)
            btn_rename.setMinimumWidth(78)
            btn_rename.setStyleSheet("font-size: 12px; padding: 2px 10px;")
            btn_rename.clicked.connect(lambda _, c_no=ch.channel_no, old_n=ch.name: self._on_rename_channel(c_no, old_n))
            op_layout.addWidget(btn_rename)

            btn_del = QPushButton(tr("chmgr.btn_delete"), op_widget)
            apply_icon(btn_del, "trash", "#F87171", 13)
            btn_del.setFixedHeight(26)
            btn_del.setMinimumWidth(70)
            btn_del.setStyleSheet("font-size: 12px; padding: 2px 10px; color: #F87171;")
            btn_del.clicked.connect(lambda _, c_no=ch.channel_no, c_name=ch.name: self._on_delete_channel(c_no, c_name))
            op_layout.addWidget(btn_del)

            self.table.setItemWidget(item, 5, op_widget)

    def _on_rename_channel(self, channel_no: int, old_name: str):
        new_name, ok = QInputDialog.getText(
            self,
            tr("devtree.rename_ch_title"),
            tr("devtree.rename_ch_prompt", channel_no=channel_no),
            text=old_name
        )
        if ok and new_name.strip():
            self.device_manager.update_channel_name(self.device_id, channel_no, new_name.strip())
            self._load_channels()

    def _on_toggle_enabled(self, channel_no: int, enabled: bool):
        self.device_manager.set_channel_enabled(self.device_id, channel_no, enabled)
        # Refresh summary counter
        dev = self.device_manager.get_device(self.device_id)
        if dev:
            enabled_cnt = sum(1 for c in dev.channels if getattr(c, "is_enabled", True))
            self.lbl_summary.setText(tr("chmgr.summary", total=len(dev.channels), enabled=enabled_cnt))

    def _on_batch_toggle(self, enabled: bool):
        self.device_manager.batch_set_channels_enabled(self.device_id, enabled)
        self._load_channels()

    def _on_enable_online_only(self):
        dev = self.device_manager.get_device(self.device_id)
        if not dev:
            return
        for ch in dev.channels:
            extra = getattr(ch, "extra", None) or {}
            if getattr(ch, "is_online", True) and not extra.get("unattached", False):
                self.device_manager.set_channel_enabled(self.device_id, ch.channel_no, True)
        self._load_channels()

    def _on_add_channel(self):
        next_no = 1
        if self.dev and self.dev.channels:
            next_no = max(c.channel_no for c in self.dev.channels) + 1

        dlg = AddChannelDialog(self.device_id, next_no, self)
        if dlg.exec_() == QDialog.Accepted:
            c_no, c_name, is_ptz = dlg.get_result()
            self.device_manager.add_custom_channel(self.device_id, c_no, c_name, is_ptz=is_ptz)
            self._load_channels()

    def _on_delete_channel(self, channel_no: int, channel_name: str):
        reply = msg_box_exec(
            self,
            "question",
            tr("chmgr.delete_ch_title"),
            tr("chmgr.delete_ch_msg", channel_name=channel_name, channel_no=channel_no),
            QMessageBox.Yes | QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            self.device_manager.delete_channel(self.device_id, channel_no)
            self._load_channels()
