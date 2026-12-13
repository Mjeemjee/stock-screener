"""Verify candidate US fundamentals against Tencent's completed-session snapshots."""
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import math
import re
import time
from types import SimpleNamespace
from typing import NamedTuple
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from screener.free_hk_fundamentals import number
from screener.risk import exchange_calendar
from screener.strategies import value_dividend


URL = "https://datacenter.eastmoney.com/securities/api/data/v1/get"
SOURCE = "Eastmoney US F10 + Tencent US snapshots"
US_ZONE = ZoneInfo("America/New_York")
BATCH_SIZE = 40
PAGE_SIZE = 1000
MAX_ROWS_PER_REPORT = 4000
MAX_PAGES_PER_REPORT = 8
FETCH_BUDGET_SECONDS = 90
INDICATORS = "RPT_USF10_FN_GMAININDICATOR"
BANK_INDICATORS = "RPT_USF10_FN_BMAININDICATOR"
INSURANCE_INDICATORS = "RPT_USF10_FN_IMAININDICATOR"
BALANCE = "RPT_USF10_FN_BALANCE"
DIVIDENDS = "RPT_USF10_INFO_DIVIDEND"
PARENT_EQUITY_CODES = ("004013999", "001005999", "002005999")
EPS_FIELDS = {
    INDICATORS: ("DILUTED_EPS", "BASIC_EPS"),
    BANK_INDICATORS: ("DILUTED_EPS_CS", "BASIC_EPS_CS"),
    INSURANCE_INDICATORS: ("DILUTED_EPS_CS", "BASIC_EPS_CS"),
}
REPORT_FIELDS = {
    **{report: ("REPORT_DATE", "DATE_TYPE", "CURRENCY", *fields) for report, fields in EPS_FIELDS.items()},
    BALANCE: ("REPORT_DATE", "STD_ITEM_CODE", "ITEM_NAME", "CURRENCY", "AMOUNT"),
    DIVIDENDS: ("EX_DIVIDEND_DATE", "ASSIGN_TYPE", "PLAN_EXPLAIN"),
}
USD = {"美元", "USD"}
DATE_TYPES = {"年报": "annual", "累计季报": "cumulative", "单季报": "quarter"}
DATE_TYPE_CODES = {"001": "annual", "002": "cumulative", "004": "cumulative",
                   "003": "quarter", "006": "quarter", "007": "quarter", "008": "quarter"}
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9./-]{0,39}")
CASH_PLAN = re.compile(
    r"每\s*(?P<shares>\d+(?:\.\d+)?\s*)?股\s*派(?:发)?(?:现金)?\s*"
    r"(?P<amount>\d+(?:\.\d+)?)\s*(?P<currency>美元|USD|[A-Z]{3}|人民币|港元|港币|"
    r"欧元|英镑|加拿大元|加元|澳元|新加坡元|日元|韩元|新台币)"
    r"\s*(?:现金)?(?:股息|股利|红利)?[。.]?", re.IGNORECASE,
)
NUMERIC = ("pe_ttm_ratio", "pb_ratio", "dividend_ratio_ttm", "us_total_market_val")
MIN_CANDIDATE_COVERAGE = 0.20
PE_TOL, PB_TOL, YIELD_REL_TOL, YIELD_ABS_TOL = .15, .10, .15, .60


class TencentInputs(NamedTuple):
    price: float
    cap: float
    pe: float
    pb: float
    dividend_yield: float


class SourceError(ValueError):
    def __init__(self, report, cause):
        super().__init__(str(cause))
        self.report = report
        self.error_type = type(cause).__name__


class AuditFailure(ValueError):
    """A per-stock rejection reason used in the public coverage summary."""


def _financial_start(session):
    return (pd.Timestamp(session) - pd.DateOffset(years=2)).date()


def _report_params(report, symbols, session):
    date_field, *fields = REPORT_FIELDS[report]
    start = session - timedelta(days=366) if report == DIVIDENDS else _financial_start(session)
    end = session + timedelta(days=1)
    symbols_filter = ",".join(f'"{symbol}"' for symbol in symbols)
    where = f'(SECURITY_CODE in ({symbols_filter}))({date_field}>=\'{start}\')({date_field}<\'{end}\')'
    if report == BALANCE:
        item_codes = ",".join(f'"{code}"' for code in PARENT_EQUITY_CODES)
        where += f"(STD_ITEM_CODE in ({item_codes}))"
    sort_columns, sort_types = f"SECURITY_CODE,{date_field}", "1,-1"
    if report in EPS_FIELDS:
        fields += ["DATE_TYPE_CODE", "NOTICE_DATE"]
        sort_columns, sort_types = sort_columns + ",DATE_TYPE_CODE", sort_types + ",1"
    if report in (BANK_INDICATORS, INSURANCE_INDICATORS):
        fields += ["CURRENCY_NAME"]
    return {"reportName": report, "columns": ",".join(("SECURITY_CODE", date_field, *fields)),
            "filter": where, "pageSize": str(PAGE_SIZE), "source": "F10", "client": "PC",
            "sortColumns": sort_columns, "sortTypes": sort_types}


