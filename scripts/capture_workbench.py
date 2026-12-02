"""Real local browser QA, screenshots and an automated demonstration recording."""

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from urllib.request import urlopen
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--channel",
        help="Installed browser channel, e.g. msedge or chrome (default: bundled Chromium)",
    )
    parser.add_argument("--executable", help="Explicit Chromium executable path")
    options = parser.parse_args()
    screenshots = ROOT / "docs/screenshots"
    screenshots.mkdir(parents=True, exist_ok=True)
    recordings = ROOT / "docs/recordings"
    recordings.mkdir(parents=True, exist_ok=True)
    checks = []
    errors = []
    console_errors = []
    captures = []
    with tempfile.TemporaryDirectory() as temporary:
        tmp = Path(temporary)
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "ticketdesk",
                "serve",
                "--port",
                "8766",
                "--db",
                str(tmp / "qa.sqlite"),
            ],
            cwd=ROOT,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            for _ in range(60):
                try:
                    with urlopen("http://127.0.0.1:8766/api/workbench", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("Preview server did not start")
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    channel=options.channel, executable_path=options.executable, headless=True
                )
                browser_name = f"{options.channel or 'Chromium'} {browser.version} via Playwright"
                context = browser.new_context(
                    viewport={"width": 1440, "height": 1120},
                    record_video_dir=str(tmp / "video"),
                    record_video_size={"width": 1440, "height": 1120},
                )
                page = context.new_page()
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.on(
                    "console",
                    lambda msg: msg.type == "error" and console_errors.append(msg.text),
                )
                page.goto("http://127.0.0.1:8766", wait_until="networkidle")

                def capture(name):
                    page.screenshot(
                        path=str(screenshots / name), full_page=True, animations="disabled"
                    )
                    captures.append(name)

                expect(page.locator("#current-price")).to_contain_text("32")
                checks.append("Initial official base price CAD32")
                expect(page.locator("#opponent-form")).to_contain_text("12–6, 2nd of 14")
                checks.append("Opponent's 2025-26 record is shown as demand context")
                expect(page.locator("#race")).to_contain_text("Season not started")
                page.locator('[data-event="6"]').click()
                expect(page.locator("#opponent-form")).to_contain_text("Weaker draw")
                page.locator('[data-event="0"]').click()
                checks.append("Weaker draws and the playoff race are shown on the calendar")
                capture("price-calendar.png")
                page.locator('[data-map="prices"]').click()
                expect(page.locator(".price-insight")).to_contain_text("40% less")
                expect(page.locator(".arena-svg .section.price.tier-0")).to_have_count(7)
                checks.append(
                    "Price-by-seat map shows recorded box-office tiers and the row-9 step"
                )
                page.locator(".section-detail").screenshot(
                    path=str(screenshots / "price-by-seat.png"), animations="disabled"
                )
                captures.append("price-by-seat.png")
                page.locator('[data-map="offer"]').click()
                expect(page.locator(".buy-verdict")).to_contain_text("94.5%")
                page.locator("#buy-resale").fill("57")
                expect(page.locator(".buy-verdict")).to_contain_text("81.6%")
                page.locator("#buy-reset").click()
                expect(page.locator("#buy-resale")).to_have_value("49.20")
                checks.append("Buy-or-pass uses the observed checkout fees and the box-office cap")
                expect(page.locator("#watch-summary")).to_contain_text("above the box office")
                expect(page.locator("#watch tr").first).to_contain_text("StubHub")
                checks.append(
                    "Market watch lists the logged checks for the selected game, newest first"
                )
                page.wait_for_timeout(1600)
                page.locator("#as-of").fill("2026-12-14")
                page.locator("#as-of").dispatch_event("change")
                expect(page.locator("#current-price")).to_contain_text("36")
                checks.append("Game-week Monday changes real primary base to CAD36")
                page.wait_for_timeout(1200)
                page.locator("#as-of").fill("2026-12-19")
                page.locator("#as-of").dispatch_event("change")
                expect(page.locator("#current-price")).to_contain_text("39")
                checks.append("Game-day precedence changes base to CAD39")
                capture("game-day-pricing.png")
                page.wait_for_timeout(1200)
                page.locator("#as-of").fill("2026-11-25")
                page.locator("#as-of").dispatch_event("change")
                page.locator('[data-tab="inventory"]').click()
                expect(page.locator(".result-price")).to_contain_text("51.50")
                expect(page.locator("#stress-note")).to_contain_text("holds and escalates")
                expect(page.locator(".stress-grid tbody tr").last.locator("td.loss")).to_have_count(
                    2
                )
                checks.append(
                    "Market-moves grid re-runs the policy: hold far out, follow near the game"
                )
                capture("inventory-review.png")
                page.wait_for_timeout(1500)
                page.locator("#sensitivity").locator("..").locator("summary").click()
                expect(page.locator("#sensitivity")).to_be_visible()
                page.wait_for_timeout(1000)
                # A delayed response must not enable saving an unseen review.
                delayed = []

                def delay_review(route):
                    time.sleep(0.25)
                    route.continue_()
                    delayed.append(True)

                page.route("**/api/review", delay_review)
                page.evaluate(
                    """() => { document.querySelector('#review-form').requestSubmit(); setTimeout(() => { const input = document.querySelector('#unit-cost'); input.value = '37'; input.dispatchEvent(new Event('input', {bubbles:true})); }, 25); }"""
                )
                page.wait_for_timeout(450)
                expect(page.locator("#decision-form button")).to_be_disabled()
                checks.append("Changed inputs invalidate in-flight review and disable save")
                page.unroute("**/api/review", delay_review)
                page.locator("#unit-cost").fill("36")
                page.locator("#review-form button").click()
                expect(page.locator("#decision-form button")).to_be_enabled()
                page.locator("#decision-note").fill(
                    "Practice review: two all-in comparable quotes support CAD51.50; retain the fee-adjusted floor and review ageing stock."
                )
                page.locator("#decision-form button").click()
                expect(page.locator("#saved-status")).to_contain_text("Decision #1 saved")
                checks.append("Saved reviewed inputs and rationale")
                page.locator('[data-case="3"]').click()
                expect(page.locator(".result-price")).to_contain_text("35.00")
                expect(page.locator(".below-cost")).to_be_visible()
                expect(page.locator("#ack-label")).to_be_visible()
                expect(page.locator("#review-clock")).to_contain_text("Dec 19, 2026")
                checks.append("Game-day salvage prices below cost at CAD35 and is labeled")
                page.evaluate("document.querySelector('details.sensitivity').open = true")
                capture("game-day-salvage.png")
                page.wait_for_timeout(1500)
                page.locator("#decision-note").fill(
                    "Practice review: six hours out, a C$36 market; recover cash before the seats expire."
                )
                page.locator("#decision-form button").click()
                expect(page.locator("#error")).to_contain_text("explicit acknowledgment")
                # The browser logs this intended 400 refusal; anything else still fails the run.
                refused = [e for e in console_errors if "status of 400" in e]
                assert len(refused) == 1, console_errors
                console_errors.remove(refused[0])
                checks.append("Below-cost acceptance is refused without acknowledgment")
                page.locator("#ack-below-cost").check()
                page.locator("#decision-form button").click()
                expect(page.locator("#saved-status")).to_contain_text("Decision #2 saved")
                checks.append("Acknowledged below-cost decision is saved")
                page.wait_for_timeout(1000)
                page.locator('[data-case="1"]').click()
                expect(page.locator(".result-price")).to_contain_text("Analyst review required")
                expect(page.locator("#disposition")).to_have_value("escalate")
                capture("cost-floor-conflict.png")
                page.wait_for_timeout(1500)
                page.locator('[data-case="2"]').click()
                expect(page.locator("#review-result")).to_contain_text("Review no comps")
                checks.append("Missing secondary evidence blocks reprice")
                page.wait_for_timeout(1200)
                # Real CSV import path, using a clearly marked fixture.
                fixture = json.loads((ROOT / "data/scenarios/practice.json").read_text())["cases"][
                    0
                ]
                out = io.StringIO()
                columns = [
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
                writer = csv.DictWriter(out, fieldnames=columns, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(fixture["quotes"])
                page.locator('[data-case="4"]').click()
                expect(page.locator(".result-price")).to_contain_text("56.00")
                expect(page.locator("#quotes")).to_contain_text("Different row")
                expect(page.locator("#quotes")).to_contain_text("USD $41.00")
                expect(page.locator(".demand-line")).to_contain_text("Colorado Mammoth: 12–6")
                expect(page.locator(".result-reasons")).to_contain_text("Box-office cap")
                checks.append("Real market check prices against the logged StubHub listing only")
                expect(page.locator(".research-line")).to_contain_text("Sweeting 2012")
                expect(page.locator(".research-line")).to_contain_text("Rascher et al. 2007")
                checks.append("Each review links its rules to the research behind them")
                capture("real-market-check.png")
                page.wait_for_timeout(1200)
                page.locator('[data-case="0"]').click()
                expect(page.locator(".result-price")).to_contain_text("51.50")
                page.locator("#quote-file").set_input_files(
                    {
                        "name": "practice-quotes.csv",
                        "mimeType": "text/csv",
                        "buffer": out.getvalue().encode(),
                    }
                )
                expect(page.locator("#import-status")).to_contain_text(
                    "2 user-supplied quotes imported"
                )
                expect(page.locator(".result-price")).to_contain_text("51.50")
                checks.append("CSV quote import checks and reviews both records")
                page.locator('[data-tab="log"]').click()
                expect(page.locator(".log-entry")).to_have_count(2)
                capture("decision-log.png")
                page.wait_for_timeout(1500)
                with page.expect_download() as download_info:
                    page.get_by_text("Export CSV", exact=True).click()
                download = download_info.value
                download.save_as(str(tmp / "export.csv"))
                exported = list(csv.DictReader((tmp / "export.csv").open(encoding="utf-8-sig")))
                by_lot = {row["lot_id"]: row for row in exported}
                assert len(exported) == 2, exported
                assert by_lot["PAPER-001"]["suggested_cents"] == "5150"
                assert by_lot["PAPER-004"]["suggested_cents"] == "3500"
                assert by_lot["PAPER-004"]["below_cost"] == "True"
                checks.append("Audit CSV reconciles to displayed saved recommendation")
                page.reload(wait_until="networkidle")
                page.locator('[data-tab="log"]').click()
                expect(page.locator(".log-entry")).to_have_count(2)
                checks.append("Decisions survive page reload")
                page.locator('[data-tab="history"]').click()
                expect(page.locator(".history-row")).to_have_count(9)
                expect(page.locator("#history-summary")).to_contain_text("12,086")
                capture("attendance-history.png")
                page.wait_for_timeout(1800)
                page.locator('[data-tab="sources"]').click()
                expect(page.locator("#sources")).to_be_visible()
                expect(page.locator("#research-list tr")).to_have_count(7)
                expect(page.locator("#research-papers li")).to_have_count(7)
                checks.append("Sources tab lists the research behind every rule")
                page.locator(".research").scroll_into_view_if_needed()
                capture("research-behind-rules.png")
                page.wait_for_timeout(1200)
                video = page.video
                context.close()
                video_path = video.path()
                mobile = browser.new_context(
                    viewport={"width": 390, "height": 844},
                    is_mobile=True,
                    has_touch=True,
                    reduced_motion="reduce",
                )
                mp = mobile.new_page()
                mp.on("pageerror", lambda exc: errors.append(str(exc)))
                mp.goto("http://127.0.0.1:8766", wait_until="networkidle")
                assert mp.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                ), "Mobile page horizontally overflows"
                mp.screenshot(
                    path=str(screenshots / "mobile-calendar.png"),
                    full_page=True,
                    animations="disabled",
                )
                captures.append("mobile-calendar.png")
                checks.append("390px mobile viewport has no page overflow")
                mp.locator('[data-tab="inventory"]').click()
                expect(mp.locator(".result-price")).to_contain_text("51.50")
                assert mp.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                ), "Mobile inventory overflows"
                checks.append("Mobile inventory review works without horizontal page overflow")
                mobile.close()
                regression = browser.new_context()
                rp = regression.new_page()
                rp.goto("http://127.0.0.1:8766", wait_until="networkidle")
                rp.evaluate(
                    """() => { data.primary_prices[0].price_cents=3400; data.primary_prices[1].price_cents=3800; data.primary_prices[2].price_cents=4100; data.primary_prices[0].observed_at='2026-11-26T18:00:00Z'; data.primary_prices[0].row_rule='10+'; renderCalendar(); }"""
                )
                expect(rp.locator('[data-phase="advance"] strong')).to_have_text("C$34")
                expect(rp.locator('[data-phase="game_week"] strong')).to_have_text("C$38")
                expect(rp.locator(".calendar-footer span:nth-child(2) b")).to_have_text("20.6%")
                expect(rp.locator(".snapshot small")).to_contain_text("26 Nov 2026")
                expect(rp.locator(".offer-text h3 + p")).to_have_text("Rows 10 and above")
                checks.append(
                    "Refreshed source prices, row scope and timestamp update all derived labels"
                )
                regression.close()
                browser.close()
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-loglevel",
                        "error",
                        "-i",
                        str(video_path),
                        "-c:v",
                        "libx264",
                        "-preset",
                        "fast",
                        "-crf",
                        "24",
                        "-pix_fmt",
                        "yuv420p",
                        "-movflags",
                        "+faststart",
                        str(recordings / "walkthrough.mp4"),
                    ],
                    check=True,
                )
        finally:
            server.terminate()
            server.wait(timeout=10)
    assert not errors, errors
    assert not console_errors, console_errors
    evidence = {
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "browser": browser_name,
        "checks_passed": len(checks),
        "checks": checks,
        "page_errors": errors,
        "console_errors": console_errors,
        "recording_disclosure": "Automated walkthrough of the working local application, including labeled practice inputs. Not manual development footage.",
        "screenshots": [
            {"file": name, "sha256": hashlib.sha256((screenshots / name).read_bytes()).hexdigest()}
            for name in captures
        ],
    }
    (ROOT / "tests/browser-validation.json").write_text(
        json.dumps(evidence, indent=2) + "\n", encoding="utf-8"
    )
    (recordings / "README.md").write_text(
        "# Workbench recording\n\n[Watch the walkthrough](walkthrough.mp4).\n\nAutomated browser walkthrough of the working local application. It changes the pricing date, reviews labeled practice positions (including a game-day salvage that requires a below-cost acknowledgment), saves audit entries, imports quote CSV, and opens historical attendance. It does not show manual development, live resale listings, real purchases or completed sales. The recording uses an isolated disposable database.\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {"checks_passed": len(checks), "screenshots": len(captures), "page_errors": errors}
        )
    )


if __name__ == "__main__":
    main()
