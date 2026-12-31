"""Refresh already registered paper studies in a caller-owned staging archive.

No model, provider, trading or owner-review calls. Keep these adapters outside
screener/ because its source is part of the frozen screening version.
"""
import json
from pathlib import Path

from screener import factor_research as research
from screener import research_lab as branches
from screener import research_review, research_signals, research_validation
from scripts.study_pairs import merge_pairs, pending
from scripts.study_pair_guard import research_quotes
from screener.risk import completed_bars, load_histories, session_closes
from screener.tracking import instant, read_archives, strategy_version, write_json
from scripts.site_market import accepted


def verified_markets(output, new_scan):
    if not new_scan:
        return ()
    report = Path(output)/"screener_results.json"
    _require(report.is_file(), "Missing verified regional source")
    result = _read(report)
    _require(result.get("data_quality",{}).get("verified_markets"), "Missing regional evidence")
    return accepted({"payload":result})


def _read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _before(archive, previous, now, name, registry, engine):
    path = archive / name
    _require((path / "state.json").is_file(), f"Missing {name} state")
    old = _read(previous / f"{name}.json")
    state = engine.load_state(archive)
    _require(instant(old["generated_at"]) <= now, f"{name} clock moved backwards")
    _require(old["policy_hash"] == state["policy_hash"] and old["policy"] == engine.policy(),
             f"{name} policy changed")
    _require(state["events"][:len(old["events"])] == old["events"], f"{name} event history regressed")
    current = {p["id"]: p for p in state[registry]}
    _require(len({p["id"] for p in old[registry]}) == len(old[registry]), "Duplicate study in report")
    for item in old[registry]:
        trial = current.get(item["id"])
        _require(trial and trial["definition_hash"] == item["definition_hash"] and
                 branches.digest({k: item[k] for k in engine.CORE}) == trial["definition_hash"],
                 f"{name} study changed or missing")
        _require(trial["last_checkpoint"] >= item["last_checkpoint"] and
                 trial["assessments"][:len(item["assessments"])] == item["assessments"],
                 f"{name} evidence regressed")
        if item["status"] != trial["status"]:
            field = "trial_id" if name == "lab" else "program_id"
            extra = state["events"][len(old["events"]):]
            _require(any(e.get(field) == item["id"] for e in extra), "Unexplained study status change")
    for item in current.values():
        _require(instant(item["created_at"]) <= now, "Study definition is from the future")
        for evidence in item["assessments"]:
            path = archive / name / "evidence" / (evidence["hash"] + ".json")
            if name == "lab":
                data = _read(path)
                _require(data["assessment"] == evidence and branches.digest(data["cohorts"]) == evidence["cohort_hash"]
                         and branches.digest({k: v for k, v in evidence.items() if k != "hash"}) == evidence["hash"],
                         "Invalid lab assessment")
            else:
                data = research.read_sealed(path)
                _require(branches.digest(data) == evidence["hash"] and
                         {k: data[k] for k in evidence if k != "hash"} == {k: v for k, v in evidence.items() if k != "hash"},
                         "Invalid factor assessment")
    return old, state


def _closed(indexes, now):
    result = {}
    for market, symbol in (("US", "SPX"), ("HK", "HSI")):
        closes = session_closes(market)
        result[symbol] = [b for b in indexes.get(symbol, []) if b[0] in closes and closes[b[0]] <= now]
    return result


def _index(rows):
    unique = {(row["trial_id"], row["entry_date"]): row for row in rows}
    _require(len(unique) == len(rows), "Duplicate study entry")
    return unique


def _compare(old, rows, baskets):
    prior, current = _index(old["observations"]), _index(rows)
    _require(prior.keys() <= current.keys(), "Missing frozen observation")
    for key, a in prior.items():
        b = current[key]
        _require(all(a.get(k) == b.get(k) for k in ("snapshot_id", "definition_hash", "input_id", "frozen_at", "exit_date"))
                 and (not a["due"] or b["due"]), "Study dates or definition changed")
        for k in baskets:
            _require(a[k]["count"] == b[k]["count"] and
                     [h["code"] for h in a[k]["holdings"]] == [h["code"] for h in b[k]["holdings"]],
                     "Study selection changed")
    return prior


def _complete(row, baskets):
    return row["due"] and row["benchmark_pct"] is not None and all(row[k]["complete"] for k in baskets)


