"""Decision-policy boundary checks with independently worked monetary answers."""

from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
import unittest

from ticketdesk.engine import (
    break_even_probability,
    expected_proceeds_cents,
    expected_profit_cents,
    floor_tier,
    review_lot,
)


class PricingPolicyTests(unittest.TestCase):
    def setUp(self):
        self.as_of = "2026-11-20T12:00:00Z"
        self.event = {"event_id": "game-1", "start_time": "2026-11-25T02:00:00Z"}
        self.lot = {
            "lot_id": "practice-1",
            "event_id": "game-1",
            "section": "112",
            "row": "8",
            "quantity": 2,
            "unit_cost_cents": 6000,
            "asking_price_cents": 10000,
            "seller_fee_bps": 1000,
            "floor_margin_bps": 1000,
            "currency": "CAD",
            "acquired_at": "2026-11-01T12:00:00Z",
        }
        self.quote = {
            "quote_id": "quote-1",
            "event_id": "game-1",
            "section": "112",
            "row": "8",
            "quantity": 2,
            "price_cents": 10000,
            "channel": "secondary",
            "currency": "CAD",
            "fee_basis": "all_in",
            "comparable": True,
            "observed_at": "2026-11-20T11:00:00Z",
        }

    def review(self, quotes=None, **lot_changes):
        lot = {**self.lot, **lot_changes}
        return review_lot(lot, [self.quote] if quotes is None else quotes, self.event, self.as_of)

    def test_known_price_floor_and_undercut(self):
        result = self.review()
        self.assertEqual(result["floor_price_cents"], 7500)  # 60 / (1 - .10 - .10)
        self.assertEqual(result["suggested_price_cents"], 9900)
        self.assertEqual(result["price_delta_cents"], -100)
        self.assertEqual(result["action"], "LOWER")
        self.assertEqual(result["priority"], "HIGH")

    def test_minimum_margin_is_respected_in_money_terms(self):
        result = self.review(unit_cost_cents=6123)
        floor = result["floor_price_cents"]
        self.assertEqual(floor, 7654)
        # A cent below floor fails the agreed 10% post-fee contribution margin.
        self.assertGreaterEqual(floor * 8000, 6123 * 10000)
        self.assertLess((floor - 1) * 8000, 6123 * 10000)

    def test_even_quote_median_and_half_cent_rounding(self):
        result = self.review(
            [self.quote, {**self.quote, "quote_id": "quote-2", "price_cents": 10001}]
        )
        self.assertEqual(result["secondary_median_cents"], 10001)
        self.assertEqual(result["suggested_price_cents"], 9901)

    def test_change_cap_rounds_inward(self):
        result = self.review([{**self.quote, "price_cents": 20000}], asking_price_cents=10001)
        self.assertEqual(result["upper_change_bound_cents"], 11501)
        self.assertEqual(result["suggested_price_cents"], 11501)
        result = self.review([{**self.quote, "price_cents": 8000}], asking_price_cents=10001)
        self.assertEqual(result["lower_change_bound_cents"], 8501)
        self.assertEqual(result["suggested_price_cents"], 8501)

    def test_cost_floor_conflicts_with_increase_limit(self):
        result = self.review(unit_cost_cents=10000)
        self.assertEqual(result["status"], "MANUAL_REVIEW")
        self.assertEqual(result["floor_price_cents"], 12500)
        self.assertIsNone(result["suggested_price_cents"])

    def test_comparable_market_below_cost_floor_needs_human(self):
        result = self.review([{**self.quote, "price_cents": 7000}])
        self.assertEqual(result["status"], "MANUAL_REVIEW")
        self.assertIsNone(result["suggested_price_cents"])

    def test_no_quotes_never_makes_up_price(self):
        result = self.review([])
        self.assertEqual(result["status"], "REVIEW_NO_COMPS")
        self.assertIsNone(result["price_delta_cents"])
        self.assertIsNone(result["suggested_price_cents"])

    def test_primary_prices_are_context_only(self):
        result = self.review([{**self.quote, "channel": "primary"}])
        self.assertEqual(result["primary_low_cents"], 10000)
        self.assertEqual(result["qualified_quote_count"], 1)
        self.assertEqual(result["qualified_secondary_count"], 0)
        self.assertEqual(result["status"], "REVIEW_NO_COMPS")

    def test_rejects_incomparable_quotes_with_specific_reasons(self):
        cases = [
            ({"currency": "USD"}, "different_or_missing_currency"),
            ({"fee_basis": None}, "all_in_fee_basis_not_confirmed"),
            ({"comparable": False}, "comparability_not_confirmed"),
            ({"quantity": 1}, "insufficient_contiguous_quantity"),
            ({"quantity": True}, "invalid_quantity"),
            ({"event_id": "different"}, "different_event_id"),
            ({"section": "113"}, "different_section"),
            ({"row": "9"}, "different_row"),
            ({"price_cents": -1}, "invalid_price_cents"),
            ({"price_cents": 99.5}, "invalid_price_cents"),
            ({"channel": "unknown"}, "unknown_channel"),
            ({"observed_at": "2026-11-20T12:00:01Z"}, "future_observation"),
            ({"observed_at": "2026-11-19T11:59:59Z"}, "stale_observation"),
            ({"observed_at": "2026-11-20"}, "invalid_observed_at"),
        ]
        for patch, reason in cases:
            with self.subTest(patch=patch):
                result = self.review([{**self.quote, **patch}])
                self.assertEqual(result["qualified_quote_count"], 0)
                self.assertIn(reason, result["excluded_quotes"][0]["reasons"])
                self.assertIsNone(result["suggested_price_cents"])

    def test_exact_24_hour_boundary_is_eligible(self):
        result = self.review([{**self.quote, "observed_at": "2026-11-19T12:00:00Z"}])
        self.assertEqual(result["qualified_secondary_count"], 1)

    def test_duplicate_quote_ids_all_excluded(self):
        result = self.review([self.quote, {**self.quote, "price_cents": 12000}])
        self.assertEqual(result["qualified_quote_count"], 0)
        self.assertEqual(len(result["excluded_quotes"]), 2)
        for quote in result["excluded_quotes"]:
            self.assertIn("duplicate_quote_id", quote["reasons"])

    def test_started_event_disables_pricing_even_with_valid_quotes(self):
        for start_time in [self.as_of, "2026-11-19T12:00:00Z"]:
            event = {**self.event, "start_time": start_time}
            result = review_lot(self.lot, [self.quote], event, self.as_of)
            self.assertEqual(result["status"], "EVENT_CLOSED")
            self.assertEqual(result["priority"], "CLOSED")
            self.assertIsNone(result["suggested_price_cents"])

    def test_invalid_inventory_never_silently_coerced(self):
        for patch in [
            {"quantity": 0},
            {"quantity": True},
            {"unit_cost_cents": -1},
            {"asking_price_cents": 0},
            {"seller_fee_bps": 10000},
            {"seller_fee_bps": 6000, "floor_margin_bps": 4000},
            {"currency": "USD"},
            {"lot_id": ""},
            {"section": " 112"},
            {"acquired_at": "2026-11-21T00:00:00Z"},
        ]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.review(**patch)

    def test_wrong_event_and_non_utc_timestamp_rejected(self):
        with self.assertRaises(ValueError):
            review_lot(self.lot, [], {**self.event, "event_id": "other"}, self.as_of)
        with self.assertRaises(ValueError):
            review_lot(self.lot, [], self.event, "2026-11-20T05:00:00-07:00")

    def test_no_input_mutation_and_deterministic_hash(self):
        original = deepcopy((self.lot, self.quote, self.event))
        first = self.review()
        second = self.review()
        self.assertEqual((self.lot, self.quote, self.event), original)
        self.assertEqual(first, second)
        self.assertEqual(len(first["input_hash"]), 64)
        changed = self.review(asking_price_cents=10100)
        self.assertNotEqual(first["input_hash"], changed["input_hash"])
        json.dumps(first, allow_nan=False)

    def test_hold_when_reference_equals_current(self):
        result = self.review([{**self.quote, "price_cents": 10100}])
        self.assertEqual(result["status"], "HOLD")
        self.assertEqual(result["price_delta_cents"], 0)


