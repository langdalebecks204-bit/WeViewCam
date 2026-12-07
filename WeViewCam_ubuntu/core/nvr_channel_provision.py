# -*- coding: utf-8 -*-
"""
NVR channel provisioning layer: query free IP channel slots on Hikvision / Dahua NVRs
and mount newly discovered/configured cameras directly onto the NVR.
"""

import ctypes
from dataclasses import dataclass
import json
import logging
import os
import sys
from typing import Any, Callable, List, Optional, Tuple

from core.device_discovery import DiscoveredDevice, _app_base_dir

logger = logging.getLogger("VMS.NvrProvision")


@dataclass
class NvrChannelSlot:
    channel_no: int
    slot_index: int
    occupied: bool
    ipid: int = 0
    ipc_ip: str = ""
    ipc_port: int = 8000
    protocol_type: int = 0


def _decode_cstr(raw: bytes) -> str:
    return raw.split(b"\x00", 1)[0].decode("utf-8", errors="replace").strip()


def _write_c_ubyte_str(arr: Any, text: str) -> None:
    raw = (text or "").encode("utf-8")[: max(0, len(arr) - 1)]
    for i in range(len(arr)):
        arr[i] = raw[i] if i < len(raw) else 0


def _find_free_hik_slots(ip_para: Any) -> Tuple[List[int], List[int]]:
    """Return (free_dev_indices, free_stream_slot_indices) from NET_DVR_IPPARACFG_V40."""
    dchan_num = int(ip_para.dwDChanNum) or len(ip_para.struStreamMode)
    free_stream_slots: List[int] = []
    used_ipids = set()
    for slot_idx in range(min(dchan_num, len(ip_para.struStreamMode))):
        slot = ip_para.struStreamMode[slot_idx]
        stype = int(slot.byGetStreamType)
        ipid = 0
        if stype == 0:
            c_info = slot.uGetStream.struChanInfo
            ipid = int(c_info.byIPID) + int(c_info.byIPIDHigh) * 256
        elif stype == 6:
            ipid = int(slot.uGetStream.struIPChan.wIPID)
        if ipid == 0 and stype != 7:
            free_stream_slots.append(slot_idx)
        elif ipid > 0:
            used_ipids.add(ipid)

    free_dev_indices: List[int] = []
    for idx, dev_entry in enumerate(ip_para.struIPDevInfo):
        ip_str = _decode_cstr(bytes(dev_entry.struIP.sIpV4))
        if int(dev_entry.byEnable) == 0 and (ip_str in ("", "0.0.0.0") or (idx + 1) not in used_ipids):
            free_dev_indices.append(idx)

    return free_dev_indices, free_stream_slots


def _detect_preferred_hik_stream_type(ip_para: Any) -> int:
    """Return existing active channel stream type (0 or 6), defaulting to 6."""
    dchan_num = int(ip_para.dwDChanNum) or len(ip_para.struStreamMode)
    for slot_idx in range(min(dchan_num, len(ip_para.struStreamMode))):
        slot = ip_para.struStreamMode[slot_idx]
        stype = int(slot.byGetStreamType)
        if stype == 0:
            c_info = slot.uGetStream.struChanInfo
            if int(c_info.byIPID) + int(c_info.byIPIDHigh) * 256 > 0:
                return 0
        elif stype == 6:
            if int(slot.uGetStream.struIPChan.wIPID) > 0:
                return 6
    return 6


def _apply_hik_stream_slot(slot: Any, stream_type: int, ipid: int) -> None:
    """Zero and populate one NET_DVR_STREAM_MODE slot for stream_type 0 or 6."""
    ctypes.memset(ctypes.byref(slot), 0, ctypes.sizeof(slot))
    slot.byGetStreamType = stream_type
    if stream_type == 0:
        c_info = slot.uGetStream.struChanInfo
        c_info.byEnable = 1
        c_info.byIPID = ipid & 0xFF
        c_info.byIPIDHigh = (ipid >> 8) & 0xFF
        c_info.byChannel = 1
        c_info.byTransProtocol = 0
        c_info.byGetStream = 0
    else:
        c_info = slot.uGetStream.struIPChan
        c_info.byEnable = 1
        c_info.wIPID = ipid
        c_info.dwChannel = 1
        c_info.byTransProtocol = 0


