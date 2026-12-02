# Calgary Ticket Pricing Desk

A sports ticket-pricing study built around Calgary Roughnecks schedules, published primary prices and NLL attendance records. Includes a working pricing-review app, an editable Excel workbook, Python/SQL analysis, and recorded demonstrations.

![Calgary home-game pricing calendar](docs/screenshots/price-calendar.png)

## Findings

Each one comes from real public prices or a simulation that runs the shipped pricing engine; the practice inventory is labeled as invented.

1. **Advance Endzone Plus seats are a pass for regular-season games.** A real checkout puts an advance seat at C$41.85 all-in. While the box office has seats, a buyer can pay C$49.20 there on game day, so resale is capped near that price; after 10% seller deductions the purchase only breaks even if 94.5% of tickets sell. Even at StubHub's C$57 asks it needs 81.6%. ([buy-or-pass panel](#what-it-does), [policy lab](reports/policy-lab.md))
2. **Seat location changes price by row, not just by section.** In sections 207 and 217–219, Ticketmaster lists rows 2–8 at C$65.95 and rows 9–15 at C$39.60 for the same game: one row back is 40% cheaper. That is why comparable quotes must match the lot's section and row. ([price by seat](docs/screenshots/price-by-seat.png))
3. **Once a ticket is held, its cost should not set the floor.** A fixed cost floor recovers C$6.78 of C$84 in a weak market because the lot never sells. The shipped floors step down as the game nears (C$25.78). A tested v3 candidate, which follows a market that has stayed below the floor for 48 hours, recovers C$48.75 while keeping below-cost sales at 2% in a strong market. ([policy lab](reports/policy-lab.md))
4. **The policy holds through a dip and moves late.** If comparable prices fall 20%, the desk escalates instead of cutting with 24 days to go. Inside 72 hours it cuts toward the market, up to 15% a review and no lower than break-even; inside 24 hours it follows below cost to recover cash, up to 35% a review. ([stress grid](docs/screenshots/inventory-review.png))

![Box-office price by seat](docs/screenshots/price-by-seat.png)

## Review the project

- **[Excel review workbook](reports/ticket-pricing-review.xlsx)** — change the review date to recalculate pricing phases and deadlines; a pricing-review sheet runs the repricing rules as live formulas against a competitor-quote tracker (edit a cost, ask or quote and it reprices); historical attendance and attributed source inputs.
- **[Recorded walkthrough](docs/recordings/walkthrough.mp4)** — actual automated browser interaction with the local app.
- **[Commercial review memo](reports/commercial-review.md)** — findings, pricing decisions and information needed before taking action.
- **[Policy lab](reports/policy-lab.md)** — is an advance seat a buy, and what each repricing policy recovers in a simulation that runs the shipped engine.
- **[Market log](data/market-log/README.md)** — hand-recorded real resale and box-office prices, charted against the published price steps.
- **[Research behind the rules](docs/RESEARCH.md)** — the published study behind each pricing rule, what it found, and where this project departs from it.
- **[Data sources and limitations](docs/DATA-SOURCES.md)** — source provenance, fee basis, timezone interpretation and refresh steps.
- **[Screenshot gallery](docs/SCREENSHOTS.md)** — calendar, inventory reviews, audit log, attendance and workbook.

## What it does

