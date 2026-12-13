from datetime import datetime
import json
import unittest
from unittest.mock import call, patch
from urllib.parse import parse_qs, urlsplit

import requests

from screener import history_fetch as history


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
