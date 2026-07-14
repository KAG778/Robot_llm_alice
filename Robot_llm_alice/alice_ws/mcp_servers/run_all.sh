#!/bin/bash
# Start all MCP servers as background Python processes
# Usage: bash mcp_servers/run_all.sh
# Stop: kill the PIDs saved in /tmp/mcp_servers.pid

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ALICE_WS="$(dirname "$SCRIPT_DIR")"
PID_FILE="/tmp/mcp_servers.pid"

# Load .env if exists
if [ -f "$ALICE_WS/.env" ]; then
    set -a
    source "$ALICE_WS/.env"
    set +a
fi

echo "Starting MCP servers..."

cd "$ALICE_WS"
export PYTHONPATH="$ALICE_WS:$ALICE_WS/PocketFlow:${PYTHONPATH}"

PORT=9001 python "$SCRIPT_DIR/search_server.py" &
echo "  search_server (port 9001) PID=$!"

PORT=9002 python "$SCRIPT_DIR/rag_server.py" &
echo "  rag_server (port 9002) PID=$!"

PORT=9003 python "$SCRIPT_DIR/web_fetch_server.py" &
echo "  web_fetch_server (port 9003) PID=$!"

# Save PIDs for cleanup
jobs -p > "$PID_FILE"
echo "PIDs saved to $PID_FILE"
echo "To stop: kill \$(cat $PID_FILE)"

# Wait until each server's initialize handshake returns 200 — avoids clients
# connecting during the startup race (e.g. web_fetch_server importing bs4 while
# uvicorn is already listening) which surfaced as intermittent 502 on /mcp.
echo "Waiting for servers to become ready (initialize 200)..."
for port in 9001 9002 9003; do
    for _ in $(seq 1 60); do
        code=$(curl -s -m 1 -o /dev/null -w "%{http_code}" --noproxy '*' \
            -X POST "http://127.0.0.1:${port}/mcp" \
            -H 'Content-Type: application/json' \
            -H 'Accept: application/json, text/event-stream' \
            -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"t","version":"1"}}}' \
            2>/dev/null)
        if [ "$code" = "200" ]; then
            echo "  :${port} ready"
            break
        fi
        sleep 0.3
    done
done

wait
