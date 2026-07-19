"""盘中实时行情数据服务

V2 — 改用腾讯财经 API (qt.gtimg.cn) 为主数据源。
特点：不封 IP，HTTP 直连，腾讯云已验证可通。
个股用腾讯（字段丰富），全市场扫盘/火箭检测用腾讯（通过批量查预定义股票池）。
板块排名回落东财 push2（不可用时返回空）。

数据源优先级：
  1. 腾讯财经 API (qt.gtimg.cn) — 个股实时行情，不封IP
  2. 东方财富个股 API (push2.eastmoney.com) — 腾讯API fallback
  3. 本地缓存 (agent_stock_pool.json) — 最终 fallback
"""

from __future__ import annotations

import json
import math
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, time
from typing import Any

from qq_bot.config import OUTPUTS_DIR

# ── 交易时段判断 ──────────────────────────────────────────────


def _is_trading_time(now: datetime | None = None) -> bool:
    """判断当前是否在交易时段（9:15-11:30, 13:00-15:00）"""
    current = now or datetime.now()
    if current.weekday() >= 5:
        return False
    t = current.time()
    return (time(9, 15) <= t <= time(11, 30)) or (time(13, 0) <= t <= time(15, 0))


def is_trading_time(now: datetime | None = None) -> bool:
    """Public wrapper used by message handlers."""
    return _is_trading_time(now)


# ── 工具函数 ──────────────────────────────────────────────────


def _safe_float(value: Any, default: float | None = None) -> float | None:
    if value is None:
        return default
    try:
        v = float(value)
        return None if math.isnan(v) else v
    except (ValueError, TypeError):
        return default


def _normalize_code(text: str) -> str | None:
    """从输入提取6位股票代码"""
    m = re.search(r"\b(\d{6})\b", text)
    return m.group(1) if m else None


# ── 腾讯财经 API（主数据源，不封IP） ────────────────────────


@dataclass
class TencentQuote:
    """腾讯财经返回的 ~ 分隔行解析"""
    raw: list[str]

    @property
    def name(self) -> str:
        return self.raw[1] if len(self.raw) > 1 else ""

    @property
    def code(self) -> str:
        return self.raw[2] if len(self.raw) > 2 else ""

    @property
    def price(self) -> float | None:
        return _safe_float(self.raw[3]) if len(self.raw) > 3 else None

    @property
    def last_close(self) -> float | None:
        return _safe_float(self.raw[4]) if len(self.raw) > 4 else None

    @property
    def open_(self) -> float | None:
        return _safe_float(self.raw[5]) if len(self.raw) > 5 else None

    @property
    def change_amt(self) -> float | None:
        return _safe_float(self.raw[31]) if len(self.raw) > 31 else None

    @property
    def change_pct(self) -> float | None:
        """涨跌幅%"""
        return _safe_float(self.raw[32]) if len(self.raw) > 32 else None

    @property
    def high(self) -> float | None:
        return _safe_float(self.raw[33]) if len(self.raw) > 33 else None

    @property
    def low(self) -> float | None:
        return _safe_float(self.raw[34]) if len(self.raw) > 34 else None

    @property
    def amount_wan(self) -> float | None:
        """成交额(万元)"""
        return _safe_float(self.raw[37]) if len(self.raw) > 37 else None

    @property
    def amount_yi(self) -> float | None:
        """成交额(亿元)"""
        a = self.amount_wan
        return round(a / 10_000, 4) if a else None

    @property
    def turnover_pct(self) -> float | None:
        """换手率%"""
        return _safe_float(self.raw[38]) if len(self.raw) > 38 else None

    @property
    def pe_ttm(self) -> float | None:
        """PE(TTM)"""
        return _safe_float(self.raw[39]) if len(self.raw) > 39 else None

    @property
    def mcap_yi(self) -> float | None:
        """总市值(亿)"""
        return _safe_float(self.raw[44]) if len(self.raw) > 44 else None

    @property
    def float_mcap_yi(self) -> float | None:
        """流通市值(亿)"""
        return _safe_float(self.raw[45]) if len(self.raw) > 45 else None

    @property
    def pb(self) -> float | None:
        """PB"""
        return _safe_float(self.raw[46]) if len(self.raw) > 46 else None

    @property
    def limit_up(self) -> float | None:
        """涨停价"""
        return _safe_float(self.raw[47]) if len(self.raw) > 47 else None

    @property
    def limit_down(self) -> float | None:
        """跌停价"""
        return _safe_float(self.raw[48]) if len(self.raw) > 48 else None

    def to_dict(self) -> dict[str, Any]:
        """统一输出格式"""
        return {
            "code": self.code,
            "name": self.name,
            "price": self.price,
            "change_pct": self.change_pct,
            "high": self.high,
            "low": self.low,
            "open": self.open_,
            "amount_yi": self.amount_yi,
            "volume": self.amount_yi,  # 腾讯没有单独成交量，用成交额近似
            "turnover": self.turnover_pct,
            "mcap_yi": self.mcap_yi,
            "float_mcap_yi": self.float_mcap_yi,
            "pe_ttm": self.pe_ttm,
            "pb": self.pb,
            "limit_up": self.limit_up,
            "limit_down": self.limit_down,
            "source": "tencent_realtime",
        }


