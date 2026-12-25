# WeViewCam-Open 版本更新日志 (Changelog)

所有关于 **WeViewCam-Open** 开源版本的重大更新、新增功能、系统适配与缺陷修复记录均归档于此。

---

## [Android v26.12.007 · 局域网发现筛选、双通道 NVR 挂载与深色弹窗修复] - 2026-12-25

1. **搜索与多维筛选**：`LanDiscoveryDialog` 新增关键词搜索（IP / 端口 / 型号 / MAC / 序列号 / 来源）、品牌下拉筛选（全部 / 海康 / 大华 / ONVIF）及激活状态筛选（全部 / 未激活 / 已激活），“全选”仅作用于当前筛选后的可见设备。
2. **双通道/多通道海康相机挂载 NVR**：`LanDeviceDiscoveryManager.mountCamerasToNvr()` 新增 `probeHikvisionCameraChannels()`（`NET_DVR_Login_V40` + `devInfo.read()`），在同一 NVR 分组内复用同一个 `struIPDevInfo` 槽位挂载全部通道。
3. **深色弹窗配色修复**：新增 `DarkAlertDialog` 主题与 `item_spinner_dark.xml` 下拉样式，统一修复激活及其他 5 个弹窗的“白框白字”问题。


---

## [Windows / Ubuntu v26.12.005] - 2026-12-14

1. **桌面端中英文双语国际化（i18n）支持（Ubuntu & Windows）**：
   - 新增 `core/i18n.py`、`locales/zh_CN.json`、`locales/en_US.json` 与 `tests/test_i18n.py`，支持 `auto`（跟随系统语言）/ `zh_CN`（简体中文）/ `en_US`（English）三种模式及运行期免重启即时切换（`retranslate_ui`）；
   - 完成主窗口、设备树、实时预览、录像回放、系统监控、设备发现/激活/改 IP/恢复出厂、设备管理/通道管理弹窗、Excel 导入导出与各协议驱动日志提示的全量 `tr(...)` 词条覆盖；
   - 更新 `WeViewCam.spec` 打包 `locales/` 目录并同步 Windows Open 版本号至 `26.12.005`。

---

## [Windows / Ubuntu v26.12.004 & Android v26.12.005] - 2026-12-09

1. **大华 / 乐橙（Dahua / Imou）局域网发现与配置修复（全端同步）**：
   - 修复 `discover_dahua` / `discoverDahua` 中 `byInitStatus` 激活状态位判定反转问题（`0`/`2` 已激活、`1` 未激活）；
   - 桌面端完整拷贝 `DEVICE_NET_INFO_EX2` 结构体避免 `ModifyDeviceEx` 改 IP 类型不匹配，三端统一填充 `bNewWordLen` / `szNewPassWord`；
   - 新增桌面端 `_dahua_factory_reset` 与 Android 端 `factoryResetDahua`，通过 NetSDK `RESTOREDEFAULT` + 端口存活探测二次确认（兼容乐橙 TD1P 等固件一次点击重启重置）并支持 HTTP Digest CGI（`magicBox.cgi`）回退；
   - Android 端补充 `ensureDahuaSdk()` 按需初始化与 MAC 兜底激活/改 IP 支持。
2. **Ubuntu 桌面端发现弹窗稳定性与布局优化**：
   - 强制禁用 Qt5 Linux 无障碍桥接，将 `DeviceDiscoveryDialog` 设备列表替换为扁平 `QTreeWidget` + 异步双击弹窗，彻底消除 Ubuntu 24.04 双击段错误并优化默认列宽。

---

## [Windows / Ubuntu v26.12.003 & Android v26.12.004] - 2026-12-08

本次更新同步升级 **Windows / Ubuntu / Android** 三端至 Stitch Surveillance Command System 暗色指挥中心视觉体系，并修复桌面端按钮高度与通道管理列表行高对齐问题。

### 🎨 UI 与交互升级 (Windows & Ubuntu & Android)

1. **桌面端（Windows / Ubuntu `v26.12.003`）Stitch UI 重构与功能对齐**：
   - 全局同步深蓝夜间色板（`#0B111E` / `#131C2E` / `#1E293B` / `#3B82F6`）、卡片布局、设备树与回放时间轴样式；
   - 新增内嵌矢量图标系统（含无 `QtSvg` 纯 `QPainter` 兜底）、日期框日历指示图标、补齐「启用在线通道」与状态栏实时 `CPU / 内存 / GPU / 解码路数` 监控。
