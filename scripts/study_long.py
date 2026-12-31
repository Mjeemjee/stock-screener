"""Keep the v2 long-horizon definition and settled evidence while updating prices."""
from pathlib import Path
from statistics import fmean

from screener import long_horizon as study
from screener.daily_bars import detect_split_jumps, detect_single_day_spikes
from scripts.study_pairs import merge_pairs, long_pending
from screener.factor_research import read_sealed, sealed
from screener.risk import load_histories
from screener.tracking import freeze_snapshot, read_archives, instant, write_json
from scripts.site_tracking import load
from scripts.verify_tracking_delivery import require
from scripts import study_quotes


def retain(old, row):
    require(all(old[k]==row[k] for k in ("id","market","frozen_at","entry_date","exit_date"))
            and (not old["due"] or row["due"]), "Long study clock drift")
    if old["benchmark_pct"] is not None:
        row["benchmark_pct"] = old["benchmark_pct"]
    for key in (*study.VARIANTS,"stress"):
        before = old[key] if key=="stress" else old["baskets"][key]
        after = row[key] if key=="stress" else row["baskets"][key]
        require([h["code"] for h in before["holdings"]]==[h["code"] for h in after["holdings"]],
                "Long study basket drift")
        for j,h in enumerate(before["holdings"]):
            if h["return_pct"] is not None:
                after["holdings"][j] = h
            elif "entry_price" in h and after["holdings"][j]["status"] in ("no_trade","missing_entry"):
                after["holdings"][j] = dict(code=h["code"], status="missing_exit" if row["due"] else "pending",
                                             entry_price=h["entry_price"], return_pct=None)
        if before["complete"]:
            after.update(before)
        else:
            gains = [h["return_pct"] for h in after["holdings"]]
            after["complete"] = row["due"] and bool(gains) and None not in gains
            after["return_pct"] = fmean(gains) if after["complete"] else None


def run(archive, history, previous, output, clock, *, new_scan, refresh=True):
    past = load(previous/"long_research.json")
    directory = Path(archive)/"long_study"
    members = load(study.UNIVERSE)
    definition = dict(policy=study.POLICY, members=members, engine=study.V2_ENGINE)
    key = study.digest(definition)
    require(read_sealed(directory/"definition.json")==definition and past["definition_hash"]==key,
            "Long-horizon experiment changed")
    if refresh:
        coverage = study_quotes.refresh(archive,history,clock(),budget=96,seconds=115,prior=past["cohorts"])
        print("Long study quote coverage:",coverage,flush=True)
    stocks, indexes = load_histories(history)
    now = clock()
    require(instant(past["generated_at"])<=now, "Long-horizon clock regression")
    records = read_archives(directory)
    pairs = long_pending(directory)
    from scripts.study_pair_guard import load_sources, whole
    sources = load_sources(history, directory/"prices", now, long=True, symbols=set(pairs))
    quality = {}
    through = load(output/"tracking.json")["settled_through"]
    from scripts.study_reports import verified_markets
    active = verified_markets(output,new_scan)
    for m, names in members.items():
        session = study.last_completed(m, now)
        valid = {}
        for member in names:
            code = member["code"]
            path = directory/"prices"/(code+".json")
            node = load(path) if path.is_file() else {"bars":[]}
            old = node["bars"]
            bars = merge_pairs(study_quotes._historical(old,m,now),
                               study_quotes._historical(stocks.get(code),m,now), pairs[code])
            stocks[code] = bars
            if bars and bars!=old:
                if node.pop("single_source", False):
                    node["settlement_bars"] = old
                write_json(path, dict(node, bars=bars))
            if not detect_split_jumps(bars) and not detect_single_day_spikes(bars):
                valid[code]=bars
        chosen, quality[m], inputs = study.signal(valid,names,m,session)
        own = [study.cohort_dates(r)[1] for r in records if r["payload"]["market"]==m]
        stamp = clock()
        if (m not in active or quality[m]["status"]!="ready" or session!=through[m]
                or study.last_completed(m,stamp)!=session
                or own and study.next_entry(m,stamp)<max(own)):
            continue
        # Capture after all input retrieval and signal computation, never at job start.
        payload = dict(generated_at=stamp.isoformat(),strategies=[],market=m,selected=chosen,
                       input_session=session,inputs=inputs,definition_hash=key)
        freeze_snapshot(payload,directory,frozen_at=stamp)
    records = read_archives(directory)
    prior = {r["id"]:r for r in past["cohorts"]}
    require(prior.keys() <= {r["id"] for r in records}
            and all(r["payload"]["definition_hash"]==key for r in records), "Long study lost evidence")
    # Evaluate through completed sessions only. Separate calculation from sealing
    # so that a partially observed basket retains every already published fill.
    rows = []
    tmp = directory.parent/"long_calculation"
    for record in records:
        m = record["payload"]["market"]
        asof = study.calendar(m).session_close(str(through[m])).to_pydatetime()
        require(asof<=now,"Future long study quote")
        path = directory/"settled"/(record["id"]+".json")
        if path.is_file():
            row = read_sealed(path)
            if record["id"] in prior:
                old = prior[record["id"]]
                if old["due"] and old["benchmark_pct"] is not None and all(b["complete"] for b in old["baskets"].values()):
                    require(row==old, "Changed completed long evidence")
        else:
            entry,end = study.cohort_dates(record)
            # Do not turn a suspected change in adjustment basis into a result.
            safe = {}
            for code in {c for group in record["payload"]["selected"].values() for c in group}:
                bars = whole(sources, code, entry, end if end <= through[m] else None)
                pair = [b for b in bars if entry <= b[0] <= end]
                if not detect_split_jumps(pair) and not detect_single_day_spikes(pair):
                    safe[code] = bars
            row, = study.evaluate([record], safe, indexes, tmp, asof)
            if record["id"] in prior:
                retain(prior[record["id"]],row)
            if (row["due"] and all(v["complete"] for v in row["baskets"].values())
                    and row["benchmark_pct"] is not None and row["stress"]["complete"]):
                sealed(path,row)
        require(row["id"]==record["id"] and row["market"]==m
                and (row["entry_date"], row["exit_date"])==study.cohort_dates(record), "Mismatched long window")
        rows.append(row)
    markets = []
    for m in members:
        own = [r for r in rows if r["market"]==m]
        require(all(a["exit_date"]<=b["entry_date"] for a,b in zip(own,own[1:])),"Overlapping long accounts")
        markets.append(dict(market=m,quality=quality[m],metrics=study.metrics(own),latest=own[-1] if own else None))
    result = dict(schema_version=1,generated_at=clock().isoformat(),definition_hash=key,
                  policy=study.POLICY,markets=markets,cohorts=rows,historical=past["historical"])
    write_json(output/"long_research.json", result)
    return result
