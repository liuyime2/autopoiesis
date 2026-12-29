# One portfolio that learns which signals to trust. Registered 2026-12-28, before any company figures or text filed before 2019-07 or
# any insider report before 2021 was downloaded, and before this window's returns were read with any of these signals.
# Known before: on 2021-08..2025-10 none of the five filing and insider signals passed alone; all five leaned the published way. That is why
# they are held together here, on years they have not been read on. Ten model-made and ten random mixes of the price fields found nothing there.
# On this window v7 and v8, which use momentum, reversal and low volatility, were read once: 0.0% and +0.5% a year. Published large-cap momentum
# earned about nothing in 2016-2025. So the price signals are not expected to help, and are here because the learner should find that out itself.
# Signals: one term each, sign and meaning as published, none chosen for how it did in our tests. Left out: earnings_return (its dates file lists only
# companies that still exist), return (momentum again), overnight_return, intraday_return and price_volume_corr (no agreed sign).
# Learner (src/autopoiesis/research/alpha_loop.py, defaults of Learner): each signal is a one-dollar portfolio with common risk removed. Prior mean
# +1% a year before cost, prior s.d. 2%, the same for all; daily covariance of all sessions since 2017-01-04 shrunk half way to its diagonal; cost
# 10 bps a dollar at the signal's own past trading; weights are the best mix with none below zero. Changed at the first weekly reset of a month.
# 2017 is learned from and not judged. These numbers were set before the calibration was run and are not changed after it.
# Calibration first, on 2021-2025 returns with synthetic signals: if a loop of signals that do nothing passes more than 5%, the window is not opened.
# Data next, without a return: coverage of every filing and insider field over members and weekly resets, an independent recount, the least-alike list.
# If any of the five covers under 60% the window is not opened under this spec. Fixes to reading files are allowed only before a return is read.
hypothesis: a portfolio that moves weight between published signals from its own past returns earns more than it costs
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
rule: tools/alpha_loop.py history, once; PASS iff one-sided p < 0.05 and both halves are above zero. Then a long-only version after cost on the same years, registered apart
not_tests: the portfolio without learning, without each kind of information, and with random signals are reported for information
not_claimed: a tradable profit. This holds short positions, which the account may not
ledger_ref: none
