#!/bin/bash
# 板载扬声器测试脚本（CVB-RT RT5640 via I2S on card 3: APE）
# 通路: ADMAIF1 → DAC → SPK MIX → SPOL/SPOR → Class D Amp → Speaker

set -e
CARD=3
echo "=========================================="
echo "  板载扬声器 (CVB-RT RT5640) 测试"
echo "=========================================="

echo ""
echo "[1/4] 配置 ALSA 混音器通路..."

# 打开 Speaker 播放开关和通道
amixer -c $CARD cset name='CVB-RT Speaker Channel Switch' on,on
amixer -c $CARD cset name='CVB-RT Speaker L Playback Switch' on
amixer -c $CARD cset name='CVB-RT Speaker R Playback Switch' on
amixer -c $CARD cset name='CVB-RT Speaker Playback Volume' 31,31

# DAC1 音量最大
amixer -c $CARD cset name='CVB-RT DAC1 Playback Volume' 175,175

# SPK MIX: 让 DAC L1 → SPK MIXL, DAC R1 → SPK MIXR
amixer -c $CARD cset name='CVB-RT SPK MIXL DAC L1 Switch' on
amixer -c $CARD cset name='CVB-RT SPK MIXR DAC R1 Switch' on

# SPOL MIX: 从 SPKVOL 输出
amixer -c $CARD cset name='CVB-RT SPOL MIX SPKVOL L Switch' on
amixer -c $CARD cset name='CVB-RT SPOL MIX SPKVOL R Switch' on
amixer -c $CARD cset name='CVB-RT SPOR MIX SPKVOL R Switch' on
amixer -c $CARD cset name='CVB-RT SPOR MIX DAC R1 Switch' on

# DAC MIXL/MIXR 接 IF1
amixer -c $CARD cset name='CVB-RT DAC MIXL INF1 Switch' on
amixer -c $CARD cset name='CVB-RT DAC MIXR INF1 Switch' on

# I2S1 Mux → ADMAIF1
amixer -c $CARD cset name='I2S1 Mux' 'ADMAIF1'

# Class D 增益设置为最大 (2.5x)
amixer -c $CARD cset name='CVB-RT Class D SPK Ratio Control' '2.5x'

echo ""
echo "[2/4] 当前 Speaker 状态:"
amixer -c $CARD cget name='CVB-RT Speaker Channel Switch'
amixer -c $CARD cget name='CVB-RT Speaker Playback Volume'
amixer -c $CARD cget name='CVB-RT SPK MIXL DAC L1 Switch'

echo ""
echo "[3/4] 生成测试音频 (1kHz 正弦波, 3秒)..."
# 生成 WAV 测试文件
python3 -c "
import struct, math, wave
sr, dur, freq = 48000, 3, 1000
samples = int(sr * dur)
with wave.open('/tmp/test_tone.wav', 'w') as f:
    f.setnchannels(2)
    f.setsampwidth(2)
    f.setframerate(sr)
    for i in range(samples):
        val = int(32767 * 0.8 * math.sin(2 * math.pi * freq * i / sr))
        f.writeframes(struct.pack('<hh', val, val))
print(f'生成完成: /tmp/test_tone.wav ({dur}s, {sr}Hz, stereo)')
"

echo ""
echo "[4/4] 播放测试音 → plughw:3,0 (APE ADMAIF1)..."
echo "      如果听到 '嘟——' 声，扬声器工作正常！"
echo ""
aplay -D plughw:3,0 /tmp/test_tone.wav 2>&1
echo ""
echo "=========================================="
echo "  播放完毕。听到声音了吗？"
echo "=========================================="
