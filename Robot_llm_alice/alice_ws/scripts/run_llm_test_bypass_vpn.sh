#!/bin/bash
# scripts/run_llm_test_bypass_vpn.sh
# 运行 LLM 测试时自动绕过 VPN 访问阿里云
#
# 使用方法:
#   ./scripts/run_llm_test_bypass_vpn.sh [test_name]
#   ./scripts/run_llm_test_bypass_vpn.sh single
#   ./scripts/run_llm_test_bypass_vpn.sh all

set -e

# 阿里云 DashScope IP 地址
ALIYUN_IPS=(
    "8.152.159.24"
    "39.96.198.249"
    "8.140.217.18"
    "39.96.213.166"
)

# 获取默认网关和接口（非 VPN）
GATEWAY=$(ip route show | grep "default" | grep -v "tun" | awk '{print $3}' | head -1)
INTERFACE=$(ip route show | grep "default" | grep -v "tun" | awk '{print $5}' | head -1)

# 检查是否需要 sudo
check_sudo() {
    if [ "$EUID" -ne 0 ]; then
        echo "需要 sudo 权限来添加路由规则"
        echo "请运行: sudo -E $0 $@"
        exit 1
    fi
}

# 添加路由
add_routes() {
    echo "添加阿里云路由规则 (绕过 VPN)..."
    for ip in "${ALIYUN_IPS[@]}"; do
        if ! ip route show | grep -q "$ip"; then
            ip route add "$ip/32" via "$GATEWAY" dev "$INTERFACE" 2>/dev/null || true
            echo "  + $ip"
        fi
    done
}

# 移除路由
remove_routes() {
    echo "移除阿里云路由规则..."
    for ip in "${ALIYUN_IPS[@]}"; do
        ip route del "$ip/32" 2>/dev/null || true
    done
}

# 清理函数（脚本退出时调用）
cleanup() {
    remove_routes
    echo "路由规则已清理"
}

# 主函数
main() {
    check_sudo

    if [ -z "$GATEWAY" ] || [ -z "$INTERFACE" ]; then
        echo "错误: 找不到非 VPN 的默认网关"
        exit 1
    fi

    echo "网关: $GATEWAY"
    echo "接口: $INTERFACE"
    echo ""

    # 设置退出时清理
    trap cleanup EXIT

    # 添加路由
    add_routes
    echo ""

    # 测试连接
    echo "测试阿里云连接..."
    if curl -s --connect-timeout 5 --max-time 10 -o /dev/null -w "" https://dashscope.aliyuncs.com 2>/dev/null; then
        echo "✓ 连接成功"
    else
        echo "✗ 连接失败，但继续尝试运行测试..."
    fi
    echo ""

    # 运行测试
    echo "运行 LLM 测试..."
    echo "========================================"

    # 获取脚本所在目录
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

    # 设置环境变量并运行测试
    cd "$PROJECT_DIR"

    # 使用 alice_llm_env conda 环境运行 Python 测试
    CONDA_BASE="/home/hhs/miniconda3"
    CONDA_ENV="$CONDA_BASE/envs/alice_llm_env"
    PYTHON_BIN="$CONDA_ENV/bin/python"

    # 设置 PYTHONPATH 确保 sudo 下也能找到所有包
    export PYTHONPATH="$PROJECT_DIR:$CONDA_ENV/lib/python3.10/site-packages:/home/hhs/.local/lib/python3.10/site-packages:$PYTHONPATH"

    DASHSCOPE_API_KEY="${DASHSCOPE_API_KEY:-sk-90739b9859ba4c4082468cacc79320b5}" \
        "$PYTHON_BIN" tests/run_l0_llm_test.py "$@"
}

main "$@"
