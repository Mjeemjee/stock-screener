"""Public, read-only inputs for the two oversold paper portfolios.

One complete adjusted price series per comparison. Never splice an old entry
price with a newly dividend-adjusted exit or use provisional intraday bars.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
import math
import os
import re
import threading
import time
from zoneinfo import ZoneInfo

import requests

from screener.history_fetch import UA, TX_HEADERS, TX_US_KLINE_URL
from screener.risk import session_closes
from screener.tracking import instant

NY = ZoneInfo("America/New_York")
TICKER = re.compile(r"[A-Z0-9][A-Z0-9.-]{0,29}")
SPY = "US.SPY"
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/{}"
SEC_MAP = "https://www.sec.gov/files/company_tickers_exchange.json"
SEC_SUBMISSIONS = "https://data.sec.gov/submissions/CIK{:010d}.json"
BAD = {"1.03", "2.04", "2.05", "2.06", "3.01", "4.02"}
PRICE_SOURCES = {"yahoo_adjusted", "tencent_qfq"}


def tx_lookback(needed, through):
    """Limit traffic for short holdings, retain a longer window for the original SPY mark.

    A known short response must never be joined to the earlier adjusted observation.
    The caller checks coverage of *both* ends again even when the limit is reached.
    """
    oldest = min(needed)
    count = sum(oldest <= d <= through for d in session_closes("US"))
    return min(1200, max(320, count + 10))


def valid_code(code):
    return isinstance(code, str) and code.startswith("US.") and bool(TICKER.fullmatch(code[3:]))


def _number(v):
    if isinstance(v, bool) or not math.isfinite(float(v)) or float(v) <= 0:
        raise ValueError("Invalid quote")
    return float(v)


def _day(s):
    return int(date.fromisoformat(s).strftime("%Y%m%d"))


def yahoo_series(code, raw, through, *, chart=None):
    result, = raw["chart"]["result"]
    meta = result["meta"]
    if (meta["symbol"].upper() != code[3:].replace(".", "-") or meta["currency"] != "USD"
            or meta["exchangeTimezoneName"] != "America/New_York"
            or (code == SPY and meta.get("instrumentType") != "ETF")):
        raise ValueError("Unverified US quote")
    q = result["indicators"]["quote"][0]
    adj = result["indicators"]["adjclose"][0]["adjclose"]
    values = {}
    for stamp, o, high, low, c, v, a in zip(result["timestamp"], q["open"], q["high"], q["low"],
                                            q["close"], q["volume"], adj, strict=True):
        day = int(datetime.fromtimestamp(stamp, NY).strftime("%Y%m%d"))
        if day > through or day not in session_closes("US"):
            continue
        if day in values:
            raise ValueError("Repeated quote date")
        try:
            o, high, low, c, v, a = map(_number, (o, high, low, c, v, a))
        except (ValueError, TypeError):
            continue
        if low <= min(o, c) and max(o, c) <= high:
            values[day] = (o * a / c, a, o)
            if chart is not None:
                chart.append([day, round(o*a/c, 3), round(high*a/c, 3), round(low*a/c, 3), round(a, 3), v])
    return values


def tx_series(code, key, raw, through, *, chart=None):
    node = raw["data"][key]
    if not key.startswith("us" + code[3:] + ".") or node["qt"][key][2] != key[2:]:
        raise ValueError("Ticker identity mismatch")
    # 'day' alone can be an isolated, unadjusted quote. Never use it for total returns.
    values = {}
    for row in node["qfqday"]:
        day = _day(row[0])
        if day > through or day not in session_closes("US"):
            continue
        if day in values:
            raise ValueError("Repeated quote date")
        try:
            o, c, high, low, v = map(_number, row[1:6])
        except (ValueError, TypeError):
            continue
        if low <= min(o, c) and max(o, c) <= high:
            values[day] = (o, c, None)
            if chart is not None:
                chart.append([day, o, high, low, c, v])
    return values


def verify_filings(ticker, cik, doc, days, stock, spy):
    """Return a definite decision, or raise on incomplete/ambiguous evidence."""
    if int(doc["cik"]) != int(cik) or ticker not in {s.replace(".", "-") for s in doc["tickers"]}:
        raise ValueError("Issuer identity mismatch")
    r = doc["filings"]["recent"]
    cutoff = datetime.strptime(str(days[-1]), "%Y%m%d").date()
    reports = []
    veto = []
    first_seen = cutoff
    for form, accepted, day, end, items in zip(r["form"], r["acceptanceDateTime"], r["filingDate"],
                                               r["reportDate"], r["items"], strict=True):
        filed = date.fromisoformat(day)
        first_seen = min(first_seen, filed)
        if filed >= cutoff or (cutoff - filed).days > 500 or form not in ("10-Q", "10-K", "8-K", "8-K/A"):
            continue
        known = max(filed, instant(accepted).astimezone(NY).date())
        if known >= cutoff:
            continue
        if form in ("10-K", "10-Q"):
            if end and 0 < (cutoff - date.fromisoformat(end)).days < 480:
                reports.append(known)
            continue
        when = int(known.strftime("%Y%m%d"))
        if when < days[0]:
            continue
        tags = {tag.strip() for tag in items.split(",")}
        if not tags or not all(re.fullmatch(r"\d\.\d{2}", tag) for tag in tags):
            raise ValueError("Incomplete current report")
        if tags & BAD:
            veto.append("warning_filing")
        if "2.02" in tags:
            i = next(j for j, d in enumerate(days) if d >= when)
            for j in range(i, min(i + 2, len(days))):
                # The first observation needs the previous session's close too.
                # Negative indexing would compare it to the final close.
                a = days[j-1] if j else max(d for d in session_closes("US") if d < days[0])
                b = days[j]
                if stock[b][1]/stock[a][1] - spy[b][1]/spy[a][1] <= -.03 + 1e-12:
                    veto.append("earnings_drop")
    if int(first_seen.strftime("%Y%m%d")) > days[0] and doc["filings"].get("files"):
        raise ValueError("Missing part of filing window")
    if veto:
        return veto[0]
    if not reports:
        if (cutoff - first_seen).days < 480 and doc["filings"].get("files"):
            raise ValueError("Incomplete filing history")
        return "no_us_report"
    return "pass"


class Quotes:
    """Bounded reads, no broker credentials, no API keys, no provider fallback to raw prices."""

    def __init__(self, through, get=requests.get, seconds=300, *, use_public_copy=False):
        self.through = through
        self.stop = time.monotonic() + seconds
        self.get = get
        self.lock = threading.Lock()
        self.next_request = {}
        self.unavailable = set()
        self.names = {}
        self.series = {}
        self.charts = {}
        self.events = {}
        self.issuers = None
        self.use_public_copy = use_public_copy
        self.public_copy = None
        self.filing_evidence = {}

    def _request(self, family, url, *, headers, params=None, content=False):
        delay = {"sec": .6, "yahoo": .30, "tx": .18}[family]
        with self.lock:
            if family in self.unavailable:
                raise ValueError("Provider cooling down")
            at = max(time.monotonic(), self.next_request.get(family, 0))
            if at + 1 >= self.stop:
                raise TimeoutError
            self.next_request[family] = at + delay
        time.sleep(max(0., at - time.monotonic()))
        if family in self.unavailable:
            raise ValueError("Provider unavailable")
        timeout = max(1, min(8, self.stop - time.monotonic()))
        r = self.get(url, params=params, headers=headers, timeout=(min(4, timeout), timeout), allow_redirects=False)
        if r.status_code in (403, 429):
            with self.lock:
                self.unavailable.add(family)
        if r.status_code != 200:
            raise ValueError("Provider response unavailable")
        return r.content if content else r.json()

    def _venues(self, codes):
        # Ask the existing website quote source for its exchange-specific symbol.
        for i in range(0, len(codes), 80):
            keys = {"us"+code[3:]: code for code in codes[i:i+80]}
            try:
                raw = self._request("tx", "https://qt.gtimg.cn/q=" + ",".join(keys), headers=TX_HEADERS, content=True)
                for line in raw.decode("gbk", errors="replace").split(";"):
                    pair = line.strip().split("=", 1)
                    key = pair[0].removeprefix("v_")
                    if len(pair) != 2 or key not in keys:
                        continue
                    fields = pair[1].split("~")
                    if len(fields) > 2 and re.fullmatch(re.escape(key[2:]) + r"\.[A-Z]{1,5}", fields[2]):
                        self.names[keys[key]] = "us" + fields[2]
            except (requests.RequestException, ValueError, TypeError, TimeoutError):
                continue

    def _one(self, item, *, only=None):
        code, needed = item
        if not valid_code(code):
            return
        for source in ((only,) if only else ("yahoo_adjusted", "tencent_qfq")):
            try:
                chart = []
                if source == "yahoo_adjusted":
                    oldest = datetime.strptime(str(min(needed)), "%Y%m%d").replace(tzinfo=NY)
                    span = (datetime.now(NY) - oldest).days
                    history = next((r for limit,r in ((350,"1y"),(710,"2y"),(1800,"5y"),(3600,"10y"))
                                    if span <= limit), "max")
                    raw = self._request("yahoo", YAHOO.format(code[3:].replace(".", "-")), headers=UA,
                                        params={"range": history, "interval": "1d", "events": "div,splits"})
                    rows = yahoo_series(code, raw, self.through, chart=chart)
                else:
                    key = self.names.get(code)
                    if not key:
                        continue
                    count = tx_lookback(needed,self.through)
                    raw = self._request("tx", TX_US_KLINE_URL.format(code=key, count=count), headers=TX_HEADERS)
                    rows = tx_series(code, key, raw, self.through, chart=chart)
                if not rows:
                    continue
                from scripts.oversold_proof import events
                try:
                    proof=events(code,source,raw,None if source=="yahoo_adjusted" else key)
                except (KeyError,IndexError,TypeError,ValueError,AttributeError,OverflowError,OSError):
                    proof=None
                if only:
                    self.events[code,source]=proof
                    return rows
                existing = self.series.get(code, ("", {}))[1]
                if len(needed & rows.keys()) > len(needed & existing.keys()):
                    self.events[code,source]=proof
                    self.series[code] = (source, rows)
                    self.charts[code] = chart
                if needed <= rows.keys():
                    break
            except (requests.RequestException, KeyError, IndexError, ValueError, TypeError, AttributeError, OverflowError, TimeoutError):
                continue

    def load_specific(self, providers):
        """Try the provider used at entry without replacing the signal cache."""
        def fetch(item):
            (code,provider),dates=item
            return (code,provider),self._one((code,dates),only=provider)
        if not providers:
            return {}
        self._venues([code for code,source in providers if source=="tencent_qfq" and code not in self.names])
        with ThreadPoolExecutor(max_workers=4) as pool:
            return {key:rows for key,rows in pool.map(fetch,providers.items()) if rows}

    def load(self, needs):
        todo = {k:set(v) for k,v in needs.items() if v and valid_code(k)
                and not set(v) <= self.series.get(k, ("", {}))[1].keys()}
        if not todo:
            return
        self._venues([k for k in todo if k not in self.names])
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(self._one, todo.items()))

    def _sec(self, url):
        contact = os.environ.get("SEC_USER_AGENT", "").strip() or (
            "Mjeemjee stock-screener/1.0 (+https://github.com/Mjeemjee/stock-screener/issues)")
        return self._request("sec", url, headers={"User-Agent": contact, "Accept": "application/json"})

    def filing(self, code, days, stock, spy):
        ticker = code[3:].replace(".", "-")
        if not self.use_public_copy or os.environ.get("SEC_USER_AGENT","").strip():
            direct = self._direct(ticker, days, stock, spy)
            if not self.use_public_copy or direct not in ("no_issuer","filing_unknown"):
                if direct not in ("no_issuer","filing_unknown"):
                    self.filing_evidence[code] = {"source":"sec", "cik":str(next(iter(self.issuers[ticker]))).zfill(10)}
                return direct
        # A valid published copy can provide positive evidence. An absent report
        # in a quarterly release can never establish that the filer is ineligible.
        if self.public_copy is False:
            return "filing_unknown"
        if self.public_copy is None:
            try:
                from scripts.oversold_disclosures import PublicFilings
                self.public_copy = PublicFilings(days, self.stop)
                print("Public filing releases",self.public_copy.revisions,flush=True)
            except Exception as exc:
                self.public_copy = False
                print("::warning::No complete disclosure release:",type(exc).__name__)
                return "filing_unknown"
        try:
            official = self.issuers.get(ticker) if self.issuers else None
            answer,evidence = self.public_copy.check(code, days, stock, spy, official)
            self.filing_evidence[code] = evidence
            return answer
        except (KeyError, IndexError, ValueError, TypeError, AttributeError):
            return "filing_unknown"

    def _direct(self, ticker, days, stock, spy):
        try:
            if self.issuers is None:
                data = self._sec(SEC_MAP)
                ix, sym = data["fields"].index("cik"), data["fields"].index("ticker")
                lookup = {}
                for r in data["data"]:
                    if r[sym]:
                        lookup.setdefault(r[sym].upper().replace(".", "-"), set()).add(int(r[ix]))
                if len(lookup) < 4000:
                    raise ValueError("Truncated SEC directory")
                self.issuers = lookup
            if ticker not in self.issuers:
                return "no_issuer"
            cik, = self.issuers[ticker]
            doc = self._sec(SEC_SUBMISSIONS.format(cik))
            return verify_filings(ticker, cik, doc, days, stock, spy)
        except (requests.RequestException, KeyError, IndexError, ValueError, TypeError, AttributeError, TimeoutError):
            return "filing_unknown"
