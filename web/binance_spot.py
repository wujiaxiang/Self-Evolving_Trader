"""币安只读现货行情：按候选站点列表直连官方公共市场数据端点，不读取系统代理。"""
from __future__ import annotations

import logging
import os

import httpx

from microstructure.symbols import SPOT_PRESETS
from .binance_feed import decode_klines, request_json

logger = logging.getLogger(__name__)

PRESETS = list(SPOT_PRESETS)
API_PREFIX = "/api/v3"
KLINE_LIMIT = 1000
DEPTH_LIMIT = 500
_DEFAULT_BASES = (
    "https://data-api.binance.vision",
    "https://api.binance.com",
    "https://api-gcp.binance.com",
    "https://api1.binance.com",
)
MAX_ROUNDS = 2                      # 全部站点轮询的最大轮数（重试上限）
_client = httpx.Client(timeout=httpx.Timeout(8, connect=4), trust_env=False)
_ACTIVE = None                      # 当前正在使用的站点


def _configured() -> list[str]:
    value = os.environ.get("BINANCE_API_BASE", "").strip().rstrip("/")
    if not value:
        value = os.environ.get("BINANCE_SPOT_API_BASE", "").strip().rstrip("/")
    return [value] if value else []


def candidate_bases() -> tuple[str, ...]:
    return tuple(dict.fromkeys(_configured() + list(_DEFAULT_BASES)))


def _ordered() -> tuple[str, ...]:
    return tuple(dict.fromkeys(
        ([_ACTIVE] if _ACTIVE else []) + _configured() + list(_DEFAULT_BASES)))


def active_base() -> str:
    return _ACTIVE or candidate_bases()[0]


def endpoint_info() -> dict:
    return {"active": active_base(), "verified": bool(_ACTIVE),
            "candidates": list(candidate_bases()),
            "configured": bool(_configured()), "max_rounds": MAX_ROUNDS}


def _set_active(base: str) -> None:
    global _ACTIVE
    if _ACTIVE != base:
        _ACTIVE = base
        logger.info("币安现货行情站点切换为 %s", base.split("://", 1)[-1].split("/", 1)[0])


def _get(path: str, params: dict):
    data, base = request_json(path, params, bases=_ordered(), client=_client,
                              label="币安现货", max_rounds=MAX_ROUNDS)
    _set_active(base)
    return data


def klines(symbol: str, interval: str, limit: int):
    raw = _get(API_PREFIX + "/klines", {"symbol": symbol, "interval": interval,
                                       "limit": min(limit + 1, KLINE_LIMIT)})
    return decode_klines(raw, limit)


def price(symbol: str) -> float:
    data = _get(API_PREFIX + "/ticker/price", {"symbol": symbol})
    return float(data["price"])
