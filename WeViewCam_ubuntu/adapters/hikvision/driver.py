# -*- coding: utf-8 -*-
"""
Hikvision HCNetSDK Driver and Library Manager.
Handles dynamic library discovery, initialization, login, channels, live stream and playback.
"""

import os
import sys
import time
import ctypes
from datetime import datetime
from typing import List, Optional, Tuple, Dict, Any
from core.i18n import tr

from adapters.hikvision.structures import (
    NET_DVR_DEVICEINFO_V30,
    NET_DVR_PREVIEWINFO,
    NET_DVR_VOD_PARA,
    NET_DVR_TIME,
    NET_DVR_FILECOND,
    NET_DVR_FINDDATA_V30,
    NET_DVR_FILECOND_V40,
    NET_DVR_FINDDATA_V40,
    NET_DVR_FILECOND_V50,
    NET_DVR_FINDDATA_V50,
    NET_DVR_STREAM_INFO,
    NET_DVR_IPPARACFG_V40,
    NET_DVR_LOCAL_SDK_PATH,
    NET_DVR_GET_IPPARACFG_V40,
    NET_DVR_GET_DIGITAL_CHANNEL_STATE,
    NET_DVR_DIGITAL_CHANNEL_STATE,
    NET_DVR_WORKSTATE_V30,
    NET_DVR_PLAYSTART,
    NET_DVR_PLAYPAUSE,
    NET_DVR_PLAYRESTART,
    NET_DVR_PLAYFAST,
    NET_DVR_PLAYSLOW,
    NET_DVR_PLAYGETPOS,
    LIGHT_PWRON, WIPER_PWRON,
    ZOOM_IN, ZOOM_OUT, FOCUS_NEAR, FOCUS_FAR, IRIS_OPEN, IRIS_CLOSE,
    TILT_UP, TILT_DOWN, PAN_LEFT, PAN_RIGHT,
    UP_LEFT, UP_RIGHT, DOWN_LEFT, DOWN_RIGHT,
    REALDATACALLBACK,
)

# Standard Hikvision Playback Command Constants
NET_DVR_PLAYNORMAL = 7
NET_DVR_PLAYFRAME = 8
NET_DVR_PLAYSETPOS = 12

from core.base_adapter import (
    ChannelInfo,
    RecordSegment,
    PTZCommand,
    PlaybackCommand,
    StreamStatsTracker,
)
from core.logger import get_logger

logger = get_logger("HCNetSDK")


class HCNetSDKLibrary:
    """Singleton wrapper around libhcnetsdk.so and libPlayCtrl.so."""

    _instance = None

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self):
        self.is_loaded = False
        self.sdk_path: Optional[str] = None
        self.hcnetsdk = None
        self.playctrl = None
        self._init_success = False
        self._find_and_load_library()

    def _find_and_load_library(self):
        """Locate and load Hikvision SDK (Windows .dll or Linux .so)."""
        if os.environ.get("HIK_SDK_MOCK") == "1":
            logger.info("检测到 HIK_SDK_MOCK 环境变量，启用协议模拟模式。")
            self.is_loaded = False
            return

        is_windows = sys.platform.startswith("win")
        is_linux = "linux" in sys.platform.lower()

        search_paths = []
        if os.environ.get("HIK_SDK_PATH"):
            search_paths.append(os.environ["HIK_SDK_PATH"])

        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        if getattr(sys, "frozen", False):
            app_dir = os.path.dirname(sys.executable)
            if is_windows:
                search_paths.append(os.path.join(app_dir, "sdk", "hikvision", "win64"))
            else:
                search_paths.append(os.path.join(app_dir, "sdk", "hikvision", "linux64"))
            search_paths.append(os.path.join(app_dir, "sdk", "hikvision", "lib"))
            search_paths.append(os.path.join(app_dir, "sdk", "hikvision"))
            search_paths.append(os.path.join(app_dir, "lib"))
            search_paths.append(app_dir)
            if hasattr(sys, "_MEIPASS"):
                if is_windows:
                    search_paths.append(os.path.join(sys._MEIPASS, "sdk", "hikvision", "win64"))
                else:
                    search_paths.append(os.path.join(sys._MEIPASS, "sdk", "hikvision", "linux64"))
                search_paths.append(os.path.join(sys._MEIPASS, "sdk", "hikvision", "lib"))
                search_paths.append(os.path.join(sys._MEIPASS, "sdk", "hikvision"))
                search_paths.append(os.path.join(sys._MEIPASS, "lib"))
                search_paths.append(sys._MEIPASS)

        # 1. Standard bundled sdk/hikvision paths (win64 / linux64 / lib)
        if is_windows:
            search_paths.append(os.path.join(base_dir, "sdk", "hikvision", "win64"))
        else:
            search_paths.append(os.path.join(base_dir, "sdk", "hikvision", "linux64"))
        search_paths.append(os.path.join(base_dir, "sdk", "hikvision", "lib"))
        
        # 2. Windows candidate paths
        search_paths.append(os.path.join(
            base_dir,
            "HCNetSDKV6.1.11.30_build20260805_Win64_ZH_20260807100311",
            "HCNetSDKV6.1.11.30_build20260805_Win64_ZH",
            "库文件"
        ))
        
        # 3. Linux candidate paths
        search_paths.append(os.path.join(
            base_dir,
            "HCNetSDKV6.1.11.30_build20260805_linux64_20260812103926",
            "HCNetSDKV6.1.11.30_build20260805_linux64",
            "库文件"
        ))
        search_paths.append(os.path.join(base_dir, "lib"))
        search_paths.append(base_dir)

        target_main_lib = "HCNetSDK.dll" if is_windows else "libhcnetsdk.so"

        valid_path = None
        for p in search_paths:
            if os.path.isdir(p):
                lib_file = os.path.join(p, target_main_lib)
                if os.path.exists(lib_file):
                    valid_path = p
                    break

        if not valid_path:
            logger.warning(
                f"未找到海康威视 SDK 动态库 ({target_main_lib})。"
                "未加载 SDK 时，系统将自动运行在协议模拟模式。"
            )
            return

        self.sdk_path = valid_path
        logger.info(f"发现海康 SDK 库路径: {valid_path}")

        try:
            if is_windows:
                # Windows 动态库加载
                try:
                    os.add_dll_directory(valid_path)
                except Exception as e:
                    logger.debug(f"os.add_dll_directory({valid_path}) error: {e}")

                com_path = os.path.join(valid_path, "HCNetSDKCom")
                if os.path.isdir(com_path):
                    try:
                        os.add_dll_directory(com_path)
                    except Exception:
                        pass

                orig_path = os.environ.get("PATH", "")
                os.environ["PATH"] = f"{valid_path};{com_path};" + orig_path

                # 1. 预加载依赖库
                for dep in ["libcrypto-3-x64.dll", "libssl-3-x64.dll", "hpr.dll", "HCCore.dll"]:
                    dep_p = os.path.join(valid_path, dep)
                    if os.path.exists(dep_p):
                        try:
                            ctypes.CDLL(dep_p)
                        except Exception as e:
                            logger.debug(f"加载依赖库 {dep} 提示: {e}")

                # 2. 加载主网络库和播放库
                self.hcnetsdk = ctypes.CDLL(os.path.join(valid_path, "HCNetSDK.dll"))
                playctrl_dll = os.path.join(valid_path, "PlayCtrl.dll")
                if os.path.exists(playctrl_dll):
                    self.playctrl = ctypes.CDLL(playctrl_dll)

                # 3. 设置 SDK 初始化参数
                if os.path.isdir(com_path):
                    stru_com = NET_DVR_LOCAL_SDK_PATH()
                    stru_com.sPath = com_path.encode('gbk')
                    self.hcnetsdk.NET_DVR_SetSDKInitCfg(2, ctypes.byref(stru_com))

                crypto_path = os.path.join(valid_path, "libcrypto-3-x64.dll")
                if os.path.exists(crypto_path):
                    self.hcnetsdk.NET_DVR_SetSDKInitCfg(3, ctypes.create_string_buffer(crypto_path.encode('gbk')))

                ssl_path = os.path.join(valid_path, "libssl-3-x64.dll")
                if os.path.exists(ssl_path):
                    self.hcnetsdk.NET_DVR_SetSDKInitCfg(4, ctypes.create_string_buffer(ssl_path.encode('gbk')))

                # 4. 初始化 NET_DVR_Init
                ret = self.hcnetsdk.NET_DVR_Init()
                if ret:
                    self.is_loaded = True
                    self._init_success = True
                    log_dir = os.path.join(base_dir, "logs", "hik_sdk")
                    os.makedirs(log_dir, exist_ok=True)
                    self.hcnetsdk.NET_DVR_SetLogToFile(3, log_dir.encode('utf-8'), False)
                    try:
                        self.hcnetsdk.NET_DVR_SetConnectTime(2000, 1)
                        self.hcnetsdk.NET_DVR_SetReconnect(10000, True)
                    except Exception:
                        pass
                    logger.info("海康威视 Windows SDK 初始化成功 (NET_DVR_Init)")
                else:
                    err = self.hcnetsdk.NET_DVR_GetLastError()
                    logger.error(f"海康威视 Windows SDK NET_DVR_Init 失败，错误码: {err}")

            elif is_linux:
                # Linux 动态库加载
                # 关键修复：设置 RTLD_GLOBAL | os.RTLD_NOW 确保各 SO 依赖库符号全局可见
                if hasattr(os, 'RTLD_GLOBAL') and hasattr(sys, 'setdlopenflags'):
                    try:
                        sys.setdlopenflags(os.RTLD_GLOBAL | (os.RTLD_NOW if hasattr(os, 'RTLD_NOW') else 2))
                    except Exception as e:
                        logger.debug(f"设置 setdlopenflags 提示: {e}")

                # 1. 预加载核心依赖库 (与 0.1.3 严格一致)
                crypto_path = os.path.join(valid_path, "libcrypto.so.3")
                ssl_path = os.path.join(valid_path, "libssl.so.3")
                hpr_path = os.path.join(valid_path, "libhpr.so")
                hccore_path = os.path.join(valid_path, "libHCCore.so")

                for dep in [crypto_path, ssl_path, hpr_path, hccore_path]:
                    if os.path.exists(dep):
                        try:
                            ctypes.cdll.LoadLibrary(dep)
                        except Exception as e:
                            logger.debug(f"加载依赖库 {dep} 提示: {e}")

                # 2. 加载主网络库 libhcnetsdk.so
                hcnetsdk_so = os.path.join(valid_path, "libhcnetsdk.so")
                self.hcnetsdk = ctypes.cdll.LoadLibrary(hcnetsdk_so)

                # 3. 加载播放库 libPlayCtrl.so
                playctrl_so = os.path.join(valid_path, "libPlayCtrl.so")
                if os.path.exists(playctrl_so):
                    self.playctrl = ctypes.cdll.LoadLibrary(playctrl_so)

                com_path = os.path.join(valid_path, "HCNetSDKCom")
                if os.path.isdir(com_path):
                    stru_com = NET_DVR_LOCAL_SDK_PATH()
                    stru_com.sPath = com_path.encode('utf-8')
                    self.hcnetsdk.NET_DVR_SetSDKInitCfg(2, ctypes.byref(stru_com))

                if os.path.exists(crypto_path):
                    self.hcnetsdk.NET_DVR_SetSDKInitCfg(3, ctypes.create_string_buffer(crypto_path.encode('utf-8')))

                if os.path.exists(ssl_path):
                    self.hcnetsdk.NET_DVR_SetSDKInitCfg(4, ctypes.create_string_buffer(ssl_path.encode('utf-8')))

                ret = self.hcnetsdk.NET_DVR_Init()
                if ret:
                    self.is_loaded = True
                    self._init_success = True
                    log_dir = os.path.join(base_dir, "logs", "hik_sdk")
                    os.makedirs(log_dir, exist_ok=True)
                    # 设为日志级别 2 (ERROR|WARN)，避免终端被周期探测 Private connect 刷屏
                    self.hcnetsdk.NET_DVR_SetLogToFile(2, log_dir.encode('utf-8'), False)
                    try:
                        self.hcnetsdk.NET_DVR_SetConnectTime(2000, 1)
                        self.hcnetsdk.NET_DVR_SetReconnect(10000, True)
                    except Exception:
                        pass
                    logger.info("海康威视 Linux SDK 初始化成功 (NET_DVR_Init)")
                else:
                    err = self.hcnetsdk.NET_DVR_GetLastError()
                    logger.error(f"海康威视 Linux SDK NET_DVR_Init 失败，错误码: {err}")

        except Exception as e:
            import traceback
            logger.error(f"加载海康威视 SDK 动态库异常: {e}\n{traceback.format_exc()}")
            self.is_loaded = False

    def cleanup(self):
        """Clean up SDK on exit."""
        if self.is_loaded and self.hcnetsdk:
            try:
                self.hcnetsdk.NET_DVR_Cleanup()
                logger.info("海康威视 SDK 资源已清理 (NET_DVR_Cleanup)")
            except Exception as e:
                logger.error(f"SDK Cleanup 异常: {e}")
            self.is_loaded = False

    def get_last_error(self) -> int:
        if self.is_loaded and self.hcnetsdk:
            return self.hcnetsdk.NET_DVR_GetLastError()
        return -1


