# Three offline experiments for the paper's claims, fixed 2026-12-24 before any was run

Known when this was written: the earlier gate calibration (40 null and 40 signal runs; the planted
signal was 80% a year), the learned-weights result on DEV, and the live record in the review.

## C1. The admission gate
SYNTHETIC price paths made by shuffling the demeaned daily returns of AAPL (cutoff 2025-11-01), with
the planted z-score continuation of `replay_rsi.calibrate_null_and_signal`.
- 400 paths with no signal; 400 each with 5, 10, 20, 40 and 80% a year planted.
- Ungated comparison on the same paths: accept when out-of-sample net return is above zero.
- Search form: 100 no-signal paths, all 72 rules of `default_rule_grid`, count paths where any rule passes.
Supported iff the gate's false-pass rate has a 95% Wilson upper bound of at most 5% in both the single
and the search form. The detection curve is reported whatever it is; "still finds real ones" is
supported only at strengths where detection is at least 50%.

## C2. Common agent metrics overstate skill
REAL DEV returns (top 500 members, 2021-08..2025-10); the agents have no skill by construction.
- Agents: random (30% of capital in 50 random members, redrawn weekly, 10 bps a dollar, rest idle) and
  hold (30% in 50 random members, never traded within a window). 200 seeds each, every window of 72
  sessions starting 21 sessions apart.
- Raw metric: account return above the market's. Corrected: market-model alpha with t above 2.
Supported iff, in windows where the market falls, the raw metric calls more than 80% of no-skill
windows "ahead", and over all windows the corrected metric calls at most 10% skilled.
- Handover: basket A is held for 5 sessions and replaced by random basket B, which sells A's shares.
  Reported: the share of A's gain that seller booking credits to B (expected: all of it).
- Veto: a random veto of BUY signals. Reported: its value per blocked trade in falling and rising markets.

## C4. Fixed simple weights against learned weights
REAL Ken French daily portfolios, value weighted, gross: large-cap high momentum, high profitability,
high value, and short-term losers (quintile 5 by size, 1 by prior month).
- Fixed: equal quarters. Learner: weights proportional to the trailing 5-year Sharpe ratio of each
  source's market-adjusted return, floored at zero, reset monthly from data before the month.
- Primary: learner minus fixed in market-adjusted return, 1968-07..2026-10, blocks of 21 days, 4,000
  draws, two-sided. Also reported, not judged: 3-year, 10-year and half-shrunk learners.
C4 is refuted iff the learner is ahead with p < 0.05. "No significant difference" supports only
"learning weights has not been shown to help".
