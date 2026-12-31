"""Offline replay regression. The quotes and profits below are synthetic."""
from copy import deepcopy
from datetime import timedelta
from unittest import TestCase

from screener.research_lab import digest
from scripts import evolution_replay as replay, site_evolution as ev, site_mining as mining
from scripts.test_evolution import Synthetic
from scripts.test_site_mining import example


def resign(row):
    row["id"] = digest({k:v for k,v in row.items() if k!="id"})


class BoundPool:
    """Reconstruct the old settlement envelope around the deterministic fixtures."""
    training = ev.Panels.training

    def __init__(self,raw):
        self.raw, self.market = raw, raw.market
        self.old = []
        self.snaps = {}
        for r in raw.prior_rows(raw.day[110],raw.day[97]):
            h = r["pool"]["holdings"]
            for v in h:
                sell = (1+v["return_pct"]/100)*100*1.0015/.9985
                v.update(status="matured",entry_price=100.,exit_price=sell)
            r["pool"].update(complete=True,known_count=len(h),count=len(h))
            r.update(due=True,benchmark_pct=.1,frozen_at=raw.frame(r["input_id"])["frozen_at"])
            self.old.append(r)

    def prior_rows(self,cutoff,before):
        for r in self.old:
            if r["entry_date"]<before and r["exit_date"]<=cutoff:
                yield r

    def frame(self,name):
        return self.snaps[name] if name in self.snaps else self.raw.frame(name)


class ReplayTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p,cls.b,cls.now = example("US",True)

    def setUp(self):
        self.panels = BoundPool(self.p)
        self.book = deepcopy(self.b)

    def primary_only(self):
        self.book.pop("mining")
        self.book["cycles"] = self.book["cycles"][:1]
        return self.book["cycles"][0]

    def audit(self,**options):
        return replay.audit_book(self.book,self.panels,self.now,**options)

    def test_primary_and_formula_replay_with_parent_and_embargo(self):
        original = deepcopy(self.book)
        self.assertEqual(self.audit(),dict(cycles=len(self.book["cycles"]),rounds=2))
        self.assertEqual(self.book,original)
        self.assertEqual(self.audit(since_cycles=len(self.book["cycles"]),since_rounds=1),dict(cycles=0,rounds=1))
        with self.assertRaises(ValueError):
            self.audit(since_cycles=-1)

    def test_refuses_rehashed_training_statistics_and_false_pair_gate(self):
        c = self.primary_only()
        saved = deepcopy(c)
        for failure in ("independent","candidate","missing","order","source","pairs","similarity","bad_diagnostic"):
            c.clear()
            c.update(deepcopy(saved))
            if failure=="independent":
                c["independent"] = 20
            elif failure=="candidate":
                c["candidates"][0]["delta"] += .1
            elif failure=="similarity":
                c["candidates"][0]["similarity"] = -.99
            elif failure=="bad_diagnostic":
                c["diagnostic"]["worst"] -= .02
            elif failure=="order":
                c["inputs"][3:5] = reversed(c["inputs"][3:5])
            elif failure=="missing":
                c["inputs"][3] = "US_20230201"
            elif failure=="source":
                c["source"] = "0"*64
            else:
                c["generation"] = 2
            resign(c)
            with self.subTest(failure=failure),self.assertRaises(ValueError):
                self.audit()

    def test_late_fill_inserts_no_row_into_a_previous_cycle(self):
        self.book = ev.new_book()
        p=self.panels
        delayed=p.old.pop(8)
        # Before this interior gap arrived, the twentieth row came from an
        # earlier date. Both are eligible by date at the original cutoff.
        extra=deepcopy(p.old[-1])
        ix=65
        extra.update(input_id="US_"+str(self.p.day[ix]),entry_date=self.p.day[ix+1],
                     exit_date=self.p.day[ix+6],frozen_at=self.p.t(ix).isoformat())
        p.old.append(extra)
        ev.fit(self.book,p,self.p.day[96],self.p.t(96))
        c,=self.book["cycles"]
        self.assertIn(extra["input_id"],c["inputs"])
        self.assertNotIn(delayed["input_id"],c["inputs"])
        p.old.insert(8,delayed)
        current=p.training(self.book,self.p.day[91])
        self.assertIn(delayed["input_id"],[r["id"] for r in current])
        self.assertNotIn(extra["input_id"],[r["id"] for r in current])
        self.assertEqual(self.audit(),dict(cycles=1,rounds=0))
        p.old.pop()
        with self.assertRaises(ValueError):
            self.audit()

    def test_historical_price_fee_date_and_raw_features_must_agree(self):
        self.primary_only()
        for failure in ("cost","date","feature","duplicate","clock","missing"):
            self.panels=BoundPool(self.p)
            r=self.panels.old[0]
            fill=r["pool"]["holdings"][0]
            if failure=="cost":
                fill["exit_price"]+=1.
            elif failure=="date":
                r["entry_date"]=self.p.day[85]
            elif failure=="clock":
                r["frozen_at"]=self.p.t(82).isoformat()
            elif failure=="duplicate":
                r["pool"]["holdings"][1]["code"]=fill["code"]
            elif failure=="missing":
                r["pool"]["complete"]=False
            else:
                name=r["input_id"]
                altered=deepcopy(self.p.frame(name))
                altered["panel"][fill["code"]]["reversal3"]+=.02
                self.panels.snaps[name]=altered
            with self.subTest(failure=failure),self.assertRaises(ValueError):
                self.audit()

    def test_side_replays_scores_even_after_self_consistent_resigning(self):
        lab=self.book["mining"]
        r=lab["rounds"][-1]
        old=r["id"]
        r["candidates"][0]["similarity"]*=.99
        resign(r)
        for trial in lab["trials"]:
            if trial["round"]==old:
                trial["round"]=r["id"]
                resign(trial)
        with self.assertRaises(ValueError):
            self.audit(since_cycles=len(self.book["cycles"]),since_rounds=1)

    def test_post_deadline_basis_replays_before_and_after_late_result(self):
        b=self.book
        lab=b["mining"]
        lab["rounds"]=lab["rounds"][:1]
        lab["trials"]=lab["trials"][:4]
        gap=lab["trials"][1]["decision"]
        late=b["results"].pop(gap)
        # The original test generator had already fitted later primary cycles.
        # Audit only formula generations while the simulated gap is absent.
        # Once the label returns, verify all original primary cycles too.
        i=138
        stamp=self.p.t(i)+timedelta(seconds=4)
        stage=ev.select_period(b,self.panels,self.p.day[i],dict(id="7"*24,
                frozen_at=self.p.t(i).isoformat()),lambda:stamp)
        self.now=stamp+timedelta(seconds=1)
        self.assertIn(mining.run(b,self.panels,stage,lambda:self.now),("locked","rejected"))
        self.assertTrue(b["mining"]["unresolved"])
        before=deepcopy(b["mining"])
        self.assertEqual(self.audit(since_cycles=len(b["cycles"]))["rounds"],2)
        b["results"][gap]=late
        self.assertEqual(self.audit()["rounds"],2)
        self.assertEqual(b["mining"],before)

    def test_empty_hk_book_and_missing_old_optional_diagnostic(self):
        p=Synthetic("HK")
        self.assertEqual(replay.audit_book(ev.new_book(),p,p.t(96)),dict(cycles=0,rounds=0))
        c=self.primary_only()
        c.pop("diagnostic")
        resign(c)
        self.assertEqual(self.audit()["cycles"],1)



