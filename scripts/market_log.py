"""Summarize and chart hand-recorded market observations against box-office prices.

    python scripts/market_log.py            # summary table + docs/market-log.png
    python scripts/market_log.py add --event cgy-20261219-colorado --source StubHub \
        --section 205 --row 10 --price 41 --currency USD --fx 1.39 --listings 337

Reads data/market-log/observations.csv. Each secondary observation is compared with
the published primary base price for that event on that Calgary date, so a reader can
see whether resale sits above or below the box office and how that changes into game day.
"""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ticketdesk.calendar import price_phase  # noqa: E402

LOG = ROOT / "data/market-log/observations.csv"
CHART = ROOT / "docs/market-log.png"
FIELDS = [
    "observed_at_local",
    "event_id",
    "channel",
    "source",
    "section",
    "row",
    "quantity",
    "all_in_cents",
    "base_cents",
    "listings_in_section",
    "notes",
]


def load(path=LOG):
    events = {
        e["event_id"]: e
        for e in __import__("json").loads(
            (ROOT / "data/processed/events.json").read_text(encoding="utf-8")
        )
    }
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != FIELDS:
            raise ValueError(f"Expected columns {FIELDS}, found {reader.fieldnames}")
        rows = []
        for line, row in enumerate(reader, 2):
            if not any((value or "").strip() for value in row.values()):
                continue
            try:
                observed = datetime.strptime(row["observed_at_local"].strip(), "%Y-%m-%d %H:%M")
                event = events[row["event_id"].strip()]
                if row["channel"] not in ("primary", "secondary"):
                    raise ValueError("channel must be primary or secondary")
                # A secondary row may leave the price blank to record that nothing was listed.
                if not row["all_in_cents"].strip() and row["channel"] == "secondary":
                    all_in = None
                else:
                    all_in = int(row["all_in_cents"])
                base = int(row["base_cents"]) if row["base_cents"].strip() else None
            except (KeyError, ValueError) as exc:
                raise ValueError(f"{path.name} line {line}: {exc}") from exc
            phase = price_phase(event["local_date"], observed.date().isoformat())
            rows.append(
                {
                    **row,
                    "observed": observed,
                    "all_in": all_in,
                    "base": base,
                    "box_office_base": phase["published_base_cents"],
                    "phase": phase["phase"],
                    "days_out": phase["days_to_event"],
                    "opponent": event["away_team"],
                    "game_date": event["local_date"],
                }
            )
    return rows


GST = 0.05  # Alberta charges GST only; the observed face value was exactly base x 1.05.


def primary_flat_fees(rows):
    """Observed per-ticket charges on top of base + GST (service fee + order-fee share), cents.

    The Nov 30 checkout showed C$6.00 service per ticket plus C$4.50 per order: flat amounts
    that do not scale with the base price, so later price steps are estimated as
    base x 1.05 + these fees rather than by applying one percentage markup.
    """
    fees = [
        r["all_in"] - r["base"] * (1 + GST)
        for r in rows
        if r["channel"] == "primary" and r["base"] and r["all_in"] is not None
    ]
    return sum(fees) / len(fees) if fees else None


def box_office_all_in(base_cents, flat_fees):
    """Estimated box-office price a buyer pays per ticket, cents."""
    return round(base_cents * (1 + GST) + flat_fees)


def primary_fee_rate(rows):
    """Observed checkout markup on the box-office base (fees and tax), if recorded."""
    rates = [r["all_in"] / r["base"] - 1 for r in rows if r["channel"] == "primary" and r["base"]]
    return sum(rates) / len(rates) if rates else None


def summary(rows):
    fee = primary_fee_rate(rows)
    flat = primary_flat_fees(rows)
    print(f"{len(rows)} observations")
    if fee is not None:
        print(f"Observed primary checkout markup (fees + tax): {fee:.1%}")
        steps = ", ".join(
            f"{name} C${box_office_all_in(base, flat) / 100:.2f}"
            for name, base in (("advance", 3200), ("game week", 3600), ("game day", 3900))
        )
        print(
            f"Flat fees C${flat / 100:.2f} per ticket on top of base + 5% GST; "
            f"estimated box-office all-in: {steps}"
        )
    for r in sorted(rows, key=lambda r: (r["event_id"], r["observed"])):
        if r["channel"] != "secondary":
            continue
        if r["all_in"] is None:
            print(
                f"{r['observed']:%b %d %H:%M}  {r['opponent']:<22} {r['days_out']:>3}d out  "
                f"sec {r['section']}: no resale listed on {r['source']}"
            )
            continue
        primary_all_in = (
            box_office_all_in(r["box_office_base"], flat)
            if flat is not None and r["box_office_base"]
            else None
        )
        gap = (
            f"{r['all_in'] / primary_all_in - 1:+.1%} vs box office all-in"
            if primary_all_in
            else "box-office fee not yet observed"
        )
        print(
            f"{r['observed']:%b %d %H:%M}  {r['opponent']:<22} {r['days_out']:>3}d out  "
            f"sec {r['section']:<4} C${r['all_in'] / 100:>6.2f}  "
            f"(box office base C${r['box_office_base'] / 100:.2f}, {gap})"
        )


