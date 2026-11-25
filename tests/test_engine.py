"""Decision-policy boundary checks with independently worked monetary answers."""

from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
import unittest

from ticketdesk.engine import expected_profit_cents, review_lot


class PricingPolicyTests(unittest.TestCase):
    def setUp(self):
        self.as_of = "2026-11-20T12:00:00Z"
        self.event = {"event_id": "game-1", "start_time": "2026-11-25T02:00:00Z"}
        self.lot = {
            "lot_id": "practice-1", "event_id": "game-1", "section": "112", "row": "8",
            "quantity": 2, "unit_cost_cents": 6000, "asking_price_cents": 10000,
            "seller_fee_bps": 1000, "floor_margin_bps": 1000, "currency": "CAD",
            "acquired_at": "2026-11-01T12:00:00Z",
        }
        self.quote = {
            "quote_id": "quote-1", "event_id": "game-1", "section": "112", "row": "8",
            "quantity": 2, "price_cents": 10000, "channel": "secondary", "currency": "CAD",
            "fee_basis": "all_in", "comparable": True, "observed_at": "2026-11-20T11:00:00Z",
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
        result = self.review([self.quote, {**self.quote, "quote_id": "quote-2", "price_cents": 10001}])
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
            {"quantity": 0}, {"quantity": True}, {"unit_cost_cents": -1},
            {"asking_price_cents": 0}, {"seller_fee_bps": 10000},
            {"seller_fee_bps": 6000, "floor_margin_bps": 4000},
            {"currency": "USD"}, {"lot_id": ""}, {"section": " 112"},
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
        values = ('2026-11-20T12:00:00Z','l1','hold','Example review only','{}',json.dumps({'status':'REVIEW_NO_COMPS','qualified_secondary_count':0}))
        statement = 'INSERT INTO review_log(recorded_at,lot_id,disposition,note,inputs_json,result_json) VALUES (?,?,?,?,?,?)'
        connection.execute(statement, values)
        for sql in ["UPDATE review_log SET note='Changed note' WHERE id=1", "DELETE FROM review_log WHERE id=1"]:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(sql)
        with self.assertRaises(sqlite3.IntegrityError):
            connection.execute(
                'INSERT OR REPLACE INTO review_log(id,recorded_at,lot_id,disposition,note,inputs_json,result_json) VALUES (?,?,?,?,?,?,?)',
                (1, *values),
            )
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM review_log").fetchone()[0], 1)
        self.assertEqual(connection.execute("SELECT status,qualified_secondary_count FROM review_outcomes").fetchone(), ('REVIEW_NO_COMPS',0))
        # Ordinary append must still work after a rejected replacement.
        connection.execute(statement, values)
        self.assertEqual(connection.execute("SELECT id FROM review_log ORDER BY id").fetchall(), [(1,), (2,)])
        with self.assertRaises(sqlite3.IntegrityError):
            connection.execute(statement, (*values[:3], 'short', *values[4:]))
        with self.assertRaises(sqlite3.IntegrityError):
            connection.execute(statement, (*values[:4], 'not-json', values[5]))


if __name__ == "__main__":
    unittest.main()
