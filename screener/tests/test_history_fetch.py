from datetime import datetime
import json
import unittest
from unittest.mock import call, patch
from urllib.parse import parse_qs, urlsplit

import requests

from screener import history_fetch as history
from screener.daily_bars import (detect_single_day_spikes, detect_split_jumps, merge_bars,
                                 merge_latest, reconcile_bars)


def candle(day, close, opening=None, volume=100):
    opening = close if opening is None else opening
    return [day, opening, max(opening, close), min(opening, close), close, volume]


class DailyBarsTests(unittest.TestCase):
    def test_overnight_requires_both_endpoints_on_same_side(self):
        for prev, opening, close, split in ((396.6, 132.4, 135.6, True), (1.21, 12, 11.88, True),
                                            (31.84, 8.25, 8.05, True), (10.85, 2.70, 2.88, True),
                                            (50.95, 43.35, 16.02, False), (52.9, 54.02, 4.26, False),
                                            (10, 20, 4, False), (10, 11, 25, False)):
            with self.subTest(prev=prev):
                self.assertEqual(detect_split_jumps([candle(1, prev), candle(2, close, opening)]),
                                 [2] if split else [])

    def test_spike_requires_isolated_range_and_overnight_reversal(self):
        for middle in (10.85, 0.5):
            bars = [candle(1, 2.608), candle(2, middle), candle(3, 3.085)]
            self.assertEqual(detect_single_day_spikes(bars), [2])
            self.assertFalse(detect_single_day_spikes(bars, neighbor_tol=.05))
            self.assertFalse(detect_single_day_spikes(bars[:2]))
            bars[2] = candle(3, 3.085, middle)
            self.assertFalse(detect_single_day_spikes(bars))

    def test_aligned_union_keeps_traded_rows_and_preferred_overlap(self):
        old = [candle(1, 10), candle(2, 11), candle(3, 12), candle(4, 13)]
        new = [candle(2, 11, volume=0), candle(3, 12.1), candle(5, 14)]
        expected = [old[0], old[1], new[1], old[3], new[2]]
        self.assertEqual(merge_bars(new, old), expected)
        self.assertEqual(merge_latest(old, new), expected)
        self.assertEqual(merge_latest(new, old), expected)
        with self.assertRaises(ValueError):
            reconcile_bars(new, old[::-1])

    def test_scale_uses_boundary_and_keeps_ohlc_volume_and_input(self):
        for k in (.25, 10):
            old = [[1, 9, 11, 8, 10, 987]] + [candle(d, 10) for d in (2, 3, 4)]
            new = [candle(d, p * k) for d, p in ((2, 10), (3, 10.1), (4, 10.1), (5, 11))]
            result = reconcile_bars(new, old)
            self.assertEqual(result, [[1, 9*k, 11*k, 8*k, 10*k, 987]] + new)
            self.assertEqual(old[0], [1, 9, 11, 8, 10, 987])
            self.assertFalse(detect_split_jumps(result))
            self.assertEqual(reconcile_bars(new, old[:-1]), new)
            self.assertEqual(reconcile_bars(new, old, min_overlap=4), new)

    def test_mixed_ratios_dirty_prefix_and_disjoint_scale_cannot_join(self):
        new = [candle(d, 10) for d in (3, 4, 5)]
        for old in ([candle(1, 100), candle(2, 10)] + new,
                    [candle(d, p) for d, p in enumerate([20, 20, 20, 21, 23], 1)],
                    [candle(1, 100), candle(2, 99)]):
            self.assertEqual(reconcile_bars(new, old), new)
        self.assertEqual(history._select_series([new, [candle(6, 100)]], {6: True}, 3), [candle(6, 100)])

    def test_clean_standby_and_refresh_replace_dirty_rows(self):
        dirty = [candle(1, 100), candle(2, 10), candle(3, 11)]
        clean = [candle(d, 10) for d in (1, 2, 3)]
        self.assertEqual(history._select_series([dirty, clean], None, 3), clean)
        self.assertEqual(history._select_series([dirty, clean], {2: True}, 10), clean)
        self.assertEqual(merge_latest(dirty, clean), clean)
        self.assertEqual(merge_bars(dirty, clean), clean)
        self.assertEqual(merge_latest(clean, dirty), clean)
        self.assertEqual(merge_latest(dirty, clean[-1:]), dirty)

    def test_dirty_prefix_cannot_displace_preferred_but_anchored_tail_can_fill(self):
        dirty = [candle(1, 100)] + [candle(d, 10) for d in range(2, 8)]
        clean = [candle(d, 10, opening=9.9) for d in (3, 4, 6, 7)]
        self.assertEqual(reconcile_bars(clean, dirty), clean[:2] + [dirty[4]] + clean[2:])
        self.assertEqual(reconcile_bars(clean, dirty[:5]), clean)

    def test_scaling_rejects_underflow_instead_of_writing_zero_price(self):
        old = [[1, 10, 10, 5e-324, 10, 987]] + [candle(d, 10) for d in (2, 3, 4)]
        new = [candle(d, 1) for d in (2, 3, 4)]
        self.assertEqual(reconcile_bars(new, old), new)

    def test_wide_volume_surge_is_not_evidence_for_joining_disjoint_scales(self):
        primary = [candle(1, 1)]
        secondary = [[2, 2, 9.5, 1.98, 3.43, 92018300]]
        self.assertFalse(detect_split_jumps(primary + secondary))
        self.assertEqual(reconcile_bars(primary, secondary), primary)

    def test_cross_source_fill_is_rebased_and_conflicting_ratio_is_rejected(self):
        first = [candle(d, 10) for d in (2, 3, 4)]
        second = [candle(d, 40) for d in (1, 2, 3, 4)]
        self.assertEqual(history._select_series([first, second], {1: True}, 3), [candle(1, 10)] + first)
        second[-1] = candle(4, 45)
        self.assertEqual(history._select_series([first, second], None, 5), first)


