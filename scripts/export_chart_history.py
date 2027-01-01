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
from scripts.site_atomic import write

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


def forward_positions(report, tracked):
    """Current and planned trades only. A daily candidate is not necessarily held."""
    return {
        leg["code"]
        for book in report["accounts"].values()
        for period in book["periods"]
        if period["state"] in ("planned", "holding", "missing") and period["exit"] > report["through"]
        for side in ("portfolio", "original")
        for leg in period[side]["legs"]
        if leg["code"] != "US.SPY" and leg["code"] in tracked and leg["code"].startswith("US.")
        and CODE.fullmatch(leg["code"])
    }


def cache_forward_charts(archive, report, tracked, charts):
    """Reuse the same closed bars after the ledger is sealed, saving the site's fetch budget."""
    now = datetime.fromisoformat(report["generated_at"])
    saved = 0
    for code in sorted(forward_positions(report, tracked)):
        fresh, bad = display_bars(charts.get(code, []), "US", now)
        if bad or len(fresh) < 10 or fresh[-1][0] != report["through"] or detect_split_jumps(fresh):
            continue
        file = archive / "chart_prices" / f"{code}.json"
        if file.is_symlink():
            continue
        if file.is_file():
            old = json.loads(file.read_text(encoding="utf-8"))
            if old.get("code") != code or (old["bars"] and old["bars"][-1][0] >= fresh[-1][0]):
                continue
        write(file, {"code": code, "bars": fresh[-260:]},root=archive)
        saved += 1
    return saved


def chart_attempts(file, tracked, now):
    """Disposable chart rotation state, separate from settlement fetches and all public files."""
    if file.is_symlink() or file.parent.is_symlink():
        raise ValueError("Unexpected chart rotation link")
    if not file.is_file():
        return {}
    try:
        raw = json.loads(file.read_text(encoding="utf-8-sig"))
    except ValueError:
        return {}
    result = {}
    if isinstance(raw, dict):
        for code, stamp in raw.items():
            if code not in tracked or not isinstance(stamp, str):
                continue
            try:
                value = datetime.fromisoformat(stamp)
                if value.tzinfo and value <= now:
                    result[code] = value.astimezone(timezone.utc).isoformat()
            except (ValueError, OverflowError):
                continue
    return result


