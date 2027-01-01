"""Keep same-session paper marks stable without treating them as settled trades."""
import bisect
import json
import math
import subprocess

from scripts import oversold_forward as f, oversold_proof as proof


def positive(x):
    return type(x) in (int, float) and math.isfinite(x) and x > 0


def comparable(first, current):
    # Tencent supplies adjusted prices to cents. Compare actual raw openings
    # when provided. Never splice an old entry onto a different adjusted exit.
    x = first["raw"] if first["raw"] is not None else first["value"]
    y = current[2] if current[2] is not None else current[0]
    return positive(x) and positive(y) and abs(x - y) <= .00501


def required_days(a,b):
    days=f.calendar()[0]
    i,j=bisect.bisect_left(days,a),bisect.bisect_right(days,b)
    if i==j or days[i]!=a or days[j-1]!=b:
        return ()
    return days[i:j]


def final_source(first, source, series, a, b):
    """Settle on the original provider with all intermediate sessions present.

    Both endpoints must be on the same adjusted scale. This also stops a
    one-off provider outage from deciding a permanent result. An unexplained
    opening revision is handled separately by comparable().
    """
    if first["source"]!=source:
        return False
    days=required_days(a,b)
    return bool(days) and all(d in series and positive(series[d][0]) and positive(series[d][1]) for d in days)


def validate_pair(row):
    f.require(type(row) is dict and set(row)-{"evidence"} == {"source","entry","exit","ratio"}
              and row["source"] in f.PRICE_SOURCES
              and all(positive(row[k]) for k in ("entry","exit","ratio"))
              and math.isclose(row["exit"]/row["entry"],row["ratio"],rel_tol=1e-12),
              "Invalid paper price pair")


def verify_saved(state,code,a,b,row):
    first=state["opens"].get(f.ref_key(code,a,a))
    f.require(first and proof.valid(first,row,row.get("evidence"),required_days(a,b)),
              "Unverified opening or cash adjustment in a settled price pair")


def validate_marks(state):
    mark = state.get("marks")
    if "marks" not in state:
        return
    f.require(isinstance(mark,dict) and set(mark)=={"day","pairs","review"}
              and state["observations"] and state["observations"][-1]["day"]==mark["day"]
              and state["attempts"][-1]["through"]==mark["day"]
              and isinstance(mark["pairs"],dict) and isinstance(mark["review"],dict),
              "Invalid paper mark date")
    day = mark["day"]
    requests = f.mark_requests(f.schedules(state["signals"]),state["signals"][0]["entry"],day)
    expected = {f.ref_key(*k): final for k,final in requests.items()}
    for key,row in mark["pairs"].items():
        code,a,_=key.split(":")
        f.require(expected.get(key) is False and key not in state["prices"] and "evidence" not in row
                  and f.ref_key(code,a,a) in state["opens"], "Unexpected provisional pair")
        validate_pair(row)
    for key,row in mark["review"].items():
        f.require(key in expected and key not in state["prices"] and type(row) is dict and
                  set(row)=={"source","current","initial","final"} and row["source"] in f.PRICE_SOURCES
                  and row["final"] is expected[key] and positive(row["initial"]) and positive(row["current"])
                  and abs(row["current"]-row["initial"])>.00501,
                  "Invalid pending opening check")
        code,a,_=key.split(":")
        first=state["opens"][f.ref_key(code,a,a)]
        f.require(row["initial"]==(first["raw"] if first["raw"] is not None else first["value"]),
                  "Unanchored pending opening check")


def preserve_marks(earlier, later):
    prev=earlier.get("marks")
    if not prev:
        return
    after=later.get("marks")
    f.require(after and after["day"]>=prev["day"], "Would lose a paper valuation")
    if after["day"]==prev["day"]:
        f.require(all(after["pairs"].get(k)==v or later["prices"].get(k)==v
                      for k,v in prev["pairs"].items()), "Would revise a paper valuation")


def verify_projection(state, report):
    """A private receipt permits exact account reconstruction, including idle SPY."""
    marks=state.get("marks")
    f.require(marks and marks["day"]==report["through"] and report["attempts"]==state["attempts"],
              "Missing current paper receipt")
    summary=f.overview(f.schedules(state["signals"]),state,report["start"],marks["day"],
                       {**state["prices"],**marks["pairs"]})
    f.require(all(report.get(key)==summary.get(key) for key in ("accounts","spy_pct","index_prices"))
              and report.get("opening_checks")==checks(marks) and
              report.get("mark_digest")==f.sha(marks), "Paper account differs from its preserved marks")


def checks(marks):
    return [dict(code=key.split(":")[0],entry=int(key.split(":")[1]),end=int(key.split(":")[2]),
                 source=row["source"],initial=f.money(row["initial"]),current=f.money(row["current"]),
                 final=row["final"]) for key,row in sorted(marks["review"].items())]


