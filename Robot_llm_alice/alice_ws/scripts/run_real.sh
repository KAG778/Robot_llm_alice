#!/bin/bash
# scripts/run_real.sh — 完整链路运行脚本
#
# 语音输入 → L0 LLM解析 → L1 模板匹配 → L2 安全验证 → HTTP 下发
#
# 使用方法:
#   # 连接模拟机器人 (FakeRobotServer 需要另开终端启动)
#   sudo -E ./scripts/run_real.sh -i "把杯子拿给张三，然后关灯"
#
#   # 连接真实机器人
#   sudo -E ./scripts/run_real.sh -i "把杯子拿给张三" -u http://192.168.1.100:8080
#
#   # 仅规划 + JSON 落盘，不下发
#   sudo -E ./scripts/run_real.sh -i "把杯子拿给张三" --dry-run
#
#   # 使用 FakeRobotServer 自动启动模式
#   sudo -E ./scripts/run_real.sh -i "把杯子拿给张三" --fake-server

set -e

# ═══════════════════════════════════════════════════════════════
# 参数配置 (可修改)
# ═══════════════════════════════════════════════════════════════

# 指令文本 (必填, 通过 -i 传入)
INSTRUCTION=""

# 机器人 HTTP 地址 (可选, 默认 http://127.0.0.1:9090)
ROBOT_URL=""

# 仅规划不下发
DRY_RUN=false

# JSON 输出目录
OUTPUT_DIR="output/integration"

# 轮询间隔 (秒)
POLL_INTERVAL=2.0

# 轮询超时 (秒)
POLL_TIMEOUT=300.0

# 是否自动启动 FakeRobotServer
USE_FAKE_SERVER=false

# ═══════════════════════════════════════════════════════════════
# 阿里云 DashScope 绕过 VPN 配置
# ═══════════════════════════════════════════════════════════════

ALIYUN_IPS=(
    "8.152.159.24"
    "39.96.198.249"
    "8.140.217.18"
    "39.96.213.166"
)

# ═══════════════════════════════════════════════════════════════
# Conda 环境配置
# ═══════════════════════════════════════════════════════════════

CONDA_BASE="/home/hhs/miniconda3"
CONDA_ENV="$CONDA_BASE/envs/alice_llm_env"
PYTHON_BIN="$CONDA_ENV/bin/python"

# ═══════════════════════════════════════════════════════════════
# 解析命令行参数
# ═══════════════════════════════════════════════════════════════

while [[ $# -gt 0 ]]; do
    case $1 in
        -i|--instruction)
            INSTRUCTION="$2"
            shift 2
            ;;
        -u|--robot-url)
            ROBOT_URL="$2"
            shift 2
            ;;
        --dry-run)
            DRY_RUN=true
            shift
            ;;
        --fake-server)
            USE_FAKE_SERVER=true
            shift
            ;;
        -o|--output-dir)
            OUTPUT_DIR="$2"
            shift 2
            ;;
        --poll-interval)
            POLL_INTERVAL="$2"
            shift 2
            ;;
        --poll-timeout)
            POLL_TIMEOUT="$2"
            shift 2
            ;;
        -h|--help)
            echo "用法: sudo -E $0 -i <指令> [选项]"
            echo ""
            echo "选项:"
            echo "  -i, --instruction   自然语言指令 (必填)"
            echo "  -u, --robot-url     机器人 HTTP 地址"
            echo "  --dry-run           仅规划 + JSON 落盘，不下发"
            echo "  --fake-server       自动启动 FakeRobotServer"
            echo "  -o, --output-dir    JSON 输出目录 (默认 output/integration)"
            echo "  --poll-interval     轮询间隔秒数 (默认 2.0)"
            echo "  --poll-timeout      轮询超时秒数 (默认 300.0)"
            exit 0
            ;;
        *)
            echo "未知参数: $1"
            exit 1
            ;;
    esac
done

if [ -z "$INSTRUCTION" ]; then
    echo "错误: 必须通过 -i 指定指令"
    echo "用法: sudo -E $0 -i \"把杯子拿给张三，然后关灯\""
    exit 1
fi

# ═══════════════════════════════════════════════════════════════
# 网络: 绕过 VPN 直连阿里云
# ═══════════════════════════════════════════════════════════════

GATEWAY=$(ip route show | grep "default" | grep -v "tun" | awk '{print $3}' | head -1)
INTERFACE=$(ip route show | grep "default" | grep -v "tun" | awk '{print $5}' | head -1)

check_sudo() {
    if [ "$EUID" -ne 0 ]; then
        echo "需要 sudo 权限来添加路由规则"
        echo "请运行: sudo -E $0 $@"
        exit 1
    fi
}

add_routes() {
    echo "[网络] 添加阿里云路由规则 (绕过 VPN)..."
    for ip in "${ALIYUN_IPS[@]}"; do
        if ! ip route show | grep -q "$ip"; then
            ip route add "$ip/32" via "$GATEWAY" dev "$INTERFACE" 2>/dev/null || true
            echo "  + $ip"
        fi
    done
    echo ""
}

