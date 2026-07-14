#!/bin/bash
# 朱丽叶唤醒词模式启动器
# 用法: bash start_wakeup.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHON="/home/user/miniforge3/envs/hhs_brain_waic/bin/python"

# 清理残留音频进程
pkill -f "arecord.*plughw" 2>/dev/null || true
sleep 0.3

# 扫描麦克风
bash "$SCRIPT_DIR/scan_mic.sh"

# 确保 TalkServer 在运行
if ! pgrep -f "standalone_talk_server" >/dev/null 2>&1; then
    echo "[启动] TalkServer 未运行，正在启动..."
    nohup $PYTHON -u "$SCRIPT_DIR/standalone_talk_server.py" \
        > /tmp/talk_server.log 2>&1 &
    sleep 1
    if pgrep -f "standalone_talk_server" >/dev/null 2>&1; then
        echo "[启动] TalkServer 已启动 (PID: $(pgrep -f standalone_talk_server))"
    else
        echo "[警告] TalkServer 启动失败，TTS 功能不可用"
    fi
else
    echo "[启动] TalkServer 已在运行 (PID: $(pgrep -f standalone_talk_server))"
fi

# 启动唤醒词模式
export PYTHONPATH="$SCRIPT_DIR/Robot_llm_alice/alice_ws:$SCRIPT_DIR/Robot_llm_alice/alice_ws/PocketFlow"
cd "$SCRIPT_DIR/Robot_llm_alice/alice_ws"
exec $PYTHON -u tests/e2e/interactive_test.py --tts --wakeup "$@"
