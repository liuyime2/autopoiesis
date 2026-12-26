# Addendum 2, fixed 2026-12-26 before any tuned result was computed: does tuning on history make money?

Each January every setting in a declared grid is scored on data up to the previous year end only, by the t-value of its market-model
alpha since the start. The best one is traded for that year. The joined years are the result: no year is scored with itself in
view. This backtests the improvement process, not one rule. Costs, dates, delay and T-bills as in spec.md.
- W1 funds: the 12 funds. Look-back 63/126/189/252, skip 0/21, best 2/4/6, T-bill filter on/off, equal or inverse-volatility
  weight: 96 settings. Traded 2010-01 to 2025-10.
- W2 industries: French 49. Look-back 63/126/189/252, skip 0/21, best 3/5/10/15/20, filter on/off: 80 settings. Traded 1975-01 to 2025-10.
- W3 account: 40% SPY, 60% in the six non-stock funds, look-back and skip as above, best 2/3/6, filter on/off, both weights: 96
  settings. Traded 2010-01 to 2025-10.
Judged: alpha against SPY (W2: French market), Holm over three, SHOWN iff p < 0.05 and alpha > 0 in both halves (W1, W3 split at
2017-12-31; W2 at 2009-12-31, because the industry effect was already seen to fade after that; this split is chosen knowing it).
Reported: in-sample alpha of the setting chosen with hindsight, the median setting, and the tuned process, on the same days.
The settings overlap parts A and C, whose results are known. The process has never been scored.
