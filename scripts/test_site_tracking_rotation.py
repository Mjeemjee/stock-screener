"""Offline coverage for formal settlement fairness, exact sessions and scan warnings."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from scripts import site_tracking as site
from scripts import test_site_tracking as original


class PriceRotation(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.archive = Path(temp.name)
        self.a = self.archive / 'fetch_attempts.json'
        self.clock = datetime(2026, 12, 31, 22, tzinfo=timezone.utc)
        self.exits = {f'US.OLD{n:03d}':{20261210:False,20261217:True} for n in range(180)}
        self.entries = {f'US.NEW{n:03d}':{20261230:False} for n in range(180)}

    def test_day_rollover_and_one_entry_among_180_dead_exits(self):
        needs = {**self.exits, 'US.NEW':{20261230:False}}
        with patch.object(site.site_pairs,'retrieve',return_value=[]):
            a = site.refresh(needs,{},self.archive,self.clock,None,180)
            b = site.refresh(needs,{},self.archive,self.clock+timedelta(days=1),None,180)
        self.assertEqual(len(set(a)),180)
        self.assertEqual(len(set(b)),180)
        self.assertIn('US.NEW',a[:4])
        self.assertEqual(set(a+b),set(needs))
        self.assertEqual(len(site.load(self.a)),181)
        self.assertFalse((self.archive/'prices').exists())

    def test_retries_are_not_displaced_by_a_continuous_inflow(self):
        needs = {**self.exits, **self.entries}
        attempts = {c:(self.clock-timedelta(days=1)).isoformat()
                    for c in (list(self.exits)[:50] + list(self.entries)[:50])}
        queue = site.price_queue(needs,attempts,180)
        self.assertEqual(len(set(queue)),180)
        self.assertEqual(len(set(queue)&set(self.entries)),45)
        self.assertGreaterEqual(len(set(queue)&set(self.entries)&set(attempts)),11)
        self.assertGreaterEqual(len(set(queue)&set(self.exits)&set(attempts)),33)
        self.assertEqual(site.price_queue(needs,attempts,0),[])
        with self.assertRaises(ValueError):
            site.price_queue(needs,attempts,-1)

    def test_same_time_retries_and_timezone_offsets_use_actual_attempt_order(self):
        needs = {'US.A':{20261230:True},'US.B':{20261230:True},'US.C':{20261230:True}}
        old = {'US.A':'2027-01-01T03:59:00+08:00', 'US.B':'2026-12-31T20:00:00+00:00',
               'US.C':'2026-12-31T20:01:00+00:00'}
        site.write_json(self.a,old)
        with patch.object(site.site_pairs,'retrieve',return_value=[]):
            rounds = [site.refresh(needs,{},self.archive,self.clock,None,1)[0] for _ in range(6)]
        self.assertEqual(rounds,['US.A','US.B','US.C']*2)
        self.assertEqual(site.load(self.a)['US.A'],self.clock.isoformat())

    def test_deadline_defers_unstarted_requests_and_keeps_prior_timestamp(self):
        site.write_json(self.a,{'US.OLD000':'2026-12-31T00:00:00+00:00'})
        before = site.load(self.a)
        fetch = Mock(side_effect=AssertionError)
        self.assertEqual(site.refresh(self.exits,{},self.archive,self.clock,fetch,180,seconds=0),[])
        self.assertEqual(site.load(self.a),before)
        fetch.assert_not_called()

    def test_missing_historical_exit_does_not_hold_independent_new_open_hostage(self):
        needs={'US.A':{20261210:False,20261217:True,20261230:False}}
        windows = {'US.A':{(20261210,20261217)}}
        fresh=[20261230,10,11,9,10,100]
        def reply(code,required,deadline):
            return [fresh] if required == {20261230:False} else None
        fetch=Mock(side_effect=reply)
        sources={}
        stocks={}
        site.refresh(needs,stocks,self.archive,self.clock,fetch,1,sources=sources,windows=windows)
        self.assertEqual(fetch.call_args.kwargs['required'],{20261230:False})
        self.assertLess(fetch.call_args_list[0].kwargs['deadline'],fetch.call_args.kwargs['deadline'])
        self.assertEqual(stocks,{'US.A':[fresh]})
        self.assertEqual(len(sources['US.A']),1)
        self.assertNotIn(20261210,sources['US.A'][0])
        self.assertNotIn(20261217,sources['US.A'][0])

    def test_never_retry_an_entry_alone_for_a_due_pair_or_ignore_volume(self):
        needs={'US.A':{20261210:False,20261217:True}}
        windows={'US.A':{(20261210,20261217)}}
        fetch=Mock(return_value=None)
        site.refresh(needs,{},self.archive,self.clock,fetch,1,windows=windows)
        fetch.assert_called_once()
        self.assertEqual(fetch.call_args.kwargs['required'],needs['US.A'])


class SettlementHealth(TestCase):
    def test_scan_failure_survives_settlement_only_for_the_same_archive(self):
        trial = original.WebsiteSettlement()
        trial.setUp()
        self.addCleanup(trial.doCleanups)
        download = lambda *args, **kwargs: original.history()
        trial.settle(download,attempted=True)
        recent = site.load(trial.data/'screener_results.json')
        self.assertEqual(recent['market_health']['US']['status'],'failed')
        for region in ('US','HK'):
            recent['market_health'][region]['last_success'] = 'ignore old untrusted timestamp'
        site.write_json(trial.old/'screener_results.json',recent)
        trial.settle(download)
        retained = site.load(trial.data/'screener_results.json')
        self.assertEqual(retained['market_health']['US']['status'],'failed')
        self.assertEqual(retained['market_health']['HK']['status'],'failed')
        self.assertNotEqual(retained['market_health']['HK']['last_success'],'ignore old untrusted timestamp')
        recent['archive_id']='another-archive'
        site.write_json(trial.old/'screener_results.json',recent)
        trial.settle(download)
        self.assertEqual(site.load(trial.data/'screener_results.json')['market_health']['US']['status'],'retained')




class CandidateHistory(TestCase):
    def setUp(self):
        from scripts import site_appearances as earlier
        self.api = earlier
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)/"data"
        self.data.mkdir()
        self.code = "HK.00001"
        self.records, rows = [], []
        for n in range(62):
            stamp = f"2026-12-09T03:{n//60:02}:{n%60:02}+00:00"
            kind = "prospective" if n else "historical_import"
            strategies = []
            for name in ("a","b") if n < 51 else ("a",):
                h = dict(code=self.code, original_market_rank=n+1, selection_market_rank=n+1,
                         factor_score=None, reason="not in public history", unreviewed_field=True)
                strategies.append(dict(hits=[h],meta=dict(name=name)))
                rows.append(dict(snapshot_id=str(n), generated_at=stamp, provenance=kind, strategy_name=name,
                                 original_market_rank=n+1, selection_market_rank=n+1, factor_score=None))
            self.records.append(dict(id=str(n), provenance=kind, payload=dict(strategies=strategies,generated_at=stamp)))
        self.tracking = dict(
            archives=[dict(id=r["id"], generated_at=r["payload"]["generated_at"],provenance=r["provenance"])
                      for r in self.records],
            appearances={self.code:rows[-100:]}, securities={self.code:{}}, history_refresh={})
        self.file = self.data/"appearances"/(self.code+".json")
        self.rows = rows

    def test_oldest_thirteen_keep_same_scan_across_page_boundary_and_no_extra_data(self):
        import json
        from scripts.verify_public_build import verify
        from screener.tracking import write_json
        from copy import deepcopy
        old=deepcopy(self.tracking)
        self.api.verify_files(self.data,old)
        self.api.write(self.data,self.records,self.tracking)
        meta = self.tracking["history_refresh"]["appearance_index"]["older"][self.code]
        self.assertEqual((meta["total"],meta["scans"],meta["imported"]),(113,62,2))
        self.assertEqual(self.tracking["appearances"],old["appearances"])
        self.assertEqual(json.loads(self.file.read_bytes())["rows"],self.rows[:13])
        self.api.check_frozen(self.records,self.tracking)
        self.api.verify_files(self.data,self.tracking)
        (self.data.parent/"index.html").touch()
        write_json(self.data/"screener_results.json", {})
        write_json(self.data/"tracking.json",self.tracking)
        self.assertIn("appearances/HK.00001.json",verify(self.data.parent))
        self.api.write(self.data,self.records,self.tracking)
        self.assertNotIn(b"unreviewed", self.file.read_bytes())
        self.assertNotIn(b"reason", self.file.read_bytes())
        self.assertEqual(self.records[0]["payload"]["strategies"][0]["hits"][0]["reason"],"not in public history")
        with self.assertRaises(ValueError):
            self.api.verify_files(self.data,old)
        self.file.write_bytes(self.file.read_bytes().replace(b'"strategy_name":"a"',b'"strategy_name":"b"'))
        with self.assertRaises(ValueError):
            verify(self.data.parent)
        self.file.unlink()
        with self.assertRaises(ValueError):
            self.api.verify_files(self.data,self.tracking)

    def test_bad_rank_or_omitted_history_rejected_against_true_frozen_rows(self):
        from copy import deepcopy
        self.api.write(self.data,self.records,self.tracking)
        for field,value in (("total",110),("imported",0),("scans",63),("sha256","0"*64)):
            bad=deepcopy(self.tracking)
            bad["history_refresh"][self.api.FIELD]["older"][self.code][field]=value
            with self.assertRaises(ValueError):
                self.api.check_frozen(self.records,bad)
            with self.assertRaises(ValueError):
                self.api.verify_files(self.data,bad)
        self.tracking["appearances"][self.code][0]["original_market_rank"]=True
        with self.assertRaises(ValueError):
            self.api.check_frozen(self.records,self.tracking)

    def test_one_hundred_exact_has_no_old_file(self):
        self.records = self.records[:50]
        self.tracking["archives"]=self.tracking["archives"][:50]
        self.tracking["appearances"][self.code]=self.rows[:100]
        self.api.write(self.data,self.records,self.tracking)
        self.assertFalse(self.file.exists())
        self.assertEqual(self.tracking["history_refresh"][self.api.FIELD]["older"],{})
        self.api.verify_files(self.data,self.tracking)

    def test_unlisted_field_or_wrong_security_cannot_be_resealed_as_history(self):
        import json, hashlib
        from copy import deepcopy
        self.api.write(self.data,self.records,self.tracking)
        valid=json.loads(self.file.read_bytes())
        for mutate in (lambda b:b.update(code="US.A"), lambda b:b["rows"][0].update(secret="no"),
                       lambda b:b["rows"].reverse(), lambda b:b.update(extra=True),
                       lambda b:b["rows"][0].update(provenance="prospective"),
                       lambda b:b["rows"][0].update(factor_score=True)):
            bad=deepcopy(valid)
            mutate(bad)
            raw=self.api._bytes(bad)
            self.file.write_bytes(raw)
            self.tracking["history_refresh"][self.api.FIELD]["older"][self.code]["sha256"]=hashlib.sha256(raw).hexdigest()
            with self.assertRaises(ValueError):
                self.api.verify_files(self.data,self.tracking)