def _provision_hik_ip_para(
    hcnetsdk: Any,
    user_id: int,
    cameras: List[DiscoveredDevice],
    username: str = "admin",
    password: str = "",
    log_cb: Optional[Callable[[str], None]] = None,
) -> Tuple[bool, str, List[int]]:
    from adapters.hikvision.structures import (
        NET_DVR_GET_IPPARACFG_V40,
        NET_DVR_IPPARACFG_V40,
        NET_DVR_SET_IPPARACFG_V40,
    )

    ip_para = NET_DVR_IPPARACFG_V40()
    ip_para.dwSize = ctypes.sizeof(ip_para)
    ret = ctypes.c_ulong(0)
    ok = hcnetsdk.NET_DVR_GetDVRConfig(
        ctypes.c_int32(user_id),
        ctypes.c_uint32(NET_DVR_GET_IPPARACFG_V40),
        ctypes.c_int32(0),
        ctypes.byref(ip_para),
        ctypes.c_uint32(ctypes.sizeof(ip_para)),
        ctypes.byref(ret),
    )
    if not ok:
        err = hcnetsdk.NET_DVR_GetLastError()
        return False, f"读取海康 NVR 通道配置失败 (err={err})", []

    free_devs, free_slots = _find_free_hik_slots(ip_para)
    if len(free_devs) < len(cameras) or len(free_slots) < len(cameras):
        return (
            False,
            f"NVR 空闲通道不足（需要 {len(cameras)} 路，空闲设备槽 {len(free_devs)} / 空闲通道槽 {len(free_slots)}）",
            [],
        )

    start_dchan = int(ip_para.dwStartDChan) or 33
    stream_type = _detect_preferred_hik_stream_type(ip_para)
    assigned_channels: List[int] = []
    allocated_pairs: List[Tuple[int, int]] = []
    user_bytes = (username or "admin").encode("utf-8")[:31]
    pwd_bytes = (password or "").encode("utf-8")[:15]

    for cam in cameras:
        dev_idx = free_devs.pop(0)
        slot_idx = free_slots.pop(0)
        ipid = dev_idx + 1

        dev_entry = ip_para.struIPDevInfo[dev_idx]
        ctypes.memset(ctypes.byref(dev_entry), 0, ctypes.sizeof(dev_entry))
        dev_entry.byEnable = 1
        dev_entry.byProType = 0 if cam.protocol == "hikvision" else 6  # 0=HikPrivate, 6=ONVIF
        dev_entry.byEnableQuickAdd = 0
        dev_entry.sUserName = user_bytes
        dev_entry.sPassword = pwd_bytes
        _write_c_ubyte_str(dev_entry.struIP.sIpV4, cam.ip)
        dev_entry.wDVRPort = int(cam.port or (8000 if cam.protocol == "hikvision" else 80))

        _apply_hik_stream_slot(ip_para.struStreamMode[slot_idx], stream_type, ipid)
        allocated_pairs.append((slot_idx, ipid))
        assigned_channels.append(start_dchan + slot_idx)
        if log_cb:
            log_cb(
                f"[NVR挂载] 分配通道 D{start_dchan + slot_idx} (IPID={ipid}, mode={stream_type}) <- {cam.ip}:{dev_entry.wDVRPort}"
            )

    set_ok = hcnetsdk.NET_DVR_SetDVRConfig(
        ctypes.c_int32(user_id),
        ctypes.c_uint32(NET_DVR_SET_IPPARACFG_V40),
        ctypes.c_int32(0),
        ctypes.byref(ip_para),
        ctypes.c_uint32(ctypes.sizeof(ip_para)),
    )
    if not set_ok:
        err = hcnetsdk.NET_DVR_GetLastError()
        if err == 11:
            alt_type = 0 if stream_type == 6 else 6
            if log_cb:
                log_cb(f"[NVR挂载] mode={stream_type} 下发返回 err=11，自动切换 mode={alt_type} 重试...")
            for slot_idx, ipid in allocated_pairs:
                _apply_hik_stream_slot(ip_para.struStreamMode[slot_idx], alt_type, ipid)
            set_ok = hcnetsdk.NET_DVR_SetDVRConfig(
                ctypes.c_int32(user_id),
                ctypes.c_uint32(NET_DVR_SET_IPPARACFG_V40),
                ctypes.c_int32(0),
                ctypes.byref(ip_para),
                ctypes.c_uint32(ctypes.sizeof(ip_para)),
            )
            if not set_ok:
                err = hcnetsdk.NET_DVR_GetLastError()
        if not set_ok:
            return False, f"下发海康 NVR 通道配置失败 (err={err})", []

    return True, f"已成功挂载 {len(assigned_channels)} 路通道到 NVR ({assigned_channels})", assigned_channels


