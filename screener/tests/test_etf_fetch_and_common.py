"""Offline regressions for ETF publication and shared strategy inputs and output."""
from datetime import date, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

import pandas as pd
import requests

from screener import common, etf_fetch
from scripts.verify_public_build import verify


ASSETS = (*etf_fetch.ETF_POOL, etf_fetch.BENCH)
START = date(2024, 1, 1)


def quote_rows(count=12, start=START):
    return [[(start + timedelta(days=index)).isoformat(), "10", "11", "12", "9", "250"]
            for index in range(count)]


def expected_bars(count=12, start=START, volume=250):
    return [[int((start + timedelta(days=index)).strftime("%Y%m%d")), 10, 12, 9, 11, volume]
            for index in range(count)]


def response(payload, status=200, headers=None):
    return Mock(status_code=status, headers=headers or {}, **{"json.return_value": payload})


def eastmoney(rows=None, code=None):
    data = {"klines": [",".join(row) for row in (quote_rows() if rows is None else rows)]}
    if code is not None:
        data["code"] = code
    return response({"rc": 0, "data": data})


def tencent(symbol, rows, key="qfqday"):
    return response({"code": 0, "data": {symbol: {key: rows}}})


def reject_constant(token):
    raise ValueError(f"Non-finite JSON token: {token}")


def read_strict(path):
    return json.loads(path.read_text(encoding="utf-8"), parse_constant=reject_constant)


class ETFTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.root = Path(directory)
        self.history = self.root / "data" / "history"
        self.output = self.history / "etf.json"
        self.get = self.enterContext(patch.object(etf_fetch.requests, "get", autospec=True))
        self.sleep = self.enterContext(patch.object(etf_fetch.time, "sleep"))

    def seed_old(self, *, invalid_code=None, start=START):
        self.history.mkdir(parents=True, exist_ok=True)
        bars = expected_bars(start=start, volume=500)
        payload = {
            "generated_at": "2024-01-12 17:00:00",
            "pool": etf_fetch.ETF_POOL,
            "bench": etf_fetch.BENCH[2],
            "bench_bars": bars,
            "survivorship_note": "固定池",
            "source": "东财 push2his 前复权",
            "stocks": [{"code": code, "name": name, "bars": bars if code != invalid_code else
                        [[*bars[0][:-1], -1], *bars[1:]]}
                       for code, _, name in etf_fetch.ETF_POOL],
            "failures": [],
        }
        self.output.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return bars

    def route_sources(self, url, **kwargs):
        parts = parse_qs(urlsplit(url).query)
        if "secid" in parts:
            code = parts["secid"][0].split(".")[1]
            return eastmoney([] if code in self.unavailable else None, code)
        return response({"code": 0, "data": {}})

    def test_eastmoney_adjusted_bar_shape_and_primary_short_circuit(self):
        self.get.return_value = eastmoney(code="512890")
        status = {}
        self.assertEqual(etf_fetch.fetch_bars("1.512890", source_status=status), expected_bars())
        self.assertEqual(status, {"source": "eastmoney", "rejected_rows": 0})
        self.get.assert_called_once()
        self.assertIn("fqt=1", self.get.call_args.args[0])

    def test_host_circuit_falls_back_using_all_five_tencent_symbols(self):
        def route(url, **kwargs):
            if "push2his" in url:
                raise requests.ConnectionError("offline fixture")
            symbol = parse_qs(urlsplit(url).query)["param"][0].split(",")[0]
            return tencent(symbol, quote_rows())

        self.get.side_effect = route
        etf_fetch.main(self.history)
        payload = read_strict(self.output)
        urls = [call.args[0] for call in self.get.call_args_list]
        self.assertEqual(sum("push2his" in url for url in urls), etf_fetch.RETRY)
        self.assertEqual([parse_qs(urlsplit(url).query)["param"][0] for url in urls if "gtimg" in url],
                         [f"{symbol},day,,,{etf_fetch.TX_PAGE_SIZE},qfq" for symbol in
                          ("sh512890", "sz159949", "sh513100", "sh518880", "sh000300")])
        self.assertEqual({status["source"] for status in payload["source_status"].values()}, {"tencent"})
        self.assertEqual(payload["bench_bars"], expected_bars())
        self.get.reset_mock()
        self.get.side_effect = None
        self.get.return_value = eastmoney()
        etf_fetch.main(self.history)
        self.assertEqual(self.get.call_count, len(ASSETS))
        self.assertTrue(all("push2his" in call.args[0] for call in self.get.call_args_list))

    def test_rate_limit_and_every_5xx_class_retry_with_backoff(self):
        self.get.side_effect = [
            response({}, 429, {"Retry-After": "3"}),
            response({}, 507),
            eastmoney(),
        ]
        self.assertEqual(etf_fetch.fetch_bars("1.512890"), expected_bars())
        self.assertEqual([call.args[0] for call in self.sleep.call_args_list], [3, 4])

    def test_long_retry_after_defers_host_across_symbols(self):
        self.get.side_effect = [
            response({}, 429, {"Retry-After": "120"}),
            tencent("sh512890", quote_rows()),
            tencent("sz159949", quote_rows()),
        ]
        blocked = set()
        for secid in ("1.512890", "0.159949"):
            self.assertEqual(etf_fetch.fetch_bars(secid, blocked_hosts=blocked), expected_bars())
        self.assertEqual(blocked, {"push2his.eastmoney.com"})
        self.assertEqual(self.get.call_count, 3)
        self.sleep.assert_not_called()

    def test_4xx_is_not_retried_or_treated_as_host_outage(self):
        self.get.side_effect = [response({}, 404), tencent("sh512890", quote_rows()), eastmoney()]
        blocked = set()
        for secid in ("1.512890", "0.159949"):
            self.assertEqual(etf_fetch.fetch_bars(secid, blocked_hosts=blocked), expected_bars())
        self.assertEqual(blocked, set())
        self.sleep.assert_not_called()

    def test_filters_each_invalid_row_and_counts_rejections(self):
        bad = [
            ["2024-02-01", "-10", "11", "12", "9", "250"],
            ["2024-02-02", "10", "11", "10.99999", "9", "250"],
            ["2024-02-03", "10", "11", "12", "10.00001", "250"],
            ["2024-02-04", "10", "NaN", "12", "9", "250"],
            ["2024-02-05", "10", "11", "12", "9", "-0.1"],
            ["2024-02-06", "10", "11", "inf", "9", "250"],
            ["2024-02-30", "10", "11", "12", "9", "250"],
            ["2024-02-07", "10", "11"],
            ["2024-02-08", "0", "11", "12", "0", "250"],
        ]
        rows = quote_rows()
        self.get.return_value = eastmoney([*rows[:6], rows[5], rows[3], *bad, *rows[6:]])
        status = {}
        self.assertEqual(etf_fetch.fetch_bars("1.512890", source_status=status), expected_bars())
        self.assertEqual(status["rejected_rows"], len(bad) + 2)

    def test_tencent_validation_combines_rejections_from_both_sources(self):
        rows = quote_rows()
        self.get.side_effect = [
            eastmoney([*rows[:9], ["2024-02-30"]]),
            tencent("sh512890", [*rows, [rows[-1][0], True, "11", "12", "9", "250"], None]),
        ]
        status = {}
        self.assertEqual(etf_fetch.fetch_bars("1.512890", source_status=status), expected_bars())
        self.assertEqual(status, {"source": "tencent", "rejected_rows": 3})

    def test_both_sources_below_minimum_fail(self):
        self.get.side_effect = [eastmoney(quote_rows(9)), tencent("sh512890", quote_rows(9))]
        self.assertIsNone(etf_fetch.fetch_bars("1.512890"))

    def test_wrong_eastmoney_symbol_uses_tencent(self):
        self.get.side_effect = [eastmoney(code="159949"), tencent("sh512890", quote_rows(10))]
        self.assertEqual(etf_fetch.fetch_bars("1.512890"), expected_bars(10))

    def test_malformed_eastmoney_json_uses_tencent(self):
        malformed = response(None)
        malformed.json.side_effect = ValueError("malformed fixture")
        self.get.side_effect = [malformed, tencent("sh512890", quote_rows())]
        self.assertEqual(etf_fetch.fetch_bars("1.512890"), expected_bars())

    def test_tencent_paginates_with_exclusive_dates_and_preserves_oldest_bar(self):
        rows = quote_rows()
        self.get.side_effect = [
            eastmoney([]), tencent("sh512890", rows[7:]), tencent("sh512890", rows[2:7]),
            tencent("sh512890", rows[:2]),
        ]
        with patch.object(etf_fetch, "TX_PAGE_SIZE", 5):
            self.assertEqual(etf_fetch.fetch_bars("1.512890"), expected_bars())
        params = [parse_qs(urlsplit(call.args[0]).query)["param"][0] for call in self.get.call_args_list[1:]]
        self.assertEqual(params, ["sh512890,day,,,5,qfq", "sh512890,day,,2024-01-07,5,qfq",
                                  "sh512890,day,,2024-01-02,5,qfq"])

    def test_tencent_repeated_page_fails_without_publishing_short_history(self):
        page = tencent("sh512890", quote_rows())
        self.get.side_effect = [eastmoney([]), page, page]
        status = {}
        with patch.object(etf_fetch, "TX_PAGE_SIZE", 12):
            self.assertIsNone(etf_fetch.fetch_bars("1.512890", source_status=status))
        self.assertEqual(status["rejected_rows"], 12)

    def test_tencent_day_fallback_and_qfqday_priority(self):
        both = response({"code": 0, "data": {"sh512890": {
            "qfqday": quote_rows(),
            "day": [[row[0], "99.0", "99.0", "99.0", "99.0", "250"] for row in quote_rows()],
        }}})
        self.get.side_effect = [
            eastmoney([]), both,
            eastmoney([]), tencent("sz159949", quote_rows(), "day"),
            eastmoney([]), tencent("sh000300", quote_rows(), "day"),
        ]
        self.assertEqual(etf_fetch.fetch_bars("1.512890"), expected_bars())
        self.assertEqual(etf_fetch.fetch_bars("0.159949"), expected_bars())
        self.assertEqual(etf_fetch.fetch_bars("1.000300"), expected_bars())

    def test_partial_etf_failure_reuses_only_its_old_series(self):
        old = self.seed_old()
        self.unavailable = {"159949"}
        self.get.side_effect = self.route_sources
        etf_fetch.main(out_dir=self.history)
        payload = read_strict(self.output)
        self.assertEqual([entry["code"] for entry in payload["stocks"]], [asset[0] for asset in ASSETS[:-1]])
        self.assertEqual(payload["stocks"][1]["bars"], old)
        self.assertEqual(payload["stocks"][0]["bars"], expected_bars())
        self.assertEqual(payload["source_status"]["159949"]["status"], "reused")
        self.assertEqual(payload["source_status"]["159949"]["source"], "cache")
        self.assertEqual([failure["code"] for failure in payload["failures"]], ["159949"])
        self.assertIn("旧序列复用", payload["source"])

    def test_benchmark_failure_reuses_its_old_series(self):
        old = self.seed_old()
        self.unavailable = {"000300"}
        self.get.side_effect = self.route_sources
        etf_fetch.main(self.history)
        payload = read_strict(self.output)
        self.assertEqual(payload["bench_bars"], old)
        self.assertEqual(payload["source_status"]["000300"]["status"], "reused")
        self.assertEqual(payload["failures"][0]["code"], "000300")

    def test_shorter_fallback_window_preserves_old_history(self):
        old = self.seed_old()

        def route(url, **kwargs):
            if "secid=1.512890" in url:
                return eastmoney([])
            if "sh512890" in url:
                return tencent("sh512890", quote_rows(start=START + timedelta(days=1)))
            return eastmoney()

        self.get.side_effect = route
        etf_fetch.main(self.history)
        payload = read_strict(self.output)
        self.assertEqual(payload["stocks"][0]["bars"], old)
        self.assertEqual(payload["source_status"]["512890"]["status"], "reused")
        self.assertEqual(payload["failures"], [{"code": "512890", "reason": "新序列日期范围未覆盖旧序列"}])

    def test_first_run_missing_etf_refuses_to_create_partial_file(self):
        self.unavailable = {"159949"}
        self.get.side_effect = self.route_sources
        etf_fetch.main(self.history)
        self.assertFalse(self.output.exists())

    def test_first_run_missing_benchmark_refuses_to_create_partial_file(self):
        self.unavailable = {"000300"}
        self.get.side_effect = self.route_sources
        etf_fetch.main(self.history)
        self.assertFalse(self.output.exists())

    def test_unusable_legacy_series_preserves_existing_file_byte_for_byte(self):
        self.seed_old(invalid_code="159949")
        previous = self.output.read_bytes()
        self.unavailable = {"159949"}
        self.get.side_effect = self.route_sources
        etf_fetch.main(self.history)
        self.assertEqual(self.output.read_bytes(), previous)

    def test_total_outage_preserves_complete_file_byte_for_byte(self):
        self.seed_old()
        previous = self.output.read_bytes()
        self.get.side_effect = requests.Timeout("offline fixture")
        etf_fetch.main(self.history)
        self.assertEqual(self.output.read_bytes(), previous)
        self.assertEqual(self.get.call_count, 2 * etf_fetch.RETRY)

    def test_atomic_write_failure_preserves_complete_old_file(self):
        self.seed_old()
        previous = self.output.read_bytes()
        self.get.return_value = eastmoney()
        with patch.object(Path, "replace", side_effect=PermissionError("busy fixture")):
            with self.assertRaises(PermissionError):
                etf_fetch.main(self.history)
        self.assertEqual(self.output.read_bytes(), previous)
        self.assertEqual(list(self.history.iterdir()), [self.output])

    def test_serialization_rejects_nonfinite_payload_before_opening_output(self):
        self.seed_old()
        previous = self.output.read_bytes()
        with self.assertRaises(ValueError):
            etf_fetch._save(self.output, {"bench_bars": [float("nan")]})
        self.assertEqual(self.output.read_bytes(), previous)

    def test_generated_file_is_strict_json_and_passes_public_build_verifier(self):
        self.get.return_value = eastmoney([*quote_rows(), ["2024-02-01", "NaN", "11", "12", "9", "250"]])
        etf_fetch.main(self.history)
        payload = read_strict(self.output)
        self.assertEqual(payload["meta"]["rejected_rows"], len(ASSETS))
        self.assertEqual(payload["pool"], [list(asset) for asset in etf_fetch.ETF_POOL])
        self.assertEqual(payload["source"], "东财 push2his 前复权")
        self.assertEqual(payload["bench"], "沪深300")
        self.assertEqual(payload["bench_bars"], expected_bars())
        self.assertEqual(payload["failures"], [])
        for stock in payload["stocks"]:
            self.assertEqual(stock["bars"], expected_bars())
        (self.root / "index.html").write_text("<html></html>", encoding="utf-8")
        for name in ("screener_results.json", "tracking.json"):
            (self.root / "data" / name).write_text("{}", encoding="utf-8")
        self.assertEqual(verify(self.root), ["history/etf.json", "screener_results.json", "tracking.json"])


