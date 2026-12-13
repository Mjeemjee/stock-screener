"""Offline coverage of the low-volatility watch strategy and its delivery path."""

from datetime import datetime, timezone
from functools import partial
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

from screener import cloud_engine, risk
from screener.common import run_strategies
from screener.market_policy import market_parameters
from screener.strategies import low_vol_quality_trend as strategy
from scripts.prepare_public_build import prepare
from scripts.verify_public_build import verify


def stock(code="US.QUAL", **overrides):
    return {
        "code": code, "market": code.split(".")[0], "name": code,
        "off_52w_high_pct": -2.0, "circular_market_val": 5e9,
        "volatility_20d_pct": 25.0, "drawdown_120d_pct": -12.3,
        "risk_status": "available", "risk_window_sessions": 120,
        "median_turnover_20d": 2e7, "pe_ratio": 12.0,
        **overrides,
    }


class StrategyTests(unittest.TestCase):
    def assert_hits(self, frame, *expected, params=None):
        hits = strategy.run(frame, params)
        self.assertEqual(hits["code"].tolist(), list(expected))
        return hits

    def test_qualifying_stock_keeps_inputs_and_explains_all_four_metrics(self):
        frame = pd.DataFrame([stock()])
        reason = self.assert_hits(frame, "US.QUAL").iloc[0]["reason"]
        for item in ("距52周高点 -2.00%", "20日年化波动 25.00%", "120日最大回撤 -12.30%",
                     "20日中位成交额 20.00 百万原币"):
            self.assertIn(item, reason)
        self.assertNotIn("reason", frame.columns)

    def test_volatility_ceiling_is_inclusive_and_requires_positive_volatility(self):
        frame = pd.DataFrame([
            stock("US.LIMIT", volatility_20d_pct=35.0), stock("US.HIGH", volatility_20d_pct=35.01),
            stock("US.ZERO", volatility_20d_pct=0), stock("US.NEGATIVE", volatility_20d_pct=-0.01),
        ])
        self.assert_hits(frame, "US.LIMIT")

    def test_negative_drawdown_boundary_passes_exactly_at_minus_18(self):
        frame = pd.DataFrame([
            stock("US.LIMIT", drawdown_120d_pct=-18.0), stock("US.DEEP", drawdown_120d_pct=-18.01),
            stock("US.POSITIVE", drawdown_120d_pct=1.0), stock("US.FLAT", drawdown_120d_pct=0.0),
        ])
        self.assert_hits(frame, "US.FLAT", "US.LIMIT")

    def test_proximity_boundaries_and_dirty_positive_values(self):
        frame = pd.DataFrame([
            stock("US.NEAR", off_52w_high_pct=-6.0), stock("US.FAR", off_52w_high_pct=-6.01),
            stock("US.UPPER", off_52w_high_pct=0.5), stock("US.DIRTY", off_52w_high_pct=0.51),
        ])
        self.assert_hits(frame, "US.UPPER", "US.NEAR")

    def test_profit_filter_excludes_loss_zero_and_missing_pe(self):
        frame = pd.DataFrame([
            stock(), stock("US.LOSS", pe_ratio=-1), stock("US.ZERO", pe_ratio=0), stock("US.UNKNOWN", pe_ratio=None),
        ])
        self.assert_hits(frame, "US.QUAL")

    def test_pe_ttm_is_preferred_and_reported_pe_is_a_per_row_fallback(self):
        frame = pd.DataFrame([
            stock("US.TTM", pe_ttm_ratio=9, pe_ratio=None), stock("US.FALLBACK", pe_ttm_ratio=None),
            stock("US.TTMLOSS", pe_ttm_ratio=-1, pe_ratio=12),
        ])
        self.assert_hits(frame, "US.FALLBACK", "US.TTM")
        self.assert_hits(frame.drop(columns="pe_ratio"), "US.TTM")

    def test_profit_filter_can_be_disabled_when_both_pe_columns_are_absent(self):
        frame = pd.DataFrame([stock()]).drop(columns="pe_ratio")
        self.assert_hits(frame)
        self.assert_hits(frame, "US.QUAL", params={"require_profitable": False})
        self.assertIn(("pe_ttm_ratio", "pe_ratio"), strategy.required_fields(None))
        self.assertNotIn(("pe_ttm_ratio", "pe_ratio"), strategy.required_fields({"require_profitable": False}))

    def test_risk_status_must_be_available(self):
        frame = pd.DataFrame([
            stock(), stock("US.STALE", risk_status="stale_history"),
            stock("US.SHORT", risk_status="insufficient_history"), stock("US.MISSING", risk_status=pd.NA),
        ])
        self.assert_hits(frame, "US.QUAL")

    def test_minimum_completed_sessions_is_inclusive(self):
        frame = pd.DataFrame([
            stock("US.LIMIT", risk_window_sessions=60), stock("US.SHORT", risk_window_sessions=59),
        ])
        self.assert_hits(frame, "US.LIMIT")

    def test_single_missing_required_column_returns_an_empty_frame(self):
        frame = pd.DataFrame([stock()])
        for field in ("volatility_20d_pct", "drawdown_120d_pct", "median_turnover_20d", "risk_status",
                      "risk_window_sessions", "off_52w_high_pct", "circular_market_val", "code"):
            with self.subTest(field=field):
                self.assertTrue(strategy.run(frame.drop(columns=field), {}).empty)

    def test_all_nan_risk_field_returns_an_empty_frame(self):
        for field in ("volatility_20d_pct", "drawdown_120d_pct", "median_turnover_20d", "risk_status",
                      "risk_window_sessions"):
            with self.subTest(field=field):
                self.assert_hits(pd.DataFrame([stock(**{field: float("nan")})]))

    def test_partial_missing_risk_is_not_imputed_from_a_covered_stock(self):
        frame = pd.DataFrame([
            stock(), stock("US.NOVOL", volatility_20d_pct=None), stock("US.NODD", drawdown_120d_pct=None),
            stock("US.NOTURN", median_turnover_20d=None),
        ])
        self.assert_hits(frame, "US.QUAL")

    def test_rejects_nonfinite_or_invalid_numeric_fields(self):
        for field in (*strategy.NUMERIC_FIELDS, "pe_ratio"):
            for dirty in (float("inf"), float("-inf"), "invalid"):
                with self.subTest(field=field, dirty=dirty):
                    self.assert_hits(pd.DataFrame([stock(**{field: dirty})]))

    def test_market_rules_apply_independent_inclusive_currency_floors(self):
        version, policies = market_parameters(strategy.META)
        self.assertEqual(version, "market-v1")
        fields = ("min_market_val", "min_median_turnover_20d")
        self.assertEqual(tuple(policies["US"][field] for field in fields), (5e9, 2e7))
        self.assertEqual(tuple(policies["HK"][field] for field in fields), (3.9e10, 1.56e8))
        frame = pd.DataFrame([
            stock(), stock("US.SMALL", circular_market_val=5e9 - 1), stock("US.THIN", median_turnover_20d=2e7 - 1),
            stock("HK.00001", circular_market_val=3.9e10, median_turnover_20d=1.56e8),
            stock("HK.00002", circular_market_val=3.9e10 - 1, median_turnover_20d=1.56e8),
            stock("HK.00003", circular_market_val=3.9e10, median_turnover_20d=1.56e8 - 1),
        ])
        result = run_strategies(frame, [strategy])[0]
        self.assertEqual([hit["code"] for hit in result["hits"]], ["US.QUAL", "HK.00001"])
        self.assertEqual(result["meta"]["market_params"], policies)

    def test_sorting_uses_volatility_then_proximity_then_code(self):
        frame = pd.DataFrame([
            stock("US.Z", off_52w_high_pct=-1), stock("US.D", volatility_20d_pct=26, off_52w_high_pct=0),
            stock("US.LOWVOL", volatility_20d_pct=19, off_52w_high_pct=-5),
            stock("US.B", off_52w_high_pct=-2), stock("US.A", off_52w_high_pct=-1),
        ])
        for source in (frame, frame.iloc[::-1]):
            self.assert_hits(source, "US.LOWVOL", "US.A", "US.Z", "US.B", "US.D")

    def test_engine_reports_unavailable_when_risk_fields_are_absent(self):
        frame = pd.DataFrame([stock()]).drop(columns="volatility_20d_pct")
        result = run_strategies(frame, [strategy])[0]
        self.assertEqual(result["meta"]["execution_status"], "unavailable")
        self.assertEqual(result["meta"]["missing_fields"], ["US:volatility_20d_pct"])
        self.assertEqual(result["hits"], [])


