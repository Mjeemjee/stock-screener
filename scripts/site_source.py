"""Use a whole native provider response for one stock. Never merge providers here."""
from datetime import datetime, timezone
import math
import re
import time

from screener import history_fetch
from screener.daily_bars import detect_single_day_spikes, detect_split_jumps, price_rows, usable_open
from screener.risk import completed_bars, session_closes


def checked_series(bars, market, required, now, *, min_bars=1, latest=None):
    """Require valid completed sessions in strictly increasing order on one scale."""
    try:
        if not bars or any(
            len(row) < 6 or type(row[0]) is not int or
            any(type(v) not in (int, float) or not math.isfinite(v) for v in row[1:6])
            for row in bars
        ):
            return []
        closed = completed_bars(bars, market, now)
        if (not closed or len(closed) < min_bars or detect_split_jumps(closed)
                or detect_single_day_spikes(closed)):
            return []
        rows = price_rows(closed)
        if latest is not None and (closed[-1][0] < latest or not usable_open(closed[-1], traded=True)):
            return []
        if any(type(d) is not int or type(traded) is not bool or not usable_open(rows.get(d), traded=traded)
               for d, traded in required.items()):
            return []
        return closed
    except (IndexError, TypeError, ValueError, OverflowError):
        return []


def _providers(code, yahoo):
    symbol = code[3:]
    if re.fullmatch(r"HK\.\d{5}", code):
        yield history_fetch.fetch_tx_kline, "hk" + symbol, False
        yield history_fetch.fetch_em_kline, "116." + symbol, False
        yahoo_symbol = f"{int(symbol):04d}.HK"
    elif re.fullmatch(r"US\.[A-Z0-9][A-Z0-9.-]{0,29}", code):
        dotted = symbol.replace("-", ".")
        yahoo_symbol = symbol.replace(".", "-")
        for alias in dict.fromkeys((symbol, dotted, yahoo_symbol)):
            for prefix in history_fetch.EM_US_PREFIXES:
                yield history_fetch.fetch_em_kline, f"{prefix}.{alias}", False
    else:
        raise ValueError("Unsupported stock symbol")
    if yahoo:
        yield history_fetch.fetch_yahoo_kline, yahoo_symbol, True


def fetch_single(code, required, deadline, *, now=None, min_bars=1, yahoo=True, latest=None):
    """Return one provider covering every exact date, or []. Deadline is monotonic seconds.

    required maps YYYYMMDD to whether positive volume is mandatory. latest
    optionally requires the series to reach that closed session with a traded
    last bar. No raw series is spliced into a different adjusted series.
    """
    providers = list(_providers(code, yahoo))
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or type(min_bars) is not int or min_bars < 1:
        raise ValueError("Invalid single-source parameters")
    required = {} if required is None else required
    start = time.monotonic()
    if deadline is None:
        deadline = start + 55
    if not math.isfinite(deadline) or deadline <= start:
        return []
    if required or latest is not None:
        closes = session_closes(code[:2])
        if any(type(d) is not int or type(t) is not bool or d not in closes or closes[d] > now
               for d, t in required.items()):
            return []
        if latest is not None and (type(latest) is not int or latest not in closes or closes[latest] > now):
            return []
    # Leave a final, bounded chance for Yahoo when earlier providers are slow.
    native_limit = deadline - min(12., (deadline - start) * .25) if yahoo else deadline
    for provider, symbol, is_yahoo in providers:
        limit = deadline if is_yahoo else native_limit
        if time.monotonic() >= limit:
            continue
        try:
            kwargs = {"required": required} if is_yahoo else {}
            raw = provider(symbol, min_bars=1, deadline=limit, **kwargs)
            checked = checked_series(raw, code[:2], required, now, min_bars=min_bars, latest=latest)
        except (ValueError, TypeError, IndexError, KeyError, OverflowError, RuntimeError, OSError):
            continue
        if checked:
            return checked
    return []
