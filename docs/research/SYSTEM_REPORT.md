# System report (2026-12-31)

The short version of [the review](SYSTEM_REVIEW_2026-12-24.md) and [the rounds](../evidence/rounds/README.md), which hold the details and the evidence. Returns are after cost unless it says otherwise.

> **Corrected on 2026-12-31.** The first version said that the system finds 90% of planted effects. The worlds that was measured in had half the noise of the real portfolio ([why](../evidence/rounds/README.md)). All shares
> below are from worlds whose noise takes in the real one, and the program now stops when it does not. Results on real returns were never affected.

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
| Learned portfolio | weighs 67 signals by what they did | finds 37% of planted effects of 4% a year, 90% at 8%; real alpha not shown | research only |
| Words of filings and releases | scores learned from what earlier words were followed by | finds 43% of effects of 4% planted in them, 96% at 8%; real alpha not shown | research only |
| Rounds | try a change, keep it if it helps on new worlds | in honest worlds two changes were tried again, one kept and one sent back; then it stopped by itself, far from its bar of 80% | research only |
| Formula writer | a model writes signals, chance writes as many | -0.3 to 1.5 standard errors ahead of chance; 2 asked | stopped |
| Single-symbol rules, 320 | a price pattern in one share | taking them out changed no order in two replayed sessions | the account holder's to switch off |

## 3. Ablation of the learned system

One part taken out at a time from the final setting, in the same 96 worlds that no round had used. The effects are SYNTHETIC, 4% a year on each of six signals, planted in real returns
whose mean is taken out and whose sign turns by chance (`docs/evidence/rounds/ablate.py`). "Lost" is how much weaker the proof of the planted effect becomes, in standard errors of the result, with the error of that difference.

| Taken out | Lost on number effects | Lost on word effects | Found: numbers, words | Reaches the account, % a year |
|---|---|---|---|---|
| nothing |  |  | 36%, 47% | 2.6 |
| words of reports and releases | -0.06 (s.e. 0.01) | all of it | 36%, none to find | 2.7 |
| even risk of the companies | 0.21 (s.e. 0.07) | 0.54 (s.e. 0.05) | 31%, 29% | 2.1 |
| companies 501 to 1500 | 0.23 (s.e. 0.04) | 0.06 (s.e. 0.04) | 34%, 44% | 2.1 |
| 15 of the 20 sources of common risk | -0.06 (s.e. 0.05) | 0.22 (s.e. 0.05) | 39%, 41% | 2.7 |
| memory of 2018 to 2021 | 0.33 (s.e. 0.05) | 0.42 (s.e. 0.05) | 32%, 35% | 2.2 |
| the same risk for every signal | 0.24 (s.e. 0.06) | 0.65 (s.e. 0.03) | 31%, 25% | 2.7 |

**What it shows.**

- **The whole is weak.** It finds 36% of number effects and 47% of word effects, where 80% is asked.
- **Every part helps with something, and none carries the system.** The largest loss is a third of a standard error on numbers and two thirds on words.
- **Memory of earlier years** helps most with number effects (0.33), **the same risk for every signal** most with word effects (0.65).
- **Even risk and the 1,000 smaller companies** each add about 0.2 on number effects, and about half a point a year reaches the account through each. Even risk also helps with words (0.54).
- **Taking out 15 more sources of common risk** helps with words (0.22). On numbers it is not shown to help (-0.06, s.e. 0.05).
- **The words** are needed for word effects only, and cost a little elsewhere (0.06).
- **The learning** is ahead of the published signals with fixed direction by 5 to 7 standard errors. The effects are planted on signals nobody published, so this says it can lean towards such a signal, not that one exists.
- With nothing planted, no version passed more than one of its 96 worlds.

A first table, made in worlds that were too quiet, said that 90% and 80% are found and that even risk matters most. It is withdrawn. The setting before round 23 gave the same picture: without the same risk for every signal, memory mattered most for both kinds (commit `3441bc0`).

**A limit of this table.** It says which part helps to find an effect that is there. It cannot say that one is there. On real returns the whole has no alpha to divide among its parts, so an ablation by profit would only
rank noise, and was not made. For the same reason the two ablations planned for the formulas (against the old menu, and without the new accounts) were not run: they were to follow a batch that passes.

## 4. What may be claimed

**Supported:**

