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
from core.i18n import tr, msg_box_exec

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
        self.setWindowTitle(tr("disc.title"))
        self.resize(1320, 740)
        self._init_ui()
        self._refresh_nics()

    def _init_ui(self):
        layout = QVBoxLayout(self)

        # Top toolbar
        top = QHBoxLayout()
        top.addWidget(QLabel(tr("disc.bind_nic")))
        self.combo_nic = QComboBox()
        self.combo_nic.setMinimumWidth(190)
        top.addWidget(self.combo_nic)

        from ui.icons import apply_icon
        btn_nic_refresh = QPushButton(tr("disc.btn_refresh_nic"))
        apply_icon(btn_nic_refresh, "refresh", "#CBD5E1", 14)
        btn_nic_refresh.clicked.connect(self._refresh_nics)
        top.addWidget(btn_nic_refresh)

        self.btn_scan = QPushButton(tr("disc.btn_scan"))
        apply_icon(self.btn_scan, "search", "#FFFFFF", 14)
        self.btn_scan.setProperty("class", "primaryBtn")
        self.btn_scan.clicked.connect(self._start_scan)
        top.addWidget(self.btn_scan)

        self.chk_unactivated_only = QCheckBox(tr("disc.chk_unactivated"))
        self.chk_unactivated_only.stateChanged.connect(self._refresh_table)
        top.addWidget(self.chk_unactivated_only)

        btn_sel_all = QPushButton(tr("devtree.select_all"))
        btn_sel_all.clicked.connect(lambda: self._set_all_checked(True))
        top.addWidget(btn_sel_all)

        btn_sel_none = QPushButton(tr("devtree.select_none"))
        btn_sel_none.clicked.connect(lambda: self._set_all_checked(False))
        top.addWidget(btn_sel_none)

        btn_export = QPushButton(tr("disc.btn_export"))
        apply_icon(btn_export, "save", "#CBD5E1", 14)
        btn_export.clicked.connect(self._export_devices)
        top.addWidget(btn_export)
        layout.addLayout(top)

        self.lbl_status = QLabel(tr("disc.status_tip"))
        self.lbl_status.setStyleSheet("color: #94A3B8; font-size: 12px;")
        layout.addWidget(self.lbl_status)

        note = QLabel(tr("disc.beta_note"))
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
        self.table.setHeaderLabels([
            tr("disc.col_select"),
            tr("disc.col_source"),
            tr("disc.col_ip_port"),
            tr("disc.col_netmask"),
            tr("disc.col_gateway"),
            tr("disc.col_model"),
            "MAC",
            tr("disc.col_status"),
            tr("disc.col_action"),
        ])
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
        self.table.setColumnWidth(7, 72)
        self.table.setColumnWidth(8, 192)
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
        act_group = QGroupBox(tr("disc.group_activate"))
        act_layout = QVBoxLayout(act_group)
        act_form = QFormLayout()

        self.edt_pwd = QLineEdit()
        self.edt_pwd.setEchoMode(QLineEdit.Password)
        self.edt_pwd.setPlaceholderText(tr("disc.pwd_placeholder"))
        act_form.addRow(tr("disc.label_admin_pwd"), self.edt_pwd)

        self.edt_start_ip = QLineEdit("192.168.1.101")
        act_form.addRow(tr("disc.label_start_ip"), self.edt_start_ip)

        self.edt_mask = QLineEdit("255.255.255.0")
        act_form.addRow(tr("disc.label_netmask"), self.edt_mask)

        self.edt_gw = QLineEdit("192.168.1.1")
        act_form.addRow(tr("disc.label_gateway"), self.edt_gw)
        act_layout.addLayout(act_form)

        btn_row = QHBoxLayout()
        self.btn_activate = QPushButton(tr("disc.btn_activate_sel"))
        apply_icon(self.btn_activate, "zap", "#F59E0B", 14)
        self.btn_activate.clicked.connect(self._batch_activate)
        btn_row.addWidget(self.btn_activate)

        self.btn_modify_ip = QPushButton(tr("disc.btn_batch_ip"))
        apply_icon(self.btn_modify_ip, "globe", "#60A5FA", 14)
        self.btn_modify_ip.setToolTip(tr("disc.tip_batch_ip"))
        self.btn_modify_ip.clicked.connect(self._batch_modify_ip)
        btn_row.addWidget(self.btn_modify_ip)
        act_layout.addLayout(btn_row)

        batch_hint = QLabel(tr("disc.batch_hint"))
        batch_hint.setStyleSheet("color: #8b949e; font-size: 11px;")
        batch_hint.setWordWrap(True)
        act_layout.addWidget(batch_hint)
        right_layout.addWidget(act_group)

        # 2. Mount to NVR & Add to Client
        nvr_group = QGroupBox(tr("disc.group_nvr"))
        nvr_layout = QVBoxLayout(nvr_group)
        nvr_form = QFormLayout()

        self.combo_nvr = QComboBox()
        self.combo_nvr.currentIndexChanged.connect(self._on_nvr_combo_changed)
        nvr_form.addRow(tr("disc.label_target_nvr"), self.combo_nvr)

        self.combo_nvr_proto = QComboBox()
        self.combo_nvr_proto.addItem(tr("disc.nvr_hik"), "hikvision")
        self.combo_nvr_proto.addItem(tr("disc.nvr_dahua"), "dahua")
        self.combo_nvr_proto.currentIndexChanged.connect(
            lambda: self.edt_nvr_port.setText("37777" if self.combo_nvr_proto.currentData() == "dahua" else "8000")
        )
        nvr_form.addRow(tr("disc.label_nvr_vendor"), self.combo_nvr_proto)

        ip_port_row = QHBoxLayout()
        self.edt_nvr_ip = QLineEdit()
        self.edt_nvr_ip.setPlaceholderText(tr("disc.nvr_ip_placeholder"))
        ip_port_row.addWidget(self.edt_nvr_ip, 3)
        ip_port_row.addWidget(QLabel(tr("disc.label_port")))
        self.edt_nvr_port = QLineEdit("8000")
        self.edt_nvr_port.setMaximumWidth(65)
        ip_port_row.addWidget(self.edt_nvr_port, 1)
        nvr_form.addRow(tr("disc.label_nvr_addr"), ip_port_row)

        auth_row = QHBoxLayout()
        self.edt_nvr_user = QLineEdit("admin")
        auth_row.addWidget(self.edt_nvr_user, 1)
        auth_row.addWidget(QLabel(tr("disc.label_pwd")))
        self.edt_nvr_pwd = QLineEdit()
        self.edt_nvr_pwd.setEchoMode(QLineEdit.Password)
        auth_row.addWidget(self.edt_nvr_pwd, 2)
        nvr_form.addRow(tr("disc.label_nvr_user"), auth_row)
        nvr_layout.addLayout(nvr_form)

        nvr_btn_row = QHBoxLayout()
        self.btn_mount_nvr = QPushButton(tr("disc.btn_mount_nvr"))
        apply_icon(self.btn_mount_nvr, "monitor", "#22C55E", 14)
        self.btn_mount_nvr.clicked.connect(self._mount_to_nvr)
        nvr_btn_row.addWidget(self.btn_mount_nvr)

        self.btn_add_client = QPushButton(tr("disc.btn_add_client"))
        apply_icon(self.btn_add_client, "plus", "#60A5FA", 14)
        self.btn_add_client.clicked.connect(self._add_to_client)
        nvr_btn_row.addWidget(self.btn_add_client)
        nvr_layout.addLayout(nvr_btn_row)

        nvr_hint = QLabel(tr("disc.nvr_hint"))
        nvr_hint.setStyleSheet("color: #8b949e; font-size: 11px;")
        nvr_hint.setWordWrap(True)
        nvr_layout.addWidget(nvr_hint)
        right_layout.addWidget(nvr_group)

        # 3. Diagnostic Log
        log_group = QGroupBox(tr("disc.group_log"))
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
        self.combo_nic.addItem(tr("disc.all_nics", count=len(nics)), None)
        for ip in nics:
            self.combo_nic.addItem(ip, [ip])

    def _selected_nics(self):
        return self.combo_nic.currentData()

    def _populate_nvrs(self):
        self.combo_nvr.clear()
        self.combo_nvr.addItem(tr("disc.manual_nvr"), None)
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
        self.lbl_status.setText(tr("disc.scanning"))
        self._scan_worker = _ScanWorker(self._selected_nics(), self)
        self._scan_worker.log_signal.connect(self._log)
        self._scan_worker.finished_devices.connect(self._on_scan_finished)
        self._scan_worker.start()

    def _on_scan_finished(self, devices: list):
        self.btn_scan.setEnabled(True)
        self._devices = devices
        self._refresh_table()
        self.lbl_status.setText(tr("disc.scan_done", count=len(devices)))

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
            row_item.setText(7, tr("disc.activated") if dev.activated else tr("disc.unactivated"))
            row_item.setForeground(7, Qt.green if dev.activated else Qt.yellow)
            row_item.setSizeHint(0, QSize(0, 34))

            op_widget = QWidget()
            op_layout = QHBoxLayout(op_widget)
            op_layout.setContentsMargins(4, 2, 4, 2)
            op_layout.setSpacing(4)
            op_layout.setAlignment(Qt.AlignVCenter)
            btn_style = "padding: 1px 6px; font-size: 12px;"
            btn_act = QPushButton(tr("disc.row_activate"))
            btn_act.setFixedHeight(24)
            btn_act.setMinimumWidth(52)
            btn_act.setStyleSheet(btn_style)
            btn_act.setEnabled(not dev.activated)
            btn_act.clicked.connect(lambda _=False, c=dev: self._activate_single(c))
            btn_ip = QPushButton(tr("disc.row_modify_ip"))
            btn_ip.setFixedHeight(24)
            btn_ip.setMinimumWidth(52)
            btn_ip.setStyleSheet(btn_style)
            btn_ip.clicked.connect(lambda _=False, c=dev: self._modify_single_ip(c))
            btn_rst = QPushButton(tr("disc.row_reset"))
            btn_rst.setFixedHeight(24)
            btn_rst.setMinimumWidth(58)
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
            msg_box_exec(self, QMessageBox.Information, tr("common.info"), tr("disc.warn_enter_act_pwd"))
            self.edt_pwd.setFocus()
            return
        ok, msg = activate_device(dev, pwd, nic_ips=self._selected_nics(), log_cb=self._log)
        self._log(("✅ " if ok else "❌ ") + msg)
        self._refresh_table()
        msg_box_exec(self, QMessageBox.Information, tr("disc.res_single_act"), msg)

    def _modify_single_ip(self, dev: DiscoveredDevice):
        dlg = QDialog(self)
        dlg.setWindowTitle(tr("disc.dlg_mod_ip_title", target=dev.model or dev.ip, mac=dev.mac))
        form = QFormLayout(dlg)
        edt_ip = QLineEdit(dev.ip)
        edt_mask = QLineEdit(dev.netmask or "255.255.255.0")
        edt_gw = QLineEdit(dev.gateway or self.edt_gw.text())
        edt_pwd = QLineEdit(self.edt_pwd.text())
        edt_pwd.setEchoMode(QLineEdit.Password)
        form.addRow(tr("disc.label_new_ip"), edt_ip)
        form.addRow(tr("disc.label_netmask"), edt_mask)
        form.addRow(tr("disc.label_gateway"), edt_gw)
        form.addRow(tr("disc.label_admin_pwd"), edt_pwd)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.button(QDialogButtonBox.Ok).setText(tr("common.ok"))
        btns.button(QDialogButtonBox.Cancel).setText(tr("common.cancel"))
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
        msg_box_exec(self, QMessageBox.Information, tr("disc.res_mod_ip"), msg)

    def _factory_reset_single(self, dev: DiscoveredDevice):
        pwd = self.edt_pwd.text()
        if not pwd:
            msg_box_exec(self, QMessageBox.Information, tr("common.info"), tr("disc.warn_enter_cur_pwd"))
            self.edt_pwd.setFocus()
            return
        reply = msg_box_exec(
            self,
            QMessageBox.Question,
            tr("disc.confirm_reset_title"),
            tr("disc.confirm_reset_msg", ip=dev.ip, mac=dev.mac),
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        ok, msg = factory_reset_device(dev, pwd, log_cb=self._log)
        self._log(("✅ " if ok else "❌ ") + msg)
        msg_box_exec(self, QMessageBox.Information, tr("disc.res_reset"), msg)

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
            msg_box_exec(self, QMessageBox.Information, tr("common.info"), tr("disc.warn_select_act"))
            return
        pwd = self.edt_pwd.text()
        msgs = []
        for cam in cams:
            ok, msg = activate_device(cam, pwd, nic_ips=self._selected_nics(), log_cb=self._log)
            line = ("✅ " if ok else "❌ ") + msg
            self._log(line)
            msgs.append(line)
        self._refresh_table()
        msg_box_exec(self, QMessageBox.Information, tr("disc.res_batch_act"), "\n".join(msgs))

    def _batch_modify_ip(self):
        cams = self._selected_devices()
        if not cams:
            msg_box_exec(self, QMessageBox.Information, tr("common.info"), tr("disc.warn_select_ip"))
            return
        try:
            ips = allocate_sequential_ips(self.edt_start_ip.text(), len(cams))
        except Exception as exc:
            msg_box_exec(self, QMessageBox.Warning, tr("disc.ip_format_err"), str(exc))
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
        msg_box_exec(self, QMessageBox.Information, tr("disc.res_batch_ip"), "\n".join(msgs))

    def _mount_to_nvr(self):
        cams = self._selected_devices()
        if not cams:
            msg_box_exec(self, QMessageBox.Information, tr("common.info"), tr("disc.warn_select_mount"))
            return

        # Always ask/confirm camera credentials before mounting so wrong/empty passwords are never sent silently.
        cam_dlg = QDialog(self)
        cam_dlg.setWindowTitle(tr("disc.dlg_cam_cred_title"))
        cam_form = QFormLayout(cam_dlg)
        ip_preview = ", ".join(c.ip for c in cams[:3]) + (tr("disc.more_cams", count=len(cams)) if len(cams) > 3 else "")
        tip = QLabel(tr("disc.dlg_cam_cred_tip", preview=ip_preview))
        tip.setWordWrap(True)
        cam_form.addRow(tip)
        edt_cam_user = QLineEdit("admin")
        edt_cam_pwd = QLineEdit(self.edt_pwd.text())
        edt_cam_pwd.setEchoMode(QLineEdit.Password)
        edt_cam_pwd.setPlaceholderText(tr("disc.cam_pwd_placeholder"))
        cam_form.addRow(tr("disc.label_cam_user"), edt_cam_user)
        cam_form.addRow(tr("disc.label_cam_pwd"), edt_cam_pwd)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.button(QDialogButtonBox.Ok).setText(tr("common.ok"))
        btns.button(QDialogButtonBox.Cancel).setText(tr("common.cancel"))
        btns.accepted.connect(cam_dlg.accept)
        btns.rejected.connect(cam_dlg.reject)
        cam_form.addRow(btns)
        if cam_dlg.exec_() != QDialog.Accepted:
            return

        cam_user = edt_cam_user.text().strip() or "admin"
        cam_pwd = edt_cam_pwd.text()
        if not cam_pwd:
            ans = msg_box_exec(
                self,
                QMessageBox.Question,
                tr("disc.empty_pwd_title"),
                tr("disc.empty_pwd_msg"),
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
                msg_box_exec(self, QMessageBox.Warning, tr("common.info"), tr("disc.invalid_nvr_port"))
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
            msg_box_exec(self, QMessageBox.Information, tr("disc.mount_ok_title"), msg)
        else:
            msg_box_exec(self, QMessageBox.Warning, tr("disc.mount_fail_title"), msg)

    def _add_to_client(self):
        cams = self._selected_devices()
        if not cams:
            msg_box_exec(self, QMessageBox.Information, tr("common.info"), tr("disc.warn_select_add"))
            return

        cam_dlg = QDialog(self)
        cam_dlg.setWindowTitle(tr("disc.dlg_add_cred_title"))
        cam_form = QFormLayout(cam_dlg)
        ip_preview = ", ".join(c.ip for c in cams[:3]) + (tr("disc.more_cams", count=len(cams)) if len(cams) > 3 else "")
        tip = QLabel(tr("disc.dlg_add_cred_tip", preview=ip_preview))
        tip.setWordWrap(True)
        cam_form.addRow(tip)
        edt_user = QLineEdit("admin")
        edt_pwd = QLineEdit(self.edt_pwd.text())
        edt_pwd.setEchoMode(QLineEdit.Password)
        edt_pwd.setPlaceholderText(tr("disc.dev_pwd_placeholder"))
        cam_form.addRow(tr("disc.label_username"), edt_user)
        cam_form.addRow(tr("disc.label_pwd"), edt_pwd)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.button(QDialogButtonBox.Ok).setText(tr("common.ok"))
        btns.button(QDialogButtonBox.Cancel).setText(tr("common.cancel"))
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
                    self._log(tr("disc.log_add_ok", name=info.name))
                else:
                    errors.append(f"{cam.ip}: {res_msg}")
                    self._log(tr("disc.log_add_fail", ip=cam.ip, msg=res_msg))
            except Exception as exc:
                errors.append(f"{cam.ip}: {exc}")
                self._log(tr("disc.log_add_fail", ip=cam.ip, msg=exc))

        if added:
            self._populate_nvrs()
            self.devices_updated.emit()
        if errors:
            msg_box_exec(self, QMessageBox.Warning, tr("disc.add_result_title"), tr("disc.add_partial_msg", added=added, failed=len(errors), errors="\n".join(errors)))
        else:
            msg_box_exec(self, QMessageBox.Information, tr("disc.add_done_title"), tr("disc.add_done_msg", added=added))

    def _export_devices(self):
        if not self._devices:
            msg_box_exec(self, QMessageBox.Information, tr("common.info"), tr("disc.no_export_devices"))
            return
        path, _ = QFileDialog.getSaveFileName(self, tr("disc.export_save_title"), "discovered_devices.csv", "CSV (*.csv);;JSON (*.json)")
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
                w.writerow([
                    tr("disc.csv_proto"), tr("disc.csv_via"), "IP", tr("disc.csv_port"),
                    tr("disc.csv_mask"), tr("disc.csv_gw"), tr("disc.csv_model"),
                    "MAC", tr("disc.csv_serial"), tr("disc.csv_activated"),
                ])
                for d in self._devices:
                    w.writerow([d.protocol, d.discovered_via, d.ip, d.port, d.netmask, d.gateway, d.model, d.mac, d.serial_no, d.activated])
        self._log(tr("disc.log_exported", path=path))
