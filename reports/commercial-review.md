# Calgary ticket pricing review

**Review date:** 25 November 2026

**Scope:** Calgary Roughnecks Endzone Plus, 2026–27 home schedule

**Currency:** CAD; published primary amounts exclude fees and taxes

## Findings and recommended workflow

**Put known pricing deadlines into the review queue.** The opening home date is 19 December, against Colorado. Its published base price moves from C$32 to C$36 on Monday 14 December, then C$39 on game day. Review comparable inventory before those dates. The 21.9% advance-to-game-day increase is a published primary-price rule; it does not prove a corresponding resale-price increase. [Team pricing](https://calgaryroughnecks.com/endzone-plus/), [schedule](https://calgaryroughnecks.com/events/)

**Normalize checkout basis before comparing prices.** A C$32 primary fare cannot be judged cheaper than a C$40 all-in secondary quote without knowing primary checkout charges and seat equivalence. Collect total buyer cost, seller deductions, quote time, event, section, row and tickets available together. The workbench excludes incomplete comparisons instead of guessing fees.

**Separate a commercial loss decision from routine repricing.** A practice lot costing C$42 per seat with 10% deductions and a 5% minimum contribution margin needs at least C$49.42 all-in. Its practice secondary median is C$42. Five weeks before the game, the correct output is escalation: the stated margin target and observed comparison assumptions conflict, and there is still time for the market to move. The answer changes as the event approaches. A ticket is worth nothing after game start, so policy-v2 waives the margin inside 72 hours and drops to a salvage floor inside 24. In the practice game-day case, a C$42 lot facing a C$36 market six hours out is priced at C$35 and labeled loss mitigation: C$63 recovered beats C$0, because the C$84 cost is spent either way.

**Review ageing holdings, even where per-sale margin looks positive.** The practice Colorado lot can be priced at C$51.50 within its stated guardrails. Conditional profit if both tickets sell is C$20.70. At a 75% whole-lot sale assumption, expected profit is −C$2.48. A buyer should request evidence for the roughly 77.67% break-even sell probability before treating this as an attractive purchase. That is the buying question. Once the lot is held, cost no longer distinguishes one price from another; the repricing question is which price maximizes expected cash recovered, which the workbench now reports separately. These are practice scenarios, not observed market outcomes.

**Use attendance to form questions, not to manufacture a demand model.** Nine Calgary home games from 2024–25, recorded in the 2026 NLL Record Book, range from 8,854 to 16,443 reported attendees; the mean is 12,086 and home record 3–6. This small, older sample does not isolate opponent, date, promotions or ticket price effects. The 2025–26 season is absent. It cannot support current-form scoring, price elasticity or revenue-lift claims. [NLL record book, printed pp. 271–272](https://www.nll.com/wp-content/uploads/2025/10/Record-Book-for-2025-26_Final.pdf#page=271)

**Test the policy before trusting it.** A simulation that runs the shipped review engine against assumed buyer demand ([policy lab](policy-lab.md)) confirms that the stepped floors recover about four times more than a fixed cost floor in a weak market, and also shows they still hold out too long: starting salvage at 48 hours recovers more than 24. A tested v3 candidate, which holds through a dip but follows a market that has stayed below the floor for 48 hours, recovers C$48.75 per lot in a weak market against C$25.78 for the shipped floors, while selling below cost in only 2% of strong-market runs. Cost belongs in the buying decision; once seats are held, the floor should guard against bad data and respond to the market. The same analysis shows why advance Endzone Plus seats are not a buy for regular-season games: with roughly 40% of the Saddledome unsold on a typical night, the box office's own game-day price caps resale, and with the flat fees seen at checkout (C$41.85 all-in per ticket today) a lot must sell 94.5% of the time just to break even (81.6% even if resale cleared at the C$57 StubHub asks seen on 1 December).

## Inputs needed for an operational pilot

| Needed information | Decision it would improve |
|---|---|
| Authorized row-level holdings, actual cost and seller payout terms | Reliable acquisition floors and capital at risk |
| Timestamped primary and secondary all-in offers for comparable seats | Current market positioning without fee/quality mismatches |
| Actual sale/cancellation history and days held | Sell-through and ageing analysis; prospective policy evaluation |
| Verified event changes, promotions and current team results | Event context and exceptions requiring review |
| Logged price changes and later realized outcomes | Compare decisions with outcomes without claiming causality from a before/after total |

## Daily handoff

Check source freshness and event changes; review pricing deadlines and ageing holdings; collect missing comparisons; run the policy; document whether to accept, hold or escalate; export the decision log for the buying team. No live prices are changed by this project.