class HikvisionNativeDriver:
    """Wrapper providing clean Python methods over HCNetSDK."""

    def __init__(self):
        self.sdk_lib = HCNetSDKLibrary.get_instance()
        self._stream_stats: Dict[int, StreamStatsTracker] = {}
        self._data_callbacks: Dict[int, Any] = {}

    @property
    def is_available(self) -> bool:
        return self.sdk_lib.is_loaded

    def login(self, ip: str, port: int, user: str, password: str) -> Tuple[int, Optional[Any]]:
        if not self.is_available:
            logger.info(f"[模拟模式] 正在模拟连接海康设备: {ip}:{port}")
            return 1001, None

        device_info = NET_DVR_DEVICEINFO_V30()
        ip_buf = ctypes.create_string_buffer(ip.encode('utf-8'))
        user_buf = ctypes.create_string_buffer(user.encode('utf-8'))
        pwd_buf = ctypes.create_string_buffer(password.encode('utf-8'))

        user_id = self.sdk_lib.hcnetsdk.NET_DVR_Login_V30(
            ip_buf,
            port,
            user_buf,
            pwd_buf,
            ctypes.byref(device_info)
        )

        if user_id < 0:
            err = self.sdk_lib.get_last_error()
            logger.error(f"海康设备登录失败 {ip}:{port}, 错误码: {err}")
            return -1, None

        by_chan_num = getattr(device_info, "byChanNum", 0)
        by_start_chan = getattr(device_info, "byStartChan", 0)
        by_ip_chan_num = getattr(device_info, "byIPChanNum", 0)
        by_zero_chan_num = getattr(device_info, "byZeroChanNum", 0)
        by_high_d_chan = getattr(device_info, "byHighDChanNum", 0)
        by_start_d_chan = getattr(device_info, "byStartDChan", 0)
        by_dvr_type = getattr(device_info, "byDVRType", 0)
        total_ip_hint = by_ip_chan_num + (by_high_d_chan * 256)
        logger.info(
            f"海康设备登录成功 {ip}:{port}, 用户ID: {user_id} | "
            f"设备型号类型:{by_dvr_type}, 模拟通道数:{by_chan_num}(起始:{by_start_chan}), "
            f"数字通道指示:{total_ip_hint}(byIPChanNum:{by_ip_chan_num}, byHighDChanNum:{by_high_d_chan}, 起始:{by_start_d_chan}), "
            f"零通道数:{by_zero_chan_num}"
        )
        return user_id, device_info

    def logout(self, user_id: int) -> bool:
        if not self.is_available:
            return True

        if user_id < 0:
            return True

        ret = self.sdk_lib.hcnetsdk.NET_DVR_Logout(user_id)
        if not ret:
            err = self.sdk_lib.get_last_error()
            logger.warning(f"注销设备失败 user_id={user_id}, 错误码: {err}")
            return False
        return True

    def get_channels(self, user_id: int, device_info: Optional[Any] = None) -> List[ChannelInfo]:
        if not self.is_available or user_id < 0:
            return []

        channels = []
        dig_online_map = {}
        online_count = 0

        by_chan_num = 0
        by_start_chan = 1
        if device_info:
            by_chan_num = getattr(device_info, "byChanNum", 0)
            by_start_chan = getattr(device_info, "byStartChan", 1)
            logger.info(
                f"[HikvisionDriver] 开始解析设备通道 user_id={user_id}: "
                f"模拟通道数={by_chan_num}, 模拟起始通道={by_start_chan}"
            )

        # 1. 尝试检测数字通道连接/在线状态
        try:
            dig_state = NET_DVR_DIGITAL_CHANNEL_STATE()
            dig_state.dwSize = ctypes.sizeof(dig_state)
            bytes_ret = ctypes.c_ulong(0)
            ret_state = self.sdk_lib.hcnetsdk.NET_DVR_GetDVRConfig(
                user_id,
                NET_DVR_GET_DIGITAL_CHANNEL_STATE,
                0,
                ctypes.byref(dig_state),
                ctypes.sizeof(dig_state),
                ctypes.byref(bytes_ret)
            )
            if ret_state:
                # 0-63 通道
                max_c1 = min(64, len(dig_state.byDigitalChanState))
                for idx in range(max_c1):
                    code = dig_state.byDigitalChanState[idx]
                    dig_online_map[idx] = (code == 1)  # 1 为 CONNECTED (在线)
                # 64-255 扩展通道
                max_c2 = min(192, len(dig_state.byDigitalChanStateEx))
                for idx in range(max_c2):
                    code = dig_state.byDigitalChanStateEx[idx]
                    dig_online_map[64 + idx] = (code == 1)
                online_count = sum(1 for v in dig_online_map.values() if v)
                logger.info(f"成功获取设备数字通道状态: 共检出 {online_count} 个在线 (已探测 {len(dig_online_map)} 个状态槽位)")
            else:
                err = self.sdk_lib.get_last_error()
                logger.info(f"NET_DVR_GET_DIGITAL_CHANNEL_STATE 查询未返回或设备未支持, 状态码: {err}")
        except Exception as e:
            logger.debug(f"NET_DVR_GET_DIGITAL_CHANNEL_STATE 查询提示: {e}")

        # 2. 回退机制：若数字通道状态未获取，尝试查询设备工作状态 (NET_DVR_GetDVRWorkState_V30)
        work_state_map = {}
        if not dig_online_map:
            try:
                work_state = NET_DVR_WORKSTATE_V30()
                if self.sdk_lib.hcnetsdk.NET_DVR_GetDVRWorkState_V30(user_id, ctypes.byref(work_state)):
                    max_w = min(64, len(work_state.struChanStatic))
                    for idx in range(max_w):
                        st = work_state.struChanStatic[idx]
                        c_no = st.dwChannelNo if (st.dwChannelNo != 0xFFFFFFFF and st.dwChannelNo > 0) else (idx + 1)
                        # bySignalStatic: 0-正常(在线), 1-信号丢失(离线)
                        work_state_map[c_no] = (st.bySignalStatic == 0)
                    logger.info("成功通过工作状态 (NET_DVR_GetDVRWorkState_V30) 获取通道信号状态")
            except Exception as e:
                logger.debug(f"NET_DVR_GetDVRWorkState_V30 查询提示: {e}")

        # 3. 处理模拟通道 (仅混合型 DVR/NVR 存在模拟通道)
        for i in range(by_chan_num):
            ch_no = by_start_chan + i
            is_online = work_state_map.get(ch_no, True)
            channels.append(ChannelInfo(
                channel_no=ch_no,
                name=tr("chmgr.analog_ch_name", num=i + 1),
                is_online=is_online,
                is_ptz=False,
                is_enabled=True,
                extra={"unattached": False}
            ))

        # 4. 获取 IP 数字通道配置 (NET_DVR_GET_IPPARACFG_V40)
        # 支持 CVR / 大型 NVR 多 Group 分组分页获取 (每组 64 个通道，防止超过 64 导致 ctypes 数组越界抛出 invalid index)
        ip_para_cfg = NET_DVR_IPPARACFG_V40()
        ip_para_cfg.dwSize = ctypes.sizeof(ip_para_cfg)
        bytes_returned = ctypes.c_ulong(0)
        ret = self.sdk_lib.hcnetsdk.NET_DVR_GetDVRConfig(
            user_id,
            NET_DVR_GET_IPPARACFG_V40,
            0,
            ctypes.byref(ip_para_cfg),
            ctypes.sizeof(ip_para_cfg),
            ctypes.byref(bytes_returned)
        )

        if ret:
            start_num = ip_para_cfg.dwStartDChan
            d_chan_num = ip_para_cfg.dwDChanNum
            group_num = ip_para_cfg.dwGroupNum
            calc_group_num = group_num
            # 如果固件未返回 dwGroupNum 但总通道数大于 64，按 64 通道/组自动计算组数
            if calc_group_num <= 0 and d_chan_num > 0:
                calc_group_num = (d_chan_num + 63) // 64
            elif calc_group_num <= 0:
                calc_group_num = 1

            logger.info(
                f"[HikvisionDriver] 获取 NET_DVR_GET_IPPARACFG_V40 成功: "
                f"dwStartDChan={start_num}, dwDChanNum={d_chan_num}, "
                f"固件原始dwGroupNum={group_num}, 实际解析总组数={calc_group_num}"
            )

            for g in range(calc_group_num):
                if g == 0:
                    current_cfg = ip_para_cfg
                else:
                    current_cfg = NET_DVR_IPPARACFG_V40()
                    current_cfg.dwSize = ctypes.sizeof(current_cfg)
                    bytes_ret_g = ctypes.c_ulong(0)
                    ret_g = self.sdk_lib.hcnetsdk.NET_DVR_GetDVRConfig(
                        user_id,
                        NET_DVR_GET_IPPARACFG_V40,
                        g,
                        ctypes.byref(current_cfg),
                        ctypes.sizeof(current_cfg),
                        ctypes.byref(bytes_ret_g)
                    )
                    if not ret_g:
                        err_g = self.sdk_lib.get_last_error()
                        logger.warning(f"获取 IP 通道配置组 {g} 失败 (错误码:{err_g})，尝试继续解析后续组")
                        continue

                max_slots = min(64, len(current_cfg.struStreamMode))
                for slot_idx in range(max_slots):
                    global_idx = g * 64 + slot_idx
                    if d_chan_num > 0 and global_idx >= d_chan_num:
                        break

                    chan_cfg = current_cfg.struStreamMode[slot_idx]
                    ch_no = start_num + global_idx

                    # 采样记录前几个插槽的底层参数，便于深入排错现场海康固件数据
                    if global_idx < 5 or global_idx == 63 or global_idx == 64:
                        sample_ipid = getattr(chan_cfg.uGetStream.struChanInfo, 'byIPID', 'N/A')
                        sample_ipid_h = getattr(chan_cfg.uGetStream.struChanInfo, 'byIPIDHigh', 'N/A')
                        sample_en = getattr(chan_cfg.uGetStream.struChanInfo, 'byEnable', 'N/A')
                        logger.info(
                            f"[HikvisionDriver] 插槽数据采样: global_idx={global_idx}, 组={g}, 槽={slot_idx}, "
                            f"通道号={ch_no}, StreamType={chan_cfg.byGetStreamType}, "
                            f"IPID={sample_ipid}, IPIDHigh={sample_ipid_h}, Enable={sample_en}"
                        )

                    # 4.1 判断通道是否已分配前端摄像头 (未分配IP设备的插槽为未接入空通道)
                    is_unattached = False
                    if chan_cfg.byGetStreamType == 0:
                        c_info = chan_cfg.uGetStream.struChanInfo
                        # 综合判断 byIPID 和 byIPIDHigh (海康企业级大容量 CVR 超过 255 台前端时使用高位)
                        ipid = c_info.byIPID + (getattr(c_info, "byIPIDHigh", 0) * 256)
                        if ipid == 0:
                            is_unattached = True
                    elif chan_cfg.byGetStreamType == 6:
                        c_info = chan_cfg.uGetStream.struIPChan
                        if c_info.wIPID == 0:
                            is_unattached = True
                    elif chan_cfg.byGetStreamType in (1, 2, 3, 4, 5, 7):
                        is_unattached = False
                    else:
                        is_unattached = True

                    # 4.2 判断在线状态
                    # 在 CVR 集中存储设备上，空闲时通常不维持与所有 IPC 的长连接拉流，NET_DVR_GET_DIGITAL_CHANNEL_STATE 经常返回 0 在线；
                    # 此时只要已分配通道且无硬件故障，将其置为 True (就绪在线)，供用户随时点播拉流或回放。
                    if is_unattached:
                        is_online = False
                    elif online_count > 0 and global_idx in dig_online_map:
                        is_online = dig_online_map[global_idx]
                    elif ch_no in work_state_map:
                        is_online = work_state_map[ch_no]
                    else:
                        is_online = True

                    # 通道显示名称：从 1 开始顺号，避免从 33 开始让用户困惑
                    if by_chan_num == 0:
                        # 纯 NVR / CVR：规范编号为 "通道 1", "通道 2" ...
                        chan_name = tr("chmgr.default_ch_name", num=global_idx + 1)
                    else:
                        # 混合型 DVR：接在模拟通道之后顺号
                        chan_name = tr("chmgr.digital_ch_name", num=by_chan_num + global_idx + 1)

                    channels.append(ChannelInfo(
                        channel_no=ch_no,
                        name=chan_name,
                        is_online=is_online,
                        is_ptz=True,
                        is_enabled=True,
                        extra={"unattached": is_unattached}
                    ))
        else:
            logger.debug("获取数字通道配置未返回 (可能为单个网络IPC摄像机或老款CVR固件)")
            # 兼容老旧 CVR / 固件：若 NET_DVR_GET_IPPARACFG_V40 失败，从 device_info 推算数字通道
            if device_info:
                by_ip_chan = getattr(device_info, "byIPChanNum", 0)
                by_high_d_chan = getattr(device_info, "byHighDChanNum", 0)
                total_ip_chans = by_ip_chan + (by_high_d_chan * 256)
                start_d_chan = getattr(device_info, "byStartDChan", 33)
                if start_d_chan == 0:
                    start_d_chan = 1 if by_chan_num == 0 else (by_chan_num + 1)
                for idx in range(total_ip_chans):
                    ch_no = start_d_chan + idx
                    is_online = dig_online_map.get(idx, work_state_map.get(ch_no, True))
                    chan_name = (
                        tr("chmgr.default_ch_name", num=idx + 1)
                        if by_chan_num == 0
                        else tr("chmgr.digital_ch_name", num=by_chan_num + idx + 1)
                    )
                    channels.append(ChannelInfo(
                        channel_no=ch_no,
                        name=chan_name,
                        is_online=is_online,
                        is_ptz=True,
                        is_enabled=True,
                        extra={"unattached": False}
                    ))

        # 5. CVR / 大型 NVR 在线状态就绪优化
        # 在 CVR 集中存储设备上（例如 DS-A71048），空闲待机时通常不与全部前端 IPC 维持长连接拉流，
        # 导致 NET_DVR_GET_DIGITAL_CHANNEL_STATE 检出 0 个在线；
        # 若检出 0 个在线，将所有通道置为就绪在线状态 (is_online=True)，确保设备树展开立即可见可点播与回放。
        unattached_count = sum(1 for c in channels if c.extra.get("unattached", False))
        if online_count == 0:
            logger.info(
                f"[HikvisionDriver] CVR待机就绪模式: 总通道数 {len(channels)} 个 (未绑定前端插槽 {unattached_count} 个), "
                f"将通道统一置为就绪在线状态供用户点播和回放"
            )
            for c in channels:
                c.is_online = True

        online_final = sum(1 for c in channels if c.is_online)
        first_chs = ", ".join(f"{c.channel_no}:{c.name}" for c in channels[:3])
        last_chs = ", ".join(f"{c.channel_no}:{c.name}" for c in channels[-3:]) if len(channels) > 3 else ""
        logger.info(
            f"[HikvisionDriver] 通道解析完毕: 总计检出 {len(channels)} 个通道, "
            f"在线: {online_final}, 离线: {len(channels) - online_final} | "
            f"首批通道: [{first_chs}]" + (f", 末尾通道: [{last_chs}]" if last_chs else "")
        )

        if not channels:
            channels.append(ChannelInfo(channel_no=1, name=tr("chmgr.default_ch_name", num=1), is_online=True, is_ptz=True))

        return channels

    def start_real_play(
        self,
        user_id: int,
        channel_no: int,
        win_id: int,
        stream_type: int = 0
    ) -> int:
        if not self.is_available:
            logger.info(f"[模拟模式] 开启通道 {channel_no} 实时预览 (win_id={win_id})")
            return 2000 + channel_no

        preview_info = NET_DVR_PREVIEWINFO()
        preview_info.hPlayWnd = win_id
        preview_info.lChannel = channel_no
        preview_info.dwStreamType = stream_type
        preview_info.dwLinkMode = 0
        preview_info.bBlocked = 0

        logger.info(
            f"NET_DVR_RealPlay_V40 发起预览: user_id={user_id}, 通道={channel_no}, "
            f"win_id={win_id} (0x{win_id:X}), 码流={stream_type}"
        )

        play_handle = self.sdk_lib.hcnetsdk.NET_DVR_RealPlay_V40(
            user_id,
            ctypes.byref(preview_info),
            None,
            None
        )

        if play_handle < 0:
            err = self.sdk_lib.get_last_error()
            logger.error(f"NET_DVR_RealPlay_V40 失败 (通道 {channel_no}), 错误码: {err}")
            return -1

        logger.info(f"NET_DVR_RealPlay_V40 启动成功: handle={play_handle}, 通道={channel_no}")
        self._attach_stats_callback(play_handle, is_playback=False)
        return play_handle

    def stop_real_play(self, play_handle: int) -> bool:
        if not self.is_available:
            return True

        if play_handle < 0:
            return True

        self._detach_stats_callback(play_handle, is_playback=False)
        ret = self.sdk_lib.hcnetsdk.NET_DVR_StopRealPlay(play_handle)
        if not ret:
            err = self.sdk_lib.get_last_error()
            logger.warning(f"NET_DVR_StopRealPlay 失败 handle={play_handle}, 错误码: {err}")
            return False
        return True

    def capture_picture(self, play_handle: int, save_path: str) -> bool:
        if not self.is_available:
            logger.info(f"[模拟模式] 截取画面保存至: {save_path}")
            return True

        os.makedirs(os.path.dirname(os.path.abspath(save_path)), exist_ok=True)
        c_path = ctypes.create_string_buffer(save_path.encode('utf-8'))
        ret = self.sdk_lib.hcnetsdk.NET_DVR_CapturePicture(play_handle, c_path)
        if not ret:
            err = self.sdk_lib.get_last_error()
            logger.error(f"抓图失败 handle={play_handle}, 错误码: {err}")
            return False
        return True

    def start_record(self, play_handle: int, save_path: str) -> bool:
        if not self.is_available:
            logger.info(f"[模拟模式] 开始录像至: {save_path}")
            return True

        os.makedirs(os.path.dirname(os.path.abspath(save_path)), exist_ok=True)
        c_path = ctypes.create_string_buffer(save_path.encode('utf-8'))
        ret = self.sdk_lib.hcnetsdk.NET_DVR_SaveRealData(play_handle, c_path)
        if not ret:
            err = self.sdk_lib.get_last_error()
            logger.error(f"开启录像失败 handle={play_handle}, 错误码: {err}")
            return False
        return True

    def stop_record(self, play_handle: int) -> bool:
        if not self.is_available:
            logger.info("[模拟模式] 停止录像")
            return True

        ret = self.sdk_lib.hcnetsdk.NET_DVR_StopSaveRealData(play_handle)
        if not ret:
            err = self.sdk_lib.get_last_error()
            logger.error(f"停止录像失败 handle={play_handle}, 错误码: {err}")
            return False
        return True

    def ptz_control(
        self,
        user_id: int,
        channel_no: int,
        command: PTZCommand,
        stop: bool = False,
        speed: int = 4,
        play_handle: int = -1
    ) -> bool:
        cmd_map = {
            PTZCommand.UP: TILT_UP,
            PTZCommand.DOWN: TILT_DOWN,
            PTZCommand.LEFT: PAN_LEFT,
            PTZCommand.RIGHT: PAN_RIGHT,
            PTZCommand.UP_LEFT: UP_LEFT,
            PTZCommand.UP_RIGHT: UP_RIGHT,
            PTZCommand.DOWN_LEFT: DOWN_LEFT,
            PTZCommand.DOWN_RIGHT: DOWN_RIGHT,
            PTZCommand.ZOOM_IN: ZOOM_IN,
            PTZCommand.ZOOM_OUT: ZOOM_OUT,
            PTZCommand.FOCUS_NEAR: FOCUS_NEAR,
            PTZCommand.FOCUS_FAR: FOCUS_FAR,
            PTZCommand.IRIS_OPEN: IRIS_OPEN,
            PTZCommand.IRIS_CLOSE: IRIS_CLOSE,
        }

        hik_cmd = cmd_map.get(command)
        if hik_cmd is None:
            logger.warning(f"未知或不支持的云台控制指令: {command}")
            return False

        if not self.is_available:
            action = "停止" if stop else "启动"
            logger.debug(f"[模拟模式] 云台控制: {command.name} {action} speed={speed} user_id={user_id} ch={channel_no}")
            return True

        stop_flag = 1 if stop else 0
        speed_val = max(1, min(7, speed))

        # 方式 1 (标准方式): NET_DVR_PTZControlWithSpeed_Other (基于 user_id + channel_no 控制，海康推荐，支持 NVR IP 通道与直连球机)
        if user_id >= 0 and channel_no > 0 and hasattr(self.sdk_lib.hcnetsdk, "NET_DVR_PTZControlWithSpeed_Other"):
            try:
                ret = self.sdk_lib.hcnetsdk.NET_DVR_PTZControlWithSpeed_Other(
                    ctypes.c_int(user_id),
                    ctypes.c_int(channel_no),
                    ctypes.c_uint(hik_cmd),
                    ctypes.c_uint(stop_flag),
                    ctypes.c_uint(speed_val)
                )
                if ret:
                    logger.debug(f"云台控制成功 (NET_DVR_PTZControlWithSpeed_Other): user_id={user_id}, ch={channel_no}, cmd={command.name}, stop={stop}")
                    return True
                else:
                    err = self.sdk_lib.get_last_error()
                    logger.debug(f"NET_DVR_PTZControlWithSpeed_Other 返回错误 user_id={user_id}, ch={channel_no}, err={err}")
            except Exception as e:
                logger.warning(f"调用 NET_DVR_PTZControlWithSpeed_Other 异常: {e}")

        # 方式 2: NET_DVR_PTZControl_Other (不带速度的通道控制备选)
        if user_id >= 0 and channel_no > 0 and hasattr(self.sdk_lib.hcnetsdk, "NET_DVR_PTZControl_Other"):
            try:
                ret = self.sdk_lib.hcnetsdk.NET_DVR_PTZControl_Other(
                    ctypes.c_int(user_id),
                    ctypes.c_int(channel_no),
                    ctypes.c_uint(hik_cmd),
                    ctypes.c_uint(stop_flag)
                )
                if ret:
                    logger.debug(f"云台控制成功 (NET_DVR_PTZControl_Other): user_id={user_id}, ch={channel_no}, cmd={command.name}, stop={stop}")
                    return True
                else:
                    err = self.sdk_lib.get_last_error()
                    logger.debug(f"NET_DVR_PTZControl_Other 返回错误 user_id={user_id}, ch={channel_no}, err={err}")
            except Exception as e:
                logger.warning(f"调用 NET_DVR_PTZControl_Other 异常: {e}")

        # 方式 3: NET_DVR_PTZControlWithSpeed (通过实时预览句柄控制)
        if play_handle >= 0 and hasattr(self.sdk_lib.hcnetsdk, "NET_DVR_PTZControlWithSpeed"):
            try:
                ret = self.sdk_lib.hcnetsdk.NET_DVR_PTZControlWithSpeed(
                    ctypes.c_int(play_handle),
                    ctypes.c_uint(hik_cmd),
                    ctypes.c_uint(stop_flag),
                    ctypes.c_uint(speed_val)
                )
                if ret:
                    logger.debug(f"云台控制成功 (NET_DVR_PTZControlWithSpeed): handle={play_handle}, cmd={command.name}, stop={stop}")
                    return True
                else:
                    err = self.sdk_lib.get_last_error()
                    logger.warning(f"NET_DVR_PTZControlWithSpeed 失败 handle={play_handle}, err={err}")
            except Exception as e:
                logger.warning(f"调用 NET_DVR_PTZControlWithSpeed 异常: {e}")

        # 方式 4: NET_DVR_PTZControl (无速度句柄控制)
        if play_handle >= 0 and hasattr(self.sdk_lib.hcnetsdk, "NET_DVR_PTZControl"):
            try:
                ret = self.sdk_lib.hcnetsdk.NET_DVR_PTZControl(
                    ctypes.c_int(play_handle),
                    ctypes.c_uint(hik_cmd),
                    ctypes.c_uint(stop_flag)
                )
                if ret:
                    logger.debug(f"云台控制成功 (NET_DVR_PTZControl): handle={play_handle}, cmd={command.name}, stop={stop}")
                    return True
                else:
                    err = self.sdk_lib.get_last_error()
                    logger.warning(f"NET_DVR_PTZControl 失败 handle={play_handle}, err={err}")
            except Exception as e:
                logger.warning(f"调用 NET_DVR_PTZControl 异常: {e}")

        err = self.sdk_lib.get_last_error()
        logger.error(f"云台控制均失败: user_id={user_id}, ch={channel_no}, handle={play_handle}, cmd={command.name}, 错误码: {err}")
        return False

    def find_records(
        self,
        user_id: int,
        channel_no: int,
        start_time: datetime,
        end_time: datetime
    ) -> List[RecordSegment]:
        if not self.is_available:
            day_str = start_time.strftime("%Y-%m-%d")
            return [
                RecordSegment(
                    channel_no=channel_no,
                    start_time=datetime.strptime(f"{day_str} 00:00:00", "%Y-%m-%d %H:%M:%S"),
                    end_time=datetime.strptime(f"{day_str} 08:30:00", "%Y-%m-%d %H:%M:%S"),
                    file_name=f"rec_ch{channel_no}_{day_str}_0000_0830.mp4",
                    file_size=2147483648
                ),
                RecordSegment(
                    channel_no=channel_no,
                    start_time=datetime.strptime(f"{day_str} 09:00:00", "%Y-%m-%d %H:%M:%S"),
                    end_time=datetime.strptime(f"{day_str} 12:00:00", "%Y-%m-%d %H:%M:%S"),
                    file_name=f"rec_ch{channel_no}_{day_str}_0900_1200.mp4",
                    file_size=1073741824
                ),
                RecordSegment(
                    channel_no=channel_no,
                    start_time=datetime.strptime(f"{day_str} 13:30:00", "%Y-%m-%d %H:%M:%S"),
                    end_time=datetime.strptime(f"{day_str} 18:00:00", "%Y-%m-%d %H:%M:%S"),
                    file_name=f"rec_ch{channel_no}_{day_str}_1330_1800.mp4",
                    file_size=1825361100
                ),
                RecordSegment(
                    channel_no=channel_no,
                    start_time=datetime.strptime(f"{day_str} 19:15:00", "%Y-%m-%d %H:%M:%S"),
                    end_time=datetime.strptime(f"{day_str} 23:59:59", "%Y-%m-%d %H:%M:%S"),
                    file_name=f"rec_ch{channel_no}_{day_str}_1915_2359.mp4",
                    file_size=2400000000
                ),
            ]

        results = []

        # 1. 优先使用适用最广泛的 NET_DVR_FindFile_V40 进行检索 (完美适配现代 NVR/CVR IP 通道)
        try:
            file_cond_v40 = NET_DVR_FILECOND_V40()
            file_cond_v40.lChannel = channel_no
            file_cond_v40.dwFileType = 0xFF
            file_cond_v40.dwIsLocked = 0xFF
            file_cond_v40.dwUseCardNo = 0
            file_cond_v40.byStreamType = 0  # 优先主码流/子码流

            file_cond_v40.struStartTime.dwYear = start_time.year
            file_cond_v40.struStartTime.dwMonth = start_time.month
            file_cond_v40.struStartTime.dwDay = start_time.day
            file_cond_v40.struStartTime.dwHour = start_time.hour
            file_cond_v40.struStartTime.dwMinute = start_time.minute
            file_cond_v40.struStartTime.dwSecond = start_time.second

            file_cond_v40.struStopTime.dwYear = end_time.year
            file_cond_v40.struStopTime.dwMonth = end_time.month
            file_cond_v40.struStopTime.dwDay = end_time.day
            file_cond_v40.struStopTime.dwHour = end_time.hour
            file_cond_v40.struStopTime.dwMinute = end_time.minute
            file_cond_v40.struStopTime.dwSecond = end_time.second

            find_handle_v40 = self.sdk_lib.hcnetsdk.NET_DVR_FindFile_V40(
                user_id,
                ctypes.byref(file_cond_v40)
            )

            # 若遇到网络或设备短暂繁忙 (错误码 11: 超时, 29: 操作失败)，等待 300ms 自动重试一次
            if find_handle_v40 < 0:
                err = self.sdk_lib.get_last_error()
                if err in (1, 11, 29):
                    time.sleep(0.3)
                    find_handle_v40 = self.sdk_lib.hcnetsdk.NET_DVR_FindFile_V40(
                        user_id,
                        ctypes.byref(file_cond_v40)
                    )

            if find_handle_v40 >= 0:
                find_data_v40 = NET_DVR_FINDDATA_V40()
                retries_v40 = 0
                max_retries = 100
                while True:
                    find_res_v40 = self.sdk_lib.hcnetsdk.NET_DVR_FindNextFile_V40(
                        find_handle_v40,
                        ctypes.byref(find_data_v40)
                    )

                    if find_res_v40 == 1000:  # NET_DVR_FILE_SUCCESS
                        retries_v40 = 0
                        try:
                            s_t = datetime(
                                int(find_data_v40.struStartTime.dwYear),
                                int(find_data_v40.struStartTime.dwMonth),
                                int(find_data_v40.struStartTime.dwDay),
                                int(find_data_v40.struStartTime.dwHour),
                                int(find_data_v40.struStartTime.dwMinute),
                                int(find_data_v40.struStartTime.dwSecond)
                            )
                            e_t = datetime(
                                int(find_data_v40.struStopTime.dwYear),
                                int(find_data_v40.struStopTime.dwMonth),
                                int(find_data_v40.struStopTime.dwDay),
                                int(find_data_v40.struStopTime.dwHour),
                                int(find_data_v40.struStopTime.dwMinute),
                                int(find_data_v40.struStopTime.dwSecond)
                            )
                            raw_fn = bytes(find_data_v40.sFileName).split(b'\x00')[0]
                            try:
                                fn = raw_fn.decode('gbk')
                            except Exception:
                                fn = raw_fn.decode('utf-8', errors='ignore')
                            fn = fn.strip()
                            results.append(RecordSegment(
                                channel_no=channel_no,
                                start_time=s_t,
                                end_time=e_t,
                                file_name=fn,
                                file_size=int(find_data_v40.dwFileSize)
                            ))
                        except Exception as e:
                            logger.warning(f"解析录像时间异常 (V40): {e}")
                        continue

                    elif find_res_v40 == 1002:  # NET_DVR_ISFINDING
                        time.sleep(0.05)
                        retries_v40 += 1
                        if retries_v40 > max_retries:
                            break
                        continue

                    elif find_res_v40 in (1001, 1003):  # NOFIND / NOMOREFILE
                        break
                    else:
                        break

                self.sdk_lib.hcnetsdk.NET_DVR_FindClose_V30(find_handle_v40)
            else:
                err = self.sdk_lib.get_last_error()
                logger.info(f"NET_DVR_FindFile_V40 未建立 (通道 {channel_no}), 错误码: {err}")
        except Exception as e:
            logger.warning(f"NET_DVR_FindFile_V40 调用异常: {e}")

        # 2. 如果 V40 没有查到录像，自动尝试使用 NET_DVR_FindFile_V50 (规范初始化 dwSize 与全码流)
        if len(results) == 0:
            try:
                file_cond = NET_DVR_FILECOND_V50()
                file_cond.struStreamID.dwSize = ctypes.sizeof(NET_DVR_STREAM_INFO)
                file_cond.struStreamID.dwChannel = channel_no
                file_cond.dwFileType = 0xFF
                file_cond.byFindType = 0
                file_cond.byIsLocked = 0xFF
                file_cond.byStreamType = 0xFF  # 0xFF-全部码流

                file_cond.struStartTime.wYear = start_time.year
                file_cond.struStartTime.byMonth = start_time.month
                file_cond.struStartTime.byDay = start_time.day
                file_cond.struStartTime.byHour = start_time.hour
                file_cond.struStartTime.byMinute = start_time.minute
                file_cond.struStartTime.bySecond = start_time.second

                file_cond.struStopTime.wYear = end_time.year
                file_cond.struStopTime.byMonth = end_time.month
                file_cond.struStopTime.byDay = end_time.day
                file_cond.struStopTime.byHour = end_time.hour
                file_cond.struStopTime.byMinute = end_time.minute
                file_cond.struStopTime.bySecond = end_time.second

                find_handle = self.sdk_lib.hcnetsdk.NET_DVR_FindFile_V50(
                    user_id,
                    ctypes.byref(file_cond)
                )

                if find_handle < 0:
                    err = self.sdk_lib.get_last_error()
                    if err in (1, 11, 29):
                        time.sleep(0.3)
                        find_handle = self.sdk_lib.hcnetsdk.NET_DVR_FindFile_V50(
                            user_id,
                            ctypes.byref(file_cond)
                        )

                if find_handle >= 0:
                    find_data = NET_DVR_FINDDATA_V50()
                    retries = 0
                    max_retries = 100  # 100 * 0.05s = 5秒
                    while True:
                        find_res = self.sdk_lib.hcnetsdk.NET_DVR_FindNextFile_V50(
                            find_handle,
                            ctypes.byref(find_data)
                        )

                        if find_res == 1000:  # NET_DVR_FILE_SUCCESS
                            retries = 0
                            try:
                                s_t = datetime(
                                    int(find_data.struStartTime.wYear),
                                    int(find_data.struStartTime.byMonth),
                                    int(find_data.struStartTime.byDay),
                                    int(find_data.struStartTime.byHour),
                                    int(find_data.struStartTime.byMinute),
                                    int(find_data.struStartTime.bySecond)
                                )
                                e_t = datetime(
                                    int(find_data.struStopTime.wYear),
                                    int(find_data.struStopTime.byMonth),
                                    int(find_data.struStopTime.byDay),
                                    int(find_data.struStopTime.byHour),
                                    int(find_data.struStopTime.byMinute),
                                    int(find_data.struStopTime.bySecond)
                                )
                                raw_fn = bytes(find_data.sFileName).split(b'\x00')[0]
                                try:
                                    fn = raw_fn.decode('gbk')
                                except Exception:
                                    fn = raw_fn.decode('utf-8', errors='ignore')
                                fn = fn.strip()
                                results.append(RecordSegment(
                                    channel_no=channel_no,
                                    start_time=s_t,
                                    end_time=e_t,
                                    file_name=fn,
                                    file_size=int(find_data.dwFileSize)
                                ))
                            except Exception as e:
                                logger.warning(f"解析录像时间异常 (V50): {e}")
                            continue  # 获取成功，继续循环检索下一个文件

                        elif find_res == 1002:  # NET_DVR_ISFINDING: 正在查找，请等待
                            time.sleep(0.05)
                            retries += 1
                            if retries > max_retries:
                                logger.warning(f"通道 {channel_no} V50 检索录像等待超时")
                                break
                            continue

                        elif find_res in (1001, 1003):  # 1001: NET_DVR_FILE_NOFIND, 1003: NET_DVR_NOMOREFILE
                            break
                        else:
                            break

                    self.sdk_lib.hcnetsdk.NET_DVR_FindClose_V30(find_handle)
                else:
                    err = self.sdk_lib.get_last_error()
                    logger.info(f"NET_DVR_FindFile_V50 未建立 (通道 {channel_no}), 错误码: {err}")
            except Exception as e:
                logger.warning(f"NET_DVR_FindFile_V50 调用异常: {e}")

        # 3. 如果 V40 与 V50 仍未查到录像，自动尝试通用经典 NET_DVR_FindFile_V30
        if len(results) == 0:
            try:
                file_cond_v30 = NET_DVR_FILECOND()
                file_cond_v30.lChannel = channel_no
                file_cond_v30.dwFileType = 0xFF
                file_cond_v30.dwIsLocked = 0xFF
                file_cond_v30.dwUseCardNo = 0

                file_cond_v30.struStartTime.dwYear = start_time.year
                file_cond_v30.struStartTime.dwMonth = start_time.month
                file_cond_v30.struStartTime.dwDay = start_time.day
                file_cond_v30.struStartTime.dwHour = start_time.hour
                file_cond_v30.struStartTime.dwMinute = start_time.minute
                file_cond_v30.struStartTime.dwSecond = start_time.second

                file_cond_v30.struStopTime.dwYear = end_time.year
                file_cond_v30.struStopTime.dwMonth = end_time.month
                file_cond_v30.struStopTime.dwDay = end_time.day
                file_cond_v30.struStopTime.dwHour = end_time.hour
                file_cond_v30.struStopTime.dwMinute = end_time.minute
                file_cond_v30.struStopTime.dwSecond = end_time.second

                find_handle_v30 = self.sdk_lib.hcnetsdk.NET_DVR_FindFile_V30(
                    user_id,
                    ctypes.byref(file_cond_v30)
                )

                if find_handle_v30 >= 0:
                    find_data_v30 = NET_DVR_FINDDATA_V30()
                    retries_v30 = 0
                    max_retries = 100
                    while True:
                        find_res_v30 = self.sdk_lib.hcnetsdk.NET_DVR_FindNextFile_V30(
                            find_handle_v30,
                            ctypes.byref(find_data_v30)
                        )

                        if find_res_v30 == 1000:
                            retries_v30 = 0
                            try:
                                s_t = datetime(
                                    int(find_data_v30.struStartTime.dwYear),
                                    int(find_data_v30.struStartTime.dwMonth),
                                    int(find_data_v30.struStartTime.dwDay),
                                    int(find_data_v30.struStartTime.dwHour),
                                    int(find_data_v30.struStartTime.dwMinute),
                                    int(find_data_v30.struStartTime.dwSecond)
                                )
                                e_t = datetime(
                                    int(find_data_v30.struStopTime.dwYear),
                                    int(find_data_v30.struStopTime.dwMonth),
                                    int(find_data_v30.struStopTime.dwDay),
                                    int(find_data_v30.struStopTime.dwHour),
                                    int(find_data_v30.struStopTime.dwMinute),
                                    int(find_data_v30.struStopTime.dwSecond)
                                )
                                fn = find_data_v30.sFileName.decode('utf-8', errors='ignore').rstrip('\x00').strip()
                                results.append(RecordSegment(
                                    channel_no=channel_no,
                                    start_time=s_t,
                                    end_time=e_t,
                                    file_name=fn,
                                    file_size=int(find_data_v30.dwFileSize)
                                ))
                            except Exception as e:
                                logger.warning(f"解析录像时间异常 (V30): {e}")
                            continue

                        elif find_res_v30 == 1002:
                            time.sleep(0.05)
                            retries_v30 += 1
                            if retries_v30 > max_retries:
                                logger.warning(f"通道 {channel_no} V30 检索录像等待超时")
                                break
                            continue

                        elif find_res_v30 in (1001, 1003):
                            break
                        else:
                            break

                    self.sdk_lib.hcnetsdk.NET_DVR_FindClose_V30(find_handle_v30)
            except Exception as e:
                logger.warning(f"NET_DVR_FindFile_V30 调用异常: {e}")

        logger.info(f"通道 {channel_no} 检索完成，共找到 {len(results)} 个录像文件")
        return results

    def start_playback_by_time(
        self,
        user_id: int,
        channel_no: int,
        win_id: int,
        start_time: datetime,
        end_time: datetime
    ) -> int:
        if not self.is_available:
            logger.info(f"[模拟模式] 开始回放通道 {channel_no}: {start_time} -> {end_time}")
            return 3000 + channel_no

        vod_para = NET_DVR_VOD_PARA()
        vod_para.dwSize = ctypes.sizeof(vod_para)
        vod_para.struIDInfo.dwChannel = channel_no
        vod_para.hWnd = win_id

        vod_para.struBeginTime.dwYear = start_time.year
        vod_para.struBeginTime.dwMonth = start_time.month
        vod_para.struBeginTime.dwDay = start_time.day
        vod_para.struBeginTime.dwHour = start_time.hour
        vod_para.struBeginTime.dwMinute = start_time.minute
        vod_para.struBeginTime.dwSecond = start_time.second

        vod_para.struEndTime.dwYear = end_time.year
        vod_para.struEndTime.dwMonth = end_time.month
        vod_para.struEndTime.dwDay = end_time.day
        vod_para.struEndTime.dwHour = end_time.hour
        vod_para.struEndTime.dwMinute = end_time.minute
        vod_para.struEndTime.dwSecond = end_time.second

        logger.info(f"NET_DVR_PlayBackByTime_V40 发起回放: user_id={user_id}, 通道={channel_no}, win_id={win_id} (0x{win_id:X})")
        pb_handle = self.sdk_lib.hcnetsdk.NET_DVR_PlayBackByTime_V40(
            user_id,
            ctypes.byref(vod_para)
        )

        if pb_handle < 0:
            err = self.sdk_lib.get_last_error()
            logger.error(f"NET_DVR_PlayBackByTime_V40 失败 (通道 {channel_no}), 错误码: {err}")
            return -1

        logger.info(f"NET_DVR_PlayBackByTime_V40 回放成功: handle={pb_handle}")
        # 启动回放
        self.sdk_lib.hcnetsdk.NET_DVR_PlayBackControl(
            pb_handle,
            NET_DVR_PLAYSTART,
            0,
            None
        )
        self._attach_stats_callback(pb_handle, is_playback=True)

        return pb_handle

    def start_playback_by_name(
        self,
        user_id: int,
        file_name: str,
        win_id: int
    ) -> int:
        if not self.is_available:
            logger.info(f"[模拟模式] 按文件名回放: {file_name}")
            return 4001

        pb_handle = self.sdk_lib.hcnetsdk.NET_DVR_PlayBackByName(
            user_id,
            file_name.encode('utf-8'),
            win_id
        )

        if pb_handle < 0:
            err = self.sdk_lib.get_last_error()
            logger.error(f"NET_DVR_PlayBackByName 失败 ({file_name}), 错误码: {err}")
            return -1

        self.sdk_lib.hcnetsdk.NET_DVR_PlayBackControl(
            pb_handle,
            NET_DVR_PLAYSTART,
            0,
            None
        )
        return pb_handle

    def playback_control(
        self,
        playback_handle: int,
        command: PlaybackCommand,
        param: int = 0
    ) -> bool:
        if not self.is_available:
            logger.debug(f"[模拟模式] 回放控制: {command.name}, param={param}")
            return True

        cmd_map = {
            PlaybackCommand.START: NET_DVR_PLAYSTART,
            PlaybackCommand.PAUSE: NET_DVR_PLAYPAUSE,
            PlaybackCommand.RESTART: NET_DVR_PLAYRESTART,
            PlaybackCommand.FAST: NET_DVR_PLAYFAST,
            PlaybackCommand.SLOW: NET_DVR_PLAYSLOW,
            PlaybackCommand.NORMAL: NET_DVR_PLAYNORMAL,
            PlaybackCommand.STEP_FRAME: NET_DVR_PLAYFRAME,
            PlaybackCommand.SET_POS: NET_DVR_PLAYSETPOS,
        }

        hik_cmd = cmd_map.get(command)
        if hik_cmd is None:
            return False

        if command == PlaybackCommand.SET_POS:
            pos_val = ctypes.c_uint(param)
            ret = self.sdk_lib.hcnetsdk.NET_DVR_PlayBackControl_V40(
                playback_handle,
                hik_cmd,
                ctypes.byref(pos_val),
                4,
                None,
                None
            )
        else:
            ret = self.sdk_lib.hcnetsdk.NET_DVR_PlayBackControl(
                playback_handle,
                hik_cmd,
                param,
                None
            )
        return bool(ret)

    def get_playback_pos(self, playback_handle: int) -> int:
        if not self.is_available:
            return 50

        pos_out = ctypes.c_uint(0)
        ret = self.sdk_lib.hcnetsdk.NET_DVR_PlayBackControl(
            playback_handle,
            NET_DVR_PLAYGETPOS,
            0,
            ctypes.byref(pos_out)
        )
        if ret:
            return pos_out.value
        return 0

    def stop_playback(self, playback_handle: int) -> bool:
        if not self.is_available:
            return True

        self._detach_stats_callback(playback_handle, is_playback=True)
        ret = self.sdk_lib.hcnetsdk.NET_DVR_StopPlayBack(playback_handle)
        return bool(ret)

    def _attach_stats_callback(self, handle: int, is_playback: bool = False):
        """Attach lightweight byte-counting callback for bitrate measurement."""
        if not self.is_available or handle < 0:
            return
        tracker = StreamStatsTracker()
        self._stream_stats[handle] = tracker

        @REALDATACALLBACK
        def _on_stream_data(lHandle, dwDataType, pBuffer, dwBufSize, pUser):
            try:
                if dwBufSize > 0:
                    tracker.record_bytes(int(dwBufSize))
            except BaseException:
                pass

        self._data_callbacks[handle] = _on_stream_data
        try:
            if is_playback:
                if hasattr(self.sdk_lib.hcnetsdk, "NET_DVR_SetPlayDataCallBack"):
                    self.sdk_lib.hcnetsdk.NET_DVR_SetPlayDataCallBack(handle, _on_stream_data, 0)
            else:
                if hasattr(self.sdk_lib.hcnetsdk, "NET_DVR_SetRealDataCallBack"):
                    self.sdk_lib.hcnetsdk.NET_DVR_SetRealDataCallBack(handle, _on_stream_data, 0)
        except Exception as e:
            logger.debug(f"挂载海康码流统计回调异常: {e}")

    def _detach_stats_callback(self, handle: int, is_playback: bool = False):
        """Detach stream statistics callback before stopping play/playback."""
        try:
            if self.is_available and handle >= 0:
                if is_playback:
                    if hasattr(self.sdk_lib.hcnetsdk, "NET_DVR_SetPlayDataCallBack"):
                        self.sdk_lib.hcnetsdk.NET_DVR_SetPlayDataCallBack(handle, None, 0)
                else:
                    if hasattr(self.sdk_lib.hcnetsdk, "NET_DVR_SetRealDataCallBack"):
                        self.sdk_lib.hcnetsdk.NET_DVR_SetRealDataCallBack(handle, None, 0)
        except Exception:
            pass
        self._stream_stats.pop(handle, None)
        self._data_callbacks.pop(handle, None)

    def get_stream_stats(self, play_handle: int, is_playback: bool = False) -> Tuple[Optional[float], Optional[float]]:
        """Return (fps, bitrate_kbps) for an active Hikvision live or playback handle."""
        if not self.is_available or play_handle < 0:
            return (None, None)

        tracker = self._stream_stats.get(play_handle)
        if tracker is None:
            tracker = StreamStatsTracker()
            self._stream_stats[play_handle] = tracker

        bitrate_kbps = tracker.sample_bitrate_kbps()
        fps: Optional[float] = None

        try:
            port = -1
            if is_playback and hasattr(self.sdk_lib.hcnetsdk, "NET_DVR_GetPlayBackPlayerIndex"):
                port = self.sdk_lib.hcnetsdk.NET_DVR_GetPlayBackPlayerIndex(play_handle)
            elif not is_playback and hasattr(self.sdk_lib.hcnetsdk, "NET_DVR_GetRealPlayerIndex"):
                port = self.sdk_lib.hcnetsdk.NET_DVR_GetRealPlayerIndex(play_handle)

            if port >= 0 and self.sdk_lib.playctrl:
                if hasattr(self.sdk_lib.playctrl, "PlayM4_GetPlayedFrames"):
                    frames = int(self.sdk_lib.playctrl.PlayM4_GetPlayedFrames(port))
                    if frames >= 0:
                        fps = tracker.sample_fps_from_total_frames(frames)
                if (fps is None or fps <= 0) and hasattr(self.sdk_lib.playctrl, "PlayM4_GetCurrentFrameRate"):
                    nominal_fps = int(self.sdk_lib.playctrl.PlayM4_GetCurrentFrameRate(port))
                    if 0 < nominal_fps <= 120:
                        fps = float(nominal_fps)
        except Exception as e:
            logger.debug(f"查询海康帧率异常: {e}")

        return (fps, bitrate_kbps)

    def refresh_play(self, play_handle: int, win_id: int = 0) -> bool:
        """Notify Hikvision SDK to adapt to new window geometry after resize or maximize."""
        if not self.is_available or play_handle < 0:
            return True

        ret = False
        try:
            # 1. Notify HCNetSDK: NET_DVR_ChangeWndResolution
            if hasattr(self.sdk_lib.hcnetsdk, "NET_DVR_ChangeWndResolution"):
                try:
                    c_ret = self.sdk_lib.hcnetsdk.NET_DVR_ChangeWndResolution(play_handle)
                    logger.debug(f"NET_DVR_ChangeWndResolution handle={play_handle}, ret={c_ret}")
                    if c_ret:
                        ret = True
                except Exception as e:
                    logger.debug(f"NET_DVR_ChangeWndResolution 调用异常: {e}")

            # 2. Get PlayM4 port and notify PlayCtrl to adapt resolution
            # NOTE: Never call PlayM4_SetVideoWindow or PlayM4_RefreshPlay/NET_DVR_RefreshPlay here,
            # as they destroy and re-create the D3D/DirectDraw backbuffer and trigger WM_PAINT loops,
            # causing non-stop video surface flickering.
            if hasattr(self.sdk_lib.hcnetsdk, "NET_DVR_GetRealPlayerIndex") and hasattr(self.sdk_lib, "playctrl") and self.sdk_lib.playctrl:
                try:
                    port = self.sdk_lib.hcnetsdk.NET_DVR_GetRealPlayerIndex(play_handle)
                    if port >= 0:
                        if hasattr(self.sdk_lib.playctrl, "PlayM4_WndResolutionChange"):
                            self.sdk_lib.playctrl.PlayM4_WndResolutionChange(port)
                        ret = True
                except Exception as e:
                    logger.debug(f"PlayCtrl WndResolutionChange 异常: {e}")
        except Exception as e:
            logger.debug(f"refresh_play 异常: {e}")
        return ret

    def refresh_playback(self, playback_handle: int, win_id: int = 0) -> bool:
        """Notify Hikvision playback to adapt to new window geometry."""
        if not self.is_available or playback_handle < 0:
            return True

        ret = False
        try:
            # 1. NET_DVR_CHANGEWNDRESOLUTION = 36
            NET_DVR_CHANGEWNDRESOLUTION = 36
            if hasattr(self.sdk_lib.hcnetsdk, "NET_DVR_PlayBackControl_V40"):
                try:
                    c_ret = self.sdk_lib.hcnetsdk.NET_DVR_PlayBackControl_V40(
                        playback_handle,
                        NET_DVR_CHANGEWNDRESOLUTION,
                        None,
                        0,
                        None,
                        None
                    )
                    logger.debug(f"NET_DVR_PlayBackControl_V40(36) handle={playback_handle}, ret={c_ret}")
                    if c_ret:
                        ret = True
                except Exception as e:
                    logger.debug(f"NET_DVR_PlayBackControl_V40 异常: {e}")

            # 2. Also try NET_DVR_ChangeWndResolution if available
            if hasattr(self.sdk_lib.hcnetsdk, "NET_DVR_ChangeWndResolution"):
                try:
                    self.sdk_lib.hcnetsdk.NET_DVR_ChangeWndResolution(playback_handle)
                except Exception:
                    pass

            # 3. Get PlayM4 port for playback and notify PlayCtrl directly
            if hasattr(self.sdk_lib.hcnetsdk, "NET_DVR_GetPlayBackPlayerIndex") and hasattr(self.sdk_lib, "playctrl") and self.sdk_lib.playctrl:
                try:
                    port = self.sdk_lib.hcnetsdk.NET_DVR_GetPlayBackPlayerIndex(playback_handle)
                    if port >= 0:
                        if hasattr(self.sdk_lib.playctrl, "PlayM4_WndResolutionChange"):
                            self.sdk_lib.playctrl.PlayM4_WndResolutionChange(port)
                        if win_id > 0 and hasattr(self.sdk_lib.playctrl, "PlayM4_SetVideoWindow"):
                            self.sdk_lib.playctrl.PlayM4_SetVideoWindow(port, 0, win_id)
                        if hasattr(self.sdk_lib.playctrl, "PlayM4_RefreshPlay"):
                            self.sdk_lib.playctrl.PlayM4_RefreshPlay(port)
                        ret = True
                except Exception as e:
                    logger.debug(f"PlayBack PlayCtrl WndResolutionChange 异常: {e}")

            # 4. Also try NET_DVR_RefreshPlay as fallback
            if hasattr(self.sdk_lib.hcnetsdk, "NET_DVR_RefreshPlay"):
                self.sdk_lib.hcnetsdk.NET_DVR_RefreshPlay(playback_handle)
        except Exception as e:
            logger.debug(f"Playback Refresh 异常: {e}")
        return ret