def snapshot(code, **overrides):
    return {"code": code, "last_price": 10, "turnover": 100, **overrides}


class CommonTests(unittest.TestCase):
    def test_save_payload_replaces_nested_nan_and_both_infinities_with_null(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "out" / "screener_results.json"
            common.save_payload({"meta": {"title": "测试", "numbers": [float("nan"), float("inf"),
                                                                     -float("inf"), 0]},
                                 "elapsed_sec": 1}, path)
            self.assertEqual(read_strict(path), {"meta": {"title": "测试", "numbers": [None, None, None, 0]},
                                                 "elapsed_sec": 1})

    def test_save_payload_without_elapsed_sec_finishes_successfully(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "screener_results.json"
            common.save_payload({"strategies": []}, path)
            self.assertEqual(read_strict(path), {"strategies": []})

    def test_to_records_replaces_nonfinite_optional_snapshot_fields(self):
        records = common.to_records(pd.DataFrame([{"code": "HK.00001", "us_total_market_val": float("nan"),
                                                  "median_turnover_20d": -float("inf")}]))
        self.assertEqual(records, [{"code": "HK.00001", "us_total_market_val": None, "median_turnover_20d": None}])
        json.dumps(records, allow_nan=False)

    def test_empty_dataframe_has_columns_and_zero_quality_counts(self):
        cleaned = common.clean(pd.DataFrame())
        self.assertTrue(cleaned.empty)
        self.assertIn("market", cleaned.columns)
        self.assertEqual(cleaned.attrs["data_quality"],
                         dict(snapshot_count=0, filtered_count=0, excluded_count=0, duplicate_count=0))

    def test_all_dirty_rows_are_excluded_including_padded_suspension_value(self):
        df = pd.DataFrame([snapshot("bad"), snapshot("HK.00001", last_price=float("nan")),
                           snapshot("US.BAD", turnover=float("inf")), snapshot("US.NEG", turnover=-1),
                           snapshot("HK.00002", suspension=" YES ")])
        cleaned = common.clean(df)
        self.assertTrue(cleaned.empty)
        self.assertEqual(cleaned.attrs["data_quality"]["excluded_count"], len(df))

    def test_extreme_finite_snapshot_values_cannot_leak_derived_infinity(self):
        df = common.clean(pd.DataFrame([snapshot("US.EXTREME", last_price=1e308, prev_close_price=1e-300,
                                               highest52weeks_price=1e-299, lowest52weeks_price=1e-300)]))
        self.assertEqual(df["code"].tolist(), ["US.EXTREME"])
        record = common.to_records(df)[0]
        for field in ("change_rate", "off_52w_high_pct", "off_52w_low_pct"):
            self.assertIsNone(record[field])

    def test_duplicate_normalized_codes_keep_last_snapshot_in_input_order(self):
        df = pd.DataFrame([snapshot(" US.X ", last_price=4), snapshot("HK.00001"),
                           snapshot("US.X", last_price=8), snapshot("US.X ", last_price=12)])
        cleaned = common.clean(df)
        self.assertEqual(cleaned["code"].tolist(), ["HK.00001", "US.X"])
        self.assertEqual(cleaned["last_price"].tolist(), [10, 12])
        self.assertEqual(cleaned.attrs["data_quality"]["duplicate_count"], 2)
        self.assertEqual(df["code"].tolist(), [" US.X ", "HK.00001", "US.X", "US.X "])

    def test_market_round_robin_keeps_market_order_and_uses_surplus_slots(self):
        codes = ["HK.00001", "HK.00002", "US.A", "US.B", "HK.00003", "HK.00004"]
        for limit, expected in (
            (0, []), (1, ["HK.00001"]), (3, ["HK.00001", "US.A", "HK.00002"]),
            (5, ["HK.00001", "US.A", "HK.00002", "US.B", "HK.00003"]),
            (6, ["HK.00001", "US.A", "HK.00002", "US.B", "HK.00003", "HK.00004"]),
            (None, codes),
        ):
            with self.subTest(limit=limit):
                hits = [{"code": code, "original_rank": rank} for rank, code in enumerate(codes, 1)]
                result = common.finalize_results([{"meta": {"hit_count": len(hits)}, "hits": hits}], limit)[0]
                self.assertEqual([hit["code"] for hit in result["hits"]], expected)
                self.assertEqual([hit["original_rank"] for hit in result["hits"]],
                                 [codes.index(code) + 1 for code in expected])
                self.assertEqual(result["meta"]["displayed_count"], len(expected))
                self.assertEqual(result["meta"]["truncated"], len(expected) < len(hits))

    def test_exceptions_and_invalid_hit_rows_do_not_block_other_strategies(self):
        df = common.clean(pd.DataFrame([snapshot("US.A"), snapshot("HK.00001")]))
        broken = SimpleNamespace(META={"id": "broken"}, run=Mock(side_effect=ValueError("fixture error")))
        invalid = SimpleNamespace(META={"id": "invalid"}, run=lambda frame, params: frame.drop(columns="code"))
        good = SimpleNamespace(META={"id": "healthy"}, run=lambda frame, params: frame)
        results = common.run_strategies(df, [broken, invalid, good], limit=2)
        self.assertEqual([entry["meta"]["execution_status"] for entry in results], ["error", "error", "ok"])
        self.assertEqual(results[0]["meta"]["error"], "fixture error")
        self.assertEqual([entry["hits"] for entry in results[:2]], [[], []])
        self.assertEqual([entry["meta"]["hit_count"] for entry in results], [0, 0, 2])
        self.assertEqual([hit["code"] for hit in results[2]["hits"]], ["US.A", "HK.00001"])
        self.assertNotIn("execution_status", good.META)

    def test_discovery_skips_import_failures_and_bad_metadata_and_sorts_survivors(self):
        alpha = SimpleNamespace(META={"id": "alpha"}, run=Mock())
        zeta = SimpleNamespace(META={"id": "zeta"}, run=Mock())
        names = [SimpleNamespace(name=name) for name in ("first", "broken", "_private", "invalid", "last")]
        with patch.object(common.pkgutil, "iter_modules", return_value=names), patch.object(
            common.importlib, "import_module",
            side_effect=[zeta, ImportError("fixture module"), SimpleNamespace(META={}, run=Mock()), alpha],
        ) as load:
            self.assertEqual(common.load_strategies(), [alpha, zeta])
        self.assertNotIn("screener.strategies._private", [call.args[0] for call in load.call_args_list])


if __name__ == "__main__":
    unittest.main()
