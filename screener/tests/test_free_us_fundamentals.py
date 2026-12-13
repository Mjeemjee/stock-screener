"""Offline regression tests for the free US source and cloud watch."""
from datetime import date, datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import pandas as pd
import requests

from screener import cloud_engine
from screener import free_hk_fundamentals as hk
from screener import free_us_fundamentals as us
from screener.common import clean, run_strategies
from screener.strategies import value_dividend
from screener.tests.test_free_hk_fundamentals import raw as hk_raw, snapshot as hk_snapshot
from screener.tests.test_strategy_pipeline import stock
from scripts import probe_free_us_value
from scripts.prepare_public_build import prepare
from scripts.verify_public_build import verify


NOW = datetime(2026, 12, 13, 18, tzinfo=timezone.utc)
SESSION = date(2026, 12, 11)
CLOSE = "2026-12-11 16:00:02"


def indicator(symbol="AAA", **overrides):
    return {"SECURITY_CODE": symbol, "REPORT_DATE": "2026-09-30", "DATE_TYPE": "年报",
            "CURRENCY": "美元", "DILUTED_EPS": 100 / 9, "BASIC_EPS": 12, **overrides}


def sector_indicator(symbol, **overrides):
    return {"SECURITY_CODE": symbol, "REPORT_DATE": "2026-09-30", "DATE_TYPE": "年报",
            "CURRENCY": "USD", "CURRENCY_NAME": "美元", "DILUTED_EPS_CS": 100 / 9,
            "BASIC_EPS_CS": 8, **overrides}


def equity(symbol="AAA", **overrides):
    return {"SECURITY_CODE": symbol, "REPORT_DATE": "2026-09-30", "STD_ITEM_CODE": "004013999",
            "ITEM_NAME": "归属于母公司股东权益", "CURRENCY": "USD", "AMOUNT": 6e9, **overrides}


def dividend(symbol="AAA", **overrides):
    return {"SECURITY_CODE": symbol, "EX_DIVIDEND_DATE": "2026-10-01", "ASSIGN_TYPE": "Cash",
            "PLAN_EXPLAIN": "每1股派6美元股息", **overrides}


def tables(*symbols):
    return {report: {f"US.{symbol}": [row(symbol)] for symbol in symbols}
            for report, row in [(us.INDICATORS, indicator), (us.BALANCE, equity), (us.DIVIDENDS, dividend)]}


def snapshot(code="US.AAA", **overrides):
    return stock(code, **{"quote_time": CLOSE, "tx_pe_ttm": 9, "tx_total_market_val": 6e9,
                          "tx_pb_ratio": 1, "tx_dividend_yield": 6, "tx_security_type": "GP",
                          **overrides})


def tencent_line(symbol, **overrides):
    values = {"3": "100", "30": CLOSE, "39": "9", "41": "22", "44": "90", "45": "60",
              "48": "102", "49": "90", "51": "1", "52": "6", "56": "GP", **overrides}
    fields = "~".join(values.get(str(index), "") for index in range(73))
    return f'v_{symbol}="{fields}";'


def reply(rows, *, count=None, pages=None, success=True):
    return Mock(json=Mock(return_value={"success": success, "result": {
        "count": len(rows) if count is None else count, "pages": int(bool(rows)) if pages is None else pages,
        "data": rows}}))


def no_data_reply(**overrides):
    return Mock(json=Mock(return_value={"success": False, "result": None, "code": 9201,
                                        "message": "返回数据为空", **overrides}))


class TencentTests(unittest.TestCase):
    def test_parser_adds_raw_fields_only_to_us_rows_and_preserves_legacy_cap(self):
        us_row = cloud_engine.parse_tx_line(tencent_line("usAAA"))
        hk_row = cloud_engine.parse_tx_line(tencent_line("hk00005"))
        self.assertEqual((us_row["pe_ratio"], us_row["quote_time"], us_row["circular_market_val"]),
                         (9, CLOSE, 9e9))
        self.assertEqual({field: us_row[field] for field in us_row.keys() - hk_row.keys()}, {
            "tx_pe_ttm": 9, "tx_pe_static": 22, "tx_total_market_val": 6e9, "tx_pb_ratio": 1,
            "tx_dividend_yield": 6, "tx_security_type": "GP",
        })
        self.assertTrue(set(us.NUMERIC).isdisjoint(us_row))

    def test_short_quotes_keep_legacy_contract_without_inventing_missing_fields(self):
        fields = [""] * 50
        fields[39], fields[41], fields[45] = "NaN", "Infinity", "1e308"
        parsed = cloud_engine.parse_tx_line('v_usAAA="' + "~".join(fields) + '";')
        for field in ("tx_pe_ttm", "tx_pe_static", "tx_total_market_val", "tx_pb_ratio", "tx_dividend_yield",
                      "tx_security_type"):
            self.assertIsNone(parsed[field])


