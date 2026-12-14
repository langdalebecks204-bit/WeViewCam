# -*- coding: utf-8 -*-
"""
Lightweight System CPU, Memory & GPU (including VideoDecode) Utilization Monitor.
Uses native Win32 APIs (kernel32, psapi, pdh) via ctypes on Windows with zero external dependencies,
and sysfs / procfs / optional psutil / nvidia-smi on Linux.
"""

import ctypes
from dataclasses import dataclass
import os
import subprocess
import sys
import threading
import time
from typing import Dict, Optional, Tuple

if sys.platform.startswith("win"):
    from ctypes import wintypes
else:
    wintypes = None

from core.logger import get_logger

logger = get_logger("SystemMonitor")


@dataclass
class SystemMetrics:
    """Snapshot of system and process resource utilization."""

    cpu_percent: float = 0.0
    proc_cpu_percent: float = 0.0
    proc_mem_mb: float = 0.0
    gpu_percent: Optional[float] = None
    gpu_decode_percent: Optional[float] = None
    gpu_mem_used_mb: Optional[float] = None
    timestamp: float = 0.0


def format_metrics_text(metrics: SystemMetrics, active_streams: int = 0) -> str:
    """Format compact status-bar text for CPU, memory, GPU, and active decode streams."""
    from core.i18n import tr
    parts = [
        f"CPU {metrics.cpu_percent:.0f}%",
        f"{tr('sysmon.mem')} {metrics.proc_mem_mb:.0f}MB",
    ]
    if metrics.gpu_percent is not None:
        parts.append(f"GPU {metrics.gpu_percent:.0f}%")
    else:
        parts.append("GPU --")
    parts.append(tr("sysmon.streams", count=active_streams))
    return " | ".join(parts)


if wintypes is not None:
    class _FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]


    def _filetime_to_int(ft: _FILETIME) -> int:
        return (int(ft.dwHighDateTime) << 32) | int(ft.dwLowDateTime)


    class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]


    class _PDH_FMT_COUNTERVALUE_DOUBLE(ctypes.Structure):
        _fields_ = [
            ("CStatus", wintypes.DWORD),
            ("doubleValue", ctypes.c_double),
        ]


    class _PDH_FMT_COUNTERVALUE_ITEM_DOUBLE(ctypes.Structure):
        _fields_ = [
            ("szName", wintypes.LPWSTR),
            ("FmtValue", _PDH_FMT_COUNTERVALUE_DOUBLE),
        ]


