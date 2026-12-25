# The fallback to s1, fixed at the same time. The event is read off the tape, so no name is missing: the latest session
# in 60 whose volume was three times its 63-session median. It runs only if s1's dates cover less than 90%.
hypothesis: members whose price rose against the market on their last day of extreme volume go on to beat those that fell, for 60 sessions
family: volume-shock-drift
instrument: top 500 US equities by dollar volume, point in time, exchange-traded products left out; DEV universe-1Day-adjall ac0531645963, CONFIRM universe-2016-sip-all
interval: 1Day
window_start_utc: 2021-08-02T00:00:00Z
window_end_utc: 2025-10-31T23:59:59Z
primary_metric: mean daily market-adjusted return of the neutral weights, per dollar of gross exposure
expected_trades: 214
trials_in_family: 1
signal: {"combine": "sum", "terms": [{"field": "volume_shock_return", "window": 5, "sign": 1}]}
rule: tools/signal_breadth.py; PASS on dev iff one-sided p < 0.05, then CONFIRM once on 2017-01-03..2021-07-30, Holm over everything confirmed
not_claimed: a tradable profit. The test needs short positions; a pass leads to a separate long-only test after 10 bps a dollar
ledger_ref: none