class ExpectedProfitTests(unittest.TestCase):
    def test_cost_remains_if_unsold(self):
        self.assertEqual(expected_profit_cents(2, 6000, 10000, 1000, 0), -12000)

    def test_certain_sale_less_fees_and_cost(self):
        self.assertEqual(expected_profit_cents(2, 6000, 10000, 1000, 1), 6000)

    def test_probability_weights_proceeds_not_sunk_cost(self):
        # .5 * (2 * 100 * .9) - (2 * 60) = -30 CAD.
        self.assertEqual(expected_profit_cents(2, 6000, 10000, 1000, Decimal("0.5")), -3000)

    def test_signed_half_cents_round_away_from_zero(self):
        self.assertEqual(expected_profit_cents(1, 0, 1, 0, "0.5"), 1)
        self.assertEqual(expected_profit_cents(1, 1, 1, 0, "0.5"), -1)

    def test_probability_bounds_nan_and_boolean(self):
        for probability in [-0.1, 1.1, "NaN", "Infinity", "bad", None, True]:
            with self.subTest(probability=probability), self.assertRaises(ValueError):
                expected_profit_cents(2, 6000, 10000, 1000, probability)


class SchemaAuditTests(unittest.TestCase):
    def test_schema_preserves_decisions_and_exposes_sql_view(self):
        schema = Path(__file__).resolve().parents[1] / "sql" / "schema.sql"
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        connection.executescript(schema.read_text(encoding="utf-8"))
        values = (
            "2026-11-20T12:00:00Z",
            "l1",
            "hold",
            "Example review only",
            "{}",
            json.dumps({"status": "REVIEW_NO_COMPS", "qualified_secondary_count": 0}),
        )
        statement = "INSERT INTO review_log(recorded_at,lot_id,disposition,note,inputs_json,result_json) VALUES (?,?,?,?,?,?)"
        connection.execute(statement, values)
        for sql in [
            "UPDATE review_log SET note='Changed note' WHERE id=1",
            "DELETE FROM review_log WHERE id=1",
        ]:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(sql)
        with self.assertRaises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT OR REPLACE INTO review_log(id,recorded_at,lot_id,disposition,note,inputs_json,result_json) VALUES (?,?,?,?,?,?,?)",
                (1, *values),
            )
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM review_log").fetchone()[0], 1)
        self.assertEqual(
            connection.execute(
                "SELECT status,qualified_secondary_count FROM review_outcomes"
            ).fetchone(),
            ("REVIEW_NO_COMPS", 0),
        )
        # Ordinary append must still work after a rejected replacement.
        connection.execute(statement, values)
        self.assertEqual(
            connection.execute("SELECT id FROM review_log ORDER BY id").fetchall(), [(1,), (2,)]
        )
        with self.assertRaises(sqlite3.IntegrityError):
            connection.execute(statement, (*values[:3], "short", *values[4:]))
        with self.assertRaises(sqlite3.IntegrityError):
            connection.execute(statement, (*values[:4], "not-json", values[5]))


