"""Read-only fallback for SEC metadata from public ZipLime datasets on Hugging Face.

Use fixed repository IDs, resolve one immutable revision for each dataset, and
validate all 8-K partitions before a 'pass'. Download data files only. No
remote code, API credentials, insider data or vendor tables in the site output.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
import hashlib
import json
import re
import time

import requests

from scripts.oversold_inputs import NY, verify_filings

ROOT = "https://huggingface.co"
EVENTS, COMPANY, SYMBOLS = "sec-8k-events", "company-fundamentals", "security-master"
DATASETS = {EVENTS: "6aa6a59b79559fb0fca15cfc", COMPANY: "6a9e21b10020251d9160a0dc",
            SYMBOLS: "6a9e8fb292fe7f86d6eae9db"}
IDENTITY = {"User-Agent": "Mjeemjee stock-screener/1.0 (https://github.com/Mjeemjee/stock-screener)"}


def require(ok):
    if not ok:
        raise ValueError("Incomplete or stale public filing data")


def iso(v):
    result = datetime.fromisoformat(v.replace("Z", "+00:00"))
    require(result.tzinfo is not None)
    return result


def session(v):
    return datetime.strptime(str(v), "%Y%m%d").date()


def validate_publication(kind, manifest, days, now):
    # A release seen today can confirm older filings but never later events.
    published = iso(manifest["generated_at"])
    require(manifest["quality_ok"] is True and published <= now)
    through = session(days[-1])
    start = session(days[0])
    span = manifest["coverage"]
    if kind == SYMBOLS:
        last = date.fromisoformat(span["max_observation"])
        require((through-last).days <= 14 and last <= published.date())
    elif kind == EVENTS:
        latest, first = iso(span["max_knowledge"]), iso(span["min_knowledge"])
        require(first.astimezone(NY).date() < start and latest <= published
                and latest.astimezone(NY).date() >= session(days[-2])
                and published.astimezone(NY).date() >= through)
    else:
        # Only a positively identified 10-Q/K can be used, never infer no filing from gaps.
        last = iso(span["max_knowledge"])
        require(last <= published and (through-last.date()).days < 480)


def read_http(url, limit, stop):
    for attempt in range(2):
        if time.monotonic()+1 >= stop:
            raise TimeoutError("Filing time budget reached")
        try:
            with requests.get(url, headers=IDENTITY, timeout=(6, 16), stream=True) as r:
                require(r.url.startswith("https://"))
                if r.status_code != 200:
                    if r.status_code < 500 or attempt:
                        raise ValueError("Public filing download unavailable")
                    continue
                data = bytearray()
                for part in r.iter_content(chunk_size=262144):
                    require(len(data)+len(part) <= limit and time.monotonic() < stop)
                    data.extend(part)
                return bytes(data)
        except requests.RequestException:
            if attempt:
                raise
    raise ValueError("Public filing download failed")


class Snapshot:
    def __init__(self, kind, group, days, now, get):
        self.get = get
        name = "ZipLime/" + kind
        endpoint = ROOT + "/api/datasets/" + name
        data = json.loads(get(endpoint, 4_000_000))
        self.rev = data["sha"]
        require(data["id"] == name and data["_id"] == DATASETS[kind] and data["private"] is False
                and data["gated"] is False and data["cardData"]["license"] == "apache-2.0"
                and re.fullmatch("[0-9a-f]{40}", self.rev))
        self.url = ROOT + "/datasets/" + name + "/resolve/" + self.rev + "/"
        self.manifest = json.loads(get(self.url + "manifest.json", 1_000_000))
        validate_publication(kind, self.manifest, days, now)
        prefix = "data/" + group + "/"
        tree = endpoint + "/tree/" + self.rev + "/" + prefix[:-1] + "?recursive=true&limit=1000"
        rows = json.loads(get(tree, 2_000_000))
        self.parts = sorted([row for row in rows if row["type"] == "file"], key=lambda x:x["path"])
        expected = {e["rfilename"] for e in data["siblings"] if e["rfilename"].startswith(prefix)}
        require(0 < len(self.parts) == len(expected) < 256 and {x["path"] for x in self.parts} == expected)
        for part in self.parts:
            tail = part["path"][len(prefix):]
            pattern = r"part-\d{5}\.parquet"
            if kind == COMPANY:
                pattern = r"knowledge_quarter=20\d{2}q[1-4]/" + pattern
            require(re.fullmatch(pattern, tail) and 0 < part["size"] == part["lfs"]["size"] < 12_000_000
                    and re.fullmatch("[0-9a-f]{64}",part["lfs"]["oid"]))
        require(sum(p["size"] for p in self.parts) <= 240_000_000)
        self.count = self.manifest["config_rows"][group]
        require(isinstance(self.count,int) and self.count > 0)
        if kind == COMPANY:
            cutoff = session(days[-1])
            # Period end must be within 480 days and the filing cannot precede that end.
            def recent(p):
                y, q = re.search(r"=(\d{4})q(\d)/", p["path"]).groups()
                first = date(int(y), int(q)*3-2, 1)
                return 0 < (cutoff-first).days <= 580
            self.parts = [p for p in self.parts if recent(p)]
            require(self.parts)

    def part(self, p):
        import pyarrow.parquet as pq
        from io import BytesIO
        data = self.get(self.url + p["path"], p["size"])
        require(len(data)==p["size"] and hashlib.sha256(data).hexdigest()==p["lfs"]["oid"])
        f = pq.ParquetFile(BytesIO(data), page_checksum_verification=True)
        require(0 < f.metadata.num_rows <= 250000)
        return f


def current_mapping(data, date0):
    import pyarrow.compute as pc
    result = {}
    rows = 0
    for part in data.parts:
        t = data.part(part).read(columns=["kind","is_current","value","cik","valid_to","sources"], use_threads=False)
        rows += t.num_rows
        selected = t.filter(pc.and_(pc.equal(t["kind"],"ticker"), t["is_current"]))
        for r in selected.to_pylist():
            if r["valid_to"] != date0 or "company_tickers" not in r["sources"].split("|"):
                continue
            if r["value"] and re.fullmatch(r"\d{10}", r["cik"]):
                result.setdefault(r["value"].upper().replace(".","-"),set()).add(r["cik"])
    require(data.count==rows and len(result)>=4000 and result.get("AAPL")=={"0000320193"})
    return result


def filers(row):
    ciks = [row["cik"]]
    if row["co_registrant_ciks"]:
        ciks.extend(re.split(r"[,\s]+",row["co_registrant_ciks"].strip()))
    require(all(re.fullmatch(r"\d{1,10}", c) for c in ciks))
    return {i.zfill(10) for i in ciks}


def collect(data, days, events):
    import pyarrow.compute as pc
    from datetime import timedelta
    start, end = session(days[0]), session(days[-1])
    field = "filing_date" if events else "filed_date"
    forms = {"8-K","8-K/A"} if events else {"10-Q","10-K"}
    columns = ["cik","co_registrant_ciks","form",field,"accepted_at"]
    columns += ["items_raw","accession_no","co_registrant_count"] if events else ["period_end","accession_number"]
    def part(p):
        t = data.part(p).read(columns=columns, use_threads=False)
        require(not t[field].null_count and not t["cik"].null_count)
        select = pc.and_(pc.less(t[field],end), pc.greater_equal(t[field],start-timedelta(days=2) if events else end-timedelta(days=480)))
        return t.num_rows,t.filter(select).to_pylist()
    total, result = 0, {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        for n, rows in pool.map(part, data.parts):
            total += n
            for r in rows:
                if events:
                    require(r["form"] in forms)
                elif r["form"] not in forms or not r["period_end"] or r["period_end"]>r[field]:
                    continue
                group=filers(r)
                key = r["accession_no"] if events else r["accession_number"]
                if events:
                    require(len(group)==1+r["co_registrant_count"])
                for cik in group:
                    result.setdefault(cik,[]).append((key,r))
    if events:
        require(total==data.count and result and max(row["filing_date"] for values in result.values()
                                                    for _,row in values)>=session(days[-2]))
    return result


class PublicFilings:
    """One in-memory release for every eligible symbol in this scan."""
    def __init__(self, days, stop, get=None, now=None):
        get = get or (lambda url, limit:read_http(url, limit, stop))
        self.days = tuple(days)
        now = now or datetime.now(timezone.utc)
        ids = Snapshot(SYMBOLS, "identifiers", days, now, get)
        self.lookup = current_mapping(ids,date.fromisoformat(ids.manifest["coverage"]["max_observation"]))
        reports = Snapshot(COMPANY, "filings", days, now, get)
        self.reports = collect(reports, days, False)
        events = Snapshot(EVENTS, "filings", days, now, get)
        self.events = collect(events, days, True)
        self.revisions = dict(tickers=ids.rev, periodic=reports.rev, events=events.rev)
        self.disclosure_through = events.manifest["coverage"]["max_knowledge"]

    def check(self, code, days, stock, spy, official_ciks=None):
        require(tuple(days)==self.days)
        ticker = code[3:].replace(".","-")
        ciks = self.lookup.get(ticker,set())
        require(len(ciks)==1)
        cik, = ciks
        if official_ciks is not None:
            require(official_ciks=={int(cik)})
        periods = self.reports.get(cik,[])
        events = self.events.get(cik,[])
        recent = {"form":[],"filingDate":[],"acceptanceDateTime":[],"reportDate":[],"items":[]}
        accessions = []
        for key,r in [*periods,*events]:
            published = r.get("filing_date",r.get("filed_date"))
            accepted = r["accepted_at"]
            require(published and accepted and accepted.tzinfo is not None)
            end = r.get("period_end")
            recent["form"].append(r["form"])
            recent["filingDate"].append(published.isoformat())
            recent["acceptanceDateTime"].append(accepted.isoformat())
            recent["reportDate"].append(end.isoformat() if end else "")
            recent["items"].append(r.get("items_raw","") or "")
            accessions.append(key)
        doc = dict(cik=cik,tickers=[ticker],filings={"recent":recent,"files":[]})
        result = verify_filings(ticker,cik,doc,days,stock,spy)
        if result=="no_us_report":
            result="filing_unknown"
        return result, dict(source="public_edgar_copy",cik=cik,revisions=self.revisions,
                            coverage=self.disclosure_through,filings=sorted(accessions))
