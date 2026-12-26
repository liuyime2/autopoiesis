# The forward basket's $30,000 in two total-market index funds instead of v7's fifty selected stocks.
# Why: v7's alpha was 0.0%/yr (95% -16 to +14) on 2017-01..2021-07, before the years it was designed on. It pays about
# 3.2%/yr to trade (9 bps worse than the decision quote on 205 live orders, 20x turnover a year). Three registered
# rounds on funds, prices and company accounts found nothing that can be bought and passes (docs/evidence/any-asset-2026-12-26,
# docs/evidence/filings-2026-12-26). The account holder approved the change on 2026-12-26.
# Nothing was selected on returns: both funds hold the whole US market, and there are two only because one position may
# be at most $25,000. SPY is left out because the core sleeve manages it.
# This is a holding, not a finding. It earns what the market earns, including its falls: VTI fell 35% from its peak
# in 2020 and lost 21% in its worst year of 2016-01..2025-10.
hypothesis: two index funds held in the basket pool track the US market at almost no trading cost
family: index-total-market
instrument: VTI and ITOT, half of the pool each, whole shares
interval: 1Day
window_start_utc: 2026-12-29T00:00:00Z
window_end_utc: 2027-03-23T00:00:00Z
rule: hold; trade a fund only when it is more than 25% of its budget away from it (basket.BAND). After twelve weeks SHOWN iff turnover after the first purchase is below 10% of the pool and the pool's total return, dividends included, is within 0.3 percentage points of VTI's
primary_metric: total return of the two funds minus the total return of VTI, from broker fills and dividends
expected_trades: 2
not_claimed: a return above the market. Its gain or loss is the market's and is reported as that, not as skill
replaced_by: only a strategy that passes a registered backtest after cost and then one confirmation on years no design used
code: tools/basket_targets.py; src/autopoiesis/basket.py INDEX_FUNDS
ledger_ref: none