class PerishableFloorTests(unittest.TestCase):
    """Floors step down as an unsold ticket approaches zero value at game start."""

    def setUp(self):
        self.event = {"event_id": "game-1", "start_time": "2026-11-25T02:00:00Z"}
        # Cost C$60, 10% deductions, 10% margin: margin floor C$75, break-even C$66.67.
        self.lot = {
            "lot_id": "practice-1",
            "event_id": "game-1",
            "section": "112",
            "row": "8",
            "quantity": 2,
            "unit_cost_cents": 6000,
            "asking_price_cents": 7000,
            "seller_fee_bps": 1000,
            "floor_margin_bps": 1000,
            "currency": "CAD",
            "acquired_at": "2026-11-01T12:00:00Z",
        }

    def review(self, as_of, price_cents, **lot_changes):
        quote = {
            "quote_id": "q1",
            "event_id": "game-1",
            "section": "112",
            "row": "8",
            "quantity": 2,
            "price_cents": price_cents,
            "channel": "secondary",
            "currency": "CAD",
            "fee_basis": "all_in",
            "comparable": True,
            "observed_at": as_of,
        }
        return review_lot({**self.lot, **lot_changes}, [quote], self.event, as_of)

    def test_tier_boundaries_are_exclusive_of_threshold(self):
        self.assertEqual(floor_tier(72.01).name, "standard")
        self.assertEqual(floor_tier(72).name, "break_even")
        self.assertEqual(floor_tier(24.01).name, "break_even")
        self.assertEqual(floor_tier(24).name, "salvage")
        self.assertEqual(floor_tier(0.5).name, "salvage")

    def test_floor_steps_down_with_time(self):
        # 100 hours, 48 hours and 6 hours before a 02:00 UTC start.
        cases = [
            ("2026-11-20T22:00:00Z", "standard", 7500),
            ("2026-11-23T02:00:00Z", "break_even", 6667),
            ("2026-11-24T20:00:00Z", "salvage", 1),
        ]
        for as_of, tier, floor in cases:
            with self.subTest(tier=tier):
                result = self.review(as_of, 6500)
                self.assertEqual(result["floor_tier"], tier)
                self.assertEqual(result["floor_price_cents"], floor)
                self.assertEqual(result["margin_floor_cents"], 7500)
                self.assertEqual(result["break_even_cents"], 6667)

    def test_break_even_floor_in_money_terms(self):
        result = self.review("2026-11-23T02:00:00Z", 6500)
        floor = result["floor_price_cents"]
        self.assertGreaterEqual(floor * 9000, 6000 * 10000)  # proceeds cover cost
        self.assertLess((floor - 1) * 9000, 6000 * 10000)  # one cent less does not

    def test_same_weak_market_escalates_early_and_lowers_late(self):
        # Market median C$65 sits below break-even (C$66.67).
        early = self.review("2026-11-20T22:00:00Z", 6500)
        self.assertEqual(early["status"], "MANUAL_REVIEW")
        self.assertIsNone(early["suggested_price_cents"])
        middle = self.review("2026-11-23T02:00:00Z", 6500)
        self.assertEqual(middle["status"], "MANUAL_REVIEW")
        late = self.review("2026-11-24T20:00:00Z", 6500)
        self.assertEqual(late["status"], "PRICE_CHANGE")
        self.assertEqual(late["suggested_price_cents"], 6400)  # C$65 median less C$1
        self.assertTrue(late["below_cost"])
        self.assertTrue(any("loss mitigation" in w for w in late["warnings"]))

    def test_break_even_tier_waives_margin_but_not_cost(self):
        result = self.review("2026-11-23T02:00:00Z", 7000)
        self.assertEqual(result["status"], "PRICE_CHANGE")
        self.assertEqual(result["suggested_price_cents"], 6900)  # below C$75 margin floor
        self.assertFalse(result["below_cost"])  # still above C$66.67 break-even

    def test_salvage_widens_decrease_limit_to_35_percent(self):
        result = self.review("2026-11-24T20:00:00Z", 3000)
        self.assertEqual(result["lower_change_bound_cents"], 4550)  # 7000 * .65
        self.assertEqual(result["suggested_price_cents"], 4550)
        standard = self.review("2026-11-20T22:00:00Z", 8000, unit_cost_cents=0)
        self.assertEqual(standard["lower_change_bound_cents"], 5950)  # 7000 * .85

    def test_salvage_requires_quotes_under_six_hours_old(self):
        as_of = "2026-11-24T20:00:00Z"
        self.assertEqual(self.review(as_of, 6500)["max_quote_age_hours"], 6)
        quote = {
            "quote_id": "q1",
            "event_id": "game-1",
            "section": "112",
            "row": "8",
            "quantity": 2,
            "price_cents": 6500,
            "channel": "secondary",
            "currency": "CAD",
            "fee_basis": "all_in",
            "comparable": True,
            "observed_at": "2026-11-24T13:59:59Z",
        }
        result = review_lot(self.lot, [quote], self.event, as_of)
        self.assertIn("stale_observation", result["excluded_quotes"][0]["reasons"])
        quote["observed_at"] = "2026-11-24T14:00:00Z"
        self.assertEqual(
            review_lot(self.lot, [quote], self.event, as_of)["qualified_secondary_count"], 1
        )

    def test_marketplace_minimum_is_respected_as_salvage_floor(self):
        result = self.review("2026-11-24T20:00:00Z", 6500, salvage_floor_cents=6600)
        self.assertEqual(result["floor_price_cents"], 6600)
        self.assertEqual(result["status"], "MANUAL_REVIEW")


