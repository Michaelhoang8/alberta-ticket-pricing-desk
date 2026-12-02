"""Offline reproducible review pack built from attributed source facts."""

import csv
import hashlib
import json
from pathlib import Path
import sqlite3
from .calendar import price_phase

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_DATE = "2026-11-25"


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def records(value, key):
    return value if isinstance(value, list) else value.get(key, [])


SEAT_PRICE_FIELDS = [
    "observed_at_local",
    "event_id",
    "channel",
    "source",
    "ticket_type",
    "section",
    "band",
    "rows",
    "price_cents",
    "price_basis",
]


def seat_prices(path=ROOT / "data/market-log/seat-prices.csv"):
    """Hand-recorded prices by section, read from one view of each public event page.

    band: "front" = rows below the Endzone Plus line (row 9), "back" = row 9 and above,
    "all" = the whole section at one price (or no row detail seen).
    """
    path = Path(path)
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != SEAT_PRICE_FIELDS:
            raise ValueError(f"Expected columns {SEAT_PRICE_FIELDS}, found {reader.fieldnames}")
        rows = []
        for line, row in enumerate(reader, 2):
            if row["channel"] not in ("primary", "secondary"):
                raise ValueError(f"{path.name} line {line}: channel must be primary or secondary")
            if row["band"] not in ("all", "front", "back"):
                raise ValueError(f"{path.name} line {line}: band must be all, front or back")
            if not (row["section"].isascii() and row["section"].isdigit()):
                raise ValueError(f"{path.name} line {line}: section must be a number")
            price = row["price_cents"].strip()
            if not (price.isascii() and price.isdigit()) or int(price) <= 0:
                raise ValueError(f"{path.name} line {line}: price_cents must be a positive integer")
            rows.append({**row, "price_cents": int(price)})
    return rows


GST_RATE = 0.05  # Alberta: GST only; the observed face value was exactly base x 1.05.


def observed_checkout(path=ROOT / "data/market-log/observations.csv"):
    """Flat box-office fees per ticket from the latest real checkout in the market log.

    all-in = base x 1.05 + flat fees, where flat fees are the service fee plus a share of
    the per-order fee for the quantity checked out.
    """
    path = Path(path)
    if not path.exists():
        return None
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = [
            r
            for r in csv.DictReader(handle)
            if r["channel"] == "primary" and r["base_cents"].strip() and r["all_in_cents"].strip()
            # Only rows where a checkout was actually opened, not carried-forward totals.
            and "checkout for" in r["notes"].lower()
        ]
    if not rows:
        return None
    latest = max(rows, key=lambda r: r["observed_at_local"])
    base, all_in = int(latest["base_cents"]), int(latest["all_in_cents"])
    return {
        "observed_at_local": latest["observed_at_local"],
        "quantity": int(latest["quantity"]),
        "base_cents": base,
        "all_in_cents": all_in,
        "gst_rate": GST_RATE,
        "flat_fee_cents_per_ticket": all_in - round(base * (1 + GST_RATE)),
    }


def market_watch(path=ROOT / "data/market-log/observations.csv"):
    """Hand-recorded market checks, newest first, for the calendar's market-watch table."""
    path = Path(path)
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = []
        for r in csv.DictReader(handle):
            cents = r["all_in_cents"].strip()
            listings = r["listings_in_section"].strip()
            rows.append(
                {
                    "observed_at_local": r["observed_at_local"],
                    "event_id": r["event_id"],
                    "channel": r["channel"],
                    "source": r["source"],
                    "section": r["section"],
                    "row": r["row"],
                    "all_in_cents": int(cents) if cents else None,
                    "listings": int(listings) if listings else None,
                    "notes": r["notes"],
                }
            )
    return sorted(rows, key=lambda r: r["observed_at_local"], reverse=True)


def playoff_race(form):
    """Where the Roughnecks stand against last season's playoff line (8 wins).

    A stated benchmark, not a forecast: the line moves every season.
    """
    if not form:
        return None
    played = form["wins"] + form["losses"]
    left = form["games"] - played
    line = form["playoff_line_wins"]
    record = f"{form['wins']}–{form['losses']}"
    if played == 0:
        status, text = "not_started", f"Season not started; first game {form['first_game']}."
    elif form["wins"] + left < line:
        status = "eliminated"
        text = f"{record}: can no longer reach {line} wins, last season's playoff line."
    elif form["wins"] >= line:
        status, text = "at_line", f"{record}: already at last season's playoff line of {line} wins."
    else:
        pace = form["wins"] / played * form["games"]
        status = "on_pace" if pace >= line else "behind_pace"
        text = (
            f"{record}: on pace for {pace:.1f} wins against last season's playoff line of {line}."
        )
    return {"status": status, "text": text, "games_left": left, "as_of": form["as_of"], **form}