def provision_hikvision_nvr_channels(
    driver: Any,
    cameras: List[DiscoveredDevice],
    username: str = "admin",
    password: str = "",
    log_cb: Optional[Callable[[str], None]] = None,
) -> Tuple[bool, str, List[int]]:
    """Mount cameras onto free digital channels of a Hikvision NVR via IPPARACFG_V40."""
    if not cameras:
        return False, "未选择待挂载的摄像头", []

    hcnetsdk = driver.sdk_lib.hcnetsdk
    user_id = getattr(driver, "user_id", -1)
    if user_id < 0:
        return False, "目标海康 NVR 未登录", []

    return _provision_hik_ip_para(
        hcnetsdk,
        user_id,
        cameras,
        username=username,
        password=password,
        log_cb=log_cb,
    )


def provision_dahua_nvr_channels(
    driver: Any,
    cameras: List[DiscoveredDevice],
    username: str = "admin",
    password: str = "",
) -> Tuple[bool, str, List[int]]:
    """Mount cameras onto a Dahua NVR via RemoteDevice / RemoteChannel JSON config."""
    if not cameras:
        return False, "未选择待挂载的摄像头", []

    login_id = getattr(driver, "login_id", 0)
    net_client = getattr(getattr(driver, "sdk_lib", None), "net_client", None)
    if not login_id or not net_client:
        return False, "目标大华 NVR 未登录", []

    buf = ctypes.create_string_buffer(65536)
    err_code = ctypes.c_int(0)
    if not net_client.GetNewDevConfig(login_id, "RemoteDevice", -1, buf, 65536, ctypes.byref(err_code), 3000):
        return False, f"读取大华 NVR RemoteDevice 失败 (err={err_code.value})", []

    try:
        data = json.loads(buf.value.decode("utf-8", errors="replace"))
    except Exception as exc:
        return False, f"解析大华 NVR RemoteDevice JSON 失败: {exc}", []

    table = data.get("table", {}) if isinstance(data, dict) else {}
    assigned: List[int] = []
    for cam in cameras:
        # Find next unused RemoteDevice slot key
        idx = 0
        while f"RemoteDevice[{idx}]" in table and table[f"RemoteDevice[{idx}]"].get("Enable", False):
            idx += 1
        table[f"RemoteDevice[{idx}]"] = {
            "Enable": True,
            "Address": cam.ip,
            "Port": int(cam.port or 37777),
            "UserName": username or "admin",
            "Password": password or "",
            "ProtocolType": "Dahua" if cam.protocol == "dahua" else "ONVIF",
        }
        assigned.append(idx + 1)

    data["table"] = table
    payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
    out_buf = ctypes.create_string_buffer(payload)
    restart = ctypes.c_int(0)
    if not net_client.SetNewDevConfig(
        login_id, "RemoteDevice", -1, out_buf, len(payload), ctypes.byref(err_code), ctypes.byref(restart), 3000
    ):
        return False, f"下发大华 NVR RemoteDevice 失败 (err={err_code.value})", []
    return True, f"已成功挂载 {len(assigned)} 路通道到大华 NVR", assigned


def provision_cameras_to_nvr(
    device_manager: Any,
    nvr_device_id: str,
    cameras: List[DiscoveredDevice],
    username: str = "admin",
    password: str = "",
    log_cb: Optional[Callable[[str], None]] = None,
) -> Tuple[bool, str, List[int]]:
    """Unified entry point: login NVR if needed, mount cameras, and refresh NVR channel list."""
    dev = device_manager.get_device(nvr_device_id)
    if not dev:
        return False, "未找到目标 NVR 设备", []

    driver = device_manager.get_driver(nvr_device_id)
    if not driver:
        return False, "目标 NVR 驱动未就绪，请先连接 NVR", []

    proto = dev.protocol.value if hasattr(dev.protocol, "value") else str(dev.protocol).lower()
    if proto == "hikvision":
        ok, msg, chs = provision_hikvision_nvr_channels(
            driver, cameras, username=username, password=password, log_cb=log_cb
        )
    elif proto == "dahua":
        ok, msg, chs = provision_dahua_nvr_channels(driver, cameras, username=username, password=password)
    else:
        return False, f"协议 {proto} 不支持一键挂载到 NVR", []

    if ok and hasattr(device_manager, "refresh_device_channels"):
        try:
            device_manager.refresh_device_channels(nvr_device_id)
        except Exception:
            pass
    return ok, msg, chs


