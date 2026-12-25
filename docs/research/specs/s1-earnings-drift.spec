# Earnings drift: prices keep moving the way they moved on the report. Registered 2026-12-25 with its fallback, s2.
# Known before: an October study of 120 large caps saw rho +0.072 (p 0.004) for this effect on 2016-2026, so neither
# window is wholly new to the idea. The effect is reported to have weakened in large stocks. No return on this
# universe was read before registration.
# Order of work: coverage of the dates first. Coverage is the share of (member, weekly reset) pairs on DEV with a
# report in the previous 100 days. At 90% or more this spec runs and s2 does not. Below 90% s2 runs and this does not.
hypothesis: members whose price rose against the market on their last earnings report go on to beat those that fell, for 60 sessions
family: earnings-drift
instrument: top 500 US equities by dollar volume, point in time, exchange-traded products left out; DEV universe-1Day-adjall ac0531645963, CONFIRM universe-2016-sip-all
interval: 1Day
window_start_utc: 2021-08-02T00:00:00Z
window_end_utc: 2025-10-31T23:59:59Z
primary_metric: mean daily market-adjusted return of the neutral weights, per dollar of gross exposure
expected_trades: 214
trials_in_family: 1
events: earnings_dates.json
signal: {"combine": "sum", "terms": [{"field": "earnings_return", "window": 5, "sign": 1}]}
rule: tools/signal_breadth.py; PASS on dev iff one-sided p < 0.05, then CONFIRM once on 2017-01-03..2021-07-30, Holm over everything confirmed
not_claimed: a tradable profit. The test needs short positions; a pass leads to a separate long-only test after 10 bps a dollar
ledger_ref: none