def _ordinal(n):
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _read_optional(path):
    path = ROOT / path
    return read_json(path) if path.exists() else None


def research(path=ROOT / "data/research.json"):
    """Published research behind each review rule; every rule must name a listed paper."""
    data = read_json(path)
    ids = {p["id"] for p in data["papers"]}
    for key, rule in data["rules"].items():
        missing = [p for p in rule["papers"] if p not in ids]
        if not rule["papers"] or missing:
            raise ValueError(f"Rule {key} cites unknown or no papers: {missing}")
    for paper in data["papers"]:
        if not paper["url"].startswith("https://"):
            raise ValueError(f"Paper {paper['id']} needs an https link")
    return data


def demand_context(event_id):
    """Opponent strength and the playoff race for one home game: context, not a price."""
    events = records(read_json(ROOT / "data/processed/events.json"), "events")
    event = next((e for e in events if e["event_id"] == event_id), None)
    standings = _read_optional("data/raw/nll_standings_2025_26.json")
    race = playoff_race(_read_optional("data/raw/roughnecks_form_2026_27.json"))
    if not event or not standings:
        return None
    teams = {t["team"]: t for t in standings["teams"]}
    opponent = teams.get(event["away_team"])
    if not opponent:
        return None
    made = opponent["postseason"] != "Missed the playoffs"
    # Stronger: a top-four regular season or a place in the final (Toronto won the 2026
    # title from sixth). Weaker: missed the playoffs. A stated rule, not an estimate.
    finalist = "NLL Final" in opponent["postseason"]
    if not made:
        draw = "weaker"
    elif opponent["rank"] <= 4 or finalist:
        draw = "stronger"
    else:
        draw = "average"
    line = (
        f"{event['away_team']}: {opponent['wins']}–{opponent['losses']} last season, "
        f"{_ordinal(opponent['rank'])} of {len(teams)}. {opponent['postseason']}."
    )
    return {"opponent": opponent, "draw": draw, "opponent_line": line, "race": race}


def box_office_supply(event_id, as_of):
    """Latest logged box-office check for a game made before ``as_of`` (UTC ISO).

    Returns the Endzone Plus pairs still for sale and the game-day all-in price
    (published game-day base x 1.05 GST + the flat fees from the real checkout):
    while the box office has seats, a buyer can pay that, so resale above it
    rarely sells. None when nothing was logged before the review.
    """
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo

    review = datetime.fromisoformat(as_of.replace("Z", "+00:00")).astimezone(timezone.utc)
    local = ZoneInfo("America/Edmonton")
    checks = [
        r
        for r in market_watch()
        if r["event_id"] == event_id
        and r["channel"] == "primary"
        and r["listings"] is not None
        and datetime.strptime(r["observed_at_local"], "%Y-%m-%d %H:%M").replace(tzinfo=local)
        <= review
    ]
    checkout = observed_checkout()
    if not checks or not checkout:
        return None
    latest = checks[0]  # market_watch is newest first
    prices = records(read_json(ROOT / "data/processed/primary_prices.json"), "prices")
    game_day = next(r["price_cents"] for r in prices if r["phase"] == "game_day")
    cap = round(game_day * (1 + checkout["gst_rate"])) + checkout["flat_fee_cents_per_ticket"]
    return {
        "pairs_left": latest["listings"],
        "checked_at_local": latest["observed_at_local"],
        "game_day_all_in_cents": cap,
    }


