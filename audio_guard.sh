#!/bin/bash
# 音频进程守护 - 定时清理僵尸和残留的 arecord/aplay 进程
# 防止麦克风/扬声器被僵尸进程占用

INTERVAL=5
LOG_TAG="[AudioGuard]"

cleanup() {
    # 1. 杀掉僵尸态的 arecord/aplay
    for pid in $(ps -eo pid,stat,comm | awk '$2 ~ /Z/ && ($3 == "arecord" || $3 == "aplay") {print $1}'); do
        ppid=$(ps -o ppid= -p "$pid" 2>/dev/null | tr -d ' ')
        if [ -n "$ppid" ]; then
            # 父进程还活着但子进程僵尸 → 检查父进程是否还在正常工作
            parent_cmd=$(ps -o comm= -p "$ppid" 2>/dev/null)
            if [ -z "$parent_cmd" ]; then
                echo "$LOG_TAG 清理孤儿僵尸 PID=$pid"
                kill -9 "$pid" 2>/dev/null
            else
                # 父进程存在，发 SIGCHLD 让它回收
                kill -s SIGCHLD "$ppid" 2>/dev/null
            fi
        fi
    done

    # 2. 杀掉运行超过 300s 的 arecord（正常录音不会这么久）
    for pid in $(pgrep -f "arecord.*plughw" 2>/dev/null); do
        elapsed=$(ps -o etimes= -p "$pid" 2>/dev/null | tr -d ' ')
        if [ -n "$elapsed" ] && [ "$elapsed" -gt 300 ]; then
            echo "$LOG_TAG 杀掉超时 arecord PID=$pid (${elapsed}s)"
            kill "$pid" 2>/dev/null
            sleep 0.3
            kill -9 "$pid" 2>/dev/null
        fi
    done

    # 3. 释放被占用但无活跃进程的声卡设备
    for dev in /dev/snd/pcmC*c; do
        [ -e "$dev" ] || continue
        occupant=$(fuser "$dev" 2>/dev/null | tr -d ' ')
        if [ -n "$occupant" ]; then
            state=$(ps -o stat= -p "$occupant" 2>/dev/null | head -c1)
            if [ "$state" = "Z" ] || [ -z "$state" ]; then
                echo "$LOG_TAG 释放 $dev (僵尸占用 PID=$occupant)"
                kill -9 "$occupant" 2>/dev/null
            fi
        fi
    done
}

echo "$LOG_TAG 启动音频进程守护 (间隔 ${INTERVAL}s)"

while true; do
    cleanup
    sleep "$INTERVAL"
done
