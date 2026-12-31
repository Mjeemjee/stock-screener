"""Same HKEX security master in two official languages for the website job."""
from datetime import datetime, timezone
import hashlib
import json
from email.utils import parsedate_to_datetime
from io import BytesIO
import re
from time import sleep
from zipfile import BadZipFile

import pandas as pd
import requests

from screener.cloud_engine import HKEX_LIST_URL, UA
from screener.risk import exchange_calendar

ZH_URL = "https://www.hkex.com.hk/chi/services/trading/securities/securitieslists/ListOfSecurities_c.xlsx"
SOURCES = (("hkex_en", HKEX_LIST_URL), ("hkex_zh", ZH_URL))
HEADINGS = {
    "hkex_en": ["Stock Code", "Name of Securities", "Category", "Sub-Category"],
    "hkex_zh": ["股份代號", "股份名稱", "分類", "次分類"],
}


def _list_date(label, now, modified):
    match = re.fullmatch(r"(?:Updated as at|截\s*至)\s*(\d{2}/\d{2}/\d{4})", str(label).strip())
    if not match:
        raise ValueError("Missing HKEX as-of date")
    asof = pd.Timestamp(datetime.strptime(match[1], "%d/%m/%Y"))
    cal = exchange_calendar("HK")
    today = now.astimezone(cal.tz).date()
    session = cal.date_to_session(today, direction="previous")
    if cal.session_close(session) > now:
        session = cal.previous_session(session)
    following = cal.next_session(session)
    # After close HKEX can already label the file for the next trading session.
    if asof not in (session, following) or (asof == session and now >= cal.session_open(following)):
        raise ValueError("HKEX directory outside the current session window")
    published = parsedate_to_datetime(modified) if modified else None
    if published is not None and (published.tzinfo is None or published > now):
        raise ValueError("Invalid HKEX modification time")
    if asof.date() > today and (not published or published < cal.session_close(session)):
        raise ValueError("Unconfirmed next-session HKEX directory")
    return asof.date().isoformat()


def parse_hkex(content, source, now, modified=None):
    if not content.startswith(b"PK\x03\x04"):
        raise ValueError("Expected an HKEX workbook")
    try:
        sheet = pd.read_excel(BytesIO(content), engine="openpyxl", header=None,
                              usecols=[0, 1, 2, 3], dtype=str, keep_default_na=False)
    except (BadZipFile, OSError, SyntaxError, ValueError, TypeError, IndexError, KeyError) as exc:
        raise ValueError("Unreadable HKEX workbook") from exc
    if len(sheet) < 4 or sheet.iloc[2].tolist() != HEADINGS[source]:
        raise ValueError("Unexpected HKEX columns")
    asof = _list_date(sheet.iloc[1, 0], now, modified)
    rows = sheet.iloc[3:]
    category, prefix = ("Equity", "Equity Securities") if source == "hkex_en" else ("股本", "股本證券")
    ordinary = rows[2].eq(category) & rows[3].str.startswith(prefix)
    codes = rows.loc[ordinary, 0].str.strip()
    if not codes.str.fullmatch(r"[0-9]{5}").all() or not codes.is_unique:
        raise ValueError("Malformed or duplicate HKEX ordinary share codes")
    # The sorted HKEX master contains the RMB counters at the end. Check the
    # tail before excluding them, as well as both boards and liquid HKD names.
    hkd = codes[~codes.str.startswith("8")]
    boards = ({"Equity Securities (Main Board)", "Equity Securities (GEM)"} if source == "hkex_en"
              else {"股本證券(主板)", "股本證券(創業板)"})
    if (len(hkd) == len(codes) or len(hkd) < 2400 or not boards.issubset(rows.loc[hkd.index, 3])
            or not {"00005", "00700", "00941", "09988"}.issubset(hkd)):
        raise ValueError("Incomplete HKEX securities list")
    frame = pd.DataFrame({"code": "HK." + hkd.reset_index(drop=True), "market": "HK"})
    frame.attrs.update(directory=source, directory_time=asof)
    return frame


def hk_directory(*, get=None, now=None, verified=None):
    get = get or requests.get
    failures = []
    for source, url in SOURCES:
        for attempt in range(2):
            status = None
            try:
                response = get(url, headers=UA, timeout=(6, 25), allow_redirects=False)
                status = response.status_code
                if status != 200:
                    raise ValueError(f"HTTP {status}")
                observed = now or datetime.now(timezone.utc)
                modified = response.headers.get("Last-Modified")
                frame = parse_hkex(response.content, source, observed, modified)
                if verified:
                    verified(frame, observed, modified, hashlib.sha256(response.content).hexdigest())
                return frame
            except (requests.RequestException, ValueError, TypeError) as exc:
                # Do not print response bodies, cookies or arbitrary request exceptions in Actions.
                reason = str(exc) if type(exc) is ValueError and status == 200 else type(exc).__name__
                detail = f"{source} attempt={attempt+1} status={status} error={reason}"
                failures.append(detail)
                print("::warning::HKEX list unavailable:", detail)
                # No retry of a denied request or an invalid workbook.
                if attempt or status not in (None, 500, 502, 503, 504):
                    break
                sleep(1)
    raise RuntimeError("No verified HKEX list; skip new scan. " + " | ".join(failures))


def cached_directory(cache, now):
    """Only the exact old HKEX master, still valid under the *same* publication clock."""
    from screener.tracking import instant
    sealed = json.loads(cache.read_text(encoding="utf-8"))
    row = sealed["master"]
    encoded = json.dumps(row,sort_keys=True,separators=(",",":")).encode()
    if (hashlib.sha256(encoded).hexdigest()!=sealed["checksum"] or row["source"] not in dict(SOURCES)
            or not re.fullmatch("[0-9a-f]{64}",row["workbook"]) or instant(row["at"])>now):
        raise ValueError("Unverified cached master")
    day = datetime.strptime(row["date"],"%Y-%m-%d")
    for stamp in (instant(row["at"]),now):
        _list_date(day.strftime("Updated as at %d/%m/%Y"),stamp,row["modified"])
    codes = row["codes"]
    if (len(codes)<2400 or len(codes)!=len(set(codes))
            or not {"HK.00005","HK.00700","HK.00941","HK.09988"}<=set(codes)
            or not all(re.fullmatch(r"HK\.[0-79][0-9]{4}",c) for c in codes)):
        raise ValueError("Bad cached securities list")
    frame = pd.DataFrame({"code":codes,"market":"HK"})
    frame.attrs.update(directory=row["source"]+"_verified_copy",directory_time=row["date"])
    return frame


def resilient_directory(cache, *, get=None, now=None):
    from scripts.site_atomic import write
    def save(frame, observed, modified, workbook):
        row = dict(source=frame.attrs["directory"],date=frame.attrs["directory_time"],
                   codes=frame["code"].tolist(),at=observed.isoformat(),modified=modified,workbook=workbook)
        encoded = json.dumps(row,sort_keys=True,separators=(",",":")).encode()
        write(cache,dict(master=row,checksum=hashlib.sha256(encoded).hexdigest()),root=cache.parent)
    try:
        return hk_directory(get=get,now=now,verified=save)
    except RuntimeError:
        if not cache.is_file():
            raise
        frame = cached_directory(cache,now or datetime.now(timezone.utc))
        print("::warning::Using previously verified HKEX master for the same session.")
        return frame
