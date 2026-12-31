"""Deterministic training-only attribution fixtures, no network or archived data required."""
from copy import deepcopy
import json
from statistics import fmean
from unittest import TestCase

from screener.research_lab import digest
from screener.risk import exchange_calendar
from scripts.evolution_diagnostic import diagnostic, verify_diagnostic
from scripts.evolution_signals import BASE, ROOTS

PICK = ROOTS[0]


class DiagnosticTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cal = exchange_calendar("US")
        cls.days = [int(d.strftime("%Y%m%d")) for d in cal.sessions_in_range("2025-01-02", "2025-12-31")]

    def panel(self, deltas=None, stride=5):
        common = [f"US.C{i:02}" for i in range(38)]
        result = []
        for i, delta in enumerate(deltas if deltas is not None else [1] * 20):
            start = stride*i + 1
            returns = dict.fromkeys(common, 0.)
            returns.update({"US.ADD": delta*10, "US.OUT": 0.})
            b = {PICK: common[:9]+["US.ADD"], BASE:common[:9]+["US.OUT"]}
            result.append(dict(id="US_"+str(self.days[start-1]), entry=self.days[start],
                               exit=self.days[start+5], returns=returns, baskets=b,
                               grades={PICK:dict(delta=delta)}, evidence=digest(returns)))
        return result

    def summarize(self, rows, pick=PICK):
        cycle = dict(pick=pick, candidates=[dict(key=PICK,delta=fmean(r["grades"][PICK]["delta"] for r in rows))],
                     start=rows[0]["entry"], end=rows[-1]["exit"])
        v = diagnostic(rows,pick,cutoff=cycle["end"])
        self.assertEqual(json.loads(json.dumps(v,allow_nan=False)),v)
        verify_diagnostic(v,"US",cycle)
        return v

    @staticmethod
    def edit(row, gain, loss):
        row["returns"].update({"US.ADD":gain,"US.OUT":loss,"US.C01":37.})
        row["evidence"] = digest(row["returns"])
        row["grades"][PICK]["delta"] = (gain-loss)/10

    def test_observation_does_not_rerank_or_change_inputs(self):
        rows = self.panel()
        copy = deepcopy(rows)
        v = self.summarize(rows)
        self.assertEqual(rows,copy)
        self.assertEqual(v["code"],"US.ADD")
        self.assertEqual(v["delta"],1)
        self.assertEqual(v["share"],1)
        self.assertEqual(v["without"],0)
        self.assertEqual(v["worst"],1)
        self.assertEqual(v["remaining"],19)
        self.assertEqual((v["entry"],v["exit"]),(rows[0]["entry"],rows[0]["exit"]))

    def test_avoided_loss_is_a_positive_contribution_no_renormalization(self):
        rows = self.panel()
        for row in rows:
            self.edit(row,-5,-15)
        v = self.summarize(rows)
        self.assertEqual(v["code"],"US.OUT")
        self.assertEqual((v["delta"],v["contribution"],v["share"],v["without"]),(1,1.5,1.5,-.5))

    def test_sums_contributions_across_rows_not_single_outlier(self):
        rows = self.panel()
        for row in rows:
            self.edit(row,10,-2)
        self.edit(rows[0],-55,-40)
        v = self.summarize(rows)
        self.assertEqual(v["code"],"US.ADD")
        self.assertAlmostEqual(v["contribution"],135/200)
        self.assertAlmostEqual(v["without"],78/200)
        self.assertAlmostEqual(v["share"],135/213)

    def test_nonpositive_denominator_is_null_and_ties_are_stable(self):
        for a,b in [(1,1),(1,2)]:
            rows = self.panel()
            for r in rows:
                self.edit(r,a,b)
            self.assertIsNone(self.summarize(rows)["share"])
        for r in rows:
            self.edit(r,5,-5)
        v = self.summarize(rows)
        self.assertEqual((v["code"],v["share"]),("US.ADD",.5))

    def test_stock_that_switches_sides_has_only_one_signed_contribution(self):
        rows = self.panel()
        for r in rows[:10]:
            self.edit(r,20,-5)
        for r in rows[10:]:
            self.edit(r,18,15)
            r["baskets"][PICK],r["baskets"][BASE] = r["baskets"][BASE],r["baskets"][PICK]
            r["grades"][PICK]["delta"] = -.3
        v = self.summarize(rows)
        self.assertEqual(v["code"],"US.OUT")
        self.assertAlmostEqual(v["contribution"],1)
        self.assertAlmostEqual(v["without"],.1)

    def test_all_negative_net_contributions_leave_top_contributor_undefined(self):
        rows = self.panel()
        for r in rows:
            self.edit(r,-2,2)
        v = self.summarize(rows)
        self.assertEqual(v["delta"],-.4)
        self.assertEqual(v["worst"],-.4)
        self.assertIsNone(v["code"])
        self.assertIsNone(v["share"])
        self.assertIsNone(v["without"])

    def test_decimal_cancellation_never_becomes_a_large_positive_share(self):
        rows = self.panel([0]*20)
        for r,pair in zip(rows,[(.1,-.1),(.2,0),(-.3,.1)]):
            self.edit(r,*pair)
        v = self.summarize(rows)
        self.assertEqual(v["delta"],0)
        for k in ("code","contribution","share","without"):
            self.assertIsNone(v[k])

    def test_control_treats_reordered_baskets_as_zero_advantage(self):
        rows = self.panel()
        for r in rows:
            r["baskets"][PICK] = r["baskets"][BASE][::-1]
            r["grades"][PICK]["delta"] = 0
        for pick in (PICK,BASE):
            v = self.summarize(rows,pick)
            self.assertEqual((v["delta"],v["worst"]),(0,0))
            for k in ("code","contribution","share","without"):
                self.assertIsNone(v[k])

    def test_uses_all_starting_points_and_only_strict_overlaps(self):
        # 9 contiguous high-gain rows. Removing anchor 7 removes exactly 3..11.
        # Adjacent 2 and 12 remain. A greedy non-overlap-only scan misses anchor 7.
        rows = self.panel([3 if 3 <= i <= 11 else -1 for i in range(20)],stride=1)
        v = self.summarize(rows)
        self.assertEqual(v["remaining"],11)
        self.assertEqual((v["entry"],v["exit"]),(rows[7]["entry"],rows[7]["exit"]))
        self.assertEqual(v["worst"],-1)

    def test_future_labels_duplicate_frames_mixed_markets_and_bad_prices_rejected(self):
        rows = self.panel()
        cutoff = rows[-1]["exit"]
        invalid = []
        for key,val in [("id", rows[0]["id"]),("id","HK_20250110"),("entry",rows[0]["entry"]),
                        ("exit",self.days[-1]),("evidence","x"*64)]:
            bad = deepcopy(rows)
            bad[-1][key] = val
            invalid.append(bad)
        for value in (None, float("nan"), float("inf"), True, "bad"):
            bad = deepcopy(rows)
            bad[-1]["returns"]["US.OUT"] = value
            invalid.append(bad)
        bad = deepcopy(rows)
        bad[-1]["baskets"][PICK][-1] = "US.C01"
        invalid.append(bad)
        bad = deepcopy(rows)
        bad[-1]["grades"][PICK]["delta"] = 12
        invalid.append(bad)
        bad = deepcopy(rows)
        bad[0]["exit"] = self.days[5]
        invalid.append(bad)
        for bad in [rows[:-1], *invalid]:
            with self.assertRaises(ValueError):
                diagnostic(bad,PICK,cutoff=cutoff)
        with self.assertRaises(ValueError):
            diagnostic(rows,PICK,cutoff=rows[-2]["exit"])

    def test_cutoff_checked_before_price_access_and_all_labels_bound_to_selected_slice(self):
        rows = self.panel()
        cutoff = rows[-2]["exit"]
        del rows[0]["returns"]
        with self.assertRaisesRegex(ValueError,"interval"):
            diagnostic(rows,PICK,cutoff=cutoff)
        rows = self.panel()
        rows[-1]["returns"]["US.C36"] = -5
        with self.assertRaisesRegex(ValueError,"labels changed"):
            diagnostic(rows,PICK,cutoff=rows[-1]["exit"])

    def test_invalid_public_summary_rejected(self):
        rows = self.panel()
        good = self.summarize(rows)
        cycle = dict(pick=PICK,candidates=[dict(key=PICK,delta=1)],start=rows[0]["entry"],end=rows[-1]["exit"])
        for k,v in [("code","HK.00123"),("delta",3),("share",1.2),("worst",float("nan")),
                    ("entry",self.days[0]),("exit",self.days[-1]),("contribution",0),
                    ("without",1),("remaining",20),("remaining",False),("unapproved","payload")]:
            with self.subTest(k=k),self.assertRaises(ValueError):
                verify_diagnostic(dict(good,**{k:v}),"US",cycle)
