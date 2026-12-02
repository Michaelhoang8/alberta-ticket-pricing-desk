# Market log (real observations)

Hand-recorded prices seen on public ticket pages for the 2026–27 Calgary home games. These are **real observations**, unlike the practice quotes. Record them by hand; do not scrape marketplaces (their terms forbid it).

**Status:** logging ran from 30 November to 2 December 2026 and is closed; the file is a dated snapshot. The routine below is how to resume it.

## Routine (about 10 minutes, twice a day)

For the next home games (start with `cgy-20261219-colorado` and `cgy-20270102-halifax`):

1. **Resale (secondary):** on each marketplace you check, filter to sections 205–207 and 217–221 and record the cheapest listing you see per section group, plus one row 9+ listing in section 205 or 219 if shown. Use the price the buyer pays including fees (turn on "show prices with fees" / all-in pricing).
2. **Box office (primary):** once a day, start a Ticketmaster checkout for one Endzone Plus seat and stop before paying. Record the base price and the all-in total including fees and tax. This is the one fact the project is missing: what the primary fee actually is.
3. Count roughly how many resale listings show for the section (`listings_in_section`) if the page shows it.

## Columns

| Column | Example | Meaning |
|---|---|---|
| observed_at_local | 2026-12-01 18:30 | Calgary time you looked |
| event_id | cgy-20261219-colorado | from `data/processed/events.json` |
| channel | secondary / primary | resale or box office |
| source | Ticketmaster resale, StubHub, SeatGeek, Ticketmaster | where you saw it |
| section, row | 219, 12 | as listed; leave row blank if hidden |
| quantity | 2 | tickets available together |
| all_in_cents | 4150 | per ticket, buyer pays, incl. fees (C$41.50) |
| base_cents | 3200 | primary only: price before fees and tax |
| listings_in_section | 6 | optional |
| notes | "promo night", "only 2 listings" | anything unusual |

## Logging a check

Use the command rather than editing the CSV. It checks the event exists and hasn't started, that prices are sensible, that a USD price comes with the rate you converted at (the original is kept in the note), that a box-office check includes its base price, and that the same check isn't logged twice. If anything is wrong, nothing is written.

```sh
# Cheapest Endzone Plus resale on StubHub, shown in US dollars
python scripts/market_log.py add --event cgy-20261219-colorado --source StubHub \
    --section 205 --row 10 --price 41 --currency USD --fx 1.39 --listings 337

# No resale listed on Ticketmaster
python scripts/market_log.py add --event cgy-20261219-colorado --source "Ticketmaster resale" \
    --section "205-207 and 217-221" --none

# Box office, from a checkout opened and closed without buying
python scripts/market_log.py add --event cgy-20261219-colorado --channel primary \
    --source Ticketmaster --section 205 --row 9 --price 41.85 --base 32 --listings 54
```

Chart it with `python scripts/market_log.py`.
