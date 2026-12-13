from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import audit_history_hygiene as hygiene


def bars(*prices):
    return [[20260101 + i, p, p, p, p, 100] for i, p in enumerate(prices)]


class HistoryHygieneTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.history = self.root / "private_user"
        self.history.mkdir()
        self.write("hk", {"stocks": [{"code": "HK.01211", "bars": bars(396.6, 132.4)},
                                     {"code": "HK.01196", "bars": bars(2.608, 10.85, 3.085)}]})
        self.write("us", {"stocks": [{"code": "US.JBDI", "bars": bars(52.9) + [
            [20260102, 54.02, 78.82, 3.78, 4.26, 9913350]]}]})
        self.write("index", {"indexes": {"SPX": {"bars": bars(90, 91)}}})

    def write(self, market, payload):
        (self.history / (market + ".json")).write_text(json.dumps(payload), encoding="utf-8")

    def test_separate_events_and_input_hashes(self):
        result = hygiene.audit(self.history)
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["summary"]["split_codes"], ["HK.01211"])
        self.assertEqual(result["summary"]["split_jumps"], 1)
        self.assertEqual([r["date"] for r in result["single_day_spikes"]], [20260102])
        self.assertEqual([r["code"] for r in result["intraday_moves"]], ["US.JBDI"])
        self.assertEqual(result["sha256"], {p.name: sha256(p.read_bytes()).hexdigest()
                                            for p in self.history.glob("*.json")})

    def test_invalid_rows_break_continuity_and_never_leak_free_text(self):
        bad = bars(100, 20, 0, 4, 2, 1, 3)
        bad[1][0] = 20260230
        bad[3][2] = 1
        bad[4][5] = -1
        bad[5][4] = float("inf")
        bad.extend([bad[-1], [1], ["private_user"] * 6])
        self.write("hk", {"stocks": [{"code": str(self.history), "bars": bad}]})
        result = hygiene.audit(self.history)
        self.assertEqual([v["reason"] for v in result["violations"]],
                         ["symbol", "date", "price", "ohlc", "volume", "price", "date_order", "row_shape", "date"])
        self.assertFalse(result["split_jumps"])
        self.assertNotIn("private_user", json.dumps(result, allow_nan=False) + hygiene.render_report(result))

    def test_long_study_caches_are_optional_and_skip_attempt_metadata(self):
        prices = self.root / "long_study/prices"
        prices.mkdir(parents=True)
        (prices / "_fetch_attempts.json").write_text("{}", encoding="utf-8")
        path = prices / "US.TEST.json"
        path.write_text(json.dumps({"bars": bars(10, 100)}), encoding="utf-8")
        result = hygiene.audit(self.history, prices.parent)
        self.assertEqual(result, hygiene.audit(self.history, prices))
        self.assertEqual(result["summary"]["split_symbols"], 2)
        self.assertEqual(len(result["sha256"]), 4)
        self.assertEqual(result["sha256"]["long_study/prices/US.TEST.json"], sha256(path.read_bytes()).hexdigest())

    def test_incomplete_and_unavailable_history(self):
        self.assertEqual(hygiene.audit(self.root)["status"], "unavailable")
        (self.history / "us.json").write_text("{", encoding="utf-8")
        result = hygiene.audit(self.history)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["input_errors"], {"us.json": "invalid"})

    def test_offline_replay_is_byte_identical_and_read_only(self):
        before = {p: p.read_bytes() for p in self.history.iterdir()}
        outputs = []
        with patch("socket.socket.connect", side_effect=AssertionError("network")):
            for name in ("first", "second"):
                out = self.root / name
                self.assertEqual(hygiene.main(["--history-dir", str(self.history), "--out-dir", str(out)]), 0)
                outputs.append({p.name: p.read_bytes() for p in out.iterdir()})
        self.assertEqual(before, {p: p.read_bytes() for p in self.history.iterdir()})
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(set(outputs[0]), {"M17-HISTORY-HYGIENE.md", "history_hygiene.json"})
        for content in outputs[0].values():
            self.assertNotIn(b"private_user", content)
            self.assertNotIn(str(self.root).encode(), content)

    @unittest.skipUnless((hygiene.DEFAULT_HISTORY / "hk.json").is_file(), "local snapshots absent")
    def test_known_snapshot_regression(self):
        result = hygiene.audit()
        if result["sha256"].get("hk.json") != "f091736c7332e64f7802a85bc0cc822b4b48db40a42b10d4c4843c958553eca4":
            self.skipTest("market snapshot has been refreshed")
        self.assertEqual({(e["code"], e["date"]) for e in result["split_jumps"] if e["source"] == "hk.json"},
                         {("HK.00788", 20250220), ("HK.01211", 20250610),
                          ("HK.03939", 20251125), ("HK.01196", 20260914)})
        self.assertNotIn("HK.02498", result["summary"]["split_codes"])
        if result["sha256"].get("us.json") == "269aa5cf9bbd4a51fa8940b3e806b52297d41953bc3a3e15e670ce279a715b7b":
            self.assertNotIn("US.JBDI", result["summary"]["split_codes"])
            self.assertTrue({"US.JBDI", "HK.02498"} <= {e["code"] for e in result["intraday_moves"]})


if __name__ == "__main__":
    unittest.main()
