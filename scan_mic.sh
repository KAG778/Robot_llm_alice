#!/bin/bash
# 开机自动扫描麦克风设备号，释放残留占用，写入配置供其他脚本使用

MIC_CONF="/home/user/hhs_tts_waic/.mic_device"
PREFERRED_KEYWORDS=("Maono" "Wireless" "USB Audio")
FALLBACK="plughw:0,0"

echo "[MicScan] 扫描录音设备..."

# 1. 杀掉残留的 arecord 进程
STALE_PIDS=$(pgrep -f "arecord.*plughw" 2>/dev/null)
if [ -n "$STALE_PIDS" ]; then
    echo "[MicScan] 发现残留 arecord 进程: $STALE_PIDS，正在清理..."
    kill $STALE_PIDS 2>/dev/null
    sleep 0.5
    kill -9 $STALE_PIDS 2>/dev/null
fi

# 2. 扫描设备，优先匹配关键词
FOUND=""
while IFS= read -r line; do
    for kw in "${PREFERRED_KEYWORDS[@]}"; do
        if echo "$line" | grep -qi "$kw"; then
            CARD=$(echo "$line" | grep -oP 'card \K[0-9]+')
            DEV=$(echo "$line" | grep -oP 'device \K[0-9]+')
            if [ -n "$CARD" ] && [ -n "$DEV" ]; then
                FOUND="plughw:${CARD},${DEV}"
                echo "[MicScan] 匹配: $line"
                break 2
            fi
        fi
    done
done < <(arecord -l 2>/dev/null)

if [ -z "$FOUND" ]; then
    CARD=$(arecord -l 2>/dev/null | grep -oP 'card \K[0-9]+' | head -1)
    DEV=$(arecord -l 2>/dev/null | grep -oP 'device \K[0-9]+' | head -1)
    if [ -n "$CARD" ] && [ -n "$DEV" ]; then
        FOUND="plughw:${CARD},${DEV}"
    else
        FOUND="$FALLBACK"
    fi
    echo "[MicScan] 未匹配关键词，使用首个设备: $FOUND"
fi

# 3. 验证设备可用（录 0.5s 测试）
if arecord -D "$FOUND" -f S16_LE -r 16000 -c 1 -t raw -d 1 /dev/null 2>/dev/null; then
    echo "[MicScan] ✓ 设备可用: $FOUND"
else
    echo "[MicScan] ✗ 设备不可用，尝试备选..."
    # 遍历所有 capture 设备找到可用的
    while IFS= read -r line; do
        CARD=$(echo "$line" | grep -oP 'card \K[0-9]+')
        DEV=$(echo "$line" | grep -oP 'device \K[0-9]+')
        ALT="plughw:${CARD},${DEV}"
        if [ "$ALT" != "$FOUND" ] && [ -n "$CARD" ] && [ -n "$DEV" ]; then
            if arecord -D "$ALT" -f S16_LE -r 16000 -c 1 -t raw -d 1 /dev/null 2>/dev/null; then
                FOUND="$ALT"
                echo "[MicScan] ✓ 备选设备可用: $FOUND"
                break
            fi
        fi
    done < <(arecord -l 2>/dev/null)
fi

echo "$FOUND" > "$MIC_CONF"
echo "[MicScan] 麦克风设备: $FOUND → $MIC_CONF"