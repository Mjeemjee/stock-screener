"""Resilient website adapter around the unchanged screener.cloud_engine --site-only.

The strategy ID hashes the whole screener package. Keep network recovery, extra
diagnostics and all paper accounts outside that package.
"""
import csv
import io
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from screener import cloud_engine as engine
from scripts.hk_directory import hk_directory

NY = ZoneInfo("America/New_York")
TABLE = "https://api.nasdaq.com/api/screener/stocks?tableonly=true&limit=10000&offset=0"
DIRECTORY = "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqtraded.txt"
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9.\-]{0,29}")
NAMES = ("name", "sector", "industry", "country")
SOURCES = ("nasdaq", "nasdaq_table", "nasdaq_directory")


def reported_date(frame, now):
    """Validate a common stamped reference, not each security's last trade."""
    if "asOf" not in frame:
        return None
    values = frame["asOf"].dropna().astype(str).str.strip()
    values = values[values.str.len()>0].unique()
    if len(values)!=1:
        return None
    text = re.sub(r"^(?:last price )?as of\s*:?\s*", "", values[0], flags=re.I)
    for fmt in ("%Y-%m-%d","%b %d, %Y","%B %d, %Y","%m/%d/%Y","%Y%m%d"):
        try:
            asof = datetime.strptime(text, fmt).date()
        except ValueError:
            continue
        break
    else:
        try:
            asof = datetime.fromisoformat(text.replace("Z","+00:00"))
            asof = (asof.astimezone(NY) if asof.tzinfo else asof).date()
        except ValueError:
            return None
    age = (now.astimezone(NY).date()-asof).days
    if not 0 <= age < 5:
        raise ValueError("Stale or future Nasdaq reference date")
    return asof.isoformat()


def checked(frame, source, *, now=None):
    frame = frame.copy()
    if source != SOURCES[0]:
        frame["code"] = frame["code"].str.strip()
        frame = frame[frame["code"].str.removeprefix("US.").str.fullmatch(SYMBOL, na=False)]
        frame = frame.drop_duplicates("code", keep="first")
    if not 4500 <= frame.code.nunique() <= 16000 or not {"US.AAPL", "US.MSFT", "US.IBM", "US.BRK.B"} <= set(frame.code):
        raise ValueError("Missing or truncated US directory")
    if source in SOURCES[:2]:
        # Nasdaq's table can say "Last price as of …", not a directory
        # publication time. Only the Trader file has a creation footer.
        frame.attrs["reference_date"] = reported_date(frame,now or datetime.now(timezone.utc))
    frame.attrs["directory"] = source
    return frame


def from_table(data, *, now=None):
    table = data["table"]
    rows = table["rows"]
    if len(rows) != int(str(data["totalrecords"]).replace(",", "")):
        raise ValueError("Partial Nasdaq table")
    frame = pd.DataFrame(rows)
    frame["code"] = "US." + frame["symbol"].str.strip().str.replace("/", ".", regex=False)
    frame["market"] = "US"
    stamp = table.get("asOf") or table.get("asof") or data.get("asof") or data.get("asOf")
    if stamp or "asOf" not in frame:
        frame["asOf"] = stamp
    for field in NAMES:
        if field not in frame:
            frame[field] = None
    return checked(frame[["code", "market", *NAMES, "asOf", "lastsale", "marketCap"]], SOURCES[1], now=now)


