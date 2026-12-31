"""Rebuild the rolling history pool only after a complete regional snapshot is safe.

Input rows are a disposable, runner-local handoff, never an artifact or public data.
A slow history provider cannot erase a verified list or publish an empty pool.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from tempfile import TemporaryDirectory
import shutil

from scripts.site_atomic import write

import pandas as pd

from screener import history_fetch as history
from screener.tracking import ARCHIVE_DIR, read_archives
from screener.risk import completed_bars
from screener.research_validation import last_completed
from scripts.site_market import accepted
from scripts.site_source import fetch_single
from scripts.site_tracking import DATA, load
from scripts.verify_tracking_delivery import require


def fetch_pool(market, pool, *, seconds=300, workers=3, getter=None, clock=None):
    until = time.monotonic()+seconds
    clock = clock or (lambda:datetime.now(timezone.utc))
    observed = clock()
    expected = last_completed(market, observed)
    def download(pair):
        code,name = pair
        if time.monotonic() >= until:
            return None
        try:
            end = min(until, time.monotonic()+20)
            bars = (getter(code, deadline=end) if getter else
                    fetch_single(code, {}, end, now=observed, min_bars=history.MIN_BARS, latest=expected)) or []
            closed = completed_bars(bars,market,observed)
            if len(closed)>=history.MIN_BARS and closed[-1][0]==expected and closed[-1][5] > 0:
                return dict(code=code,name=name,bars=closed,single_source=True)
        except (ValueError,OSError,RuntimeError,IndexError,TypeError,KeyError):
            return None
        finally:
            time.sleep(history.SLEEP)
        return None

    stocks, failures = [], []
    with ThreadPoolExecutor(max_workers=workers) as group:
        for (code,_), item in zip(pool,group.map(download,pool)):
            if item:
                stocks.append(item)
            else:
                failures.append(dict(code=code,reason="未取得足够的收盘行情"))
    return dict(generated_at=clock().strftime("%Y-%m-%d %H:%M:%S"), market=market,
                bar_count=history.BAR_COUNT,pool_size_requested=len(pool),stock_count=len(stocks),
                survivorship_note="股票池按当日成交额选取，回测存在幸存者偏差，结果偏乐观",
                failures=failures[:50],stocks=stocks)


def publish_pool(payload, target, *, expected=None):
    market = payload["market"]
    previous = load(target) if target.exists() else {"stocks":[]}
    old = previous["stocks"]
    current = payload["stocks"]
    # Some genuine top-turnover names have fewer than 480 sessions of data.
    # Bound both relative losses and cumulative shrinkage across repeated outages.
    latest = max((s["bars"][-1][0] for s in current),default=0)
    timely = sum(s["bars"][-1][0]==latest for s in current)
    if (not current or (expected is not None and latest!=expected) or len(current)<max(.8*len(old),.70*payload["pool_size_requested"])
            or timely < .8*len(current) or (old and
            latest<max(s["bars"][-1][0] for s in old))):
        print(f"::warning::{market} incomplete history. Keeping the previously published pool.")
        return False
    print(market,"history",len(current),"/",payload["pool_size_requested"],flush=True)
    write(target,payload,root=target.parent.parent if target.parent.name=="history" else target.parent,
          compact=True)
    return True


def run(inputs, archive=ARCHIVE_DIR, data=DATA):
    batch = load(inputs)
    current = read_archives(archive)[-1]
    require(batch["source"]==current["id"] and batch["markets"]==accepted(current),
            "Mismatched market input")
    frame = pd.DataFrame(batch["rows"])
    require(frame["code"].is_unique and set(frame["market"])==set(batch["markets"])
            and all(row.code.startswith(row.market+".") for row in frame.itertuples()), "Malformed history inputs")
    refresh(frame,batch["markets"],data)


def refresh(frame, markets, data=DATA):
    for m in markets:
        pool = history.select_pool(frame, m)
        payload = fetch_pool(m,pool)
        publish_pool(payload,data/"history"/(m.lower()+".json"),expected=last_completed(m,datetime.now(timezone.utc)))


def restore_pools(data=DATA,archive=ARCHIVE_DIR):
    """Refresh only histories on operator request without rerunning stock selection."""
    from scripts.site_market import collect,engine,resilient_directory
    _,quotes = collect(hk=lambda:resilient_directory(archive/"hk_master.json"))
    active = quotes.attrs["snapshot_quality"]["verified_markets"]
    refresh(engine.clean(quotes),active,data)


def update_etf(data=DATA):
    """Read the prior ETF cache, but never let a timed-out provider write in public/."""
    from screener import etf_fetch
    out = data/"history"/"etf.json"
    if out.is_symlink() or out.parent.is_symlink():
        raise ValueError("Linked ETF target")
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=data.parent.parent if data.parent.name=="public" else data.parent,
                            prefix=".etf-refresh-") as work:
        candidate = Path(work)/"etf.json"
        if out.is_file():
            shutil.copyfile(out,candidate)
        etf_fetch.main(out_dir=work)
        panel = load(candidate)
        require(panel["bench_bars"] and len(panel["stocks"])==len(etf_fetch.ETF_POOL)
                and all(stock["bars"] for stock in panel["stocks"]), "Incomplete ETF series")
        candidate.replace(out)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs",type=Path,nargs="?")
    parser.add_argument("--etf",action="store_true")
    parser.add_argument("--refresh",action="store_true")
    args = parser.parse_args()
    if sum((args.etf,args.refresh,bool(args.inputs)))!=1:
        parser.error("Specify one history source")
    if args.etf:
        update_etf()
    elif args.refresh:
        restore_pools()
    else:
        run(args.inputs)
