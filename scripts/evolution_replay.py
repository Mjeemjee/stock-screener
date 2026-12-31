"""Read-only, as-recorded replay of published paper training and mining.

Use the actual IDs in each authenticated record. A late fill must never insert a
row into an earlier comparison, even if it now falls within the date window.
This routine has no price fetch, optimizer, state write or promotion path.
"""
from functools import lru_cache
from math import isclose, isfinite
from pathlib import Path

from screener import factor_research as research
from screener.research_lab import digest
from screener.tracking import instant
from scripts import evolution_signals as signals, mining_signals as formulas
from scripts import site_evolution as evo, site_mining as mining, verify_evolution as public
from scripts.evolution_diagnostic import diagnostic
from scripts.evolution_signals import RULES, require


def _match(expected, saved):
    """Preserve exact order and identities. Allow only tiny scoring round-off."""
    if type(expected) is dict:
        return (type(saved) is dict and saved.keys() == expected.keys()
                and all(_match(v,saved[k]) for k,v in expected.items()))
    if type(expected) is list:
        return (type(saved) is list and len(expected)==len(saved)
                and all(_match(a,b) for a,b in zip(expected,saved)))
    if type(expected) is float:
        return (type(saved) in (float,int) and isfinite(saved)
                and isclose(expected,saved,rel_tol=1e-12,abs_tol=1e-12))
    return type(expected) is type(saved) and expected==saved


def _historical(row, frame, panels):
    pool = row["pool"]
    names = set(frame["panel"])
    rate = {}
    require(row["due"] is True and pool["complete"] is True
            and row["benchmark_pct"] is not None and len(pool["holdings"])==len(names)
            and pool["count"]==pool["known_count"]==len(names), "Incomplete historical pool")
    # Old run snapshots truncate microseconds. Never assume session + 1 is entry.
    recorded = instant(row["frozen_at"])
    frozen = instant(frame["frozen_at"])
    require(recorded in (frozen,frozen.replace(microsecond=0))
            and evo.next_open(panels.market,recorded)==row["entry_date"],
            "Historical opening is not bound to this frame")
    fee = RULES["cost"] / 10000
    for h in pool["holdings"]:
        code = h["code"]
        require(code in names and code not in rate, "Different historical member")
        gain = h["return_pct"]
        require(type(gain) in (float,int) and isfinite(gain), "Missing historical gain")
        if h["status"]=="no_trade":
            require(gain==0 and set(h)=={"code","status","return_pct"}, "Unverified historical cash")
        else:
            buy,sell = h["entry_price"],h["exit_price"]
            require(h["status"]=="matured" and all(type(n) in (float,int) and isfinite(n)
                    and n>0 for n in (buy,sell))
                    and gain==round((sell/buy*(1-fee)/(1+fee)-1)*100,6), "Bad historical price or cost")
            if "price_evidence" in h:
                from scripts.site_price_audit import verify_fill
                verify_fill(code,h,row["entry_date"],row["exit_date"],RULES["cost"],
                            evidence_dir=panels.base)
        rate[code] = gain
    require(rate.keys()==names, "Historical member missing")
    return rate


class _Labels:
    def __init__(self,book,panels):
        self.book, self.panels = book, panels
        self.market = panels.market
        self.decisions = {d["input"]:d for d in book["decisions"]}
        require(len(self.decisions)==len(book["decisions"]), "Repeated decision frame")
        self.first = book["decisions"][0]["entry"] if self.decisions else 99999999
        # Local caches vanish at the end of this replay, never across archive restores.
        self.frame = lru_cache(maxsize=48)(panels.frame)
        self.label = lru_cache(maxsize=96)(self._label)
        self.history = {}

    def prepare(self, records):
        if not records:
            return
        wanted = {name for r in records for name in r["inputs"]} - self.decisions.keys()
        if wanted:
            cutoff = max(evo.offset(self.market,r["session"],-RULES["embargo"]) for r in records)
            for old in self.panels.prior_rows(cutoff,self.first):
                name = old["input_id"]
                if name in wanted:
                    self.history[name] = old
                    wanted.remove(name)
                    if not wanted:
                        break
            require(not wanted, "Original historical input missing")

    def _label(self,name):
        frame = self.frame(name)
        # Recompute even the old 12 inputs from the exact sealed OHLCV values.
        frozen = formulas._frame(frame)
        require(frame["id"]==name and frame["market"]==self.market, "Mismatched training frame")
        d = self.decisions.get(name)
        if d is not None:
            v = self.book["results"].get(d["id"])
            require(v and digest(frame)==d["frame"] and frozen<=instant(d["at"])
                    and evo.next_open(self.market,instant(d["at"]))==d["entry"],
                    "Missing or mismatched paper result")
            public.verify_result(self.market,d,v)
            entry,end,rates = d["entry"],d["exit"],v["returns"]
        else:
            row = self.history[name]
            entry,end = row["entry_date"],row["exit_date"]
            require(entry < self.first, "Legacy entry overlaps the paper ledger")
            rates = _historical(row,frame,self.panels)
        require(rates.keys()==frame["panel"].keys() and evo.next_open(self.market,frozen)<=entry
                and int(name[3:])<entry and evo.offset(self.market,entry,RULES["days"])==end,
                "Training labels not bound to the scheduled window")
        panel = signals.rank_panel(frame)
        return dict(id=name,entry=entry,exit=end,returns=rates,evidence=digest(rates),
                    baskets=panel["baskets"],grades=signals.grade(panel,rates))

    def rows(self,record):
        cutoff = evo.offset(self.market,record["session"],-RULES["embargo"])
        inputs = record["inputs"]
        require(len(inputs)==len(set(inputs))==RULES["window"], "Malformed training list")
        rows = [self.label(k) for k in inputs]
        require(all(x["entry"]<y["entry"] for x,y in zip(rows,rows[1:]))
                and (rows[0]["entry"],rows[-1]["exit"])==(record["start"],record["end"])
                and rows[-1]["exit"]<=cutoff
                and digest([r["evidence"] for r in rows])==record["source"],
                "Changed original training sequence")
        return rows,cutoff


