"""Synthetic inputs only. No provider, model, production archive or daily job is needed."""
from copy import deepcopy
from datetime import timedelta
import json
from pathlib import Path
import tempfile
import unittest

from screener import factor_research as research, research_lab as branches, research_signals
from screener.market_policy import market_parameters
from screener.risk import exchange_calendar, load_histories
from screener.strategies import momentum_breakout
from screener.tracking import freeze_snapshot, read_archives, strategy_version, write_json
from scripts import study_reports as study


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


class StudyReports(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.arc, self.prior, self.out = root / "arc", root / "prior", root / "out"
        self.history = self.out / "history"
        write_json(self.out/"screener_results.json", {"data_quality":{"verified_markets":["HK","US"]}})
        cal = exchange_calendar("US")
        days = cal.sessions_in_range("2026-01-02", "2026-08-31")
        self.closes = [cal.session_close(day).to_pydatetime() + timedelta(minutes=10) for day in days]
        self.dates = [int(d.strftime("%Y%m%d")) for d in days]
        self.t0 = self.closes[65]
        self.t1 = self.closes[66]
        self.t2 = self.closes[73]
        self.bars = []
        for j in range(20):
            series = []
            for i, day in enumerate(self.dates[:96]):
                c = 90 + (i + j) * .1 + (i * (1 + j) % 27) / 17
                series.append([day, c - .1, c + 1, c - 1, c, 500 + ((i * 17 + j) % 80)])
            self.bars.append(dict(code=f"US.T{j:02}", bars=series, single_source=True))
        self.write_prices(self.bars)
        self.version = strategy_version()

    def write_prices(self, bars):
        write_json(self.history / "us.json", {"generated_at": self.t0.isoformat(), "stocks": bars})
        write_json(self.history / "index.json", {"indexes": {"SPX": {"bars": bars[0]["bars"] if bars else []}}})

    def seed_factor(self):
        state = research.load_state(self.arc)
        research.initialize(state, self.history, self.t0)
        research.save_state(self.arc, state)
        base = self.arc / "research"
        for program in state["programs"]:
            research.sealed(base / "diagnostics" / (program["id"] + ".json"), {"test": True})
        request = {"parent_id": state["programs"][0]["id"], "at": self.t0.isoformat()}
        identity = branches.digest(request)
        research.sealed(base / "ai_requests" / (identity + ".request.json"), request)
        research.sealed(base / "ai_requests" / (identity + ".result.json"),
                        {"status": "incomplete", "request_hash": identity})
        old = dict(generated_at=self.t0.isoformat(), programs=state["programs"], events=state["events"],
                   searches=[], observations=[], universes=list(state["universes"].values()),
                   policy=research.policy(), policy_hash=state["policy_hash"], features=research_signals.FEATURES,
                   engine_version=research.engine_version(), generator="bounded_formula_research",
                   model_connected=True, model_research={"connection": "verified", "checked_at": self.t0.isoformat(),
                       "calls": [{**request, "id": identity, "status": "incomplete", "proposals": []}]})
        write_json(self.prior / "research.json", old)
        return state, old

    def run_factor(self, now, previous=None, **kwargs):
        return study.factor(self.arc, self.history, previous or self.prior, self.out, now, **kwargs)

    def test_factor_settlement_updates_quality_and_old_prices_without_new_inputs(self):
        self.seed_factor()
        initial = self.run_factor(self.t1)
        state = research.load_state(self.arc)
        self.assertEqual(len(state["inputs"]), 1)
        before = read_archives(self.arc / "research/runs")
        updated = self.run_factor(self.t2, self.out, new_scan=False)
        self.assertEqual(research.load_state(self.arc)["inputs"], state["inputs"])
        self.assertEqual(read_archives(self.arc / "research/runs"), before)
        self.assertEqual(updated["quality"][0]["session"], self.dates[73])
        self.assertEqual(updated["quality"][0]["valid"], 20)
        self.assertEqual(updated["quality"][0]["status"], "ready")
        self.assertFalse(updated["quality"][0]["already_frozen"])
        self.assertEqual(len(updated["observations"]), len(initial["observations"]))
        self.assertTrue(all(r["due"] and r["branch"]["complete"] for r in updated["observations"]))
        self.assertTrue(all(p["summary"]["paired"] == 1 for p in updated["research_review"]["programs"]))
        self.assertEqual(initial["model_research"], updated["model_research"])
        actual_scan = self.run_factor(self.t2, self.out, new_scan=True)
        self.assertEqual(actual_scan["quality"], updated["quality"])
        self.assertEqual(len(actual_scan["observations"]), 6)
        self.write_prices([])
        stale = self.run_factor(self.closes[74], self.out, new_scan=False)
        self.assertEqual(stale["quality"][0]["status"], "insufficient_data")
        self.assertEqual(len(stale["observations"]), 6)

    def test_factor_uses_closed_inputs_and_keeps_model_check_time(self):
        _, old = self.seed_factor()
        r = self.run_factor(self.t1)
        self.assertEqual(r["model_research"], old["model_research"])
        self.assertTrue(r["model_connected"])
        self.assertEqual(r["research_review"]["source_generated_at"], self.t1.isoformat())
        self.assertEqual(len(r["observations"]), 3)
        self.assertTrue(all(x["entry_date"] == self.dates[67] and not x["due"] for x in r["observations"]))
        self.assertEqual(r, load(self.out / "research.json"))
        frame = research.read_sealed(self.arc / f"research/inputs/US_{self.dates[66]}.json")
        self.assertEqual(max(bar[0] for bars in frame["bars"].values() for bar in bars), self.dates[66])
        r = self.run_factor(self.t2, self.out)
        self.assertEqual(len(r["observations"]), 6)
        self.assertEqual(sum(x["due"] for x in r["observations"]), 3)
        self.assertEqual(len(research.load_state(self.arc)["inputs"]), 2)
        self.assertEqual(r["model_research"], old["model_research"])
        self.assertEqual(r["searches"], [])
        self.assertEqual(strategy_version(), self.version)

    def test_settled_factor_returns_unchanged_and_no_backfilling_on_stale_prices(self):
        self.seed_factor()
        self.run_factor(self.t1)
        r = self.run_factor(self.t2, self.out)
        complete = [x for x in r["observations"] if x["due"]]
        self.write_prices([])
        repeat = self.run_factor(self.closes[74], self.out)
        self.assertEqual(complete, [x for x in repeat["observations"] if x["due"]])
        self.assertEqual(repeat["quality"][0]["status"], "insufficient_data")
        self.assertEqual(len(repeat["observations"]), 6)
        first = complete[0]
        (self.arc / f"research/settled/{first['trial_id']}_{first['entry_date']}.json").unlink()
        with self.assertRaisesRegex(ValueError, "Missing sealed"):
            self.run_factor(self.closes[75], self.out)

    def test_mature_factor_checkpoint_does_not_run_a_search(self):
        state, _ = self.seed_factor()
        stocks, _ = load_histories(self.history)
        for i in range(65, 85):
            research.freeze_inputs(state, self.arc, stocks, self.closes[i])
        research.save_state(self.arc, state)
        r = self.run_factor(self.closes[92])
        self.assertEqual([p["last_checkpoint"] for p in r["programs"]], [20] * 3)
        self.assertEqual([p["metrics"]["paired"] for p in r["programs"]], [20] * 3)
        self.assertEqual(r["searches"], [])
        self.assertEqual(len(r["model_research"]["calls"]), 1)
        self.assertFalse((self.arc / "research/searches").exists())
        self.assertEqual(r["observations"], self.run_factor(self.closes[92], self.out)["observations"])

    def test_factor_rejects_rollbacks_and_missing_requests(self):
        state, _ = self.seed_factor()
        with self.assertRaisesRegex(ValueError, "clock"):
            self.run_factor(self.t0 - timedelta(minutes=1))
        state["events"].pop()
        research.save_state(self.arc, state)
        with self.assertRaisesRegex(ValueError, "event history"):
            self.run_factor(self.t1)
        state["events"] = load(self.prior / "research.json")["events"]
        state["programs"].pop()
        research.save_state(self.arc, state)
        with self.assertRaisesRegex(ValueError, "study changed"):
            self.run_factor(self.t1)
        state["programs"] = load(self.prior / "research.json")["programs"]
        research.save_state(self.arc, state)
        next((self.arc / "research/ai_requests").glob("*.request.json")).unlink()
        with self.assertRaises(FileNotFoundError):
            self.run_factor(self.t1)
        self.assertFalse((self.out / "research.json").exists())

    def seed_lab(self, version=None):
        self.params = market_parameters(momentum_breakout.META)[1]["US"]
        root = dict(id="root_test", root_id="momentum_breakout", generation=0, market="US",
                    source_version=version or self.version, base_params=self.params, params=self.params)
        state = branches.load_state(self.arc)
        branches.spawn(state, root, self.t0, branches.policy())
        branches.save_state(self.arc, state)
        old = dict(policy=branches.policy(), policy_hash=state["policy_hash"], events=state["events"],
                   observations=[], trials=state["trials"], generated_at=self.t0.isoformat(),
                   review_workflow="https://github.com/Mjeemjee/stock-screener/actions/workflows/review-lab.yml")
        write_json(self.prior / "lab.json", old)
        self.tracking(self.prior, self.t0)
        self.source(self.t1)
        return state

    def source(self, now):
        hits = [dict(code="US.T00", off_52w_high_pct=-1, turnover=100e6, original_market_rank=1),
                dict(code="US.T01", off_52w_high_pct=-2.5, turnover=25e6, original_market_rank=2)]
        meta = dict(momentum_breakout.META, hit_count=2, market_params={"US": self.params})
        freeze_snapshot({"generated_at": now.isoformat(), "strategies": [{"meta": meta, "hits": hits}]},
                        self.arc, frozen_at=now)
        self.tracking(self.out, now)

    def tracking(self, target, now):
        index = [{k: r[k] for k in ("id", "provenance", "strategy_version", "frozen_at", "complete_candidates")}
                 for r in read_archives(self.arc)]
        write_json(target / "tracking.json", dict(archives=index, evaluations=[], generated_at=now.isoformat()))

    def run_lab(self, now, previous=None, *, new_scan=False):
        return study.lab(self.arc, self.history, previous or self.prior, self.out, now, new_scan=new_scan)

    def test_lab_requires_real_new_scan_and_skips_same_source(self):
        self.seed_lab()
        self.assertFalse(self.run_lab(self.t1)["observations"])
        self.assertFalse(self.run_lab(self.t1, self.out, new_scan=True)["observations"])
        self.source(self.closes[67])
        r = self.run_lab(self.closes[67], new_scan=True)
        self.assertEqual(len(r["observations"]), 2)
        self.assertTrue(all(row["entry_date"] == self.dates[68] for row in r["observations"]))
        self.assertEqual(r, self.run_lab(self.closes[67], new_scan=True))
        self.assertEqual(len(read_archives(self.arc / "lab")), 1)
        self.assertEqual(strategy_version(), self.version)

    def test_old_lab_version_pauses_once_even_on_settlement_only(self):
        self.seed_lab(version="formerly")
        first = self.run_lab(self.t1)
        self.assertEqual([p["status"] for p in first["trials"]], ["paused"] * 2)
        self.assertEqual(first["events"], self.run_lab(self.t1, new_scan=True)["events"])
        self.assertFalse(read_archives(self.arc / "lab"))

    def test_settlement_only_does_not_spawn_branches_from_mature_parents(self):
        state = self.seed_lab()
        state["trials"] = []
        state["events"] = []
        branches.save_state(self.arc, state)
        old = load(self.prior / "lab.json")
        write_json(self.prior / "lab.json", {**old, "trials": [], "events": []})
        tracking = load(self.out / "tracking.json")
        tracking["evaluations"] = [dict(prospective=True, horizon=5, market="US", strategy_id="momentum_breakout",
                                       strategy_version=self.version, scheduled_entry_date=self.dates[i],
                                       baskets={"selected": {"complete": True, "holdings": [{"code":"US.A"}]}}, benchmark_pct=0)
                                   for i in range(10, 18)]
        write_json(self.out / "tracking.json", tracking)
        unchanged = self.run_lab(self.t1, new_scan=False)
        self.assertEqual(unchanged["parents"][0]["matured"], 8)
        self.assertFalse(unchanged["trials"])
        created = self.run_lab(self.t1, new_scan=True)
        self.assertEqual(len(created["trials"]), 2)
        self.assertFalse(created["observations"])

    def test_lab_preserves_settled_rows_after_price_revisions_and_outages(self):
        self.seed_lab()
        self.run_lab(self.t1, new_scan=True)
        r = self.run_lab(self.t2, self.out)
        self.assertEqual(len(r["observations"]), 2)
        self.assertTrue(all(row["due"] and row["branch"]["complete"] for row in r["observations"]))
        revised = deepcopy(self.bars)
        revised[0]["bars"][72][1] += .50
        self.write_prices(revised)
        self.assertEqual(r, self.run_lab(self.t2, self.out))
        self.write_prices([])
        self.assertEqual(r, self.run_lab(self.t2, self.out))
        data = load(self.out / "lab.json")
        data["observations"][0]["benchmark_pct"] += 1
        write_json(self.out / "lab.json", data)
        with self.assertRaisesRegex(ValueError, "settlement changed"):
            self.run_lab(self.t2, self.out)

    def test_lab_preserves_partial_baskets_and_only_fills_missing_data(self):
        self.seed_lab()
        self.run_lab(self.t1, new_scan=True)
        missing = deepcopy(self.bars)
        missing[1]["bars"].pop(72)
        self.write_prices(missing)
        row = self.run_lab(self.t2, self.out)["observations"][0]
        self.assertTrue(row["branch"]["complete"])
        self.assertFalse(row["parent"]["complete"])
        self.assertIsNone(row["parent"]["return_pct"])
        revised = deepcopy(self.bars)
        revised[0]["bars"][72][1] += .50
        self.write_prices(revised)
        updated = self.run_lab(self.t2, self.out)["observations"][0]
        self.assertEqual(row["branch"], updated["branch"])
        self.assertEqual(row["benchmark_pct"], updated["benchmark_pct"])
        self.assertEqual(row["parent"]["holdings"][0], updated["parent"]["holdings"][0])
        self.assertTrue(updated["parent"]["complete"])

    def test_lab_rejects_missing_public_sources_and_observations(self):
        self.seed_lab()
        self.run_lab(self.t1, new_scan=True)
        original = load(self.out / "tracking.json")
        write_json(self.out / "tracking.json", {**original, "archives": []})
        with self.assertRaisesRegex(ValueError, "archive mismatch"):
            self.run_lab(self.t2)
        write_json(self.out / "tracking.json", original)
        index = next((self.arc / "lab/snapshots").glob("*.json"))
        index.unlink()
        with self.assertRaisesRegex(ValueError, "Lab sources changed"):
            self.run_lab(self.t2, self.out)

    def test_checkpoint_matches_original_lab_when_prices_are_unchanged(self):
        state = self.seed_lab()
        for day in range(66, 86):
            if day > 66:
                self.source(self.closes[day])
            branches.prepare(read_archives(self.arc), self.arc, self.closes[day])
        now = self.closes[92]
        self.tracking(self.out, now)
        actual = self.run_lab(now)
        self.assertTrue(all(t["last_checkpoint"] == 20 for t in actual["trials"]))
        state["processed_sources"] = branches.load_state(self.arc)["processed_sources"]
        branches.save_state(self.arc, state)
        stocks, indexes = load_histories(self.history)
        expected = branches.update_lab(read_archives(self.arc), load(self.out / "tracking.json"),
                                       stocks, indexes, self.arc, now, self.out / "original.json")
        self.assertEqual(expected, actual)
