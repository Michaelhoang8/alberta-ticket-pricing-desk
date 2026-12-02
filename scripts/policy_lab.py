"""Policy lab: buy-side break-even and a simulation of repricing policies.

    python scripts/policy_lab.py        # writes reports/policy-lab.json and docs/policy-lab-*.png

Everything here is ASSUMPTION-DRIVEN. Buyer demand, market movement and seller fees
are invented, stated below, and varied. The purpose is to compare policies under the
same conditions and see which assumptions matter, not to predict real sales.

The simulator calls the same ``review_lot`` the workbench uses, so a result describes
the shipped policy, not a reimplementation of it.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ticketdesk import engine  # noqa: E402

# ---------------------------------------------------------------- assumptions
SEED = 20261203
RUNS = 2000
QUANTITY = 2
COST = 4200  # cents per ticket, as in the practice salvage case
START_ASK = 4800
SELLER_FEE_BPS = 1000
MARGIN_BPS = 500
HOURS = 14 * 24  # listed two weeks before the game
REVIEW_EVERY = 6  # hours between pricing reviews
# Buyer demand: hourly hazard c * exp(-t / TAU), t = hours left. Calibrated so a lot
# priced at the market sells by game start 75% of the time; ~64% of demand is in the
# final 72 hours (late-buying is typical for regular-season games).
TAU = 72.0
C = -math.log(0.25) / (TAU * (1 - math.exp(-HOURS / TAU)))
PRICE_SENSITIVITY = 12.0  # acceptance halves at roughly 10% above market
MARKET_NOISE = 0.08  # day-to-day market wobble (mean-reverting), as a fraction
MARKETS = {"strong": 5200, "soft": 4500, "weak": 3600}  # typical all-in resale level
# A strong market that dips 28% for two days (9 to 7 days out) and then recovers:
# e.g. a losing streak or a flood of season-ticket-holder listings that clears.
DIP = {"level": 5200, "factor": 0.72, "from_hours": 216, "to_hours": 168}


def acceptance(price, market):
    """Relative buyer interest: 1 at the market price, lower above it, higher below."""
    return 2.0 / (1.0 + np.exp(PRICE_SENSITIVITY * (price / market - 1.0)))


def market_paths(level, rng, dip=None):
    """Mean-reverting hourly market with ``MARKET_NOISE`` spread around ``level``."""
    x = np.zeros((RUNS, HOURS + 1))
    hours_left = HOURS - np.arange(HOURS + 1)
    scale = np.ones(HOURS + 1)
    if dip:
        scale[(hours_left <= dip["from_hours"]) & (hours_left > dip["to_hours"])] = dip["factor"]
    phi = math.exp(-1 / 24)  # disturbances fade over about a day
    shock = MARKET_NOISE * math.sqrt(1 - phi**2)
    for h in range(1, HOURS + 1):
        x[:, h] = phi * x[:, h - 1] + shock * rng.standard_normal(RUNS)
    return level * scale * np.exp(x)


@contextmanager
def tiers(break_even_hours, salvage_hours):
    """Temporarily change the engine's floor cutoffs (sensitivity runs only)."""
    original = engine.FLOOR_TIERS
    standard, middle, salvage = original
    engine.FLOOR_TIERS = (
        engine.FloorTier(
            "standard",
            break_even_hours,
            "margin",
            standard.max_decrease_bps,
            standard.max_quote_age_hours,
        ),
        engine.FloorTier(
            "break_even",
            salvage_hours,
            "break_even",
            middle.max_decrease_bps,
            middle.max_quote_age_hours,
        ),
        salvage,
    )
    try:
        yield
    finally:
        engine.FLOOR_TIERS = original


