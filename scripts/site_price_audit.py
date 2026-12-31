"""Optional, bounded raw-price checks. No rating inputs or apparent trade revisions.

One validated provider response must independently support both opens, every
intervening session and any change in the adjustment factor. Retain a sealed
copy of the normalized evidence in the appropriate private ledger. The public
record gets a small independently checkable summary, never the response.
"""
import math
from pathlib import Path
import re
import time

from screener import history_fetch
from screener.daily_bars import usable_open
from screener.factor_research import read_sealed, sealed
from scripts import site_cash as cash

URL = "https://query1.finance.yahoo.com/v8/finance/chart/{}?range=1y&interval=1d&events=div%2Csplits"


def fetch(code, until):
    _, name, *_ = cash._instrument(code)
    response, _ = history_fetch._get(URL.format(name), headers=history_fetch.UA,
                                     deadline=until)
    return response.json() if response is not None else None


def verify_fill(code, h, entry, end, cost_bps, *, evidence_dir=None):
    """Replay the price basis visible to readers. Verify full bars when on the runner."""
    proof = h["price_evidence"]
    def check(ok):
        if not ok:
            raise ValueError("Invalid cash adjustment evidence")
    _, ticker, currency, _, _ = cash._instrument(code)
    check(set(proof)==set("source symbol provider_symbol basis original_entry_price raw_entry_price "
                          "raw_exit_price adjusted_entry adjusted_exit currency entry_date exit_date "
                          "dividends series_hash".split()))
    check(h["status"]=="matured" and proof["symbol"]==code and proof["source"]==cash.SOURCE
          and proof["currency"]==currency and proof["provider_symbol"]==ticker and entry<end
          and proof["entry_date"]==entry and proof["exit_date"]==end
          and re.fullmatch("[0-9a-f]{64}",proof["series_hash"]))
    check(all(cash._positive(proof[k]) for k in ("original_entry_price","raw_entry_price",
                                                   "raw_exit_price","adjusted_entry","adjusted_exit")))
    dividends = proof["dividends"]
    check(type(dividends) is list and len(dividends)<=60 and
          proof["basis"]==("cash_adjusted_to_entry" if dividends else "raw_open_pair"))
    factor, last = 1., end+1
    for event in reversed(dividends):
        check(set(event)=={"date","amount","previous_close"} and type(event["date"]) is int
              and entry<event["date"]<last and cash._positive(event["amount"])
              and cash._positive(event["previous_close"]) and event["amount"]<event["previous_close"])
        factor *= 1-event["amount"]/event["previous_close"]
        last = event["date"]
    check(h["entry_price"]==proof["original_entry_price"]==proof["raw_entry_price"]
          and proof["adjusted_entry"]==h["entry_price"]*factor
          and proof["raw_exit_price"]==proof["adjusted_exit"]
          and h["exit_price"]==proof["raw_exit_price"]/factor)
    fee = cost_bps/10000
    gain = ((h["exit_price"]/h["entry_price"])*(1-fee)/(1+fee)-1)*100
    check(math.isfinite(gain) and h["return_pct"]==round(gain,6))
    if evidence_dir is not None:
        data = read_sealed(Path(evidence_dir)/"cash"/(proof["series_hash"]+".json"))
        check(cash.resolve(code,data,entry,end,h["entry_price"],cost_bps)==dict(h,code=code))


def verify_study(rows, directory, cost_bps):
    seen, terms = {}, {}
    for row in rows:
        # One pool, multiple selection rules. A settled fill in the same row
        # must keep its proof on every side. Don't infer a proof requirement
        # for an independently sealed trial that predates cash verification.
        local = {}
        for name in ("branch","parent","pool"):
            for h in row.get(name, {}).get("holdings", ()):
                if h.get("status") == "matured":
                    present = "price_evidence" in h
                    if local.setdefault(h["code"], present) != present:
                        raise ValueError("Missing repeated cash evidence")
                if "price_evidence" not in h:
                    continue
                key = (h["code"],row["entry_date"],row["exit_date"],h["price_evidence"]["series_hash"])
                if key in seen:
                    if h != seen[key]:
                        raise ValueError("Conflicting duplicate price evidence")
                else:
                    verify_fill(key[0],h,key[1],key[2],cost_bps,evidence_dir=directory)
                    # Two complete histories may differ after exit. Agree on
                    # prices, costs and held-period cash, not the file name.
                    proof = {k:v for k,v in h["price_evidence"].items() if k != "series_hash"}
                    values = (h["entry_price"],h["exit_price"],h["return_pct"],proof)
                    if terms.setdefault(key[:3],values) != values:
                        raise ValueError("Different terms for the same cash trade")
                    seen[key] = h


