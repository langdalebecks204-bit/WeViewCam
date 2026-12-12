# -*- coding: utf-8 -*-
"""Unit tests for LAN device discovery, sequential IP allocation, and NVR channel provisioning."""

import ctypes

from core.device_discovery import (
    _SADP_DEV_NET_PARAM,
    DiscoveredDevice,
    allocate_sequential_ips,
    parse_hikvision_sadp_xml,
    parse_onvif_probe_match_xml,
)
from core.nvr_channel_provision import (
    _apply_hik_stream_slot,
    _detect_preferred_hik_stream_type,
    _find_free_hik_slots,
    _write_c_ubyte_str,
    provision_hikvision_nvr_channels,
)


def test_sadp_and_onvif_parsing():
    sadp_xml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        "<ProbeMatch><DeviceSN>DS-2CD3T46WDV3-I320240101AAWR12345678</DeviceSN>"
        "<MAC>44-19-B6-AA-BB-CC</MAC><IPv4Address>192.168.1.64</IPv4Address>"
        "<IPv4SubnetMask>255.255.255.0</IPv4SubnetMask><IPv4Gateway>192.168.1.1</IPv4Gateway>"
        "<CommandPort>8000</CommandPort><HttpPort>80</HttpPort>"
        "<DeviceDescription>DS-2CD3T46WDV3-I3</DeviceDescription>"
        "<Activated>false</Activated></ProbeMatch>"
    )
    hik = parse_hikvision_sadp_xml(sadp_xml)
    assert hik is not None
    assert hik.ip == "192.168.1.64"
    assert hik.port == 8000
    assert hik.mac == "44-19-B6-AA-BB-CC"
    assert hik.activated is False

    onvif_xml = (
        "<e:Envelope><e:Body><d:ProbeMatches><d:ProbeMatch>"
        "<d:Scopes>onvif://www.onvif.org/name/IPC-HDW2431T</d:Scopes>"
        "<d:XAddrs>http://192.168.1.108:80/onvif/device_service</d:XAddrs>"
        "</d:ProbeMatch></d:ProbeMatches></e:Body></e:Envelope>"
    )
    onvif = parse_onvif_probe_match_xml(onvif_xml)
    assert onvif is not None
    assert onvif.ip == "192.168.1.108"
    assert onvif.port == 80
    assert onvif.model == "IPC-HDW2431T"


def test_allocate_sequential_ips():
    ips = allocate_sequential_ips("192.168.1.101", 3)
    assert ips == ["192.168.1.101", "192.168.1.102", "192.168.1.103"]


def test_hikvision_nvr_slot_allocation_and_provision():
    from adapters.hikvision.structures import NET_DVR_IPPARACFG_V40

    class FakeSdk:
        def __init__(self):
            self.saved_cfg = None

        def NET_DVR_GetDVRConfig(self, uid, cmd, ch, buf_ptr, size, ret_ptr):
            cfg = NET_DVR_IPPARACFG_V40()
            cfg.dwSize = ctypes.sizeof(cfg)
            cfg.dwDChanNum = 8
            cfg.dwStartDChan = 33
            # Occupy slot 0 / dev 0
            cfg.struIPDevInfo[0].byEnable = 1
            _write_c_ubyte_str(cfg.struIPDevInfo[0].struIP.sIpV4, "192.168.1.50")
            cfg.struStreamMode[0].byGetStreamType = 6
            cfg.struStreamMode[0].uGetStream.struIPChan.wIPID = 1
            ctypes.memmove(buf_ptr, ctypes.byref(cfg), ctypes.sizeof(cfg))
            return True

        def NET_DVR_SetDVRConfig(self, uid, cmd, ch, buf_ptr, size):
            cfg = NET_DVR_IPPARACFG_V40()
            ctypes.memmove(ctypes.byref(cfg), buf_ptr, ctypes.sizeof(cfg))
            self.saved_cfg = cfg
            return True

        def NET_DVR_GetLastError(self):
            return 0

    class FakeDriver:
        def __init__(self):
            self.user_id = 1
            self.sdk_lib = type("Lib", (), {"hcnetsdk": FakeSdk()})()

    drv = FakeDriver()
    cams = [
        DiscoveredDevice(ip="192.168.1.101", port=8000, protocol="hikvision"),
        DiscoveredDevice(ip="192.168.1.102", port=80, protocol="onvif"),
    ]
    ok, msg, assigned = provision_hikvision_nvr_channels(drv, cams, "admin", "Pass12345")
    assert ok is True, msg
    assert assigned == [34, 35]
    saved = drv.sdk_lib.hcnetsdk.saved_cfg
    assert saved is not None
    assert bytes(saved.struIPDevInfo[1].struIP.sIpV4).split(b"\x00", 1)[0] == b"192.168.1.101"
    assert bytes(saved.struIPDevInfo[2].struIP.sIpV4).split(b"\x00", 1)[0] == b"192.168.1.102"
    assert saved.struIPDevInfo[2].byProType == 6


