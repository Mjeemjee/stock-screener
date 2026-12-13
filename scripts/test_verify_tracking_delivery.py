"""Offline delivery checks using real frozen archives and exchange calendars."""
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest

from screener.common import finalize_results
from screener.tracking import freeze_snapshot, write_json
from scripts.verify_tracking_delivery import verify_delivery


def strategy(key, us=0, hk=0):
    hits = [{"code": f"{market}.{n:05d}", "original_market_rank": n}
            for market, count in (("US", us), ("HK", hk)) for n in range(1, count + 1)]
    return {"meta": {"id": key, "hit_count": len(hits)}, "hits": hits}


class TrackingDeliveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.archive = self.root / "archive"
        self.report = self.root / "reports/delivery.json"
        self.freeze([strategy("mixed", 55, 5), strategy("single", 0, 3), strategy("watch")])

    def freeze(self, strategies):
        payload = {"generated_at": "2026-10-20T10:00:00Z", "strategies": strategies}
        record = freeze_snapshot(payload, self.archive, frozen_at=datetime(2026, 10, 20, 12, tzinfo=timezone.utc))
        self.snapshot = self.archive / "snapshots" / (record["id"] + ".json")
        self.public = {"archive_id": record["id"], "strategies": finalize_results(deepcopy(strategies))}
        self.row = {"scheduled_entry_date": 20261020, "market": "US", "snapshot_id": record["id"],
                    "exit_date": None, "baskets": {"selected": {"complete": False}}}
        self.tracking = {"protocol": {"version": 2, "calendar": "XNYS / XHKG"},
                         "archives": [{"id": record["id"]}], "evaluations": [self.row],
                         "summary": [{"matured_pairs": 0}]}

    def verify(self, report=None):
        write_json(self.root / "screener_results.json", self.public)
        write_json(self.root / "tracking.json", self.tracking)
        return verify_delivery(self.root, self.archive, report)

    def test_multiple_strategies_top50_and_report_privacy(self):
        result = self.verify(self.report)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["candidate_count"], 63)
        self.assertEqual(result["displayed_count"], 53)
        self.assertEqual(result["per_strategy"]["mixed"]["markets"], {"US": 55, "HK": 5})
        saved = self.report.read_text(encoding="utf-8")
        self.assertEqual(json.loads(saved), result)
        self.assertNotIn(self.root.name, saved)

    def test_zero_hits_need_no_market_or_evaluation(self):
        self.snapshot.unlink()
        self.freeze([strategy("watch")])
        self.tracking.update(evaluations=[], summary=[])
        self.assertEqual(self.verify()["per_strategy"]["watch"], {"candidates": 0, "markets": {}})
        self.assertFalse(self.report.exists())

    def test_missing_archive(self):
        self.snapshot.unlink()
        with self.assertRaisesRegex(ValueError, "No prospective"):
            self.verify()

    def test_missing_public_file(self):
        with self.assertRaisesRegex(ValueError, "screener_results.json"):
            verify_delivery(self.root, self.archive)

    def test_missing_strategy_including_empty_watch(self):
        self.public["strategies"].pop()
        with self.assertRaisesRegex(ValueError, "strategy ID"):
            self.verify()

    def test_archive_id_mismatch(self):
        self.public["archive_id"] = "unknown"
        with self.assertRaisesRegex(ValueError, "archive ID"):
            self.verify()

    def test_incomplete_candidates(self):
        record = json.loads(self.snapshot.read_text(encoding="utf-8"))
        record["complete_candidates"] = False
        write_json(self.snapshot, record)
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.verify()

    def test_archive_hash_mismatch(self):
        record = json.loads(self.snapshot.read_text(encoding="utf-8"))
        record["payload"]["generated_at"] = "tampered"
        write_json(self.snapshot, record)
        with self.assertRaisesRegex(ValueError, "integrity mismatch"):
            self.verify()

    def test_missing_market_even_if_subset(self):
        self.public["strategies"][0]["hits"] = strategy("mixed", 50)["hits"]
        with self.assertRaisesRegex(ValueError, "market coverage"):
            self.verify()

    def test_outside_subset_even_if_both_markets_present(self):
        self.public["strategies"][0]["hits"][0]["code"] = "US.EXTRA"
        with self.assertRaisesRegex(ValueError, "outside archive"):
            self.verify()

    def test_duplicate_display(self):
        hits = self.public["strategies"][0]["hits"]
        hits[2] = hits[0]
        with self.assertRaisesRegex(ValueError, "duplicate displayed"):
            self.verify()

    def test_candidate_and_display_counts(self):
        meta = self.public["strategies"][0]["meta"]
        for field in ("hit_count", "displayed_count"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                meta[field] += 1
                self.verify()
            meta[field] -= 1

    def test_top50_overflow(self):
        item = self.public["strategies"][0]
        item["hits"].append({"code": "US.00051"})
        item["meta"]["displayed_count"] = 51
        with self.assertRaisesRegex(ValueError, "Top50"):
            self.verify()

    def test_tracking_archive_index_checks_ids(self):
        self.tracking["archives"][0]["id"] = "unknown"
        with self.assertRaisesRegex(ValueError, "index mismatch"):
            self.verify()

    def test_missing_snapshot_even_before_entry(self):
        self.row.update(snapshot_id="unknown", scheduled_entry_date=None)
        with self.assertRaisesRegex(ValueError, "Missing evaluation archive"):
            self.verify()

    def test_frozen_at_or_after_market_open(self):
        record = json.loads(self.snapshot.read_text(encoding="utf-8"))
        for minute in (30, 31):
            record["frozen_at"] = f"2026-10-20T13:{minute}:00Z"
            write_json(self.snapshot, record)
            with self.subTest(minute=minute), self.assertRaisesRegex(ValueError, "after freeze"):
                self.verify()

    def test_pending_cannot_be_complete(self):
        for mode in ("original", "selected"):
            self.row["baskets"][mode] = {"complete": True}
            with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, "pending"):
                self.verify()
            self.row["baskets"][mode]["complete"] = False

    def test_required_frozen_at(self):
        record = json.loads(self.snapshot.read_text(encoding="utf-8"))
        del record["frozen_at"]
        write_json(self.snapshot, record)
        with self.assertRaisesRegex(ValueError, "frozen_at"):
            self.verify()

    def test_missing_selected_basket(self):
        self.row["baskets"] = {}
        with self.assertRaisesRegex(ValueError, "missing selected basket"):
            self.verify()

    def test_protocol_version(self):
        self.tracking["protocol"]["version"] = 1
        with self.assertRaisesRegex(ValueError, "protocol version"):
            self.verify(self.report)
        self.assertFalse(self.report.exists())


if __name__ == "__main__":
    unittest.main()
