"""Public history audit and settlement-only migrations. No online data."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import hashlib
import json
import shutil

from screener.tracking import write_json
from scripts import site_events as events, site_hygiene, site_tracking as tracking
from scripts import test_site_tracking as examples
from scripts.test_site_events import row
from scripts.verify_public_build import verify


class Checks(TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory()))
        self.data=self.root/"data"
        self.history=self.data/"history"
        self.through={"HK":20261231,"US":20261230}
        self.bar=[20261230,10,12,9,11,9]
        self.close=[20261231,11,12,10,11,1]
        for m,c in (("HK","HK.00001"),("US","US.A")):
            self.write(m.lower(),{"stocks":[{"code":c,"bars":[self.bar]+([self.close] if m=="HK" else [])}]})
        self.write("index",{"indexes":{"SPX":{"bars":[self.bar]},"HSI":{"bars":[self.bar,self.close]}}})

    def write(self,name,content):
        write_json(self.history/(name+".json"),content)

    def snapshot(self):
        return site_hygiene.snapshot(self.history,self.through)

    def test_exact_content_including_index_and_per_market_last_days(self):
        result=self.snapshot()
        self.assertEqual(result["series"],4)
        self.assertEqual(result["bars"],6)
        self.assertEqual(result["markets"]["HK"],dict(stocks=1,current=1,expected=20261231,last=20261231,index=20261231))
        self.assertEqual(result["markets"]["US"]["index"],20261230)
        self.assertEqual(result["sha256"]["index.json"],hashlib.sha256((self.history/"index.json").read_bytes()).hexdigest())
        self.assertNotIn(str(self.root),json.dumps(result))
        self.assertEqual(result["split_symbols"],0)
        self.assertEqual(self.snapshot(),result)

    def test_held_stock_or_benchmark_never_inherits_the_settlement_date(self):
        self.write("hk",{"stocks":[{"code":"HK.00001","bars":[self.bar]}]})
        self.write("index",{"indexes":{"SPX":{"bars":[self.bar]},"HSI":{"bars":[self.bar]}}})
        d=self.snapshot()
        self.assertEqual(d["markets"]["HK"],dict(expected=20261231,current=0,stocks=1,last=20261230,index=20261230))
        self.assertEqual(d["markets"]["US"]["current"],1)

    def test_split_jump_is_only_a_lead_no_price_edited(self):
        self.write("hk",{"stocks":[{"code":"HK.00001","bars":[self.bar,[20261231,110,112,108,111,500]]}]})
        before=(self.history/"hk.json").read_bytes()
        r=self.snapshot()
        self.assertEqual(r["split_codes"],["HK.00001"])
        self.assertEqual((self.history/"hk.json").read_bytes(),before)

    def test_gaps_become_unknown_and_invalid_dates_never_advance_a_pool(self):
        (self.history/"us.json").unlink()
        self.write("index",{"indexes":{"HSI":{"bars":[[20261232,1,2,1,2,10]]}}})
        r=self.snapshot()
        self.assertEqual(r["status"],"partial")
        self.assertEqual(r["violations"],1)
        for k in ("last","index"):
            self.assertIsNone(r["markets"]["US"][k])
        self.assertIsNone(r["markets"]["HK"]["index"])
        self.write("hk",{})
        self.write("index",{})
        r=self.snapshot()
        self.assertEqual(r["status"],"unavailable")
        self.assertEqual(r["series"],0)

    def test_changing_a_built_history_file_or_metadata_invalidates_this_report(self):
        (self.root/"index.html").write_text("test")
        write_json(self.data/"screener_results.json",{})
        t={"settled_through":self.through,"history_refresh":{}}
        write_json(self.data/"tracking.json",t)
        verify(self.root)  # prior distribution
        site_hygiene.record(self.history,t)
        write_json(self.data/"tracking.json",t)
        verify(self.root)
        changed=deepcopy(t)
        changed["history_refresh"]["hygiene"]["bars"]=100000
        write_json(self.data/"tracking.json",changed)
        with self.assertRaisesRegex(ValueError,"History audit"):
            verify(self.root)
        write_json(self.data/"tracking.json",t)
        self.write("hk",{"stocks":[{"code":"HK.00001","bars":[self.bar]}]})
        with self.assertRaisesRegex(ValueError,"History audit"):
            verify(self.root)

    def test_manual_republish_only_updates_explanations(self):
        fixture=examples.WebsiteSettlement()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        source=fixture.old/"tracking.json"
        shutil.copyfile(source,fixture.data/"tracking.json")
        base=tracking.load(source)
        tracking.refresh_diagnostics(fixture.data,fixture.archive)
        refreshed=tracking.load(fixture.data/"tracking.json")
        self.assertNotIn("hygiene",refreshed["history_refresh"])  # No settlement dates on legacy fixtures
        self.assertIn("event_edition",refreshed["history_refresh"])
        self.assertEqual({k:v for k,v in base.items() if k!="history_refresh"},
                         {k:v for k,v in refreshed.items() if k!="history_refresh"})
        tracking.refresh_diagnostics(fixture.data,fixture.archive)
        self.assertEqual(refreshed,tracking.load(fixture.data/"tracking.json"))
        refreshed["settled_through"]=self.through
        write_json(fixture.data/"tracking.json",refreshed)
        tracking.refresh_diagnostics(fixture.data,fixture.archive)
        report=tracking.load(fixture.data/"tracking.json")
        self.assertEqual(report["history_refresh"]["hygiene"]["status"],"partial")
        self.assertEqual(report["evaluations"],base["evaluations"])
        site_hygiene.verify(fixture.data,report)


class NoteChecks(TestCase):
    @staticmethod
    def records(code):
        hit=dict(code=code,name=events.EVENTS[code][0])
        return [{"id":"one","payload":{"strategies":[dict(meta=dict(id="momentum_breakout"),hits=[hit])]}}]

    def test_upgrade_preserves_old_scope_without_accepting_wrong_explanations(self):
        code="US.OGN"
        records=self.records(code)
        missing=row(code,20261210,20261211,status="missing_exit",return_pct=None)
        report=dict(history_refresh={},evaluations=[missing])
        events.annotate(records,report)
        old=deepcopy(report)
        legacy=deepcopy(report)
        legacy["history_refresh"]={"event_gaps":deepcopy(report["history_refresh"]["event_gaps"])}
        name,start,filing=events.EVENTS[code]
        newer={**events.EVENTS,code:(name,start,filing+"l")}
        with patch.object(events,"EDITION",2),patch.object(events,"EVENTS",newer),patch.dict(events.EDITIONS,{2:newer}):
            for source in (old,legacy):
                events.verify_notes(records,source,restoring=True)
                with self.assertRaises(ValueError):
                    events.verify_notes(records,source)
                bad=deepcopy(source)
                bad["history_refresh"]["event_gaps"][0]["first"]+=1
                with self.assertRaises(ValueError):
                    events.verify_notes(records,bad,restoring=True)
            events.annotate(records,report)
            events.verify_notes(records,report)
            self.assertEqual(report["history_refresh"]["event_edition"],2)
            self.assertEqual(report["evaluations"],old["evaluations"])
            report["history_refresh"]["event_edition"]=99
            with self.assertRaises(ValueError):
                events.verify_notes(records,report,restoring=True)

    def test_old_confirmed_results_with_late_issuer_news_are_flagged_once_per_leg(self):
        for code in ("US.OGN","US.BKH","US.NWE"):
            records=self.records(code)
            mature=row(code,20261022,20261228)
            before=deepcopy(mature)
            report=dict(history_refresh={},evaluations=[mature])
            events.annotate(records,report)
            events.verify_notes(records,report,restoring=True)
            self.assertEqual(mature,before)
            notes=report["history_refresh"]["event_reviews"]
            self.assertEqual(len(notes),0 if code=="US.NWE" else 2)
            if notes:
                notes[0]["entry"]+=1
                with self.assertRaises(ValueError):
                    events.verify_notes(records,report)
            mature["baskets"]["original"]["holdings"][0]["price_evidence"]={"symbol":"US.HZN"}
            events.annotate(records,report)
            self.assertFalse(any(n["side"]=="original"for n in report["history_refresh"]["event_reviews"]))
