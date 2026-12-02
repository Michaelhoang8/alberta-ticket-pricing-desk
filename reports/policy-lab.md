# Policy lab: is it a buy, and how should a held lot be repriced?

**Prepared:** 30 November 2026 · **Inputs:** published box-office prices (real), season attendance (real), past final resale prices and published research (real, section 2), demand and market behaviour in the simulator (assumed, stated below) · **Reproduce:** `python scripts/policy_lab.py`

## 1. For the buying team: advance Endzone Plus seats are not a buy for regular-season games

The Saddledome seats 19,289. Over the last two seasons the Roughnecks averaged roughly 12,100 (2024–25, official) and 11,610 (2025–26, secondary source) at home, about 60% full, and the largest crowd in the official sample was 16,443 (85%). In 2025–26 the team went 6–12, finished 11th and missed the playoffs, and home attendance fell about 4%. It remains well above the 7,985 league average, so this is a solid lacrosse market with **spare primary inventory on almost every night**.

That spare inventory sets the ceiling. A resale buyer can always buy from the box office instead, so on game day resale for these sections is capped near the box office's own game-day price (C$39 plus fees). Buying at the C$32 advance price and reselling at that cap leaves very little margin:

| Primary fees + tax (to be confirmed at checkout) | All-in cost | Break-even resale (all-in, after 10% seller deductions) | Box-office game-day all-in (cap) | Profit / ticket at cap | Sell-through needed to break even at cap |
|---|---|---|---|---|---|
| 10% | C$35.20 | C$39.11 | C$42.90 | C$3.41 | 91.2% |
| 20% | C$38.40 | C$42.67 | C$46.80 | C$3.72 | 91.2% |
| 30% | C$41.60 | C$46.22 | C$50.70 | C$4.03 | 91.2% |

If the fee were a percentage it would cancel out, as in the table: about 9.7% return at best, 91% sell-through to break even. **The real checkout is worse.** On 30 November a pair of Endzone Plus seats for the 19 December game cost C$83.70 at the box office: C$32 base + 5% GST, a C$6.00 service fee per ticket and a C$4.50 order fee, so **C$41.85 a ticket all-in** ([market log](../data/market-log/observations.csv)). Those fees are flat, so they don't grow with the price. Assuming they stay the same, the game-day box office will charge about C$49.20 all-in. Reselling at that cap after 10% seller deductions returns C$44.28: **C$2.43 profit a ticket (5.8%), and the lot must sell about 94.5% of the time just to break even.** Unsold tickets are worth nothing.

Resale sellers aren't getting near that cap either: the same night, the cheapest Endzone listings on SeatGeek and StubHub asked US$40–41 including fees (about C$54–58), a third above the box office, while 54 box-office pairs were still available. On 1 December StubHub priced the same rows directly in Canadian dollars at C$57 (C$60 in row 9), the box office still had 54 pairs, and the team had added a four-ticket offer of up to 25% off.