2. **Android 端（`v26.12.004`）Stitch 视觉、触控热区升级与录像回放修复**：
   - 同步 `colors.xml`、`styles.xml`、`nav_item_color.xml`、`bg_badge_online.xml`、`10dp` 设备卡片圆角与 `LanDiscoveryDialog` 紧凑操作胶囊按钮排版，提升按钮高度至 `34–42dp`、间距 `8dp` 并清除 UI 控件 Emoji；
   - 修复录像回放时间轴拖动被父容器拦截无法点选时间的问题，并新增自定义播放时间点选择（`TimePickerDialog`）；
   - 修复多次切换日期后海康 SDK 检索状态未重置/并发导致检索不到录像文件的问题（`HikvisionAdapter.findRecords` 同步加锁与自动重登）；
   - 修复回放暂停/停止等按钮切换页面或切回前后台后失效的问题（统一生命周期内 `sdkExecutor` 管理）。

---

## [v26.12.002] - 2026-12-06

本次更新全面升级 **Windows / Ubuntu / Android** 三端的局域网摄像机发现、跨网段激活、改 IP、恢复出厂及一键挂载 NVR 工具链（并同步发布独立 Python 库 `weviewcam_discovery` 与桌面工具 `CamDiscoveryTool`）。

### 🌟 核心更新 (Windows & Ubuntu & Android)

1. **跨网段海康 SADP 加密激活与改 IP 全面打通（含纯 Python / 纯 Java 实现）**：
   - 修复跨网段海康 SADP `exchangecode` 密钥交换协议：生成 RSA-1024 PKCS#1 公钥（`MIGJAoGB...`），以 `RSA/ECB/PKCS1Padding` 解密设备返回的 `szRandom`，再使用 `AES-128-ECB`（`key = szRandom[0..16)`，`plaintext = szRandom[0..16) + pwd_zero_16`）加密激活密码，不依赖官方闭源库即可在 Linux/Android 完成跨网段加密激活；
   - 修复 SADP `update` 改 IP：`Password` 采用 `Base64(MD5(password))` 并附带 `<PWErrorParse>true</PWErrorParse>` 与原端口/IPv6 字段（失败后自动回退 `exchangecode` 加密与 ISAPI Digest）；
   - 修复命令包重复发送 `255.255.255.255` 广播导致设备回包冲突及组播回环自收的问题：命令包改为仅向 `239.255.255.250:37020` 单次组播，并按 `<ProbeMatch>` + `<Uuid>` 精确匹配回包。