def chart(rows):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    secondary = [r for r in rows if r["channel"] == "secondary" and r["all_in"] is not None]
    events = sorted({r["event_id"] for r in secondary})
    flat = primary_flat_fees(rows)
    fig, axes = plt.subplots(1, max(1, len(events)), figsize=(6 * max(1, len(events)), 4))
    axes = axes if len(events) > 1 else [axes]
    for ax, event_id in zip(axes, events):
        points = [r for r in secondary if r["event_id"] == event_id]
        ax.scatter(
            [r["days_out"] for r in points],
            [r["all_in"] / 100 for r in points],
            color="#194a3e",
            label="Resale listing (all-in)",
            zorder=3,
        )
        days = range(max(r["days_out"] for r in points) + 1, -1, -1)
        game_date = points[0]["game_date"]
        bases = []
        for d in days:
            from datetime import date, timedelta

            day = (date.fromisoformat(game_date) - timedelta(days=d)).isoformat()
            bases.append(price_phase(game_date, day)["published_base_cents"] / 100)
        ax.step(
            list(days), bases, where="post", color="#bd472d", label="Box office base (before fees)"
        )
        if flat is not None:
            ax.step(
                list(days),
                [box_office_all_in(b * 100, flat) / 100 for b in bases],
                where="post",
                color="#bd472d",
                linestyle="--",
                label=f"Box office all-in (base + GST + C${flat / 100:.2f} observed fees)",
            )
        from matplotlib.ticker import MaxNLocator

        ax.xaxis.set_major_locator(MaxNLocator(integer=True))
        ax.invert_xaxis()
        ax.set_xlabel("Days before game")
        ax.set_ylabel("C$ per ticket")
        ax.set_title(f"vs {points[0]['opponent']} · {game_date}")
        ax.legend(fontsize=8)
        ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(CHART, dpi=130)
    print(f"Chart: {CHART.relative_to(ROOT)}")


def _cents(dollars, name):
    from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

    try:
        value = Decimal(str(dollars))
    except InvalidOperation as exc:
        raise ValueError(f"{name} must be a number") from exc
    if not value.is_finite() or value <= 0 or value > 2000:
        raise ValueError(f"{name} must be between 0 and 2,000")
    return int((value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)), value