class ReceiptTests(TestCase):
    def setUp(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from scripts import evolution_receipt
        from screener.tracking import write_json
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.prior = self.root/"old"
        self.published = self.root/"published"
        self.staged = self.root/"new"
        self.receipt = evolution_receipt
        self.old = ev.initial()
        self.input = "US_20261015"
        self.old["books"]["US"].update(cycles=[dict(inputs=[self.input])],
                                      decisions=[dict(input=self.input,entry=20261016)])
        self.state = deepcopy(self.old)
        self.state["audit"] = [dict(extra=True)]
        self.write = write_json
        self.file = self.staged/"research/inputs"/(self.input+".json")
        self.write(self.file,dict(v=1))
        self.write(self.prior/ev.STATE,dict(state=self.old,hash=digest(self.old)))
        self.registry = {"inputs":{self.input:{"hash":"a"*64}},
                         "universes":{"US":{"members":[]}}}
        self.enterContext(patch.object(evolution_receipt.research,"load_state",return_value=self.registry))
        self.audit = self.enterContext(patch.object(replay,"audit_state",return_value={}))
        self.code = self.enterContext(patch.object(evolution_receipt,"_algorithm",return_value="one"))

    def check(self, expected):
        result = self.receipt.check(self.staged,self.prior,self.published,self.state,None)
        self.assertEqual(self.audit.call_args.kwargs["verified"],expected)
        self.assertEqual(result,self.receipt.fingerprint(self.staged,self.state))

    def test_only_use_published_receipt_after_verifying_original_inputs(self):
        self.check(None)
        self.write(self.published/ev.FILE,dict(replay_hash="a"*64))
        self.check(None)
        prior = self.receipt.fingerprint(self.staged,self.old)
        self.write(self.published/ev.FILE,dict(replay_hash=prior))
        self.check(self.old)
        self.registry["inputs"]["US_20261016"] = {"hash":"e"*64}
        self.check(self.old)
        self.code.return_value="two"
        self.check(None)
        self.code.return_value="one"
        self.registry["inputs"][self.input]["hash"]="b"*64
        self.check(None)
        self.registry["inputs"][self.input]["hash"]="a"*64
        self.write(self.file,dict(v=2))
        self.check(None)
        self.file.unlink()
        with self.assertRaises(ValueError):
            self.check(None)

    def test_receipt_cannot_authorize_rollback(self):
        prior = self.receipt.fingerprint(self.staged,self.old)
        self.write(self.published/ev.FILE,dict(replay_hash=prior))
        self.state["books"]["US"]["decisions"].clear()
        with self.assertRaises(ValueError):
            self.check(None)
        self.audit.assert_not_called()