2. **Android 端 Type-C 有线直连工具箱全面同步 (`v26.12.002`)**：
   - 新增 [SadpCryptoHelper.java](file:///D:/code/WeViewCam/WeViewCam-Open/WeViewCam_android/app/src/main/java/com/weviewcam/client/core/discovery/SadpCryptoHelper.java)：提供纯 Java RSA-1024 PKCS#1、AES-128-ECB、MD5-Base64、RFC 2617 HTTP Digest 认证及跳过 `.0`/`.255` 的批量顺序 IP 分配；
   - 修复 Android 未激活设备发现失败：在 `LanDeviceDiscoveryManager` 中增加绑定 `UDP 37020` 并加入 `239.255.255.250` 组播组的接收 Socket，与发送 Socket 双路接收组播/广播 `ProbeMatch`；
   - 修复 Android 恢复出厂提示成功但未重置的问题：优先调用 `HCNetSDKJNAInstance.NET_DVR_RemoteControl(userId, 3420, CompleteRestoreInfo)` 执行完全恢复出厂，失败后依次尝试 ISAPI Digest（`factoryReset?mode=full` / `factoryDefault?type=full` / `mode=basic`），最后才回退 `NET_DVR_RestoreConfig`；
   - 同步 UI 升级：新增全选/多选、批量顺序改 IP、单设备恢复出厂、一键挂载到海康 NVR 与底部实时诊断日志区；修正激活密码提示文案（8-16 位含字母/数字等至少两类即可）；对齐 Stitch 暗色指挥中心视觉系统（`colors.xml`、`styles.xml`、`nav_item_color`、`10dp` 卡片与紧凑操作胶囊按钮）。

3. **Ubuntu 局域网网卡枚举与多网卡组播监听修复 (`v26.12.002`)**：
   - 修复 Linux 网卡枚举（`SIOCGIFCONF` + `ip -4 -o addr` 回退），新增 `0.0.0.0:37020` / `0.0.0.0:3702` 组播接收监听与 `CRYPTOGRAPHY_OPENSSL_NO_LEGACY=1` 兼容。

4. **NVR 一键挂载与桌面端体验优化**：
   - 修复海康 NVR 挂载时 `"0.0.0.0"` 及禁用槽位占用判断问题，并在遇到 `err=11` 时自动在 `mode=6` / `mode=0` 间切换重试；
   - `Sadp.dll` 修正 `_SADP_DEV_NET_PARAM` 结构体尺寸（436 字节）；
   - 清理所有 UI 占位示例与文档中的测试网段 IP，统一为通用示例 `192.168.1.2`。
5. **桌面端 Stitch 暗色指挥中心视觉升级（Windows & Ubuntu）**：
   - 升级 `ui/styles.py` 全局 QSS（`#0B111E` 深石板底色、`#131C2E` 卡片面板、`#1E293B` 边框、`#3B82F6` 主强调蓝），并同步优化 `main_window.py`、`live_view_widget.py`、`video_widget.py`、`playback_widget.py`、`timeline_bar.py` 与 `device_discovery_dialog.py`。

### 📁 发布构件 (Artifacts)
- **Windows**：`weviewcam_windows_v26.12.002.zip`
- **Ubuntu**：`weviewcam_ubuntu_v26.12.002.tar.gz`
- **Android**：`weviewcam_android_v26.12.002.apk`

---

## [v0.1.6] - 2026-11-16

本次更新为桌面版（Windows & Ubuntu）带来了广受工程与大容量监控用户期待的 **25 / 32 密集分屏模式**，以及**全量 Excel / CSV 表格批量导入导出与标准模板下载**系统，同时修复了海康数字通道偏移合并等重要细节。

---

### 🌟 核心更新 (Windows & Ubuntu 双端对齐)

1. **密集分屏模式升级 (25 画面 & 32 画面)**：
   - 增加 **25 画面 (5×5)** 与 **32 画面 (4×8)** 超大容量分屏；
   - **智能云台收起**：在 25 或 32 画面模式下，系统自动隐藏右侧云台方位控制面板，将全屏幕最大化让给监控画面；
   - **平滑原子化切换**：引入布局冻结机制（`setUpdatesEnabled`），彻底消除分屏切换时的窗口单屏突变与逐个搭积木式闪烁；
   - **性能与带宽保障**：当画面数超过 16 画面（25 或 32 画面）时，系统自动默认为流畅子码流，保护宿主机硬解码算力与网络带宽。

2. **Excel (.xlsx) / CSV (.csv) 批量导入导出与标准模板**：
   - 支持批量导出为带有多 Sheet 的 Excel 工作簿（设备汇总表 + 通道明细表）以及 CSV 格式；
   - 支持从本地 Excel / CSV 表格一键批量导入；
   - **内置标准导入模板下载**：支持一键导出包含海康/大华/ONVIF/RTSP 样例数据的中英文双语标准模板；
   - **智能通道偏移映射 (Smart Offset Mapping)**：自动对齐海康 NVR 底层物理通道起始偏移（如 33 号）与用户表格自然序号（1..N），杜绝重复叠加多余通道。

---

## [v0.1.5] - 2026-11-09

本次更新重点聚焦于 **Ubuntu (Linux x86_64) 原生适配的全面稳定** 以及 **大华 (Dahua) 原生 SDK 驱动与硬件解码管线的双端对齐**，彻底解决了 Python 3.12 环境下的段错误崩溃、录像切片切换异常与视口直驱渲染等核心痛点。

---

### 🐧 Ubuntu 平台 (Linux x86_64 / Ubuntu 20.04 / 22.04 / 24.04)

#### 🌟 新增特性 (New Features)
1. **大华 (Dahua) 原生 SDK Linux 驱动集成**：
   - 适配大华 Linux 64 位原生 NetSDK (`libnetsdk.so`, `libdhnetsdk.so`, `libdhconfigsdk.so`)；
   - 支持大华 NVR / IPC 原生 SDK 实时双码流（主码流/子码流）毫秒级低延迟直驱预览；
   - 支持录像段检索 (`CLIENT_FindFileEx`) 与时间范围回放 (`CLIENT_PlayBackByTimeEx2`)。
2. **PlaySDK 硬件加速灌流管线**：
   - 集成大华官方 `libdhplay.so` 解码核心，构建原生流式回放链路（`GetFreePort` + `OpenStream` + `Play(port, winId)` + `InputData`），消除软解高 CPU 占用，实现流畅 25/30 FPS 渲染。

#### 🐛 核心缺陷修复 (Bug Fixes)
1. **根治 Python 3.12.3 + PyQt5 表格段错误 (SIGSEGV 退出码 139)**：
   - **问题现象**：在 Ubuntu 24.04 (Python 3.12.3) 下，录像切片列表或通道列表连续点击 3 次即触发底层崩溃；
   - **根因**：PyQt5 `QTableWidget` 内部的 `QItemSelectionModel` 在 Python 3.12 垃圾回收机制下触发 C++ 底层悬挂指针；
   - **修复**：全面将回放录像列表 (`playback_widget.py`) 与通道管理对话框 (`channel_management_dialog.py`) 重构为 `QTreeWidget(setRootIsDecorated=False)` 扁平多列架构，生命周期由 Qt 树节点安全托管，彻底杜绝闪退。
2. **修复录像连续切片切换时的 `AttributeError` 阻断**：
   - **问题现象**：双击录像列表切换不同切片时，报 `AttributeError: type object 'datetime.time' has no attribute 'sleep'`；
   - **根因**：文件头部 `from datetime import time` 别名覆盖了 Python 标准库 `time` 模块；
   - **修复**：规范重构导入为 `import time as py_time` 与 `from datetime import time as dt_time`，确保底层 150ms 硬件复位平滑延时正常执行。
3. **修复 X11 视口黑屏遮挡问题**：
   - 移除了视口控件的 `Qt.WA_PaintOnScreen` 与 QSS 纯黑样式背景覆盖，确保 X11 原生底层视频帧直出无遮盖渲染。
4. **消除 `LD_LIBRARY_PATH` 环境变量全局污染**：
   - 优化 `run.sh` 脚本的动态链接隔离机制，避免厂商 SDK 库污染系统 Nautilus 文件管理器与外部浏览器。

#### ⚡ 稳定性与跨语言优化 (Stability)
- **多切片平滑切换时序缓冲**：在大华 SDK 停止旧回放与发起新回放之间引入 150ms 硬件时序防抖，杜绝底层网络 socket 与解码器线程对 X11 `winId` 句柄的争抢碰撞。
- **动态链接与软链接自动装配**：在发布包内构建完善的 `libhcnetsdk.so`、`libplayercore.so` 及大华依赖软链接链条，开箱即用。

---

### 🪟 Windows 平台 (Windows 10 / 11 64-bit)

#### 🌟 新增特性 (New Features)
1. **大华 (Dahua) 原生 Win64 SDK 集成**：
   - 全面支持大华 64 位 NetSDK (`dhnetsdk.dll`) 与 PlaySDK (`dhplay.dll`)；
   - 支持 HWND 窗口句柄直传硬件加速解码与秒开播放；
   - 完整支持大华 NVR / IPC 录像检索、时间轴标尺映射与精准回放。
2. **海康威视 (Hikvision) Win64 原生渲染完善**：
   - 适配最新海康 Win64 SDK，支持实时双码流一键无缝重载切换；
   - 支持 8 向高精度 PTZ 云台控制与预置点调用。

#### 🐛 体验与稳定性优化 (Improvements & Fixes)
1. **统一列表组件稳定性架构**：
   - Windows 端同步对齐 `QTreeWidget` 表格渲染架构，消除频繁刷新列表时的界面卡顿与重绘闪烁。
2. **回放时间轴与切片切换顺畅度优化**：
   - 优化回放状态机防重入逻辑，多录像段连续双击快速切换不卡死、不假死。
3. **跨端设备配置 100% 互通**：
   - 支持导出/导入通用标准加密与 JSON 配置备份，与 Android 移动端备份文件完全无缝兼容。

#### 📦 打包与分发更新 (Packaging & Distribution)
- 优化 PyInstaller 单目录便携打包脚本，内置完整的海康威视与大华 Win64 原生 SDK 运行库环境；
- 生成独立运行绿色包 `weviewcam_windows_v0.1.5.zip`，解压即用，无需配置外部依赖。

---

### 🧪 测试与质量验证 (Testing & Verification)

- **单元测试覆盖**：`pytest tests/` 26 项核心单元测试（跨平台适配器、设备管理器、ONVIF 协议解析、时间轴计算、跨端备份恢复）**100% 通过**；
- **真机实测**：
  - Windows 11 64-bit 实测通过：海康、大华实时多屏预览、PTZ 云台控制、24小时回放；
  - Ubuntu 24.04 LTS (Python 3.12.3) 实测通过：大华/海康实时流直出、录像回放多段快速双击切换无崩溃、列表点击 100% 稳定。

---

### 📁 发布构件 (Artifacts)
- **Ubuntu 发布包**：`weviewcam_ubuntu_v0.1.5.tar.gz` (71.7 MB)
- **Windows 便携包**：`weviewcam_windows_v0.1.5.zip` (230.9 MB)
