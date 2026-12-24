#!/usr/bin/env bash
# 启动智能量化终端 Web 服务（端口 8777）。
#
# 交易成本按币安 U 本位永续（BTCUSDT 等）真实成本注入，保守 taker 口径：
#   COMMISSION_BPS=5.0   taker 手续费 0.05%（BNB 抵扣 25% 则 3.75；纯 maker 挂单 2.0）
#   SLIPPAGE_BPS=0.05    每边执行损耗 ≈ 2.5 tick @48k（tick 0.1）
#   SPREAD_BPS=0.04      全点差 2 tick（BTCUSDT 永续典型 1~2 tick）
# 一个来回约扣 0.10% 名义本金（≈0.13R，按 1R=380 点、48k 价格估算）。
# 回测想扣成本：export 同样三个变量再跑；不 export 则为零成本口径（兼容旧记录）。
cd "$(dirname "$0")"
export TRADER_SPREAD_BPS=0.04
export TRADER_SLIPPAGE_BPS=0.05
export TRADER_COMMISSION_BPS=5.0
exec .venv/bin/python -m uvicorn web.server:app --host 0.0.0.0 --port 8777 --log-level info