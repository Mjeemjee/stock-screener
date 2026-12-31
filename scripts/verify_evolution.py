"""Only release structured study evidence. Arbitrary text, paths and vendor payloads are forbidden."""
import math
import re
from statistics import fmean

from screener.research_lab import digest
from screener.tracking import instant
from scripts.evolution_signals import BASE, DEFINITION, KEYS, ROOTS, RULES
from scripts.verify_oversold import date_id, fields, number, timestamp, digest as hex_id

STAGES = {"settle", "failed", "stale", "training", "holding", "retained",
          "coverage", "duplicate", "frozen", "control", "unavailable", "suspect"}
FAILS = {"unchanged", "duplicate", "weak_rank", "similar", "no_gain", "weaker_pair"}


def check(test):
    if not test:
        raise ValueError("Invalid adaptive study evidence")


def symbol(market, code):
    pattern = r"HK\.[0-9]{5}" if market=="HK" else r"US\.[A-Z0-9][A-Z0-9.\-]{0,29}"
    check(isinstance(code,str) and re.fullmatch(pattern,code))


def names(market, values, maximum=10):
    check(type(values) is list and len(values)==len(set(values)) and len(values)<=maximum)
    for code in values:
        symbol(market,code)


def integer(v, maximum):
    check(type(v) is int and 0<=v<=maximum)


def signed(item):
    check(item["id"]==digest({k:v for k,v in item.items() if k!="id"}))


def verify_cycle(m, cycle, upper):
    from scripts.site_evolution import offset, last_completed
    spec = "id at session pick generation source start end independent inputs candidates"
    fields(cycle, spec + (" diagnostic" if "diagnostic" in cycle else ""))
    signed(cycle)
    timestamp(cycle["at"])
    hex_id(cycle["source"])
    check(instant(cycle["at"])<=upper and type(cycle["generation"]) is int and cycle["generation"] in (1,2))
    for k in ("start","end","session"):
        date_id(cycle[k])
    check(cycle["start"]<cycle["end"]<=offset(m,cycle["session"],-RULES["embargo"]))
    integer(cycle["independent"],RULES["window"])
    check(cycle["independent"]>0 and cycle["session"]==last_completed(m,instant(cycle["at"])))
    inputs = cycle["inputs"]
    check(type(inputs) is list and len(set(inputs))==len(inputs)==RULES["window"])
    for key in inputs:
        check(re.fullmatch(m+r"_[0-9]{8}",key))
        date_id(int(key[3:]))
        check(int(key[3:]) < cycle["end"])
    keys = ROOTS if cycle["generation"]==1 else KEYS
    check(type(cycle["candidates"]) is list and [v["key"] for v in cycle["candidates"]] == list(keys))
    for v in cycle["candidates"]:
        fields(v,"key changed delta ic similarity blockers")
        integer(v["changed"],RULES["window"])
        number(v["delta"],True)
        for k in ("ic","similarity"):
            number(v[k])
            check(v[k] is None or abs(v[k])<=1+1e-9)
        check(v["similarity"] is None or v["similarity"]>=0)
        check(type(v["blockers"]) is list and set(v["blockers"])<=FAILS
              and len(set(v["blockers"]))==len(v["blockers"]))
        if not v["blockers"]:
            check(v["changed"]>=RULES["min_changed"] and v["ic"] is not None
                  and v["ic"]>RULES["min_rank_ic"] and v["delta"]>1e-6
                  and v["similarity"] is not None and v["similarity"]<RULES["max_similarity"])
    winner = max((v for v in cycle["candidates"] if not v["blockers"]),default=None,
                 key=lambda v:(v["delta"],v["ic"]))
    check(cycle["pick"]==(winner["key"] if winner else BASE))
    if "diagnostic" in cycle:
        from scripts.evolution_diagnostic import verify_diagnostic
        verify_diagnostic(cycle["diagnostic"], m, cycle)


