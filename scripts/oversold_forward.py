"""Prospective US oversold comparisons. Separate from rankings, research and orders.

Decisions are appended once per genuinely new complete scan. A refresh or a
failed scan can settle old positions but cannot turn old prices into a signal.
"""
from bisect import bisect_left, bisect_right
from collections import Counter
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path

from screener.risk import exchange_calendar, session_closes
from screener.tracking import instant, write_json
from scripts.oversold_inputs import NY, PRICE_SOURCES, SPY, valid_code

VERSION = "oversold-forward-v1"
BASE_PARAMS = {"near_low_pct": 12., "min_market_val": 1e10, "require_profitable": True}
RULES = {
    "version": VERSION, "start": "2026-12-20T09:00:10+00:00", "capital": 10000,
    "cost_bps": 15, "stress_bps": 30, "calendar": "XNYS", "limit": 10,
    "base": BASE_PARAMS, "stability": [5, 2, 3, 10], "market": [21, 3, 2],
    "risk": ["1.03", "2.04", "2.05", "2.06", "3.01", "4.02", "2.02@-3"],
    "max_weight_60": .1, "idle_60": "SPY", "idle_20": "cash", "paired_min": 30,
}
# key, portfolio, holding sessions, cooldown sessions
BOOKS = (
    ("B20", "base", 20, 0), ("S20", "steady", 20, 0),
    ("B60", "base", 60, 0), ("SM60", "combo", 60, 0),
    ("B60W", "base", 60, 5), ("SM60W", "combo", 60, 5),
)
BPS = (15, 30)
EPS = 1e-12
UNKNOWN = {"missing_quote", "filing_unknown", "missing_spy", "no_issuer"}
FILE = "oversold_forward.json"
STATE = Path("oversold") / "forward.json"


def require(value, why):
    if not value:
        raise ValueError(why)