def legacy_report(previous, state, through):
    """Pre-receipt reports used rounded rows. Reuse verbatim only on an exact match.

    A publication immediately before a conflicting re-mark can be in the
    two-commit Pages checkout. No retrieval from the network or inference of
    individual prices from an account total.
    """
    if (state.get("marks") or not state.get("observations") or state["observations"][-1]["day"]!=through
            or not (previous/f.FILE).is_file()):
        return None
    from scripts.verify_oversold import verify
    def matches(value):
        point=state["observations"][-1]
        if (value.get("through")!=through or value.get("observations")!=state["observations"]
                or value.get("signals")!=[f.visible(s)for s in state["signals"]]
                or value.get("closed_hashes")!={k:f.sha(v) for k,v in state["prices"].items()}
                or not value.get("attempts") or value["attempts"]!=state["attempts"][:len(value["attempts"])]
                or value.get("chain")!=f.signal_chain(state["signals"]) or point["SPY"] is None
                or value.get("spy_pct")!=point["SPY"]):
            return False
        verify(value)
        return all(point[k] is not None and v["normal"]["return_pct"]==point[k]
                   and not v["unknown"] and not v["matched"]["missing"] for k,v in value["accounts"].items())
    old=f.read(previous/f.FILE)
    if matches(old):
        return old
    root=previous.parent
    if previous.name!="data" or not (root/".git").exists():
        return None
    try:
        raw=subprocess.run(["git","-C",str(root),"show","HEAD^:data/"+f.FILE],
                           check=True,timeout=12,capture_output=True).stdout
        parent=json.loads(raw)
        if matches(parent):
            return parent
    except (subprocess.SubprocessError,OSError,ValueError,KeyError,TypeError,IndexError,AttributeError):
        return None
    return None


def retain_legacy(state, old, through, now):
    """Reuse every original leg and total together. Next session starts full precision."""
    if old is None:
        return None
    signals=state["signals"]
    count=len(old["signals"])
    f.require(old["through"]==through and old["observations"]==state["observations"]
              and old["signals"]==[f.visible(s)for s in signals[:count]]
              and all(s["entry"]>through for s in signals[count:]),
              "Unrelated legacy price report")
    # A holiday scan may append plans for the next opening. Derive only the
    # new plans and skip reasons, preserving the entire marked portfolio.
    accounts={}
    for name,plan in f.schedules(signals).items():
        book=old["accounts"][name]
        existing=book["periods"]
        future=plan["orders"][len(existing):]
        f.require(all(o["entry"]>through for o in future),"Unexpected retroactive paper position")
        new=[f.describe(o,plan["h"]==60,through,{},state["opens"]) for o in future]
        accounts[name]={**book,"log":plan["log"],"periods":existing+new}
    return {**old,"generated_at":f.stamp(now()),"attempts":state["attempts"],"accounts":accounts,
            "chain":f.signal_chain(signals),"signals":[f.visible(s)for s in signals]}


def mark_prices(state, quotes, required, day):
    previous=state.get("marks")
    current=previous if previous and previous["day"]==day else {"day":day,"pairs":{},"review":{}}
    pending=current["pairs"]
    reviews=current["review"]
    if previous and previous["day"]!=day:
        # Keep an unresolved expired opening visible even while its provider is offline.
        reviews.update({k:v for k,v in previous["review"].items() if v["final"]})
    saved=state["prices"]
    needed={}
    for code,a,b in required:
        key=f.ref_key(code,a,b)
        if key not in saved and key not in pending:
            days=required_days(a,b) if required[code,a,b] else (a,b)
            needed.setdefault(code,set()).update(days)
    if needed:
        quotes.load(needed)
    # On an expiry make a bounded second attempt with the provider recorded
    # at entry. A provider failure cannot promote the fallback used for marks.
    providers={}
    for (code,a,b),final in required.items():
        key=f.ref_key(code,a,b)
        first=state["opens"].get(f.ref_key(code,a,a))
        if final and key not in saved and first:
            name=first["source"]
            if quotes.series.get(code,(None,))[0]!=name:
                providers.setdefault((code,name),set()).update((a,b))
    alternates=quotes.load_specific(providers) if providers and hasattr(quotes,"load_specific") else {}
    for (code,a,b),final in required.items():
        key=f.ref_key(code,a,b)
        if key in saved:
            continue
        if key in pending:
            f.require(not final,"A provisional mark cannot close a trade")
            continue
        source,series=quotes.series.get(code,(None,{}))
        opening=state["opens"].get(f.ref_key(code,a,a))
        if final and opening and (code,opening["source"]) in alternates:
            source,series=opening["source"],alternates[(code,opening["source"])]
        if source not in f.PRICE_SOURCES or a not in series:
            continue
        item=series[a]
        if not positive(item[0]) or (item[2] is not None and not positive(item[2])):
            continue
        first=state["opens"].setdefault(f.ref_key(code,a,a),
            dict(source=source,value=item[0],raw=item[2]))
        row=f.pair(source,series,a,b)
        if not row:
            continue
        validate_pair(row)
        if not comparable(first,item):
            initial=first["raw"] if first["raw"] is not None else first["value"]
            reviews[key]=dict(source=source,initial=initial,
                              current=item[2] if item[2] is not None else item[0],final=final)
            if final:
                continue
        elif final and not final_source(first,source,series,a,b):
            continue
        elif not final:
            reviews.pop(key,None)
        if final:
            days=required_days(a,b)
            evidence=proof.proof(a,b,days,source,series,quotes.events.get((code,source)))
            if not proof.valid(first,row,evidence,days):
                continue
            reviews.pop(key,None)
            row["evidence"]=evidence
        (saved if final else pending)[key]=row
    if required:
        state["marks"]=current
    return {**saved,**pending}
