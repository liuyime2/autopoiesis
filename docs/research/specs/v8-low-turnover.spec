# v8: v7 with a quarter of the reversal weight (0.125 instead of 0.5 on each leg) and a 3x rank buffer.
# Why: 205 matched live basket orders filled 9.2 bps worse than the decision quote, and v7 replaces about 20x its
# capital a year one way, so it pays about 3.2%/yr. Reversal is the leg that turns over.
# How it was chosen: on DEV (< 2025-11-01) from a declared grid of 24 (4 blends x 3 buffers x with/without a volatility
# target). Its alpha was the best of the 24 at t = 1.29; corrected for that choice p = 0.17. Net of 10 bps it was
# +3.4%/yr against v7 with p = 0.24, and gross of cost -0.2%/yr. So NO higher return is claimed: the claim is cost.
# The forward window opens after registration. No v7 or v8 return after 2025-10-31 was read to design it.
hypothesis: the low-turnover blend pays at least 1.5%/yr less trading cost than v7 when both are rebalanced weekly
family: low-turnover-v8
instrument: universe-forward-1Day-adjall, point-in-time top 500 US listed equities; DEV on universe-1Day-adjall set_sha256 ac0531645963ae972dd3d4c0725ae92a5993aafe7b65f5538bf2ab6199e44351
interval: 1Day
window_start_utc: 2026-12-28T00:00:00Z
window_end_utc: 2027-03-27T00:00:00Z
rule: weekly cost = 2 x names replaced / names held x 8 bps; SHOWN iff at least 12 weeks and the one-sided 95% lower bound of the mean weekly saving, annualised x52, is at least 1.5%/yr
primary_metric: weekly trading cost of v7 minus weekly trading cost of v8, from targets computed by the same code on the same bars
expected_trades: 13
candidates: LOW_TURNOVER_TOP10 = rank blend (MOM_12_1, IDIOMOM_12_1, 0.125*IDIOREV_1D, 0.125*IDIOREV_5D), top tenth, equal weight, 3x rank buffer
cost: 8 bps a dollar traded is the value-weighted shortfall measured to 2026-12-24; it is fixed for this test, not re-estimated
warm_up: both chains start empty 26 weeks before the window, on names only; no return is computed
not_claimed: a higher return than v7 or than the market. At the DEV effect size that needs over ten years of forward data
code: tools/basket_shadow.py; research/xsection.py V8; DEV record by tools/run_xsection_v5.py --phase dev
ledger_ref: docs/evidence/system-review-2026-12-24/results/trials.jsonl
