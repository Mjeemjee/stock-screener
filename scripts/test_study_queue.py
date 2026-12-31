"""Offline regressions for fixed-pool and lab quote rotation."""
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import study_queue as queue
from scripts.site_restore import inventory, guard_against_loss
from screener.tracking import instant

NOW = datetime(2027, 1, 12, tzinfo=timezone.utc)


class Turns(TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Offline")))
        self.arc = Path(self.enterContext(TemporaryDirectory()))
        self.needed = {f"{market}.{n:05d}": ({20270104:False, 20270111:True} if n<20 else {})
                       for market in ("HK","US") for n in range(40)}

    def issue(self, kind="research", *, limit=15, now=NOW):
        turn = []
        def attempt(code):
            if len(turn)>=limit:
                return queue.DEFERRED
            turn.append(code)
            return None
        result = queue.dispatch(self.arc, kind, self.needed, now, attempt, workers=1)
        self.assertEqual(result, [(code,None) for code in turn])
        return turn

    def test_eighty_codes_cover_markets_and_both_reasons_without_starvation(self):
        seen = set()
        for i in range(8):
            turn = self.issue(now=NOW+timedelta(days=i))
            self.assertEqual({c[:2] for c in turn[:2]}, {"US","HK"})
            self.assertEqual(len(set((c[:2],bool(self.needed[c])) for c in turn[:4])),4)
            seen.update(turn)
        self.assertEqual(set(self.needed), seen)

    def test_equal_time_one_slot_restarts_rotate_over_two_markets_and_tiers(self):
        only = [self.issue(limit=1)[0] for _ in range(4)]
        self.assertEqual(len(set((c[:2],bool(self.needed[c])) for c in only)),4)
        self.assertEqual(Counter(c[:2] for c in only), {"US":2,"HK":2})

    def test_no_request_no_charge_cold_start_and_old_attempts_pruned(self):
        self.assertEqual(self.issue(limit=0), [])
        self.assertFalse((self.arc/"research").exists())
        used = self.issue()
        path = self.arc/"research/fetch_attempts.json"
        self.assertEqual(list(json.loads(path.read_bytes())), used)
        self.needed = {used[0]:{}}
        self.issue(limit=0)
        self.assertEqual(json.loads(path.read_bytes()), {used[0]:NOW.isoformat()})
        self.needed.clear()
        self.issue()
        self.assertEqual(json.loads(path.read_bytes()), {})

    def test_one_market_does_not_waste_slots_or_repeat_names(self):
        self.needed = {c:r for c,r in self.needed.items() if c.startswith("US.")}
        turn = self.issue(limit=52)
        self.assertEqual(set(turn), set(self.needed))
        self.assertEqual(len(turn), len(self.needed))

    def test_worker_failure_and_success_count_but_deadline_does_not(self):
        self.needed = {"US.X":{}, "HK.12345":{}, "US.Y":{}}
        result = queue.dispatch(self.arc, "lab", self.needed, NOW, lambda c:
                 {"US.X":None, "HK.12345":([1],[1]), "US.Y":queue.DEFERRED}[c])
        self.assertEqual(dict(result), {"HK.12345":([1],[1]), "US.X":None})
        stamps = json.loads((self.arc/"lab/fetch_attempts.json").read_bytes())
        self.assertEqual(set(stamps), {"HK.12345","US.X"})
        self.assertTrue(all(instant(t)==NOW for t in stamps.values()))

    def test_private_sections_isolated_and_compatible_with_restore_and_fallback(self):
        original = self.issue("research")
        self.assertEqual(self.issue("lab"), original)
        self.assertFalse((self.arc/"fetch_attempts.json").exists())
        self.assertEqual(set(inventory(self.arc)), {"research/fetch_attempts.json","lab/fetch_attempts.json"})
        guard_against_loss(self.arc, self.arc/"legacy")
        with self.assertRaises(ValueError):
            queue.dispatch(self.arc, "../", self.needed, NOW, lambda code:None)

    def test_full_restore_round_trip_keeps_private_queue_and_continues_turns(self):
        from scripts.test_site_restore import RestoreTests
        probe = RestoreTests()
        self.addCleanup(probe.doCleanups)
        probe.setUp()
        for kind in ("research", "lab"):
            self.issue(kind, limit=4)
        files = {**probe.files, **{f.relative_to(self.arc).as_posix():f.read_bytes()
                                  for f in self.arc.rglob("fetch_attempts.json")}}
        saved = probe.bundle(1, files)
        for _ in range(2):
            self.assertEqual(probe.recover([saved])["artifact_id"],1)
        for kind in ("research","lab"):
            name = kind+"/fetch_attempts.json"
            self.assertEqual((probe.destination/name).read_bytes(), files[name])
            first = set(json.loads(files[name]))
            left = [4]
            def serve(code):
                left[0] -= 1
                return None if left[0]>=0 else queue.DEFERRED
            sent = queue.dispatch(probe.destination,kind,self.needed,NOW,serve,workers=1)
            self.assertEqual(len(sent),4)
            self.assertTrue(first.isdisjoint(c for c,_ in sent))
        self.assertFalse(list(probe.data.rglob("fetch_attempts.json")))

    def test_incomplete_worker_batch_cannot_replace_last_committed_order(self):
        self.issue()
        path = self.arc/"research/fetch_attempts.json"
        prior = path.read_bytes()
        def bad(code):
            raise ValueError("Rejected evidence")
        with self.assertRaises(ValueError):
            queue.dispatch(self.arc,"research",self.needed,NOW,bad)
        self.assertEqual(prior, path.read_bytes())
