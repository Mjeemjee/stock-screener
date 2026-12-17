"""Settle the website's frozen portfolios independently of research and AI jobs."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import time
from zoneinfo import ZoneInfo

from screener import history_fetch
from screener.common import finalize_results
from screener.daily_bars import merge_latest, missing_opens, price_rows
from screener.risk import completed_bars, load_histories, risk_metrics, session_closes, ZONES
from screener.tracking import (ARCHIVE_DIR, COST_BPS, HORIZONS, TOP_N, TRACKING_OUT,
                               evaluate_record, instant, read_archives, summarize, write_json)
from scripts.verify_tracking_delivery import verify_tracking, verify_delivery

PREVIOUS = Path(".published/data")
DATA = TRACKING_OUT.parent
REPORTS = ("lab.json", "research.json", "long_research.json")


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def restore(source, archive=ARCHIVE_DIR, previous=PREVIOUS, data=DATA):
    """Validate every public snapshot before accepting any backup. Carry studies byte-for-byte."""
    old = load(previous / "tracking.json")
    records = read_archives(source)
    if not records or not old["archives"]:
        raise ValueError("Empty archive")
    by_id = {r["id"]: r for r in records}
    if len(by_id) != len(records):
        raise ValueError("Duplicate archive ID")
    public = []
    for item in old["archives"]:
        r = by_id.get(item["id"])
        if not r or any(r[k] != item[k] for k in ("frozen_at", "strategy_version", "provenance")):
            raise ValueError("Missing or changed published snapshot " + item["id"])
        public.append(r)
    verify_tracking(public, old)
    for seed in read_archives(archive):
        if by_id.get(seed["id"]) != seed:
            raise ValueError("Seed conflict " + seed["id"])
    for path in source.rglob("*"):
        if path.is_symlink() or (path.is_file() and path.suffix != ".json"):
            raise ValueError("Unexpected backup content")
    for name in REPORTS:
        if not isinstance(load(previous / name), dict):
            raise ValueError("Invalid published report " + name)
    for path in source.rglob("*.json"):
        target = archive / path.relative_to(source)
        if target.exists() and target.parent == archive / "snapshots":
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    data.mkdir(parents=True, exist_ok=True)
    for name in REPORTS:
        shutil.copyfile(previous / name, data / name)
    shutil.copytree(previous / "history", data / "history", dirs_exist_ok=True)
    print("Restored", len(records), "archives including", len(public), "published snapshots")


def key(row):
    return tuple(row[k] for k in ("snapshot_id", "market", "strategy_id", "horizon"))


def evaluate_site(record, stocks, indexes, through):
    # Never let a vendor stamp at the opening count as a pre-open decision.
    # The source archive and its actual frozen_at stay immutable. Older calendars stay fixed.
    frozen = instant(record["frozen_at"])
    if frozen < datetime(2026, 12, 17, tzinfo=timezone.utc):
        return evaluate_record(record, stocks, indexes, as_of=through)
    clocks = {m: frozen for m in ZONES}
    for strategy in record["payload"]["strategies"]:
        for hit in strategy["hits"]:
            market = hit["code"].split(".")[0]
            if market not in clocks or not hit.get("quote_time"):
                continue
            try:
                stamp = datetime.fromisoformat(str(hit["quote_time"]).replace("/", "-"))
            except ValueError:
                continue
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=ZoneInfo(ZONES[market]))
            clocks[market] = max(clocks[market], stamp.astimezone(timezone.utc))
    rows = []
    for market, cutoff in clocks.items():
        view = {**record, "frozen_at": cutoff.isoformat()}
        for row in evaluate_record(view, stocks, indexes, as_of=through):
            if row["market"] == market:
                if cutoff > frozen:
                    row["quote_cutoff"] = cutoff.isoformat()
                rows.append(row)
    return rows


def fixed_results(rows, old):
    # A previously reported exit cannot be revised by a later adjustment or provider outage.
    known = {key(r): r for r in old["evaluations"] if r["exit_date"]}
    for row in rows:
        before = known.get(key(row))
        if not before:
            continue
        if any(before[k] != row[k] for k in ("entry_date", "exit_date", "strategy_version")):
            raise ValueError("Settlement date/version drift")
        if before["benchmark_pct"] is not None:
            row["benchmark_pct"] = before["benchmark_pct"]
        for name, basket in row["baskets"].items():
            prior = before["baskets"][name]["holdings"]
            if [h["code"] for h in prior] != [h["code"] for h in basket["holdings"]]:
                raise ValueError("Frozen holdings changed")
            for i, h in enumerate(prior):
                if h["return_pct"] is not None:
                    basket["holdings"][i] = h
            values = [h["return_pct"] for h in basket["holdings"] if h["return_pct"] is not None]
            basket["known_count"] = len(values)
            basket["complete"] = len(values) == basket["count"]
            basket["return_pct"] = round(sum(values)/len(values), 6) if basket["complete"] else None
    return rows


def required_prices(rows, stocks):
    needs = defaultdict(dict)
    lookup = {}
    for row in rows:
        if not row["prospective"] or not row["entry_date"]:
            continue
        for basket in row["baskets"].values():
            for h in basket["holdings"]:
                if h["status"] not in ("missing_entry", "missing_exit"):
                    continue
                code = h["code"]
                if code not in lookup:
                    lookup[code] = price_rows(stocks.get(code, []))
                for day, traded in missing_opens(lookup[code], row["entry_date"], row["exit_date"]).items():
                    needs[code][day] = traded or needs[code].get(day, False)
    return needs


def refresh(needs, stocks, archive, now, fetch, limit):
    attempts_file = archive / "fetch_attempts.json"
    attempts = load(attempts_file) if attempts_file.exists() else {}
    queue = sorted(needs, key=lambda c: (not any(needs[c].values()), attempts.get(c, ""), c))[:limit]

    def download(code):
        try:
            bars = fetch(code, required=needs[code], deadline=time.monotonic()+55)
            return merge_latest(stocks.get(code, []), bars) if bars else None
        except Exception as exc:
            print("Price unavailable", code, type(exc).__name__)
            return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        for code, bars in zip(queue, pool.map(download, queue)):
            attempts[code] = now.isoformat()
            if bars:
                stocks[code] = bars
                filename = hashlib.sha256(code.encode()).hexdigest()[:20] + ".json"
                write_json(archive / "prices" / filename, {"code": code, "bars": bars})
    write_json(attempts_file, attempts)
    return queue


def fetch_bars(code, **kwargs):
    fn = history_fetch.us_bars if code.startswith("US.") else history_fetch.hk_bars
    return fn(code, **kwargs)


def update_indexes(history, indexes, now):
    path = history / "index.json"
    payload = load(path)
    changed = False
    for market, symbol in (("US", "SPX"), ("HK", "HSI")):
        last = max(day for day, close in session_closes(market).items() if close <= now)
        bars = indexes.get(symbol, [])
        if not bars or bars[-1][0] < last:
            fresh = history_fetch.fetch_index_bars(symbol)
            if not fresh or fresh[-1][0] < last:
                fresh = history_fetch.fetch_yahoo_kline(history_fetch.YAHOO_INDEX[symbol]) or fresh
            indexes[symbol] = merge_latest(bars, fresh) or []
            if not indexes[symbol] or indexes[symbol][-1][0] < last:
                print(f"::warning::{symbol} missing latest completed session {last}")
            payload["indexes"].setdefault(symbol, {"name": symbol})["bars"] = indexes[symbol]
            changed = True
    if changed:
        payload["generated_at"] = now.strftime("%Y-%m-%d %H:%M:%S")
        write_json(path, payload)


def settle(archive=ARCHIVE_DIR, previous=PREVIOUS, data=DATA, *, new_scan=False,
           now=None, fetch=fetch_bars, limit=180):
    now = now or datetime.now(timezone.utc)
    old = load(previous / "tracking.json")
    if now < instant(old["generated_at"]):
        raise ValueError("Clock precedes last publication")
    records = read_archives(archive)
    latest = [r for r in records if r["provenance"] == "prospective"][-1]
    if new_scan and latest["id"] in {r["id"] for r in old["archives"]}:
        raise ValueError("No fresh snapshot after scan")
    current = deepcopy(latest["payload"])
    current.update(archive_id=latest["id"], strategy_version=latest["strategy_version"])
    finalize_results(current["strategies"], limit=50)
    write_json(data / "screener_results.json", current)
    history = data / "history"
    stocks, indexes = load_histories(history)
    update_indexes(history, indexes, now)
    for path in sorted((archive / "prices").glob("*.json")):
        node = load(path)
        code = node["code"]
        stocks[code] = merge_latest(stocks.get(code, []), node["bars"])

    closed = {m:max((c, d) for d,c in session_closes(m).items() if c<=now) for m in ("US","HK")}
    # XHKG and XNYS regular sessions do not overlap. Suppress provisional intraday OHLC.
    through = max(c for c,d in closed.values())
    def evaluate():
        rows = [row for r in records for row in evaluate_site(r, stocks, indexes, through)]
        return fixed_results(rows, old)

    rows = evaluate()
    needs = required_prices(rows, stocks)
    queue = refresh(needs, stocks, archive, now, fetch, limit)
    if queue:
        rows = evaluate()
    remaining = required_prices(rows, stocks)
    failed = sorted(set(queue).intersection(remaining))
    securities, appearances = {}, defaultdict(list)
    for r in records:
        for strategy in r["payload"]["strategies"]:
            for hit in strategy["hits"]:
                code = hit["code"]
                securities[code] = {**hit, "last_seen": r["payload"]["generated_at"]}
                appearances[code].append(dict(snapshot_id=r["id"], generated_at=r["payload"]["generated_at"],
                    strategy_name=strategy["meta"]["name"], provenance=r["provenance"],
                    **{k: hit.get(k) for k in ("original_market_rank", "selection_market_rank", "factor_score")}))
    for code, security in securities.items():
        bars, market = stocks.get(code, []), code.split(".")[0]
        for field in ("risk_as_of", "volatility_20d_pct", "drawdown_120d_pct", "median_turnover_20d", "risk_window_sessions"):
            security.pop(field, None)
        security.update(risk_metrics(bars, market, now))
        security["history"] = [[bar[0], bar[4]] for bar in completed_bars(bars, market, now)[-120:]]
    protocol = old["protocol"]
    if (protocol["top_n"], protocol["horizons"], protocol["cost_bps_per_side"]) != (TOP_N, list(HORIZONS), COST_BPS):
        raise ValueError("Tracking protocol changed")
    result = dict(schema_version=1, generated_at=now.isoformat(timespec="seconds"), protocol=protocol,
        settled_through={m: d for m,(c,d) in closed.items()},
        archives=[dict(id=r["id"], generated_at=r["payload"]["generated_at"], frozen_at=r["frozen_at"],
            provenance=r["provenance"], strategy_version=r["strategy_version"], complete_candidates=r["complete_candidates"],
            candidate_count=sum(len(s["hits"]) for s in r["payload"]["strategies"])) for r in records],
        summary=summarize(rows, records), evaluations=rows, securities=securities,
        appearances={code: items[-100:] for code, items in appearances.items()},
        history_refresh=dict(needed=len(needs), fetched=len(queue)-len(failed), failed=failed,
                             budget_excluded=len(needs)-len(queue)))
    write_json(data / "tracking.json", result)
    verify_delivery(data, archive)
    for name in REPORTS:
        if (data / name).read_bytes() != (previous / name).read_bytes():
            raise ValueError("Public research changed in daily workflow")
    print("Settlement", result["generated_at"], len(records), "archives", len(rows), "evaluations",
          result["history_refresh"])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--restore", type=Path)
    mode.add_argument("--new-scan", action="store_true")
    args = parser.parse_args()
    if args.restore:
        restore(args.restore)
    else:
        settle(new_scan=args.new_scan)
