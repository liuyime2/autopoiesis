# No limit on names, any fund: rules fixed 2026-12-26, before any of these fund bars was fetched

Question from the account holder: with no limit on the number of names, and any stock or ETF allowed, what makes
money in a backtest? Nothing dated after 2025-10-31 is fetched or read. All bars are real.

## Part A. Any asset (judged; five tests, Holm-corrected)
Funds, one per asset class, chosen for age and size: SPY IWM EFA EEM (stocks), VNQ (property), TLT IEF LQD HYG TIP
(bonds), GLD, DBC. Source yfinance, adjusted closes. A fund is eligible once it has 253 closes. Trading starts
2005-01-03. Weights are set from closes up to the last session of a month, traded at the next close, and pay 10 bps on
each dollar traded. What is not in a fund earns the T-bill rate (Ken French RF). No borrowing, no short sales.
- E1 BALANCED: all eligible funds, weight proportional to 1 / 63-session volatility.
- E2 TREND: E1's weights; a fund whose 252-session return is not above the T-bill return is held in T-bills instead.
- E3 ROTATE: the 4 eligible funds with the best 252-session return, a quarter each, with E2's T-bill rule.
- E4 ACCOUNT: 40% SPY always (the account's chosen stock level) and 60% in E2 run on TLT IEF LQD TIP GLD DBC only.
- E5 INDUSTRY: 10 of Ken French's 49 value-weighted industries with the best return over sessions 252 to 21 back, equal
  weight, monthly, 10 bps a dollar, 1963-07 to 2025-10. It stands for sector funds over a longer history.
Judged on alpha a year in the market model (SPY for E1-E4, the French market for E5), circular blocks of 21 sessions,
4,000 draws, seed 20261226, two-sided. SHOWN iff the Holm-adjusted p is below 0.05, alpha is above zero, and alpha is
above zero in both halves (split at 2015-12-31 for E1-E4 and 1999-12-31 for E5). Otherwise NOT SHOWN.
Reported, not judged: return, Sharpe, worst fall, beta, turnover; alpha after also removing IEF, because bonds were
paid by falling rates for half the window; the account as it is now (40% SPY, 19% TLT, 18% bills, 23% idle at zero).

## Part B. How many names (descriptive, no verdict)
- B1: v8's registered score on DEV (2021-08-02 to 2025-10-31), holding the top 10, 25, 50, 100 and 250 of 500. DEV
  chose v8, so levels are optimistic; the comparison between counts is the point.
- B2: Ken French momentum deciles 1963-07 to 2025-10: the top 1, 2, 3, 5 and all 10 deciles, equal mix. Gross of cost.
- B3: random sets of 10, 25, 50, 100, 250 members on DEV, 1,000 draws, equal weight daily: spread of yearly return.

Known before running: in general terms, gold and US stocks did well and commodities badly in this window, bonds fell in
2022, and trend rules did well in 2008. The fund list has survivors only. Trials: 5 judged.