def add_observation(
    event_id,
    source,
    channel="secondary",
    section="",
    row="",
    quantity=2,
    price=None,
    currency="CAD",
    fx=None,
    base=None,
    listings=None,
    none_listed=False,
    note="",
    at=None,
    path=LOG,
):
    """Validate one hand-made market check and append it to the log.

    USD prices are converted at the rate you give and the original is kept in the
    note. The whole file is re-read through load() before the row is accepted, so a
    bad row never reaches the log.
    """
    import json
    import shutil
    import tempfile
    from decimal import Decimal, ROUND_HALF_UP
    from zoneinfo import ZoneInfo

    events = {
        e["event_id"]: e
        for e in json.loads((ROOT / "data/processed/events.json").read_text(encoding="utf-8"))
    }
    if event_id not in events:
        raise ValueError(f"Unknown event {event_id!r}; see data/processed/events.json")
    if channel not in ("primary", "secondary"):
        raise ValueError("channel must be primary or secondary")
    if not source.strip() or "," in source:
        raise ValueError("source must be a name such as StubHub, without commas")
    if not isinstance(quantity, int) or quantity < 1:
        raise ValueError("quantity must be a whole number of seats")
    local = ZoneInfo("America/Edmonton")
    when = at or datetime.now(local).strftime("%Y-%m-%d %H:%M")
    observed = datetime.strptime(when, "%Y-%m-%d %H:%M").replace(tzinfo=local)
    event = events[event_id]
    if event.get("start_utc"):
        start = datetime.fromisoformat(event["start_utc"].replace("Z", "+00:00"))
    else:  # Away games carry only a local date.
        start = datetime.fromisoformat(event["local_date"] + "T00:00").replace(tzinfo=local)
    if observed >= start:
        raise ValueError("observation is at or after the game's start")
    notes = [note.strip()] if note.strip() else []
    all_in = ""
    if none_listed:
        if channel != "secondary" or price is not None:
            raise ValueError("--none records an empty resale market: no price, secondary only")
    else:
        if price is None:
            raise ValueError("price is required unless --none")
        cents, original = _cents(price, "price")
        if currency == "USD":
            if fx is None:
                raise ValueError("a USD price needs --fx, the CAD per USD rate you used")
            rate = Decimal(str(fx))
            if not Decimal("1.0") < rate < Decimal("2.0"):
                raise ValueError("fx looks wrong; CAD per USD has been between 1 and 2")
            cents = int((original * rate * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            notes.append(f"US${original} converted at {rate} CAD/USD")
        elif currency != "CAD":
            raise ValueError("currency must be CAD or USD")
        all_in = str(cents)
    base_cents = ""
    if channel == "primary":
        if base is None:
            raise ValueError("a box-office check needs --base, the price before fees and tax")
        base_cents = str(_cents(base, "base")[0])
    row_out = {
        "observed_at_local": when,
        "event_id": event_id,
        "channel": channel,
        "source": source.strip(),
        "section": str(section).strip(),
        "row": str(row).strip(),
        "quantity": str(quantity),
        "all_in_cents": all_in,
        "base_cents": base_cents,
        "listings_in_section": "" if listings is None else str(int(listings)),
        "notes": "; ".join(notes),
    }
    path = Path(path)
    with path.open(encoding="utf-8-sig", newline="") as handle:
        existing = list(csv.DictReader(handle))
    key = ("observed_at_local", "event_id", "source", "section", "row")
    if any(all(r[k] == row_out[k] for k in key) for r in existing):
        raise ValueError("this check is already logged")
    with tempfile.TemporaryDirectory() as temporary:
        trial = Path(temporary) / path.name
        shutil.copyfile(path, trial)
        with trial.open("a", encoding="utf-8", newline="") as handle:
            csv.DictWriter(handle, fieldnames=FIELDS, lineterminator="\n").writerow(row_out)
        load(trial)  # Raises on any invalid row; the real log is untouched.
        shutil.copyfile(trial, path)
    return row_out


def main():
    import argparse

    if len(sys.argv) > 1 and sys.argv[1] == "add":
        parser = argparse.ArgumentParser(prog="market_log.py add", description="Log one check")
        parser.add_argument("--event", required=True)
        parser.add_argument("--source", required=True, help="StubHub, SeatGeek, Ticketmaster…")
        parser.add_argument("--channel", default="secondary", choices=["primary", "secondary"])
        parser.add_argument("--section", default="")
        parser.add_argument("--row", default="")
        parser.add_argument("--quantity", type=int, default=2)
        parser.add_argument("--price", help="all-in price per ticket as shown")
        parser.add_argument("--currency", default="CAD", choices=["CAD", "USD"])
        parser.add_argument("--fx", help="CAD per USD, required for USD prices")
        parser.add_argument("--base", help="box office only: price before fees and tax")
        parser.add_argument("--listings", type=int)
        parser.add_argument("--none", action="store_true", help="no resale listed")
        parser.add_argument("--note", default="")
        parser.add_argument("--at", help="Calgary time YYYY-MM-DD HH:MM; default now")
        args = parser.parse_args(sys.argv[2:])
        try:
            row = add_observation(
                args.event,
                args.source,
                args.channel,
                args.section,
                args.row,
                args.quantity,
                args.price,
                args.currency,
                args.fx,
                args.base,
                args.listings,
                args.none,
                args.note,
                args.at,
            )
        except ValueError as exc:
            raise SystemExit(f"Not logged: {exc}")
        print("Logged:", ", ".join(f"{k}={v}" for k, v in row.items() if v))
        return
    rows = load()
    if not rows:
        print(
            "No observations yet. Add rows to data/market-log/observations.csv "
            "(see data/market-log/README.md)."
        )
        return
    summary(rows)
    if any(r["channel"] == "secondary" and r["all_in"] is not None for r in rows):
        chart(rows)


if __name__ == "__main__":
    main()
