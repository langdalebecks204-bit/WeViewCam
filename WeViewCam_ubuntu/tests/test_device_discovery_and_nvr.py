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


def test_sadp_exchangecode_encrypted_activate_roundtrip(monkeypatch):
    import base64
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import padding as asym_padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from core import device_discovery as dd

    session_key = b"1234567890abcdef"
    captured = {}

    def fake_send(xml, timeout=3.5, nic_ips=None, log_cb=None, match_uuid=None):
        uid = dd._extract_xml_tag(xml, "Uuid")
        if "<Types>exchangecode</Types>" in xml:
            pub_der = base64.b64decode(dd._extract_xml_tag(xml, "Code"))
            pub_key = serialization.load_der_public_key(pub_der)
            enc_key = pub_key.encrypt(session_key, asym_padding.PKCS1v15())
            return (
                f"<ProbeMatch><Uuid>{uid}</Uuid><Types>exchangecode</Types>"
                f"<Result>success</Result><Code>{base64.b64encode(enc_key).decode()}</Code></ProbeMatch>"
            )
        if "<Types>activate</Types>" in xml:
            enc_pwd = base64.b64decode(dd._extract_xml_tag(xml, "Password"))
            dec = Cipher(algorithms.AES(session_key), modes.ECB()).decryptor()
            captured["plain"] = dec.update(enc_pwd) + dec.finalize()
            return f"<ProbeMatch><Uuid>{uid}</Uuid><Types>activate</Types><Result>success</Result></ProbeMatch>"
        return None

    monkeypatch.setattr(dd, "_send_sadp_command", fake_send)
    cam = DiscoveredDevice(ip="192.168.1.64", mac="28-57-be-26-4e-4f", protocol="hikvision", activated=False)
    ok, msg = dd.activate_device(cam, "Abc12345")
    assert ok is True, msg
    assert cam.activated is True
    assert len(captured["plain"]) == 32
    assert captured["plain"][:16] == session_key
