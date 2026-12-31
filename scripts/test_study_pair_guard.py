from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest
from screener.tracking import freeze_snapshot, write_json
from screener import long_horizon as study,research_lab
from screener.factor_research import sealed
from scripts import study_reports as reports,study_long
FROZEN=datetime(2026,10,1,12,tzinfo=timezone.utc)
LATER=datetime(2026,10,12,22,tzinfo=timezone.utc)
EARLY=datetime(2026,10,2,22,tzinfo=timezone.utc)
A,E,CODE=20261001,20261008,"US.TEST"
def bar(day,price,vol=1000):
 return [day,price,price+1,price-1,price,vol]
def lab_case(root, mode):
 archive=root/'archive'; history=root/'history'; source=root/'previous'
 fixture=dict(generated_at=FROZEN.isoformat(), strategies=[
   dict(meta=dict(id=k,name=k),hits=[dict(code=CODE,name='test',original_market_rank=1)]) for k in ("trial","base")],
   lab=dict(trials=[dict(trial_id="trial",baseline_id="base",definition_hash="demo")]))
 freeze_snapshot(fixture,archive/"lab",frozen_at=FROZEN)
 early=[bar(A,100,0 if mode=="no_trade" else 1000)]
 write_json(history/"index.json",dict(indexes={"SPX":dict(bars=[bar(A,100),bar(E,103)])}))
 old={"observations":research_lab.observations(archive,{CODE:early},{},EARLY)}
 write_json(source/"lab.json",old)
 exact=[bar(A,99),bar(E,99)]
 if mode=="composite":
  write_json(archive/"prices/hash.json",dict(code=CODE,bars=[bar(A,100),bar(E,65)],settlement_bars=[bar(E,65)]))
 elif mode=="no_trade":
  write_json(history/"us.json",dict(stocks=[dict(code=CODE,bars=exact,single_source=True)]))
 elif mode=="conflict":
  write_json(archive/"prices/hash.json",dict(code=CODE,bars=[bar(A,100,0)],single_source=True))
  write_json(history/"us.json",dict(stocks=[dict(code=CODE,bars=exact,single_source=True)]))
 elif mode=="correct_pair":
  write_json(archive/"prices/hash.json",dict(code=CODE,bars=[bar(A,100),bar(E,99),bar(20261009,104)],settlement_bars=exact))
 elif mode=="no_prior":
  old={"observations":[]}
  write_json(archive/"prices/hash.json",dict(code=CODE,bars=[bar(A,100)],single_source=True))
  write_json(history/"us.json",dict(stocks=[dict(code=CODE,bars=[bar(E,65)],single_source=True)]))
 elif mode=="clean":
  write_json(archive/"prices/hash.json",dict(code=CODE,bars=exact,single_source=True))
 elif mode=="incomplete":
  write_json(archive/"prices/hash.json",dict(code=CODE,bars=[bar(A,100)],single_source=True))
  write_json(history/"us.json",dict(stocks=[dict(code=CODE,bars=[bar(E,65)],single_source=True)]))
 rows=reports._lab_rows(archive,history,old,LATER)
 return dict(first=old["observations"][0]["branch"]["holdings"][0] if old["observations"] else {},
             after=rows[0]["branch"]["holdings"][0],sealed=bool(list((archive/"lab/settled").glob("*.json"))))
