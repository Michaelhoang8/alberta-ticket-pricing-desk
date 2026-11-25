# Pricing review policy

## Units and price basis

All engine money is **integer CAD cents per ticket**. Inventory `asking_price_cents` and comparison `price_cents` mean buyer all-in totals. `seller_fee_bps` is an explicit assumption for **all deductions between that buyer total and seller proceeds**. It is not a claim about any marketplace's fee schedule. One basis point is 0.01%.

The team's published Endzone Plus price is a different basis: base fare before fees and taxes. The engine never substitutes C$32 for an all-in comparable. Missing fees are not silently treated as zero. A source quote marked `fee_basis=all_in` asserts that its full checkout basis has been established.

## Review sequence

1. Validate the lot, CAD currency, positive integer quantity, prices, UTC dates and a seller-fee-plus-margin rate below 100%.
2. Stop pricing when the event has started. Validate that the lot belongs to the supplied event.
3. Exclude duplicate quote IDs and quotes that fail event/section/row matching, available-together quantity, explicit comparability, all-in basis, currency or timestamp checks. Exactly 24 hours old is eligible; older is stale. Future observations are excluded.
4. Calculate the median of qualified **secondary** quotes, rounding an exact half-cent away from zero. Primary observations remain context.
5. Propose median less C$1, then constrain the proposal to a ±15% band around the current asking price and a minimum contribution floor. Price-band rounding stays inside the permitted interval.
6. If the constraints conflict, or the secondary median is below the floor, return `MANUAL_REVIEW` with no suggested price. Missing secondary evidence returns `REVIEW_NO_COMPS`.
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

## Scenario uncertainty

The sensitivity view assumes an entire lot either sells or does not sell; unsold tickets have zero salvage value. Acquisition cost is paid in either case:

```text
expected lot profit = assumed sale probability × quantity × price × (1 − deduction rate)
                      − quantity × acquisition cost
```

For the C$51.50 example, 75% assumed sale probability gives **−C$2.48** expected lot profit after final-cent rounding. Break-even probability is about **77.67%**. The project does not estimate this probability, or its dependence on price, from public attendance. Sensitivity shows why a positive per-sale margin alone does not establish a profitable inventory purchase.

## Calendar and historical context

Calendar phases use Calgary local dates. Game-week Monday means the Monday of the event's calendar week; game-day pricing takes precedence. Home UTC starts are a documented `America/Edmonton` interpretation of the published local display. Event-date passage closes the calendar; exact event start closes engine recommendations.

The 2024–25 home-game sample contains reported attendance and scores. It is separate from the 2026–27 schedule and pricing snapshot and omits the intervening season. Attendance does not establish paid sales, section-level sell-through, inventory availability, demand elasticity or current form.

## Audit boundary

`review_log` has no update/delete endpoint. SQLite triggers reject updates, deletes and replacement of an existing ID. Each row contains full reviewed inputs, policy result, server UTC save time and analyst note. `review_outcomes` exposes structured fields for SQL review. Hashes identify inputs; they do not authenticate a third-party quote or prevent someone with file-level ownership from replacing the entire database. This is a local portfolio demonstration, not a multi-user trading system.