def _factor_proof(base, state, old, now):
    _require(old["engine_version"] == research.engine_version() and old["features"] == research_signals.FEATURES,
             "Factor engine changed")
    _require(old["searches"] == state["searches"] and
             old["universes"] == list(state["universes"].values()), "Search or pool history changed")
    for search in state["searches"]:
        proof = research.read_sealed(base / "searches" / (search["hash"] + ".json"))
        _require(proof["search"] == search and branches.digest(proof["cohorts"]) == search["cohort_hash"],
                 "Search evidence changed")
    for call in old.get("model_research", {}).get("calls", []):
        request = research.read_sealed(base / "ai_requests" / (call["id"] + ".request.json"))
        _require(branches.digest(request) == call["id"] and request["parent_id"] == call["parent_id"] and
                 request["at"] == call["at"], "Model request missing or changed")
        if call["status"] != "interrupted":
            result = research.read_sealed(base / "ai_requests" / (call["id"] + ".result.json"))
            _require(result["status"] == call["status"] and result["request_hash"] == call["id"],
                     "Model result changed")
    runs = read_archives(base / "runs")
    _require(len(runs) == len(state["inputs"]), "Research input count changed")
    for run in runs:
        ctx = run["payload"]["research"]
        binding = state["inputs"].get(ctx["input_id"])
        _require(instant(run["frozen_at"]) <= now and
                 binding == {"run_id": run["id"], "hash": ctx["input_hash"]}, "Invalid research input binding")
    for row in old["observations"]:
        if _complete(row, ("branch", "parent", "pool")):
            _require((base / "settled" / f"{row['trial_id']}_{row['entry_date']}.json").is_file(),
                     "Missing sealed factor settlement")


def _quality_only(state, stocks, now):
    """Report today's coverage without turning a repair into a decision."""
    quality = []
    rules = research.policy()
    for market, universe in state["universes"].items():
        day = research_validation.last_completed(market, now)
        members = universe["members"]
        panel, missing, _ = research_validation.panel_at(members, stocks, market, day)
        coverage = len(panel) / len(members)
        ready = len(panel) >= rules["min_cross_section"] and coverage >= rules["min_data_coverage"]
        quality.append(dict(market=market, session=day, valid=len(panel), total=len(members),
                            coverage=coverage, missing=missing, status="ready" if ready else "insufficient_data",
                            already_frozen=f"{market}_{day}" in state["inputs"]))
    return quality


def factor_prices(state, archive, history, now, repaired=(), pairs=None, *, quotes=None):
    """Preserve repaired exact dates when a bulk update replaces the rolling window."""
    stocks, indexes = load_histories(history)
    members = [m["code"] for u in state["universes"].values() for m in u["members"]]
    if quotes is None:
        quotes = research_quotes(history, archive / "research/prices", now, set(members))
    prices = {}
    for code in members:
        path = archive / "research/prices" / (code + ".json")
        saved = _read(path) if path.is_file() else {"bars": [], "code": code}
        _require(saved["code"] == code, "Mismatched fixed-pool price file")
        market = code.split(".")[0]
        cached = completed_bars(saved["bars"], market, now)
        incoming = completed_bars(stocks.get(code, []), market, now)
        # fix_quotes has already reconciled the full current series and checked
        # both ends of the pair. A second equal-tail merge could undo its entry.
        protect = sorted([list(p) for p in (pairs.get(code, ()) if pairs is not None else
                                               saved.get("pending_pairs", ()))])
        prices[code] = cached if code in repaired else merge_pairs(cached, incoming, protect)
        # Do not erase an older intact pair on a later rolling refresh.
        saved_raw = saved["bars"] if saved.get("single_source") is True else saved.get("settlement_bars")
        raw = (completed_bars(saved_raw, market, now) if protect and saved_raw else []) or quotes.latest(code)
        evidence = quotes.evidence(code, protect, raw, prices[code])
        fields = ("single_source", "settlement_bars", "volume_flags")
        if prices[code] and (prices[code] != saved["bars"] or protect != saved.get("pending_pairs", [])
                             or any(saved.get(k) != evidence.get(k) for k in fields)):
            write_json(path, dict(code=code, observed_at=now.isoformat(), bars=prices[code],
                                  pending_pairs=protect, **evidence))
    return prices, indexes