def _cycle(labels,c,upper):
    public.verify_cycle(labels.market,c,upper)
    rows,cutoff = labels.rows(c)
    # The first eligible paper label must be in the actual window. Never
    # infer generation from all the results available at the later replay time.
    pairs = any(r["id"] in labels.decisions for r in rows)
    require(c["generation"]==(2 if pairs else 1), "Wrong generation of historical search")
    chosen = signals.choose(rows,pairs)
    if "diagnostic" in c:
        chosen["diagnostic"] = diagnostic(rows,chosen["pick"],cutoff=cutoff)
    require(_match(chosen,{k:c[k] for k in chosen}), "Primary selection differs from original inputs")


def _round(labels,r,known):
    rows,cutoff = labels.rows(r)
    if "basis" in r:
        basis = [dict(entry=t["entry"],exit=t["exit"],evidence=t["evidence"],
                      frame=digest(labels.frame(t["id"]))) for t in rows]
        require(digest(basis)==digest(r["basis"]), "Inconsistent quarantined history")
    expected = formulas.propose(rows,labels.frame,generation=r["generation"],
                                parent=known.get(r["parent"]),seen=known,cutoff=cutoff)
    require(_match(expected,{k:r[k] for k in ("candidates","pick")}),
            "Formula search differs from original inputs")


def audit_book(book, panels, upper, *, since_cycles=0, since_rounds=0):
    """Verify one already-validated paper book against sealed inputs, returning counts.

    By default replay every training and mining record. Offsets are for a
    caller that has separately verified an immutable prefix, never a public flag.
    """
    cycles = book["cycles"]
    lab = book.get("mining")
    rounds = lab["rounds"] if lab else []
    require(type(since_cycles) is int and 0<=since_cycles<=len(cycles)
            and type(since_rounds) is int and 0<=since_rounds<=len(rounds), "Invalid replay boundary")
    labels = _Labels(book,panels)
    if lab is not None:
        mining.verify(lab,book,panels.market,upper,labels.frame)
    records = cycles[since_cycles:]+rounds[since_rounds:]
    labels.prepare(records)
    for i,c in enumerate(cycles[since_cycles:],since_cycles):
        if i:
            prev = cycles[i-1]
            require(c["end"]>prev["end"] and (instant(c["at"])-instant(prev["at"])).total_seconds()
                    >=RULES["cooldown_days"]*86400, "Invalid historical review cadence")
        _cycle(labels,c,upper)
    known = mining.specs(rounds[:since_rounds])
    for r in rounds[since_rounds:]:
        _round(labels,r,known)
        known.update(mining.specs([r]))
    return dict(cycles=len(cycles)-since_cycles,rounds=len(rounds)-since_rounds)


def audit_state(archive,state,upper,*,verified=None):
    """After normal ledger/price/source verification. Does not modify production state."""
    if verified is not None:
        evo.ensure_prefix(verified,state)
    registry = research.load_state(Path(archive))
    output = {}
    for market in evo.MARKETS:
        old = verified["books"][market] if verified is not None else {}
        counts = len(old.get("cycles",[])),len(old.get("mining",{}).get("rounds",[]))
        output[market] = audit_book(state["books"][market],evo.Panels(Path(archive),registry,market),
                                    upper,since_cycles=counts[0],since_rounds=counts[1])
    return output