def from_directory(raw, now):
    lines = raw.decode("utf-8-sig").strip().splitlines()
    clock = re.fullmatch(r"File Creation Time:\s*(\d{10}:\d{2})\|*", lines[-1])
    if not clock:
        raise ValueError("No complete directory footer")
    created = datetime.strptime(clock[1], "%m%d%Y%H:%M").replace(tzinfo=NY)
    if not -timedelta(minutes=15) <= now - created < timedelta(days=5):
        raise ValueError("Outdated directory")
    rows = csv.DictReader(io.StringIO("\n".join(lines[:-1])), delimiter="|")
    instruments = []
    for r in rows:
        sym, name = r["Symbol"].strip(), r["Security Name"].strip()
        if r["Test Issue"] != "N" or r["ETF"] != "N" or r["NextShares"] != "N" or not SYMBOL.fullmatch(sym):
            continue
        # Preserve operating companies' ADRs and share classes, including BRK.A/B.
        # Never convert preferred ($), test or ETF symbols into an ordinary ticker.
        if re.search(r"\b(?:warrants?|rights?|ETN|notes due|bonds? due)\b|(?:^| - )units?\b", name, re.I):
            continue
        instruments.append(("US." + sym, "US", name, None, None, None))
    frame = checked(pd.DataFrame(instruments, columns=("code", "market", *NAMES)), SOURCES[2])
    frame.attrs["directory_time"] = created.isoformat()
    return frame


def us_directory(primary, get=requests.get):
    # Keep the original download endpoint and its metadata whenever possible.
    try:
        return checked(primary(), SOURCES[0])
    except (requests.RequestException, KeyError, ValueError, TypeError, AttributeError, RuntimeError) as exc:
        print("::warning::Nasdaq download unavailable, checking alternate listings:", type(exc).__name__)
    for url in (TABLE, DIRECTORY):
        try:
            response = get(url, headers=engine.UA, timeout=(6, 20), allow_redirects=False)
            response.raise_for_status()
            if response.status_code != 200:
                raise ValueError("Unexpected directory response")
            if url == TABLE:
                return from_table(response.json()["data"])
            return from_directory(response.content, datetime.now(timezone.utc))
        except (requests.RequestException, KeyError, ValueError, TypeError, IndexError, AttributeError, csv.Error) as exc:
            print("::warning::Fallback listing unavailable:", type(exc).__name__)
    raise RuntimeError("No verified US listings, do not freeze stale or partial scan")


def main():
    # Standalone CLI. No change to the share selection, policy, ranking or archive writer.
    original_hk = engine.fetch_hk_universe
    directory, snapshots = engine.fetch_us_universe, engine.fetch_tx_snapshots
    sizes = {}

    def hk_listing():
        frame = hk_directory()
        sizes.update(hk_listing_source=frame.attrs["directory"], hk_listing_count=len(frame),
                     hk_listing_as_of=frame.attrs["directory_time"])
        print("Verified HK listing", sizes)
        return frame

    def listing():
        frame = us_directory(directory)
        sizes.update(us_listing_source=frame.attrs["directory"], us_listing_count=len(frame))
        if "directory_time" in frame.attrs:
            sizes["us_listing_as_of"] = frame.attrs["directory_time"]
        print("Verified US listing", sizes)
        return frame

    def guarded(codes):
        result = snapshots(codes)
        quality = result.attrs["snapshot_quality"]
        for market in ("US", "HK"):
            prefix = market + "."
            requested = sum(code.startswith(prefix) for code in codes)
            actual = int(result["code"].str.startswith(prefix).sum())
            if not requested or actual < requested * .85:
                raise ValueError("Insufficient current quote coverage for " + market)
            sizes[market.lower() + "_quotes"] = actual
        if quality.get("failed_batches"):
            raise ValueError("Some quote batches failed, preserve last complete snapshot")
        quality.update(sizes)
        return result

    try:
        engine.fetch_hk_universe = hk_listing
        engine.fetch_us_universe, engine.fetch_tx_snapshots = listing, guarded
        engine.main(site_only=True)
    finally:
        engine.fetch_hk_universe = original_hk
        engine.fetch_us_universe, engine.fetch_tx_snapshots = directory, snapshots


if __name__ == "__main__":
    import argparse
    from pathlib import Path
    cli = argparse.ArgumentParser()
    cli.add_argument("--regional", type=Path, help="Write private inputs for the independent history step")
    args = cli.parse_args()
    if args.regional:
        from scripts.site_market import run
        run(inputs=args.regional)
    else:
        main()
