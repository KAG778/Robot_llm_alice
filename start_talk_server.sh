#!/bin/bash
# 启动脚本: 配置板载扬声器 + 启动 TalkServer
# 用法: ./start_talk_server.sh

set -e
CARD=3
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHON="/home/user/miniforge3/envs/hhs_brain_waic/bin/python"

echo "[启动] 配置板载扬声器混音器..."

# Speaker 开关和音量
amixer -c $CARD cset name='CVB-RT Speaker Channel Switch' on,on 2>/dev/null || true
amixer -c $CARD cset name='CVB-RT Speaker L Playback Switch' on 2>/dev/null || true
amixer -c $CARD cset name='CVB-RT Speaker R Playback Switch' on 2>/dev/null || true
amixer -c $CARD cset name='CVB-RT Speaker Playback Volume' 31,31 2>/dev/null || true

# DAC1 音量
amixer -c $CARD cset name='CVB-RT DAC1 Playback Volume' 175,175 2>/dev/null || true

# SPK MIX 通路
amixer -c $CARD cset name='CVB-RT SPK MIXL DAC L1 Switch' on 2>/dev/null || true
amixer -c $CARD cset name='CVB-RT SPK MIXR DAC R1 Switch' on 2>/dev/null || true

# SPOL/SPOR MIX
amixer -c $CARD cset name='CVB-RT SPOL MIX SPKVOL L Switch' on 2>/dev/null || true
amixer -c $CARD cset name='CVB-RT SPOL MIX SPKVOL R Switch' on 2>/dev/null || true
amixer -c $CARD cset name='CVB-RT SPOR MIX SPKVOL R Switch' on 2>/dev/null || true
amixer -c $CARD cset name='CVB-RT SPOR MIX DAC R1 Switch' on 2>/dev/null || true
