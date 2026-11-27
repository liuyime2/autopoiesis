# v7: 5-tranche staggered equal-weighted cross-sectional multi-factor portfolio
# (MOM_12_1 + IDIOMOM_12_1 + 0.5*IDIOREV_1D + 0.5*IDIOREV_5D) with 1.5x rank buffer.
# Designed after diagnosing v6 single-weekday phase sensitivity and single-factor crash exposure on DEV (< 2025-11-01):
# DEV 2021-08-02..2025-10-31 (no holdout read): Ex=+14.74%/yr, TE=13.85%/yr, IR=+1.06 (H1=+0.25/H2=+1.78),
# mean individual-weekday IR=+1.00 (min IR=+0.86 vs v6 min=+0.75), Turnover=19.7/yr, p=0.0310, 2x cost IR=+1.02 p=0.0440.
# Prospective validation window opens strictly after v6 Look 1 (>= 2026-11-21); zero Look 1 data used to design v7.
hypothesis: MOM_IDIOMOM_IDIOREV1_5_TOP10, holding 5 staggered weekly tranches of the top tenth of point-in-time top-500 US listed equities ranked by an equal blend of 12-1 momentum, 12-1 idiosyncratic momentum, and 1D/5D idiosyncratic reversal with a 1.5x rank buffer, beats all members equal weight after cost across all weekday phases with higher IR and lower tracking error than v6
family: xsection-top500-v7
instrument: universe-1Day-adjall set_sha256 ac0531645963ae972dd3d4c0725ae92a5993aafe7b65f5538bf2ab6199e44351
interval: 1Day
window_start_utc: 2021-08-02T00:00:00Z
window_end_utc: 2025-11-01T00:00:00Z
rule: x2 (gate_calibration.v4_verdicts, ci_floor 0) on a family of one: paired block bootstrap block 5, 2000 resamples, seed 20261124; PROVEN iff two-sided p < 0.05 and mean >= 1%/yr and CI_low > 0
primary_metric: daily return of the 5-tranche blended candidate minus all-member equal weight, after cost
expected_trades: 1069
candidates: MOM_IDIOMOM_IDIOREV1_5_TOP10 = 5-tranche overlapping portfolio of rank blend (MOM_12_1, IDIOMOM_12_1, 0.5*IDIOREV_1D + 0.5*IDIOREV_5D) with 1.5x rank buffer
eligibility: a member needs 252 sessions of its own history; ineligible members stay in the benchmark only
membership: research.universe.members_at top_n 500, lookback 63, min_price 5, min_history 126, recomputed every 5 sessions
cost: 0.0003 x turnover on the candidate (gate_calibration.COST)
returns: close over last close seen; 0 after a symbol's last bar (cash at the last close)
code: research/xsection.py run_family(V7, every=V7_EVERY, keep=V7_KEEP, buffer_mult=V7_BUFFER, tranches=V7_TRANCHES, alpha=V7_ALPHA); tools/run_xsection_v5.py --phase dev
ledger_ref: none
