"""Bounded, deterministic OHLCV grammar for a separate paper experiment.

Only sealed daily bars enter the ranker. The generation, archived formula keys
and a previously evaluated parent determine which four hypotheses to inspect.
A failed hypothesis is never replaced after inspecting its training outcome.
"""
from datetime import datetime, timezone
from functools import lru_cache
from itertools import combinations, product
from math import fsum, isclose, isfinite, log
from statistics import fmean
import re

from screener.research_lab import digest
from screener.research_signals import FEATURES, SEEDS, expression_values, raw_features, standardize
from screener.tracking import instant
from scripts import evolution_signals as core
from scripts.verify_evolution import symbol
from scripts.verify_oversold import date_id, number

NAMES = ("money_flow", "volume_tilt", "range_ease", "low_reclaim",
         "high_hold", "overnight", "loss_shape", "vwap_discount")
DAYS = (3, 5, 8, 12, 20, 30)
OPS = ("mean", "both", "either")
BLOCKERS = ("unchanged", "duplicate", "weak_rank", "similar", "no_gain", "weaker_parent")
POLICY = {
    "version": "bounded-bars-v1", "base": core.DEFINITION,
    "days": list(DAYS), "names": list(NAMES), "ops": ["solo", *OPS],
    "formulas": [
        "sum(V*(2*C-H-L)/(H-L))/sum(V), zero position for a flat bar",
        "sum(V*sign(C-prevC))/sum(V)",
        "(prior-current)/(prior+current) for sums of (H-L)/prevC over adjacent windows",
        "C/latest_window_min_L - 1",
        "mean(C)/latest_window_max_H - 1",
        "mean(log(O/prevC))",
        "-max(0,largest log loss)/sum(abs(log(C/prevC)))",
        "1-C/(sum(V*(H+L+C)/3)/sum(V)), daily typical price proxy",
    ],
    "score": "rank solo or mean/min/max of two midranks, rerank, add control midrank, ID ties",
    "deck": "v1 interleaved 48 singles, 3024 canonical pairs, step 811",
    "batch": 4, "children": 2, "recent": 12, "capacity": 3072,
    "window": core.RULES["window"], "top": core.RULES["top"],
    "min_changed": core.RULES["min_changed"], "min_usable": 18,
    "max_similarity": core.RULES["max_similarity"], "min_ic": core.RULES["min_rank_ic"],
    "min_delta": .05, "parent_margin": .000001,
    "controls": "old raw features, seeds, eight adaptive scores, parent, recent, earlier slots",
    "blockers": list(BLOCKERS), "winner": "max paired delta, mean rank IC, first slot",
}
DEFINITION = digest(POLICY)


def _check(ok):
    if not ok:
        raise ValueError("Invalid mining evidence or formula")


def verify_spec(spec):
    """Validate a canonical data-only expression. No nested expressions or text."""
    _check(type(spec) is dict and spec.keys() == {"op","terms"})
    op, terms = spec["op"], spec["terms"]
    _check(type(op) is str and op in ("solo", *OPS) and type(terms) is list)
    _check(len(terms) == (1 if op == "solo" else 2))
    previous = ""
    for t in terms:
        _check(type(t) is dict and t.keys() == {"days","name"})
        _check(type(t["name"]) is str and t["name"] in NAMES and t["name"] > previous
               and type(t["days"]) is int and t["days"] in DAYS)
        previous = t["name"]
    return True


def _terms(spec):
    return tuple((t["name"],t["days"]) for t in spec["terms"])


def _spec(recipe):
    op, terms = recipe
    return {"op":op, "terms":[{"name":name,"days":days} for name,days in terms]}


@lru_cache(maxsize=3072)
def _key(recipe):
    return digest(_spec(recipe))


@lru_cache(maxsize=1)
def _deck():
    # Each turn starts with a different family and time scale. The permutation
    # is fixed before seeing any returns. 811 is coprime to 3024.
    singles = [("solo", ((name,DAYS[(i + j + 2) % len(DAYS)]),))
               for j in range(len(DAYS)) for i,name in enumerate(NAMES)]
    raw = [(op, ((a,x),(b,y))) for x,y in product(DAYS,repeat=2)
           for a,b in combinations(sorted(NAMES),2) for op in OPS]
    mixed = [raw[(811*i) % len(raw)] for i in range(len(raw))]
    deck = singles[:8]
    for i, single in enumerate(singles[8:]):
        deck.extend([single, *mixed[i*3:i*3+3]])
    deck.extend(mixed[3*(len(singles)-8):])
    return tuple(deck)


