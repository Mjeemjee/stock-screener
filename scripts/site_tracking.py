"""Settle the website's frozen portfolios independently of research and AI jobs."""
import argparse
from collections import defaultdict, deque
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
from screener.daily_bars import merge_latest, price_rows
from screener.risk import completed_bars, load_histories, risk_metrics, session_closes, ZONES
from screener.tracking import (ARCHIVE_DIR, COST_BPS, HORIZONS, TOP_N, TRACKING_OUT,
                               evaluate_record, instant, read_archives, summarize, write_json)
from scripts.verify_tracking_delivery import verify_tracking, verify_delivery
from scripts.site_events import issuer_rules, protect, annotate
from scripts import site_pairs, site_seal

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
    verify_tracking(public, old, restoring=True)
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
    if (previous / "evolution.json").is_file():
        shutil.copyfile(previous / "evolution.json", data / "evolution.json")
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


def required_prices(rows, stocks, rules=None, *, windows=None):
    # Do not infer completeness from the merged chart, which may combine vendors.
    return site_pairs.required(rows, rules or {}, windows)


def closed_only(bars, market, now):
    # Some providers stamp a partial candle with today's date and yesterday's open.
    # Discard it before caching. A later run must request the final candle again.
    closes = session_closes(market)
    return [b for b in bars if b[0] in closes and closes[b[0]] <= now]


def check_pool(history, previous, market, now):
    path = history / (market.lower() + ".json")
    prior = previous / "history" / path.name
    if not path.exists() and not prior.exists():
        return
    def trimmed(file):
        pool = load(file)
        for stock in pool["stocks"]:
            stock["bars"] = closed_only(stock["bars"], market, now)
        pool["stocks"] = [s for s in pool["stocks"] if s["bars"]]
        pool["stock_count"] = len(pool["stocks"])
        return pool
    def latest(pool):
        return max((s["bars"][-1][0] for s in pool["stocks"]), default=0)
    prior_pool = trimmed(prior) if prior.is_file() else {"stocks": []}
    try:
        pool = trimmed(path)
        if not latest(pool) or latest(pool) < latest(prior_pool):
            raise ValueError("Empty or stale history")
    except (KeyError, TypeError, ValueError, OSError, IndexError):
        if not latest(prior_pool):
            raise
        print(f"::warning::{market} retaining previous market pool")
        pool = prior_pool
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(pool,ensure_ascii=False,allow_nan=False,separators=(",",":")),encoding="utf-8")
    temporary.replace(path)


def price_queue(needs, attempts, limit):
    """Fair turns by actual attempt time. Never trade a missing quote for a later price."""
    if type(limit) is not int or limit < 0:
        raise ValueError("Invalid price request limit")
    if not needs or not limit:
        return []
    # Preserve order even on a repeated invocation with the same timestamp.
    order = {code: (instant(stamp), i) for i, (code, stamp) in enumerate(attempts.items())
             if code in needs}
    first = (datetime.min.replace(tzinfo=timezone.utc), -1)

    def sequence(codes):
        # Unseen requests take the next opportunity. Reserve every fourth slot
        # for retries, so a continuous supply of new names cannot evict them.
        fresh = deque(sorted((c for c in codes if c not in order),
                             key=lambda c: (-max(needs[c], default=0), c)))
        retries = deque(sorted((c for c in codes if c in order), key=order.get))
        turns = deque()
        while fresh or retries:
            retry = retries and (not fresh or len(turns) % 4 == 3)
            turns.append((retries if retry else fresh).popleft())
        return turns

    sides = {True: [], False: []}
    for code, dates in needs.items():
        sides[any(dates.values())].append(code)
    exits, entries = sequence(sides[True]), sequence(sides[False])
    if limit == 1 and exits and entries:
        return [min((exits[0],entries[0]), key=lambda c: order.get(c,first))]
    queue = []
    while (exits or entries) and len(queue) < limit:
        # One entry opportunity in the first four workers, then one in four.
        # Whenever either side is empty the other takes every spare slot.
        opening = entries and (not exits or len(queue) % 4 == 1)
        queue.append((entries if opening else exits).popleft())
    return queue


