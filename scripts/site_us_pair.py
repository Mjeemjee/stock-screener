"""Last resort for a recorded US purchase with an unavailable sale.

Use one complete, unadjusted, event-free Tencent tape. Match the frozen issuer,
venue, every open and close and the absence of adjustments against Yahoo.
Yahoo highs and lows are never used as replacement values. No price splicing,
decision edits, interpolated prices, ticker renames or new entries.
"""
from datetime import datetime
import math
from pathlib import Path
import re
import time
from zoneinfo import ZoneInfo

from screener import history_fetch
from screener.daily_bars import usable_open
from screener.factor_research import sealed, read_sealed
from screener.risk import session_closes
from screener.tracking import COST_BPS, evaluate_holding
from scripts import site_cash as cash
from scripts.site_events import blocked
from scripts.site_source import checked_series

SOURCE = "tencent_us_daily"
VENUES = {"NYQ":"N", "NMS":"OQ", "NGM":"OQ", "NCM":"OQ"}
BAD = (OSError,ValueError,TypeError,IndexError,AttributeError,RuntimeError,KeyError,ArithmeticError)


def require(ok):
    if not ok:
        raise ValueError("Unverified secondary US pair")


def same_name(left,right):
    return (isinstance(left,str) and isinstance(right,str) and bool(left.strip())
            and " ".join(left.split()).casefold()==" ".join(right.split()).casefold())


def issuer_map(records):
    return {(r["id"],s["meta"]["id"],h["code"]):h.get("name")
            for r in records for s in r["payload"]["strategies"] for h in s["hits"]
            if h["code"].startswith("US.")}


def fetch_daily(symbol, deadline):
    require(re.fullmatch(r"[A-Z][A-Z0-9]{0,9}\.(N|OQ)",symbol))
    url = history_fetch.TX_US_KLINE_URL.format(code="us"+symbol,count=260)
    r,_ = history_fetch._get(url,headers=history_fetch.TX_HEADERS,deadline=deadline)
    return r.json() if r is not None else None


def _number(raw):
    require(type(raw) in (int,float,str))
    n = float(raw)
    require(n>0 and math.isfinite(n))
    return n


def tape(code, issuer, raw, now, get, deadline):
    require(re.fullmatch(r"US\.[A-Z][A-Z0-9]{0,9}",code))
    chart, = raw["chart"]["result"]
    meta = chart["meta"]
    venue = meta["exchangeName"]
    symbol = code[3:]+"."+VENUES[venue]
    reference = cash.decode(code,raw,now)
    require(reference and same_name(meta["longName"],issuer) and "regularMarketTime" in meta)
    require(time.monotonic()<deadline)
    payload = get(symbol, deadline)
    require(type(payload.get("code")) is int and payload["code"]==0)
    node = payload["data"]["us"+symbol]
    q = node["qt"]["us"+symbol]
    require(q[2]==symbol and q[35]=="USD" and same_name(q[46],issuer)
            and not node.get("qfqday") and not node.get("hfqday"))
    local = datetime.strptime(q[30],"%Y-%m-%d %H:%M:%S").replace(tzinfo=ZoneInfo("America/New_York"))
    closes = session_closes("US")
    bars = []
    for v in node["day"]:
        require(isinstance(v,list) and len(v)>=6 and (len(v)==6 or v[6] in (None,{},'')))
        day = int(datetime.strptime(v[0],"%Y-%m-%d").strftime("%Y%m%d"))
        op,close,high,low,vol = map(_number,v[1:6])
        require(day in closes and vol.is_integer() and low<=min(op,close)<=max(op,close)<=high)
        bars.append([day,op,high,low,close,int(vol)])
    require(2<=len(bars)<=262 and len(checked_series(bars,"US",{},now))==len(bars))
    last = bars[-1]
    require(int(local.strftime("%Y%m%d"))==last[0] and closes[last[0]]<=local<=now
            and [last[i] for i in (1,2,3,4)]==[_number(q[i]) for i in (5,33,34,3)])
    # Keep the independent prices separate. They are used to veto a fill only.
    return dict(code=code,symbol=symbol,source=SOURCE,exchange=venue,currency="USD",
                issuer=issuer,through=last[0],reference=reference,bars=bars)


def resolve(body,code,issuer,entry,end,buy,cost=COST_BPS):
    """Recheck the sealed original series against every session and the known purchase."""
    require(cost==COST_BPS and re.fullmatch(r"US\.[A-Z][A-Z0-9]{0,9}",code))
    require(body["source"]==SOURCE and body["code"]==code and body["currency"]=="USD"
            and body["symbol"]==code[3:]+"."+VENUES[body["exchange"]]
            and same_name(issuer,body["issuer"]) and type(buy) in (int,float) and buy>0)
    v = body["reference"]
    require(v["source"]==cash.SOURCE and v["code"]==code and v["currency"]=="USD"
            and v["symbol"]==code[3:] and v["sha256"]==cash._digest({k:x for k,x in v.items() if k!="sha256"})
            and type(entry) is type(end) is int and entry<end<=body["through"]<=v["through"]
            and not any(entry<=t[0]<=end for t in v["dividends"]))
    days = cash._window("US",entry,end)
    bars = [r for r in body["bars"] if entry<=r[0]<=end]
    ref = [r for r in v["bars"] if entry<=r[0]<=end]
    require(len(days)>=2 and [r[0] for r in bars]==[r[0] for r in ref]==days
            and bars[0][1]==buy and body["bars"][-1][0]==body["through"])
    require(checked_series(bars,"US",{day:True for day in days},session_closes("US")[end])==bars)
    for (day,o,h,l,c,vol), q in zip(bars,ref):
        require(type(day) is int and type(vol) is int and cash._positive(q[5])
                and o==cash._printed(q[1]) and c==cash._printed(q[4]) and q[6]==q[4]
                and abs(q[5]-vol)<=max(1,vol*.05) and h/l<1.8)
    for previous,current in zip(bars,bars[1:]):
        require(all(.55<price/previous[4]<1.8 for price in current[1:5]))
    result = evaluate_holding(bars,entry,end,cost_bps=cost)
    require(result["status"]=="matured" and result["entry_price"]==buy)
    sell = result["exit_price"]
    proof = dict(source=SOURCE, symbol=code, provider_symbol=body["symbol"],currency="USD",
                 basis="raw_open_pair", entry_date=entry, exit_date=end,
                 original_entry_price=buy, raw_entry_price=buy, raw_exit_price=sell,
                 adjusted_entry=buy,adjusted_exit=sell,dividends=[],series_hash=cash._digest(body))
    return dict(code=code,**result,price_evidence=proof)


