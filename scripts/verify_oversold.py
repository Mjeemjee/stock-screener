"""Strict allowlist for the public simulated-account projection; no vendor or account payloads."""
import math
import re
from datetime import datetime


def require(test):
    if not test:
        raise ValueError("Unexpected content in public forward data")


def fields(row, names):
    require(type(row) is dict and row.keys() == set(names.split()))


def number(x, required=False):
    require(x is None and not required or type(x) in (int,float) and math.isfinite(x))


def date_id(value, optional=False):
    if optional and value is None:
        return
    require(type(value) is int and len(str(value)) == 8)
    datetime.strptime(str(value), "%Y%m%d")


def timestamp(value):
    require(isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:\+[0-9:]{5}|Z)",value))
    require(datetime.fromisoformat(value.replace("Z","+00:00")).tzinfo is not None)


def digest(x, n=64):
    require(isinstance(x,str) and len(x)==n and re.fullmatch("[a-f0-9]+",x))


def codes(items):
    require(isinstance(items,list) and len(items)==len(set(items)) and all(
        isinstance(v,str) and re.fullmatch(r"US\.[A-Z0-9][A-Z0-9.-]{0,29}",v) for v in items))


def verify(value):
    # Imported only for sites which actually contain the new report.
    from scripts.oversold_forward import BOOKS, RULES, VERSION, schedules, sha, offset, first_open, closed_at, observed_risk, difference
    from scripts.oversold_inputs import PRICE_SOURCES
    from screener.tracking import instant

    fields(value, "schema version definition chain generated_at through start rules signals attempts closed_hashes "
                  "accounts spy_pct observations risk" + (" index_prices" if value["spy_pct"] is not None else "")
                  + (" mark_digest opening_checks" if "mark_digest" in value else ""))
    if "mark_digest" in value:
        digest(value["mark_digest"])
        require(type(value["opening_checks"]) is list)
        seen=set()
        for review in value["opening_checks"]:
            fields(review,"code entry end initial current source final")
            codes([review["code"]])
            date_id(review["entry"])
            date_id(review["end"])
            number(review["initial"],True)
            number(review["current"],True)
            identifier=(review["code"],review["entry"],review["end"])
            require(identifier not in seen and value["start"]<=review["entry"]<=review["end"]<=value["through"]
                    and review["source"] in PRICE_SOURCES and type(review["final"]) is bool
                    and min(review["initial"],review["current"])>0
                    and abs(review["initial"]-review["current"])>.005)
            seen.add(identifier)
    require(value["schema"]==1 and value["version"]==VERSION and value["rules"]==RULES and value["definition"]==sha(RULES))
    digest(value["chain"])
    timestamp(value["generated_at"])
    date_id(value["through"])
    date_id(value["start"], True)
    number(value["spy_pct"])
    if value["spy_pct"] is not None:
        prices = value["index_prices"]
        fields(prices, "entry mark source")
        for item in ("entry","mark"):
            number(prices[item],True)
            require(prices[item]>0)
        require(prices["source"] in PRICE_SOURCES and abs(100*(prices["mark"]/prices["entry"]-1)-value["spy_pct"])<.0005)
    allowed = {"not_steady","market_above_limit","relative_move","warning_filing","no_issuer",
               "no_us_report","earnings_drop","pass","missing_spy","missing_quote","filing_unknown"}
    events = value["signals"]
    require(type(events) is list and value["start"]==(events[0]["entry"] if events else None))
    frozen = instant(RULES["start"])
    for e in events:
        fields(e, "snapshot payload version frozen_at decided_at signal spy_source entry base source "
                  "steady combo peak draw_pct candidate_count counts missing_quotes steady_count combo_count gaps digest")
        for k in ("payload","version","digest"):
            digest(e[k])
        digest(e["snapshot"],24)
        timestamp(e["frozen_at"])
        timestamp(e["decided_at"])
        date_id(e["signal"])
        date_id(e["entry"])
        date_id(e["peak"],True)
        require(frozen <= instant(e["frozen_at"]) <= instant(e["decided_at"]) <= instant(value["generated_at"]))
        frozen = instant(e["decided_at"])
        require(first_open(frozen)==e["entry"] and closed_at(instant(e["frozen_at"]))==e["signal"])
        require(e["spy_source"] in PRICE_SOURCES | {None} and e["source"] in ("nasdaq","nasdaq_table","nasdaq_directory"))
        for k in ("base","steady","combo","gaps"):
            if k in ("steady","combo") and e[k] is None:
                continue
            codes(e[k])
            require(k=="gaps" or len(e[k])<=10)
        for k in ("candidate_count","missing_quotes","steady_count","combo_count"):
            require(type(e[k]) is int and e[k]>=0)
        number(e["draw_pct"])
        require(set(e["counts"])<=allowed and all(type(n) is int and n>=0 for n in e["counts"].values())
                and sum(e["counts"].values())==e["candidate_count"] and e["combo_count"]<=e["steady_count"]<=e["candidate_count"]
                and len(e["base"])==min(10,e["candidate_count"]))
    require(type(value["attempts"]) is list and type(value["closed_hashes"]) is dict)
    for item in value["attempts"]:
        fields(item,"at status id through")
        timestamp(item["at"])
        date_id(item["through"])
        require(item["status"] in ("settle","failed","recorded","stale","duplicate","rejected"))
        if item["id"] is not None:
            digest(item["id"],24)
    for key,h in value["closed_hashes"].items():
        require(re.fullmatch(r"US\.[A-Z0-9][A-Z0-9.-]{0,29}:\d{8}:\d{8}",key))
        digest(h)
    require([t["id"] for t in value["attempts"] if t["status"]=="recorded"]==[s["snapshot"] for s in events])
    plan = schedules(events)
    require(type(value["accounts"]) is dict and set(value["accounts"])==set(plan))
    last=0
    require(type(value["observations"]) is list)
    for point in value["observations"]:
        fields(point, "day SPY " + " ".join(plan))
        day=point["day"]
        date_id(day)
        require(value["start"] and value["start"]<=day<=value["through"] and last<day and offset(day,0)==day)
        last=day
        for name in ["SPY",*plan]:
            number(point[name])
            require(point[name] is None or point[name]>=-100)
    require(value["risk"]==observed_risk(value["observations"],value["start"],value["through"]))
    for key, _, h, w in BOOKS:
        book = value["accounts"][key]
        fields(book,"horizon wait periods log normal stress matched completed unknown beat_original beat_spy beat_both")
        require(book["horizon"]==h and book["wait"]==w and book["log"]==plan[key]["log"])
        for name in ("normal","stress","matched"):
            obj = book[name]
            fields(obj, "balance return_pct fees missing"+(" paid_fees estimated_sale_fee" if obj["balance"] is not None else ""))
            codes(obj["missing"])
            for k in ("balance","return_pct","fees"):
                number(obj[k])
            if obj["missing"]:
                require(obj["return_pct"] is None and obj["balance"] is None)
            if obj["balance"] is not None:
                for item in ("fees","paid_fees","estimated_sale_fee"):
                    number(obj[item],True)
                    require(obj[item]>=0)
                require(abs(obj["fees"]-obj["paid_fees"]-obj["estimated_sale_fee"])<.000003)
                require(abs(obj["balance"]/100-100-obj["return_pct"])<.00002)
        periods = book["periods"]
        require(type(periods) is list)
        for p,o in zip(periods,plan[key]["orders"],strict=True):
            fields(p,"snapshot entry exit eligible as_of state portfolio original spy_pct missing "
                     "spy_entry spy_exit gap_base gap_spy")
            require(all(o[k]==p[k] for k in ("entry","exit","eligible","snapshot")))
            codes(p["missing"])
            date_id(p["as_of"], True)
            for k in ("spy_pct","spy_entry","spy_exit","gap_base","gap_spy"):
                number(p[k])
            a,b=p["entry"],p["exit"]
            day = min(b,value["through"]) if a<=value["through"] else None
            status = "planned" if day is None else "missing" if p["missing"] else "closed" if b==day else "holding"
            require(offset(a,h)==b and p["as_of"]==day and p["state"]==status)
            for which,prop in (("portfolio","codes"),("original","matched")):
                position = p[which]
                fields(position, "legs return_pct fees missing")
                codes(position["missing"])
                number(position["return_pct"])
                number(position["fees"])
                legs = position["legs"]
                tickers = o[prop]
                count = len(tickers)
                expect = tickers+(["US.SPY"] if h==60 and count<10 else [])
                require([x["code"] for x in legs]==expect)
                for part in legs:
                    fields(part,"code weight_pct raw_entry entry exit source gross_pct")
                    require(part["source"] in PRICE_SOURCES | {None})
                    for k in ("weight_pct","raw_entry","entry","exit","gross_pct"):
                        number(part[k])
                    require(all(part[key] is None or part[key]>0 for key in ("raw_entry","entry","exit")))
                    if part["gross_pct"] is None:
                        require(part["exit"] is None and (day is None or part["code"] in position["missing"]))
                    else:
                        require(part["source"] and part["entry"] and part["exit"] and day is not None
                                and part["code"] not in position["missing"])
                        # Endpoints and percent are published with six decimals.
                        lower = (part["exit"]-.00000051)/(part["entry"]+.00000051)
                        upper = (part["exit"]+.00000051)/(part["entry"]-.00000051)
                        require(100*(lower-1)-.00000051 <= part["gross_pct"] <= 100*(upper-1)+.00000051)
                    target = (100-count*10 if part["code"]=="US.SPY" else 10) if h==60 else 100/count
                    require(abs(part["weight_pct"]-target)<.00001)
                require(position["missing"]==[leg["code"] for leg in legs if day is not None and leg["gross_pct"] is None])
                if day is None or position["missing"]:
                    require(position["return_pct"] is None and position["fees"] is None)
                else:
                    gross=sum((1+leg["gross_pct"]/100)*leg["weight_pct"]/100 for leg in legs) / (sum(leg["weight_pct"] for leg in legs)/100)
                    require(abs(100*(gross*.9985/1.0015-1)-position["return_pct"])<.00001)
                    require(abs(15*(1+gross)/1.0015-position["fees"])<.00001)
            expected_missing=set(p["portfolio"]["missing"]+p["original"]["missing"])
            if day and p["spy_pct"] is None:
                expected_missing.add("US.SPY")
            require(p["missing"]==sorted(expected_missing))
            require(p["gap_base"]==difference(p["portfolio"]["return_pct"],p["original"]["return_pct"])
                    and p["gap_spy"]==difference(p["portfolio"]["return_pct"],p["spy_pct"]))
            if p["spy_pct"] is not None:
                require(p["spy_entry"] and p["spy_exit"] and p["spy_entry"]>0 and p["spy_exit"]>0
                        and abs(100*(p["spy_exit"]/p["spy_entry"]-1)-p["spy_pct"])<.0005)
            else:
                require(p["spy_entry"] is None and p["spy_exit"] is None)
            if status=="closed":
                require(p["gap_base"] is not None and p["gap_spy"] is not None)
        # No intervening SPY or subsequent trades for this special case.
        if len(periods)==1 and periods[0]["entry"]==value["start"] and periods[0]["as_of"]==value["through"]:
            p=periods[0]
            for name,side in (("normal","portfolio"),("matched","original"),("stress","portfolio")):
                obj=book[name]
                trade=p[side]
                require(obj["missing"]==sorted(trade["missing"]))
                if trade["return_pct"] is None:
                    require(obj["balance"] is None)
                    continue
                fee=.003 if name=="stress" else .0015
                weighted=sum((1+x["gross_pct"]/100)*x["weight_pct"]/100 for x in trade["legs"])
                weighted /= sum(x["weight_pct"] for x in trade["legs"])/100
                net=100*(weighted*(1-fee)/(1+fee)-1)
                require(abs(obj["return_pct"]-net)<.00002 and abs(obj["fees"]-10000*fee*(1+weighted)/(1+fee))<.00002)
        completed=[r for r in periods if r["state"]=="closed"]
        require(book["completed"]==len(completed) and book["unknown"]==sum(r["state"]=="missing" for r in periods)
                and book["beat_original"]==sum(r["gap_base"]>0 for r in completed)
                and book["beat_spy"]==sum(r["gap_spy"]>0 for r in completed)
                and book["beat_both"]==sum(min(r["gap_base"],r["gap_spy"])>0 for r in completed))
    return True
