"""Audit the currently published local snapshot against immutable full archives."""
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from screener.risk import session_open  # noqa: E402
from screener.tracking import ARCHIVE_DIR, instant, read_archives, write_json  # noqa: E402


DATA_DIR = ROOT / "portfolio-board/public/data"
REPORT_PATH = ROOT / "reports/tracking_delivery.json"


def require(condition, message):
    # CI must enforce these gates even under python -O.
    if not condition:
        raise ValueError(message)


def verify_candidates(record, current):
    require(current["archive_id"] == record["id"], "Latest prospective archive ID mismatch")
    require(record["complete_candidates"] is True, "Incomplete prospective candidates")
    strategies = record["payload"]["strategies"]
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
    return full


def verify_tracking(records, tracking):
    require(tracking["protocol"]["version"] == 2, "Tracking protocol version must be 2")
    by_id = {entry["id"]: entry for entry in records}
    index = tracking["archives"]
    require(len(index) == len(by_id) == len(records) and {a["id"] for a in index} == set(by_id),
            "Tracking archive index mismatch")
    for row in tracking["evaluations"]:
        key = row["snapshot_id"]
        require(key in by_id, f"Missing evaluation archive: {key}")
        if row["scheduled_entry_date"] is not None:
            opening = session_open(row["scheduled_entry_date"], row["market"])
            require(opening > instant(by_id[key]["frozen_at"]), f"{key}: entry open must be after freeze")
        baskets = row["baskets"]
        require("selected" in baskets, f"{key}: missing selected basket")
        if row["exit_date"] is None:
            require(all(b["complete"] is False for b in baskets.values()),
                    f"{key}: pending evaluation marked complete")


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
                   "calendar protocol and archive index agreement"],
    }


def main():
    result = verify_delivery(report_path=REPORT_PATH)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
