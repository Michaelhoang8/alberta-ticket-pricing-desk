# Pricing review policy

Each rule below traces to published research; see [Research behind the rules](RESEARCH.md). The papers give the reasoning, and the thresholds are this project's own choices.

## Units and price basis

All engine money is **integer CAD cents per ticket**. Inventory `asking_price_cents` and comparison `price_cents` mean buyer all-in totals. `seller_fee_bps` is an explicit assumption for **all deductions between that buyer total and seller proceeds**. It is not a claim about any marketplace's fee schedule. One basis point is 0.01%.

The team's published Endzone Plus price is a different basis: base fare before fees and taxes. The engine never substitutes C$32 for an all-in comparable. Missing fees are not silently treated as zero. A source quote marked `fee_basis=all_in` asserts that its full checkout basis has been established.

## Review sequence

1. Validate the lot, CAD currency, positive integer quantity, prices, UTC dates and a seller-fee-plus-margin rate below 100%.
2. Stop pricing when the event has started. Validate that the lot belongs to the supplied event.
3. Exclude duplicate quote IDs and quotes that fail event/section/row matching, available-together quantity, explicit comparability, all-in basis, currency or timestamp checks. Exactly the tier's age limit is eligible; older is stale (24 hours normally, 6 hours inside the final day). Future observations are excluded.
4. Calculate the median of qualified **secondary** quotes, rounding an exact half-cent away from zero. Primary observations remain context.
5. Propose median less C$1, then constrain the proposal to the change band around the current asking price (+15%; −15%, or −35% inside the final 24 hours) and the time-tiered floor below. Price-band rounding stays inside the permitted interval.
6. If the constraints conflict, or the secondary median is below the floor, return `MANUAL_REVIEW` with no suggested price. Missing secondary evidence returns `REVIEW_NO_COMPS`. A suggestion below break-even is returned with `below_cost: true` and a loss-mitigation warning.
7. Present the result and warnings to the analyst. Save only the exact reviewed input snapshot, the analyst's disposition and rationale. Accept is blocked for incomplete/closed/conflicting reviews; holding or escalation remains available.

Quotes are offers, not sales. The rule is a reproducible review aid, not a calibrated price optimizer. A ±15% band and C$1 undercut are explicit demonstration policies, not empirically optimal choices.

## Cost floor

Minimum contribution margin is expressed relative to buyer all-in revenue:

```text
contribution margin = (buyer all-in price − seller deductions − acquisition cost)
                      / buyer all-in price

floor cents = ceil(cost cents × 10,000 / (10,000 − fee bps − margin bps))
```

For a practice seat costing C$36 with 10% total deductions and a 5% minimum margin, the floor is `ceil(3600 × 10000 / 8500) = 4236` cents. Two practice comparables at C$51 and C$54 yield a C$52.50 median and a C$51.50 candidate. That price meets the C$42.36 floor and the ±15% band around C$55.

If both seats sell at that candidate, lot proceeds after assumed deductions are C$92.70 against C$72 acquisition cost: **C$20.70 conditional profit**. This is arithmetic under practice assumptions, not realized revenue.

## Perishable floor schedule (policy-v2)

A ticket is worth nothing once the event starts, and its acquisition cost is spent whether or not it sells. A fixed cost-plus-margin floor would hold out for a margin until the inventory expires, which is the sunk-cost fallacy. The floor therefore steps down by hours remaining:

| Hours to start | Tier | Floor | Max decrease | Quote age limit |
|---|---|---|---|---|
| more than 72 | `standard` | cost + margin: `ceil(cost × 10,000 / (10,000 − fee − margin))` | 15% | 24 h |
| more than 24, up to 72 | `break_even` | cost recovered after deductions: `ceil(cost × 10,000 / (10,000 − fee))` | 15% | 24 h |
| up to 24 | `salvage` | `salvage_floor_cents` (default 1 cent; set a marketplace minimum here) | 35% | 6 h |

