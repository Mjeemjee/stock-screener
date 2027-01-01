"""Match actual adjustment steps to reported US dividends before sealing a paper pair."""
from datetime import datetime
import math

from scripts.oversold_inputs import NY, SPY
from scripts.site_cash import _printed


def events(code, source, data, key=None):
    # Kept in memory for a single fetch. Signals still see the usual adjusted
    # quote interface. Only normalized, relevant dates are archived at expiry.
    if source == "tencent_qfq":
        node=data["data"][key]
        # A qfq series with an in-window corporate action lacks raw anchors.
        return dict(blocked={int(row[0].replace("-","")) for row in node["qfqday"]
                             if any(x not in (None,"",{}) for x in row[6:])})
    chart,=data["chart"]["result"]
    meta=chart["meta"]
    if (data["chart"].get("error") or meta.get("instrumentType")!=("ETF" if code==SPY else "EQUITY")
            or meta.get("dataGranularity")!="1d"):
        raise ValueError("Unexpected paper quote type")
    points=chart["timestamp"]
    dates=[int(datetime.fromtimestamp(t,NY).strftime("%Y%m%d")) for t in points]
    if len(set(dates))!=len(dates) or dates!=sorted(dates):
        raise ValueError("Invalid session order")
    quotes,=chart["indicators"]["quote"]
    closes=dict(zip(dates,quotes["close"],strict=True))
    paid,blocked={},set()
    for kind,entries in chart.get("events",{}).items():
        for k,e in entries.items():
            stamp=e["date"]
            day=int(datetime.fromtimestamp(stamp,NY).strftime("%Y%m%d"))
            if (kind!="dividends" or e.get("currency","USD")!="USD" or day in paid
                    or str(stamp)!=k or stamp not in points):
                blocked.add(day)
            else:
                paid[day]=e["amount"]
    return dict(blocked=blocked,closes=closes,dividends=paid)


def proof(start, end, days, source, series, audit):
    if not audit or any(start<d<=end for d in audit["blocked"]):
        return None
    if source=="tencent_qfq":
        return [[d,series[d][0],series[d][1]] for d in days]
    return [[d,*series[d],audit["closes"].get(d),
             audit["dividends"].get(d,0) if d>start else 0] for d in days]


def positive(value):
    return type(value) in (int,float) and math.isfinite(value) and value>0


def valid(first, row, proof, days):
    if (not isinstance(proof,list) or len(proof)!=len(days) or len(days)<2
            or any(not isinstance(r,list) or len(r)<3 for r in proof)):
        return False
    if (row["source"]!=first["source"] or row["entry"]!=proof[0][1] or row["exit"]!=proof[-1][1]
            or any(type(rec[0]) is not int or rec[0]!=day for day,rec in zip(days,proof))):
        return False
    if row["source"]=="tencent_qfq":
        return (all(len(r)==3 and all(positive(x) for x in r[1:]) for r in proof)
                and first["raw"] is None and row["entry"]==first["value"])
    if (row["source"]!="yahoo_adjusted" or not positive(first["raw"])
            or any(len(r)!=6 or not all(positive(x) for x in r[1:5]) for r in proof)):
        return False
    if abs(_printed(first["raw"])-_printed(proof[0][3]))>.0050001:
        return False
    last_factor=None
    cumulative=1.
    for i,(_,adj_open,adj_close,raw_open,raw_close,amount) in enumerate(proof):
        if type(amount) not in (int,float) or not math.isfinite(amount) or amount<0:
            return False
        factor=adj_close/raw_close
        if not math.isclose(adj_open,raw_open*factor,rel_tol=1e-12):
            return False
        if not i:
            if amount!=0:
                return False
        else:
            prior=_printed(proof[i-1][4])
            step=1-amount/prior
            if step<=0 or not math.isclose(last_factor/factor,step,rel_tol=5e-7):
                return False
            cumulative*=step
        last_factor=factor
    return math.isclose(proof[0][2]/proof[0][4],cumulative*last_factor,rel_tol=1e-6)
