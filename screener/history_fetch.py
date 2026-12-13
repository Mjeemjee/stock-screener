# -*- coding: utf-8 -*-
"""历史K线数据管道：为网页回测预取流动性股票池的日K数据。

数据源（全部免费、无需密钥；2026-10-03 实测，见 reports/research.md）：
  - 港股：腾讯 hkfqkline 前复权（640 根 ≈ 2.5 年）；兜底 东财 push2his（116 前缀）→ 雅虎（0700.HK 格式）
  - 美股：东财 push2his 前复权（105/106/107 前缀自动探测）；兜底 Yahoo chart
    指定日期仍缺价时，可用通过尺度校验的新浪未复权日K补齐所需日期。
  - 基准指数：东财 100.SPX / 100.HSI；兜底 Yahoo ^GSPC / ^HSI
  - 腾讯美股代码使用 usfqkline，保留交易所后缀

输出（紧凑 JSON，放 vite public 目录随构建自动部署；文件大不入 git）：
  portfolio-board/public/data/history/hk.json     港股池
  portfolio-board/public/data/history/us.json     美股池
  portfolio-board/public/data/history/index.json  基准指数（SPX/HSI）
bar 格式：[yyyymmdd(int), open, high, low, close, volume]，按日期升序。历史池使用前复权价。

已知偏差（必须在 UI 披露）：股票池按「当日」成交额选取流动性 Top N，
对历史区间回测存在幸存者偏差（已退市/流动性衰退的标的不在池中），结果偏乐观。

用法：
  独立运行：python -m screener.history_fetch             （自行拉快照确定股票池）
  被 cloud_engine 调用：history_fetch.main(snap=df)      （复用当日快照，不重复拉取）
"""
from bisect import bisect_left, bisect_right
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
import json
import math
import os
import re
import time
from urllib.parse import quote, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pandas as pd
import requests

from screener.daily_bars import (detect_single_day_spikes, detect_split_jumps, merge_bars,
                                 price_rows, reconcile_bars, usable_open)
from screener.risk import ZONES

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(BASE_DIR, "portfolio-board", "public", "data", "history")

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
TX_HEADERS = {**UA, "Referer": "https://gu.qq.com/"}
EM_HEADERS = {**UA, "Referer": "https://quote.eastmoney.com/"}
SINA_HEADERS = {**UA, "Referer": "https://stock.finance.sina.com.cn/usstock/"}

TX_KLINE_URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={code},day,,,{count},qfq"
TX_HK_KLINE_URL = TX_KLINE_URL.replace("/fqkline/", "/hkfqkline/")
TX_US_KLINE_URL = TX_KLINE_URL.replace("/fqkline/", "/usfqkline/")
EM_KLINE_URL = (
    "https://push2his.eastmoney.com/api/qt/stock/kline/get?secid={secid}"
    "&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56"
    "&klt=101&fqt=1&beg=0&end=20500101&lmt={count}"
)
YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=5y&interval=1d"
SINA_US_KLINE_URL = (
    "https://stock.finance.sina.com.cn/usstock/api/jsonp_v2.php/var%20x=/"
    "US_MinKService.getDailyK?symbol={symbol}"
)
SINA_US_JSONP = re.compile(r"\bvar\s+x\s*=\s*\(?\s*(\[.*\])\s*\)?\s*;?\s*$", re.DOTALL)
SINA_SCALE_TOL = .02
SINA_JUMP_TOL = .45
SINA_CHECK_PADDING = 5

BAR_COUNT = 640        # 每标的日K根数（≈2.5 年）
POOL_SIZE = 300        # 每市场股票池大小（按当日成交额 Top N）
MIN_BARS = 480         # 少于此根数的标的剔除（上市时间太短，指标无法稳定）
RETRY = 3
SLEEP = 0.15           # 单标的请求间隔（礼貌限速）
MAX_BACKOFF = 8
TRANSIENT = {429, 500, 502, 503, 504}
_RETRY_AFTER = {}

# 东财美股 secid 市场前缀（NASDAQ/NYSE/AMEX），按命中率顺序探测
EM_US_PREFIXES = ["105", "106", "107"]
EM_INDEX = {"SPX": "100.SPX", "HSI": "100.HSI"}   # 基准：标普500 / 恒生指数
YAHOO_INDEX = {"SPX": "^GSPC", "HSI": "^HSI"}


