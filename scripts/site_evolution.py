"""Sequential paper-only adaptive policy, independent of the production screener.

Every cycle trains on sealed, fully labelled cross-sections. All decisions are
frozen before the next trading open. Only non-overlapping decisions are scored.
No credentials, orders, generated code or mutation of production selections.
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from statistics import fmean
import shutil

from screener import factor_research as research
from screener.research_lab import digest
from screener.research_signals import select
from screener.research_validation import last_completed
from screener.risk import exchange_calendar
from screener.tracking import instant, write_json
from scripts.evolution_signals import (BASE, DEFINITION, RULES, checkpoint, choose,
                                       grade, rank_panel, require, validate_frame)

FILE = "evolution.json"
STATE = Path("evolution/state.json")
MARKETS = tuple(RULES["markets"])


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def new_book():
    return dict(cycles=[], decisions=[], results={}, checks=[])


def initial():
    return dict(definition=DEFINITION, books={m:new_book() for m in MARKETS}, audit=[])


def offset(market, day, sessions):
    cal = exchange_calendar(market)
    return int(cal.session_offset(str(day), sessions).strftime("%Y%m%d"))


def next_open(market, when):
    cal = exchange_calendar(market)
    local = when.astimezone(cal.tz).date().isoformat()
    session = cal.date_to_session(local, direction="next")
    if cal.session_open(session).to_pydatetime() <= when:
        session = cal.next_session(session)
    return int(session.strftime("%Y%m%d"))


def from_archive(archive):
    path = Path(archive)/STATE
    if not path.exists():
        require(not path.parent.exists(), "Incomplete evolution archive")
        return initial()
    require(not path.is_symlink() and not path.parent.is_symlink(), "Unexpected ledger link")
    node = read(path)
    state = node["state"]
    require(set(node) == {"state","hash"} and digest(state) == node["hash"]
            and state["definition"] == DEFINITION and set(state["books"]) == set(MARKETS),
            "Different adaptive experiment or invalid ledger")
    require(set(state.get("pending", {})) <= set(MARKETS), "Unknown pending market")
    for market, book in state["books"].items():
        partial = state.get("pending", {}).get(market, {})
        ids = set()
        from scripts.verify_evolution import verify_result
        for d in book["decisions"]:
            require(d["id"] == digest({k:v for k,v in d.items() if k!="id"}) and d["id"] not in ids,
                    "Changed paper decision")
            ids.add(d["id"])
            frame = research.read_sealed(Path(archive)/"research/inputs"/(d["input"]+".json"))
            require(digest(frame)==d["frame"] and frame["market"]==market and frame["id"]==d["input"]
                    and instant(frame["frozen_at"]) <= instant(d["at"]), "Unbound paper decision")
            validate_frame(frame,instant(frame["frozen_at"]))
            expected = rank_panel(frame)["baskets"]
            require(expected[BASE]==d["control"] and expected["original"]==d["original"]
                    and expected[d["pick"]]==d["selected"], "Different holdings on paper replay")
            result = book["results"].get(d["id"])
            if d["id"] in partial:
                require(result is None, "Closed paper period has pending evidence")
                _verify_pending(partial[d["id"]], frame["panel"])
            if result is not None:
                require(result["returns"].keys()==frame["panel"].keys(), "Incomplete paper labels")
                verify_result(market,d,result)
            receipt = result or partial.get(d["id"],{})
            for code, h in receipt.get("fills",{}).items():
                if "price_evidence" in h:
                    from scripts.site_price_audit import verify_fill
                    verify_fill(code,h,d["entry"],d["exit"],RULES["cost"],
                                evidence_dir=Path(archive)/"evolution")
        require(book["results"].keys() <= ids and partial.keys() <= ids, "Orphan paper result")
        for c in book["cycles"]:
            require(c["id"] == digest({k:v for k,v in c.items() if k!="id"}), "Changed training record")
        if "mining" in book:
            from scripts.site_mining import verify as verify_mining
            def replay(name):
                return research.read_sealed(Path(archive)/"research/inputs"/(name+".json"))
            verify_mining(book["mining"],book,market,datetime.now(timezone.utc),replay)
    return state


def ensure_prefix(old, state):
    for m in MARKETS:
        before, current = old["books"][m], state["books"][m]
        _preserve_pending(old, state, m)
        from scripts.site_mining import ensure_prefix as keep_mining
        keep_mining(before, current)
        for k in ("cycles", "decisions", "checks"):
            require(current[k][:len(before[k])] == before[k], "Lost evolution record")
        require(all(current["results"].get(k)==v for k,v in before["results"].items()),
                "Changed paper result")
    require(state["audit"][:len(old["audit"])] == old["audit"], "Lost formula audit")


def check_backup(source, previous):
    state = from_archive(source)
    path = Path(previous)/FILE
    if not path.exists():
        return state
    from scripts.verify_evolution import verify
    old = read(path)
    verify(old)
    # Evidence is deliberately a public subset. A backup from an interrupted
    # publish may contain more evidence, never less than this public prefix.
    for m in MARKETS:
        pub, book = old["markets"][m], state["books"][m]
        from scripts.site_mining import ensure_prefix as keep_mining
        keep_mining(pub, book)
        for k in ("cycles", "decisions", "checks"):
            require(pub[k]==book[k][:len(pub[k])], "Published evolution evidence missing")
        require(all(book["results"].get(k)==v for k,v in pub["results"].items()), "Outcome rollback")
    require(old["audit"] == state["audit"][:len(old["audit"])], "Audit rollback")
    return state


def preserve(source, destination):
    state, before = from_archive(source), from_archive(destination)
    ensure_prefix(before, state)
    if (Path(source)/STATE).is_file():
        from scripts.site_price_audit import preserve_cash
        preserve_cash(Path(source)/"evolution",Path(destination)/"evolution")
        (Path(destination)/STATE).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(source)/STATE, Path(destination)/STATE)


def legacy_audit(archive, state, known):
    """How often did the old candidate change a holding, ignoring rank-only permutations?"""
    require([a["id"] for a in known]==[s["hash"] for s in state["searches"][:len(known)]]
            and len(known)<=len(state["searches"]), "Changed legacy searches")
    for s in state["searches"][len(known):]:
        node = research.read_sealed(archive/"research/searches"/(s["hash"]+".json"))
        require(node["search"] == s and digest(node["cohorts"]) == s["cohort_hash"], "Research search mismatch")
        changed = 0
        parent = next(p for p in state["programs"] if p["id"] == s["parent_id"])
        for row in node["cohorts"]:
            frame = research.read_sealed(archive/"research/inputs"/(row["input_id"]+".json"))
            require(digest(frame) == state["inputs"][row["input_id"]]["hash"], "Changed input")
            codes = {h["code"] for h in row["branch"]["holdings"]}
            require({h["code"] for h in select(parent,frame["panel"])} == codes, "Bad parent")
            for cand in s["candidates"]:
                # Solve the common identical-filter, <=10 survivors case without
                # repeating normalization and sorting hundreds of times.
                filters = cand["spec"]["filters"]
                if filters == parent["filters"] and len(codes) < RULES["top"]:
                    continue
                chosen = {h["code"] for h in select(cand["spec"],frame["panel"])}
                changed += int(chosen != codes)
        known.append(dict(id=s["hash"], market=s["market"], formulas=len(s["candidates"]),
                          periods=len(node["cohorts"]), changed=changed))


class Panels:
    """Read the fixed research pool and its immutable, equal-weight settlement labels."""
    def __init__(self, archive, registry, market):
        self.base, self.registry, self.market = archive/"research", registry, market
        self.universe = registry["universes"][market]
        self.codes = {m["code"] for m in self.universe["members"]}

    def frame(self, name):
        require(name in self.registry["inputs"] and name.startswith(self.market+"_")
                and len(name)==11 and name[3:].isdigit(), "Unknown research frame")
        frame = research.read_sealed(self.base/"inputs"/(name+".json"))
        require(frame["id"] == name and digest(frame)==self.registry["inputs"][name]["hash"]
                and frame["universe_hash"] == self.universe["hash"] and frame["market"] == self.market
                and set(frame["panel"]) <= self.codes, "Frame/universe binding mismatch")
        validate_frame(frame, instant(frame["frozen_at"]))
        return frame

    def prior_rows(self, cutoff, before):
        # The original study deduplicates multiple windows aiming at one opening.
        # Never combine a revised holding price with a different frozen frame.
        seed, = [p for p in self.registry["programs"] if p["market"]==self.market
                 and p["family"]=="short_reversal" and p["discovery"]["kind"]=="predeclared"]
        for p in sorted((self.base/"settled").glob(seed["id"]+"_*.json"), reverse=True):
            row = research.read_sealed(p)
            if row["exit_date"]>cutoff or row["entry_date"]>=before:
                continue
            require(row["definition_hash"]==seed["definition_hash"] and row["trial_id"]==seed["id"]
                    and self.registry["inputs"][row["input_id"]]["run_id"]==row["snapshot_id"]
                    and row["due"] and row["pool"]["complete"] and row["benchmark_pct"] is not None
                    and offset(self.market,row["entry_date"],RULES["days"])==row["exit_date"],
                    "Invalid sealed historical pool")
            yield row

    def training(self, book, cutoff):
        # New cycles also consume results from this experiment. Once old programs
        # stop, the two fixed books still supply fresh non-overlapping observations.
        selected = {}
        for d in book["decisions"]:
            v = book["results"].get(d["id"])
            if v and d["exit"] <= cutoff:
                selected[d["entry"]] = (d["input"], d["exit"], v["returns"])
        before = book["decisions"][0]["entry"] if book["decisions"] else 99999999
        # A market can open between sealing the old study frame and sealing
        # this paper decision. Never recycle its earlier legacy outcome.
        reserved = {d["input"] for d in book["decisions"]}
        for row in self.prior_rows(cutoff, before):
            if len(selected)>=RULES["window"]:
                break
            if row["input_id"] in reserved:
                continue
            values = {h["code"]:h["return_pct"] for h in row["pool"]["holdings"]}
            selected[row["entry_date"]] = (row["input_id"],row["exit_date"],values)
        inputs = []
        for entry in sorted(selected)[-RULES["window"]:]:
            name, end, returns = selected[entry]
            frame = self.frame(name)
            require(returns.keys()==frame["panel"].keys() and all(v is not None for v in returns.values())
                    and next_open(self.market,instant(frame["frozen_at"])) <= entry,
                    "Training labels do not match the original opening")
            panel = rank_panel(frame)
            inputs.append(dict(id=name, entry=entry, exit=end, baskets=panel["baskets"],
                               grades=grade(panel,returns), evidence=digest(returns), returns=returns))
        return inputs


def fit(book, panels, day, when):
    """Evaluate a fixed menu, with a whole holding period between the last label and the signal."""
    last = book["cycles"][-1] if book["cycles"] else None
    if last and when-instant(last["at"]) < timedelta(days=RULES["cooldown_days"]):
        return
    cutoff = offset(panels.market, day, -RULES["embargo"])
    rows = panels.training(book, cutoff)
    if len(rows) < RULES["window"] or (last and rows[-1]["exit"] <= last["end"]):
        return
    use_pairs = any(d["exit"]<=cutoff and d["id"] in book["results"] for d in book["decisions"])
    from scripts.evolution_diagnostic import diagnostic
    cycle = choose(rows, use_pairs)
    cycle["diagnostic"] = diagnostic(rows, cycle["pick"], cutoff=cutoff)
    cycle.update(at=when.isoformat(), session=day, source=digest([r["evidence"] for r in rows]),
                 generation=2 if use_pairs else 1)
    cycle["id"] = digest(cycle)
    book["cycles"].append(cycle)


def select_period(book, panels, day, scan, clock):
    if not book["cycles"]:
        return "training"
    frame = panels.frame(f"{panels.market}_{day}")
    ranked = rank_panel(frame)
    cycle = book["cycles"][-1]
    key = cycle["pick"]
    baskets = ranked["baskets"]
    now = clock()
    require(instant(scan["frozen_at"])<=instant(frame["frozen_at"])<=now and instant(cycle["at"])<=now,
            "A paper decision needs a real new frame")
    if last_completed(panels.market,now) != day:
        return "stale"
    entry = next_open(panels.market, now)
    if book["decisions"] and (entry<book["decisions"][-1]["exit"] or
                             day<=book["decisions"][-1]["session"]):
        return "holding"
    codes = baskets[key]
    d = dict(at=now.isoformat(), source=scan["id"], input=frame["id"], frame=digest(frame),
             session=day, entry=entry, exit=offset(panels.market,entry,RULES["days"]), cycle=cycle["id"],
             pick=key, selected=codes, control=baskets[BASE], original=baskets["original"],
             changed=set(codes)!=set(baskets[BASE]))
    d["id"] = digest(d)
    book["decisions"].append(d)
    return "frozen" if d["changed"] else "control"


def outcome(d, returns, benchmark):
    """Published prices allow independent fee checks without exposing personal positions."""
    rates = {k:v["return_pct"] for k,v in returns.items()}
    def net(codes):
        return fmean(rates[c] for c in codes) if codes else 0.
    fee = RULES["stress"]/10000
    stress = fmean(((returns[c]["exit_price"]/returns[c]["entry_price"])*(1-fee)/(1+fee)-1)*100
                   if returns[c]["status"]=="matured" else 0. for c in d["selected"])
    return dict(net=net(d["selected"]), control=net(d["control"]), original=net(d["original"]),
                pool=net(rates), index=benchmark, stress=stress, returns=rates,
                fills={c:returns[c] for c in sorted(returns)})


def _verify_pending(item, codes):
    """Pending evidence is private and replayed before any additional price is accepted."""
    from math import isfinite
    def positive(x):
        return type(x) in (float, int) and isfinite(x) and x > 0
    fills = item["fills"]
    require(set(item) <= {"fills", "index_prices"} and set(fills) <= set(codes), "Invalid pending book")
    if "index_prices" in item:
        index = item["index_prices"]
        require(type(index) is list and len(index) == 2 and all(map(positive, index)), "Bad pending index")
    for h in fills.values():
        if h["status"] == "no_trade":
            require(h == dict(status="no_trade", return_pct=0.) and type(h["return_pct"]) in (int,float),
                    "Bad pending non-trade")
            continue
        require(positive(h["entry_price"]), "Bad pending purchase")
        if h["status"] in ("pending", "missing_exit"):
            require(set(h) == {"status", "entry_price", "return_pct"} and h["return_pct"] is None,
                    "Bad pending purchase")
            continue
        cost = RULES["cost"] / 10000
        require(positive(h["exit_price"]) and type(h["return_pct"]) in (int, float)
                and set(h)-{"price_evidence"} == {"status","entry_price","exit_price","return_pct"}
                and h["status"]=="matured"
                and h["return_pct"] == round(((h["exit_price"]/h["entry_price"])*(1-cost)/(1+cost)-1)*100,6),
                "Bad pending sale")


def _preserve_pending(old, state, market):
    for key, before in old.get("pending", {}).get(market, {}).items():
        after = state["books"][market]["results"].get(key) or state.get("pending", {}).get(market, {}).get(key)
        require(after is not None, "Lost partial paper evidence")
        if "index_prices" in before:
            require(after.get("index_prices") == before["index_prices"], "Changed paper benchmark")
        for code, h in before["fills"].items():
            now = after["fills"].get(code)
            require(now is not None and (now == h if h["return_pct"] is not None else
                    now.get("entry_price") == h["entry_price"]), "Changed partial paper evidence")


def settle(book, panels, stocks, indexes, through, *, quotes=None, partial=None):
    """Each completed label and the index pair survive retries for another missing symbol."""
    market = panels.market
    if partial is None:
        partial = {}
    if quotes is None:
        # Compatibility for callers providing a single original series per symbol.
        from scripts.study_pair_guard import ResearchQuotes
        quotes = ResearchQuotes(datetime.now(timezone.utc))
        for code, bars in stocks.items():
            quotes.add(dict(code=code, bars=bars, single_source=True))
    index = {v[0]:v[1] for v in indexes.get("HSI" if market=="HK" else "SPX", [])}
    due = []
    missing = {}
    for d in book["decisions"]:
        entry, end, key = d["entry"], d["exit"], d["id"]
        if entry > through:
            continue
        if key not in book["results"]:
            item = partial.setdefault(key, {"fills": {}})
            holdings, gaps = item["fills"], []
            codes = panels.frame(d["input"])["panel"]
            _verify_pending(item, codes)
            for code in sorted(codes):
                h = quotes.fill(code, entry, end if end <= through else None, holdings.get(code), RULES["cost"])
                if h["return_pct"] is not None or "entry_price" in h:
                    holdings[code] = h
                if h["return_pct"] is None:
                    gaps.append(code)
            if end > through:
                continue
            if "index_prices" not in item and index.get(entry,0)>0 and index.get(end,0)>0:
                item["index_prices"] = [index[entry],index[end]]
            _verify_pending(item, codes)
            if "index_prices" not in item:
                gaps.append("HSI" if market=="HK" else "SPX")
            if gaps:
                missing[key] = gaps
            else:
                buy, sell = item["index_prices"]
                v = outcome(d,holdings,(sell/buy-1)*100)
                v["index_prices"] = [buy,sell]
                book["results"][key] = v
                del partial[key]
        due.append({**d, "outcome":book["results"].get(d["id"])})
    for n in RULES["checkpoints"]:
        if book["checks"] and book["checks"][-1]["verdict"]=="review":
            break
        if len(due)>=n and not all(row["outcome"] for row in due[:n]):
            break
        if len(due)>=n and not any(c["n"]==n for c in book["checks"]):
            result = checkpoint(due[:n])
            result.update(evidence=digest(due[:n]))
            book["checks"].append(result)
            if result["verdict"]=="review":
                break
    return missing


def advance(archive, previous, data, mode, clock, statuses, *, cash_provider=None):
    from scripts.verify_evolution import verify
    state = check_backup(archive, previous)
    registry = research.load_state(archive)
    tracking = read(data/"tracking.json")
    research_report = read(data/"research.json")
    scan = tracking["archives"][-1]
    from scripts.study_reports import verified_markets
    eligible = verified_markets(data, mode=="scan")
    prior = read(previous/"tracking.json")
    if mode=="scan":
        require(scan["id"] not in {s["id"] for s in prior["archives"]} and scan["complete_candidates"]
                and scan["provenance"]=="prospective", "No new source for paper screening")
    legacy_audit(archive, registry, state["audit"])
    now = clock()
    require(instant(tracking["generated_at"])<=now and instant(research_report["generated_at"])<=now,
            "Study timestamp is ahead of audit")
    if (previous/FILE).exists():
        require(instant(read(previous/FILE)["generated_at"])<=now, "Evolution clock regressed")
    from scripts.study_pair_guard import research_quotes
    members = {v["code"] for m in MARKETS for v in registry["universes"][m]["members"]}
    from scripts.site_price_audit import Audit
    quotes = research_quotes(data/"history", archive/"research/prices", now, members)
    quotes.audit = Audit(archive/"evolution", now, provider=cash_provider)
    indexes = {k:v["bars"] for k,v in read(data/"history/index.json")["indexes"].items()}
    markets = {}
    for m in MARKETS:
        panels = Panels(archive, registry, m)
        book = state["books"][m]
        quality, = [q for q in research_report["quality"] if q["market"]==m]
        through = tracking["settled_through"][m]
        require(through<=last_completed(m,now), "Settlement clock is in the future")
        pending = state.setdefault("pending", {}).setdefault(m, {})
        missing = settle(book,panels,{},indexes,through,quotes=quotes,partial=pending)
        day = quality["session"]
        active = statuses["research"]=="updated"
        if not active:
            stage = "retained"
        elif day != through or day != last_completed(m, now):
            stage = "stale"
        else:
            # A suspect new panel in one market should never erase earlier
            # settlements or prevent a verified decision in the other.
            lengths = (len(book["cycles"]),len(book["decisions"]))
            try:
                fit(book,panels,day,now)
                if mode!="scan":
                    stage = "settle" if mode=="settle" else "failed"
                elif m not in eligible:
                    stage = "unavailable"
                elif quality["status"]!="ready":
                    stage = "coverage"
                elif quality["already_frozen"]:
                    stage = "duplicate"
                else:
                    stage = select_period(book,panels,day,scan,clock)
            except (ValueError, KeyError, TypeError, IndexError, ArithmeticError, OSError) as exc:
                del book["cycles"][lengths[0]:]
                del book["decisions"][lengths[1]:]
                print(f"::warning::{m} signal under review ({type(exc).__name__})")
                stage = "suspect"
        from scripts.site_mining import run as try_formulas
        mining_status = try_formulas(book,panels,stage,clock)
        print(m,"formula search",mining_status,flush=True)
        markets[m] = dict(**book, stage=stage, mining_status=mining_status, missing=missing, through=through, session=day,
                          valid=quality["valid"], total=quality["total"])
        if book["decisions"]:
            markets[m]["train_after"] = offset(m,book["decisions"][-1]["exit"],RULES["embargo"])
    report = dict(schema=1, definition=DEFINITION, generated_at=clock().isoformat(), mode=mode,
                  source=scan["id"], scan_at=scan["frozen_at"], tracking_at=tracking["generated_at"],
                  studies={key:dict(status=statuses[key],at=read(data/(key+".json"))["generated_at"])
                           for key in ("lab","research","long_research")},
                  audit=state["audit"], markets=markets)
    verify(report)
    write_json(archive/STATE,dict(state=state,hash=digest(state)))
    write_json(data/FILE,report)
    return report
