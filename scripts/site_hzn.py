"""Evidence for three BKH windows spanning its rename to HZN.

Requires a full Yahoo chart result, not a list of bars, a ticker alias, or
company cash consideration. Corrections or missing evidence fail closed.
Use only six dated opens from a checked 29-session tape. Never change closed fills.
"""
from datetime import datetime
from math import isfinite
from zoneinfo import ZoneInfo

from screener.risk import exchange_calendar
from screener.tracking import COST_BPS, evaluate_holding
from scripts.site_events import EVENTS

FILING = EVENTS["US.BKH"][2]
DIVIDEND = "https://ir.blackhillscorp.com/news-releases/news-release-details/black-hills-corp-announces-quarterly-dividend-29"
HISTORY = "https://stockanalysis.com/stocks/hzn/history/"
CHART = "https://query1.finance.yahoo.com/v8/finance/chart/HZN?range=1y&interval=1d&events=div%2Csplits"
VERSION = "2334c207eb6b86dced174db76411a3f1f3a9fde3a62fe28a7e2f9eac93c6edd8"
# Exactly these 5 previously published missing legs. Never substitute for NWE.
CASES = {
    "d03a3d7ee8f5043630966634": ("selected", 20261028, 20261125),
    "23a4a78d2e339b539c91f2fc": ("original", 20261102, 20261201),
    "d5120ba6de0c41696bb0036b": ("original", 20261102, 20261201),
    "e75a120bfff459b3de0ebc85": ("selected", 20261109, 20261208),
    "b00de2879c05cd98acddd352": ("selected", 20261109, 20261208),
}
# Independent checks of both endpoints, last old ticker, first new ticker
# and ex-dividend session. Unadjusted opening and closing prices, in USD.
ANCHORS = {
    20261028: (81.75, 80.79), 20261102: (82.12, 82.51), 20261109: (85.49, 86.35),
    20261113: (87.83, 86.70), 20261116: (87.77, 85.42), 20261117: (84.00, 80.72),
    20261125: (80.21, 81.37), 20261201: (81.00, 81.36), 20261208: (78.80, 78.72),
}


def _require(ok):
    if not ok:
        raise ValueError("Unverified BKH / HZN continuity")


def _tape(chart, as_of):
    meta = chart["meta"]
    _require(all(meta[k] == v for k, v in dict(
        symbol="HZN", longName="Bright Horizon Energy Corporation", currency="USD",
        instrumentType="EQUITY", exchangeName="NYQ", dataGranularity="1d",
        exchangeTimezoneName="America/New_York").items()))
    cal = exchange_calendar("US")
    sessions = cal.sessions_in_range("2026-10-28", "2026-12-08")
    _require(as_of >= cal.session_close(sessions[-1]).to_pydatetime())
    stamps = {int(cal.session_open(d).timestamp()): int(d.strftime("%Y%m%d")) for d in sessions}
    start, end = min(stamps), max(stamps)
    zone = ZoneInfo("America/New_York")
    dividends = []
    for kind, entries in chart["events"].items():
        for event in entries.values():
            when = int(datetime.fromtimestamp(event["date"], zone).strftime("%Y%m%d"))
            if 20261028 <= when <= 20261208:
                _require(kind == "dividends")
                dividends.append((when, event["amount"]))
    _require(dividends == [(20261117, .703)])
    q, = chart["indicators"]["quote"]
    adj, = chart["indicators"]["adjclose"]
    cols = [q[k] for k in ("open", "high", "low", "close", "volume")] + [adj["adjclose"]]
    bars, timestamps = [], chart["timestamp"]
    _require(all(type(t) is int for t in timestamps) and timestamps == sorted(set(timestamps)))
    _require([t for t in timestamps if start <= t <= end] == list(stamps))
    _require(all(len(col) == len(timestamps) for col in cols))
    for i, t in enumerate(timestamps):
        if t not in stamps:
            continue
        d = stamps[t]
        v = [col[i] for col in cols]
        _require(all(type(x) in (int, float) and isfinite(x) and x > 0 for x in v))
        o, hi, lo, c, volume, adjusted = v
        _require(lo <= min(o, c) <= max(o, c) <= hi)
        if d in ANCHORS:
            _require((round(o, 2), round(c, 2)) == ANCHORS[d])
        factor = adjusted / c
        _require(abs(factor - (1 - .703 / 85.42 if d < 20261117 else 1)) < 1e-6)
        bars.append([d, *(round(x * factor, 3) for x in (o, hi, lo, c)), volume])
    return bars


