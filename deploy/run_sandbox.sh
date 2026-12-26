#!/usr/bin/env bash
# 无直连出口的机器（例如本沙箱：出站只允许 http://127.0.0.1:18080 代理）用这个入口。
# 先起本地币安行情转发，再执行 start.sh；有直连出口时直接用 start.sh 即可。
set -euo pipefail
cd "$(dirname "$0")/.."

RELAY_PORT="${RELAY_PORT:-8899}"
LOG_DIR="${LOG_DIR:-/tmp/setrun}"
mkdir -p "$LOG_DIR"

if ! curl -s -m 2 --noproxy '*' "http://127.0.0.1:${RELAY_PORT}/api/v3/ping" >/dev/null; then
  nohup .venv/bin/python deploy/binance_relay.py "$RELAY_PORT" > "$LOG_DIR/binance_relay.log" 2>&1 &
  sleep 2
fi

export BINANCE_API_BASE="http://127.0.0.1:${RELAY_PORT}"
exec ./start.sh