def test_sadp_dev_net_param_layout():
    assert ctypes.sizeof(_SADP_DEV_NET_PARAM) == 436
    assert _SADP_DEV_NET_PARAM.wPort.offset == 304
    assert _SADP_DEV_NET_PARAM.wHttpPort.offset == 308


def test_hikvision_nvr_zero_ip_slots_and_err11_mode_fallback():
    from adapters.hikvision.structures import NET_DVR_IPPARACFG_V40

    class RetryFakeSdk:
        def __init__(self):
            self.attempts = []
            self.saved_cfg = None

        def NET_DVR_GetDVRConfig(self, uid, cmd, ch, buf_ptr, size, ret_ptr):
            cfg = NET_DVR_IPPARACFG_V40()
            cfg.dwSize = ctypes.sizeof(cfg)
            cfg.dwDChanNum = 16
            cfg.dwStartDChan = 33
            for i in range(4):
                cfg.struIPDevInfo[i].byEnable = 1
                _write_c_ubyte_str(cfg.struIPDevInfo[i].struIP.sIpV4, f"192.168.1.{10 + i}")
                cfg.struStreamMode[i].byGetStreamType = 6
                cfg.struStreamMode[i].uGetStream.struIPChan.wIPID = i + 1
            for i in range(4, len(cfg.struIPDevInfo)):
                cfg.struIPDevInfo[i].byEnable = 0
                _write_c_ubyte_str(cfg.struIPDevInfo[i].struIP.sIpV4, "0.0.0.0" if i != 5 else "192.168.1.99")
            ctypes.memmove(buf_ptr, ctypes.byref(cfg), ctypes.sizeof(cfg))
            return True

        def NET_DVR_SetDVRConfig(self, uid, cmd, ch, buf_ptr, size):
            cfg = NET_DVR_IPPARACFG_V40()
            ctypes.memmove(ctypes.byref(cfg), buf_ptr, ctypes.sizeof(cfg))
            mode = int(cfg.struStreamMode[4].byGetStreamType)
            self.attempts.append(mode)
            if mode == 6:
                return False
            self.saved_cfg = cfg
            return True

        def NET_DVR_GetLastError(self):
            return 11

    class FakeDriver:
        def __init__(self):
            self.user_id = 1
            self.sdk_lib = type("Lib", (), {"hcnetsdk": RetryFakeSdk()})()

    drv = FakeDriver()
    cams = [DiscoveredDevice(ip="192.168.1.105", port=8000, protocol="hikvision")]
    logs = []
    ok, msg, assigned = provision_hikvision_nvr_channels(drv, cams, "admin", "Pass12345", log_cb=logs.append)
    assert ok is True, msg
    assert assigned == [37]
    assert drv.sdk_lib.hcnetsdk.attempts == [6, 0]
    assert drv.sdk_lib.hcnetsdk.saved_cfg.struStreamMode[4].uGetStream.struChanInfo.byIPID == 5