def _factor_rows(state, archive, old, quotes, indexes, now):
    """Read identities without allowing evaluate_record to auto-seal unverified chart prices."""
    baskets = ("branch", "parent", "pool")
    rows = research.observations(state, archive, {}, _closed(indexes, now), now)
    previous = _compare(old, rows, baskets)
    base = archive / "research"
    programs = {p["id"]: p for p in state["programs"]}
    cost = research.policy()["cost_bps"]
    frames = {}
    for row in rows:
        start = row["entry_date"]
        end = row["exit_date"] if row["due"] else None
        before = previous.get((row["trial_id"], start))
        path = base / "settled" / f"{row['trial_id']}_{start}.json"
        sealed = path.exists()
        if before and before["benchmark_pct"] is not None:
            _require(not sealed or row["benchmark_pct"] == before["benchmark_pct"],
                     "Recorded factor benchmark changed")
            row["benchmark_pct"] = before["benchmark_pct"]
        for side in baskets:
            basket = row[side]
            if not basket["count"]:
                continue
            for i, h in enumerate(basket["holdings"]):
                prior = before[side]["holdings"][i] if before else None
                if sealed:
                    if prior and (prior["return_pct"] is not None or "entry_price" in prior):
                        _require((h == prior if prior["return_pct"] is not None else
                                  h.get("entry_price") == prior["entry_price"]), "Recorded factor fill changed")
                    continue
                if not end and h["status"] == "pending" and not prior:
                    continue
                code = h["code"]
                fill = quotes.fill(code, start, end, prior, cost)
                if not end and h["status"] == "pending" and fill["status"] == "missing_entry":
                    continue
                basket["holdings"][i] = dict(code=code, **fill)
            if not sealed:
                known = [h["return_pct"] for h in basket["holdings"] if h["return_pct"] is not None]
                done = row["due"] and len(known) == basket["count"]
                basket.update(known_count=len(known), complete=done,
                              return_pct=round(sum(known) / len(known), 6) if done else None)
        if sealed or not row["due"]:
            continue
        program, name = programs[row["trial_id"]], row["input_id"]
        if name not in frames:
            frames[name] = research.read_sealed(base / "inputs" / (name + ".json"))["panel"]
        row.update(research_validation.diagnostics(program, frames[name], row["pool"], program["controls"]))
        if _complete(row, baskets):
            research.sealed(path, row)
    return rows


def factor(archive: Path, history: Path, previous: Path, output: Path, now, *, new_scan=True,
           repaired=(), cash_provider=None):
    """Update factor-v1 observations without running discovery or contacting DeepSeek."""
    old, state = _before(archive, previous, now, "research", "programs", research)
    base = archive / "research"
    _factor_proof(base, state, old, now)
    evo = previous / "evolution.json"
    pairs = pending(old, _read(evo) if evo.is_file() else None)
    members = {v["code"] for u in state["universes"].values() for v in u["members"]}
    from scripts.site_price_audit import Audit, verify_study
    quotes = research_quotes(history, base / "prices", now, members)
    quotes.audit = Audit(base, now, provider=cash_provider)
    _, indexes = factor_prices(state, archive, history, now, repaired, pairs, quotes=quotes)
    stocks = {code: quotes.panel(code) for code in members}
    active = verified_markets(output, new_scan)
    if active:
        all_pools = state["universes"]
        state["universes"] = {m:u for m,u in all_pools.items() if m in active}
        try:
            fresh = research.freeze_inputs(state, archive, stocks, now)
        finally:
            state["universes"] = all_pools
        by_market = {v["market"]:v for v in fresh}
        quality = [by_market.get(q["market"],q) for q in _quality_only(state,stocks,now)]
    else:
        quality = _quality_only(state, stocks, now)
    rows = _factor_rows(state, archive, old, quotes, indexes, now)
    verify_study(rows, base, research.policy()["cost_bps"])
    public = [{k: v for k, v in row.items() if k not in ("selected", "control_correlations")} for row in rows]
    baskets = ("branch", "parent", "pool")
    prior = _compare(old, public, baskets)
    for row in public:
        before = prior.get((row["trial_id"], row["entry_date"]))
        if before and _complete(before, baskets):
            _require(before == row, "Frozen factor result changed")
    research.checkpoints(state, rows, archive, now)
    for program in state["programs"]:
        path = base / "diagnostics" / (program["id"] + ".json")
        program["historical"] = research.read_sealed(path)
        own = [r for r in rows if r["trial_id"] == program["id"]]
        program["latest_selection"] = own[-1]["selected"] if own else []
        program["latest_frozen_at"] = own[-1]["frozen_at"] if own else None
    research.save_state(archive, state)
    report = dict(schema_version=1, generated_at=now.isoformat(), policy=research.policy(),
                  policy_hash=state["policy_hash"], engine_version=research.engine_version(),
                  universes=list(state["universes"].values()), features=research_signals.FEATURES,
                  quality=quality, programs=state["programs"], observations=public, events=state["events"],
                  searches=state["searches"], review_workflow=research.WORKFLOW, generator=old["generator"],
                  model_connected=old["model_connected"])
    if "model_research" in old:
        report["model_research"] = old["model_research"]
    report = research_review.enrich(report)
    write_json(output / "research.json", report)
    return report