def _fetch_report(get, sleep, report, symbols, session, deadline):
    params = _report_params(report, symbols, session)
    allowed = {symbol.replace("/", ".") for symbol in symbols}
    required = {"SECURITY_CODE", *REPORT_FIELDS[report]}
    page, total, pages, rows_per_page = 1, None, 1, None
    grouped = defaultdict(list)
    while page <= pages:
        params["pageNumber"] = str(page)
        for attempt in range(2):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("东财美股 F10 查询超过采集时限")
            try:
                response = get(URL, params=params.copy(), timeout=min(8, remaining))
                response.raise_for_status()
                payload = response.json()
                break
            except (requests.RequestException, ValueError):
                if attempt:
                    raise
                remaining = deadline - time.monotonic()
                if remaining > 0:
                    sleep(min(.25, remaining))
        if time.monotonic() >= deadline:
            raise TimeoutError("东财美股 F10 查询超过采集时限")
        if (page == 1 and isinstance(payload, dict) and payload.get("success") is False
                and "result" in payload and payload["result"] is None
                and payload.get("code") == 9201 and payload.get("message") == "返回数据为空"):
            return grouped
        if not isinstance(payload, dict) or payload.get("success") is not True:
            raise ValueError("东财美股 F10 接口返回失败状态")
        result = payload.get("result")
        if not isinstance(result, dict) or not isinstance(result.get("data"), list):
            raise ValueError("东财美股 F10 响应格式错误")
        count, page_count, batch = result.get("count"), result.get("pages"), result["data"]
        if (type(count) is not int or not 0 <= count <= MAX_ROWS_PER_REPORT
                or type(page_count) is not int or not 0 <= page_count <= MAX_PAGES_PER_REPORT):
            raise ValueError("东财美股 F10 分页元数据无效")
        if page == 1 and count == 0 and not batch and page_count in (0, 1):
            return grouped
        if page == 1:
            total, pages = count, page_count
            rows_per_page = len(batch) if pages > 1 else PAGE_SIZE
            if not 0 < rows_per_page <= PAGE_SIZE or pages != math.ceil(total / rows_per_page):
                raise ValueError("东财美股 F10 分页元数据不一致")
        if (count != total or page_count != pages
                or len(batch) != min(rows_per_page, total - (page - 1) * rows_per_page)):
            raise ValueError("东财美股 F10 响应截断或分页总数变化")
        for row in batch:
            if not isinstance(row, dict) or not required.issubset(row):
                raise ValueError("东财美股 F10 缺少必要字段")
            symbol = row["SECURITY_CODE"]
            if not isinstance(symbol, str) or symbol.replace("/", ".") not in allowed:
                raise ValueError("东财美股 F10 返回查询范围外的证券")
            if report in EPS_FIELDS:
                notice = _date(row.get("NOTICE_DATE"))
                if notice is not None and notice > session:
                    continue
            grouped["US." + symbol.replace("/", ".")].append(row)
        page += 1
    return grouped


def fetch_rows(codes, session, *, get=None, sleep=time.sleep):
    """Query EPS by sector, then equity and dividends for each candidate batch."""
    symbols = [code.removeprefix("US.") for code in codes]
    if not all(SYMBOL.fullmatch(symbol) for symbol in symbols):
        raise ValueError("东财美股 F10 查询包含非法证券代码")
    results = {report: {} for report in REPORT_FIELDS}
    deadline = time.monotonic() + FETCH_BUDGET_SECONDS
    with requests.Session() as client:
        for start in range(0, len(symbols), BATCH_SIZE):
            batch = symbols[start:start + BATCH_SIZE]
            missing_eps = batch
            for report in REPORT_FIELDS:
                lookup = missing_eps if report in EPS_FIELDS else batch
                if not lookup:
                    continue
                try:
                    rows = _fetch_report(get or client.get, sleep, report, lookup, session, deadline)
                except (requests.RequestException, TimeoutError, ValueError) as exc:
                    raise SourceError(report, exc) from exc
                results[report].update(rows)
                if report in EPS_FIELDS:
                    missing_eps = [symbol for symbol in missing_eps if "US." + symbol.replace("/", ".") not in rows]
    return results


