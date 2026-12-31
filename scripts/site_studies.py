"""Optional, failure-isolated paper reports after the daily ranking and settlement.

Each writer gets only its own disposable copy. A killed calculation cannot
publish a half-written report. Restoration and the core site never call a model.
"""
import argparse
from scripts.study_queue import DEFERRED, dispatch
from datetime import datetime, timezone
import os
from pathlib import Path
import shutil
import tempfile
import time
import traceback

from screener.daily_bars import price_rows
from screener.risk import completed_bars, load_histories
from screener.tracking import ARCHIVE_DIR, instant, write_json
from scripts.site_tracking import DATA, PREVIOUS, load
from scripts.study_pairs import merge_pairs, pending
from scripts.verify_tracking_delivery import require

SECTIONS = {"lab":"lab", "research":"research", "long_research":"long_study", "evolution":"evolution"}


def note(message):
    print(message, flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as f:
            f.write(message+"\n\n")


def utc():
    return datetime.now(timezone.utc)


def fix_quotes(archive, history, previous, kind, now, *, fetch=None):
    """Refresh missing fixed-pool data independently, never the original ranking or tracking cache."""
    from scripts import study_quotes
    from screener.research_validation import last_completed
    from screener.tracking import HORIZONS
    old = load(previous/(kind+".json"))
    evo = previous/"evolution.json"
    pairs = pending(old, load(evo) if kind=="research" and evo.exists() else None)
    stocks,_ = load_histories(history)
    items = {}
    needed, recorded, alternate = {}, {}, set()
    if kind == "research":
        from scripts.study_pair_guard import research_quotes
        members = {m["code"] for u in old["universes"] for m in u["members"]}
        quotes = research_quotes(history, archive/"research/prices", now, members)
        for u in old["universes"]:
            for member in u["members"]:
                code = member["code"]
                path = archive/"research/prices"/(code+".json")
                cached = load(path)["bars"] if path.is_file() else []
                stock = merge_pairs(completed_bars(cached,code[:2],now),
                                    completed_bars(stocks.get(code,[]),code[:2],now), pairs[code])
                items[code] = stock
                verified = quotes.latest(code)
                if (not verified or verified[-1][0] < last_completed(u["market"],now)
                        or (len(stock) >= 61 and not quotes.panel(code))):
                    needed[code]={}
    else:
        from scripts.study_pair_guard import load_sources, whole
        sources = load_sources(history, archive/"prices", now, symbols=set(pairs))
        for path in (archive/"prices").glob("*.json"):
            row = load(path)
            code = row["code"]
            stocks[code] = merge_pairs(row["bars"], stocks.get(code,[]), pairs[code])
        items = stocks
    for row in old["observations"]:
        for name in ("branch","parent","pool"):
            for h in row.get(name,{}).get("holdings",[]):
                if h["return_pct"] is not None:
                    continue
                code = h["code"]
                if row["exit_date"] > last_completed(code[:2],now):
                    continue
                entry, end = row["entry_date"], row["exit_date"]
                if not (whole(sources,code,entry,end,h) if kind=="lab" else quotes.pair(code,entry,end,h)):
                    req = needed.setdefault(code,{})
                    req[entry] = req.get(entry,False) or (kind=="research" and "entry_price" in h)
                    req[end] = True
                    if kind=="research" and "entry_price" in h:
                        recorded.setdefault(code,{})[entry] = h["entry_price"]
    # Missing prices for an adaptive book can still need a retry after the
    # original six trials have ended. Obtain the entire pair from one provider.
    if kind=="research" and (previous/"evolution.json").exists():
        for book in load(previous/"evolution.json")["markets"].values():
            for d in book["decisions"]:
                if d["id"] in book["results"] or d["exit"]>last_completed(d["input"][:2],now):
                    continue
                for code in items:
                    gaps = book.get("missing", {}).get(d["id"])
                    if gaps is not None and code not in gaps:
                        continue
                    if code.startswith(d["input"][:2]+".") and (gaps or not quotes.pair(code,d["entry"],d["exit"])):
                        req = needed.setdefault(code,{})
                        if gaps:
                            alternate.add(code)
                        req.setdefault(d["entry"], False)
                        req[d["exit"]] = True
    limit = time.monotonic()+55
    def download(code):
        if time.monotonic()>=limit:
            return DEFERRED
        try:
            deadline = min(limit,time.monotonic()+13)
            bars = None
            needs_window = kind=="research" and bool(needed[code])
            pair_deadline = min(deadline, time.monotonic()+8) if needs_window else deadline
            if code in alternate and fetch is None:
                # The previous complete-looking feed did not close the paper book.
                # Give an independent original reply the first chance on a retry.
                bars = study_quotes._primary(code,needed[code],min(deadline,time.monotonic()+5),now)
            source = fetch or study_quotes._study_fetch
            if not bars:
                bars = source(code, required=needed[code], deadline=pair_deadline, now=now)
            # A permanently missing old open must not make a new complete
            # series unusable. Keep the raw reply separate from the chart.
            raw = study_quotes._safe(bars,code[:2],now,{})
            bars = study_quotes._safe(raw,code[:2],now,needed[code])
            if needs_window and not bars and time.monotonic() < deadline:
                # An injected provider returns its original unfiltered series.
                # Online sources enforce required dates before returning data.
                if not raw:
                    raw = study_quotes._safe(source(code, required={}, deadline=deadline, now=now),
                                             code[:2],now,{})
                if raw:
                    rows = price_rows(raw)
                    # A disputed zero at a required sale is still a conflict.
                    # A missing date remains unknown even if the next pair closes.
                    blocked = {d for d,trade in needed[code].items()
                               if d not in rows or (trade and not rows[d][5])}
                    recent = (len(raw)>=61 and raw[-1][0]==last_completed(code[:2],now)
                              and all(v[5]>0 for v in raw[-61:]))
                    other_pair = any(a in rows and b in rows and rows[b][5]>0
                                     and a in needed[code] and b in needed[code]
                                     and a not in blocked and b not in blocked for a,b in pairs[code])
                    if blocked and (recent or other_pair):
                        bars = raw
            if not bars or time.monotonic() > deadline:
                return None
            if kind=="research":
                rows = price_rows(bars)
                quotes.observe(code,rows)
                opens = recorded.get(code,{})
                def matches(reply):
                    return sum(day in reply and reply[day][1]==op for day,op in opens.items())
                if opens and fetch is None and code not in alternate and matches(rows)<len(opens) and time.monotonic()<deadline:
                    # A provider may restate adjusted prices. Try a different complete
                    # series before retaining an unresolved opening for another run.
                    try:
                        backup = study_quotes._primary(code,needed[code],deadline,now)
                        backup = study_quotes._safe(backup,code[:2],now,needed[code])
                        other = price_rows(backup)
                        if backup and time.monotonic()<=deadline:
                            quotes.observe(code,other)
                            if matches(other)>matches(rows):
                                bars = backup
                    except (ValueError,OSError,TypeError,KeyError,RuntimeError,IndexError):
                        pass
            current = items.get(code,[])
            merged = merge_pairs(current,bars,pairs[code])
            if kind == "research":
                # This reply is already independently checked. A legacy chart cannot
                # overwrite it, nor can a disputed zero be lost during refresh.
                if not study_quotes._safe(merged,code[:2],now,{}):
                    merged = current or bars
                return merged, bars
            if not merged or len(merged)<min(len(current),max(HORIZONS)):
                return None
            rows = price_rows(merged)
            if not study_quotes._covers(rows,needed[code]) or not study_quotes._safe(merged,code[:2],now,{}):
                return None
            if any(rows.get(b[0])!=b for b in bars if b[0] in needed[code]):
                return None
            return merged, bars
        except (ValueError, OSError, TypeError, KeyError, RuntimeError, IndexError):
            return None
    issued = dispatch(archive, kind, needed, now, download)
    fixed = set()
    for code,result in issued:
        if not result:
            continue
        bars, raw = result
        directory = archive/"research/prices" if kind=="research" else archive/"prices"
        node = dict(code=code,observed_at=now.isoformat(),bars=bars)
        if kind=="research":
            node["pending_pairs"] = sorted(pairs[code])
            node.update(quotes.evidence(code, pairs[code], raw, bars))
        else:
            node["settlement_bars"] = raw
        write_json(directory/(code+".json"),node)
        fixed.add(code)
    print(kind,"quotes verified",len(fixed),"of",len(issued),"deferred",len(needed)-len(issued),flush=True)
    return fixed


def run_section(kind, archive, output, previous, mode, clock, refresh, statuses):
    from scripts.site_price_audit import fetch
    provider = fetch if refresh else None
    history = output/"history"
    if kind=="evolution":
        from scripts.site_evolution import advance
        return advance(archive,previous,output,mode,clock,statuses,cash_provider=provider)
    if kind=="long_research":
        from scripts.study_long import run
        return run(archive,history,previous,output,clock,new_scan=mode=="scan",refresh=refresh)
    from scripts import study_reports
    fixed = fix_quotes(archive,history,previous,kind,clock()) if refresh else set()
    if kind == "lab":
        return study_reports.lab(archive,history,previous,output,clock(),new_scan=mode=="scan")
    return study_reports.factor(archive,history,previous,output,clock(),new_scan=mode=="scan",
                                repaired=fixed, cash_provider=provider)


def stage(kind, archive, data, previous, mode, clock, refresh, statuses, runner=run_section):
    """Failure before or during promotion leaves the last verified study intact."""
    from scripts.site_restore import install
    filename = kind+".json"
    section = SECTIONS[kind]
    with tempfile.TemporaryDirectory(dir=archive.parent,prefix=".studies-") as work:
        root = Path(work)
        out, temp = root/"data",root/"archive"
        out.mkdir()
        temp.mkdir()
        dirs = [section]
        if kind=="lab":
            dirs += ["prices","snapshots"]
        if kind=="evolution":
            dirs += ["research"]
        for name in dirs:
            if (archive/name).is_dir():
                shutil.copytree(archive/name,temp/name)
        for name in ("tracking.json","screener_results.json","research.json","lab.json","long_research.json"):
            if (data/name).is_file():
                shutil.copyfile(data/name,out/name)
        if (data/"history").is_dir():
            shutil.copytree(data/"history",out/"history")
        report = runner(kind,temp,out,previous,mode,clock,refresh,statuses)
        require(load(out/filename)==report and instant(report["generated_at"])<=clock(),"Bad study write")
        if (previous/filename).is_file():
            require(instant(report["generated_at"])>=instant(load(previous/filename)["generated_at"]),
                    "Report clock regression")
        if kind=="evolution":
            from scripts.site_evolution import check_backup
            from scripts.evolution_receipt import check
            from scripts.verify_evolution import verify
            state = check_backup(temp,out)
            report["replay_hash"] = check(temp,archive,previous,state,clock())
            verify(report)
            write_json(out/filename,report)
        install([temp/section,out/filename],[archive/section,data/filename],root)
        return report


def run(mode, archive=ARCHIVE_DIR, data=DATA, previous=PREVIOUS, *, refresh=True, clock=utc, runner=run_section):
    require(mode in ("scan","settle","failed"),"Bad study mode")
    status = {}
    # Carry-forward files already came from the pinned publication in site.restore.
    # This loop has no access to any owner decision or provider credentials.
    for kind in SECTIONS:
        try:
            result = stage(kind,archive,data,previous,mode,clock,refresh,status,runner)
            status[kind] = "updated"
            note(kind+" · "+result["generated_at"]+" · 已验证")
            if kind=="evolution":
                for m,b in result["markets"].items():
                    lab = b.get("mining",{})
                    note(f'{m} · {b["stage"]} · 输入 {b["valid"]}/{b["total"]} · '
                         f'锁定 {len(b["decisions"])} 期 · 已配齐 {len(b["results"])} 期 · '
                         f'公式 {b.get("mining_status","idle")} · {len(lab.get("rounds",[]))} 代 · '
                         f'未决 {len(lab.get("unresolved",[]))} 代')
        except Exception as e:
            status[kind] = "retained"
            last = traceback.extract_tb(e.__traceback__)[-1]
            note(f"::warning::{kind} 沿用上次报告 ({type(e).__name__} in {Path(last.filename).name} line {last.lineno})")
            if (previous/(kind+".json")).is_file():
                require((data/(kind+".json")).read_bytes()==(previous/(kind+".json")).read_bytes(),
                        "Failed stage changed published study")
    return status


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=["scan","settle","failed"])
    parser.add_argument("--offline",action="store_true")
    args = parser.parse_args()
    status = run(args.mode,refresh=not args.offline)
    if os.environ.get("GITHUB_OUTPUT"):
        with Path(os.environ["GITHUB_OUTPUT"]).open("a",encoding="utf-8") as f:
            f.write("retained="+",".join(k for k,v in status.items() if v=="retained")+"\n")
