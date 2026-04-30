#!/bin/bash
# ROS2 环境下的完整测试启动脚本

echo "=========================================="
echo "Skill Manager - ROS2 Integration Test"
echo "=========================================="
echo ""

# 检查ROS2环境
if [ -z "$ROS_DISTRO" ]; then
    echo "⚠️  ROS2 environment not sourced!"
    echo ""
    echo "Please run:"
    echo "  source /opt/ros/jazzy/setup.bash"
    echo "  source /home/thor/KEVIN_WS/install/setup.bash"
    echo ""
    exit 1
fi

echo "✅ ROS2 Distro: $ROS_DISTRO"
echo ""

# 进入正确的目录
cd "$(dirname "$0")"

# 检查依赖
echo "Checking Python dependencies..."
python3 -c "import requests, flask" 2>/dev/null
if [ $? -ne 0 ]; then
    echo "Installing dependencies..."
    pip install requests flask
fi
echo "✅ Dependencies OK"
echo ""

# 启动8090服务器
echo "Starting 8090 replan server..."
python3 test_mock_8090_server.py > /tmp/test_8090.log 2>&1 &
SERVER_8090_PID=$!

# 等待服务器启动
echo "Waiting for 8090 server..."
for i in {1..10}; do
    sleep 1
    curl -s http://localhost:8090/ > /dev/null 2>&1
    if [ $? -eq 0 ]; then
        echo "✅ 8090 server started (PID: $SERVER_8090_PID)"
        break
    fi
    if [ $i -eq 10 ]; then
        echo "❌ Failed to start 8090 server"
        cat /tmp/test_8090.log
        kill $SERVER_8090_PID 2>/dev/null
        exit 1
    fi
done

echo ""
echo "=========================================="
echo "✅ Test Environment Ready!"
echo "=========================================="
echo ""
echo "8090 Server: Running (logs: /tmp/test_8090.log)"
echo ""
echo "Next steps:"
echo ""
echo "  Option 1: Run skill_manager_node in THIS terminal"
echo "  ------------------------------------------------"
echo "  Press Enter to start skill_manager_node..."
read -p ""
echo ""
echo "  Starting skill_manager_node..."
echo ""

# 清理函数
cleanup() {
    echo ""
    echo "Stopping servers..."
    kill $SERVER_8090_PID 2>/dev/null
    echo "Done!"
    exit 0
}

trap cleanup INT

# 启动skill_manager_node
cd /home/thor/KEVIN_WS/src/skill_manager
python3 -m skill_manager.skill_manager_node

# 如果节点退出,清理资源
cleanup