def refresh(needs, stocks, archive, now, fetch, limit, *, sources=None, windows=None,
            seconds=360, recorded=None):
    until = time.monotonic()+seconds
    deferred,attempted = object(),[]
    attempts_file = archive / "fetch_attempts.json"
    attempts = load(attempts_file) if attempts_file.exists() else {}
    queue = price_queue(needs, attempts, limit)

    def download(code):
        if time.monotonic() >= until:
            return deferred
        try:
            deadline = min(until, time.monotonic()+55)
            requested = needs[code]
            pairs = (windows or {}).get(code, ())
            # A missing historical exit can otherwise monopolise the same
            # ticker's future entries. Give its newest independent open a
            # bounded chance without merging any of the responses.
            starts = {a for a, _ in pairs}
            open_day = max((day for day, end in requested.items() if not end and day not in starts),
                           default=None)
            mixed = bool(open_day and any(requested.values()))
            reserve = min(10., max(0., (deadline-time.monotonic()) / 4)) if mixed else 0.
            bars = site_pairs.retrieve(fetch, code, requested, now, deadline-reserve, pairs)
            other = []
            if bars and fetch is fetch_bars and recorded and code in recorded:
                other = site_pairs.alternate_reply(bars, code, requested, now, deadline-reserve, recorded[code])
            if not bars and mixed and time.monotonic() < deadline:
                bars = site_pairs.retrieve(fetch, code, {open_day: False}, now, deadline)
            if bars:
                merged = merge_latest(stocks.get(code, []), bars)
                node = dict(code=code, bars=merged, **(
                    {"single_source": True} if merged == bars else {"settlement_bars": bars}))
                if other:
                    node["settlement_alternate"] = other
                return node
            return None
        except Exception as exc:
            print("Price unavailable", code, type(exc).__name__)
            return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        for code, node in zip(queue, pool.map(download, queue)):
            if node is deferred:
                continue
            attempted.append(code)
            attempts.pop(code, None)
            attempts[code] = now.astimezone(timezone.utc).isoformat()
            if node:
                stocks[code] = node["bars"]
                if sources is not None:
                    site_pairs.add_source(sources, node, now)
                filename = hashlib.sha256(code.encode()).hexdigest()[:20] + ".json"
                write_json(archive / "prices" / filename, node)
    write_json(attempts_file, attempts)
    return attempted


def fetch_bars(code, **kwargs):
    from scripts.study_quotes import fetch_bars as checked_bars
    return checked_bars(code, **kwargs)


def supplement_hsi(bars, wanted, now):
    """Use exact-session benchmark data only after three prior matching opens AND closes."""
    from screener.risk import completed_bars
    current = price_rows(bars)
    fallback = history_fetch.fetch_tx_kline("hkHSI", count=120, min_bars=4, deadline=time.monotonic()+20)
    series = price_rows(completed_bars(fallback or [], "HK", now))
    for day in sorted(wanted):
        shared = sorted(t for t in current.keys() & series.keys() if t<day)[-3:]
        if day not in series or day in current or len(shared)<3:
            continue
        if all(current[t][i]>0 and abs(series[t][i]/current[t][i]-1)<.0001
               for t in shared for i in (1,4)):
            # Last TX field for an index can be turnover, not share volume. Never use it as volume.
            current[day] = [*series[day][:5],0]
            print("HSI verified price-only fallback",day)
    return [current[d] for d in sorted(current)]


def study_index_dates(previous, now):
    """Retry original benchmark sessions even if no official basket needs them.

    These files are optional hints. A broken side study must never interrupt
    official settlement or decide which price or session is used for a return.
    """
    result = defaultdict(set)
    for file in (*REPORTS,"evolution.json"):
        if not (previous / file).is_file():
            continue
        try:
            report = load(previous / file)
            requested = []
            if file=="evolution.json":
                for market, book in report["markets"].items():
                    for d in book["decisions"]:
                        if d["id"] not in book["results"]:
                            requested.append((market,d["entry"],d["exit"]))
            elif file=="long_research.json":
                requested = [(r["market"],r["entry_date"],r["exit_date"])
                             for r in report["cohorts"] if r["benchmark_pct"] is None]
            else:
                key = "programs" if file=="research.json" else "trials"
                markets = {v["id"]:v["market"] for v in report[key]}
                requested = [(markets[r["trial_id"]],r["entry_date"],r["exit_date"])
                             for r in report["observations"] if r["benchmark_pct"] is None]
            for market,entry,exit_day in requested:
                if market not in ("HK","US") or type(entry) is not int or type(exit_day) is not int:
                    continue
                calendar = session_closes(market)
                if entry in calendar and exit_day in calendar and entry<exit_day and calendar[exit_day]<=now:
                    result[market].update((entry,exit_day))
        except (OSError, ValueError, AttributeError, KeyError, TypeError, IndexError):
            print(f"::warning::No supplemental benchmark dates from {file}")
    return result


