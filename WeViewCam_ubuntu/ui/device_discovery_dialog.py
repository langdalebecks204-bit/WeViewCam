# -*- coding: utf-8 -*-
"""
Desktop LAN Device Discovery, Activation, Batch IP Config, Factory Reset, and One-Click NVR Provisioning Dialog.
"""

import csv
import json
import uuid
from typing import List

from PyQt5.QtCore import QSize, Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.base_adapter import DeviceInfo, ProtocolType
from core.device_discovery import (
    DiscoveredDevice,
    activate_device,
    allocate_sequential_ips,
    discover_all,
    factory_reset_device,
    list_local_ipv4_nics,
    modify_device_ip,
)
from core.nvr_channel_provision import provision_cameras_to_nvr, provision_to_nvr_direct


class _ScanWorker(QThread):
    log_signal = pyqtSignal(str)
    finished_devices = pyqtSignal(list)

    def __init__(self, nic_ips=None, parent=None):
        super().__init__(parent)
        self.nic_ips = nic_ips

    def run(self):
        devices = discover_all(timeout=2.5, nic_ips=self.nic_ips, log_cb=self.log_signal.emit)
        self.finished_devices.emit(devices)


class DeviceDiscoveryDialog(QDialog):
    devices_updated = pyqtSignal()

    def __init__(self, device_manager, parent=None):
        super().__init__(parent)
        self.device_manager = device_manager
        self._devices: List[DiscoveredDevice] = []
        self._scan_worker = None
        self.setWindowTitle("局域网设备发现、激活、改 IP 与 NVR 挂载 (测试中)")
        self.resize(1320, 740)
        self._init_ui()
        self._refresh_nics()

    def _init_ui(self):
        layout = QVBoxLayout(self)

        # Top toolbar
        top = QHBoxLayout()
        top.addWidget(QLabel("绑定网卡:"))
        self.combo_nic = QComboBox()
        self.combo_nic.setMinimumWidth(190)
        top.addWidget(self.combo_nic)

        from ui.icons import apply_icon
        btn_nic_refresh = QPushButton(" 刷新网卡")
        apply_icon(btn_nic_refresh, "refresh", "#CBD5E1", 14)
        btn_nic_refresh.clicked.connect(self._refresh_nics)
        top.addWidget(btn_nic_refresh)

        self.btn_scan = QPushButton(" 一键扫描 (SADP / 大华 / ONVIF)")
        apply_icon(self.btn_scan, "search", "#FFFFFF", 14)
        self.btn_scan.setProperty("class", "primaryBtn")
        self.btn_scan.clicked.connect(self._start_scan)
        top.addWidget(self.btn_scan)

        self.chk_unactivated_only = QCheckBox("仅看未激活")
        self.chk_unactivated_only.stateChanged.connect(self._refresh_table)
        top.addWidget(self.chk_unactivated_only)

        btn_sel_all = QPushButton("全选")
        btn_sel_all.clicked.connect(lambda: self._set_all_checked(True))
        top.addWidget(btn_sel_all)

        btn_sel_none = QPushButton("清空")
        btn_sel_none.clicked.connect(lambda: self._set_all_checked(False))
        top.addWidget(btn_sel_none)

        btn_export = QPushButton(" 导出")
        apply_icon(btn_export, "save", "#CBD5E1", 14)
        btn_export.clicked.connect(self._export_devices)
        top.addWidget(btn_export)
        layout.addLayout(top)

        self.lbl_status = QLabel("提示：有线直连相机时建议在【绑定网卡】选择对应网口，可避免虚拟网卡/Wi-Fi 抢占组播。")
        self.lbl_status.setStyleSheet("color: #94A3B8; font-size: 12px;")
        layout.addWidget(self.lbl_status)

        note = QLabel("备注：本功能（局域网扫描、激活、改 IP、恢复出厂与挂载 NVR）目前仍在测试中，不保证所有品牌/型号或复杂网络环境均可用，如遇问题请反馈作者。")
        note.setStyleSheet("color: #F59E0B; font-size: 12px; font-weight: 600;")
        note.setWordWrap(True)
        layout.addWidget(note)

        # Left-Right Splitter: Left = Device Table, Right = Settings & Logs
        splitter = QSplitter(Qt.Horizontal, self)

        # Left: Device Table
        left_widget = QWidget(splitter)
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 4, 0)
        self.table = QTreeWidget(self)
        self.table.setColumnCount(9)
        self.table.setHeaderLabels(
            ["选择", "来源/协议", "IP:端口", "子网掩码", "网关", "型号", "MAC", "状态", "操作"]
        )
        self.table.setRootIsDecorated(False)
        self.table.setItemsExpandable(False)
        self.table.setAllColumnsShowFocus(True)
        self.table.setUniformRowHeights(True)
        header = self.table.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        header.setSectionResizeMode(1, QHeaderView.Interactive)
        header.setSectionResizeMode(2, QHeaderView.Interactive)
        header.setSectionResizeMode(3, QHeaderView.Interactive)
        header.setSectionResizeMode(4, QHeaderView.Interactive)
        header.setSectionResizeMode(5, QHeaderView.Stretch)
        header.setSectionResizeMode(6, QHeaderView.Interactive)
        header.setSectionResizeMode(7, QHeaderView.Fixed)
        header.setSectionResizeMode(8, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 36)
        self.table.setColumnWidth(1, 86)
        self.table.setColumnWidth(2, 124)
        self.table.setColumnWidth(3, 96)
        self.table.setColumnWidth(4, 96)
        self.table.setColumnWidth(6, 118)
        self.table.setColumnWidth(7, 56)
        self.table.setColumnWidth(8, 166)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.itemDoubleClicked.connect(self._on_item_double_clicked)
        left_layout.addWidget(self.table)
        splitter.addWidget(left_widget)

        # Right: Settings & Logs
        right_widget = QWidget(splitter)
        right_widget.setMinimumWidth(340)
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(4, 0, 0, 0)

        # 1. Batch Activate & Modify IP
        act_group = QGroupBox("批量激活与改 IP")
        act_layout = QVBoxLayout(act_group)
        act_form = QFormLayout()

        self.edt_pwd = QLineEdit()
        self.edt_pwd.setEchoMode(QLineEdit.Password)
        self.edt_pwd.setPlaceholderText("激活密码（8-16位字母+数字）或已激活设备密码")
        act_form.addRow("管理员密码:", self.edt_pwd)

        self.edt_start_ip = QLineEdit("192.168.1.101")
        act_form.addRow("起始 IP:", self.edt_start_ip)

        self.edt_mask = QLineEdit("255.255.255.0")
        act_form.addRow("子网掩码:", self.edt_mask)

        self.edt_gw = QLineEdit("192.168.1.1")
        act_form.addRow("默认网关:", self.edt_gw)
        act_layout.addLayout(act_form)

        btn_row = QHBoxLayout()
        self.btn_activate = QPushButton(" 激活选中设备")
        apply_icon(self.btn_activate, "zap", "#F59E0B", 14)
        self.btn_activate.clicked.connect(self._batch_activate)
        btn_row.addWidget(self.btn_activate)

        self.btn_modify_ip = QPushButton(" 批量改 IP (自动顺延)")
        apply_icon(self.btn_modify_ip, "globe", "#60A5FA", 14)
        self.btn_modify_ip.setToolTip("按表格勾选顺序，从起始 IP 自动递增（如 .101、.102、.103...）逐台修改")
        self.btn_modify_ip.clicked.connect(self._batch_modify_ip)
        btn_row.addWidget(self.btn_modify_ip)
        act_layout.addLayout(btn_row)

        batch_hint = QLabel("用法：勾选左侧设备 → 填管理员密码 → 填起始 IP → 点「批量改 IP」按勾选顺序顺延；单台请点表格「改IP」或双击行。")
        batch_hint.setStyleSheet("color: #8b949e; font-size: 11px;")
        batch_hint.setWordWrap(True)
        act_layout.addWidget(batch_hint)
        right_layout.addWidget(act_group)

        # 2. Mount to NVR & Add to Client
        nvr_group = QGroupBox("一键挂载到 NVR / 添加到客户端")
        nvr_layout = QVBoxLayout(nvr_group)
        nvr_form = QFormLayout()

        self.combo_nvr = QComboBox()
        self.combo_nvr.currentIndexChanged.connect(self._on_nvr_combo_changed)
        nvr_form.addRow("目标 NVR:", self.combo_nvr)

        self.combo_nvr_proto = QComboBox()
        self.combo_nvr_proto.addItem("海康威视 NVR", "hikvision")
        self.combo_nvr_proto.addItem("大华股份 NVR", "dahua")
        self.combo_nvr_proto.currentIndexChanged.connect(
            lambda: self.edt_nvr_port.setText("37777" if self.combo_nvr_proto.currentData() == "dahua" else "8000")
        )
        nvr_form.addRow("NVR 厂商:", self.combo_nvr_proto)

        ip_port_row = QHBoxLayout()
        self.edt_nvr_ip = QLineEdit()
        self.edt_nvr_ip.setPlaceholderText("如 192.168.1.2")
        ip_port_row.addWidget(self.edt_nvr_ip, 3)
        ip_port_row.addWidget(QLabel("端口:"))
        self.edt_nvr_port = QLineEdit("8000")
        self.edt_nvr_port.setMaximumWidth(65)
        ip_port_row.addWidget(self.edt_nvr_port, 1)
        nvr_form.addRow("NVR 地址:", ip_port_row)

        auth_row = QHBoxLayout()
        self.edt_nvr_user = QLineEdit("admin")
        auth_row.addWidget(self.edt_nvr_user, 1)
        auth_row.addWidget(QLabel("密码:"))
        self.edt_nvr_pwd = QLineEdit()
        self.edt_nvr_pwd.setEchoMode(QLineEdit.Password)
        auth_row.addWidget(self.edt_nvr_pwd, 2)
        nvr_form.addRow("NVR 账号:", auth_row)
        nvr_layout.addLayout(nvr_form)

        nvr_btn_row = QHBoxLayout()
        self.btn_mount_nvr = QPushButton(" 一键挂载到 NVR")
        apply_icon(self.btn_mount_nvr, "monitor", "#22C55E", 14)
        self.btn_mount_nvr.clicked.connect(self._mount_to_nvr)
        nvr_btn_row.addWidget(self.btn_mount_nvr)

        self.btn_add_client = QPushButton(" 添加到客户端")
        apply_icon(self.btn_add_client, "plus", "#60A5FA", 14)
        self.btn_add_client.clicked.connect(self._add_to_client)
        nvr_btn_row.addWidget(self.btn_add_client)
        nvr_layout.addLayout(nvr_btn_row)

        nvr_hint = QLabel("用法：勾选已改到同网段的摄像头，选择目标 NVR（自动带出地址与密码，可微调）或手动填写 NVR 信息，点击「一键挂载到 NVR」后会弹窗确认摄像头账号密码。")
        nvr_hint.setStyleSheet("color: #8b949e; font-size: 11px;")
        nvr_hint.setWordWrap(True)
        nvr_layout.addWidget(nvr_hint)
        right_layout.addWidget(nvr_group)

        # 3. Diagnostic Log
        log_group = QGroupBox("实时调试日志（协议报文 / SDK 返回码）")
        log_layout = QVBoxLayout(log_group)
        self.txt_log = QTextEdit()
        self.txt_log.setReadOnly(True)
        log_layout.addWidget(self.txt_log)
        right_layout.addWidget(log_group, 1)

        splitter.addWidget(right_widget)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([940, 350])
        layout.addWidget(splitter, 1)

        self._populate_nvrs()

    def _log(self, msg: str):
        self.txt_log.append(msg)

    def _refresh_nics(self):
        self.combo_nic.clear()
        nics = list_local_ipv4_nics()
        self.combo_nic.addItem(f"全部网卡 ({len(nics)} 个)", None)
        for ip in nics:
            self.combo_nic.addItem(ip, [ip])

    def _selected_nics(self):
        return self.combo_nic.currentData()

    def _populate_nvrs(self):
        self.combo_nvr.clear()
        self.combo_nvr.addItem("手动填写 NVR 地址 / 账号", None)
        for dev in self.device_manager.list_devices():
            self.combo_nvr.addItem(f"{dev.name} ({dev.ip})", dev.device_id)

    def _on_nvr_combo_changed(self):
        nvr_id = self.combo_nvr.currentData()
        if nvr_id is not None:
            dev = self.device_manager.get_device(nvr_id)
            if dev:
                proto = dev.protocol.value if hasattr(dev.protocol, "value") else str(dev.protocol).lower()
                idx = self.combo_nvr_proto.findData(proto)
                if idx >= 0:
                    self.combo_nvr_proto.setCurrentIndex(idx)
                self.edt_nvr_ip.setText(dev.ip)
                self.edt_nvr_port.setText(str(dev.port or (37777 if proto == "dahua" else 8000)))
                self.edt_nvr_user.setText(dev.username or "admin")
                self.edt_nvr_pwd.setText(getattr(dev, "password", "") or "")

    def _start_scan(self):
        self.btn_scan.setEnabled(False)
        self.txt_log.clear()
        self.lbl_status.setText("正在扫描局域网设备...")
        self._scan_worker = _ScanWorker(self._selected_nics(), self)
        self._scan_worker.log_signal.connect(self._log)
        self._scan_worker.finished_devices.connect(self._on_scan_finished)
        self._scan_worker.start()

    def _on_scan_finished(self, devices: list):
        self.btn_scan.setEnabled(True)
        self._devices = devices
        self._refresh_table()
        self.lbl_status.setText(f"扫描完成：共发现 {len(devices)} 台设备")

    def _visible_devices(self) -> List[DiscoveredDevice]:
        if self.chk_unactivated_only.isChecked():
            return [d for d in self._devices if not d.activated]
        return list(self._devices)

    def _set_all_checked(self, checked: bool):
        state = Qt.Checked if checked else Qt.Unchecked
        for r in range(self.table.topLevelItemCount()):
            it = self.table.topLevelItem(r)
            if it:
                it.setCheckState(0, state)

    def _refresh_table(self):
        items = self._visible_devices()
        self._visible_items = list(items)
        self.table.setUpdatesEnabled(False)
        try:
            self.table.clearSelection()
            self.table.clear()
        finally:
            self.table.setUpdatesEnabled(True)
        for row_idx, dev in enumerate(items):
            row_item = QTreeWidgetItem(self.table)
            row_item.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            row_item.setCheckState(0, Qt.Unchecked)
            row_item.setData(0, Qt.UserRole, dev)
            row_item.setText(1, f"{dev.discovered_via} ({dev.protocol})")
            row_item.setText(2, f"{dev.ip}:{dev.port}")
            row_item.setText(3, dev.netmask or "")
            row_item.setText(4, dev.gateway or "")
            row_item.setText(5, dev.model or "")
            row_item.setText(6, dev.mac or "")
            row_item.setText(7, "已激活" if dev.activated else "未激活")
            row_item.setForeground(7, Qt.green if dev.activated else Qt.yellow)
            row_item.setSizeHint(0, QSize(0, 34))

            op_widget = QWidget()
            op_layout = QHBoxLayout(op_widget)
            op_layout.setContentsMargins(4, 2, 4, 2)
            op_layout.setSpacing(4)
            op_layout.setAlignment(Qt.AlignVCenter)
            btn_style = "padding: 1px 6px; font-size: 12px;"
            btn_act = QPushButton("激活")
            btn_act.setFixedHeight(24)
            btn_act.setMinimumWidth(38)
            btn_act.setStyleSheet(btn_style)
            btn_act.setEnabled(not dev.activated)
            btn_act.clicked.connect(lambda _=False, c=dev: self._activate_single(c))
            btn_ip = QPushButton("改IP")
            btn_ip.setFixedHeight(24)
            btn_ip.setMinimumWidth(38)
            btn_ip.setStyleSheet(btn_style)
            btn_ip.clicked.connect(lambda _=False, c=dev: self._modify_single_ip(c))
            btn_rst = QPushButton("恢复出厂")
            btn_rst.setFixedHeight(24)
            btn_rst.setMinimumWidth(60)
            btn_rst.setStyleSheet(btn_style)
            btn_rst.clicked.connect(lambda _=False, c=dev: self._factory_reset_single(c))
            op_layout.addWidget(btn_act)
            op_layout.addWidget(btn_ip)
            op_layout.addWidget(btn_rst)
            self.table.setItemWidget(row_item, 8, op_widget)

    def _on_item_double_clicked(self, item: QTreeWidgetItem, _col: int):
        if item is None:
            return
        row = self.table.indexOfTopLevelItem(item)
        dev = None
        if hasattr(self, "_visible_items") and 0 <= row < len(self._visible_items):
            dev = self._visible_items[row]
        if dev is None:
            dev = item.data(0, Qt.UserRole)
        if dev is not None:
            QTimer.singleShot(0, lambda d=dev: self._modify_single_ip(d))

    def _activate_single(self, dev: DiscoveredDevice):
        pwd = self.edt_pwd.text()
        if not pwd:
            QMessageBox.information(self, "提示", "请先在右侧「管理员密码」输入要设置的激活密码（8-16位字母+数字）")
            self.edt_pwd.setFocus()
            return
        ok, msg = activate_device(dev, pwd, nic_ips=self._selected_nics(), log_cb=self._log)
        self._log(("✅ " if ok else "❌ ") + msg)
        self._refresh_table()
        QMessageBox.information(self, "单台激活结果", msg)

    def _modify_single_ip(self, dev: DiscoveredDevice):
        dlg = QDialog(self)
        dlg.setWindowTitle(f"修改设备 IP - {dev.model or dev.ip} ({dev.mac})")
        form = QFormLayout(dlg)
        edt_ip = QLineEdit(dev.ip)
        edt_mask = QLineEdit(dev.netmask or "255.255.255.0")
        edt_gw = QLineEdit(dev.gateway or self.edt_gw.text())
        edt_pwd = QLineEdit(self.edt_pwd.text())
        edt_pwd.setEchoMode(QLineEdit.Password)
        form.addRow("新 IP 地址:", edt_ip)
        form.addRow("子网掩码:", edt_mask)
        form.addRow("默认网关:", edt_gw)
        form.addRow("管理员密码:", edt_pwd)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        form.addRow(btns)
        if dlg.exec_() != QDialog.Accepted:
            return
        ok, msg = modify_device_ip(
            dev,
            edt_ip.text().strip(),
            edt_mask.text().strip(),
            edt_gw.text().strip(),
            edt_pwd.text(),
            nic_ips=self._selected_nics(),
            log_cb=self._log,
        )
        self._log(("✅ " if ok else "❌ ") + msg)
        self._refresh_table()
        QMessageBox.information(self, "改 IP 结果", msg)

    def _factory_reset_single(self, dev: DiscoveredDevice):
        pwd = self.edt_pwd.text()
        if not pwd:
            QMessageBox.information(self, "提示", "请先在右侧「管理员密码」输入设备当前密码")
            self.edt_pwd.setFocus()
            return
        reply = QMessageBox.question(
            self,
            "确认恢复出厂",
            f"确定要将 {dev.ip} ({dev.mac}) 恢复出厂设置吗？\n恢复后设备将重启并重置为未激活状态（海康默认 IP 192.168.1.64 / 大华乐橙默认 IP 192.168.1.108）。",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        ok, msg = factory_reset_device(dev, pwd, log_cb=self._log)
        self._log(("✅ " if ok else "❌ ") + msg)
        QMessageBox.information(self, "恢复出厂结果", msg)

    def _selected_devices(self) -> List[DiscoveredDevice]:
        sel: List[DiscoveredDevice] = []
        for r in range(self.table.topLevelItemCount()):
            it = self.table.topLevelItem(r)
            if it and it.checkState(0) == Qt.Checked:
                dev = self._visible_items[r] if hasattr(self, "_visible_items") and r < len(self._visible_items) else it.data(0, Qt.UserRole)
                if dev:
                    sel.append(dev)
        return sel

    def _batch_activate(self):
        cams = self._selected_devices()
        if not cams:
            QMessageBox.information(self, "提示", "请先勾选需要激活的设备")
            return
        pwd = self.edt_pwd.text()
        msgs = []
        for cam in cams:
            ok, msg = activate_device(cam, pwd, nic_ips=self._selected_nics(), log_cb=self._log)
            line = ("✅ " if ok else "❌ ") + msg
            self._log(line)
            msgs.append(line)
        self._refresh_table()
        QMessageBox.information(self, "批量激活结果", "\n".join(msgs))

    def _batch_modify_ip(self):
        cams = self._selected_devices()
        if not cams:
            QMessageBox.information(self, "提示", "请先勾选需要改 IP 的设备")
            return
        try:
            ips = allocate_sequential_ips(self.edt_start_ip.text(), len(cams))
        except Exception as exc:
            QMessageBox.warning(self, "IP 格式错误", str(exc))
            return
        mask = self.edt_mask.text().strip()
        gw = self.edt_gw.text().strip()
        pwd = self.edt_pwd.text()
        msgs = []
        for cam, new_ip in zip(cams, ips):
            ok, msg = modify_device_ip(cam, new_ip, mask, gw, pwd, nic_ips=self._selected_nics(), log_cb=self._log)
            line = ("✅ " if ok else "❌ ") + msg
            self._log(line)
            msgs.append(line)
        self._refresh_table()
        QMessageBox.information(self, "批量改 IP 结果", "\n".join(msgs))

    def _mount_to_nvr(self):
        cams = self._selected_devices()
        if not cams:
            QMessageBox.information(self, "提示", "请先勾选需要挂载的摄像头")
            return

        # Always ask/confirm camera credentials before mounting so wrong/empty passwords are never sent silently.
        cam_dlg = QDialog(self)
        cam_dlg.setWindowTitle("确认待挂载摄像头登录凭据")
        cam_form = QFormLayout(cam_dlg)
        ip_preview = "、".join(c.ip for c in cams[:3]) + (f" 等 {len(cams)} 台" if len(cams) > 3 else "")
        tip = QLabel(f"即将挂载摄像头：{ip_preview}\nNVR 将使用下方账号密码连接这些摄像头：")
        tip.setWordWrap(True)
        cam_form.addRow(tip)
        edt_cam_user = QLineEdit("admin")
        edt_cam_pwd = QLineEdit(self.edt_pwd.text())
        edt_cam_pwd.setEchoMode(QLineEdit.Password)
        edt_cam_pwd.setPlaceholderText("请输入摄像头的管理员密码")
        cam_form.addRow("摄像头账号:", edt_cam_user)
        cam_form.addRow("摄像头密码:", edt_cam_pwd)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(cam_dlg.accept)
        btns.rejected.connect(cam_dlg.reject)
        cam_form.addRow(btns)
        if cam_dlg.exec_() != QDialog.Accepted:
            return

        cam_user = edt_cam_user.text().strip() or "admin"
        cam_pwd = edt_cam_pwd.text()
        if not cam_pwd:
            ans = QMessageBox.question(
                self,
                "密码为空确认",
                "摄像头密码为空，NVR 很可能会认证失败。确定继续挂载吗？",
                QMessageBox.Yes | QMessageBox.No,
            )
            if ans != QMessageBox.Yes:
                return
        if not self.edt_pwd.text() and cam_pwd:
            self.edt_pwd.setText(cam_pwd)

        nvr_id = self.combo_nvr.currentData()
        driver = self.device_manager.get_driver(nvr_id) if (nvr_id and hasattr(self.device_manager, "get_driver")) else None
        if nvr_id and driver is not None:
            ok, msg, _ = provision_cameras_to_nvr(
                self.device_manager,
                nvr_id,
                cams,
                username=cam_user,
                password=cam_pwd,
                log_cb=self._log,
            )
        else:
            try:
                nvr_port = int(self.edt_nvr_port.text().strip() or "8000")
            except ValueError:
                QMessageBox.warning(self, "提示", "NVR 端口格式无效")
                return
            ok, msg, _ = provision_to_nvr_direct(
                nvr_protocol=self.combo_nvr_proto.currentData(),
                nvr_ip=self.edt_nvr_ip.text().strip(),
                nvr_port=nvr_port,
                nvr_user=self.edt_nvr_user.text().strip() or "admin",
                nvr_password=self.edt_nvr_pwd.text(),
                cameras=cams,
                cam_user=cam_user,
                cam_password=cam_pwd,
                log_cb=self._log,
            )
            if ok and nvr_id and hasattr(self.device_manager, "refresh_device_channels"):
                try:
                    self.device_manager.refresh_device_channels(nvr_id)
                except Exception:
                    pass
        self._log(("✅ " if ok else "❌ ") + msg)
        if ok:
            self.devices_updated.emit()
            QMessageBox.information(self, "挂载成功", msg)
        else:
            QMessageBox.warning(self, "挂载失败", msg)

    def _add_to_client(self):
        cams = self._selected_devices()
        if not cams:
            QMessageBox.information(self, "提示", "请先勾选需要添加的设备")
            return

        cam_dlg = QDialog(self)
        cam_dlg.setWindowTitle("确认添加到客户端的设备凭据")
        cam_form = QFormLayout(cam_dlg)
        ip_preview = "、".join(c.ip for c in cams[:3]) + (f" 等 {len(cams)} 台" if len(cams) > 3 else "")
        tip = QLabel(f"即将添加 {ip_preview} 到客户端设备列表：")
        tip.setWordWrap(True)
        cam_form.addRow(tip)
        edt_user = QLineEdit("admin")
        edt_pwd = QLineEdit(self.edt_pwd.text())
        edt_pwd.setEchoMode(QLineEdit.Password)
        edt_pwd.setPlaceholderText("请输入设备管理员密码")
        cam_form.addRow("用户名:", edt_user)
        cam_form.addRow("密码:", edt_pwd)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(cam_dlg.accept)
        btns.rejected.connect(cam_dlg.reject)
        cam_form.addRow(btns)
        if cam_dlg.exec_() != QDialog.Accepted:
            return

        username = edt_user.text().strip() or "admin"
        pwd = edt_pwd.text()
        if not self.edt_pwd.text() and pwd:
            self.edt_pwd.setText(pwd)

        added = 0
        errors = []
        for cam in cams:
            proto = ProtocolType.HIKVISION
            if cam.protocol == "dahua":
                proto = ProtocolType.DAHUA
            elif cam.protocol == "onvif":
                proto = ProtocolType.ONVIF
            try:
                info = DeviceInfo(
                    device_id=str(uuid.uuid4()),
                    name=f"{cam.model or cam.protocol} ({cam.ip})",
                    ip=cam.ip,
                    port=int(cam.port or (37777 if cam.protocol == "dahua" else (80 if cam.protocol == "onvif" else 8000))),
                    username=username,
                    password=pwd,
                    protocol=proto,
                )
                ok, res_msg = self.device_manager.add_device(info)
                if ok:
                    added += 1
                    self._log(f"[添加到客户端] ✅ {info.name}")
                else:
                    errors.append(f"{cam.ip}: {res_msg}")
                    self._log(f"[添加到客户端] ❌ {cam.ip}: {res_msg}")
            except Exception as exc:
                errors.append(f"{cam.ip}: {exc}")
                self._log(f"[添加到客户端] ❌ {cam.ip}: {exc}")

        if added:
            self._populate_nvrs()
            self.devices_updated.emit()
        if errors:
            QMessageBox.warning(self, "添加结果", f"成功添加 {added} 台，失败 {len(errors)} 台：\n" + "\n".join(errors))
        else:
            QMessageBox.information(self, "添加完成", f"已成功添加 {added} 台设备到客户端")

    def _export_devices(self):
        if not self._devices:
            QMessageBox.information(self, "提示", "没有可导出的设备")
            return
        path, _ = QFileDialog.getSaveFileName(self, "导出扫描结果", "discovered_devices.csv", "CSV (*.csv);;JSON (*.json)")
        if not path:
            return
        if path.lower().endswith(".json"):
            payload = [
                {
                    "protocol": d.protocol,
                    "via": d.discovered_via,
                    "ip": d.ip,
                    "port": d.port,
                    "netmask": d.netmask,
                    "gateway": d.gateway,
                    "model": d.model,
                    "mac": d.mac,
                    "serial_no": d.serial_no,
                    "activated": d.activated,
                }
                for d in self._devices
            ]
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
        else:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["协议", "来源", "IP", "端口", "掩码", "网关", "型号", "MAC", "序列号", "已激活"])
                for d in self._devices:
                    w.writerow([d.protocol, d.discovered_via, d.ip, d.port, d.netmask, d.gateway, d.model, d.mac, d.serial_no, d.activated])
        self._log(f"[导出] 已保存到 {path}")
