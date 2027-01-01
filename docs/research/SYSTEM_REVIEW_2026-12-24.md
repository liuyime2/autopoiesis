# System review, 2026-12-24, extended to 2026-12-28

The short version, with the parts, the ablation and what may be claimed, is [the system report](SYSTEM_REPORT.md).

Goal: a stock system that gathers information, researches, acts and improves itself, and makes money.
Everything below was measured on 2026-12-24 from the live paper journal, the point-in-time universe
(DEV = 2021-08-02..2025-10-31, 1,069 sessions) and Ken French's daily portfolios. DEV was used to
choose v7 and every variant here, so DEV figures are optimistic. Scripts and outputs are in
[`docs/evidence/system-review-2026-12-24/`](../evidence/system-review-2026-12-24/README.md).

## 1. Verdict

- The system is safe and auditable. It has not shown that it can make money through skill.
- The account is up +4.00% against SPY +0.38% over 72 marked days, but alpha has t = 1.38 and is
  -0.54% without its best five days. Nearly all profit is one basket entry (v6) that caught a rebound.
- The one sealed out-of-sample year ever opened went against us: v6 returned -9.65% a year relative
  to its benchmark ([look 1](../evidence/xsection_v6/look1-interpretation.md)).
- On 2017-01..2021-07, before the years they were designed on, v7's alpha is 0.0% a year and v8's +0.5%,
  against +10.2% and +13.7% on DEV. The intervals are wide (about +-15%), so this does not refute them. It
  means no evidence outside the design window supports them.
- The language model has not added money, and the self-improvement loop has promoted nothing. Ten signals it
  proposed did no better than random ones (C8).
- Widening the search to any fund, any number of names and yearly re-tuning did not find an edge either: 13 tests,
  and nothing that can be bought passed its design years (C10, C11). Five signals from company filings and insiders' trades did not pass either (C12, C13), nor did a system that
  chooses its own signals or learns from words (C14).
- The best-supported source of money is the market itself: it has paid 7.8% a year over T-bills since
  1926 (t 4.67). Stocks are 36.6% of the account today; its measured beta over the record is 0.17.
- The one component with support outside our own data is large-cap momentum. Its long-run alpha is
  real (1963-2020 t 4.3) but weak lately (2000-2020 +3.6%/yr, t 1.25; 2020-07..2026-10 -0.7%, t -0.08).

## 2. Where the live money came from (by the strategy that opened the lot, before cost)

| Component | Fills | PnL |
|---|---:|---:|
| v6 basket (momentum) | 56 | +$4,149 |
| v7 basket (current) | 207 | +$304 |
| Single-symbol rules and model | 441 | +$234 |
| Core SPY sleeve | - | -$451 |

Three reporting errors flatter the system:
1. **"v7 +16.29% vs market"** books $3,888 of v6's gains to v7, because v7 sold the shares.
2. **"Ahead of SPY by 8 points" before the basket** was idle cash while SPY fell: beta was 0.10,
   the account lost 0.22% and SPY lost 2.52%.
3. **"Overrides net +98%"** counts holds made while the market fell. Compared within the same symbol
   and day, trades the model kept did 4.0 bps worse than those it vetoed (t = -0.85, 26 symbol-days):
   no evidence of selection either way.

The review also found that the live v7 basket was not the registered v7. The target builder passed
one membership date, so the market return was 0 on 251 of the 252 sessions its "residual" factors
read. On 2026-12-21 it shared 39 of 50 names with the registered score. On DEV the version that
traded did 2.1% a year worse (p 0.17). The fix was deployed on 2026-12-25. Live v7 results
before the first target list it builds (the week of 2026-12-28) are evidence about a different rule.

## 3. Ablation: what each part contributes

| Part | Test | Result | Decision |
|---|---|---|---|
| Momentum (12-1, residual) | remove from v7+vol target | alpha +3.7% -> -7.0% | keep: it is the engine |
| Short reversal | turnover 20.0 -> 3.9 without it, 10 bps | alpha +6.5% -> +8.4% (difference p 0.42) | cut to a quarter weight |
| Rank buffer 1.5 -> 3 and reversal x 1/4 | gross, then net of 10 bps | gross -0.2%/yr, net +3.4%/yr (p 0.24) | adopt for cost, not for alpha |
| Self-learned factor weights | walk-forward against fixed v7, DEV | -0.3% to -14.1%/yr | keep weights fixed; the long history is mixed (C4) |
| All 14 factors, equal weight | DEV IR | -0.22 against 1.12 | reject |
| Seasonality | add to v7 | IR 1.12 -> 1.06 | reject, although its own IC has t 3.4 |
| Volatility target 18% | 1963-2020 / 2000-2020 / DEV | Sharpe +0.08 (p 0.025) / +0.12 (p 0.07) / +0.01 | optional: a drawdown control, not a return source |
| Idle cash in T-bills | DEV, assuming half the account idle | CAGR 9.4% -> 11.4%, same drawdown | small here: 26% ($26,768) is idle and $18,996 is already in BIL |
| Single-symbol replay search | 792 candidates | 0 pass, but the test finds only 6% of planted edges of 20% a year and 60% at 80% a year | stop using it as the profit engine: it cannot see a realistic edge |
| Strategy evolution | 314 library strategies, 994 trials | 0 promoted, 0 passed | redirect (section 5) |
| Model veto | same symbol, same day | -4.0 bps, t -0.85 | no evidence it helps |
| Headlines read by the model | registered test, 2026-06..12 | reads news correctly (overnight rho +0.076, p < 0.001), nothing tradable after the open (5-day rho -0.025, p 0.09; added slope -10 bps, p 0.40) | reject as a trading signal |

The low-turnover design is registered as [`v8`](specs/v8-low-turnover.spec). The production code gives
it +15.14% a year against the benchmark on DEV after 10 bps a dollar, at 2.3x turnover. On the 24
weeks of target lists before its window, v7 would have paid 2.57% a year and v8 0.27%.