class Audit:
    """Deferred queries only for due, unresolved recorded purchases. No network unless enabled."""
    def __init__(self, directory, now, *, provider=None, seconds=32, limit=16):
        self.directory = Path(directory)
        self.now = now
        self.provider = provider
        self.seconds = seconds
        self.until = None
        self.limit = limit
        self.tapes = {}
        self.paid = set()

    def resolve(self, code, start, end, prior, cost, observed):
        if (not self.provider or not end or not prior or not start or prior.get("return_pct") is not None
                or not cash._positive(prior.get("entry_price")) or observed.get(start)!=2 or observed.get(end)!=2):
            return None
        if self.until is None:
            self.until = time.monotonic() + self.seconds
        if code not in self.tapes:
            if len(self.tapes)>=self.limit or time.monotonic()>=self.until:
                return None
            self.tapes[code] = None
            try:
                raw = self.provider(code, min(self.until,time.monotonic()+7))
                if raw and time.monotonic() <= self.until:
                    self.tapes[code] = cash.decode(code,raw,self.now)
            except (ValueError,RuntimeError,IndexError,TypeError,KeyError,OSError,ArithmeticError,AttributeError):
                return None
        tape = self.tapes.get(code)
        if not tape:
            return None
        record = cash.resolve(code,tape,start,end,prior["entry_price"],cost)
        if not record:
            return None
        # Keep evidence only when it actually supports a new completed trade.
        verify_fill(code, record, start, end, cost)
        sealed(self.directory/"cash"/(tape["sha256"]+".json"),tape)
        self.paid.add((code,start,end))
        return record


def repair_tracking(rows, sources, rules, audit, cost):
    """Protect official openings and known company events even on a secondary quote."""
    from scripts.site_events import blocked
    for row in rows:
        a,b = row["entry_date"],row["exit_date"]
        if not row["prospective"] or not a or not b:
            continue
        for basket in row["baskets"].values():
            changed = False
            holdings = basket["holdings"]
            for i,h in enumerate(holdings):
                code=h["code"]
                if (not h.get("entry_conflict") or h["status"]!="missing_exit"
                        or blocked(rules,row,code,b) or blocked(rules,row,code,a)):
                    continue
                flags = {a:0,b:0}
                for r in sources.get(code,()):
                    for day in flags:
                        if usable_open(r.get(day)):
                            flags[day] |= 2 if r[day][5] else 1
                fill = audit.resolve(code,a,b,h,cost,flags)
                if fill:
                    holdings[i] = fill
                    changed = True
            if changed:
                gains = [h["return_pct"] for h in holdings if h["return_pct"] is not None]
                complete = len(gains)==basket["count"]==len(holdings)>0
                basket.update(known_count=len(gains),complete=complete,
                              return_pct=round(sum(gains)/len(gains),6) if complete else None)


def preserve_cash(source, destination):
    """Copy only sealed, content-addressed evidence without overwriting a conflict."""
    base, target = Path(source)/"cash", Path(destination)/"cash"
    if base.is_symlink() or target.is_symlink() or target.parent.is_symlink():
        raise ValueError("Linked cash archive")
    for file in base.glob("*.json"):
        if file.is_symlink() or (target/file.name).is_symlink() or not re.fullmatch("[0-9a-f]{64}",file.stem):
            raise ValueError("Invalid cash evidence path")
        tape = read_sealed(file)
        if (tape["sha256"] != file.stem or
                cash._digest({k:v for k,v in tape.items() if k!="sha256"}) != file.stem):
            raise ValueError("Invalid cash evidence digest")
        sealed(target/file.name,tape)