def _quote_clock(now):
    schedule = exchange_calendar("US").schedule
    today = now.astimezone(US_ZONE).date()
    completed = schedule.loc[schedule["close"] <= now]
    if completed.empty or today > schedule.index[-1].date():
        raise ValueError("美股交易日历未覆盖当前时间")
    day = pd.Timestamp(today)
    if day in schedule.index and schedule.at[day, "open"] <= now < schedule.at[day, "close"]:
        return completed.index[-1].date(), today, schedule.at[day, "open"], "intraday_reference"
    session = completed.index[-1].date()
    return session, session, completed["close"].iloc[-1], "post_close"


def _screen_quote(tx, now, quote_day, earliest, mode):
    if not SYMBOL.fullmatch(tx["code"][3:]):
        raise AuditFailure("unsupported_security_code")
    try:
        instant = datetime.strptime(str(tx.get("quote_time")), "%Y-%m-%d %H:%M:%S").replace(tzinfo=US_ZONE)
    except ValueError:
        raise AuditFailure("invalid_quote_time") from None
    if instant > now:
        raise AuditFailure("future_quote")
    if instant.date() != quote_day or instant < earliest:
        raise AuditFailure("stale_quote")
    if mode == "intraday_reference":
        raise AuditFailure(mode)
    if str(tx.get("tx_security_type")).strip() != "GP":
        raise AuditFailure("unsupported_security_type")

    # The US snapshot parser exposes f[39] as TTM and f[41] as annual PE.
    fields = {"price": "last_price", "market_cap": "tx_total_market_val", "pe_ttm": "tx_pe_ttm",
              "pb": "tx_pb_ratio", "dividend": "tx_dividend_yield"}
    parsed = {}
    for label, field in fields.items():
        value = number(tx.get(field))
        if value is None or (label in ("price", "market_cap") and value <= 0) or (label == "dividend" and value < 0):
            raise AuditFailure(f"{label}_invalid")
        parsed[label] = value
    return TencentInputs(*parsed.values())


def _in_envelope(inputs):
    return (inputs.cap >= 4e9 and 0 < inputs.pe <= 15 and 0 < inputs.pb <= 2
            and inputs.dividend_yield >= 4)


def _close(left, right, *, relative, absolute=0):
    return math.isclose(left, right, rel_tol=relative + 1e-12, abs_tol=absolute + 1e-12)


def _nasdaq_session(value):
    text = str(value).strip()
    try:
        stamp = datetime.fromisoformat(text)
    except ValueError:
        try:
            return datetime.strptime(text.removeprefix("Last price as of "), "%b %d, %Y").date()
        except ValueError:
            return None
    try:
        return (stamp.astimezone(US_ZONE) if stamp.tzinfo is not None else stamp).date()
    except OverflowError:
        return None


def _check_nasdaq(tx, inputs, session, diagnostics):
    as_of = _nasdaq_session(tx.get("asOf"))
    aligned = as_of == session
    if not aligned:
        diagnostics["as_of_unconfirmed" if as_of is None else "as_of_other_session"] += 1
    for field, label, tencent, strict, unaligned in (
        ("lastsale", "price", inputs.price, .02, .15),
        ("marketCap", "market_cap", inputs.cap, .05, .20),
    ):
        value = tx.get(field)
        if isinstance(value, str):
            value = value.strip().removeprefix("$").replace(",", "")
        reference = number(value)
        if reference is None or reference <= 0 or _close(tencent, reference, relative=strict):
            continue
        if aligned or abs(reference - tencent) / tencent > unaligned + 1e-12:
            raise AuditFailure(f"nasdaq_{label}_mismatch")
        diagnostics[f"unaligned_{label}_difference"] += 1


def _date(value):
    try:
        return datetime.fromisoformat(str(value).strip()).date()
    except ValueError:
        return None


def _financial_rows(rows, session, start, reason):
    for row in rows:
        day = _date(row["REPORT_DATE"])
        if day is None:
            raise AuditFailure(reason)
        notice = _date(row.get("NOTICE_DATE"))
        if start <= day <= session and (notice is None or notice <= session):
            yield day, row