def _lab_rows(archive, history, old, now):
    from scripts.site_events import protect_lab
    from scripts.study_pair_guard import load_sources, lab_observations
    _, indexes = load_histories(history)
    sources = load_sources(history, archive / "prices", now)
    # The engine supplies frozen identities and clocks. Price evidence is applied per window.
    rows = branches.observations(archive, {}, _closed(indexes, now), now)
    _compare(old, rows, ("branch", "parent"))
    lab_observations(rows, old, sources)
    protect_lab(rows, read_archives(archive / "lab"))
    baskets = ("branch", "parent")
    prior = _compare(old, rows, baskets)
    for row in rows:
        before = prior.get((row["trial_id"], row["entry_date"]))
        path = archive / "lab/settled" / f"{row['trial_id']}_{row['entry_date']}.json"
        if before and before["due"]:
            for k in baskets:
                if before[k]["complete"]:
                    row[k] = before[k]
                else:
                    # Protect individually settled stocks even if a sibling
                    # was missing. Never use a smaller basket as the divisor.
                    basket = row[k]
                    for i, hit in enumerate(before[k]["holdings"]):
                        if hit["return_pct"] is not None:
                            basket["holdings"][i] = hit
                    known = [h["return_pct"] for h in basket["holdings"] if h["return_pct"] is not None]
                    basket["known_count"] = len(known)
                    basket["complete"] = len(known) == basket["count"]
                    basket["return_pct"] = round(sum(known) / len(known), 6) if known and basket["complete"] else None
            if before["benchmark_pct"] is not None:
                row["benchmark_pct"] = before["benchmark_pct"]
        if path.exists():
            fixed = research.read_sealed(path)
            _compare({"observations": [fixed]}, [row], baskets)
            _require(_complete(fixed, baskets) and
                     (not before or not _complete(before, baskets) or fixed == before), "Lab settlement changed")
            row.update(fixed)
        elif _complete(row, baskets):
            research.sealed(path, row)
    return rows


def _checkpoint(archive, state, trial, rows, rules, now):
    # branches.update_lab recomputes every historic price. Keep its original
    # evidence format and decision gates, but evaluate these fixed rows instead.
    own = [r for r in rows if r["trial_id"] == trial["id"]]
    trial["metrics"] = branches.metrics(own, rules)
    if trial["status"] != "testing":
        return
    due = [r for r in own if r["due"]]
    for n in rules["checkpoints"]:
        if n <= trial["last_checkpoint"] or len(due) < n:
            continue
        selected = due[:n]
        values = branches.metrics(selected, rules)
        passed = branches.gates(values, rules)
        evidence = dict(checkpoint=n, metrics=values, gates=passed, snapshot_ids=[r["snapshot_id"] for r in selected],
                        cohort_hash=branches.digest(selected), definition_hash=trial["definition_hash"],
                        policy_hash=state["policy_hash"])
        evidence["hash"] = branches.digest(evidence)
        path = archive / "lab/evidence" / (evidence["hash"] + ".json")
        fixed = {"assessment": evidence, "cohorts": selected}
        if path.exists():
            _require(_read(path) == fixed, "Conflicting lab assessment")
        else:
            write_json(path, fixed)
        trial["assessments"].append(evidence)
        trial["last_checkpoint"] = n
        if all(passed.values()):
            trial["status"] = "review"
        elif n == max(rules["checkpoints"]):
            trial["status"] = "rejected"
        branches.event(state, trial["id"], "assessed", now, checkpoint=n, status=trial["status"],
                       evidence_hash=evidence["hash"])
        if trial["status"] != "testing":
            break


