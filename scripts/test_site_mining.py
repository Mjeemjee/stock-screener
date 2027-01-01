"""Offline round-trip of candidate screening and the website's locked four-window adapter.

Only synthetic bars and deliberately assigned test gains. This never loads the
published ledger or evaluates an alternative historical signal on real prices.
"""
from copy import deepcopy
from datetime import timedelta
from unittest import TestCase
from scripts import site_evolution as e,site_mining as mine,mining_signals as ms
from scripts.test_evolution import Synthetic
from screener.research_lab import digest
from screener.tracking import evaluate_holding

class Training(Synthetic):
    # A deliberately strong, pre-specified positive control for exercise only.
    def prior_rows(self,cutoff,before):
        base=ms.generate(generation=1,parent=None,seen={})[0]
        for r in super().prior_rows(cutoff,before):
            order=ms._Panel(self.frame(r["input_id"])).score(base)
            for h in r["pool"]["holdings"]:
                h["return_pct"]=(order[h["code"]]-40)/5
            yield r

def example(m,positive):
    p=Training(m)
    book=e.new_book()
    status=[]
    for j in range(7):
        before=deepcopy(book)
        i=96+5*j
        stamp=p.t(i)+timedelta(seconds=3)
        for d in book["decisions"]:
            if d["exit"]>p.day[i] or d["id"] in book["results"]:
                continue
            trial=next((t for t in book["mining"]["trials"] if t["decision"]==d["id"]),None)
            prices={}
            for c in p.codes:
                change=4. if trial and c in trial["selected"] else -1.
                if not positive:
                    change=-change
                v=100+change
                bars=[[d["entry"],100,100,100,100,10],[d["exit"],v,v,v,v,10]]
                prices[c]=evaluate_holding(bars,d["entry"],d["exit"],cost_bps=15)
            result=e.outcome(d,prices,0.)
            result["index_prices"]=[100,100]
            book["results"][d["id"]]=result
        e.fit(book,p,p.day[i],stamp)
        stage=e.select_period(book,p,p.day[i],dict(id=f"{j:024x}",frozen_at=p.t(i).isoformat()),lambda:stamp)
        assert stage in ("frozen","control")
        status.append(mine.run(book,p,stage,lambda:stamp+timedelta(seconds=1)))
        mine.ensure_prefix(before,book)
        assert status[-1]!="retained"
        if j<4:assert status[-1]=="locked"
        if j==4:
            assert status[-1]=="pending"
        if j==5:
            assert status[-1]=="embargo"
    lab=book["mining"]
    assert len(lab["rounds"])==2
    first,last=lab["rounds"]
    assert last["feedback"]["keep"]==positive
    assert last["parent"]==(first["pick"] if positive else None)
    original=next(c["spec"] for c in first["candidates"] if c["key"]==first["pick"])
    retained=sum(ms.is_child(c["spec"],original)for c in last["candidates"])
    if positive:assert retained==2
    assert not set(c["key"] for c in first["candidates"]) & set(c["key"]for c in last["candidates"])
    mine.verify(lab,book,m,stamp+timedelta(seconds=1),p.frame)
    return p,book,stamp+timedelta(seconds=1)


