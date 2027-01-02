# What the system can learn from (2027-01-01)

Two measurements behind section 7 of [the system report](../../research/SYSTEM_REPORT.md). Neither reads a real return of a signal; no look was spent.

## 1. How large an effect has to be before the bundle earns, and before the test sees it

SYNTHETIC effects planted in each of the five new signals, 384 worlds as noisy as the real portfolio, equal weights, 20 bps, 2018-03 to 2025-10 (`tools/rounds.py signal` with other sizes). The size
is the yearly lead of the top tenth of companies. Standard error of the yearly result 0.79.

| Planted in each signal | 0% | 0.5% | 1% | 2% | 3% |
|---|---|---|---|---|---|
| Earned after cost, % a year | -1.24 | -0.66 | -0.07 | +1.10 | +2.27 |
| Found | 0% | 0.5% | 3.6% | 36.2% | 86.5% |

## 2. Can the next profit report be foretold

[`foretell_profit.py`](foretell_profit.py): real filings, no price. Before each quarter it learns from the reports whose outcome was filed by then, and says for each company if its next report will show
more profit over twelve months. 18,863 reports in 32 quarters, 2017-04 to 2025-08; the standard error is that of the quarters.

| | 27 accounts | last change only | lead |
|---|---|---|---|
| Order right (AUC; 0.5 is chance) | 0.725 | 0.622 | **0.103** (s.e. 0.010), ahead in 32 of 32 quarters |
| Direction right | 67.7% | 63.4% | 4.2 points (s.e. 0.9), ahead in 24 of 32 |

**Limits.** One setting, tried once. Not yet worked out a second time by other code. Part of it is easy: a loss that happens once drops out after a year. Being ahead of a simple rule is not being ahead of the market,
which reads the same accounts, and nothing here says that it earns money.