| Analyst task | Implementation |
|---|---|
| Monitor multiple events | Home-game calendar with review date, current published primary price and the next price-change deadline; a market-watch table of every logged box-office and resale check for the selected game |
| Evaluate seating inventory | Seating chart of the Saddledome (press, 100 and 200 levels, rows split at the Endzone Plus line; each lot's section and row marked) with a price-by-seat view of real box-office prices by section; four labeled paper positions with section, row, quantity, acquisition cost and buyer all-in asking price |
| Compare market quotes | CSV import; checks event, section, row, quantity, CAD currency, fee completeness, observation time and explicit comparability. A "real market check" case prices a lot against resale listings logged from StubHub and SeatGeek: only the fresh, same-row, CAD listing (C$57) is used and the lot is cut to C$56, while the others are rejected for row, section, currency and age |
| Make a pricing decision | Median qualified secondary quote less C$1, constrained by seller deductions, a ±15% adjustment limit and a floor that steps down as the event nears: cost + margin, then break-even inside 72 hours, then salvage inside 24 hours |
| Stress-test a decision | "If the market moves" grid re-runs the same policy with comparable prices moved −40% to +20% and the clock moved to 4 days, 2 days and 6 hours out |
| Flag difficult inventory | Age and event-proximity warnings; no-comparable and below-floor cases require review; below-cost game-day suggestions are labeled loss mitigation; a box-office cap alert when a suggestion sits above the box office's game-day all-in price while it still has seats (remaining inventory from the latest logged check before the review) |
| Explain the financial trade-off | Expected lot profit at explicit sale-probability assumptions; no fitted elasticity or claimed revenue uplift |
| Preserve accountability | Append-only SQLite decision log containing reviewed inputs, rationale, policy version and an input SHA-256; CSV export |
| Understand sports context | Nine official 2024–25 home results and attendances, labeled 2025–26 season context (6–12, missed playoffs, ~11,610 average at home, ~60% of capacity), each opponent's 2025–26 record with a stronger/weaker draw label, and the Roughnecks' playoff race against last season's 8-win line. Reviews of weaker-draw lots carry an alert; none of this changes a price |
| Advise the buying team | Buy-or-pass panel per game using an observed checkout (C$41.85 all-in per ticket): advance Endzone Plus seats need 94.5% sell-through at the box office's own game-day price, and 81.6% even at today's C$57 resale asks |
| Review policy outcomes | Simulator comparing hold, v1, v2, a v3 candidate (follow a market that stays below the floor for 48 hours) and no-floor policies across market scenarios and floor cutoffs |

### Observed data and practice inputs

The **schedule, published primary prices, scores and reported attendance are real public facts**. The included **inventory, acquisition costs, seller fees, comparison quotes and sale probabilities are invented practice inputs**, clearly labeled in the app and files. There are no private transactions, real trades or measured revenue gains.

| Source | Coverage | Basis |
|---|---:|---|
| [Calgary Roughnecks schedule](https://calgaryroughnecks.com/events/) | 18 games, including 9 home dates, 2026–27 | Snapshot retrieved 25 November 2026 |
| [Official Endzone Plus pricing](https://calgaryroughnecks.com/endzone-plus/) | 3 price phases, 8 eligible sections, rows 9+ | C$32 advance, C$36 from game-week Monday, C$39 on game day; **fees and taxes extra** |
| [NLL record book](https://www.nll.com/wp-content/uploads/2025/10/Record-Book-for-2025-26_Final.pdf#page=271) | 9 home regular-season games, 2024–25 | Scores and reported attendance, printed pages 271–272; not paid-ticket sales |
| [SeatData](https://seatdata.io/performers/calgary-roughnecks/) | 23 past Calgary home games, 2022–2024 | Final cheapest resale listing per game, transcribed by hand; currency and fee basis not stated, three obvious errors flagged |
| [Sweeting (2012), *Journal of Political Economy*](https://www.econ.umd.edu/sites/www.econ.umd.edu/files/pubs/SWEETING_PDECLINE_0112.pdf) | MLB resale on StubHub and eBay | Peer-reviewed evidence that resale sellers cut prices 40% or more as games approach |

The published base fare increases **21.9%** from advance to game day. That is an observed pricing rule, not an estimate of resale profit. The historical home sample averages **12,086 reported attendees** and has a **3–6 record**; it omits 2025–26 and must not be described as current form.

## Run locally

Python 3.10 or newer (CI runs 3.10 and 3.12). No API key, database service or paid account is required.

```sh
python -m pip install -r requirements.txt
python -m ticketdesk build
python -m ticketdesk serve
```

Open **http://127.0.0.1:8765**. The app binds only to the local machine and rejects requests whose `Host` is not `127.0.0.1` or `localhost` (DNS-rebinding protection), cross-origin POSTs and non-JSON bodies; responses carry a restrictive Content-Security-Policy. Reviewed decisions are stored in `runtime/decisions.sqlite`, which is ignored by Git. `--port 8767 --db runtime/another-review.sqlite` creates an isolated review session.

The default pricing-calendar date is **2026-11-25** for reproducibility. Change it in the app or workbook. Practice inventory reviews use the explicitly displayed timestamp **2026-11-25 18:00 UTC**; changing the calendar date does not silently rewrite quote timestamps or inventory history. For real quotes, `python -m ticketdesk serve --clock server` ignores client-supplied review times and reviews at the server's current UTC time; each saved decision records which clock was used.

## Reproduce the analysis

```sh
python scripts/build_historical_context.py
python -m ticketdesk build
python -m unittest discover -s tests -v
python scripts/policy_lab.py        # optional: needs numpy and matplotlib
```

The build uses committed factual inputs, writes the calendar CSV and review JSON, and creates a local SQLite calendar table. It does not make network requests. The historical extract is manually reviewed source transcription; its builder validates and reconciles those facts rather than claiming to download a blocked PDF.

To deliberately refresh the two public team pages:

```sh
python scripts/fetch_sources.py
python -m ticketdesk build
```

Inspect changed schedule/pricing semantics before accepting refreshed outputs. The workbook and screenshot evidence remain dated snapshots until rebuilt:

```sh
python -m pip install -r requirements-dev.txt
python scripts/build_workbook.py                 # needs LibreOffice for formula checks and previews
python -m playwright install chromium
python scripts/capture_workbench.py              # or --channel msedge / --channel chrome
```

The workbook builder uses openpyxl. Its checks recalculate every formula in headless LibreOffice at several review dates; the file also tells Excel to recalculate fully on open. Native Excel execution is not part of automated testing.

## Quote import contract

Use [the CSV header template](data/templates/quotes.csv). Prices are **integer CAD cents per ticket, buyer all-in**, and quantity means tickets available together in the quoted row. `comparable=true` is an analyst assertion; matching row text alone cannot establish seat quality. Include only quotes you are authorized to use. No marketplace scraper is included.

Required columns: `quote_id,event_id,section,row,currency,quantity,price_cents,channel,fee_basis,comparable,observed_at`.

The review rejects observations over 24 hours old (6 hours on game day) or dated after the review timestamp, conflicting currencies, incomplete fee bases, duplicate quote IDs and mismatched seats/events. Only qualified secondary quotes drive the suggested price. Primary prices remain context because the official offer excludes fees and taxes. See [the decision policy](docs/METHODOLOGY.md) for calculation examples and assumptions.

## Validation and evidence

- 79 Python tests cover price/date boundaries, fee floors, the perishable floor schedule and its tier boundaries, exact money calculations, stale or incomparable quotes, blocked and below-cost decisions, CSV import edge cases (Excel BOM, non-ASCII digits, formula injection), host/origin checks, the HTTP service and audit-log immutability, plus the buy-side arithmetic, simulator calibration, market-log and seat-price validation, the stress grid, the v3 persistence rule, the provenance of the real-market quotes, the market-log command, draw labels, the playoff-race arithmetic, the box-office cap check and the research citation for every floor tier.
- 25 workbook checks recalculate the delivered formulas in LibreOffice across phase boundaries, blank and typed-text review dates, the last copied row, historical statistics and source fares, and confirm the pricing-review sheet reaches the engine's action, suggested price and floor for every lot and counts exactly the quotes the engine counts. [Workbook evidence](tests/workbook-validation.json)
- 24 browser checks exercise date controls, opponent context and the playoff race, demand context in reviews, the real market check, the price-by-seat map, the buy-or-pass panel, market watch, the market-moves grid, research links in reviews and on the sources tab, all four inventory cases, the below-cost acknowledgment, an in-flight input change, quote import, decision persistence/export, a 390px mobile layout, and zero page or console errors. [Browser evidence](tests/browser-validation.json)
- [GitHub Actions](.github/workflows/test.yml) runs the suite on Python 3.10 and 3.12, checks formatting with Black and verifies that every generated data and report file is reproduced byte-for-byte. It does not claim native Excel testing.

Screenshots show actual app renders or the delivered workbook rendered by LibreOffice. The video is an **automated demonstration**, not a recording of manual development or live trading. [Recording disclosure](docs/recordings/README.md)

## Project structure

```text
data/        Attributed public facts, provenance, CSV template, labeled practice cases
ticketdesk/  Python calendar, review policy, deterministic build and loopback HTTP service
sql/         Append-only review schema and review_outcomes SQL view
web/         Responsive local workbench; no build step. Barlow fonts bundled (SIL OFL, web/fonts/OFL.txt)
reports/     Excel workbook, calendar CSV, commercial memo and build evidence
tests/       Unit/integration tests and workbook/browser validation evidence
docs/        Source notes, method, screenshots and recorded walkthrough
scripts/     Public-source refresh, workbook build/verification and browser capture
```

## Portfolio description

**Sports Ticket Pricing & Inventory Analysis — Python, SQL, Excel**

- Built a Calgary sports-ticket pricing workbench using official schedules, published seating-price rules and historical NLL attendance records.
- Implemented fee-aware pricing guardrails with a perishable-inventory floor schedule, comparable-quote validation and an auditable inventory-review workflow using explicitly labeled practice holdings.
- Produced an editable Excel pricing calendar, commercial decision memo and reproducible tests, with source attribution and clear limits on demand and revenue claims.

Independent portfolio project. No team, league or ticket-marketplace affiliation. The MIT licence applies to original code; third-party source materials retain their publishers' rights.