def _tencent_curl(codes: list[str]) -> dict[str, TencentQuote]:
    """通过 curl 拉取腾讯财经批量行情"""
    prefixed = []
    for c in codes:
        if c.startswith(("6", "9")):
            prefixed.append(f"sh{c}")
        elif c.startswith("8"):
            prefixed.append(f"bj{c}")
        else:
            prefixed.append(f"sz{c}")
    url = "https://qt.gtimg.cn/q=" + ",".join(prefixed)
    result = subprocess.run(
        ["curl", "-s", "--max-time", "15", url],
        capture_output=True, text=False, timeout=20,  # text=False → 二进制
    )
    if result.returncode != 0 or not result.stdout.strip():
        return {}
    raw_text = result.stdout.decode("gbk", errors="replace")
    quotes: dict[str, TencentQuote] = {}
    for line in raw_text.strip().split(";"):
        if not line.strip() or "=" not in line or '"' not in line:
            continue
        vals = line.split('"')[1].split("~")
        if len(vals) < 40:
            continue
        q = TencentQuote(vals)
        if q.code:
            quotes[q.code] = q
    return quotes


def _tencent_query_one(code: str) -> dict[str, Any] | None:
    """通过腾讯查单只股票"""
    quotes = _tencent_curl([code])
    if code in quotes:
        return quotes[code].to_dict()
    return None


# ── 东方财富个股API（腾讯fallback） ──────────────────────────


_EAST_MONEY_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)


def _curl_get(url: str, timeout: int = 15) -> dict:
    """通过 curl 获取 JSON 数据"""
    result = subprocess.run(
        ["curl", "-s", "--max-time", str(timeout), "-H", f"User-Agent: {_EAST_MONEY_UA}", url],
        capture_output=True, text=True, timeout=timeout + 5,
    )
    if result.returncode != 0 or not result.stdout.strip():
        raise RuntimeError(f"curl exit={result.returncode}, empty reply")
    return json.loads(result.stdout)


def _em_query_stock(code: str) -> dict[str, Any] | None:
    """东方财富个股API查询（备用）"""
    try:
        market = 0 if code.startswith(("00", "30")) else 1
        url = (
            "http://push2.eastmoney.com/api/qt/stock/get"
            f"?secid={market}.{code}"
            "&fields=f43,f44,f45,f46,f48,f50,f57,f58,f169,f170"
            "&fltt=2&invt=2"
        )
        data = _curl_get(url, timeout=10)
        d = data.get("data") or {}
        price = _safe_float(d.get("f43"))
        if price is None:
            return None
        return {
            "code": code,
            "name": str(d.get("f58") or ""),
            "price": price,
            "change_pct": _safe_float(d.get("f169")),
            "high": _safe_float(d.get("f45")),
            "low": _safe_float(d.get("f46")),
            "open": _safe_float(d.get("f44")),
            "volume": _safe_float(d.get("f48")),
            "amount_yi": round((_safe_float(d.get("f50")) or 0), 2),
            "source": "eastmoney_stock_api",
        }
    except Exception as e:
        print(f"[Realtime] 东财个股API查询失败({code}): {e}")
        return None