def workbench(as_of=SNAPSHOT_DATE):
    events = records(read_json(ROOT / "data/processed/events.json"), "events")
    prices = records(read_json(ROOT / "data/processed/primary_prices.json"), "prices")
    price_map = {r["phase"]: r["price_cents"] for r in prices}
    if set(price_map) != {"advance", "game_week", "game_day"}:
        raise ValueError("Source price phases are incomplete")
    home = []
    for event in events:
        if "Calgary" not in event["home_team"]:
            continue
        item = dict(event)
        item["start_time"] = event.get("start_utc")
        item.update(price_phase(event["local_date"], as_of, price_map))
        home.append(item)
    standings_path = ROOT / "data/raw/nll_standings_2025_26.json"
    standings = read_json(standings_path) if standings_path.exists() else None
    by_team = {t["team"]: t for t in standings["teams"]} if standings else {}
    for item in home:
        item["opponent_last_season"] = by_team.get(item["away_team"])
        context = demand_context(item["event_id"])
        item["draw"] = context["draw"] if context else None
    home.sort(key=lambda e: e["local_date"])
    historical = ROOT / "data/processed/historical_context.json"
    return {
        "as_of": as_of,
        "currency": "CAD",
        "events": home,
        "all_events_count": len(events),
        "primary_prices": prices,
        "historical_context": read_json(historical) if historical.exists() else None,
        "seat_prices": seat_prices(),
        "playoff_race": playoff_race(_read_optional("data/raw/roughnecks_form_2026_27.json")),
        "opponent_standings": (
            {k: standings[k] for k in ("season", "source_url", "retrieved", "note")}
            | {"teams_in_league": len(standings["teams"])}
            if standings
            else None
        ),
        "observed_checkout": observed_checkout(),
        "market_watch": market_watch(),
        "research": research(),
        "source_url": "https://calgaryroughnecks.com/endzone-plus/",
        "schedule_url": "https://calgaryroughnecks.com/events/",
        "data_note": "Published base prices exclude fees and taxes. Availability and resale transactions are not observed.",
    }


# Invented paper positions. Each exercises one branch of the review policy.
# (label, event index, lot suffix, unit cost, asking price, quote prices, as_of, quotes observed)
PRACTICE_CASES = (
    (
        "Competitive reprice",
        0,
        1,
        3600,
        5500,
        (5100, 5400),
        "2026-11-25T18:00:00Z",
        "2026-11-25T17:00:00Z",
    ),
    (
        "Cost-floor conflict",
        1,
        2,
        4200,
        5000,
        (4100, 4300),
        "2026-11-25T18:00:00Z",
        "2026-11-25T17:00:00Z",
    ),
    ("Missing market evidence", 2, 3, 2800, 4400, (), "2026-11-25T18:00:00Z", None),
    # Same event as case 1, six hours before game start, with a market below cost.
    (
        "Game-day salvage",
        0,
        4,
        4200,
        4800,
        (3400, 3600, 3900),
        "2026-12-19T20:00:00Z",
        "2026-12-19T19:00:00Z",
    ),
)


# A paper lot priced against real competitor listings from the market log
# (data/market-log/observations.csv and seat-prices.csv), read by hand from public
# event pages. Kept exactly as seen: Nov 30 resale was shown in US dollars, so those
# quotes stay in USD and the review must reject them. Times are UTC (Calgary + 7 h).
REAL_MARKET_QUOTES = (
    # quote_id, source, section, row, currency, price_cents, observed_at
    ("SH-DEC01-205-10", "StubHub, Dec 1", "205", "10", "CAD", 5700, "2026-12-01T16:37:00Z"),
    ("SH-DEC01-205-9", "StubHub, Dec 1", "205", "9", "CAD", 6000, "2026-12-01T16:37:00Z"),
    ("SH-DEC01-206-10", "StubHub, Dec 1", "206", "10", "CAD", 5700, "2026-12-01T16:37:00Z"),
    ("SH-NOV30-205-10", "StubHub, Nov 30", "205", "10", "USD", 4100, "2026-12-01T01:20:00Z"),
    ("SG-NOV30-205-10", "SeatGeek, Nov 30", "205", "10", "USD", 4000, "2026-12-01T01:10:00Z"),
)


def real_market_case(event):
    """Paper lot in section 205, row 10 for Dec 19, bought at the real box-office price."""
    seat = {"event_id": event["event_id"], "section": "205", "row": "10"}
    return {
        "label": "Real market check",
        "data_kind": "observed_quotes",
        "lot": {
            "lot_id": "PAPER-005",
            **seat,
            "quantity": 2,
            # The real Nov 30 box-office checkout: C$83.70 for two.
            "unit_cost_cents": 4185,
            "asking_price_cents": 5900,
            "seller_fee_bps": 1000,
            "floor_margin_bps": 500,
            "currency": "CAD",
            "acquired_at": "2026-12-01T00:51:00Z",
        },
        "quotes": [
            {
                "quote_id": quote_id,
                "event_id": event["event_id"],
                "section": section,
                "row": row,
                "currency": currency,
                "quantity": 2,
                "price_cents": price,
                "channel": "secondary",
                "fee_basis": "all_in",
                "comparable": True,
                "observed_at": observed,
                "source": source,
                "data_kind": "observed_listing",
            }
            for quote_id, source, section, row, currency, price, observed in REAL_MARKET_QUOTES
        ],
        "event": {"event_id": event["event_id"], "start_time": event["start_time"]},
        # Dec 1, 6:30 p.m. Calgary time: the Dec 1 listing is fresh, Nov 30's are over 24 h old.
        "as_of": "2026-12-02T01:30:00Z",
    }