**When it could be a buy:** nights that can approach a sellout (playoff games, promotions or rivalries that historically drew 15,000+, such as the St. Patrick's night and the season finale in 2025–26), or seats outside the Endzone Plus offer where the box office does not step its price toward game day. The market log (`data/market-log/`) is how to check whether resale ever clears above the box-office all-in price.

## 2. What real resale data says

**Past Roughnecks resale prices.** SeatData's public page lists the final cheapest resale listing ("final get-in") for 23 past Calgary home games from 2022 to 2024 ([source](https://seatdata.io/performers/calgary-roughnecks/), transcribed in `data/raw/seatdata_final_get_in.json`). Of 19 regular-season games, three values are obvious errors ($1, $184, $335) and are flagged. The other 16 ranged from $11 to $47, with a median of $28.50; only three reached $40. Even the three 2023 playoff games finished at $25–$37. The page does not state the currency (likely US dollars) or whether fees are included, and get-in means the cheapest seat in the building, so these figures are directional, not comparable to Endzone Plus prices. The direction matches section 1: in a building with spare seats, the cheapest resale ticket finishes near or below box office, not above it.

**Published research on price declines.** Sweeting (2012, *Journal of Political Economy*) studied real StubHub and eBay data for Major League Baseball and found that sellers cut prices by 40% or more as a game approaches, because the value of waiting falls as selling opportunities run out. Dynamic pricing raised the average seller's expected payoff by about 16%. [Paper](https://www.econ.umd.edu/sites/www.econ.umd.edu/files/pubs/SWEETING_PDECLINE_0112.pdf). That is the same mechanism the stepped floors encode, and it supports the simulator's conclusion below that holding a floor too long costs money.

## 3. For the pricing desk: what each repricing policy recovers

A 2-ticket lot bought at C$42 a ticket, listed at C$48 two weeks out, reviewed every 6 hours. The simulator calls the same `review_lot` the workbench uses. Every scenario uses the same simulated buyers, so differences come from the policy alone.

![Policies](../docs/policy-lab-policies.png)

| Expected cash recovered per lot (C$) | Strong market ~C$52 | Soft ~C$45 | Weak ~C$36 | Strong with 2-day dip |
|---|---|---|---|---|
| Hold at ask | 72.27 | 50.59 | 6.78 | 71.32 |
| Fixed cost + margin floor (v1) | 67.99 | 43.79 | 6.78 | 66.51 |
| Stepped floors (v2, shipped) | 69.50 | 52.76 | 25.78 | 68.01 |
| v2 + 48 h persistence (v3 candidate) | 69.53 | 58.36 | 48.75 | 67.65 |
| Match market less C$1, no floor | 70.08 | 60.86 | 48.80 | 68.24 |

**What this says**

1. **A cost-based floor is the costliest policy when the market falls below cost.** In the weak market v1 almost never sells (8% sell-through) and recovers C$6.78 of the C$84 spent. This is the sunk-cost fallacy, measured.
2. **v2's stepped floors recover about 4x more than v1 in the weak market,** but still leave cash behind: holding at break-even until 24 hours out wastes the demand that arrives earlier.
3. **The cutoff test points the same way.** In the weak market, starting salvage at 48 hours instead of 24 raises recovery from C$25.78 to C$34.60; the break-even start barely matters.

![Cutoffs](../docs/policy-lab-cutoffs.png)

4. **Floors did not protect against a temporary dip** (28% for two days, 9 to 7 days out): no-floor and v2 recover the same. Dips that far out happen when few buyers are shopping.

5. **The v3 candidate closes the gap without giving up the guardrail.** v3 keeps v2's floors but treats a market that has stayed below the floor for 48 hours as the real market, not a dip, and then follows it (median less C$1) inside the same 15%-per-review limit. In the weak market it recovers C$48.75 against v2's C$25.78, essentially what a no-floor policy gets (C$48.80). In the soft market it recovers C$58.36 against C$52.76. In the strong market it matches v2 and sells below cost 2.0% of the time, against 11.4% with no floor.

| v3 candidate vs the alternatives | Strong | Soft | Weak | Strong with dip |
|---|---|---|---|---|
| Share of runs sold below cost: v2 | 1.6% | 14.4% | 32.8% | 1.7% |
| Share of runs sold below cost: v3 | 2.0% | 41.5% | 77.4% | 7.8% |
| Share of runs sold below cost: no floor | 11.4% | 58.8% | 77.5% | 17.1% |

**Honest limit of the result:** under these assumptions no floor never recovers less cash on average, because the purchase cost is already spent. v3's case is not that it earns more than no floor; it is that it earns nearly as much while refusing to chase a short-lived drop, which cuts below-cost sales by more than half when the market is strong or only dipping. That trade-off depends on the invented demand and market model, so v3 stays a candidate in the simulator and is not in the shipped engine.

**Conclusion:** cost belongs in the *buying* decision. For inventory already held, the floor's real job is protection against bad quotes and panic moves, so it should respond to the **market** (with the change cap), not to purchase cost. v3 is that rule in its simplest form: hold through a dip, follow a market that stays down. To ship it, the engine would need the lot's recent quote history, and I would check the 48-hour window against real sales data first.

## Assumptions (all invented, all adjustable at the top of the script)

- Buyer demand rises into game day: a lot priced at market sells by game start 75% of the time, and about 64% of demand arrives in the last 72 hours.
- Price sensitivity: buyer interest halves at about 10% above market and rises below it. **Every result above depends heavily on this number**; with real sales history it is the first thing to estimate.
- The market wobbles about 8% day to day and reverts. Comparable quotes sit at 96%, 100% and 104% of it.
- Escalations are treated as holding the current price (no human intervention).
- 2,000 simulated runs per policy per scenario, fixed random seed.

This is a decision aid for comparing rules under stated assumptions, not a forecast of real sales or revenue.
