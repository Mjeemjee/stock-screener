"""Offline checks for prospective published entries and single-provider settlement."""
from copy import deepcopy
from datetime import datetime, timezone
import time
import unittest
from unittest.mock import patch

from screener.tracking import write_json
from scripts import site_pairs, site_tracking as site, study_quotes, test_site_pairs as fixtures
from scripts.test_site_pairs import ENTRY, EXIT, NOW, CODE, bar, first, selected


class PublishedOpenings(unittest.TestCase):
    def setUp(self):
        f = self.fixture = fixtures.FormalPair()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.pool([bar(ENTRY,100)])
        self.prior,_ = f.run_once(None, now=datetime(2026,10,2,22,tzinfo=timezone.utc))
        write_json(f.prev/"tracking.json",self.prior)
        self.revised = [bar(ENTRY,99),bar(EXIT,103)]
        f.pool(self.revised)

    def test_conflict_survives_rollover_and_empty_provider_then_settles_exactly(self):
        f = self.fixture
        baseline = deepcopy(self.prior)
        missing,fetch = f.run_once(None)
        self.assertEqual(first(missing), dict(code=CODE,status="missing_exit",return_pct=None,
                         entry_price=100,entry_conflict=dict(recorded=100,observed=[99])))
        self.assertIsNone(selected(missing)["return_pct"])
        self.assertGreater(missing["history_refresh"]["entry_conflicts"],0)
        self.assertEqual(fetch.call_args.kwargs["required"],{ENTRY:False,EXIT:True})
        self.assertEqual(baseline,self.prior)
        write_json(f.prev/"tracking.json",missing)
        f.pool([])
        lost,_ = f.run_once(None)
        self.assertEqual(first(lost),first(missing))
        write_json(f.prev/"tracking.json",lost)
        f.pool(self.revised)
        repaired,_ = f.run_once([bar(ENTRY,100),bar(EXIT,101)])
        self.assertEqual(first(repaired)["entry_price"],100)
        self.assertEqual(first(repaired)["exit_price"],101)
        self.assertNotIn("entry_conflict",first(repaired))
        self.assertTrue(selected(repaired)["complete"])
        write_json(f.prev/"tracking.json",repaired)
        repeated,_ = f.run_once(None)
        self.assertEqual(selected(repeated),selected(repaired))

    def test_matching_entry_without_its_exit_cannot_fix_a_different_opening(self):
        f = self.fixture
        write_json(f.cache,dict(code=CODE,bars=[bar(ENTRY,100)],single_source=True))
        report,_ = f.run_once([bar(EXIT,103)])
        self.assertEqual(first(report)["status"],"missing_exit")
        self.assertEqual(first(report)["entry_price"],100)
        self.assertIsNone(selected(report)["return_pct"])
        self.assertEqual(first(report)["entry_conflict"],dict(recorded=100,observed=[99]))

    def test_conflict_reported_before_exit_preserves_pending_price(self):
        f = self.fixture
        report,_ = f.run_once(None,now=datetime(2026,10,5,22,tzinfo=timezone.utc))
        self.assertEqual(first(report)["status"],"pending")
        self.assertEqual(first(report)["entry_price"],100)
        self.assertEqual(first(report)["entry_conflict"]["observed"],[99])

    def test_alternate_uses_original_deadline_and_never_crosses_volume_dispute(self):
        f = self.fixture
        with patch.object(study_quotes,"fetch_bars",return_value=self.revised), \
                patch.object(study_quotes,"_yahoo",return_value=[bar(ENTRY,100),bar(EXIT,101)]) as reply:
            result = site.settle(f.archive,f.prev,f.data,now=NOW)
        self.assertEqual((first(result)["entry_price"],first(result)["exit_price"]),(100,101))
        self.assertEqual(reply.call_args.args[:2],(CODE,{ENTRY:False,EXIT:True}))
        node = site.load(next((f.archive/"prices").glob("*.json")))
        self.assertEqual(node["settlement_alternate"],[bar(ENTRY,100),bar(EXIT,101)])
        f.pool([bar(ENTRY,100,0),bar(EXIT,101)])
        # Once a complete pair was verified and sealed, later quotes cannot
        # retroactively delete it (even after a failed public deployment).
        recovered,_ = f.run_once(None)
        self.assertEqual(first(recovered),first(result))

    def test_dispute_before_first_complete_settlement_stays_pending(self):
        f = self.fixture
        f.pool([bar(ENTRY,100,0),bar(EXIT,101)])
        write_json(f.cache,dict(code=CODE,bars=self.revised,single_source=True,
                               settlement_alternate=[bar(ENTRY,100),bar(EXIT,101)]))
        conflict,_ = f.run_once(None)
        self.assertIsNone(first(conflict)["return_pct"])
        self.assertEqual(first(conflict)["entry_price"],100)

    def test_expired_or_matching_open_does_not_start_a_second_request(self):
        with patch.object(study_quotes,"_yahoo") as fetch:
            for recorded,timeout in [({ENTRY:{100}},-1),({ENTRY:{99}},10)]:
                self.assertFalse(site_pairs.alternate_reply(self.revised,CODE,{ENTRY:False,EXIT:True},
                        NOW,time.monotonic()+timeout,recorded))
            fetch.assert_not_called()
