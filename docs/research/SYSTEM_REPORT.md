# System report (2026-12-31)

The short version of [the review](SYSTEM_REVIEW_2026-12-24.md) and [the rounds](../evidence/rounds/README.md), which hold the details and the evidence. Returns are after cost unless it says otherwise.

> **Correction, 2026-12-31.** The shares of planted effects "found" below were measured in worlds with half the noise of the real portfolio. In worlds that are at least as noisy the whole
> system finds 29% of number effects, not 90%, and 11% of word effects, not 80% ([why](../evidence/rounds/README.md)). Nothing passes falsely in either. Results on real returns are not affected. A "no" on real returns
> therefore means "not shown", not "not there". The ablation of section 3 is being measured again.

## 1. The answer

**The goal, money from the system's own skill, is not met.** What the system earns with a reason behind it is the market's return on about 40% of the account and interest on the rest.

| Question | Answer |
|---|---|
| Is there alpha? | Not shown. On the design years the learned portfolio keeps 0.9% a year after market risk, s.e. 3.1 |
| Does it improve itself? | The loop runs by itself, and stops by itself. On planted effects its changes help. It has not made one change that is shown to earn more on real returns |
| Does the language model add money? | Not shown, in four roles: deciding trades, vetoing them, choosing signals from a menu, writing formulas |
| Is it safe to leave running? | On paper, yes: release `5ec1314` had 699 cycles and no error on 2026-12-30. Live trading stays forbidden |

The paper account is +3.7% against -1.3% for SPY since 2026-06-09. That is not evidence of skill: most of it is one basket entry in a rebound (review, section 2).

## 2. The parts, and what each is good for

| Part | What it does | Shown | Verdict |
|---|---|---|---|
| Index funds, SPY sleeve | hold the market | the market has paid 7.8% a year over T-bills since 1926 (t 4.67) | keep |
| T-bill funds | interest on idle cash | by arithmetic | keep |
| Guardian, limits, journal, reconciliation | do not lose it again | every order goes through them; no bypass | keep |
| Rehearsal | replays a session offline before a release | found four defects before they were deployed | keep |
| Gate for new strategies | refuses luck | 172 of 400 paths without a signal pass without it, 7 with it | keep |
| Learned portfolio | weighs 67 signals by what they did | finds 90% of planted effects of 4% a year; real alpha not shown | research only |
| Words of filings and releases | scores learned from what earlier words were followed by | finds 80% of effects planted in them; real alpha not shown | research only |
| Rounds | try a change, keep it if it helps on new worlds | five of the changes tried are kept, all judged without returns | research only |
| Formula writer | a model writes signals, chance writes as many | -0.3 to 1.5 standard errors ahead of chance; 2 asked | stopped |
| Single-symbol rules, 320 | a price pattern in one share | taking them out changed no order in two replayed sessions | the account holder's to switch off |

## 3. Ablation of the learned system

One part taken out at a time, on the same 96 worlds that no round had used. The effects are SYNTHETIC, 4% a year, in real returns with the companies swapped (`docs/evidence/rounds/ablate.py`).
"Lost" is how much weaker the proof of the planted effect becomes, in standard errors of the result, with the error of that difference.

| Taken out | Lost on number effects | Lost on word effects | Found: numbers, words | Error of the real portfolio, % a year |
|---|---|---|---|---|
| nothing |  |  | 90%, 80% | 0.86 |
| words of reports and releases | -0.02 (s.e. 0.00) | all of it | 90%, none to find | 1.24 |
| even risk | 1.17 (s.e. 0.09) | 0.97 (s.e. 0.05) | 89%, 60% | 1.18 |
| companies 501 to 1500 | 1.04 (s.e. 0.11) | 0.26 (s.e. 0.08) | 89%, 79% | 1.08 |
| 15 of the 20 sources of common risk | 0.16 (s.e. 0.05) | 0.22 (s.e. 0.04) | 92%, 76% | 1.07 |
| memory of 2018 to 2021 | 0.22 (s.e. 0.03) | 0.71 (s.e. 0.04) | 91%, 66% | 1.01 |
| the learning (only published signals, fixed direction) | behind by 9 to 12 standard errors | | | |

**What it shows.**

- **Every part does something, and none is needed for the share of number effects that is found:** that stays at 89% to 92%. The effects planted are large enough to be found without any one of them.
- **Even risk matters most.** Without it a planted effect is proven 1.2 standard errors less surely, and word effects are found 60% of the time in place of 80%.
- **The 1,000 smaller companies** add 1.0 on number effects, and what reaches the account rises from 3.3% to 4.0% a year.
- **Memory is there for the words** (66% without it). It adds 0.2 on numbers.
- **Taking out more common risk adds least**, 0.2 on either. It is kept for the smaller error.
- **The words cost the number effects nothing** and are the only part that can see a word effect.
- **The learning** wins by 9 to 12 standard errors because the effects are planted on signals nobody published. That says it can find such a signal, not that one exists.
- No version passed in any of its 96 worlds where nothing works, so its rate of false passes is below about 3%.

