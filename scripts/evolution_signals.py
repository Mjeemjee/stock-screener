"""Fixed, interpretable signal families for the website's two adaptive paper books.

Only prices already in a sealed observation are inputs to the signal functions.
Outcomes are arguments of grade(), never inputs to rank_panel().
"""
from math import isfinite, log, fsum, sqrt
from statistics import fmean
from functools import lru_cache
import numpy as np

from screener.daily_bars import detect_split_jumps
from screener.research_lab import digest
from screener.research_signals import FEATURES, SEEDS, expression_values, standardize
from screener.risk import completed_bars, exchange_calendar

# Signed before looking at results. Each interaction also has its own permanent slot.
ROOTS = ("lower_tail", "red_pressure", "gap_restore", "resilience")
CROSSES = {
    "tail_pressure": ("lower_tail", "red_pressure"),
    "tail_restore": ("lower_tail", "gap_restore"),
    "restore_stable": ("gap_restore", "resilience"),
    "pressure_stable": ("red_pressure", "resilience"),
}
KEYS = ROOTS + tuple(CROSSES)
BASE = "control"
SEED = next(s for s in SEEDS if s["family"] == "short_reversal")
RULES = {
    "version": "adaptive-paper-v1", "markets": ["HK", "US"], "days": 5,
    "cost": 15, "stress": 30, "top": 10, "window": 20, "embargo": 5,
    "lookback": 61, "min_panel": 32, "cooldown_days": 7,
    "min_changed": 10, "max_similarity": .85, "min_rank_ic": .02,
    "min_coverage": .9, "review_coverage": 1., "worst": -10, "checkpoints": [20, 40, 60],
    "comparisons": 160, "alpha": .05, "bootstrap": 200000, "block": 5,
    "singles": list(ROOTS), "crosses": {k:list(v) for k,v in CROSSES.items()},
    "score": "equal rank of continuous parent and signal, ID tie-break",
    "selector": "max mean paired net improvement; then mean IC; then slot order",
    "control": SEED, "original_features": sorted(FEATURES),
    "activate_pairs": "after one new complete non-overlapping comparison clears embargo",
    "combination_gate": "beat both single components and screen similarity against all singles",
    "formulas": ["mean(lower wick/range,5)",
                 "mean(volume*negative log return,prior 15 minus last 5)/mean(volume,20)",
                 "sum(negative opening gap recovered)/sum(negative opening gap),20",
                 "-mean(negative intraday log return/volume,20)*mean(volume,20)"],
}
DEFINITION = digest(RULES)


def require(test, message):
    if not test:
        raise ValueError(message)


def ranks(values):
    """Fractional mid-ranks. Ties receive the same score, never a ticker-derived signal."""
    order = sorted(values, key=values.get)
    result = {}
    i = 0
    while i < len(order):
        j = i + 1
        while j < len(order) and values[order[i]] == values[order[j]]:
            j += 1
        for k in order[i:j]:
            result[k] = (i + j) / (2 * len(order))
        i = j
    return result


def correlation(a, b):
    require(a.keys() == b.keys() and len(a) >= 5, "Different rank panels")
    x, y = fmean(a.values()), fmean(b.values())
    den = sqrt(fsum((v-x)**2 for v in a.values()) * fsum((v-y)**2 for v in b.values()))
    return fsum((a[k]-x)*(b[k]-y) for k in a) / den if den > 1e-12 else None


def features(bars):
    """Unit-free measures on a single stock. Dollar volumes are never compared across exchanges."""
    last = bars[-21:]
    tails, sales, repair, impacts = [], [], [], []
    for prev, row in zip(last, last[1:]):
        _, op, hi, lo, close, volume = row[:6]
        prior = prev[4]
        tails.append((min(op, close)-lo)/(hi-lo) if hi > lo else 0.0)
        sales.append(volume * max(0., log(prior / close)))
        # Fraction of yesterday's close recaptured after a negative opening gap.
        gap = max(0., 1-op/prior)
        repair.append((gap, min(gap, max(0., (close-op)/prior))))
        impacts.append(max(0., log(op / close)) / volume)
    mean_v = fmean(float(b[5]) for b in last[1:])
    gaps = sum(g for g, _ in repair)
    return {
        "lower_tail": fmean(tails[-5:]),
        "red_pressure": (fmean(sales[:-5]) - fmean(sales[-5:])) / mean_v,
        "gap_restore": sum(r for _,r in repair) / gaps if gaps > 1e-8 else 0.,
        "resilience": -fmean(impacts) * mean_v,
    }


