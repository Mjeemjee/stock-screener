"""Descriptive sensitivity of one already chosen *training* rule.

No ranking, tuning, filtering or forward evaluation occurs here. Interval ends
are open boundaries. Holding [a,b) does not overlap [b,c). All monetary values
are percentage points per period. The contribution share is a ratio, not a
percentage, and can exceed one when other stocks offset the largest gain.
"""
from collections import defaultdict
from fractions import Fraction
from math import isclose, isfinite

from screener.research_lab import digest
from scripts.evolution_signals import BASE, KEYS, RULES, require
from scripts.verify_oversold import date_id, fields, number


def _close(a, b):
    return isclose(a, b, rel_tol=1e-10, abs_tol=1e-9)


def _float(value):
    # Fraction sums preserve exact cancellation across signed decimal labels.
    result = float(value)
    require(isfinite(result), "Nonfinite training diagnostic")
    return result


def diagnostic(rows, pick, *, cutoff):
    """Read only the exact sealed rows already supplied to choose()."""
    from scripts.site_evolution import offset
    from scripts.verify_evolution import symbol
    date_id(cutoff)
    n, size = RULES["window"], RULES["top"]
    require(len(rows) == n and pick in (BASE, *KEYS), "Invalid training selection")
    market = rows[0]["id"][:2]
    require(market in RULES["markets"], "Unknown training market")
    seen, by_code, windows = set(), defaultdict(Fraction), []
    # Validate *all* dates before reading any prices. Do not silently drop
    # an incomplete or ineligible observation and change the denominator.
    for row in rows:
        name, entry, end = row["id"], row["entry"], row["exit"]
        date_id(entry)
        date_id(end)
        require(name.startswith(market + "_") and len(name) == 11 and name[3:].isdigit()
                and name not in seen and int(name[3:]) < entry < end <= cutoff
                and offset(market,entry,RULES["days"]) == end
                and (not windows or entry > windows[-1][0]), "Invalid training interval")
        date_id(int(name[3:]))
        seen.add(name)
        windows.append((entry, end))
    gains = []
    for row in rows:
        rates = row["returns"]
        require(type(rates) is dict and RULES["min_panel"] <= len(rates) <= 40,
                "Incomplete training labels")
        for code, rate in rates.items():
            symbol(market, code)
            number(rate, True)
        require(digest(rates) == row["evidence"], "Training labels changed")
        a, b = row["baskets"][pick], row["baskets"][BASE]
        for codes in (a, b):
            require(len(codes) == len(set(codes)) == size and set(codes) <= rates.keys(),
                    "Unexpected training basket")
        # The common holdings cancel. A stock held only by the control
        # contributes minus its return, including the benefit of avoiding a loss.
        delta = Fraction()
        for direction, unique in ((1, set(a)-set(b)), (-1, set(b)-set(a))):
            for code in unique:
                term = direction * Fraction(str(rates[code]))
                delta += term
                by_code[code] += term
        gain = delta / size
        if pick != BASE:
            grade = row["grades"][pick]["delta"]
            number(grade, True)
            require(_close(_float(gain), grade), "Mismatch with training grade")
        gains.append(gain)

    mean = sum(gains) / n
    result = dict(delta=_float(mean), code=None, contribution=None, share=None, without=None,
                  worst=None, remaining=0, entry=None, exit=None)
    positive = [c for c, value in by_code.items() if value > 0]
    if positive:
        code = min(positive, key=lambda c: (-by_code[c], c))
        best = by_code[code] / (n * size)
        # The original weight is kept in cash on both sides, never reassigned.
        result.update(code=code, contribution=_float(best), without=_float(mean - best),
                      share=_float(best / mean) if mean > 0 else None)

    worst = None
    for start, end in windows:
        kept = [gain for (buy, sell), gain in zip(windows, gains) if sell <= start or buy >= end]
        if not kept:
            continue
        reduced = sum(kept) / len(kept)
        if worst is None or reduced < worst:
            worst = reduced
            result.update(worst=_float(worst), remaining=len(kept), entry=start, exit=end)
    return result


def verify_diagnostic(value, market, cycle):
    """Check a new public summary against its own cycle, without replaying future labels."""
    from scripts.site_evolution import offset
    from scripts.verify_evolution import symbol
    fields(value, "delta code contribution share without worst remaining entry exit")
    require(market in RULES["markets"], "Unknown diagnostic market")
    pick = cycle["pick"]
    winner = [v for v in cycle["candidates"] if v["key"] == pick]
    require(pick == BASE or len(winner) == 1, "Unknown diagnostic pick")
    delta = value["delta"]
    number(delta, True)
    expected = 0 if pick == BASE else winner[0]["delta"]
    require(_close(delta, expected), "Diagnostic delta mismatch")
    if value["code"] is None:
        require(delta <= 0 and all(value[k] is None for k in ("contribution","share","without")),
                "Missing or inconsistent contribution")
    else:
        symbol(market, value["code"])
        number(value["contribution"], True)
        number(value["without"], True)
        c = value["contribution"]
        require(pick != BASE and c > 0 and _close(delta-c, value["without"]),
                "Invalid contribution")
        if delta > 0:
            number(value["share"], True)
            require(value["share"] > 0 and _close(value["share"], c/delta), "Invalid share")
        else:
            require(value["share"] is None, "Invalid nonpositive denominator")
    left = value["remaining"]
    require(type(left) is int and 0 <= left < RULES["window"], "Invalid remaining count")
    if left:
        number(value["worst"], True)
        a, b = value["entry"], value["exit"]
        date_id(a)
        date_id(b)
        require(cycle["start"] <= a < b <= cycle["end"] and offset(market,a,RULES["days"]) == b
                and (pick != BASE or value["worst"] == 0), "Invalid omitted interval")
    else:
        require(all(value[k] is None for k in ("worst","entry","exit")),
                "No remaining periods for a sensitivity estimate")