def verify_result(m,d,v):
    fields(v,"net control original pool index stress returns fills index_prices")
    for k in ("net","control","original","pool","index","stress"):
        number(v[k],True)
    index = v["index_prices"]
    check(type(index) is list and len(index)==2)
    for x in index:
        number(x,True)
        check(x>0)
    check(math.isclose(v["index"], (index[1]/index[0]-1)*100, abs_tol=1e-8))
    rates = v["returns"]
    check(isinstance(rates,dict) and RULES["min_panel"]<=len(rates)<=40)
    for key,rate in rates.items():
        symbol(m,key)
        number(rate,True)
    check(set(d["selected"]+d["control"]+d["original"]) <= rates.keys() == set(v["fills"]))
    stress = {}
    for code,h in v["fills"].items():
        if h["status"]=="no_trade":
            fields(h,"status return_pct")
            check(h["return_pct"]==rates[code]==0)
            stress[code]=0.
        else:
            fields(h,"status return_pct entry_price exit_price"+(" price_evidence" if "price_evidence" in h else ""))
            if "price_evidence" in h:
                from scripts.site_price_audit import verify_fill
                verify_fill(code,h,d["entry"],d["exit"],RULES["cost"])
            check(h["status"]=="matured")
            for k in ("entry_price","exit_price","return_pct"):
                number(h[k],True)
            check(min(h["entry_price"],h["exit_price"])>0)
            ratio = h["exit_price"]/h["entry_price"]
            cost, high = RULES["cost"]/10000, RULES["stress"]/10000
            check(h["return_pct"] == rates[code] == round((ratio*(1-cost)/(1+cost)-1)*100,6))
            stress[code]=(ratio*(1-high)/(1+high)-1)*100
    for key, codes in (("net",d["selected"]),("control",d["control"]),("original",d["original"]),("pool",rates)):
        check(math.isclose(v[key], fmean(rates[c] for c in codes) if codes else 0., abs_tol=1e-8))
    check(math.isclose(v["stress"],fmean(stress[c] for c in d["selected"]),abs_tol=1e-8))