def verify(fill,start,end,issuer,base,when):
    p = fill["price_evidence"]
    key = p["series_hash"]
    require(re.fullmatch("[0-9a-f]{64}",key))
    saved = read_sealed(Path(base)/"cash"/(key+".json"))
    require(saved["sha256"]==key)
    body = {k:v for k,v in saved.items() if k!="sha256"}
    require(body["reference"]["through"]<=cash._cutoff("US",when)
            and resolve(body,fill["code"],issuer,start,end,fill["entry_price"])==fill)


def agrees(sources,code,entry,end,buy,sell=None):
    for bars in sources.get(code,()):
        for d,expected in ((entry,buy),(end,sell)):
            if usable_open(bars.get(d)) and (not bars[d][5] or (expected and bars[d][1]!=expected)):
                return False
    return True


def repair(rows,old,records,sources,rules,archive,now,attempted,reference,*,get=fetch_daily,
           seconds=28,limit=8):
    """Only queued, still-missing US sales. One common deadline per settlement."""
    from scripts.site_pairs import recorded_opens
    from scripts.site_atomic import write
    locked, issuers = recorded_opens(old),issuer_map(records)
    previous = {(r["snapshot_id"],r["market"],r["strategy_id"],r["horizon"]):r
                for r in old["evaluations"]}
    deadline = time.monotonic()+seconds
    tapes,verified = {},set()
    for row in rows:
        start,end = row["entry_date"],row["exit_date"]
        if not row["prospective"] or row["market"]!="US" or not start or not end:
            continue
        key = (row["snapshot_id"],"US",row["strategy_id"],row["horizon"])
        if key not in previous:
            continue
        for side,basket in row["baskets"].items():
            changed = False
            for i,h in enumerate(basket["holdings"]):
                code,buy = h["code"],h.get("entry_price")
                if (h["status"]!="missing_exit" or code not in attempted or not buy
                        or not re.fullmatch(r"US\.[A-Z][A-Z0-9]{0,9}",code)
                        or h.get("entry_conflict") or blocked(rules,row,code,end)
                        or locked[code][start]!={buy} or not agrees(sources,code,start,end,buy)):
                    continue
                prior = previous[key]["baskets"][side]["holdings"][i]
                issuer = issuers.get((key[0],key[2],code))
                if (not issuer or prior["code"]!=code or prior.get("entry_price")!=buy
                        or prior.get("return_pct") is not None or prior.get("entry_conflict")):
                    continue
                try:
                    if code not in tapes:
                        if len(tapes)>=limit or time.monotonic()>=deadline:
                            continue
                        tapes[code] = None
                        until = min(deadline,time.monotonic()+15)
                        raw = reference(code,min(until,time.monotonic()+7))
                        candidate = tape(code,issuer,raw,now,get,until)
                        if time.monotonic()<=until:
                            tapes[code] = candidate
                    body = tapes[code]
                    if not body:
                        continue
                    fill = resolve(body,code,issuer,start,end,buy)
                    if not agrees(sources,code,start,end,buy,fill["exit_price"]):
                        continue
                    receipt = fill["price_evidence"]["series_hash"]
                    sealed(archive/"settlement/cash"/(receipt+".json"),dict(body,sha256=receipt))
                    verify(fill,start,end,issuer,archive/"settlement",now)
                except BAD:
                    continue
                basket["holdings"][i] = fill
                changed = True
                verified.add((code,start,end))
                # The chart gets a complete standalone series. Never merge it
                # into the rolling trading cache or another provider's bars.
                try:
                    out = archive/"chart_prices"/(code+".json")
                    if not out.exists() or last_chart_day(out)<body["through"]:
                        write(out,dict(code=code,bars=body["bars"]),root=archive)
                except BAD:
                    print("Optional chart was retained for",code)
            if changed:
                gains = [h["return_pct"] for h in basket["holdings"] if h["return_pct"] is not None]
                count = basket["count"]
                complete = count>0 and len(gains)==count==len(basket["holdings"])
                basket.update(known_count=len(gains),complete=complete,
                              return_pct=round(sum(gains)/count,6) if complete else None)
    if tapes:
        print("Secondary US pairs confirmed",len(verified),"from",len(tapes),"symbols")
    return verified


def last_chart_day(path):
    import json
    data = json.loads(path.read_bytes())
    return data["bars"][-1][0] if data["bars"] else 0
