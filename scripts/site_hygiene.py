"""Describe only the three public daily series files used by this settlement.

A rerun may keep a previous stock pool or index. Its dates remain those of the
actual bars, never those of the newer tracking report or of a local checkout.
"""
from datetime import date
import json
from pathlib import Path

from scripts.audit_history_hygiene import audit


def _last(row):
    try:
        stamp = row["bars"][-1][0]
        return stamp if type(stamp) is int and date.fromisoformat(str(stamp)) else None
    except (TypeError, ValueError, IndexError, KeyError):
        return None


def _load(path, key, default):
    try:
        result = json.loads(path.read_bytes())[key]
        return result if isinstance(result,type(default)) else default
    except (OSError,ValueError,TypeError,KeyError):
        return default


def snapshot(history, through):
    """Small, reproducible public fields. Never include paths or provider errors."""
    history = Path(history)
    report = audit(history)
    indexes = _load(history/"index.json","indexes",{})
    markets = {}
    for market, index in (("HK","HSI"),("US","SPX")):
        stocks = _load(history/(market.lower()+".json"),"stocks",[])
        last = [_last(row) for row in stocks]
        markets[market] = dict(expected=through[market], stocks=len(stocks),
                               current=last.count(through[market]),
                               last=max((x for x in last if x),default=None),
                               index=_last(indexes.get(index)))
    return dict(version=1, status=report["status"], markets=markets, **report["summary"],
                sha256=report["sha256"], input_errors=report["input_errors"])


def verify(data, tracking):
    """Check on the assembled bundle. Old read-only releases may have no receipt."""
    refresh = tracking.get("history_refresh",{})
    if "hygiene" not in refresh:
        return
    expected = snapshot(Path(data)/"history", tracking["settled_through"])
    def canonical(value):
        return json.dumps(value, allow_nan=False, sort_keys=True, separators=(",",":"))
    if canonical(expected)!=canonical(refresh["hygiene"]):
        raise ValueError("History audit differs from public daily series")


def record(history, result):
    status = snapshot(history, result["settled_through"])
    result["history_refresh"]["hygiene"] = status
    if status["status"]!="available" or status["violations"] or status["split_jumps"] or status["single_day_spikes"]:
        print("::warning::Review public daily series before using the history pool.")
    for market, info in status["markets"].items():
        if info["index"]!=info["expected"] or info["last"]!=info["expected"]:
            print(f"::warning::{market} daily history or index is behind settlement. Check the operations panel.")
    print("Public history audit",status["series"],"series",status["bars"],"bars",status["markets"])
