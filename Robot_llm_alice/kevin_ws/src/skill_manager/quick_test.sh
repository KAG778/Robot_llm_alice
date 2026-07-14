#!/bin/bash
# 快速测试脚本 - 自动启动所有测试组件

echo "=================================="
echo "Skill Manager Quick Test"
echo "=================================="
echo ""

# 检查是否安装了依赖
echo "Checking dependencies..."
python3 -c "import requests, flask" 2>/dev/null
if [ $? -ne 0 ]; then
    echo "❌ Missing dependencies. Installing..."
    pip install requests flask
fi

# 进入正确的目录
cd "$(dirname "$0")"

echo "✅ Dependencies OK"
echo ""

# 启动8090服务器
echo "Starting 8090 replan server..."
python3 test_mock_8090_server.py > /tmp/test_8090.log 2>&1 &
SERVER_8090_PID=$!

# 等待服务器启动
echo "Waiting for server to start..."
for i in {1..10}; do
    sleep 1
    curl -s http://localhost:8090/ > /dev/null 2>&1
    if [ $? -eq 0 ]; then
        echo "✅ 8090 server started (PID: $SERVER_8090_PID)"
        break
    fi
    if [ $i -eq 10 ]; then
        echo "❌ Failed to start 8090 server after 10 seconds"
        echo "Check log: /tmp/test_8090.log"
        cat /tmp/test_8090.log
        kill $SERVER_8090_PID 2>/dev/null
        exit 1
    fi
done

echo ""
echo "=================================="
echo "Test servers are ready!"
echo "=================================="
echo ""
echo "Server logs: /tmp/test_8090.log"
echo ""
echo "Next steps:"
echo "  1. Start skill_manager_node in another terminal:"
echo "     cd /home/thor/KEVIN_WS/src/skill_manager"
echo "     python3 -m skill_manager.skill_manager_node"
echo ""
echo "  2. Send test data:"
echo "     python3 test_client.py"
echo ""
echo "  3. Run standalone tests (no ROS2 needed):"
echo "     python3 test_mock_skill_server.py"
echo ""
echo "  4. View 8090 server logs:"
echo "     tail -f /tmp/test_8090.log"
echo ""
echo "Press Ctrl+C to stop all servers..."
echo ""

# 等待用户中断
trap "echo ''; echo 'Stopping servers...'; kill $SERVER_8090_PID 2>/dev/null; echo 'Done!'; exit 0" INT

# 保持脚本运行
tail -f /dev/null
