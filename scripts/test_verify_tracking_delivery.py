"""Offline delivery checks using real frozen archives and exchange calendars."""
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from screener.common import finalize_results
from screener.tracking import HORIZONS, evaluate_record, freeze_snapshot, read_archives, summarize, write_json
from scripts.verify_tracking_delivery import verify_delivery


def strategy(key, us=0, hk=0):
    hits = [{"code": f"{market}.{n:05d}", "original_market_rank": n, "name": f"Stock {n}",
             "last_price": 10 + n, "factor_score": 1 / n}
            for market, count in (("US", us), ("HK", hk)) for n in range(1, count + 1)]
    return {"meta": {"id": key, "name": key, "hit_count": len(hits)}, "hits": hits}


class TrackingDeliveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.archive = self.root / "archive"
        self.report = self.root / "reports/delivery.json"
        self.freeze([strategy("mixed", 55, 5), strategy("single", 0, 3), strategy("watch")])

    def freeze(self, strategies, *, prospective=True, hour=11):
        payload = {"generated_at": "2026-10-20T10:00:00Z", "strategies": strategies}
        frozen = datetime(2026, 10, 20, hour, tzinfo=timezone.utc)
        record = freeze_snapshot(payload, self.archive, prospective=prospective, frozen_at=frozen)
        if prospective:
            self.snapshot = self.archive / "snapshots" / (record["id"] + ".json")
            self.public = {"archive_id": record["id"], "strategies": finalize_results(deepcopy(strategies))}
        records = read_archives(self.archive)
        rows = [row for r in records for row in evaluate_record(r, {}, {}, as_of=frozen)]
        self.row = rows[0] if rows else None
        self.tracking = {"protocol": {"version": 2, "calendar": "XNYS / XHKG", "horizons": HORIZONS},
                         "archives": [{"id": r["id"]} for r in records], "evaluations": rows,
                         "summary": summarize(rows, records)}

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
        self.assertTrue(any("Top50" in check for check in result["checks"]))
        self.assertTrue(any("evaluation" in check and "summary" in check for check in result["checks"]))
        saved = self.report.read_text(encoding="utf-8")
        self.assertEqual(json.loads(saved), result)
        self.assertNotIn(self.root.name, saved)

    def test_zero_hits_need_no_market_or_evaluation(self):
        self.snapshot.unlink()
        self.freeze([strategy("watch")])
        self.assertEqual(self.verify()["per_strategy"]["watch"], {"candidates": 0, "markets": {}})
        self.assertFalse(self.report.exists())

    def test_empty_strategy_alongside_truncated_single_market(self):
        self.snapshot.unlink()
        self.freeze([strategy("watch"), strategy("us", us=51)])
        result = self.verify()
        self.assertEqual((result["displayed_count"], result["tracking_rows"]), (50, len(HORIZONS)))

    def test_market_rank_26_cannot_replace_25(self):
        self.snapshot.unlink()
        self.freeze([strategy("balanced", 26, 26)])
        hits = self.public["strategies"][0]["hits"]
        self.assertEqual(hits[48]["code"], "US.00025")
        hits[48] = strategy("balanced", 26)["hits"][25]
        with self.assertRaisesRegex(ValueError, "Top50 code order"):
            self.verify()

    def test_same_market_swap(self):
        hits = self.public["strategies"][0]["hits"]
        hits[0], hits[2] = hits[2], hits[0]
        with self.assertRaisesRegex(ValueError, "Top50 code order"):
            self.verify()

    def test_changed_display_price(self):
        self.public["strategies"][0]["hits"][-1]["last_price"] = 0
        with self.assertRaisesRegex(ValueError, "Top50.*last_price"):
            self.verify()

    def test_changed_display_metrics_and_name(self):
        hit = self.public["strategies"][0]["hits"][0]
        for field, value in (("factor_score", 0), ("original_market_rank", 7), ("name", "other")):
            original = hit[field]
            hit[field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, f"Top50.*{field}"):
                self.verify()
            hit[field] = original

    def test_deleted_display_field(self):
        del self.public["strategies"][0]["hits"][0]["factor_score"]
        with self.assertRaisesRegex(ValueError, "Top50.*factor_score"):
            self.verify()

    def test_freeze_annotation_if_public_must_match(self):
        hit = self.public["strategies"][0]["hits"][0]
        hit["selection_rank"] = 1
        self.assertEqual(self.verify()["status"], "PASS")
        hit["selection_rank"] = 2
        with self.assertRaisesRegex(ValueError, "Top50.*selection_rank"):
            self.verify()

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

    def test_missing_single_evaluation(self):
        self.tracking["evaluations"].pop()
        with self.assertRaisesRegex(ValueError, "Missing evaluation key"):
            self.verify()

    def test_duplicate_evaluation_key(self):
        self.tracking["evaluations"].append(deepcopy(self.row))
        with self.assertRaisesRegex(ValueError, "Duplicate evaluation key"):
            self.verify()

    def test_orphan_evaluation_on_empty_strategy(self):
        self.tracking["evaluations"].append(dict(self.row, strategy_id="watch"))
        with self.assertRaisesRegex(ValueError, "Orphan evaluation key"):
            self.verify()

    def test_missing_horizon_even_if_protocol_and_summary_also_trimmed(self):
        self.tracking["protocol"]["horizons"] = HORIZONS[:-1]
        for field in ("evaluations", "summary"):
            self.tracking[field] = [r for r in self.tracking[field] if r["horizon"] != HORIZONS[-1]]
        with self.assertRaisesRegex(ValueError, "horizons"):
            self.verify()

    def test_historical_import_requires_rows_but_no_summary(self):
        self.freeze([strategy("old", 1)], prospective=False, hour=13)
        self.assertEqual(len(self.tracking["summary"]), 9)
        self.assertEqual(self.verify()["tracking_rows"], 12)
        removed = self.tracking["evaluations"].pop()
        self.assertFalse(removed["prospective"])
        with self.assertRaisesRegex(ValueError, "Missing evaluation key"):
            self.verify()

    def test_same_open_coalesces_within_version_only(self):
        self.freeze([strategy("mixed", 1)], hour=12)
        self.assertEqual(self.verify()["tracking_rows"], 12)
        self.assertEqual(len(self.tracking["summary"]), 9)
        self.assertTrue(all(g["cohorts"] == 1 for g in self.tracking["summary"]))
        with patch("screener.tracking.strategy_version", return_value="other"):
            self.freeze([strategy("mixed", 1)], hour=13)
        self.tracking["summary"].reverse()
        self.assertEqual(len(self.tracking["summary"]), 12)
        self.assertEqual(self.verify()["tracking_rows"], 15)

    def test_forged_evaluation_version_even_with_matching_summary(self):
        self.row["strategy_version"] = self.tracking["summary"][0]["strategy_version"] = "other"
        with self.assertRaisesRegex(ValueError, "strategy_version"):
            self.verify()

    def test_forged_evaluation_provenance(self):
        self.row["prospective"] = False
        with self.assertRaisesRegex(ValueError, "evaluation provenance"):
            self.verify()

    def test_wrong_summary_cohorts(self):
        self.tracking["summary"][0]["cohorts"] += 1
        with self.assertRaisesRegex(ValueError, "summary.*cohorts"):
            self.verify()

    def test_wrong_summary_matured_pairs(self):
        self.tracking["summary"][0]["matured_pairs"] = 1
        with self.assertRaisesRegex(ValueError, "summary.*matured_pairs"):
            self.verify()

    def test_missing_summary_group(self):
        self.tracking["summary"].pop()
        with self.assertRaisesRegex(ValueError, "Missing summary group"):
            self.verify()

    def test_extra_summary_group(self):
        self.tracking["summary"].append(dict(self.tracking["summary"][0], strategy_version="other"))
        with self.assertRaisesRegex(ValueError, "Unexpected summary group"):
            self.verify()

    def test_duplicate_summary_group(self):
        self.tracking["summary"].append(deepcopy(self.tracking["summary"][0]))
        with self.assertRaisesRegex(ValueError, "Duplicate summary group"):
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
