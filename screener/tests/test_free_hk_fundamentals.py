"""Meaningful failure, timing and strategy-identity checks for the free HK source."""
from datetime import datetime, timezone
import unittest
from unittest.mock import Mock, patch

import pandas as pd
import requests

from screener import free_hk_fundamentals as hk
from screener.common import clean, run_strategies
from screener.strategies import value_dividend
from screener.tests.test_strategy_pipeline import stock

NOW = datetime(2026, 10, 17, 12, tzinfo=timezone.utc)
P2_INTRADAY = datetime(2026, 12, 11, 6, 39, 5, tzinfo=timezone.utc)


def raw(code="00941", **overrides):
    return {"SECURITY_CODE": code, "SECUCODE": code + ".HK", "IS_CNY_CODE": "0",
            "REPORT_DATE": "2026-06-30", "PE_TTM": 8, "PB_TTM": 1,
            "DIVIDEND_TTM": .6, "DIVIDEND_RATE": 6, "HKSK_MARKET_CAP": 50e9,
            "HK_COMMON_SHARES": 5e9, **overrides}


def snapshot(code="HK.00941", **overrides):
    return stock(code, **{"last_price": 10, "quote_time": "2026/10/16 16:08:22", **overrides})


def response(rows, count=None, pages=1):
    return Mock(json=Mock(return_value={"success": True, "result": {
        "data": rows, "count": len(rows) if count is None else count, "pages": pages}}))


class FetchTests(unittest.TestCase):
    def test_complete_pagination(self):
        get = Mock(side_effect=[response([raw(), raw("00005")], 3, 2), response([raw("00700")], 3, 2)])
        with patch.object(hk, "PAGE_SIZE", 2):
            rows = hk.fetch_rows(get=get, sleep=lambda _: None)
        self.assertEqual(len(rows), 3)
        self.assertEqual(get.call_count, 2)
        self.assertEqual(get.call_args.kwargs["params"]["columns"], "ALL")

    def test_truncated_and_duplicate_batches_fail_closed(self):
        for result in [response([raw()], 2), response([raw(), raw()], 2)]:
            with self.subTest(result=result), self.assertRaises(ValueError):
                hk.fetch_rows(get=Mock(return_value=result), sleep=lambda _: None)

    def test_changing_count_is_rejected(self):
        get = Mock(side_effect=[response([raw(), raw("00005")], 3, 2),
                               response([raw("00700")], 4, 2), response([raw("00700")], 4, 2)])
        with patch.object(hk, "PAGE_SIZE", 2), self.assertRaises(ValueError):
            hk.fetch_rows(get=get, sleep=lambda _: None)

    def test_http_json_and_api_failures_have_bounded_retries(self):
        bad_json = Mock(); bad_json.json.side_effect = ValueError("not JSON")
        bad_http = Mock(); bad_http.raise_for_status.side_effect = requests.HTTPError("503")
        for bad in [bad_json, bad_http, Mock(json=Mock(return_value={"success": False})),
                    response([{"SECURITY_CODE": "00941"}])]:
            get = Mock(return_value=bad)
            with self.subTest(bad=bad), self.assertRaises((ValueError, requests.RequestException)):
                hk.fetch_rows(get=get, sleep=lambda _: None)
            self.assertEqual(get.call_count, 2)