class DatacenterTests(unittest.TestCase):
    def test_queries_only_candidate_batches_with_three_scoped_tables(self):
        codes = [f"US.AAA{i}" for i in range(41)]
        get = Mock(side_effect=[reply([indicator(f"AAA{i}") for i in range(40)]), reply([]), reply([]),
                                reply([indicator("AAA40")]), reply([]), reply([])])
        result = us.fetch_rows(codes, SESSION, get=get)
        self.assertEqual(set(result[us.INDICATORS]), set(codes))
        reports = (us.INDICATORS, us.BALANCE, us.DIVIDENDS)
        self.assertTrue(all(not result[report] for report in result if report != us.INDICATORS))
        self.assertEqual(get.call_count, 6)
        for index, call in enumerate(get.call_args_list):
            params = call.kwargs["params"]
            self.assertEqual(call.args[0], "https://datacenter.eastmoney.com/securities/api/data/v1/get")
            report = reports[index % 3]
            self.assertEqual(params["reportName"], report)
            self.assertIn("(SECURITY_CODE in (", params["filter"])
            self.assertEqual(params["filter"].count('"AAA'), 40 if index < 3 else 1)
            self.assertIn("2026-12-12", params["filter"])
            self.assertEqual(params["pageNumber"], "1")
            if report == us.INDICATORS:
                self.assertIn("2024-12-11", params["filter"])
                self.assertIn("DILUTED_EPS", params["columns"])
            elif report == us.BALANCE:
                self.assertIn('(STD_ITEM_CODE in ("004013999","001005999","002005999"))', params["filter"])
                self.assertIn("ITEM_NAME", params["columns"])
            else:
                self.assertIn("EX_DIVIDEND_DATE>='2025-12-10'", params["filter"])

    def test_sector_lookups_only_request_symbols_still_missing_a_filing(self):
        get = Mock(side_effect=[
            reply([indicator(), indicator("PRU", NOTICE_DATE="2026-12-12")]),
            reply([sector_indicator("C"), sector_indicator("PRU", NOTICE_DATE="2026-12-12")]),
            reply([sector_indicator("PRU", NOTICE_DATE="2026-12-11 00:00:00")]),
            reply([]), reply([]),
        ])
        rows = us.fetch_rows(["US.AAA", "US.C", "US.PRU"], SESSION, get=get)
        for index, report, symbols, matched in ((1, us.BANK_INDICATORS, '"C","PRU"', "US.C"),
                                                (2, us.INSURANCE_INDICATORS, '"PRU"', "US.PRU")):
            with self.subTest(report=report):
                params = get.call_args_list[index].kwargs["params"]
                self.assertEqual(params["reportName"], report)
                self.assertIn(f"(SECURITY_CODE in ({symbols}))", params["filter"])
                self.assertTrue({"DILUTED_EPS_CS", "BASIC_EPS_CS", "CURRENCY", "CURRENCY_NAME",
                                 "NOTICE_DATE", "DATE_TYPE_CODE"}.issubset(params["columns"].split(",")))
                self.assertEqual(set(rows[report]), {matched})
        self.assertEqual(set(rows[us.INDICATORS]), {"US.AAA"})

    def test_sector_pagination_failure_invalidates_the_entire_source(self):
        get = Mock(side_effect=[reply([]), reply([]),
                                reply([sector_indicator("PRU")], count=2, pages=2),
                                no_data_reply()])
        with self.assertRaises(us.SourceError) as error:
            us.fetch_rows(["US.PRU"], SESSION, get=get)
        self.assertEqual(error.exception.report, us.INSURANCE_INDICATORS)
        self.assertEqual(get.call_count, 4)

    def test_only_explicit_first_page_no_data_response_allows_sector_fallback(self):
        get = Mock(side_effect=[no_data_reply(), no_data_reply(), reply([sector_indicator("PRU")]),
                                reply([]), reply([])])
        result = us.fetch_rows(["US.PRU"], SESSION, get=get)
        self.assertEqual(set(result[us.INSURANCE_INDICATORS]), {"US.PRU"})
        for response in (no_data_reply(code=9501), no_data_reply(message="报表配置不存在")):
            with self.subTest(response=response), self.assertRaises(us.SourceError) as error:
                us.fetch_rows(["US.PRU"], SESSION, get=Mock(side_effect=[no_data_reply(), response]))
            self.assertEqual(error.exception.report, us.BANK_INDICATORS)

    def test_pagination_accepts_server_page_size_and_canonicalizes_class_shares(self):
        get = Mock(side_effect=[
            reply([indicator("BRK/B")], count=2, pages=2),
            reply([indicator("BRK.B", REPORT_DATE="2025-12-31")], count=2, pages=2),
            reply([equity("BRK.B")]),
            reply([dividend("BRK.B")]),
        ])
        grouped = us.fetch_rows(["US.BRK.B"], SESSION, get=get)
        self.assertEqual(len(grouped[us.INDICATORS]["US.BRK.B"]), 2)
        self.assertEqual([call.kwargs["params"]["pageNumber"] for call in get.call_args_list], ["1", "2", "1", "1"])

    def test_bad_metadata_rows_and_truncated_second_page_fail_closed(self):
        for responses in (
            [reply([indicator()], count=2)],
            [reply([indicator()], count=True)],
            [reply([indicator()], pages=us.MAX_PAGES_PER_REPORT + 1)],
            [reply([indicator("BBB")])],
            [reply([{"SECURITY_CODE": "AAA"}])],
            [reply([], success=False)],
            [reply([indicator()], count=2, pages=2), reply([], count=2, pages=2)],
            [reply([indicator()], count=2, pages=2), reply([indicator()], count=3, pages=3)],
        ):
            with self.subTest(responses=responses), self.assertRaises(us.SourceError) as error:
                us.fetch_rows(["US.AAA"], SESSION, get=Mock(side_effect=responses))
            self.assertEqual(error.exception.report, us.INDICATORS)

    def test_retry_is_bounded_and_budget_can_stop_requests(self):
        get = Mock(side_effect=requests.Timeout("fixture"))
        sleep = Mock()
        with self.assertRaises(us.SourceError) as error:
            us.fetch_rows(["US.AAA"], SESSION, get=get, sleep=sleep)
        self.assertEqual(error.exception.error_type, "Timeout")
        self.assertEqual(get.call_count, 2)
        sleep.assert_called_once_with(.25)
        with patch.object(us.time, "monotonic", side_effect=[0, us.FETCH_BUDGET_SECONDS]):
            with self.assertRaises(us.SourceError) as error:
                us.fetch_rows(["US.AAA"], SESSION, get=Mock())
        self.assertEqual(error.exception.error_type, "TimeoutError")

    def test_sector_lookup_uses_the_same_deadline_as_the_general_table(self):
        get = Mock(return_value=reply([]))
        with patch.object(us.time, "monotonic", side_effect=[0, 0, 89, 90]):
            with self.assertRaises(us.SourceError) as error:
                us.fetch_rows(["US.C"], SESSION, get=get)
        self.assertEqual(error.exception.report, us.BANK_INDICATORS)
        self.assertEqual(error.exception.error_type, "TimeoutError")
        get.assert_called_once()

    def test_bad_symbol_cannot_change_filter(self):
        get = Mock()
        with self.assertRaises(ValueError):
            us.fetch_rows(['US.AAA")(ANY=1)'], SESSION, get=get)
        get.assert_not_called()


