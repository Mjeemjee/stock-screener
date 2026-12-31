"""Isolate the two listing/quote feeds before running the original screening engine.

This file never creates an order. A failed market contributes no candidates,
no zero returns and no substitute list. Verified markets keep their own ranking.
"""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import tempfile
import time
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from screener import cloud_engine as engine
from screener.risk import ZONES, exchange_calendar
from screener.research_validation import last_completed
from screener.tracking import ARCHIVE_DIR, read_archives, write_json
from scripts.hk_directory import hk_directory, resilient_directory
from scripts.site_scan import us_directory, NAMES
from scripts.verify_tracking_delivery import require, verify_candidates

MARKETS = ("HK", "US")
ANCHORS = {"HK": {"HK.00005","HK.00700","HK.00941","HK.09988"},
           "US": {"US.AAPL","US.MSFT","US.IBM","US.NVDA"}}
PROBLEMS = (requests.RequestException, OSError, ValueError, TypeError, KeyError,
            AttributeError, RuntimeError, IndexError, OverflowError)


def accepted(record):
    """Legacy production snapshots were two-market only."""
    flags = record["payload"].get("data_quality",{}).get("verified_markets", list(MARKETS))
    require(isinstance(flags,list) and flags and flags==[m for m in MARKETS if m in flags],
            "Invalid market coverage")
    return flags


def health(records, new_scan, attempted=False):
    records = [r for r in records if r["provenance"]=="prospective"]
    flags = accepted(records[-1])
    result = {}
    for market in MARKETS:
        old = next((r for r in reversed(records) if market in accepted(r)),None)
        status = ("current" if market in flags else "missing") if new_scan else (
            "failed" if attempted else ("retained" if market in flags else "missing"))
        result[market] = dict(status=status, last_success=old["frozen_at"] if old else None,
                              included=market in flags)
    return result


def checked_quotes(market, codes, frame, now):
    require(len(codes)==len(set(codes)) and len(codes)>0 and all(c.startswith(market+".") for c in codes),
            "Invalid regional directory")
    quality = frame.attrs["snapshot_quality"]
    require(quality["failed_batches"]==0 and quality["requested_count"]==len(codes) and
            quality["received_count"]==len(frame) and frame["code"].is_unique and
            set(frame["code"]) <= set(codes), "Incomplete quote batches")
    # At open, the previous completed close can still be the latest available
    # print. A single stale vendor feed must never mint a new prospect.
    last = last_completed(market, now)
    zone = ZoneInfo(ZONES[market])
    cal = exchange_calendar(market)
    local = now.astimezone(zone)
    today = int(local.strftime("%Y%m%d"))
    allowed = {last}
    if cal.is_session(str(today)) and cal.session_open(str(today)) <= now:
        allowed.add(today)

    def timely(value):
        try:
            stamp = datetime.fromisoformat(str(value).replace("/", "-"))
            stamp = stamp.replace(tzinfo=zone) if not stamp.tzinfo else stamp.astimezone(zone)
            return int(stamp.strftime("%Y%m%d")) in allowed and stamp<=now+timedelta(minutes=2)
        except (ValueError,TypeError,OverflowError):
            return False

    mask = frame["quote_time"].map(timely)
    fresh = frame.loc[mask].copy()
    require(len(fresh)>=len(codes)*.85 and len(ANCHORS[market]&set(fresh["code"]))>=2,
            "Insufficient timely quote coverage")
    return fresh


def regional_quotes(codes, *, seconds=180, getter=None):
    """Abort on the first failed batch. A regional outage cannot consume all retries."""
    deadline = time.monotonic()+seconds
    getter = getter or engine.fetch_tx_snapshots
    frames = []
    for i in range(0,len(codes),engine.TX_BATCH):
        if time.monotonic()>=deadline:
            raise TimeoutError("Regional quote budget reached")
        batch = codes[i:i+engine.TX_BATCH]
        part = getter(batch)
        q = part.attrs["snapshot_quality"]
        require(q["failed_batches"]==0 and q["requested_count"]==len(batch)
                and q["received_count"]==len(part) and set(part["code"])<=set(batch),
                "Regional batch failed")
        frames.append(part)
    joined = pd.concat(frames, ignore_index=True)
    joined.attrs["snapshot_quality"] = dict(requested_count=len(codes),received_count=len(joined),
                                            failed_batches=0)
    return joined


