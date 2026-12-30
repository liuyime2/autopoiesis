# Small rounds

Each line of `rounds.jsonl` is one round of `make rounds`, judged by [`goals.json`](../../research/goals.json) and following
[`METHOD.md`](../../research/METHOD.md). **Planted effects are SYNTHETIC and the broker is simulated.** Nothing here shows that money was or will be made.

## The first setting, checked by hand (2026-12-30)

26 weeks, 2025-04-30 to 2025-10-31, 60 names, $30,000, the real daemon against the research calculation:

| Check | Result |
|---|---|
| Rounds of the daemon, fills | 7,060 and 305 |
| Broken limits, cycle errors, gaps | 0 |
| Same names, each within the band and one share of its target | 100% |
| Difference in result | $147, 0.98% of the pool a year. The bar is 1% |

Every dollar of the largest difference ($101 in four weeks of September 2025) was traced to its company. On five reset days the account reached its daily
loss limit of $500 and bought the rest on the next day at another price, and at $500 a name one share more or less is a fifth of the holding.
A real account would differ in the same way.

Getting there found three defects in the comparison and one in the research:

- The research went on holding, and bought, a company after it was bought out (X, last bar 2025-06-17). It is now paid out at its last price.
- The bonds were held by number of shares, which at 2025 prices passed the $71,000 limit. They are now held by dollars.
- Weeks were cut off before a purchase that waited for the next day.
- Pieces of the 26 weeks were added up as if each began with what the last one held.

The first comparison asked for equal share counts and gave 95.5%. The rule was then changed to the live one: the same names, each within the band and one
share of its target. This was done before the first recorded round.

**One look is spent.** The check printed what the first setting earned in those 26 weeks. That is a look at real returns of the design years, so it is in the
ledger and 19 of 20 are left. It was not used to choose anything.

`checked.json` holds what was counted by hand. `hidden_conditions.py` measures if the loop can find an effect that only a proposed idea shows.
