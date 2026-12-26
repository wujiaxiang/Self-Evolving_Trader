"""币安 U 本位永续公开行情（无需 key）：K 线 + 最新价。

时间统一为 UTC 秒（K 线开盘时间）。只把"已收盘"的 K 线交给 AI；
正在走的那根单独返回，只给页面画图用。

站点顺序：上次成功的站点优先，其次环境变量配置的候选站点，最后默认列表。
某个站点网络失败、超时或地区限制（451）时自动换下一个，重试轮数有上限；
成功的站点记在 _ACTIVE，并可通过 endpoint_info() 查看。
"""
from __future__ import annotations
import logging
import os
import time
import httpx
import pandas as pd
from sim import data as D

logger = logging.getLogger(__name__)

# 本机网络对 fapi.binance.com 有地区限制（451）；www.binance.com 镜像了
# 相同的 /fapi/v1/* 公共接口（实测 200，含 klines/depth/premiumIndex），优先走它。
BASE = "https://www.binance.com"
_DEFAULT_BASES = (
    BASE,
    "https://fapi.binance.com",
    "https://fapi1.binance.com",
    "https://fapi2.binance.com",
)
_BASES_ENV = "BINANCE_FUTURES_BASES"       # 逗号分隔的候选站点
_SINGLE_ENV = "BINANCE_FUTURES_API_BASE"   # 单个站点覆盖
MAX_ROUNDS = 2                             # 全部站点轮询的最大轮数（重试上限）
_TF_SEC = {"15m": 900, "1h": 3600}
_ACTIVE = None                             # 当前正在使用的站点


class FeedError(RuntimeError):
    pass


class FeedUnavailable(FeedError):
    """连接失败、地区限制或上游服务不可用。"""


_client = httpx.Client(timeout=httpx.Timeout(10, connect=5))


def _configured() -> list[str]:
    raw = [os.environ.get(_SINGLE_ENV, "")]
    raw += os.environ.get(_BASES_ENV, "").split(",")
    return [b.strip().rstrip("/") for b in raw if b.strip()]


def candidate_bases() -> tuple[str, ...]:
    """配置的候选站点在前，默认站点兜底（去重保序）。"""
    return tuple(dict.fromkeys(_configured() + list(_DEFAULT_BASES)))


def _ordered() -> tuple[str, ...]:
    """上次成功的站点优先，其次配置的候选，最后默认列表。"""
    return tuple(dict.fromkeys(
        ([_ACTIVE] if _ACTIVE else []) + _configured() + list(_DEFAULT_BASES)))


def active_base() -> str:
    return _ACTIVE or candidate_bases()[0]


def endpoint_info() -> dict:
    """当前使用的站点与候选列表，供设置页展示和排障。"""
    return {"active": active_base(), "verified": bool(_ACTIVE),
            "candidates": list(candidate_bases()),
            "configured": bool(_configured()), "max_rounds": MAX_ROUNDS}


def _host(base: str) -> str:
    return base.split("://", 1)[-1].split("/", 1)[0]


def _set_active(base: str) -> None:
    global _ACTIVE
    if _ACTIVE != base:
        _ACTIVE = base
        logger.info("币安合约行情站点切换为 %s", _host(base))


def request_json(path: str, params: dict, *, bases, client, label: str,
                 max_rounds: int = MAX_ROUNDS):
    """按候选站点请求 JSON；网络失败/超时/451/5xx 自动换站，返回 (数据, 站点)。"""
    ordered = tuple(dict.fromkeys(bases))
    last = "无可用站点"
    for round_index in range(max(1, max_rounds)):
        for base in ordered:
            try:
                response = client.get(base + path, params=params)
            except httpx.TimeoutException:
                last = f"{_host(base)} 超时"
                continue
            except httpx.RequestError:
                last = f"{_host(base)} 网络错误"
                continue
            if response.status_code == 200:
                try:
                    return response.json(), base
                except ValueError:
                    last = f"{_host(base)} 响应不是 JSON"
                    continue
            last = f"{_host(base)} HTTP {response.status_code}"
            if response.status_code in (418, 429):
                raise FeedError(f"{label}接口限流（HTTP {response.status_code}）")
            if response.status_code in (400, 404):
                raise FeedError(f"{label}拒绝了请求（HTTP {response.status_code}）")
            if response.status_code in (403, 451) or response.status_code >= 500:
                continue
            raise FeedError(f"{label}返回了 HTTP {response.status_code}")
        if round_index + 1 < max_rounds:
            time.sleep(1 + round_index)
    raise FeedUnavailable(f"{label}公共行情站点不可用（{last}）")


def _get(path: str, params: dict):
    data, base = request_json(path, params, bases=_ordered(), client=_client,
                              label="币安合约")
    _set_active(base)
    return data


def klines(symbol: str, interval: str, limit: int) -> tuple[pd.DataFrame, dict | None]:
    """返回 (已收盘K线DataFrame, 正在走的那根dict或None)。
    time=开盘UTC秒；保留基础资产成交量、成交额、笔数及主动买入字段。"""
    raw = _get("/fapi/v1/klines", {"symbol": symbol, "interval": interval,
                                   "limit": min(limit + 1, 1500)})
    return decode_klines(raw, limit)


def decode_klines(raw: list, limit: int) -> tuple[pd.DataFrame, dict | None]:
    """币安现货和合约的 K 线行使用相同字段布局。"""
    now_ms = int(time.time() * 1000)
    rows, forming = [], None
    columns = ["time", "open", "high", "low", "close", "tick_volume"]
    extras = {"quote_volume": float, "trade_count": int, "taker_buy_volume": float,
              "taker_buy_quote_volume": float}
    for k in raw:
        bar = {"time": int(k[0]) // 1000, "open": float(k[1]), "high": float(k[2]),
               "low": float(k[3]), "close": float(k[4]), "tick_volume": float(k[5])}
        if int(k[6]) < now_ms:          # close_time 已过 = 已收盘
            for i, (name, convert) in enumerate(extras.items(), 7):
                try:
                    bar[name] = convert(k[i])
                except (IndexError, TypeError, ValueError, OverflowError):
                    bar[name] = None  # 缺失不能解释为主动买入量为零
            rows.append(bar)
        else:
            try:
                bar["taker_buy_volume"] = float(k[9])
            except (IndexError, TypeError, ValueError, OverflowError):
                pass
            forming = bar
    df = pd.DataFrame(rows[-limit:], columns=columns + list(extras))
    return df, forming


def add_indicators(df: pd.DataFrame, interval: str) -> pd.DataFrame:
    """和回测同一套 ATR/EMA20 算法（只用过去数据）。"""
    df = df.sort_values("time").drop_duplicates("time").reset_index(drop=True)
    df["atr"] = D._atr(df, 14)
    df["ema20"] = D._ema(df["close"], 20)
    if interval == "1h":
        df["close_time"] = df["time"] + 3600
    return df


def price(symbol: str) -> float:
    d = _get("/fapi/v1/ticker/price", {"symbol": symbol})
    return float(d["price"])
