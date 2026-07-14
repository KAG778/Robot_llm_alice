#!/bin/bash

# ===== Proxy settings for A100 SSH RemoteForward =====
# A100:127.0.0.1:7897 -> local machine proxy port via SSH tunnel

export http_proxy=http://127.0.0.1:7891
export https_proxy=http://127.0.0.1:7891
export HTTP_PROXY=http://127.0.0.1:7891
export HTTPS_PROXY=http://127.0.0.1:7891
# export http_proxy=socks5h://127.0.0.1:7897
# export https_proxy=socks5h://127.0.0.1:7897
# export HTTP_PROXY=socks5h://127.0.0.1:7897
# export HTTPS_PROXY=socks5h://127.0.0.1:7897

echo "Proxy enabled:"
echo "  http_proxy=$http_proxy"
echo "  https_proxy=$https_proxy"
echo "  HTTP_PROXY=$HTTP_PROXY"
echo "  HTTPS_PROXY=$HTTPS_PROXY"
# API key
export CODEX_HOME=/mnt/nv1/yeqiang/lcx/wyyan/FAIR/.codex

# export OPENAI_API_KEY="sk-wz389gqVMH5Pf8g7oViZ42Lc3z1iLaYmO0iqfUReIHSbetoM"
# export OPENAI_BASE_URL="https://api.chatanywhere.com.cn/v1"

echo "  CODEX_HOME=$CODEX_HOME"
echo "  OPENAI_BASE_URL=$OPENAI_BASE_URL"
if [ "$OPENAI_API_KEY" = "YOUR_API_KEY_HERE" ] || [ -z "$OPENAI_API_KEY" ]; then
    echo "Proxy loaded. OPENAI_API_KEY is not configured yet."
else
    echo "Proxy and OPENAI_API_KEY loaded."
fi
