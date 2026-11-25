# Calgary Ticket Pricing Desk

A sports ticket-pricing study built around Calgary Roughnecks schedules, published primary prices and NLL attendance records. Includes a working pricing-review app, an editable Excel workbook, Python/SQL analysis, and recorded demonstrations.

![Calgary home-game pricing calendar](docs/screenshots/price-calendar.png)

## Review the project

- **[Excel review workbook](reports/ticket-pricing-review.xlsx)** — change the review date to recalculate pricing phases and deadlines; inspect historical attendance and attributed source inputs.
- **[Recorded walkthrough](docs/recordings/walkthrough.mp4)** — actual automated browser interaction with the local app.
- **[Commercial review memo](reports/commercial-review.md)** — findings, pricing decisions and information needed before taking action.
- **[Data sources and limitations](docs/DATA-SOURCES.md)** — source provenance, fee basis, timezone interpretation and refresh steps.
- **[Screenshot gallery](docs/SCREENSHOTS.md)** — calendar, inventory reviews, audit log, attendance and workbook.

## What it does

| Analyst task | Implementation |
|---|---|
| Monitor multiple events | Home-game calendar with review date, current published primary price and the next price-change deadline |
| Evaluate seating inventory | Three labeled paper positions with section, row, quantity, acquisition cost and buyer all-in asking price |
| Compare market quotes | CSV import; checks event, section, row, quantity, CAD currency, fee completeness, observation time and explicit comparability |
| Make a pricing decision | Median qualified secondary quote less C$1, constrained by seller deductions, a contribution-margin floor and a ±15% adjustment limit |
| Flag difficult inventory | Age and event-proximity warnings; no-comparable and below-floor cases require review |
| Explain the financial trade-off | Expected lot profit at explicit sale-probability assumptions; no fitted elasticity or claimed revenue uplift |
| Preserve accountability | Append-only SQLite decision log containing reviewed inputs, rationale, policy version and an input SHA-256; CSV export |
| Understand sports context | Nine historical Calgary home results and reported attendances; kept separate from current demand assumptions |

### Observed data and practice inputs

The **schedule, published primary prices, scores and reported attendance are real public facts**. The included **inventory, acquisition costs, seller fees, comparison quotes and sale probabilities are invented practice inputs**, clearly labeled in the app and files. There are no private transactions, real trades or measured revenue gains.

