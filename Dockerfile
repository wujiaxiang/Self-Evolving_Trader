# 运行时镜像。构建：docker build -t self-evolving-trader .
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8777

WORKDIR /app

# 依赖单独一层，改代码不必重装
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# 非 root 运行；运行期产物（web/.live_settings.json、web/.heat_cache.jsonl、
# episodes_live/、knowledge/cards_live/）都写在工作目录内，属主需可写
RUN useradd --create-home --uid 10001 trader \
    && chown -R trader:trader /app
USER trader

EXPOSE 8777

# 首启要拉 600 根 M15 + 300 根 H1，start-period 给足
HEALTHCHECK --interval=30s --timeout=6s --start-period=90s --retries=3 \
    CMD ["python", "deploy/healthcheck.py"]

# 不用 start.sh：成本变量交给编排层注入，避免镜像里写死口径
CMD ["python", "-m", "uvicorn", "web.server:app", \
     "--host", "0.0.0.0", "--port", "8777", "--log-level", "info"]
