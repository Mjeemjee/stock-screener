"""Audit the currently published local snapshot against immutable full archives."""
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import json
from operator import itemgetter
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from screener.common import finalize_results  # noqa: E402
from screener.risk import session_open  # noqa: E402
from screener.tracking import ARCHIVE_DIR, HORIZONS, instant, read_archives, summarize, write_json  # noqa: E402


DATA_DIR = ROOT / "portfolio-board/public/data"
REPORT_PATH = ROOT / "reports/tracking_delivery.json"
FREEZE_ANNOTATIONS = {"selection_rank", "selection_market_rank"}


def require(condition, message):
    # CI must enforce these gates even under python -O.
    if not condition:
        raise ValueError(message)


def verify_top50(archived, result):
    # finalize_results mutates both hits and meta. Keep the full archive for reporting.
    expected = finalize_results([deepcopy(archived)], limit=50)[0]["hits"]
    actual = result["hits"]
    key = archived["meta"]["id"]
    require([h["code"] for h in actual] == [h["code"] for h in expected],
            f"{key}: Top50 code order mismatch")
    for frozen, shown in zip(expected, actual):
        # freeze_snapshot adds these two ranks only to its private copy.
        for field in sorted(frozen.keys() | shown.keys()):
            if field in FREEZE_ANNOTATIONS and field not in shown:
                continue
            require(field in frozen and field in shown and
                    type(frozen[field]) is type(shown[field]) and frozen[field] == shown[field],
                    f"{key}: Top50 {frozen['code']} field mismatch: {field}")


def verify_candidates(record, current):
    require(current["archive_id"] == record["id"], "Latest prospective archive ID mismatch")
    require(record["complete_candidates"] is True, "Incomplete prospective candidates")
    original = record["payload"].get("data_quality",{})
    shown_quality = current.get("data_quality",{})
    require(original.get("verified_markets")==shown_quality.get("verified_markets") and
            ("verified_markets" in original)==("verified_markets" in shown_quality),
            "Regional coverage has changed")
    markets = original.get("verified_markets",["HK","US"])
    require(markets in (["HK"],["US"],["HK","US"]), "Bad regional coverage")
    strategies = record["payload"]["strategies"]
    require(all(h["code"].split(".")[0] in markets for s in strategies for h in s["hits"]),
            "Candidate outside verified market")
    full = {s["meta"]["id"]: s for s in strategies}
    public = current["strategies"]
    require(len(full) == len(strategies) == len(public) and
            set(full) == {s["meta"]["id"] for s in public}, "Missing or duplicate strategy ID")
    for result in public:
        meta = result["meta"]
        key = meta["id"]
        archived = [h["code"] for h in full[key]["hits"]]
        shown = [h["code"] for h in result["hits"]]
        require(len(archived) == meta["hit_count"], f"{key}: hit_count mismatch")
        require(len(shown) == meta["displayed_count"], f"{key}: displayed_count mismatch")
        require(len(shown) == min(50, len(archived)), f"{key}: invalid Top50 size")
        require(len(set(shown)) == len(shown), f"{key}: duplicate displayed code")
        require(set(shown) <= set(archived), f"{key}: displayed codes outside archive")
        require({c.split(".")[0] for c in shown} == {c.split(".")[0] for c in archived},
                f"{key}: market coverage mismatch")
        verify_top50(full[key], result)
    return full


def expected_evaluation_keys(records):
    # evaluate_record includes historical imports, but skips empty strategy/market pairs.
    expected = set()
    for record in records:
        for strategy in record["payload"]["strategies"]:
            markets = {h["code"].split(".", 1)[0] for h in strategy["hits"]
                       if h["code"].startswith(("US.", "HK."))}
            for market in markets:
                for horizon in HORIZONS:
                    expected.add((record["id"], strategy["meta"]["id"], market, horizon))
    return expected


def verify_summary(records, rows, summary):
    # Production aggregation uses the first freeze per scheduled opening and
    # strategy version, excluding historical imports and unpaired returns.
    group_key = itemgetter("strategy_id", "market", "horizon", "strategy_version")
    expected = {group_key(g): g for g in summarize(rows, records)}
    seen = set()
    for group in summary:
        key = group_key(group)
        require(key not in seen, f"Duplicate summary group: {key}")
        require(key in expected, f"Unexpected summary group: {key}")
        seen.add(key)
        for field, value in expected[key].items():
            require(field in group and type(group[field]) is type(value) and group[field] == value,
                    f"Tracking summary {field} mismatch: {key}")
    missing = expected.keys() - seen
    if missing:
        raise ValueError(f"Missing summary group: {min(missing)}")


