"""Offline regression for bounded display-only repairs. No external price provider."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import export_chart_history as charts
from scripts.verify_public_build import verify_candles


class ChartRotation(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = self.root = Path(folder.name)
        self.data = root / "data"
        self.prices = root / "archive" / "prices"
        self.attempts = root / "archive" / "chart_rotation" / "fetch_attempts.json"
        (self.data / "history").mkdir(parents=True)
        self.prices.mkdir(parents=True)
        self.codes = [f"US.T{i:03d}" for i in range(21)]
        self.track = self.data / "tracking.json"
        self.now = datetime(2026, 12, 31, 22, tzinfo=timezone.utc)
        self.bar = [20261230, 20, 23, 19, 21, 100]
        self.latest = [20261231, 21, 24, 20, 22, 200]
        self.track.write_text(json.dumps({"securities":dict.fromkeys(self.codes, {})}),encoding="utf-8")
        sleeper = patch.object(charts.time, "sleep")
        self.addCleanup(sleeper.stop)
        sleeper.start()

    def export(self, fetch, n=20):
        return charts.export(self.data, self.prices, as_of=self.now,
                             fetch_missing=True, max_fetch=n, fetcher=fetch)

    def history(self, codes):
        (self.data/"history"/"us.json").write_text(json.dumps({
            "stocks":[{"code":c,"bars":[self.bar]} for c in codes]
        }),encoding="utf-8")

    def study_fixture(self):
        from screener.factor_research import sealed
        folder = self.prices.parent / "long_study"
        public = self.data / "long_research.json"
        codes = self.codes[:10] + ["US.BKH"]
        eligible = [{"code": code, "name": code} for code in codes]
        sha = sealed(folder / "definition.json", {"members": {"US": eligible}})
        public.write_text(json.dumps({"definition_hash": sha}), encoding="utf-8")
        securities = {c: {"name": c} for c in codes}
        securities[codes[3]]["name"] = "Different issuer"
        self.track.write_text(json.dumps({"securities": securities, "settled_through": {"US": 20261231}}),
                              encoding="utf-8")
        days = sorted(day for day in charts.session_closes("US") if day <= 20261231)[-260:]
        bars = [[d, *self.bar[1:]] for d in days]
        (folder / "prices").mkdir()
        return folder, public, codes, bars

    def test_study_source_must_be_verified_contiguous_and_display_only(self):
        folder, _, codes, bars = self.study_fixture()
        self.history([codes[0]])
        def put(i, **data):
            (folder / "prices" / f"{codes[i]}.json").write_text(json.dumps(data), encoding="utf-8")
        put(0, single_source=True, bars=bars)
        put(1, bars=[], settlement_bars=bars)
        put(2, bars=bars)
        put(3, single_source=True, bars=bars)
        put(4, settlement_bars=bars[:10]+bars[11:])
        put(5, code=codes[0], settlement_bars=bars)
        put(6, settlement_bars=bars[:-1]+[[20261231, 20, 23, 19, 21, 0]])
        put(7, settlement_bars=bars[:5]+[[bars[5][0], 90, 92, 88, 91, 100]]+bars[6:])
        put(8, settlement_bars=bars[:-1]+[[20261231, 30, 23, 19, 21, 200]])
        (folder / "prices" / f"{codes[9]}.json").write_text("{", encoding="utf-8")
        put(10, single_source=True, bars=bars)
        frozen = {p: p.read_bytes() for p in self.root.rglob("*.json")}
        result = charts.export(self.data, self.prices, as_of=self.now)
        self.assertEqual(result["available"], 2)
        self.assertEqual(result["fetched"], 0)
        for c in codes[:2]:
            file = self.data / "candles" / f"{c}.json"
            verify_candles(file)
            self.assertEqual(json.loads(file.read_bytes())["bars"], bars)
        self.assertEqual(frozen, {p: p.read_bytes() for p in self.root.rglob("*.json") if p.parent.name != "candles"})

    def test_unbound_or_corrupt_study_is_skipped(self):
        folder, public, codes, bars = self.study_fixture()
        (folder / "prices" / f"{codes[0]}.json").write_text(json.dumps({"settlement_bars": bars}), encoding="utf-8")
        saved = public.read_bytes()
        public.write_text('{"definition_hash":"unrelated"}', encoding="utf-8")
        self.assertEqual(charts.export(self.data, self.prices, as_of=self.now)["available"], 0)
        public.write_bytes(saved)
        (folder / "definition.json").write_text("{}", encoding="utf-8")
        self.assertEqual(charts.export(self.data, self.prices, as_of=self.now)["available"], 0)

    def test_failures_rotate_even_at_the_same_timestamp_and_never_enter_settlement(self):
        before = self.track.read_bytes()
        seen = []
        self.export(seen.append)
        self.assertEqual(len(set(seen)),20)
        retry = []
        self.export(retry.append)
        self.assertEqual(len(set(retry)),20)
        self.assertEqual(set(seen+retry),set(self.codes))
        self.assertEqual(set(json.loads(self.attempts.read_bytes())),set(self.codes))
        self.assertEqual(self.track.read_bytes(),before)
        self.assertFalse(list(self.prices.iterdir()))
        self.assertFalse((self.prices.parent/"fetch_attempts.json").exists())
        for path in (self.data/"candles").glob("*.json"):
            verify_candles(path)
            self.assertEqual(json.loads(path.read_bytes())["status"],"unavailable")

    def test_fair_under_forward_overload_and_stale_background(self):
        active = self.codes[:20]
        gaps = ["HK.00700","HK.00388","HK.00941"]
        stale = self.codes[-1]
        names = list(self.codes)+gaps
        self.track.write_text(json.dumps({"securities":dict.fromkeys(names,{})}),encoding="utf-8")
        self.history([stale])
        period = {"state":"holding", "exit":20270108,
                  "portfolio":{"legs":[{"code":c} for c in active]}, "original":{"legs":[]}}
        report = {"through":20261231, "accounts":{"S20":{"periods":[period]}}}
        (self.data/"oversold_forward.json").write_text(json.dumps(report),encoding="utf-8")
        rounds = []
        with patch("builtins.print"):
            for _ in range(2):
                calls = []
                self.export(calls.append)
                self.assertEqual(len(calls),20)
                self.assertEqual(len(set(calls)),20)
                self.assertIn(calls[0],active)
                self.assertGreaterEqual(len(set(calls)&set(active)),16)
                self.assertIn(stale,calls)
                rounds.extend(calls)
                self.now += timedelta(days=1)
        self.assertEqual(set(rounds),set(names))

    def test_old_chart_can_advance_without_replacing_the_original_quote(self):
        self.history(self.codes)
        original = (self.data/"history"/"us.json").read_bytes()
        calls = []
        def fetch(code):
            calls.append(code)
            return [self.bar,self.latest]
        self.assertEqual(self.export(fetch,n=1)["fetched"],1)
        self.assertEqual(self.export(fetch,n=1)["fetched"],1)
        self.assertEqual(len(set(calls)),2)
        for code in calls:
            out = self.data/"candles"/(code+".json")
            verify_candles(out)
            self.assertEqual(json.loads(out.read_bytes())["as_of"],20261231)
        self.assertEqual((self.data/"history"/"us.json").read_bytes(),original)
        self.assertFalse(list(self.prices.iterdir()))

    def test_zero_budget_and_fallback_do_not_consume_a_turn(self):
        calls = []
        self.export(calls.append,n=0)
        charts.export(self.data,self.prices,as_of=self.now,fetcher=calls.append)
        self.assertEqual(calls,[])
        self.assertFalse(self.attempts.exists())

    def test_rotation_survives_restore_and_remains_private(self):
        from scripts.test_site_restore import RestoreTests
        trial = RestoreTests()
        trial.setUp()
        self.addCleanup(trial.doCleanups)
        seen = []
        self.export(seen.append)
        path = "chart_rotation/fetch_attempts.json"
        item = trial.bundle(1, {**trial.files, path:self.attempts.read_bytes()})
        with patch("builtins.print"):
            trial.recover([item])
        self.assertEqual((trial.destination/path).read_bytes(), self.attempts.read_bytes())
        self.assertFalse((trial.data/path).exists())
        retried = []
        charts.export(self.data, trial.destination/"prices", as_of=self.now,
                      fetch_missing=True, max_fetch=20, fetcher=retried.append)
        self.assertEqual(set(seen+retried),set(self.codes))

    def test_both_default_providers_use_a_deadline(self):
        self.track.write_text(json.dumps({"securities":{"HK.00700":{},"US.A":{}}}),encoding="utf-8")
        with patch("screener.history_fetch.hk_bars",return_value=None) as hk, \
                patch("screener.history_fetch.us_bars",return_value=None) as us:
            self.export(None)
        for feed in (hk,us):
            feed.assert_called_once()
            self.assertGreater(feed.call_args.kwargs["deadline"], 0)

    def test_offline_issuer_guard_is_name_bound_and_only_blocks_new_fetches(self):
        from scripts.site_events import EVENTS
        code = "US.ATKR"
        observed = []
        for name in (EVENTS[code][0], "A different issuer"):
            self.track.write_text(json.dumps({"securities":{code:{"name":name}}}),encoding="utf-8")
            self.history([code])
            calls = []
            self.export(calls.append)
            observed.append(calls)
            self.assertEqual(json.loads((self.data/"candles"/(code+".json")).read_bytes())["bars"],[self.bar])
        self.assertEqual(observed,[[],[code]])

    def test_timeout_and_provider_failure_rotate_only_actual_attempts(self):
        attempted = []
        def fail(code):
            attempted.append(code)
            raise TimeoutError()
        with patch.object(charts.time, "monotonic", side_effect=[100.,101.,299.]), patch("builtins.print"):
            result = self.export(fail)
        self.assertEqual(result["fetched"],0)
        self.assertEqual(len(attempted),1)
        self.assertEqual(list(json.loads(self.attempts.read_bytes())),attempted)
        calls = []
        self.export(calls.append,n=1)
        self.assertNotEqual(calls,attempted)

    def test_bad_attempts_do_not_poison_later_coverage(self):
        self.attempts.parent.mkdir()
        for bad in ("not json", '[]', '{"US.T000":"not a date","US.T001":42,"US.T002":"2099-01-01T00:00:00+00:00","US.EXTRA":"2026-01-01T00:00:00+00:00"}'):
            self.attempts.write_text(bad,encoding="utf-8")
            calls = []
            self.export(calls.append,n=1)
            self.assertEqual(list(json.loads(self.attempts.read_bytes())),calls)


if __name__ == "__main__":
    unittest.main()
