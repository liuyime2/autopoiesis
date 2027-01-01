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

## Round 16, the first look, and why it does not count (2026-12-30)

**The account came out 5.7% a year ahead of VTI (s.e. 3.1, p 0.035), +4.8 and +6.7 in the halves. These numbers are wrong in our favour.** The long and short
portfolio of the same signals made 1.1% (s.e. 0.9), too little to explain it, so the lead was taken apart by rules written first
([`first_look.py`](first_look.py)):

| Question | Answer |
|---|---|
| How much is market risk? | Beta 1.12. After it 3.4% a year is left, s.e. 2.8: not shown to differ from nothing |
| Does chance do as well? | No. 200 accounts that pick at random under the same rules make -1.9% after market risk, 95% of them less than 2.1% |
| When was it earned? | 2020 (+18%) and the ten months of 2025 (+22%). The other six years are between -6% and +6% |
| Did it use what was not known? | **Yes, twice**, and four more faults came out when the new prices were checked |

1. **No company that failed is in the prices of 2021 to 2025.** Bought-out ones are (TWTR, ATVI, X), but SIVB, FRC, SBNY, BBBY, WE, FSR, NKLA and SAVE are not,
   because the list came from the broker, which forgets them. Who may only buy never met a bankruptcy. The defect was written down on 2026-11-21
   ([`universe-2026-11-21.md`](../universe-2026-11-21.md)) and not checked again when the companies went from 500 to 1,500. **Every earlier result that used these
   years has the same defect**, and for a portfolio that only buys it flatters.
2. **The price rule read adjusted prices.** A share may cost $500 at most. NVDA and AVGO cost more until they split in 2024, and came in at their later, lower
   price. They paid most of all names in those years. In 2018 to 2021, where raw prices were on file, reading the wrong one was worth about 1% a year.
3. **Some prices of both periods were adjusted wrongly by the broker.** It applies some splits and spin-offs twice or the wrong way round: Novartis -82% on
   2019-04-09 (-12% before adjustment), Raytheon -71% on 2020-04-03, Santander +59% on 2020-11-12. Such days are found by comparing with the raw bars; the
   raw move then stands, or none where the raw price jumped too. Every one is listed in the price set's `manifest.json`.
4. **What a company filed under an earlier ticker was lost, or went to another company.** Prices were joined across a change of name, filings were not: Meta had
   none before 2022, and Healthpeak, which took the ticker DOC in 2024, was given the accounts of the company that had it before. The price set now says who
   held each ticker in each half year. Companies whose file is not named after their ticker (General Mills, Cloudflare) are matched by their insiders' reports.
5. **A few companies were in twice and a few funds were in**, because the broker's adjusted volume, by which companies were told apart, rounds to nothing after a
   large reverse split, and because closed bond, Russia and bitcoin funds are named in no list.

6. **The prices of one company went on with those of another.** When a company ends and its ticker is taken later, the broker answers with both in one row. Gulfport's
   old shares, worthless after its bankruptcy, "became" the new ones at 526 times the price in 2021; Valaris rose 71 times, Core Scientific 45 times. These three
   were in the prices of the first look; SunPower (12 times) and others came in with the new ones, 17 companies large enough to be chosen in all. A company now
   keeps only the unbroken run of days around the half year it is asked for, up to 30 days without a trade, and no day that another company already has.
7. **What holders were given was counted as a loss, and one share as another.** The broker did not adjust for some shares given out, splits and rights: SYNNEX fell 53%
   the day it gave out Concentrix, U-Haul 90%, British American Tobacco 50% on a split. On 57 such days, counted by company, no move stands now. And 11 tickers changed to other shares with no day
   between, so that Whiting "rose" 33 times when its new shares came out of bankruptcy; those rows are cut there. Both lists are in `fetch_universe_history.py`. They
   were found by the broker's list of spin-offs, which is nearly empty before 2020, by a list of known ones, and by large gaps with little trade. **What is left:** a share
   given out that was worth less than about a tenth of the company still counts as a loss (Pfizer and Viatris, about 5 points).

Found while the new prices were checked, before any return was looked at. Points 3 to 7 also touch the earlier registered tests; none of them passed, and none is
counted again.

Checked on 2026-12-31, both sets: no bar differs in number from the raw ones, no two companies share a day's volume, no hole of 30 days is joined, and every large gap with little
trade that is left was read and is news (SVB, PG&E, Credit Suisse). Of the 500 largest 0.6% to 3.2% are gone a year later, of those below 2.6% to 5.5%. Set side by side with the
download before the two lists, 5,194 of 5,212 and 5,304 of 5,356 companies are the same to the last digit; the others are on the lists, or were scaled by a dividend of that day.

Put right: the prices of 2020-07 to 2025-10 are fetched as listed in each half year and those of 2016 to 2021 fetched again (`fetch_universe_history.py`), the price
rule reads the price of the day, a look also reports what is left after market risk, and ideas are kept by that and not by the plain lead.

