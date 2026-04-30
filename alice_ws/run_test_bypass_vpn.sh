#!/bin/bash
# 绕过 Astrill VPN 直连阿里云 DashScope，仅对本脚本生效
# 原理：为阿里云 IP 添加更高优先级的直连路由，绕过 tun0 隧道

set -e

# 阿里云 DashScope IP（通过 nslookup dashscope.aliyuncs.com 获取）
ALIYUN_IPS=("39.96.198.249" "8.140.217.18")
GATEWAY="192.168.3.1"
DEVICE="eno1np0"

# 添加直连路由
add_routes() {
    echo "[路由] 添加阿里云直连路由（绕过 VPN）..."
    for ip in "${ALIYUN_IPS[@]}"; do
        sudo ip route add "$ip/32" via "$GATEWAY" dev "$DEVICE" 2>/dev/null && \
            echo "  ✓ $ip → $GATEWAY ($DEVICE)" || \
            echo "  - $ip 路由已存在"
    done
}

# 删除直连路由
remove_routes() {
    echo "[路由] 清理阿里云直连路由..."
    for ip in "${ALIYUN_IPS[@]}"; do
        sudo ip route del "$ip/32" via "$GATEWAY" dev "$DEVICE" 2>/dev/null && \
            echo "  ✓ 已删除 $ip" || true
    done
}

# 确保退出时清理路由
trap remove_routes EXIT

# 1. 添加路由
add_routes

# 2. 验证连通性
echo ""
echo "[测试] 验证阿里云连通性..."
if curl -s --connect-timeout 5 -o /dev/null -w "%{http_code}" https://dashscope.aliyuncs.com | grep -q "4"; then
    echo "  ✓ 阿里云 DashScope 可达"
else
    echo "  ⚠ 连通性测试未返回预期状态码，但继续尝试运行..."
fi

# 3. 运行 Brain 测试
echo ""
echo "=========================================="
echo "  运行 Brain 完整链路测试（直连阿里云）"
echo "=========================================="
echo ""

export PYTHONPATH=/home/hhs/workspace/projects/alice_ws/PocketFlow:/home/hhs/workspace/projects/alice_ws:$PYTHONPATH
export QWEN_NO_PROXY=true
export QWEN_TIMEOUT_S=60

cd /home/hhs/workspace/projects/alice_ws
python examples/real_brain_lifecycle_test.py "$@"