def _usd(value):
    return str(value).strip().upper() in USD


def _usd_values(periods, fields, reason):
    """Use a common field across all periods and reject conflicting observations."""
    for rows in periods:
        for row in rows:
            currencies = [value for key in ("CURRENCY", "CURRENCY_NAME")
                          if (value := row.get(key)) is not None and str(value).strip()]
            if not currencies or not all(map(_usd, currencies)):
                raise AuditFailure(f"{reason}_non_usd")
    for field in fields:
        observations = [{value for row in rows if (value := number(row[field])) is not None} for rows in periods]
        if any(len(values) > 1 for values in observations):
            raise AuditFailure(f"{reason}_conflict")
        if all(observations):
            return [next(iter(values)) for values in observations]
    raise AuditFailure(f"{reason}_invalid")


def _ttm_eps(rows, session, start, eps_fields=EPS_FIELDS[INDICATORS]):
    periods = defaultdict(list)
    for day, row in _financial_rows(rows, session, start, "eps_date_invalid"):
        kind = DATE_TYPES.get(str(row["DATE_TYPE"]).strip()) or DATE_TYPE_CODES.get(str(row.get("DATE_TYPE_CODE")))
        periods[day, kind].append(row)
    latest = max((day for day, _ in periods), default=None)
    if latest is None:
        raise AuditFailure("eps_missing")

    # A fiscal year can end on a different calendar day in 52/53-week accounting.
    if (latest, "annual") in periods:
        return _usd_values([periods[latest, "annual"]], eps_fields, "eps")[0]

    annual = max((day for day, kind in periods if kind == "annual"), default=None)
    paths = []
    if annual is not None and 75 <= (latest - annual).days <= 290:
        # First-quarter standalone and year-to-date EPS cover the same period.
        kinds = ("cumulative", "quarter") if (latest - annual).days <= 108 else ("cumulative",)
        current = [row for kind in kinds for row in periods.get((latest, kind), [])]
        comparable = defaultdict(list)
        for (day, kind), data in periods.items():
            if kind in kinds and day < annual and 351 <= (latest - day).days <= 379:
                comparable[day].extend(data)
        if current and len(comparable) == 1:
            paths.append(([current, periods[annual, "annual"], next(iter(comparable.values()))], True))
    quarters = sorted((day for day, kind in periods if kind == "quarter"), reverse=True)[:4]
    if (len(quarters) == 4 and quarters[0] == latest and 250 <= (latest - quarters[-1]).days <= 290
            and all(75 <= (recent - older).days <= 108 for recent, older in zip(quarters, quarters[1:]))):
        paths.append(([periods[day, "quarter"] for day in quarters], False))
    error = AuditFailure("eps_period_incomplete")
    for path, rolling in paths:
        try:
            values = _usd_values(path, eps_fields, "eps")
        except AuditFailure as exc:
            error = exc
            continue
        if rolling:
            values[-1] = -values[-1]
        return sum(values)
    raise error


def _parent_equity(rows, session, start):
    periods = defaultdict(list)
    for day, row in _financial_rows(rows, session, start, "equity_date_invalid"):
        periods[day].append(row)
    if not periods:
        raise AuditFailure("parent_equity_missing")
    parent = [row for row in periods[max(periods)] if str(row["STD_ITEM_CODE"]) in PARENT_EQUITY_CODES
              and "归属于母公司股东权益" in str(row["ITEM_NAME"])]
    if not parent:
        raise AuditFailure("parent_equity_missing")
    equity, = _usd_values([parent], ("AMOUNT",), "equity")
    if equity <= 0:
        raise AuditFailure("equity_invalid")
    return equity


def _ttm_cash_dividend(rows, session):
    start = session - timedelta(days=366)
    amounts = {}
    non_usd = False
    for row in rows:
        if str(row["ASSIGN_TYPE"]).strip().casefold() != "cash":
            continue
        day = _date(row["EX_DIVIDEND_DATE"])
        if day is None:
            raise AuditFailure("dividend_date_invalid")
        if not start <= day <= session:
            continue
        match = CASH_PLAN.fullmatch(str(row["PLAN_EXPLAIN"]).strip())
        if match is None:
            raise AuditFailure("dividend_plan_invalid")
        if not _usd(match["currency"]):
            non_usd = True
            continue
        amount, shares = Decimal(match["amount"]), Decimal((match["shares"] or "1").strip())
        if amount <= 0 or shares <= 0:
            raise AuditFailure("dividend_plan_invalid")
        per_share = amount / shares
        if day in amounts and amounts[day] != per_share:
            raise AuditFailure("dividend_conflict")
        amounts[day] = per_share
    if not amounts:
        raise AuditFailure("dividend_non_usd" if non_usd else "dividend_missing")
    return float(sum(amounts.values()))


