# random arm of proposer_spec.md
hypothesis: members with a high score beat members with a low score, with common risk removed
family: proposer-random
instrument: top 500 US equities by dollar volume, point in time, exchange-traded products left out
interval: 1Day
window_start_utc: 2021-08-02T00:00:00Z
window_end_utc: 2025-10-31T23:59:59Z
primary_metric: mean daily market-adjusted return of the neutral weights, per dollar of gross exposure
expected_trades: 214
trials_in_family: 10
events: earnings_dates.json
signal: {"combine": "product", "terms": [{"field": "intraday_return", "sign": -1, "window": 252}, {"field": "volume_shock_return", "sign": -1, "window": 126}]}
rule: tools/signal_breadth.py at 5%/10 one-sided on dev; a pass may confirm once on 2017-01-03..2021-07-30
ledger_ref: none