class _Win32PdhGpuReader:
    """Reads Windows GPU Engine utilization (3D / VideoDecode / etc.) via pdh.dll."""

    _PDH_FMT_DOUBLE = 0x00000200
    _PDH_MORE_DATA = 0x800007D2

    def __init__(self):
        self._pdh = None
        self._query = ctypes.c_void_p()
        self._counter = ctypes.c_void_p()
        self._ready = False
        self._init_pdh()

    def _init_pdh(self):
        try:
            pdh = ctypes.WinDLL("pdh", use_last_error=True)
            pdh.PdhOpenQueryW.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
            pdh.PdhOpenQueryW.restype = ctypes.c_long

            pdh.PdhAddEnglishCounterW.argtypes = [
                ctypes.c_void_p,
                wintypes.LPCWSTR,
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_void_p),
            ]
            pdh.PdhAddEnglishCounterW.restype = ctypes.c_long

            pdh.PdhCollectQueryData.argtypes = [ctypes.c_void_p]
            pdh.PdhCollectQueryData.restype = ctypes.c_long

            pdh.PdhGetFormattedCounterArrayW.argtypes = [
                ctypes.c_void_p,
                wintypes.DWORD,
                ctypes.POINTER(wintypes.DWORD),
                ctypes.POINTER(wintypes.DWORD),
                ctypes.c_void_p,
            ]
            pdh.PdhGetFormattedCounterArrayW.restype = wintypes.DWORD

            pdh.PdhCloseQuery.argtypes = [ctypes.c_void_p]
            pdh.PdhCloseQuery.restype = wintypes.DWORD

            if pdh.PdhOpenQueryW(None, None, ctypes.byref(self._query)) != 0:
                return
            if (
                pdh.PdhAddEnglishCounterW(
                    self._query,
                    r"\GPU Engine(*)\Utilization Percentage",
                    None,
                    ctypes.byref(self._counter),
                )
                != 0
            ):
                pdh.PdhCloseQuery(self._query)
                return
            # First collection primes rate-based counters
            pdh.PdhCollectQueryData(self._query)
            self._pdh = pdh
            self._ready = True
        except Exception as e:
            logger.debug(f"PDH GPU 计数器不可用: {e}")
            self._ready = False

    def sample(self) -> Tuple[Optional[float], Optional[float]]:
        """Return (total_gpu_percent, video_decode_percent) or (None, None)."""
        if not self._ready or not self._pdh:
            return None, None
        try:
            if self._pdh.PdhCollectQueryData(self._query) != 0:
                return None, None
            buf_size = wintypes.DWORD(0)
            item_count = wintypes.DWORD(0)
            status = self._pdh.PdhGetFormattedCounterArrayW(
                self._counter,
                self._PDH_FMT_DOUBLE,
                ctypes.byref(buf_size),
                ctypes.byref(item_count),
                None,
            )
            if status != self._PDH_MORE_DATA and status != 0:
                return None, None
            if buf_size.value <= 0:
                return 0.0, 0.0

            raw_buf = (ctypes.c_ubyte * buf_size.value)()
            status = self._pdh.PdhGetFormattedCounterArrayW(
                self._counter,
                self._PDH_FMT_DOUBLE,
                ctypes.byref(buf_size),
                ctypes.byref(item_count),
                raw_buf,
            )
            if status != 0 or item_count.value <= 0:
                return None, None

            items = ctypes.cast(raw_buf, ctypes.POINTER(_PDH_FMT_COUNTERVALUE_ITEM_DOUBLE))
            # Group by (gpu_luid, eng_type) so dual-GPU systems (e.g. GPU0 Intel + GPU1 NVIDIA)
            # report the active GPU's utilization instead of being masked by an idle GPU.
            per_gpu_engines: Dict[Tuple[str, str], float] = {}
            for i in range(item_count.value):
                item = items[i]
                if item.FmtValue.CStatus != 0:
                    continue
                val = float(item.FmtValue.doubleValue)
                if val < 0.0:
                    continue
                name = item.szName or ""
                gpu_key = "gpu0"
                luid_idx = name.find("luid_")
                if luid_idx >= 0:
                    phys_idx = name.find("_phys_", luid_idx)
                    gpu_key = name[luid_idx:phys_idx] if phys_idx > luid_idx else name[luid_idx : luid_idx + 28]
                eng_type = "Other"
                marker = "engtype_"
                idx = name.find(marker)
                if idx >= 0:
                    eng_type = name[idx + len(marker) :]
                k = (gpu_key, eng_type)
                per_gpu_engines[k] = per_gpu_engines.get(k, 0.0) + val

            if not per_gpu_engines:
                return 0.0, 0.0
            decode_vals = [v for (_, et), v in per_gpu_engines.items() if et == "VideoDecode"]
            decode_pct = min(100.0, max(0.0, max(decode_vals))) if decode_vals else 0.0
            total_pct = min(100.0, max(0.0, max(per_gpu_engines.values())))
            return total_pct, decode_pct
        except Exception:
            return None, None

    def close(self):
        if self._ready and self._pdh and self._query:
            try:
                self._pdh.PdhCloseQuery(self._query)
            except Exception:
                pass
            self._ready = False


