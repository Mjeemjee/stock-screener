from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from screener.tests.test_tracking import fixture, history
from screener.tracking import freeze_snapshot, update_tracking, write_json, read_archives
from scripts import site_tracking as site


class WebsiteSettlement(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.seed = root / "seed"
        self.old = root / "published"
        self.data = root / "data"
        self.archive = root / "archive"
        moment = datetime(2026, 10, 1, 12, 10, tzinfo=timezone.utc)
        freeze_snapshot(fixture(), self.seed, frozen_at=moment)
        write_json(self.old / "history/index.json", {"indexes": {"SPX": {"bars": history()}}})
        update_tracking(self.seed, self.old / "history", self.old / "tracking.json", as_of=moment)
        for name in site.REPORTS:
            write_json(self.old / name, {"sentinel": name})
        write_json(self.seed / "research/dormant.json", {"frozen": 1})
        site.restore(self.seed, self.archive, self.old, self.data)
        self.now = datetime(2026, 10, 12, 20, tzinfo=timezone.utc)

    def settle(self, fetch, **kwargs):
        with patch.object(site, "update_indexes"), \
                patch("screener.research_lab.prepare", side_effect=AssertionError), \
                patch("screener.research_lab.update_lab", side_effect=AssertionError):
            return site.settle(self.archive, self.old, self.data, now=self.now, fetch=fetch, **kwargs)

    def test_indexes_recover_missing_research_sessions_without_official_baskets(self):
        def obs(entry, end=20261009, **changes):
            return {**dict(trial_id="t",entry_date=entry,exit_date=end,benchmark_pct=None),**changes}
        report = dict(programs=[dict(id="t",market="US")],
                      observations=[obs(20261005),obs(20261006,20261013),obs(20261007,benchmark_pct=0)])
        write_json(self.old/"research.json",report)
        write_json(self.old/"lab.json",dict(trials=[dict(id="t",market="HK")],
                                            observations=[obs(20261006),obs(20261004)]))
        write_json(self.old/"long_research.json",dict(cohorts=[obs(20261007,market="HK")]))
        write_json(self.old/"evolution.json",dict(markets=dict(US=dict(
            decisions=[dict(id="settled",entry=20261006,exit=20261008),
                       dict(id="due",entry=20261007,exit=20261008)],
            results={"settled":{}}))))
        self.assertEqual(site.study_index_dates(self.old,self.now),
                         {"US":{20261005,20261007,20261008,20261009},"HK":{20261006,20261007,20261009}})
        (self.old/"research.json").write_text("{",encoding="utf8")
        self.assertEqual(site.study_index_dates(self.old,self.now)["US"],{20261007,20261008})

    def test_timeout_retains_the_unattempted_queue_for_next_run(self):
        def fail(*a,**kw):
            self.fail("Expired download should not start")
        needs = {"US.A": {20261001:False}, "US.B": {20261002:False}}
        before = self.archive/"fetch_attempts.json"
        prior = site.load(before) if before.exists() else {}
        self.assertEqual(site.refresh(needs,{},self.archive,datetime.now(timezone.utc),fail,2,seconds=0),[])
        self.assertEqual(site.load(before),prior)

    def test_exact_open_and_repeated_run_without_research(self):
        def download(code, **kw):
            self.assertEqual(kw["required"], {20261001: False, 20261008: True})
            return history()
        first = self.settle(download)
        self.assertEqual(first["history_refresh"]["fetched"], 2)
        self.assertAlmostEqual(first["evaluations"][0]["baskets"]["selected"]["return_pct"],
                               100*(1.05*.9985/1.0015-1), places=5)
        self.assertIsNone(first["evaluations"][1]["exit_date"])
        self.assertEqual(len(read_archives(self.archive)), 1)
        self.assertEqual(site.load(self.archive / "research/dormant.json"), {"frozen": 1})
        again = self.settle(lambda *a, **kw: self.fail("Already paid"))
        self.assertEqual(first["evaluations"], again["evaluations"])
        self.assertEqual(again["history_refresh"]["needed"], 0)
        revised = deepcopy(first["evaluations"])
        revised[0]["baskets"]["selected"]["holdings"][0]["return_pct"] = 999
        self.assertEqual(site.fixed_results(revised, first), first["evaluations"])

    def test_missing_or_wrong_price_never_reweights(self):
        for result in (None, [bar for bar in history() if bar[0] != 20261008]):
            out = self.settle(lambda code, **kw: history() if code == "US.B" else result)
            basket = out["evaluations"][0]["baskets"]["selected"]
            self.assertEqual(basket["known_count"], 1)
            self.assertIsNone(basket["return_pct"])
            self.assertEqual(out["history_refresh"]["failed"], ["US.A"])

    def test_existing_lost_snapshot_stops_restore(self):
        bad = site.load(self.old / "tracking.json")
        bad["archives"][0]["id"] = "unavailable"
        write_json(self.old / "tracking.json", bad)
        with self.assertRaisesRegex(ValueError, "Missing or changed"):
            site.restore(self.seed, self.archive, self.old, self.data)

    def test_scan_requires_new_frozen_id(self):
        with self.assertRaisesRegex(ValueError, "No fresh"):
            self.settle(None, new_scan=True)

    def test_same_open_stamp_rolls_forward_without_rewriting_archive(self):
        r = read_archives(self.archive)[0]
        r["frozen_at"] = "2026-12-17T14:28:49+00:00"
        r["payload"]["strategies"][0]["hits"][0]["quote_time"] = "2026-12-17 09:30:00"
        rows = site.evaluate_site(r, {}, {}, datetime(2026,12,17,21,tzinfo=timezone.utc))
        self.assertEqual(rows[0]["scheduled_entry_date"], 20261218)
        self.assertIsNone(rows[0]["entry_date"])
        self.assertEqual(r["frozen_at"], "2026-12-17T14:28:49+00:00")

    def test_intraday_exit_waits_for_closed_session(self):
        self.now = datetime(2026,10,8,16,tzinfo=timezone.utc)
        result = self.settle(lambda code, **kw: history())
        self.assertEqual(result["settled_through"]["US"],20261007)
        self.assertIsNone(result["evaluations"][0]["exit_date"])
        self.assertEqual(result["evaluations"][0]["scheduled_exit_date"],20261008)

    def test_daily_no_research_commands_or_keys(self):
        workflow = (Path(__file__).resolve().parents[1]/".github/workflows/daily.yml").read_text(encoding="utf8")
        self.assertIn("python -m scripts.site_scan", workflow)
        self.assertIn("python -m scripts.site_oversold", workflow)
        self.assertIn("scripts.site_tracking", workflow)
        self.assertNotRegex(workflow, "DEEPSEEK|screener[.](factor_research|long_horizon|research_lab|deepseek_research)")

    def test_incomplete_closes_never_enter_cache_or_index(self):
        now = datetime(2026,10,8,16,tzinfo=timezone.utc)
        stored = self.data / "history/us.json"
        write_json(stored, {"stocks": [{"code":"US.A","bars":history()}]})
        site.check_pool(stored.parent, self.old, "US", now)
        self.assertEqual(site.load(stored)["stocks"][0]["bars"][-1][0],20261007)
        index = {"SPX":history(), "HSI":history()}
        site.update_indexes(stored.parent,index,now)
        self.assertEqual(index["SPX"][-1][0],20261007)
        self.assertEqual(index["HSI"][-1][0],20261008)
        self.assertEqual(site.load(stored.parent/"index.json")["indexes"]["SPX"]["bars"][-1][0],20261007)
        prices = {}
        site.refresh({"US.A":{20261001:True}},prices,self.archive,now,lambda *args,**kw:history(),1)
        self.assertEqual(prices["US.A"][-1][0],20261007)
        self.assertEqual(site.load(next((self.archive/"prices").glob("*.json")))["bars"][-1][0],20261007)

    def test_empty_or_older_universe_keeps_previous_history(self):
        name = "history/us.json"
        write_json(self.old/name, {"stocks":[{"code":"US.A","bars":history(5)}]})
        for stale in ([],[{"code":"US.B","bars":history(2)}]):
            write_json(self.data/name, {"stocks":stale})
            site.check_pool(self.data/"history",self.old,"US",self.now)
            self.assertEqual(site.load(self.data/name)["stocks"][0]["code"],"US.A")
