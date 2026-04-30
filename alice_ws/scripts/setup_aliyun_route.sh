#!/bin/bash
# scripts/setup_aliyun_route.sh
# 添加路由规则让阿里云 DashScope 流量绕过 VPN
#
# 使用方法:
#   sudo ./scripts/setup_aliyun_route.sh add     # 添加路由
#   sudo ./scripts/setup_aliyun_route.sh remove  # 移除路由
#   sudo ./scripts/setup_aliyun_route.sh status  # 查看状态

set -e

# 阿里云 DashScope IP 地址
ALIYUN_IPS=(
    "8.152.159.24"
    "39.96.198.249"
    "8.140.217.18"
    "39.96.213.166"
)

# 获取默认网关（非 VPN）
get_gateway() {
    # 查找非 tun 接口的默认路由
    ip route show | grep "default" | grep -v "tun" | awk '{print $3}' | head -1
}

# 获取默认网络接口（非 VPN）
get_interface() {
    ip route show | grep "default" | grep -v "tun" | awk '{print $5}' | head -1
}

add_routes() {
    local gateway=$(get_gateway)
    local interface=$(get_interface)

    if [ -z "$gateway" ] || [ -z "$interface" ]; then
        echo "Error: Cannot find default gateway or interface"
        exit 1
    fi

    echo "Gateway: $gateway"
    echo "Interface: $interface"
    echo ""
    echo "Adding routes for Aliyun DashScope..."

    for ip in "${ALIYUN_IPS[@]}"; do
        if ip route show | grep -q "$ip"; then
            echo "  Route for $ip already exists, skipping"
        else
            echo "  Adding route for $ip"
            ip route add "$ip/32" via "$gateway" dev "$interface"
        fi
    done

    echo ""
    echo "Done! Testing connection..."
    curl -s --connect-timeout 5 --max-time 10 -o /dev/null -w "HTTP Status: %{http_code}\n" https://dashscope.aliyuncs.com || echo "Connection test failed"
}

remove_routes() {
    echo "Removing routes for Aliyun DashScope..."

    for ip in "${ALIYUN_IPS[@]}"; do
        if ip route show | grep -q "$ip"; then
            echo "  Removing route for $ip"
            ip route del "$ip/32" 2>/dev/null || true
        else
            echo "  Route for $ip not found, skipping"
        fi
    done

    echo "Done!"
}

show_status() {
    echo "Current routes for Aliyun DashScope IPs:"
    echo ""
    for ip in "${ALIYUN_IPS[@]}"; do
        route=$(ip route show | grep "$ip" || echo "  (no route)")
        echo "  $ip: $route"
    done

    echo ""
    echo "Testing connection..."
    curl -s --connect-timeout 5 --max-time 10 -o /dev/null -w "HTTP Status: %{http_code}\n" https://dashscope.aliyuncs.com || echo "Connection failed"
}

# 更新 IP 列表（从 DNS 获取最新 IP）
update_ips() {
    echo "Fetching latest IPs for dashscope.aliyuncs.com..."
    host dashscope.aliyuncs.com 8.8.8.8 2>/dev/null | grep "has address" | awk '{print $NF}'
}

case "${1:-status}" in
    add)
        add_routes
        ;;
    remove)
        remove_routes
        ;;
    status)
        show_status
        ;;
    update)
        update_ips
        ;;
    *)
        echo "Usage: $0 {add|remove|status|update}"
        echo ""
        echo "Commands:"
        echo "  add     - Add routes to bypass VPN for Aliyun"
        echo "  remove  - Remove the bypass routes"
        echo "  status  - Show current route status"
        echo "  update  - Show latest IPs from DNS"
        exit 1
        ;;
esac
