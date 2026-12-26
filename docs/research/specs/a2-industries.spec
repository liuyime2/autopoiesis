# The rules were fixed in docs/evidence/any-asset-2026-12-26/ (rules.md, addendum.md, addendum2.md) before the prices were read,
# and first run there by scratch scripts on 2026-12-26. This spec was registered afterwards so that the committed tool
# can reproduce them and the ledger can count them. It is a record of tests already seen, not a new claim.
hypothesis: industries that led over the last year go on leading
family: any-asset
instrument: Ken French 49 value-weighted industries; they cannot be bought
interval: 1Day
window: design
window_start_utc: 1963-07-01T00:00:00Z
window_end_utc: 2025-10-31T23:59:59Z
rule: tools/strategy_backtest.py; PASS iff Holm p < 0.05 over all design tests in the ledger, alpha > 0, and alpha > 0 in both halves
primary_metric: market-model alpha a year over T-bills, after 10 bps on every dollar traded
expected_trades: 2200
ledger_ref: none
plan: {"benchmark": "french-market", "bill": "french-bill", "start": "1963-07-01", "end": "2025-10-31", "split": "1999-12-31", "cost": 0.001, "tests": {"E5-industry": {"assets": ["french-Agric", "french-Food", "french-Soda", "french-Beer", "french-Smoke", "french-Toys", "french-Fun", "french-Books", "french-Hshld", "french-Clths", "french-Hlth", "french-MedEq", "french-Drugs", "french-Chems", "french-Rubbr", "french-Txtls", "french-BldMt", "french-Cnstr", "french-Steel", "french-FabPr", "french-Mach", "french-ElcEq", "french-Autos", "french-Aero", "french-Ships", "french-Guns", "french-Gold", "french-Mines", "french-Coal", "french-Oil", "french-Util", "french-Telcm", "french-PerSv", "french-BusSv", "french-Hardw", "french-Softw", "french-Chips", "french-LabEq", "french-Paper", "french-Boxes", "french-Trans", "french-Whlsl", "french-Rtail", "french-Meals", "french-Banks", "french-Insur", "french-RlEst", "french-Fin", "french-Other"], "rule": {"look": 252, "skip": 21, "best": 10}}, "W2-industries": {"assets": ["french-Agric", "french-Food", "french-Soda", "french-Beer", "french-Smoke", "french-Toys", "french-Fun", "french-Books", "french-Hshld", "french-Clths", "french-Hlth", "french-MedEq", "french-Drugs", "french-Chems", "french-Rubbr", "french-Txtls", "french-BldMt", "french-Cnstr", "french-Steel", "french-FabPr", "french-Mach", "french-ElcEq", "french-Autos", "french-Aero", "french-Ships", "french-Guns", "french-Gold", "french-Mines", "french-Coal", "french-Oil", "french-Util", "french-Telcm", "french-PerSv", "french-BusSv", "french-Hardw", "french-Softw", "french-Chips", "french-LabEq", "french-Paper", "french-Boxes", "french-Trans", "french-Whlsl", "french-Rtail", "french-Meals", "french-Banks", "french-Insur", "french-RlEst", "french-Fin", "french-Other"], "grid": {"look": [63, 126, 189, 252], "skip": [0, 21], "best": [3, 5, 10, 15, 20], "filter": [false, true]}, "first_year": 1975, "split": "2009-12-31"}}}
