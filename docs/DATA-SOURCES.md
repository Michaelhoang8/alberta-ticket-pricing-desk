# Data sources and boundaries

The project uses factual records from the Calgary Roughnecks and the National Lacrosse League. The committed inputs contain dates, matchups, published prices, scores, reported attendance, source links, and provenance. Full source pages, PDF pages, team logos, photographs, and marketing copy are not redistributed. No open-data licence is asserted for these third-party facts; the repository's code licence does not grant rights to the publishers' materials. This is an independent portfolio demonstration, with no team or league affiliation.

| Source | Included facts | Meaning |
| --- | --- | --- |
| [Calgary Roughnecks schedule](https://calgaryroughnecks.com/events/) | 18 scheduled games for 2026-27, including nine home games; date, displayed start time, opponent, published ticket link | A retrieved schedule snapshot, not a promise that times or availability remain unchanged |
| [Calgary Roughnecks Endzone Plus](https://calgaryroughnecks.com/endzone-plus/) | Eight eligible sections, rows 9+, three published price phases | Primary face value per seat: CAD 32 in advance, CAD 36 from game-week Monday, CAD 39 on game day; fees and taxes excluded |
| [NLL 2026 Record Book](https://www.nll.com/wp-content/uploads/2025/10/Record-Book-for-2025-26_Final.pdf#page=271), printed pages 271-272 | Nine Calgary home regular-season results and reported attendance for the 2025 season | Historical context only; not ticket sales, realized revenue, or a measure of current demand |

## Refreshing the public schedule and prices

Run `python scripts/fetch_sources.py` from the project directory. The script makes two HTTPS reads of the team's public pages, validates the expected fields, and writes these artifacts only after parsing succeeds:

- `data/processed/events.json`: normalized events, source links, retrieval timestamp, and venue time interpretation.
- `data/processed/primary_prices.json`: published price rules in integer CAD cents, section eligibility, and fee basis.
- `data/raw/source_facts.json`: minimal factual extracts supporting the transformation.
- `data/source_manifest.json`: source URLs, retrieval timestamp, response byte counts, SHA-256 response hashes, and coverage counts.

On Windows, install the IANA timezone package with `python -m pip install tzdata` if the environment does not provide timezone data. No API key is required. The parser fails when required markup or pricing semantics change; a future site redesign requires review rather than silently emitting guesses. `--season` records a reviewed effective season. The price page does not print an explicit effective season inside the rate table, so 2026-27 is inferred from the page navigation and current schedule and marked accordingly. `--html-dir` can replay locally retained source responses; that manifest labels the run as an offline replay.

The page's eligible sections are 205, 206, 207, 217, 218, 219, 220, and 221, all rows 9 and above. This does not describe every seat or every pricing category in the arena. The scheduled increase is a published rule, not an empirically estimated demand response. Game-week Monday is interpreted as the Monday of the event's calendar week; game-day pricing takes precedence on that date.

## Time and venue interpretation

The schedule shows dates and times without an explicit timezone label on each event card. Home times are interpreted in `America/Edmonton` at the Calgary venue, and this derivation is recorded in `time_basis`. The app's deadline calculations must use the Calgary local date. Away times are retained as displayed, while their timezone, UTC start and venue remain null because they were not established by this source. Home venue naming is normalized to Scotiabank Saddledome; the league also uses the sponsorship name WestJet Field at Scotiabank Saddledome. All nine current home cards display 7:00 PM. Confirm event timing with the linked official ticket page before a real operational decision.

## Historical context

`data/raw/historical_home_results.json` contains nine reviewed factual rows transcribed from the official record book's 2025 season results. `python scripts/build_historical_context.py` validates those rows, reconciles them to the published 3-6 Calgary home record, and produces `data/processed/historical_context.json` and `data/historical_manifest.json`.

The PDF was readable through the web document reader, but a direct automated download returned HTTP 403. The project therefore records a hash of its curated input, **not a claimed hash of the source PDF**, and does not attempt to bypass the restriction. Source page references are retained for review. Historical rows do not refresh through the public-page fetcher. The source calls this the 2025 season; normalized records use 2024-25 because the first included game occurred in December 2024. The home sample excludes the away playoff game. Scores and reported attendance are separate fields: attendance does not reveal how many tickets were paid, complimentary, returned, resold, or available in a given section.

These nine games are useful for inspecting attendance variation and prior home results. They cannot establish price elasticity, support a reliable opponent-level demand model, or validate revenue uplift. They also omit the 2025-26 season, so they must not be labeled current form.

## Inventory and secondary-market boundary

Neither public source supplies row-level owned inventory, purchase cost, recent sell-through, actual transactions, or secondary-market prices. Any included paper inventory, quote examples, or scenario outcomes are demonstration inputs and must retain their scenario labels. Authorized imports can supply those fields later. A primary face-value reference excluding taxes and fees cannot be compared directly with an all-in resale quote without normalizing the basis. Missing fees, stale observations, and unknown inventory remain explicit uncertainties rather than assumed zeroes.
