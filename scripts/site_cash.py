"""Offline, same-reply price audit for a recorded raw opening.

The caller supplies one original Yahoo chart and the latest *closed* session.
No chart merge, guesses about splits, trading, or network access. A digest is
a corruption check, not proof of origin; the caller must authenticate the input.
"""
from datetime import datetime
from functools import lru_cache
import hashlib
import json
import math
import re
import struct

from screener.daily_bars import detect_single_day_spikes, detect_split_jumps
from screener.risk import exchange_calendar, session_closes

SOURCE = "yahoo_chart"
ERRORS = (ValueError, KeyError, IndexError, TypeError, AttributeError, ArithmeticError, OSError, struct.error)


def _check(value):
    if not value:
        raise ValueError("Unverified raw price history")


def _positive(x):
    return type(x) in (int,float) and math.isfinite(x) and x > 0


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                                     separators=(",",":")).encode("utf-8")).hexdigest()


def _instrument(code):
    if re.fullmatch(r"HK\.\d{5}", code):
        return "HK", f"{int(code[3:]):04d}.HK", "HKD", "Asia/Hong_Kong", ("HKG",)
    _check(re.fullmatch(r"US\.[A-Z0-9]+(?:[.-][A-Z0-9]+)*", code))
    return "US", code[3:].replace(".","-"), "USD", "America/New_York", ("NYQ","NMS","NGM","NCM","ASE")


def _printed(price):
    # Reverse *only* provable binary32 representation noise. A nearby quote
    # that would coincidentally round to the stored price is not enough.
    candidate = round(price, 3)
    return candidate if price == struct.unpack("!f", struct.pack("!f",candidate))[0] else price


@lru_cache(maxsize=2)
def _opens(market):
    cal = exchange_calendar(market)
    return {int(op.timestamp()): int(d.strftime("%Y%m%d")) for d, op in cal.schedule["open"].items()}


def _cutoff(market, through):
    closes = session_closes(market)
    if isinstance(through,datetime):
        _check(through.tzinfo is not None and through.utcoffset() is not None)
        return max(day for day, close in closes.items() if close <= through)
    _check(type(through) is int and through in closes)
    return through


def decode(code, raw, through):
    """Return one JSON-safe tape or None. through is YYYYMMDD or an aware datetime."""
    try:
        market, ticker, currency, zone, venues = _instrument(code)
        day = _cutoff(market,through)
        _check(isinstance(raw,dict))
        if "chart" in raw:
            _check(raw["chart"].get("error") is None)
            chart, = raw["chart"]["result"]
        else:
            chart = raw
        meta = chart["meta"]
        _check(meta["symbol"] == ticker and meta["currency"] == currency
               and meta["instrumentType"] == "EQUITY" and meta["dataGranularity"] == "1d"
               and meta["exchangeName"] in venues and meta["exchangeTimezoneName"] == zone)
        timestamps = chart["timestamp"]
        _check(isinstance(timestamps,list) and 2 <= len(timestamps) <= 400
               and all(type(t) is int for t in timestamps) and timestamps == sorted(set(timestamps)))
        opens = _opens(market)
        days = [opens[t] for t in timestamps]
        _check(days[-1] <= day)
        # A feed cut during an open session is not proof of that session's final bar.
        if "regularMarketTime" in meta:
            stamp = meta["regularMarketTime"]
            _check(type(stamp) is int and stamp >= session_closes(market)[days[-1]].timestamp())
            if isinstance(through,datetime):
                _check(stamp <= through.timestamp())
        quote, = chart["indicators"]["quote"]
        adj, = chart["indicators"]["adjclose"]
        cols = [quote[k] for k in ("open","high","low","close","volume")] + [adj["adjclose"]]
        _check(all(type(c) is list and len(c)==len(days) for c in cols))
        bars = [[d, *v] for d,v in zip(days,zip(*cols))]
        events = chart.get("events",{})
        _check(isinstance(events,dict) and not any(v for k,v in events.items() if k!="dividends"))
        dividends = []
        for key, event in events.get("dividends",{}).items():
            stamp = event["date"]
            _check(type(stamp) is int and str(stamp)==key)
            dividends.append([opens[stamp],event.get("amount"),event.get("currency",currency)])
        body = dict(code=code, symbol=ticker, currency=currency, source=SOURCE, through=day,
                    bars=bars, dividends=sorted(dividends))
        return dict(**body,sha256=_digest(body))
    except ERRORS:
        return None


