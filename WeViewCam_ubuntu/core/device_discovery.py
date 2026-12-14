# -*- coding: utf-8 -*-
"""
Unified LAN device discovery, activation, IP modification, and factory reset layer
supporting Hikvision SADP (with official Sadp.dll), Dahua NetSDK search, and ONVIF WS-Discovery.
"""

import base64
import ctypes
from dataclasses import dataclass
import ipaddress
import logging
import os
import re
import socket
import struct
import sys
import time
from typing import Any, Callable, List, Optional, Tuple
import urllib.request
import uuid

from core.i18n import tr

logger = logging.getLogger("VMS.DeviceDiscovery")

SADP_MULTICAST_IP = "239.255.255.250"
SADP_PORT = 37020
ONVIF_MULTICAST_IP = "239.255.255.250"
ONVIF_PORT = 3702

_DAHUA_SDK_READY = False
_DAHUA_NETSDK = None
_HIK_SADP_DLL = None


def _app_base_dir() -> str:
    """Return runtime root directory (compatible with source tree and PyInstaller onedir)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass and os.path.isdir(meipass):
        return meipass
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _SADP_DEVICE_INFO(ctypes.Structure):
    _fields_ = [
        ("szSeries", ctypes.c_char * 12),
        ("szSerialNO", ctypes.c_char * 48),
        ("szMAC", ctypes.c_char * 20),
        ("szIPv4Address", ctypes.c_char * 16),
        ("szIPv4SubnetMask", ctypes.c_char * 16),
        ("dwDeviceType", ctypes.c_uint32),
        ("dwPort", ctypes.c_uint32),
        ("dwNumberOfEncoders", ctypes.c_uint32),
        ("dwNumberOfHardDisk", ctypes.c_uint32),
        ("szDeviceSoftwareVersion", ctypes.c_char * 48),
        ("szDSPVersion", ctypes.c_char * 48),
        ("szBootTime", ctypes.c_char * 48),
        ("iResult", ctypes.c_int32),
        ("szDevDesc", ctypes.c_char * 24),
        ("szOEMinfo", ctypes.c_char * 24),
        ("szIPv4Gateway", ctypes.c_char * 16),
        ("szIPv6Address", ctypes.c_char * 46),
        ("szIPv6Gateway", ctypes.c_char * 46),
        ("byIPv6MaskLen", ctypes.c_ubyte),
        ("bySupport", ctypes.c_ubyte),
        ("byDhcpEnabled", ctypes.c_ubyte),
        ("byDeviceAbility", ctypes.c_ubyte),
        ("wHttpPort", ctypes.c_uint16),
        ("wDigitalChannelNum", ctypes.c_uint16),
        ("szCmsIPv4", ctypes.c_char * 16),
        ("wCmsPort", ctypes.c_uint16),
        ("byOEMCode", ctypes.c_ubyte),
        ("byActivated", ctypes.c_ubyte),
        ("szBaseDesc", ctypes.c_char * 24),
        ("bySupport1", ctypes.c_ubyte),
        ("byHCVersion", ctypes.c_ubyte),
        ("byRes", ctypes.c_ubyte * 102),
    ]


class _SADP_DEV_NET_PARAM(ctypes.Structure):
    _fields_ = [
        ("szIPv4Address", ctypes.c_char * 16),
        ("szIPv4SubNetMask", ctypes.c_char * 16),
        ("szIPv4Gateway", ctypes.c_char * 16),
        ("szIPv6Address", ctypes.c_char * 128),
        ("szIPv6Gateway", ctypes.c_char * 128),
        ("wPort", ctypes.c_uint16),
        ("byIPv6MaskLen", ctypes.c_ubyte),
        ("byDhcpEnable", ctypes.c_ubyte),
        ("wHttpPort", ctypes.c_uint16),
        ("byRes", ctypes.c_ubyte * 126),
    ]


def _sadp_err_desc(err: int) -> str:
    key_map = {
        2001: "disccore.sadp_2001",
        2002: "disccore.sadp_2002",
        2003: "disccore.sadp_2003",
        2004: "disccore.sadp_2004",
        2005: "disccore.sadp_2005",
        2006: "disccore.sadp_2006",
        2007: "disccore.sadp_2007",
        2008: "disccore.sadp_2008",
        2009: "disccore.sadp_2009",
        2010: "disccore.sadp_2010",
        2011: "disccore.sadp_2011",
        2014: "disccore.sadp_2014",
    }
    if err in key_map:
        return tr(key_map[err])
    return tr("disccore.sadp_err_code", err=err)


def _load_hik_sadp_dll(log_cb: Optional[Callable[[str], None]] = None):
    global _HIK_SADP_DLL
    if sys.platform != "win32":
        return None
    if _HIK_SADP_DLL is not None:
        return _HIK_SADP_DLL
    base = _app_base_dir()
    candidates = [
        os.path.join(base, "sdk", "hikvision", "win64", "Sadp.dll"),
        os.path.join(base, "sdk", "hikvision", "Sadp.dll"),
        r"C:\Program Files\HiToolsDelivery\client\Sadp.dll",
    ]
    for p in candidates:
        if os.path.isfile(p):
            try:
                if hasattr(os, "add_dll_directory"):
                    os.add_dll_directory(os.path.dirname(p))
                dll = ctypes.WinDLL(p)
                _HIK_SADP_DLL = dll
                if log_cb:
                    log_cb(tr("disccore.sadp_loaded", path=p))
                return dll
            except Exception as exc:
                if log_cb:
                    log_cb(tr("disccore.sadp_load_fail", err=exc))
    return None


@dataclass
class DiscoveredDevice:
    mac: str = ""
    serial_no: str = ""
    vendor: str = ""
    model: str = ""
    firmware: str = ""
    ip: str = ""
    port: int = 8000
    http_port: int = 80
    netmask: str = "255.255.255.0"
    gateway: str = ""
    activated: bool = True
    dhcp: bool = False
    encrypted_sadp: bool = False
    ipv6_address: str = "::"
    ipv6_gateway: str = "::"
    ipv6_mask_len: int = 0
    protocol: str = "hikvision"  # hikvision / dahua / onvif
    discovered_via: str = "SADP"  # SADP / DAHUA / ONVIF
    raw_handle: Any = None

    def unique_key(self) -> str:
        if self.mac:
            return self.mac.strip().upper().replace("-", ":")
        if self.serial_no:
            return self.serial_no.strip()
        return f"{self.protocol}:{self.ip}:{self.port}"


def list_local_ipv4_nics() -> List[str]:
    """Return all non-loopback local IPv4 addresses on this machine (Windows & Linux)."""
    ips: List[str] = []

    def _add(ip: str) -> None:
        ip = (ip or "").strip()
        if ip and not ip.startswith("127.") and not ip.startswith("169.254.") and ip not in ips:
            ips.append(ip)

    if sys.platform != "win32":
        try:
            import array
            import fcntl

            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                max_bytes = 8192
                names = array.array("B", b"\0" * max_bytes)
                outbytes = struct.unpack(
                    "iL",
                    fcntl.ioctl(
                        s.fileno(),
                        0x8912,  # SIOCGIFCONF
                        struct.pack("iL", max_bytes, names.buffer_info()[0]),
                    ),
                )[0]
                namestr = names.tobytes()
                step = 40 if struct.calcsize("P") == 8 else 32
                for i in range(0, outbytes, step):
                    _add(socket.inet_ntoa(namestr[i + 20 : i + 24]))
            finally:
                s.close()
        except Exception:
            pass

        if not ips:
            try:
                import subprocess

                out = subprocess.check_output(["ip", "-4", "-o", "addr", "show"], text=True, timeout=2.0)
                for m in re.finditer(r"\binet\s+(\d+\.\d+\.\d+\.\d+)/", out):
                    _add(m.group(1))
            except Exception:
                pass

    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            _add(info[4][0])
    except Exception:
        pass

    if not ips:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.connect(("239.255.255.250", 37020))
                _add(s.getsockname()[0])
            finally:
                s.close()
        except Exception:
            pass

    return ips


def allocate_sequential_ips(start_ip: str, count: int) -> List[str]:
    """Generate `count` sequential IPv4 addresses starting from `start_ip`."""
    if count <= 0:
        return []
    addr = ipaddress.IPv4Address(start_ip.strip())
    return [str(addr + idx) for idx in range(count)]


def _extract_xml_tag(xml: str, tag: str) -> str:
    m = re.search(rf"<{tag}>([^<]*)</{tag}>", xml, re.IGNORECASE)
    return m.group(1).strip() if m else ""


def _extract_xml_tag_ns(xml: str, local_tag: str) -> str:
    m = re.search(
        rf"<(?:[a-zA-Z0-9_]+:)?{local_tag}>([^<]*)</(?:[a-zA-Z0-9_]+:)?{local_tag}>",
        xml,
        re.IGNORECASE,
    )
    return m.group(1).strip() if m else ""


def _parse_int(raw: str, default: int) -> int:
    try:
        return int(raw.strip()) if raw and raw.strip() else default
    except ValueError:
        return default


def parse_hikvision_sadp_xml(xml: str) -> Optional[DiscoveredDevice]:
    """Parse a Hikvision SADP ProbeMatch XML response."""
    if not xml or ("<ProbeMatch>" not in xml and "<MAC>" not in xml and "<IPv4Address>" not in xml):
        return None
    dev = DiscoveredDevice(
        mac=_extract_xml_tag(xml, "MAC"),
        serial_no=_extract_xml_tag(xml, "DeviceSN"),
        vendor="海康威视",
        model=_extract_xml_tag(xml, "DeviceDescription") or "Hikvision Device",
        firmware=_extract_xml_tag(xml, "SoftwareVersion"),
        ip=_extract_xml_tag(xml, "IPv4Address"),
        port=_parse_int(_extract_xml_tag(xml, "CommandPort"), 8000),
        http_port=_parse_int(_extract_xml_tag(xml, "HttpPort"), 80),
        netmask=_extract_xml_tag(xml, "IPv4SubnetMask") or "255.255.255.0",
        gateway=_extract_xml_tag(xml, "IPv4Gateway"),
        ipv6_address=_extract_xml_tag(xml, "IPv6Address") or "::",
        ipv6_gateway=_extract_xml_tag(xml, "IPv6Gateway") or "::",
        ipv6_mask_len=_parse_int(_extract_xml_tag(xml, "IPv6MaskLen"), 0),
        protocol="hikvision",
        discovered_via="SADP",
    )
    act = _extract_xml_tag(xml, "Activated")
    if act:
        dev.activated = act.lower() in ("true", "1")
    dhcp = _extract_xml_tag(xml, "DHCP")
    if dhcp:
        dev.dhcp = dhcp.lower() in ("true", "1")
    enc = _extract_xml_tag(xml, "Encrypt")
    if enc:
        dev.encrypted_sadp = enc.lower() in ("true", "1")
    if not dev.ip and not dev.mac:
        return None
    return dev


def parse_onvif_probe_match_xml(xml: str) -> Optional[DiscoveredDevice]:
    """Parse an ONVIF WS-Discovery ProbeMatches SOAP response."""
    if not xml or "XAddrs" not in xml:
        return None
    xaddrs = _extract_xml_tag_ns(xml, "XAddrs")
    if not xaddrs:
        return None
    first_url = xaddrs.strip().split()[0]
    m = re.search(r"https?://([^/:]+)(?::(\d+))?", first_url)
    if not m:
        return None
    ip = m.group(1)
    port = _parse_int(m.group(2) or "", 80)
    scopes = _extract_xml_tag_ns(xml, "Scopes")
    nm = re.search(r"onvif://www\.onvif\.org/name/([^\s<]+)", scopes)
    model = nm.group(1).replace("%20", " ") if nm else "ONVIF 设备"
    return DiscoveredDevice(
        vendor="ONVIF",
        model=model,
        ip=ip,
        port=port,
        http_port=port,
        activated=True,
        protocol="onvif",
        discovered_via="ONVIF",
    )


def _send_multicast_per_nic(
    group_ip: str,
    port: int,
    payload: bytes,
    timeout: float,
    nic_ips: Optional[List[str]] = None,
    log_cb: Optional[Callable[[str], None]] = None,
    also_broadcast: bool = True,
) -> List[Tuple[bytes, Tuple[str, int]]]:
    """Bind UDP sockets per NIC IP; on Linux also listen on 0.0.0.0:port for multicast/broadcast replies."""
    target_nics = nic_ips if nic_ips else (list_local_ipv4_nics() or ["0.0.0.0"])
    sockets: List[socket.socket] = []
    responses: List[Tuple[bytes, Tuple[str, int]]] = []

    if sys.platform != "win32":
        # On Linux, sockets bound to a specific unicast IP drop multicast/broadcast replies.
        # Open a 0.0.0.0:port receiver joined to group_ip on each target NIC.
        try:
            mcast_rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            mcast_rx.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                try:
                    mcast_rx.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
                except Exception:
                    pass
            mcast_rx.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            mcast_rx.bind(("0.0.0.0", port))
            for local_ip in target_nics:
                if local_ip != "0.0.0.0":
                    try:
                        mreq = socket.inet_aton(group_ip) + socket.inet_aton(local_ip)
                        mcast_rx.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
                    except Exception:
                        pass
            mcast_rx.settimeout(0.05)
            sockets.append(mcast_rx)
        except Exception as exc:
            if log_cb:
                log_cb(tr("disccore.udp_listen_fail", port=port, err=exc))

    for local_ip in target_nics:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, struct.pack("b", 4))
            if sys.platform != "win32":
                sock.bind((local_ip, 0))
            else:
                try:
                    sock.bind((local_ip, port))
                except OSError:
                    sock.bind((local_ip, 0))
            if local_ip != "0.0.0.0":
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(local_ip))
                if sys.platform == "win32":
                    try:
                        mreq = socket.inet_aton(group_ip) + socket.inet_aton(local_ip)
                        sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
                    except Exception:
                        pass
            sock.settimeout(0.05)
            sock.sendto(payload, (group_ip, port))
            if also_broadcast:
                try:
                    sock.sendto(payload, ("255.255.255.255", port))
                except Exception:
                    pass
            sockets.append(sock)
            if log_cb:
                log_cb(tr("disccore.udp_sent", local_ip=local_ip, port=port, group_ip=group_ip))
        except Exception as exc:
            if log_cb:
                log_cb(tr("disccore.udp_bind_fail", local_ip=local_ip, port=port, err=exc))

    deadline = time.monotonic() + max(0.5, timeout)
    try:
        while time.monotonic() < deadline and sockets:
            for sock in sockets:
                try:
                    data, addr = sock.recvfrom(16384)
                    responses.append((data, addr))
                except socket.timeout:
                    continue
                except Exception:
                    continue
    finally:
        for sock in sockets:
            try:
                sock.close()
            except Exception:
                pass
    return responses


def _ensure_dahua_sdk(log_cb: Optional[Callable[[str], None]] = None) -> bool:
    global _DAHUA_SDK_READY, _DAHUA_NETSDK
    if _DAHUA_SDK_READY:
        return True
    base = _app_base_dir()
    plat_dir = "win64" if sys.platform == "win32" else "linux64"
    sdk_dir = os.path.join(base, "sdk", "dahua", plat_dir)
    if os.path.isdir(sdk_dir):
        if base not in sys.path:
            sys.path.insert(0, base)
        if hasattr(os, "add_dll_directory"):
            try:
                os.add_dll_directory(sdk_dir)
            except Exception:
                pass
        try:
            from adapters.dahua.NetSDK.NetSDK import NetClient

            nc = NetClient()
            if getattr(nc, "sdk", None) is not None:
                nc.InitEx()
                _DAHUA_NETSDK = nc
                _DAHUA_SDK_READY = True
                if log_cb:
                    log_cb(f"[Dahua] 已加载 dhnetsdk.dll ({sdk_dir})")
                return True
        except Exception as exc:
            if log_cb:
                log_cb(f"[Dahua] 加载 dhnetsdk.dll 失败: {exc}")
    return False


def discover_hikvision_sadp(
    timeout: float = 2.0,
    nic_ips: Optional[List[str]] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> List[DiscoveredDevice]:
    probe_uuid = str(uuid.uuid4()).upper()
    xml = (
        f'<?xml version="1.0" encoding="utf-8"?>'
        f"<Probe><Uuid>{probe_uuid}</Uuid><Types>inquiry</Types></Probe>"
    ).encode("utf-8")
    devices: List[DiscoveredDevice] = []
    for raw, addr in _send_multicast_per_nic(SADP_MULTICAST_IP, SADP_PORT, xml, timeout, nic_ips, log_cb):
        dev = parse_hikvision_sadp_xml(raw.decode("utf-8", errors="replace"))
        if dev:
            if not dev.ip and addr:
                dev.ip = addr[0]
            devices.append(dev)
    return devices


def discover_dahua(
    timeout: float = 2.0,
    nic_ip: Optional[str] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> List[DiscoveredDevice]:
    if not _ensure_dahua_sdk(log_cb):
        return []

    found: List[DiscoveredDevice] = []
    try:
        from adapters.dahua.NetSDK.SDK_Callback import fSearchDevicesCBEx
        from adapters.dahua.NetSDK.SDK_Struct import (
            DEVICE_NET_INFO_EX2,
            NET_IN_STARTSERACH_DEVICE,
            NET_OUT_STARTSERACH_DEVICE,
        )

        @fSearchDevicesCBEx
        def _cb(lSearchHandle, pDevNetInfo, pUserData):
            if not pDevNetInfo:
                return
            net_info_ex2 = DEVICE_NET_INFO_EX2()
            ctypes.memmove(
                ctypes.byref(net_info_ex2),
                ctypes.byref(pDevNetInfo.contents),
                ctypes.sizeof(DEVICE_NET_INFO_EX2),
            )
            info = net_info_ex2.stuDevInfo
            ip = bytes(info.szIP).split(b"\x00", 1)[0].decode("utf-8", errors="replace").strip()
            mac = bytes(info.szMac).split(b"\x00", 1)[0].decode("utf-8", errors="replace").strip()
            sn = bytes(info.szSerialNo).split(b"\x00", 1)[0].decode("utf-8", errors="replace").strip()
            model = bytes(info.szDetailType).split(b"\x00", 1)[0].decode("utf-8", errors="replace").strip()
            if not model:
                model = bytes(info.szDeviceType).split(b"\x00", 1)[0].decode("utf-8", errors="replace").strip()
            mask = bytes(info.szSubmask).split(b"\x00", 1)[0].decode("utf-8", errors="replace").strip() or "255.255.255.0"
            gw = bytes(info.szGateway).split(b"\x00", 1)[0].decode("utf-8", errors="replace").strip()
            # bit0~1: 0=老设备(无需初始化), 1=未初始化账号, 2=已初始化账户
            init_bits = int(info.byInitStatus) & 0x03
            activated = init_bits != 1
            if log_cb:
                log_cb(
                    tr(
                        "disccore.dahua_found",
                        ip=ip,
                        mac=mac,
                        init_status=f"0x{int(info.byInitStatus):02x}",
                        init_bits=init_bits,
                        activated=activated,
                    )
                )
            found.append(
                DiscoveredDevice(
                    mac=mac,
                    serial_no=sn,
                    vendor="大华/乐橙",
                    model=model or "Dahua/Imou Device",
                    ip=ip,
                    port=int(info.nPort or 37777),
                    http_port=int(info.nHttpPort or 80),
                    netmask=mask,
                    gateway=gw,
                    activated=activated,
                    dhcp=bool(info.bDhcpEn),
                    protocol="dahua",
                    discovered_via="DAHUA",
                    raw_handle=net_info_ex2,
                )
            )

        in_buf = NET_IN_STARTSERACH_DEVICE()
        in_buf.dwSize = ctypes.sizeof(in_buf)
        in_buf.cbSearchDevices = _cb
        if nic_ip and nic_ip != "0.0.0.0":
            in_buf.szLocalIp = nic_ip.encode("utf-8")[:63]
        out_buf = NET_OUT_STARTSERACH_DEVICE()
        out_buf.dwSize = ctypes.sizeof(out_buf)

        handle = _DAHUA_NETSDK.StartSearchDevicesEx(in_buf, out_buf)
        if handle:
            time.sleep(max(1.0, timeout))
            _DAHUA_NETSDK.StopSearchDevices(handle)
        if log_cb:
            log_cb(tr("disccore.dahua_search_done", count=len(found)))
    except Exception as exc:
        if log_cb:
            log_cb(tr("disccore.dahua_search_err", err=exc))
    return found


def discover_onvif_ws(
    timeout: float = 1.8,
    nic_ips: Optional[List[str]] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> List[DiscoveredDevice]:
    msg_id = f"urn:uuid:{uuid.uuid4()}"
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope" '
        'xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing" '
        'xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" '
        'xmlns:dn="http://www.onvif.org/ver10/network/wsdl">'
        f"<e:Header><w:MessageID>{msg_id}</w:MessageID>"
        "<w:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To>"
        '<w:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action></e:Header>'
        "<e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body>"
        "</e:Envelope>"
    ).encode("utf-8")
    devices: List[DiscoveredDevice] = []
    for raw, addr in _send_multicast_per_nic(ONVIF_MULTICAST_IP, ONVIF_PORT, xml, timeout, nic_ips, log_cb):
        dev = parse_onvif_probe_match_xml(raw.decode("utf-8", errors="replace"))
        if dev:
            if not dev.ip and addr:
                dev.ip = addr[0]
            devices.append(dev)
    return devices


def discover_all(
    timeout: float = 2.5,
    nic_ips: Optional[List[str]] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> List[DiscoveredDevice]:
    """Run SADP, Dahua NetSDK, and ONVIF discovery and deduplicate by MAC/IP."""
    found: dict[str, DiscoveredDevice] = {}
    for dev in discover_hikvision_sadp(timeout=timeout, nic_ips=nic_ips, log_cb=log_cb):
        found[dev.unique_key()] = dev

    dahua_nics = nic_ips if nic_ips else (list_local_ipv4_nics() or [None])
    per_nic_to = max(0.8, (timeout * 0.8) / max(1, len(dahua_nics)))
    for d_nic in dahua_nics:
        for dev in discover_dahua(timeout=per_nic_to, nic_ip=d_nic, log_cb=log_cb):
            if dev.unique_key() not in found:
                found[dev.unique_key()] = dev

    for dev in discover_onvif_ws(timeout=max(1.0, timeout * 0.6), nic_ips=nic_ips, log_cb=log_cb):
        if not any(existing.ip == dev.ip for existing in found.values()):
            found[dev.unique_key()] = dev
    return list(found.values())


def _send_sadp_command(
    xml: str,
    timeout: float = 3.5,
    nic_ips: Optional[List[str]] = None,
    log_cb: Optional[Callable[[str], None]] = None,
    match_uuid: Optional[str] = None,
) -> Optional[str]:
    resps = _send_multicast_per_nic(
        SADP_MULTICAST_IP,
        SADP_PORT,
        xml.encode("utf-8"),
        timeout=timeout,
        nic_ips=nic_ips,
        log_cb=log_cb,
        also_broadcast=False,
    )
    matched_txt: Optional[str] = None
    fallback_txt: Optional[str] = None
    for raw, _addr in resps:
        txt = raw.decode("utf-8", errors="replace")
        if "<ProbeMatch>" in txt or "<Result>" in txt or "<ErrorCode>" in txt:
            if match_uuid and match_uuid.upper() in txt.upper():
                # Keep the latest matching response (e.g. if multiple NICs reach the same camera during exchangecode)
                matched_txt = txt
            elif fallback_txt is None:
                fallback_txt = txt
    if matched_txt:
        if log_cb:
            log_cb(f"[SADP 响应] {matched_txt[:260]}")
        return matched_txt
    if fallback_txt and not match_uuid:
        if log_cb:
            log_cb(f"[SADP 响应] {fallback_txt[:260]}")
        return fallback_txt
    if fallback_txt and log_cb:
        log_cb(f"[SADP 响应(未匹配UUID)] {fallback_txt[:260]}")
    return None if match_uuid else fallback_txt


def _sadp_aes_ecb_encrypt(aes_key: bytes, data: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    key = aes_key[:16].ljust(16, b"\x00")
    cipher = Cipher(algorithms.AES(key), modes.ECB())
    enc = cipher.encryptor()
    return enc.update(data) + enc.finalize()


def _sadp_aes_cbc_encrypt(aes_key: bytes, data: bytes, iv: bytes = b"\x00" * 16) -> bytes:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    key = aes_key[:16].ljust(16, b"\x00")
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv[:16].ljust(16, b"\x00")))
    enc = cipher.encryptor()
    return enc.update(data) + enc.finalize()


def _pkcs7_pad_16(data: bytes) -> bytes:
    pad_len = 16 - (len(data) % 16)
    return data + bytes([pad_len] * pad_len)


def _zero_pad_16(data: bytes) -> bytes:
    if len(data) == 0:
        return b"\x00" * 16
    rem = len(data) % 16
    return data if rem == 0 else data + b"\x00" * (16 - rem)


def _sadp_exchange_aes_key(
    mac: str,
    nic_ips: Optional[List[str]] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Optional[bytes]:
    """Perform SADP v2/v3 RSA-1024 exchangecode handshake to obtain 16-byte AES session key."""
    if not mac:
        return None
    try:
        os.environ.setdefault("CRYPTOGRAPHY_OPENSSL_NO_LEGACY", "1")
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import padding as asym_padding, rsa

        private_key = rsa.generate_private_key(public_exponent=65537, key_size=1024)
        pub_der = private_key.public_key().public_bytes(
            encoding=serialization.Encoding.DER,
            format=serialization.PublicFormat.PKCS1,
        )
        pub_b64 = base64.b64encode(pub_der).decode("ascii")
        uid = str(uuid.uuid4()).upper()
        xml = (
            '<?xml version="1.0" encoding="utf-8"?>'
            f"<Probe><Uuid>{uid}</Uuid><MAC>{mac}</MAC>"
            f"<Types>exchangecode</Types><Code>{pub_b64}</Code></Probe>"
        )
        resp = _send_sadp_command(xml, timeout=3.0, nic_ips=nic_ips, log_cb=log_cb, match_uuid=uid)
        if not resp or "<Result>success</Result>" not in resp:
            return None
        code_b64 = _extract_xml_tag(resp, "Code")
        if not code_b64:
            return None
        enc_key = base64.b64decode(code_b64)
        aes_key = private_key.decrypt(enc_key, asym_padding.PKCS1v15())
        if log_cb:
            is_hex = len(aes_key) == 32 and all(b in b"0123456789abcdefABCDEF" for b in aes_key)
            log_cb(f"[SADP] exchangecode 密钥交换成功 (key_len={len(aes_key)}, ascii_hex={is_hex})")
        return aes_key
    except Exception as exc:
        if log_cb:
            log_cb(f"[SADP] exchangecode 异常: {exc}")
        return None


def _derive_sadp_aes_key_and_prefix(aes_key: bytes) -> Tuple[bytes, bytes]:
    """Decode 32-byte ASCII hex session key from exchangecode into (16B AES-128 key, 16B challenge prefix)."""
    if len(aes_key) == 32:
        try:
            txt = aes_key.decode("ascii").strip()
            if len(txt) == 32 and all(c in "0123456789abcdefABCDEF" for c in txt):
                return bytes.fromhex(txt), aes_key[:16]
        except Exception:
            pass
    key16 = aes_key[:16].ljust(16, b"\x00")
    return key16, key16


def _sadp_encrypted_activate(
    device: DiscoveredDevice,
    admin_password: str,
    nic_ips: Optional[List[str]] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Tuple[bool, str]:
    pwd_bytes = admin_password.encode("utf-8")
    p_zero = _zero_pad_16(pwd_bytes)
    p_pkcs7 = _pkcs7_pad_16(pwd_bytes)

    def _build_candidates(aes_key: bytes) -> List[Tuple[str, bytes]]:
        raw16 = aes_key[:16].ljust(16, b"\x00")
        raw_iv = aes_key[16:32].ljust(16, b"\x00") if len(aes_key) >= 32 else b"\x00" * 16
        hex16, hex_prefix = _derive_sadp_aes_key_and_prefix(aes_key)
        return [
            ("ecb_raw16_prefix_zero", _sadp_aes_ecb_encrypt(raw16, raw16 + p_zero)),
            ("cbc_raw16_prefix_zero", _sadp_aes_cbc_encrypt(raw16, raw16 + p_zero)),
            ("ecb_hex16_prefix_zero", _sadp_aes_ecb_encrypt(hex16, hex_prefix + p_zero)),
            ("cbc_hex16_prefix_zero", _sadp_aes_cbc_encrypt(hex16, hex_prefix + p_zero)),
            ("cbc_raw16_iv2_prefix_zero", _sadp_aes_cbc_encrypt(raw16, raw16 + p_zero, iv=raw_iv)),
            ("ecb_raw16_zero", _sadp_aes_ecb_encrypt(raw16, p_zero)),
            ("ecb_raw16_pkcs7", _sadp_aes_ecb_encrypt(raw16, p_pkcs7)),
        ]

    last_resp = ""
    # Fetch fresh exchangecode key per attempt in case camera invalidates single-use key on first failure.
    for idx in range(7):
        aes_key = _sadp_exchange_aes_key(device.mac, nic_ips=nic_ips, log_cb=log_cb)
        if not aes_key:
            return False, tr("disccore.sadp_no_aes_key")
        mode_name, enc_bytes = _build_candidates(aes_key)[idx]
        enc_b64 = base64.b64encode(enc_bytes).decode("ascii")
        uid = str(uuid.uuid4()).upper()
        xml = (
            '<?xml version="1.0" encoding="utf-8"?>'
            f"<Probe><Uuid>{uid}</Uuid><MAC>{device.mac}</MAC>"
            f"<Types>activate</Types><Password>{enc_b64}</Password></Probe>"
        )
        resp = _send_sadp_command(xml, timeout=3.0, nic_ips=nic_ips, log_cb=log_cb, match_uuid=uid)
        last_resp = resp or ""
        if resp and ("<Result>success</Result>" in resp or "<Activated>true</Activated>" in resp):
            return True, tr("disccore.hik_sadp_enc_act_ok", ip=device.ip, mode=mode_name)
    err_desc = _extract_xml_tag(last_resp, "ErrorDescription") or _extract_xml_tag(last_resp, "Result")
    return False, tr("disccore.sadp_enc_act_fail", reason=err_desc or tr("disccore.no_response"))


def _build_isapi_ipv4_xml(new_ip: str, netmask: str, gateway: str) -> str:
    gw_block = f"<DefaultGateway><ipAddress>{gateway}</ipAddress></DefaultGateway>" if gateway else ""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<IPAddress><ipVersion>v4</ipVersion><addressingType>static</addressingType>"
        f"<ipAddress>{new_ip}</ipAddress><subnetMask>{netmask}</subnetMask>"
        f"{gw_block}</IPAddress>"
    )


def _isapi_modify_ip(
    device: DiscoveredDevice,
    new_ip: str,
    netmask: str,
    gateway: str,
    admin_password: str,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Tuple[bool, str]:
    if not device.ip or not admin_password:
        return False, tr("disccore.isapi_missing_cred")
    url = f"http://{device.ip}:{device.http_port or 80}/ISAPI/System/Network/interfaces/1/ipAddress"
    body = _build_isapi_ipv4_xml(new_ip, netmask, gateway).encode("utf-8")
    try:
        mgr = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        mgr.add_password(None, url, "admin", admin_password)
        opener = urllib.request.build_opener(urllib.request.HTTPDigestAuthHandler(mgr))
        req = urllib.request.Request(url, data=body, method="PUT")
        req.add_header("Content-Type", "application/xml")
        with opener.open(req, timeout=3.5) as resp:
            txt = resp.read().decode("utf-8", errors="replace")
            if log_cb:
                log_cb(f"[ISAPI PUT {url}] {resp.status} {txt[:160]}")
            if resp.status in (200, 201):
                device.ip = new_ip
                device.netmask = netmask
                device.gateway = gateway
                return True, tr("disccore.isapi_ip_ok", ip=new_ip)
    except Exception as exc:
        if log_cb:
            log_cb(f"[ISAPI PUT {url}] {tr('common.failed')}: {exc}")
    return False, tr("disccore.isapi_ip_fail")


def activate_device(
    device: DiscoveredDevice,
    admin_password: str,
    nic_ips: Optional[List[str]] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Tuple[bool, str]:
    """Activate an unactivated Hikvision or Dahua camera."""
    if not admin_password or len(admin_password) < 8:
        return False, tr("disccore.act_pwd_too_short")

    if device.protocol == "dahua" and (device.raw_handle is not None or device.mac) and _ensure_dahua_sdk(log_cb):
        try:
            from adapters.dahua.NetSDK.SDK_Struct import NET_IN_INIT_DEVICE_ACCOUNT, NET_OUT_INIT_DEVICE_ACCOUNT

            raw_info = getattr(device.raw_handle, "stuDevInfo", device.raw_handle)
            in_p = NET_IN_INIT_DEVICE_ACCOUNT()
            in_p.dwSize = ctypes.sizeof(in_p)
            if raw_info is not None and getattr(raw_info, "szMac", None):
                in_p.szMac = raw_info.szMac
            else:
                in_p.szMac = (device.mac or "").encode("utf-8")[:39]
            in_p.szUserName = b"admin"
            in_p.szPwd = admin_password.encode("utf-8")[:127]
            in_p.byPwdResetWay = int(getattr(raw_info, "byPwdResetWay", 0) or 0) if raw_info is not None else 0
            out_p = NET_OUT_INIT_DEVICE_ACCOUNT()
            out_p.dwSize = ctypes.sizeof(out_p)
            ok = bool(_DAHUA_NETSDK.InitDevAccount(in_p, out_p, 5000, None))
            if ok:
                device.activated = True
                return True, tr("disccore.dahua_act_ok", ip=device.ip)
            err = _DAHUA_NETSDK.GetLastError()
            if log_cb:
                log_cb(f"[Dahua] InitDevAccount {tr('common.failed')} err={err}")
            return False, tr("disccore.dahua_act_fail", err=err)
        except Exception as exc:
            return False, tr("disccore.dahua_act_err", err=exc)

    if device.protocol != "hikvision":
        return False, tr("disccore.act_proto_unsupported", proto=device.protocol)

    sadp = _load_hik_sadp_dll(log_cb)
    if sadp is not None and device.serial_no:
        cb_type = ctypes.CFUNCTYPE(None, ctypes.POINTER(_SADP_DEVICE_INFO), ctypes.c_void_p)

        @cb_type
        def _noop_cb(_p, _u):
            pass

        try:
            sadp.SADP_Start_V30(_noop_cb, 0, None)
            if hasattr(sadp, "SADP_SendInquiry"):
                sadp.SADP_SendInquiry()
                time.sleep(0.8)
            ok = bool(sadp.SADP_ActivateDevice(device.serial_no.encode("utf-8"), admin_password.encode("utf-8")))
            err = sadp.SADP_GetLastError() if hasattr(sadp, "SADP_GetLastError") else 0
            sadp.SADP_Stop()
            if ok:
                device.activated = True
                return True, f"海康设备 {device.ip} (Sadp.dll) 激活成功"
            if log_cb:
                log_cb(f"[HikSADP] SADP_ActivateDevice 失败 err={err}")
        except Exception as exc:
            if log_cb:
                log_cb(f"[HikSADP] SADP_ActivateDevice 异常: {exc}")
            try:
                sadp.SADP_Stop()
            except Exception:
                pass

    # 1. Try pure-Python SADP exchangecode + AES encrypted activation (cross-subnet L2 multicast!)
    ok_enc, msg_enc = _sadp_encrypted_activate(device, admin_password, nic_ips=nic_ips, log_cb=log_cb)
    if ok_enc:
        device.activated = True
        return True, msg_enc

    # 2. Legacy plaintext SADP XML fallback (older unencrypted firmware)
    uid = str(uuid.uuid4()).upper()
    xml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        f"<Probe><Uuid>{uid}</Uuid><Types>activate</Types>"
        f"<MAC>{device.mac}</MAC>"
        f"<Password>{admin_password}</Password><PW>{admin_password}</PW></Probe>"
    )
    resp = _send_sadp_command(xml, timeout=3.5, nic_ips=nic_ips, log_cb=log_cb, match_uuid=uid)
    if resp and ("<Result>success</Result>" in resp or "<Activated>true</Activated>" in resp):
        device.activated = True
        return True, tr("disccore.act_ok_mac", ip=device.ip, mac=device.mac)
    err_desc = _extract_xml_tag(resp or "", "ErrorDescription") or _extract_xml_tag(resp or "", "Result")

    # Fallback 1: HCNetSDK NET_DVR_ActivateDevice (handles encrypted activation when IP is reachable)
    ok_hc, msg_hc = _hcnetsdk_activate_device(device, admin_password, log_cb=log_cb)
    if ok_hc:
        device.activated = True
        return True, msg_hc

    # Fallback 2: ISAPI PUT /ISAPI/System/activate (when HTTP port is reachable on same subnet)
    ok_isapi, msg_isapi = _isapi_activate_device(device, admin_password, log_cb=log_cb)
    if ok_isapi:
        device.activated = True
        return True, msg_isapi

    if device.encrypted_sadp or err_desc == "failed":
        return (
            False,
            tr(
                "disccore.act_need_enc",
                ip=device.ip,
                err_desc=err_desc or tr("disccore.no_response"),
                msg_hc=msg_hc,
                msg_isapi=msg_isapi,
            ),
        )
    return False, tr("disccore.act_no_confirm", ip=device.ip, reason=err_desc or tr("disccore.act_check_pwd_l2"))


class _NET_DVR_ACTIVATECFG(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.c_uint32),
        ("sPassword", ctypes.c_ubyte * 16),
        ("byRes", ctypes.c_ubyte * 108),
    ]


def _hcnetsdk_activate_device(
    device: DiscoveredDevice,
    admin_password: str,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Tuple[bool, str]:
    if not device.ip:
        return False, "HCNetSDK 缺少设备 IP"
    plat_dir = "win64" if sys.platform == "win32" else "linux64"
    lib_name = "HCNetSDK.dll" if sys.platform == "win32" else "libhcnetsdk.so"
    sdk_dir = os.path.join(_app_base_dir(), "sdk", "hikvision", plat_dir)
    dll_path = os.path.join(sdk_dir, lib_name)
    if not os.path.isfile(dll_path):
        return False, f"未找到 {lib_name}"
    try:
        if hasattr(os, "add_dll_directory"):
            os.add_dll_directory(sdk_dir)
        hc = ctypes.WinDLL(dll_path) if sys.platform == "win32" else ctypes.CDLL(dll_path)
        if not hasattr(hc, "NET_DVR_ActivateDevice"):
            return False, f"{lib_name} 无 NET_DVR_ActivateDevice"
        hc.NET_DVR_Init()
        try:
            cfg = _NET_DVR_ACTIVATECFG()
            cfg.dwSize = ctypes.sizeof(cfg)
            pwd_bytes = admin_password.encode("utf-8")[:15]
            for i, b in enumerate(pwd_bytes):
                cfg.sPassword[i] = b
            ok = bool(
                hc.NET_DVR_ActivateDevice(
                    device.ip.encode("utf-8"),
                    ctypes.c_uint16(int(device.port or 8000)),
                    ctypes.byref(cfg),
                )
            )
            err = hc.NET_DVR_GetLastError()
            if log_cb:
                log_cb(f"[HCNetSDK] NET_DVR_ActivateDevice({device.ip}:{device.port or 8000}) ok={ok} err={err}")
            if ok:
                return True, f"海康设备 {device.ip} (HCNetSDK) 激活成功"
            return False, f"HCNetSDK 激活失败 err={err}"
        finally:
            hc.NET_DVR_Cleanup()
    except Exception as exc:
        if log_cb:
            log_cb(f"[HCNetSDK] NET_DVR_ActivateDevice 异常: {exc}")
        return False, f"HCNetSDK 激活异常: {exc}"


def _isapi_activate_device(
    device: DiscoveredDevice,
    admin_password: str,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Tuple[bool, str]:
    if not device.ip:
        return False, "ISAPI 缺少设备 IP"
    url = f"http://{device.ip}:{device.http_port or 80}/ISAPI/System/activate"
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f"<ActivateInfo><password>{admin_password}</password></ActivateInfo>"
    ).encode("utf-8")
    try:
        req = urllib.request.Request(url, data=body, method="PUT")
        req.add_header("Content-Type", "application/xml")
        with urllib.request.urlopen(req, timeout=3.5) as resp:
            txt = resp.read().decode("utf-8", errors="replace")
            if log_cb:
                log_cb(f"[ISAPI PUT {url}] {resp.status} {txt[:160]}")
            if resp.status in (200, 201):
                return True, f"海康设备 {device.ip} (ISAPI) 激活成功"
    except Exception as exc:
        if log_cb:
            log_cb(f"[ISAPI PUT {url}] 失败: {exc}")
        return False, f"ISAPI 激活失败: {exc}"
    return False, "ISAPI 激活未返回成功"


def modify_device_ip(
    device: DiscoveredDevice,
    new_ip: str,
    netmask: str = "255.255.255.0",
    gateway: str = "",
    admin_password: str = "",
    nic_ips: Optional[List[str]] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Tuple[bool, str]:
    """Modify device IPv4 settings via Sadp.dll / SADP XML / ISAPI / Dahua NetSDK."""
    new_ip = (new_ip or "").strip()
    if not new_ip:
        return False, tr("disccore.new_ip_empty")
    mask = (netmask or "255.255.255.0").strip()
    gw = (gateway or "").strip()

    if device.protocol == "dahua" and (device.raw_handle is not None or device.mac) and _ensure_dahua_sdk(log_cb):
        try:
            from adapters.dahua.NetSDK.SDK_Struct import (
                DEVICE_NET_INFO_EX2,
                NET_IN_MODIFY_IP,
                NET_OUT_MODIFY_IP,
            )

            in_m = NET_IN_MODIFY_IP()
            in_m.dwSize = ctypes.sizeof(in_m)
            if isinstance(device.raw_handle, DEVICE_NET_INFO_EX2):
                ctypes.memmove(
                    ctypes.byref(in_m.stuDevNetInfo),
                    ctypes.byref(device.raw_handle),
                    ctypes.sizeof(DEVICE_NET_INFO_EX2),
                )
            elif device.raw_handle is not None and hasattr(device.raw_handle, "szMac"):
                ctypes.memmove(
                    ctypes.byref(in_m.stuDevNetInfo.stuDevInfo),
                    ctypes.byref(device.raw_handle),
                    ctypes.sizeof(in_m.stuDevNetInfo.stuDevInfo),
                )
            else:
                in_m.stuDevNetInfo.stuDevInfo.szMac = (device.mac or "").encode("utf-8")[:39]
                in_m.stuDevNetInfo.stuDevInfo.nPort = int(device.port or 37777)
                in_m.stuDevNetInfo.stuDevInfo.nHttpPort = int(device.http_port or 80)

            stu = in_m.stuDevNetInfo.stuDevInfo
            stu.iIPVersion = 4
            stu.szIP = new_ip.encode("utf-8")[:63]
            stu.szSubmask = mask.encode("utf-8")[:63]
            if gw:
                stu.szGateway = gw.encode("utf-8")[:63]
            stu.szUserName = b"admin"
            pwd_bytes = (admin_password or "").encode("utf-8")[:63]
            stu.szPassWord = pwd_bytes
            stu.bNewWordLen = 1
            stu.szNewPassWord = pwd_bytes
            stu.bDhcpEn = 0
            out_m = NET_OUT_MODIFY_IP()
            out_m.dwSize = ctypes.sizeof(out_m)
            ok = bool(_DAHUA_NETSDK.ModifyDeviceEx(in_m, out_m, 5000))
            if ok:
                device.ip = new_ip
                device.netmask = mask
                device.gateway = gw
                device.dhcp = False
                return True, tr("disccore.dahua_ip_ok", ip=new_ip)
            err = _DAHUA_NETSDK.GetLastError()
            if log_cb:
                log_cb(f"[Dahua] ModifyDeviceEx {tr('common.failed')} err={err}")
            return False, tr("disccore.dahua_ip_fail", err=err)
        except Exception as exc:
            return False, tr("disccore.dahua_ip_err", err=exc)

    if device.protocol != "hikvision":
        return False, tr("disccore.ip_proto_unsupported", proto=device.protocol)

    sadp = _load_hik_sadp_dll(log_cb)
    if sadp is not None and device.mac:
        cb_type = ctypes.CFUNCTYPE(None, ctypes.POINTER(_SADP_DEVICE_INFO), ctypes.c_void_p)

        @cb_type
        def _noop_cb(_p, _u):
            pass

        try:
            sadp.SADP_Start_V30(_noop_cb, 0, None)
            if hasattr(sadp, "SADP_SendInquiry"):
                sadp.SADP_SendInquiry()
                time.sleep(0.8)
            net_p = _SADP_DEV_NET_PARAM()
            net_p.szIPv4Address = new_ip.encode("utf-8")[:15]
            net_p.szIPv4SubNetMask = mask.encode("utf-8")[:15]
            net_p.szIPv4Gateway = gw.encode("utf-8")[:15]
            net_p.szIPv6Address = (device.ipv6_address or "::").encode("utf-8")[:127]
            net_p.szIPv6Gateway = (device.ipv6_gateway or "::").encode("utf-8")[:127]
            net_p.wPort = int(device.port or 8000)
            net_p.byIPv6MaskLen = int(device.ipv6_mask_len or 0)
            net_p.byDhcpEnable = 0
            net_p.wHttpPort = int(device.http_port or 80)
            ok = bool(
                sadp.SADP_ModifyDeviceNetParam(
                    device.mac.encode("utf-8"),
                    (admin_password or "").encode("utf-8"),
                    ctypes.byref(net_p),
                )
            )
            err = sadp.SADP_GetLastError() if hasattr(sadp, "SADP_GetLastError") else 0
            sadp.SADP_Stop()
            if ok:
                device.ip = new_ip
                device.netmask = mask
                device.gateway = gw
                return True, f"海康 Sadp.dll 改 IP 成功: {new_ip}"
            err_text = _sadp_err_desc(err)
            if log_cb:
                log_cb(f"[HikSADP] SADP_ModifyDeviceNetParam 失败 err={err} ({err_text})")
            if err in (2007, 2009, 2010, 2014):
                return False, f"海康 Sadp.dll 改 IP 失败: {err_text} (err={err})"
        except Exception as exc:
            if log_cb:
                log_cb(f"[HikSADP] SADP_ModifyDeviceNetParam 异常: {exc}")
            try:
                sadp.SADP_Stop()
            except Exception:
                pass

    # 1. Pure-Python SADP update with Base64(MD5(password)) (matches official Sadp.dll Packet #16)
    import hashlib

    md5_pwd_b64 = base64.b64encode(hashlib.md5((admin_password or "").encode("utf-8")).digest()).decode("ascii")
    uid = str(uuid.uuid4()).upper()
    xml_md5 = (
        '<?xml version="1.0" encoding="utf-8"?>'
        f"<Probe><Uuid>{uid}</Uuid><Types>update</Types><PWErrorParse>true</PWErrorParse>"
        f"<MAC>{device.mac}</MAC><Password>{md5_pwd_b64}</Password>"
        f"<IPv4Address>{new_ip}</IPv4Address><CommandPort>{device.port or 8000}</CommandPort>"
        f"<IPv4SubnetMask>{mask}</IPv4SubnetMask><IPv4Gateway>{gw}</IPv4Gateway>"
        f"<IPv6Address>{device.ipv6_address or '::'}</IPv6Address>"
        f"<IPv6Gateway>{device.ipv6_gateway or '::'}</IPv6Gateway>"
        f"<IPv6MaskLen>{device.ipv6_mask_len}</IPv6MaskLen>"
        f"<DHCP>false</DHCP><HttpPort>{device.http_port or 80}</HttpPort></Probe>"
    )
    resp = _send_sadp_command(xml_md5, timeout=2.5, nic_ips=nic_ips, log_cb=log_cb, match_uuid=uid)
    if resp and ("<Result>success</Result>" in resp or new_ip in resp):
        device.ip = new_ip
        device.netmask = mask
        device.gateway = gw
        return True, tr("disccore.sadp_ip_ok", ip=new_ip)

    # 2. Pure-Python SADP exchangecode + AES encrypted update fallback (newer firmware)
    aes_key = _sadp_exchange_aes_key(device.mac, nic_ips=nic_ips, log_cb=log_cb)
    if aes_key:
        pwd_bytes = (admin_password or "").encode("utf-8")
        raw16 = aes_key[:16].ljust(16, b"\x00")
        hex16, _prefix16 = _derive_sadp_aes_key_and_prefix(aes_key)
        p_zero = _zero_pad_16(pwd_bytes)
        p_pkcs7 = _pkcs7_pad_16(pwd_bytes)
        for enc_bytes in (
            _sadp_aes_cbc_encrypt(raw16, p_zero),
            _sadp_aes_ecb_encrypt(hex16, p_zero),
            _sadp_aes_ecb_encrypt(raw16, p_pkcs7),
            _sadp_aes_ecb_encrypt(hex16, p_pkcs7),
        ):
            enc_b64 = base64.b64encode(enc_bytes).decode("ascii")
            uid = str(uuid.uuid4()).upper()
            xml = (
                '<?xml version="1.0" encoding="utf-8"?>'
                f"<Probe><Uuid>{uid}</Uuid><Types>update</Types><PWErrorParse>true</PWErrorParse>"
                f"<MAC>{device.mac}</MAC><Password>{enc_b64}</Password>"
                f"<IPv4Address>{new_ip}</IPv4Address><CommandPort>{device.port or 8000}</CommandPort>"
                f"<IPv4SubnetMask>{mask}</IPv4SubnetMask><IPv4Gateway>{gw}</IPv4Gateway>"
                f"<IPv6Address>{device.ipv6_address or '::'}</IPv6Address>"
                f"<IPv6Gateway>{device.ipv6_gateway or '::'}</IPv6Gateway>"
                f"<IPv6MaskLen>{device.ipv6_mask_len}</IPv6MaskLen>"
                f"<DHCP>false</DHCP><HttpPort>{device.http_port or 80}</HttpPort></Probe>"
            )
            resp = _send_sadp_command(xml, timeout=2.5, nic_ips=nic_ips, log_cb=log_cb, match_uuid=uid)
            if resp and ("<Result>success</Result>" in resp or new_ip in resp):
                device.ip = new_ip
                device.netmask = mask
                device.gateway = gw
                return True, tr("disccore.sadp_enc_ip_ok", ip=new_ip)

    # 2. Legacy Base64 / plaintext <PW> fallback
    b64_pwd = base64.b64encode((admin_password or "").encode("utf-8")).decode("ascii")
    for pw_val in (b64_pwd, admin_password or ""):
        uid = str(uuid.uuid4()).upper()
        xml = (
            '<?xml version="1.0" encoding="utf-8"?>'
            f"<Probe><Uuid>{uid}</Uuid><Types>update</Types>"
            f"<MAC>{device.mac}</MAC><PW>{pw_val}</PW>"
            f"<IPv4Address>{new_ip}</IPv4Address><IPv4SubnetMask>{mask}</IPv4SubnetMask>"
            f"<IPv4Gateway>{gw}</IPv4Gateway><CommandPort>{device.port or 8000}</CommandPort>"
            f"<HttpPort>{device.http_port or 80}</HttpPort><DHCP>false</DHCP>"
            f"<IPv6Address>{device.ipv6_address or '::'}</IPv6Address>"
            f"<IPv6Gateway>{device.ipv6_gateway or '::'}</IPv6Gateway>"
            f"<IPv6MaskLen>{device.ipv6_mask_len}</IPv6MaskLen></Probe>"
        )
        resp = _send_sadp_command(xml, timeout=2.5, nic_ips=nic_ips, log_cb=log_cb, match_uuid=uid)
        if resp and ("<Result>success</Result>" in resp or new_ip in resp):
            device.ip = new_ip
            device.netmask = mask
            device.gateway = gw
            return True, tr("disccore.ip_modified", ip=new_ip)

    ok_isapi, msg_isapi = _isapi_modify_ip(device, new_ip, mask, gw, admin_password, log_cb=log_cb)
    if ok_isapi:
        return True, msg_isapi

    err_desc = _extract_xml_tag(resp or "", "ErrorDescription") or _extract_xml_tag(resp or "", "Result")
    return False, tr("disccore.ip_mod_fail", ip=device.ip, err_desc=err_desc or tr("disccore.no_resp_or_enc"), msg_isapi=msg_isapi)


class _NET_CTRL_RESTORE_DEFAULT(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.c_uint32),
        ("emRestoreType", ctypes.c_int32),
        ("byReserved", ctypes.c_ubyte * 128),
    ]


def _emit_log(log_cb: Optional[Callable[[str], None]], msg: str) -> None:
    logger.info(msg)
    if log_cb:
        log_cb(msg)


def _dahua_factory_reset(
    device: DiscoveredDevice,
    admin_password: str,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Tuple[bool, str]:
    """Factory reset a Dahua / Imou device via NetSDK (RESTOREDEFAULT -> RESTOREDEFAULT_EX) or HTTP CGI fallback."""
    _emit_log(log_cb, f"[Dahua] 开始恢复出厂: ip={device.ip} port={device.port} http={device.http_port} mac={device.mac}")
    if _ensure_dahua_sdk(log_cb):
        try:
            from adapters.dahua.NetSDK.SDK_Enum import CtrlType, EM_LOGIN_SPAC_CAP_TYPE, EM_RESTORE_TYPE
            from adapters.dahua.NetSDK.SDK_Struct import (
                NET_IN_LOGIN_WITH_HIGHLEVEL_SECURITY,
                NET_OUT_LOGIN_WITH_HIGHLEVEL_SECURITY,
            )

            in_l = NET_IN_LOGIN_WITH_HIGHLEVEL_SECURITY()
            in_l.dwSize = ctypes.sizeof(in_l)
            in_l.szIP = device.ip.encode("utf-8")[:63]
            in_l.nPort = int(device.port or 37777)
            in_l.szUserName = b"admin"
            in_l.szPassword = admin_password.encode("utf-8")[:63]
            in_l.emSpecCap = EM_LOGIN_SPAC_CAP_TYPE.TCP
            out_l = NET_OUT_LOGIN_WITH_HIGHLEVEL_SECURITY()
            out_l.dwSize = ctypes.sizeof(out_l)

            login_id = 0
            err_msg = ""
            for _attempt in range(2):
                login_id, _, err_msg = _DAHUA_NETSDK.LoginWithHighLevelSecurity(in_l, out_l)
                _emit_log(log_cb, f"[Dahua] Login attempt={_attempt + 1} login_id={login_id} err={err_msg}")
                if login_id:
                    break
                time.sleep(0.4)
            if login_id:
                try:
                    restore_mask = ctypes.c_uint32(int(EM_RESTORE_TYPE.EM_RESTORE_ALL))
                    ok = bool(
                        _DAHUA_NETSDK.ControlDevice(
                            login_id,
                            CtrlType.RESTOREDEFAULT,
                            restore_mask,
                            10000,
                        )
                    )
                    err = _DAHUA_NETSDK.GetLastError()
                    _emit_log(log_cb, f"[Dahua] ControlDevice(RESTOREDEFAULT, 0x80000000) ok={ok} err={err}")

                    if not ok:
                        ex_param = _NET_CTRL_RESTORE_DEFAULT()
                        ex_param.dwSize = ctypes.sizeof(ex_param)
                        ex_param.emRestoreType = ctypes.c_int32(int(EM_RESTORE_TYPE.EM_RESTORE_ALL)).value
                        ok = bool(
                            _DAHUA_NETSDK.ControlDevice(
                                login_id,
                                CtrlType.RESTOREDEFAULT_EX,
                                ex_param,
                                10000,
                            )
                        )
                        err = _DAHUA_NETSDK.GetLastError()
                        _emit_log(log_cb, f"[Dahua] ControlDevice(RESTOREDEFAULT_EX) ok={ok} err={err}")

                    if ok:
                        _DAHUA_NETSDK.Logout(login_id)
                        login_id = 0
                        # Some Imou firmwares (e.g. TD1P) do not reboot on the first RESTOREDEFAULT.
                        # Wait briefly and probe TCP port; if still alive, re-login and send once more.
                        time.sleep(1.2)
                        still_alive = False
                        try:
                            with socket.create_connection((device.ip, int(device.port or 37777)), timeout=1.5):
                                still_alive = True
                        except Exception:
                            still_alive = False
                        _emit_log(log_cb, f"[Dahua] 首次指令后端口存活探测 still_alive={still_alive}")
                        if still_alive:
                            login_id2, _, _ = _DAHUA_NETSDK.LoginWithHighLevelSecurity(in_l, out_l)
                            _emit_log(log_cb, f"[Dahua] 二次确认登录 login_id={login_id2}")
                            if login_id2:
                                try:
                                    ok2 = bool(
                                        _DAHUA_NETSDK.ControlDevice(
                                            login_id2,
                                            CtrlType.RESTOREDEFAULT,
                                            restore_mask,
                                            10000,
                                        )
                                    )
                                    err2 = _DAHUA_NETSDK.GetLastError()
                                    _emit_log(log_cb, f"[Dahua] 二次 ControlDevice(RESTOREDEFAULT) ok={ok2} err={err2}")
                                finally:
                                    try:
                                        _DAHUA_NETSDK.Logout(login_id2)
                                    except Exception:
                                        pass
                        return (
                            True,
                            tr("disccore.dahua_reset_ok", ip=device.ip),
                        )
                finally:
                    if login_id:
                        try:
                            _DAHUA_NETSDK.Logout(login_id)
                            _emit_log(log_cb, f"[Dahua] Logout({login_id}) 完成")
                        except Exception:
                            pass
            else:
                _emit_log(log_cb, f"[Dahua] 登录 {device.ip}:{device.port} 失败: {err_msg}")
        except Exception as exc:
            _emit_log(log_cb, f"[Dahua] NetSDK 恢复出厂异常: {exc}")

    cgi_urls = [
        f"http://{device.ip}:{device.http_port or 80}/cgi-bin/magicBox.cgi?action=resetSystemEx&type=all",
        f"http://{device.ip}:{device.http_port or 80}/cgi-bin/magicBox.cgi?action=resetSystem",
    ]
    last_err = ""
    for url in cgi_urls:
        try:
            mgr = urllib.request.HTTPPasswordMgrWithDefaultRealm()
            mgr.add_password(None, url, "admin", admin_password)
            opener = urllib.request.build_opener(urllib.request.HTTPDigestAuthHandler(mgr))
            req = urllib.request.Request(url, method="GET")
            with opener.open(req, timeout=5.0) as resp:
                txt = resp.read().decode("utf-8", errors="replace").strip()
                _emit_log(log_cb, f"[Dahua CGI {url}] {resp.status} {txt[:120]}")
                if resp.status == 200 and "OK" in txt.upper():
                    return True, tr("disccore.dahua_cgi_reset_ok", ip=device.ip)
        except Exception as exc:
            last_err = str(exc)
            _emit_log(log_cb, f"[Dahua CGI {url}] {tr('common.failed')}: {exc}")

    return False, tr("disccore.dahua_reset_fail", reason=last_err or tr("disccore.sdk_no_success"))


def factory_reset_device(
    device: DiscoveredDevice,
    admin_password: str,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Tuple[bool, str]:
    """Full factory reset via Hikvision HCNetSDK/ISAPI or Dahua/Imou NetSDK/CGI."""
    if not device.ip or not admin_password:
        return False, tr("disccore.reset_need_ip_pwd")
    if device.protocol == "dahua":
        return _dahua_factory_reset(device, admin_password, log_cb=log_cb)
    if device.protocol != "hikvision":
        return False, tr("disccore.reset_proto_unsupported", proto=device.protocol)

    plat_dir = "win64" if sys.platform == "win32" else "linux64"
    lib_name = "HCNetSDK.dll" if sys.platform == "win32" else "libhcnetsdk.so"
    sdk_dir = os.path.join(_app_base_dir(), "sdk", "hikvision", plat_dir)
    dll_path = os.path.join(sdk_dir, lib_name)
    if os.path.isfile(dll_path):
        try:
            if hasattr(os, "add_dll_directory"):
                os.add_dll_directory(sdk_dir)
            hc = ctypes.WinDLL(dll_path) if sys.platform == "win32" else ctypes.CDLL(dll_path)
            hc.NET_DVR_Init()
            dev_buf = ctypes.create_string_buffer(256)
            hc.NET_DVR_Login_V30.restype = ctypes.c_int32
            uid = hc.NET_DVR_Login_V30(
                device.ip.encode("utf-8"),
                ctypes.c_uint16(int(device.port or 8000)),
                b"admin",
                admin_password.encode("utf-8"),
                dev_buf,
            )
            if uid >= 0:

                class _COMPLETE_RESTORE_INFO(ctypes.Structure):
                    _fields_ = [
                        ("dwSize", ctypes.c_uint32),
                        ("dwChannel", ctypes.c_uint32),
                        ("byRes", ctypes.c_ubyte * 64),
                    ]

                info = _COMPLETE_RESTORE_INFO()
                info.dwSize = ctypes.sizeof(info)
                info.dwChannel = 1
                ok = bool(
                    hc.NET_DVR_RemoteControl(
                        ctypes.c_int32(uid),
                        ctypes.c_uint32(3420),
                        ctypes.byref(info),
                        ctypes.c_uint32(ctypes.sizeof(info)),
                    )
                )
                err = hc.NET_DVR_GetLastError()
                if log_cb:
                    log_cb(f"[HCNetSDK] NET_DVR_RemoteControl(3420 完全恢复) ok={ok} err={err}")
                if not ok:
                    ok = bool(hc.NET_DVR_RestoreConfig(ctypes.c_int32(uid)))
                    err = hc.NET_DVR_GetLastError()
                    if log_cb:
                        log_cb(f"[HCNetSDK] NET_DVR_RestoreConfig({device.ip}:{device.port}) ok={ok} err={err}")
                hc.NET_DVR_Logout(ctypes.c_int32(uid))
                hc.NET_DVR_Cleanup()
                if ok:
                    return True, tr("disccore.hik_reset_ok", ip=device.ip)
            else:
                err = hc.NET_DVR_GetLastError()
                hc.NET_DVR_Cleanup()
                if log_cb:
                    log_cb(f"[HCNetSDK] 登录 {device.ip}:{device.port} 失败 err={err}")
        except Exception as exc:
            if log_cb:
                log_cb(f"[HCNetSDK] 调用异常: {exc}")

    endpoints = [
        f"http://{device.ip}:{device.http_port or 80}/ISAPI/System/factoryReset?mode=full",
        f"http://{device.ip}:{device.http_port or 80}/ISAPI/System/factoryDefault?type=full",
    ]
    last_err = ""
    for url in endpoints:
        try:
            mgr = urllib.request.HTTPPasswordMgrWithDefaultRealm()
            mgr.add_password(None, url, "admin", admin_password)
            opener = urllib.request.build_opener(urllib.request.HTTPDigestAuthHandler(mgr))
            req = urllib.request.Request(url, data=b"", method="PUT")
            with opener.open(req, timeout=5.0) as resp:
                txt = resp.read().decode("utf-8", errors="replace")
                if log_cb:
                    log_cb(f"[ISAPI PUT {url}] {resp.status} {txt[:160]}")
                if resp.status in (200, 201):
                    return True, tr("disccore.isapi_reset_ok", ip=device.ip)
        except Exception as exc:
            last_err = str(exc)
            if log_cb:
                log_cb(f"[ISAPI PUT {url}] {tr('common.failed')}: {exc}")
    return False, tr("disccore.hik_reset_fail", reason=last_err)
