<div align="center">
  <img src="WeViewCam_windows/icon.png" width="120" height="120" alt="WeViewCam Logo">
  <h1>WeViewCam</h1>
  <p><strong>A Modern, Unified Video Surveillance &amp; VMS Client Suite for Windows, Linux &amp; Android</strong></p>
  <p><strong>专为 Windows、Linux 桌面与 Android 移动终端打造的现代化视频监控与安防调试综合平台</strong></p>

  <p>
    <a href="#english">English</a> •
    <a href="#中文说明">中文说明</a>
  </p>

  <p>
    <img src="https://img.shields.io/badge/Platform-Windows%20%7C%20Linux%20%7C%20Android-0078D6?logo=linux" alt="Platform">
    <img src="https://img.shields.io/badge/Desktop-PyQt5%20%2F%20Qt5-41CD52?logo=qt" alt="Desktop Tech">
    <img src="https://img.shields.io/badge/Android-Java%20%7C%20Media3%20%7C%20SurfaceView-3DDC84?logo=android" alt="Android Tech">
    <img src="https://img.shields.io/badge/SDK-Hikvision%20%7C%20Dahua%20%7C%20ONVIF%20%7C%20RTSP-brightgreen" alt="Supported SDKs">
    <img src="https://img.shields.io/badge/Desktop-v26.12.005-orange" alt="Desktop Release">
    <img src="https://img.shields.io/badge/Android-v26.12.006-orange" alt="Android Release">
    <img src="https://img.shields.io/badge/i18n-中文%20%2F%20English-blueviolet" alt="Bilingual">
    <img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License">
  </p>
</div>

---

<a name="english"></a>
## 🇬🇧 English

### Overview

**WeViewCam** is an open-source, multi-platform Video Management System (VMS) and field-commissioning client suite designed for unified, low-latency surveillance monitoring, NVR channel management, 24-hour timeline playback, and zero-router LAN camera provisioning across desktop and mobile platforms.

The repository provides three tailored clients:
1. **[WeViewCam_windows](./WeViewCam_windows/) (`v26.12.005`)**: Desktop client for **Windows 10 / 11 (64-bit)** with official Hikvision (`HCNetSDK.dll` / `Sadp.dll`) & Dahua (`dhnetsdk.dll` / `dhplay.dll`) Win64 SDK direct hardware rendering (`HWND`) and PyInstaller portable packaging.
2. **[WeViewCam_ubuntu](./WeViewCam_ubuntu/) (`v26.12.005`)**: Desktop client for **Ubuntu / Linux x86_64 (20.04 / 22.04 / 24.04)**, optimized for Python 3.10–3.12 / PyQt5 stability (`QTreeWidget` anti-crash architecture), X11 direct rendering, Dahua PlaySDK hardware-accelerated playback, and pure-Python cross-subnet SADP cryptography.
3. **[WeViewCam_android](./WeViewCam_android/) (`v26.12.006`)**: Native mobile VMS & field-commissioning client for **Android**, powered by Hikvision & Dahua mobile SDKs, Media3 RTSP playback, and a **Type-C USB Ethernet direct-connect toolbox**.

### Key Features

- **Bilingual Interface (`zh_CN` / `en_US`)**:
  - System-default auto-detection plus live in-app language switching (`Language / 语言` menu on Desktop; Settings on Android) without restarting.
  - Localized UI, protocol labels, discovery & diagnostic logs, channel names (`CH 1` / `通道1`), and bilingual Excel import/export templates.
- **Multi-Protocol Device & CVR Support**:
  - Native **Hikvision** (`HCNetSDK`, including multi-group CVR channels), **Dahua / Imou** (`NetSDK` / `PlaySDK`), **ONVIF** (WS-Discovery / SOAP), and standard **RTSP** streams.
  - Unified device tree with online/offline status indicators, real-time CPU & memory system monitor, and one-click device/channel search.