# ── 本地缓存回退 ──────────────────────────────────────────────


def _fallback_query(code_or_name: str) -> dict[str, Any] | None:
    """从本地缓存回退查询"""
    try:
        pool_file = OUTPUTS_DIR / "agent_stock_pool.json"
        if not pool_file.exists():
            return None
        pool = json.loads(pool_file.read_text(encoding="utf-8"))
        items = pool.get("items") or []
        for item in items:
            sc = str(item.get("stock_code") or "")
            sn = str(item.get("stock_name") or "")
            if sc == code_or_name or sn == code_or_name:
                return {
                    "code": sc,
                    "name": sn,
                    "price": _safe_float(item.get("close")),
                    "change_pct": None,
                    "amount_yi": _safe_float(item.get("amount_yi")),
                    "source": "agent_stock_pool",
                }
    except Exception:
        pass
    return None


# ── 公开接口（与 message_handler 兼容） ──────────────────────


# 火箭检测的预定义重点股票池
ROCKET_WATCH_CODES = [
    "600519", "688981", "601318", "000858", "300750",
    "002371", "603019", "688017", "300308", "300476",
    "002463", "600036", "000001", "002475", "600941",
    "601012", "002594", "300059", "300124", "603259",
]


def query_stock_realtime(code_or_name: str) -> dict[str, Any] | None:
    """查询单只股票实时行情
    优先: 腾讯API → 东财个股API → 本地缓存
    """
    query = code_or_name.strip()
    code = _normalize_code(query)

    if code:
        # 1. 腾讯API
        result = _tencent_query_one(code)
        if result and result.get("name"):
            return result
        # 2. 东财个股API
        result = _em_query_stock(code)
        if result and result.get("name"):
            return result
        # 3. 缓存（按代码匹配）
        fb = _fallback_query(code)
        if fb:
            return fb

    # 4. 如果输入是名称而非代码，尝试缓存按名称匹配
    return _fallback_query(query)


def query_rocket_candidates_realtime(
    threshold_pct: float = 5.0, min_amount_yi: float = 1.0
) -> list[dict[str, Any]]:
    """盘中实时检测火箭发射候选
    使用腾讯API批量查重点股票池，不依赖全市场扫盘（腾讯云上不封IP）
    """
    try:
        quotes = _tencent_curl(ROCKET_WATCH_CODES)
    except Exception as e:
        print(f"[Realtime] 腾讯批量查询失败: {e}")
        return []

    candidates = []
    for code, q in quotes.items():
        d = q.to_dict()
        pct = d.get("change_pct") or 0
        amt = d.get("amount_yi") or 0
        if pct >= threshold_pct and amt >= min_amount_yi:
            candidates.append(d)

    candidates.sort(key=lambda x: x.get("change_pct") or 0, reverse=True)
    return candidates[:20]


def query_sector_realtime(top_n: int = 10) -> list[dict[str, Any]]:
    """获取实时板块排名（仅东财 push2，不可用时返回空）"""
    try:
        url = (
            "http://82.push2.eastmoney.com/api/qt/clist/get"
            f"?pn=1&pz=1000&po=1&np=1"
            f"&ut=bd1d9ddb04089700cf9c27f6f7426281"
            f"&fltt=2&invt=2&fid=f3"
            f"&fs=m:90+t:3"
            f"&fields=f2,f3,f4,f12,f14"
        )
        data = _curl_get(url)
    except Exception:
        print("[Realtime] 板块数据获取失败（腾讯云上push2不通）")
        return []

    raw_list = (data.get("data") or {}).get("diff") or []
    if not raw_list:
        return []
    return [
        {"name": str(item.get("f14") or ""), "change_pct": _safe_float(item.get("f3")),
         "source": "eastmoney_realtime_sector"}
        for item in raw_list[:top_n]
    ]


def batch_query_stocks(codes: list[str]) -> dict[str, dict[str, Any]]:
    """批量查多只股票（一次HTTP请求）"""
    quotes = _tencent_curl(codes)
    return {code: q.to_dict() for code, q in quotes.items()}
