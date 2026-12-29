# The portfolio that finds its own signals, on companies nobody here has tested: 501 to 1500 by dollar volume. Registered 2026-12-29, before any
# signal was read together with a return of these companies. Only the size of the error was looked at (1.3% a year), printed without the return.
# Why: on the 500 largest, 2018-01..2021-07, the same method (l2) earned +1.86% a year after cost, both halves above zero, ahead of all its controls,
# with an error of 2.79: not enough to tell from luck. It is not tuned on those years again. Reported signals are usually stronger in smaller companies.
# Method: src/autopoiesis/research/own_alpha.py with its defaults, unchanged from l2. Two things differ, chosen on planted effects: a company is held for its
# score over its volatility (even risk), and trading costs 20 bps a dollar in place of 10. The 65 basic signals and 14 published signs are l1's.
# Learning starts at 2021-08 with these companies alone. The first year is learned from and not judged. Delisted companies are in the data until they stop.
# The simulations of l2's file gave most companies an empty score, about 6% had one, so its chances to pass were understated. Corrected: each
# company has the score of one that was a member at the same time, less what their group has in common. On 100 new worlds with this file's settings:
# nothing works -1.11% a year after cost, passes at p < 0.025 in 0%; six hidden signals of 4% +2.08, 64%; of 8% +6.07, 97%.
hypothesis: a portfolio that chooses among all basic signals from its own past earns more than it costs in companies 501 to 1500
family: learned-alpha
instrument: US equities ranked 501 to 1500 by median dollar volume over 63 sessions, point in time, exchange-traded products left out, last price $5 or more
interval: 1Day
window_start_utc: 2021-08-02T00:00:00Z
window_end_utc: 2025-10-31T23:59:59Z
bars: dev
ranks: [500, 1500]
even_risk: yes
bps: 20
judged_from: 2022-08-01
level: 0.008
primary_metric: mean daily return of the portfolio per dollar of gross exposure, after 20 bps on every dollar traded; 21-session blocks, one-sided
expected_trades: 165
filings: filings.json
texts: filing-texts.json
insiders: insiders.json
signals: [{"terms":[{"field":"idio_return","window":252,"sign":1}]},{"terms":[{"field":"idio_return","window":21,"sign":-1}]},{"terms":[{"field":"near_high","window":252,"sign":1}]},{"terms":[{"field":"volatility","window":63,"sign":-1}]},{"terms":[{"field":"max_return","window":21,"sign":-1}]},{"terms":[{"field":"skewness","window":126,"sign":-1}]},{"terms":[{"field":"illiquidity","window":63,"sign":1}]},{"terms":[{"field":"volume_trend","window":21,"sign":1}]},{"terms":[{"field":"volume_shock_return","window":63,"sign":1}]},{"terms":[{"field":"cash_profit","window":252,"sign":1}]},{"terms":[{"field":"accruals","window":252,"sign":-1}]},{"terms":[{"field":"profit_change","window":252,"sign":1}]},{"terms":[{"field":"text_same","window":252,"sign":1}]},{"terms":[{"field":"insider_net","window":126,"sign":1}]}]
rule: tools/own_alpha.py history, once; PASS iff one-sided p < 0.008 (0.05 over the six tests of this plan, l3 being the sixth) and both halves are above zero
not_tests: learning on the published signals only, those in equal parts, and the same weights handed to signals by chance are reported for information
not_claimed: a tradable profit. This holds short positions, which the account may not. A pass leads to a separate long-only test after cost
ledger_ref: none
