"""Generate a bounded family of new formulas, then score only later, locked decisions.

This is a side experiment: it cannot affect the approved strategy, the primary
adaptive book, or its checkpoints. It owns no price fetches or model budget.
"""
from copy import deepcopy
from functools import lru_cache
from statistics import fmean
from datetime import timedelta

from screener.research_lab import digest
from screener.tracking import instant
from scripts.evolution_signals import RULES, require, bought_change
from scripts import mining_signals as signals
from scripts.site_evolution import next_open, offset, last_completed

TESTS = 4
WAIT_SESSIONS = 20
ORIGINAL = dict(version=1, tests=TESTS, generator=signals.DEFINITION, primary=RULES,
              renewal="all reserved windows paid; embargo and new label",
              keep="changed >=2; both mean net deltas >0; stress vs index >0; worst net >=-10",
              scope="exploration only; never promote")
LEGACY = digest(ORIGINAL)
POLICY = dict(ORIGINAL, version=2, wait_sessions=WAIT_SESSIONS,
              renewal="v1 or unresolved after fourth exit + wait_sessions, strict >",
              reset="first eligible decision; exclude all four labels forever; new post-group label; no parent")
DEFINITION = digest(POLICY)


def new_lab():
    return dict(definition=DEFINITION, rounds=[], trials=[], unresolved=[])


def metrics(codes, result):
    """Use exactly the openings, volumes, fees and full-pool settlements of the linked decision."""
    net = fmean(result["returns"][code] for code in codes)
    fee = RULES["stress"]/10000
    stress = fmean((h["exit_price"]/h["entry_price"]*(1-fee)/(1+fee)-1)*100
                   if h["status"]=="matured" else 0.
                   for h in (result["fills"][code] for code in codes))
    return dict(net=net, vs_control=net-result["control"], vs_index=net-result["index"],
                stress_index=stress-result["index"])


def feedback(trials, results, decisions):
    if len(trials) != TESTS or any(t["decision"] not in results for t in trials):
        return None
    values = [metrics(t["selected"],results[t["decision"]]) for t in trials]
    scores = {k:fmean(v[k] for v in values) for k in values[0]}
    changed = sum(t["changed"] for t in trials)
    controls = {d["id"]:d["control"] for d in decisions}
    executed = sum(bought_change(dict(t, control=controls[t["decision"]]),results[t["decision"]]) for t in trials)
    worst = min(v["net"] for v in values)
    keep = (changed >= TESTS//2 and executed >= TESTS//2 and worst >= RULES["worst"] and
            all(scores[k]>0 for k in ("vs_control","vs_index","stress_index")))
    return dict(**scores, changed=changed, executed=executed, worst=worst, keep=keep,
                evidence=digest([dict(trial=t["id"],result=results[t["decision"]]) for t in trials]))


def specs(rounds):
    return {v["key"]:v["spec"] for r in rounds for v in r["candidates"]}


def signed(data):
    return dict(**data, id=digest(data))


def _receipt(trials, results, missing):
    """A later fill must never replace the original absence in this receipt."""
    return digest([dict(trial=t["id"], outcome=None if t["decision"] in missing
                        else digest(results[t["decision"]])) for t in trials])


def _reserve(lab, book, market, current, clock):
    """Freeze an unresolved group independently of whether a fresh search succeeds.

    Called only for an actual new, eligible primary decision. At this point
    advance() has just tried settlement through the current completed session.
    """
    if not lab["rounds"]:
        return False
    prior = lab["rounds"][-1]
    if not prior["pick"] or any(u["round"] == prior["id"] for u in lab["unresolved"]):
        return False
    locked = [t for t in lab["trials"] if t["round"] == prior["id"]]
    if len(locked) != TESTS:
        return False
    gaps = [t["decision"] for t in locked if t["decision"] not in book["results"]]
    day = current["session"]
    # Count completed exchange sessions, never wall days or the number of runs.
    if not gaps or offset(market,day,-WAIT_SESSIONS) <= locked[-1]["exit"]:
        return False
    now = clock()
    if (instant(current["at"]) > now or day != last_completed(market,now)
            or current["entry"] != next_open(market,now)):
        return False
    lab["unresolved"].append(signed(dict(
        round=prior["id"], decision=current["id"], session=day, at=now.isoformat(),
        deadline=offset(market,locked[-1]["exit"],WAIT_SESSIONS),
        trials=[t["id"] for t in locked], missing=gaps,
        evidence=_receipt(locked,book["results"],gaps))))
    return True


