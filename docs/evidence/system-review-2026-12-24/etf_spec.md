# Breadth through funds that can be bought, fixed 2026-12-24 before any ETF bar was fetched

Question: the momentum, profitability and value composite has alpha +1.7% a year since 2000 in
published portfolios, gross of cost. Does any of it survive in funds an account can hold today?
Fund returns are after management fees and the fund's own trading.

- Data: REAL daily bars from Alpaca, adjusted for splits and dividends, from the first date the
  feed has for every fund up to 2025-10-31. Nothing later is fetched.
- Primary: equal thirds of MTUM (momentum), QUAL (profitability and quality) and VLUE (value), reset
  on the first session of each month, 10 bps on every dollar traded. Benchmark SPY, T-bill rate from
  Ken French.
- Judged on: market-model alpha against SPY. Blocks of 21 sessions, 4,000 draws, two-sided, seed
  20261224. SHOWN iff the 95% interval is above zero. Otherwise NOT SHOWN, whatever the sign.
- Check, not judged: the correlation of each fund's market-adjusted return with the market-adjusted
  published portfolio it stands for.
- Reported, not judged: the same composite from two other fund families (SPMO, SPHQ, RPV and JMOM,
  JQUA, JVAL), each fund alone, and DEV mixes with v8.

Known limits, stated first. These are large, surviving funds chosen today, so failed factor funds are
missing. The author knows in general terms that value funds lagged and quality funds did well in this
period. The window is short: at the published size (+1.7% a year, t 2.2 over 27 years) a t near 1.3 is
expected over ten years even if the effect is real. NOT SHOWN is therefore the likely result and is
not evidence of absence.
