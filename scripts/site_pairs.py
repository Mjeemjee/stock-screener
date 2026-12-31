"""Formal tracking uses intact completed price series, separately from chart history."""
from collections import defaultdict
from copy import deepcopy
import time

from screener.daily_bars import price_rows, usable_open
from screener.tracking import evaluate_holding
from scripts.site_events import blocked
from scripts.site_source import checked_series


def _key(row):
    return tuple(row[k] for k in ("snapshot_id", "market", "strategy_id", "horizon"))


def add_source(sources, node, now):
    """Retain whole replies. A legacy merged chart is not a settlement source."""
    bars = node["bars"] if node.get("single_source") is True else node.get("settlement_bars")
    if not bars:
        return
    code = node["code"]
    series = checked_series(bars, code[:2], {}, now)
    if series:
        sources.setdefault(code, []).append(price_rows(series))
    if node.get("settlement_alternate"):
        other = checked_series(node["settlement_alternate"], code[:2], {}, now)
        if other:
            sources.setdefault(code, []).append(price_rows(other))


def _settlement(code, entry, end, prior, sources):
    current = sorted(sources.get(code, ()), key=lambda rows: next(reversed(rows)), reverse=True)
    observed = {bool(rows[entry][5]) for rows in current if usable_open(rows.get(entry))}
    if len(observed) > 1:
        # A reported halt and a reported trade cannot both be authoritative.
        if prior and "entry_price" in prior:
            return dict(code=code, status="missing_exit" if end else "pending",
                        entry_price=prior["entry_price"], return_pct=None)
        return dict(code=code, status="missing_entry", return_pct=None)
    # A disputed sale must not crystallize an apparent gain or loss.
    exit_conflict = end and len({bool(rows[end][5]) for rows in current
                                 if usable_open(rows.get(end))}) > 1
    for rows in current:
        start = rows.get(entry)
        if not usable_open(start):
            continue
        if not start[5]:
            # A changed source cannot retroactively cancel a documented purchase.
            if not prior or "entry_price" not in prior:
                return dict(code=code, status="no_trade", return_pct=0.)
            continue
        # A complete newer adjusted reply is not proof that the old opening was wrong.
        # BKH's separately documented, same-security transition is handled by site_events.
        if prior and "entry_price" in prior and start[1] != prior["entry_price"]:
            continue
        if not end:
            return dict(code=code, status="pending", return_pct=None, entry_price=start[1])
        if not exit_conflict and usable_open(rows.get(end), traded=True):
            return dict(code=code, **evaluate_holding([start, rows[end]], entry, end))
    if observed == {True} and not (prior and "entry_price" in prior):
        value = next(rows[entry][1] for rows in current if usable_open(rows.get(entry), traded=True))
        return dict(code=code, status="missing_exit", entry_price=value, return_pct=None)
    return None


def reconcile(rows, old, sources, rules):
    """Run on fresh evaluations before fixed_results() and company-event checks."""
    previous = {_key(r): r for r in old["evaluations"]}
    for row in rows:
        entry, end = row["entry_date"], row["exit_date"]
        if not entry:
            continue
        before = previous.get(_key(row))
        if before and (
            before["strategy_version"] != row["strategy_version"] or
            any(before[k] is not None and before[k] != row[k]
                for k in ("scheduled_entry_date", "scheduled_exit_date", "entry_date", "exit_date")) or
            before["baskets"].keys() != row["baskets"].keys()
        ):
            raise ValueError("Changed settlement identity")
        for side, basket in row["baskets"].items():
            holdings = basket["holdings"]
            prior = before["baskets"][side]["holdings"] if before else None
            if prior is not None and [h["code"] for h in prior] != [h["code"] for h in holdings]:
                raise ValueError("Changed frozen holdings")
            changed = False
            for i, h in enumerate(holdings):
                code = h["code"]
                prior_h = prior[i] if prior is not None else None
                if prior_h and prior_h["return_pct"] is not None:
                    # Includes no-trade entries before their planned exit.
                    new = prior_h
                elif blocked(rules, row, code, end or entry):
                    continue  # site_events.protect handles the original security separately
                elif not end and prior_h and "entry_price" in prior_h:
                    new = prior_h
                else:
                    new = _settlement(code, entry, end, prior_h, sources)
                    if not new:
                        source = prior_h or {}
                        if "entry_price" in source:
                            new = dict(code=code, status="missing_exit" if end else "pending",
                                       entry_price=source["entry_price"], return_pct=None)
                        else:
                            new = dict(code=code, status="missing_entry", return_pct=None)
                if new["return_pct"] is None and prior_h and "entry_price" in prior_h:
                    if new.get("entry_price") != prior_h["entry_price"]:
                        raise ValueError("Previously recorded purchase changed")
                    replies = sources.get(code, ())
                    paired = [r for r in replies if end and usable_open(r.get(entry), traded=True)
                              and usable_open(r.get(end), traded=True)]
                    observed = sorted({r[entry][1] for r in (paired or replies)
                                       if usable_open(r.get(entry), traded=True)})
                    conflict = prior_h.get("entry_conflict")
                    if observed and new["entry_price"] not in observed:
                        conflict = dict(recorded=new["entry_price"], observed=observed)
                    if conflict and new["entry_price"] not in observed:
                        new = dict(new, entry_conflict=conflict)
                    elif "entry_conflict" in new:
                        new = {k: v for k, v in new.items() if k != "entry_conflict"}
                if new != h:
                    holdings[i] = deepcopy(new)
                    changed = True
            if changed:
                if len(holdings) != basket["count"]:
                    raise ValueError("Changed denominator")
                known = [h["return_pct"] for h in holdings if h["return_pct"] is not None]
                complete = bool(end and known and len(known) == len(holdings))
                basket.update(complete=complete, known_count=len(known),
                              return_pct=round(sum(known)/len(known), 6) if complete else None)
    return rows