def _clean_training(lab,book,panels,cutoff):
    """Keep all decision reservations. Quarantine the ENTIRE affected cohort,
    including any original winners, losers and subsequently repaired labels.
    """
    excluded = {u["round"] for u in lab["unresolved"]}
    blocked = {t["decision"] for t in lab["trials"] if t["round"] in excluded}
    ledger = dict(book, results={k:v for k,v in book["results"].items() if k not in blocked})
    rows = panels.training(ledger,cutoff)
    # Legacy rows can enter before the first posted decision but exit during
    # it. Never top up a contaminated batch with hand-picked older winners.
    return [row for row in rows if _outside(row,book,blocked)]


def _outside(row,book,blocked):
    return all(row["exit"]<=d["entry"] or row["entry"]>=d["exit"]
               for d in book["decisions"] if d["id"] in blocked)


def mine(lab, book, panels, decision, clock):
    """At most one search and one paper selection per actual primary decision."""
    rounds, trials = lab["rounds"], lab["trials"]
    day, market = decision["session"], panels.market
    now = clock()
    require(instant(decision["at"]) <= now, "Future paper order")
    if next_open(market,now)!=decision["entry"] or day!=last_completed(market,now):
        return "late"
    if any(t["decision"]==decision["id"] for t in trials):
        return "duplicate"
    prior = rounds[-1] if rounds else None
    since = [t for t in trials if prior and t["round"]==prior["id"]]
    parent = None
    proof = None
    cutoff = offset(market,day,-RULES["embargo"])
    restart = prior and any(u["round"]==prior["id"] for u in lab["unresolved"])
    if not restart and prior and prior["pick"] and len(since)==TESTS:
        proof = feedback(since,book["results"],book["decisions"])
        if not proof:
            return "pending"
        if since[-1]["exit"] > cutoff:
            return "embargo"
        if proof["keep"]:
            parent = prior["pick"]
    if not prior or not prior["pick"] or len(since)==TESTS:
        if prior and now-instant(prior["at"]) < timedelta(days=RULES["cooldown_days"]):
            return "embargo"
        rows = _clean_training(lab,book,panels,cutoff)
        floor = since[-1]["exit"] if restart else prior["end"] if prior else 0
        if len(rows)<RULES["window"] or rows[-1]["exit"] <= floor:
            return "training"
        known = specs(rounds)
        output = signals.propose(rows,panels.frame,generation=len(rounds)+1,
                                 parent=known.get(parent),seen=known,cutoff=cutoff)
        if not output["candidates"]:
            return "exhausted"
        # The old source digest alone cannot prove which rows were excluded.
        # Keep per-row commitments, never model payloads or raw vendor fields.
        if lab["unresolved"]:
            output["basis"] = [dict(entry=r["entry"],exit=r["exit"],evidence=r["evidence"],
                                    frame=digest(panels.frame(r["id"]))) for r in rows]
        now = clock()
        if next_open(market,now)!=decision["entry"] or day!=last_completed(market,now):
            return "late"
        prior = signed(dict(generation=len(rounds)+1, decision=decision["id"], at=now.isoformat(),
                      session=day, parent=parent, feedback=proof, start=rows[0]["entry"],
                      end=rows[-1]["exit"], inputs=[r["id"] for r in rows],
                      source=digest([r["evidence"] for r in rows]), **output))
        rounds.append(prior)
    if not prior["pick"]:
        return "rejected"
    chosen = specs([prior])[prior["pick"]]
    selected = signals.select(panels.frame(decision["input"]), chosen)
    stamp = clock()
    if next_open(market,stamp)!=decision["entry"] or day!=last_completed(market,stamp):
        if rounds[-1]["decision"]==decision["id"]:
            rounds.pop()
        return "late"
    trial = signed(dict(round=prior["id"], decision=decision["id"], selected=selected,
                        changed=set(selected)!=set(decision["control"]), at=stamp.isoformat(),
                        entry=decision["entry"], exit=decision["exit"]))
    trials.append(trial)
    return "locked"


