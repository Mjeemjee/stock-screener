"""Pure tests for the paper-only OHLCV grammar. No network and no model calls."""
from copy import deepcopy
import json
from math import log
from statistics import fmean
from unittest import TestCase
from unittest.mock import Mock

from screener.research_lab import digest
from scripts import mining_signals as ms, site_evolution as ev, evolution_signals as core
from scripts.test_evolution import Synthetic


def term(name="money_flow", days=5):
    return dict(name=name,days=days)


def solo(name="money_flow", days=5):
    return dict(op="solo",terms=[term(name,days)])


def specs(items):
    return {digest(s):s for s in items}


class Grammar(TestCase):
    def test_strict_canonical_expressions(self):
        good = dict(op="mean",terms=[term("high_hold"),term("money_flow")])
        self.assertTrue(ms.verify_spec(good))
        self.assertTrue(ms.verify_spec(solo()))
        bad = [None, [], {}, dict(good,note="text"),dict(good,op="inverse"),
               dict(good,terms=list(reversed(good["terms"]))),dict(good,terms=tuple(good["terms"])),
               dict(good,terms=[term(),term(days=12)]),dict(good,terms=[term()]),
               dict(good,terms=[term(),term(),term()]),dict(good,op="solo"),
               dict(op="solo",terms=[dict(term(),url="external")]),
               dict(op="solo",terms=[good]),solo("future_open"),solo("money_flow "),
               solo(days=False),solo(days=5.0),solo(days="5"),solo(days=0),solo(days=61)]
        for value in bad:
            with self.subTest(value=value),self.assertRaises(ValueError):
                ms.verify_spec(value)

    def test_complete_deck_is_finite_unique_and_exhausts_without_recycling(self):
        deck = ms._deck()
        self.assertEqual(len(deck),3072)
        self.assertEqual(len(set(deck)),len(deck))
        table = specs(ms._spec(r) for r in deck)
        self.assertEqual(len(table),len(deck))
        self.assertEqual(sum(s["op"]=="solo" for s in table.values()),48)
        for key,spec in table.items():
            self.assertTrue(ms.verify_spec(spec))
            self.assertEqual(key,digest(spec))
        no_calls = Mock(side_effect=AssertionError("No untried formula"))
        status = ms.propose([],no_calls,generation=999,parent=None,seen=table)
        self.assertEqual(status,dict(candidates=[],pick=None))
        no_calls.assert_not_called()
        last = table.pop(next(reversed(table)))
        self.assertEqual(ms.generate(generation=999,parent=None,seen=table),[last])

    def test_feedback_preserves_one_mechanism_and_still_explores(self):
        original = ms.generate(generation=1,parent=None,seen={})
        self.assertEqual(len(original),4)
        archive = specs(original)
        for generation in range(2,12):
            parent = next(reversed(archive.values()))
            batch = ms.generate(generation=generation,parent=parent,seen=archive)
            self.assertEqual(batch,ms.generate(generation=generation,parent=parent,seen=archive))
            self.assertEqual(len(batch),4)
            self.assertEqual(len(specs(batch)),4)
            self.assertFalse(archive.keys() & specs(batch).keys())
            self.assertEqual([ms.is_child(s,parent) for s in batch],[True,True,False,False])
            for child in batch[:2]:
                self.assertTrue(any(t in parent["terms"] for t in child["terms"]))
                self.assertEqual(len(child["terms"]),2)
            self.assertNotEqual(batch,ms.generate(generation=generation,parent=None,seen=archive))
            archive.update(specs(batch))
        self.assertLessEqual(len(ms._history(original[0],archive)),13)
        self.assertIn(original[0],ms._history(original[0],archive))
        self.assertNotIn(original[-1],ms._history(original[0],archive))

    def test_recency_is_not_a_global_reset_and_invalid_identity_fails(self):
        a,b = solo(),solo("overnight")
        for generation,parent,seen in [(0,None,{}),(False,None,{}),(1,a,{}),(1,None,{"x":a}),
                                       (1,None,{digest(a):b}),(1,None,{digest(a):dict(a,extra=0)})]:
            with self.subTest(generation=generation),self.assertRaises(ValueError):
                ms.generate(generation=generation,parent=parent,seen=seen)

    def test_atom_arithmetic_and_flat_window(self):
        # Last three daily closes 101, 99, 100. Shares 1, 3, 2.
        bars = [[i,100,100,100,100,1] for i in range(61)]
        for name in ms.NAMES:
            for n in ms.DAYS:
                self.assertEqual(ms._value(bars,name,n),0.)
        bars[-3:] = [[58,100,102,100,101,1],[59,100,101,99,99,3],[60,100,100,98,100,2]]
        expected = dict(money_flow=-1/6,volume_tilt=0.,range_ease=-1.,
                        low_reclaim=100/98-1,high_hold=100/102-1,
                        overnight=(log(100/101)+log(100/99))/3,
                        loss_shape=-.5,
                        vwap_discount=1-100/((101+3*(299/3)+2*(298/3))/6))
        for name,wanted in expected.items():
            self.assertAlmostEqual(ms._value(bars,name,3),wanted)
        self.assertEqual(ms._rank({"US.X":.1,"US.Y":.1}),{"US.X":2,"US.Y":2})

    def test_price_and_share_units_do_not_change_signals(self):
        p = Synthetic("US")
        bars = p.prices[p.codes[0]][:61]
        for name in ms.NAMES:
            for n in ms.DAYS:
                scaled = [[r[0],*[v*8 for v in r[1:5]],r[5]*.25] for r in bars]
                self.assertAlmostEqual(ms._value(bars,name,n),ms._value(scaled,name,n))
                edited = deepcopy(bars)
                start = -2*n-1 if name=="range_ease" else -n-1
                if len(bars) + start > 0:
                    edited[start-1][4] *= 1.5
                    self.assertEqual(ms._value(bars,name,n),ms._value(edited,name,n))


