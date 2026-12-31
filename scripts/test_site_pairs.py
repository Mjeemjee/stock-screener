"""Formal settlement must not gain a complete fill by mixing two partial histories."""
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from screener.tests.test_tracking import fixture
from screener.tracking import freeze_snapshot, update_tracking, write_json
from scripts import site_tracking as site, site_pairs

ENTRY, EXIT = 20261001, 20261008
CODE = "US.B"
NOW = datetime(2026, 10, 12, 22, tzinfo=timezone.utc)


def bar(day, price, volume=500):
    return [day, price, price + 1, price - 1, price, volume]


def selected(report):
    return report["evaluations"][0]["baskets"]["selected"]


def first(report):
    return selected(report)["holdings"][0]


class FormalPair(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))
        self.enterContext(patch.object(site, "update_indexes"))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.archive = self.root / "archive"
        self.prev = self.root / "previous"
        self.data = self.root / "data"
        self.history = self.data / "history"
        when = datetime(2026, 10, 1, 12, 10, tzinfo=timezone.utc)
        self.record = freeze_snapshot(fixture(), self.archive, frozen_at=when)
        write_json(self.prev / "history/index.json", {"indexes": {"SPX": {"bars": []}}})
        update_tracking(self.archive, self.prev / "history", self.prev / "tracking.json", as_of=when)
        for name in site.REPORTS:
            for path in (self.prev, self.data):
                write_json(path / name, {"fixture": 1})
        self.pool([])
        self.cache = self.archive / "prices/z.json"

    def pool(self, bars, verified=True):
        write_json(self.history / "us.json", dict(stocks=[
            dict(code=CODE, bars=bars, single_source=verified),
            dict(code="US.A", bars=[bar(ENTRY, 100), bar(EXIT, 101)], single_source=True)]))

    def run_once(self, response, now=NOW):
        fetch = Mock(return_value=response)
        report = site.settle(self.archive, self.prev, self.data, fetch=fetch, now=now)
        return report, fetch

    def test_preexisting_buy_plus_isolated_sale_never_becomes_a_return(self):
        self.pool([bar(ENTRY, 100)])
        for reply in ([bar(EXIT, 65)], [bar(ENTRY, 100), bar(EXIT, 105, 0)],
                      [bar(ENTRY, 100), bar(20261009, 105)], [bar(ENTRY, 100), bar(EXIT, 25)]):
            with self.subTest(reply=reply):
                report, fetch = self.run_once(reply)
                self.assertEqual(fetch.call_args.kwargs["required"], {ENTRY: False, EXIT: True})
                self.assertEqual(first(report)["status"], "missing_exit")
                self.assertEqual(selected(report)["known_count"], 1)
                self.assertIsNone(selected(report)["return_pct"])
                self.assertEqual(report["history_refresh"]["failed"], [CODE])
                self.assertFalse(list((self.archive / "prices").glob("*.json")))

    def test_same_source_pair_wins_over_more_recent_incompatible_chart_on_retry(self):
        self.pool([bar(ENTRY, 100), bar(20261009, 104)])
        report, _ = self.run_once([bar(ENTRY, 99), bar(EXIT, 99)])
        fill = first(report)
        self.assertEqual((fill["entry_price"], fill["exit_price"]), (99, 99))
        self.assertAlmostEqual(fill["return_pct"], 100 * (.9985 / 1.0015 - 1), places=5)
        stored = site.load(next((self.archive / "prices").glob("*.json")))
        self.assertEqual(stored["settlement_bars"], [bar(ENTRY, 99), bar(EXIT, 99)])
        self.assertEqual(stored["bars"][-1][0], 20261009)
        again, fetch = self.run_once([])
        fetch.assert_not_called()
        self.assertEqual(first(again), fill)

    def test_legacy_or_two_distinct_partial_sources_cannot_jointly_prove_a_trade(self):
        for legacy in (False, True):
            self.pool([bar(ENTRY, 100)])
            bars = [bar(ENTRY, 100), bar(EXIT, 65)] if legacy else [bar(EXIT, 65)]
            write_json(self.cache, dict(code=CODE, bars=bars, single_source=not legacy))
            report, fetch = self.run_once(None)
            self.assertEqual(fetch.call_args.kwargs["required"], {ENTRY: False, EXIT: True})
            self.assertIsNone(first(report)["return_pct"])
            self.assertFalse(selected(report)["complete"])

    def test_before_due_zero_volume_stays_no_trade_after_revision(self):
        self.pool([bar(ENTRY, 100, 0)])
        previous, _ = self.run_once(None, now=datetime(2026, 10, 2, 22, tzinfo=timezone.utc))
        self.assertEqual(first(previous)["status"], "no_trade")
        self.assertIsNone(selected(previous)["return_pct"])
        write_json(self.prev / "tracking.json", previous)
        self.pool([bar(ENTRY, 100), bar(EXIT, 105)])
        after, _ = self.run_once(None)
        self.assertEqual(first(after), first(previous))
        self.assertTrue(selected(after)["complete"])

    def test_entry_volume_disagreement_is_unknown_regardless_of_read_order(self):
        for volume in (0, 500):
            self.pool([bar(ENTRY, 100, volume), bar(EXIT, 105)])
            write_json(self.cache, dict(code=CODE, bars=[bar(ENTRY, 100, 500-volume), bar(EXIT, 105)],
                                        single_source=True))
            report, _ = self.run_once(None)
            self.assertEqual(first(report)["status"], "missing_entry")
            self.assertIsNone(first(report)["return_pct"])
            self.assertIsNone(selected(report)["return_pct"])

    def test_unmarked_legacy_purchase_cannot_override_new_observed_halt(self):
        self.pool([bar(ENTRY, 100)], verified=False)
        report, _ = self.run_once([bar(ENTRY, 100, 0)], now=datetime(2026,10,2,22,tzinfo=timezone.utc))
        self.assertEqual(first(report)["status"], "no_trade")
        self.assertEqual(first(report)["return_pct"], 0.)

    def test_closed_leg_survives_revisions_without_becoming_a_denominator_change(self):
        self.pool([bar(ENTRY, 100), bar(EXIT, 104)])
        previous, _ = self.run_once(None)
        write_json(self.prev / "tracking.json", previous)
        self.pool([bar(ENTRY, 100), bar(EXIT, 70)])
        report, _ = self.run_once(None)
        self.assertEqual(selected(report), selected(previous))

    def test_previous_positive_volume_entry_cannot_be_changed_to_no_trade(self):
        self.pool([bar(ENTRY, 100)])
        prior, _ = self.run_once(None, now=datetime(2026, 10, 2, 22, tzinfo=timezone.utc))
        write_json(self.prev / "tracking.json", prior)
        self.pool([bar(ENTRY, 100, 0), bar(EXIT, 105)])
        after, fetch = self.run_once(None)
        self.assertEqual(first(after)["status"], "missing_exit")
        self.assertEqual(first(after)["entry_price"], 100)
        self.assertIsNone(selected(after)["return_pct"])
        self.assertEqual(fetch.call_args.kwargs["required"], {ENTRY: False, EXIT: True})

    def test_complete_subset_can_settle_without_consuming_a_separate_one_sided_response(self):
        import time
        windows = {(ENTRY, EXIT), (20261002, 20261009)}
        requested = {ENTRY: False, EXIT: True, 20261002: False, 20261009: True}
        pair = [bar(20261002, 100), bar(20261009, 102)]
        deadline = time.monotonic() + 10
        for replies in ([pair], [[], [bar(ENTRY, 80)], pair]):
            fetch = Mock(side_effect=replies)
            series = site_pairs.retrieve(fetch, CODE, requested, NOW, deadline, windows)
            self.assertEqual(series, pair)
            self.assertEqual(fetch.call_count, len(replies))
            self.assertTrue(all(c.kwargs["deadline"] == deadline for c in fetch.call_args_list))
        one_sided = Mock(side_effect=[[bar(ENTRY, 100)], [bar(EXIT, 65)], [bar(20261009, 102)]])
        self.assertFalse(site_pairs.retrieve(one_sided, CODE, requested, NOW, deadline, windows))

    def test_bounded_partial_retries_use_overlapping_day_strict_volume_and_shared_deadline(self):
        import time
        windows = {(ENTRY, EXIT), (EXIT, 20261015), (20261015, 20261022), (20261022, 20261029)}
        requested = {ENTRY: False, EXIT: True, 20261015: True, 20261022: True, 20261029: True}
        fetch = Mock(return_value=None)
        site_pairs.retrieve(fetch, CODE, requested, NOW, time.monotonic() - 1, windows)
        fetch.assert_not_called()
        site_pairs.retrieve(fetch, CODE, requested, NOW, time.monotonic() + 10, windows)
        self.assertLessEqual(fetch.call_count, 4)
        for c in fetch.call_args_list:
            for day, traded in c.kwargs["required"].items():
                self.assertEqual(traded, requested[day])

    def test_shared_date_is_always_an_exit_even_if_it_is_also_the_next_entry(self):
        p1 = dict(entry_date=ENTRY, exit_date=EXIT, market="US", strategy_id="x", snapshot_id="x",
                  prospective=True, baskets=dict(selected={"holdings":[dict(code=CODE, status="missing_exit")]}))
        p2 = dict(p1, entry_date=EXIT, exit_date=20261015)
        for rows in ([p1, p2], [p2, p1]):
            self.assertEqual(site_pairs.required(rows, {})[CODE], {ENTRY: False, EXIT: True, 20261015: True})


if __name__ == "__main__":
    unittest.main()