def run(book, panels, stage, clock):
    """Commit only complete, independently verifiable mutations."""
    if stage not in ("control","frozen"):
        # Idle settlements should not hide exhaustion. A final accepted generation
        # still needs real trials and feedback even if it used the last formula.
        lab = book.get("mining")
        if lab and lab.get("rounds") and (
                sum(len(r["candidates"]) for r in lab["rounds"]) == signals.POLICY["capacity"]):
            last = lab["rounds"][-1]
            if not last["pick"] or any(u["round"] == last["id"] for u in lab.get("unresolved", [])):
                return "exhausted"
            trials = [t for t in lab["trials"] if t["round"] == last["id"]]
            if len(trials) == TESTS and all(t["decision"] in book["results"] for t in trials):
                return "exhausted"
        return "idle"
    lab = deepcopy(book.get("mining",new_lab()))
    try:
        if lab["definition"]==LEGACY:
            verify(lab,book,panels.market,clock(),panels.frame)
            lab.update(definition=DEFINITION, unresolved=[])
        if _reserve(lab,book,panels.market,book["decisions"][-1],clock):
            verify(lab,book,panels.market,clock(),panels.frame)
            book["mining"] = deepcopy(lab)
        status = mine(lab,book,panels,book["decisions"][-1],clock)
        verify(lab,book,panels.market,clock(),panels.frame)
        book["mining"] = lab
        return status
    except (ValueError, KeyError, IndexError, TypeError, ArithmeticError, OSError, RuntimeError) as exc:
        print(f"::warning::{panels.market} candidate mining retained ({type(exc).__name__})")
        return "retained"


def ensure_prefix(before, after):
    if "mining" not in before:
        return
    require("mining" in after, "Missing mining archive")
    a,b = before["mining"],after["mining"]
    require((a["definition"]==LEGACY and b["definition"] in (LEGACY,DEFINITION)) or
            a["definition"]==b["definition"]==DEFINITION, "Mining policy changed")
    for k in ("rounds","trials","unresolved"):
        old, new = a.get(k,[]), b.get(k,[])
        require(digest(old) == digest(new[:len(old)]), "Lost mining evidence")
    old_decisions = {d["id"] for d in before["decisions"]}
    for u in b.get("unresolved",[])[len(a.get("unresolved",[])):]:
        require(u["decision"] not in old_decisions and not set(u["missing"]) & before["results"].keys(),
                "Retroactive unresolved decision")



def audit_inputs(book,panels,upper):
    """Optional offline replay from sealed rows. Do not replace late or missing
    prices by rerunning training() on today's larger set of completed labels.
    """
    from scripts.evolution_signals import rank_panel
    lab = book["mining"]
    verify(lab,book,panels.market,upper,panels.frame)
    known = {}
    dmap = {d["input"]:d for d in book["decisions"]}
    for r in lab["rounds"]:
        cutoff = offset(panels.market,r["session"],-RULES["embargo"])
        wanted = set(r["inputs"])-dmap.keys()
        historical = {}
        if wanted:
            first = book["decisions"][0]["entry"]
            for v in panels.prior_rows(cutoff,first):
                name = v["input_id"]
                if name in wanted:
                    historical[name] = (v["entry_date"],v["exit_date"],
                                        {h["code"]:h["return_pct"] for h in v["pool"]["holdings"]})
                    wanted.remove(name)
                    if not wanted:
                        break
        require(not wanted,"Missing original training record")
        rows = []
        for name in r["inputs"]:
            if name in dmap:
                d = dmap[name]
                entry,end,rates = d["entry"],d["exit"],book["results"][d["id"]]["returns"]
            else:
                entry,end,rates = historical[name]
            rows.append(dict(id=name,entry=entry,exit=end,returns=rates,evidence=digest(rates),
                             baskets=rank_panel(panels.frame(name))["baskets"]))
        require((r["start"],r["end"])==(rows[0]["entry"],rows[-1]["exit"]) and
                r["source"]==digest([v["evidence"] for v in rows]),"Training source changed")
        if "basis" in r:
            require(all(all(v[k]==b[k] for k in ("entry","exit","evidence"))
                        for v,b in zip(rows,r["basis"])),"Training date or price changed")
        original = signals.propose(rows,panels.frame,generation=r["generation"],
                                   parent=known.get(r["parent"]),seen=known,cutoff=cutoff)
        require(digest(original)==digest({k:r[k] for k in ("candidates","pick")}),
                "Different original proposal")
        known.update(specs([r]))
    return len(lab["rounds"])