def update_indexes(history, indexes, now, previous=None, gaps=None):
    path = history / "index.json"
    payload = load(path)
    changed = False
    for market, symbol in (("US", "SPX"), ("HK", "HSI")):
        last = max(day for day, close in session_closes(market).items() if close <= now)
        raw = indexes.get(symbol, [])
        old = closed_only((previous or {}).get(symbol, []), market, now)
        bars = merge_latest(old, closed_only(raw, market, now))
        wanted = {last, *(d for d in (gaps or {}).get(market, ()) if d <= last)}
        def missing():
            return wanted - {row[0] for row in bars if 0 < row[1] < float("inf")}
        # The latest bar can be current while a previous scheduled open is still absent.
        for getter in (lambda:history_fetch.fetch_em_kline(history_fetch.EM_INDEX[symbol], deadline=time.monotonic()+16),
                       lambda:history_fetch.fetch_yahoo_kline(history_fetch.YAHOO_INDEX[symbol],
                                                              required=sorted(missing()), deadline=time.monotonic()+22)):
            if not missing():
                break
            try:
                fresh = closed_only(getter() or [], market, now)
                bars = merge_latest(bars, fresh) or []
            except (ValueError, TypeError, IndexError, KeyError, OSError, RuntimeError) as exc:
                print(f"::warning::{symbol} unavailable ({type(exc).__name__})")
        if symbol=="HSI" and missing():
            try:
                bars = supplement_hsi(bars, missing(), now)
            except (OSError, RuntimeError, ValueError, TypeError, IndexError, KeyError) as exc:
                print(f"::warning::HSI alternative unavailable ({type(exc).__name__})")
        if missing():
            print(f"::warning::{symbol} missing scheduled session(s) {sorted(missing())[:10]}")
        indexes[symbol] = bars
        if bars != raw:
            payload["indexes"].setdefault(symbol, {"name": symbol})["bars"] = bars
            changed = True
    if changed:
        payload["generated_at"] = now.strftime("%Y-%m-%d %H:%M:%S")
        write_json(path, payload)


def add_diagnostics(data, result, records):
    from scripts.site_hygiene import record as record_history
    annotate(records,result)
    if "settled_through" in result:
        from scripts.site_appearances import write as write_appearances
        write_appearances(data,records,result)
        record_history(data/"history",result)
    elif "hygiene" in result["history_refresh"]:
        raise ValueError("Published history check without settlement dates")


def refresh_diagnostics(data=DATA, archive=ARCHIVE_DIR):
    """Manual republish: refresh notes only, never candidates, fills or timestamps."""
    result = load(data/"tracking.json")
    records = read_archives(archive)
    verify_tracking(records,result,restoring=True)
    add_diagnostics(data,result,records)
    verify_tracking(records,result)
    write_json(data/"tracking.json",result)