def required(rows, rules, windows=None):
    """Request the original pair even if each day separately exists in a mixed cache."""
    needs = defaultdict(dict)
    for row in rows:
        start, end = row["entry_date"], row["exit_date"]
        if not row["prospective"] or not start:
            continue
        for basket in row["baskets"].values():
            for h in basket["holdings"]:
                if h["status"] not in ("missing_entry", "missing_exit"):
                    continue
                code = h["code"]
                if blocked(rules, row, code, start):
                    continue
                if end and blocked(rules, row, code, end):
                    if h["status"] == "missing_entry":
                        needs[code].setdefault(start, False)
                    continue
                needs[code].setdefault(start, False)
                if end:
                    needs[code][end] = True
                    if windows is not None:
                        windows.setdefault(code, set()).add((start, end))
    return needs


def recorded_opens(old):
    """Only the previous publication can lock a purchase, never a provisional calculation."""
    recorded = defaultdict(lambda: defaultdict(set))
    for row in old["evaluations"]:
        if not row["entry_date"]:
            continue
        for basket in row["baskets"].values():
            for h in basket["holdings"]:
                if h["return_pct"] is None and "entry_price" in h:
                    recorded[h["code"]][row["entry_date"]].add(h["entry_price"])
    return recorded


def alternate_reply(bars, code, requested, now, deadline, recorded):
    """Try a second intact reply within the existing deadline. Never scale a bar by inference."""
    from scripts.study_quotes import _yahoo
    first = price_rows(bars)
    locked = {d: v for d, v in recorded.items() if d in requested and d in first}
    if (not any(v != {first[d][1]} for d, v in locked.items())
            or time.monotonic() >= deadline):
        return []
    plan = {d: traded for d, traded in requested.items() if usable_open(first.get(d), traded=traded)}
    try:
        raw = _yahoo(code, plan, deadline, now)
        other = checked_series(raw, code[:2], plan, now)
        second = price_rows(other)
        if second and time.monotonic() <= deadline and any(
                first[d][1] != second[d][1] or bool(first[d][5]) != bool(second[d][5]) for d in plan):
            return other
    except (OSError, KeyError, IndexError, TypeError, ValueError, RuntimeError, OverflowError):
        pass
    return []


def retrieve(fetch, code, requested, now, deadline, windows=()):
    """Try all missing dates first, then at most three exact pairs.

    One bad date must not cause every later window for that symbol to starve.
    Never stitch the separate attempts together. On partial success, the next
    pass sees a smaller queue because eligible legs are published individually.
    """
    market = code[:2]
    plans = [requested]
    ordered = sorted(windows, key=lambda pair: (pair[1], pair[0]))
    for entry, end in (dict.fromkeys((ordered[0], ordered[-1], ordered[len(ordered)//2]))
                       if ordered else ()):
        plan = {entry: requested[entry], end: True}
        if plan != requested:
            plans.append(plan)
    for plan in plans:
        if time.monotonic() >= deadline:
            break
        try:
            raw = fetch(code, required=plan, deadline=deadline)
            bars = checked_series(raw, market, plan, now)
        except (OSError, KeyError, IndexError, TypeError, ValueError, RuntimeError, OverflowError):
            continue
        if bars:
            return bars
        if plan is requested and raw and ordered:
            # An injected response may already prove a complete subset.
            candidate = checked_series(raw, market, {}, now)
            mapped = price_rows(candidate)
            if any(usable_open(mapped.get(a), traded=requested[a]) and
                   usable_open(mapped.get(b), traded=True) for a, b in ordered):
                return candidate
    return []
