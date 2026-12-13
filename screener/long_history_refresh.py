"""Bounded refresh of frozen cohort gaps and the fixed long-horizon pool."""
from datetime import datetime, timezone
import json
from pathlib import Path
import time

from screener.daily_bars import (detect_split_jumps, merge_latest, missing_opens, price_rows,
                                 reconcile_bars, usable_open)
from screener.long_horizon import POLICY, UNIVERSE, calendar, cohort_dates, last_completed, next_entry
from screener.risk import HISTORY_DIR, load_histories
from screener.tracking import ARCHIVE_DIR, read_archives, write_json

REFRESH_SECONDS = 120


def cohort_gaps(study, prices, markets, now, *, protected=None, cached_rows=None):
    next_days = {market: next_entry(market, now) for market in markets}
    required = {}
    for record in read_archives(study):
        if (study / 'settled' / (record['id'] + '.json')).exists():
            continue
        payload = record['payload']
        market = payload['market']
        entry, exit_day = cohort_dates(record)
        cal = calendar(market)
        if cal.session_open(str(entry)).to_pydatetime() > now:
            continue
        opened_exit = exit_day if cal.session_open(str(exit_day)).to_pydatetime() <= now else None
        for code in {code for codes in payload['selected'].values() for code in codes}:
            rows = price_rows(prices.get(code, []))
            # Protect existing settlement coverage even for a cohort that
            # has opened but is not yet due, including dates lost on reload.
            if protected is not None:
                old = (cached_rows or {}).get(code, {})
                for day, traded in ((entry, False), (opened_exit, True)):
                    if day and any(usable_open(source.get(day), traded=traded) for source in (rows, old)):
                        dates = protected.setdefault(code, {})
                        dates[day] = traded or dates.get(day, False) or any(
                            usable_open(source.get(day), traded=True) for source in (rows, old))
            if exit_day > next_days[market]:
                continue
            gaps = missing_opens(rows, entry, opened_exit)
            if gaps:
                dates = required.setdefault(code, {})
                for date, traded in gaps.items():
                    dates[date] = traded or dates.get(date, False)
    return required


def refresh(archive_dir=ARCHIVE_DIR, history_dir=HISTORY_DIR, *, now=None, budget=8, fetch=None):
    now = now or datetime.now(timezone.utc)
    study = Path(archive_dir) / 'long_study'
    directory = study / 'prices'
    state_path = directory / '_fetch_attempts.json'
    attempts = json.loads(state_path.read_text(encoding='utf-8')) if state_path.exists() else {}
    prices, _ = load_histories(history_dir)
    members = json.loads(UNIVERSE.read_text(encoding='utf-8'))
    latest = {market: last_completed(market, now) for market in members}
    due, dirty = set(), set()
    cached_rows, protected = {}, {}
    for market, stocks in members.items():
        for member in stocks:
            code = member['code']
            path = directory / (code + '.json')
            cached = json.loads(path.read_text(encoding='utf-8'))['bars'] if path.exists() else []
            if cached:
                cached_rows[code] = price_rows(cached)
            bars = prices[code] = merge_latest(cached, prices.get(code, []))
            if detect_split_jumps(cached) or detect_split_jumps(bars):
                dirty.add(code)
            if len(bars) < POLICY['lookback'] or int(bars[-1][0]) < latest[market]:
                due.add(code)
    required = cohort_gaps(study, prices, members, now, protected=protected, cached_rows=cached_rows)
    due.update(dirty)
    due.update(required)
    if fetch is None:
        from screener.history_fetch import hk_bars, us_bars
        def fetch(code):
            getter = hk_bars if code.startswith('HK.') else us_bars
            requested = required.get(code)
            if requested and code in dirty:
                # Ask for the whole settlement pair if the old basis is unsafe.
                requested = {**requested, **protected.get(code, {})}
            return getter(code, required=requested, min_bars=POLICY['lookback'], deadline=deadline)
    tried, fetched = 0, 0
    queue = sorted(due, key=lambda code: (0 if code in required else 1 if code in dirty else 2,
                                          attempts.get(code, ''), code))
    deadline = time.monotonic() + REFRESH_SECONDS
    for code in queue[:max(0, budget)]:
        if time.monotonic() >= deadline:
            break
        attempts[code] = now.isoformat()
        write_json(state_path, attempts)
        tried += 1
        try:
            bars = fetch(code)
            if not bars or detect_split_jumps(bars):
                continue
            path = directory / (code + '.json')
            current = prices.get(code, [])
            if code in required:
                if detect_split_jumps(current):
                    merged = reconcile_bars(bars, current)
                else:
                    merged = reconcile_bars(current, bars)
                received = price_rows(merged)
                if not any(usable_open(received.get(date), traded=traded)
                           for date, traded in required[code].items()):
                    continue
            else:
                if len(bars) < POLICY['lookback'] or (current and bars[-1][0] < current[-1][0]):
                    continue
                merged = merge_latest(current, bars)
            saved = price_rows(merged)
            if any(not usable_open(saved.get(day), traded=traded)
                   for day, traded in protected.get(code, {}).items()):
                continue
            write_json(path, {'bars': merged})
            fetched += 1
        except (OSError, RuntimeError, ValueError):
            pass
    print('Fixed long-horizon pool refresh:', tried, 'attempted,', fetched, 'updated,', len(due), 'needed')


if __name__ == '__main__':
    refresh()
