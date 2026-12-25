# C7: does breadth make a realistic edge detectable? Fixed 2026-12-24 before it was run

The review concludes that the search must move from single symbols to breadth. That was inferred from
C1 and never tested. This plants one signal and tests it in several portfolio forms.

- Returns: REAL, top-500 members, DEV 2021-08..2025-10. Signal effect: SYNTHETIC. Every stock's return
  gets k*z a year, where z is its cross-sectional score. k is set so that the top tenth earns 0, 2, 5,
  10 or 20% a year more than the average member.
- Score arm A (random): normal scores, reset every 21 sessions with autocorrelation 0.9. No real tilt.
- Score arm B (momentum): the real 12-1 momentum rank as a normal score, so the portfolio carries the
  crowding and factor noise a real signal has. Its own realised mean is removed before planting, and
  the daily series is resampled in blocks of 21.
- Forms: one stock (long when z > 0, short otherwise, on its market-adjusted return); long-only top 50;
  long-only top half; long 50 and short 50; all names weighted by z; and all names weighted by z after
  removing trailing beta and five trailing principal components. Weights use data before the day.
- Test: mean of the market-adjusted daily series above zero, one-sided 5%, standard error from
  21-session blocks. Also at 5%/72, the price of a 72-rule search. 400 paths each.

"Breadth makes a realistic edge detectable" is supported iff, at 5% a year, some multi-stock form
detects at least 50% while one stock detects less than 20%, in BOTH arms. If only arm A passes, the
claim holds for signals free of common risk and not for momentum. The false-pass rate at 0% must be at
most 8% for a form to count.

Known when written: v7 and v8 would need 14 and 19 years to confirm at DEV size, so the long-only top
50 is expected to fail. Costs are ignored. The account cannot sell short today, so the long-short
forms are ways to test a signal, not portfolios it may hold. No strategy is chosen from this.