def verify_market(m,book,upper):
    from scripts.site_evolution import next_open, offset, last_completed
    spec = "stage through session valid total cycles decisions checks results missing"
    if "train_after" in book:
        spec += " train_after"
        check(book["decisions"] and type(book["train_after"]) is int
              and book["train_after"]==offset(m,book["decisions"][-1]["exit"],RULES["embargo"]))
    if "mining_status" in book:
        spec += " mining_status"
        check(book["mining_status"] in {"idle","locked","duplicate","late","pending","training","embargo",
                                        "rejected","exhausted","retained"})
    if "mining" in book:
        spec += " mining"
    fields(book,spec)
    check(book["stage"] in STAGES and book["total"]==40)
    integer(book["valid"],40)
    for k in ("through","session"):
        date_id(book[k])
        check(book[k]<=last_completed(m,upper))
    cycles = {}
    last = None
    check(all(type(book[k]) is list for k in ("cycles","decisions","checks")))
    for c in book["cycles"]:
        verify_cycle(m,c,upper)
        check(not last or (last["end"]<c["end"] and
              (instant(c["at"])-instant(last["at"])).total_seconds()>=RULES["cooldown_days"]*86400))
        cycles[c["id"]] = last = c
    results, missing = book["results"], book["missing"]
    check(isinstance(results,dict) and isinstance(missing,dict) and not set(results)&set(missing))
    due, prev, seen = [], 0, set()
    for d in book["decisions"]:
        fields(d, "id at source input frame session entry exit cycle pick selected control original changed")
        signed(d)
        timestamp(d["at"])
        hex_id(d["source"],24)
        hex_id(d["frame"])
        for k in ("session","entry","exit"):
            date_id(d[k])
        c = cycles.get(d["cycle"])
        check(c and c["pick"]==d["pick"] and instant(c["at"])<=instant(d["at"])<=upper)
        check(d["input"]==f"{m}_{d['session']}" and d["input"] not in seen
              and c["session"]<=d["session"]==last_completed(m,instant(d["at"]))
              and d["entry"]==next_open(m,instant(d["at"])) and d["entry"]>=prev
              and d["exit"]==offset(m,d["entry"],RULES["days"]))
        seen.add(d["input"])
        prev = d["exit"]
        for k in ("selected","control","original"):
            names(m,d[k])
        check(len(d["selected"])==len(d["control"])==RULES["top"]
              and d["changed"] is (set(d["selected"])!=set(d["control"])))
        check(d["pick"]!=BASE or d["selected"]==d["control"])
        if d["exit"]<=book["through"]:
            due.append(d)
            if d["id"] in results:
                verify_result(m,d,results[d["id"]])
            else:
                gaps = missing.get(d["id"])
                check(type(gaps) is list and 0<len(gaps)<=41 and len(gaps)==len(set(gaps)))
                for code in gaps:
                    if code!=("HSI" if m=="HK" else "SPX"):
                        symbol(m,code)
    check(set(results)|set(missing)=={d["id"] for d in due})
    if "mining" in book:
        from scripts.site_mining import verify
        verify(book["mining"],book,m,upper)
    if book.get("mining_status") in ("locked","rejected"):
        lab = book["mining"]
        check(lab["rounds"] and book["decisions"] and
              (lab["trials"][-1] if book["mining_status"]=="locked" else
               lab["rounds"][-1])["decision"]==book["decisions"][-1]["id"])
    for i,a in enumerate(book["checks"]):
        fields(a,"n paired changed executed lower checks verdict evidence")
        hex_id(a["evidence"])
        check(i<len(RULES["checkpoints"]) and a["n"]==RULES["checkpoints"][i]<=len(due))
        integer(a["paired"],a["n"])
        fixed = [{**d,"outcome":results.get(d["id"])} for d in due[:a["n"]]]
        check(a["paired"]==a["n"] and all(r["outcome"] for r in fixed)
              and digest(fixed)==a["evidence"])
        from scripts.evolution_signals import checkpoint
        check(checkpoint(fixed)=={k:v for k,v in a.items() if k!="evidence"})
        integer(a["changed"],a["n"])
        integer(a["executed"],a["changed"])
        check(a["changed"]==sum(d["changed"] for d in due[:a["n"]]))
        keys = {"control","original","index","stress_index"} if a["paired"] else set()
        check(set(a["lower"])==keys and set(a["checks"])==keys|{"coverage","signal","execution"}|({"risk"} if keys else set()))
        check(all(type(b) is bool for b in a["checks"].values()))
        for k,v in a["lower"].items():
            number(v,True)
            check(not a["checks"][k] or v>0)
        check(a["verdict"]==("review" if keys and all(a["checks"].values()) else "observe"))


def verify(data):
    fields(data, "schema definition generated_at mode source scan_at tracking_at studies markets audit"
           + (" replay_hash" if "replay_hash" in data else ""))
    if "replay_hash" in data:
        hex_id(data["replay_hash"])
    check(data["schema"]==1 and data["definition"]==DEFINITION and data["mode"] in ("scan","settle","failed"))
    hex_id(data["source"],24)
    for k in ("generated_at","tracking_at","scan_at"):
        timestamp(data[k])
    upper = instant(data["generated_at"])
    check(instant(data["scan_at"])<=instant(data["tracking_at"])<=upper)
    fields(data["studies"],"lab research long_research")
    for s in data["studies"].values():
        fields(s,"status at")
        timestamp(s["at"])
        check(instant(s["at"])<=upper and s["status"] in ("updated","retained"))
    check(type(data["audit"]) is list and len(data["audit"])<=6)
    for r in data["audit"]:
        fields(r,"id market formulas periods changed")
        hex_id(r["id"])
        check(r["market"] in RULES["markets"])
        integer(r["formulas"],20)
        integer(r["periods"],20)
        integer(r["changed"],r["formulas"]*r["periods"])
    fields(data["markets"],"HK US")
    for m,b in data["markets"].items():
        verify_market(m,b,upper)