@lru_cache(maxsize=512)
def expected_sessions(market, day):
    cal = exchange_calendar(market)
    return [int(d.strftime("%Y%m%d")) for d in cal.sessions_window(str(day), -RULES["lookback"])]


def validate_frame(frame, frozen):
    market, day = frame["market"], frame["session"]
    expected = expected_sessions(market, day)
    require(frame["id"] == f"{market}_{day}" and set(frame["bars"]) == set(frame["panel"])
            and RULES["min_panel"] <= len(frame["bars"]) <= 40, "Unusable signal panel")
    for code, bars in frame["bars"].items():
        require(code.startswith(market+".") and [r[0] for r in bars] == expected
                and len(completed_bars(bars, market, frozen)) == RULES["lookback"]
                and all(r[5] > 0 for r in bars) and not detect_split_jumps(bars),
                "Unverified signal price history")
        require(set(frame["panel"][code]) == set(FEATURES)
                and all(isfinite(x) for x in frame["panel"][code].values()), "Invalid factor input")


def leaders(scores):
    return sorted(scores, key=lambda k:(-scores[k], k))[:RULES["top"]]


def rank_panel(frame):
    panel = frame["panel"]
    values = {code:features(bars) for code,bars in frame["bars"].items()}
    normalized = standardize(panel)
    prior = expression_values(SEED["expression"], normalized)
    base = ranks(prior)
    # Include existing unfiltered scores as redundancy controls. Do not use a
    # near-empty filter to define the matched, equal-size reference portfolio.
    controls = [ranks({c:row[k] for c,row in panel.items()}) for k in sorted(FEATURES)]
    controls += [ranks(expression_values(s["expression"], normalized)) for s in SEEDS]
    raw = {k:ranks({c:row[k] for c,row in values.items()}) for k in ROOTS}
    for k, (a,b) in CROSSES.items():
        raw[k] = ranks({c:raw[a][c] + raw[b][c] for c in panel})
    scores = {k:ranks({c:base[c]+raw[k][c] for c in panel}) for k in KEYS}
    baskets = {k:leaders(v) for k,v in scores.items()}
    baskets[BASE] = leaders(prior)
    baskets["original"] = leaders({c:v for c,v in prior.items() if all(
        clause.get("gte", -float("inf")) <= panel[c][clause["feature"]] <= clause.get("lte", float("inf"))
        for clause in SEED["filters"])})
    singles = [scores[a] for a in ROOTS]
    similarity = {k:[correlation(scores[k], v) for v in controls + (singles if k in CROSSES else [])]
                  for k in KEYS}
    return {"baskets": baskets, "scores": scores, "similarity": similarity}


def grade(panel, returns):
    ranked = ranks(returns)
    def gain(key):
        basket = panel["baskets"][key]
        return fmean(returns[code] for code in basket) if basket else 0.
    base = gain(BASE)
    return {key:dict(delta=gain(key)-base, ic=correlation(panel["scores"][key], ranked),
                     changed=set(panel["baskets"][key]) != set(panel["baskets"][BASE]),
                     correlations=panel["similarity"][key]) for key in KEYS}


def unique_periods(rows):
    last = 0
    for row in rows:
        if row["entry"] >= last:
            yield row
            last = row["exit"]