The best of the 24 cost-aware variants has alpha t = 1.29; corrected for picking the best, p = 0.17.
Execution: 205 matched basket orders filled 9.2 bps (s.e. 2.0) worse than the decision quote.

### New signals, tested on every member with common risk removed (2026-12-25)

`make signal-breadth` is the test C7 pointed to. On real returns with a planted effect it passes noise 5.0%
of the time and finds an edge of 5% a year for the top tenth 99.2% of the time. Its first results on DEV:

| Signal | A year, per dollar held | One-sided p | Verdict |
|---|---:|---:|---|
| Earnings drift ([`s1`](specs/s1-earnings-drift.spec)) | +0.24% (s.e. 1.36) | 0.43 | no; an effect above about 3.6% a year for the top tenth is ruled out |
| Ten signals proposed by the deployed model | mean t -0.21, best 1.06 | 0.15 at best | none passes |
| Ten random signals of the same shapes | mean t -0.03, best 1.53 | 0.07 at best | none passes |
| 300 more random signals (a yardstick) | mean t -0.06, s.d. of t 1.03 | 6.0% are below 0.05 | what pure noise gives |

The last row matters most. If price and volume held usable company-specific information in large US stocks
in these years, 300 combinations of thirteen fields would spread wider than noise: real edges with a
spread of 2% a year would put the s.d. of t near 1.3 (approximate, since the signals overlap). A cleverer
search over the same fields has nothing to find, whoever proposes the formulas.

### Which layers of the admission gate do the work (2026-12-25)

Each layer was removed alone, under rules written first
([`ablation_spec.md`](../evidence/system-review-2026-12-24/ablation_spec.md)): 400 synthetic searches of
72 rules with no signal, and 800 single-rule paths at each planted strength. The rebuilt verdicts equal the
gate's own on all 31,200 rules.

| Layer removed | Searches with a false pass, of 400 (25 with the full gate) | Detection gained at 20% / 80% a year, points | Reading |
|---|---:|---:|---|
| Bootstrap test, all of it | +364 | +42.2 / +5.8 | does most of the work |
| Correction for the number of rules | +117 | 0 / 0 (one rule only) | needed: a search passes 36% of the time without it |
| Positive return | +7 | 0 / 0 | one short of the 8 set beforehand; costs nothing |
| Overfit check | +3 | +2.4 / +3.6 | **not shown to help, and it rejects real edges** |
| Fewer than 5 trades | +2 | 0 / 0 | not shown to help; costs nothing |
| Survives 3x cost | 0 | 0 / 0 | redundant in this test |

By the rule set beforehand the overfit check was proposed for removal, and **the account holder decided to
remove it on 2026-12-25**. The changed gate was rerun on 2,428 of the paths and decided every one as predicted:

| | With the overfit check | Without it (now) |
|---|---:|---:|
| Search of 72 rules, no signal: false pass | 25/400 = 6.2% | 28/400 = 7.0% (4.9 to 9.9%) |
| One rule, no signal: false pass | 1.9% | 2.4% |
| Finds an edge of 20% a year | 11.0% | 13.4% |
| Finds an edge of 80% a year | 89.2% | 92.9% |

On real bars the 110 candidates it used to reject are now rejected by later layers, so still 0 of 792 pass.
The effect is small: the gate misses about 87% of edges of 20% a year, because it tests one symbol at a
time. The walk-forward verdict used by `make research-search` has its own overfit rule, which was not
tested and is unchanged. C1 in section 7 was measured with the check in place.

## 4. What can be proven, and when (80% power, one-sided 5%)

| Claim | Time needed |
|---|---|
| Low-turnover design pays less cost | weeks |
| v7 alpha, if the DEV size is real | 14 years |
| v7 alpha, if half the DEV size | 55 years |

A forward paper record cannot settle alpha in a useful time. Evidence for alpha must come from
breadth (more independent bets), longer history and other markets; the forward record is for cost,
execution, safety and detecting failure.

## 5. Where better evidence exists: breadth across sources of return

One composite was fixed before running: equal thirds of large-cap high momentum, high profitability
and value (Ken French, value weighted, gross of cost).

| Alpha per year (t) | 1963-1999 | 2000-2020 | 2020-2026 | 2000-2026 |
|---|---:|---:|---:|---:|
| Momentum alone | +2.4% (3.28) | +2.1% (1.30) | -1.4% (-0.38) | +1.5% (0.99) |
| Composite | +1.9% (4.87) | +1.3% (1.54) | +3.4% (1.91) | +1.7% (2.21), 95% CI [+0.3%, +3.2%] |

Market-adjusted returns of the three correlate between -0.34 and +0.07, so they diversify.

**The follow-up test did not support buying this.** Equal thirds of MTUM, QUAL and VLUE, fixed in
[`etf_spec.md`](../evidence/system-review-2026-12-24/etf_spec.md) before any fund bar was fetched, had
alpha **-1.35% a year** against SPY over 2016-01 to 2025-10, 95% CI [-3.38%, +0.72%]: not shown. Two
other fund families came out at +0.1%. The published composite itself made only +0.46% (t 0.32) on the
same days, so most of the shortfall is the premium shrinking, not only the funds missing it.

Profitability is the exception: +2.25% a year (t 1.87) since 2016 in the published portfolio. QUAL
correlates only 0.20 with it, so a fund does not deliver it and it would have to be built from filings.
It was noticed among three sources after the test, so it is a lead and not a result.

**What pays without any skill.** The table is descriptive, from Ken French's market and T-bill returns.