class FinancialParsingTests(unittest.TestCase):
    def eps(self, *rows):
        return us._ttm_eps(rows, SESSION, us._financial_start(SESSION))

    def test_annual_prefers_diluted_and_excludes_future_filing(self):
        eps = self.eps(
            indicator("AAPL", REPORT_DATE="2026-09-26 00:00:00", DILUTED_EPS=8.98, BASIC_EPS=9.02),
            indicator("AAPL", REPORT_DATE="2026-11-30", NOTICE_DATE="2026-12-12", DILUTED_EPS=19),
            indicator("AAPL", REPORT_DATE="2026-12-31", DILUTED_EPS=99),
        )
        self.assertEqual(eps, 8.98)
        self.assertAlmostEqual(338.65 / eps, 37.71, places=2)

    def test_annual_uses_basic_when_diluted_is_missing(self):
        self.assertEqual(self.eps(indicator(DILUTED_EPS=None, BASIC_EPS=9)), 9)

    def test_latest_cumulative_roll_includes_prior_fiscal_year_and_comparable_period(self):
        eps = self.eps(
            indicator(REPORT_DATE="2025-12-27", DILUTED_EPS=10),
            indicator(REPORT_DATE="2026-09-26", DATE_TYPE="累计季报", DILUTED_EPS=8),
            indicator(REPORT_DATE="2025-09-27", DATE_TYPE="累计季报", DILUTED_EPS=6),
            indicator(REPORT_DATE="2025-06-28", DATE_TYPE="累计季报", DILUTED_EPS=2),
        )
        self.assertEqual(eps, 12)

    def test_four_single_quarters_use_contiguous_periods_and_one_eps_basis(self):
        rows = [indicator(REPORT_DATE=day, DATE_TYPE="单季报", DILUTED_EPS=diluted, BASIC_EPS=3)
                for day, diluted in [("2026-09-30", 2), ("2026-06-30", None),
                                     ("2026-03-31", 4), ("2025-12-31", -1), ("2025-09-30", 1)]]
        self.assertEqual(self.eps(*rows), 12)
        with self.assertRaisesRegex(us.AuditFailure, "eps_period_incomplete"):
            self.eps(*rows[:1], *rows[2:])

    def test_first_quarter_can_roll_against_the_prior_first_quarter(self):
        self.assertEqual(self.eps(
            indicator(REPORT_DATE="2025-12-31", DILUTED_EPS=10),
            indicator(REPORT_DATE="2026-03-31", DATE_TYPE="一季报", DATE_TYPE_CODE="003", DILUTED_EPS=3),
            indicator(REPORT_DATE="2025-03-31", DATE_TYPE="一季报", DATE_TYPE_CODE="003", DILUTED_EPS=2),
        ), 11)

    def test_first_quarter_matches_the_same_period_across_reporting_labels(self):
        annual = indicator(REPORT_DATE="2025-12-27", DILUTED_EPS=10)
        for current, comparable in (("累计季报", "单季报"), ("单季报", "累计季报")):
            with self.subTest(current=current):
                self.assertEqual(self.eps(
                    annual,
                    indicator(REPORT_DATE="2026-03-28", DATE_TYPE=current, DILUTED_EPS=3),
                    indicator(REPORT_DATE="2025-03-29", DATE_TYPE=comparable, DILUTED_EPS=2),
                ), 11)

    def test_later_cumulative_quarter_cannot_roll_against_a_single_quarter(self):
        with self.assertRaisesRegex(us.AuditFailure, "eps_period_incomplete"):
            self.eps(indicator(REPORT_DATE="2025-12-31"),
                     indicator(REPORT_DATE="2026-09-30", DATE_TYPE="累计季报"),
                     indicator(REPORT_DATE="2025-09-30", DATE_TYPE="单季报"))

    def test_incomplete_latest_period_does_not_use_stale_annual_eps(self):
        with self.assertRaisesRegex(us.AuditFailure, "eps_period_incomplete"):
            self.eps(indicator(REPORT_DATE="2025-12-31"),
                     indicator(REPORT_DATE="2026-09-30", DATE_TYPE="累计季报"))

    def test_currency_and_conflicting_duplicate_eps_are_rejected(self):
        for rows, reason in (([indicator(CURRENCY="港元")], "eps_non_usd"),
                             ([indicator(), indicator(DILUTED_EPS=20)], "eps_conflict")):
            with self.subTest(reason=reason), self.assertRaisesRegex(us.AuditFailure, reason):
                self.eps(*rows)

    def test_pb_uses_latest_parent_equity_in_dollars(self):
        rows = [
            equity("VZ", AMOUNT=105_986_000_000, CURRENCY="美元"),
            equity("VZ", REPORT_DATE="2026-06-30", AMOUNT=99_000_000_000),
            equity("VZ", STD_ITEM_CODE="004017999", AMOUNT=110_000_000_000),
            equity("VZ", REPORT_DATE="2026-12-31", AMOUNT=120_000_000_000),
        ]
        self.assertEqual(us._parent_equity(rows, SESSION, us._financial_start(SESSION)), 105_986_000_000)
        self.assertAlmostEqual(198_651_000_000 / 105_986_000_000, 1.874, places=3)

    def test_equity_rejects_other_item_non_usd_nonpositive_and_conflicts(self):
        cases = [([equity(STD_ITEM_CODE="004017999")], "parent_equity_missing"),
                 ([equity(ITEM_NAME="股东权益合计")], "parent_equity_missing"),
                 ([equity(CURRENCY="CNY")], "equity_non_usd"),
                 ([equity(AMOUNT=-100)], "equity_invalid"),
                 ([equity(), equity(AMOUNT=1)], "equity_conflict"),
                 ([equity(STD_ITEM_CODE="001005999"), equity(STD_ITEM_CODE="002005999", AMOUNT=1)],
                  "equity_conflict")]
        for rows, reason in cases:
            with self.subTest(reason=reason), self.assertRaisesRegex(us.AuditFailure, reason):
                us._parent_equity(rows, SESSION, us._financial_start(SESSION))

    def test_cash_per_share_uses_window_and_dedupes_ex_date(self):
        rows = [dividend(EX_DIVIDEND_DATE=day, PLAN_EXPLAIN=plan) for day, plan in (
            ("2026-12-11", "每1股派0.7075美元股息"),
            ("2026-12-11 00:00:00", "每10股派7.075 USD现金股利。"),
            ("2025-12-10", "每股派发现金5.2925美元红利"),
            ("2025-12-09", "每1股派77美元股息"),
            ("2026-12-12", "每1股派99美元股息"),
            ("2026-08-01", "每1股派5港元股息"),
        )]
        rows.append(dividend(ASSIGN_TYPE="Stock", PLAN_EXPLAIN="每1股送5股"))
        self.assertAlmostEqual(us._ttm_cash_dividend(rows, SESSION), 6)

    def test_only_stock_or_foreign_cash_does_not_invent_zero(self):
        for row, reason in ((dividend(ASSIGN_TYPE="Stock"), "dividend_missing"),
                            (dividend(PLAN_EXPLAIN="每1股派1欧元股息"), "dividend_non_usd")):
            with self.subTest(reason=reason), self.assertRaisesRegex(us.AuditFailure, reason):
                us._ttm_cash_dividend([row], SESSION)

    def test_bad_cash_row_cannot_hide_behind_a_good_one(self):
        for row, reason in (
            (dividend(PLAN_EXPLAIN="全年将派600万美元"), "dividend_plan_invalid"),
            (dividend(PLAN_EXPLAIN="每0股派6美元股息"), "dividend_plan_invalid"),
            (dividend(PLAN_EXPLAIN="每1股派0美元股息"), "dividend_plan_invalid"),
            (dividend(PLAN_EXPLAIN="每1股派6美元或9加元"), "dividend_plan_invalid"),
            (dividend(PLAN_EXPLAIN="每1股派5美元股息"), "dividend_conflict"),
            (dividend(EX_DIVIDEND_DATE="?"), "dividend_date_invalid"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(us.AuditFailure, reason):
                us._ttm_cash_dividend([dividend(), row], SESSION)


class EnrichmentTests(unittest.TestCase):
    def enrich(self, tx=None, *, rows=None, now=NOW):
        return us.enrich(pd.DataFrame([tx or snapshot()]), ["US.AAA"], now=now,
                         fetch=Mock(return_value=rows if rows is not None else tables("AAA")))

    def test_complete_audit_writes_all_four_values(self):
        frame, summary = self.enrich()
        self.assertEqual(summary["status"], "ok")
        self.assertEqual((summary["requested_count"], summary["candidate_count"], summary["matched_count"]), (1, 1, 1))
        self.assertAlmostEqual(frame.loc[0, "pe_ttm_ratio"], 9)
        self.assertEqual(frame.loc[0, ["pb_ratio", "dividend_ratio_ttm", "us_total_market_val"]].tolist(), [1, 6, 6e9])
        self.assertEqual(summary["dividend_available_count"], 1)

    def test_tencent_ttm_drives_both_candidate_selection_and_f10_audit(self):
        quote = cloud_engine.parse_tx_line(tencent_line("usAAA"))
        frame, summary = self.enrich({**quote, "code": "US.AAA"})
        self.assertEqual((summary["status"], summary["candidate_count"], summary["verified_count"]), ("ok", 1, 1))
        self.assertAlmostEqual(frame.loc[0, "pe_ttm_ratio"], 9)

    def test_intraday_blocks_requests_even_if_candidates_would_pass(self):
        now = datetime(2026, 12, 11, 18, tzinfo=timezone.utc)
        quotes = [snapshot(quote_time="2026-12-11 12:59:59"), snapshot("US.BBB", quote_time="2026-12-10 16:00:02")]
        fetch = Mock()
        frame, summary = us.enrich(pd.DataFrame(quotes), ["US.AAA", "US.BBB"], now=now, fetch=fetch)
        fetch.assert_not_called()
        self.assertTrue(frame[list(us.NUMERIC)].isna().all().all())
        self.assertEqual(summary["quote_mode"], "intraday_reference")
        self.assertEqual(summary["completed_session"], "2026-12-10")
        self.assertEqual(summary["intraday_reference_count"], 1)
        self.assertEqual(summary["failure_reason_counts"], {"intraday_reference": 1, "stale_quote": 1})
        self.assertEqual(summary["verified_count"], 0)

    def test_calendar_preserves_early_close_and_next_day_preopen(self):
        frame, summary = self.enrich(snapshot(quote_time="2026-11-27 13:00:02"),
                                     now=datetime(2026, 11, 27, 18, 5, tzinfo=timezone.utc))
        self.assertEqual(summary["completed_session"], "2026-11-27")
        self.assertEqual(summary["quote_mode"], "post_close")
        self.assertAlmostEqual(frame.loc[0, "pe_ttm_ratio"], 9)
        _, summary = self.enrich(now=datetime(2026, 12, 14, 14, tzinfo=timezone.utc))
        self.assertEqual((summary["quote_mode"], summary["verified_count"]), ("post_close", 1))

    def test_stale_future_invalid_quotes_and_noncommon_securities_are_rejected(self):
        cases = [
            ({"quote_time": "2026-12-10 16:00:02"}, "stale_quote"),
            ({"quote_time": "2026-12-11 15:59:59"}, "stale_quote"),
            ({"quote_time": "2026-12-14 16:00:02"}, "future_quote"),
            ({"quote_time": ""}, "invalid_quote_time"),
            ({"last_price": 0}, "price_invalid"),
            ({"tx_total_market_val": float("inf")}, "market_cap_invalid"),
            ({"tx_pb_ratio": None}, "pb_invalid"),
            ({"tx_pe_ttm": None}, "pe_ttm_invalid"),
            ({"tx_dividend_yield": None}, "dividend_invalid"),
            ({"tx_security_type": "ETF"}, "unsupported_security_type"),
        ]
        for overrides, reason in cases:
            with self.subTest(reason=reason):
                fetch = Mock()
                frame, summary = us.enrich(pd.DataFrame([snapshot(**overrides)]), ["US.AAA"], now=NOW, fetch=fetch)
                fetch.assert_not_called()
                self.assertTrue(frame.loc[0, list(us.NUMERIC)].isna().all())
                self.assertEqual(summary["failure_reason_counts"], {reason: 1})

    def test_wide_envelope_keeps_final_hits_at_worst_allowed_source_difference(self):
        quote = snapshot(last_price=120, tx_pe_ttm=12 / .85, tx_pb_ratio=1.5 / .9, tx_dividend_yield=5 * .85,
                         tx_total_market_val=5e9)
        rows = tables("AAA")
        rows[us.INDICATORS]["US.AAA"] = [indicator(DILUTED_EPS=10)]
        rows[us.BALANCE]["US.AAA"] = [equity(AMOUNT=5e9 / 1.5)]
        frame, summary = self.enrich(quote, rows=rows)
        self.assertEqual(summary["candidate_count"], 1)
        result = run_strategies(clean(frame), [us.cloud_strategy(summary)])[0]
        self.assertEqual([hit["code"] for hit in result["hits"]], ["US.AAA"])

    def test_envelope_edges_are_inclusive_and_other_rows_are_never_requested(self):
        limit = dict(tx_total_market_val=4e9, tx_pe_ttm=15, tx_pb_ratio=2, tx_dividend_yield=4)
        quotes = [snapshot("US.EDGE", **limit), snapshot("US.CAP", tx_total_market_val=4e9 - 1),
                  snapshot("US.PE", tx_pe_ttm=15.01), snapshot("US.PB", tx_pb_ratio=2.01),
                  snapshot("US.YIELD", tx_dividend_yield=3.99), snapshot("US.LOSS", tx_pe_ttm=-1)]
        fetch = Mock(return_value=tables())
        _, summary = us.enrich(pd.DataFrame(quotes), [item["code"] for item in quotes], now=NOW, fetch=fetch)
        fetch.assert_called_once_with(["US.EDGE"], SESSION)
        self.assertEqual(summary["failure_reason_counts"], {"eps_missing": 1, "outside_candidate_envelope": 5})

    def test_nasdaq_references_are_optional_and_checked_before_any_requests(self):
        for values, reason in (
            ({"lastsale": "$100.00", "marketCap": "6,000,000,000"}, None),
            ({"lastsale": "N/A", "marketCap": 0}, None),
            ({"lastsale": "$103", "asOf": SESSION.isoformat()}, "nasdaq_price_mismatch"),
            ({"lastsale": "$103", "asOf": "Last price as of Dec 11, 2026"}, "nasdaq_price_mismatch"),
            ({"marketCap": "6,500,000,000", "asOf": "2026-12-12T00:30:00Z"}, "nasdaq_market_cap_mismatch"),
        ):
            with self.subTest(values=values):
                fetch = Mock(return_value=tables("AAA"))
                _, summary = us.enrich(pd.DataFrame([snapshot(**values)]), ["US.AAA"], now=NOW, fetch=fetch)
                self.assertEqual(summary["candidate_count"], 1)
                if reason:
                    fetch.assert_not_called()
                    self.assertEqual(summary["failure_reason_counts"], {reason: 1})
                    self.assertEqual(summary["status"], "unavailable")
                else:
                    fetch.assert_called_once_with(["US.AAA"], SESSION)
                    self.assertEqual(summary["status"], "ok")

    def test_non_aligned_nasdaq_dates_record_cross_day_price_and_cap_differences(self):
        for as_of, diagnostic in ((None, "as_of_unconfirmed"), ("", "as_of_unconfirmed"),
                                  ("2026-12-10", "as_of_other_session")):
            with self.subTest(as_of=as_of):
                frame, summary = self.enrich(snapshot(lastsale="$103", marketCap="6,500,000,000", asOf=as_of))
                self.assertEqual(summary["status"], "ok")
                self.assertEqual(summary["failure_reason_counts"], {})
                self.assertEqual(summary["nasdaq_diagnostic_counts"], {
                    diagnostic: 1, "unaligned_price_difference": 1, "unaligned_market_cap_difference": 1,
                })
                self.assertEqual(frame.loc[0, "us_total_market_val"], 6e9)

    def test_unconfirmed_nasdaq_references_still_reject_large_anomalies(self):
        for values, reason in (({"lastsale": "$130"}, "nasdaq_price_mismatch"),
                               ({"lastsale": "$115.01"}, "nasdaq_price_mismatch"),
                               ({"marketCap": "7,200,000,001"}, "nasdaq_market_cap_mismatch")):
            with self.subTest(values=values):
                fetch = Mock()
                _, summary = us.enrich(pd.DataFrame([snapshot(**values)]), ["US.AAA"], now=NOW, fetch=fetch)
                fetch.assert_not_called()
                self.assertEqual(summary["failure_reason_counts"], {reason: 1})
        _, summary = self.enrich(snapshot(lastsale="$115", marketCap="7,200,000,000"))
        self.assertEqual(summary["status"], "ok")

    def test_bank_eps_and_bank_equity_verify_end_to_end(self):
        get = Mock(side_effect=[reply([]), reply([sector_indicator("C")]),
                                reply([equity("C", STD_ITEM_CODE="001005999")]), reply([dividend("C")])])
        frame, summary = us.enrich(pd.DataFrame([snapshot("US.C")]), ["US.C"], now=NOW,
                                   fetch=lambda codes, day: us.fetch_rows(codes, day, get=get))
        self.assertEqual((summary["matched_count"], summary["verified_count"], summary["status"]), (1, 1, "ok"))
        self.assertAlmostEqual(frame.loc[0, "pe_ttm_ratio"], 9)
        self.assertEqual(frame.loc[0, "pb_ratio"], 1)
        self.assertEqual(get.call_args_list[1].kwargs["params"]["reportName"], us.BANK_INDICATORS)
        self.assertEqual(get.call_count, 4)

    def test_insurance_eps_and_insurance_equity_verify_end_to_end(self):
        get = Mock(side_effect=[reply([]), reply([]), reply([
            sector_indicator("PRU", CURRENCY=None, DILUTED_EPS_CS=None, BASIC_EPS_CS=100 / 9),
            sector_indicator("PRU", REPORT_DATE="2026-11-30", NOTICE_DATE="2026-12-12", DILUTED_EPS_CS=1),
        ]), reply([equity("PRU", STD_ITEM_CODE="002005999")]), reply([dividend("PRU")])])
        frame, summary = us.enrich(pd.DataFrame([snapshot("US.PRU")]), ["US.PRU"], now=NOW,
                                   fetch=lambda codes, day: us.fetch_rows(codes, day, get=get))
        self.assertEqual((summary["matched_count"], summary["verified_count"], summary["status"]), (1, 1, "ok"))
        self.assertAlmostEqual(frame.loc[0, "pe_ttm_ratio"], 9)
        self.assertEqual(frame.loc[0, "pb_ratio"], 1)
        self.assertEqual(get.call_args_list[2].kwargs["params"]["reportName"], us.INSURANCE_INDICATORS)

    def test_non_usd_bank_and_insurance_filings_stay_unverified(self):
        for report, currency, name in ((us.BANK_INDICATORS, "CAD", "加元"),
                                       (us.INSURANCE_INDICATORS, "USD", "人民币")):
            with self.subTest(report=report):
                rows = tables("AAA")
                rows[us.INDICATORS].clear()
                rows[report] = {"US.AAA": [sector_indicator("AAA", CURRENCY=currency, CURRENCY_NAME=name)]}
                frame, summary = self.enrich(rows=rows)
                self.assertEqual(summary["failure_reason_counts"], {"eps_non_usd": 1})
                self.assertEqual(summary["status"], "unavailable")
                self.assertTrue(frame.loc[0, list(us.NUMERIC)].isna().all())

    def test_any_failed_audit_metric_clears_all_values(self):
        for report, row, reason in (
            (us.INDICATORS, indicator(DILUTED_EPS=8), "pe_ttm_mismatch"),
            (us.INDICATORS, indicator(DILUTED_EPS=-1), "eps_invalid"),
            (us.BALANCE, equity(AMOUNT=4e9), "pb_mismatch"),
            (us.DIVIDENDS, dividend(PLAN_EXPLAIN="每1股派1美元股息"), "dividend_mismatch"),
            (us.DIVIDENDS, dividend(ASSIGN_TYPE="Stock"), "dividend_missing"),
        ):
            with self.subTest(reason=reason):
                rows = tables("AAA")
                rows[report]["US.AAA"] = [row]
                frame, summary = self.enrich(snapshot(pb_ratio=3, dividend_ratio_ttm=10), rows=rows)
                self.assertTrue(frame.loc[0, list(us.NUMERIC)].isna().all())
                self.assertEqual(summary["failure_reason_counts"], {reason: 1})
                self.assertEqual((summary["verified_count"], summary["status"]), (0, "unavailable"))

    def test_absolute_yield_tolerance_is_inclusive_and_independent_of_relative(self):
        self.assertTrue(us._close(2.6, 2, relative=us.YIELD_REL_TOL, absolute=us.YIELD_ABS_TOL))
        self.assertFalse(us._close(2.61, 2, relative=us.YIELD_REL_TOL, absolute=us.YIELD_ABS_TOL))

    def test_failure_reasons_account_for_each_code_and_preserve_snapshot_attrs(self):
        quotes = pd.DataFrame([snapshot(), snapshot("US.BBB"), snapshot("US.CCC"),
                               snapshot("US.DDD"), snapshot("US.DDD"), snapshot("US.FFF", pb_ratio=9)])
        quotes.attrs["snapshot_quality"] = {"received_count": 6}
        codes = ["US.AAA", "US.BBB", "US.CCC", "US.DDD", "US.EEE", "US.AAA", "HK.00005"]
        rows = tables("AAA", "BBB")
        rows[us.DIVIDENDS].pop("US.BBB")
        frame, summary = us.enrich(quotes, codes, now=NOW, fetch=Mock(return_value=rows))
        self.assertEqual(summary["requested_count"], 5)
        self.assertEqual((summary["source_count"], summary["matched_count"], summary["verified_count"]), (2, 1, 1))
        self.assertEqual(summary["failure_reason_counts"], {
            "dividend_missing": 1, "eps_missing": 1, "missing_tencent_quote": 1, "duplicate_tencent_quote": 1,
        })
        self.assertEqual(sum(summary["failure_reason_counts"].values()) + summary["dividend_available_count"],
                         summary["requested_count"])
        self.assertEqual(frame.attrs, quotes.attrs)
        self.assertTrue(pd.isna(frame.loc[frame["code"].eq("US.FFF"), "pb_ratio"].iat[0]))
        self.assertEqual(quotes.loc[quotes["code"].eq("US.FFF"), "pb_ratio"].iat[0], 9)

    def test_failed_table_discards_prior_partial_data_and_preserves_hk_inputs(self):
        snap = pd.DataFrame([snapshot(pe_ttm_ratio=10, pb_ratio=1, dividend_ratio_ttm=6,
                                      us_total_market_val=6e9),
                             hk_snapshot(pe_ttm_ratio=8, pb_ratio=1, dividend_ratio_ttm=6, hk_market_val=50e9)])
        get = Mock(side_effect=[reply([indicator()]), reply([equity()]),
                                requests.ConnectionError("fixture"), requests.ConnectionError("fixture")])
        frame, summary = us.enrich(snap, ["US.AAA", "HK.00941"], now=NOW,
                                   fetch=lambda codes, day: us.fetch_rows(codes, day, get=get, sleep=Mock()))
        self.assertTrue(frame.loc[0, list(us.NUMERIC)].isna().all())
        pd.testing.assert_series_equal(frame.iloc[1], snap.iloc[1])
        self.assertEqual(summary["status"], "unavailable")
        self.assertEqual(summary["error_report"], us.DIVIDENDS)
        self.assertEqual(summary["error"], "ConnectionError")
        self.assertEqual(summary["source_error_count"], 1)
        self.assertEqual(summary["failure_reason_counts"], {"source_error": 1})

    def test_sector_source_error_also_discards_other_auditable_candidates(self):
        get = Mock(side_effect=[reply([indicator()]), reply([sector_indicator("C")]),
                                reply([], success=False)])
        codes = ["US.AAA", "US.C", "US.PRU"]
        frame, summary = us.enrich(pd.DataFrame([snapshot(code) for code in codes]), codes, now=NOW,
                                   fetch=lambda items, day: us.fetch_rows(items, day, get=get))
        self.assertTrue(frame[list(us.NUMERIC)].isna().all().all())
        self.assertEqual(summary["error_report"], us.INSURANCE_INDICATORS)
        self.assertEqual(summary["status"], "unavailable")
        self.assertEqual(summary["failure_reason_counts"], {"source_error": 3})


class WatchTests(unittest.TestCase):
    def test_strategy_filters_and_sorts_with_usd_total_cap_and_verified_ttm(self):
        def candidate(code, **fields):
            return stock(code, **{"pe_ttm_ratio": 12, "pb_ratio": 1.5, "dividend_ratio_ttm": 5,
                                 "us_total_market_val": 5e9, "circular_market_val": 1e9, **fields})

        snap = clean(pd.DataFrame([
            candidate("US.BBB", dividend_ratio_ttm=7), candidate("US.AAA", dividend_ratio_ttm=7),
            candidate("US.ATLIMIT"), candidate("HK.00005", dividend_ratio_ttm=99),
            candidate("US.FLOAT", us_total_market_val=4.9e9, circular_market_val=1e12),
            candidate("US.STATIC", pe_ttm_ratio=None, pe_ratio=1),
            candidate("US.PE", pe_ttm_ratio=12.01), candidate("US.PB", pb_ratio=1.51),
            candidate("US.YIELD", dividend_ratio_ttm=4.99),
        ]))
        strategy = us.cloud_strategy({"status": "ok", "requested_count": 10, "dividend_available_count": 2})
        output = run_strategies(snap, [strategy])[0]
        self.assertEqual(output["meta"]["id"], "value_dividend_us")
        self.assertEqual(output["meta"]["status"], "watch")
        self.assertEqual(output["meta"]["execution_status"], "ok")
        self.assertEqual([row["code"] for row in output["hits"]], ["US.AAA", "US.BBB", "US.ATLIMIT"])
        self.assertEqual(output["hits"][0]["market_cap_basis"], "us_total")
        self.assertEqual(output["hits"][0]["us_total_market_val"], 5e9)
        self.assertEqual(output["hits"][0]["circular_market_val"], 5e9)
        self.assertEqual(snap.loc[snap["code"].eq("US.AAA"), "circular_market_val"].iat[0], 1e9)
        self.assertNotIn("market_value_field", value_dividend.META["params"])
        self.assertEqual(value_dividend.META["id"], "value_dividend")

    def test_unavailable_and_low_coverage_withhold_candidates_even_when_fields_exist(self):
        data = clean(pd.DataFrame([snapshot(pe_ttm_ratio=9, pb_ratio=1, dividend_ratio_ttm=7,
                                            us_total_market_val=6e9)]))
        for summary, reason in [
            ({"status": "unavailable"}, "不可用"),
            ({"status": "unavailable", "quote_mode": "intraday_reference"}, "盘中"),
            ({"status": "unavailable", "status_reason": "insufficient_candidate_coverage",
              "candidate_count": 6, "verified_count": 1}, "覆盖不足"),
        ]:
            with self.subTest(summary=summary):
                strategy = us.cloud_strategy(summary)
                self.assertTrue(strategy.run(data, strategy.META["params"]).empty)
                result = run_strategies(data, [strategy])[0]
                self.assertEqual(result["hits"], [])
                self.assertEqual(result["meta"]["execution_status"], "unavailable")
                self.assertIn(reason, result["meta"]["data_note"])

    def test_coverage_is_based_on_candidates_and_minimum_is_inclusive(self):
        quotes = pd.DataFrame([snapshot("US.AAA"), *(snapshot(f"US.AAA{i}") for i in range(1, 6))])
        for size, status, rate in [(5, "ok", 20), (6, "unavailable", 16.67)]:
            with self.subTest(size=size):
                candidates = quotes.iloc[:size]
                codes = [*candidates["code"], *(f"US.OTHER{i}" for i in range(6956 - size))]
                frame, summary = us.enrich(candidates, codes, now=NOW, fetch=Mock(return_value=tables("AAA")))
                self.assertEqual(summary["requested_count"], 6956)
                self.assertEqual(summary["candidate_count"], size)
                self.assertEqual(summary["candidate_verified_pct"], rate)
                self.assertEqual(summary["status"], status)
                result = run_strategies(clean(frame), [us.cloud_strategy(summary)])[0]
                self.assertEqual(result["meta"]["execution_status"], status)
                self.assertEqual([hit["code"] for hit in result["hits"]], ["US.AAA"] if status == "ok" else [])

    def test_empty_candidate_pool_is_a_successful_empty_screen_when_quotes_are_usable(self):
        fetch = Mock()
        frame, summary = us.enrich(pd.DataFrame([snapshot(tx_dividend_yield=2)]), ["US.AAA"], now=NOW, fetch=fetch)
        fetch.assert_not_called()
        result = run_strategies(clean(frame), [us.cloud_strategy(summary)])[0]
        self.assertEqual(summary["status_reason"], "no_candidates")
        self.assertEqual(result["meta"]["execution_status"], "ok")
        self.assertEqual(result["hits"], [])

    def test_missing_snapshot_is_unavailable_even_when_the_pool_is_empty(self):
        fetch = Mock()
        _, summary = us.enrich(pd.DataFrame(columns=["code"]), ["US.AAA"], now=NOW, fetch=fetch)
        fetch.assert_not_called()
        self.assertEqual(summary["status"], "unavailable")
        self.assertEqual(summary["status_reason"], "no_usable_tencent_quotes")
        self.assertEqual(summary["failure_reason_counts"], {"missing_tencent_quote": 1})


class IntegrationTests(unittest.TestCase):
    def test_nasdaq_universe_preserves_optional_references(self):
        row = {"symbol": "AAA/A", "name": "AAA", "sector": "", "industry": "", "country": "",
               "lastsale": "$100.00", "marketCap": "6000000000"}
        for data in (row, {key: value for key, value in row.items() if key not in ("lastsale", "marketCap")}):
            response = Mock(json=Mock(return_value={"data": {"rows": [data]}}))
            with patch.object(cloud_engine, "_get", return_value=response):
                result = cloud_engine.fetch_us_universe().iloc[0]
            self.assertEqual(result["code"], "US.AAA.A")
            self.assertEqual(result.get("lastsale"), data.get("lastsale"))
            self.assertEqual(result.get("marketCap"), data.get("marketCap"))

    def test_nasdaq_universe_carries_explicit_row_or_response_as_of(self):
        row = {"symbol": "AAA", "name": "AAA", "sector": "", "industry": "", "country": ""}
        for key, stamp in (("asOf", "2026-12-10"), ("asof", "Last price as of Dec 10, 2026")):
            with self.subTest(key=key):
                response = Mock(json=Mock(return_value={"data": {
                    key: stamp, "rows": [{**row, "asOf": SESSION.isoformat()}, {**row, "symbol": "BBB"}],
                }}))
                with patch.object(cloud_engine, "_get", return_value=response):
                    result = cloud_engine.fetch_us_universe()
                self.assertEqual(result["asOf"].tolist(), [SESSION.isoformat(), stamp])

    def cloud_payload(self, *, source_error):
        quotes = pd.DataFrame([snapshot(pe_ratio=-8), snapshot("US.BBB"),
                               hk_snapshot(quote_time="2026/12/11 16:08:22")])
        quotes.attrs["snapshot_quality"] = {"requested_count": 3, "received_count": 3}
        hk_universe = quotes.loc[quotes["code"].str.startswith("HK."), ["code"]].assign(market="HK")
        us_universe = quotes.loc[quotes["code"].str.startswith("US."), ["code", "name"]].assign(
            market="US", lastsale="$100", marketCap="6000000000")
        us_source = Mock(return_value=tables("AAA", "BBB"), side_effect=source_error)
        real_us_enrich, real_hk_enrich = us.enrich, hk.enrich
        with (
            patch.object(cloud_engine, "fetch_hk_universe", return_value=hk_universe),
            patch.object(cloud_engine, "fetch_us_universe", return_value=us_universe),
            patch.object(cloud_engine, "fetch_tx_snapshots", return_value=quotes),
            patch.object(us, "enrich", side_effect=lambda snap, codes:
                         real_us_enrich(snap, codes, now=NOW, fetch=us_source)),
            patch.object(hk, "enrich", side_effect=lambda snap, codes:
                         real_hk_enrich(snap, codes, now=NOW, fetch=lambda: [hk_raw()])),
            patch("screener.risk.enrich_snapshot", side_effect=lambda df: df),
            patch("screener.factor_rank.rerank", return_value={"applied": False}),
            patch("screener.research_lab.apply_promotions"),
            patch("screener.tracking.freeze_snapshot", return_value={"id": "fixture", "strategy_version": "fixture"}),
            patch("screener.tracking.update_tracking"),
            patch.object(cloud_engine, "save_payload") as save,
        ):
            cloud_engine.main(output_path="isolated.json", include_history=False)
        us_source.assert_called_once_with(["US.AAA", "US.BBB"], SESSION)
        return save.call_args.args[0]

    def test_main_appends_watch_and_preserves_existing_results_during_us_source_failure(self):
        success = self.cloud_payload(source_error=None)
        failure = self.cloud_payload(source_error=requests.Timeout("fixture"))
        successful = {item["meta"]["id"]: item for item in success["strategies"]}
        degraded = {item["meta"]["id"]: item for item in failure["strategies"]}
        self.assertEqual(set(successful), {
            "low_vol_quality_trend", "momentum_breakout", "oversold_watch", "value_dividend_hk", "value_dividend_us",
        })
        self.assertEqual(set(successful), set(degraded))
        for strategy_id in successful.keys() - {"value_dividend_us"}:
            self.assertEqual(successful[strategy_id], degraded[strategy_id])
        self.assertEqual(success["fundamentals"], failure["fundamentals"])
        self.assertEqual(success["fundamentals"]["verified_count"], 1)
        self.assertEqual(success["us_fundamentals"]["verified_count"], 2)
        self.assertEqual(failure["us_fundamentals"]["status"], "unavailable")
        self.assertEqual(success["data_quality"]["received_count"], 3)
        self.assertEqual([hit["code"] for hit in successful["value_dividend_us"]["hits"]], ["US.AAA", "US.BBB"])
        self.assertEqual([hit["code"] for hit in successful["oversold_watch"]["hits"]], ["US.BBB"])
        self.assertEqual(degraded["value_dividend_us"]["meta"]["execution_status"], "unavailable")

    def test_public_staging_preserves_new_top_level_summary_and_strategy(self):
        payload = self.cloud_payload(source_error=None)
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, dest = root / "build", root / "public"
            (source / "data").mkdir(parents=True)
            (source / "index.html").write_text("<html></html>", encoding="utf-8")
            (source / "data/tracking.json").write_text("{}", encoding="utf-8")
            (source / "data/screener_results.json").write_text(json.dumps(payload, allow_nan=False), encoding="utf-8")
            self.assertEqual(prepare(source, dest), ["screener_results.json", "tracking.json"])
            self.assertEqual(verify(dest), ["screener_results.json", "tracking.json"])
            result = json.loads((dest / "data/screener_results.json").read_text(encoding="utf-8"))
        self.assertEqual(result["us_fundamentals"], payload["us_fundamentals"])
        self.assertEqual(result["strategies"][-1]["meta"]["id"], "value_dividend_us")

    def test_standalone_probe_writes_coverage_failures_and_hits(self):
        real_enrich = us.enrich
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            output = root / "reports/probe.json"
            with (
                patch.object(probe_free_us_value, "ROOT", root),
                patch.object(probe_free_us_value, "fetch_us_universe",
                             return_value=pd.DataFrame({"code": ["US.AAA", "US.BBB"], "lastsale": ["$100", "$103"],
                                                        "asOf": [SESSION.isoformat(), None]})),
                patch.object(probe_free_us_value, "fetch_tx_snapshots", return_value=pd.DataFrame([snapshot()])),
                patch.object(probe_free_us_value, "enrich", side_effect=lambda snap, codes:
                             real_enrich(snap, codes, now=NOW, fetch=Mock(return_value=tables("AAA")))) as enrich,
            ):
                self.assertEqual(probe_free_us_value.main(output), 0)
                self.assertEqual(enrich.call_args.args[0]["lastsale"].tolist(), ["$100"])
                self.assertEqual(enrich.call_args.args[0]["asOf"].tolist(), [SESSION.isoformat()])
            payload = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(list(root.rglob("*.json")), [output])
        self.assertEqual(payload["coverage"]["verified_pct"], 50)
        self.assertEqual(payload["coverage"]["candidate_verified_pct"], 100)
        self.assertEqual(payload["us_fundamentals"]["failure_reason_counts"], {"missing_tencent_quote": 1})
        self.assertEqual([hit["code"] for hit in payload["strategy"]["hits"]], ["US.AAA"])


if __name__ == "__main__":
    unittest.main()
