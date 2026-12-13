"""Exact-session price checks and non-destructive reconciliation of daily bars."""


def price_rows(bars):
    rows = {}
    previous = 0
    for row in bars:
        day = int(row[0])
        if day <= previous:
            raise ValueError("Daily bars must have unique ascending dates")
        previous = day
        rows[day] = row
    return rows


def finite_positive(value):
    return isinstance(value, (int, float)) and 0 < value < float("inf")


def usable_open(row, *, traded=False):
    return (row is not None and len(row) >= 6 and finite_positive(row[1])
            and isinstance(row[5], (int, float)) and 0 <= row[5] < float("inf")
            and (not traded or row[5] > 0))


def missing_opens(rows, entry, exit_day):
    """Map missing dates to whether settlement requires positive volume."""
    entry_row = rows.get(entry)
    missing = {}
    if not usable_open(entry_row):
        missing[entry] = False
    elif entry_row[5] == 0:
        return missing
    if exit_day and not usable_open(rows.get(exit_day), traded=True):
        missing[exit_day] = True
    return missing


def merge_bars(preferred, fallback):
    """Keep real rows from either series, preferring actual trading evidence on overlaps."""
    rows = price_rows(preferred)
    for day, row in price_rows(fallback).items():
        current = rows.get(day)
        if current is None or (usable_open(row) and not usable_open(current, traded=row[5] > 0)):
            rows[day] = row
    return [rows[day] for day in sorted(rows)]


def merge_latest(current, incoming):
    """Prefer the fresher series on overlaps and keep the other series' covered dates."""
    if not incoming or not current:
        return incoming or current
    if int(incoming[-1][0]) >= int(current[-1][0]):
        return merge_bars(incoming, current)
    return merge_bars(current, incoming)
