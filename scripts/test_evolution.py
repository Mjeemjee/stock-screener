"""No-network simulations for point-in-time selection, changing cohorts and ledger replay."""
from copy import deepcopy
from datetime import timedelta
from functools import lru_cache
import math
from pathlib import Path
import random
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from screener.factor_research import sealed
from screener.research_signals import raw_features
from screener.research_lab import digest
from screener.risk import exchange_calendar
from screener.tracking import write_json
from scripts import evolution_signals as sig, site_evolution as ev, verify_evolution as verify

class Synthetic:
    training=ev.Panels.training
    def __init__(self,m):
        self.market=m
        self.cal=exchange_calendar(m)
        self.days=self.cal.sessions_in_range('2024-06-03','2026-12-01')
        self.day=[int(d.strftime('%Y%m%d')) for d in self.days]
        self.codes=[('US.T%02d' if m=='US' else 'HK.%05d')%i for i in range(1,41)]
        self.prices={}
        rng=random.Random(845)
        for code in self.codes:
            cur=100.0; rows=[]
            for day in self.day:
                op=cur*math.exp(rng.normalvariate(0,.007))
                close=op*math.exp(rng.normalvariate(.0001,.017))
                h=max(op,close)+rng.random()*1.2
                l=min(op,close)-rng.random()*1.2
                rows.append([day,op,h,l,close,rng.randint(500,2500)])
                cur=close
            self.prices[code]=rows
        self.index={'HSI' if m=='HK' else 'SPX':[[day,100+i*.012] for i,day in enumerate(self.day)]}
    def t(self,i):
        return self.cal.session_close(self.days[i]).to_pydatetime()+timedelta(minutes=5)
    @lru_cache(maxsize=256)
    def frame(self,name):
        day=int(name[3:]);i=self.day.index(day)
        rows={c:b[i-60:i+1] for c,b in self.prices.items()}
        f=dict(id=name,market=self.market,session=day,frozen_at=self.t(i).isoformat(),bars=rows,
               panel={c:raw_features(b) for c,b in rows.items()})
        sig.validate_frame(f,self.t(i))
        return f
    def prior_rows(self,cutoff,before):
        for i in range(85,65,-1):
            if self.day[i+6]>cutoff or self.day[i+1]>=before:continue
            holdings=[dict(code=c,return_pct=round((b[i+6][1]/b[i+1][1]*.9985/1.0015-1)*100,6))
                      for c,b in self.prices.items()]
            yield dict(input_id=f"{self.market}_{self.day[i]}",entry_date=self.day[i+1],
                       exit_date=self.day[i+6],pool={'holdings':holdings})


class EvolutionTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pools = {m:Synthetic(m) for m in ev.MARKETS}

    def first(self,market='US',i=96,stamp=None):
        p=self.pools[market]
        b=ev.new_book()
        moment=stamp or p.t(i)+timedelta(seconds=1)
        ev.fit(b,p,p.day[i],moment)
        source=dict(id="a"*24,frozen_at=(p.t(i)-timedelta(seconds=2)).isoformat())
        self.assertIn(ev.select_period(b,p,p.day[i],source,lambda:moment),("frozen","control"))
        return p,b,b["decisions"][-1]

    def test_scale_and_flat_bars(self):
        bars=self.pools["US"].prices["US.T01"][:61]
        scaled=[[d,o*3,h*3,l*3,c*3,v/2] for d,o,h,l,c,v in bars]
        for name,v in sig.features(bars).items():
            self.assertAlmostEqual(sig.features(scaled)[name],v)
        self.assertEqual(set(sig.features([[i,1,1,1,1,55] for i in range(21)]).values()),{0})
        self.assertEqual(sig.ranks(dict(b=2,a=2,z=1))["b"],sig.ranks(dict(b=2,a=2,z=1))["a"])

    def test_invalid_frames_cannot_be_used(self):
        p=self.pools["HK"]
        for error in ('gap','zero','jump','nan','missing'):
            frame=deepcopy(p.frame("HK_"+str(p.day[96])))
            code=p.codes[0]
            bars=frame["bars"][code]
            if error=="gap":
                bars.pop(4)
            elif error=="zero":
                bars[-1][5]=0
            elif error=="jump":
                bars[-1][1:5]=[x*2.2 for x in bars[-1][1:5]]
            elif error=="nan":
                frame["panel"][code][next(iter(sig.FEATURES))]=float("nan")
            else:
                frame["panel"].pop(code)
            with self.subTest(error=error), self.assertRaises(ValueError):
                sig.validate_frame(frame, p.t(96))

    def test_require_enough_complete_observations_with_embargo(self):
        for m,p in self.pools.items():
            b=ev.new_book()
            ev.fit(b,p,p.day[95],p.t(95))
            self.assertFalse(b["cycles"])
            ev.fit(b,p,p.day[96],p.t(96))
            c,=b["cycles"]
            self.assertEqual(c["end"],p.day[91])
            self.assertEqual(len(c["inputs"]),20)
            self.assertEqual(c["independent"],4)
            self.assertEqual(c["generation"],1)
            verify.verify_cycle(m,c,p.t(96))
            ev.fit(b,p,p.day[110],p.t(110))
            self.assertEqual(len(b["cycles"]),1)

    def test_same_stocks_in_another_order_do_not_claim_an_improvement(self):
        p=self.pools["US"]
        ranked=sig.rank_panel(p.frame("US_"+str(p.day[96])))
        ranked["baskets"]["lower_tail"]=list(reversed(ranked["baskets"][sig.BASE]))
        g=sig.grade(ranked,{k:float(j) for j,k in enumerate(p.codes)})
        self.assertFalse(g["lower_tail"]["changed"])
        self.assertAlmostEqual(g["lower_tail"]["delta"],0)

    def test_duplicate_similar_weak_or_inferior_choices_revert_to_control(self):
        p=self.pools["US"]
        rows=p.training(ev.new_book(),p.day[92])
        for r in rows:
            for k in sig.KEYS:
                r["grades"][k]=dict(changed=True,delta=1,ic=.12,correlations=[.2])
                r["baskets"][k]=[k]
            r["grades"]["lower_tail"]["changed"]=False
            r["baskets"]["red_pressure"]=["lower_tail"]
            r["grades"]["gap_restore"]["correlations"]=[-.9]
            r["grades"]["resilience"]["ic"]=.01
        c=sig.choose(rows,True)
        self.assertEqual(c["pick"],sig.BASE)
        self.assertEqual([v["blockers"][0] for v in c["candidates"][:4]],
                         ["unchanged","duplicate","similar","weak_rank"])
        self.assertTrue(all("weaker_pair" in v["blockers"] for v in c["candidates"][4:]))
        for r in rows:
            r["grades"]["tail_restore"]["delta"]=1.1
        self.assertEqual(sig.choose(rows,True)["pick"],"tail_restore")
        self.assertEqual(sig.choose(rows,False)["pick"],sig.BASE)

    def test_future_decision_and_same_day_retry_are_rejected(self):
        p,b,d=self.first()
        scan=dict(id="a"*24,frozen_at=p.t(96).isoformat())
        self.assertEqual(ev.select_period(b,p,p.day[96],scan,lambda:p.t(96)+timedelta(seconds=2)),"holding")
        self.assertEqual(ev.select_period(b,p,p.day[96],scan,lambda:p.t(97)),"stale")
        with self.assertRaises(ValueError):
            ev.select_period(b,p,p.day[96],scan,lambda:p.t(96)-timedelta(seconds=1))
        self.assertEqual(len(b["decisions"]),1)
        self.assertEqual(d["entry"],p.day[97])

    def test_exact_open_is_too_late_and_old_labels_cannot_reuse_the_frame(self):
        for m,p in self.pools.items():
            when=p.cal.session_open(p.days[97]).to_pydatetime()
            self.assertEqual(ev.next_open(m,when-timedelta(seconds=1)),p.day[97])
            self.assertEqual(ev.next_open(m,when),p.day[98])
            p,b,d=self.first(m,stamp=when+timedelta(seconds=1))
            self.assertEqual(d["entry"],p.day[98])
            old=dict(input_id=d["input"],entry_date=p.day[97],exit_date=p.day[102],
                     pool=dict(holdings=[dict(code=c,return_pct=111.) for c in p.codes]))
            rows=list(p.prior_rows(p.day[102],p.day[98]))
            with patch.object(p,"prior_rows",side_effect=lambda *args:iter([old,*rows])):
                self.assertNotIn(d["input"],[r["id"] for r in p.training(b,p.day[102])])
                self.assertFalse(ev.settle(b,p,p.prices,p.index,p.day[108]))
                ev.fit(b,p,p.day[108],p.t(108))
                c=b["cycles"][-1]
                self.assertEqual(c["inputs"].count(d["input"]),1)
                verify.verify_cycle(m,c,p.t(108))

    def test_no_early_leak_and_second_generation_waits_five_more_sessions(self):
        p,b,d=self.first()
        self.assertEqual(ev.settle(b,p,p.prices,p.index,p.day[101]),{})
        self.assertFalse(b["results"])
        ev.settle(b,p,p.prices,p.index,p.day[102])
        ev.fit(b,p,p.day[106],p.t(106))
        self.assertEqual(len(b["cycles"]),1)
        ev.fit(b,p,p.day[107],p.t(107))
        self.assertEqual(b["cycles"][-1]["generation"],2)
        self.assertEqual(len(b["cycles"][-1]["candidates"]),8)
        self.assertIn(d["input"],b["cycles"][-1]["inputs"])

    def test_full_pool_and_benchmark_required_immutable_after_completion(self):
        p,b,d=self.first()
        code=next(c for c in p.codes if c not in d["selected"]+d["control"]+d["original"])
        missing={**p.prices,code:[v for v in p.prices[code] if v[0]!=d["exit"]]}
        self.assertEqual(ev.settle(b,p,missing,{},d["exit"])[d["id"]],[code,"SPX"])
        self.assertFalse(b["results"])
        self.assertFalse(ev.settle(b,p,p.prices,p.index,d["exit"]))
        v=deepcopy(b["results"][d["id"]])
        verify.verify_result("US",d,v)
        self.assertEqual(len(v["fills"]),40)
        self.assertLess(v["stress"],v["net"])
        ev.settle(b,p,{}, {},p.day[110])
        self.assertEqual(v,b["results"][d["id"]])
        v["returns"][code]+=1.
        v["pool"]+=1./40
        with self.assertRaises(ValueError):
            verify.verify_result("US",d,v)

    def test_gap_in_adjustment_scale_never_becomes_profit(self):
        p,b,d=self.first()
        code=d["selected"][0]
        prices={**p.prices,code:deepcopy(p.prices[code])}
        prices[code][102][1:5]=[v*3 for v in prices[code][102][1:5]]
        self.assertIn(code,ev.settle(b,p,prices,p.index,d["exit"])[d["id"]])
        self.assertFalse(b["results"])

    def test_paper_book_replay_rejects_even_rehashed_substitution(self):
        p,b,d=self.first()
        with TemporaryDirectory() as tmp:
            a=Path(tmp)
            sealed(a/"research/inputs"/(d["input"]+".json"),p.frame(d["input"]))
            state=ev.initial()
            state["books"]["US"]=b
            def save():
                write_json(a/ev.STATE,dict(state=state,hash=digest(state)))
            save()
            self.assertEqual(ev.from_archive(a),state)
            d["selected"][0]=next(c for c in p.codes if c not in d["selected"])
            d["id"]=digest({k:v for k,v in d.items() if k!="id"})
            save()
            with self.assertRaisesRegex(ValueError,"Different holdings"):
                ev.from_archive(a)

    def test_checkpoint_waits_for_every_reserved_period_and_is_reproducible(self):
        p,b,d=self.first()
        b["decisions"]=[dict(d,id=str(i),changed=True,control=["US.T31"],selected=["US.T01"]) for i in range(20)]
        outcome=dict(net=2.,original=0.,control=1.,index=1.,stress=1.5,fills={"US.T01":dict(status="matured")})
        b["results"]={str(i):outcome for i in range(19)}
        ev.settle(b,p,{}, {},d["exit"])
        self.assertFalse(b["checks"])
        b["results"]["19"]=outcome
        ev.settle(b,p,{}, {},d["exit"])
        first,=b["checks"]
        self.assertEqual(first["verdict"],"review")
        self.assertEqual(first["paired"],20)
        ev.settle(b,p,{}, {},d["exit"])
        self.assertEqual(b["checks"],[first])

    def test_bad_training_dates_future_clock_and_retrospective_swap(self):
        p,b,d=self.first()
        for key,val in (("independent",0),("at",p.t(65).isoformat()),("pick","forged")):
            c=dict(b["cycles"][0])
            c[key]=val
            c["id"]=digest({k:v for k,v in c.items() if k!="id"})
            with self.subTest(key=key),self.assertRaises(ValueError):
                verify.verify_cycle(p.market,c,p.t(99))
        result=dict(**b,stage="frozen",missing={},through=p.day[96],session=p.day[96],valid=40,total=40)
        verify.verify_market(p.market,result,p.t(96)+timedelta(minutes=1))
        result["decisions"].append(deepcopy(d))
        with self.assertRaises(ValueError):
            verify.verify_market(p.market,result,p.t(99))

    def test_untrained_book_cannot_select_or_place_orders(self):
        p=self.pools["US"]
        self.assertEqual(ev.select_period(ev.new_book(),p,p.day[110],{},lambda:p.t(110)),"training")
        with self.assertRaises(ValueError):
            verify.verify({"schema":1,"unexpected":"raw input"})
        self.assertFalse(any(hasattr(ev,attr) for attr in ("order","order_stock","buy","sell")))