def collect(*, hk=hk_directory, us=lambda:us_directory(engine.fetch_us_universe),
            quotes=None, clock=lambda:datetime.now(timezone.utc)):
    quotes = quotes or regional_quotes
    directories, parts, sizes = {}, [], {}
    for m, source in zip(MARKETS,(hk,us)):
        stage = "directory"
        try:
            frame = source()
            codes = frame["code"].tolist()
            require(set(frame["market"])=={m} and frame.attrs["directory"], "Bad source")
            stage = "quotes"
            fresh = checked_quotes(m, codes, quotes(codes), clock())
        except PROBLEMS as exc:
            print(f"::warning::{m} {stage} unavailable ({type(exc).__name__}). No new {m} choices.")
            sizes[m.lower()+"_missing"] = stage
            continue
        directories[m] = frame
        fresh.attrs = {}
        parts.append(fresh)
        prefix = m.lower()+"_"
        sizes.update({prefix+"listing_count":len(frame), prefix+"quotes":len(fresh),
                      prefix+"listing_source":frame.attrs["directory"]})
        if "directory_time" in frame.attrs:
            sizes[prefix+"listing_as_of"] = frame.attrs["directory_time"]
        if "reference_date" in frame.attrs:
            sizes[prefix+"reference_date"] = frame.attrs["reference_date"] or "unknown"
    require(parts,"Neither market passed listing and quote checks")
    all_quotes = pd.concat(parts, ignore_index=True)
    active = list(directories)
    count = sum(len(t) for t in directories.values())
    all_quotes.attrs["snapshot_quality"] = dict(
        requested_count=count, received_count=len(all_quotes),
        coverage_pct=round(100*len(all_quotes)/count,2), failed_batches=0,
        verified_markets=active, **sizes)
    for m in MARKETS:
        if m not in directories:
            fields = ["code","market",*(NAMES if m=="US" else [])]
            directories[m]=pd.DataFrame(columns=fields)
    return directories, all_quotes


def run(archive=ARCHIVE_DIR, *, inputs=None, collect_fn=None):
    archive = Path(archive)
    directories, quotes = (collect_fn() if collect_fn else
                            collect(hk=lambda:resilient_directory(archive/"hk_master.json")))
    active = quotes.attrs["snapshot_quality"]["verified_markets"]
    print("Verified screening markets",active,quotes.attrs["snapshot_quality"],flush=True)
    wanted = set(quotes["code"])
    cleaned = []
    original = engine.clean

    def supply(codes):
        require(set(codes)==set().union(
            *(set(df["code"]) for df in directories.values())), "Listing changed after collection")
        return quotes.copy()

    def capture(df):
        frame = original(df)
        require(set(frame["market"])==set(active), "An active market has no tradable quotes")
        cleaned.append(frame[["code","name","market","turnover","last_price"]].copy())
        return frame

    archive.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=archive.parent,prefix=".screen-") as private:
        path = Path(private)
        temp_archive, output = path/"archive", path/"results.json"
        with patch.object(engine,"fetch_hk_universe",return_value=directories["HK"]), \
             patch.object(engine,"fetch_us_universe",return_value=directories["US"]), \
             patch.object(engine,"fetch_tx_snapshots",side_effect=supply), patch.object(engine,"clean",side_effect=capture):
            engine.main(site_only=True, include_history=False, archive_dir=temp_archive, output_path=output)
        record, = read_archives(temp_archive)
        require(accepted(record)==active and all(h["code"] in wanted
                for s in record["payload"]["strategies"] for h in s["hits"]), "Outside verified universe")
        verify_candidates(record,json.loads(output.read_text(encoding="utf-8-sig")))
        name = Path("snapshots")/(record["id"]+".json")
        dest = archive/name
        dest.parent.mkdir(exist_ok=True)
        require(not dest.exists(), "Existing prospect cannot be frozen again")
        if inputs:
            write_json(inputs, dict(source=record["id"],markets=active,
                                    rows=json.loads(cleaned[0].to_json(orient="records",double_precision=15))))
        (temp_archive/name).replace(dest)
    if os.environ.get("GITHUB_OUTPUT"):
        with Path(os.environ["GITHUB_OUTPUT"]).open("a",encoding="utf-8") as f:
            f.write("markets="+",".join(active)+"\n")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a",encoding="utf-8") as f:
            for m in MARKETS:
                message = f"通过核验，取得 {len(directories[m])} 个代码" if m in active else "本轮缺少可靠输入，只结算旧名单"
                print(f"{m} · {message}\n",file=f)
    return record