def practice_fixture(events):
    """Explicit invented paper positions; never presented as observed holdings."""
    cases = []
    for label, index, number, cost, asking, prices, as_of, observed in PRACTICE_CASES:
        event = events[index]
        seat = {"event_id": event["event_id"], "section": "205", "row": "12"}
        lot = {
            "lot_id": f"PAPER-{number:03d}",
            **seat,
            "quantity": 2,
            "unit_cost_cents": cost,
            "asking_price_cents": asking,
            "seller_fee_bps": 1000,
            "floor_margin_bps": 500,
            "currency": "CAD",
            "acquired_at": "2026-11-01T18:00:00Z",
        }
        quotes = [
            {
                "quote_id": f"PAPER-COMP-{number}-{position}",
                **seat,
                "currency": "CAD",
                "quantity": 2,
                "price_cents": price,
                "channel": "secondary",
                "fee_basis": "all_in",
                "comparable": True,
                "observed_at": observed,
                "data_kind": "practice_assumption",
            }
            for position, price in enumerate(prices, 1)
        ]
        cases.append(
            {
                "label": label,
                "data_kind": "practice_assumption",
                "lot": lot,
                "quotes": quotes,
                "event": {"event_id": event["event_id"], "start_time": event["start_time"]},
                "as_of": as_of,
            }
        )
    december_19 = next((e for e in events if e["event_id"] == "cgy-20261219-colorado"), None)
    if december_19:
        cases.append(real_market_case(december_19))
    return {
        "disclosure": (
            "Invented practice holdings attached to real scheduled events. Quotes are "
            "invented except in the real market check, which uses resale listings read by "
            "hand from public pages. No actual purchases, listings, sales, or revenue lift."
        ),
        "cases": cases,
    }


def build():
    data = workbench()
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "runtime").mkdir(exist_ok=True)
    (ROOT / "data/scenarios").mkdir(parents=True, exist_ok=True)
    (ROOT / "reports/workbench.json").write_text(
        json.dumps(data, indent=2) + "\n", encoding="utf-8"
    )
    fixture = practice_fixture(data["events"])
    (ROOT / "data/scenarios/practice.json").write_text(
        json.dumps(fixture, indent=2) + "\n", encoding="utf-8"
    )
    fields = [
        "event_id",
        "local_date",
        "away_team",
        "game_week_monday",
        "phase",
        "published_base_cents",
        "next_change_date",
        "next_base_cents",
        "days_to_event",
        "fees_included",
        "source_url",
    ]
    with (ROOT / "reports/price-calendar.csv").open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(data["events"])
    db = sqlite3.connect(ROOT / "runtime/analysis.sqlite")
    db.execute(
        "CREATE TABLE IF NOT EXISTS price_calendar (event_id TEXT PRIMARY KEY, local_date TEXT, opponent TEXT, monday TEXT, base_cents INTEGER, next_cents INTEGER, days_left INTEGER)"
    )
    with db:
        db.execute("DELETE FROM price_calendar")
        db.executemany(
            "INSERT INTO price_calendar VALUES (?,?,?,?,?,?,?)",
            [
                (
                    e["event_id"],
                    e["local_date"],
                    e["away_team"],
                    e["game_week_monday"],
                    e["published_base_cents"],
                    e["next_base_cents"],
                    e["days_to_event"],
                )
                for e in data["events"]
            ],
        )
    rows = db.execute(
        "SELECT COUNT(*), MIN(base_cents), MAX(base_cents) FROM price_calendar"
    ).fetchone()
    db.close()
    digest = hashlib.sha256(
        (ROOT / "data/processed/events.json").read_text(encoding="utf-8").encode("utf-8")
    ).hexdigest()
    evidence = {
        "as_of": data["as_of"],
        "schedule_rows": data["all_events_count"],
        "home_events": rows[0],
        "current_min_base_cents": rows[1],
        "current_max_base_cents": rows[2],
        "source_events_lf_normalized_sha256": digest,
        "practice_cases": len(fixture["cases"]),
    }
    (ROOT / "reports/build-evidence.json").write_text(
        json.dumps(evidence, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(evidence))
    return evidence
