"""spec.md: adjusted daily closes to 2025-10-31, read only."""
import yfinance as yf
F="SPY IWM EFA EEM VNQ TLT IEF LQD HYG TIP GLD DBC".split()
d=yf.download(F,start="2002-01-01",end="2025-11-01",auto_adjust=True,progress=False)["Close"][F]
d.to_pickle("funds.pkl"); print(d.apply(lambda c:(c.first_valid_index().date(),c.last_valid_index().date(),int(c.notna().sum()))).T)
print("largest one-day moves",d.pct_change(fill_method=None).abs().max().round(3).to_dict())