def _children(parent, generation):
    # Retain one mechanism exactly. Add a different mechanism, not a new
    # lookback for the same phenomenon. A pair never grows a third term.
    atoms = _terms(parent)
    names = {name for name,_ in atoms}
    choices = [(n,w) for w in DAYS for n in NAMES if n not in names]
    for i in range(len(choices)*len(OPS)):
        for j,old in enumerate(atoms):
            add = choices[(i + generation*5 + j) % len(choices)]
            op = OPS[(generation + j + i//len(choices)) % len(OPS)]
            yield op,tuple(sorted((old,add)))


def is_child(spec, parent):
    verify_spec(spec)
    if not parent or spec["op"] == "solo":
        return False
    verify_spec(parent)
    old, new = set(_terms(parent)), set(_terms(spec))
    return len(old & new) == 1 and bool({n for n,_ in new} - {n for n,_ in old})


def generate(*, generation, parent, seen):
    """Return the precommitted candidates, without reading the training sample.

    Supply the ordered key-to-spec archive for full comparisons. Bare key sets
    provide exact global exclusion only, with no recent scores to reconstruct.
    """
    _check(type(generation) is int and generation >= 1 and type(seen) in (dict,set,frozenset))
    _check(len(seen) <= POLICY["capacity"])
    for key in seen:
        _check(type(key) is str and re.fullmatch("[0-9a-f]{64}",key))
        if isinstance(seen,dict):
            verify_spec(seen[key])
            _check(key == digest(seen[key]))
    used, result = set(seen), []
    if parent is not None:
        verify_spec(parent)
        _check(digest(parent) in used)
        for recipe in _children(parent,generation):
            key = _key(recipe)
            if key not in used:
                used.add(key)
                result.append(_spec(recipe))
                if len(result) == POLICY["children"]:
                    break
    deck = _deck()
    first = ((generation-1)*POLICY["batch"]) % len(deck)
    for i in range(len(deck)):
        recipe = deck[(first+i) % len(deck)]
        key = _key(recipe)
        if key in used:
            continue
        spec = _spec(recipe)
        if is_child(spec,parent):
            continue
        used.add(key)
        result.append(spec)
        if len(result) == POLICY["batch"]:
            break
    return result


def _value(bars, name, n):
    recent = bars[-n:]
    if name == "low_reclaim":
        return recent[-1][4]/min(r[3] for r in recent) - 1
    if name == "high_hold":
        return fmean(r[4] for r in recent)/max(r[2] for r in recent) - 1
    if name == "money_flow":
        return (fsum(r[5]*(2*r[4]-r[2]-r[3])/(r[2]-r[3]) if r[2]>r[3] else 0.
                     for r in recent) / fsum(r[5] for r in recent))
    if name == "vwap_discount":
        typical = fsum(r[5]*(r[2]+r[3]+r[4])/3 for r in recent)/fsum(r[5] for r in recent)
        return 1 - recent[-1][4]/typical
    if name == "range_ease":
        spans = [(r[2]-r[3])/p[4] for p,r in zip(bars[-2*n-1:-1],bars[-2*n:])]
        prior, current = fsum(spans[:n]), fsum(spans[n:])
        return (prior-current)/(prior+current) if prior+current > 0 else 0.
    pairs = zip(bars[-n-1:-1],recent)
    if name == "overnight":
        return fmean(log(r[1]/p[4]) for p,r in pairs)
    if name == "volume_tilt":
        return fsum(r[5]*((r[4]>p[4])-(r[4]<p[4])) for p,r in pairs)/fsum(r[5] for r in recent)
    if name == "loss_shape":
        returns = [log(r[4]/p[4]) for p,r in pairs]
        total = fsum(abs(x) for x in returns)
        return min(0.,min(returns))/total if total else 0.
    raise ValueError("Unknown mining mechanism")


def _rank(values):
    _check(all(isfinite(v) for v in values.values()))
    # Integer doubled midranks avoid changing the order of exact ties when
    # the same sum is formed from different fractions.
    count = 2*len(values)
    return {code:round(v*count) for code,v in core.ranks(values).items()}


def _frame(frame):
    market = frame["market"]
    _check(market in core.RULES["markets"])
    frozen = instant(frame["frozen_at"])
    core.validate_frame(frame,frozen)
    for code,bars in frame["bars"].items():
        symbol(market,code)
        _check(all(type(x) in (float,int) for bar in bars for x in bar[:6]))
        # Independent of any provider fields or later outcomes. The original
        # 12 control inputs must themselves agree with these sealed bars.
        rebuilt = raw_features(bars)
        _check(all(isclose(rebuilt[k],frame["panel"][code][k],rel_tol=1e-8,abs_tol=1e-6)
                   for k in FEATURES))
    return frozen


class _Panel:
    """Pure ranking context for one cross-section. No returns are passed in."""
    def __init__(self,frame):
        self.bars = frame["bars"]
        self.cache = {}
        self.panel = frame["panel"]
        self.norm = standardize(self.panel)
        self.base = _rank(expression_values(core.SEED["expression"],self.norm))

    def score(self,spec):
        signals = []
        for atom in _terms(spec):
            if atom not in self.cache:
                self.cache[atom] = _rank({k:_value(bars,*atom) for k,bars in self.bars.items()})
            signals.append(self.cache[atom])
        raw = signals[0]
        if len(signals) == 2:
            combine = {"mean":lambda x,y:x+y,"both":min,"either":max}[spec["op"]]
            raw = _rank({c:combine(signals[0][c],signals[1][c]) for c in self.bars})
        return _rank({c:self.base[c]+raw[c] for c in self.bars})

    def controls(self,frame,refs):
        values = [_rank({c:r[k] for c,r in self.panel.items()}) for k in sorted(FEATURES)]
        values += [_rank(expression_values(s["expression"],self.norm)) for s in SEEDS]
        values += list(core.rank_panel(frame)["scores"].values())
        values += [self.score(spec) for spec in refs]
        return values


def select(frame_dict,spec):
    """The only selection path, identical in training and prospective use."""
    verify_spec(spec)
    _frame(frame_dict)
    return core.leaders(_Panel(frame_dict).score(spec))


def _history(parent,seen):
    refs = list(seen.values())[-POLICY["recent"]:] if isinstance(seen,dict) else []
    if parent is not None and parent not in refs:
        refs.append(parent)
    return refs


def _measure(scores, holdings, rates):
    return fmean(rates[c] for c in holdings), core.correlation(scores,core.ranks(rates))


def _evidence(rows,frame,cutoff):
    from scripts.site_evolution import last_completed, next_open, offset
    _check(len(rows) == POLICY["window"])
    market = rows[0]["id"][:2]
    _check(market in core.RULES["markets"])
    # A caller replaying an earlier decision passes its own closed-session
    # cutoff. The additional live clock ceiling prevents a future label.
    live = offset(market,last_completed(market,datetime.now(timezone.utc)),-core.RULES["embargo"])
    if cutoff is None:
        cutoff = live
    date_id(cutoff)
    ids, last = set(), 0
    for row in rows:
        name = row["id"]
        _check(type(name) is str and re.fullmatch(market+r"_[0-9]{8}",name) and name not in ids)
        ids.add(name)
        date_id(int(name[3:]))
        entry, end = row["entry"],row["exit"]
        date_id(entry)
        date_id(end)
        _check(last < entry < end <= min(cutoff,live) and int(name[3:]) < entry
               and offset(market,entry,core.RULES["days"]) == end)
        last = entry
    for row in rows:
        snap = frame(row["id"])
        _check(snap["id"] == row["id"] and snap["market"] == market)
        frozen = _frame(snap)
        _check(next_open(market,frozen) <= row["entry"])
        rates = row["returns"]
        _check(type(rates) is dict and rates.keys() == snap["bars"].keys())
        for x in rates.values():
            number(x,True)
            _check(x >= -100)
        _check(row["evidence"] == digest(rates))
        yield row,snap


def _candidate(spec,index,observations,child):
    measured = [row[index] for row in observations]
    usable = [ic for _,ic,_,_,_,_ in measured if ic is not None]
    ic = fmean(usable) if usable else None
    delta = fmean(v[0] for v in measured)
    changed = sum(v[2] for v in measured)
    groups = [[abs(x) for x in group if x is not None]
              for group in zip(*(v[3] for v in measured))]
    similarity = max((fmean(g) for g in groups if g),default=None)
    duplicate = any(all(same) for same in zip(*(v[4] for v in measured)))
    weaker = child and delta <= fmean(v[5] for v in measured)+POLICY["parent_margin"]
    blocked = [
        changed < POLICY["min_changed"], duplicate,
        len(usable)<POLICY["min_usable"] or ic is None or ic<=POLICY["min_ic"],
        similarity is None or similarity >= POLICY["max_similarity"],
        delta < POLICY["min_delta"], weaker,
    ]
    return dict(spec=spec,key=digest(spec),delta=delta,ic=ic,changed=changed,similarity=similarity,
                blockers=[k for k,b in zip(BLOCKERS,blocked) if b])


def propose(rows,frame,*,generation,parent,seen,cutoff=None):
    """Evaluate at most four frozen hypotheses against the same unfiltered control."""
    specs = generate(generation=generation,parent=parent,seen=seen)
    if not specs or len(rows)<POLICY["window"]:
        return {"candidates":[],"pick":None}
    refs = _history(parent,seen)
    observations = []
    for row,snap in _evidence(rows,frame,cutoff):
        panel = _Panel(snap)
        rates = row["returns"]
        control = core.leaders(panel.base)
        _check(control == row["baskets"][core.BASE])
        base = fmean(rates[c] for c in control)
        comparisons = panel.controls(snap,refs)
        cohorts = [set(core.leaders(v)) for v in comparisons]
        parent_gain = None
        if parent is not None:
            parent_gain = fmean(rates[c] for c in core.leaders(panel.score(parent))) - base
        # Freeze rankings for this row first. Only then look up the returns.
        scores = [panel.score(spec) for spec in specs]
        batch = []
        for values in scores:
            held = core.leaders(values)
            gain, ic = _measure(values,held,rates)
            same = [set(held) == h for h in cohorts]
            similar = [core.correlation(values,x) for x in comparisons]
            batch.append((gain-base,ic,set(held)!=set(control),similar,same,parent_gain))
            comparisons.append(values)
            cohorts.append(set(held))
        observations.append(batch)
    candidates = [_candidate(spec,i,observations,is_child(spec,parent)) for i,spec in enumerate(specs)]
    best = max((c for c in candidates if not c["blockers"]),default=None,key=lambda c:(c["delta"],c["ic"]))
    return {"candidates":candidates,"pick":best["key"] if best else None}