def response(status=200, payload=None, **headers):
    reply = requests.Response()
    reply.status_code = status
    reply._content = json.dumps(payload).encode("utf-8")
    reply.headers.update(headers)
    return reply


def yahoo(times, exchange=None, *, opens=None):
    times = [int(datetime.fromisoformat(value).timestamp()) for value in times]
    count = len(times)
    quotes = {"open": opens if opens is not None else [100] * count, "high": [105] * count,
              "low": [95] * count, "close": [102] * count, "volume": [1000] * count}
    meta = {"exchangeTimezoneName": exchange} if exchange else {}
    return response(payload={"chart": {"result": [{"meta": meta, "timestamp": times,
                                                   "indicators": {"quote": [quotes]}}]}})


def eastmoney(symbol, days):
    return response(payload={"data": {"code": symbol,
                                     "klines": [f"{day},100,102,105,95,1000" for day in days]}})


def sina_row(day, **overrides):
    return {"d": day, "o": "100", "h": "105", "l": "95", "c": "102", "v": "1000", **overrides}


def sina(*rows):
    reply = response()
    reply._content = f"var x=({json.dumps(rows)});".encode("utf-8")
    return reply


class HistoryFetchTests(unittest.TestCase):
    def test_tencent_routes_by_prefix_and_prefers_nonempty_qfqday(self):
        for code, route, adjusted in (("hk01211", "hkfqkline", True), ("usNVDA.OQ", "usfqkline", True),
                                      ("usCMG.N", "usfqkline", True), ("sh600000", "fqkline", True),
                                      ("hkHSI", "hkfqkline", False), ("us.INX", "usfqkline", False),
                                      ("hk01810", "hkfqkline", False)):
            node = {"day": [["2025-06-09", 400, 396, 410, 390, 100]]}
            if adjusted:
                node["qfqday"] = [["2025-06-09", 130, 132, 135, 129, 100]]
            elif code == "hk01810":
                node["qfqday"] = []
            with self.subTest(code=code), patch.object(history.requests, "get", return_value=response(
                    payload={"data": {code: node}})) as get:
                bars = history.fetch_tx_kline(code, count=22, min_bars=1)
                self.assertIn(f"/{route}/get?param={code},day,,,22,qfq", get.call_args.args[0])
                self.assertEqual(bars[0][4], 132 if adjusted else 396)

    def test_yahoo_filters_before_truncation_keeps_real_intraday_and_enforces_minimum(self):
        for opening, expected in ((10.85, [20260911, 20260915]), (2.65, [20260914, 20260915])):
            data = yahoo([f"2026-09-{d}T01:30:00+00:00" for d in (11, 14, 15)]).json()
            q = data["chart"]["result"][0]["indicators"]["quote"][0]
            q.update(open=[2.6, opening, 3], high=[2.7, 11, 3.1], low=[2.5, opening, 2.9],
                     close=[2.608, 10.85, 3.085])
            with patch.object(history.requests, "get", return_value=response(payload=data)):
                result = history.fetch_yahoo_kline("1196.HK", count=2, min_bars=2, required={20260914})
                self.assertEqual([r[0] for r in result], expected)
                self.assertEqual(history.fetch_yahoo_kline("1196.HK", min_bars=3) is None, opening == 10.85)

    def setUp(self):
        circuit = patch.dict(history._EM, {"consec_fails": 0, "down": False}, clear=True)
        cooldown = patch.dict(history._RETRY_AFTER, clear=True)
        circuit.start()
        cooldown.start()
        self.addCleanup(circuit.stop)
        self.addCleanup(cooldown.stop)

    def test_429_and_transient_5xx_backoff_before_success(self):
        url = "https://example.test/chart"
        with patch.object(history.requests, "get", side_effect=[
            response(429, **{"Retry-After": "3"}), response(503), response()
        ]) as get, patch.object(history.time, "sleep") as sleep:
            result, unavailable = history._get(url)
        self.assertEqual(result.status_code, 200)
        self.assertFalse(unavailable)
        self.assertEqual(get.call_count, 3)
        self.assertEqual(sleep.call_args_list, [call(3), call(4)])

    def test_retry_after_http_date_defers_host_and_falls_through_to_yahoo(self):
        def fetch(url, **kwargs):
            if urlsplit(url).hostname == "push2his.eastmoney.com":
                return response(429, **{"Retry-After": "Fri, 31 Dec 2099 23:59:00 GMT"})
            return yahoo(["2026-11-19T14:30:00+00:00"], "America/New_York")

        with patch.object(history.requests, "get", side_effect=fetch) as get, patch.object(history.time, "sleep") as sleep:
            result = history.us_bars("US.TTMI", required={20261119: True})
        self.assertEqual(result[0][0], 20261119)
        self.assertEqual(get.call_count, 2)
        self.assertIn("/TTMI?range=5y", get.call_args.args[0])
        sleep.assert_not_called()
        self.assertFalse(history._EM["down"])

    def test_permanent_error_is_not_retried_and_deadline_skips_io(self):
        with patch.object(history.requests, "get", return_value=response(404)) as get, \
             patch.object(history.time, "sleep") as sleep:
            self.assertEqual(history._get("https://example.test/404"), (None, False))
            self.assertEqual(history._get("https://example.test/late", deadline=0), (None, False))
        self.assertEqual(get.call_count, 1)
        sleep.assert_not_called()

    def test_eastmoney_probes_all_prefixes_past_nonempty_wrong_dates(self):
        def get(url, **kwargs):
            secid = parse_qs(urlsplit(url).query)["secid"][0]
            replies = {"105.TECH": eastmoney("TECH", ["2026-11-18"]),
                       "106.TECH": eastmoney("OTHER", ["2026-11-19"]),
                       "107.TECH": eastmoney("TECH", ["2026-11-19"])}
            return replies[secid]

        with patch.object(history.requests, "get", side_effect=get) as request:
            bars = history.us_bars("US.TECH", required={20261119: True})
        self.assertEqual([bar[0] for bar in bars], [20261118, 20261119])
        self.assertEqual(request.call_count, 3)

    def test_us_class_share_aliases_keep_archive_code_untouched(self):
        for code, first in (("US.BRK.B", "105.BRK.B"), ("US.BRK-B", "105.BRK-B")):
            with self.subTest(code=code), patch.object(history.requests, "get", side_effect=[
                response(404), response(404), response(404),
                response(404), response(404), response(404),
                yahoo(["2026-11-19T14:30:00+00:00"])
            ]) as get:
                bars = history.us_bars(code, required={20261119: True})
            self.assertEqual(bars[0][0], 20261119)
            self.assertIn(f"secid={first}", get.call_args_list[0].args[0])
            self.assertIn("/BRK-B?", get.call_args.args[0])

    def test_hk_settlement_can_take_one_yahoo_bar_after_stale_tencent_and_eastmoney(self):
        stale = response(payload={"data": {"hk00826": {"qfqday": [["2026-11-23", 100, 102, 105, 95, 1000]]}}})
        with patch.object(history.requests, "get", side_effect=[
            stale, eastmoney("00826", ["2026-11-25"]), yahoo(["2026-11-24T01:30:00+00:00"])
        ]) as get:
            bars = history.hk_bars("HK.00826", required={20261124: True})
        self.assertIn("/0826.HK?", get.call_args.args[0])
        self.assertEqual([bar[0] for bar in bars], [20261123, 20261124, 20261125])

    def test_yahoo_uses_exchange_local_date_across_dst_and_hk_midnight(self):
        examples = [
            ("TECH", "America/New_York", ["2026-06-02T00:15:00+00:00", "2026-11-03T00:15:00+00:00"],
             [20260601, 20261102]),
            ("0826.HK", None, ["2026-11-23T16:15:00+00:00"], [20261124]),
        ]
        for symbol, tz, timestamps, expected in examples:
            with self.subTest(symbol=symbol), patch.object(history.requests, "get", return_value=yahoo(timestamps, tz)):
                bars = history.fetch_yahoo_kline(symbol, min_bars=1)
            self.assertEqual([bar[0] for bar in bars], expected)

    def test_yahoo_discards_null_and_invalid_prices_and_keeps_old_required_bar(self):
        stamps = [f"2026-11-{day}T14:30:00+00:00" for day in (18, 19, 20, 23, 24)]
        reply = yahoo(stamps, opens=[100, None, -1, 100, 100])
        with patch.object(history.requests, "get", return_value=reply):
            bars = history.fetch_yahoo_kline("TTMI", count=1, min_bars=1, required={20261118, 20261119})
        self.assertEqual([row[0] for row in bars], [20261118, 20261124])

    def test_sina_parses_jsonp_and_sorts_and_filters_rows(self):
        reply = sina(sina_row("2026-11-03"), None, sina_row("2026-11-02", o=0),
                     sina_row("2026-10-30", o="99.875"), sina_row("2026-11-04", c="Infinity"),
                     sina_row("2026-11-05", v=-1), sina_row("2026-11-06", v=True),
                     sina_row("2026-11-07", h=90), sina_row("2026-11-31"))
        with patch.object(history.requests, "get", return_value=reply) as get:
            bars = history.fetch_sina_us_kline("TECH")
        self.assertEqual(bars, [[20261030, 99.875, 105, 95, 102, 1000], [20261103, 100, 105, 95, 102, 1000]])
        self.assertEqual(get.call_args.args[0], "https://stock.finance.sina.com.cn/usstock/api/jsonp_v2.php/"
                                               "var%20x=/US_MinKService.getDailyK?symbol=tech")
        self.assertEqual(get.call_args.kwargs["timeout"], 5)

    def test_sina_rejects_invalid_payload_and_respects_deadline(self):
        reply = response()
        reply._content = b"var x=([invalid]);"
        with patch.object(history.requests, "get", return_value=reply) as get:
            self.assertIsNone(history.fetch_sina_us_kline("TECH"))
            self.assertIsNone(history.fetch_sina_us_kline("TECH", deadline=0))
        get.assert_called_once()

    def test_sina_restores_pre_delisting_session_only_after_both_sources_miss(self):
        with patch.object(history.requests, "get", side_effect=[
            eastmoney("TECH", ["2026-11-03"]), response(404), response(404),
            yahoo(["2026-11-02T14:30:00+00:00"]),
            sina(sina_row("2026-10-29"), sina_row("2026-10-30", o="98"),
                 sina_row("2026-11-02", o="101"), sina_row("2026-11-03")),
        ]) as get:
            bars = history.us_bars("US.TECH", required_dates={20261030})
        self.assertEqual([urlsplit(req.args[0]).hostname for req in get.call_args_list],
                         ["push2his.eastmoney.com"] * 3 + ["query1.finance.yahoo.com", "stock.finance.sina.com.cn"])
        self.assertEqual([(row[0], row[1]) for row in bars], [(20261030, 98), (20261102, 100), (20261103, 100)])

    def test_sina_skipped_when_primary_sources_together_cover_required_dates(self):
        with patch.object(history.requests, "get", side_effect=[
            eastmoney("TECH", ["2026-10-30"]), response(404), response(404), yahoo(["2026-11-02T14:30:00+00:00"]),
        ]), patch.object(history, "fetch_sina_us_kline") as fallback:
            bars = history.us_bars("US.TECH", required_dates={20261030, 20261102})
        self.assertEqual([row[0] for row in bars], [20261030, 20261102])
        fallback.assert_not_called()

    def test_sina_skipped_for_full_history_even_when_two_sources_are_short(self):
        for kwargs in ({}, {"required_dates": None}, {"required_dates": set()}):
            with self.subTest(kwargs=kwargs), patch.object(history.requests, "get", side_effect=[
                response(404), response(404), response(404), yahoo(["2026-11-02T14:30:00+00:00"]),
            ]), patch.object(history, "fetch_sina_us_kline") as fallback:
                self.assertIsNone(history.us_bars("US.TECH", **kwargs))
            fallback.assert_not_called()

    def test_sina_rejects_open_or_close_jumps_in_padding_window(self):
        for jump in ({"o": "50", "l": "48"}, {"c": "154", "h": "156"}):
            with self.subTest(jump=jump), patch.object(history.requests, "get", side_effect=[
                response(404), response(404), response(404), yahoo(["2026-10-29T13:30:00+00:00"]),
                sina(sina_row("2026-10-29"), sina_row("2026-10-30"), sina_row("2026-11-02", **jump)),
            ]):
                bars = history.us_bars("US.TECH", required={20261030: True})
            self.assertEqual([row[0] for row in bars], [20261029])

    def test_sina_checks_adjusted_yahoo_overlap_even_if_eastmoney_already_had_it(self):
        adjusted = yahoo(["2026-11-02T14:30:00+00:00"]).json()
        adjusted["chart"]["result"][0]["indicators"]["adjclose"] = [{"adjclose": [95]}]
        with patch.object(history.requests, "get", side_effect=[
            eastmoney("TECH", ["2026-11-02"]), response(404), response(404), response(payload=adjusted),
            sina(sina_row("2026-10-30"), sina_row("2026-11-02")),
        ]):
            bars = history.us_bars("US.TECH", required_dates={20261030})
        self.assertEqual(bars, [[20261102, 100, 105, 95, 102, 1000]])

    def test_sina_rejects_unconfirmed_scale_without_an_overlap(self):
        with patch.object(history.requests, "get", side_effect=[
            response(404), response(404), response(404), yahoo(["2026-11-02T14:30:00+00:00"]),
            sina(sina_row("2026-10-29"), sina_row("2026-10-30")),
        ]):
            bars = history.us_bars("US.TECH", required_dates={20261030})
        self.assertEqual([row[0] for row in bars], [20261102])

    def test_sina_checks_for_split_between_local_window_and_distant_anchor(self):
        base = [sina_row(f"2026-11-{day:02d}", o=50, h=53, l=48, c=51)
                for day in (2, 3, 4, 5, 6, 9, 10)]
        with patch.object(history.requests, "get", side_effect=[
            response(404), response(404), response(404), yahoo(["2026-11-12T14:30:00+00:00"]),
            sina(*base, sina_row("2026-11-11"), sina_row("2026-11-12")),
        ]):
            bars = history.us_bars("US.TECH", required_dates={20261102})
        self.assertEqual([row[0] for row in bars], [20261112])

    def test_sina_leaves_unavailable_post_delisting_session_missing(self):
        with patch.object(history.requests, "get", side_effect=[
            response(404), response(404), response(404), yahoo(["2026-11-16T14:30:00+00:00"]),
            sina(sina_row("2026-11-13"), sina_row("2026-11-16")),
        ]):
            bars = history.us_bars("US.ITGR", required_dates={20261113, 20261120})
        self.assertEqual([row[0] for row in bars], [20261113, 20261116])


if __name__ == "__main__":
    unittest.main()
