#!/usr/bin/env bash
# ==============================================================================
# WeViewCam 视频监控软件启动脚本 (Ubuntu / Linux x86_64)
# 自动配置海康 SDK 与大华 SDK 动态库搜索路径 (LD_LIBRARY_PATH) 并启动程序
# ==============================================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# 1. 搜寻并配置海康威视 Linux 64位 SDK 库文件目录
HIK_SDK_DIR=""
POSSIBLE_HIK_PATHS=(
    "$SCRIPT_DIR/sdk/hikvision/linux64"
    "$SCRIPT_DIR/HCNetSDKV6.1.11.30_build20260805_linux64_20260812103926/HCNetSDKV6.1.11.30_build20260805_linux64/库文件"
    "$SCRIPT_DIR/sdk/hikvision/lib"
    "$SCRIPT_DIR/lib"
)

for p in "${POSSIBLE_HIK_PATHS[@]}"; do
    if [ -d "$p" ] && [ -f "$p/libhcnetsdk.so" ]; then
        HIK_SDK_DIR="$p"
        break
    fi
done

if [ -z "$HIK_SDK_DIR" ]; then
    FOUND_HIK=$(find "$SCRIPT_DIR" -name "libhcnetsdk.so" 2>/dev/null | head -n 1)
    if [ -n "$FOUND_HIK" ]; then
        HIK_SDK_DIR="$(dirname "$FOUND_HIK")"
    fi
fi

# 2. 搜寻并配置大华 NetSDK Linux 64位库文件目录
DAHUA_SDK_DIR=""
POSSIBLE_DAHUA_PATHS=(
    "$SCRIPT_DIR/sdk/dahua/linux64"
    "$SCRIPT_DIR/adapters/dahua/NetSDK/Libs/linux64"
)

for p in "${POSSIBLE_DAHUA_PATHS[@]}"; do
    if [ -d "$p" ] && [ -f "$p/libdhnetsdk.so" ]; then
        DAHUA_SDK_DIR="$p"
        break
    fi
done

if [ -z "$DAHUA_SDK_DIR" ]; then
    FOUND_DH=$(find "$SCRIPT_DIR" -name "libdhnetsdk.so" 2>/dev/null | head -n 1)
    if [ -n "$FOUND_DH" ]; then
        DAHUA_SDK_DIR="$(dirname "$FOUND_DH")"
    fi
fi

# 3. 组装 LD_LIBRARY_PATH
NEW_LD_PATH=""

if [ -n "$HIK_SDK_DIR" ]; then
    echo "[Info] 发现海康威视 SDK 动态库路径: $HIK_SDK_DIR"
    export HIK_SDK_PATH="$HIK_SDK_DIR"
    NEW_LD_PATH="$HIK_SDK_DIR:$HIK_SDK_DIR/HCNetSDKCom"
else
    echo "[Warning] 未检测到海康 libhcnetsdk.so，海康设备功能可能受限。"
fi

if [ -n "$DAHUA_SDK_DIR" ]; then
    echo "[Info] 发现大华 NetSDK 动态库路径: $DAHUA_SDK_DIR"
    export DAHUA_SDK_PATH="$DAHUA_SDK_DIR"
    if [ -n "$NEW_LD_PATH" ]; then
        NEW_LD_PATH="$DAHUA_SDK_DIR:$NEW_LD_PATH"
    else
        NEW_LD_PATH="$DAHUA_SDK_DIR"
    fi
else
    echo "[Warning] 未检测到大华 libdhnetsdk.so，大华设备功能可能受限。"
fi

if [ -n "$NEW_LD_PATH" ]; then
    INTERNAL_PREFIX=""
    [ -d "$SCRIPT_DIR/_internal" ] && INTERNAL_PREFIX="$SCRIPT_DIR/_internal"
    VENV_QT_PREFIX=""
    if [ -z "$INTERNAL_PREFIX" ] && [ -d "$SCRIPT_DIR/.venv" ]; then
        VENV_QT_DIR=$(find "$SCRIPT_DIR/.venv/lib" -maxdepth 6 -type d -path "*/PyQt5/Qt5/lib" 2>/dev/null | head -n 1)
        [ -n "$VENV_QT_DIR" ] && VENV_QT_PREFIX="$VENV_QT_DIR"
    fi
    SYS_LIB_PREFIX=""
    [ -d "/lib/x86_64-linux-gnu" ] && SYS_LIB_PREFIX="/lib/x86_64-linux-gnu"
    [ -d "/usr/lib/x86_64-linux-gnu" ] && SYS_LIB_PREFIX="${SYS_LIB_PREFIX:+$SYS_LIB_PREFIX:}/usr/lib/x86_64-linux-gnu"
    export LD_LIBRARY_PATH="${INTERNAL_PREFIX:+$INTERNAL_PREFIX:}${VENV_QT_PREFIX:+$VENV_QT_PREFIX:}${SYS_LIB_PREFIX:+$SYS_LIB_PREFIX:}$NEW_LD_PATH${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi

# 确保视频播放基于 X11 窗口句柄渲染 (兼容 Ubuntu Wayland/X11 桌面)
if [ -z "$QT_QPA_PLATFORM" ]; then
    export QT_QPA_PLATFORM=xcb
fi

# 清除外部注入环境变量，防止 PYTHONPATH / LD_PRELOAD / QT_PLUGIN_PATH 劫持
unset PYTHONPATH PYTHONHOME LD_PRELOAD PYTHONSTARTUP QT_PLUGIN_PATH

# 强制 Python 标准输出和错误输出无缓冲，防止崩溃时日志丢失
export PYTHONUNBUFFERED=1

# 确保日志目录存在
mkdir -p "$SCRIPT_DIR/logs"

# 优先使用 PyInstaller 打包后的原生 ELF 可执行程序
if [ -x "$SCRIPT_DIR/WeViewCam" ]; then
    "$SCRIPT_DIR/WeViewCam" "$@" 2>&1 | tee -a "$SCRIPT_DIR/logs/startup.log"
    exit "${PIPESTATUS[0]}"
fi

# 检查并激活虚拟环境 (使用 -I 隔离模式忽略环境变量与 cwd sitecustomize.py)
VENV_PYTHON="$SCRIPT_DIR/.venv/bin/python3"
if [ -f "$VENV_PYTHON" ]; then
    echo "[Info] 正在使用虚拟环境: $SCRIPT_DIR/.venv"
    "$VENV_PYTHON" -I -u "$SCRIPT_DIR/main.py" "$@" 2>&1 | tee -a "$SCRIPT_DIR/logs/startup.log"
    exit "${PIPESTATUS[0]}"
else
    echo "[Info] 使用系统默认 python3 启动..."
    python3 -I -u "$SCRIPT_DIR/main.py" "$@" 2>&1 | tee -a "$SCRIPT_DIR/logs/startup.log"
    exit "${PIPESTATUS[0]}"
fi