Each threshold belongs to the nearer tier: exactly 72 hours is `break_even`, and exactly 24 hours is `salvage`. Beyond 72 hours a market below the margin floor still escalates: there is time for the market to recover, and a discount then is a commercial choice that needs an owner. Inside the final day, prices move quickly, so quotes must be fresher and the decrease limit is wider; the median-less-C$1 market reference still sets the price, so the floor rarely binds.

The practice "Game-day salvage" lot cost C$42 per ticket and is reviewed six hours before the Colorado game, against comparable quotes of C$34, C$36 and C$39. Under policy-v1 the C$36 median is below the C$49.42 floor and the lot escalates with no price. Under policy-v2 the suggestion is C$35, labeled `below_cost`. If both tickets sell, they recover C$63 after deductions; unsold, they recover nothing. The C$84 cost is gone in both cases.

All three floors are reported (`margin_floor_cents`, `break_even_cents`, `floor_price_cents`) so a reviewer can see which one applied. The 72-hour and 24-hour boundaries, the 35% band and the 6-hour freshness limit are explicit policy choices, not fitted to sell-through data.

## Scenario uncertainty

The sensitivity view assumes an entire lot either sells or does not sell; unsold tickets have zero salvage value. Acquisition cost is paid in either case:

```text
expected lot profit = assumed sale probability × quantity × price × (1 − deduction rate)
                      − quantity × acquisition cost
```

For the C$51.50 example, 75% assumed sale probability gives **−C$2.48** expected lot profit after final-cent rounding. Break-even probability is about **77.67%**. The project does not estimate this probability, or its dependence on price, from public attendance. Sensitivity shows why a positive per-sale margin alone does not establish a profitable inventory purchase.

Lot profit answers the **buying** question. Once a lot is held, its cost is identical under every candidate price and cannot change which price is better, so the sensitivity view also reports the **repricing** objective:

```text
expected cash recovered = assumed sale probability × quantity × price × (1 − deduction rate)
```

The two values are rounded independently to the cent, so on an exact half cent they can differ by one cent from a subtraction of the rounded values (C$69.53 recovered at 75% for the C$51.50 example; −C$2.48 profit, not −C$2.47).

## Stress test

The review page's "If the market moves" grid calls `/api/stress`, which re-runs `review_lot` on the same lot with every comparable price moved by −40% to +20% (rounded half-up to the cent) and, in further rows, with the review time moved to 96, 48 and 6 hours before the game (quotes re-stamped 30 minutes before each review so they count as fresh). It shows how the policy responds, not a forecast: far from the game a large drop is escalated rather than chased below the margin floor; inside 72 hours the lot follows to break-even; inside 24 hours it follows below cost to recover cash, within the 35% decrease limit.

## Buy or pass

The calendar's buy-or-pass panel prices an advance Endzone Plus purchase for the selected game: cost is the box-office base × 1.05 GST plus the flat fees from a real checkout (C$8.25 a ticket: C$6 service fee and half the C$4.50 order fee). The default resale price is the cap, the box office's own game-day all-in price (C$49.20), since buyers can pay that at the box office while it has seats. Break-even sell-through = cost ÷ (resale × (1 − deductions)); unsold tickets are worth nothing.

## Demand context: opponent strength and the playoff race

Each review shows the opponent's 2025–26 record and finish and the Roughnecks' current record against last season's playoff line (8 wins made it; two 8–10 teams missed on tiebreakers). An opponent that made the final or finished top four is a stronger draw; one that missed the playoffs is a weaker draw, and its lots get a warning to expect slower sales and review more often. If the Roughnecks can no longer reach the line, reviews warn that late-season demand usually softens. These are stated rules for where to look harder, not demand estimates, and they never change a suggested price: with this many unsold seats, the box office's own prices cap resale more than form does. Playoff seeding is not modeled; the season starts on 4 December and there is no standings history to seed from yet.

## Remaining inventory: the box-office cap

For an Endzone Plus seat, each review looks up the latest box-office check logged before the review time. If the box office still had pairs for sale and the suggested price is above its game-day all-in price (published C$39 x 1.05 GST plus the C$8.25 flat fees from a real checkout = C$49.20), the review warns that resale above that rarely sells while the box office has seats. It is a warning, not a price change: the analyst decides. Checks logged after the review time are ignored, so a review never uses information it could not have had.

