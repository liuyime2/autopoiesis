# Replaces v7-v8-history.spec, which was never opened. Its bars came from the broker's asset list, and a check that read
# no return found 30 of 63 known acquisitions of 2016-2021 missing from it. These bars ask the tape for the listings as
# they were. Only the instrument changed; the window, rules, cost, test and verdicts are the same.
# One look at v7 and v8 on 2017-01-03..2021-07-30, before the window they were designed on. Registered before the
# bars were read. Both rules are frozen; nothing here chooses or changes a parameter.
# Known before: over 2016-2025 a momentum fund (MTUM) had alpha +0.2%/yr and published large-cap momentum -0.9%/yr, so
# a large positive result would be a surprise. 2020-07..2021-07 served as the warm-up of DEV's factors.
# Power is low: at DEV's noise the standard error is about 7%/yr, so NOT SHOWN is the likely outcome and is not
# evidence that a rule is worthless. What this can do is contradict DEV.
hypothesis: v7 and v8 each earn alpha against the member average after 10 bps on every dollar traded
family: v7-v8-history-asof
instrument: universe-2016-asof-all (tools/fetch_universe_history.py), point-in-time top 500 by dollar volume, exchange-traded products left out, the $5 rule on raw closes
interval: 1Day
window_start_utc: 2017-01-03T00:00:00Z
window_end_utc: 2021-07-30T23:59:59Z
rule: scores, buffers and tranches from research/xsection.py V7 and V8 unchanged; cost 0.0020 per unit of one-way turnover for both
primary_metric: market-model alpha of the daily return on the member average; 21-session block bootstrap, 4000 draws, seed 20261225, two-sided
expected_trades: 1150
verdict: CONFIRMED iff Holm p over the two is below 0.05 and alpha is above zero; CONTRADICTED iff the 95% interval lies below zero, or excludes that rule's DEV alpha measured the same way; otherwise NOT SHOWN
also_reported: excess return, beta, turnover, drawdown, the same figures on DEV, and v8 minus v7
opened: once
data_rule: opened only if at least 90% of the known exits in scripts/delisted_check.py are present, on dates and counts alone
ledger_ref: none