def long_case(root,mode):
 archive=root/'archive'; history=root/'history'; prior=root/'previous'; out=root/'out'
 universe={"US":[dict(code=CODE)]}; up=root/"universe.json"; write_json(up,universe)
 directory=archive/"long_study"
 definition=dict(policy=study.POLICY,members=universe,engine=study.V2_ENGINE)
 sealed(directory/"definition.json",definition)
 key=study.digest(definition)
 payload=dict(generated_at=FROZEN.isoformat(),strategies=[],market="US",selected={k:[CODE] for k in study.VARIANTS},
              input_session=20260930,inputs={},definition_hash=key)
 record=freeze_snapshot(payload,directory,frozen_at=FROZEN)
 a,e=study.cohort_dates(record)
 after=study.calendar("US").session_close(str(e)).to_pydatetime()
 old,=study.evaluate([record],{CODE:[bar(a,100,0 if mode=="no_trade" else 100)]},{},root/"early",EARLY)
 write_json(prior/"long_research.json",dict(definition_hash=key,cohorts=[old],generated_at=EARLY.isoformat(),historical=[]))
 write_json(out/"tracking.json",dict(settled_through={"US":e}))
 write_json(history/"index.json",dict(indexes={"SPX":dict(bars=[bar(a,100),bar(e,103)])}))
 if mode=="composite":
  write_json(directory/"prices"/(CODE+".json"),dict(bars=[bar(a,100),bar(e,65)]))
 elif mode=="no_trade":
  write_json(history/"us.json",dict(stocks=[dict(code=CODE,bars=[bar(a,99),bar(e,99)],single_source=True)]))
 elif mode=="conflict":
  write_json(directory/"prices"/(CODE+".json"),dict(bars=[bar(a,100,0)],single_source=True))
  write_json(history/"us.json",dict(stocks=[dict(code=CODE,bars=[bar(a,99),bar(e,99)],single_source=True)]))
 elif mode=="clean":
  write_json(history/"us.json",dict(stocks=[dict(code=CODE,bars=[bar(a,99),bar(e,99)],single_source=True)]))
 elif mode=="incomplete":
  write_json(directory/"prices"/(CODE+".json"),dict(bars=[bar(a,100)]))
  write_json(history/"us.json",dict(stocks=[dict(code=CODE,bars=[bar(e,65)],single_source=True)]))
 with patch.object(study,"UNIVERSE",up),patch.object(study,"signal",return_value=({},dict(status="low"),{})):
  result=study_long.run(archive,history,prior,out,lambda:after,new_scan=False,refresh=False)
 row=result['cohorts'][0]
 return dict(first=old["baskets"]["combined"]["holdings"][0],
             after=row["baskets"]["combined"]["holdings"][0],sealed=bool(list((directory/"settled").glob("*.json"))))


class StudyPairGuard(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect",side_effect=AssertionError("Offline")))

    def case(self,fn,mode):
        with TemporaryDirectory() as tmp:
            return fn(Path(tmp),mode)

    def test_new_lab_and_long_results_require_a_whole_source(self):
        for fn in (lab_case,long_case):
            for mode in ("composite","incomplete","conflict"):
                with self.subTest(kind=fn.__name__,mode=mode):
                    r=self.case(fn,mode)
                    self.assertIsNone(r["after"]["return_pct"])
                    self.assertFalse(r["sealed"])

    def test_prior_no_trade_is_not_an_invitation_to_enter_retroactively(self):
        for fn in (lab_case,long_case):
            with self.subTest(kind=fn.__name__):
                r=self.case(fn,"no_trade")
                self.assertEqual(r["first"]["status"],"no_trade")
                self.assertEqual(r["after"],r["first"])

    def test_actual_adjusted_pair_decides_the_return_not_the_chart(self):
        for fn,mode in ((lab_case,"clean"),(lab_case,"correct_pair"),(long_case,"clean")):
            with self.subTest(kind=fn.__name__,mode=mode):
                r=self.case(fn,mode)
                self.assertEqual(r["after"]["return_pct"],-.299551)
                self.assertTrue(r["sealed"])

    def test_conflicting_positive_and_zero_exits_block_both_input_orders(self):
        from scripts.study_pair_guard import whole
        left = {A:bar(A,100), E:bar(E,105,0)}
        right = {A:bar(A,100), E:bar(E,105)}
        for sources in ([left, right], [right, left]):
            self.assertEqual(whole({CODE:sources}, CODE, A, E), [])

    def test_new_row_not_previously_seen_cannot_bypass_the_guard(self):
        r=self.case(lab_case,"no_prior")
        self.assertIsNone(r["after"]["return_pct"])
        self.assertFalse(r["sealed"])