def settle(archive=ARCHIVE_DIR, previous=PREVIOUS, data=DATA, *, new_scan=False,
           now=None, fetch=fetch_bars, limit=180, attempted=False, cash_provider=None, us_provider=None):
    now = now or datetime.now(timezone.utc)
    old = load(previous / "tracking.json")
    if now < instant(old["generated_at"]):
        raise ValueError("Clock precedes last publication")
    records = read_archives(archive)
    old = site_seal.baseline(archive, old, records, now)
    latest = [r for r in records if r["provenance"] == "prospective"][-1]
    if new_scan and latest["id"] in {r["id"] for r in old["archives"]}:
        raise ValueError("No fresh snapshot after scan")
    current = deepcopy(latest["payload"])
    from scripts.site_market import health
    current["market_health"] = health(records, new_scan, attempted)
    previous_scan = previous / "screener_results.json"
    if not new_scan and not attempted and previous_scan.is_file():
        published = load(previous_scan)
        if published.get("archive_id") == latest["id"]:
            # A settlement-only run says nothing about a failed scan. Keep
            # its warning without carrying forward stale dates or holdings.
            for market, info in current["market_health"].items():
                if published.get("market_health", {}).get(market, {}).get("status") == "failed":
                    info["status"] = "failed"
    current.update(archive_id=latest["id"], strategy_version=latest["strategy_version"])
    finalize_results(current["strategies"], limit=50)
    write_json(data / "screener_results.json", current)
    history = data / "history"
    for market in ("US","HK"):
        check_pool(history, previous, market, now)
    stocks, indexes = load_histories(history)
    sources = {}
    for market in ("us", "hk"):
        path = history / (market + ".json")
        if path.is_file():
            for stock in load(path)["stocks"]:
                if stock.get("single_source") is True:
                    site_pairs.add_source(sources, stock, now)
    prior = load(previous / "history/index.json")["indexes"]
    gaps = study_index_dates(previous, now)
    for r in old["evaluations"]:
        if r["exit_date"] and r["benchmark_pct"] is None:
            gaps[r["market"]].update((r["entry_date"],r["exit_date"]))
    update_indexes(history, indexes, now, {s:n["bars"] for s,n in prior.items()}, gaps)
    attempts_path = archive / "fetch_attempts.json"
    attempts = load(attempts_path) if attempts_path.is_file() else {}
    for path in sorted((archive / "prices").glob("*.json")):
        node = load(path)
        code = node["code"]
        fetched = min(now, instant(attempts[code])) if code in attempts else now
        bars = closed_only(node["bars"], code.split(".")[0], fetched)
        if len(bars) < len(node["bars"]):
            node["bars"] = bars
            write_json(path, node)
        site_pairs.add_source(sources, node, fetched)
        stocks[code] = merge_latest(stocks.get(code, []), node["bars"])

    closed = {m:max((c, d) for d,c in session_closes(m).items() if c<=now) for m in ("US","HK")}
    # XHKG and XNYS regular sessions do not overlap. Suppress provisional intraday OHLC.
    through = max(c for c,d in closed.values())
    rules = issuer_rules(records)
    from scripts.site_hzn import for_unresolved
    hzn = for_unresolved(old,now)
    def evaluate():
        rows = [row for r in records for row in evaluate_site(r, stocks, indexes, through)]
        site_pairs.reconcile(rows, old, sources, rules)
        return protect(fixed_results(rows, old), old, rules, hzn=hzn)

    rows = evaluate()
    windows = {}
    needs = required_prices(rows, stocks, rules, windows=windows)
    queue = refresh(needs, stocks, archive, now, fetch, limit, sources=sources, windows=windows,
                    recorded=site_pairs.recorded_opens(old))
    if queue:
        rows = evaluate()
    if cash_provider is not None:
        from scripts.site_price_audit import Audit, repair_tracking
        audit = Audit(archive/"settlement", now, provider=cash_provider)
        repair_tracking(rows, sources, rules, audit, COST_BPS)
        print("Verified recorded openings", len(audit.paid), "of", len(audit.tapes), "queried symbols")
        if us_provider is not None and queue:
            from scripts.site_us_pair import repair
            repair(rows,old,records,sources,rules,archive,now,set(queue),cash_provider,get=us_provider)
    remaining = required_prices(rows, stocks, rules)
    failed = sorted(set(queue).intersection(remaining))
    from scripts.site_appearances import LIMIT as recent_limit
    securities, appearances = {}, defaultdict(lambda: deque(maxlen=recent_limit))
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
        appearances={code: list(items) for code, items in appearances.items()},
        history_refresh=dict(needed=len(needs), fetched=len(queue)-len(failed), failed=failed,
                             budget_excluded=len(needs)-len(queue)))
    conflicts = sum("entry_conflict" in h for row in rows for basket in row["baskets"].values()
                    for h in basket["holdings"])
    if conflicts:
        result["history_refresh"]["entry_conflicts"] = conflicts
    add_diagnostics(data,result,records)
    gaps = result["history_refresh"]["event_gaps"]
    write_json(data / "tracking.json", result)
    verify_delivery(data, archive)
    for name in REPORTS:
        if (data / name).read_bytes() != (previous / name).read_bytes():
            raise ValueError("Public research changed in daily workflow")
    site_seal.save(archive, old, result, records, now)
    print("Settlement", result["generated_at"], len(records), "archives", len(rows), "evaluations",
          {k:v for k,v in result["history_refresh"].items() if k not in ("event_gaps","event_reviews","hygiene")}, "event links",len(gaps))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--restore", type=Path)
    mode.add_argument("--diagnostics-only", action="store_true")
    mode.add_argument("--new-scan", action="store_true")
    mode.add_argument("--failed-scan", action="store_true")
    args = parser.parse_args()
    if args.restore:
        restore(args.restore)
    elif args.diagnostics_only:
        refresh_diagnostics()
    else:
        from scripts.site_price_audit import fetch as audit_source
        from scripts.site_us_pair import fetch_daily
        settle(new_scan=args.new_scan, attempted=args.failed_scan, cash_provider=audit_source,
               us_provider=fetch_daily)