**Looks:** the loop's one, and two more for this check (the same setting, and with raw prices). 16 of 19 are left.

## Rounds 17 and 18: the same setting on the repaired data (2026-12-31)

Every goal that reads no return still holds: planted effects found 88%, in texts 90%, no false pass in 96 worlds, the daemon holds the same names in all 26 weeks. The return does not:

| 2018-01 to 2025-10, after 20 bps, % a year | Round 16, faulty data | Round 18 |
|---|---|---|
| Ahead of VTI | 5.7 (s.e. 3.1, p 0.035) | 3.9 (s.e. 3.6, p 0.14) |
| Market risk (beta) | 1.12 | 1.17 |
| **What is left after it** | 3.4 (s.e. 2.8) | **0.9 (s.e. 3.1)**: +0.1 and +1.8 in the halves |
| Long and short, all companies | 1.1 (s.e. 0.9) | 0.8 (s.e. 0.9) |

**The present signals have no alpha that can be told from nothing.** Most of the lead over VTI is more market risk. This is the level that formulas are measured against. 15 of 19 looks were left.

## Round 19: the first batch of formulas, not kept (2026-12-31)

`qwen3-coder:30b` had four formulas through the screen: research over assets (turned round), cash over capex, cash over income, goodwill over equity. All are plain ratios.

| | Without them (round 18) | With them |
|---|---|---|
| Ahead of as many formulas drawn by chance | | **1.5 standard errors; 2 are asked** |
| Left after market risk, % a year | 0.9 (s.e. 3.1) | 0.2 (s.e. 3.2) |
| Long and short, all companies, % a year | 0.8 (s.e. 0.9) | 1.3 (s.e. 0.9) |

The batch went back whole. It is the first of the three that may fail in a row.

**A fault cost more than it should.** The program died after the look, in the planted worlds, which did not know formulas. The look is counted and the line in the ledger was written from
the ledger of looks. Since then the look is the last thing a round takes, and it is not taken at all when the batch already harms another goal. The model is also asked up to four times, and told at
once what was refused, so that a look is not spent on four formulas: in its first try it had used `before`, which is for daily prices, on accounts in 11 of 12.

## Rounds 20 and 21: two more batches, not kept, and the end of this direction (2026-12-31)

| | None (round 18) | Batch 1 (19) | Batch 2 (20) | Batch 3 (21) |
|---|---|---|---|---|
| Formulas in the look | | 4 | 6 | 6 |
| **Ahead of chance, in standard errors; 2 are asked** | | 1.5 | -0.3 | 1.2 |
| Left after market risk, % a year | 0.9 (s.e. 3.1) | 0.2 (s.e. 3.2) | 0.0 (s.e. 3.2) | -0.4 (s.e. 2.9) |
| Long and short, all companies, % a year | 0.8 (s.e. 0.9) | 1.3 (s.e. 0.9) | 0.8 (s.e. 0.9) | 1.1 (s.e. 0.8) |

**The formulas of `qwen3-coder:30b` are not shown to be better than formulas drawn by chance, and no batch left more after market risk.** Three in a row was the stop
rule written down before the first one, so the loop stops here. That says little about formulas: with six right ones on the table 5% of their
planted effects of 4% a year are found in 2022-08 to 2025-10 (`hidden_formulas.py`, corrected as below; 95% was said before). The two ablations that were to follow a batch that passes were not run. 12 of 19 looks are left.
`helps: proposer_t` in the lines of rounds 20 and 21 only says that it was measured for the first time, not that the bar was reached.

## The language model's reading of releases: not looked at (2026-12-31)

Llama 3 8B has answered on 6,651 releases of 2023-07 to 2025-10 that belong to a known ticker. 86% of the 500 largest have a score and no other signal is like it (0.21 at most), so it is new.
But two years are too few (`read_power.py`, SYNTHETIC effects, 192 worlds a row, scores held alone, 20 bps, corrected as below):

| Planted, % a year | Earns after cost | Found |
|---|---|---|
| 0 | -1.1 (s.e. 1.01) | 0% |
| 4 | +1.0 | **24%** |
| 8 | +3.1 | 93% |

A "no" would mean little, and a "yes" would mostly be luck. The model's training data ends in 2023, so earlier releases cannot be added. The look is not spent.

## Managers' holdings, one registered look: no (2026-12-31)

[`h1`](../../research/specs/h1-holders-change.spec): companies that more large managers hold than a quarter before, against those that fewer hold, held by itself with common risk removed.

| 2018-03 to 2025-10, after 20 bps, % a year | |
|---|---|
| Result | **+0.56 (s.e. 0.88), p 0.26: NO** |
| Halves | +0.43, +0.70 |

The rule closes this source, and no other form of it is tried. 11 of 19 looks are left.

The input was right: 20 random rows counted again from the SEC's files by code that shares nothing with the tool are the same, 20 of 20 (`managers_check.py`). The plan asked for this before the look.
It was forgotten and done after it.

