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

两套方案任选其一，文件都在仓库里：

| 文件 | 用途 |
| --- | --- |
| [Dockerfile](../Dockerfile) | 镜像：python:3.13-slim + requirements，非 root 用户 `trader`(10001)，暴露 8777 |
| [docker-compose.yml](../docker-compose.yml) | 单机编排：重启策略、健康检查、日志轮转、端口只绑回环 |
| [.dockerignore](../.dockerignore) | 排除 .venv/.git/运行产物/密钥文件（`web/.model_cfg.json` 等） |
| [deploy/healthcheck.py](healthcheck.py) | 容器 HEALTHCHECK 与外部监控共用的探针 |
| [deploy/systemd/self-evolving-trader.service](systemd/self-evolving-trader.service) | systemd 单元，含加固项 |
| [deploy/nginx/self-evolving-trader.conf](nginx/self-evolving-trader.conf) | 反代 + Basic Auth + SSE 专用 location |

### 7.1 Docker / Compose

```bash
cd /workspace/Self-Evolving_Trader-frr5vsly
cat > .env <<'EOF'
AI_API_KEY=sk-xxxx
EOF
docker compose up -d --build
docker compose ps          # STATUS 里应出现 (healthy)
docker compose logs -f
```

- **日志**：json-file 驱动，单文件 10m × 3 轮转（见 compose 的 `logging`）；前台看 `docker compose logs -f`。
- **健康检查**：镜像内 `HEALTHCHECK` 每 30s 打 `/api/state`，要求 200 且 `price` 已就绪；`start_period=90s` 覆盖首启拉历史 K 线。探针**不把 `error` 字段算失败**——缺 AI Key 时该字段有提示但行情正常，不该让容器反复重启。
- **重启策略**：`restart: unless-stopped`（手动 stop 不会被拉起，崩溃/重启宿主机会自动恢复）。
- **环境变量**：`env_file: .env`（可选，不存在也能起）+ `environment` 里注入 `BINANCE_API_BASE`、`TRADER_COMMISSION_BPS`、`TRADER_SLIPPAGE_BPS`、`TRADER_SPREAD_BPS`、`PORT`。
- **端口**：`127.0.0.1:8777:8777`，只在宿主回环上，公网入口交给 nginx；只想要局域网直连再改成 `8777:8777`。
- **行情出口**：容器内 `127.0.0.1` 是容器自己。宿主直连正常→`BINANCE_API_BASE` 留空；宿主要走本地转发→
  `BINANCE_API_BASE=http://host.docker.internal:8899`（compose 已加 `host-gateway` 映射），宿主上先跑
  `python deploy/binance_relay.py 8899`。
- **数据保留**：默认无挂载，容器重建会丢设置页配置与热力图缓存。要保留先 `touch web/.live_settings.json web/.heat_cache.jsonl`，再放开 compose 里的 `volumes` 注释段（不能直接挂目录到 `/app/web`，会遮住代码和静态文件）。

### 7.2 systemd

```bash
sudo useradd -r -s /usr/sbin/nologin trader
sudo mkdir -p /opt/Self-Evolving_Trader /etc/self-evolving-trader
sudo cp -r . /opt/Self-Evolving_Trader && cd /opt/Self-Evolving_Trader
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
sudo chown -R trader:trader /opt/Self-Evolving_Trader

sudo install -m 0640 -o root -g trader /dev/null /etc/self-evolving-trader/env
sudo tee /etc/self-evolving-trader/env >/dev/null <<'EOF'
AI_API_KEY=sk-xxxx
TRADER_COMMISSION_BPS=5.0
TRADER_SLIPPAGE_BPS=0.05
TRADER_SPREAD_BPS=0.04
EOF

sudo cp deploy/systemd/self-evolving-trader.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now self-evolving-trader
systemctl status self-evolving-trader
```