| Source | Coverage | Basis |
|---|---:|---|
| [Calgary Roughnecks schedule](https://calgaryroughnecks.com/events/) | 18 games, including 9 home dates, 2026–27 | Snapshot retrieved 25 November 2026 |
| [Official Endzone Plus pricing](https://calgaryroughnecks.com/endzone-plus/) | 3 price phases, 8 eligible sections, rows 9+ | C$32 advance, C$36 from game-week Monday, C$39 on game day; **fees and taxes extra** |
| [NLL record book](https://www.nll.com/wp-content/uploads/2025/10/Record-Book-for-2025-26_Final.pdf#page=271) | 9 home regular-season games, 2024–25 | Scores and reported attendance, printed pages 271–272; not paid-ticket sales |

The published base fare increases **21.9%** from advance to game day. That is an observed pricing rule, not an estimate of resale profit. The historical home sample averages **12,086 reported attendees** and has a **3–6 record**; it omits 2025–26 and must not be described as current form.

## Run locally

Python 3.12 or newer. No API key, database service or paid account is required.

```sh
python -m pip install -r requirements.txt
python -m ticketdesk build
python -m ticketdesk serve
```

Open **http://127.0.0.1:8765**. The app binds only to the local machine. Reviewed decisions are stored in `runtime/decisions.sqlite`, which is ignored by Git. `--port 8767 --db runtime/another-review.sqlite` creates an isolated review session.

The default pricing-calendar date is **2026-11-25** for reproducibility. Change it in the app or workbook. Practice inventory reviews use the explicitly displayed timestamp **2026-11-25 18:00 UTC**; changing the calendar date does not silently rewrite quote timestamps or inventory history.

## Reproduce the analysis

```sh
python scripts/build_historical_context.py
python -m ticketdesk build
python -m unittest discover -s tests -v
```

The build uses committed factual inputs, writes the calendar CSV and review JSON, and creates a local SQLite calendar table. It does not make network requests. The historical extract is manually reviewed source transcription; its builder validates and reconciles those facts rather than claiming to download a blocked PDF.

To deliberately refresh the two public team pages:

```sh
python scripts/fetch_sources.py
python -m ticketdesk build
```

Inspect changed schedule/pricing semantics before accepting refreshed outputs. The current workbook and screenshot evidence remain dated snapshots until rebuilt. The workbook builder, `scripts/build_workbook.mjs`, uses the Codex bundled `@oai/artifact-tool`; set `ARTIFACT_NODE_ROOT` to the runtime's Node package directory. That authoring runtime is not required to open or edit the delivered `.xlsx` in Excel. Workbook calculation and export/reimport were tested in Artifact Tool; native Excel execution was not tested.

## Quote import contract

Use [the CSV header template](data/templates/quotes.csv). Prices are **integer CAD cents per ticket, buyer all-in**, and quantity means tickets available together in the quoted row. `comparable=true` is an analyst assertion; matching row text alone cannot establish seat quality. Include only quotes you are authorized to use. No marketplace scraper is included.

Required columns: `quote_id,event_id,section,row,currency,quantity,price_cents,channel,fee_basis,comparable,observed_at`.

The review rejects observations over 24 hours old or dated after the review timestamp, conflicting currencies, incomplete fee bases, duplicate quote IDs and mismatched seats/events. Only qualified secondary quotes drive the suggested price. Primary prices remain context because the official offer excludes fees and taxes. See [the decision policy](docs/METHODOLOGY.md) for calculation examples and assumptions.

## Validation and evidence

- 32 Python tests cover price/date boundaries, fee floors, exact money calculations, stale or incomparable quotes, blocked decisions, CSV validation, the HTTP service and audit-log immutability.
- 17 workbook checks cover date changes, empty/invalid inputs, copied formulas, source reconciliation and exported-workbook recalculation.
- Browser checks exercise date controls, all three inventory cases, an in-flight input change, quote import, decision persistence/export and a 390px mobile layout. [Browser evidence](tests/browser-validation.json)
- [GitHub Actions](.github/workflows/test.yml) reruns the Python suite and verifies deterministic build outputs. It does not claim native Excel testing.

Screenshots show actual app renders or the actual workbook rendered with Artifact Tool. The video is an **automated demonstration**, not a recording of manual development or live trading. [Recording disclosure](docs/recordings/README.md)

## Project structure

```text
data/        Attributed public facts, provenance, CSV template, labeled practice cases
ticketdesk/  Python calendar, review policy, deterministic build and loopback HTTP service
sql/         Append-only review schema and review_outcomes SQL view
web/         Responsive local workbench; no frontend dependency or build step
reports/     Excel workbook, calendar CSV, commercial memo and build evidence
tests/       Unit/integration tests and workbook/browser validation evidence
docs/        Source notes, method, screenshots and recorded walkthrough
scripts/     Public-source refresh, workbook authoring and browser capture
```

## Portfolio description

**Sports Ticket Pricing & Inventory Analysis — Python, SQL, Excel**

- Built a Calgary sports-ticket pricing workbench using official schedules, published seating-price rules and historical NLL attendance records.
- Implemented fee-aware pricing guardrails, comparable-quote validation and an auditable inventory-review workflow using explicitly labeled practice holdings.
- Produced an editable Excel pricing calendar, commercial decision memo and reproducible tests, with source attribution and clear limits on demand and revenue claims.

Independent portfolio project. No team, league or ticket-marketplace affiliation. The MIT licence applies to original code; third-party source materials retain their publishers' rights.