class EnrichmentTests(unittest.TestCase):
    def enrich(self, rows=None, snaps=None):
        return hk.enrich(pd.DataFrame(snaps or [snapshot()]), ["HK.00941"], now=NOW,
                         fetch=lambda: [raw()] if rows is None else rows)

    def test_valid_weekend_quote_keeps_original_market_cap_and_source_dates(self):
        original = pd.DataFrame([snapshot()])
        result, summary = hk.enrich(original, ["HK.00941"], now=NOW, fetch=lambda: [raw()])
        self.assertEqual(result.iloc[0]["dividend_ratio_ttm"], 6)
        self.assertEqual(result.iloc[0]["circular_market_val"], original.iloc[0]["circular_market_val"])
        self.assertEqual(result.iloc[0]["hk_market_val"], 50e9)
        self.assertEqual(result.iloc[0]["fundamentals_quote_date"], "2026-10-16")
        self.assertEqual(result.iloc[0]["fundamentals_report_date"], "2026-06-30")
        self.assertEqual(summary["verified_count"], 1)
        self.assertIsNone(original.iloc[0]["pb_ratio"])

    def test_stale_future_quote_and_mismatched_price_are_not_used(self):
        for snap, row, status in [
            (snapshot(quote_time="2026/10/15 16:08:22"), raw(), "stale_quote"),
            (snapshot(quote_time="2026/10/17 16:08:22"), raw(), "stale_quote"),
            (snapshot(quote_time=pd.NA), raw(), "stale_quote"),
            (snapshot(), raw(HKSK_MARKET_CAP=80e9), "price_mismatch"),
            (snapshot(), raw(REPORT_DATE="2027-01-01"), "invalid_report_period"),
            (snapshot(), raw(REPORT_DATE="2020-01-01"), "invalid_report_period"),
        ]:
            with self.subTest(status=status):
                result, _ = self.enrich([row], [snap])
                self.assertEqual(result.iloc[0]["fundamentals_status"], status)
                self.assertTrue(pd.isna(result.iloc[0]["pb_ratio"]))

    def test_p2_intraday_separates_reference_from_last_completed_session(self):
        snaps = [snapshot(quote_time="2026/12/11 14:23:23", pb_ratio=99),
                 snapshot(code="HK.00005", quote_time="2026/12/10 16:08:22"),
                 snapshot(code="HK.00700", quote_time="2026/12/11 14:39:06")]
        result, summary = hk.enrich(pd.DataFrame(snaps), [s["code"] for s in snaps], now=P2_INTRADAY,
                                    fetch=lambda: [raw(), raw("00005"), raw("00700")])
        self.assertEqual(result["fundamentals_status"].tolist(), ["intraday_reference", "verified", "stale_quote"])
        self.assertEqual(result.iloc[0]["fundamentals_quote_date"], "2026-12-11")
        self.assertTrue(result.iloc[0][list(hk.NUMERIC)].isna().all())
        self.assertEqual(result.iloc[1]["dividend_ratio_ttm"], 6)
        self.assertEqual(summary["completed_session"], "2026-12-10")
        self.assertEqual(summary["quote_mode"], "intraday_reference")
        self.assertEqual(summary["verified_count"], 1)
        self.assertEqual(summary["intraday_reference_count"], 1)
        self.assertEqual(summary["failure_reason_counts"], {"intraday_reference": 1, "stale_quote": 1})

    def test_after_close_uses_same_day_close_and_rejects_cached_intraday_quote(self):
        snaps = [snapshot(quote_time="2026/12/11 16:08:22"),
                 snapshot(code="HK.00005", quote_time="2026/12/11 14:23:23"),
                 snapshot(code="HK.00700", quote_time="2026/12/10 16:08:22")]
        result, summary = hk.enrich(pd.DataFrame(snaps), [s["code"] for s in snaps],
                                    now=P2_INTRADAY.replace(hour=9),
                                    fetch=lambda: [raw(), raw("00005"), raw("00700")])
        self.assertEqual(result["fundamentals_status"].tolist(), ["verified", "stale_quote", "stale_quote"])
        self.assertEqual(summary["completed_session"], "2026-12-11")
        self.assertEqual(summary["quote_mode"], "completed_session")
        self.assertEqual(summary["verified_count"], 1)
        self.assertEqual(summary["failure_reason_counts"], {"stale_quote": 2})

    def test_hk_half_day_last_second_is_valid_only_after_close(self):
        for day in (24, 31):
            quote = f"2026/12/{day} 11:59:59"
            for now in (datetime(2026, 12, day, 4, tzinfo=timezone.utc),
                        datetime(2026, 12, day, 18, tzinfo=timezone.utc)):
                with self.subTest(now=now):
                    result, summary = hk.enrich(pd.DataFrame([snapshot(quote_time=quote)]),
                                                ["HK.00941"], now=now, fetch=lambda: [raw()])
                    self.assertEqual(summary["completed_session"], f"2026-12-{day}")
                    self.assertEqual(summary["verified_count"], 1)
                    self.assertEqual(summary["dividend_available_count"], 1)
                    self.assertEqual(result.iloc[0]["quote_time"], quote)
                    self.assertEqual(result.iloc[0]["fundamentals_status"], "verified")
                    output = run_strategies(clean(result), [hk.cloud_strategy(summary)])[0]
                    self.assertEqual(output["meta"]["hit_count"], 1)

    def test_hk_half_day_does_not_advance_the_session_or_widen_other_checks(self):
        noon = datetime(2026, 12, 31, 4, tzinfo=timezone.utc)
        before = datetime(2026, 12, 31, 3, 59, 59, tzinfo=timezone.utc)
        self.assertEqual(hk.latest_completed_session(before).isoformat(), "2026-12-30")
        for now, quote, row, status in [
            (before, "2026/12/31 11:59:59", raw(), "intraday_reference"),
            (noon, "2026/12/31 11:59:58", raw(), "stale_quote"),
            (noon, "2026/12/31 12:00:01", raw(), "stale_quote"),
            (noon, "2026/12/30 16:08:10", raw(), "stale_quote"),
            (noon, "2026/12/31 11:59:59", raw(REPORT_DATE=None), "invalid_report_period"),
            (noon, "2026/12/31 11:59:59", raw(HKSK_MARKET_CAP=80e9), "price_mismatch"),
        ]:
            with self.subTest(quote=quote, status=status):
                result, summary = hk.enrich(pd.DataFrame([snapshot(quote_time=quote)]),
                                            ["HK.00941"], now=now, fetch=lambda: [row])
                self.assertEqual(summary["verified_count"], 0)
                self.assertEqual(summary["failure_reason_counts"], {status: 1})
                self.assertTrue(result.iloc[0][list(hk.NUMERIC)].isna().all())

    def test_hk_full_day_close_stays_strict_after_half_day(self):
        now = datetime(2026, 12, 28, 9, tzinfo=timezone.utc)
        quotes = ["2026/12/24 11:59:59", "2026/12/28 11:59:59", "2026/12/28 15:59:59",
                  "2026/12/28 16:00:00", "2026/12/28 16:08:10"]
        codes = ["00941", "00005", "00700", "00002", "00267"]
        snaps = pd.DataFrame([snapshot("HK." + c, quote_time=q) for c, q in zip(codes, quotes)])
        result, summary = hk.enrich(snaps, snaps.code.tolist(), now=now,
                                    fetch=lambda: [raw(c) for c in codes])
        self.assertEqual(summary["completed_session"], "2026-12-28")
        self.assertEqual(result["fundamentals_status"].tolist(),
                         ["stale_quote"] * 3 + ["verified"] * 2)
        self.assertEqual(summary["failure_reason_counts"], {"stale_quote": 3})

    def test_invalid_report_period_still_fails_on_intraday_clock(self):
        snaps = pd.DataFrame([snapshot(quote_time="2026/12/11 14:23:33")])
        for period in ("not a period", "2026-12-12", "2020-01-01", ["2026-06-30"]):
            with self.subTest(period=period):
                result, summary = hk.enrich(snaps, ["HK.00941"], now=P2_INTRADAY,
                                            fetch=lambda: [raw(REPORT_DATE=period)])
                self.assertEqual(result.iloc[0]["fundamentals_status"], "invalid_report_period")
                self.assertEqual(summary["failure_reason_counts"], {"invalid_report_period": 1})
                self.assertEqual(summary["intraday_reference_count"], 0)

    def test_failure_reason_counts_reconcile_with_verification_not_dividend_coverage(self):
        codes = ["00941", "00005", "00700", "09988", "01211", "01088", "02318"]
        snaps = [snapshot(code="HK." + code) for code in codes]
        snaps[2]["quote_time"] = "2026/10/15 16:08:22"
        rows = [raw(), raw("00005", DIVIDEND_RATE=None), raw("00700"), raw("09988", REPORT_DATE=None),
                raw("01211", HK_COMMON_SHARES=0), raw("01088", HKSK_MARKET_CAP=80e9)]
        result, summary = hk.enrich(pd.DataFrame(snaps + [stock("US.AAPL")]), [s["code"] for s in snaps],
                                    now=NOW, fetch=lambda: rows)
        self.assertEqual(summary["failure_reason_counts"], {"stale_quote": 1, "invalid_report_period": 1,
                         "missing_price_basis": 1, "price_mismatch": 1, "not_covered": 1})
        self.assertEqual(sum(summary["failure_reason_counts"].values()),
                         summary["requested_count"] - summary["verified_count"])
        self.assertEqual((summary["requested_count"], summary["verified_count"],
                          summary["dividend_available_count"]), (7, 2, 1))
        self.assertEqual(result.iloc[1]["fundamentals_status"], "dividend_unknown_or_mismatch")

    def test_missing_yield_is_unknown_and_mismatch_is_not_scaled_into_a_hit(self):
        for row in [raw(DIVIDEND_RATE=None), raw(DIVIDEND_RATE=.06),
                    raw(DIVIDEND_TTM=None), raw(DIVIDEND_RATE=float("inf"))]:
            result, summary = self.enrich([row])
            self.assertTrue(pd.isna(result.iloc[0]["dividend_ratio_ttm"]))
            self.assertEqual(summary["dividend_available_count"], 0)

    def test_negative_pe_and_pb_remain_negative_and_do_not_hit(self):
        for row in [raw(PE_TTM=-8), raw(PB_TTM=-1)]:
            result, summary = self.enrich([row])
            strategy = hk.cloud_strategy(summary)
            output = run_strategies(clean(result), [strategy])[0]
            self.assertEqual(output["meta"]["hit_count"], 0)
            self.assertEqual(output["meta"]["execution_status"], "ok")

    def test_rmb_wrong_security_and_outside_official_pool_are_excluded(self):
        for row in [raw(IS_CNY_CODE="1"), raw(SECUCODE="00941.US")]:
            result, _ = self.enrich([row])
            self.assertTrue(pd.isna(result.iloc[0]["pb_ratio"]))
        original = pd.DataFrame([snapshot(), stock("HK.09999"), stock("US.AAPL")])
        result, _ = hk.enrich(original, ["HK.00941"], now=NOW, fetch=lambda: [raw(), raw("09999")])
        self.assertTrue(pd.isna(result.loc[result.code == "HK.09999", "pb_ratio"].iloc[0]))
        self.assertTrue(pd.isna(result.loc[result.code == "US.AAPL", "pb_ratio"].iloc[0]))

    def test_failure_does_not_reuse_values_or_change_other_markets(self):
        snaps = pd.DataFrame([snapshot(pb_ratio=1, dividend_ratio_ttm=8), stock("US.AAPL", pe_ttm_ratio=22)])
        fetch = Mock(side_effect=requests.Timeout("offline"))
        result, summary = hk.enrich(snaps, ["HK.00941"], now=NOW, fetch=fetch)
        self.assertEqual(summary["status"], "error")
        self.assertTrue(pd.isna(result.iloc[0]["dividend_ratio_ttm"]))
        self.assertEqual(result.iloc[1]["pe_ttm_ratio"], 22)
        self.assertEqual(result.iloc[0]["last_price"], 10)
        self.assertEqual(result.iloc[0]["fundamentals_status"], "source_error")
        self.assertEqual(summary["failure_reason_counts"], {"source_error": 1})

    def test_no_hk_does_not_request_network(self):
        fetch = Mock()
        _, summary = hk.enrich(pd.DataFrame([stock()]), [], now=NOW, fetch=fetch)
        fetch.assert_not_called()
        self.assertEqual(summary["status"], "not_applicable")
        self.assertEqual(summary["failure_reason_counts"], {})

    def test_future_time_on_same_completed_session_is_rejected(self):
        friday = datetime(2026, 10, 16, 12, tzinfo=timezone.utc)
        result, _ = hk.enrich(pd.DataFrame([snapshot(quote_time="2026/10/16 23:00:00")]),
                             ["HK.00941"], now=friday, fetch=lambda: [raw()])
        self.assertEqual(result.iloc[0]["fundamentals_status"], "stale_quote")
        self.assertTrue(pd.isna(result.iloc[0]["pb_ratio"]))

    def test_stale_values_cannot_enter_strategy_or_public_serialization(self):
        result, summary = self.enrich(snaps=[snapshot(quote_time="2026/10/15 16:08:22",
                                                    pb_ratio=1, dividend_ratio_ttm=8)])
        output = run_strategies(clean(result), [hk.cloud_strategy(summary)])[0]
        self.assertEqual(output["meta"]["execution_status"], "unavailable")
        self.assertEqual(output["hits"], [])
        self.assertEqual(output["meta"]["unavailable_count"], 1)

    def test_probe_rejects_production_output_before_network(self):
        from scripts.probe_free_hk_value import main
        with patch("scripts.probe_free_hk_value.fetch_hk_universe") as fetch:
            with self.assertRaises(ValueError):
                main("portfolio-board/public/data/screener_results.json")
            fetch.assert_not_called()

    def test_cloud_strategy_is_separate_and_uses_listed_cap_not_legacy_cap(self):
        result, summary = self.enrich()
        result.loc[:, "circular_market_val"] = 1
        strategy = hk.cloud_strategy(summary)
        output = run_strategies(clean(result), [strategy])[0]
        self.assertEqual(output["meta"]["id"], "value_dividend_hk")
        self.assertEqual(output["meta"]["status"], "watch")
        self.assertEqual(output["meta"]["hit_count"], 1)
        self.assertEqual(output["hits"][0]["market_cap_basis"], "hk_listed")
        self.assertEqual(output["hits"][0]["hk_market_val"], 50e9)
        self.assertEqual(output["hits"][0]["circular_market_val"], 1)
        self.assertEqual(value_dividend.META["id"], "value_dividend")
        self.assertNotIn("market_value_field", value_dividend.META["params"])


if __name__ == "__main__":
    unittest.main()