- **启动方式**：直接跑 `uvicorn web.server:app --host 127.0.0.1 --port 8777`（不走 `start.sh`，成本口径由 `EnvironmentFile` 注入；只监听回环，公网交给 nginx）。
- **日志**：`StandardOutput=journal`，用 `journalctl -u self-evolving-trader -f` 或 `-n 200`；`SyslogIdentifier=set-trader` 便于过滤。
- **重启策略**：`Restart=always` + `RestartSec=5`；`StartLimitIntervalSec=60`/`StartLimitBurst=5` 防止崩溃时空转刷日志。停服信号 `SIGINT`，`TimeoutStopSec=30` 给 uvicorn 优雅退出。
- **健康检查**：单元本身不做主动探测（进程存活即算运行），外部用 `python deploy/healthcheck.py` 或
  `curl -fsS http://127.0.0.1:8777/api/state` 挂到监控；也可写一个 `.timer` 每分钟跑一次探针。
- **加固**：`NoNewPrivileges`、`PrivateTmp`、`ProtectSystem=strict`、`ProtectHome`、`ReadWritePaths=/opt/Self-Evolving_Trader`（运行期只写工作目录）。
- **环境变量**：统一放 `/etc/self-evolving-trader/env`（`root:trader 0640`），不写进 unit、不进仓库。

### 7.3 公网反代与鉴权

页面和 `/api/*` **没有任何鉴权**，直接暴露等于把 AI 调用与账户名下的模型额度给所有人。用 [deploy/nginx/self-evolving-trader.conf](nginx/self-evolving-trader.conf)：

```bash
sudo htpasswd -c /etc/nginx/.htpasswd trader
sudo cp deploy/nginx/self-evolving-trader.conf /etc/nginx/conf.d/
sudo nginx -t && sudo systemctl reload nginx
```

要点：80→443 跳转；Basic Auth（或换成 SSO/OAuth 网关）；`limit_req` 限流（页面 1s 轮询，单用户约 3 r/s，配置给到 10 r/s + burst 30）；`/api/stream` 单独关 `proxy_buffering` 并把 `proxy_read_timeout` 放到 1h，否则 AI 逐字流会被缓冲住；补 `X-Frame-Options` 等安全头。

装 nginx 时的两个坑（已在沙箱实测）：

- 直接 `apt-get install nginx` 报 `Unable to locate package nginx`，要先 `apt-get update`；
- 容器/沙箱里 `invoke-rc.d: policy-rc.d denied execution of start`，装完不会自动起，需要 `systemctl start nginx`（systemd 环境）或手工 `/usr/sbin/nginx`；
- `nginx -t` 会真正去读 `ssl_certificate` 指向的证书文件，证书还没签发时先指向自签证书或注释掉 443 server 再测。

## 8. 本次部署与验证结论

| 项目 | 结果 |
| --- | --- |
| 依赖 | 从零建 venv 执行 `pip install -r requirements.txt` 成功（等价于镜像构建层），导入 fastapi/uvicorn/pandas/numpy/pyarrow/websocket 全部通过 |
| 单测 | `pytest tests -q` → 113 passed |
| 服务 | `deploy/run_sandbox.sh` 起在 `0.0.0.0:8777`，`/api/state` 返回 XAUTUSDT/15m，`price=3624.9`，`error` 为空 |
| 页面 | 桌面浏览器打开 `http://localhost:8777/`，顶栏价格、M15 主图、H1、右栏均渲染，无"连接中断" |
| 容器路径 | 沙箱无 Docker daemon，无法 `docker build`；改用"干净 venv + 镜像 CMD + 同一份 `requirements.txt` + 同一探针"在 8778 实跑：`healthcheck.py` 返回 `ok ... price=3624.89` 退出 0；停服务后探针返回 `unhealthy` 退出 1。compose YAML 已用 PyYAML 解析校验 |
| systemd | 沙箱 PID 1 是 tini 不是 systemd，无法 `systemctl start`；`systemd-analyze verify` 校验 unit 语法与加固指令，退出码 0 |
| nginx | 沙箱已装 nginx 1.26.3（`apt-get update && apt-get install -y nginx`），`nginx -t` 通过；另用同构的临时 server（去 TLS/Basic Auth、监听 18088）实测反代：`/` 200、`/api/state` 200、`/api/stream` 返回 `text/event-stream` + chunked |

唯一空缺仍是 AI Key：不配置时每根 K 线会失败一次并提示"请先在设置页填写当前接口的 API Key"，行情与页面不受影响。