def _audit(inputs, eps_report, records, session, start):
    eps = _ttm_eps(records[eps_report], session, start, EPS_FIELDS[eps_report])
    if not math.isfinite(eps) or eps <= 0:
        raise AuditFailure("eps_invalid")
    pe = inputs.price / eps
    if not _close(inputs.pe, pe, relative=PE_TOL):
        raise AuditFailure("pe_ttm_mismatch")
    pb = inputs.cap / _parent_equity(records[BALANCE], session, start)
    if not _close(inputs.pb, pb, relative=PB_TOL):
        raise AuditFailure("pb_mismatch")
    dividend_yield = _ttm_cash_dividend(records[DIVIDENDS], session) / inputs.price * 100
    if not _close(inputs.dividend_yield, dividend_yield, relative=YIELD_REL_TOL, absolute=YIELD_ABS_TOL):
        raise AuditFailure("dividend_mismatch")
    return pe, pb, dividend_yield, inputs.cap


def enrich(snap, official_codes, *, now=None, fetch=None):
    """Clear unverified US inputs and fill only complete, corroborated rows."""
    now = now or datetime.now(timezone.utc)
    if now.utcoffset() is None:
        raise ValueError("采集时间必须包含时区")
    out = snap.copy(deep=True)
    us = out["code"].astype("string").str.startswith("US.", na=False)
    for field in NUMERIC:
        if field not in out:
            out[field] = float("nan")
        out.loc[us, field] = float("nan")
    requested = sorted({code for code in official_codes if isinstance(code, str) and code.startswith("US.")})
    summary = dict(source=SOURCE, status="unavailable", status_reason=None, fetched_at=now.isoformat(timespec="seconds"),
                   completed_session=None, quote_mode=None, requested_count=len(requested),
                   candidate_count=0, audit_requested_count=0, candidate_verified_pct=0.0, source_error_count=0,
                   source_count=0, matched_count=0, verified_count=0, dividend_available_count=0,
                   intraday_reference_count=0, failure_reason_counts={}, nasdaq_diagnostic_counts={},
                   note="按美东常规收盘筛选候选股。估值与股息按东财 F10 核验，总市值取腾讯美元值。")
    if not requested:
        summary.update(status="not_applicable", status_reason="no_requested_codes")
        return out, summary

    try:
        session, quote_day, earliest, mode = _quote_clock(now)
    except ValueError as exc:
        summary.update(status_reason="calendar_error", error=type(exc).__name__,
                       failure_reason_counts={"calendar_error": len(requested)})
        return out, summary

    summary.update(completed_session=session.isoformat(), quote_mode=mode)
    quotes = snap.loc[us & snap["code"].isin(requested)]
    duplicate_codes = set(quotes.loc[quotes["code"].duplicated(keep=False), "code"])
    tx_by_code = {row["code"]: row for row in quotes.to_dict("records")}
    counts, nasdaq_diagnostics, candidates = Counter(), Counter(), {}
    for code in requested:
        tx = tx_by_code.get(code)
        if tx is None:
            counts["missing_tencent_quote"] += 1
        elif code in duplicate_codes:
            counts["duplicate_tencent_quote"] += 1
        else:
            try:
                inputs = _screen_quote(tx, now, quote_day, earliest, mode)
                if not _in_envelope(inputs):
                    counts["outside_candidate_envelope"] += 1
                    continue
                summary["candidate_count"] += 1
                _check_nasdaq(tx, inputs, session, nasdaq_diagnostics)
                candidates[code] = inputs
            except AuditFailure as exc:
                counts[str(exc)] += 1

    summary.update(audit_requested_count=len(candidates), intraday_reference_count=counts["intraday_reference"],
                   nasdaq_diagnostic_counts=dict(sorted(nasdaq_diagnostics.items())))
    if not candidates:
        if mode == "intraday_reference":
            summary["status_reason"] = mode
        elif summary["candidate_count"]:
            summary["status_reason"] = "insufficient_candidate_coverage"
        elif counts["outside_candidate_envelope"]:
            summary.update(status="ok", status_reason="no_candidates")
        else:
            summary["status_reason"] = "no_usable_tencent_quotes"
        summary["failure_reason_counts"] = dict(sorted(counts.items()))
        return out, summary

    try:
        tables = (fetch or fetch_rows)(list(candidates), session)
    except (requests.RequestException, TimeoutError, ValueError) as exc:
        counts["source_error"] = len(candidates)
        summary.update(status_reason="source_error", source_error_count=1,
                       error=getattr(exc, "error_type", type(exc).__name__),
                       failure_reason_counts=dict(sorted(counts.items())))
        if isinstance(exc, SourceError):
            summary["error_report"] = exc.report
        return out, summary

    start, verified = _financial_start(session), {}
    summary["source_count"] = len(set().union(*(rows.keys() for rows in tables.values())))
    for code, inputs in candidates.items():
        records = {report: tables.get(report, {}).get(code, []) for report in REPORT_FIELDS}
        eps_report = next((report for report in EPS_FIELDS if records[report]), INDICATORS)
        summary["matched_count"] += int(bool(records[eps_report] and records[BALANCE] and records[DIVIDENDS]))
        try:
            verified[code] = _audit(inputs, eps_report, records, session, start)
        except AuditFailure as exc:
            counts[str(exc)] += 1

    if verified:
        values = pd.DataFrame.from_dict(verified, orient="index", columns=NUMERIC)
        out.loc[us, list(NUMERIC)] = values.reindex(out.loc[us, "code"]).to_numpy()
    coverage = len(verified) / summary["candidate_count"]
    ready = bool(verified) and coverage >= MIN_CANDIDATE_COVERAGE
    summary.update(status="ok" if ready else "unavailable",
                   status_reason="verified" if ready else "insufficient_candidate_coverage",
                   candidate_verified_pct=round(coverage * 100, 2), verified_count=len(verified),
                   dividend_available_count=len(verified), failure_reason_counts=dict(sorted(counts.items())))
    return out, summary


