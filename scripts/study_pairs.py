"""Do not create a completed trade from two incompatible or partial histories."""
from collections import defaultdict
from screener.daily_bars import (merge_latest, missing_opens, price_rows, reconcile_bars,
                                 usable_open)


def pending(report, evolution=None):
    pairs = defaultdict(set)
    for row in report["observations"]:
        baskets = [row[k] for k in ("branch", "parent", "pool") if k in row]
        if (row.get("due") and row.get("benchmark_pct") is not None and
                all(b.get("complete") for b in baskets)):
            continue
        for basket in baskets:
            for h in basket["holdings"]:
                pairs[h["code"]].add((row["entry_date"], row["exit_date"]))
    if evolution:
        for m, book in evolution["markets"].items():
            universe = next((u["members"] for u in report["universes"] if u["market"] == m), [])
            for d in book["decisions"]:
                if d["id"] not in book["results"]:
                    for member in universe:
                        pairs[member["code"]].add((d["entry"], d["exit"]))
    return pairs


def long_pending(directory):
    from screener.long_horizon import cohort_dates
    from screener.tracking import read_archives
    pairs = defaultdict(set)
    for r in read_archives(directory):
        if (directory / "settled" / (r["id"] + ".json")).exists():
            continue
        dates = tuple(cohort_dates(r))
        for codes in r["payload"]["selected"].values():
            for code in codes:
                pairs[code].add(dates)
    return pairs


def merge_pairs(cached, incoming, pairs=()):
    """Retain paired evidence across equal-tail and later retries.

    Both opening rows of a newly complete trade must occur together in one
    original input. A zero-volume entry is a recorded non-trade. If the two
    inputs conflict, keep the original evidence until a full quote arrives.
    """
    merged = merge_latest(cached, incoming) or []
    if not cached or not incoming or not pairs:
        return merged
    saved, fresh = price_rows(cached), price_rows(incoming)

    def valid(series):
        rows = price_rows(series)
        for a, b in pairs:
            if usable_open(saved.get(a)) and saved[a][5] == 0:
                if rows.get(a) != saved[a]:
                    return False
                continue
            if missing_opens(rows, a, b):
                if not missing_opens(saved, a, b):
                    return False
                continue
            if usable_open(saved.get(a), traded=True) and rows[a][5] == 0:
                return False
            if rows[a][5] == 0:
                continue
            if not any(r.get(a) == rows[a] and r.get(b) == rows[b] for r in (saved, fresh)):
                return False
        return True

    if valid(merged):
        return merged
    # Do not overwrite one side even on the run AFTER a successful repair.
    anchored = reconcile_bars(cached, incoming)
    if valid(anchored):
        return anchored
    # Never synthesize a complete pair from a cached entry plus a lone exit.
    # Keep new unrelated dates where possible (e.g. tomorrow's close).
    related = {d for pair in pairs for d in pair}
    partial = [bar for bar in anchored if bar[0] not in related or bar[0] in saved]
    return partial if valid(partial) else cached