@lru_cache(maxsize=512)
def _window(market, start, end):
    dates = exchange_calendar(market).sessions_in_range(str(start),str(end))
    return [int(d.strftime("%Y%m%d")) for d in dates]


def resolve(code, evidence, start, end, recorded, cost_bps):
    """Validate all sessions in [start,end]. Entitlement is (start,end], including exit day.

    Carry the exit onto the original entry scale, using only independently
    reported cash events that reconcile with every observed adjustment.
    """
    try:
        market, ticker, currency, _, _ = _instrument(code)
        _check(type(evidence["through"]) is int and evidence["code"]==code and evidence["symbol"]==ticker and evidence["source"]==SOURCE
               and evidence["currency"]==currency and type(start) is int and type(end) is int
               and start < end <= _cutoff(market,evidence["through"]) and _positive(recorded)
               and type(cost_bps) in (int,float) and 0 <= cost_bps < 10000)
        body = {k:v for k,v in evidence.items() if k!="sha256"}
        _check(evidence["sha256"]==_digest(body))
        expected = _window(market,start,end)
        bars = [r for r in evidence["bars"] if start<=r[0]<=end]
        _check(len(bars)>=2 and bars[0][0]==start and bars[-1][0]==end and
               [r[0] for r in bars]==expected)
        for d,o,hi,lo,c,vol,adjusted in bars:
            _check(type(d) is int and all(_positive(v) for v in (o,hi,lo,c,vol,adjusted))
                   and lo<=min(o,c)<=max(o,c)<=hi)
        _check(not detect_split_jumps(bars) and not detect_single_day_spikes(bars))
        for prior, current in zip(bars, bars[1:]):
            _check(all(.55 < price/prior[4] < 1.8 for price in current[1:5]))
        _check(all(row[2]/row[3] < 1.8 for row in bars))
        raw_entry = _printed(bars[0][1])
        raw_exit = _printed(bars[-1][1])
        _check(raw_entry==recorded)
        cash = {}
        for d, amount, unit in evidence["dividends"]:
            if start < d <= end:
                _check(d in expected and d not in cash and _positive(amount) and unit==currency)
                cash[d] = amount
        factor, events = 1., []
        # Normalize to the final session, never to a later quote or a later dividend.
        ending = bars[-1][6]/bars[-1][4]
        for prior, current in reversed(list(zip(bars,bars[1:]))):
            d, close = current[0], _printed(prior[4])
            observed = prior[6]/prior[4]
            step = observed/(current[6]/current[4])
            expected_step = 1.
            if d in cash:
                amount = cash[d]
                _check(0 < amount < close and step < 1)
                expected_step = 1 - amount/close
                factor *= expected_step
                events.append(dict(date=d,amount=amount,previous_close=close))
            # Daily checks catch a missing adjustment even if its effect cancels
            # later. The cumulative check bounds drift from compounding rounding.
            _check(math.isclose(step,expected_step,rel_tol=5e-7,abs_tol=0.)
                   and math.isclose(observed,ending*factor,rel_tol=1e-6,abs_tol=0.))
        adjusted_entry = raw_entry*factor
        equivalent_exit = raw_exit/factor
        fee = cost_bps/10000
        gain = ((equivalent_exit/recorded)*(1-fee)/(1+fee)-1)*100
        _check(_positive(adjusted_entry) and _positive(equivalent_exit)
               and math.isfinite(gain) and .55 < equivalent_exit/recorded < 1.8)
        proof = dict(source=SOURCE, symbol=code, provider_symbol=ticker,
                     basis="cash_adjusted_to_entry" if events else "raw_open_pair",
                     original_entry_price=recorded, raw_entry_price=raw_entry, raw_exit_price=raw_exit,
                     adjusted_entry=adjusted_entry, adjusted_exit=raw_exit, currency=currency,
                     entry_date=start, exit_date=end, dividends=list(reversed(events)),
                     series_hash=evidence["sha256"])
        return dict(code=code,status="matured",entry_price=recorded,exit_price=equivalent_exit,
                    return_pct=round(gain,6),price_evidence=proof)
    except ERRORS:
        return None
