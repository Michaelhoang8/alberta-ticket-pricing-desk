import copy
import csv
import io
import json
from http.server import ThreadingHTTPServer
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from ticketdesk.calendar import price_phase, eligible_seat, utc_to_venue_date
from ticketdesk.pipeline import workbench, practice_fixture
from ticketdesk.server import (
    database,
    initialize_db,
    make_handler,
    parse_quotes,
    safe_csv,
    with_clock,
)


class CalendarTests(unittest.TestCase):
    def test_price_boundaries(self):
        for day, phase, price in [
            ("2026-12-13", "advance", 3200),
            ("2026-12-14", "game_week", 3600),
            ("2026-12-18", "game_week", 3600),
            ("2026-12-19", "game_day", 3900),
            ("2026-12-20", "closed", None),
        ]:
            result = price_phase("2026-12-19", day)
            self.assertEqual((result["phase"], result["published_base_cents"]), (phase, price))

    def test_monday_game_day_precedence(self):
        self.assertEqual(price_phase("2026-12-14", "2026-12-14")["phase"], "game_day")

    def test_explicit_local_timezone(self):
        self.assertEqual(utc_to_venue_date("2026-12-20T02:00:00Z"), "2026-12-19")
        self.assertEqual(utc_to_venue_date("2027-04-04T01:00:00Z"), "2027-04-03")

    def test_official_seat_scope(self):
        self.assertTrue(eligible_seat("219", "9"))
        self.assertFalse(eligible_seat("219", "8"))
        self.assertFalse(eligible_seat("201", "12"))

    def test_source_reconciliation(self):
        data = workbench()
        self.assertEqual(data["all_events_count"], 18)
        self.assertEqual(len(data["events"]), 9)
        self.assertEqual(len({e["event_id"] for e in data["events"]}), 9)
        self.assertTrue(all(e["home_team"] == "Calgary Roughnecks" for e in data["events"]))
        self.assertTrue(all(e["published_base_cents"] == 3200 for e in data["events"]))
        self.assertEqual(data["events"][0]["next_change_date"], "2026-12-14")

    def test_source_prices_drive_calendar(self):
        self.assertEqual(
            price_phase(
                "2026-12-19", "2026-11-25", {"advance": 3400, "game_week": 3800, "game_day": 4100}
            )["published_base_cents"],
            3400,
        )


class ServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.db = Path(cls.temp.name) / "audit.sqlite"
        initialize_db(cls.db)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(cls.db))
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        cls.case = practice_fixture(workbench()["events"])["cases"][0]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        cls.temp.cleanup()

    def request(self, path, payload=None, headers=None):
        request = Request(
            self.base + path,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers=headers or {"Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=5) as res:
                return res.status, res.read()
        except HTTPError as exc:
            return exc.code, exc.read()

    def test_stress_grid_holds_far_out_and_follows_the_market_near_the_game(self):
        status, body = self.request("/api/stress", self.case)
        grid = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(grid["shifts_pct"], [-40, -30, -20, -10, 0, 10, 20])
        col = grid["shifts_pct"].index(-20)
        reviewed, last = grid["rows"][0], grid["rows"][-1]
        self.assertGreater(reviewed["hours_to_event"], 72)
        # Far out, a 20% market drop is escalated rather than chased below margin.
        self.assertEqual(reviewed["cells"][col]["action"], "REVIEW_FLOOR")
        # Six hours out, the same drop is met, and a 30% drop is met below cost.
        self.assertEqual(last["hours_to_event"], 6)
        self.assertEqual(last["cells"][col]["action"], "LOWER")
        self.assertEqual(last["cells"][col]["suggested_price_cents"], 4100)
        self.assertTrue(last["cells"][grid["shifts_pct"].index(-30)]["below_cost"])
        # The unmoved column matches the ordinary review.
        self.assertEqual(
            reviewed["cells"][grid["shifts_pct"].index(0)]["suggested_price_cents"], 5150
        )
        # The input case is not mutated by the what-if.
        self.assertEqual(self.case["quotes"][0]["price_cents"], 5100)

    def test_real_market_case_uses_only_the_matching_fresh_cad_listing(self):
        case = practice_fixture(workbench()["events"])["cases"][4]
        self.assertEqual(case["label"], "Real market check")
        status, body = self.request("/api/review", case)
        review = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(review["included_quote_ids"], ["SH-DEC01-205-10"])
        self.assertEqual(review["secondary_median_cents"], 5700)
        self.assertEqual(review["suggested_price_cents"], 5600)
        reasons = {q["quote_id"]: q["reasons"] for q in review["excluded_quotes"]}
        self.assertEqual(reasons["SH-DEC01-205-9"], ["different_row"])
        self.assertEqual(reasons["SH-DEC01-206-10"], ["different_section"])
        for quote_id in ("SH-NOV30-205-10", "SG-NOV30-205-10"):
            self.assertIn("different_or_missing_currency", reasons[quote_id])
            self.assertIn("stale_observation", reasons[quote_id])

    def test_box_office_cap_uses_only_checks_made_before_the_review(self):
        cases = practice_fixture(workbench()["events"])["cases"]
        # Real market check, reviewed Dec 1 evening: the Dec 1 morning check applies.
        status, body = self.request("/api/review", cases[4])
        review = json.loads(body)
        self.assertEqual(review["box_office_supply"]["pairs_left"], 54)
        self.assertEqual(review["box_office_supply"]["game_day_all_in_cents"], 4920)
        cap = [w for w in review["warnings"] if w.startswith("Box-office cap")]
        self.assertEqual(len(cap), 1)
        self.assertIn("CAD 49.20", cap[0])
        self.assertIn("at the Dec 1 check", cap[0])
        self.assertEqual(review["suggested_price_cents"], 5600)  # a warning, not a new price
        # Reviewed Nov 25, before any box-office check was logged: no cap claim.
        status, body = self.request("/api/review", cases[0])
        early = json.loads(body)
        self.assertIsNone(early["box_office_supply"])
        self.assertFalse(any(w.startswith("Box-office cap") for w in early["warnings"]))

    def test_review_and_durable_audit(self):
        status, body = self.request("/api/review", self.case)
        review = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(review["suggested_price_cents"], 5150)
        decision = {
            **self.case,
            "note": "Matched all-in quotes; retain the documented cost floor.",
            "disposition": "accept",
        }
        status, body = self.request("/api/decisions", decision)
        saved = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(saved["input_hash"], review["input_hash"])
        with database(self.db) as db:
            row = db.execute(
                "SELECT input_hash FROM review_outcomes WHERE id=?", (saved["decision_id"],)
            ).fetchone()
            self.assertEqual(row[0], review["input_hash"])
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("DELETE FROM review_log WHERE id=?", (saved["decision_id"],))
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(
                    "UPDATE review_log SET note='rewritten' WHERE id=?", (saved["decision_id"],)
                )

    def test_unqualified_case_cannot_be_accepted(self):
        value = copy.deepcopy(self.case)
        value["quotes"] = []
        value.update(note="No fresh comparable market quotes available.", disposition="accept")
        self.assertEqual(self.request("/api/decisions", value)[0], 400)
        value["disposition"] = "escalate"
        self.assertEqual(self.request("/api/decisions", value)[0], 200)

    def test_validation_and_origin(self):
        self.assertEqual(self.request("/api/review", {})[0], 400)
        self.assertEqual(self.request("/api/workbench?as_of=invalid")[0], 400)
        self.assertEqual(
            self.request(
                "/api/review",
                self.case,
                {"Content-Type": "application/json", "Origin": "https://example.com"},
            )[0],
            403,
        )
        self.assertEqual(
            self.request("/api/review", self.case, {"Content-Type": "text/plain"})[0], 415
        )
        for note in [None, 17, []]:
            self.assertEqual(
                self.request(
                    "/api/decisions", {**self.case, "note": note, "disposition": "accept"}
                )[0],
                400,
            )

    def test_game_day_salvage_is_priced_flagged_and_audited(self):
        case = practice_fixture(workbench()["events"])["cases"][3]
        self.assertEqual(case["label"], "Game-day salvage")
        status, body = self.request("/api/review", case)
        review = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(review["floor_tier"], "salvage")
        self.assertEqual(review["suggested_price_cents"], 3500)  # C$36 median less C$1
        self.assertTrue(review["below_cost"])
        # Two tickets at C$35 less 10% recover C$63 if they sell, versus C$0 unsold.
        certain = review["sensitivity"][-1]
        self.assertEqual(certain["expected_proceeds_cents"], 6300)
        self.assertEqual(certain["expected_net_profit_cents"], -2100)
        decision = {
            **case,
            "note": "Six hours out; recover cash before seats expire.",
            "disposition": "accept",
        }
        # Selling below cost needs a deliberate, recorded acknowledgment.
        status, body = self.request("/api/decisions", decision)
        self.assertEqual(status, 400)
        self.assertIn("acknowledgment", json.loads(body)["error"])
        status, body = self.request("/api/decisions", {**decision, "acknowledge_below_cost": True})
        self.assertEqual(status, 200)
        saved = json.loads(body)
        with database(self.db) as db:
            row = db.execute(
                "SELECT floor_tier, below_cost FROM review_outcomes WHERE id=?",
                (saved["decision_id"],),
            ).fetchone()
        self.assertEqual(row, ("salvage", 1))
        status, body = self.request("/api/decisions.csv")
        exported = list(csv.DictReader(io.StringIO(body.decode("utf-8-sig"))))
        entry = next(r for r in exported if r["id"] == str(saved["decision_id"]))
        self.assertEqual((entry["floor_tier"], entry["below_cost"]), ("salvage", "True"))

    def test_review_reports_context_and_scenario_basis(self):
        status, body = self.request("/api/review", self.case)
        review = json.loads(body)
        self.assertEqual(review["clock"], "fixed")
        self.assertEqual(review["sensitivity_price_cents"], 5150)
        self.assertEqual(review["sensitivity_price_basis"], "suggested")
        # 2 x C$36 cost / (2 x C$51.50 x 0.9) = 0.7767
        self.assertEqual(review["break_even_sale_probability"], "0.7767")
        # Section 205 row 12 is an Endzone Plus seat; 25 Nov is advance pricing.
        self.assertEqual(
            review["primary_context"],
            {
                "endzone_plus_eligible": True,
                "fees_included": False,
                "phase": "advance",
                "published_base_cents": 3200,
                "source_url": "https://calgaryroughnecks.com/endzone-plus/",
            },
        )
        blocked = copy.deepcopy(self.case)
        blocked["quotes"] = []
        review = json.loads(self.request("/api/review", blocked)[1])
        self.assertEqual(review["sensitivity_price_basis"], "current_ask")
        self.assertEqual(review["sensitivity_price_cents"], 5500)

    def test_dns_rebinding_host_is_rejected(self):
        for path, payload in [("/api/decisions", None), ("/", None), ("/api/review", self.case)]:
            with self.subTest(path=path):
                headers = {"Content-Type": "application/json", "Host": "attacker.example"}
                self.assertEqual(self.request(path, payload, headers)[0], 403)

    def test_security_headers_and_favicon(self):
        with urlopen(self.base + "/", timeout=5) as response:
            self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
            self.assertEqual(response.headers["X-Frame-Options"], "DENY")
            self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])
            # Pages revalidate, so an updated app shows on a plain refresh.
            self.assertEqual(response.headers["Cache-Control"], "no-cache")
        with urlopen(self.base + "/api/decisions", timeout=5) as response:
            self.assertEqual(response.headers["Cache-Control"], "no-store")
        with urlopen(self.base + "/favicon.svg", timeout=5) as response:
            self.assertEqual(response.status, 200)

    def test_deeply_nested_json_is_a_clean_400(self):
        status, body = self.request("/api/review", None)
        request = Request(
            self.base + "/api/review",
            data=b"[" * 60000,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=5) as response:
                status = response.status
        except HTTPError as exc:
            status = exc.code
        self.assertEqual(status, 400)

    def test_excel_bom_and_strict_integers(self):
        fields = "quote_id,event_id,section,row,currency,quantity,price_cents,channel,fee_basis,comparable,observed_at"
        row = "q1,e1,205,12,CAD,2,{price},secondary,all_in,true,2026-11-25T17:00:00Z"
        rows = parse_quotes("\ufeff" + fields + "\n" + row.format(price=5100))
        self.assertEqual(rows[0]["quote_id"], "q1")
        self.assertEqual(rows[0]["price_cents"], 5100)
        for bad in ["5_100", "\u0665\u0661\u0660\u0660", "51.00", ""]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_quotes(fields + "\n" + row.format(price=bad))
        with self.assertRaises(ValueError):
            parse_quotes(None)

    def test_csv_injection_covers_tab_and_carriage_return(self):
        self.assertEqual(safe_csv("\t=1+1"), "'\t=1+1")
        self.assertEqual(safe_csv("\rcmd"), "'\rcmd")
        self.assertEqual(safe_csv("plain note"), "plain note")
        self.assertEqual(safe_csv(5150), "5150")

    def test_quote_import_and_csv_guard(self):
        fields = [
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
        ]
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerow(self.case["quotes"][0])
        status, body = self.request("/api/import-quotes", {"csv": out.getvalue()})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["quotes"][0]["price_cents"], 5100)
        self.assertEqual(self.request("/api/import-quotes", {"csv": "bad,headers\nx,y"})[0], 400)
        self.assertEqual(
            self.request("/api/import-quotes", {"csv": "price_cents,price_cents\n10000,1"})[0], 400
        )
        self.assertEqual(safe_csv("=1+1"), "'=1+1")
        self.assertEqual(safe_csv(" @SUM(A1)"), "' @SUM(A1)")


if __name__ == "__main__":
    unittest.main()


class ServerClockTests(unittest.TestCase):
    def test_server_clock_overrides_client_review_time(self):
        case = practice_fixture(workbench()["events"])["cases"][0]
        reviewed = with_clock(case, "server")
        self.assertNotEqual(reviewed["as_of"], case["as_of"])
        self.assertTrue(reviewed["as_of"].endswith("Z"))
        self.assertEqual(case["as_of"], "2026-11-25T18:00:00Z")  # input not mutated
        self.assertIs(with_clock(case, "fixed"), case)
        with self.assertRaises(ValueError):
            with_clock(case, "client")
        with self.assertRaises(ValueError):
            make_handler(Path("unused.sqlite"), "client")
