# Can the system learn its own alpha, from numbers and from words? (2026-12-28 and 29)

**Not shown.** Five tests were registered and each was opened once. None passes. Nothing was tuned on a result, and
2025-11 onwards was not read. All hold long and short positions with common risk removed; the account may not hold short ones.

| Test | What learns | Companies, years judged | A year after cost | One-sided p, bar | First / second half |
|---|---|---|---:|---:|---:|
| [`l1`](../../research/specs/l1-learned-alpha.spec) | weights of 14 published signals | top 500, 2018-01 to 2021-07 | -0.67% (s.e. 1.44) | 0.68, 0.05 | +0.58 / -1.77 |
| [`l2`](../../research/specs/l2-own-alpha.spec) | which of all 65 basic signals to use, their direction and weight | the same | +1.86% (s.e. 2.79) | 0.25, 0.025 | +2.38 / +1.59 |
| [`l3`](../../research/specs/l3-own-alpha-mid.spec) | the same as `l2` | ranks 501 to 1500, 2022-08 to 2025-10 | +0.27% (s.e. 1.61) | 0.43, 0.008 | -2.76 / +3.55 |
| [`t3`](../../research/specs/t3-learned-words.spec) | words of 10-K and 10-Q filings, from what followed earlier ones | top 500, 2018-01 to 2025-10 | -0.18% (s.e. 0.67) | 0.61, 0.01 | +1.58 / -1.98 |
| [`t4`](../../research/specs/t4-learned-releases.spec) | words of earnings releases, the same way | the same | -0.21% (s.e. 0.68) | 0.62, 0.008 | +0.36 / -0.95 |

**Does choosing its own signals help?** On planted effects, yes. On real returns it is not shown. The table gives how far `l2` and `l3`
are ahead of each control, in points a year. All six are above zero and none is significant. They share the same years and
portfolios, so they are not six separate pieces of evidence.

| Control | `l2` | `l3` |
|---|---:|---:|
| Learning on the published signals only | +2.93 (s.e. 3.31) | +1.41 (s.e. 1.48) |
| Published signals in equal parts, no learning | +4.99 (s.e. 4.02) | +1.03 (s.e. 1.79) |
| The same weights handed to signals by chance | +2.22 (s.e. 2.75) | +2.18 (s.e. 1.81) |

## Could the tests have found something?

Planted effects are SYNTHETIC; the returns are real. "Found" is the share of simulated histories that pass at the bar named.

| Test | Nothing planted | 4% a year | 8% a year | Bar |
|---|---:|---:|---:|---:|
| `l3`, six hidden signals | 0% | 64% | 97% | 0.025; the test itself used 0.008 |
| `t4`, 100 words | 0% | 4% | 100% | 0.008 |

So `t4` speaks against a large effect of words in releases, and says little about a small one. The real error of `l3` was 1.61, not the 0.7 of the
simulations, so its true chance was lower than the table says.

**Not opened: words of releases in companies 501 to 1500.** 79,351 releases were collected for it, 457 without a text. With 20 bps of cost and about three
years to judge, an effect of 4% a year was never found, and one of 8% in 29% of simulated histories (bar 0.006, for an eighth test). Trading more slowly and
swapping scores among members only did not change that (`planted-releases-mid.txt`). A "no" would have said nothing, so
no return of these companies was joined to their releases.

## What went wrong on the way

- **The simulations behind `l2` were too pessimistic.** Scores were swapped among all 8,883 symbols, so only about 6% of members had one. The
  spec of `l2` quotes those figures (`planted-l2.txt`). Scores are now swapped among companies that were members at the same
  time, less their group's mean (`planted-corrected.txt`). The first repair let real group effects through, and
  "nothing planted" passed 31% of the time; that is how it was noticed.
- **Two real results were seen before `t3` was registered.** A rehearsal shuffled the learned words but not the two comparisons: likeness to the
  year before earned +0.39% a year and the figures alone +0.65%. The specs say so. Nothing was changed because of it.
- **An earlier self-improving loop was dropped.** It proposed random formulas and tested them week by week. Its gain on planted effects of 8% was
  +1.31 (s.e. 0.51) on the 20 histories it was chosen on and +0.11 (s.e. 0.30) on 60 new ones. It never read real results.

## Not finished: a language model reading releases

Llama 3 8B, on this machine's CPU, answers five fixed questions about each release and is never asked about a price. It got the direction of
guidance right in 21 of 22 releases used to word the question and in 21 of 22 others; the exact word in 9 and 15 of 22. It is reading 6,663
releases of 2023-07 to 2025-10, after its training data ends. No return has been joined to its answers.

## To repeat

`results/` holds the outputs, `trials.jsonl` the ledger rows, `scripts/recount.py` the independent data check. The filing data comes from
`tools/fetch_filings.py`, `fetch_filing_texts.py`, `fetch_insiders.py` and `fetch_releases.py`. Then `make alpha-loop PHASE=history SPEC=...` for `l1`,
`python tools/own_alpha.py prove` and `history --spec ...` for `l2` and `l3`, and
`python tools/text_model.py prepare`, `calibrate` and `history --spec ...` for `t3` and `t4`.
