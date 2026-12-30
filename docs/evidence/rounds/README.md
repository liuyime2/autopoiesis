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

## What the first five rounds showed (2026-12-30)

| Round | Change | Outcome |
|---|---|---|
| 1 | words of reports and releases | kept; planted text effects found 6% |
| 2 | even risk | kept; error 2.78 to 2.28, found 64% to 76% |
| 3 | 1,500 companies | better in every measure (error 1.51, found 87%, text 48%) and sent back: the result gap was 1.64% against a bar of 1% |
| 4 | no signal above a tenth | sent back; changed nothing |

The program then stopped for want of ideas, and each failure was taken apart:

- **The gap was the daily stop.** The live account stops buying when it is down $500 in a day; the calculation bought all the same. It now stops too, and the
  gap of the same setting is 0.27%.
- **The instrument was judged on fewer years than the test.** Planted effects and the error were measured on 2022-08 to 2025-10, while the look and the full
  test add 2018-01 to 2021-07. Both are now measured on all of them. The bars did not move; the numbers got better by this alone (found 76% to 92%, error
  2.28 to 1.40 at the setting of round 2), so rounds from here on carry `"measure": 2` and are not compared with the five above.
- **The learner lost what the texts knew.** Held by themselves the two text scores show a planted effect every time, inside the learner 65%. It held down quiet
  signals most, and it forgot everything between the two periods. Giving texts a direction of their own was tried as well and did not help (60%), so it is not in
  the code.

These trials used planted effects and the size of the error, never the sign of a real return.

## Rounds 5 to 11, and three faults of the loop itself (2026-12-30)

| Round | Change | Error | Numbers found | Text found | Outcome |
|---|---|---:|---:|---:|---|
| 5 | begin, all design years | 1.40 | 93% | 39% | |
| 6, 7 | two changes the setting already had | | | | compared with itself: nothing was tried |
| 8 | 1,500 companies | 1.09 | 89% | 64% | kept |
| 9 | more common risk removed | 0.99 | 88% | 59% | sent back |
| 10 | every signal at the same risk | 0.72 | 84% | 67% | sent back |
| 11 | no signal above a tenth | 1.30 | 86% | 14% | sent back |

The loop then asked for help with "the learner remembers" never tried. The way it judges was at fault, and was changed after these rounds were seen:

- It tried changes the setting already had, and counted them as rounds without progress. It now passes over them.
- Rounds 9 and 10 brought the error under its bar and were sent back, because only the goal a change was tried for was judged. A change now counts when it helps
  any missing goal it is listed for. In return it is sent back when it moves away from any other missing goal, which was not checked before.
- It compared what two settings earn on planted effects, which favours the one with larger positions. It now compares earnings in standard errors, which is what
  decides if an effect is found.

The bars are the same. Rounds judged this way carry `"measure": 3` and begin afresh from the setting kept in round 8. **An error under its bar is not by itself a
better instrument:** rounds 9 and 10 lowered it and found no more, because the positions got smaller as well.

The share found has a standard error of about five points on 96 worlds (text at one setting: 64%, 64%, 68%, 52%), so a share just over the bar may be luck. The full
test repeats it on new worlds.

## Rounds 12 to 15: every goal that reads no return holds (2026-12-30)

| Round | Change | Error | Numbers found | Text found | Outcome |
|---|---|---:|---:|---:|---|
| 12 | begin | 1.09 | 83% | 57% | |
| 13 | more common risk removed | 0.99 | 90% | 51% | kept |
| 14 | every signal at the same risk | 0.72 | 82% | 67% | sent back: found no more |
| 15 | the learner remembers | 0.88 | 94% | 81% | kept, against 59% of texts without it on the same worlds |

No pass in 288 worlds where nothing works (rounds 12, 13 and 15). Text is one point over its bar with an error of four, so it may fall below when repeated.

The first look then failed before it read a return: the prices of VTI, TLT and SPY on file began in December 2023. The ledger has two lines `OPENED` without a
result for it, and no look is counted. Three things were put right:

- `make rounds-funds` downloads those prices from December 2017. The daily stop would otherwise have been left out of the first six years without a word,
  because a missing day counted as no move. A missing day is now an error, and it is found before the look is spent.
- In round 14 the daemon held a company the calculation did not: X, bought out on 2025-06-18. The simulated broker still sold it on the 20th. It now refuses,
  and pays holders the last price. The real daemon takes the refusal without an error.

`checked.json` holds what was counted by hand. `hidden_conditions.py` measures if the loop can find an effect that only a proposed idea shows.
