# Round 2. The whole account with no limit on kinds or numbers of holdings: every January the stock part (40%) and the rest (60%) are
# each set to what looked best on earlier years only. Registered 2026-12-26 before the joined result was computed.
# Stock part: SPY, the two sector-fund rotations of a1, or v8's score holding 10, 25, 50, 100 or 250 stocks. Rest: T-bills, or E4's trend rule.
# The stream files hold v8's daily returns after 10 bps a dollar (docs/evidence/any-asset-2026-12-26/scripts/names.py and streams.py).
# Bias, stated first: v8's score was chosen on 2021-08 to 2025-10, so R2-with-stocks flatters it from 2022 on. Its pass counts only if R2-funds,
# which has no such candidate, passes too. The 2017 to 2021 bars were opened once before for v8 at 50 names (alpha +0.5%); this is a second use.
hypothesis: choosing the account's holdings each year from what worked before earns more than its market exposure pays
family: any-asset
instrument: funds from yfinance; top 500 US stocks, point in time
interval: 1Day
window: design
window_start_utc: 2010-01-01T00:00:00Z
window_end_utc: 2025-10-31T23:59:59Z
rule: tools/strategy_backtest.py --phase walk; PASS iff Holm p < 0.05 over all design tests in the ledger, alpha > 0, and alpha > 0 in both halves
primary_metric: market-model alpha a year over T-bills, after 10 bps on every dollar traded
expected_trades: 2000
ledger_ref: none
plan: {"benchmark": "SPY", "bill": "french-bill", "start": "2005-01-03", "end": "2025-10-31", "split": "2017-12-31", "cost": 0.001, "controls": ["IEF"], "tests": {"R2-funds": {"parts": [{"share": 0.4, "candidates": [{"fixed": {"SPY": 1.0}}, {"assets": ["IYE", "IYF", "IYG", "IYH", "IYJ", "IYK", "IYM", "IYR", "IYT", "IYW", "IYZ", "IAI", "IAK", "IAT", "IEO", "IEZ", "IHE", "IHF", "IHI", "ITA", "ITB"], "rule": {"look": 252, "skip": 21, "best": 0.204082}, "label": "C1-ishares"}, {"assets": ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY", "XLRE", "XLC", "XAR", "XBI", "XES", "XHB", "XHE", "XHS", "XME", "XOP", "XPH", "XRT", "XSD", "XSW", "XTL", "XTN", "KBE", "KRE", "KIE"], "rule": {"look": 252, "skip": 21, "best": 0.204082}, "label": "C2-spdr"}]}, {"share": 0.6, "candidates": [{"fixed": {}, "label": "bills"}, {"assets": ["TLT", "IEF", "LQD", "TIP", "GLD", "DBC"], "grid": {"look": [126, 252], "best": [0], "filter": [true], "weight": ["inv_vol"]}}]}], "first_year": 2010}, "R2-with-stocks": {"parts": [{"share": 0.4, "candidates": [{"fixed": {"SPY": 1.0}}, {"assets": ["IYE", "IYF", "IYG", "IYH", "IYJ", "IYK", "IYM", "IYR", "IYT", "IYW", "IYZ", "IAI", "IAK", "IAT", "IEO", "IEZ", "IHE", "IHF", "IHI", "ITA", "ITB"], "rule": {"look": 252, "skip": 21, "best": 0.204082}, "label": "C1-ishares"}, {"assets": ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY", "XLRE", "XLC", "XAR", "XBI", "XES", "XHB", "XHE", "XHS", "XME", "XOP", "XPH", "XRT", "XSD", "XSW", "XTL", "XTN", "KBE", "KRE", "KIE"], "rule": {"look": 252, "skip": 21, "best": 0.204082}, "label": "C2-spdr"}, {"fixed": {"stream-v8-10": 1.0}}, {"fixed": {"stream-v8-25": 1.0}}, {"fixed": {"stream-v8-50": 1.0}}, {"fixed": {"stream-v8-100": 1.0}}, {"fixed": {"stream-v8-250": 1.0}}]}, {"share": 0.6, "candidates": [{"fixed": {}, "label": "bills"}, {"assets": ["TLT", "IEF", "LQD", "TIP", "GLD", "DBC"], "grid": {"look": [126, 252], "best": [0], "filter": [true], "weight": ["inv_vol"]}}]}], "start": "2017-02-01", "first_year": 2019, "split": "2022-06-30"}}}