def test_dahua_activate_modify_ip_and_factory_reset(monkeypatch):
    import core.device_discovery as dd
    from adapters.dahua.NetSDK.SDK_Enum import CtrlType, EM_RESTORE_TYPE
    from adapters.dahua.NetSDK.SDK_Struct import DEVICE_NET_INFO_EX2

    class FakeDahuaSdk:
        def __init__(self):
            self.init_calls = []
            self.modify_calls = []
            self.ctrl_calls = []
            self.logged_out = []

        def InitDevAccount(self, in_p, out_p, timeout, local_ip):
            self.init_calls.append(
                (
                    bytes(in_p.szMac).split(b"\x00", 1)[0],
                    bytes(in_p.szUserName).split(b"\x00", 1)[0],
                    bytes(in_p.szPwd).split(b"\x00", 1)[0],
                )
            )
            return 1

        def ModifyDeviceEx(self, in_m, out_m, timeout):
            stu = in_m.stuDevNetInfo.stuDevInfo
            self.modify_calls.append(
                (
                    bytes(stu.szIP).split(b"\x00", 1)[0],
                    bytes(stu.szSubmask).split(b"\x00", 1)[0],
                    bytes(stu.szGateway).split(b"\x00", 1)[0],
                    int(stu.bNewWordLen),
                    bytes(stu.szNewPassWord).split(b"\x00", 1)[0],
                    int(stu.bDhcpEn),
                )
            )
            return 1

        def LoginWithHighLevelSecurity(self, in_l, out_l):
            return 42, None, ""

        def ControlDevice(self, login_id, ctrl_type, param, waittime):
            val = int(param.emRestoreType) if hasattr(param, "emRestoreType") else int(param.value)
            self.ctrl_calls.append((login_id, int(ctrl_type), val))
            return 1

        def Logout(self, login_id):
            self.logged_out.append(login_id)
            return 1

        def GetLastError(self):
            return 0

    fake_sdk = FakeDahuaSdk()
    monkeypatch.setattr(dd, "_ensure_dahua_sdk", lambda log_cb=None: True)
    monkeypatch.setattr(dd, "_DAHUA_NETSDK", fake_sdk)
    # Simulate CGI unreachable so NetSDK fallback path is exercised in unit test
    import urllib.request
    monkeypatch.setattr(
        urllib.request,
        "build_opener",
        lambda *a, **kw: type("Opener", (), {"open": lambda *oa, **okw: (_ for _ in ()).throw(OSError("no http"))})(),
    )

    raw_ex2 = DEVICE_NET_INFO_EX2()
    raw_ex2.stuDevInfo.szMac = b"3C:EF:8C:11:22:33"
    raw_ex2.stuDevInfo.byInitStatus = 1  # uninitialized

    dev = DiscoveredDevice(
        mac="3C:EF:8C:11:22:33",
        ip="192.168.1.108",
        port=37777,
        http_port=80,
        activated=False,
        protocol="dahua",
        discovered_via="DAHUA",
        raw_handle=raw_ex2,
    )

    ok, msg = dd.activate_device(dev, "Admin@12345")
    assert ok is True, msg
    assert dev.activated is True
    assert fake_sdk.init_calls == [(b"3C:EF:8C:11:22:33", b"admin", b"Admin@12345")]

    ok, msg = dd.modify_device_ip(dev, "192.168.1.120", "255.255.255.0", "192.168.1.1", "Admin@12345")
    assert ok is True, msg
    assert dev.ip == "192.168.1.120"
    assert fake_sdk.modify_calls == [(b"192.168.1.120", b"255.255.255.0", b"192.168.1.1", 1, b"Admin@12345", 0)]

    ok, msg = dd.factory_reset_device(dev, "Admin@12345")
    assert ok is True, msg
    assert fake_sdk.ctrl_calls == [
        (42, int(CtrlType.RESTOREDEFAULT), int(EM_RESTORE_TYPE.EM_RESTORE_ALL)),
    ]
    assert fake_sdk.logged_out == [42]
