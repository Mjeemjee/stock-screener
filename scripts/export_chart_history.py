"""Export display-only, per-security OHLCV from the tracking price sources.

Optional free-data fetching writes a separate chart cache; no ranking, evaluation
or frozen archive mutation. Kept outside screener/
so a presentation change does not alter the strategy version hash.
"""
import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import time

from screener.daily_bars import detect_split_jumps
from screener.risk import completed_bars, load_histories, session_closes
from screener.tracking import write_json

ROOT = Path(__file__).resolve().parents[1]
CODE = re.compile(r"(?:HK\.[0-9]{5}|US\.[A-Z0-9][A-Z0-9.\-]{0,29})\Z")


def display_bars(raw, market, now):
    """Reject individual bad candles without inventing missing OHLC values."""
    clean, rejected = [], 0
    for row in raw:
        if (not isinstance(row, list) or len(row) < 6 or
                not all(type(v) in (int, float) and math.isfinite(v) for v in row[:6])):
            rejected += 1
            continue
        day, o, high, low, close, volume = row[:6]
        try:
            datetime.strptime(str(day), "%Y%m%d")
            valid = type(day) is int and min(o, high, low, close) > 0 and high >= max(o, close) and low <= min(o, close) and volume >= 0
        except ValueError:
            valid = False
        if valid:
            clean.append(row[:6])
        else:
            rejected += 1
    if any(b[0] <= a[0] for a, b in zip(clean, clean[1:])):
        return [], len(raw)
    return completed_bars(clean, market, now), rejected


def improves_series(old, old_gaps, fresh):
    """Never move the latest completed session backwards or add a split to clean data."""
    if not fresh or (old and fresh[-1][0] < old[-1][0]):
        return False
    new_gaps = detect_split_jumps(fresh)
    if old_gaps:
        return len(new_gaps) < len(old_gaps)
    return not new_gaps and (not old or fresh[-1][0] > old[-1][0])