def _retry_delay(response, attempt):
    delay = 2 ** (attempt + 1)
    value = response.headers.get("Retry-After", "")
    try:
        seconds = int(value)
    except ValueError:
        try:
            seconds = (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()
        except (TypeError, ValueError, OverflowError):
            seconds = 0
    return max(delay, seconds)


def _get(url, *, headers=None, timeout=25, deadline=None):
    """GET with bounded retries and per-host Retry-After cooldown."""
    host = urlsplit(url).netloc
    network_failed = False
    for i in range(RETRY):
        now = time.monotonic()
        remaining = deadline - now if deadline is not None else float("inf")
        if remaining <= 0 or now < _RETRY_AFTER.get(host, 0):
            break
        request_timeout = min(timeout, remaining / 2)
        if deadline is not None:
            request_timeout = min(request_timeout, 5)
        try:
            r = requests.get(url, headers=headers or UA, timeout=request_timeout, allow_redirects=False)
            r.raise_for_status()
            return (r if 200 <= r.status_code < 300 else None), False
        except requests.exceptions.HTTPError as e:
            network_failed = False
            response = e.response
            if response is None or response.status_code not in TRANSIENT:
                return None, False
            delay = _retry_delay(response, i)
            # A long server-requested wait should defer this host across symbols.
            if i == RETRY - 1 or delay > MAX_BACKOFF or (deadline is not None and time.monotonic() + delay >= deadline):
                _RETRY_AFTER[host] = time.monotonic() + delay
                break
        except requests.exceptions.RequestException:
            network_failed = True
            delay = 2 ** (i + 1)
        if i < RETRY - 1 and (deadline is None or time.monotonic() + delay < deadline):
            time.sleep(delay)
        else:
            break
    return None, network_failed


# 东财接口熔断器：连续网络失败 3 次判定主机不可达，本轮不再尝试
# （本机代理对 push2his 间歇断连时，避免每只股票白等 3 次重试；Actions 干净网络不会触发）
_EM = {"consec_fails": 0, "down": False}


def _bar(date_str, o, h, l, c, v):
    try:
        day = int(date.fromisoformat(date_str).strftime("%Y%m%d"))
        o, h, l, c = (round(float(x), 3) for x in (o, h, l, c))
        volume = float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    if not all(math.isfinite(x) for x in (o, h, l, c, volume)):
        return None
    if min(o, h, l, c) <= 0 or volume < 0 or h < max(o, c) or l > min(o, c):
        return None
    return [day, o, h, l, c, int(volume)]


def _series(raw, count, min_bars, required=()):
    rows = {row[0]: row for row in raw if row is not None}
    days = sorted(rows)
    keep = set(days[-count:]).union(required)
    bars = [rows[day] for day in days if day in keep]
    return bars if len(bars) >= min_bars else None


# ---------------------------------------------------------------- 各源取数

def fetch_tx_kline(tx_code: str, count: int = BAR_COUNT, *, min_bars=10, deadline=None) -> list | None:
    """腾讯前复权日K（港股主用）。返回 [date,o,h,l,c,v] 升序，失败 None。
    响应行格式：[date, open, close, high, low, volume, ...] → 重排为 o,h,l,c,v"""
    template = {"hk": TX_HK_KLINE_URL, "us": TX_US_KLINE_URL}.get(tx_code[:2].lower(), TX_KLINE_URL)
    r, _ = _get(template.format(code=tx_code, count=count), headers=TX_HEADERS, deadline=deadline)
    if r is None:
        return None
    try:
        node = r.json()["data"][tx_code]
        raw = node.get("qfqday") or node.get("day", [])
        bars = [_bar(b[0], b[1], b[3], b[4], b[2], b[5]) for b in raw if len(b) >= 6]
        return _series(bars, count, min_bars)
    except Exception:
        return None


def fetch_em_kline(secid: str, count: int = BAR_COUNT, *, min_bars=10, deadline=None) -> list | None:
    """东财前复权日K（美股主用、港股/指数兜底）。带主机级熔断。
    klines 行格式：date,open,close,high,low,volume → 重排为 o,h,l,c,v"""
    if _EM["down"]:
        return None
    r, network_failed = _get(EM_KLINE_URL.format(secid=secid, count=count), headers=EM_HEADERS, deadline=deadline)
    if r is None:
        if network_failed:
            _EM["consec_fails"] += 1
            if _EM["consec_fails"] >= 3 and not _EM["down"]:
                _EM["down"] = True
                print("[em] 东财连续网络失败，本轮熔断，后续标的直连备用源", flush=True)
        return None
    _EM["consec_fails"] = 0
    try:
        data = r.json().get("data")
        if data and data.get("code") and _dot_symbol(data["code"]) != _dot_symbol(secid.split(".", 1)[1]):
            return None
        raw = data["klines"] if data else []
        bars = []
        for line in raw:
            f = line.split(",")
            if len(f) >= 6:
                bars.append(_bar(f[0], f[1], f[3], f[4], f[2], f[5]))
        return _series(bars, count, min_bars)
    except Exception:
        return None


def _dot_symbol(symbol):
    return symbol.upper().replace("/", ".").replace("-", ".")


def _select_series(sources, required, min_bars):
    """Only combine clean sources. An exact settlement can use a short series."""
    def sufficient(series):
        if not required:
            return len(series) >= min_bars
        rows = price_rows(series)
        return all(usable_open(rows.get(day), traded=traded) for day, traded in required.items())

    merged = []
    for bars in sources:
        if not bars or detect_split_jumps(bars):
            continue
        merged = reconcile_bars(merged, bars)
        if sufficient(merged):
            return merged
        if sufficient(bars):
            return bars
    return merged or None


def fetch_em_us_kline(symbol: str, count: int = BAR_COUNT, *, required=None, min_bars=10, deadline=None) -> list | None:
    """Probe NASDAQ, NYSE and AMEX using the supplied symbol and class-share alias."""
    dotted = _dot_symbol(symbol)
    aliases = dict.fromkeys((symbol.upper().replace("/", "."), dotted, dotted.replace(".", "-")))
    sources = (fetch_em_kline(f"{prefix}.{alias}", count, min_bars=1, deadline=deadline)
               for alias in aliases for prefix in EM_US_PREFIXES)
    bars = _select_series(sources, required, min_bars)
    return bars if bars and (required or len(bars) >= min_bars) else None


def fetch_yahoo_kline(symbol: str, count: int = BAR_COUNT, *, min_bars=10, required=(), deadline=None) -> list | None:
    """Yahoo chart 日K（兜底，含拆股调整的 adjclose；此处用原始 OHLC + adjclose 修正收盘）"""
    r, _ = _get(YAHOO_URL.format(symbol=quote(symbol, safe="")), headers=UA, deadline=deadline)
    if r is None:
        return None
    try:
        res = r.json()["chart"]["result"][0]
        fallback_zone = ZONES["HK" if symbol.endswith(".HK") or symbol == "^HSI" else "US"]
        try:
            exchange_zone = ZoneInfo(res.get("meta", {}).get("exchangeTimezoneName") or fallback_zone)
        except ZoneInfoNotFoundError:
            exchange_zone = ZoneInfo(fallback_zone)
        ts = res["timestamp"]
        q = res["indicators"]["quote"][0]
        adj = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose") or []
        bars = []
        for i, (t, o, h, l, c, v) in enumerate(zip(ts, q["open"], q["high"], q["low"], q["close"], q["volume"])):
            if None in (t, o, h, l, c, v):
                continue
            # 用 adjclose/close 比例把 OHLC 调整为前复权口径
            try:
                ratio = (adj[i] / c) if c and i < len(adj) and adj[i] else 1.0
                d = datetime.fromtimestamp(t, exchange_zone).date().isoformat()
            except (TypeError, ValueError, OverflowError, OSError):
                continue
            bars.append(_bar(d, o * ratio, h * ratio, l * ratio, c * ratio, v))
        # Inspect actual neighbours before truncating or retaining isolated
        # required dates. Never fill an invalid session by interpolation.
        ordered = _series(bars, len(bars), 0)
        spikes = set(detect_single_day_spikes(ordered))
        return _series((row for row in ordered if row[0] not in spikes), count, min_bars, required)
    except Exception:
        return None


def fetch_sina_us_kline(symbol: str, *, deadline=None) -> list | None:
    """Fetch the raw, unadjusted Sina series for exact-date coverage and scale checks."""
    url = SINA_US_KLINE_URL.format(symbol=quote(symbol.lower(), safe=""))
    response, _ = _get(url, headers=SINA_HEADERS, timeout=5, deadline=deadline)
    if response is None or not (match := SINA_US_JSONP.search(response.text)):
        return None
    try:
        raw = json.loads(match[1])
    except ValueError:
        return None

    bars = []
    for item in raw:
        if isinstance(item, dict):
            values = [item.get(key) for key in ("d", "o", "h", "l", "c", "v")]
            if not any(isinstance(value, bool) for value in values):
                bars.append(_bar(*values))
    return _series(bars, len(raw), min_bars=1)


def _sina_us_fill(symbol, required, eastmoney, yahoo, *, deadline):
    sina = fetch_sina_us_kline(symbol, deadline=deadline)
    if not sina:
        return None

    preferred = price_rows(merge_bars(eastmoney or [], yahoo or []))
    days = [row[0] for row in sina]
    raw = price_rows(sina)
    fill = [raw[day] for day, traded in sorted(required.items())
            if not usable_open(preferred.get(day), traded=traded) and usable_open(raw.get(day), traded=traded)]
    if not fill:
        return None

    # Check both sources even when one of their overlapping rows lost merge priority.
    anchors = set()
    for source in (eastmoney, yahoo):
        for day, _, _, _, close, _ in source or []:
            if day in raw:
                if abs(raw[day][4] / close - 1) > SINA_SCALE_TOL + 1e-12:
                    return None
                anchors.add(day)
    if not anchors:
        return None

    start = max(0, bisect_left(days, min(required)) - SINA_CHECK_PADDING)
    stop = min(len(days), bisect_right(days, max(required)) + SINA_CHECK_PADDING)
    # An overlap outside the requested window still needs an unbroken price path to it.
    nearest = min((bisect_left(days, day) for day in sorted(anchors)),
                  key=lambda i: max(start - i, i - stop + 1, 0))
    start, stop = min(start, nearest), max(stop, nearest + 1)
    for previous, current in zip(sina[start:stop], sina[start + 1:stop]):
        if any(abs(price / previous[4] - 1) > SINA_JUMP_TOL + 1e-12 for price in (current[1], current[4])):
            return None
    return fill


# ---------------------------------------------------------------- 按市场封装

def hk_bars(code: str, *, required=None, min_bars=10, deadline=None) -> list | None:
    """HK.00700 → 前复权日K（腾讯主，东财备，雅虎 0700.HK 兜底）"""
    sym = code.split(".", 1)[1]
    def sources():
        yield fetch_tx_kline("hk" + sym, min_bars=1, deadline=deadline)
        yield fetch_em_kline(f"116.{sym}", min_bars=1, deadline=deadline)
        yield fetch_yahoo_kline(f"{int(sym):04d}.HK", min_bars=1, required=required or (), deadline=deadline)
    bars = _select_series(sources(), required, min_bars)
    return bars if bars and (required or len(bars) >= min_bars) else None


def us_bars(code: str, *, required=None, required_dates=None, min_bars=10, deadline=None) -> list | None:
    """US 日K。required 映射保留逐日成交量要求，required_dates 要求真实成交。"""
    if required_dates is not None:
        if required is not None:
            raise ValueError("Pass either required or required_dates")
        required = dict.fromkeys(required_dates, True)
    sym = code.split(".", 1)[1]

    def sources():
        eastmoney = fetch_em_us_kline(sym, required=required, min_bars=min_bars, deadline=deadline)
        yield eastmoney
        yahoo = fetch_yahoo_kline(_dot_symbol(sym).replace(".", "-"), min_bars=1,
                                  required=required or (), deadline=deadline)
        yield yahoo
        if required:
            yield _sina_us_fill(sym, required, eastmoney, yahoo, deadline=deadline)

    bars = _select_series(sources(), required, min_bars)
    return bars if bars and (required or len(bars) >= min_bars) else None


def fetch_index_bars(key: str) -> list | None:
    """基准指数日K（东财主，Yahoo 备）"""
    bars = fetch_em_kline(EM_INDEX[key])
    if bars is None:
        bars = fetch_yahoo_kline(YAHOO_INDEX[key])
    return bars


# ---------------------------------------------------------------- 主流程

def select_pool(snap: pd.DataFrame, market: str, top_n: int = POOL_SIZE) -> list:
    """按当日成交额取流动性 Top N。返回 [(code, name), ...]"""
    df = snap[snap["market"] == market].copy()
    df = df.dropna(subset=["turnover"]).sort_values("turnover", ascending=False)
    pool = [(r["code"], r.get("name") or r["code"]) for _, r in df.head(top_n).iterrows()]
    print(f"[pool] {market} 候选 {len(df)} 只 → 取成交额 Top {len(pool)}", flush=True)
    return pool


def build_market_payload(market: str, pool: list) -> dict:
    """逐只拉历史K线，组装市场数据文件"""
    getter = hk_bars if market == "HK" else us_bars
    stocks, failures = [], []
    t0 = time.time()
    for i, (code, name) in enumerate(pool):
        bars = getter(code)
        if bars and len(bars) >= MIN_BARS:
            stocks.append({"code": code, "name": name, "bars": bars})
        else:
            failures.append({"code": code, "reason": "无数据或K线不足"})
        if (i + 1) % 25 == 0:
            print(f"[history] {market} {i+1}/{len(pool)}（成功 {len(stocks)}，"
                  f"耗时 {time.time()-t0:.0f}s）", flush=True)
        time.sleep(SLEEP)
    print(f"[history] {market} 完成：{len(stocks)}/{len(pool)} 成功，"
          f"失败 {len(failures)}，耗时 {time.time()-t0:.0f}s", flush=True)
    return {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "market": market,
        "bar_count": BAR_COUNT,
        "pool_size_requested": len(pool),
        "stock_count": len(stocks),
        "survivorship_note": "股票池按当日成交额选取，回测存在幸存者偏差，结果偏乐观",
        "failures": failures[:50],
        "stocks": stocks,
    }


def cross_check(payload: dict, snap: pd.DataFrame) -> None:
    """AC-401 交叉验证：抽样标的最后一根收盘价 vs 当日快照价，误差应 ≤0.5%"""
    if not payload["stocks"]:
        return
    sample = payload["stocks"][0]
    kline_close = sample["bars"][-1][4]
    row = snap[snap["code"] == sample["code"]]
    if row.empty:
        return
    snap_price = float(row.iloc[0]["last_price"])
    diff = abs(kline_close / snap_price - 1) * 100 if snap_price else float("inf")
    status = "OK" if diff <= 0.5 else "!!超差!!"
    print(f"[xcheck] {sample['code']} K线收盘 {kline_close} vs 快照 {snap_price} "
          f"偏差 {diff:.3f}% {status}", flush=True)


def save(payload: dict, filename: str) -> str:
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, filename)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    mb = os.path.getsize(path) / 1e6
    print(f"saved: {path}（{mb:.1f} MB）", flush=True)
    return path