def choose(rows, allow_pairs):
    """Select a rule on the already known training slice. Never promote its backtest."""
    require(len(rows) == RULES["window"] and
            all(a["entry"] < b["entry"] for a,b in zip(rows,rows[1:])), "Invalid training window")
    candidates, seen = [], set()
    for key in KEYS if allow_pairs else ROOTS:
        items = [r["grades"][key] for r in rows]
        changed = sum(t["changed"] for t in items)
        delta = fmean(t["delta"] for t in items)
        usable = [t["ic"] for t in items if t["ic"] is not None]
        ic = fmean(usable) if usable else None
        groups = [[abs(v) for v in col if v is not None]
                  for col in zip(*(t["correlations"] for t in items))]
        similarity = max((fmean(g) for g in groups if g), default=None)
        same = tuple(tuple(sorted(r["baskets"][key])) for r in rows)
        fails = []
        if changed < RULES["min_changed"]:
            fails.append("unchanged")
        if same in seen:
            fails.append("duplicate")
        seen.add(same)
        if ic is None or len(usable) < RULES["min_coverage"]*len(rows) or ic <= RULES["min_rank_ic"]:
            fails.append("weak_rank")
        if similarity is None or similarity >= RULES["max_similarity"]:
            fails.append("similar")
        if delta <= 1e-6:
            fails.append("no_gain")
        if key in CROSSES and any(delta <= fmean(r["grades"][part]["delta"] for r in rows)+1e-6
                                  for part in CROSSES[key]):
            fails.append("weaker_pair")
        candidates.append(dict(key=key, changed=changed, delta=delta, ic=ic,
                               similarity=similarity, blockers=fails))
    best = max((v for v in candidates if not v["blockers"]), default=None,
               key=lambda v:(v["delta"], v["ic"]))
    return dict(pick=best["key"] if best else BASE, candidates=candidates,
                start=rows[0]["entry"], end=max(r["exit"] for r in rows),
                independent=len(list(unique_periods(rows))), inputs=[r["id"] for r in rows])


def bought_change(decision, outcome):
    """A different list alone cannot earn credit for an unfilled order."""
    return bool(decision["changed"] and outcome and any(
        outcome["fills"][c]["status"] == "matured"
        for c in set(decision["selected"])-set(decision["control"])))


def checkpoint(rows):
    """One paper-only review for each predeclared *due* prefix, including unpriced intervals."""
    valid = [r["outcome"] for r in rows if r.get("outcome")]
    coverage = len(valid) / len(rows)
    changed = sum(r["changed"] for r in rows)
    executed = sum(bought_change(r,r.get("outcome")) for r in rows)
    checks = {"coverage": coverage >= RULES["review_coverage"], "signal": changed >= len(rows)/2,
              "execution": executed >= len(rows)/2}
    lower = {}
    if valid:
        # A one-sided moving-block diagnostic, corrected for all reserved comparisons and looks.
        n = len(valid)
        block = RULES["block"]
        rng = np.random.default_rng(271828)
        deltas = {name:np.array([v["net"]-v[name] if name!="stress_index"
                               else v["stress"]-v["index"] for v in valid])
                  for name in ("control","original","index","stress_index")}
        sims = {k:[] for k in deltas}
        for i in range(0, RULES["bootstrap"], 5000):
            count = min(5000,RULES["bootstrap"]-i)
            start = rng.integers(n, size=(count, (n+block-1)//block))
            idx = ((start[:,:,None] + np.arange(block)) % n).reshape((count, -1))[:,:n]
            for name, gains in deltas.items():
                sims[name].append(gains[idx].mean(axis=1))
        for name, gains in deltas.items():
            lower[name] = float(np.quantile(np.concatenate(sims[name]),
                                RULES["alpha"]/RULES["comparisons"]/len(RULES["checkpoints"])/4))
            checks[name] = lower[name] > 0 and fmean(gains) > 0
        checks["risk"] = min(v["net"] for v in valid) >= RULES["worst"]
    return dict(n=len(rows), paired=len(valid), changed=changed, executed=executed, lower=lower, checks=checks,
                verdict="review" if valid and all(checks.values()) else "observe")
