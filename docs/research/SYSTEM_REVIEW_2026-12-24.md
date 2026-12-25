# System review, 2026-12-24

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
- The language model has not added money, and the self-improvement loop has promoted nothing.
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
traded did 2.1% a year worse (p 0.17). The fix is on this branch and is not deployed, so live v7
results up to the deployment are evidence about a different rule.

## 3. Ablation: what each part contributes

| Part | Test | Result | Decision |
|---|---|---|---|
| Momentum (12-1, residual) | remove from v7+vol target | alpha +3.7% -> -7.0% | keep: it is the engine |
| Short reversal | turnover 20.0 -> 3.9 without it, 10 bps | alpha +6.5% -> +8.4% (difference p 0.42) | cut to a quarter weight |
| Rank buffer 1.5 -> 3 and reversal x 1/4 | gross, then net of 10 bps | gross -0.2%/yr, net +3.4%/yr (p 0.24) | adopt for cost, not for alpha |
| Self-learned factor weights | walk-forward against fixed v7 | -0.3% to -14.1%/yr | reject; keep weights fixed |
| All 14 factors, equal weight | DEV IR | -0.22 against 1.12 | reject |
| Seasonality | add to v7 | IR 1.12 -> 1.06 | reject, although its own IC has t 3.4 |
| Volatility target 18% | 1963-2020 / 2000-2020 / DEV | Sharpe +0.08 (p 0.025) / +0.12 (p 0.07) / +0.01 | optional: a drawdown control, not a return source |
| Idle cash in T-bills | DEV, assuming half the account idle | CAGR 9.4% -> 11.4%, same drawdown | small here: 26% ($26,768) is idle and $18,996 is already in BIL |
| Single-symbol replay search | 792 candidates | 0 pass; the gate finds 60% of planted signals | stop using it as the profit engine |
| Strategy evolution | 314 library strategies, 994 trials | 0 promoted, 0 passed | redirect (section 5) |
| Model veto | same symbol, same day | -4.0 bps, t -0.85 | no evidence it helps |
| Headlines read by the model | registered test, 2026-06..12 | reads news correctly (overnight rho +0.076, p < 0.001), nothing tradable after the open (5-day rho -0.025, p 0.09; added slope -10 bps, p 0.40) | reject as a trading signal |

The best of the 24 cost-aware variants has alpha t = 1.29; corrected for picking the best, p = 0.17.
Execution: 205 matched basket orders filled 9.2 bps (s.e. 2.0) worse than the decision quote.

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

Market-adjusted returns of the three correlate between -0.34 and +0.07, so they diversify. This is
the best-supported next step, and an honest size for the prize: one to three per cent a year over
the market before cost, not the +15% DEV shows. It needs fundamentals as they were known on each
date. These portfolios are published factors, so part of the past return may not persist.

## 6. The system after this review

| Module | Job | Evidence |
|---|---|---|
| M1 Market data | point-in-time members, bars, fills | leak tests in the gate |
| M2 Fixed-rule portfolio | momentum now; profitability and value next; low turnover | sections 3 and 5 |
| M3 Capital use | cash in T-bills; optional volatility target | section 3 |
| M4 Guardian and executor | hard limits, paper only, market open | bypass tests in the gate |
| M5 Research loop | the model proposes hypotheses; code tests them; a trial ledger counts them | 994 trials, 0 false promotions observed, 60% power on planted signals |
| M6 Honest accounting | PnL by opener, beta-adjusted benchmark, measured cost | section 2 shows why it is needed |

The model moves from trading every five minutes to M5, proposing and explaining. It never sets
weights, limits or orders on its own evidence.

## 7. Claims and the experiments that must support them

| Claim | Status today | Experiment | Fails if |
|---|---|---|---|
| C1 The admission gate stops false discoveries and still finds real ones | partly shown: 0/40 null passes, 24/40 planted signals found | larger null and planted-effect runs at several effect sizes; compare with an ungated search | false passes exceed the stated rate |
| C2 Common agent metrics overstate skill | shown on our own record (three errors, section 2) | recompute raw excess, closer-booked PnL and veto value against exposure-matched versions; replay with random and always-hold agents | the corrected and raw figures agree |
| C3 A language model's reading of public headlines is accurate but not tradable after the open | shown twice, different models and windows | add a second model and post-cutoff months; report the overnight part as a positive control | a registered post-open test passes |
| C4 Fixed simple weights beat self-tuned weights at this sample size | shown on DEV only | repeat the learner on 1963-2026 factor portfolios | the learner wins net of cost |
| C5 Low turnover keeps the gross return and saves cost | cost shown; return difference not significant | registered forward comparison of paid cost against v7 | saving below 1.5%/yr |
| C6 A breadth composite earns positive alpha | long-run support, not yet built here | implement on point-in-time filings, one registered test, then forward | the registered test fails |

The paper should not claim that the agent beats the market. Its contribution is a self-improving
trading agent that can tell when it has *not* improved, with the accounting that makes this visible.
Core ablations: gate off, ledger off, opener/closer booking, exposure matching off, model replaced
by random choice, model replaced by the rule. Every table reports trial counts and all failures.

## 8. Gap to the goal

| Needed | Today | How to close it |
|---|---|---|
| A return source with real support | momentum alone, weak since 2000 | breadth composite (C6) |
| Costs below the edge | 9 bps a trade, 20x turnover, about 3.2%/yr | low-turnover version, about 0.4%/yr |
| Capital at work | 26% in cash | about $6,000 more fits under BIL's $25,000 cap; the rest needs the account holder |
| Self-improvement that improves | 0 of 994 trials passed | search portfolios and data sources, not single symbols |
| Proof | 72 days; alpha needs decades | long history for return claims, forward record for cost and safety |

Limits: DEV was reused many times; French portfolios are gross of cost and not our fills; the news
test covers 135 days; its reversal control overlaps 14 sessions of v7's forward window, so that
overlap is disclosed and was not used to choose anything.
