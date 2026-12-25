# News study, written 2026-12-24 before any return in this window was read for it
Data: Alpaca/Benzinga headlines 2026-06-01..2026-12-11 (the endpoint keeps about seven months); bars: forward universe cache to 2026-12-18.
Universe: point-in-time top 500 (members_at) on the first session of each month. Items naming 1-3 symbols, one a member.
Reader: gemma4:e4b, think off, temperature 0, one fixed question, letter probabilities; score = P(positive) - P(negative). Knowledge cutoff January 2025 (third-party copy of a transparency form; the official card was not checked).
Overnight items: published after 16:00 on session t-1 and before 09:30 on session t. Score of a name-day = mean over its items. At most 12,000 items, random order, seed 7.
Returns are residuals to the equal-weight member mean. Entry is the open of t.
H1 (primary): rank IC of the score with open(t) -> close(t+4) is > 0.
H2 (primary): rank IC of -(residual return of t-1)/sd21 with open(t) -> close(t+4) is larger for name-days WITHOUT an item in the 24h before the open than WITH one.
H3 (primary): H1's score adds to a name's no-news reversal: slope on the score is > 0 in a day-demeaned regression that includes the reversal score.
Check, not a hypothesis: the score correlates with close(t-1) -> open(t) (the reader understands the news).
Test: day-block bootstrap (blocks of 5 days, 4,000 draws), two-sided, Bonferroni over 3: p < 0.0167. Anything else is reported as not shown.
No performance of v6, v7 or any v8 candidate is computed on this window.