remove_routes() {
    echo "[网络] 移除阿里云路由规则..."
    for ip in "${ALIYUN_IPS[@]}"; do
        ip route del "$ip/32" 2>/dev/null || true
    done
}

# ═══════════════════════════════════════════════════════════════
# FakeRobotServer 管理
# ═══════════════════════════════════════════════════════════════

FAKE_SERVER_PID=""

start_fake_server() {
    echo "[FakeServer] 启动 FakeRobotServer..."
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

    # 使用临时文件获取实际端口
    FAKE_URL_FILE=$(mktemp)

    PYTHONPATH="$PROJECT_DIR:$PYTHONPATH" \
        "$PYTHON_BIN" -c "
from brain.integration.fake_robot_server import FakeRobotServer
import signal, sys
server = FakeRobotServer(port=9090)
server.start_background()
url = server.url
print(f'[FakeServer] 已启动: {url}')
with open('$FAKE_URL_FILE', 'w') as f:
    f.write(url)
sys.stdout.flush()
signal.pause()
" &
    FAKE_SERVER_PID=$!
    sleep 1

    # 从文件读取实际 URL
    if [ -f "$FAKE_URL_FILE" ] && [ -s "$FAKE_URL_FILE" ]; then
        ROBOT_URL=$(cat "$FAKE_URL_FILE")
    else
        ROBOT_URL="http://127.0.0.1:9090"
    fi
    rm -f "$FAKE_URL_FILE"

    echo "[FakeServer] PID=$FAKE_SERVER_PID  URL=$ROBOT_URL"
    echo ""
}

stop_fake_server() {
    if [ -n "$FAKE_SERVER_PID" ]; then
        echo "[FakeServer] 停止 PID=$FAKE_SERVER_PID"
        kill "$FAKE_SERVER_PID" 2>/dev/null || true
        wait "$FAKE_SERVER_PID" 2>/dev/null || true
    fi
}

# ═══════════════════════════════════════════════════════════════
# 清理
# ═══════════════════════════════════════════════════════════════

cleanup() {
    stop_fake_server
    remove_routes
    echo "[清理] 完成"
}

# ═══════════════════════════════════════════════════════════════
# 主流程
# ═══════════════════════════════════════════════════════════════

main() {
    check_sudo

    if [ -z "$GATEWAY" ] || [ -z "$INTERFACE" ]; then
        echo "警告: 找不到非 VPN 的默认网关，跳过路由配置"
    else
        echo "[网络] 网关: $GATEWAY  接口: $INTERFACE"
        trap cleanup EXIT
        add_routes
    fi

    # 测试阿里云连接
    echo "[网络] 测试阿里云连接..."
    if curl -s --connect-timeout 5 --max-time 10 -o /dev/null -w "" https://dashscope.aliyuncs.com 2>/dev/null; then
        echo "[网络] ✓ 阿里云连接正常"
    else
        echo "[网络] ✗ 阿里云连接失败，LLM 调用可能出错"
    fi
    echo ""

    # 启动 FakeServer (如果需要)
    if [ "$USE_FAKE_SERVER" = true ]; then
        start_fake_server
    fi

    # 项目路径
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
    cd "$PROJECT_DIR"

    export PYTHONPATH="$PROJECT_DIR:$CONDA_ENV/lib/python3.10/site-packages:/home/hhs/.local/lib/python3.10/site-packages:$PYTHONPATH"

    # 构建 Python 命令
    CMD="$PYTHON_BIN -m brain.integration.run_real"
    CMD="$CMD --instruction \"$INSTRUCTION\""
    CMD="$CMD --output-dir \"$OUTPUT_DIR\""
    CMD="$CMD --poll-interval $POLL_INTERVAL"
    CMD="$CMD --poll-timeout $POLL_TIMEOUT"

    if [ "$DRY_RUN" = true ]; then
        CMD="$CMD --dry-run"
    fi

    if [ -n "$ROBOT_URL" ]; then
        CMD="$CMD --robot-url \"$ROBOT_URL\""
    fi

    # 打印配置
    echo "════════════════════════════════════════════════════════"
    echo "  Brain 完整链路运行"
    echo "════════════════════════════════════════════════════════"
    echo "  指令:       $INSTRUCTION"
    echo "  机器人:     ${ROBOT_URL:-"默认 (ROBOT_URL 环境变量或 127.0.0.1:9090)"}"
    echo "  dry-run:    $DRY_RUN"
    echo "  输出目录:   $OUTPUT_DIR"
    echo "  轮询间隔:   ${POLL_INTERVAL}s"
    echo "  轮询超时:   ${POLL_TIMEOUT}s"
    echo "════════════════════════════════════════════════════════"
    echo ""

    # 运行
    eval "$CMD"
}

main
