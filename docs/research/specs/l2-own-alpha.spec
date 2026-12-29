# A portfolio that finds its own signals. Registered 2026-12-29, before l1 or this spec read this window with a company's own scores.
# Every basic signal of the grammar (65: a field over a window) is on the table. Once a month the past decides which are held and which way round.
# Method: src/autopoiesis/research/own_alpha.py and alpha_loop.combine, defaults: weights as in Kozak, Nagel and Santosh (2020) with a believed best
# ratio of 2, a signal held only while expected to earn more than its trading costs, 15% of the way to its new weights a week, a published sign
# worth a head start of 1% a year give or take 2, no other signal any. 2017 is learned from and not judged.
# Set up on real returns of 2021-08..2025-10 with each company given another's scores, and planted effects. Then on 200 worlds not used before
# (from number 2000), after cost, against learning on the 14 published signals only: nothing works -0.02 (s.e. 0.24) and passes in 1.5%; six hidden
# signals of 4% a year +0.60 (0.23), passes in 5%; of 8% +1.75 (0.24), passes in 26.5%. So a pass would mean something and a fail need not.
# Dropped before this: a loop that drew ideas by chance and kept the lucky ones. On 60 fresh worlds it added 0.11 a year (s.e. 0.30) at 8%.
# Same years, data and published signals as l1, so the two are not independent, and this one must pass at half the level.
# Seen by mistake today, in a rehearsal: over 2018-01..2025-10 text_same alone earned +0.39% a year after cost and the three account figures together
# +0.65%, both inside their error. The method and its settings had been chosen on planted effects only and were not changed for it.
hypothesis: a portfolio that chooses among all basic signals from its own past earns more than it costs
family: learned-alpha
instrument: top 500 US equities by dollar volume, point in time, exchange-traded products left out, the $5 rule on raw closes
interval: 1Day
window_start_utc: 2017-01-04T00:00:00Z
window_end_utc: 2021-07-30T23:59:59Z
judged_from: 2018-01-02
primary_metric: mean daily return of the portfolio per dollar of gross exposure, after 10 bps on every dollar traded; 21-session blocks, one-sided
expected_trades: 180
filings: filings-2016.json
texts: filing-texts-2016.json
insiders: insiders-2016.json
signals: [{"terms":[{"field":"idio_return","window":252,"sign":1}]},{"terms":[{"field":"idio_return","window":21,"sign":-1}]},{"terms":[{"field":"near_high","window":252,"sign":1}]},{"terms":[{"field":"volatility","window":63,"sign":-1}]},{"terms":[{"field":"max_return","window":21,"sign":-1}]},{"terms":[{"field":"skewness","window":126,"sign":-1}]},{"terms":[{"field":"illiquidity","window":63,"sign":1}]},{"terms":[{"field":"volume_trend","window":21,"sign":1}]},{"terms":[{"field":"volume_shock_return","window":63,"sign":1}]},{"terms":[{"field":"cash_profit","window":252,"sign":1}]},{"terms":[{"field":"accruals","window":252,"sign":-1}]},{"terms":[{"field":"profit_change","window":252,"sign":1}]},{"terms":[{"field":"text_same","window":252,"sign":1}]},{"terms":[{"field":"insider_net","window":126,"sign":1}]}]
rule: tools/own_alpha.py history, once; PASS iff one-sided p < 0.025 and both halves are above zero
not_tests: learning on the published signals only, those in equal parts, and the same weights handed to signals by chance are reported for information. Self-improvement on history is shown only if this is ahead of all three
not_claimed: a tradable profit. This holds short positions, which the account may not
ledger_ref: none