def provision_to_nvr_direct(
    nvr_protocol: str,
    nvr_ip: str,
    nvr_port: int,
    nvr_user: str,
    nvr_password: str,
    cameras: List[DiscoveredDevice],
    cam_user: str = "admin",
    cam_password: str = "",
    log_cb: Optional[Callable[[str], None]] = None,
) -> Tuple[bool, str, List[int]]:
    """Direct NVR mounting by IP/port/credentials without requiring prior client addition."""
    nvr_ip = (nvr_ip or "").strip()
    if not nvr_ip:
        return False, "请填写目标 NVR IP 地址", []
    if not cameras:
        return False, "请先勾选至少一台待挂载的摄像头", []

    proto = (nvr_protocol or "hikvision").strip().lower()
    base = _app_base_dir()
    if base not in sys.path:
        sys.path.insert(0, base)

    if proto == "hikvision":
        plat_dir = "win64" if sys.platform == "win32" else "linux64"
        lib_name = "HCNetSDK.dll" if sys.platform == "win32" else "libhcnetsdk.so"
        sdk_dir = os.path.join(base, "sdk", "hikvision", plat_dir)
        dll_path = os.path.join(sdk_dir, lib_name)
        if not os.path.isfile(dll_path):
            return False, f"未找到海康 {lib_name}", []
        if hasattr(os, "add_dll_directory"):
            try:
                os.add_dll_directory(sdk_dir)
            except Exception:
                pass
        hc = ctypes.WinDLL(dll_path) if sys.platform == "win32" else ctypes.CDLL(dll_path)
        hc.NET_DVR_Init()
        hc.NET_DVR_Login_V30.restype = ctypes.c_int32
        dev_buf = ctypes.create_string_buffer(256)
        uid = hc.NET_DVR_Login_V30(
            nvr_ip.encode("utf-8"),
            ctypes.c_uint16(int(nvr_port or 8000)),
            (nvr_user or "admin").encode("utf-8"),
            (nvr_password or "").encode("utf-8"),
            dev_buf,
        )
        if uid < 0:
            err = hc.NET_DVR_GetLastError()
            hc.NET_DVR_Cleanup()
            return False, f"登录海康 NVR ({nvr_ip}:{nvr_port}) 失败 err={err}", []
        try:
            return _provision_hik_ip_para(
                hc,
                uid,
                cameras,
                username=cam_user,
                password=cam_password,
                log_cb=log_cb,
            )
        finally:
            hc.NET_DVR_Logout(ctypes.c_int32(uid))
            hc.NET_DVR_Cleanup()

    if proto == "dahua":
        from core.device_discovery import _DAHUA_NETSDK, _ensure_dahua_sdk

        if not _ensure_dahua_sdk(log_cb):
            return False, "未找到大华 dhnetsdk.dll", []
        from adapters.dahua.NetSDK.SDK_Enum import EM_LOGIN_SPAC_CAP_TYPE
        from adapters.dahua.NetSDK.SDK_Struct import NET_IN_LOGIN_WITH_HIGHLEVEL_SECURITY, NET_OUT_LOGIN_WITH_HIGHLEVEL_SECURITY

        in_l = NET_IN_LOGIN_WITH_HIGHLEVEL_SECURITY()
        in_l.dwSize = ctypes.sizeof(in_l)
        in_l.szIP = nvr_ip.encode("utf-8")[:63]
        in_l.nPort = int(nvr_port or 37777)
        in_l.szUserName = (nvr_user or "admin").encode("utf-8")[:63]
        in_l.szPassword = (nvr_password or "").encode("utf-8")[:63]
        in_l.emSpecCap = EM_LOGIN_SPAC_CAP_TYPE.TCP
        out_l = NET_OUT_LOGIN_WITH_HIGHLEVEL_SECURITY()
        out_l.dwSize = ctypes.sizeof(out_l)
        login_id, _dev_info, err_msg = _DAHUA_NETSDK.LoginWithHighLevelSecurity(in_l, out_l)
        if not login_id:
            return False, f"登录大华 NVR ({nvr_ip}:{nvr_port}) 失败: {err_msg}", []
        try:
            class _DirectDahuaDriver:
                def __init__(self, lid, nc):
                    self.login_id = lid
                    self.sdk_lib = type("Lib", (), {"net_client": nc})()

            return provision_dahua_nvr_channels(
                _DirectDahuaDriver(login_id, _DAHUA_NETSDK),
                cameras,
                username=cam_user,
                password=cam_password,
            )
        finally:
            _DAHUA_NETSDK.Logout(login_id)

    return False, f"暂不支持 {nvr_protocol} NVR 挂载", []
