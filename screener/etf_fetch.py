# -*- coding: utf-8 -*-
"""ETF 轮动池历史K线管道：为「横截面轮动」回测与样本外验证预取数据。

标的池（聚宽文章 81505 原文的 4 只 ETF）：
  512890 红利低波 / 159949 创业板50 / 513100 纳指100 / 518880 黄金
基准：000300 沪深300

数据源：东财 push2his 前复权（fqt=1），失败时回退腾讯 fqkline 前复权。
输出：portfolio-board/public/data/history/etf.json
bar 格式：[yyyymmdd(int), open, high, low, close, volume]，前复权，按日期升序。

用途：
  1. 网页回测页「横截面轮动」模式的默认池；
  2. 样本外验证（2018 / 2022 下跌震荡区间）——见 scripts/validate-rotation.cjs。

用法：python -m screener.etf_fetch
"""
from datetime import date, timedelta
import json
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import time
from urllib.parse import urlsplit

import requests

from screener.history_fetch import EM_HEADERS, EM_KLINE_URL, MAX_BACKOFF, TX_HEADERS, _retry_delay

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(BASE_DIR, "portfolio-board", "public", "data", "history")

TX_KLINE_URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={code},day,,{end},{count},qfq"
TX_CODES = {"1.512890": "sh512890", "0.159949": "sz159949", "1.513100": "sh513100",
            "1.518880": "sh518880", "1.000300": "sh000300"}
TX_PAGE_SIZE = 640
TX_MAX_PAGES = 16
MIN_BARS = 10

# 池顺序即打分并列时的优先级（对应原作 ETF_POOL 顺序）
ETF_POOL = [
    ("512890", "1.512890", "红利低波ETF"),
    ("159949", "0.159949", "创业板50ETF"),
    ("513100", "1.513100", "纳指100ETF"),
    ("518880", "1.518880", "黄金ETF"),
]
BENCH = ("000300", "1.000300", "沪深300")

RETRY = 3
SLEEP = 0.2


def _get(url, headers, blocked_hosts):
    host = urlsplit(url).netloc
    if host in blocked_hosts:
        return None
    for attempt in range(RETRY):
        try:
            response = requests.get(url, headers=headers, timeout=10, allow_redirects=False)
        except (requests.ConnectionError, requests.Timeout):
            delay = 2 ** (attempt + 1)
        except requests.RequestException:
            return None
        else:
            status = response.status_code
            if 200 <= status < 300:
                return response
            if status != 429 and not 500 <= status < 600:
                return None
            delay = _retry_delay(response, attempt)
        if attempt == RETRY - 1 or delay > MAX_BACKOFF:
            blocked_hosts.add(host)
            print(f"[etf] {host} 本轮熔断", flush=True)
            break
        time.sleep(delay)
    return None


def _data(response):
    try:
        payload = response.json() if response is not None else None
    except ValueError:
        return {}
    if not isinstance(payload, dict) or payload.get("code", 0) != 0 or payload.get("rc", 0) != 0:
        return {}
    data = payload.get("data")
    return data if isinstance(data, dict) else {}


def _bar(day, o, h, low, close, volume, *, cached=False):
    if any(isinstance(value, bool) for value in (day, o, h, low, close, volume)):
        return None
    try:
        if cached:
            if type(day) is not int or len(str(day)) != 8:
                return None
            date.fromisoformat(str(day))
        else:
            session = date.fromisoformat(day)
            if session.year < 1000 or session.isoformat() != day:
                return None
            day = session.year * 10000 + session.month * 100 + session.day
        o, h, low, close, volume = (float(value) for value in (o, h, low, close, volume))
    except (TypeError, ValueError, OverflowError):
        return None
    if not all(math.isfinite(value) for value in (o, h, low, close, volume)):
        return None
    if min(o, h, low, close) <= 0 or volume < 0 or h < max(o, close) or low > min(o, close):
        return None
    if cached:
        return [day, o, h, low, close, volume]
    prices = [round(value, 4) for value in (o, h, low, close)]
    return [day, *prices, int(volume)] if min(prices) > 0 else None


def _series(raw, *, eastmoney=False, cached=False, before=None):
    bars, rejected = [], 0
    previous = 0
    for row in raw:
        if eastmoney and isinstance(row, str):
            row = row.split(",")
        bar = None
        if isinstance(row, list) and len(row) >= 6:
            if cached:
                if len(row) == 6 and all(type(value) in (int, float) for value in row):
                    bar = _bar(*row, cached=True)
            else:
                # 两个行情接口均按 date, open, close, high, low, volume 返回。
                bar = _bar(row[0], row[1], row[3], row[4], row[2], row[5])
        if bar is None or bar[0] <= previous or (before is not None and bar[0] >= before):
            rejected += 1
            continue
        bars.append(row if cached else bar)
        previous = bar[0]
    return bars, rejected


def _fetch_eastmoney(secid, blocked_hosts):
    response = _get(EM_KLINE_URL.format(secid=secid, count=100000), EM_HEADERS, blocked_hosts)
    data = _data(response)
    code = secid.split(".", 1)[-1]
    raw = data.get("klines")
    if data.get("code", code) != code or not isinstance(raw, list):
        return [], 0
    return _series(raw, eastmoney=True)