class SystemMonitor:
    """Background sampler tracking CPU, process memory, and GPU utilization."""

    def __init__(self, interval_sec: float = 2.0):
        self.interval_sec = max(0.5, float(interval_sec))
        self._lock = threading.Lock()
        self._latest = SystemMetrics(timestamp=time.time())
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self._prev_sys_idle = 0
        self._prev_sys_kernel = 0
        self._prev_sys_user = 0
        self._prev_proc_time = 0
        self._prev_wall = 0.0
        self._cpu_count = max(1, os.cpu_count() or 1)

        self._pdh_gpu: Optional[_Win32PdhGpuReader] = None
        if sys.platform.startswith("win"):
            self._pdh_gpu = _Win32PdhGpuReader()
            self._prime_win32_cpu()

    def _prime_win32_cpu(self):
        try:
            k32 = ctypes.WinDLL("kernel32", use_last_error=False)
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            k32.GetProcessTimes.argtypes = [
                wintypes.HANDLE,
                ctypes.POINTER(_FILETIME),
                ctypes.POINTER(_FILETIME),
                ctypes.POINTER(_FILETIME),
                ctypes.POINTER(_FILETIME),
            ]
            idle, kernel, user = _FILETIME(), _FILETIME(), _FILETIME()
            if k32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
                self._prev_sys_idle = _filetime_to_int(idle)
                self._prev_sys_kernel = _filetime_to_int(kernel)
                self._prev_sys_user = _filetime_to_int(user)
            ct, et, kt, ut = _FILETIME(), _FILETIME(), _FILETIME(), _FILETIME()
            if k32.GetProcessTimes(
                k32.GetCurrentProcess(), ctypes.byref(ct), ctypes.byref(et), ctypes.byref(kt), ctypes.byref(ut)
            ):
                self._prev_proc_time = _filetime_to_int(kt) + _filetime_to_int(ut)
            self._prev_wall = time.monotonic()
        except Exception:
            pass

    def sample_once(self) -> SystemMetrics:
        """Collect one synchronous metrics snapshot and cache it."""
        cpu_pct = 0.0
        proc_cpu_pct = 0.0
        mem_mb = 0.0
        gpu_pct: Optional[float] = None
        gpu_dec_pct: Optional[float] = None
        gpu_mem_mb: Optional[float] = None

        if sys.platform.startswith("win"):
            cpu_pct, proc_cpu_pct, mem_mb = self._sample_win32_cpu_mem()
            if self._pdh_gpu is not None:
                gpu_pct, gpu_dec_pct = self._pdh_gpu.sample()
            if gpu_pct is None:
                gpu_pct, gpu_mem_mb = self._sample_nvidia_smi()
        else:
            cpu_pct, proc_cpu_pct, mem_mb = self._sample_posix_cpu_mem()
            gpu_pct, gpu_mem_mb = self._sample_linux_gpu()

        metrics = SystemMetrics(
            cpu_percent=round(cpu_pct, 1),
            proc_cpu_percent=round(proc_cpu_pct, 1),
            proc_mem_mb=round(mem_mb, 1),
            gpu_percent=round(gpu_pct, 1) if gpu_pct is not None else None,
            gpu_decode_percent=round(gpu_dec_pct, 1) if gpu_dec_pct is not None else None,
            gpu_mem_used_mb=round(gpu_mem_mb, 1) if gpu_mem_mb is not None else None,
            timestamp=time.time(),
        )
        with self._lock:
            self._latest = metrics
        return metrics

    def _sample_win32_cpu_mem(self):
        cpu_pct = 0.0
        proc_cpu_pct = 0.0
        mem_mb = 0.0
        try:
            k32 = ctypes.WinDLL("kernel32", use_last_error=False)
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            k32.GetProcessTimes.argtypes = [
                wintypes.HANDLE,
                ctypes.POINTER(_FILETIME),
                ctypes.POINTER(_FILETIME),
                ctypes.POINTER(_FILETIME),
                ctypes.POINTER(_FILETIME),
            ]
            idle, kernel, user = _FILETIME(), _FILETIME(), _FILETIME()
            if k32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
                cur_idle = _filetime_to_int(idle)
                cur_kernel = _filetime_to_int(kernel)
                cur_user = _filetime_to_int(user)
                d_idle = cur_idle - self._prev_sys_idle
                d_total = (cur_kernel - self._prev_sys_kernel) + (cur_user - self._prev_sys_user)
                self._prev_sys_idle = cur_idle
                self._prev_sys_kernel = cur_kernel
                self._prev_sys_user = cur_user
                if d_total > 0:
                    cpu_pct = max(0.0, min(100.0, (d_total - d_idle) * 100.0 / d_total))

            now = time.monotonic()
            ct, et, kt, ut = _FILETIME(), _FILETIME(), _FILETIME(), _FILETIME()
            if k32.GetProcessTimes(
                k32.GetCurrentProcess(), ctypes.byref(ct), ctypes.byref(et), ctypes.byref(kt), ctypes.byref(ut)
            ):
                cur_proc = _filetime_to_int(kt) + _filetime_to_int(ut)
                dt_wall = now - self._prev_wall
                d_proc = cur_proc - self._prev_proc_time
                self._prev_proc_time = cur_proc
                self._prev_wall = now
                if dt_wall > 0:
                    # 100ns units -> seconds = d_proc / 1e7
                    proc_cpu_pct = max(0.0, min(100.0, (d_proc / 1e7) * 100.0 / (dt_wall * self._cpu_count)))

            psapi = ctypes.WinDLL("psapi", use_last_error=False)
            psapi.GetProcessMemoryInfo.argtypes = [
                wintypes.HANDLE,
                ctypes.POINTER(_PROCESS_MEMORY_COUNTERS),
                wintypes.DWORD,
            ]
            psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
            pmc = _PROCESS_MEMORY_COUNTERS()
            pmc.cb = ctypes.sizeof(pmc)
            if psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
                mem_mb = pmc.WorkingSetSize / (1024.0 * 1024.0)
        except Exception:
            pass
        return cpu_pct, proc_cpu_pct, mem_mb

    @staticmethod
    def _sample_posix_cpu_mem():
        try:
            import psutil

            p = psutil.Process()
            return (
                float(psutil.cpu_percent(interval=None)),
                float(p.cpu_percent(interval=None)),
                float(p.memory_info().rss / (1024.0 * 1024.0)),
            )
        except Exception:
            pass

        # Zero-dependency Linux /proc fallback
        cpu_pct = 0.0
        mem_mb = 0.0
        try:
            with open("/proc/stat", "r", encoding="utf-8") as fp:
                parts = fp.readline().split()
            if parts and parts[0] == "cpu" and len(parts) >= 5:
                vals = [int(x) for x in parts[1:]]
                idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
                total = sum(vals)
                prev = getattr(SystemMonitor, "_prev_proc_stat", None)
                SystemMonitor._prev_proc_stat = (total, idle)
                if prev is not None and total > prev[0]:
                    dt = total - prev[0]
                    di = idle - prev[1]
                    cpu_pct = max(0.0, min(100.0, 100.0 * (dt - di) / dt))
        except Exception:
            pass
        try:
            with open("/proc/self/status", "r", encoding="utf-8") as fp:
                for line in fp:
                    if line.startswith("VmRSS:"):
                        kb = float(line.split()[1])
                        mem_mb = kb / 1024.0
                        break
        except Exception:
            pass
        return cpu_pct, 0.0, mem_mb

    @staticmethod
    def _sample_nvidia_smi():
        try:
            creationflags = subprocess.CREATE_NO_WINDOW if sys.platform.startswith("win") else 0
            res = subprocess.run(
                ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used", "--format=csv,noheader,nounits"],
                capture_output=True,
                text=True,
                timeout=1.5,
                creationflags=creationflags,
            )
            if res.returncode == 0 and res.stdout.strip():
                parts = [p.strip() for p in res.stdout.strip().splitlines()[0].split(",")]
                gpu_u = float(parts[0]) if parts[0] else None
                mem_u = float(parts[1]) if len(parts) > 1 and parts[1] else None
                return gpu_u, mem_u
        except Exception:
            pass
        return None, None

    @classmethod
    def _sample_linux_gpu(cls):
        for card in ("card0", "card1"):
            p = f"/sys/class/drm/{card}/device/gpu_busy_percent"
            if os.path.isfile(p):
                try:
                    with open(p, "r", encoding="utf-8") as fp:
                        return float(fp.read().strip()), None
                except Exception:
                    pass
        return cls._sample_nvidia_smi()

    def start(self):
        """Start background polling thread."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="SystemMonitorWorker", daemon=True)
        self._thread.start()

    def _loop(self):
        while not self._stop_event.is_set():
            self.sample_once()
            self._stop_event.wait(self.interval_sec)

    def stop(self):
        """Stop background polling thread and release PDH handle."""
        self._stop_event.set()
        if self._pdh_gpu is not None:
            self._pdh_gpu.close()

    def get_latest_metrics(self) -> SystemMetrics:
        """Return latest cached metrics without blocking."""
        with self._lock:
            return self._latest