1. Usual scores for trading agents reward having no skill: agents without any are "ahead of the market" in 88% to 96% of falling windows, and in 0.0% to 0.4% once matched for exposure (C2).
2. A search without a gate always finds something: 100 of 100 searches over 72 rules on paths with no signal, 5 with the gate (C1).
3. One stock at a time cannot show a realistic edge: 8% of effects of 5% a year are found, against 99% on all members with common risk removed (C7).
4. Faulty data makes alpha. With failed companies missing and prices misadjusted, the same setting was 5.7% a year ahead of VTI (p 0.035). Repaired it is 3.9% (p 0.14), and 0.9% after market risk.
5. A language model can write signals in a language that cannot do harm, inside a loop that turns down what it cannot tell from chance: no false pass in 96 worlds (so below about 3%), three batches of three sent back. It would mostly have sent back good ones too.
6. Checking a test on shuffled data flatters the test. Giving each company another's scores halves the noise, and the share of effects "found" goes from about a quarter to 90%.

**Not shown, and not to be written:** that the system beats the market, that learned signals or words earn alpha (C14), that the model's ideas beat chance (C8), that v7 or v8 has an edge (C9), that more kinds of assets help (C10).

**The argument a paper can make:** self-improving trading agents look good because of how they are scored and which data they are given. With honest data, a gate and a control drawn by chance, the improvement goes away, ours included,
and planted effects show how little such a test can see. That is a result about method. It is not a way to make money.

| Step of the argument | Experiment | State |
|---|---|---|
| Scores flatter | agents with no skill in rising and falling windows | done |
| Search flatters | the gate and each of its layers taken out | done |
| Data flatters | the same setting on faulty and repaired prices | done, one setting; both looks are counted |
| How much the test can see | planted effects in quiet and in real noise, and the ablation above | done: 90% becomes about 25%; 37% to 43% with the last change kept; 80% is reached at 6% to 8% a year |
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

A "no" here means "not shown". Even with the right formulas on the table 5% of their effects would be found in 2022-08 to 2025-10, so the three batches say little about formulas in either direction.

So the gap is not tuning. More rounds on the same data cannot close it: the test misses most effects of 4% a year, and what it lets through on a further try is as likely to be luck. Only information that the system does not have could.

## 6. What comes next

**This line of research is closed (2026-12-31).** The goals ask that 80% of effects of 4% a year be found. The best setting finds about 40%, and no listed change is left. These data cannot show such an effect, so no
further look is taken; 11 of 19 stay unused.

**Keep what has a reason, and stop searching this data.** Index funds and T-bills stay. The loop, its ledger and the closed years stay as they are for a source that deserves them.

**If a new source is wanted,** it has to pass this before money or a look is spent on it:

0. **Its terms allow this use:** fetched by a program, kept, and read by a model that picks holdings. Read the terms before the first file is fetched.
1. It says something about single companies that prices, 26 accounts and the words of filings do not (no more than 0.7 like a present signal).
2. It is dated by when it was known, includes companies that failed, and covers at least five years.
3. On planted effects of 4% a year put into it, the test finds at least 80%. Measured in worlds as noisy as the real thing. Two years of the model's reading of releases gave 24% and were not looked at.
4. It costs less than it could earn. At $30,000 a lead of 2% a year is $600.
5. Then one look on the design years, the kept companies once, and the closed years once, with the account holder's word before the last.

Point 4 rules out most paid data at this size.

