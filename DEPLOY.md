# 部署说明（Self-Evolving_Trader）

面向"把仓库跑成可访问服务"的线上部署手册。默认只用到模拟成交，不需要交易所账户或密钥。

## 1. 技术栈

| 项 | 值 |
| --- | --- |
| 语言 / 运行时 | Python 3.13（3.11+ 亦可） |
| Web 框架 | FastAPI 0.141 + Starlette，ASGI 服务 uvicorn 0.44 |
| 数据处理 | pandas 3.0 / numpy 2.5 / pyarrow 26（parquet 回测用） |
| 外部行情 | 币安公开 REST（默认 `binance_spot`，无需 key） |
| 外部 AI | OpenAI 兼容 `/chat/completions`，默认 `https://api.deepseek.com`，**必须自备 API Key** |
| 服务端口 | 8777（`start.sh` 绑 0.0.0.0） |
| 前端 | `web/static/` 静态文件（轻量图表库已自带 vendor） |

依赖清单见 [requirements.txt](../requirements.txt)（本次新加，仓库原先没有依赖清单）。

## 2. 启动

```bash
cd /workspace/Self-Evolving_Trader-frr5vsly

# 首次：装依赖
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 启动（有直连出口的机器）
./start.sh                       # 等价于 uvicorn web.server:app --host 0.0.0.0 --port 8777

# 启动（出站只能走 HTTP 代理的机器，例如本沙箱）
./deploy/run_sandbox.sh
```

`deploy/run_sandbox.sh` 会先在 127.0.0.1:8899 起一个只转 GET 的币安行情转发
（[deploy/binance_relay.py](../deploy/binance_relay.py)），再以
`BINANCE_API_BASE=http://127.0.0.1:8899` 启动服务。原因见"常见问题 1"。

只改 `web/static/` 前端不用重启；改任何 `.py` 必须重启。

## 3. 环境变量

| 变量 | 作用 | 默认 / 建议 |
| --- | --- | --- |
| `AI_API_KEY` | 默认 AI 接口的 Key（也可在页面"设置"里填，会写 `web/.model_cfg.json`） | 必填，否则 AI 决策报错 |
| `CC_KEY` | 旧通道接口的 Key（仅当 base 指向旧通道时用） | 可空 |
| `BINANCE_API_BASE` | 覆盖币安现货行情根地址（沙箱指向本地转发） | 空=官方公共端点 |
| `TRADER_COMMISSION_BPS` | 单边手续费，bp | `start.sh` 注入 5.0（taker） |
| `TRADER_SLIPPAGE_BPS` | 每边滑点，bp | `start.sh` 注入 0.05 |
| `TRADER_SPREAD_BPS` | 全点差，bp | `start.sh` 注入 0.04 |
| `TRADER_REPLAY_SOURCE` / `TRADER_REPLAY_SYMBOL` | 回测改用币安历史行情（需先导入） | 空=读本地 parquet |

安全约定：不要把真实密钥写进仓库；`web/.model_cfg.json`、`web/.live_settings.json` 已在 `.gitignore`。
本项目**不下真实单**（代码内无下单/签名接口，只有模拟成交），不需要交易所 API Key。

## 4. 健康检查

```bash
curl -s http://127.0.0.1:8777/api/state | head -c 300
```

正常判定：

- HTTP 200，且 `"symbol"` 有值、`"price"` 是数字（行情已就绪）；
- `"error"` 为空串；`"booting"` 不再出现（首启拉 600 根 M15 + 300 根 H1 需数秒）；
- `"ai".paused=false` 时，每根 K 线收盘（15m）应产生一次决策。

其它可探活接口：`/api/bars`、`/api/heat?since=0`、`/api/config`、`/api/experience-cards`、`/api/stream`(SSE)。

`/` 返回前端页面；`/replay/` 是回测回放器。

## 5. 日志

| 内容 | 位置 |
| --- | --- |
| 服务日志（uvicorn + 业务异常） | 本沙箱 `/tmp/setrun/app.log`（由启动命令重定向，按需改） |
| 币安转发日志 | `/tmp/setrun/binance_relay.log` |
| 运行期数据 | `web/.live_settings.json`（设置）、`web/.heat_cache.jsonl`（挂单热力图） |
| 实盘局 / 经验卡 | `episodes_live/`、`knowledge/cards_live/`（均 gitignore） |

## 6. 常见问题

1. **`币安现货公共行情端点不可用（ConnectError）`**
   应用内 `web/binance_spot.py` 的 httpx 客户端刻意设了 `trust_env=False`（不读系统代理）。
   在只能走代理出网的机器上会整体失败：用 `deploy/run_sandbox.sh`，或自行把
   `BINANCE_API_BASE` 指向一个可达的币安镜像/转发。

2. **`AI 调用出错，20 秒后重试：请先在设置页填写当前接口的 API Key`**
   服务本身正常，只是没配 Key：设 `AI_API_KEY` 或在"设置"页填写。
   另外默认模型名是 `deepseek-flash`，若你的账号无此模型会返回 400，需在设置页改成账号可用的模型。

3. **`ModuleNotFoundError: No module named 'websocket'`（日志里，不影响主流程）**
   只有开启"订单流/期权辅助"才需要实时盘口/逐笔，执行 `pip install websocket-client`。
   沙箱内 WebSocket 直连不通，即使装了也取不到盘口，页面的 K 线、成交分布、挂单热力图（REST 口径）不受影响。

4. **`<品种> 历史行情不足，等待至少 200 根主周期 K 线`**
   该品种/周期在币安数据太少，换品种或换更小周期。

5. **端口被占 / 起了两份**
   `pgrep -af "[u]vicorn"` 查进程；杀掉旧的再启动。注意 `pkill -f "uvicorn web.server"` 会连当前 shell 一起匹配，
   用 `pgrep -f "[u]vicorn web.server:app" | xargs -r kill`。

6. **想同时看多个品种**
   改 `sim/config.py` 的 `MULTI_MARKET_ENABLED = True` 后重启；每路都会产生模型费用。

7. **MT5 / TradingView 数据源**
   `MetaTrader5` 仅 Windows；`tvDatafeed` 需 `pip install git+https://github.com/rongardF/tvdatafeed.git`。二者都是懒加载，不装不影响币安数据源。

## 7. 长期运行

**systemd（云主机推荐）**

```ini
[Unit]
Description=Self-Evolving Trader
After=network-online.target

[Service]
WorkingDirectory=/opt/Self-Evolving_Trader
Environment=AI_API_KEY=sk-xxxx
ExecStart=/opt/Self-Evolving_Trader/start.sh
Restart=always
RestartSec=5
User=trader

[Install]
WantedBy=multi-user.target
```

**容器**

```dockerfile
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8777
CMD ["python", "-m", "uvicorn", "web.server:app", "--host", "0.0.0.0", "--port", "8777"]
```

注意：容器内同样需要一个可达的币安行情出口（直连或 `BINANCE_API_BASE` 指向转发）。

**公网暴露前必须加一层**：页面与 `/api/*` 无任何鉴权，建议 nginx 反代 + Basic Auth / SSO，只暴露 443。

## 8. 本次部署结论

- 依赖安装、服务启动、113 个单测全部通过；页面与全部读接口 200。
- 默认品种 XAUTUSDT / 15m 行情已实时刷新（价格、ATR、K 线、热力图）。
- 唯一的空缺是 AI Key：不配置时每根 K 线会失败一次并提示"请先在设置页填写 API Key"，其余功能正常。