def _fetch_tencent(code, blocked_hosts):
    pages, rejected = [], 0
    end, before = "", None
    for _ in range(TX_MAX_PAGES):
        url = TX_KLINE_URL.format(code=code, end=end, count=TX_PAGE_SIZE)
        node = _data(_get(url, TX_HEADERS, blocked_hosts)).get(code)
        if not isinstance(node, dict):
            break
        # 指数及无分红拆股的 ETF（如 159949）在腾讯前复权接口下可能只返回 day。
        raw = node.get("qfqday") if "qfqday" in node else node.get("day")
        if not isinstance(raw, list):
            break
        bars, dropped = _series(raw, before=before)
        rejected += dropped
        if raw and not bars:
            break
        pages.append(bars)
        if len(raw) < TX_PAGE_SIZE:
            return [bar for page in reversed(pages) for bar in page], rejected
        before = bars[0][0]
        end = (date.fromisoformat(str(before)) - timedelta(days=1)).isoformat()
        time.sleep(SLEEP)
    return [], rejected


def fetch_bars(secid: str, *, blocked_hosts=None, source_status=None):
    """Return validated bars, recording provider and rejected rows when requested."""
    blocked_hosts = set() if blocked_hosts is None else blocked_hosts
    bars, rejected = _fetch_eastmoney(secid, blocked_hosts)
    source = "eastmoney"
    if len(bars) < MIN_BARS and secid in TX_CODES:
        bars, dropped = _fetch_tencent(TX_CODES[secid], blocked_hosts)
        rejected += dropped
        source = "tencent"
    if len(bars) < MIN_BARS:
        bars, source = None, None
    if source_status is not None:
        source_status.update(source=source, rejected_rows=rejected)
    return bars


def _cached_series(path):
    try:
        previous = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    if not isinstance(previous, dict):
        return {}
    stocks = previous.get("stocks")
    if not isinstance(stocks, list):
        stocks = []
    candidates = {}
    if previous.get("bench") == BENCH[2]:
        candidates[BENCH[0]] = previous.get("bench_bars")
    for code, _, _ in ETF_POOL:
        matches = [stock.get("bars") for stock in stocks if isinstance(stock, dict) and stock.get("code") == code]
        if len(matches) == 1:
            candidates[code] = matches[0]
    valid = {}
    for code, raw in candidates.items():
        if isinstance(raw, list):
            bars, rejected = _series(raw, cached=True)
            if not rejected and len(bars) >= MIN_BARS:
                valid[code] = bars
    return valid


def _save(path, payload):
    content = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main(out_dir=None):
    t0 = time.monotonic()
    out = Path(OUT_DIR if out_dir is None else out_dir) / "etf.json"
    cached = _cached_series(out)
    series, source_status, failures, blocked_hosts = {}, {}, [], set()
    for code, secid, name in (*ETF_POOL, BENCH):
        status = source_status[code] = {}
        bars = fetch_bars(secid, blocked_hosts=blocked_hosts, source_status=status)
        previous = cached.get(code)
        reason = None
        if not bars:
            reason = "无有效数据或 K 线不足"
        elif previous and (bars[0][0] > previous[0][0] or bars[-1][0] < previous[-1][0]):
            reason = "新序列日期范围未覆盖旧序列"
        if reason:
            bars = previous
            status.update(status="reused" if bars else "missing", source="cache" if bars else None)
            failures.append({"code": code, "reason": reason})
        else:
            status["status"] = "fresh"
        if bars:
            series[code] = bars
            status.update(bar_count=len(bars), first_date=bars[0][0], last_date=bars[-1][0])
        print(f"[etf] {code} {name}: {status['status']}，"
              f"{len(bars or [])} 根，剔除 {status['rejected_rows']} 行", flush=True)
        time.sleep(SLEEP)

    missing = [code for code, status in source_status.items() if status["status"] == "missing"]
    if missing:
        print(f"[etf] 缺必需标的 {', '.join(missing)}，未写入 etf.json", flush=True)
        return
    fresh_sources = {status["source"] for status in source_status.values() if status["status"] == "fresh"}
    if not fresh_sources:
        print("[etf] 所有标的均使用旧数据，保留原文件及生成时间", flush=True)
        return

    source_labels = {"eastmoney": "东财 push2his 前复权", "tencent": "腾讯 fqkline 前复权"}
    sources = [label for key, label in source_labels.items() if key in fresh_sources]
    if failures:
        sources.append("旧序列复用")
    payload = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "pool": ETF_POOL,
        "bench": BENCH[2],
        "bench_bars": series[BENCH[0]],
        "survivorship_note": "固定 4 只 ETF 池（原文标的），无幸存者偏差",
        "source": " / ".join(sources),
        "stocks": [{"code": code, "name": name, "bars": series[code]} for code, _, name in ETF_POOL],
        "failures": failures,
        "meta": {"rejected_rows": sum(status["rejected_rows"] for status in source_status.values())},
        "source_status": source_status,
    }
    _save(out, payload)
    print(f"saved: {out}（{out.stat().st_size / 1e6:.1f} MB），耗时 {time.monotonic()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
