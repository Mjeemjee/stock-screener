"""Offline contracts for the existing website's isolated simulated portfolios."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import Mock, patch

from screener.tracking import freeze_snapshot, read_archives, write_json
from scripts import oversold_forward as f, oversold_inputs as feeds, site_scan, site_oversold
from scripts.verify_oversold import verify
from scripts.verify_public_build import verify as verify_build

UTC = timezone.utc
MON = datetime(2026,12,21,13,0,tzinfo=UTC)


def session(day):
    return datetime.strptime(str(day),"%Y%m%d").replace(tzinfo=UTC,hour=22)


def observations(n=14):
    return [f"US.T{j:02d}" for j in range(n)]


def signal(entry=20261221, steady=None, combo=None, index=1):
    names = observations()
    return {"snapshot":f"{index:024x}", "entry":entry, "base":names[:10],
            "steady":steady if steady is not None else names[1:5],
            "combo":combo if combo is not None else [names[2]]}


def payload(clock=MON,n=14):
    hits = [{"code":s, "original_market_rank":j,"original_rank":j,
             "quote_time": "2026-12-18 16:05:20", "pe_ttm_ratio":5., "circular_market_val":11e9,
             "off_52w_low_pct":j/12} for j,s in enumerate(observations(n),1)]
    return dict(generated_at=clock.isoformat(), data_quality={"us_listing_source":"nasdaq_directory"},
                strategies=[{"meta":{"id":"oversold_watch","market_params":{"US":f.BASE_PARAMS},
                                     "execution_status":"ok","hit_count":len(hits)}, "hits":hits}])


def bars(end=20261218, rise=True, draw=True, gap=None):
    days=[f.offset(end,j) for j in range(-21,1)]
    # All fall from the same high, and the last four sessions rise.
    px=([101,100]+[94]*15+[92,93,94,95,96]) if rise else ([100]*22)
    spy=[101,100]+([96]*20 if draw else [98]*20)
    data={d:(p,p,p) for d,p in zip(days,px,strict=True)if d!=gap}
    ref={d:(p,p,p) for d,p in zip(days,spy,strict=True)}
    return days[-21:],data,ref


class FakeQuotes:
    def __init__(self, through=20261218, n=14):
        self.through = through
        self.series = {}
        self.events = {}
        dates,prices,spy=bars(through)
        self.series[f.SPY]=("yahoo_adjusted",spy)
        for i,code in enumerate(observations(n)):
            d=dict(prices)
            if i==0:
                d={day:(94,94,94) for day in d}
            self.series[code]=("yahoo_adjusted",d)

    def load(self, needs):
        pass

    def filing(self, *args):
        return "pass"

    def set(self, code, day, value):
        self.series.setdefault(code,("yahoo_adjusted",{}))[1][day]=(value,value,value)
        self.events.setdefault((code,"yahoo_adjusted"),dict(blocked=set(),closes={},dividends={}))["closes"][day]=value


class Signals(unittest.TestCase):
    def test_original_rank_not_display_or_final_rank(self):
        p=payload(n=75)
        p["strategies"][0]["hits"].reverse()
        with tempfile.TemporaryDirectory() as folder:
            record=freeze_snapshot(p,Path(folder),frozen_at=MON)
            q=FakeQuotes(n=75)
            for code in observations(64):
                q.series[code]=("yahoo_adjusted",bars(rise=False)[1])
            choice=f.decide(record,q,lambda:MON)
            self.assertEqual(choice["base"],observations()[:10])
            self.assertEqual(choice["steady"],observations(75)[64:74])
            self.assertEqual(choice["combo"],choice["steady"])
            self.assertEqual(len(choice["evidence"]),75)
            self.assertEqual(choice["source"],"nasdaq_directory")

    def test_position_is_never_opened_retroactively(self):
        with tempfile.TemporaryDirectory() as temp:
            s=freeze_snapshot(payload(),Path(temp),frozen_at=MON)
            open0=MON.replace(hour=14,minute=30)
            for when,expected in ((open0-timedelta(microseconds=1),20261221),(open0,20261222),
                                  (open0+timedelta(minutes=9),20261222)):
                e=f.decide(s,FakeQuotes(),lambda:when)
                self.assertEqual((e["signal"],e["entry"]),(20261218,expected))
            s["payload"]["strategies"][0]["hits"][0]["quote_time"]="2026-12-21 09:30:00"
            with self.assertRaises(ValueError):
                f.decide(s,FakeQuotes(),lambda:MON)
            s["payload"]["strategies"][0]["hits"][0]["quote_time"]="2026-12-18 16:00:00"
            with self.assertRaises(ValueError):
                f.decide(s,FakeQuotes(),lambda:session(20261221))

    def test_stability_and_recent_low_strict(self):
        self.assertFalse(f.stable([100]*21))
        self.assertFalse(f.stable([100]*18+[100,101,102]))
        self.assertTrue(f.stable([99]*18+[100,101,102]))
        self.assertFalse(f.stable([99]*19+[100,101]))
        self.assertFalse(f.stable([99]*19+[98,103]))

    def test_combination_uses_latest_tied_peak_and_strict_market_test(self):
        dates,b,s=bars()
        s[dates[2]]=(100,100,100)
        for d in dates[3:]:
            s[d]=(97,97,97)
        # Last tied peak is day 2, stock is up from 94 so cannot qualify.
        src=[("US.A","yahoo_adjusted",b)]
        high=f.classify(dates,src,s,lambda *_:"pass")
        self.assertEqual(high["steady"],["US.A"])
        self.assertEqual(high["combo"],[])
        self.assertEqual(high["peak"],dates[2])
        b[dates[2]]=(102,102,102)
        self.assertEqual(f.classify(dates,src,s,lambda *_:"pass")["combo"],["US.A"])
        b[dates[2]]=(103,103,103)
        self.assertEqual(f.classify(dates,src,s,lambda *_:"pass")["combo"],[])
        s[dates[-1]]=(97.001,97.001,97.001)
        check=Mock(side_effect=AssertionError)
        self.assertEqual(f.classify(dates,src,s,check)["combo"],[])
        check.assert_not_called()

    def test_missing_rank_early_late_and_missing_filing_have_distinct_meanings(self):
        days,b,spy=bars()
        q=[(k,"yahoo_adjusted",b) for k in observations()]
        missing=("US.OTHER",None,{})
        self.assertIsNone(f.classify(days,[missing,*q],spy,lambda *_:"pass")["steady"])
        self.assertEqual(f.classify(days,[*q,missing],spy,lambda *_:"pass")["combo"],observations()[:10])
        for result in ("filing_unknown","no_issuer"):
            z=f.classify(days,q,spy,lambda *_:result)
            self.assertIsNone(z["combo"])
            self.assertEqual(z["steady"],observations()[:10])
        self.assertIsNone(f.classify(days,q,{},lambda *_:"pass")["combo"])
        for result in ("warning_filing","earnings_drop","no_us_report"):
            self.assertEqual(f.classify(days,q,spy,lambda *_:result)["combo"],[])
        self.assertEqual(f.classify(days,[missing,*q],bars(draw=False)[2],lambda *_:"pass")["combo"],[])

    def test_same_open_first_one_and_no_overlap_or_weekend_wait(self):
        start=20261221
        self.assertEqual(f.offset(start,20),20270121)
        self.assertEqual(f.offset(start,60),20270319)
        self.assertEqual(f.offset(start,65),20270329)
        seq=[signal(f.offset(start,i),index=j)for j,i in enumerate((0,0,1,19,20,59,60,64,65),1)]
        plans=f.schedules(seq)
        self.assertEqual([len(plans[k]["orders"])for k in ("S20","SM60","SM60W")],[3,2,2])
        self.assertEqual(plans["S20"]["log"][:5],["planned","same_open","holding","holding","planned"])
        self.assertEqual(plans["SM60W"]["log"][-3:],["waiting","waiting","planned"])
        self.assertEqual(plans["SM60"]["log"][-3:],["planned","holding","holding"])
        self.assertEqual(plans["SM60"]["orders"][0]["matched"],["US.T00"])

    def test_non_interchangeable_empty_and_unavailable(self):
        s=signal(steady=[],combo=[])
        s2=signal(f.offset(s["entry"],1),index=2)
        s2["combo"]=None
        plan=f.schedules([s,s2])
        self.assertEqual(plan["S20"]["log"],["no_signal","planned"])
        self.assertEqual(plan["SM60"]["log"],["no_signal","unknown"])
        self.assertEqual(plan["B60"]["log"],["planned","holding"])

    def test_invalid_sources_and_changed_policy_cannot_supply_signals(self):
        with tempfile.TemporaryDirectory()as tmp:
            original=freeze_snapshot(payload(),Path(tmp),frozen_at=MON)
            for k,v in (("complete_candidates",False),("generation_time_verified",False),("provenance","historical_import")):
                with self.assertRaises(ValueError):f.inputs({**original,k:v})
            p=deepcopy(original)
            p["payload"]["strategies"][0]["meta"]["market_params"]["US"]["near_low_pct"]=8
            with self.assertRaises(ValueError):f.inputs(p)
            p=deepcopy(original)
            p["payload"]["strategies"][0]["hits"][1]["original_market_rank"]=1
            with self.assertRaises(ValueError):f.inputs(p)


class Filings(unittest.TestCase):
    def setUp(self):
        self.days,self.stock,self.spy=bars()
        self.base={"form":["10-Q"],"filingDate":["2026-10-12"],"reportDate":["2026-09-30"],
                   "acceptanceDateTime":["2026-10-12T17:00:00Z"],"items":[""]}

    def doc(self, tag="2.02", when=None, form="8-K/A"):
        d=deepcopy(self.base)
        when=when or session(self.days[0]).date().isoformat()
        for k,v in zip(d,(form,when,when,when+"T21:01:00+00:00",tag),strict=True):
            d[k].append(v)
        return {"cik":"123","tickers":["TEST"],"filings":{"recent":d,"files":[]}}

    def answer(self,doc):
        return feeds.verify_filings("TEST",123,doc,self.days,self.stock,self.spy)

    def test_earnings_at_window_boundary_uses_preceding_close_not_last_close(self):
        # Keep the response neutral on day two to isolate the earliest close.
        self.stock[self.days[1]]=(96,96,96)
        self.stock[self.days[-1]]=(150,150,150)
        self.assertEqual(self.answer(self.doc()),"pass")
        self.stock[f.offset(self.days[0],-1)]=(110,110,110)
        self.assertEqual(self.answer(self.doc()),"earnings_drop")
        self.stock.pop(f.offset(self.days[0],-1))
        with self.assertRaises(KeyError):
            self.answer(self.doc())

    def test_items_known_strictly_before_close_and_same_or_following_day(self):
        for k in feeds.BAD:
            self.assertEqual(self.answer(self.doc(k)),"warning_filing")
            self.assertEqual(self.answer(self.doc(k, "2026-12-18")),"pass")
        r=self.doc("2.04");r["filings"]["recent"]["acceptanceDateTime"][1]="2026-12-18T18:01:00Z"
        self.assertEqual(self.answer(r),"pass")
        self.stock[self.days[1]]=(93,93,93)
        self.assertEqual(self.answer(self.doc()),"earnings_drop")
        r=self.doc("2.04");r["filings"]["recent"]["form"][0]="20-F"
        self.assertEqual(self.answer(r),"warning_filing")
        r=self.doc("7.01");r["filings"]["recent"]["form"][0]="20-F"
        self.assertEqual(self.answer(r),"no_us_report")
        r["filings"]["recent"]["form"][0]="10-Q"
        self.assertEqual(self.answer(r),"pass")
        with self.assertRaises(ValueError):self.answer(self.doc(""))
        with self.assertRaises(ValueError):self.answer({**r,"cik":124})

    def test_api_failure_does_not_imply_clean_report(self):
        get=Mock(return_value=Mock(status_code=403))
        q=feeds.Quotes(20261218,get=get)
        for _ in range(2):
            self.assertEqual(q.filing("US.TEST",self.days,self.stock,self.spy),"filing_unknown")
        self.assertEqual(get.call_count,1)


class Accounting(unittest.TestCase):
    a=20261221
    fee=.0015

    def prices(self, plan, n, state=None, q=None):
        state=state or f.empty()
        need=f.mark_requests(plan,self.a,f.offset(self.a,n))
        if q is None:
            q=FakeQuotes()
            for code,a,b in need:
                days=f.calendar()[0]
                for day in days[days.index(a):days.index(b)+1]:
                    q.set(code,day,100)
        return f.book_prices(state,q,need)

    def test_flat_round_trip_vs_idle_and_double_fees(self):
        plan=f.schedules([signal(combo=[],steady=[])])
        k=10000*(1-self.fee)/(1+self.fee)
        prev=f.overview(plan,f.empty(),self.a,20261218,{})["accounts"]
        for a in prev.values():self.assertIsNone(a["normal"]["balance"])
        for n in (0,1,20,60,65):
            data=self.prices(plan,n)
            results=f.overview(plan,f.empty(),self.a,f.offset(self.a,n),data)
            self.assertAlmostEqual(results["spy_pct"],0.)
            accounts=results["accounts"]
            for key,row in accounts.items():
                self.assertEqual(row["completed"],int(key.startswith("B") and n>=row["horizon"]))
                expected=10000 if key=="S20" else k
                if n>60 and key in ("B60","B60W"):
                    expected*=.9985/1.0015  # Fully invested stocks were followed by a new SPY trade.
                self.assertAlmostEqual(row["normal"]["balance"],expected,5)
                for name in ("normal","stress","matched"):
                    self.assertAlmostEqual(row[name]["balance"]+row[name]["fees"],10000.,places=4)
                    self.assertAlmostEqual(row[name]["paid_fees"]+row[name]["estimated_sale_fee"],
                                           row[name]["fees"],places=5)
                if key!="S20":
                    self.assertLess(row["stress"]["balance"],row["normal"]["balance"])
            self.assertEqual(accounts["SM60"]["periods"],[])
            self.assertAlmostEqual(accounts["SM60"]["normal"]["paid_fees"],10000*.0015/1.0015,places=5)
            self.assertAlmostEqual(accounts["SM60"]["normal"]["estimated_sale_fee"],10000*.0015/1.0015,places=5)
            self.assertEqual(accounts["B20"]["normal"]["estimated_sale_fee"]==0,n>=20)

    def test_one_bad_price_cannot_be_dropped_and_measured_against_smaller_basket(self):
        plan=f.schedules([signal()])
        b=f.offset(self.a,20)
        prices=self.prices(plan,20)
        del prices[f.ref_key("US.T02",self.a,b)]
        row=f.overview(plan,f.empty(),self.a,b,prices)["accounts"]["S20"]
        self.assertEqual((row["completed"],row["unknown"]),(0,1))
        self.assertIsNone(row["normal"]["return_pct"])
        self.assertIsNone(row["periods"][0]["gap_spy"])
        self.assertIsNone(row["periods"][0]["portfolio"]["fees"])
        self.assertEqual(row["normal"]["missing"],["US.T02"])
        self.assertEqual(row["periods"][0]["state"],"missing")

    def test_correct_cap_uninvested_balance_matched_names_and_net_gaps(self):
        plan=f.schedules([signal()])
        b=f.offset(self.a,60)
        prices=self.prices(plan,60)
        prices[f.ref_key("US.T02",self.a,b)]["ratio"]=1.21
        prices[f.ref_key(f.SPY,self.a,b)]["ratio"]=1.06
        prices[f.ref_key("US.T00",self.a,b)]["ratio"]=.80
        r=f.overview(plan,f.empty(),self.a,b,prices)["accounts"]["SM60"]
        v=r["periods"][0]
        self.assertEqual((r["completed"],r["beat_original"],r["beat_spy"],r["beat_both"]),(1,1,1,1))
        self.assertAlmostEqual(r["normal"]["estimated_sale_fee"],10000*.9*1.06*.0015/1.0015,5)
        self.assertEqual([x["weight_pct"]for x in v["portfolio"]["legs"]],[10.,90.])
        self.assertEqual([x["code"]for x in v["original"]["legs"]],["US.T00",f.SPY])
        self.assertAlmostEqual(r["normal"]["balance"],10000*1.075*.9985/1.0015,5)
        self.assertAlmostEqual(v["gap_spy"],(1.075*.9985/1.0015-1.06)*100,5)
        self.assertAlmostEqual(v["gap_base"],.041*.9985/1.0015*100,5)
        self.assertEqual(r["matched"]["return_pct"],v["original"]["return_pct"])

    def test_fee_equation_by_independent_bisection(self):
        rng=random.Random(1234)
        for _ in range(500):
            s,i=rng.random()*100000,rng.random()*100000
            w=rng.randint(0,10)/10
            fee=rng.choice((0,.0015,.003))
            lo,hi=0,s+i
            for step in range(62):
                m=(lo+hi)/2
                out=m+(s+w*m+abs(i-(1-w)*m))*fee
                if out<=s+i:lo=m
                else:hi=m
            cash,paid=f.rebalance(s,i,w,fee)
            self.assertAlmostEqual(cash,lo,7)
            self.assertAlmostEqual(paid,s+i-lo,7)

    def test_spy_net_turnover_not_a_full_sale_in_wait(self):
        plan=f.schedules([signal(),signal(f.offset(self.a,65),index=2)])
        prices=self.prices(plan,125)
        x=f.overview(plan,f.empty(),self.a,f.offset(self.a,125),prices)["accounts"]["SM60W"]
        k=10000*.9985/1.0015
        self.assertEqual(x["completed"],2)
        self.assertLess(x["normal"]["balance"],k)
        self.assertGreater(x["normal"]["balance"],k*.9985/1.0015)
        self.assertAlmostEqual(x["normal"]["balance"]+x["normal"]["fees"],10000.,5)

    def test_preserves_entry_and_both_prices_from_the_same_adjustment(self):
        s=f.empty()
        q=FakeQuotes()
        code="US.T01"
        a,b=self.a,f.offset(self.a,20)
        q.set(code,a,100)
        p=f.book_prices(s,q,{(code,a,a):False})
        self.assertEqual(s["prices"],{})
        self.assertEqual(s["opens"][f.ref_key(code,a,a)]["raw"],100)
        q.series[code][1][a]=(99,99,100)  # Same raw opening, new adjustment scale.
        self.assertEqual(f.book_prices(s,q,{(code,a,b):True}),{})
        for i in range(1,20):
            q.set(code,f.offset(a,i),100)
        q.set(code,b,110)
        self.assertEqual(f.book_prices(s,q,{(code,a,b):True}),{})  # Missing cash event.
        q.events[code,"yahoo_adjusted"]["dividends"]={f.offset(a,1):1.}
        v=f.book_prices(s,q,{(code,a,b):True})
        q.set(code,b,10)
        self.assertEqual(f.book_prices(s,q,{(code,a,b):True}),v)
        result=f.single([code],False,a,b,v,s["opens"],self.fee)
        leg=result["legs"][0]
        self.assertEqual((leg["raw_entry"],leg["entry"],leg["exit"]),(100,99,110))
        self.assertAlmostEqual(leg["gross_pct"],(110/99-1)*100,5)
        self.assertAlmostEqual(p[f.ref_key(code,a,a)]["ratio"],1.)


class DailyLifecycle(unittest.TestCase):
    def setUp(self):
        console=patch("builtins.print")
        console.start()
        self.addCleanup(console.stop)
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        self.prev,self.archive,self.data=root/"old",root/"archive",root/"dist/data"
        self.prev.mkdir()
        self.data.mkdir(parents=True)
        (self.data.parent/"index.html").write_text("test")
        write_json(self.data/"screener_results.json",{})
        self.r=freeze_snapshot(payload(),self.archive,frozen_at=MON)
        self.clock=MON
        self.quotes=FakeQuotes()
        write_json(self.prev/"tracking.json",{"archives":[]})
        self.note=patch.object(site_oversold,"note")
        self.note.start()
        self.addCleanup(self.note.stop)

    def execute(self,mode):
        through=f.closed_at(self.clock)
        current={"archives":[{"id":self.r["id"]}],"generated_at":self.clock.isoformat(),
                 "settled_through":{"US":through}}
        write_json(self.data/"tracking.json",current)
        result=site_oversold.run(mode,self.archive,self.prev,self.data,
                                 factory=lambda _:self.quotes,clock=lambda:self.clock)
        self.assertIn(f.FILE,verify_build(self.data.parent))
        self.assertEqual(f.read(self.data/f.FILE),result)
        self.assertTrue(verify(result))
        write_json(self.prev/"tracking.json",current)
        write_json(self.prev/f.FILE,result)
        return result

    def mark(self,n):
        day=f.offset(20261221,n)
        self.clock=session(day)
        for code in self.quotes.series:
            for i in range(n+1):
                self.quotes.set(code,f.offset(20261221,i),100+i*(1 if code=="US.T10" else .1))

    def test_new_failed_and_settlement_never_add_old_lists(self):
        plan=self.execute("scan")
        self.assertEqual(plan["attempts"][-1]["status"],"recorded")
        self.assertEqual(plan["accounts"]["S20"]["periods"][0]["state"],"planned")
        self.assertIsNone(plan["accounts"]["SM60"]["normal"]["return_pct"])
        with self.assertRaises(ValueError):self.execute("scan")
        self.mark(0)
        opened=self.execute("failed")
        self.assertEqual(opened["accounts"]["SM60"]["periods"][0]["state"],"holding")
        self.assertEqual(opened["accounts"]["SM60"]["completed"],0)
        self.mark(20)
        resolved=self.execute("settle")
        self.assertEqual(resolved["signals"],plan["signals"])
        self.assertTrue(resolved["closed_hashes"])
        self.assertEqual(resolved["accounts"]["S20"]["completed"],1)
        self.assertEqual(resolved["accounts"]["SM60"]["completed"],0)
        self.mark(60)
        self.quotes.set("US.T10",20270121,0.001)
        final=self.execute("failed")
        self.assertEqual(final["accounts"]["S20"]["periods"],resolved["accounts"]["S20"]["periods"])
        self.assertEqual(final["signals"],plan["signals"])
        self.assertEqual(final["accounts"]["SM60"]["completed"],1)
        self.assertEqual(final["accounts"]["SM60"]["beat_original"],1)
        self.assertEqual([m["day"]for m in final["observations"]],[20261221,20270121,20270319])
        self.assertEqual(final["risk"]["SM60"]["missing_days"],58)
        self.assertAlmostEqual(final["risk"]["SM60"]["drawdown_pct"],100*(.9985/1.0015-1),5)
        self.assertEqual([i["status"]for i in final["attempts"]],["recorded","failed","settle","failed"])
        target=self.archive.parent/"restore"
        f.preserve(self.archive,target)
        f.preserve(self.archive,target)
        self.assertEqual(f.read(target/f.STATE),f.read(self.archive/f.STATE))
        with self.assertRaises(ValueError):f.preserve(self.prev,target)
        site_oversold.carry(self.prev,self.data)
        self.assertEqual(f.read(self.data/f.FILE),final)

    def test_mark_replay_with_network_down_and_changed_feed(self):
        self.execute("scan")
        self.mark(0)
        opened = self.execute("settle")
        self.mark(1)
        initial = self.execute("settle")
        self.assertNotEqual(initial["mark_digest"], opened["mark_digest"])
        self.quotes.series.clear()
        with patch.object(self.quotes,"load",side_effect=AssertionError("must not query settled marks")):
            repeated = self.execute("settle")
        for field in ("mark_digest","observations","risk","accounts","index_prices","signals","closed_hashes"):
            self.assertEqual(initial[field],repeated[field])
        self.assertEqual(len(repeated["attempts"]),len(initial["attempts"])+1)
        self.assertEqual(repeated["closed_hashes"],{})
        self.mark(2)
        self.assertNotEqual(repeated["mark_digest"],self.execute("settle")["mark_digest"])

    def test_same_session_repairs_only_the_missing_pair(self):
        self.execute("scan")
        self.mark(0)
        self.execute("settle")
        self.mark(1)
        q=self.quotes
        held="US.T05"
        del q.series[held][1][20261222]
        broken=self.execute("settle")
        self.assertIsNone(broken["accounts"]["S20"]["normal"]["balance"])
        before=f.read(self.archive/f.STATE)["body"]["marks"]["pairs"]
        q.series.clear()
        q.set(held,20261221,100)
        q.set(held,20261222,101)
        q.set("US.T03",20261221,1)
        q.set("US.T03",20261222,500)
        with patch.object(q,"load") as fetch:
            repaired=self.execute("failed")
        fetch.assert_called_once_with({held:{20261221,20261222}})
        after=f.read(self.archive/f.STATE)["body"]["marks"]["pairs"]
        self.assertEqual(len(before)+1,len(after))
        self.assertTrue(all(after[k]==v for k,v in before.items()))
        self.assertEqual(repaired["observations"],broken["observations"])
        self.assertIsNotNone(repaired["accounts"]["S20"]["normal"]["balance"])

    def test_same_day_origin_and_later_decisions_are_independent(self):
        from scripts.oversold_marks import legacy_report
        self.execute("scan")
        self.mark(0)
        first=self.execute("settle")
        first.pop("mark_digest")
        first.pop("opening_checks")
        write_json(self.prev/f.FILE,first)
        state=f.read(self.archive/f.STATE)["body"]
        state.pop("marks")
        write_json(self.archive/f.STATE,f.seal(state))
        self.assertEqual(legacy_report(self.prev,state,20261221),first)
        self.quotes.series.clear()
        with patch.object(self.quotes,"load",side_effect=AssertionError("legacy already complete")):
            again=self.execute("settle")
        self.assertEqual(again["accounts"],first["accounts"])
        self.assertEqual(again["observations"],first["observations"])
        self.assertEqual(len(again["attempts"]),len(first["attempts"])+1)
        self.assertIsNone(legacy_report(self.prev,state,20261222))
        self.assertIsNone(legacy_report(self.prev,{**state,"observations":[]},20261221))

    def test_holiday_scan_can_append_an_order_without_repricing_original_accounts(self):
        self.quotes=FakeQuotes()
        self.quotes.filing=lambda *a:"warning_filing"
        self.execute("scan")
        self.mark(0)
        first=self.execute("settle")
        self.assertEqual(first["accounts"]["SM60"]["periods"],[])
        self.assertFalse(first["signals"][0]["combo"])
        for key in ("mark_digest","opening_checks"):
            first.pop(key)
        write_json(self.prev/f.FILE,first)
        state=f.read(self.archive/f.STATE)["body"]
        state.pop("marks")
        write_json(self.archive/f.STATE,f.seal(state))
        self.clock+=timedelta(minutes=3)
        fresh=payload(self.clock)
        for h in fresh["strategies"][0]["hits"]:
            h["quote_time"]="2026-12-21 16:05:20"
        self.r=freeze_snapshot(fresh,self.archive,frozen_at=self.clock)
        self.quotes=FakeQuotes(20261221)
        again=self.execute("scan")
        self.assertEqual(len(again["signals"]),2)
        self.assertEqual(again["signals"][:1],first["signals"])
        self.assertEqual(again["observations"],first["observations"])
        for key,b in first["accounts"].items():
            after=again["accounts"][key]
            for field in ("normal","stress","matched"):
                self.assertEqual(b[field],after[field])
            self.assertEqual(b["periods"],after["periods"][:len(b["periods"])])
            self.assertEqual(len(after["log"]),2)
        self.assertEqual(again["accounts"]["SM60"]["periods"][0]["state"],"planned")
        self.assertEqual(again["accounts"]["SM60"]["periods"][0]["entry"],20261222)

    def test_disputed_buy_is_not_a_sale_even_with_complete_alternate_quotes(self):
        plan=self.execute("scan")
        self.mark(0)
        initial=self.execute("settle")
        held="US.T05"
        self.mark(1)
        self.quotes.set(held,20261221,101)
        marked=self.execute("settle")
        self.assertEqual(marked["opening_checks"][0]["code"],held)
        self.assertFalse(marked["opening_checks"][0]["final"])
        self.mark(20)
        self.quotes.set(held,20261221,101)
        check=self.execute("settle")
        key=f.ref_key(held,20261221,20270121)
        self.assertNotIn(key,check["closed_hashes"])
        self.assertIn(held,check["accounts"]["B20"]["normal"]["missing"])
        self.assertEqual(check["accounts"]["B20"]["completed"],0)
        self.assertEqual(check["signals"],plan["signals"])
        self.assertEqual(check["observations"][0],initial["observations"][0])
        self.assertTrue(check["opening_checks"][0]["final"])
        self.assertIsNone(check["accounts"]["S20"]["periods"][0]["gap_base"])
        self.quotes.series[held]=("tencent_qfq",self.quotes.series[held][1])
        self.quotes.set(held,20261221,100)
        self.assertNotIn(key,self.execute("settle")["closed_hashes"])
        self.quotes.series[held]=("yahoo_adjusted",self.quotes.series[held][1])
        lost=self.quotes.series[held][1].pop(20261222)
        self.assertNotIn(key,self.execute("failed")["closed_hashes"])
        self.quotes.series[held][1][20261222]=lost
        fixed=self.execute("settle")
        self.assertIn(key,fixed["closed_hashes"])
        self.assertFalse(fixed["opening_checks"])
        self.assertEqual(fixed["accounts"]["B20"]["completed"],1)
        self.assertEqual(check["observations"],fixed["observations"])
        self.quotes.set(held,20261221,12)
        self.assertEqual(fixed["accounts"],self.execute("failed")["accounts"])

    def test_private_receipt_and_public_legs_are_both_checked(self):
        from scripts.oversold_marks import preserve_marks
        self.execute("scan")
        self.mark(0)
        self.execute("settle")
        self.mark(1)
        baseline=self.execute("settle")
        body=f.read(self.archive/f.STATE)["body"]
        records=read_archives(self.archive)
        for error in ("entry","fee","total","receipt","review","stress","matched","gap"):
            bad=deepcopy(baseline)
            acct=bad["accounts"]["B20"]
            p=acct["periods"][0]
            if error=="entry":p["portfolio"]["legs"][0]["entry"]+=.26
            if error=="fee":p["original"]["fees"]+=1
            if error=="gap":p["gap_base"]+=.02
            if error in ("total","stress","matched"):
                a=acct["normal" if error=="total" else error]
                a["balance"]+=7
                a["return_pct"]+=.07
            if error=="receipt":bad["mark_digest"]="j"*64
            if error=="review":bad["opening_checks"]=[dict(initial=23)]
            with self.subTest(error=error), self.assertRaises(ValueError):
                verify(bad)
        bad=deepcopy(baseline)
        bad["accounts"]["SM60W"]["normal"]["balance"]+=12
        bad["accounts"]["SM60W"]["normal"]["return_pct"]+=.12
        write_json(self.prev/f.FILE,bad)
        with self.assertRaises(ValueError):f.load_state(self.archive,self.prev,records)
        write_json(self.prev/f.FILE,baseline)
        partial=deepcopy(body)
        partial["marks"]["pairs"].pop(next(iter(partial["marks"]["pairs"])))
        with self.assertRaises(ValueError):preserve_marks(body,partial)
        write_json(self.archive/f.STATE,f.seal(partial))
        with self.assertRaises(ValueError):f.load_state(self.archive,self.prev,records)
        partial.pop("marks")
        write_json(self.archive/f.STATE,f.seal(partial))
        with self.assertRaises(ValueError):f.load_state(self.archive,self.prev,records)

    def test_missed_date_is_never_backfilled_as_fresh(self):
        self.clock=session(20261221)
        report=self.execute("scan")
        self.assertEqual(report["signals"],[])
        self.assertEqual(report["attempts"][-1]["status"],"stale")
        self.assertEqual(self.execute("settle")["signals"],[])

    def test_missing_exit_then_repaired_but_no_revised_names(self):
        self.execute("scan")
        self.mark(0)
        self.execute("settle")
        self.mark(20)
        value=self.quotes.series["US.T05"][1].pop(20270121)
        bad=self.execute("failed")
        self.assertIsNone(bad["accounts"]["S20"]["normal"]["balance"])
        self.quotes.series["US.T05"][1][20270121]=value
        good=self.execute("settle")
        self.assertEqual(good["accounts"]["S20"]["completed"],1)
        self.assertEqual(bad["signals"],good["signals"])
        self.assertEqual(good["accounts"]["S20"]["unknown"],0)
        self.assertEqual(good["observations"],bad["observations"])
        self.assertIsNone(good["observations"][-1]["S20"])

    def test_restore_or_publication_cannot_erase_or_rewrite_data(self):
        report=self.execute("scan")
        p=self.archive/f.STATE
        saved=f.read(p)
        records=read_archives(self.archive)
        body=saved["body"]
        write_json(p,f.seal(f.empty()))
        with self.assertRaises(ValueError):f.load_state(self.archive,self.prev,records)
        body["signals"][0]["steady"]=[observations()[0]]
        write_json(p,saved)
        with self.assertRaises(ValueError):f.load_state(self.archive,self.prev,records)
        write_json(p,f.seal(body))
        with self.assertRaises(ValueError):f.load_state(self.archive,self.prev,records)
        for k,v in (("private_notes","discard"),("source","unverified"),("base",["US.T00/../../key"])):
            bad=deepcopy(report)
            bad["signals"][0][k]=v
            write_json(self.data/f.FILE,bad)
            with self.assertRaises(ValueError):verify_build(self.data.parent)

    def test_previous_decision_must_remain_even_if_unavailable(self):
        self.quotes.series.pop("US.T01")
        earlier=self.execute("scan")
        self.assertIsNone(earlier["signals"][0]["steady"])
        self.assertEqual(earlier["accounts"]["S20"]["log"],["unknown"])
        self.quotes=FakeQuotes()
        self.mark(0)
        later=self.execute("settle")
        self.assertEqual(earlier["signals"],later["signals"])
        self.assertEqual(later["accounts"]["S20"]["periods"],[])


class Providers(unittest.TestCase):
    def test_adjust_prices_within_one_feed_and_ignore_intraday(self):
        q={"open":[110,110],"close":[100,100],"high":[115,115],"low":[99,99],"volume":[50,50]}
        result={"meta":{"symbol":"SPY","currency":"USD","exchangeTimezoneName":"America/New_York","instrumentType":"ETF"},
                "timestamp":[session(k).timestamp()for k in (20261218,20261221)],
                "indicators":{"quote":[q],"adjclose":[{"adjclose":[95,96]}]}}
        raw={"chart":{"result":[result]}}
        series=[]
        self.assertEqual(feeds.yahoo_series(f.SPY,raw,20261218,chart=series),{20261218:(104.5,95,110)})
        self.assertEqual(series,[[20261218,104.5,109.25,94.05,95,50]])
        with self.assertRaises(ValueError):feeds.yahoo_series("US.DIA",raw,20261218)
        key="usSPY.P"
        row={"day":[["2026-12-18",110,100,115,99,50]],"qt":{key:["","SPY","SPY.P"]}}
        tx={"data":{key:row}}
        with self.assertRaises(KeyError):feeds.tx_series(f.SPY,key,tx,20261218)
        row["qfqday"]=[["2026-12-18",104.5,95,109,92,50]]
        series=[]
        self.assertEqual(feeds.tx_series(f.SPY,key,tx,20261218,chart=series),{20261218:(104.5,95,None)})
        self.assertEqual(series,[[20261218,104.5,109,92,95,50]])
        with self.assertRaises(ValueError):feeds.tx_series("US.DIA",key,tx,20261218)

    def test_quote_cache_keeps_same_provider_as_selected_adjusted_prices(self):
        q=feeds.Quotes(20261218)
        q.names[f.SPY]="usSPY.P"
        def earlier(code, raw, through, *, chart):
            chart.append([20261217,110,115,99,100,50])
            return {20261217:(110,100,110)}
        def complete(code, key, raw, through, *, chart):
            chart.extend([[20261217,104,109,95,99,50],[20261218,100,110,90,98,50]])
            return {20261217:(104,99,None),20261218:(100,98,None)}
        with patch.object(q,"_request",return_value={}), patch.object(feeds,"yahoo_series",earlier), patch.object(feeds,"tx_series",complete):
            q.load({f.SPY:{20261217,20261218}})
        self.assertEqual(q.series[f.SPY][0],"tencent_qfq")
        self.assertEqual([bar[1] for bar in q.charts[f.SPY]],[104,100])

    def test_auditable_cash_events_and_tampering_do_not_turn_into_performance(self):
        from scripts.test_site_cash import tape
        from scripts import oversold_proof as proof, oversold_marks as marks
        for code in ("US.TST","US.SPY"):
            raw=tape(code,{1:.25,2:.50,4:.75})
            if code=="US.SPY":
                raw["meta"].update(instrumentType="ETF",exchangeName="PCX")
            chart={"chart":{"result":[raw]}}
            a,b=20261208,20261211
            provider="yahoo_adjusted"
            q=feeds.Quotes(b)
            with patch.object(q,"_request",return_value=chart),patch.object(q,"_venues"):
                q.load({code:{a,b}})
            first=f.empty()
            row=f.book_prices(first,q,{(code,a,b):True})[f.ref_key(code,a,b)]
            self.assertEqual([x[-1] for x in row["evidence"]],[0,.5,0,.75])
            self.assertTrue(marks.verify_saved(first,code,a,b,row) is None)
            for col,v in ((0,20261210),(1,13.),(2,50.),(3,110.),(4,55.),(5,.51)):
                bad=deepcopy(row)
                bad["evidence"][1][col]=v
                with self.assertRaises(ValueError):marks.verify_saved(first,code,a,b,bad)
            self.assertEqual(q.series[code][0],provider)
            del q.events[code,provider]["dividends"][20261209]
            self.assertEqual(f.book_prices(f.empty(),q,{(code,a,b):True}),{})
            q.events[code,provider]=proof.events(code,provider,chart)
            q.events[code,provider]["blocked"].add(b)
            self.assertEqual(f.book_prices(f.empty(),q,{(code,a,b):True}),{})

    def test_original_provider_retry_and_rejected_unexplained_corporate_action(self):
        from scripts import oversold_marks as marks
        code,key,provider="US.TST","usTST.N","tencent_qfq"
        tx={"data":{key:{"qt":{key:["","","TST.N"]},
             "qfqday":[["2026-12-08",90,91,92,89,100],["2026-12-09",92,92,94,91,100]]}}}
        a,b=20261208,20261209
        q=feeds.Quotes(b)
        q.names[code]=key
        q.series[code]=("yahoo_adjusted",{a:(90,91,90),b:(92,92,92)})
        state=f.empty()
        state["opens"][f.ref_key(code,a,a)]={"source":provider,"value":90,"raw":None}
        with patch.object(q,"_request",return_value=tx) as request:
            tx["data"][key]["qfqday"][1].append({"FHcontent":"cash event"})
            self.assertEqual(f.book_prices(state,q,{(code,a,b):True}),{})
            tx["data"][key]["qfqday"][1].pop()
            row=f.book_prices(state,q,{(code,a,b):True})[f.ref_key(code,a,b)]
            self.assertEqual(request.call_count,2)
        self.assertEqual(row["source"],provider)
        self.assertEqual(q.series[code][0],"yahoo_adjusted")
        self.assertEqual(row["evidence"],[[a,90.,91.],[b,92.,92.]])
        marks.verify_saved(state,code,a,b,row)
        self.assertNotIn(code,q.charts)

    def test_rejected_download_incomplete_directory_and_truncated_fallback(self):
        primary=Mock(side_effect=RuntimeError())
        unhealthy=Mock(status_code=403)
        with patch("builtins.print"), self.assertRaises(RuntimeError):
            site_scan.us_directory(primary,Mock(return_value=unhealthy))
        with self.assertRaises(ValueError):
            site_scan.from_directory(b"Symbol|Security Name\nAAPL|Apple",MON)
        with self.assertRaises(ValueError):
            site_scan.from_table({"table":{"rows":[]},"totalrecords":"20"})

    def test_verified_directory_and_primary_leave_ordinary_symbols_unchanged(self):
        names=["AAPL","MSFT","IBM","BRK.B"]+[f"T{n}"for n in range(4600)]
        raw=("Symbol|Security Name|Test Issue|ETF|NextShares\n" +
             "\n".join(f"{s}|Name|N|N|N"for s in names)+
             "\nTEST|Test|Y|N|N\nETF|Fund|N|Y|N\nT1W|Some Warrants|N|N|N\n"+
             "File Creation Time: 1218202617:30|||||").encode()
        frame=site_scan.from_directory(raw,MON)
        self.assertEqual(frame.code.tolist(),["US."+n for n in names])
        with self.assertRaises(ValueError):
            site_scan.from_directory(raw,MON+timedelta(days=9))
        same=site_scan.us_directory(lambda:frame)
        self.assertTrue(frame.equals(same))
        table={"rows":[dict(symbol=n.replace(".","/"),lastsale="$10",marketCap="200") for n in names]}
        other=site_scan.from_table({"table":table,"totalrecords":str(len(names))})
        self.assertEqual(other.code.tolist(),frame.code.tolist())
        response=Mock(status_code=200)
        response.json.return_value={"data":{"table":table,"totalrecords":len(names)}}
        with patch("builtins.print"):
            got=site_scan.us_directory(Mock(side_effect=RuntimeError()),Mock(return_value=response))
        self.assertEqual(got.attrs["directory"],"nasdaq_table")

    def test_adapter_always_restores_engine(self):
        original=site_scan.engine.fetch_tx_snapshots
        old=site_scan.engine.fetch_us_universe
        with patch.object(site_scan.engine,"main",side_effect=RuntimeError())as main:
            with self.assertRaises(RuntimeError):site_scan.main()
            main.assert_called_once_with(site_only=True)
        self.assertIs(site_scan.engine.fetch_tx_snapshots,original)
        self.assertIs(site_scan.engine.fetch_us_universe,old)


class PublicDisclosures(unittest.TestCase):
    def setUp(self):
        from scripts import oversold_disclosures as m
        self.mod=m
        self.days,self.stock,self.spy=bars()
        f=m.PublicFilings.__new__(m.PublicFilings)
        f.days=tuple(self.days)
        f.lookup={"ALT":{"0000123456"}}
        f.reports={"0000123456":[("a",dict(form="10-Q",filed_date=session(20260805).date(),
                                            accepted_at=session(20260805),period_end=session(20260630).date()))]}
        f.events={}
        f.revisions={"events":"e"*40}
        f.disclosure_through="2026-12-18T03:04:05+00:00"
        self.reader=f

    def test_issuer_periodic_and_event_checks_on_public_copy(self):
        def answer():return self.reader.check("US.ALT",self.days,self.stock,self.spy)
        first,e=answer()
        self.assertEqual((first,e["cik"],e["filings"]),("pass","0000123456",["a"]))
        self.reader.events={"0000123456":[("z",dict(form="8-K/A",filing_date=session(20261216).date(),
                                              accepted_at=session(20261216),items_raw="4.02,9.01"))]}
        self.assertEqual(answer()[0],"warning_filing")
        self.reader.reports={}
        self.reader.events={}
        self.assertEqual(answer()[0],"filing_unknown")
        self.reader.lookup["ALT"].add("0000123457")
        with self.assertRaises(ValueError):answer()

    def test_conflicting_or_missing_issuer_does_not_become_pass(self):
        with self.assertRaises(ValueError):
            self.reader.check("US.ALT",self.days,self.stock,self.spy,{12345})
        q=feeds.Quotes(20261218,get=Mock(side_effect=AssertionError),use_public_copy=True)
        q.public_copy=self.reader
        with patch.dict("os.environ",{"SEC_USER_AGENT":""}):
            self.assertEqual(q.filing("US.ALT",self.days,self.stock,self.spy),"pass")
            self.assertEqual(q.filing("US.BAD",self.days,self.stock,self.spy),"filing_unknown")
            self.assertEqual(q.filing_evidence["US.ALT"]["source"],"public_edgar_copy")

    def test_generation_limits_and_stale_disclosures(self):
        m=self.mod
        data={"quality_ok":True,"generated_at":"2026-12-19T09:15:00Z",
              "coverage":{"max_knowledge":"2026-12-19T01:12:23Z","min_knowledge":"2004-01-01T12:00:00Z",
                          "max_observation":"2026-12-14"}}
        for key in m.DATASETS:m.validate_publication(key,data,self.days,MON)
        for key,field,bad in ((m.EVENTS,"max_knowledge","2026-12-16T23:00:00Z"),
                              (m.EVENTS,"min_knowledge","2026-12-14T12:00:00Z"),
                              (m.SYMBOLS,"max_observation","2026-10-15"),
                              (m.COMPANY,"max_knowledge","2024-12-09T12:00:00Z")):
            changed=deepcopy(data)
            changed["coverage"][field]=bad
            with self.assertRaises(ValueError):m.validate_publication(key,changed,self.days,MON)
        with self.assertRaises(ValueError):m.validate_publication(m.EVENTS,{**data,"quality_ok":False},self.days,MON)
        with self.assertRaises(ValueError):m.validate_publication(m.EVENTS,data,self.days,session(20261217))

    def test_broken_release_stops_after_one_attempt(self):
        q=feeds.Quotes(20261218,get=Mock(side_effect=AssertionError),use_public_copy=True)
        with patch.dict("os.environ",{"SEC_USER_AGENT":""}),patch("builtins.print"), \
                patch.object(self.mod,"PublicFilings",side_effect=TimeoutError) as reader:
            for code in ("US.ALT","US.DEF"):
                self.assertEqual(q.filing(code,self.days,self.stock,self.spy),"filing_unknown")
            reader.assert_called_once()
        self.assertEqual(q.filing_evidence,{})

    def test_co_registrants_and_partial_files(self):
        self.assertEqual(self.mod.filers(dict(cik="345",co_registrant_ciks="0000000345,0000000012 88")),
                         {"0000000345","0000000012","0000000088"})
        with self.assertRaises(ValueError):self.mod.filers(dict(cik="345",co_registrant_ciks="unknown"))
        import json
        m=self.mod
        sample={"id":"ZipLime/"+m.EVENTS,"_id":m.DATASETS[m.EVENTS],"private":False,"gated":False,
                "sha":"b"*40,"cardData":{"license":"apache-2.0"},
                "siblings":[{"rfilename":"data/filings/part-00000.parquet"},{"rfilename":"data/filings/part-00001.parquet"}]}
        meta={"quality_ok":True,"generated_at":"2026-12-19T09:15:00Z",
              "coverage":{"max_knowledge":"2026-12-19T01:12:23Z","min_knowledge":"2004-01-01T12:00:00Z"}}
        seen=[dict(type="file",size=234,path="data/filings/part-00000.parquet",lfs=dict(oid="3"*64,size=234))]
        get=Mock(side_effect=[json.dumps(d)for d in (sample,meta,seen)])
        with self.assertRaises(ValueError):m.Snapshot(m.EVENTS,"filings",self.days,MON,get)


if __name__=="__main__":
    unittest.main()
