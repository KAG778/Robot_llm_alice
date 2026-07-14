#!/bin/bash
# 运行 real_brain_lifecycle_test.py，禁用代理直连阿里云

# 保存原始代理设置
OLD_HTTP_PROXY=$http_proxy
OLD_HTTPS_PROXY=$https_proxy
OLD_ALL_PROXY=$all_proxy
OLD_NO_PROXY=$no_proxy

# 清除所有代理环境变量，直连阿里云
unset http_proxy
unset https_proxy
unset HTTP_PROXY
unset HTTPS_PROXY
unset all_proxy
unset ALL_PROXY
export no_proxy="*"
export NO_PROXY="*"

# 设置 PYTHONPATH
export PYTHONPATH=/home/hhs/workspace/projects/alice_ws/PocketFlow:/home/hhs/workspace/projects/alice_ws:$PYTHONPATH

# 设置 Qwen 配置：直连、120秒超时、2次重试
export QWEN_NO_PROXY=true
export QWEN_TIMEOUT_S=120
export QWEN_MAX_RETRIES=2

echo "=========================================="
echo "运行 Brain 测试（直连模式，无代理）"
echo "=========================================="
echo "PYTHONPATH: $PYTHONPATH"
echo "no_proxy: $no_proxy"
echo "QWEN_NO_PROXY: $QWEN_NO_PROXY"
echo "QWEN_TIMEOUT_S: $QWEN_TIMEOUT_S"
echo "=========================================="
echo ""

# 运行测试
cd /home/hhs/workspace/projects/alice_ws
python examples/real_brain_lifecycle_test.py

# 保存退出码
EXIT_CODE=$?

# 恢复原始代理设置
if [ -n "$OLD_HTTP_PROXY" ]; then
    export http_proxy=$OLD_HTTP_PROXY
    export HTTP_PROXY=$OLD_HTTP_PROXY
fi
if [ -n "$OLD_HTTPS_PROXY" ]; then
    export https_proxy=$OLD_HTTPS_PROXY
    export HTTPS_PROXY=$OLD_HTTPS_PROXY
fi
if [ -n "$OLD_ALL_PROXY" ]; then
    export all_proxy=$OLD_ALL_PROXY
    export ALL_PROXY=$OLD_ALL_PROXY
fi
if [ -n "$OLD_NO_PROXY" ]; then
    export no_proxy=$OLD_NO_PROXY
    export NO_PROXY=$OLD_NO_PROXY
fi

exit $EXIT_CODE
