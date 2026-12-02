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

## 2025–26 season context

`data/raw/season_context.json` adds season-level context for the most recent season: 6–12, 3–6 at home, 11th, missed playoffs; 104,489 total home attendance over nine games (about 11,610 per game) against a 7,985 league average; Saddledome capacity 19,289. These come from secondary sources (Wikipedia's 2026 NLL season page and team/news releases) and are labeled `secondary`. The published table's average (11,650) does not equal its own total divided by nine; the computed figure is used and the discrepancy is recorded. Per-game 2025–26 attendance was not available from an official source and is not modeled.

## Opponents' 2025–26 records

`data/raw/nll_standings_2025_26.json` holds the final 2025–26 regular-season standings for all 14 NLL teams (wins, losses, rank and postseason result), transcribed from the [2026 NLL season](https://en.wikipedia.org/wiki/2026_NLL_season) page on 2 December 2026. Vancouver was the top seed at 13–5; Toronto won the title over Halifax; Calgary finished 11th at 6–12. Teams level on record are ranked in the source's order. The calendar shows each home opponent's line as demand context. It is not a pricing input: in this building, attendance moved more with promotions than with form, and the box office's own prices cap resale.

`data/raw/roughnecks_form_2026_27.json` holds the Roughnecks' current-season record, entered by hand from nll.com after each game (0–0 on 2 December; the first game is 4 December at Halifax), with last season's playoff line of 8 wins.

## Past resale prices and published research

`data/raw/seatdata_final_get_in.json` transcribes the "Final Get-In" values that SeatData's public performer page shows for 23 past Calgary home games (2022–2024), retrieved 1 December 2026. Final get-in is the last recorded cheapest resale listing anywhere in the building. The page does not state the currency, whether fees are included or when the value was observed, so the figures are directional only and are never used as comparables. Regular-season values under $5 or over three times the regular-season median are flagged as likely errors; a test checks that the published summary follows from the rows and that rule. Per-day price history sits behind SeatData's paid account and was not used. No marketplace was scraped.

Sweeting, "Dynamic Pricing Behavior in Perishable Goods Markets: Evidence from Secondary Markets for Major League Baseball Tickets," *Journal of Political Economy* 120(6), 2012, is cited for the finding that resale sellers cut prices 40% or more as an event approaches.

## Section map

The workbench draws its own seating chart of the arena; it is not to scale and no third-party seat-map artwork is copied. The 200 level follows the venue's [seating map page](https://www.scotiabanksaddledome.com/?p=2102): sections 208–216 are on the east side and 221–228 with 201–203 on the west side, which places 204–207 and 217–220 at the two ends; numbering runs in order around the bowl. The venue doesn't publish 100-level or press-level positions, so those come from third-party seating charts (for example RateYourSeats' Saddledome chart): 107–112 along the east side, 119–122 and 101 along the west side, 102–106 and 113–118 at the ends, press-level PL10–PL18 above the east side and PL1–PL9 above the west side, with PL9 and PL10 at the same end. On 1 December 2026 every 100-, 200- and press-level position was checked against the section positions in Ticketmaster's seating map for the 19 December game; they matched once the west press boxes were reversed. Ticketmaster labels 203 and 204 as the Student Zone. Only the layout facts were taken; the drawing is original. Rows run outward from the floor, about 24 per terrace section as described by third-party seating guides (corner sections run to about 26; the venue doesn't publish row counts). A dashed line marks row 9, where the Endzone Plus band begins, and each inventory lot marks its own section and row. Individual seats aren't drawn, because no source gives seat counts per row.

## Seat prices (real observations)

`data/market-log/seat-prices.csv` holds prices by section for the 19 December game, read by hand on 1 December 2026 from one view of each public event page (Ticketmaster sorted by price high-to-low and low-to-high, StubHub's default list). No marketplace was scraped. Ticketmaster prices are listed per ticket including the service fee and GST, before the C$4.50 order fee; StubHub prices are all-in. `band` says which part of a 200-level section a price covers: `front` is rows below 9, `back` is row 9 and up (the Endzone Plus rows), `all` is one price for the section.

What it shows: the box office has three adult price levels for this game, C$98.42 (lower-bowl sections 115–117 and 119–122), C$65.95 (lower-bowl 102–106 and the 200-level sides) and C$39.60 (Endzone Plus). In sections 207 and 217–219, rows 2–8 are C$65.95 and rows 9–15 are C$39.60, so one row back costs 40% less. StubHub's cheapest Endzone Plus resale was C$57 in row 10 and C$60 in row 9. Sections not seen in either sorted view (101, 107–114, 118, 203, 222–228 and the front rows of 204–206 and 220–221) are shown as not checked rather than guessed. The workbench's "Price by seat" map draws these values; the pricing engine does not use them, and comparable quotes must still match the lot's section and row.

## Market log (real observations)

`data/market-log/observations.csv` holds prices read from public event pages for the 19 December game on 30 November 2026, one page view per site and no automated collection ([routine](../data/market-log/README.md)). Ticketmaster: a box-office checkout for two Endzone Plus seats was opened to read the price breakdown and closed without reserving (face value C$33.60 = C$32 + 5% GST, C$6.00 service fee per ticket, C$4.50 order fee). Ticketmaster offered no resale ticket type for the game. SeatGeek (US site) and StubHub priced the game in US dollars per the pages' own `priceCurrency` field; values were converted at about 1.38 CAD/USD, and because the rates found ranged from 1.35 to 1.41 and were undated, each row records the range. SeatGeek's Canadian site returned a bot check and was not used.

Two discrepancies were noted: Ticketmaster labels section 204 as Endzone Plus, while the team's offer page lists only 205–207 and 217–221 (the engine follows the offer page); and the three sites display different start times for the same game (6, 7 and 9 p.m.), consistent with time-zone display. The official start is 7:00 p.m. Calgary time.

A second check on 1 December found the 19 December box office unchanged (54 Endzone Plus pairs at C$39.60 listed) and a new "Me + 3" four-ticket offer of up to 25% off; StubHub now priced that game in Canadian dollars (C$57 in row 10). The same day the 2 January game showed 52 box-office pairs, no Ticketmaster resale, and StubHub asks of US$41 in row 10; StubHub's own C$57 and US$41 for matching listings imply about 1.39 CAD/USD, while published November 2026 rates ran 1.41 to 1.43, so that row records C$57 to C$59. SeatGeek returned a bot check on 1 December and was not used.

A final check on 2 December, the day before the logging stopped, found both games' Endzone Plus seats still listed at C$39.60 and still no Ticketmaster resale. StubHub's cheapest Endzone Plus ask held at C$57 for 19 December (listings down from 337 to 326) and US$41 for 2 January (337 to 340). Box-office pairs were not recounted that day, because the Ticketmaster list loads in pages and counting it fully would mean automated scrolling; the box-office cap therefore uses the 1 December counts. The log closes with this check: it is a dated snapshot, not a live feed.

`scripts/market_log.py` estimates later box-office steps as base × 1.05 plus the observed flat fees, since those fees don't scale with price.

## Real market check

The fifth inventory case prices a paper lot (section 205, row 10, Dec 19, bought at the real C$41.85 box-office price) against five resale listings copied from the market log as they were seen: three StubHub listings from 1 December in Canadian dollars and the 30 November StubHub and SeatGeek listings in US dollars. The review uses only the Dec 1 listing in the lot's own section and row; the others are rejected as a different row, a different section, or non-CAD and over 24 hours old. A test checks every quote against its row in the log. The holding, cost assumptions and asking price are still practice inputs.

## Inventory and secondary-market boundary

Neither public source supplies row-level owned inventory, purchase cost, recent sell-through, actual transactions, or secondary-market prices. Any included paper inventory, quote examples, or scenario outcomes are demonstration inputs and must retain their scenario labels. Authorized imports can supply those fields later. A primary face-value reference excluding taxes and fees cannot be compared directly with an all-in resale quote without normalizing the basis. Missing fees, stale observations, and unknown inventory remain explicit uncertainties rather than assumed zeroes.
