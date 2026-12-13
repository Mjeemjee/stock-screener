"""Probe US fundamentals and the cloud watch strategy using public quotes."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

import pandas as pd

from screener.cloud_engine import fetch_tx_snapshots, fetch_us_universe
from screener.common import clean, run_strategies
from screener.free_us_fundamentals import cloud_strategy, enrich


def main(output):
    target = Path(output).resolve()
    if not target.is_relative_to(ROOT / "reports") or target.suffix != ".json":
        raise ValueError("Probe output must be a .json file inside the project reports directory")
    universe = fetch_us_universe()
    codes = universe["code"].tolist()
    try:
        quotes = fetch_tx_snapshots(codes)
    except RuntimeError:
        quotes = pd.DataFrame(columns=["code"])
    fields = [field for field in ("lastsale", "marketCap", "asOf") if field in universe]
    if fields:
        quotes = quotes.merge(universe[["code", *fields]].drop_duplicates("code"), on="code", how="left")
    enriched, summary = enrich(quotes, codes)
    result = run_strategies(clean(enriched), [cloud_strategy(summary)])[0]
    requested = summary["requested_count"]
    coverage = {
        name.replace("_count", "_pct"): round(100 * summary[name] / requested, 2) if requested else 0.0
        for name in ("matched_count", "verified_count", "dividend_available_count")
    }
    coverage["candidate_verified_pct"] = summary["candidate_verified_pct"]
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scope": "standalone_source_probe_no_tracking_or_publication",
        "universe_count": len(universe),
        "us_fundamentals": summary,
        "coverage": coverage,
        "strategy": result,
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"output": str(target), "source_status": summary["status"],
                      "strategy_status": result["meta"]["execution_status"], **coverage,
                      "candidate_count": summary["candidate_count"],
                      "failure_reason_counts": summary["failure_reason_counts"],
                      "hits": result["meta"]["hit_count"]}, ensure_ascii=False))
    return 0 if result["meta"]["execution_status"] == "ok" else 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="JSON report path inside reports/")
    raise SystemExit(main(parser.parse_args().output))