- **High-Density Live View & Ergonomic Controls**:
  - **Desktop (`1 / 4 / 6 / 8 / 9 / 16 / 25 / 32` splits)** & **Android (`1 / 4 / 9 / 16` splits)** with persistent split-screen state.
  - Atomic flicker-free layout switching, auto-collapse of the PTZ sidebar in 25/32-screen modes, and automatic sub-stream selection above 16 screens to preserve host decode bandwidth.
  - **Drag-and-drop** channels into any viewport, **auto-advance focus** to the next empty slot, **double-click an NVR** to batch-load all enabled channels, and **true fullscreen mode** (`F11` / double-click video).
  - Seamless main/sub-stream switching, 8-direction PTZ control, presets, digital zoom, audio toggle, and instant snapshot capture.
- **NVR Channel Management**:
  - Dedicated channel manager to inspect channel online status, batch-enable all channels, enable online-only channels, disable all, or customize channel names.
  - Responsive Android layout with 2-column action buttons in portrait mode and single-row toolbar in landscape.
- **24-Hour Timeline Playback**:
  - Interactive timeline scrubbing, recording segment retrieval, smooth multi-slice switching with hardware debounce protection, safe stream teardown, and Dahua PlaySDK hardware-accelerated streaming.
- **Zero-Router LAN Discovery & Field Commissioning (Windows / Ubuntu / Android)**:
  - **Multi-Protocol Scan**: Concurrent Hikvision SADP (`239.255.255.250:37020`), Dahua NetSDK search, and ONVIF WS-Discovery (`239.255.255.250:3702`) with NIC selection (plus Android Type-C USB Ethernet `Network.bindSocket` isolation).
  - **Cross-Subnet Encrypted Activation**: Pure-Python & pure-Java Hikvision SADP `exchangecode` (RSA-1024 PKCS#1 + `AES-128-ECB`) plus Dahua `InitDevAccount`, allowing activation of factory-default `192.168.1.64` / `192.168.1.108` cameras without changing host/phone subnet.
  - **Cross-Subnet Single & Batch Sequential IP Modification**: SADP `update` / `exchangecode` / ISAPI RFC 2617 Digest fallback and Dahua NetSDK IP config, preserving original command/HTTP ports and automatically skipping `.0` / `.255` in batch mode.
  - **Factory Reset & One-Click NVR Channel Mounting**: Hikvision `NET_DVR_RemoteControl(3420)` + ISAPI Digest reset and Dahua reset; automatic free-slot & `"0.0.0.0"`/disabled-slot detection for mounting cameras onto Hikvision/Dahua NVRs (`err=11` `mode=6/0` fallback).
- **Excel (`.xlsx`) / CSV Batch Import, Export & Cross-Platform Backup**:
  - Multi-sheet Excel export/import, bilingual template download, Hikvision NVR channel offset smart mapping, and 100% cross-platform JSON/encrypted backup compatibility across Windows, Ubuntu, and Android.

### Quick Start

- **Windows**: Enter `WeViewCam_windows/` and run `run.bat` (or package portable build with `python pack.py`).
- **Ubuntu**: Enter `WeViewCam_ubuntu/`, create/activate `.venv` with `pip install -r requirements.txt`, and run `./run.sh` (or package tarball with `.venv/bin/python package_ubuntu.py`).
- **Android**: Open `WeViewCam_android/` in Android Studio or build via `./gradlew assembleRelease`.

### Project Structure

```text
WeViewCam/
├── WeViewCam_windows/          # Windows 10/11 64-bit Client (PyQt5 + Win64 SDK)
│   ├── adapters/               # Hikvision, Dahua & ONVIF/RTSP adapters
│   ├── core/                   # Device manager, i18n, LAN discovery, NVR provisioning & player
│   ├── locales/                # Bilingual zh_CN.json / en_US.json dictionaries
│   ├── ui/                     # Live view (up to 32 splits), PTZ, timeline & discovery UI
│   ├── sdk/                    # Official Hikvision & Dahua Win64 SDK DLLs
│   ├── run.bat                 # One-click runner
│   └── pack.py                 # PyInstaller portable packager
├── WeViewCam_ubuntu/           # Ubuntu / Linux x86_64 Client (PyQt5 + Linux64 SDK)
│   ├── adapters/               # Hikvision, Dahua & ONVIF/RTSP adapters
│   ├── core/                   # Device manager, i18n, pure-Python SADP crypto, NVR provisioning
│   ├── locales/                # Bilingual zh_CN.json / en_US.json dictionaries
│   ├── ui/                     # QTreeWidget high-stability UI, timeline & discovery UI
│   ├── sdk/                    # Official Hikvision & Dahua Linux64 SDK SOs
│   ├── run.sh                  # Isolated LD_LIBRARY_PATH runner
│   └── package_ubuntu.py       # Release tarball packager
├── WeViewCam_android/          # Android Native Client (Java + Gradle)
│   ├── app/src/main/java/.../core/discovery/  # SADP crypto, multi-protocol scan & NVR mount
│   ├── app/src/main/java/.../core/network/    # Type-C USB Ethernet socket binding
│   ├── app/src/main/java/.../ui/discovery/    # Android LAN discovery & batch config dialog
│   └── app/build.gradle        # Gradle build script (auto-copies APK to root)
└── CHANGELOG.md                # Release history & version notes
```

---

<a name="中文说明"></a>
## 🇨🇳 中文说明

### 项目概述

**WeViewCam** 是一款开源、跨平台的现代化视频监控管理（VMS）与现场工程调试客户端套件，支持 **Windows、Ubuntu (Linux x86_64) 与 Android** 三端，覆盖多画面实时预览、NVR 通道批量管理、云台控制、24 小时录像回放以及无路由器直连的摄像机批量激活/改 IP/NVR 挂载全流程。

仓库包含三个独立适配的客户端工程：
1. **[WeViewCam_windows](./WeViewCam_windows/)（`v26.12.005`）**：**Windows 10/11 64 位客户端**。集成海康威视与大华 Win64 原生 SDK，HWND 句柄直传硬件解码渲染，支持 PyInstaller 一键便携打包。
2. **[WeViewCam_ubuntu](./WeViewCam_ubuntu/)（`v26.12.005`）**：**Ubuntu / Linux x86_64 专用客户端**（适配 20.04 / 22.04 / 24.04）。针对 Python 3.10–3.12 与 PyQt5 深度优化，采用 `QTreeWidget` 消除底层崩溃，支持 X11 视口直出、大华 PlaySDK 硬件流式回放与纯 Python 跨网段 SADP 加密握手。
3. **[WeViewCam_android](./WeViewCam_android/)（`v26.12.006`）**：**Android 原生移动客户端**。集成海康/大华移动端 SDK、Media3 RTSP 播放与 **Type-C 有线网卡直连工具箱**，手机插上网线即可现场调试摄像头。

### 核心功能详解

1. **中英双语实时切换（`zh_CN` / `en_US`）**：
   - 支持跟随系统语言自动识别，并可在桌面端（`Language / 语言` 菜单）与 Android 端设置中**免重启热切换**；
   - 完整覆盖界面控件、设备协议标签、搜索激活日志、默认通道命名（`通道1` / `CH 1`）与双语 Excel 导入导出模板。
2. **多厂商全协议与 CVR 支持**：
   - 原生集成 **海康威视 (`HCNetSDK` / `Sadp`，含多组 CVR 通道解析)**、**大华 / 乐橙 (`NetSDK` / `PlaySDK`)**、**ONVIF (WS-Discovery / SOAP)** 及标准 **RTSP** 流媒体协议；
   - 统一设备树实时展示设备与通道在线状态，内置系统 CPU / 内存占用监控与设备快速检索。
3. **高密度多分屏实时预览与高效交互**：
   - 桌面端支持 **1 / 4 / 6 / 8 / 9 / 16 / 25 / 32 画面**，Android 端支持 **1 / 4 / 9 / 16 画面**，分屏布局状态自动持久化；
   - 原子化无闪烁分屏切换，25/32 画面自动收起右侧云台面板，超 16 画面自动切换子码流保障解码流畅；
   - 支持**拖拽通道上墙**、**播放窗口焦点自动顺延**、**双击 NVR 一键批量加载已启用通道**、以及 **真全屏预览模式**（`F11` / 双击画面隐藏外围工具栏）；
   - 支持主/子码流无缝切换、8 向 PTZ 云台控制、预置点调用、电子放大、音频开关与即时抓拍。
4. **NVR 通道管理与批量启停**：
   - 提供独立的通道管理弹窗，支持查看通道在线状态、**全部启用**、**仅启用在线通道**、**全选停用**与通道名称自定义；
   - Android 端针对竖屏/横屏自适应排版（竖屏双列按钮、横屏单行布局）。
5. **24 小时录像精准回放**：
   - 支持时间轴拖拽定位、录像段检索、多切片双击防抖平滑切换、安全流释放，以及大华 PlaySDK 硬件加速流式回放。
6. **局域网搜索与现场工程调试工具箱（Windows / Ubuntu / Android 三端对齐）**：
   - **多协议并发搜索**：同时扫描海康 SADP（`239.255.255.250:37020`）、大华 NetSDK 与 ONVIF（`239.255.255.250:3702`），支持指定物理网卡；Android 端支持绑定 Type-C USB 有线网卡，隔离 4G/Wi-Fi 干扰；
   - **跨网段加密激活**：内置海康 SADP `exchangecode`（RSA-1024 PKCS#1 + `AES-128-ECB`）加密握手及大华/乐橙 `InitDevAccount` 账号初始化，即使电脑/手机与出厂相机（`192.168.1.64` / `192.168.1.108`）不在同一网段也可直接激活；
   - **单个 & 批量顺序改 IP**：支持跨网段 SADP `update`（`Base64(MD5)` / `exchangecode` / ISAPI RFC 2617 Digest 三级回退）及大华 NetSDK 改 IP，保持原服务端口与 HTTP 端口不变，批量分配自动跳过 `.0` / `.255`；
   - **完全恢复出厂与一键挂载 NVR**：支持海康 `NET_DVR_RemoteControl(3420)` / ISAPI Digest 及大华摄像机恢复出厂；支持一键将已调通的摄像头挂载到海康/大华 NVR 空闲通道（自动兼容 `"0.0.0.0"` 与禁用槽位，遇 `err=11` 自动切换 `mode=6/0` 重试）；
   - **实时双语诊断日志**：内置可滚动调试日志面板，方便现场排查网口、组播与协议回包。
7. **Excel / CSV 批量导入导出与跨端配置互通**：
   - 支持多 Sheet `.xlsx` 与 `.csv` 批量导入导出、中英文标准模板下载及海康 NVR 起始通道偏移自动对齐；
   - Windows、Ubuntu 与 Android 三端设备配置与加密备份格式 100% 互通。

### 快速开始

- **Windows**：进入 `WeViewCam_windows/`，运行 `run.bat`（或执行 `python pack.py` 打包便携版）。
- **Ubuntu**：进入 `WeViewCam_ubuntu/`，创建 `.venv` 并安装 `requirements.txt` 后运行 `./run.sh`（或执行 `.venv/bin/python package_ubuntu.py` 打包发布包）。
- **Android**：使用 Android Studio 打开 `WeViewCam_android/`，或执行 `./gradlew assembleRelease` 构建 Release APK。

### 更新日志

完整版本演进与修复记录请查看 [CHANGELOG.md](./CHANGELOG.md)。
