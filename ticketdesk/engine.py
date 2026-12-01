"""Conservative, deterministic ticket-price review; this never places a trade.

All prices are CAD cents per ticket on a buyer all-in basis. ``seller_fee_bps``
is an explicit assumption for *all* deductions between that basis and seller
proceeds, not a claim about a marketplace's actual fee schedule. Minimum
contribution margin is (proceeds - acquisition cost) / buyer all-in price.

Tickets are perishable: an unsold seat is worth nothing once the event starts,
and the acquisition cost is already spent whether or not the lot sells. The
price floor therefore steps down as the event approaches (see ``FLOOR_TIERS``):

* more than 72 hours out, the floor protects cost *and* the minimum margin;
* from 72 to 24 hours out, the margin is waived and the floor is break-even;
* inside the final 24 hours, the floor is a salvage minimum, because any
  sale recovers more than an unsold ticket.

A below-cost suggestion is always labeled ``below_cost`` so it is reviewed as
loss mitigation, never mistaken for a routine reprice.

Only fresh, explicitly comparable secondary quotes set the price reference.
Primary quotes are retained as context. This rule policy does not estimate
elasticity, sale probability, demand, realized profit or causal revenue uplift.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from hashlib import sha256
import json
from typing import Any

METHOD = "policy-v2"
BPS = 10_000
MAX_INCREASE_BPS = 1_500
UNDERCUT_CENTS = 100
DEFAULT_SALVAGE_FLOOR_CENTS = 1


@dataclass(frozen=True)
class FloorTier:
    """Pricing constraints that apply while at least ``min_hours`` remain."""

    name: str
    min_hours: float
    floor_basis: str  # "margin", "break_even" or "salvage"
    max_decrease_bps: int
    max_quote_age_hours: int


# Ordered from furthest to nearest. The first tier whose threshold is met wins.
FLOOR_TIERS = (
    FloorTier("standard", 72, "margin", 1_500, 24),
    FloorTier("break_even", 24, "break_even", 1_500, 24),
    FloorTier("salvage", 0, "salvage", 3_500, 6),
)


def floor_tier(hours_to_event: float) -> FloorTier:
    """Return the constraint tier for an event that has not started."""
    for tier in FLOOR_TIERS:
        if hours_to_event > tier.min_hours:
            return tier
    return FLOOR_TIERS[-1]


def _integer(value: Any, name: str, minimum: int = 0, maximum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if value < minimum or (maximum is not None and value > maximum):
        raise ValueError(f"{name} is outside its permitted range")
    return value


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonempty string")
    if value != value.strip():
        raise ValueError(f"{name} must not have surrounding whitespace")
    return value


def _timestamp(value: Any, name: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be an ISO 8601 UTC timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"{name} must be an ISO 8601 UTC timestamp") from error
    if parsed.tzinfo is None or parsed.utcoffset().total_seconds() != 0:
        raise ValueError(f"{name} must explicitly use UTC (Z or +00:00)")
    return parsed.astimezone(timezone.utc)


def _ceil_ratio(numerator: int, denominator: int) -> int:
    return (numerator + denominator - 1) // denominator


def _quote_rejections(quote: dict, lot: dict, as_of: datetime, max_age_seconds: int) -> list[str]:
    errors: list[str] = []
    for field in ("quote_id", "event_id", "section", "row"):
        try:
            _text(quote.get(field), field)
        except ValueError:
            errors.append(f"invalid_{field}")
    for field in ("event_id", "section", "row"):
        if quote.get(field) != lot[field]:
            errors.append(f"different_{field}")
    if quote.get("comparable") is not True:
        errors.append("comparability_not_confirmed")
    if quote.get("currency") != "CAD":
        errors.append("different_or_missing_currency")
    if quote.get("fee_basis") != "all_in":
        errors.append("all_in_fee_basis_not_confirmed")
    if quote.get("channel") not in ("primary", "secondary"):
        errors.append("unknown_channel")
    try:
        if _integer(quote.get("quantity"), "quantity", 1) < lot["quantity"]:
            errors.append("insufficient_contiguous_quantity")
    except ValueError:
        errors.append("invalid_quantity")
    try:
        _integer(quote.get("price_cents"), "price_cents", 1)
    except ValueError:
        errors.append("invalid_price_cents")
    try:
        observed = _timestamp(quote.get("observed_at"), "observed_at")
        age = (as_of - observed).total_seconds()
        if age < 0:
            errors.append("future_observation")
        elif age > max_age_seconds:
            errors.append("stale_observation")
    except ValueError:
        errors.append("invalid_observed_at")
    return errors


def _median_cents(prices: list[int]) -> Decimal:
    ordered = sorted(prices)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return Decimal(ordered[middle])
    return (Decimal(ordered[middle - 1]) + ordered[middle]) / 2


def review_lot(lot: dict, quotes: list[dict], event: dict, as_of: str) -> dict:
    """Return an auditable suggestion; inputs are never mutated.

    Required lot fields: lot_id, event_id, section, row, quantity,
    unit_cost_cents, asking_price_cents, seller_fee_bps, floor_margin_bps,
    currency='CAD', acquired_at. Optional: salvage_floor_cents (for example a
    marketplace minimum; default 1 cent). Event: event_id and start_time (UTC).
    Quotes: quote_id, event_id, section, row, quantity, price_cents,
    currency='CAD', channel, fee_basis='all_in', comparable=True, observed_at.

    The current ask is an all-in buyer price. Floors are rounded *up*, the
    maximum increase is rounded *down*, and the maximum decrease is rounded
    *up*. A price is never suggested outside either bound. The benchmark is
    the median qualified secondary all-in quote minus CAD 1. Duplicate quote
    IDs are all excluded to avoid silently overweighting one. Missing or
    invalid lot/event fields raise ValueError; bad quotes are excluded with
    reasons so a single observation cannot break the review.
    """
    if not isinstance(lot, dict) or not isinstance(event, dict):
        raise ValueError("lot and event must be dictionaries")
    if not isinstance(quotes, list) or any(not isinstance(q, dict) for q in quotes):
        raise ValueError("quotes must be a list of dictionaries")
    for field in ("lot_id", "event_id", "section", "row"):
        _text(lot.get(field), field)
    if event.get("event_id") != lot["event_id"]:
        raise ValueError("lot event_id must match event event_id")
    if lot.get("currency") != "CAD":
        raise ValueError("lot currency must be CAD; no implicit FX conversion")
    quantity = _integer(lot.get("quantity"), "quantity", 1)
    cost = _integer(lot.get("unit_cost_cents"), "unit_cost_cents", 0)
    current = _integer(lot.get("asking_price_cents"), "asking_price_cents", 1)
    fees = _integer(lot.get("seller_fee_bps"), "seller_fee_bps", 0, BPS - 1)
    margin = _integer(lot.get("floor_margin_bps"), "floor_margin_bps", 0, BPS - 1)
    salvage = _integer(
        lot.get("salvage_floor_cents", DEFAULT_SALVAGE_FLOOR_CENTS), "salvage_floor_cents", 1
    )
    if fees + margin >= BPS:
        raise ValueError("seller fees plus minimum contribution margin must be below 100%")
    now = _timestamp(as_of, "as_of")
    starts = _timestamp(event.get("start_time"), "start_time")
    acquired = _timestamp(lot.get("acquired_at"), "acquired_at")
    if acquired > now:
        raise ValueError("acquired_at cannot be after as_of")

    hours_to_event = (starts - now).total_seconds() / 3_600
    days_to_event = round(hours_to_event / 24, 4)
    unsold_days = (now - acquired).days
    tier = floor_tier(hours_to_event)

    # Lowest all-in price whose proceeds cover cost (+ margin, where required).
    margin_floor = max(1, _ceil_ratio(cost * BPS, BPS - fees - margin))
    break_even = max(1, _ceil_ratio(cost * BPS, BPS - fees))
    floor = {"margin": margin_floor, "break_even": break_even, "salvage": salvage}[tier.floor_basis]
    lower = max(1, _ceil_ratio(current * (BPS - tier.max_decrease_bps), BPS))
    upper = current * (BPS + MAX_INCREASE_BPS) // BPS

    counts = Counter(q.get("quote_id") for q in quotes if isinstance(q.get("quote_id"), str))
    included: list[dict] = []
    excluded: list[dict] = []
    for position, quote in enumerate(quotes):
        reasons = _quote_rejections(quote, lot, now, tier.max_quote_age_hours * 3_600)
        if isinstance(quote.get("quote_id"), str) and counts[quote["quote_id"]] > 1:
            reasons.append("duplicate_quote_id")
        if reasons:
            excluded.append(
                {"quote_id": quote.get("quote_id"), "input_index": position, "reasons": reasons}
            )
        else:
            included.append(quote)
    secondary = [quote for quote in included if quote["channel"] == "secondary"]
    primary = [quote for quote in included if quote["channel"] == "primary"]

    warnings: list[str] = []
    if 0 < days_to_event < 7:
        warnings.append("Event is less than seven days away.")
    if unsold_days >= 14:
        warnings.append("Lot has been held unsold for at least fourteen days.")
    if fees == 0:
        warnings.append("Selling deductions are assumed to be zero; verify before using a price.")
    if len(secondary) == 1:
        warnings.append("Only one qualified secondary observation is available.")
    if excluded:
        warnings.append(f"{len(excluded)} quote(s) excluded from comparison.")

    risk_points = (3 if 0 < days_to_event < 7 else 0) + (2 if unsold_days >= 14 else 0)
    risk_points += 2 if current < margin_floor else 0
    risk_points += 1 if not secondary else 0
    priority = "HIGH" if risk_points >= 4 else "MEDIUM" if risk_points >= 2 else "LOW"

    canonical = json.dumps(
        {"lot": lot, "quotes": quotes, "event": event, "as_of": as_of, "method": METHOD},
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    result = {
        "lot_id": lot["lot_id"],
        "event_id": lot["event_id"],
        "as_of": as_of,
        "currency": "CAD",
        "method": METHOD,
        "input_hash": sha256(canonical.encode()).hexdigest(),
        "quantity": quantity,
        "current_price_cents": current,
        "floor_tier": tier.name,
        "floor_price_cents": floor,
        "margin_floor_cents": margin_floor,
        "break_even_cents": break_even,
        "lower_change_bound_cents": lower,
        "upper_change_bound_cents": upper,
        "max_quote_age_hours": tier.max_quote_age_hours,
        "suggested_price_cents": None,
        "price_delta_cents": None,
        "below_cost": None,
        "secondary_median_cents": None,
        "primary_low_cents": min((q["price_cents"] for q in primary), default=None),
        "hours_to_event": round(hours_to_event, 2),
        "days_to_event": days_to_event,
        "unsold_days": unsold_days,
        "risk": priority,
        "priority": priority,
        "priority_score": risk_points,
        "included_quote_ids": [q["quote_id"] for q in included],
        "excluded_quotes": excluded,
        "qualified_quote_count": len(included),
        "qualified_secondary_count": len(secondary),
        "reasons": [],
        "warnings": warnings,
        "requires_human_review": True,
    }

    def finish(status: str, action: str, reasons: list[str]) -> dict:
        result.update(status=status, recommendation=action, action=action, reasons=reasons)
        return result

    if starts <= now:
        result.update(priority="CLOSED", risk="CLOSED", priority_score=0, floor_tier="closed")
        return finish(
            "EVENT_CLOSED", "DO_NOT_PRICE", ["Event has started; pricing suggestions are disabled."]
        )
    if floor > upper:
        return finish(
            "MANUAL_REVIEW",
            "REVIEW_FLOOR",
            [
                "The price floor exceeds the maximum permitted 15% increase.",
                "Review acquisition assumptions or approve a separate exception; "
                "no compliant price exists.",
            ],
        )
    if not secondary:
        return finish(
            "REVIEW_NO_COMPS",
            "COLLECT_COMPARABLES",
            [
                "No fresh, comparable, all-in secondary quote is available.",
                "Primary prices alone do not establish a secondary-market clearing price.",
            ],
        )

    median = _median_cents([q["price_cents"] for q in secondary])
    result["secondary_median_cents"] = int(median.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if median < floor:
        if tier.floor_basis == "margin":
            detail = (
                "The event is more than 72 hours away, so the policy does not discount "
                "below cost plus margin yet; it relaxes to break-even inside 72 hours."
            )
        else:
            detail = "A discount below this floor requires an explicit exception."
        return finish(
            "MANUAL_REVIEW",
            "REVIEW_FLOOR",
            [f"The secondary quote median is below the {tier.name} floor.", detail],
        )

    target = max(1, int((median - UNDERCUT_CENTS).quantize(Decimal("1"), rounding=ROUND_HALF_UP)))
    proposed = min(upper, max(floor, lower, target))
    result["suggested_price_cents"] = proposed
    result["price_delta_cents"] = proposed - current
    result["below_cost"] = proposed < break_even

    reasons = ["Reference is the median qualified secondary all-in quote less CAD 1.00."]
    if proposed != target:
        reasons.append("Suggestion is constrained by the price floor or the change limit.")
    if tier.floor_basis == "break_even":
        reasons.append(
            "Inside 72 hours: the margin requirement is waived; the floor is break-even."
        )
    elif tier.floor_basis == "salvage":
        reasons.append(
            "Inside 24 hours: unsold tickets expire worthless, so the floor is a salvage "
            "minimum and the decrease limit widens to 35%."
        )
    if result["below_cost"]:
        warnings.append(
            "Suggested price recovers less than acquisition cost after fees. This is loss "
            "mitigation on perishable inventory; the cost is already spent either way."
        )
    reasons.append(
        "Listing prices are offers, not completed sales or evidence of sale probability."
    )
    if proposed == current:
        return finish("HOLD", "HOLD", reasons)
    return finish("PRICE_CHANGE", "RAISE" if proposed > current else "LOWER", reasons)


def _probability(value: Any) -> Decimal:
    if isinstance(value, bool):
        raise ValueError("sale_probability must be a finite decimal between 0 and 1")
    try:
        probability = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError("sale_probability must be a finite decimal between 0 and 1") from None
    if not probability.is_finite() or not 0 <= probability <= 1:
        raise ValueError("sale_probability must be a finite decimal between 0 and 1")
    return probability


def _expected_proceeds(
    quantity: int, price_cents: int, seller_fee_bps: int, probability: Decimal
) -> Decimal:
    return probability * Decimal(quantity * price_cents) * Decimal(BPS - seller_fee_bps) / BPS


def expected_proceeds_cents(
    quantity: int, price_cents: int, seller_fee_bps: int, sale_probability: Any
) -> int:
    """Expected cash recovered from a lot already held: the repricing objective.

    Acquisition cost is sunk once the lot is owned, so it is identical under
    every candidate price and cannot change which price is better. Compare
    candidate prices on this number, each with its own sale-probability
    assumption. Unsold tickets are worth zero.
    """
    quantity = _integer(quantity, "quantity", 1)
    price_cents = _integer(price_cents, "price_cents", 0)
    seller_fee_bps = _integer(seller_fee_bps, "seller_fee_bps", 0, BPS - 1)
    expected = _expected_proceeds(
        quantity, price_cents, seller_fee_bps, _probability(sale_probability)
    )
    return int(expected.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def expected_profit_cents(
    quantity: int, cost_cents: int, price_cents: int, seller_fee_bps: int, sale_probability: Any
) -> int:
    """Whole-lot scenario EV with explicit probability and zero unsold salvage.

    This answers the *buying* question (is the lot worth acquiring?), so
    acquisition cost is included and paid in both outcomes. For repricing a
    lot already held, use ``expected_proceeds_cents``. A probability is an
    assumption supplied by the caller, never inferred from public listings.
    Fees are deducted only on a sale. ROUND_HALF_UP is applied to the final
    lot-level expected value, which can be negative.
    """
    quantity = _integer(quantity, "quantity", 1)
    cost_cents = _integer(cost_cents, "cost_cents", 0)
    price_cents = _integer(price_cents, "price_cents", 0)
    seller_fee_bps = _integer(seller_fee_bps, "seller_fee_bps", 0, BPS - 1)
    proceeds = _expected_proceeds(
        quantity, price_cents, seller_fee_bps, _probability(sale_probability)
    )
    expected = proceeds - quantity * cost_cents
    return int(expected.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def break_even_probability(
    quantity: int, cost_cents: int, price_cents: int, seller_fee_bps: int
) -> str | None:
    """Whole-lot sale probability at which expected profit is zero, as a 4-dp string.

    Values above 1 mean the lot loses money even if every ticket sells. None means
    a sale would recover nothing (zero price or 100% deductions).
    """
    quantity = _integer(quantity, "quantity", 1)
    cost_cents = _integer(cost_cents, "cost_cents", 0)
    price_cents = _integer(price_cents, "price_cents", 0)
    seller_fee_bps = _integer(seller_fee_bps, "seller_fee_bps", 0, BPS - 1)
    proceeds = Decimal(quantity * price_cents) * Decimal(BPS - seller_fee_bps) / BPS
    if proceeds == 0:
        return None
    ratio = Decimal(quantity * cost_cents) / proceeds
    return str(ratio.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))