class DeliveryTests(unittest.TestCase):
    def test_cloud_discovers_watch_strategy_skips_rerank_and_stages_its_results(self):
        quotes = pd.DataFrame([
            stock("US.BOTH", highest52weeks_price=101), stock("US.WATCH", highest52weeks_price=104),
            stock("US.NOHIST", highest52weeks_price=104),
        ]).drop(columns=["risk_status", "volatility_20d_pct", "drawdown_120d_pct", "risk_window_sessions",
                        "median_turnover_20d", "off_52w_high_pct", "market"])
        quotes = quotes.assign(last_price=100, prev_close_price=99, turnover=3e7, lowest52weeks_price=80)
        us = quotes[["code", "name"]].assign(market="US")
        hk = pd.DataFrame(columns=["code", "market"])
        sessions = risk.exchange_calendar("US").sessions_in_range("2026-06-01", "2026-10-13")
        histories = {}
        for code, amplitude in (("US.BOTH", 0.8), ("US.WATCH", 0.3)):
            bars = []
            for index, day in enumerate(sessions):
                price = 85 + index / 8 + amplitude * (-1) ** index
                bars.append([int(day.strftime("%Y%m%d")), price, price, price, price, 300_000])
            histories[code] = bars
        as_of = datetime(2026, 10, 14, tzinfo=timezone.utc)

        def fundamentals(frame, codes):
            return frame.assign(pe_ttm_ratio=None, pb_ratio=None, dividend_ratio_ttm=None,
                                us_total_market_val=None), {"status": "unavailable"}

        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "dist"
            (source / "data").mkdir(parents=True)
            (source / "index.html").write_text("<html></html>", encoding="utf-8")
            (source / "data/private.json").write_text("{}", encoding="utf-8")
            with (
                patch.object(cloud_engine, "fetch_hk_universe", return_value=hk),
                patch.object(cloud_engine, "fetch_us_universe", return_value=us),
                patch.object(cloud_engine, "fetch_tx_snapshots", return_value=quotes),
                patch("screener.free_hk_fundamentals.enrich", side_effect=fundamentals),
                patch("screener.free_us_fundamentals.enrich", side_effect=fundamentals),
                patch.object(risk, "load_histories", return_value=(histories, {})),
                patch.object(risk, "enrich_snapshot", side_effect=partial(risk.enrich_snapshot, as_of=as_of)),
                patch("screener.factor_rank._fetch_bars", return_value=[]) as fetch_factors,
                patch("screener.tracking.load_histories", return_value=({}, {})),
            ):
                cloud_engine.main(output_path=source / "data/screener_results.json", include_history=False,
                                  archive_dir=root / "archive")
            fetch_factors.assert_called_once_with("US.BOTH", "US")
            output = root / "staged"
            public_files = ["lab.json", "screener_results.json", "tracking.json"]
            self.assertEqual(prepare(source, output), public_files)
            self.assertEqual(verify(output), public_files)
            payload = json.loads((output / "data/screener_results.json").read_text(encoding="utf-8"))
            archive_file = root / "archive/snapshots" / (payload["archive_id"] + ".json")
            archive = json.loads(archive_file.read_text(encoding="utf-8"))

        self.assertEqual(payload["factor_rank"]["candidates"], 1)
        result = next(item for item in payload["strategies"] if item["meta"]["id"] == strategy.META["id"])
        self.assertEqual(result["meta"]["status"], "watch")
        self.assertEqual(result["meta"]["execution_status"], "ok")
        self.assertEqual(result["meta"]["unavailable_count"], 1)
        self.assertEqual([hit["code"] for hit in result["hits"]], ["US.WATCH", "US.BOTH"])
        for hit in result["hits"]:
            self.assertEqual(hit["factor_status"], "unsupported_scope")
            self.assertNotIn("factor_score", hit)
            self.assertNotIn("factor_rank", hit)
            self.assertEqual(hit["risk_as_of"], "20261013")
        frozen = next(item for item in archive["payload"]["strategies"] if item["meta"]["id"] == strategy.META["id"])
        self.assertEqual([hit["selection_market_rank"] for hit in frozen["hits"]], [1, 2])


if __name__ == "__main__":
    unittest.main()
