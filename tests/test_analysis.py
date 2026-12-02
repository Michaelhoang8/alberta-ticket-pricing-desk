"""Checks for the analysis scripts: buy-side arithmetic and market-log validation."""

import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HAS_NUMPY = importlib.util.find_spec("numpy") is not None


@unittest.skipUnless(HAS_NUMPY, "policy lab needs numpy (requirements-dev.txt)")
class PolicyLabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lab = load_script("policy_lab")

    def test_buy_side_break_even_is_independent_of_primary_fee(self):
        rows = self.lab.buy_side()
        # 32 / (39 x 0.9) = 0.9117 and 39 x 0.9 / 32 - 1 = 9.69%, whatever the fee.
        self.assertEqual({r["break_even_sell_through_at_cap"] for r in rows}, {0.9117})
        self.assertEqual({r["return_on_cost_at_cap"] for r in rows}, {0.0969})
        twenty = next(r for r in rows if r["primary_markup"] == 0.20)
        self.assertEqual(twenty["all_in_cost"], 38.4)
        self.assertEqual(twenty["break_even_resale_all_in"], 42.67)

    def test_demand_calibration(self):
        import math

        self.assertAlmostEqual(float(self.lab.acceptance(5000, 5000)), 1.0)
        self.assertLess(float(self.lab.acceptance(5500, 5000)), 0.5)
        # Priced at market the whole time, a lot sells by game start 75% of the time.
        hazard = self.lab.C * self.lab.TAU * (1 - math.exp(-self.lab.HOURS / self.lab.TAU))
        self.assertAlmostEqual(1 - math.exp(-hazard), 0.75)

    def test_v3_follows_a_persistent_market_but_not_a_dip(self):
        lab = self.lab
        # 10 days out, market C$40 against a C$49.42 margin floor: v2 escalates (holds).
        held = 14 * 24
        self.assertEqual(lab.engine_policy(4800, 4000, 240, held), 4800)
        # Market only just fell (it was C$52 within 48 h): v3 still holds.
        self.assertEqual(lab.persistent_policy(4800, 4000, 240, held, 5200), 4800)
        # Market has been below the floor for 48 h: v3 follows it, within the 15% limit.
        self.assertEqual(lab.persistent_policy(4800, 4000, 240, held, 4300), 4080)
        self.assertEqual(lab.persistent_policy(4100, 4000, 240, held, 4300), 3900)

    def test_cutoff_patch_is_restored(self):
        from ticketdesk import engine

        original = engine.FLOOR_TIERS
        with self.lab.tiers(48, 12):
            self.assertEqual(engine.floor_tier(30).name, "break_even")
            self.assertEqual(engine.floor_tier(10).name, "salvage")
        self.assertIs(engine.FLOOR_TIERS, original)


class PastResaleDataTests(unittest.TestCase):
    """The published summary must follow from the transcribed rows and the stated flag rule."""

    def test_summary_reconciles_to_rows(self):
        import json
        from statistics import median

        data = json.loads((ROOT / "data/raw/seatdata_final_get_in.json").read_text())
        games = data["games"]
        regular = [g["final_get_in"] for g in games if g["game_type"] == "regular"]
        base = median(regular)
        for game in games:
            price, regular_game = game["final_get_in"], game["game_type"] == "regular"
            expected = regular_game and (price < 5 or price > 3 * base)
            self.assertEqual(bool(game["flag"]), expected, game)
        clean = [g["final_get_in"] for g in games if g["game_type"] == "regular" and not g["flag"]]
        summary = data["summary"]
        self.assertEqual(summary["clean_games"], len(clean))
        self.assertEqual(summary["clean_median"], median(clean))
        self.assertEqual((summary["clean_min"], summary["clean_max"]), (min(clean), max(clean)))
        self.assertEqual(
            (summary["regular_season_games"], summary["flagged"], summary["clean_median"]),
            (19, 3, 28.5),
        )


class MarketLogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.log = load_script("market_log")

    def write(self, text):
        handle = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8")
        handle.write(text)
        handle.close()
        self.addCleanup(Path(handle.name).unlink)
        return Path(handle.name)

    def test_committed_log_is_valid(self):
        # Loading validates every row; each one must map to a real phase.
        for row in self.log.load():
            self.assertIn(row["phase"], {"advance", "game_week", "game_day", "closed"})

    def test_rows_are_joined_to_the_box_office_phase(self):
        header = ",".join(self.log.FIELDS)
        rows = self.log.load(
            self.write(
                header + "\n"
                "2026-12-14 18:00,cgy-20261219-colorado,primary,Ticketmaster,219,12,1,4320,3600,,\n"
                "2026-12-14 18:05,cgy-20261219-colorado,secondary,StubHub,219,14,2,4100,,5,\n"
            )
        )
        self.assertEqual([r["phase"] for r in rows], ["game_week", "game_week"])
        self.assertEqual(rows[1]["box_office_base"], 3600)
        self.assertAlmostEqual(self.log.primary_fee_rate(rows), 0.2)
        # 4320 - 3600 x 1.05 = 540 cents of flat fees; game day: 3900 x 1.05 + 540.
        self.assertAlmostEqual(self.log.primary_flat_fees(rows), 540)
        self.assertEqual(self.log.box_office_all_in(3900, 540), 4635)

    def test_blank_resale_price_records_no_listings(self):
        header = ",".join(self.log.FIELDS)
        rows = self.log.load(
            self.write(
                header + "\n"
                "2026-11-30 17:51,cgy-20261219-colorado,secondary,Ticketmaster resale,205-221,,2,,,0,none\n"
            )
        )
        self.assertIsNone(rows[0]["all_in"])
        with self.assertRaisesRegex(ValueError, "line 2"):
            self.log.load(
                self.write(
                    header + "\n"
                    "2026-11-30 17:51,cgy-20261219-colorado,primary,Ticketmaster,221,10,2,,3200,,\n"
                )
            )

    def test_bad_rows_fail_with_line_numbers(self):
        header = ",".join(self.log.FIELDS)
        for row, message in [
            ("2026-12-14,cgy-20261219-colorado,secondary,X,219,1,2,4100,,,", "line 2"),
            ("2026-12-14 18:00,no-such-event,secondary,X,219,1,2,4100,,,", "line 2"),
            ("2026-12-14 18:00,cgy-20261219-colorado,resale,X,219,1,2,4100,,,", "line 2"),
            ("2026-12-14 18:00,cgy-20261219-colorado,secondary,X,219,1,2,41.00,,,", "line 2"),
        ]:
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, message):
                self.log.load(self.write(header + "\n" + row + "\n"))
        with self.assertRaises(ValueError):
            self.log.load(self.write("wrong,header\n"))


if __name__ == "__main__":
    unittest.main()


