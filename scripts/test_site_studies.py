"""Offline checks of the optional website reports. All writes use temporary fixtures."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from screener import history_fetch, long_horizon as study
from screener.factor_research import sealed
from screener.tracking import read_archives, write_json
from scripts import site_studies as site, site_tracking, study_long, study_quotes, study_reports


# The last US session is still open. Hong Kong's last session has finished.
NOW = datetime(2026, 12, 31, 18, tzinfo=timezone.utc)
MON, TUE, WED, THU = 20261228, 20261229, 20261230, 20261231
CODE = "US.TEST"


def bar(day, volume=500):
    return [day, 100, 102, 99, 101, volume]


def period(entry=MON, exit_day=WED, code=CODE):
    holding = dict(code=code, return_pct=None)
    return dict(entry_date=entry, exit_date=exit_day, branch=dict(holdings=[holding]))


def panel(end):
    dates = study.calendar("US").sessions_window(str(end), -study.POLICY["lookback"])
    return [bar(study.day(d)) for d in dates]


class Offline(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Unexpected network")))
        self.enterContext(patch.object(site, "note"))
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.arc, self.data, self.prev = root / "archive", root / "data", root / "previous"
        self.history = self.data / "history"
        self.cache = self.arc / "research/prices" / (CODE + ".json")
        self.index = self.history / "index.json"


class Publication(Offline):
    def setUp(self):
        super().setUp()
        self.old = dict(generated_at=(NOW - timedelta(days=1)).isoformat())
        self.new = dict(generated_at=NOW.isoformat())
        for kind, directory in site.SECTIONS.items():
            write_json(self.arc / directory / "evidence.json", self.old)
            for base in (self.prev, self.data):
                write_json(base / (kind + ".json"), self.old)
        for path in (self.index, self.data / "tracking.json", self.arc / "prices/original.json"):
            write_json(path, self.old)

    def publish(self, kind, scratch, out, *args):
        write_json(scratch / site.SECTIONS[kind] / "evidence.json", self.new)
        write_json(out / (kind + ".json"), self.new)
        return self.new

    def assert_retained(self, kind):
        name = kind + ".json"
        self.assertEqual((self.data / name).read_bytes(), (self.prev / name).read_bytes())
        self.assertEqual(site.load(self.arc / site.SECTIONS[kind] / "evidence.json"), self.old)
        self.assertEqual(list(self.arc.parent.glob(".studies-*")), [])

    def test_failed_section_cannot_publish_scratch_changes_or_stop_later_sections(self):
        def runner(kind, scratch, out, previous, mode, clock, refresh, statuses):
            if kind == "evolution":
                observed.update(statuses)
                raise RuntimeError("No evolution fixture")
            result = self.publish(kind, scratch, out)
            if kind == "lab":
                for p in (scratch / "prices/original.json", out / "tracking.json",
                          out / "history/index.json", out / "research.json"):
                    write_json(p, {"corrupt": True})
                raise RuntimeError("Incomplete lab write")
            return result

        observed = {}
        status = site.run("failed", self.arc, self.data, self.prev, clock=lambda: NOW, runner=runner)
        self.assertEqual(observed, dict(lab="retained", research="updated", long_research="updated"))
        self.assertEqual(status, dict(observed, evolution="retained"))
        self.assert_retained("lab")
        self.assert_retained("evolution")
        for kind in ("research", "long_research"):
            self.assertEqual(site.load(self.data / (kind + ".json")), self.new)
            self.assertEqual(site.load(self.arc / site.SECTIONS[kind] / "evidence.json"), self.new)
        for p in (self.index, self.data / "tracking.json", self.arc / "prices/original.json"):
            self.assertEqual(site.load(p), self.old)

    def stage_lab(self, runner):
        return site.stage("lab", self.arc, self.data, self.prev, "settle", lambda: NOW, False, {}, runner)

    def test_successful_lab_stage_does_not_promote_its_private_quote_repairs(self):
        def runner(kind, scratch, out, *args):
            write_json(scratch / "prices" / (CODE + ".json"), dict(code=CODE, bars=[bar(WED)]))
            write_json(scratch / "snapshots/imported.json", self.new)
            write_json(out / "tracking.json", self.new)
            write_json(out / "history/index.json", self.new)
            return self.publish(kind, scratch, out)

        self.assertEqual(self.stage_lab(runner), self.new)
        self.assertEqual(site.load(self.data / "lab.json"), self.new)
        self.assertEqual(site.load(self.arc / "lab/evidence.json"), self.new)
        self.assertFalse((self.arc / "prices" / (CODE + ".json")).exists())
        self.assertFalse((self.arc / "snapshots/imported.json").exists())
        self.assertEqual(site.load(self.data / "tracking.json"), self.old)
        self.assertEqual(site.load(self.index), self.old)

    def test_retained_report_must_match_previous_public_bytes(self):
        (self.data / "lab.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "Failed stage changed"):
            site.run("settle", self.arc, self.data, self.prev, clock=lambda: NOW,
                     runner=Mock(side_effect=RuntimeError("No replacement")))

    def test_second_replace_fails_after_archive_install_both_originals_restored(self):
        replace = Path.replace

        def fail_public(src, dst):
            if src.name == "lab.json" and dst == self.data / "lab.json":
                self.assertEqual(site.load(self.arc / "lab/evidence.json"), self.new)
                raise OSError("Injected public replace failure")
            return replace(src, dst)

        with patch.object(Path, "replace", fail_public), self.assertRaisesRegex(OSError, "Injected"):
            self.stage_lab(self.publish)
        self.assert_retained("lab")

    def test_bad_timestamp_or_report_mismatch_does_not_promote_private_evidence(self):
        for delta in (-2, 1, None):
            def runner(*args):
                result = self.publish(*args)
                if delta is None:
                    return dict(result, changed=True)
                result = dict(generated_at=(NOW + timedelta(days=delta)).isoformat())
                write_json(args[2] / "lab.json", result)
                return result

            with self.subTest(days=delta), self.assertRaises(ValueError):
                self.stage_lab(runner)
            self.assert_retained("lab")

    def test_only_scan_may_request_new_inputs_and_offline_skips_fetch(self):
        with patch.object(site, "fix_quotes") as fetch:
            for kind, func in (("lab", "lab"), ("research", "factor")):
                for mode in ("settle", "failed", "scan"):
                    with self.subTest(kind=kind, mode=mode), patch.object(study_reports, func) as writer:
                        site.run_section(kind, self.arc, self.data, self.prev, mode, lambda: NOW, False, {})
                        writer.assert_called_once()
                        self.assertIs(writer.call_args.kwargs["new_scan"], mode == "scan")
            fetch.assert_not_called()

    def test_real_long_signal_cannot_freeze_on_settlement_failure_or_a_stale_scan(self):
        write_json(self.data/"screener_results.json", {"data_quality":{"verified_markets":["US"]}})
        names = [{"code": f"US.T{j}"} for j in range(study.POLICY["min_cross_section"])]
        members = {"US": names}
        universe = self.prev / "members.json"
        write_json(universe, members)
        definition = dict(policy=study.POLICY, members=members, engine=study.V2_ENGINE)
        directory = self.arc / "long_study"
        sealed(directory / "definition.json", definition)
        write_json(self.prev / "long_research.json",
                   dict(self.old, definition_hash=study.digest(definition), cohorts=[], historical=[]))
        bars = panel(WED)
        write_json(self.index, dict(indexes={}))
        write_json(self.history / "us.json", dict(stocks=[dict(n, bars=bars) for n in names]))
        with patch.object(study, "UNIVERSE", universe), patch.object(study_quotes, "refresh") as fetch:
            for mode, through, count in (("settle", WED, 0), ("failed", WED, 0), ("scan", TUE, 0),
                                         ("scan", WED, 1), ("scan", WED, 1)):
                write_json(self.data / "tracking.json", dict(settled_through={"US": through}))
                report = site.run_section("long_research", self.arc, self.data, self.prev,
                                          mode, lambda: NOW, False, {})
                self.assertEqual(report["markets"][0]["quality"]["status"], "ready")
                self.assertEqual(len(read_archives(directory)), count)
                self.assertEqual(len(report["cohorts"]), count)
            fetch.assert_not_called()
        cohort, = report["cohorts"]
        self.assertFalse(cohort["due"])
        self.assertGreater(cohort["entry_date"], THU)
        self.assertIsNone(cohort["benchmark_pct"])


class Repairs(Offline):
    def test_verified_pair_survives_later_retry_even_with_stale_rolling_entry(self):
        state = dict(universes={"US": dict(members=[dict(code=CODE)])})
        stale, fresh = [bar(MON), bar(WED)], [bar(MON), bar(TUE), bar(WED)]
        stale[0][1] = 101
        write_json(self.history / "us.json", dict(stocks=[dict(code=CODE, bars=stale)]))
        write_json(self.prev / "evolution.json", dict(markets={"US": dict(
            decisions=[dict(id="due", input="US_a", entry=MON, exit=TUE)], results={})}))
        source = Mock(return_value=fresh)
        for run in range(2):
            self.repair([], source, "research")
            bars, _ = study_reports.factor_prices(state,self.arc,self.history,NOW+timedelta(minutes=run))
            self.assertEqual(bars[CODE], fresh)
            self.assertEqual(site.load(self.cache)["bars"],fresh)
        source.assert_called_once()

    def test_no_blending_two_incomplete_histories_or_replacing_a_no_trade(self):
        from scripts.study_pairs import merge_pairs
        dates = [(MON,TUE)]
        single = [bar(TUE),bar(WED)]
        self.assertEqual(merge_pairs([bar(MON)], single, dates), [bar(MON),bar(WED)])
        rows = [bar(MON),bar(TUE),bar(WED)]
        self.assertEqual(merge_pairs([bar(MON,0)],rows,dates)[0], bar(MON,0))
        pair = [bar(MON),bar(TUE)]
        adjusted = deepcopy(rows)
        adjusted[0][1] = adjusted[1][1] = 99
        self.assertEqual(merge_pairs(pair,adjusted,dates),adjusted)

    def repair(self, periods, fetch, kind="lab"):
        write_json(self.prev / (kind + ".json"), dict(
            observations=periods, universes=[dict(market="US", members=[dict(code=CODE)])]))
        site.fix_quotes(self.arc, self.history, self.prev, kind, NOW, fetch=fetch)

    def test_exact_entry_and_traded_exit_required_no_adjacent_substitutes(self):
        price = self.arc / "prices" / (CODE + ".json")
        for bars in ([bar(MON), bar(TUE)], [bar(TUE), bar(WED)],
                     [bar(MON), bar(WED, 0)], [bar(MON), bar(WED), bar(WED)]):
            with self.subTest(bars=bars):
                self.repair([period()], Mock(return_value=bars))
                self.assertFalse(price.exists())
        fetch = Mock(return_value=[bar(MON), bar(WED), bar(THU)])
        p = period()
        p.update(parent=p["branch"], pool=p["branch"])
        self.repair([p, period(TUE, THU)], fetch)
        fetch.assert_called_once()
        self.assertEqual(fetch.call_args.kwargs["required"], {MON: False, WED: True})
        self.assertEqual(site.load(price)["bars"], [bar(MON), bar(WED)])
        self.repair([p], fetch)
        fetch.assert_called_once()

    def test_a_fresher_conflicting_entry_cannot_be_spliced_to_a_provider_exit(self):
        source = [bar(MON), bar(TUE)]
        cached = [bar(MON), bar(WED)]
        cached[0][1] = 101
        write_json(self.history / "us.json", dict(stocks=[dict(code=CODE, bars=cached)]))
        fetch = Mock(return_value=source)
        self.repair([period(MON, TUE)], fetch)
        self.assertEqual(fetch.call_args.kwargs["required"], {MON: False, TUE: True})
        self.assertFalse((self.arc / "prices" / (CODE + ".json")).exists())
        source[0][1] = 101
        self.repair([period(MON, TUE)], fetch)
        self.assertEqual(site.load(self.arc / "prices" / (CODE + ".json"))["bars"], source + [bar(WED)])

    def test_exhausted_deadline_never_starts_a_provider(self):
        with patch.object(history_fetch, "fetch_yahoo_kline") as primary, \
                patch.object(study_quotes, "fetch_single") as back:
            self.assertFalse(study_quotes._study_fetch(CODE, required={}, now=NOW,
                                                       deadline=time.monotonic() - 1))
            primary.assert_not_called()
            back.assert_not_called()

    def test_a_shared_exit_needs_volume_even_when_also_an_entry(self):
        rows = [period(MON, TUE), period(TUE, WED)]
        for order in (rows, rows[::-1]):
            with self.subTest(entry=order[0]["entry_date"]):
                fetch = Mock(return_value=[bar(MON), bar(TUE, 0), bar(WED)])
                self.repair(order, fetch)
                self.assertEqual(fetch.call_args.kwargs["required"], {MON: False, TUE: True, WED: True})
                self.assertFalse((self.arc / "prices" / (CODE + ".json")).exists())

    def test_missing_pair_for_unsettled_research_decision_is_retried_after_original_trial(self):
        decisions = [dict(id="done", input="US_a", entry=20261224, exit=MON),
                     dict(id="due", input="US_b", entry=TUE, exit=WED),
                     dict(id="early", input="US_c", entry=WED, exit=THU)]
        write_json(self.prev / "evolution.json", dict(
            markets={"US": dict(decisions=decisions, results={"done": {}})}))
        write_json(self.history / "us.json", dict(stocks=[dict(code=CODE, bars=[bar(WED)])]))
        fetch = Mock(return_value=[bar(MON), bar(TUE, 0), bar(WED)])
        self.repair([period(MON, TUE)], fetch, "research")
        self.assertEqual(fetch.call_args.kwargs["required"], {MON: False, TUE: True, WED: True})
        self.assertFalse(self.cache.exists())
        good = [bar(MON), bar(TUE), bar(WED)]
        self.repair([], Mock(return_value=good), "research")
        self.assertEqual(site.load(self.cache)["bars"], good)
        self.assertFalse((self.arc / "prices").exists())

    def test_provider_timeout_for_one_symbol_does_not_discard_verified_repairs_for_others(self):
        def fetch(code, **kwargs):
            if code == "US.BAD":
                raise TimeoutError("Provider unavailable")
            return [bar(MON), bar(WED)]

        self.repair([period(code="US.BAD"), period()], fetch)
        self.assertTrue((self.arc / "prices" / (CODE + ".json")).exists())
        self.assertFalse((self.arc / "prices/US.BAD.json").exists())

    def test_factor_rolling_update_preserves_exact_repair_and_excludes_open_session(self):
        state = dict(universes={"US": dict(members=[dict(code=CODE)])})
        write_json(self.cache, dict(code=CODE, bars=[bar(MON), bar(TUE)]))
        write_json(self.history / "us.json", dict(stocks=[
            dict(code=CODE, bars=[bar(TUE), bar(WED), bar(THU)])]))
        write_json(self.index, dict(indexes={"SPX": dict(bars=[bar(WED)])}))
        prices, indexes = study_reports.factor_prices(state, self.arc, self.history, NOW)
        self.assertEqual(prices, {CODE: [bar(MON), bar(TUE), bar(WED)]})
        self.assertEqual(indexes, {"SPX": [bar(WED)]})
        self.assertEqual(site.load(self.cache)["bars"], prices[CODE])
        before = self.cache.read_bytes()
        study_reports.factor_prices(state, self.arc, self.history, NOW + timedelta(minutes=1))
        self.assertEqual(self.cache.read_bytes(), before)
        write_json(self.cache, dict(code="US.WRONG", bars=[bar(MON)]))
        with self.assertRaises(ValueError):
            study_reports.factor_prices(state, self.arc, self.history, NOW)

    def test_panel_falls_back_when_stale_or_short_but_never_replaces_it_with_older_data(self):
        fresh = panel(WED)
        stale = panel(TUE)
        for source, backup, expected in ((stale, fresh, fresh), (fresh[-3:], fresh, fresh),
                                         (stale, panel(MON), stale), (stale, [], stale)):
            with self.subTest(latest=source[-1][0], size=len(source), backup_size=len(backup)), \
                    patch.object(history_fetch, "fetch_yahoo_kline", return_value=source), \
                    patch.object(study_quotes, "fetch_single", return_value=backup) as secondary:
                limit = time.monotonic() + 20
                actual = study_quotes._study_fetch(CODE, required={}, now=NOW, deadline=limit)
                self.assertEqual(actual, expected)
                secondary.assert_called_once()
                self.assertLessEqual(secondary.call_args.kwargs["deadline"], limit)

    def test_complete_panel_or_exact_historical_pair_needs_no_extra_request(self):
        for source, required in ((panel(WED), {}), ([bar(MON), bar(TUE)], {MON: False, TUE: True})):
            with patch.object(history_fetch, "fetch_yahoo_kline", return_value=source + [bar(THU)]), \
                    patch.object(study_quotes, "fetch_single") as secondary:
                actual = study_quotes._study_fetch(CODE, required=required, now=NOW, deadline=time.monotonic()+20)
                self.assertEqual(actual, source)
                secondary.assert_not_called()


class BenchmarkAndLongStudy(Offline):
    def hsi(self, current, source, day=THU, now=NOW):
        with patch.object(history_fetch, "fetch_tx_kline", return_value=source) as provider:
            actual = site_tracking.supplement_hsi(current, {day}, now)
            self.assertEqual(provider.call_args.args[0], "hkHSI")
            return actual

    def test_hsi_needs_three_prior_matching_opens_and_closes_never_infers_index_volume(self):
        current = [bar(d) for d in (MON, TUE, WED)]
        fallback = deepcopy(current) + [bar(THU, 9999)]
        self.assertEqual(self.hsi(current, fallback), current + [bar(THU, 0)])
        self.assertEqual(self.hsi(current[1:], fallback), current[1:])
        self.assertEqual(self.hsi(current, fallback, now=NOW.replace(hour=2)), current)
        for column in (1, 4):
            with self.subTest(column=column):
                bad = deepcopy(fallback)
                bad[1][column] += .02
                self.assertEqual(self.hsi(current, bad), current)
        existing = current + [bar(THU, 50)]
        self.assertEqual(self.hsi(existing, fallback), existing)

    def test_hsi_later_days_are_not_anchors_for_an_earlier_gap(self):
        current = [bar(d) for d in (MON, TUE, THU)]
        self.assertEqual(self.hsi(current, [bar(d) for d in (MON, TUE, WED, THU)], WED), current)

    @staticmethod
    def cohort(a, b):
        def basket():
            return dict(holdings=[dict(code=CODE, return_pct=a), dict(code="US.B", return_pct=b)],
                        complete=b is not None, return_pct=None if b is None else (a + b) / 2)

        return dict(id="window", market="US", frozen_at=NOW.isoformat(), entry_date=MON, exit_date=WED,
                    due=True, benchmark_pct=0, baskets={k: basket() for k in study.VARIANTS}, stress=basket())

    def test_long_study_locks_known_zero_and_stress_and_requires_every_leg(self):
        old = self.cohort(0, None)
        old["stress"]["holdings"][0]["return_pct"] = -1
        old["baskets"]["momentum"] = self.cohort(1, 3)["baskets"]["momentum"]
        snapshot = deepcopy(old)
        for gain in (None, 8):
            fresh = self.cohort(99, gain)
            fresh["benchmark_pct"] = 99
            study_long.retain(old, fresh)
            self.assertEqual(old, snapshot)
            self.assertEqual(fresh["benchmark_pct"], 0)
            self.assertEqual(fresh["baskets"]["momentum"], old["baskets"]["momentum"])
            for basket, first in ((fresh["baskets"]["combined"], 0), (fresh["stress"], -1)):
                self.assertEqual(basket["holdings"][0]["return_pct"], first)
                self.assertEqual(basket["complete"], gain is not None)
                self.assertEqual(basket["return_pct"], None if gain is None else (first + gain) / 2)

    def test_long_study_rejects_clock_and_holding_drift_even_if_replacement_is_complete(self):
        old = self.cohort(1, None)
        new = self.cohort(10, 30)
        reordered = deepcopy(new)
        reordered["baskets"]["liquidity"]["holdings"].reverse()
        for row in (dict(new, due=False), dict(new, entry_date=TUE), reordered):
            with self.assertRaises(ValueError):
                study_long.retain(old, row)


if __name__ == "__main__":
    unittest.main()
