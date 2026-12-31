"""Bounded, read-only market inputs for the website's independent paper studies.

Only refresh() writes, and only to long_study/prices in the supplied working
archive.  Membership, dates, selections and already sealed results stay with
the existing long-horizon protocol.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import time

from screener import history_fetch
from screener.daily_bars import (detect_single_day_spikes, detect_split_jumps,
                                 price_rows, usable_open)
from screener.long_history_refresh import cohort_gaps
from scripts.study_pairs import merge_pairs, long_pending
from scripts.site_source import fetch_single
from screener.long_horizon import POLICY, UNIVERSE, calendar, day, last_completed
from screener.risk import completed_bars, load_histories, session_closes
from screener.tracking import HORIZONS, write_json


def _symbol(code):
    if re.fullmatch(r'HK\.\d{5}', code):
        return f'{int(code[3:]):04d}.HK'
    if re.fullmatch(r'US\.[A-Z0-9][A-Z0-9.-]{0,29}', code):
        return code[3:].replace('.', '-')
    raise ValueError('Invalid archived symbol')


def _covers(rows, required):
    return all(usable_open(rows.get(d), traded=traded) for d, traded in required.items())


def _historical(bars, market, now):
    """A malformed old high/low must not erase unrelated exact sessions."""
    if not bars:
        return []
    rows = price_rows(bars)
    closes = session_closes(market)
    rows = [bar for d, bar in rows.items() if d in closes and closes[d] <= now]
    if completed_bars(rows, market, now):
        return rows
    return [row for row in rows if completed_bars([row], market, now)]


def _safe(bars, market, now, required):
    closed = completed_bars(bars or [], market, now)
    if (not closed or any(type(row[0]) is not int or any(isinstance(v, bool) for v in row[:6])
                          for row in closed)
            or detect_split_jumps(closed) or detect_single_day_spikes(closed)):
        return []
    return closed if _covers(price_rows(closed), required) else []


def _yahoo(code, required, deadline, now):
    """One adjusted source. An old discontinuity cannot contaminate a later clean window."""
    if time.monotonic() >= deadline:
        return []
    raw = history_fetch.fetch_yahoo_kline(_symbol(code), required=required, min_bars=1,
                                         deadline=deadline)
    bars = completed_bars(raw or [], code[:2], now)
    jumps = detect_split_jumps(bars)
    if jumps:
        # A narrow fallback is allowed only when the entire lookback and
        # every possible paired entry lie strictly AFTER the last gap.
        # Keep a single intact suffix. Never bridge a suspected split.
        bars = [r for r in bars if r[0] > jumps[-1]]
        if len(bars) < POLICY['lookback']:
            return []
        if required and (len(bars) <= max(HORIZONS) or bars[max(HORIZONS)][0] > min(required)):
            return []
    return _safe(bars, code[:2], now, required)


def _primary(code, required, deadline, now):
    if time.monotonic() >= deadline:
        return []
    bars = fetch_single(code, required=required, min_bars=POLICY['lookback'] if not required else 1,
                        deadline=deadline, now=now, yahoo=False)
    return _safe(bars, code[:2], now, required)


def fetch_bars(code, required, deadline):
    """Drop-in site settlement fetch. Keep the original source order and exact dates."""
    _symbol(code)
    now = datetime.now(timezone.utc)
    limit = min(deadline, time.monotonic() + 55)
    ordinary = _primary(code, required, min(limit, time.monotonic() + 42), now)
    if ordinary and _covers(price_rows(ordinary), required):
        return ordinary
    # If only a subset can be verified, preserve it. Other dates remain
    # missing and are retried without substituting a later session.
    return _yahoo(code, required, limit, now) or ordinary or None


def _study_fetch(code, *, required, deadline, now):
    # HK half sessions can be stale or show zero volume on an international
    # feed. Prefer one up-to-date native series including every required open.
    # Fallbacks are still checked as entire series. Never splice in a new end.
    if code.startswith("HK.") and time.monotonic() < deadline:
        try:
            native = fetch_single(code, required, min(deadline, time.monotonic()+8),
                                  now=now, min_bars=1 if required else POLICY["lookback"],
                                  yahoo=False, latest=last_completed("HK", now))
            bars = _safe(native, "HK", now, required)
            if bars:
                return bars
        except (ValueError, OSError, TypeError, KeyError, RuntimeError, IndexError):
            pass
    # Frozen holdings often leave the rolling turnover pool.
    # Try complete adjusted history before falling back to older coverage.
    bars = _yahoo(code, required, min(deadline, time.monotonic() + 9), now)
    if bars and (required or (len(bars) >= POLICY['lookback'] and
                              bars[-1][0] >= last_completed(code[:2], now))):
        return bars
    other = _primary(code, required, deadline, now)
    return other if other and (not bars or other[-1][0] >= bars[-1][0]) else bars


def _eligible(bars, window):
    rows = price_rows(bars)
    return window.issubset(rows) and usable_open(rows[max(window)], traded=True)


def _load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def refresh(archive, history, now, *, budget=64, seconds=105, fetch=None, workers=3, prior=()):
    """Refill exact missing opens first, then the fixed 251-session panel.

    fetch(code, required={day: positive_volume_required}, deadline=monotonic)
    can be injected for deterministic replay. No live calls for a zero budget.
    """
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError('An explicit timezone is required')
    limit = time.monotonic() + max(0, min(float(seconds), 180))
    budget = max(0, min(int(budget), 128))
    study = Path(archive) / 'long_study'
    directory = study / 'prices'
    attempts_path = directory / '_fetch_attempts.json'
    attempts = _load(attempts_path) if attempts_path.exists() else {}
    members = _load(UNIVERSE)
    pairs = long_pending(study)
    prices, _ = load_histories(history)
    merged, cached_rows, protected = {}, {}, {}
    dirty, stale = set(), set()
    windows, target, latest = {}, {}, {}
    for market, stocks in members.items():
        cal = calendar(market)
        latest[market] = last_completed(market, now)
        windows[market] = {day(d) for d in cal.sessions_window(str(latest[market]), -POLICY['lookback'])}
        target[market] = max(POLICY['min_cross_section'], math.ceil(len(stocks)*POLICY['min_coverage']))
        for member in stocks:
            code = member['code']
            _symbol(code)
            if not code.startswith(market + '.') or code in merged:
                raise ValueError('Invalid study universe')
            path = directory / (code + '.json')
            cached = _historical(_load(path)['bars'], market, now) if path.exists() else []
            cached_rows[code] = price_rows(cached)
            incoming = _historical(prices.get(code, []), market, now)
            bars = merged[code] = merge_pairs(cached, incoming, pairs[code])
            if detect_split_jumps(bars) or detect_single_day_spikes(bars):
                dirty.add(code)
            if not _eligible(bars, windows[market]):
                stale.add(code)

    # The two exchange sessions do not overlap. The latest completed close
    # is a safe valuation timestamp even while the other market is trading.
    as_of = max(calendar(m).session_close(str(d)).to_pydatetime() for m, d in latest.items())
    required = cohort_gaps(study, merged, members, as_of, protected=protected, cached_rows=cached_rows)
    if prior:
        from scripts.study_pair_guard import load_sources, missing_long
        sources = load_sources(history, directory, now, long=True, symbols=set(pairs))
        missing_long(prior, sources, required, latest)
    if not set(required).issubset(merged):
        raise ValueError('Frozen holding outside the study universe')
    needs = set(required) | dirty | stale
    not_ready = stale | dirty
    before = {m: sum(s['code'] not in not_ready for s in stocks) for m, stocks in members.items()}
    # Protect the closest coverage threshold without letting one market
    # monopolize every spare slot. Within each tier, rotate failed names.
    stamp = now.astimezone(timezone.utc).isoformat()
    slots = max(0, budget - sum(at == stamp for at in attempts.values()))
    pending = {c for c in needs if attempts.get(c) != stamp}

    def by_age(code):
        return attempts.get(code, ''), code

    queue = sorted(pending & set(required), key=by_age)
    queue += sorted((pending & dirty) - set(required), key=by_age)
    panels = {}
    for m in sorted(members, key=lambda k: (target[k] <= before[k], target[k]-before[k])):
        panel = sorted((c for c in pending - set(queue) if c[:2] == m), key=by_age)
        gap = target[m] - before[m]
        if 0 < gap <= slots - len(queue):
            queue.extend(panel[:gap])
            panel = panel[gap:]
        panels[m] = panel
    for i in range(max(map(len, panels.values()), default=0)):
        queue.extend(items[i] for items in panels.values() if i < len(items))
    queue = queue[:slots]

    def download(code):
        if time.monotonic() >= limit:
            return code, None
        # If one side is missing, request the entire unsettled pair on
        # one consistent basis. Never splice an isolated exit into old prices.
        requested = {**required.get(code, {}), **protected.get(code, {})}
        deadline = min(limit, time.monotonic() + 18)
        try:
            raw = (fetch(code, required=requested, deadline=deadline) if fetch else
                   _study_fetch(code, required=requested, deadline=deadline, now=now))
            bars = _safe(raw, code[:2], now, requested)
            if not bars or time.monotonic() > deadline:
                return code, []
            if code not in required and not _eligible(bars, windows[code[:2]]):
                return code, []
            current = merged[code]
            if current and bars[-1][0] < current[-1][0]:
                return code, []
            replacement = merge_pairs(current, bars, pairs[code])
            rows = price_rows(replacement)
            if (not _covers(rows, requested) or detect_split_jumps(replacement)
                    or detect_single_day_spikes(replacement)):
                return code, []
            if any(rows[row[0]] != row for row in bars if row[0] in requested):
                return code, []
            # An observed zero-volume entry means no trade, not an
            # invitation to buy retrospectively on another provider's feed.
            if any(not traded and rows[d][5] != 0 for d, traded in protected.get(code, {}).items()):
                return code, []
            return code, (replacement, bars)
        except (OSError, RuntimeError, ValueError, TypeError, KeyError, IndexError, OverflowError):
            return code, []

    attempted, updated = [], []
    with ThreadPoolExecutor(max_workers=max(1, min(int(workers), 4))) as pool:
        for code, bars in pool.map(download, queue):
            if bars is None:
                continue
            attempted.append(code)
            attempts[code] = stamp
            if bars:
                bars, source = bars
                write_json(directory / (code + '.json'), ({'bars': bars, 'single_source': True} if bars == source else {'bars': bars, 'settlement_bars': source}))
                merged[code] = bars
                updated.append(code)
    if attempted:
        write_json(attempts_path, attempts)

    markets = {}
    for m in members:
        improved = sum(code[:2] == m and code in not_ready and _eligible(merged[code], windows[m])
                       for code in updated)
        markets[m] = dict(session=latest[m], target=target[m], before=before[m], after=before[m]+improved)
    return dict(needed=len(needs), attempted=len(attempted), updated=len(updated),
                required=len(required), remaining=len(set(required).difference(updated)),
                failed=len(attempted)-len(updated), deferred=len(needs)-len(attempted),
                markets=markets)
