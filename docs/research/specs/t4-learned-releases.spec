# Words of earnings releases, learned from what followed earlier ones. Registered 2026-12-29, before any release was read together with a real return.
# Releases: the first exhibit 99 of every original 8-K with item 2.02 filed 2015-07..2025-10 by the 1,200 companies whose 10-K and 10-Q texts are on disk;
# 40,292 found, 519 without such an exhibit. Ticker: the one in the company's latest accounts. Used from the session after the day it was filed.
# Model: src/autopoiesis/research/text_model.py, the same as t3 (NO, p 0.61) with nothing changed: the change in each word's use against the release a year
# earlier, a ridge regression at the start of each quarter on outcomes already complete, 12 weekly resets, a quarter of the way a week. 894 words.
# Calibration, each company given another's releases, with planted effects: nothing works -> passes 0 of 24; one s.d. of the words worth 4% a year for a
# quarter -> passes 4%, p < 0.05 in 8%; worth 8% -> passes 24 of 24.
# Seen before: t1 and t3 on the same years failed. This is the seventh test of the plan; the bar of 0.008 was set for six and is kept.
hypothesis: the words that came before good and bad returns in earlier earnings releases tell which companies will do better after cost
family: learned-text
source: releases
instrument: top 500 US equities by dollar volume, point in time, exchange-traded products left out, the $5 rule on raw closes
interval: 1Day
window_start_utc: 2017-01-04T00:00:00Z
window_end_utc: 2025-10-31T23:59:59Z
judged_from: 2018-01-02
primary_metric: mean daily return per dollar of gross exposure, after 10 bps on every dollar traded; 21-session blocks, one-sided
expected_trades: 390
changes_sha256: 2afa27339565
beside: [["filings-2016.json", "filing-texts-2016.json"], ["filings.json", "filing-texts.json"]]
level: 0.008
rule: tools/text_model.py history, once; PASS iff one-sided p < 0.008 and both halves are above zero
not_tests: likeness of the 10-K or 10-Q to the year before and the figures alone, over the same sessions, are reported for information
not_claimed: a tradable profit. This holds short positions, which the account may not
ledger_ref: none
