"""M23: distinguish direct strategy contracts from the cleaned market pipeline."""
import math
import unittest
from contextlib import redirect_stdout
from io import StringIO

import pandas as pd

from screener import common
from screener.strategies import (
    low_vol_quality_trend as low_vol,
    momentum_breakout as momentum,
    oversold_watch as oversold,
    value_dividend as value,
)


STRATEGIES = (momentum, oversold, value, low_vol)
VALID = dict(
    code="US.TEST", market="US", last_price=100, circular_market_val=100e9,
    off_52w_high_pct=-1, off_52w_low_pct=5, change_rate=1, turnover_rate=1,
    turnover=200e6, pe_ttm_ratio=10, pe_ratio=11, pb_ratio=1, dividend_ratio_ttm=6,
    risk_status="available", risk_window_sessions=80, volatility_20d_pct=20,
    drawdown_120d_pct=-5, median_turnover_20d=200e6,
)


def frame(**changes):
    return pd.DataFrame([{**VALID, **changes}])


class StrategyEdges(unittest.TestCase):
    def check_hits(self, module, expected, **changes):
        hits = module.run(frame(**changes), {})
        self.assertEqual(hits["code"].tolist(), ["US.TEST"] if expected else [],
                         (module.META["id"], changes))

    def test_control_row_and_empty_with_schema(self):
        for module in STRATEGIES:
            with self.subTest(strategy=module.META["id"]):
                self.check_hits(module, True)
                self.assertTrue(module.run(frame().iloc[:0], {}).empty)

    def test_empty_without_schema(self):
        for module, field in ((momentum, "off_52w_high_pct"), (oversold, "pe_ttm_ratio")):
            with self.assertRaisesRegex(KeyError, field):
                module.run(pd.DataFrame(), {})
        for module in (value, low_vol):
            self.assertTrue(module.run(pd.DataFrame(), {}).empty)

    def test_all_nan(self):
        blank = pd.DataFrame([{key: math.nan for key in VALID}])
        for module in STRATEGIES:
            with self.subTest(strategy=module.META["id"]):
                self.assertTrue(module.run(blank, {}).empty)

    def test_missing_alternative_column(self):
        for module, column in ((momentum, "turnover_rate"), (oversold, "pe_ratio"),
                               (value, "pe_ratio")):
            with self.subTest(strategy=module.META["id"]), self.assertRaisesRegex(KeyError, column):
                module.run(frame().drop(columns=column), {})
        self.assertEqual(len(low_vol.run(frame().drop(columns="pe_ratio"), {})), 1)
        self.assertTrue(low_vol.run(frame().drop(columns="risk_status"), {}).empty)

    def test_missing_alternative_in_dispatch(self):
        for module, column in ((momentum, "turnover_rate"), (oversold, "pe_ratio"),
                               (value, "pe_ratio")):
            with self.subTest(strategy=module.META["id"]), redirect_stdout(StringIO()):
                result, = common.run_strategies(frame().drop(columns=column), [module])
                self.assertEqual(result["meta"]["execution_status"], "error")
                self.assertIn(column, result["meta"]["error"])
                self.assertEqual(result["hits"], [])

    def test_negative_prices_before_and_after_cleaning(self):
        for module in STRATEGIES:
            self.check_hits(module, True, last_price=-1)
        with redirect_stdout(StringIO()):
            self.assertTrue(common.clean(frame(last_price=-1)).empty)

    def test_negative_and_infinite_market_cap(self):
        for module in STRATEGIES:
            with self.subTest(strategy=module.META["id"]):
                for cap in (-1, -math.inf, math.nan):
                    self.check_hits(module, False, circular_market_val=cap)
                self.check_hits(module, module is not low_vol, circular_market_val=math.inf)

    def test_cleaning_neutralizes_infinite_input(self):
        with redirect_stdout(StringIO()):
            cleaned = common.clean(frame(circular_market_val=math.inf, highest52weeks_price=101,
                                         lowest52weeks_price=96))
            self.assertTrue(pd.isna(cleaned.loc[0, "circular_market_val"]))
            for result in common.run_strategies(cleaned, STRATEGIES):
                self.assertEqual(result["meta"]["execution_status"], "unavailable")
                self.assertEqual(result["hits"], [])

    def test_momentum_exact_cutoffs(self):
        self.check_hits(momentum, True, off_52w_high_pct=-3.0, turnover_rate=.5, circular_market_val=2e9)
        for pct in (math.nextafter(-3., -math.inf), math.nan, -math.inf):
            self.check_hits(momentum, False, off_52w_high_pct=pct)
        self.check_hits(momentum, False, change_rate=0)
        self.check_hits(momentum, True, off_52w_high_pct=math.inf)

    def test_momentum_rate_fallback_is_per_row(self):
        self.check_hits(momentum, True, turnover_rate=math.nan, turnover=2e7)
        self.check_hits(momentum, False, turnover_rate=math.nan, turnover=math.nan)
        self.check_hits(momentum, False, turnover_rate=.49, turnover=2e9)
        self.check_hits(momentum, True, turnover_rate=math.inf)
        self.check_hits(momentum, False, turnover_rate=-math.inf)

    def test_oversold_closed_interval(self):
        for pct in (0., 12.):
            self.check_hits(oversold, True, off_52w_low_pct=pct, circular_market_val=1e10)
        for pct in (-.001, 12.001, math.nan, math.inf, -math.inf):
            self.check_hits(oversold, False, off_52w_low_pct=pct)

    def test_price_derived_equalities_round_outside(self):
        for module, price, field, limit in (
            (momentum, 97, "off_52w_high_pct", -3.0),
            (oversold, 112, "off_52w_low_pct", 12.0),
        ):
            with self.subTest(strategy=module.META["id"]), redirect_stdout(StringIO()):
                raw = frame(last_price=price, highest52weeks_price=max(100, price),
                            lowest52weeks_price=min(100, price))
                cleaned = common.clean(raw)
                actual = cleaned.at[0, field]
                self.assertAlmostEqual(actual, limit, places=12)
                self.assertGreater(abs(actual), abs(limit))
                self.assertTrue(module.run(cleaned, {}).empty)
                self.assertEqual(len(module.run(cleaned.assign(**{field: limit}), {})), 1)

    def test_pe_fallback_and_nonfinite_values(self):
        for module in (oversold, value, low_vol):
            with self.subTest(strategy=module.META["id"]):
                self.check_hits(module, True, pe_ttm_ratio=math.nan)
                self.check_hits(module, False, pe_ttm_ratio=math.nan, pe_ratio=math.nan)
                self.check_hits(module, False, pe_ttm_ratio=0)
                self.check_hits(module, module is low_vol, pe_ttm_ratio=-math.inf)
                self.check_hits(module, module is not value, pe_ttm_ratio=math.inf)
                self.check_hits(module, module is oversold, pe_ttm_ratio=math.inf, pe_ratio=math.nan)

    def test_value_pe_and_pb_upper_bounds(self):
        p = value.META["params"]
        self.check_hits(value, True, pe_ttm_ratio=p["pe_ttm_max"], pb_ratio=p["pb_max"],
                        dividend_ratio_ttm=p["dividend_min"], circular_market_val=p["min_market_val"])
        for field, limit in (("pe_ttm_ratio", p["pe_ttm_max"]), ("pb_ratio", p["pb_max"])):
            for bad in (0, -1, math.nextafter(limit, math.inf), math.inf, -math.inf):
                self.check_hits(value, False, **{field: bad})

    def test_value_yield_and_missing_fundamentals(self):
        self.check_hits(value, True, dividend_ratio_ttm=math.inf)
        for bad in (math.nan, -math.inf, 4.999):
            self.check_hits(value, False, dividend_ratio_ttm=bad)
        for field in ("pb_ratio", "dividend_ratio_ttm"):
            self.assertTrue(value.run(frame().drop(columns=field), {}).empty)

    def test_low_vol_numeric_fields_fail_closed(self):
        for field in low_vol.NUMERIC_FIELDS:
            for bad in (math.nan, math.inf, -math.inf):
                self.check_hits(low_vol, False, **{field: bad})

    def test_low_vol_closed_bounds_except_zero_volatility(self):
        self.check_hits(low_vol, True, off_52w_high_pct=-6, volatility_20d_pct=35,
                        drawdown_120d_pct=-18, risk_window_sessions=60,
                        circular_market_val=5e9, median_turnover_20d=2e7)
        self.check_hits(low_vol, True, off_52w_high_pct=.5, drawdown_120d_pct=0)
        self.check_hits(low_vol, False, volatility_20d_pct=0)
        self.check_hits(low_vol, False, risk_window_sessions=59)

    def test_cross_currency_order_and_ties(self):
        codes = ["HK.00002", "US.B", "HK.00001", "US.A"]
        rows = [{**VALID, "code": code, "market": code[:2],
                 "circular_market_val": 100e9 if code.startswith("HK") else 12e9}
                for code in codes]
        for order in (rows, rows[2:] + rows[:2], rows[1:] + rows[:1]):
            with redirect_stdout(StringIO()):
                results = common.run_strategies(pd.DataFrame(order), STRATEGIES, limit=4)
            expected = ["HK.00001", "US.A", "HK.00002", "US.B"]
            if order[0]["market"] == "US":
                expected = ["US.A", "HK.00001", "US.B", "HK.00002"]
            for result in results:
                self.assertEqual([h["code"] for h in result["hits"]], expected, result["meta"]["id"])
                self.assertEqual([h["original_market_rank"] for h in result["hits"]], [1, 1, 2, 2])
