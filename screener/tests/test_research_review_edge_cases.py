"""M23: read-only review boundaries, including malformed legacy observations."""
import math
import unittest

from screener import factor_research, research_review as review


CARD = dict(version=1, evidence="sample", failure_condition="negative", data_risks="gaps")
TRADE = dict(status="matured", entry_price=100, exit_price=110)


def observation(day=1, *, return_pct=1., **updates):
    return {
        "trial_id": "trial", "definition_hash": "frozen", "due": True,
        "entry_date": 20250300 + day, "exit_date": 20250305 + day, "benchmark_pct": .5,
        "branch": dict(count=1, holdings=[TRADE.copy()], complete=True, return_pct=return_pct),
        "parent": dict(complete=True, return_pct=.25),
        "pool": dict(complete=True, return_pct=0.), **updates,
    }


def stress(*positions, count=None):
    basket = dict(count=len(positions) if count is None else count, holdings=list(positions))
    return review.stress_return({"branch": basket}, 30)


class ReviewEdges(unittest.TestCase):
    def setUp(self):
        self.rules = factor_research.policy()
        self.program = dict(id="trial", definition_hash="frozen", hypothesis="trend",
                            change="filter", expected="higher return", discovery={},
                            expression=dict(op="feature", name="a"), filters=[])

    def report(self, *rows):
        return review.program_review(self.program, rows, self.rules)

    def summary(self, *rows):
        return review.summarize(self.program, rows, self.rules)[0]

    def statuses(self, *rows):
        return {item["id"]: item["status"] for item in self.report(*rows)["checks"]}

    def test_version_is_exact_integer_one(self):
        for version in (0, 2, True, 1., "1", None):
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, "version 1"):
                review.validate_card(dict(CARD, version=version))

    def test_card_key_set_is_exact(self):
        for field in CARD:
            with self.assertRaisesRegex(ValueError, "declared fields"):
                review.validate_card({k: v for k, v in CARD.items() if k != field})
        with self.assertRaisesRegex(ValueError, "declared fields"):
            review.validate_card(dict(CARD, spare="x"))

    def test_trimmed_card_lengths(self):
        for key in ("evidence", "failure_condition", "data_risks"):
            for value in ("", " \t\n", 1, "证" * 401):
                with self.subTest(key=key, length=len(str(value))), self.assertRaises(ValueError):
                    review.validate_card({**CARD, key: value})
            for length in (1, 400):
                card = {**CARD, key: " " + "证" * length + " "}
                self.assertEqual(review.validate_card(card), card)

    def test_features_nested_and_deduplicated_across_filters(self):
        a = self.program["expression"]
        product = dict(op="product", args=[dict(op="neg", arg=a), dict(op="feature", name="z")])
        spec = dict(expression=dict(op="mean", args=[product, a]),
                    filters=[dict(feature="z"), dict(feature="b")])
        self.assertEqual(review.feature_names(spec), ["a", "b", "z"])

    def test_no_trade_keeps_cash_weight_under_stress(self):
        cash = dict(status="no_trade")
        self.assertEqual(stress(cash), 0.)
        self.assertAlmostEqual(stress(cash, TRADE), (1.1 * .997 / 1.003 - 1) * 50)

    def test_missing_price_invalidates_whole_stress_basket(self):
        for key in ("entry_price", "exit_price"):
            self.assertIsNone(stress(TRADE, {k: v for k, v in TRADE.items() if k != key}))
        for status in ("missing_entry", "missing_exit", "pending"):
            self.assertIsNone(stress(TRADE, dict(TRADE, status=status)))

    def test_nonpositive_and_nonfinite_prices(self):
        for key in ("entry_price", "exit_price"):
            for bad in (0, -1, True, None, math.nan, math.inf, -math.inf):
                self.assertIsNone(stress({**TRADE, key: bad}))

    def test_count_requires_exact_int_matching_holdings(self):
        for count in (True, 1., "1", -1, 0, 2):
            self.assertIsNone(stress(TRADE, count=count))

    def test_absent_holdings_for_empty_basket(self):
        self.assertEqual(stress(), 0.)
        with self.assertRaisesRegex(KeyError, "holdings"):
            review.stress_return({"branch": {"count": 0}}, 30)

    def test_duplicate_even_if_pending_suppresses_all_scores(self):
        rows = (observation(), observation(2), observation(2, due=False))
        values = self.summary(*rows)
        self.assertTrue(values["duplicate"])
        self.assertEqual((values["total"], values["due"], values["pending"]), (3, 2, 1))
        for field in ("paired", "independent", "wins", "beat_benchmark", "beat_parent"):
            self.assertEqual(values[field], 0)
        for field in ("mean_return_pct", "stress_excess_pp", "worst_period_pct"):
            self.assertIsNone(values[field])
        self.assertEqual(self.statuses(*rows)["integrity"], "fail")

    def test_hash_conflict_only_for_target_program(self):
        bad = observation(definition_hash="other")
        with self.assertRaisesRegex(ValueError, "different frozen definition"):
            self.summary(bad)
        self.assertEqual(self.summary(observation(), dict(bad, trial_id="else"))["paired"], 1)

    def test_missing_hash_is_accepted_as_legacy(self):
        row = observation()
        del row["definition_hash"]
        self.assertEqual(self.summary(row)["paired"], 1)
        with self.assertRaises(ValueError):
            self.summary(dict(row, definition_hash=None))

    def test_independent_periods_touching_is_allowed(self):
        rows = (observation(6), observation(5), observation(1))
        self.assertEqual(self.summary(*rows)["independent"], 2)
        self.assertEqual(self.summary(*rows[1:])["independent"], 1)
        self.assertEqual(self.report(*rows)["evidence_hash"], self.report(*reversed(rows))["evidence_hash"])

    def test_reversed_window_can_count_as_independent(self):
        invalid = observation(3, exit_date=20250302)
        values = self.summary(invalid, observation(4))
        self.assertEqual((values["paired"], values["independent"]), (2, 2))
        self.assertEqual(self.statuses(invalid)["integrity"], "pass")

    def test_nonfinite_benchmark_never_paired(self):
        for bad in (math.inf, -math.inf, math.nan):
            values = self.summary(observation(benchmark_pct=bad))
            self.assertEqual((values["paired"], values["missing"]), (0, 1))

    def test_finite_extremes_can_overflow_excess(self):
        row = observation(return_pct=1e308, benchmark_pct=-1e308)
        report = self.report(row)
        self.assertEqual(report["summary"]["mean_excess_pp"], math.inf)
        self.assertEqual(self.statuses(row)["mean_excess_pp"], "pass")

    def test_empty_observations_are_pending(self):
        report = self.report()
        self.assertEqual(report["summary"]["total"], 0)
        self.assertEqual(report["card"]["origin"], "legacy")
        self.assertIsNone(report["summary"]["mean_return_pct"])
        checks = self.statuses()
        self.assertEqual(checks.pop("integrity"), "pass")
        self.assertTrue(checks)
        self.assertEqual(set(checks.values()), {"pending"})

    def test_due_coverage_threshold_excludes_pending(self):
        self.rules["min_coverage"] = .9
        rows = [observation(i) for i in range(1, 10)]
        gap = observation(10, benchmark_pct=None)
        pending = observation(11, due=False)
        self.assertEqual(self.statuses(*rows, gap, pending)["coverage"], "pass")
        self.assertEqual(self.statuses(*rows[:-1], gap, pending)["coverage"], "fail")
        self.assertEqual(self.statuses(pending)["coverage"], "pending")

    def test_worst_period_inclusive_floor(self):
        floor = self.rules["worst_period_floor_pct"]
        self.assertEqual(self.statuses(observation(return_pct=floor))["risk"], "pass")
        below = observation(2, return_pct=math.nextafter(floor, -math.inf))
        self.assertEqual(self.statuses(observation(), below)["risk"], "fail")

    def test_program_uses_validated_frozen_card(self):
        self.program["discovery"]["research_card"] = CARD.copy()
        card = self.report()["card"]
        self.assertEqual(card["origin"], "frozen")
        for key in ("failure_condition", "evidence", "data_risks"):
            self.assertEqual(card[key], CARD[key])

    def test_invalid_frozen_card_does_not_fall_back_to_legacy(self):
        for bad in ({}, dict(CARD, version=2), dict(CARD, evidence=" ")):
            self.program["discovery"]["research_card"] = bad
            with self.assertRaises(ValueError):
                self.report()