def _verify_reserves(lab,book,market,upper,indexed,decisions):
    from scripts.verify_evolution import check, signed as check_id
    from scripts.verify_oversold import fields, timestamp, date_id, digest as hex_id
    prior = None
    freezes = {}
    items = lab.get("unresolved",[])
    check(type(items) is list and len(items)<=len(lab["rounds"]))
    for u in items:
        fields(u,"id round decision session at deadline trials missing evidence")
        check_id(u)
        for k in ("round","decision","evidence"):
            hex_id(u[k])
        timestamp(u["at"])
        date_id(u["session"])
        date_id(u["deadline"])
        now = instant(u["at"])
        d = decisions.get(u["decision"])
        locked = indexed.get(u["round"],[])
        check(d and len(locked)==TESTS and u["round"] not in freezes and
              u["trials"]==[t["id"] for t in locked] and
              (prior is None or prior < now) and instant(d["at"])<=now<=upper and
              u["session"]==d["session"]==last_completed(market,now) and
              d["entry"]==next_open(market,now) and
              u["session"]>u["deadline"]==offset(market,locked[-1]["exit"],WAIT_SESSIONS))
        missing = u["missing"]
        ids = [t["decision"] for t in locked]
        check(type(missing) is list and missing and missing==[k for k in ids if k in missing]
              and all(k in book["results"] or k in missing for k in ids))
        check(u["evidence"]==_receipt(locked,book["results"],missing))
        freezes[u["round"]] = u
        prior = now
    return freezes


def _verify_basis(r,book,market,blocked,frame):
    """Verify every dated label, not just the endpoint after a restart."""
    from scripts.verify_evolution import check
    from scripts.verify_oversold import fields, date_id, digest as hex_id
    basis = r["basis"]
    check(type(basis) is list and len(basis)==len(r["inputs"]))
    by_name = {d["input"]:d for d in book["decisions"]}
    first = book["decisions"][0]["entry"]
    last = 0
    for name, row in zip(r["inputs"],basis):
        fields(row,"entry exit evidence frame")
        date_id(row["entry"])
        date_id(row["exit"])
        hex_id(row["evidence"])
        hex_id(row["frame"])
        check(last < row["entry"] and int(name[3:]) < row["entry"] and _outside(row,book,blocked) and
              offset(market,row["entry"],RULES["days"])==row["exit"])
        d = by_name.get(name)
        if d is None:
            check(row["entry"]<first)
        else:
            check(d["id"] not in blocked and d["id"] in book["results"] and
                  row["entry"]==d["entry"] and row["exit"]==d["exit"] and
                  row["frame"]==d["frame"] and
                  row["evidence"]==digest(book["results"][d["id"]]["returns"]))
        if frame is not None:
            snap = frame(name)
            check(snap["id"]==name and digest(snap)==row["frame"] and
                  next_open(market,instant(snap["frozen_at"]))<=row["entry"])
        last = row["entry"]
    check(r["start"]==basis[0]["entry"] and r["end"]==basis[-1]["exit"] and
          r["source"]==digest([row["evidence"] for row in basis]))