def sha(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def stamp(t):
    return t.astimezone(timezone.utc).isoformat(timespec="microseconds")


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


@lru_cache(maxsize=1)
def calendar():
    table = exchange_calendar("US").schedule
    return tuple(int(x.strftime("%Y%m%d")) for x in table.index), tuple(x.to_pydatetime() for x in table["open"])


def closed_at(clock):
    day = max(day for day, when in session_closes("US").items() if when <= clock)
    return day


def offset(day, count):
    days = calendar()[0]
    idx = bisect_left(days, day)
    require(idx < len(days) and days[idx] == day and 0 <= idx + count < len(days), "US calendar range")
    return days[idx + count]


def first_open(clock):
    days, opens = calendar()
    return days[bisect_right(opens, clock)]


def inputs(record):
    require(record["provenance"] == "prospective" and record["complete_candidates"] is True
            and record.get("generation_time_verified") is True, "Unverified prospect")
    payload = record["payload"]
    require(instant(payload["generated_at"]) <= instant(record["frozen_at"]), "Unverified generation time")
    strategy, = [x for x in payload["strategies"] if x["meta"]["id"] == "oversold_watch"]
    meta = strategy["meta"]
    require(meta.get("execution_status") == "ok" and meta["market_params"]["US"] == BASE_PARAMS
            and meta["hit_count"] == len(strategy["hits"]), "Original screen changed")
    hits = sorted([h for h in strategy["hits"] if h["code"].startswith("US.")],
                  key=lambda h:h["original_market_rank"])
    require(len({h["code"] for h in hits}) == len(hits) and all(
        valid_code(h["code"]) and h["original_market_rank"] == i
        and 0 <= h["off_52w_low_pct"] <= 12 and h["circular_market_val"] >= 1e10
        and (h["pe_ttm_ratio"] if h["pe_ttm_ratio"] is not None else h["pe_ratio"]) > 0
        for i,h in enumerate(hits,1)), "Original list changed")
    return hits


def source_clock(record):
    limit = instant(record["frozen_at"])
    for strategy in record["payload"]["strategies"]:
        for h in strategy["hits"]:
            if not h["code"].startswith("US.") or not h.get("quote_time"):
                continue
            try:
                x = datetime.fromisoformat(h["quote_time"].replace("/", "-"))
                if x.tzinfo is None:
                    x = x.replace(tzinfo=NY)
                limit = max(limit, x.astimezone(timezone.utc))
            except ValueError:
                continue
    return limit


def stable(raw):
    # Same relative scale as the normalized total return path in the 6-year test.
    p = [q / raw[0] for q in raw]
    avg, old = sum(p[-5:]) / 5, sum(p[-6:-1]) / 5
    return p[-1] > avg + EPS and p[-2] > old + EPS and avg > old + EPS and min(p[-3:]) > min(p[-13:-3]) + EPS


def classify(days, observations, spy, filing):
    index = [spy[d][1] for d in days] if set(days) <= spy.keys() else None
    if index:
        peak = max(range(21), key=lambda j: (index[j],j))
        draw = 1-index[-1] / index[peak]
    else:
        draw = None
    steady, combo, evidence = [], [], []
    for code, source, rows in observations:
        reason, decline, passed = "missing_quote", None, None
        if set(days) <= rows.keys():
            values = [rows[d][1] for d in days]
            passed = stable(values)
            if passed:
                steady.append(code)
            if index:
                decline = 1 - values[-1]/values[peak]
            if not passed:
                reason = "not_steady"
            elif draw is None:
                reason = "missing_spy"
            elif draw < .03 - EPS:
                reason = "market_above_limit"
            elif not EPS < decline <= 2*draw + EPS:
                reason = "relative_move"
            else:
                reason = filing(code, days, rows, spy)
                if reason == "pass":
                    combo.append(code)
        elif draw is not None and draw < .03 - EPS:
            reason = "market_above_limit"
        evidence.append(dict(code=code, source=source, steady=passed, result=reason,
                             decline_pct=round(decline*100, 7) if decline is not None else None))

    def ranking(keep, missing):
        # An unresolved name ranked above the cut could change the whole basket.
        threshold = next(i for i,r in enumerate(evidence) if r["code"] == keep[9]) if len(keep) >= 10 else len(evidence)
        return None if any(missing(r) for r in evidence[:threshold]) else keep[:10]

    return dict(steady=ranking(steady, lambda r:r["steady"] is None),
                combo=ranking(combo, lambda r:r["result"] in UNKNOWN),
                peak=days[peak] if index else None, draw_pct=round(draw*100, 7) if index else None,
                evidence=evidence)


def decide(record, quotes, moment):
    hits = inputs(record)
    frozen = instant(record["frozen_at"])
    signal = closed_at(frozen)
    day0 = offset(signal, -20)
    days = [offset(day0, i) for i in range(21)]
    codes = [h["code"] for h in hits]
    require(SPY not in codes and frozen >= instant(RULES["start"]), "Outside observation start")
    # Individual suspended names may be older. An entirely stale feed is not a fresh screen.
    clocks = [str(h.get("quote_time") or "").replace("/", "-")[:10] for h in hits]
    require(not hits or any(c.replace("-", "").isdigit() and len(c)==10
                            and int(c.replace("-", ""))>=signal for c in clocks), "Stale US prices")
    quotes.load({code: {*days, offset(day0, -1)} for code in [SPY, *codes]})
    data = [(code, *quotes.series.get(code, (None, {}))) for code in codes]
    ref, index = quotes.series.get(SPY, (None, {}))
    result = classify(days, data, index, quotes.filing)
    for row in result["evidence"]:
        trace = getattr(quotes, "filing_evidence", {}).get(row["code"])
        if trace:
            row["filing"] = trace
    # No selection based on a future day's close, even when a job crosses a session boundary.
    decision = moment()
    require(frozen <= decision and source_clock(record) <= decision, "Decision would precede a source")
    quality = record["payload"]["data_quality"]
    provenance = quality.get("us_listing_source", "nasdaq")
    require(provenance in ("nasdaq", "nasdaq_table", "nasdaq_directory"), "Unknown universe")
    require(closed_at(decision) == signal, "Scan crossed a new close, do not backfill")
    return dict(snapshot=record["id"], payload=record["payload_sha256"], version=record["strategy_version"],
                frozen_at=record["frozen_at"], decided_at=stamp(decision), signal=signal, spy_source=ref,
                entry=first_open(decision), base=codes[:10], source=provenance, **result)


def empty():
    return {"schema": 1, "definition": sha(RULES), "signals": [], "prices": {}, "opens": {},
            "attempts": [], "observations":[]}


def signal_chain(rows):
    link = sha(RULES)
    for row in rows:
        link = sha([link, row])
    return link


def schedules(signals):
    """Derive every order from locked lists, never from returns or future coverage."""
    result = {}
    for key, field, horizon, cooldown in BOOKS:
        orders, log, next_day, used = [], [], 0, set()
        for s in signals:
            day, codes = s["entry"], s[field]
            if day in used:
                reason = "same_open"
            elif day < next_day:
                reason = "holding" if day < orders[-1]["exit"] else "waiting"
            elif codes is None:
                reason = "unknown"
            elif not codes:
                reason = "no_signal"
            else:
                due = offset(day, horizon)
                next_day = offset(due, cooldown)
                orders.append(dict(snapshot=s["snapshot"], entry=day, exit=due, eligible=next_day,
                                   codes=codes, matched=s["base"][:len(codes)]))
                reason = "planned"
            used.add(day)
            log.append(reason)
        result[key] = {"h": horizon, "wait": cooldown, "orders": orders, "log": log}
    return result


def ref_key(code, start, end):
    return f"{code}:{start}:{end}"


def paths(orders, capped, start, through, matched=False):
    """Include the SPY holding between eligible 60-day positions."""
    if not start or through < start:
        return
    cursor = start
    for order in orders:
        a = order["entry"]
        if a > through:
            break
        if capped and cursor < a:
            yield cursor, a, [], True
        b = min(through, order["exit"])
        yield a, b, order["matched"] if matched else order["codes"], b == order["exit"]
        cursor = b
    if capped and (cursor < through or (cursor == start and not any(o["entry"] <= through for o in orders))):
        yield cursor, through, [], False


def mark_requests(books, start, through):
    # Freeze the two ends from one adjusted series once the scheduled exit has closed.
    req = {}
    if not start or through < start:
        return req
    req[(SPY, start, through)] = False
    for v in books.values():
        for control in (False, True):
            for a, b, names, final in paths(v["orders"], v["h"] == 60, start, through, control):
                for code in [SPY, *names]:
                    req[(code,a,b)] = final or req.get((code,a,b), False)
    return req


def pair(source, rows, a, b):
    if a not in rows or b not in rows or source not in PRICE_SOURCES:
        return None
    x, y = rows[a][0], rows[b][0]
    if not all(math.isfinite(v) and v > 0 for v in (x,y)):
        return None
    return dict(source=source, entry=x, exit=y, ratio=y/x)


def book_prices(state, quotes, required, through=None):
    from scripts.oversold_marks import mark_prices
    day = through if through is not None else max((b for _,_,b in required),default=None)
    return mark_prices(state, quotes, required, day)


def rebalance(stocks, index, weight, fee, initial=False):
    """Sell expired names, buy next names and trade just the net change in SPY."""
    require(0 <= weight <= 1 and 0 <= fee < .1, "Invalid rebalance")
    if initial:
        after = stocks / (1 + fee)
        return after, after * fee
    available = stocks * (1. - fee) + index
    after = (available + fee * index) / (1. + fee)
    if after * (1. - weight) < index:
        after = (available - fee * index) / (1. + fee * (2. * weight - 1.))
    charged = (stocks + after * weight + abs(index - after * (1. - weight))) * fee
    require(math.isclose(stocks + index, after + charged, abs_tol=1e-7) and after > 0, "Capital invariant")
    return after, charged


def net(value):
    return None if value is None else round(100 * (value - 1.), 6)


def money(v):
    return None if v is None else round(v, 6)


def trading(allocation, capped, start, last, prices, fee, matched=False):
    """A continuous portfolio, marked as if liquidated. No silent omission of unknown legs."""
    if not start or last < start:
        return dict(balance=None, return_pct=None, fees=None, missing=[])
    balance = RULES["capital"]
    s, p, friction, first = balance, 0., 0., True
    missing, estimate = [], 0.
    for a,b,names,expired in paths(allocation,capped,start,last,matched):
        weight = len(names) / 10 if capped else 1.
        stock = [prices.get(ref_key(code,a,b)) for code in names]
        spy = prices.get(ref_key(SPY,a,b))
        missing.extend(code for code,r in zip(names,stock) if r is None)
        if weight < 1 and not spy:
            missing.append(SPY)
        if missing:
            continue
        if capped:
            after, cost = rebalance(s,p,weight,fee,first)
            first = False
            s = after * sum(r["ratio"] for r in stock) / 10
            p = after * (1-weight) * spy["ratio"] if weight < 1 else 0.
            friction += cost
            # At expiry the stock sale belongs to the round. Selling retained
            # SPY is only an estimate for the as-if-liquidated display.
            estimate = (p if expired and names else s+p) * fee
        else:
            cash = balance / (1+fee)
            before = cash * sum(r["ratio"] for r in stock) / len(names)
            balance = before * (1-fee)
            friction += (cash + before)*fee
            estimate = 0. if expired else before*fee
    if missing:
        return dict(balance=None, return_pct=None, fees=None, missing=sorted(set(missing)))
    if capped:
        balance = (s+p)*(1-fee)
        friction += (s+p)*fee
    return dict(balance=money(balance), return_pct=net(balance/RULES["capital"]), fees=money(friction),
                paid_fees=money(friction-estimate), estimated_sale_fee=money(estimate), missing=[])


def single(names, cap, a, b, prices, openings, fee):
    """Isolated round trip for direct same-date comparison, separately from account NAV."""
    weight = .1 if cap else 1/len(names)
    weights = [(code, weight) for code in names]
    spare = 1-len(names)*weight
    if cap and spare > EPS:
        weights.append((SPY, spare))
    pieces, missing = [], []
    total = 0.
    for code, w in weights:
        row = prices.get(ref_key(code,a,b)) if b else None
        open0 = openings.get(ref_key(code,a,a))
        if row is None:
            if b:
                missing.append(code)
            ratio = None
        else:
            ratio = row["ratio"]
            total += w*ratio
        pieces.append(dict(code=code, weight_pct=round(w*100,6),
                           raw_entry=money(open0["raw"]) if open0 else None,
                           entry=money(row["entry"]) if row else (money(open0["value"]) if open0 else None),
                           exit=money(row["exit"]) if row else None,
                           source=row["source"] if row else (open0["source"] if open0 else None),
                           gross_pct=net(ratio)))
    if b is None or missing:
        value, cost = None, None
    else:
        value = net(total*(1-fee)/(1+fee))
        cost = money(RULES["capital"]*fee*(1+total)/(1+fee))
    return dict(legs=pieces, return_pct=value, fees=cost, missing=missing)


def difference(a,b):
    return None if a is None or b is None else round(a-b,6)


def describe(order, capped, through, prices, openings):
    a = order["entry"]
    b = min(order["exit"], through) if a <= through else None
    done = b == order["exit"]
    fee = RULES["cost_bps"]/10000
    main = single(order["codes"], capped, a, b, prices, openings, fee)
    original = single(order["matched"], capped, a, b, prices, openings, fee)
    spy = prices.get(ref_key(SPY,a,b)) if b else None
    spy_ret = net(spy["ratio"]) if spy else None
    missing = sorted(set(main["missing"] + original["missing"] + ([SPY] if b and not spy else [])))
    if not b:
        status = "planned"
    elif missing:
        status = "missing"
    else:
        status = "closed" if done else "holding"
    return dict(snapshot=order["snapshot"], entry=a, exit=order["exit"], eligible=order["eligible"],
                as_of=b, state=status, portfolio=main, original=original, spy_pct=spy_ret, missing=missing,
                spy_entry=money(spy["entry"]) if spy else None, spy_exit=money(spy["exit"]) if spy else None,
                gap_base=difference(main["return_pct"], original["return_pct"]),
                gap_spy=difference(main["return_pct"], spy_ret))


def overview(books, state, start, through, prices):
    accounts = {}
    for key, spec in books.items():
        cap = spec["h"] == 60
        orders = spec["orders"]
        periods = [describe(o, cap, through, prices, state["opens"]) for o in orders]
        settled = [r for r in periods if r["state"] == "closed"]
        normal, double = [trading(orders, cap, start, through, prices, bps/10000) for bps in BPS]
        matched = trading(orders, cap, start, through, prices, .0015, True)
        accounts[key] = dict(horizon=spec["h"], wait=spec["wait"], periods=periods, log=spec["log"],
                             normal=normal, stress=double, matched=matched,
                             completed=len(settled), unknown=sum(r["state"] == "missing" for r in periods),
                             beat_original=sum(r["gap_base"] > 0 for r in settled),
                             beat_spy=sum(r["gap_spy"] > 0 for r in settled),
                             beat_both=sum(min(r["gap_base"], r["gap_spy"]) > 0 for r in settled))
    spy = prices.get(ref_key(SPY,start,through))
    result = dict(accounts=accounts, spy_pct=net(spy["ratio"]) if spy else None)
    if spy:
        result["index_prices"] = dict(entry=money(spy["entry"]),mark=money(spy["exit"]),source=spy["source"])
    return result


def visible(signal):
    summary = Counter(r["result"] for r in signal["evidence"])
    return {**{k:v for k,v in signal.items() if k != "evidence"},
            "candidate_count":len(signal["evidence"]), "counts":dict(summary),
            "missing_quotes":sum(r["steady"] is None for r in signal["evidence"]),
            "steady_count":sum(r["steady"] is True for r in signal["evidence"]),
            "combo_count":summary["pass"],
            "gaps":[r["code"] for r in signal["evidence"] if r["result"] in UNKNOWN or r["steady"] is None],
            "digest":sha(signal)}


def validate_state(state, records):
    require(set(state)-{"marks"}==set(empty()) and state["schema"]==1 and state["definition"]==sha(RULES), "Study protocol mismatch")
    by_id = {r["id"]:r for r in records}
    seen = set()
    last = instant(RULES["start"])
    for s in state["signals"]:
        require(s["snapshot"] not in seen, "Repeated forward source")
        seen.add(s["snapshot"])
        r = by_id[s["snapshot"]]
        require(s["payload"]==r["payload_sha256"] and s["version"]==r["strategy_version"]
                and s["frozen_at"]==r["frozen_at"], "Changed source")
        stamp0, decision = instant(s["frozen_at"]), instant(s["decided_at"])
        require(last<=stamp0<=decision and source_clock(r)<=decision and first_open(decision)==s["entry"]
                and s["signal"]==closed_at(stamp0)==closed_at(decision), "Invalid forward clock")
        raw = [h["code"] for h in inputs(r)]
        require(raw[:10]==s["base"] and [e["code"] for e in s["evidence"]]==raw, "Changed ranked pool")
        for field in ("steady","combo"):
            chosen = []
            uncertain = False
            for e in s["evidence"]:
                if len(chosen) >= 10:
                    break
                unsigned = e["steady"] is None if field=="steady" else e["result"] in UNKNOWN
                if unsigned:
                    uncertain = True
                if e["steady"] is True and (field=="steady" or e["result"]=="pass"):
                    chosen.append(e["code"])
            require(s[field]==(None if uncertain else chosen), "Forward ranking drift")
        last = decision
    from scripts.oversold_marks import validate_marks, validate_pair, positive, verify_saved
    for k, v in state["opens"].items():
        code,a,b = k.split(":")
        require(valid_code(code) and a==b and str(offset(int(a),0))==a
                and set(v)=={"source","raw","value"} and v["source"] in PRICE_SOURCES
                and positive(v["value"]) and (v["raw"] is None or positive(v["raw"])),
                "Invalid registered opening")
    for k, v in state["prices"].items():
        validate_pair(v)
        code,a,b = k.split(":")
        verify_saved(state,code,int(a),int(b),v)
        require(valid_code(code) and int(a)<=int(b) and v["source"] in PRICE_SOURCES and v["ratio"]>0
                and math.isclose(v["exit"]/v["entry"],v["ratio"]), "Settlement changed")
    require(all(r["id"] in seen for r in state["attempts"] if r["status"]=="recorded"), "Lost decision")
    require(all(x["day"]<y["day"] for x,y in zip(state["observations"],state["observations"][1:])),
            "Duplicate or out-of-order portfolio day")
    validate_marks(state)
    return True


def load_state(archive, previous, records):
    path = archive / STATE
    if path.is_file():
        payload = read(path)
        state = payload["body"]
        require(payload["sha256"]==sha(state), "Invalid forward archive seal")
    else:
        state = empty()
    validate_state(state, records)
    if (previous / FILE).is_file():
        old = read(previous / FILE)
        require(old["definition"]==state["definition"] and len(state["signals"])>=len(old["signals"]),
                "Would remove prior observations")
        require([visible(s) for s in state["signals"][:len(old["signals"])]]==old["signals"],
                "Would rewrite prior observations")
        require(state["attempts"][:len(old["attempts"])]==old["attempts"], "Missing forward run history")
        require(state["observations"][:len(old["observations"])]==old["observations"], "Missing portfolio history")
        old_marks = old["closed_hashes"]
        require(all(k in state["prices"] and sha(state["prices"][k]) == h for k,h in old_marks.items()),
                "Would remove or revise a closed quote pair")
        if "mark_digest" in old and state["attempts"]==old["attempts"]:
            from scripts.oversold_marks import verify_projection
            require(state.get("marks") and state["marks"]["day"]==old["through"],
                    "Missing paper valuation receipt")
            verify_projection(state,old)
    return state


def observed_risk(observations, start, through):
    """Use just actual website marks, never interpolate skipped sessions."""
    dates=calendar()[0]
    expected=bisect_right(dates,through)-bisect_left(dates,start) if start and start<=through else 0
    result={}
    for key in ["SPY", *(b[0] for b in BOOKS)]:
        levels=[100+x[key] for x in observations if x[key] is not None]
        peak, loss = 100., 0.
        for value in levels:
            peak=max(peak,value)
            loss=min(loss,value/peak-1)
        result[key]=dict(missing_days=expected-len(levels), observed=len(levels),
                         drawdown_pct=round(100*loss,6) if levels else None)
    return result


def create_report(state, through, as_of, available):
    signals = state["signals"]
    books = schedules(signals)
    start = signals[0]["entry"] if signals else None
    prices = {**state["prices"], **available}
    summary=overview(books,state,start,through,prices)
    marks=state["observations"]
    if start and start<=through and (not marks or through>marks[-1]["day"]):
        # Only the first mark for a session is evidence of what the site could show that day.
        marks.append({"day":through,"SPY":summary["spy_pct"],
                      **{k:b["normal"]["return_pct"] for k,b in summary["accounts"].items()}})
    return dict(schema=1, version=VERSION, definition=sha(RULES), chain=signal_chain(signals),
                generated_at=stamp(as_of), through=through, start=start, rules=RULES,
                signals=[visible(s) for s in signals], attempts=state["attempts"],
                closed_hashes={k:sha(v) for k,v in state["prices"].items()},
                observations=marks, risk=observed_risk(marks,start,through), **summary)


def update(state, records, previous_ids, mode, quotes, moment, through, *, legacy=None):
    """Called after site settlement. The latest scan must actually be new to this run."""
    as_of = moment()
    require(mode in ("scan","settle","failed"), "Invalid run mode")
    prospective = [r for r in records if r["provenance"]=="prospective"]
    status, identifier = mode, None
    if mode == "scan":
        current = prospective[-1]
        identifier = current["id"]
        if identifier in previous_ids or any(s["snapshot"]==identifier for s in state["signals"]):
            status = "duplicate"
        elif (instant(current["frozen_at"]) < instant(RULES["start"])
              or closed_at(instant(current["frozen_at"])) != closed_at(as_of)):
            status = "stale"
        else:
            try:
                require(instant(current["frozen_at"]) <= as_of, "Future source")
                require(instant(current["frozen_at"]) >= instant(state["signals"][-1]["decided_at"])
                        if state["signals"] else True, "Reused decision")
                found = decide(current, quotes, moment)
                state["signals"].append(found)
                status = "recorded"
            except (ValueError, IndexError, KeyError, TypeError) as exc:
                status = "rejected"
                print("::warning::Unusable prospective oversold source:", type(exc).__name__)
    state["attempts"].append({"at":stamp(moment()), "status":status, "id":identifier, "through":through})
    from scripts.oversold_marks import retain_legacy, checks, verify_projection
    reuse = retain_legacy(state,legacy,through,moment)
    if reuse is not None:
        validate_state(state,records)
        return reuse
    schedules0 = schedules(state["signals"])
    start = state["signals"][0]["entry"] if state["signals"] else None
    required = mark_requests(schedules0,start,through)
    available = book_prices(state,quotes,required,through)
    report = create_report(state,through,moment(),available)
    validate_state(state,records)
    if "marks" in state:
        report.update(mark_digest=sha(state["marks"]),opening_checks=checks(state["marks"]))
        verify_projection(state,report)
    return report


def seal(state):
    return dict(body=state, sha256=sha(state))


def preserve(source, destination):
    """The manual study publishers can replace the shared archive but cannot reset this experiment."""
    old_file, target = Path(source)/STATE, Path(destination)/STATE
    if not old_file.exists():
        require(not target.exists(), "Missing prior forward state")
        return
    require(not old_file.is_symlink() and not old_file.parent.is_symlink(), "Unexpected forward link")
    data = read(old_file)
    state = data["body"]
    require(sha(state)==data["sha256"] and state["definition"]==sha(RULES), "Forward seal mismatch")
    if target.exists():
        from scripts.oversold_marks import preserve_marks
        prior = read(target)["body"]
        preserve_marks(prior,state)
        for k in ("signals","attempts","observations"):
            require(state[k][:len(prior[k])] == prior[k], "Forward state rollback")
        for k in ("prices","opens"):
            require(all(state[k].get(key)==v for key,v in prior[k].items()), "Forward price rollback")
    write_json(target,data)
