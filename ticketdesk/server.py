"""Loopback-only workbench with authoritative Python reviews and an audit log."""

import csv
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlparse, parse_qs
from .calendar import eligible_seat, price_phase, utc_to_venue_date
from .pipeline import (
    ROOT,
    SNAPSHOT_DATE,
    box_office_supply,
    demand_context,
    read_json,
    records,
    workbench,
)
from .engine import (
    break_even_probability,
    expected_proceeds_cents,
    expected_profit_cents,
    review_lot,
)

CLOCKS = ("fixed", "server")
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    ),
}
INTEGER = re.compile(r"[+-]?[0-9]{1,12}")


@contextmanager
def database(path):
    db = sqlite3.connect(path)
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize_db(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with database(path) as db:
        db.executescript((ROOT / "sql/schema.sql").read_text(encoding="utf-8"))


def safe_csv(value):
    """Neutralize spreadsheet formulas (OWASP CSV injection list) in exported cells."""
    text = str(value if value is not None else "")
    risky = text[:1] in ("\t", "\r") or text.lstrip().startswith(("=", "+", "-", "@"))
    return "'" + text if risky else text


def _ascii_integer(value, name):
    # int() alone accepts "1_000" and non-ASCII digits; quotes must be plain integers.
    if not INTEGER.fullmatch(value):
        raise ValueError(f"{name} must be a whole number of cents or tickets")
    return int(value)


def parse_quotes(text):
    if not isinstance(text, str):
        raise ValueError("CSV must be text")
    # Excel's "CSV UTF-8" export starts with a byte-order mark.
    reader = csv.DictReader(io.StringIO(text.removeprefix("\ufeff")))
    headers = [header.strip() for header in reader.fieldnames or []]
    if len(headers) != len(set(headers)) or any(not header for header in headers):
        raise ValueError("CSV headers must be unique and nonempty")
    reader.fieldnames = headers
    required = {
        "quote_id",
        "event_id",
        "section",
        "row",
        "currency",
        "quantity",
        "price_cents",
        "channel",
        "fee_basis",
        "comparable",
        "observed_at",
    }
    if not required.issubset(headers):
        raise ValueError("Missing quote columns: " + ", ".join(sorted(required - set(headers))))
    rows = []
    for row in reader:
        line = reader.line_num
        if len(rows) >= 500:
            raise ValueError("Maximum 500 quotes per import")
        try:
            if None in row:
                raise ValueError("Extra fields")
            row = {k: (v or "").strip() for k, v in row.items()}
            row["quantity"] = _ascii_integer(row["quantity"], "quantity")
            row["price_cents"] = _ascii_integer(row["price_cents"], "price_cents")
            if row["comparable"].lower() not in {"true", "false"}:
                raise ValueError("comparable must be true or false")
            row["comparable"] = row["comparable"].lower() == "true"
        except (ValueError, TypeError) as exc:
            raise ValueError(f"CSV line {line}: {exc}") from exc
        rows.append(row)
    if not rows:
        raise ValueError("CSV contains no quotes")
    if len({r["quote_id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate quote IDs")
    return rows


SENSITIVITY_PROBABILITIES = ("0.25", "0.50", "0.75", "1.00")
DISPOSITIONS = {"accept", "hold", "escalate"}
ACCEPTABLE_STATUSES = {"PRICE_CHANGE", "HOLD"}
MAX_BODY_BYTES = 65_536
CSV_COLUMNS = (
    "id",
    "recorded_at",
    "lot_id",
    "disposition",
    "note",
    "status",
    "floor_tier",
    "suggested_cents",
    "below_cost",
    "input_hash",
)


def with_clock(payload, clock):
    """In server-clock mode the review time is the server's, never the client's."""
    if clock not in CLOCKS:
        raise ValueError("Unknown clock mode")
    if clock == "server":
        now = datetime.now(timezone.utc).replace(microsecond=0)
        payload = {**payload, "as_of": now.isoformat().replace("+00:00", "Z")}
    return payload


def primary_context(lot, event, as_of):
    """Published Endzone Plus base fare for this seat on the review date, if eligible.

    Context only: a base fare before fees and taxes is not comparable to an all-in
    resale quote, so it never sets the suggested price.
    """
    eligible = eligible_seat(lot["section"], lot["row"])
    context = {"endzone_plus_eligible": eligible, "fees_included": False}
    if eligible:
        prices = records(read_json(ROOT / "data/processed/primary_prices.json"), "prices")
        phase = price_phase(
            utc_to_venue_date(event["start_time"]),
            utc_to_venue_date(as_of),
            {row["phase"]: row["price_cents"] for row in prices},
        )
        context.update(
            phase=phase["phase"],
            published_base_cents=phase["published_base_cents"],
            source_url=prices[0]["source_url"],
        )
    return context


def _short_date(local_stamp):
    """'2026-12-01 09:25' -> 'Dec 1'."""
    moment = datetime.strptime(local_stamp, "%Y-%m-%d %H:%M")
    return f"{moment:%b} {moment.day}"


def review_with_sensitivity(payload, clock="fixed"):
    """Run the policy and attach sale-probability scenarios for the priced lot."""
    payload = with_clock(payload, clock)
    lot = payload["lot"]
    result = review_lot(lot, payload["quotes"], payload["event"], payload["as_of"])
    result["clock"] = clock
    result["primary_context"] = primary_context(lot, payload["event"], payload["as_of"])
    context = demand_context(lot["event_id"])
    result["demand_context"] = context
    if context and context["draw"] == "weaker":
        result["warnings"].append(
            "Weaker draw: the opponent missed last season's playoffs, so expect slower "
            "sales; review this lot more often."
        )
    if context and context["race"] and context["race"]["status"] == "eliminated":
        result["warnings"].append(
            "The Roughnecks can no longer reach last season's playoff line; "
            "late-season demand usually softens."
        )
    # Remaining inventory: a box office that still has seats caps what resale can get.
    supply = None
    if eligible_seat(lot["section"], lot["row"]):
        supply = box_office_supply(lot["event_id"], payload["as_of"])
    result["box_office_supply"] = supply
    suggested = result["suggested_price_cents"]
    if (
        supply
        and supply["pairs_left"] > 0
        and suggested
        and suggested > supply["game_day_all_in_cents"]
    ):
        cap = supply["game_day_all_in_cents"]
        result["warnings"].append(
            f"Box-office cap: the suggestion is above the CAD {cap // 100}.{cap % 100:02d} the "
            f"box office will charge on game day, and it still had {supply['pairs_left']} "
            f"Endzone Plus pairs at the {_short_date(supply['checked_at_local'])} "
            "check. Resale above that rarely sells while the box office has seats; "
            "consider pricing at or under it."
        )
    price = suggested or lot["asking_price_cents"]
    result["sensitivity_price_cents"] = price
    result["sensitivity_price_basis"] = "suggested" if suggested else "current_ask"
    result["break_even_sale_probability"] = break_even_probability(
        lot["quantity"], lot["unit_cost_cents"], price, lot["seller_fee_bps"]
    )
    result["sensitivity"] = [
        {
            "sale_probability": p,
            # Repricing view: cash recovered; acquisition cost is already spent.
            "expected_proceeds_cents": expected_proceeds_cents(
                lot["quantity"], price, lot["seller_fee_bps"], p
            ),
            # Buying view: whether the position as a whole made money.
            "expected_net_profit_cents": expected_profit_cents(
                lot["quantity"], lot["unit_cost_cents"], price, lot["seller_fee_bps"], p
            ),
        }
        for p in SENSITIVITY_PROBABILITIES
    ]
    return result


# Stress test: the same lot with the comparable market moved and the clock moved toward
# the game. Answers "what if competitors cut prices?" with the real policy, not a sketch.
STRESS_SHIFTS_PCT = (-40, -30, -20, -10, 0, 10, 20)
STRESS_HOURS = (None, 96, 48, 6)


def _utc(value):
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)


def _iso(moment):
    return moment.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def stress_grid(payload, clock="fixed"):
    payload = with_clock(payload, clock)
    lot, event, quotes = payload["lot"], payload["event"], payload["quotes"]
    if not isinstance(quotes, list):
        raise ValueError("quotes must be a list")
    start = _utc(event["start_time"])
    rows = []
    reviewed_hours = (start - _utc(payload["as_of"])).total_seconds() / 3600
    for hours in STRESS_HOURS:
        if hours is not None and abs(hours - reviewed_hours) < 1:
            continue  # Already the reviewed row.
        as_of = payload["as_of"] if hours is None else _iso(start - timedelta(hours=hours))
        fresh = _iso(_utc(as_of) - timedelta(minutes=30))
        cells = []
        for shift in STRESS_SHIFTS_PCT:
            moved = []
            for quote in quotes:
                quote = dict(quote)
                price = quote.get("price_cents")
                if isinstance(price, int) and not isinstance(price, bool) and price > 0:
                    quote["price_cents"] = max(1, (price * (100 + shift) + 50) // 100)
                if hours is not None:
                    # A future review would use quotes seen then, so keep them fresh.
                    quote["observed_at"] = fresh
                moved.append(quote)
            r = review_lot(lot, moved, event, as_of)
            cells.append(
                {
                    "shift_pct": shift,
                    "status": r["status"],
                    "action": r["action"],
                    "suggested_price_cents": r["suggested_price_cents"],
                    "floor_price_cents": r["floor_price_cents"],
                    "floor_tier": r["floor_tier"],
                    "below_cost": r["below_cost"],
                    "secondary_median_cents": r.get("secondary_median_cents"),
                }
            )
        hours_left = round((start - _utc(as_of)).total_seconds() / 3600, 1)
        rows.append({"hours": hours, "as_of": as_of, "hours_to_event": hours_left, "cells": cells})
    rows.sort(key=lambda row: -row["hours_to_event"])  # Furthest from the game first.
    return {
        "shifts_pct": list(STRESS_SHIFTS_PCT),
        "current_price_cents": lot["asking_price_cents"],
        "rows": rows,
    }


def record_decision(db_path, payload, clock="fixed"):
    """Validate the analyst decision, then append it with the exact reviewed inputs."""
    payload = with_clock(payload, clock)
    result = review_with_sensitivity(payload)
    result["clock"] = clock
    note = payload.get("note", "")
    disposition = payload.get("disposition")
    if not isinstance(note, str):
        raise ValueError("Decision note must be text")
    note = note.strip()
    if not 10 <= len(note) <= 2000:
        raise ValueError("Decision note must be 10–2000 characters")
    if disposition not in DISPOSITIONS:
        raise ValueError("Invalid disposition")
    if disposition == "accept" and result["status"] not in ACCEPTABLE_STATUSES:
        raise ValueError("Cannot accept a blocked recommendation; hold or escalate")
    if (
        disposition == "accept"
        and result["below_cost"]
        and payload.get("acknowledge_below_cost") is not True
    ):
        raise ValueError("Accepting a below-cost price requires explicit acknowledgment")
    with database(db_path) as db:
        cursor = db.execute(
            "INSERT INTO review_log(recorded_at, lot_id, disposition, note, inputs_json, result_json)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                datetime.now(timezone.utc).isoformat(),
                payload["lot"]["lot_id"],
                disposition,
                note,
                json.dumps(payload, sort_keys=True),
                json.dumps(result, sort_keys=True),
            ),
        )
        result["decision_id"] = cursor.lastrowid
    return result


def load_decisions(db_path):
    with database(db_path) as db:
        rows = db.execute(
            "SELECT id, recorded_at, lot_id, disposition, note, result_json"
            " FROM review_log ORDER BY id DESC"
        ).fetchall()
    keys = ("id", "recorded_at", "lot_id", "disposition", "note", "result")
    items = [dict(zip(keys, row)) for row in rows]
    for item in items:
        item["result"] = json.loads(item["result"])
    return items


def decisions_csv(items):
    """CSV export with a BOM for Excel and formula-injection guarding on every cell."""
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(CSV_COLUMNS)
    for item in items:
        result = item["result"]
        values = [
            item["id"],
            item["recorded_at"],
            item["lot_id"],
            item["disposition"],
            item["note"],
            result["status"],
            result.get("floor_tier"),
            result["suggested_price_cents"],
            result.get("below_cost"),
            result["input_hash"],
        ]
        writer.writerow([safe_csv(value) for value in values])
    return out.getvalue().encode("utf-8-sig")


def make_handler(db_path, clock="fixed"):
    if clock not in CLOCKS:
        raise ValueError("Unknown clock mode")

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(ROOT / "web"), **kwargs)

        def end_headers(self):
            for name, value in SECURITY_HEADERS.items():
                self.send_header(name, value)
            if getattr(self, "static_file", False):
                # Revalidate the page and its scripts on every load, so an update shows up
                # on a plain refresh instead of a stale cached copy.
                self.send_header("Cache-Control", "no-cache")
            super().end_headers()

        def local_host(self):
            # Rejecting other Host names blocks DNS-rebinding pages from reading the API.
            port = self.server.server_port
            return self.headers.get("Host") in {f"127.0.0.1:{port}", f"localhost:{port}"}

        def respond(self, value, status=200):
            self.send_bytes(
                json.dumps(value, ensure_ascii=False).encode(),
                "application/json; charset=utf-8",
                status,
                {"Cache-Control": "no-store"},
            )

        def send_bytes(self, data, content_type, status=200, headers=None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if not self.local_host():
                return self.respond({"error": "Host not allowed"}, 403)
            route = urlparse(self.path)
            try:
                if route.path == "/api/workbench":
                    day = parse_qs(route.query).get("as_of", [SNAPSHOT_DATE])[0]
                    return self.respond(workbench(day))
                if route.path == "/api/practice":
                    return self.respond(read_json(ROOT / "data/scenarios/practice.json"))
                if route.path == "/api/decisions":
                    return self.respond(load_decisions(db_path))
                if route.path == "/api/decisions.csv":
                    disposition = 'attachment; filename="decision-log.csv"'
                    return self.send_bytes(
                        decisions_csv(load_decisions(db_path)),
                        "text/csv",
                        headers={"Content-Disposition": disposition},
                    )
                if route.path.startswith("/api/"):
                    return self.respond({"error": "Not found"}, 404)
                self.static_file = True
                return super().do_GET()
            except (ValueError, KeyError) as exc:
                return self.respond({"error": str(exc)}, 400)

        def do_POST(self):
            if not self.local_host():
                return self.respond({"error": "Host not allowed"}, 403)
            port = self.server.server_port
            origin = self.headers.get("Origin")
            if origin and origin not in {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}:
                return self.respond({"error": "Origin not allowed"}, 403)
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self.respond({"error": "JSON required"}, 415)
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= MAX_BODY_BYTES:
                    return self.respond({"error": "Body must be between 1 and 65536 bytes"}, 413)
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict):
                    raise ValueError("JSON object required")
                if self.path == "/api/import-quotes":
                    return self.respond({"quotes": parse_quotes(payload["csv"])})
                if self.path == "/api/review":
                    return self.respond(review_with_sensitivity(payload, clock))
                if self.path == "/api/stress":
                    return self.respond(stress_grid(payload, clock))
                if self.path == "/api/decisions":
                    return self.respond(record_decision(db_path, payload, clock))
                return self.respond({"error": "Not found"}, 404)
            except RecursionError:
                return self.respond({"error": "JSON is nested too deeply"}, 400)
            except (ValueError, KeyError, TypeError, OverflowError) as exc:
                return self.respond({"error": str(exc)}, 400)

    return Handler


def serve(port=8765, db_path=None, clock="fixed"):
    db_path = Path(db_path or ROOT / "runtime/decisions.sqlite")
    initialize_db(db_path)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(db_path, clock))
    print(f"Ticket desk: http://127.0.0.1:{httpd.server_port} (clock: {clock})", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