class SeatPriceTests(unittest.TestCase):
    def test_recorded_seat_prices_load_and_show_the_row_nine_step(self):
        from ticketdesk.pipeline import seat_prices

        rows = seat_prices()
        self.assertTrue(rows)
        primary = {
            (r["section"], r["band"]): r["price_cents"] for r in rows if r["channel"] == "primary"
        }
        # Same section, either side of the Endzone Plus line (row 9).
        self.assertEqual(primary[("219", "front")], 6595)
        self.assertEqual(primary[("219", "back")], 3960)
        self.assertTrue(all(r["price_cents"] > 0 for r in rows))

    def test_seat_price_rows_are_validated(self):
        import tempfile
        from ticketdesk.pipeline import SEAT_PRICE_FIELDS, seat_prices

        header = ",".join(SEAT_PRICE_FIELDS)
        bad = "2026-12-01 10:00,cgy-20261219-colorado,primary,Ticketmaster,Adult,219,middle,,6595,x"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seat-prices.csv"
            path.write_text(header + "\n" + bad + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "band"):
                seat_prices(path)
            path.write_text(
                header + "\n" + bad.replace("middle", "front").replace("6595", "0") + "\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "price_cents"):
                seat_prices(path)


class ObservedCheckoutTests(unittest.TestCase):
    def test_flat_fees_come_from_a_real_checkout_row(self):
        from ticketdesk.pipeline import observed_checkout

        c = observed_checkout()
        # Nov 30 checkout: C$83.70 for two = 2 x (C$32 x 1.05 + C$6 service) + C$4.50 order.
        self.assertEqual(c["observed_at_local"], "2026-11-30 17:51")
        self.assertEqual(c["flat_fee_cents_per_ticket"], 825)
        self.assertEqual(round(3200 * 1.05) + c["flat_fee_cents_per_ticket"], 4185)
        # Buy-side arithmetic shown in the workbench: cap C$49.20, 10% seller deductions.
        cap = round(3900 * 1.05) + c["flat_fee_cents_per_ticket"]
        self.assertEqual(cap, 4920)
        self.assertAlmostEqual(4185 / (cap * 0.9), 0.9451, places=4)


class MarketWatchTests(unittest.TestCase):
    def test_market_watch_is_newest_first_and_keeps_no_resale_rows(self):
        from ticketdesk.pipeline import market_watch

        rows = market_watch()
        stamps = [r["observed_at_local"] for r in rows]
        self.assertEqual(stamps, sorted(stamps, reverse=True))
        # A secondary row with a blank price records that nothing was listed.
        empty = [r for r in rows if r["channel"] == "secondary" and r["all_in_cents"] is None]
        self.assertTrue(empty)
        self.assertTrue(all(r["source"] == "Ticketmaster resale" for r in empty))


class RealMarketCaseProvenanceTests(unittest.TestCase):
    """Every quote in the real market check must trace to a row in the market log."""

    def test_quotes_match_the_logged_listings(self):
        import csv
        from datetime import datetime, timedelta
        from ticketdesk.pipeline import REAL_MARKET_QUOTES

        log = ROOT / "data/market-log"
        with (log / "seat-prices.csv").open(encoding="utf-8") as handle:
            seats = list(csv.DictReader(handle))
        with (log / "observations.csv").open(encoding="utf-8") as handle:
            observations = list(csv.DictReader(handle))
        for quote_id, source, section, row, currency, price, observed in REAL_MARKET_QUOTES:
            utc = datetime.strptime(observed, "%Y-%m-%dT%H:%M:%SZ")
            local = (utc - timedelta(hours=7)).strftime("%Y-%m-%d %H:%M")
            site = source.split(",")[0]
            if currency == "CAD":
                match = [
                    r
                    for r in seats
                    if r["source"] == site
                    and r["section"] == section
                    and r["rows"] == row
                    and int(r["price_cents"]) == price
                    and r["observed_at_local"] == local
                ]
            else:
                # Nov 30 rows store the CAD conversion; the USD price is in the note.
                match = [
                    r
                    for r in observations
                    if r["source"] == site
                    and r["section"] == section
                    and r["row"] == row
                    and r["observed_at_local"] == local
                    and f"US${price // 100} " in r["notes"]
                ]
            self.assertEqual(len(match), 1, quote_id)


class OpponentStandingsTests(unittest.TestCase):
    def test_every_home_opponent_has_last_seasons_record(self):
        from ticketdesk.pipeline import workbench

        data = workbench()
        self.assertEqual(data["opponent_standings"]["teams_in_league"], 14)
        for event in data["events"]:
            form = event["opponent_last_season"]
            self.assertIsNotNone(form, event["away_team"])
            self.assertEqual(form["wins"] + form["losses"], 18)

    def test_standings_table_is_consistent(self):
        import json

        table = json.loads((ROOT / "data/raw/nll_standings_2025_26.json").read_text())["teams"]
        self.assertEqual([t["rank"] for t in table], list(range(1, 15)))
        wins = [t["wins"] for t in table]
        self.assertEqual(wins, sorted(wins, reverse=True))
        # Every game has a winner and a loser.
        self.assertEqual(sum(wins), sum(t["losses"] for t in table))
        calgary = next(t for t in table if t["team"] == "Calgary Roughnecks")
        self.assertEqual((calgary["wins"], calgary["losses"], calgary["rank"]), (6, 12, 11))


class MarketLogCommandTests(unittest.TestCase):
    """`market_log.py add` validates a check before it reaches the log."""

    def setUp(self):
        import shutil

        self.log = load_script("market_log")
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "observations.csv"
        shutil.copyfile(ROOT / "data/market-log/observations.csv", self.path)

    def tearDown(self):
        self.temp.cleanup()

    def add(self, **kwargs):
        base = {"event_id": "cgy-20261219-colorado", "source": "StubHub", "path": self.path}
        return self.log.add_observation(**{**base, **kwargs})

    def test_usd_is_converted_and_the_original_kept(self):
        row = self.add(
            section="205", row="10", price="41", currency="USD", fx="1.39", at="2026-12-03 07:35"
        )
        self.assertEqual(row["all_in_cents"], "5699")
        self.assertIn("US$41 converted at 1.39", row["notes"])
        self.assertEqual(len(self.log.load(self.path)), len(self.log.load()) + 1)

    def test_bad_checks_are_refused_and_the_log_is_untouched(self):
        before = self.path.read_text(encoding="utf-8")
        bad = [
            {"event_id": "cgy-nope", "price": "40", "at": "2026-12-03 07:35"},
            {"price": "41", "currency": "USD", "at": "2026-12-03 07:35"},
            {"price": "0", "at": "2026-12-03 07:35"},
            {"channel": "primary", "price": "41.85", "at": "2026-12-03 07:35"},
            {"price": "40", "at": "2026-12-20 07:35"},
            {"none_listed": True, "price": "40", "at": "2026-12-03 07:35"},
        ]
        for kwargs in bad:
            with self.assertRaises(ValueError, msg=kwargs):
                self.add(**kwargs)
        self.assertEqual(self.path.read_text(encoding="utf-8"), before)

    def test_the_same_check_cannot_be_logged_twice(self):
        self.add(section="205", row="10", price="57", at="2026-12-03 07:35")
        with self.assertRaisesRegex(ValueError, "already logged"):
            self.add(section="205", row="10", price="57", at="2026-12-03 07:35")


class DemandContextTests(unittest.TestCase):
    def race(self, wins, losses):
        from ticketdesk.pipeline import playoff_race

        form = {
            "wins": wins,
            "losses": losses,
            "games": 18,
            "first_game": "Dec 4",
            "playoff_line_wins": 8,
            "as_of": "2026-12-02",
        }
        return playoff_race(form)["status"]

    def test_playoff_race_against_last_seasons_line(self):
        self.assertEqual(self.race(0, 0), "not_started")
        self.assertEqual(self.race(5, 5), "on_pace")  # 9.0 projected wins
        self.assertEqual(self.race(3, 6), "behind_pace")  # 6.0 projected wins
        self.assertEqual(self.race(8, 3), "at_line")
        # 2-13 with 3 left can reach 5 wins at most.
        self.assertEqual(self.race(2, 13), "eliminated")
        # 5-10 with 3 left can still reach exactly 8: not eliminated.
        self.assertNotEqual(self.race(5, 10), "eliminated")

    def test_draws_follow_last_seasons_finish(self):
        from ticketdesk.pipeline import workbench

        draws = {e["away_team"]: e["draw"] for e in workbench()["events"]}
        self.assertEqual(draws["Vancouver Warriors"], "stronger")
        self.assertEqual(draws["San Diego Seals"], "average")
        # Finalists count as stronger draws whatever their regular-season rank.
        self.assertEqual(draws["Toronto Rock"], "stronger")
        self.assertEqual(draws["Halifax Thunderbirds"], "stronger")
        for weak in ("Las Vegas Desert Dogs", "Rochester Knighthawks", "Oshawa FireWolves"):
            self.assertEqual(draws[weak], "weaker", weak)

    def test_weaker_draw_warns_but_never_changes_the_price(self):
        import copy
        from ticketdesk.pipeline import practice_fixture, workbench
        from ticketdesk.server import review_with_sensitivity

        events = workbench()["events"]
        case = copy.deepcopy(practice_fixture(events)["cases"][0])
        vegas = next(e for e in events if e["away_team"] == "Las Vegas Desert Dogs")
        base = review_with_sensitivity(case)
        for item in [case["lot"], *case["quotes"]]:
            item["event_id"] = vegas["event_id"]
        case["event"] = {"event_id": vegas["event_id"], "start_time": vegas["start_time"]}
        weak = review_with_sensitivity(case)
        self.assertTrue(any(w.startswith("Weaker draw") for w in weak["warnings"]))
        self.assertFalse(any(w.startswith("Weaker draw") for w in base["warnings"]))
        self.assertEqual(weak["suggested_price_cents"], base["suggested_price_cents"])
        self.assertEqual(weak["demand_context"]["draw"], "weaker")


class ResearchTests(unittest.TestCase):
    def test_every_floor_tier_cites_research(self):
        from ticketdesk.engine import floor_tier
        from ticketdesk.pipeline import research

        data = research()
        for hours in (200, 48, 6):
            tier = floor_tier(hours).name
            self.assertIn(tier, data["rules"])
            self.assertTrue(data["rules"][tier]["papers"])
        for rule in ("secondary_median", "rise_cap", "demand_context", "cadence"):
            self.assertIn(rule, data["rules"])

    def test_unknown_or_missing_citations_are_rejected(self):
        import json
        from ticketdesk.pipeline import research

        good = json.loads((ROOT / "data/research.json").read_text(encoding="utf-8"))
        cases = (
            {"standard": {"label": "x", "papers": ["not-a-paper"]}},
            {"standard": {"label": "x", "papers": []}},
        )
        for rules in cases:
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "research.json"
                path.write_text(json.dumps(good | {"rules": rules}), encoding="utf-8")
                with self.assertRaises(ValueError):
                    research(path)
