#!/bin/bash
# 安装并启动 talk_server 服务，然后发送唤醒消息

SERVICE_FILE="/home/user/hhs_tts_waic/talk_server.service"
SERVICE_NAME="talk_server"
WS_URL="ws://127.0.0.1:9090"
WAKE_TEXT="你好，我已上线，随时待命。"

echo "=== TalkServer 自动唤醒脚本 ==="

# 1. 安装 systemd 服务
if [ ! -f "/etc/systemd/system/${SERVICE_NAME}.service" ]; then
    echo "[1/4] 安装 systemd 服务..."
    sudo cp "$SERVICE_FILE" /etc/systemd/system/${SERVICE_NAME}.service
    sudo systemctl daemon-reload
    sudo systemctl enable ${SERVICE_NAME}
    echo "  ✓ 服务已安装并设为开机自启"
else
    echo "[1/4] 服务已安装，跳过"
fi

# 2. 启动服务
echo "[2/4] 启动 ${SERVICE_NAME}..."
sudo systemctl start ${SERVICE_NAME}
sleep 1

# 3. 检查状态
if systemctl is-active --quiet ${SERVICE_NAME}; then
    echo "[3/4] ✓ 服务运行中"
else
    echo "[3/4] ✗ 服务启动失败，查看日志:"
    journalctl -u ${SERVICE_NAME} --no-pager -n 10
    exit 1
fi

# 4. 发送唤醒消息
echo "[4/4] 发送唤醒消息: ${WAKE_TEXT}"
echo "{\"text\": \"${WAKE_TEXT}\"}" | websocat "$WS_URL" --one-message 2>/dev/null

if [ $? -ne 0 ]; then
    # fallback: 用 python 发送
    /home/user/miniforge3/envs/hhs_brain_waic/bin/python3 -c "
import asyncio, websockets, json
async def wake():
    async with websockets.connect('${WS_URL}') as ws:
        await ws.send(json.dumps({'text': '${WAKE_TEXT}'}))
        await asyncio.sleep(3)
asyncio.run(wake())
"
fi

echo "=== 唤醒完成 ==="
