# Any stock or fund, any number of them: does a backtest reach the goal? (2026-12-26)

**No.** Thirteen tests of fund portfolios, sector rotation, yearly re-tuning and whole accounts. Nothing
that can be bought passed on the years used to design it. The criteria were written before the runs.

**Goal criteria.** (1) On instruments that can be bought, after 10 bps on every dollar traded, alpha against
the market is above zero in the whole window and in both halves, with p < 0.05 after correcting for every
earlier test. (2) The same once more on years no design used. (3) Only then is paper trading proposed.
No price after 2025-10-31 was read for these tests.

Alpha is what is left a year after removing the market's moves and T-bill interest.

| Test | Years | Alpha a year | p, corrected | Second half | Verdict |
|---|---|---|---|---|---|
| E1 twelve funds, equal risk | 2005-2025 | +1.06% | 1.00 | -0.58 | no |
| E2 twelve funds, only those rising | 2005-2025 | +1.80% | 0.27 | -0.19 | no |
| E3 twelve funds, the three strongest | 2005-2025 | +2.99% | 0.85 | +0.76 | no |
| E4 40% SPY, 60% bonds, gold and commodities while rising | 2005-2025 | +1.41% | 0.21 | +0.65 | no |
| C1 sector rotation, iShares | 2001-2025 | +1.00% | 1.00 | -1.46 | no |
| C2 sector rotation, SPDR | 2000-2025 | +1.24% | 1.00 | -2.53 | no |
| W1 funds, settings chosen every year | 2010-2025 | +1.84% | 1.00 | -0.57 | no |
| W3 E4's account, settings chosen every year | 2010-2025 | +1.80% | 0.54 | +0.45 | no |
| E5 sector rotation, 49 published industries | 1963-2025 | +4.33% | <0.001 | +3.74 | passes, **cannot be bought**, +0.5% since 2010 |
| W2 the same, settings chosen every year | 1975-2025 | +3.08% | 0.005 | +0.43 | passes, **cannot be bought** |
| **Round 1**: E4 on older funds, opened once | 1992-2004 | +2.19% | 0.024 | +2.00 | confirmed, but +0.57% (t 0.98) without bonds |
| **Round 2**: whole account, funds only | 2010-2025 | +1.04% | 0.72 | +0.25 | no |
| **Round 2**: whole account, with v8's stocks | 2019-2025 | +3.52% | 1.00 | +5.90 | no; range -3.6% to +11.1% |

## What it means

- **Round 1 is the best result here and does not meet the goal.** The rule failed on its design years, and on
  1992-2004 most of its gain is what bonds paid while interest rates fell: after also removing the moves of
  VFITX, a Treasury fund, +0.57% a year is left, which is not distinguishable from zero. Stand-ins for two of the
  six funds did not exist, and gold starts in 2001.
- **Rotation worked in published data and faded.** On industry portfolios it earned 4.3% a year over 62 years and
  0.5% since 2010. On two families of real sector funds it did not pass.
- **Re-tuning every year does not rescue it.** Chosen on past years only, the settings earned 1.0% to 1.8% a year
  on funds, not significant. The best setting known afterwards earned 1.6% to 3.3% there: the gap is hindsight.
- **More names mean less luck, not more return.** Random sets of 10, 25, 50, 100 and 250 of the 500
  stocks averaged 8.6% to 8.8% a year with a spread of 5.2, 3.3, 2.2, 1.4 and 0.6 points (all of them held: 9.6%).
- **Fewer names look better only where the score was designed.** v8's score, after cost:

| Names held | Alpha 2021-08 to 2025-10 (designed here) | Alpha 2017 to 2021-07 (not designed here) |
|---|---|---|
| 10 | +25.9% [+0.6, +52.4] | +10.2% [-17.3, +36.7] |
| 25 | +18.2% [-0.1, +37.0] | -1.1% [-22.5, +19.2] |
| 50 | +13.7% [+0.2, +27.0] | +0.5% [-16.3, +16.0] |
| 100 | +7.3% [-1.9, +16.7] | +1.2% [-11.0, +11.7] |
| 250 | +0.5% [-2.1, +3.0] | -1.3% [-4.0, +1.1] |

Ten names had a worst fall of 47% and traded eight times their value a year. Nothing here supports removing the
limits on names or position size in the paper account.

## Limits

- The market, SPY since 1993 and most of these funds were known to have done well before any rule was written.
- Round 2 with stocks uses a score chosen on 2021-2025, and 2017-2021 was opened once before for 50 names.
- The first ten tests were run by the scripts in `scripts/` and then reproduced by `make backtest`, which gives
  slightly different values (W2 +3.28% became +3.08%, E3 +2.95% became +2.99%). The scripts traded the first weights a day
  early; the other differences were not traced one by one.
- Round 3, company accounts, was run later the same day: three signals, none passes
  ([`filings-2026-12-26/`](../filings-2026-12-26/README.md)).

## Files

`rules.md`, `addendum.md` and `addendum2.md` are the rules of the first ten tests, hashed in `rules.sha256` before
each run. Rounds 1 and 2 are [`a3`](../../research/specs/a3-account-1992-2004.spec) and
[`a4`](../../research/specs/a4-whole-account.spec), committed before they were run. `trials.jsonl` is the ledger, with every
yearly choice. `results/reproduced.txt` and `results/rounds.txt` are the output of `make backtest`; the other
files there are from the scripts. To repeat a test: `make backtest PHASE=fetch SPEC=...`, then `PHASE=dev` or `walk`.