def verify_tracking(records, tracking):
    require(tracking["protocol"]["version"] == 2, "Tracking protocol version must be 2")
    # Derive coverage from the producer even if the delivery drops a whole horizon.
    require(Counter(tracking["protocol"]["horizons"]) == Counter(HORIZONS),
            "Tracking protocol horizons mismatch")
    by_id = {entry["id"]: entry for entry in records}
    index = tracking["archives"]
    require(len(index) == len(by_id) == len(records) and {a["id"] for a in index} == set(by_id),
            "Tracking archive index mismatch")
    expected = expected_evaluation_keys(records)
    seen = set()
    for row in tracking["evaluations"]:
        key = row["snapshot_id"]
        require(key in by_id, f"Missing evaluation archive: {key}")
        evaluation = (key, row["strategy_id"], row["market"], row["horizon"])
        require(evaluation not in seen, f"Duplicate evaluation key: {evaluation}")
        require(evaluation in expected, f"Orphan evaluation key: {evaluation}")
        seen.add(evaluation)
        require(row["strategy_version"] == by_id[key]["strategy_version"],
                f"{key}: evaluation strategy_version mismatch")
        require(row["prospective"] is (by_id[key]["provenance"] == "prospective"),
                f"{key}: evaluation provenance mismatch")
        if row["scheduled_entry_date"] is not None:
            opening = session_open(row["scheduled_entry_date"], row["market"])
            require(opening > instant(by_id[key]["frozen_at"]), f"{key}: entry open must be after freeze")
        baskets = row["baskets"]
        require("selected" in baskets, f"{key}: missing selected basket")
        if row["exit_date"] is None:
            require(all(b["complete"] is False for b in baskets.values()),
                    f"{key}: pending evaluation marked complete")
    missing = expected - seen
    if missing:
        raise ValueError(f"Missing evaluation key: {min(missing)} ({len(missing)} missing)")
    verify_summary(records, tracking["evaluations"], tracking["summary"])
    if "event_gaps" in tracking.get("history_refresh",{}):
        from scripts.site_events import event_gaps, issuer_rules
        require(tracking["history_refresh"]["event_gaps"]==event_gaps(tracking["evaluations"],issuer_rules(records)),
                "Issuer explanation differs from the frozen listing")


def verify_delivery(data_dir=DATA_DIR, archive_dir=ARCHIVE_DIR, report_path=None):
    """Return the audit without writing anything unless a report path is supplied."""
    try:
        records = read_archives(archive_dir)
        prospective = [r for r in records if r["provenance"] == "prospective"]
        require(prospective, "No prospective archive exists")
        record = prospective[-1]
        current = json.loads((Path(data_dir) / "screener_results.json").read_text(encoding="utf-8-sig"))
        tracking = json.loads((Path(data_dir) / "tracking.json").read_text(encoding="utf-8-sig"))
        full = verify_candidates(record, current)
        verify_tracking(records, tracking)
        result = delivery_report(records, record, full, current, tracking)
    except FileNotFoundError as exc:
        raise ValueError(f"Missing delivery file: {Path(exc.filename).name}") from exc
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"Missing or malformed delivery field: {exc}") from exc
    if report_path is not None:
        write_json(report_path, result)
    return result


def delivery_report(records, record, full, current, tracking):
    return {
        "verified_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "status": "PASS",
        "archive_count": len(records), "provenance": dict(Counter(entry["provenance"] for entry in records)),
        "latest_snapshot": record["id"], "frozen_at": record["frozen_at"],
        "candidate_count": sum(len(entry["hits"]) for entry in full.values()),
        "displayed_count": sum(len(entry["hits"]) for entry in current["strategies"]),
        "per_strategy": {key: {"candidates": len(value["hits"]),
                               "markets": dict(Counter(hit["code"].split(".")[0] for hit in value["hits"]))}
                         for key, value in full.items()},
        "tracking_rows": len(tracking["evaluations"]),
        "matured_pairs": sum(row["matured_pairs"] for row in tracking["summary"]),
        "calendar": tracking["protocol"]["calendar"],
        "checks": ["archive hashes and ranking annotations", "full-before-display candidates",
                   "per-market display coverage", "entry strictly after freeze", "pending not matured",
                   "calendar protocol and archive index agreement",
                   "complete unique evaluation keys and recomputed summary by strategy version",
                   "Top50 reconstructed from archive: code order and public hit fields"],
    }


def main():
    result = verify_delivery(report_path=REPORT_PATH)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