| Market exposure (rest in T-bills) | Yearly return since 2000 | Worst fall since 2000 | Worst fall since 1926 | 5-year periods that lost money |
|---:|---:|---:|---:|---:|
| 0.17 (measured over the record) | 3.3% | -10% | -22% | 5% |
| 0.40 (near today's 36.6% in stocks) | 5.0% | -24% | -48% | 6% |
| 0.60 | 6.3% | -36% | -65% | 7% |
| 1.00 | 8.5% | -55% | -84% | 12% |

Going from 0.40 to 0.60 has been worth about 1.3 points a year since 2000, for a worst fall of 36%
instead of 24%. It is payment for risk, not skill, and how much
loss is acceptable is the account holder's decision.

**Decided on 2026-12-25: stay near 40%.** This needs no change of settings. All stock in the account comes from
two fixed rules: the v7 basket ($29,018 held, pool $30,000) and the SPY sleeve ($8,883 held, pool $20,000).
At today's equity their pools allow between about 29% (sleeve at zero) and 48% (both full). Nothing steers
the total to 40%; it stays near it because of those two pools. If v7 keeps its DEV beta of 1.12, 36.6% in
stocks acts like about 40% in the market.

The table assumes the rest is in T-bills, and it is not: 19.2% of the account is 249 shares of TLT, long
Treasuries that no rule has traded since 2026-10-30, $1,575 below cost. On real 2016-2025 bars that holding
moves the worst fall of a 40% stock account from -14.5% to -16.2% and its return from 7.4% to 7.2% a year. It
helped in 2016-2020 and hurt in 2021-2025, so the evidence does not say to sell or to keep it, only that no
rule decides it (`scripts/bond_sleeve.py`).

## 6. The system after this review

| Module | Job | Evidence |
|---|---|---|
| M1 Market data | point-in-time members, bars, fills | leak tests in the gate |
| M2 Fixed-rule portfolio | a chosen level of market exposure. Two index funds and the SPY sleeve; the momentum tilt has no support outside its design years and is no longer funded | sections 1, 3, 5 and 12 |
| M3 Capital use | cash in T-bill ETFs, live since 2026-12-26; optional volatility target | interest, not skill (section 10); section 3 |
| M4 Guardian and executor | hard limits, paper only, market open | bypass tests in the gate |
| M5 Research loop | the model proposes hypotheses; code tests them; a trial ledger counts them | single-symbol search is blind to realistic edges (C1); the all-member test that replaces it is built and calibrated (C7), run by hand; portfolios of funds go through `make backtest` (section 10) |
| M6 Honest accounting | PnL by opener, beta-adjusted benchmark, measured cost | C2; live since 2026-12-25 |

The model moves from trading every five minutes to M5, proposing and explaining. It never sets
weights, limits or orders on its own evidence.

## 7. Claims and the experiments behind them

C1, C2 and C4 were run on 2026-12-24 under rules written first
([`claims_spec.md`](../evidence/system-review-2026-12-24/claims_spec.md)). Two of the three did not
come out as hoped, and the claims are changed to match.

| Claim | Result | What may be written |
|---|---|---|
| C1 The admission gate stops false discoveries and finds real ones | One rule: 7 of 400 no-signal paths pass (upper bound 3.6%), against 172 of 400 without a gate. Search over 72 rules: 5 of 100 pass (upper bound 11.2%), against 100 of 100. On 500 new paths the search rate is 5.6% (3.9 to 8.0%). Detection is 6% at 20% a year and passes half only at 80%. Repeated on SPY and IWM paths on 2026-12-25: the search passes 25 of 400 (4.3 to 9.1%) against 400 of 400 without a gate; detection at 20% a year is 12% and 10% | **Partly supported.** The gate removes most false discoveries. The registered 5% bound was not met for the search. It does not find edges of a realistic size |
| C2 Common agent metrics overstate skill | Agents with no skill are "ahead of the market" in 88.5% and 96.3% of falling windows and in none of the rising ones. The corrected test calls 0.0% and 0.4% skilled. Seller booking hands 90.6% of one basket's gain to the next. A random veto is worth +86.8 bps a trade on falling days and -85.5 on rising ones | **Supported**, and it matches the three errors in our own record |
| C3 A model reads public headlines correctly but they are not tradable after the open | Shown in two windows with different models, and on 2026-12-25 for a second model on the same 12,000 headlines ([rules](../evidence/system-review-2026-12-24/ablation_spec.md)): qwen3:8b agrees with gemma4:e4b (correlation 0.79), relates to the overnight move (rho +0.068, p < 0.001), and to the five days after the open with the wrong sign (rho -0.029, p 0.029) | **Supported** for these models, this feed and entry at the open |
| C4 Fixed weights beat learned weights | Over 1968-2026 the learner is ahead by 1.49% a year (p 0.004) | **Refuted as stated.** Exploratory: the lead is a half weight on short-term reversal before 2000, gross of cost. Without reversal the difference is -0.43% (p 0.34) |
| C5 v8 pays less to trade than v7 | Registered; the window opens on 2026-12-28 | Nothing before twelve weeks of data |
| C6 A breadth composite earns alpha | +1.7% a year since 2000 in published portfolios, but +0.46% since 2016, and -1.35% in funds that can be bought | **Not shown.** Its best part, profitability, was then tested from filings: not shown either (C12) |
| C7 Breadth makes a realistic edge detectable | Edge of 5% a year for the top tenth, four years of data: one stock 8%, all names neutral 99% for a signal free of common risk; 7% and 26% for momentum | **Supported only for signals free of common risk.** The registered rule needed both |
| C8 The model proposes better signals than chance | Mean t -0.21 for its ten against -0.06 for random ones; random groups match or beat it 70% of the time | **Not supported**, for one small model and thirteen price, volume and event fields. A 30B model writing formulas: not shown either (section 18) |
| C9 v7 and v8 earn alpha before their design window | 0.0% and +0.5% a year, 95% intervals [-16, +14] and [-17, +16], one look | **Not shown.** The registered power was low, so not refuted either |
| C10 Holding more kinds of assets, or more names, beats the market | Six fixed fund portfolios on their design years: +1.0% to +3.0% a year, none passes after correction. One, opened once on 1992-2004, passes (+2.19%, p 0.024) and has +0.57% (t 0.98) left without bonds. 10 to 250 random stocks: the same 8.6% to 8.8% a year | **Not shown.** Breadth of holdings lowers luck. It is not breadth of evidence, which is what C7 is about |
| C11 Re-tuning on past years finds an edge | Four yearly-tuned versions with funds or stocks: +1.0% to +3.5% a year, none passes. On 49 published industries it passes (+3.08%) and has made +0.43% since 2010, and they cannot be bought | **Not shown** for anything that can be bought. The best setting known afterwards looks 0.5 to 7.5 points a year better than the one that could be chosen |
| C12 Company accounts predict which large stocks do better | Cash profit +0.99%, accruals +0.78%, profit change +1.53% a year per dollar held, common risk removed, 2021-2025; best p 0.16 against 0.0167 | **Not shown.** All lean the published way; four years cannot separate effects this small from zero. The text of filings was not read |
| C13 Changed reports and insiders' trades predict which large stocks do better | Reports like the year before +1.17%, insiders as net buyers +0.66% a year per dollar held, 2021-2025; p 0.17 and 0.31 against 0.01 | **Not shown.** Both change sign between the halves |
| C14 The system can learn its own alpha from numbers and words | Choosing among 65 signals: +1.86% a year after cost on the top 500 (p 0.25), +0.27% on ranks 501 to 1500 (p 0.43). Words of filings -0.18%, of earnings releases -0.21% | **Not shown.** Ahead of every control in both company groups, never by more than chance allows |

**What each claim is held against, and how often it was tried** (2026-12-30; counts from the ledgers and the rules written first). Being on this list says
that a claim can be checked, not that it is true.

| Claim | Control or ablation | Tries | What limits it |
|---|---|---|---|
| C1 | no gate; each of six layers taken out | 2 studies, 3 tapes | synthetic paths; one symbol at a time |
| C2 | agents with no skill; a veto drawn by chance | 1 study | the kinds of market window tried |
| C3 | a second model on the same headlines | 2 windows, 2 models | one feed, entry at the open |
| C4 | fixed weights; without short-term reversal | 1 test, then exploration | gross of cost |
| C5 | v7 in the same weeks | 1 registered, not yet judged | no result before twelve weeks of data |
| C6 | the market; three fund families | 1 composite, 3 fund versions | funds since 2016 only |
| C7 | six portfolio forms; nothing planted | no test of real returns | planted effects |
| C8 | as many and 300 more signals drawn by chance | 10 tests | one small model, thirteen fields |
| C9 | the market | 1 look, v7 and v8 | low power |
| C10 | equal and random holdings | 7 on design years, 1 confirmation | mostly from falling interest rates |
| C11 | the best setting known afterwards | 5 | what passes cannot be bought |
| C12 | common risk taken out; the published direction | 3 tests at 0.0167 | four years |
| C13 | the same | 2 more, at 0.01 | four years; both change sign |
| C14 | published signals, equal parts, weights by chance | 5 tests | long and short; not what the account may hold |

C7 plants the same signal in real returns and tests it in six portfolio forms
([`breadth_spec.md`](../evidence/system-review-2026-12-24/breadth_spec.md)). Chance of detecting it, one
test at 5% (in brackets, after paying for a 72-rule search):

| Form | Signal free of common risk | Momentum |
|---|---:|---:|
| One stock (the loop today) | 8% (0%) | 7% (0%) |
| Long-only top 50 (the basket today) | 66% (12%) | 17% (0%) |
| All names, weighted by score | 97% (61%) | 21% (1%) |
| All names, common risk removed | 99% (78%) | 26% (2%) |

**C1 on the live screen** was already measured, and belongs in the paper. The screen that decides whether a live strategy may add
rejected every synthetic strategy on paired records, perfect skill included, because a correct trade was counted as wrong
([2026-11-25](../evidence/gate_calibration/2026-11-25-live-screen/README.md)). Fixed and re-calibrated for being run every day
([2026-11-26](../evidence/gate_calibration/2026-11-26-sequential/spec.md)), it ever passes 2.5% to 4.0% of strategies with no skill, 37.5%
of those with half of perfect skill and 95.9% of perfect ones (SPY only, 31 days). In the live journal 6 of 675 screened
strategies hold a pass as their last verdict. All six are retired, so none trades.

Two things follow. The form of the test matters more than who proposes the idea: the loop has been
using the one form that cannot see anything. And momentum cannot be settled on four years in any form
(21 years at best), so more tuning of v7 or v8 on this data cannot produce proof. Signals specific to a
company, such as filings and news, can be settled in two to three years of data. That is where a model
that reads has a testable job.

### The argument the evidence supports

1. A trading agent that improves itself is judged by metrics that reward having no skill (C2).
2. With honest accounting and a gate, most apparent improvements disappear, ours included: 994 trials,
   none admitted, and three flattering figures withdrawn (C1, section 2).
3. The same gate cannot see a realistic edge in one symbol over four years. Searching rules one stock
   at a time therefore cannot work, whatever proposes the rules. This is the main finding.
4. Breadth fixes that for signals specific to a company, tested on all names with common risk removed,
   and does not fix it for momentum (C7). The first composite tried did not survive in funds that can
   be bought (C6), so being able to detect an edge is not the same as having one.
5. Built and calibrated, that test finds nothing in price, volume or earnings dates, and the model's ideas
   score like random ones (C8). Design-window returns of 10% to 14% a year become 0% on earlier years (C9).
6. Neither more kinds of assets nor yearly re-tuning changes this in anything that can be bought (C10, C11). A window opened
   once is not enough either: the one confirmation here was mostly the bond market.
7. The numbers in company accounts, the first source outside prices, do not pass either (C12). What is left for a model is
   the text of filings, turned into company-specific scores for every member, few in number and written down first.

One more finding belongs in the paper because it changes results silently. The broker's asset list lacked
about half of the large companies acquired in 2016-2021. Asking the tape as of each year recovered them.

The paper should not claim that the agent beats the market. Its ablations now all have a result:

| Ablation | What happens without the part | Where |
|---|---|---|
| Gate off | every search "finds" a rule: 400 of 400, against 25 | layers table, section 3 |
| Trial count ignored | 142 of 400 searches pass, against 25 | layers table, section 3 |
| Seller booking in place of opener booking | 90.6% of one basket's gain is credited to the next | C2 |
| No matching for market exposure | 88.5% to 96.3% of falling windows look like skill, against 0.0% to 0.4% | C2 |
| Model's veto replaced by none | kept trades do 4.0 bps worse than vetoed ones, t -0.85: no loss | section 3 |
| Model's signals replaced by chance | random signals score the same (p 0.70) | C8 |
| Model swapped for another | the same reading of news, and still not tradable | C3 |
| One symbol in place of all members | detection of a 5% edge falls from 99% to 8% | C7 |
| Settings chosen with hindsight, not on past years | funds +3.34% a year in place of +1.84%; whole account +1.55% in place of +1.04% | C11 |
| Bonds left out of the comparison | a confirmed +2.19% a year in place of +0.57% | C10 |
| No correction for earlier tests | the 40/60 account passes (p 0.036) in place of failing (p 0.21) | C10 |
| No T-bill holding | about $1,100 a year less interest, by arithmetic; not yet observed | section 10 |

Still to do: C2 on other agents' published trade logs, and C5 (data from 2026-12-28 to the spring). Every table should carry its trial
count and its failures.

## 8. Gap to the goal

| Needed | Today | How to close it |
|---|---|---|
| A return source with real support | about 40% in stocks, chosen on 2026-12-25; momentum weak since 2000 | exposure is settled. The numbers in filings were tested and do not pass (C12); without a new source, the stock share goes into index funds from 2026-12-28 (section 12) |
| Costs below the edge | 9 bps a trade, 20x turnover, about 3.2%/yr | index funds, close to nothing. Neither v7 nor v8 has shown an edge worth its cost (C9) |
| Capital at work | 26% in cash until 2026-12-28 | T-bill ETFs for all but $5,000, approved on 2026-12-26 (section 10) |
| Self-improvement that improves | 0 of 994 trials passed, in a form that finds a 5% edge 8% of the time | the all-member test is ready; it needs better information, not more formulas (C8) |
| Proof | 72 days; alpha needs decades | long history for return claims, forward record for cost and safety |

## 9. Audit of the running system (2026-12-25)

Release `ec02606`, 2026-12-16 to 12-25: 3,569 cycles, no cycle error, no order outside Guardian, 55 fills on
average 3.9 bps worse than the decision quote. What was wrong:

| Found | Measured | Done |
|---|---|---|
| Live v7 ranked raw returns, not residual ones | 8 of the 50 names in the list traded from 2026-12-21 are not in the corrected one, rebuilt on 2026-12-25 | corrected (section 2) |
| Maintenance shares a thread with trading and re-read the record for every strategy | 244,670 rows read 494 times; 1.6 to 3.2 hours of each full session without a cycle | read once: a pass takes 24 s, not about 12 minutes; all 247 screen results identical |
| The evaluator did the same | 144.7 s an evaluation; `doctor` hit its 180 s limit and the full gate was red | 3.7 s, output byte-identical |
| Watchdog gave up on a restart after 60 s | the unit may take 330 s | waits longer than the unit |
| New trial ledgers were readable by others | one file, 0644 | created 0600 |
| Nightly job reinstalled packages into the live environment | every day | only when one is missing |
| Hourly single-symbol strategy generation | 194 of 215 reviews rejected, none promoted | **switched off by the account holder** |

**Deployed** on 2026-12-25 at 22:16 New York time, market closed, as release `790832d` (fingerprint `56376ef63c67655e`),
from the local branch, which had not been pushed. The daemon came back with no error. The full gate then passed
every class except `deploy-gate-record`, which stays red until its own record exists; with the record in
`docs/evidence/deployments.jsonl` it passed 59 of 59. In the live journal the slowest stretch of a maintenance pass,
from the PnL check to the reflection, took 601 and 589 s in the last two passes before the restart and 18, 21 and
17 s in the first three after it, on a host at load 100. Release `ec02606` is kept for rollback. Still to be seen: the first target list
from the corrected builder, and whether the gaps are gone in a real session, from 2026-12-28.

Left as they are: a name above about $1,200 (LLY, GWW) rounds to zero shares of its $600 budget, and one share would
double its weight. None of this is evidence of profit. It makes the live basket the registered one and gives the
trading hours back.

## 10. No limit on names or kinds, and a backtest of it (2026-12-26)

The account holder asked for no limit on the number or kind of holdings, and for a backtest that settles whether
the goal is met. **It is not met.** Thirteen tests, rules first, every failure kept:
[`any-asset-2026-12-26/`](../evidence/any-asset-2026-12-26/README.md).

- Nothing that can be bought passed on its design years. The nearest, 40% stocks and 60% bonds, gold and
  commodities while rising, earned +1.41% a year (p 0.21 corrected). On 1992-2004, opened once, it earned
  +2.19% (p 0.024), and +0.57% (t 0.98) without the moves of bonds.
- Choosing the whole account each year from past years only: +1.04% a year with funds (p 0.72 corrected), and +3.52%
  with v8's stocks in a range from -3.6% to +11.1%.
- More names lower luck and do not raise return. Ten names look best where v8's score was designed and are not
  distinguishable from zero before that. So the limits on names and position size stay.

**Idle cash.** T-bill ETFs paid about 5% while $26,768 lay in cash. The account holder raised the total exposure limit from
$90,000 to $105,000 for them alone. A new limit holds everything else to $71,000 together, and a buy larger than the
account's cash is refused, so the room cannot become stock or a loan. About $21,800 more earns about $1,100 a year.
That is interest, not skill, and it is not counted as progress on finding an edge.

**Deployed** on 2026-12-26 at 11:42 New York time, market closed, as release `d7362c8` (fingerprint `27dda47af28ee4db`), after CI
passed and `main` was fast-forwarded. The full gate passed every class except `deploy-gate-record`, which waits for its own
record; run alone once the record was written, it passes. Release `790832d` is kept for rollback. A rehearsal of Monday's first
rounds, on the real account at Saturday's last prices with nothing sent, gives 42 orders, none refused: $21,694 of T-bill
ETFs, 20 basket sales ($11,899) and 20 basket buys ($11,780), with cash never under $5,073. GWW and ASML cost more than their
$600 budget and are not bought. Real fills are to be checked after the open on 2026-12-28.

## 11. Round 3: company accounts (2026-12-26)

The account holder gave the SEC contact address, so the last planned round was run: three signals registered before any
filing was downloaded, 151,066 filings, 82.6% to 85.5% of members covered. **None passes**, the confirmation window stays closed, and
[the record](../evidence/filings-2026-12-26/README.md) keeps all three. The three rounds of the plan are done. By the criteria written
before them the goal is **not met**, and no strategy change is proposed for the paper account on the strength of a backtest.

## 12. Index funds in place of v7 (approved 2026-12-26, first trade 2026-12-28)

The $30,000 that followed v7 goes into VTI and ITOT, half each (`docs/research/specs/index-total-market.spec`).

| | v7 | Index funds |
|---|---|---|
| Alpha before its design years | 0.0% a year, 95% -16 to +14 | none claimed |
| Cost to trade | about 3.2% a year, $960 | a few dollars, plus fund fees of about 0.03% |
| Beta | 1.12 on DEV | 1.0 |

This does not meet the goal of beating the market. It stops paying for a selection that has not been shown to work, and
what it earns or loses is the market's: VTI fell 35% from its peak in 2020 and lost 21% in its worst year of 2016-01 to
2025-10, which on $30,000 is $10,500 and $6,400. A smaller beta also means a little less in a rising market.

No limit changes. The index is now what a new strategy must beat: it is funded from this pool only after a registered
backtest after cost and one confirmation on years no design used. v7 and v8 go on being compared for cost, without orders (C5).
Checked after twelve weeks, by rules written first: turnover below 10% of the pool, return within 0.3 points of VTI's.

**The switch, simulated first (2026-12-27).** The real daemon against a synthetic broker, 66 scenarios: a calm day is right, and
[four defects](../evidence/launch-sim-2026-12-27/README.md) showed on bad ones. One refused or lost order would have stopped all later trading. They are
fixed. This makes the system harder to stop and earns nothing: the goal is still **not met**.

**Deployed** on 2026-12-27 at 20:23 New York time, market closed, as release `21ee29e` (fingerprint `1f3f8f73d805b67b`). The account holder
accepted the one scenario that finishes a day late. The full gate passed 58 of 59 classes with only the record itself missing, then
59 of 59. Release `764c8d1` is kept for rollback.

## 13. The model out of trading, and two last public sources (2026-12-28)

**The model.** From 2026-12-01 to 12-28 it answered 5,352 trading cycles in 11.5 hours and acted on 3, each a sale the rule also wanted.
It held on all 574 the rule wanted to buy. It is no longer called in trading, and a rule may hold or reduce, not buy. Replayed on those
cycles, 5,351 actions are the same. It also moved from the GPUs to the CPU, where one decision takes 141 to 189 seconds. **Deployed** at 17:52
New York time as release `51524ca` (fingerprint `c24ccd04f91f4bae`); the full gate passed 58 of 59 classes with only the record missing.

**The signals.** What companies write and what their managers do with their own shares were the public sources left that need no model.
[Neither passes](../evidence/text-insiders-2026-12-28/README.md) (C13). The goal is **not met**. All five filing signals lean the published
way and none by more than chance does; that was noticed afterwards, so it is a question for years not yet read and not a result.

## 14. A system that learns its own signals, and a release rehearsed offline (2026-12-29)

**The alpha.** Five tests, each registered and opened once: [none passes](../evidence/learned-alpha-2026-12-28/README.md) (C14). The goal is
**not met**, and nothing was deployed for it. On planted effects the system does find signals it was not told about, so the method
works; whether real prices hold any that survive cost is what stays unproven. A language model is reading 6,663 earnings releases
published after its training data ends; its answers will be tested once.

**The rehearsal.** `make rehearse` found [four defects](../evidence/rehearsal-2026-12-28/README.md) offline. **Deployed** on
2026-12-29 at 19:49 New York time, market closed, as release `5ec1314` (fingerprint `489660a15f1495cb`). The first full gate was red: a file of the
research reader was readable by others, and the reader's load made the tests run out of time. With the reader stopped it
passed 58 of 59 classes with only the record missing. Release `51524ca` is kept for rollback. The fixes earn nothing.

## 15. From first principles: what may earn money, and what does not (2026-12-30)

An account earns from four things only. Every part of the system must raise one of them, or keep it from being lost.

| Source | What it needs | Here today |
|---|---|---|
| Being paid for risk | holding the market | $38,000 in SPY, VTI and ITOT, near the 40% the account holder chose |
| Interest | idle cash in T-bills | BIL and SGOV, all but $5,000 |
| Knowing something others do not | a score that predicts returns after cost, on many companies | none shown (C6 to C14). On the $30,000 pool, 1% a year is $300 |
| Not losing it again | low cost, hard limits, no outage | in place; the rehearsal guards it |

**Why a share may be held.** Because it is a piece of the market, or because a score with proof behind it says so after cost. There is no third reason. A
price pattern in one share, a headline or a model's opinion has been tested here and is not a reason.

**Every holding and rule against that.**

| Part | Reason | Finding | Decision |
|---|---|---|---|
| VTI, ITOT ($30,000) | the market | does what it should | keep; a proven signal is paid for from here |
| SPY sleeve (up to $20,000) | the market, less of it when volatile | the same exposure as VTI. Sizing by volatility lowers falls and has not been shown to earn | keep, its size is the chosen 40% |
| BIL, SGOV | interest | does what it should | keep |
| TLT (249 shares, about $19,800) | none: no rule buys or sells it | -0.4% a year over 2016-01 to 2025-10 against 2.0% for BIL. In a 38% stock account it added 1.5 points a year in 2016-2020 and took 2.2 in 2021-2025. It also uses up the $71,000 limit: with both pools full about $1,200 is left, and a rise of 6% in TLT stops a purchase | the account holder's to decide |
| Single-symbol rules, 320 of them, every 5 minutes | a price pattern in one share | since 2026-12-15 they held 3,704 times, sold twice and never bought | take out |
| Limits, Guardian, journal, reconciliation, rehearsal | not losing it again | needed | keep, unchanged |

**Taking the single-symbol rules out changes no order.** The real sessions of 2026-12-28 and 29 were run again through the real daemon with a
simulated broker, as they were and without the rules:

| Session | Orders with, without | Same fills | Rounds with, without | Work with, without |
|---|---|---|---|---|
| 2026-12-28 | 52, 52 | all | 755, 367 | 204 s, 41 s |
| 2026-12-29 | 0, 0 | all | 708, 318 | 165 s, 22 s |

They are taken out by two settings first (`AUTOPOIESIS_SYMBOLS` and `AUTOPOIESIS_ALLOWLIST` to SPY, BIL, TLT, and an empty strategy folder), which can be
undone in a minute. The code behind them, up to 8,375 of 24,673 lines of the package, is deleted afterwards in changes of its own. Not deployed.

**What "improves itself" means now.** Not 320 rules that are born and retired without trading, but one portfolio that sets its own weights each month, and
rounds that change how it does so. `make rounds` runs them: each round takes the goal of [`goals.json`](goals.json) that is furthest away, tries one change,
measures the whole chain and keeps the change only if it helps on worlds not used before. The next one starts by itself.

**The chain is now one.** The learned portfolio had never met the trading program. A round now takes real prices and filings through scores, weights and the
targets file to the real daemon, and compares every holding with the research calculation. Over 26 weeks the holdings agree and the results differ by
$147 ([how it was checked](../evidence/rounds/README.md)).

## 16. How the best do it, and what that changes here (2026-12-30)

Their signals are secret. What is public is how they work, and what they hold at each quarter's end. The holdings below were read from the SEC's own
files (`docs/evidence/managers-2026-12-30/holdings.py`): long US positions at 2026-09-30, without options, shorts or futures. They describe and choose
nothing here.

| Manager | Names held | Largest | Top 10 | Changed in the quarter, at least |
|---|---|---|---|---|
| Berkshire Hathaway | 30 | 25.0% | 89% | 1% |
| Renaissance Technologies | 3,151 | 2.2% | 12% | 29% |
| Two Sigma Investments | 3,785 | 1.8% | 9% | 30% |
| AQR | 4,057 | 3.0% | 13% | 16% |
| D. E. Shaw | 3,416 | 5.8% (an S&P 500 fund) | 18% | 26% |
| Citadel Advisors | 6,418 | 6.2% (funds) | 16% | 34% |
| Millennium | 3,910 | 6.5% (funds) | 18% | 34% |

There are two ways to earn, and nothing in between: thousands of small bets, each barely better than chance, or a few companies held for decades with
cheap borrowed money. A list of holdings shows neither the shorts nor the reason, and is published up to 45 days late.

| What they do | Source | Here | Decision |
|---|---|---|---|
| Combine many weak signals: 101 used at WorldQuant share 15.9% correlation on average | [Kakushadze](https://arxiv.org/abs/1601.00991) | 65 basic signals, one learned mix | keep; the text signals join the same mix |
| Hold the market's risk apart from the skill: Medallion made about 66% a year before fees in 1988-2018 with a market beta near -1 | [Cornell, reported](https://www.institutionalinvestor.com/article/b1k2fymby99nj0/Famed-Medallion-Fund-Stretches-Explanation-to-the-Limit-Professor-Claims) | common risk is removed before a signal is judged | keep |
| Spread the bets. A long-only account gets 0.3 to 0.8 of what a signal promises | [Clarke, de Silva, Thorley](https://rpc.cfainstitute.org/research/financial-analysts-journal/2002/portfolio-constraints-and-the-fundamental-law-of-active-management) | 60 names, long only | measured below |
| Start from a reason, count every try, judge once on data kept back | [Two Sigma](https://www.twosigma.com/?p=7295), [Arnott, Harvey, Markowitz](https://people.duke.edu/~charvey/Research/Published_Papers/P138_A_backtesting_protocol.pdf) | registered tests, a ledger, sealed years | keep |
| Expect less than the paper says: published signals earned 26% less on new data and 58% less after publication | [McLean, Pontiff](https://econpapers.repec.org/RePEc:bla:jfinan:v:71:y:2016:i:1:p:5-32) | the learner starts from half of what was published | keep |
| Trade patiently; real costs are far below what older studies assumed | [Frazzini, Israel, Moskowitz](https://papers.ssrn.com/abstract=3229719) | 10 bps a dollar, 20 for smaller companies | keep; do not lower it before our own fills say so |
| Distrust machine learning that earns on tiny or distressed companies | [Avramov, Cheng, Metzker](https://papers.ssrn.com/abstract=3450322) | $5 or more, the 500 to 1,500 largest | keep |
| Cut a strategy that loses: half at -5%, all at -7.5% is often reported for Millennium, second hand | [forum](https://www.wallstreetoasis.com/forum/hedge-fund/drawdown-limits-at-mms) | a daily limit for the account, none for a strategy | add before the full test |
| Buffett: cheap, safe, good companies, at about 1.7 to 1 of borrowed money. Beyond those traits no significant skill is left | [Frazzini, Kabiller, Pedersen](https://papers.ssrn.com/abstract=3197185) | value, quality and low risk are among the signals; no borrowing | keep; no borrowing |

**Copying their holdings is not a plan.** Which funds will go on doing well is hard to tell, and the positions they ask to keep confidential
[did better than the ones they show](https://business.columbia.edu/sites/default/files-efs/pubfiles/6037/Hedge_fund_skill.pdf). A signal from the filings
could be tested like any other, dated by the day of filing. It is on the list of ideas for when the present changes are used up.

**Should the account hold more names?** Measured on SYNTHETIC effects of 4% a year (48 worlds, 500 largest companies, even risk, a pool large enough that
the price of a share does not matter) and on the size, never the sign, of the real difference from the average company:

| Names | Reaches the account, a year after cost | Differs from the average company, a year | Ratio |
|---|---|---|---|
| 60 | 3.8% | 9.9% | 0.38 |
| 120 | 2.8% | 6.1% | 0.45 |
| 240 | 1.5% | 2.9% | 0.53 |

More names make the result surer and smaller. The managers above turn surer into larger with borrowed money and shorts; this account may use neither. So 60
names stay, and the proof is taken on the long and short portfolio of all companies, where it is easier to see. Holding on to names longer (a buffer of 2.5
in place of 1.5) brought 3.5% in place of 3.8% and is not used.

**What changes.** Their way of working is written down as a method ([METHOD.md](METHOD.md)), and the rounds follow it: when the list of changes is used up,
the loop proposes ideas of its own, screens them without reading a return, and holds them against as many drawn by chance. A strategy gets a stop of its own, registered with the system before the full test. It cannot be the -5% of a fund that hardly moves: at
9.9% a year of difference, an honest system would often be stopped by chance, so the levels come with that chance measured.

## 17. Should the language model write code in place of trading? (2026-12-30)

**It does not trade here since section 13.** A program scores, weighs, buys and sells. The question left is which code a model should be allowed to rewrite.

**Where better code could earn.** SYNTHETIC: six effects of 4% a year planted on basic signals of the 1,500 largest companies, 2022-08 to 2025-10, after 20 bps a dollar,
48 worlds (`docs/evidence/rounds/room.py`; the last row is an earlier test on pairs of signals, 96 worlds):

| Code | Now | At best | Room |
|---|---|---|---|
| Learning: how the signals are weighed | 2.5% a year | 3.0% for one that knows the true effects from the first day | 0.5 points, and no real learner gets all of it |
| Trading: what orders cost | 2.5% | 3.0% at half the cost, 3.6% at none | 0.5 to 1.1 points |
| Fidelity: the account against the calculation | 0.13% a year apart | 0 | none |
| Signals: an effect that no signal on the table shows | found 1% of the time | 57% once the right one is there | **nearly all of it** |

A model that writes signals works where the room is. One that rewrites the learner or the orders works on half a point, and orders and limits are where a mistake costs money.

**What others found.**

| Work | Result | What it means here |
|---|---|---|
| [FINSABER](https://arxiv.org/html/2505.07078v5): models that decide the trades themselves, 2004 to 2024 | no significant alpha; holding the shares did as well or better in most tests | do not let it trade |
| [MadEvolve](https://arxiv.org/html/2605.23007): a model rewrites strategy code | better than its start on kept back data, but one coin, 283 days, every limit order taken as filled; 39% to 54% of the validation profit was left | the form works; expect to lose half. The authors say it does not carry over to live trading |
| [AlgoEvolve](https://arxiv.org/html/2606.26173v1): the same for minutes | Sharpe 5.6 for the version picked, about 1.2 for the average one | the best of many is mostly luck |

None of the three, as far as read, compares the model with random programs. Our own test did (C8): one small model did no better than chance, choosing from a menu. That a model
that may write code does better is therefore open, and is measured, not assumed.

**Decided by the account holder on 2026-12-30, and built.** The model writes one short formula that gives every company a score on a
day from what was known that day. Before anything is held:

1. Only arithmetic on the arrays it is given: no files, no network, no other modules. It is never run as a program: this machine cannot cut a process off from the network, so our own
   interpreter (`formula.py`) reads the text and does only the operations it knows.
2. Everything after the day is deleted and it is run again. A score that changes has read the future, and is dropped.
3. The present screen: new, known for half the companies, a reason in one sentence. The model is told these fates and never a return.
4. As many formulas drawn by chance from the same operations go through the same steps. The model must beat them by two standard errors.
5. The present learner decides the weights, and a whole batch costs one of the looks that are left.

It never writes the trading program, the limits or the test that judges it. A signal that passes the full test is read by a person and committed like any other code; the daemon
goes on reading a list of targets and never runs what the model wrote. What was measured of it so far is in [METHOD.md](METHOD.md), "What an idea may be".

## 18. What the repaired data and three batches of formulas say (2026-12-31)

Numbers: [the rounds](../evidence/rounds/README.md). Everything here is on design years, after 20 bps.

**Correction, 2026-12-31:** shares of planted effects "found" were measured in worlds with half the real noise and are too high ([the rounds](../evidence/rounds/README.md), "The synthetic worlds were too quiet").

| Question | Answer |
|---|---|
| Does the present system have alpha? | **Not shown.** 0.9% a year after market risk, s.e. 3.1. The 5.7% ahead of VTI seen before came from faulty prices and more market risk |
| Do formulas a model writes beat chance? | **Not shown.** 1.5, -0.3 and 1.2 standard errors in three batches; 2 were asked. Stopped by the rule set beforehand |
| Does the machinery work? | It is honest and weak: none false in 96 worlds, about a quarter of planted effects of 4% a year found, 92% at 8% (88% at 4% was said before, in worlds that were too quiet). The daemon holds what research says in all 26 weeks |
| Can the model's reading of releases be judged? | Not yet: with two years an effect of 4% a year is found one time in four |

**Why more rounds on this data will not settle it.** The account's lead after market risk has a standard error of 3.1% a year over 6.8 judged years. To show a true 2% a year four
times out of five at p < 0.05 takes a standard error of 0.8%, which at this risk is about 100 years. The long and short portfolio of all companies is quieter (0.86%), and still needs about 30 years to
show 1%. Paper trading adds one year a year. So either an effect is large, and three searches found none that is, or it cannot be told from luck here. A further idea on
the same years mostly adds another chance to be fooled.

**What this means for making money.** The index funds and T-bills the paper account holds are the choice with evidence behind it: the market's return and the bill rate at almost no cost. Nothing found
here has earned a place in the $30,000 pool, where 1% a year is $300. The search is worth taking up again for information this system does not have, not for another way to combine what it has.

Limits: DEV was reused many times; French portfolios are gross of cost and not our fills; the news
test covers 135 days; its reversal control overlaps 14 sessions of v7's forward window, so that
overlap is disclosed and was not used to choose anything.