def _parents(source, tracking, rules, issuer_dates=None):
    from scripts.site_events import blocked
    for strategy in source["payload"]["strategies"]:
        meta = strategy["meta"]
        for market, params in meta.get("market_params", {}).items():
            if market not in accepted(source):
                continue
            unique = {}
            for row in tracking["evaluations"]:
                if (row["prospective"] and row["horizon"] == rules["horizon"] and row["market"] == market and
                        row["strategy_id"] == meta["id"] and row["strategy_version"] == source["strategy_version"]):
                    unique.setdefault(row["scheduled_entry_date"], row)
            count = sum(r["baskets"]["selected"]["complete"] and r["benchmark_pct"] is not None
                        and not any(h["code"]=="US.NWE" and h.get("status")!="no_trade"
                                    and blocked(issuer_dates or {}, r, h["code"], r.get("exit_date"))
                                    for h in r["baskets"]["selected"]["holdings"])
                        for r in unique.values())
            yield dict(id="root_" + branches.digest([meta["id"], market, source["strategy_version"], params])[:16],
                       root_id=meta["id"], name=meta["name"], generation=0, market=market,
                       source_version=source["strategy_version"], base_params=params, params=params, matured=count,
                       supported=bool(branches.alternatives(meta["id"], params)))


def lab(archive: Path, history: Path, previous: Path, output: Path, now, *, new_scan=False):
    """Settle branch experiments. Only a newly frozen site list may be consumed."""
    old, state = _before(archive, previous, now, "lab", "trials", branches)
    tracking = _read(output / "tracking.json")
    earlier = _read(previous / "tracking.json")
    records = read_archives(archive)
    public = {r["id"]: r for r in tracking["archives"]}
    _require(len(public) == len(records) == len(tracking["archives"]) and
             all(r["id"] in public and all(public[r["id"]][k] == r[k] for k in
                 ("provenance", "strategy_version", "frozen_at")) for r in records), "Tracking archive mismatch")
    _require(instant(earlier["generated_at"]) <= instant(tracking["generated_at"]) <= now and
             all(public.get(r["id"]) == r for r in earlier["archives"]), "Tracking history regressed")
    source = next(r for r in reversed(records) if r["provenance"] == "prospective")
    _require(instant(source["frozen_at"]) <= now, "Future lab source")
    known = {r["id"] for r in earlier["archives"]}
    runs = read_archives(archive / "lab")
    processed = {r["payload"]["lab"]["source_id"]: r["id"] for r in runs}
    _require(len(processed) == len(runs) and processed == state["processed_sources"] and processed.keys() <= public.keys(),
             "Lab sources changed")
    active = strategy_version()
    for trial in state["trials"]:
        if trial["status"] in ("testing", "review") and trial["source_version"] != active:
            trial["status"] = "paused"
            branches.event(state, trial["id"], "paused", now, reason="母策略源码版本已变化")
    branches.save_state(archive, state)
    consume = new_scan and source["id"] not in known
    if consume:
        _require(source["strategy_version"] == active and source["complete_candidates"], "Invalid new lab source")
        # Never freeze an empty HK control when only US was scanned, or vice versa.
        # The original prepare routine uses only the trials in its stored state.
        # This directory is disposable until the complete section passes review.
        eligible = accepted(source)
        order = state["trials"]
        state["trials"] = [t for t in order if t["market"] in eligible]
        branches.save_state(archive,state)
        state = branches.prepare(records, archive, now)
        keep = {t["id"]:t for t in state["trials"]}
        state["trials"] = [keep.get(t["id"],t) for t in order]
        branches.save_state(archive,state)
    rows = _lab_rows(archive, history, old, now)
    definitions = {p["id"]: p["definition_hash"] for p in state["trials"]}
    _require(all(definitions.get(r["trial_id"]) == r["definition_hash"] for r in rows), "Unknown lab definition")
    rules = branches.policy()
    for trial in state["trials"]:
        _checkpoint(archive, state, trial, rows, rules, now)
    from scripts.site_events import issuer_rules
    parents = list(_parents(source, tracking, rules, issuer_rules(records)))
    if consume:
        for p in parents:
            if p["matured"] >= rules["spawn_after"] and p["source_version"] == active:
                branches.spawn(state, p, now, rules)
        for trial in list(state["trials"]):
            if trial["status"] == "review":
                if trial["market"] in accepted(source):
                    branches.spawn(state, trial, now, rules)
    branches.save_state(archive, state)
    report = dict(schema_version=1, generated_at=now.isoformat(timespec="seconds"), policy=rules,
                  policy_hash=state["policy_hash"], parents=parents, trials=state["trials"],
                  events=state["events"], observations=rows, review_workflow=old["review_workflow"])
    write_json(output / "lab.json", report)
    return report