def engine_review(ask, market_cents, hours_left, held_hours):
    """One review with the shipped engine; returns the full result."""
    start = datetime(2026, 12, 20, 2, tzinfo=timezone.utc)
    now = start - timedelta(hours=hours_left)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    lot = {
        "lot_id": "SIM",
        "event_id": "sim",
        "section": "205",
        "row": "12",
        "quantity": QUANTITY,
        "unit_cost_cents": COST,
        "asking_price_cents": ask,
        "seller_fee_bps": SELLER_FEE_BPS,
        "floor_margin_bps": MARGIN_BPS,
        "currency": "CAD",
        "acquired_at": (now - timedelta(hours=held_hours)).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    # Three comparable listings scattered around the market level.
    quotes = [
        {
            "quote_id": f"q{i}",
            "event_id": "sim",
            "section": "205",
            "row": "12",
            "quantity": 2,
            "price_cents": int(round(market_cents * f)),
            "channel": "secondary",
            "currency": "CAD",
            "fee_basis": "all_in",
            "comparable": True,
            "observed_at": stamp,
        }
        for i, f in enumerate((0.96, 1.0, 1.04))
    ]
    return engine.review_lot(
        lot, quotes, {"event_id": "sim", "start_time": start.strftime("%Y-%m-%dT%H:%M:%SZ")}, stamp
    )


def engine_policy(ask, market_cents, hours_left, held_hours):
    """The shipped policy (v2); escalations are treated as 'hold'."""
    return engine_review(ask, market_cents, hours_left, held_hours)["suggested_price_cents"] or ask


PERSISTENCE_HOURS = 48


def persistent_policy(ask, market_cents, hours_left, held_hours, recent_high):
    """Candidate v3: v2's floors, but a market that has stayed below the floor for
    PERSISTENCE_HOURS is treated as the real market rather than a dip. The lot then
    follows the market (median less C$1) within the same per-review change limit.
    """
    result = engine_review(ask, market_cents, hours_left, held_hours)
    if result["suggested_price_cents"] is not None:
        return result["suggested_price_cents"]
    # The engine skips the median when the floor is out of reach of one 15% rise; the
    # three simulated comparables (market x 0.96, 1.00, 1.04) have the market as median.
    median = result.get("secondary_median_cents") or int(round(market_cents))
    if recent_high < result["floor_price_cents"]:
        return max(result["lower_change_bound_cents"], median - 100)
    return ask


persistent_policy.uses_history = True


def naive_policy(ask, market_cents, hours_left, held_hours):
    """Match the market less C$1 every review: no floor, no change limit."""
    return max(1, int(round(market_cents)) - 100)


def hold_policy(ask, market_cents, hours_left, held_hours):
    return ask


def simulate(policy, markets, rng_u):
    """Return per-run (sold, price) arrays. Common random numbers across policies."""
    history = getattr(policy, "uses_history", False)
    asks = np.full(RUNS, START_ASK)
    sold_price = np.zeros(RUNS)
    open_ = np.ones(RUNS, dtype=bool)
    cache = {}
    for h in range(HOURS, 0, -1):
        step = HOURS - h
        if step % REVIEW_EVERY == 0:
            if history:
                # Highest market level seen over the persistence window (the desk's
                # own review history, so no look-ahead).
                high = markets[:, max(0, step - PERSISTENCE_HOURS) : step + 1].max(axis=1)
            for i in np.flatnonzero(open_):
                m = int(round(markets[i, step]))
                if history:
                    recent = int(round(high[i]))
                    key = (asks[i], m, h, recent)
                    if key not in cache:
                        cache[key] = policy(int(asks[i]), m, h, 14 * 24 + 24 * 10 + step, recent)
                else:
                    key = (asks[i], m, h)
                    if key not in cache:
                        cache[key] = policy(int(asks[i]), m, h, 14 * 24 + 24 * 10 + step)
                asks[i] = cache[key]
        hazard = C * math.exp(-h / TAU) * acceptance(asks, markets[:, step])
        sells = open_ & (rng_u[:, step] < 1 - np.exp(-hazard))
        sold_price[sells] = asks[sells]
        open_ &= ~sells
    return ~open_, sold_price


def metrics(sold, price):
    proceeds = np.where(sold, QUANTITY * price * (1 - SELLER_FEE_BPS / 10_000), 0.0)
    below = sold & (price * (1 - SELLER_FEE_BPS / 10_000) < COST)
    return {
        "expected_cash_recovered": round(float(proceeds.mean()) / 100, 2),
        "expected_profit": round(float(proceeds.mean() - QUANTITY * COST) / 100, 2),
        "sell_through": round(float(sold.mean()), 3),
        "average_sale_price": round(float(price[sold].mean()) / 100, 2) if sold.any() else None,
        "share_sold_below_cost": round(float(below.mean()), 3),
    }


def buy_side():
    """Is an advance Endzone Plus seat a buy, given the box office's own game-day price?

    While primary seats remain unsold, a resale buyer can always pay the box office
    instead, so the game-day box-office all-in price caps resale. The primary fee
    multiplies both cost and that cap, so it cancels out of the ratios below.
    """
    advance, game_day = 3200, 3900
    fee = SELLER_FEE_BPS / 10_000
    rows = []
    for primary_markup in (0.10, 0.20, 0.30):
        cost = advance * (1 + primary_markup)
        cap = game_day * (1 + primary_markup)
        rows.append(
            {
                "primary_markup": primary_markup,
                "all_in_cost": round(cost / 100, 2),
                "break_even_resale_all_in": round(cost / (1 - fee) / 100, 2),
                "box_office_game_day_all_in": round(cap / 100, 2),
                "profit_per_ticket_at_cap": round((cap * (1 - fee) - cost) / 100, 2),
                "return_on_cost_at_cap": round((cap * (1 - fee) - cost) / cost, 4),
                "break_even_sell_through_at_cap": round(cost / (cap * (1 - fee)), 4),
            }
        )
    return rows


def main():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    rng = np.random.default_rng(SEED)
    uniforms = rng.random((RUNS, HOURS + 1))
    policies = {
        "Hold at ask": hold_policy,
        "Fixed cost + margin floor (v1)": None,
        "Stepped floors (v2, shipped)": engine_policy,
        "v2 + 48 h persistence (v3 candidate)": persistent_policy,
        "Match market, no floor": naive_policy,
    }
    results = {}
    scenarios = {name: (level, None) for name, level in MARKETS.items()}
    scenarios["strong with a 2-day dip"] = (DIP["level"], DIP)
    for name, (level, dip) in scenarios.items():
        markets = market_paths(level, np.random.default_rng([SEED, level]), dip)
        results[name] = {}
        for label, policy in policies.items():
            if policy is None:  # v1: margin floor applies right up to game start
                with tiers(0, -1):
                    out = simulate(engine_policy, markets, uniforms)
            else:
                out = simulate(policy, markets, uniforms)
            results[name][label] = metrics(*out)

    # Sensitivity: where should the cutoffs be? Weak and soft markets only.
    grid = {"break_even_hours": [24, 48, 72, 96, 120], "salvage_hours": [6, 12, 24, 36, 48]}
    sensitivity = {}
    for name in ("soft", "weak"):
        markets = market_paths(MARKETS[name], np.random.default_rng([SEED, MARKETS[name]]))
        table = []
        for be in grid["break_even_hours"]:
            row = []
            for sv in grid["salvage_hours"]:
                if sv >= be:
                    row.append(None)
                    continue
                with tiers(be, sv):
                    row.append(
                        metrics(*simulate(engine_policy, markets, uniforms))[
                            "expected_cash_recovered"
                        ]
                    )
            table.append(row)
        sensitivity[name] = table

    report = {
        "assumptions": {
            "runs": RUNS,
            "seed": SEED,
            "quantity": QUANTITY,
            "cost_per_ticket": COST / 100,
            "starting_ask": START_ASK / 100,
            "seller_deductions": SELLER_FEE_BPS / 10_000,
            "minimum_margin": MARGIN_BPS / 10_000,
            "listed_hours_before_game": HOURS,
            "review_every_hours": REVIEW_EVERY,
            "demand": "hourly hazard c*exp(-t/72), sells by game start 75% of the time at market",
            "price_sensitivity": "interest halves at about 10% above market",
            "market_levels": {k: v / 100 for k, v in MARKETS.items()},
            "market_noise": MARKET_NOISE,
            "dip_scenario": DIP,
            "escalations": "treated as holding the current price",
            "v3_persistence_hours": PERSISTENCE_HOURS,
        },
        "policies": results,
        "cutoff_sensitivity": {"grid": grid, "expected_cash_recovered": sensitivity},
        "buy_side": buy_side(),
    }
    (ROOT / "reports/policy-lab.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )

    # Chart 1: expected cash recovered by policy and market.
    fig, ax = plt.subplots(figsize=(10.5, 4.6))
    labels = list(policies)
    colors = ["#9aa7a1", "#c79a3b", "#194a3e", "#2f6f8f", "#bd472d"]
    width = 0.16
    for j, label in enumerate(labels):
        values = [results[m][label]["expected_cash_recovered"] for m in scenarios]
        bars = ax.bar(
            np.arange(len(scenarios)) + (j - (len(labels) - 1) / 2) * width,
            values,
            width,
            label=label,
            color=colors[j],
        )
        ax.bar_label(bars, fmt="%.0f", fontsize=7, padding=2)
    ax.axhline(QUANTITY * COST / 100, color="#333", linestyle=":", linewidth=1)
    ax.text(-0.45, QUANTITY * COST / 100 + 1.5, "lot cost C$84", fontsize=8, ha="left")
    ax.set_xticks(
        np.arange(len(scenarios)),
        [f"{k}\n(~C${v[0] / 100:.0f})" for k, v in scenarios.items()],
        fontsize=8,
    )
    ax.set_ylabel("Expected cash recovered, C$ per 2-ticket lot")
    ax.set_title("Same lot, same buyers: what each repricing policy recovers (simulated)")
    ax.set_ylim(0, 95)
    ax.legend(fontsize=8, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.16), frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(ROOT / "docs/policy-lab-policies.png", dpi=130)

    # Chart 2: cutoff sensitivity heatmap for the weak market.
    table = np.array([[np.nan if v is None else v for v in row] for row in sensitivity["weak"]])
    fig, ax = plt.subplots(figsize=(6.4, 4.2))
    image = ax.imshow(table, cmap="Greens", aspect="auto")
    for (r, c), v in np.ndenumerate(table):
        if not np.isnan(v):
            ax.text(
                c,
                r,
                f"{v:.0f}",
                ha="center",
                va="center",
                fontsize=8,
                color="white" if v > np.nanmean(table) else "#163c35",
            )
    ax.set_xticks(range(len(grid["salvage_hours"])), grid["salvage_hours"])
    ax.set_yticks(range(len(grid["break_even_hours"])), grid["break_even_hours"])
    ax.set_xlabel("Salvage floor starts (hours before game)")
    ax.set_ylabel("Break-even floor starts (hours)")
    ax.set_title("Weak market: expected C$ recovered by cutoff choice (simulated)", fontsize=10)
    fig.colorbar(image, ax=ax, shrink=0.8)
    fig.tight_layout()
    fig.savefig(ROOT / "docs/policy-lab-cutoffs.png", dpi=130)
    print(json.dumps({"policies": results, "cutoffs": sensitivity}, indent=1))


if __name__ == "__main__":
    main()