class ExpectedProceedsTests(unittest.TestCase):
    def test_proceeds_ignore_sunk_cost(self):
        # .75 * 2 * C$51.50 * .9 = C$69.53 recovered, regardless of what was paid.
        self.assertEqual(expected_proceeds_cents(2, 5150, 1000, "0.75"), 6953)

    def test_profit_is_proceeds_less_cost_rounded_once(self):
        # Each function rounds its own exact value once, so they can differ by a
        # cent on half-cent results: .75 * 92.70 = 69.525 -> 69.53, but
        # 69.525 - 72 = -2.475 -> -2.48 (half away from zero), not -2.47.
        self.assertEqual(expected_proceeds_cents(2, 5150, 1000, "0.75"), 6953)
        self.assertEqual(expected_profit_cents(2, 3600, 5150, 1000, "0.75"), -248)
        for p in ["0", "0.5", "1"]:
            with self.subTest(p=p):
                self.assertEqual(
                    expected_profit_cents(2, 3600, 5150, 1000, p),
                    expected_proceeds_cents(2, 5150, 1000, p) - 7200,
                )

    def test_break_even_probability(self):
        self.assertEqual(break_even_probability(2, 3600, 5150, 1000), "0.7767")
        self.assertEqual(break_even_probability(2, 0, 5150, 1000), "0.0000")
        # C$42 cost at a C$35 price can't break even even if both sell.
        self.assertEqual(break_even_probability(2, 4200, 3500, 1000), "1.3333")
        self.assertIsNone(break_even_probability(2, 4200, 0, 1000))

    def test_proceeds_validate_probability(self):
        for probability in [-0.1, 1.1, "NaN", True]:
            with self.subTest(probability=probability), self.assertRaises(ValueError):
                expected_proceeds_cents(2, 5000, 1000, probability)


if __name__ == "__main__":
    unittest.main()
