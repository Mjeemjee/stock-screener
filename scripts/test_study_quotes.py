"""Offline checks for the website study quote adapter."""
from datetime import timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch

from screener import long_horizon as study
from screener.tracking import freeze_snapshot, write_json
from scripts import study_quotes as quotes


def bar(d, p=10, volume=100):
    return [d, p, p + 1, p - 1, p, volume]


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


class StudyQuotes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cal = study.calendar('US')
        dates = cls.cal.sessions_in_range('2024-01-02', '2026-05-01')
        cls.days = [study.day(d) for d in dates]
        cls.entry = cls.days[350]
        cls.exit = cls.days[350 + study.POLICY['horizon']]
        cls.now = cls.cal.session_close(str(cls.exit)).to_pydatetime() + timedelta(minutes=1)
        cls.series = [bar(d) for d in cls.days if d <= cls.exit]

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.archive = root / 'scratch'
        self.history = root / 'history'
        self.directory = self.archive / 'long_study'
        self.cache = self.directory / 'prices'
        self.universe = root / 'members.json'
        self.members('US.A', 'US.Z')
        patcher = patch.object(quotes, 'UNIVERSE', self.universe)
        patcher.start()
        self.addCleanup(patcher.stop)

    def members(self, *names):
        markets = {}
        for code in names:
            markets.setdefault(code[:2], []).append({'code': code})
        write_json(self.universe, markets)

    def frozen(self, code='US.Z'):
        date = self.cal.session_open(str(self.entry)).to_pydatetime() - timedelta(minutes=3)
        record = freeze_snapshot({'generated_at': date.isoformat(), 'strategies': [], 'market': 'US',
                                  'selected': {key: [code] for key in study.VARIANTS}},
                                 self.directory, frozen_at=date)
        return self.directory / 'snapshots' / (record['id'] + '.json')

    def save(self, code, bars):
        path = self.cache / (code + '.json')
        write_json(path, {'bars': bars})
        return path

    def run_refresh(self, fetch, now=None, budget=1, **kw):
        return quotes.refresh(self.archive, self.history, now or self.now, budget=budget,
                              fetch=fetch, workers=1, **kw)

    def test_cohort_first_requires_both_sides_and_writes_only_price_cache(self):
        manifest = self.frozen()
        cached = self.save('US.Z', self.series[:-1])
        write_json(self.history / 'us.json', {'stocks': [{'code': 'US.A', 'bars': self.series[:-1]}]})
        protected = [manifest, self.history / 'us.json']
        before = [p.read_bytes() for p in protected]
        fetch = Mock(return_value=self.series + [bar(self.days[372])])
        summary = self.run_refresh(fetch)
        self.assertEqual((summary['required'], summary['updated'], summary['remaining']), (1, 1, 0))
        self.assertEqual(fetch.call_args.args, ('US.Z',))
        self.assertEqual(fetch.call_args.kwargs['required'], {self.entry: True, self.exit: True})
        self.assertLessEqual(fetch.call_args.kwargs['deadline'], time.monotonic()+18)
        self.assertEqual(read(cached)['bars'], self.series)
        self.assertEqual(before, [p.read_bytes() for p in protected])
        self.assertFalse((self.directory / 'settled').exists())
        self.assertEqual(self.run_refresh(fetch)['attempted'], 0)
        self.assertEqual(fetch.call_count, 1)

    def test_refuses_isolated_exit_and_discontinuous_or_nontrading_pairs(self):
        self.frozen()
        path = self.save('US.Z', self.series[:-1])
        before = path.read_bytes()
        unsafe = [[self.series[-1]], self.series[:-1], self.series[:-1]+[bar(self.exit, 40)],
                  self.series[:-1]+[bar(self.exit, 10, 0)],
                  [bar(d, volume=0) if d == self.entry else bar(d) for d in self.days],
                  self.series + [self.series[-1]], self.series[:-1]+[[self.exit,10,9,8,10,100]]]
        for n, bars in enumerate(unsafe):
            with self.subTest(n=n):
                result = self.run_refresh(Mock(return_value=bars), now=self.now+timedelta(minutes=n))
                self.assertEqual((result['updated'], result['remaining']), (0, 1))
                self.assertEqual(path.read_bytes(), before)

    def test_incomplete_session_is_not_a_gap_and_cannot_be_written(self):
        self.frozen()
        self.save('US.Z', self.series[:-1])
        now = self.cal.session_open(str(self.exit)).to_pydatetime() + timedelta(hours=1)
        result = self.run_refresh(Mock(return_value=self.series), now=now)
        self.assertEqual(result['required'], 0)
        self.assertEqual(result['updated'], 1)
        self.assertEqual(read(self.cache / 'US.A.json')['bars'][-1][0], self.days[370])

    def test_prior_bad_high_does_not_erase_unrelated_dual_quotes(self):
        self.frozen()
        dirty = self.series.copy()
        dirty[20] = [dirty[20][0], 10, 9, 8, 10, 100]
        self.save('US.Z', dirty)
        result = self.run_refresh(Mock(return_value=[]))
        self.assertEqual(result['required'], 0)

    def test_observed_no_trade_cannot_be_replaced_by_a_later_quote(self):
        self.members('US.Z')
        self.frozen()
        rows = [bar(b[0], volume=0) if b[0] == self.entry else b for b in self.series[:-1]]
        path = self.save('US.Z', rows)
        before = path.read_bytes()
        result = self.run_refresh(Mock(return_value=self.series))
        self.assertEqual((result['required'], result['updated']), (0, 0))
        self.assertEqual(path.read_bytes(), before)

    def test_rejects_boolean_prices_or_duplicate_dates(self):
        for bars in ([[self.exit, True, 2, 1, 1, 100]], self.series + [self.series[-1]]):
            self.assertEqual(quotes._safe(bars, 'US', self.now, {}), [])

    def test_already_sealed_is_never_reopened(self):
        manifest = self.frozen()
        sealed = self.directory / 'settled' / manifest.name
        write_json(sealed, {'immutable': True})
        fetch = Mock(return_value=[])
        result = self.run_refresh(fetch)
        self.assertEqual(result['required'], 0)
        self.assertEqual(fetch.call_args.args, ('US.A',))
        self.assertEqual(read(sealed), {'immutable': True})

    def test_only_full_recent_panel_is_allowed_outside_a_settlement(self):
        self.members('US.A')
        for i, bars in enumerate((self.series[-250:], self.series[:-1],
                                  self.series[:-2]+self.series[-1:],
                                  self.series[:-1]+[bar(self.exit, volume=0)])):
            summary = self.run_refresh(Mock(return_value=bars), self.now+timedelta(minutes=i))
            self.assertEqual(summary['updated'], 0)
            self.assertFalse((self.cache / 'US.A.json').exists())
        summary = self.run_refresh(Mock(return_value=self.series), self.now+timedelta(minutes=5))
        self.assertEqual(summary['markets']['US']['after'], 1)

    def test_same_clock_no_duplicate_budget_and_failures_rotate(self):
        fetch = Mock(side_effect=TimeoutError)
        first = self.run_refresh(fetch)
        second = self.run_refresh(fetch)
        third = self.run_refresh(fetch, self.now+timedelta(minutes=1))
        self.assertEqual((first['failed'], second['attempted'], third['failed']), (1,0,1))
        self.assertEqual([call.args[0] for call in fetch.call_args_list], ['US.A', 'US.Z'])

    def test_zero_budget_expired_deadline_bad_timestamp_and_invalid_symbol(self):
        fetch = Mock()
        self.assertEqual(self.run_refresh(fetch, budget=0)['attempted'], 0)
        self.assertEqual(self.run_refresh(fetch, seconds=0)['attempted'], 0)
        with self.assertRaises(ValueError):
            self.run_refresh(fetch, self.now.replace(tzinfo=None))
        self.members('US../bad')
        with self.assertRaises(ValueError):
            self.run_refresh(fetch)
        fetch.assert_not_called()
        self.assertFalse(self.cache.exists())

    def test_threshold_gets_the_last_missing_name_before_distant_panel(self):
        names = ['US.X%02d' % n for n in range(35)]
        self.members('HK.00100', *names)
        write_json(self.history / 'us.json', {'stocks': [{'code': c, 'bars': self.series}
                                                         for c in names[:29]]})
        fetch = Mock(return_value=self.series)
        result = self.run_refresh(fetch)
        self.assertEqual(fetch.call_args.args, ('US.X29',))
        self.assertEqual(result['markets']['US']['after'], 30)

    def test_hk_half_sessions_use_one_current_native_reply_even_for_prior_open(self):
        from datetime import datetime, timezone
        now = datetime(2026,12,31,21,10,tzinfo=timezone.utc)
        hk = [bar(d, 17) for d in (20261223,20261224,20261230,20261231)]
        with patch.object(quotes, 'fetch_single', return_value=hk) as native, \
             patch.object(quotes, '_yahoo') as stale:
            out = quotes._study_fetch("HK.02328",required={20261223: True},now=now,deadline=time.monotonic()+15)
        self.assertEqual(out,hk)
        self.assertEqual(native.call_args.kwargs['latest'],20261231)
        self.assertFalse(native.call_args.kwargs['yahoo'])
        stale.assert_not_called()

    def test_unsupported_market_and_aliases(self):
        self.assertEqual(quotes._symbol('US.BRK.B'), 'BRK-B')
        self.assertEqual(quotes._symbol('HK.00826'), '0826.HK')
        self.assertEqual(quotes._symbol('HK.09988'), '9988.HK')
        with self.assertRaises(ValueError):
            quotes.fetch_bars('US.X/elsewhere', {}, time.monotonic()+3)

    def test_historical_jump_needs_clean_intact_window_and_earlier_partner(self):
        series = [bar(d, 40 if i < 40 else 10) for i,d in enumerate(self.days[:372])]
        with patch.object(quotes, 'fetch_single', return_value=[]), \
             patch.object(quotes.history_fetch, 'fetch_yahoo_kline', return_value=series):
            response = quotes.fetch_bars('US.MBX', {self.exit: True}, time.monotonic()+10)
            self.assertEqual(response, series[41:])
            for d in (self.days[10], self.days[40], self.days[80]):
                self.assertIsNone(quotes.fetch_bars('US.MBX', {d: True}, time.monotonic()+10))
        series[-8:] = [bar(d, 60) for d in self.days[364:372]]
        with patch.object(quotes, 'fetch_single', return_value=[]), \
             patch.object(quotes.history_fetch, 'fetch_yahoo_kline', return_value=series):
            self.assertIsNone(quotes.fetch_bars('US.MBX', {self.exit: True}, time.monotonic()+10))

    def test_fetch_bars_keeps_primary_and_skips_network_past_deadline(self):
        with patch.object(quotes, 'fetch_single', return_value=self.series) as existing, \
             patch.object(quotes.history_fetch, 'fetch_yahoo_kline') as extra:
            self.assertEqual(quotes.fetch_bars('US.A', {self.exit: True}, time.monotonic()+5), self.series)
            self.assertIsNone(quotes.fetch_bars('US.A', {self.exit: True}, time.monotonic()-1))
            self.assertEqual(existing.call_count, 1)
            extra.assert_not_called()

    def test_study_source_has_bounded_backup_and_rejects_wrong_dates(self):
        self.members('US.Z')
        self.frozen()
        with patch.object(quotes.history_fetch, 'fetch_yahoo_kline', return_value=self.series[:-1]), \
             patch.object(quotes, 'fetch_single', return_value=self.series) as backup:
            result = self.run_refresh(None)
        self.assertEqual(result['remaining'], 0)
        self.assertEqual(backup.call_args.kwargs['required'], {self.entry: False,self.exit: True})
        self.assertLessEqual(backup.call_args.kwargs['deadline'], time.monotonic()+18)


if __name__ == '__main__':
    unittest.main()
