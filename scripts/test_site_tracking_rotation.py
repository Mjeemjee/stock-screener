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