def cloud_strategy(summary):
    """The cloud watch uses corroborated total USD cap and its own strategy ID."""
    meta = deepcopy(value_dividend.META)
    meta.update(
        id="value_dividend_us", name="低估值高股息 · 美股市值版", status="watch", markets=["US"],
        principle="PE_TTM > 0 且 ≤12，PB > 0 且 ≤1.5，TTM 股息率 ≥5%，美股总市值 ≥50 亿美元。",
        source=SOURCE,
        params={"pe_ttm_max": 12.0, "pb_max": 1.5, "dividend_min": 5.0, "min_market_val": 5e9,
                "market_value_field": "us_total_market_val"},
        cloud_note="免费云端美股观察策略，使用美元总市值。本机版使用流通市值，策略编号独立。",
        fundamentals=deepcopy(summary),
    )
    empty_pool = summary.get("status_reason") == "no_candidates"
    if summary.get("quote_mode") == "intraday_reference":
        note = "美东常规交易盘中，仅供行情参考，收盘后再核验估值和股息。"
    elif summary.get("status_reason") == "insufficient_candidate_coverage":
        note = (f"双源估值及股息候选覆盖不足（{summary['verified_count']}/{summary['candidate_count']}，"
                f"要求 ≥{MIN_CANDIDATE_COVERAGE:.0%}）。")
    elif summary.get("status") != "ok":
        note = "美股双源收盘核验不可用。"
    else:
        note = None
    if note:
        meta.update(execution_status="unavailable", data_note=note)

    def required_fields(params):
        return [] if empty_pool else list(NUMERIC)

    def run(df, params):
        if note or empty_pool or any(field not in df for field in NUMERIC):
            return df.iloc[0:0].copy()
        us = df["code"].str.startswith("US.", na=False)
        eligible = df.loc[us].dropna(subset=list(NUMERIC))
        # Local strategy accepts static PE as a fallback. Every cloud input here has verified PE_TTM.
        if "pe_ratio" not in eligible:
            eligible = eligible.assign(pe_ratio=float("nan"))
        thresholds = {**meta["params"], **(params or {}), "market_value_field": "us_total_market_val"}
        hits = value_dividend.run(eligible, thresholds)
        hits["market_cap_basis"] = "us_total"
        # The existing cloud table and CSV read this display field for US hits.
        hits["circular_market_val"] = hits["us_total_market_val"]
        if not hits.empty:
            hits["reason"] += hits["us_total_market_val"].map(lambda cap: f"，总市值 {cap / 1e8:.1f} 亿美元")
        return hits

    return SimpleNamespace(META=meta, required_fields=required_fields, run=run)