def verify(lab, book, market, upper, frame=None):
    """Restore by replaying each choice against its original frame and dated feedback."""
    from scripts.verify_evolution import check, names, signed as check_id
    from scripts.verify_oversold import fields, timestamp, date_id, number, digest as hex_id
    if frame is not None:
        frame = lru_cache(maxsize=32)(frame)
    check(lab["definition"] in (LEGACY,DEFINITION))
    fields(lab, "definition rounds trials"+(" unresolved" if lab["definition"]==DEFINITION else ""))
    rounds,trials = lab["rounds"],lab["trials"]
    decisions = {d["id"]:d for d in book["decisions"]}
    check(type(rounds) is list and type(trials) is list and
          max(len(trials),len(rounds))<=len(decisions))
    indexed, known = {}, {}
    last = 0
    for t in trials:
        fields(t,"id at round decision selected changed entry exit")
        check_id(t)
        hex_id(t["round"])
        hex_id(t["decision"])
        date_id(t["entry"])
        date_id(t["exit"])
        timestamp(t["at"])
        d = decisions[t["decision"]]
        names(market,t["selected"])
        check(len(t["selected"])==RULES["top"] and t["changed"] is (set(t["selected"])!=set(d["control"])))
        check((t["entry"],t["exit"])==(d["entry"],d["exit"]) and t["entry"]>=last
              and instant(d["at"])<=instant(t["at"])<=upper and
              next_open(market,instant(t["at"]))==t["entry"])
        last=t["exit"]
        indexed.setdefault(t["round"],[]).append(t)
    freezes = _verify_reserves(lab,book,market,upper,indexed,decisions)
    blocked = set()
    previous = None
    last = 0
    for n,r in enumerate(rounds,1):
        restart = freezes.get(previous["id"]) if previous else None
        if restart:
            blocked.update(t["decision"] for t in indexed[previous["id"]])
        fields(r,"id generation decision at session parent feedback start end inputs source candidates pick"
               +(" basis" if blocked else ""))
        check_id(r)
        timestamp(r["at"])
        hex_id(r["source"])
        current = decisions[r["decision"]]
        stamp = instant(r["at"])
        day = r["session"]
        for key in ("session","start","end"):
            date_id(r[key])
        cutoff = offset(market,day,-RULES["embargo"])
        check(type(r["generation"]) is int and r["generation"]==n and current["entry"]>last and
              current["session"]==day==last_completed(market,stamp) and instant(current["at"])<=stamp<=upper
              and next_open(market,stamp)==current["entry"] and r["start"]<r["end"]<=cutoff)
        inputs=r["inputs"]
        check(type(inputs) is list and len(inputs)==len(set(inputs))==RULES["window"])
        for k in inputs:
            check(len(k)==11 and k.startswith(market+"_") and k[3:].isdigit() and int(k[3:])<r["end"])
            date_id(int(k[3:]))
        if blocked:
            _verify_basis(r,book,market,blocked,frame)
        verdict = parent = None
        if previous:
            check(r["end"]>previous["end"] and
                  stamp-instant(previous["at"])>=timedelta(days=RULES["cooldown_days"]))
            if restart:
                check(previous["pick"] and instant(restart["at"])<=stamp and
                      restart["session"]<=day and r["end"]>indexed[previous["id"]][-1]["exit"])
            elif previous["pick"]:
                paid=indexed[previous["id"]]
                verdict=feedback(paid,book["results"],book["decisions"])
                check(verdict is not None and paid[-1]["exit"]<=cutoff)
                if verdict["keep"]:
                    parent=previous["pick"]
        check(digest(r["feedback"])==digest(verdict) and r["parent"]==parent)
        expected = signals.generate(generation=n,parent=known.get(parent),seen=known)
        candidates=r["candidates"]
        check(type(candidates) is list and candidates and [c["spec"] for c in candidates]==expected)
        policy=signals.POLICY
        for c in candidates:
            fields(c,"spec key delta ic changed similarity blockers")
            signals.verify_spec(c["spec"])
            check(c["key"]==digest(c["spec"]) and c["key"] not in known)
            known[c["key"]]=c["spec"]
            number(c["delta"],True)
            number(c["ic"])
            number(c["similarity"])
            check(type(c["changed"]) is int and 0<=c["changed"]<=RULES["window"] and
                  (c["ic"] is None or abs(c["ic"])<=1.000001) and
                  (c["similarity"] is None or 0<=c["similarity"]<=1.000001))
            fail=c["blockers"]
            check(type(fail) is list and [k for k in signals.BLOCKERS if k in fail]==fail)
            check("weaker_parent" not in fail or signals.is_child(c["spec"],known.get(parent)))
            check((c["changed"]<policy["min_changed"])==("unchanged" in fail) and
                  (c["delta"]<policy["min_delta"])==("no_gain" in fail) and
                  (c["ic"] is not None and c["ic"]>policy["min_ic"] or "weak_rank" in fail) and
                  (c["similarity"] is None or c["similarity"]>=policy["max_similarity"])==("similar" in fail))
        winner=max((v for v in candidates if not v["blockers"]),default=None,
                   key=lambda v:(v["delta"],v["ic"]))
        check(r["pick"]==(winner["key"] if winner else None))
        active=indexed.get(r["id"],[])
        check(not active if not winner else 1<=len(active)<=TESTS and active[0]["decision"]==current["id"])
        if r["id"] in freezes:
            check(instant(freezes[r["id"]]["at"])>=instant(active[-1]["at"]))
        for t in active:
            check(instant(t["at"])>=stamp)
            if frame is not None:
                snap=frame(decisions[t["decision"]]["input"])
                check(signals.select(snap,winner["spec"])==t["selected"])
        last=active[-1]["entry"] if active else current["entry"]
        previous=r
    check(set(indexed)<={r["id"] for r in rounds})