def export(data_dir, cache_dir, *, as_of=None, limit=260, fetch_missing=False, max_fetch=4, fetcher=None, published=()):
    if not 1 <= limit <= 260 or not 0 <= max_fetch <= 20:
        raise ValueError("Chart export requires 1..260 bars and 0..20 fetches")
    data_dir, cache_dir = Path(data_dir), Path(cache_dir)
    now = as_of or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("Explicit timezone required")
    tracking = json.loads((data_dir / "tracking.json").read_text(encoding="utf-8-sig"))
    stocks, _ = load_histories(data_dir / "history")
    # Same whole-series preference as tracking.update_tracking. Never splice
    # differently adjusted price series, even when that would fill a gap.
    for file in sorted(cache_dir.glob("*.json")):
        node = json.loads(file.read_text(encoding="utf-8"))
        current = stocks.get(node["code"], [])
        if node["bars"] and (not current or int(node["bars"][-1][0]) > int(current[-1][0])):
            stocks[node["code"]] = node["bars"]
    # Separate display cache: these prices must never feed ranking or evaluation.
    chart_cache = cache_dir.parent / "chart_prices"
    sources, series, jumps = {}, {}, {}
    lagging_repairs = set()
    for code in tracking["securities"]:
        if not CODE.fullmatch(code):
            raise ValueError(f"Invalid public security code: {code}")
        market = code.split(".")[0]
        available, rejected = display_bars(stocks.get(code, []), market, now)
        gaps = detect_split_jumps(available)
        file = chart_cache / f"{code}.json"
        if file.is_file():
            node = json.loads(file.read_text(encoding="utf-8"))
            if node.get("code") == code:
                extra, bad = display_bars(node["bars"], market, now)
                extra_gaps = detect_split_jumps(extra)
                # Keep a repaired series across exports, including equal end dates.
                if extra and (not available or len(extra_gaps) < len(gaps) or
                              (extra[-1][0] > available[-1][0] and set(extra_gaps) <= set(gaps))):
                    if available and extra[-1][0] < available[-1][0]:
                        lagging_repairs.add(code)
                    available, rejected, gaps = extra, bad, extra_gaps
                    sources[code] = "chart_history"
        # A change of liquidity pool can drop a ticker from the market file.
        # Recover only whole, clean public series. Never copy them into settlement prices.
        for directory in published:
            old = Path(directory) / f"{code}.json"
            if not old.is_file() or old.is_symlink():
                continue
            node = json.loads(old.read_text(encoding="utf-8"))
            if (node.get("code") != code or node.get("schema_version") != 1 or
                    node.get("price_basis") != "source_adjusted" or not node.get("bars")):
                continue
            fresh, bad = display_bars(node["bars"], market, now)
            if (bad or not fresh or node.get("as_of") != fresh[-1][0] or detect_split_jumps(fresh)
                    or (available and available[-1][0] >= fresh[-1][0])):
                continue
            available, rejected, gaps = fresh, 0, []
            sources[code] = "chart_history"
            write_json(file, {"code": code, "bars": available})
        series[code] = available, rejected
        jumps[code] = gaps
    fetched = 0
    if fetch_missing:
        if fetcher is None:
            from screener.history_fetch import hk_bars, us_bars
            fetcher = lambda code: (hk_bars if code.startswith("HK.") else us_bars)(code)
        latest = {}
        for row in tracking.get("evaluations", []):
            if row["horizon"] == 5:
                key = (row["strategy_id"], row["market"])
                if key not in latest or (row.get("scheduled_entry_date") or 0) >= (latest[key].get("scheduled_entry_date") or 0):
                    latest[key] = row
        priority = {h["code"] for row in latest.values() for h in row["baskets"]["selected"]["holdings"]}
        expected = {market: max((day for day, close in session_closes(market).items() if close <= now), default=0) for market in ("US", "HK")}
        needed = []
        for code in tracking["securities"]:
            market = code.split(".")[0]
            available, _ = series[code]
            if (jumps[code] or not available or code in lagging_repairs or
                    (code in priority and available[-1][0] < expected[market])):
                needed.append(code)
        needed.sort(key=lambda c: (tracking["securities"][c].get("last_seen", ""), c), reverse=True)
        needed.sort(key=lambda c: (not jumps[c], c not in priority))
        for code in needed[:max_fetch]:
            try:
                raw = fetcher(code) or []
                fresh, rejected = display_bars(raw, code.split(".")[0], now)
                old, _ = series[code]
                if improves_series(old, jumps[code], fresh):
                    # Cache only the validated, closed candles that passed the split check.
                    write_json(chart_cache / f"{code}.json", {"code": code, "bars": fresh})
                    series[code] = fresh, rejected
                    sources[code] = "chart_history"
                    fetched += 1
            except Exception as exc:
                print(f"Chart fetch unavailable: {code} ({type(exc).__name__})")
            time.sleep(.1)
    out = data_dir / "candles"
    out.mkdir(parents=True, exist_ok=True)
    counts = {"securities": 0, "available": 0, "unavailable": 0}
    for code in sorted(tracking["securities"]):
        if not CODE.fullmatch(code):
            raise ValueError(f"Invalid public security code: {code}")
        bars, rejected = series[code]
        bars = bars[-limit:]
        payload = {
            "schema_version": 1, "code": code, "generated_at": now.isoformat(timespec="seconds"),
            "as_of": int(bars[-1][0]) if bars else None,
            "price_basis": "source_adjusted", "volume_unit": "source_units",
            "source": sources.get(code, "tracking_history"), "status": "available" if bars else "unavailable",
            "rejected_rows": rejected,
            "bars": bars,
        }
        target = out / f"{code}.json"
        temporary = target.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
        temporary.replace(target)
        counts["securities"] += 1
        counts[payload["status"]] += 1
    # Only clean files managed by this exporter. Arbitrary files remain for the
    # public verifier to reject, rather than being silently copied or removed.
    for file in out.glob("*.json"):
        if CODE.fullmatch(file.stem) and file.stem not in tracking["securities"]:
            file.unlink()
    return {**counts, "fetched": fetched}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "portfolio-board/public/data")
    parser.add_argument("--cache-dir", type=Path, default=ROOT / "data/screening_archive/prices")
    parser.add_argument("--fetch-missing", action="store_true", help="Free data; separate display cache only")
    parser.add_argument("--published", type=Path, action="append", default=[], help="Previous public candle folder for display only")
    parser.add_argument("--max-fetch", type=int, default=4)
    args = parser.parse_args()
    print("Display-only candles:", export(args.data_dir, args.cache_dir, fetch_missing=args.fetch_missing,
                                        max_fetch=args.max_fetch, published=args.published))