class ConsecutiveExperiments(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p, cls.book, cls.stamp = example('US',True)

    def test_feedback_only_after_an_entire_generation_and_embargo(self):
        lab = self.book["mining"]
        first,second = lab["rounds"]
        self.assertTrue(second["feedback"]["keep"])
        self.assertEqual(second["parent"],first["pick"])
        _,other,_=example("HK",False)
        failed=other["mining"]["rounds"][-1]
        self.assertIsNone(failed["parent"])
        self.assertFalse(failed["feedback"]["keep"])

    def test_can_not_buy_twice_or_travel_back_in_time(self):
        b=deepcopy(self.book)
        original=deepcopy(b)
        self.assertEqual(mine.run(b,self.p,"holding",lambda:self.stamp),"idle")
        self.assertEqual(mine.run(b,self.p,"control",lambda:self.stamp-timedelta(hours=2)),"retained")
        self.assertEqual(mine.run(b,self.p,"control",lambda:self.stamp+timedelta(days=5)),"late")
        current=b["mining"]["rounds"][-1]
        self.assertEqual(mine.run(b,self.p,"control",lambda:self.stamp),
                         "duplicate" if current["pick"] else "embargo")
        self.assertEqual(original,b)

    def test_unpaid_period_prevents_feedback(self):
        b=deepcopy(self.book)
        lab=b["mining"]
        paid=lab["trials"][:4]
        self.assertIsNone(mine.feedback(paid[:3],b["results"],b["decisions"]))
        self.assertIsNotNone(mine.feedback(paid,b["results"],b["decisions"]))
        del b["results"][paid[1]["decision"]]
        self.assertIsNone(mine.feedback(paid,b["results"],b["decisions"]))
        with self.assertRaises(ValueError):
            mine.verify(lab,b,'US',self.stamp,self.p.frame)

    def test_replay_rejects_a_different_basket_even_if_resigned(self):
        b=deepcopy(self.book)
        lab=b["mining"]
        t=lab["trials"][0]
        t["selected"].reverse()
        t["id"]=digest({k:v for k,v in t.items() if k!="id"})
        lab["rounds"].pop()
        lab["trials"]=lab["trials"][:4]
        with self.assertRaises(ValueError):
            mine.verify(lab,b,"US",self.stamp,self.p.frame)
        with self.assertRaises(ValueError):
            mine.ensure_prefix(self.book,b)

    def test_forged_feedback_timing_or_spec_rejected(self):
        for cause in ("future","feedback","float","tamper","extra","unknown"):
            b=deepcopy(self.book)
            lab=b["mining"]
            r=lab["rounds"][-1]
            if cause=="future":
                r["at"]=(self.stamp+timedelta(days=1)).isoformat()
            elif cause=="feedback":
                r["feedback"]["vs_index"]+=.05
            elif cause=="float":
                c=r["candidates"][-1]
                c["spec"]["terms"][0]["days"]*=1.0
                old=c["key"]
                c["key"]=digest(c["spec"])
                if r["pick"]==old:r["pick"]=c["key"]
            elif cause=="extra":r["operating_command"]=True
            elif cause=="tamper":r["candidates"][0]["changed"]=-1
            else:r["candidates"][0]["blockers"].append("admit")
            old=r["id"]
            r["id"]=digest({k:v for k,v in r.items() if k!="id"})
            for t in lab["trials"]:
                if t["round"]==old:
                    t["round"]=r["id"]
                    t["id"]=digest({k:v for k,v in t.items() if k!="id"})
            with self.subTest(cause=cause), self.assertRaises(ValueError):
                mine.verify(lab,b,"US",self.stamp,self.p.frame)

    def test_no_change_in_primary_rules_and_no_gaps_marked_as_losses(self):
        self.assertNotIn("mining",e.new_book())
        b=deepcopy(self.book)
        del b["mining"]
        with self.assertRaises(ValueError):
            mine.ensure_prefix(self.book,b)
        self.assertFalse(b["checks"])
        self.assertEqual(len(b["decisions"]),7)
        self.assertEqual(set(self.book["results"]),set(b["results"]))


class ExpiredExperiments(TestCase):
    """The calendar is real. Prices, outcomes and the missing record are synthetic."""

    @staticmethod
    def advance(p,b,i):
        stamp=p.t(i)+timedelta(seconds=3)
        stage=e.select_period(b,p,p.day[i],dict(id=f"{i:024x}",frozen_at=p.t(i).isoformat()),lambda:stamp)
        assert stage in ("frozen","control")
        return stamp+timedelta(seconds=1)

    @classmethod
    def pending(cls,market):
        p,b,_ = example(market,True)
        lab=b["mining"]
        lab["rounds"]=lab["rounds"][:1]
        lab["trials"]=lab["trials"][:4]
        missing=lab["trials"][1]["decision"]
        restore=b["results"].pop(missing)
        # Fourth holding exits i=117. The strict boundary is i=137.
        assert lab["trials"][-1]["exit"]==p.day[117]
        return p,b,missing,restore

    @classmethod
    def setUpClass(cls):
        cls.p,cls.before,cls.gap,cls.restore=cls.pending("US")
        b=deepcopy(cls.before)
        cls.stamp=cls.advance(cls.p,b,138)
        cls.status=mine.run(b,cls.p,"control",lambda:cls.stamp)
        assert cls.status in ("locked","rejected")
        cls.after=b

    def test_strict_twenty_closed_sessions_not_days_or_number_of_runs(self):
        for market in ("US","HK"):
            p,b,_,_=self.pending(market) if market=="HK" else (self.p,deepcopy(self.before),None,None)
            before=deepcopy(b)
            stamp=self.advance(p,b,137)
            self.assertGreater((stamp-p.t(117)).days,20)
            for _ in range(2):
                self.assertEqual(mine.run(b,p,"control",lambda:stamp),"pending")
                self.assertFalse(b["mining"]["unresolved"])
            b=before
            stamp=self.advance(p,b,138)
            self.assertEqual(mine.run(b,p,"holding",lambda:stamp),"idle")
            self.assertEqual(mine.run(b,p,"control",lambda:stamp+timedelta(days=4)),"late")
            self.assertFalse(b["mining"]["unresolved"])
            self.assertIn(mine.run(b,p,"control",lambda:stamp),("locked","rejected"))
            receipt,=b["mining"]["unresolved"]
            self.assertEqual((receipt["deadline"],receipt["session"]),(p.day[137],p.day[138]))

    def test_no_feedback_no_parent_no_training_on_partially_observed_group(self):
        from scripts.verify_evolution import verify_market
        b=deepcopy(self.after)
        lab=b["mining"]
        first,last=lab["rounds"]
        receipt,=lab["unresolved"]
        original=self.before["mining"]["trials"]
        self.assertEqual(receipt["round"],first["id"])
        self.assertEqual(receipt["missing"],[self.gap])
        self.assertEqual(receipt["trials"],[t["id"] for t in original])
        self.assertEqual(original,lab["trials"][:4])
        self.assertEqual(self.before["results"],b["results"])
        self.assertIsNone(last["feedback"])
        self.assertIsNone(last["parent"])
        self.assertGreater(last["end"],original[-1]["exit"])
        self.assertTrue(set(last["inputs"]).isdisjoint(d["input"] for d in b["decisions"][:4]))
        self.assertEqual(len(last["basis"]),20)
        mine.ensure_prefix(self.before,b)
        b.update(stage="control",through=self.p.day[138],session=self.p.day[138],valid=40,total=40,
                 mining_status=self.status,missing={d["id"]:["US.T01"] for d in b["decisions"]
                                                   if d["exit"]<=self.p.day[138] and d["id"] not in b["results"]})
        verify_market("US",b,self.stamp)

    def test_late_winner_remains_ineligible_and_all_four_quarantined_forever(self):
        b=deepcopy(self.after)
        frozen=deepcopy(b["mining"])
        b["results"][self.gap]=self.restore
        self.assertTrue(mine.feedback(frozen["trials"][:4],b["results"],b["decisions"])["keep"])
        mine.verify(b["mining"],b,"US",self.stamp,self.p.frame)
        mine.ensure_prefix(self.after,b)
        self.assertEqual(b["mining"],frozen)
        rows=mine._clean_training(frozen,b,self.p,self.p.day[160])
        blocked={d["input"] for d in b["decisions"][:4]}
        self.assertFalse(blocked & {r["id"] for r in rows})
        self.assertEqual([v["id"] for v in rows],frozen["rounds"][-1]["inputs"])

    def test_offline_replay_uses_original_inputs_even_after_a_late_fill(self):
        from unittest.mock import patch
        b=deepcopy(self.after)
        b["results"][self.gap]=self.restore
        self.assertEqual(mine.audit_inputs(b,self.p,self.stamp),2)
        with patch.object(self.p,"prior_rows",return_value=[]), self.assertRaises(ValueError):
            mine.audit_inputs(b,self.p,self.stamp)

    def test_freeze_is_committed_even_without_a_new_label_and_survives_late_payment(self):
        b=deepcopy(self.before)
        latest=b["decisions"][4]["id"]
        later=b["results"].pop(latest)
        stamp=self.advance(self.p,b,138)
        self.assertEqual(mine.run(b,self.p,"control",lambda:stamp),"training")
        event,=deepcopy(b["mining"]["unresolved"])
        self.assertEqual(len(b["mining"]["rounds"]),1)
        b["results"][self.gap]=self.restore
        b["results"][latest]=later
        stamp=self.advance(self.p,b,143)
        self.assertIn(mine.run(b,self.p,"control",lambda:stamp),("locked","rejected"))
        self.assertEqual([event],b["mining"]["unresolved"])
        new=b["mining"]["rounds"][-1]
        self.assertIsNone(new["feedback"])
        self.assertIsNone(new["parent"])

    def test_broken_search_cannot_undo_the_unresolved_receipt(self):
        from unittest.mock import patch
        b=deepcopy(self.before)
        stamp=self.advance(self.p,b,138)
        with patch.object(ms,"propose",side_effect=ValueError("no proposals")):
            self.assertEqual(mine.run(b,self.p,"control",lambda:stamp),"retained")
        self.assertEqual(b["mining"]["unresolved"],self.after["mining"]["unresolved"])
        self.assertEqual(b["mining"]["trials"],self.before["mining"]["trials"])
        self.assertEqual(b["mining"]["rounds"],self.before["mining"]["rounds"])

    def test_never_expire_incomplete_registration_or_an_already_complete_group(self):
        b=deepcopy(self.before)
        b["mining"]["trials"].pop()
        stamp=self.advance(self.p,b,138)
        self.assertFalse(mine._reserve(b["mining"],b,"US",b["decisions"][-1],lambda:stamp))
        b=deepcopy(self.before)
        b["results"][self.gap]=self.restore
        stamp=self.advance(self.p,b,138)
        self.assertIn(mine.run(b,self.p,"frozen",lambda:stamp),("locked","rejected"))
        self.assertFalse(b["mining"]["unresolved"])
        self.assertTrue(b["mining"]["rounds"][-1]["feedback"]["keep"])

    def test_archive_prefix_and_legacy_transition_are_one_way(self):
        old=deepcopy(self.before)
        del old["mining"]["unresolved"]
        old["mining"]["definition"]=mine.LEGACY
        mine.verify(old["mining"],old,"US",self.stamp,self.p.frame)
        current=deepcopy(old)
        moment=self.advance(self.p,current,138)
        self.assertEqual(mine.run(current,self.p,"control",lambda:moment),self.status)
        mine.ensure_prefix(old,current)
        self.assertEqual(current,self.after)
        previous=deepcopy(self.before)
        previous["results"][self.gap]=self.restore
        with self.assertRaises(ValueError):
            mine.ensure_prefix(previous,current)
        with self.assertRaises(ValueError):
            mine.ensure_prefix(self.before,old)
        current["mining"]["unresolved"].clear()
        with self.assertRaises(ValueError):
            mine.ensure_prefix(self.after,current)

    def test_resigned_tampering_rejected(self):
        def resign(item):
            item["id"]=digest({k:v for k,v in item.items() if k!="id"})
        for cause in ("missing","receipt","foreign","deadline","duplicate","trials","paid",
                      "late","source","timing","covered","parent","verdict","payload","drop"):
            b=deepcopy(self.after)
            lab=b["mining"]
            item=lab["unresolved"][0]
            last=lab["rounds"][-1]
            old=last["id"]
            if cause=="missing":item["missing"].clear()
            elif cause=="receipt":item["evidence"]="f"*64
            elif cause=="foreign":item["missing"]=[b["decisions"][-1]["id"]]
            elif cause=="deadline":item["deadline"]=self.p.day[136]
            elif cause=="duplicate":lab["unresolved"].append(deepcopy(item))
            elif cause=="trials":item["trials"].reverse()
            elif cause=="paid":del b["results"][b["decisions"][2]["id"]]
            elif cause=="late":item["at"]=(self.stamp+timedelta(seconds=2)).isoformat()
            elif cause=="source":last["basis"][-1]["evidence"]="e"*64
            elif cause=="timing":last["basis"][-1]["exit"]=self.p.day[131]
            elif cause=="covered":
                old_d=b["decisions"][3]
                last["inputs"][-1]=old_d["input"]
                last["end"]=old_d["exit"]
                last["basis"][-1]=dict(entry=old_d["entry"],exit=old_d["exit"],frame=old_d["frame"],
                                         evidence=digest(b["results"][old_d["id"]]["returns"]))
                last["source"]=digest([r["evidence"] for r in last["basis"]])
            elif cause=="parent":last["parent"]=lab["rounds"][0]["pick"]
            elif cause=="verdict":last["feedback"]={"keep":False}
            elif cause=="payload":item["message"]="hidden"
            elif cause=="drop":lab["unresolved"].clear()
            resign(item)
            resign(last)
            for trial in lab["trials"]:
                if trial["round"]==old:
                    trial["round"]=last["id"]
                    resign(trial)
            with self.subTest(cause=cause), self.assertRaises(ValueError):
                mine.verify(lab,b,"US",self.stamp,self.p.frame)


class FinishedDeck(TestCase):
    def test_idle_preserves_exhaustion_without_dropping_a_last_valid_trial(self):
        from unittest.mock import patch
        with patch.dict(ms.POLICY,capacity=4):
            book = dict(mining=mine.new_lab(), results={})
            lab = book["mining"]
            self.assertEqual(mine.run(book,None,"settle",None),"idle")
            lab["rounds"] = [dict(id="r",pick=None,candidates=[{}]*4)]
            self.assertEqual(mine.run(book,None,"settle",None),"exhausted")
            lab["rounds"][0]["pick"] = "z"
            self.assertEqual(mine.run(book,None,"settle",None),"idle")
            lab["trials"] = [dict(round="r",decision=str(j)) for j in range(mine.TESTS)]
            book["results"] = {"0":{}, "1":{}, "2":{}}
            self.assertEqual(mine.run(book,None,"settle",None),"idle")
            before = deepcopy(book)
            book["results"]["3"] = {}
            self.assertEqual(mine.run(book,None,"settle",None),"exhausted")
            self.assertEqual(lab, before["mining"])
            del book["results"]["3"]
            lab["unresolved"].append(dict(round="r"))
            self.assertEqual(mine.run(book,None,"failed",None),"exhausted")
