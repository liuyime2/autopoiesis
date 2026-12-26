# Round 1. E4 of a1-any-asset, unchanged, on years no design here has used. Registered 2026-12-26, before any price of these funds was looked at.
# Only first dates, last dates and the number of distributions a year were read, to choose funds that exist and pay out in the data.
# Stand-ins: VFINX for SPY, VUSTX for TLT, VFITX for IEF, VWESX for LQD, gold futures for GLD from 2001-08. No stand-in for TIP and DBC.
# E4 did not pass its own design test (Holm p 0.21). A pass here alone therefore does not meet the goal; both are needed.
# Known bias, stated first: interest rates fell through most of these years, which pays any holder of bonds. The alpha left after also
# removing VFITX is reported for that reason. If the first passes and the second is near zero, what was found is the bond market, not a rule.
hypothesis: 40% stocks with a trend rule over bonds and gold earns more than its market exposure pays
family: any-asset
instrument: older funds of the same kinds, adjusted closes from yfinance
interval: 1Day
window: confirm
window_start_utc: 1992-11-02T00:00:00Z
window_end_utc: 2004-12-31T23:59:59Z
rule: tools/strategy_backtest.py --phase confirm, once; PASS iff Holm p < 0.05 over all confirmations in the ledger, alpha > 0, and alpha > 0 in both halves
primary_metric: market-model alpha a year over T-bills, after 10 bps on every dollar traded
expected_trades: 400
ledger_ref: none
plan: {"benchmark": "VFINX", "bill": "french-bill", "start": "1992-11-02", "end": "2004-12-31", "split": "1998-12-31", "cost": 0.001, "controls": ["VFITX"], "tests": {"E4-account": {"fixed": {"VFINX": 0.4}, "assets": ["VUSTX", "VFITX", "VWESX", "GC=F"], "rule": {"look": 252, "best": 0, "filter": true, "weight": "inv_vol"}}}}
