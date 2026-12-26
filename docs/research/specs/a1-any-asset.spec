# The rules were fixed in docs/evidence/any-asset-2026-12-26/ (rules.md, addendum.md, addendum2.md) before the prices were read,
# and first run there by scratch scripts on 2026-12-26. This spec was registered afterwards so that the committed tool
# can reproduce them and the ledger can count them. It is a record of tests already seen, not a new claim.
hypothesis: holding or rotating among funds of any asset class earns more than its market exposure pays
family: any-asset
instrument: funds that can be bought, adjusted closes from yfinance; T-bill rate from Ken French
interval: 1Day
window: design
window_start_utc: 1999-02-01T00:00:00Z
window_end_utc: 2025-10-31T23:59:59Z
rule: tools/strategy_backtest.py; PASS iff Holm p < 0.05 over all design tests in the ledger, alpha > 0, and alpha > 0 in both halves
primary_metric: market-model alpha a year over T-bills, after 10 bps on every dollar traded
expected_trades: 1500
ledger_ref: none
plan: {"benchmark": "SPY", "bill": "french-bill", "start": "2005-01-03", "end": "2025-10-31", "split": "2015-12-31", "cost": 0.001, "tests": {"E1-balanced": {"assets": ["SPY", "IWM", "EFA", "EEM", "VNQ", "TLT", "IEF", "LQD", "HYG", "TIP", "GLD", "DBC"], "rule": {"look": 252, "best": 0, "weight": "inv_vol"}}, "E2-trend": {"assets": ["SPY", "IWM", "EFA", "EEM", "VNQ", "TLT", "IEF", "LQD", "HYG", "TIP", "GLD", "DBC"], "rule": {"look": 252, "best": 0, "filter": true, "weight": "inv_vol"}}, "E3-rotate": {"assets": ["SPY", "IWM", "EFA", "EEM", "VNQ", "TLT", "IEF", "LQD", "HYG", "TIP", "GLD", "DBC"], "rule": {"look": 252, "best": 4, "filter": true}}, "E4-account": {"fixed": {"SPY": 0.4}, "assets": ["TLT", "IEF", "LQD", "TIP", "GLD", "DBC"], "rule": {"look": 252, "best": 0, "filter": true, "weight": "inv_vol"}}, "C1-ishares": {"assets": ["IYE", "IYF", "IYG", "IYH", "IYJ", "IYK", "IYM", "IYR", "IYT", "IYW", "IYZ", "IAI", "IAK", "IAT", "IEO", "IEZ", "IHE", "IHF", "IHI", "ITA", "ITB"], "rule": {"look": 252, "skip": 21, "best": 0.204082}, "min_assets": 9, "start": "1999-02-01"}, "C2-spdr": {"assets": ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY", "XLRE", "XLC", "XAR", "XBI", "XES", "XHB", "XHE", "XHS", "XME", "XOP", "XPH", "XRT", "XSD", "XSW", "XTL", "XTN", "KBE", "KRE", "KIE"], "rule": {"look": 252, "skip": 21, "best": 0.204082}, "min_assets": 9, "start": "1999-02-01"}, "W1-funds": {"assets": ["SPY", "IWM", "EFA", "EEM", "VNQ", "TLT", "IEF", "LQD", "HYG", "TIP", "GLD", "DBC"], "grid": {"look": [63, 126, 189, 252], "skip": [0, 21], "best": [2, 4, 6], "filter": [false, true], "weight": ["equal", "inv_vol"]}, "first_year": 2010, "split": "2017-12-31"}, "W3-account": {"fixed": {"SPY": 0.4}, "assets": ["TLT", "IEF", "LQD", "TIP", "GLD", "DBC"], "grid": {"look": [63, 126, 189, 252], "skip": [0, 21], "best": [2, 3, 6], "filter": [false, true], "weight": ["equal", "inv_vol"]}, "first_year": 2010, "split": "2017-12-31"}}}