## Excel pricing review

The workbook's "Pricing review" and "Competitor quotes" sheets restate policy-v2 as formulas: quote qualification (event, section, row, seats, CAD, freshness, comparability), the floor for the time left, the 15% (35% on game day) change limits, the median less C$1 target and the resulting action. `scripts/build_workbook.py` recalculates them in LibreOffice and checks every lot's action, suggested price and floor, and every quote's inclusion, against `review_lot`.

## Decision controls

- **Accept is blocked** for closed, conflicting and no-comparable reviews; hold or escalate remains available.
- **Below-cost acceptance needs an explicit acknowledgment** (`acknowledge_below_cost: true`, a checkbox in the app). The server refuses it otherwise, and the decision log records that it was acknowledged.
- **The server recomputes every saved review.** A client cannot submit its own result; only inputs are accepted, and the stored result is the server's.
- **Review time:** practice cases carry a fixed `as_of` for reproducibility. `--clock server` replaces any client time with the server's UTC clock, so a reviewer cannot move a lot into a looser floor tier by changing a timestamp. Each result records `clock`.
- **Scenario basis:** sensitivity uses the suggested price when one exists, otherwise the current ask, and says which (`sensitivity_price_basis`). It also reports the whole-lot break-even sale probability; above 1 means the lot loses money even if every ticket sells.
- **Primary context:** for Endzone Plus seats, the review shows the published base fare for the review date (before fees and taxes). It is context only and never sets the price.

## Known limitations and next steps

| Limitation | Why it is this way | What a production version would add |
|---|---|---|
| Comparables must match event, section and row exactly | Conservative: row text alone cannot prove equal seat quality, so looser matches would need a quality model | Section-level comparables with a fitted row/view adjustment |
| Sale probability is an assumption, not an estimate | No sell-through or transaction data is public; published MLB resale research (Sweeting 2012) shows the direction, prices falling 40%+ toward the event, but not this market's rates | Time-to-sale models from logged listings and outcomes |
| Whole-lot sale assumption | Keeps scenario arithmetic transparent | Split rules and partial-sale scenarios |
| 72 h / 24 h tiers, ±15% / 35% bands, 6 h freshness, C$1 undercut | Explicit, reviewable policy choices. The [policy lab](../reports/policy-lab.md) simulation shows v2 holds too long when the market sits below cost. A v3 candidate, which follows a market that has stayed below the floor for 48 hours, recovers C$48.75 against v2's C$25.78 in a weak market while keeping below-cost sales at 2% in a strong one | Ship v3 once the engine keeps each lot's quote history; tune the 48-hour window and the tiers by back-testing logged decisions against outcomes |
| Median of offers, not of sales | Listings are what is observable before a sale | Weight recent completed sales when authorized data exists |
| Single-user local tool; hashes identify inputs but do not authenticate quotes | Portfolio scope | Authenticated users, role-based approval of below-cost exceptions, signed source records |
| Calendar `days_to_event` counts Calgary calendar dates; engine `days_to_event` is exact elapsed time | The published price phases change by date, while the floor tiers depend on hours to start | Keep both, named for their basis, if exposed together |

## Calendar and historical context

Calendar phases use Calgary local dates. Game-week Monday means the Monday of the event's calendar week; game-day pricing takes precedence. Home UTC starts are a documented `America/Edmonton` interpretation of the published local display. Event-date passage closes the calendar; exact event start closes engine recommendations.

The 2024–25 home-game sample contains reported attendance and scores. It is separate from the 2026–27 schedule and pricing snapshot and omits the intervening season. Attendance does not establish paid sales, section-level sell-through, inventory availability, demand elasticity or current form.

## Audit boundary

`review_log` has no update/delete endpoint. SQLite triggers reject updates, deletes and replacement of an existing ID. Each row contains full reviewed inputs, policy result, server UTC save time and analyst note. `review_outcomes` exposes structured fields for SQL review. Hashes identify inputs; they do not authenticate a third-party quote or prevent someone with file-level ownership from replacing the entire database. This is a local portfolio demonstration, not a multi-user trading system.