**Tried on 2026-12-31: short positions from FINRA. Closed at point 0.** They are published twice a month and high ones are reported to come before low returns
([Hong and others, 2015](https://www.nber.org/papers/w21166)). [FINRA's terms](https://www.finra.org/terms-of-use) forbid copying in bulk by a program, building a database, and use with
predictive software meant to predict trades for a portfolio. The files had been fetched for a check of coverage and power before the terms were read, which was the wrong order. They are deleted, no return
was joined to them, and no look was spent. Written permission from FINRA would open this again.

**Tried on 2026-12-31: the holdings of large managers, from the SEC's 13F reports. No.** +0.56% a year (s.e. 0.88, p 0.26) in one registered look. Closed; the search for free sources ends here by the rule set before it.

**Opened again on 2027-01-01 by the account holder: several new sources, judged together once.** One signal of 4% a year is found in 22% of worlds like the real portfolio, seven
unlike each other in 83% (384 worlds, SYNTHETIC effects, equal weights, 20 bps); six in 74%. So seven go in as one test. The signals and their directions are those of papers.

| Source | Terms, read before anything was fetched | Used |
| --- | --- | --- |
| GDELT daily news files | "unlimited and unrestricted use", with a citation of [the GDELT Project](https://www.gdeltproject.org/) ([terms](https://gdeltproject.org/about.html)) | tone, companies named together |
| Lobbying reports, lda.gov | open, 15 requests a minute without a key ([terms](https://lda.gov/api/tos/)). Senate Office of Public Records cannot vouch for the data or analyses derived from these data after the data have been retrieved from LDA.gov | spending over market value |
| SEC failed deliveries and report dates | public information | on this machine already |
| Wikipedia page views | the data are free, but programs are asked for a contact address | **dropped**: the account holder gives none |
| Government contracts, USAspending | its notice on Dun & Bradstreet data forbids bulk access by programs, and company names before 2022-04 are such data | **dropped**, nothing fetched |

What checking by hand and by a second program found before any return was looked at:

- **How much is written about a company was dropped as a signal.** Of articles with its name in their address GDELT lists Union Pacific in all and Bank of America in none (two days, 173
  companies: median 88%, a quarter of them below 25%). Such a count measures the spelling of a name.
- **1% to 2% of companies had another's filings**, 109 tickers in all: a file name or a slip on one insider's form gave WFC to a property fund of Wells Fargo and AXP to AirXpanders.
  The ticker now goes to the company with the most such forms that year. The accounts and texts behind every earlier test had this fault; they are closed and are not redone.
- **The prices of 2016 to 2021 have no Facebook and no IHS Markit**, because funds have those tickers now. Those of 2020 to 2025 lack IHS Markit, Luminar and, for
  half a year, Eldorado Resorts. That is at most three of the 500 largest at a time, in every earlier test too. Not repaired.

## 7. From first principles (2027-01-01)

**What this is.** Money made in a year = capital x (interest + share in stocks x what the market pays + skill) - cost. The account has about $102,000, and the pool that skill may steer is $30,000.

| Source | What is known of it | A year, in dollars |
|---|---|---|
| The market, on about 40% of the account | 7.8% over T-bills on average since 1926, with years of large losses | about +3,200 on average |
| Interest on the rest | paid by the Treasury | what bills pay |
| Skill, if it were 1% of the pool | not shown | +300 |
| Skill, at the size published signals still have | after cost about nothing, see below | about 0 |

**What it is made of.** The data are not short, the answers are. 1,500 companies give millions of prices, but the question "did this way of choosing earn?" gets one noisy answer a day, and most of that is luck.
A system cannot improve itself faster than it is told if it was right.

**Three facts that fix what is possible.**

1. **Our bar stands at about ten times what is left of published signals.** The goals plant a lead of 4% a year for the top tenth. About 200 published signals have a median of 0.07% a month, long against short,
   since 2005 without the smallest companies ([Chen and Welch, 2026](https://arxiv.org/abs/2607.06502)): about 0.4% a year for each side, before cost. Finding 99.5% at 4% is therefore not much comfort.
2. **The new bundle needs about 1.1% in each signal to pay its own cost**, and is found in 4% of worlds at 1%, 36% at 2% and 87% at 3% ([measured](../evidence/first-principles-2027-01-01/README.md), SYNTHETIC).
   So a pass would mean much, since none of 384 worlds without an effect passes, and a "no" will mean little.
3. **Others find the same.** In tests over 2004 to 2024 trading agents built on language models have no alpha that can be told from zero ([FINSABER](https://arxiv.org/html/2505.07078v5)).

**So the problem under the others is feedback, not ideas, models or parameters.** At the noise of the bundle it takes about 30 years to show a true 1% a year. A loop that learns from profit learns nothing in that time, however
often it turns.

**What would change that: let it learn from something that answers quickly and often, and ask about money last.** The next profit report of a company is such a thing. It comes every quarter for each of 1,500 companies, and luck in
the share price has no part in it. A first trial without any price: 27 accounts put companies in the right order with 0.725 against 0.622 for a simple rule, a lead of ten standard errors, ahead in 32 of 32 quarters
([measured](../evidence/first-principles-2027-01-01/README.md)).

| | Learning from profit | Learning from the next report |
|---|---|---|
| Answers in the design years | 1 portfolio, 7.7 years | 18,863 reports, 32 quarters |
| Smallest improvement found in 80% of cases | 2% a year after cost | 0.025 of AUC |
| Costs a look at returns | yes, 11 left | no |
| What it proves | that it earns | that the system gets better at reading companies, **not** that it earns |

This is where self-improvement can be shown, and where language models have a job they can be marked on: reading reports. Whether better forecasts earn money stays a separate question with one look, and the likely answer is that the
market knows most of it already.