def verified_pair(chart, as_of):
    """Return an optional resolver for site_events.protect(..., hzn=...)."""
    try:
        bars = _tape(chart, as_of)
    except (AttributeError, KeyError, IndexError, OSError, TypeError, ValueError, OverflowError):
        return None

    return resolver({row[0]:(row[1],row[5]) for row in bars})


def resolver(prices, *, proof=None):
    def resolve(row, side, prior):
        a, b = row["entry_date"], row["exit_date"]
        if (not row["prospective"] or row["market"] != "US" or row["strategy_id"] != "momentum_breakout"
                or row["horizon"] != 20 or row["strategy_version"] != VERSION or COST_BPS != 15
                or CASES.get(row["snapshot_id"]) != (side, a, b)
                or (row["scheduled_entry_date"], row["scheduled_exit_date"]) != (a, b)
                or prior != dict(code="US.BKH", status="missing_exit", entry_price=ANCHORS[a][0], return_pct=None)):
            return None
        # The core calculation reads the session, open and volume only.
        opens = [[d,prices[d][0],None,None,None,prices[d][1]] for d in (a,b)]
        fill = evaluate_holding(opens, a, b, cost_bps=COST_BPS)
        if fill["status"] != "matured":
            return None
        evidence = dict(symbol="US.HZN", basis="single_adjusted_series",
                        original_entry_price=prior["entry_price"], filing=FILING, dividend=DIVIDEND,
                        independent=HISTORY, provider=CHART)
        if proof is not None:
            evidence.update(proof)
        return dict(code="US.BKH", **fill, price_evidence=evidence)

    return resolve


EVIDENCE = "91a975683af5b4946cef1fcd670bc41c86fbf49fe3117849339e641d5f069838"


def for_unresolved(old, now, *, path=None):
    """Fixed public data, verified once. A failed check leaves the five exits missing."""
    import json
    from pathlib import Path
    from screener.research_lab import digest
    from screener.tracking import instant
    if not any(row["snapshot_id"] in CASES and row["strategy_id"]=="momentum_breakout"
               and row["horizon"]==20 and any(h["code"]=="US.BKH" and h["status"]=="missing_exit"
               for basket in row["baskets"].values() for h in basket["holdings"])
               for row in old["evaluations"]):
        return None
    try:
        proof = json.loads((path or Path(__file__).with_name("bkh_hzn_evidence.json")).read_text("utf-8"))
        _require(digest(proof)==EVIDENCE and instant(proof["observed"]) <= now)
        _require((proof["source"],proof["filing"],proof["dividend"],proof["independent"]) ==
                 (CHART,FILING,DIVIDEND,HISTORY))
        prices = {}
        for d,raw,adjusted,volume in proof["openings"]:
            factor = (1 - .703 / 85.42) if d < 20261117 else 1
            _require(raw == ANCHORS[d][0] and abs(raw*factor-adjusted)<.001 and volume>0)
            prices[d] = (adjusted,volume)
        _require(set(prices)=={d for _,a,b in CASES.values() for d in (a,b)})
        return resolver(prices, proof=dict(checked_at=proof["observed"],series_hash=proof["series"]))
    except (OSError, TypeError, KeyError, ValueError, OverflowError):
        print("::warning::Unverified HZN evidence. Old BKH exits remain unresolved.")
        return None