class Mining(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Synthetic("US")
        cls.cutoff = cls.p.day[91]
        cls.rows = cls.p.training(ev.new_book(),cls.cutoff)
        cls.cfg = dict(generation=1,parent=None,seen={},cutoff=cls.cutoff)

    def test_proposed_rankings_match_replayed_holdings_and_join_no_unsealed_frame(self):
        history = deepcopy(self.rows)
        observed = []
        def frame(name):
            observed.append(name)
            return self.p.frame(name)
        report = ms.propose(self.rows,frame,**self.cfg)
        self.assertEqual(self.rows,history)
        self.assertEqual(observed,[row["id"] for row in self.rows])
        self.assertEqual(json.loads(json.dumps(report,allow_nan=False)),report)
        candidates = report["candidates"]
        self.assertEqual([c["spec"] for c in candidates],
                         ms.generate(generation=1,parent=None,seen={}))
        for c in candidates:
            self.assertEqual(set(c),set("spec key delta ic changed similarity blockers".split()))
            self.assertEqual(c["key"],digest(c["spec"]))
            self.assertTrue(set(c["blockers"])<=set(ms.BLOCKERS))
            effects,changed = [],0
            for r in self.rows:
                held = ms.select(self.p.frame(r["id"]),c["spec"])
                self.assertEqual(len(set(held)),10)
                base = r["baskets"][core.BASE]
                changed += int(set(held)!=set(base))
                effects.append(fmean(r["returns"][x] for x in held)
                               - fmean(r["returns"][x] for x in base))
            self.assertAlmostEqual(c["delta"],fmean(effects))
            self.assertEqual(c["changed"],changed)
        best = max((c for c in candidates if not c["blockers"]),default=None,key=lambda c:(c["delta"],c["ic"]))
        self.assertEqual(report["pick"],best["key"] if best else None)

    def test_returns_cannot_change_formula_identity_or_expand_search(self):
        rows = deepcopy(self.rows)
        for r in rows:
            r["returns"] = dict.fromkeys(r["returns"],0.)
            r["evidence"] = digest(r["returns"])
        self.assertEqual(ms.propose(rows[:-1],None,**self.cfg),dict(candidates=[],pick=None))
        out = ms.propose(rows,self.p.frame,**self.cfg)
        self.assertIsNone(out["pick"])
        self.assertEqual([c["spec"] for c in out["candidates"]],
                         ms.generate(generation=1,parent=None,seen={}))
        for c in out["candidates"]:
            self.assertEqual(c["delta"],0)
            self.assertIsNone(c["ic"])
            self.assertIn("weak_rank",c["blockers"])
            self.assertIn("no_gain",c["blockers"])
        self.assertTrue(json.dumps(out,allow_nan=False))

    def test_synthetic_positive_labels_and_exploration_child(self):
        # Deliberately artificial returns. This tests the positive branch only.
        rows = deepcopy(self.rows)
        first = ms.generate(generation=1,parent=None,seen={})
        parent = first[0]
        expected = ms.generate(generation=2,parent=parent,seen=specs(first))
        for row in rows:
            f = self.p.frame(row["id"])
            scores = ms._Panel(f).score(expected[0])
            row["returns"] = {k:(v-40)/4 for k,v in scores.items()}
            row["evidence"] = digest(row["returns"])
        report = ms.propose(rows,self.p.frame,generation=2,parent=parent,seen=specs(first),cutoff=self.cutoff)
        self.assertEqual([c["spec"] for c in report["candidates"]],expected)
        self.assertEqual(report["pick"],digest(expected[0]))
        self.assertAlmostEqual(report["candidates"][0]["ic"],1.)
        self.assertEqual(report["candidates"][0]["blockers"],[])

    def test_reject_contaminated_frames_and_future_dates(self):
        frame = self.p.frame(self.rows[0]["id"])
        code = self.p.codes[0]
        for mode in ("bad_close","future_open","changed_feature","missing","infinite"):
            bad = deepcopy(frame)
            if mode=="bad_close":
                bad["bars"][code][-1][4] = -1.
            if mode=="future_open":
                bad["bars"][code][-1][0] = self.p.day[110]
            if mode=="changed_feature":
                bad["panel"][code]["breakout"] += .5
            if mode=="missing":
                del bad["bars"][code]
            if mode=="infinite":
                bad["bars"][code][-1][1] = float("inf")
            with self.subTest(mode=mode),self.assertRaises(ValueError):
                ms.select(bad,solo())
        no_calls = Mock(side_effect=AssertionError("Rejected before reading any frame"))
        with self.assertRaises(ValueError):
            ms.propose(self.rows,no_calls,**dict(self.cfg,cutoff=self.p.day[90]))
        future = deepcopy(self.rows)
        future[-1]["exit"] = self.p.day[92]
        with self.assertRaises(ValueError):
            ms.propose(future,no_calls,**self.cfg)
        duplicate = deepcopy(self.rows)
        duplicate[-1]["id"] = duplicate[-2]["id"]
        with self.assertRaises(ValueError):
            ms.propose(duplicate,no_calls,**self.cfg)
        no_calls.assert_not_called()

    def test_incomplete_changed_labels_and_swapped_controls_rejected(self):
        for error in ("evidence","missing","nan","clock","control","symbol"):
            rows = deepcopy(self.rows)
            x = rows[0]
            code = self.p.codes[0]
            if error=="evidence":
                x["returns"][code] += .1
            elif error=="missing":
                del x["returns"][code]
            elif error=="nan":
                x["returns"][code] = float("nan")
            elif error=="control":
                x["baskets"][core.BASE].reverse()
            elif error=="symbol":
                x["returns"]["HK.00001"] = x["returns"].pop(code)
            elif error=="clock":
                x["id"] = f"US_{self.p.day[68]}"
            with self.subTest(error=error), self.assertRaises(ValueError):
                ms.propose(rows,self.p.frame,**self.cfg)

    def test_duplicate_negative_correlation_and_parent_restrictions(self):
        # Negative correlation is also redundant. Duplicates compare sets,
        # not rank order, and ten changed dates/18 valid correlations are needed.
        def measure(points,child):
            return ms._candidate(solo(),0,[[v] for v in points],child)
        base = (.05,.1,True,[.4],[False],.01)
        self.assertEqual(measure([base]*20,True)["blockers"],[])
        blocked = (.049,.02,False,[-.85],[True],.05)
        self.assertEqual(measure([blocked]*20,True)["blockers"],list(ms.BLOCKERS))
        self.assertNotIn("weaker_parent",measure([blocked]*20,False)["blockers"])
        self.assertIn("weak_rank",measure([base]*17+[(1,None,True,[0],[False],.1)]*3,False)["blockers"])
        self.assertNotIn("weak_rank",measure([base]*18+[(1,None,True,[0],[False],.1)]*2,False)["blockers"])
        one = (.07,.2,True,[.3],[True],.01)
        self.assertNotIn("duplicate",measure([one]*19+[base],False)["blockers"])