**A limit of this table.** It says which part helps to find an effect that is there. It cannot say that one is there. On real returns the whole has no alpha to divide among its parts, so an ablation by profit would only
rank noise, and was not made. For the same reason the two ablations planned for the formulas (against the old menu, and without the new accounts) were not run: they were to follow a batch that passes.

## 4. What may be claimed

**Supported:**

1. Usual scores for trading agents reward having no skill: agents without any are "ahead of the market" in 88% to 96% of falling windows, and in 0.0% to 0.4% once matched for exposure (C2).
2. A search without a gate always finds something: 100 of 100 searches over 72 rules on paths with no signal, 5 with the gate (C1).
3. One stock at a time cannot show a realistic edge: 8% of effects of 5% a year are found, against 99% on all members with common risk removed (C7).
4. Faulty data makes alpha. With failed companies missing and prices misadjusted, the same setting was 5.7% a year ahead of VTI (p 0.035). Repaired it is 3.9% (p 0.14), and 0.9% after market risk.
5. A language model can write signals in a language that cannot do harm, inside a loop that did not fool itself: no false pass in 96 worlds (so below about 3%), and three batches turned down.

**Not shown, and not to be written:** that the system beats the market, that learned signals or words earn alpha (C14), that the model's ideas beat chance (C8), that v7 or v8 has an edge (C9), that more kinds of assets help (C10).

**The argument a paper can make:** self-improving trading agents look good because of how they are scored and which data they are given. With honest data, a gate and a control drawn by chance, the improvement goes away, ours included,
while the same test still finds effects that are really there. That is a result about method. It is not a way to make money.

| Step of the argument | Experiment | State |
|---|---|---|
| Scores flatter | agents with no skill in rising and falling windows | done |
| Search flatters | the gate and each of its layers taken out | done |
| Data flatters | the same setting on faulty and repaired prices | done, one setting; both looks are counted |
| The test is not blind | planted effects, and the ablation above | done |
| The model against chance | three batches with random formulas as control | done, one model |
| The same with another writer | `gpt-oss:20b`, or a model of the reader's choice | not done |
| On data nobody chose with | the kept years, 2025-11 to 2026-12-28 | closed; there is nothing worth testing there |

## 5. How far it is from the goal

| | Now | Needed |
|---|---|---|
| Lead after market risk | 0.9% a year, s.e. 3.1 | above zero in both halves, p < 0.05 after correction for the number of tries |
| Years of data for a true 2% a year at this risk | 6.8 judged | about 100 |
| The same for 1% a year, long and short in all companies | 6.8 | about 30 |
| What it would be worth | nothing shown | 1% a year of the $30,000 pool is $300 |

So the gap is not tuning. More rounds on the same data cannot close it, because an effect small enough to have been missed is also too small to prove here. Only information that the system does not have could.

## 6. What comes next

**Recommended: keep what has a reason, and stop searching this data.** Index funds and T-bills stay. The loop, its ledger and the closed years stay as they are for a source that deserves them.

**If a new source is wanted,** it has to pass this before money or a look is spent on it:

0. **Its terms allow this use:** fetched by a program, kept, and read by a model that picks holdings. Read the terms before the first file is fetched.
1. It says something about single companies that prices, 26 accounts and the words of filings do not (no more than 0.7 like a present signal).
2. It is dated by when it was known, includes companies that failed, and covers at least five years.
3. On planted effects of 4% a year put into it, the test finds at least 80%. Two years of the model's reading of releases gave 33% and were therefore not looked at.
4. It costs less than it could earn. At $30,000 a lead of 2% a year is $600.
5. Then one look on the design years, the kept companies once, and the closed years once, with the account holder's word before the last.

Point 4 rules out most paid data at this size.

**Tried on 2026-12-31: short positions from FINRA. Closed at point 0.** They are published twice a month and high ones are reported to come before low returns
([Hong and others, 2015](https://www.nber.org/papers/w21166)). [FINRA's terms](https://www.finra.org/terms-of-use) forbid copying in bulk by a program, building a database, and use with
predictive software meant to predict trades for a portfolio. The files had been fetched for a check of coverage and power before the terms were read, which was the wrong order. They are deleted, no return
was joined to them, and no look was spent. Written permission from FINRA would open this again.

**Tried on 2026-12-31: the holdings of large managers, from the SEC's 13F reports. No.** +0.56% a year (s.e. 0.88, p 0.26) in one registered look. Closed; the search for free sources ends here by the rule set before it.