def main(snap: pd.DataFrame | None = None) -> None:
    """snap 为 cloud_engine 已拉好的快照（含 market/turnover 列）；None 时自行拉取"""
    t0 = time.time()
    if snap is None:
        from screener.cloud_engine import (fetch_hk_universe, fetch_tx_snapshots,
                                           fetch_us_universe)
        hk = fetch_hk_universe()
        us = fetch_us_universe()
        uni = pd.concat([hk[["code"]], us[["code"]]], ignore_index=True)
        snap = fetch_tx_snapshots(uni["code"].tolist())
    if "market" not in snap.columns:
        snap = snap.copy()
        snap["market"] = snap["code"].str.split(".").str[0]

    for market, fname in [("HK", "hk.json"), ("US", "us.json")]:
        pool = select_pool(snap, market)
        payload = build_market_payload(market, pool)
        cross_check(payload, snap)
        save(payload, fname)

    idx = {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S"), "indexes": {}}
    for key in ("SPX", "HSI"):
        bars = fetch_index_bars(key)
        if bars:
            idx["indexes"][key] = {"name": "标普500" if key == "SPX" else "恒生指数",
                                   "bars": bars}
            print(f"[index] {key} {len(bars)} 根", flush=True)
        else:
            print(f"[index] {key} 获取失败", flush=True)
    save(idx, "index.json")

    print(f"[history] 全部完成，总耗时 {time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
