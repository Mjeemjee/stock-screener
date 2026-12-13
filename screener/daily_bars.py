"""Exact-session price checks and non-destructive reconciliation of daily bars."""

from math import isclose

# Match the full long-horizon signal window without importing long_horizon
# (which imports merge_latest itself).
_REPAIR_WINDOW = 251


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


def _direction(previous, row, up_ratio, down_ratio):
    if not all(finite_positive(p) for p in (previous, row[1], row[4])):
        return 0
    if min(row[1], row[4]) / previous >= up_ratio:
        return 1
    if max(row[1], row[4]) / previous <= down_ratio:
        return -1
    return 0


def detect_split_jumps(bars, *, up_ratio=1.8, down_ratio=0.55):
    """Return session dates of suspected overnight changes of price scale."""
    jumps = []
    for prev, row in zip(bars, bars[1:]):
        if not _direction(prev[4], row, up_ratio, down_ratio):
            continue
        # A very wide traded range on exceptional volume is ambiguous even
        # when both endpoints gap. Keep it for intraday review in the audit.
        if row[2] >= 1.5 * row[3] and row[5] > 10 * prev[5]:
            continue
        jumps.append(int(row[0]))
    return jumps


def detect_single_day_spikes(bars, *, up_ratio=1.8, down_ratio=0.55, neighbor_tol=0.35):
    """Return isolated off-scale dates. Require a gap back at the next open."""
    spikes = []
    for prev, row, following in zip(bars, bars[1:], bars[2:]):
        direction = _direction(prev[4], row, up_ratio, down_ratio)
        if not direction or abs(following[4] / prev[4] - 1) > neighbor_tol:
            continue
        if _direction(row[4], following, up_ratio, down_ratio) != -direction:
            continue
        # Reject candles whose trading range reaches back into normal prices.
        if ((direction > 0 and row[3] >= up_ratio * max(prev[4], following[4]))
                or (direction < 0 and row[2] <= down_ratio * min(prev[4], following[4]))):
            spikes.append(int(row[0]))
    return spikes


def reconcile_bars(preferred, fallback, *, scale_tol=0.02, min_overlap=3):
    """Merge by session on the preferred scale. Never extrapolate a mixed basis."""
    rows, other = price_rows(preferred), price_rows(fallback)
    if not rows or not other:
        return preferred or fallback
    jumps = detect_split_jumps(fallback)
    if jumps:
        # Discard the mixed prefix. A missing settlement inside the clean
        # window may still be recoverable from the last anchored segment.
        start = max(jumps[-1], next(iter(rows)))
        other = {d: row for d, row in other.items() if d >= start}
    overlap = sorted(rows.keys() & other.keys())
    if jumps and len(overlap) < min_overlap:
        return preferred
    ratios = [rows[d][4] / other[d][4] for d in overlap
              if finite_positive(rows[d][4]) and finite_positive(other[d][4])]
    if overlap and len(ratios) != len(overlap):
        return preferred
    if any(abs(k - 1) > scale_tol + 1e-12 for k in ratios):
        # Use the earliest shared close at the prefix boundary, never an
        # average across possible corporate actions. Volume stays untouched.
        k = ratios[0]
        if (len(ratios) < min_overlap or not finite_positive(k)
                or any(not isclose(r, k, rel_tol=scale_tol) for r in ratios)):
            return preferred
        scaled = {}
        for day, row in other.items():
            if day in rows:
                continue
            o, h, l, c = (p * k for p in row[1:5])
            if not all(finite_positive(p) for p in (o, h, l, c)):
                return preferred
            scaled[day] = [row[0], o, max(o, h, c), min(o, l, c), c, *row[5:]]
        other = scaled
    filled = set()
    for day, row in other.items():
        current = rows.get(day)
        if current is None or (not jumps and usable_open(row) and not usable_open(current, traded=row[5] > 0)):
            rows[day] = row
            filled.add(day)
    merged = [rows[day] for day in sorted(rows)]
    # Also guard sparse exact-session fills with no overlapping anchor.
    for prev, row in zip(merged, merged[1:]):
        if (int(prev[0]) in filled) != (int(row[0]) in filled) and _direction(prev[4], row, 1.8, .55):
            return preferred
    return merged


def merge_bars(preferred, fallback):
    """Keep overlapping trading evidence only on compatible price scales."""
    if preferred and fallback and detect_split_jumps(preferred):
        return merge_latest(preferred, fallback)
    return reconcile_bars(preferred, fallback)


def merge_latest(current, incoming):
    """Prefer the fresher series on overlaps and keep the other series' covered dates."""
    if not incoming or not current:
        return incoming or current
    if detect_split_jumps(incoming):
        return current
    if detect_split_jumps(current):
        # A single settlement fill must not replace a full lookback window.
        if len(incoming) < min(len(current), _REPAIR_WINDOW):
            return current
        return reconcile_bars(incoming, current)
    if int(incoming[-1][0]) >= int(current[-1][0]):
        return reconcile_bars(incoming, current)
    return reconcile_bars(current, incoming)