def chart_queue(needed, background, forward, priority, attempts, limit):
    """Rotate failed fetches within tiers and reserve some capacity for old charts.

    Input lists are ordered and disjoint. The daily job uses 20 slots. Up to 16
    serve urgent charts first, then three give older gaps a chance, and one can
    revisit stale charts outside current positions. Spare slots flow back.
    """
    if not limit:
        return []
    order = {code: i for i, code in enumerate(attempts)}

    def age(code):
        return attempts.get(code, ""), order.get(code, -1)

    reserve = max(1, limit // 5) if limit > 1 else 0
    urgent = sorted(needed, key=lambda c: (c not in forward, c not in priority, age(c)))
    active = urgent[:limit-reserve]
    gaps = sorted(urgent[len(active):], key=age)
    stale = sorted(background, key=age)
    count = limit - len(active)
    # A gap is more urgent than a stale chart. A single-slot budget keeps the
    # existing current-position preference, as in manual repair and CI tests.
    slots = count - int(bool(stale) and reserve >= 2)
    other = gaps[:slots]
    stale_slots = count-len(other)
    if stale_slots:
        other[1:1] = stale[:stale_slots]
    # Let a slow provider reach a rotation slot before the end of the step.
    for i, code in enumerate(other):
        active.insert(1+5*i, code)
    return active


def reuse_study_charts(data_dir, archive, tracking, now, series, sources, jumps, lagging):
    """Borrow entire verified tapes for display only. Never feed them back to settlement."""
    from screener.daily_bars import detect_single_day_spikes
    from screener.factor_research import digest, read_sealed
    from scripts.site_events import EVENTS

    folder = archive / "long_study"
    definition, report = folder / "definition.json", data_dir / "long_research.json"
    prices = folder / "prices"
    invalid = (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError)
    try:
        if (any(path.is_symlink() for path in (archive, folder, definition, prices, report))
                or not report.is_file() or not definition.is_file() or not prices.is_dir()):
            return 0
        study = read_sealed(definition)
        if digest(study) != json.loads(report.read_text(encoding="utf-8-sig"))["definition_hash"]:
            return 0
        members = {(market, item["code"]): item["name"]
                   for market, pool in study["members"].items() for item in pool}
        through = tracking.get("settled_through", {})
        dates = {m: sorted(day for day, close in session_closes(m).items()
                           if close <= now and day <= through.get(m, 0))[-260:]
                 for m in ("HK", "US")}
    except invalid:
        return 0
    count = 0
    for code, (current, _) in series.items():
        market = code[:2]
        name = members.get((market, code))
        last = through.get(market)
        expected = dates[market]
        if (code in EVENTS or not name or name != tracking["securities"][code].get("name")
                or len(expected) != 260 or expected[-1] != last or (current and current[-1][0] >= last)):
            continue
        try:
            file = prices / f"{code}.json"
            if file.is_symlink() or not file.is_file():
                continue
            node = json.loads(file.read_text(encoding="utf-8-sig"))
            if node.get("code", code) != code:
                continue
            # Mixed-provider history is never a valid substitute for a single response.
            raw = node["bars"] if node.get("single_source") is True else node["settlement_bars"]
            bars, bad = display_bars(raw, market, now)
            bars = bars[-260:]
            if (bad or [row[0] for row in bars] != expected or bars[-1][5] <= 0
                    or detect_split_jumps(bars) or detect_single_day_spikes(bars)):
                continue
        except invalid:
            continue
        series[code] = bars, 0
        sources[code] = "chart_history"
        jumps[code] = []
        lagging.discard(code)
        count += 1
    return count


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
    published = tuple(published)
    last_publication = {}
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
            if directory == published[0]:
                last_publication[code] = node
            if (node.get("code") != code or node.get("schema_version") != 1 or
                    node.get("price_basis") != "source_adjusted" or not node.get("bars")):
                continue
            fresh, bad = display_bars(node["bars"], market, now)
            if (bad or not fresh or node.get("as_of") != fresh[-1][0] or detect_split_jumps(fresh)
                    or (available and available[-1][0] >= fresh[-1][0])):
                continue
            available, rejected, gaps = fresh, 0, []
            sources[code] = "chart_history"
            write(file, {"code": code, "bars": available},root=cache_dir.parent)
        series[code] = available, rejected
        jumps[code] = gaps
    reused = reuse_study_charts(data_dir, cache_dir.parent, tracking, now, series, sources, jumps, lagging_repairs)
    if reused:
        print("Reused long study charts:", reused)
    fetched = 0
    if fetch_missing:
        path = data_dir / "oversold_forward.json"
        forward = set()
        if path.is_file() and not path.is_symlink():
            forward = forward_positions(json.loads(path.read_text(encoding="utf-8-sig")), tracking["securities"])
        expected = {market: max((day for day, close in session_closes(market).items() if close <= now), default=0) for market in ("US", "HK")}
        latest = {}
        for row in tracking.get("evaluations", []):
            if row["horizon"] == 5:
                key = (row["strategy_id"], row["market"])
                if key not in latest or (row.get("scheduled_entry_date") or 0) >= (latest[key].get("scheduled_entry_date") or 0):
                    latest[key] = row
        priority = {h["code"] for row in latest.values() for h in row["baskets"]["selected"]["holdings"]}
        priority.update(forward)
        rotation = cache_dir.parent / "chart_rotation" / "fetch_attempts.json"
        attempts = chart_attempts(rotation, tracking["securities"], now) if max_fetch else {}
        needed, background = [], []
        from scripts.site_events import EVENTS
        for code in tracking["securities"]:
            market = code.split(".")[0]
            # A post-termination print or a reused ticker must not revive an
            # old issuer's chart. Retain the existing series for inspection.
            event = EVENTS.get(code)
            if (event and event[0] == tracking["securities"][code].get("name")
                    and event[1] <= expected[market]):
                continue
            available, _ = series[code]
            if (jumps[code] or not available or code in lagging_repairs or
                    (code in priority and available[-1][0] < expected[market])):
                needed.append(code)
            elif available[-1][0] < expected[market]:
                background.append(code)
        needed.sort(key=lambda c: (tracking["securities"][c].get("last_seen", ""), c), reverse=True)
        # Revisit the oldest displayed positions first, even after a change of screening pool.
        needed.sort(key=lambda c: (c not in forward, not jumps[c], c not in priority,
                                   series[c][0][-1][0] if c in forward and series[c][0] else 0))
        background.sort(key=lambda c: (series[c][0][-1][0], c))
        urgent = priority | {c for c in needed if jumps[c]}
        queue = chart_queue(needed, background, forward, urgent, attempts, max_fetch)
        # Leave time for export and the no-fetch fallback within the four-minute step.
        until = time.monotonic() + 155
        if fetcher is None:
            from screener.history_fetch import hk_bars, us_bars
            repairs = set(queue) & forward
            charts = {}
            if repairs:
                # A settlement-only run before entry has no marks yet. Use the same verified
                # adjusted-price adapter as the ledger. Do not feed these bars back to it.
                from scripts.oversold_inputs import Quotes
                try:
                    quotes = Quotes(expected["US"], seconds=45)
                    quotes.load({code: {expected["US"]} for code in sorted(repairs)})
                    charts = quotes.charts
                except Exception as exc:
                    print("Optional chart feed unavailable:", type(exc).__name__)

            def fetcher(code):
                if code in repairs:
                    bars = charts.get(code, [])
                    if len(bars) >= 10 and not detect_split_jumps(bars):
                        return bars
                provider = hk_bars if code.startswith("HK.") else us_bars
                return provider(code, deadline=min(until, time.monotonic()+10))
        attempted = False
        for code in queue:
            if time.monotonic() >= until:
                break
            attempted = True
            attempts.pop(code, None)
            attempts[code] = now.astimezone(timezone.utc).isoformat()
            try:
                raw = fetcher(code) or []
                fresh, rejected = display_bars(raw, code.split(".")[0], now)
                old, _ = series[code]
                if improves_series(old, jumps[code], fresh):
                    # Cache only the validated, closed candles that passed the split check.
                    write(chart_cache / f"{code}.json", {"code": code, "bars": fresh},root=cache_dir.parent)
                    series[code] = fresh, rejected
                    sources[code] = "chart_history"
                    fetched += 1
            except Exception as exc:
                print(f"Chart fetch unavailable: {code} ({type(exc).__name__})")
            time.sleep(.1)
        if attempted:
            write(rotation, attempts,root=cache_dir.parent)
        lagging = sorted(c for c in forward if not series[c][0] or series[c][0][-1][0] < expected["US"])
        if lagging:
            print("::warning::Forward charts pending (display only):", ", ".join(lagging))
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
        # Preserve the file's generation time only when its rendering, source,
        # dates, counts and prices are identical to the main publication.
        old = last_publication.get(code)
        if old and isinstance(old.get("generated_at"),str):
            try:
                stamp = datetime.fromisoformat(old["generated_at"])
                if (stamp.tzinfo and stamp<=now and
                        (not bars or session_closes(code[:2])[bars[-1][0]] <= stamp)
                        and old == dict(payload,generated_at=old["generated_at"])):
                    payload["generated_at"] = old["generated_at"]
            except (ValueError,OverflowError,TypeError,KeyError):
                pass
        target = out / f"{code}.json"
        write(target,payload,root=data_dir,compact=True)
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