## The synthetic worlds were too quiet (2026-12-31)

The look above had twice the error of its rehearsal: 0.88 against 0.44. The cause is general. To make a world in which nothing works, every company got another's scores. That also
took away what real scores share with real returns, such as past winners that move together. The loop now makes its worlds another way (`own_alpha.Table.steps`): scores, positions and the order of
the days stay as they were, the mean is taken out of every signal's returns, and every 21 sessions all signals together keep or turn their sign by chance. Only errors are compared:

| Error, % a year | Real | Worlds used until now | Worlds used from now on |
|---|---|---|---|
| Learned portfolio | 0.86 | 0.47 (0.32 to 0.61) | 1.14 (0.67 to 1.79) |
| `h1` by itself | 0.88 | 0.44 | 0.95 |

They are a little noisier than the real thing, so the shares below err on the low side. A third way, which draws the blocks again in another order, gave nearly the same (error 1.19; 29%, 11% and 13% found in the
next table; commit `825d92d`).

| SYNTHETIC effects of 4% a year | Found, as said before | Found now |
|---|---|---|
| Learned portfolio, 6 number signals | 90% | **24%** |
| Learned portfolio, words | 80% | **23%** |
| `h1` | 81% | **15%** |
| Passes when nothing works | 0% | 0% (`h1`: 1 world of 96) |

On 96 other worlds the first two were 31% and 25% (`ablation.json`): a share from 96 worlds is good to about 5 points.

**How large an effect has to be to be seen** (`world_error.py`, the setting kept until round 21, 2018-01 to 2025-10, 96 worlds a cell, 20 bps):

| Planted on each signal, % a year | 4 | 6 | 8 | 12 |
|---|---|---|---|---|
| Found, 6 number signals | 24% | 67% | 92% | 98% |
| Found, words | 23% | 77% | 95% | 100% |
| Earns after cost, numbers, % a year | 1.2 | 3.1 | 5.0 | 8.6 |

So the 80% asked for is met between 6% and 8% a year on six signals at once, not at the 4% the goals name.

**What this changes.** Results on real returns do not change: they were always judged by their real error, and the real positions are the same to the last bit. What changes is what a "no" means. Most tests here would
have missed an effect of 4% a year more often than not, so they have not shown that there is none. `h1` did not meet the 80% asked before a look, and the look should not have been spent. Rounds that kept
a change because more was found judged it in quiet worlds. Every share "found" in this file above this section, in the review and in the older tests of learned signals is too high for the same reason.

**What now stops it from happening again.** A round fails when the real portfolio's error lies outside what its worlds show, which the old worlds would have done. `rounds.py signal` runs the worlds first and
refuses the look when they find less than the goals ask. Rounds judged this way carry `"measure": 5` and begin afresh.

## Rounds 22 to 24: the listed changes again, in honest worlds (2026-12-31)

No return was read. 8 of 19 looks are used, as before.

| Round | Change | Error | Numbers found | Words found | Outcome |
|---|---|---:|---:|---:|---|
| 22 | begin | 0.86 | 40% | 26% | |
| 23 | every signal at the same risk | 0.64 | 30% to 38% | 22% to 39% | kept |
| 24 | no signal above a tenth | 0.99 | 43% to 31% | 48% to 2% | sent back |

"From and to" are the same 96 worlds without and with the change, good to about 5 points each. The 80% asked for is not near, no listed change is left, and **the loop stopped by itself**.
The other listed changes were in the setting already; the ablation takes each out in the same kind of worlds. In the quiet worlds of round 14 the change of round 23 had found no more and was sent back.

What the setting of round 23 can see (`world_error.py` again):

| Planted on each signal, % a year | 0 | 4 | 6 | 8 | 12 |
|---|---|---|---|---|---|
| Found, 6 number signals | 0% | 31% | 70% | 90% | 97% |
| Found, words | 0% | 41% | 85% | 96% | 100% |

Over this table and rounds 23 and 24 it finds 37% and 43% at 4%. Its worlds have an error of 0.97 (0.58 to 1.61) and the real portfolio 0.64, near the low end, so these shares are too low rather than too high.
An effect of 4% leaves about 1.2% a year after cost. With an error of 0.64 that is 1.8 standard errors, which the test, at p < 0.025, sees less than half the time: still not 80%.

**So these data cannot show effects of 4% a year, which is what was asked of them. No further look is taken and this line of research ends here.** The ablation below was made at the setting before round 23.

`ablate.py` takes one part at a time out of the learned system, `ablation.json` is what it gave on 2026-12-31 ([report](../../research/SYSTEM_REPORT.md), section 3).
`checked.json` holds what was counted by hand. `room.py` measures how much better code could earn (review, section 17). `hidden_formulas.py` measures if the loop can find an effect that only a formula shows ([METHOD.md](../../research/METHOD.md)).
