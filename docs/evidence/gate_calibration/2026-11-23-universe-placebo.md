# Gate power on the real universe 2026-11-23-universe-placebo (placebo selection; see gate_calibration.placebo_series)

commit `93b1ec1cea3526b988bc6cb17d7b53173af10f0d`, 181 s, universe set_sha256 `ac0531645963ae97`, sessions before 2025-11-01, top 500 (500-500 members), rebalance every k x 5 sessions

| length, k | null | signal_2pct | signal_5pct | signal_10pct |
|---|---|---|---|---|
| 63, 5 | 6.0% [3.5%, 10.2%], excess +0.21%/yr | 14.0% [9.9%, 19.5%], excess +2.21%/yr | 47.0% [40.2%, 53.9%], excess +5.21%/yr | 90.0% [85.1%, 93.4%], excess +10.21%/yr |
| 63, 20 | 5.5% [3.1%, 9.6%], excess +0.18%/yr | 13.5% [9.4%, 18.9%], excess +2.18%/yr | 45.0% [38.3%, 51.9%], excess +5.18%/yr | 90.0% [85.1%, 93.4%], excess +10.18%/yr |
| 126, 5 | 4.5% [2.4%, 8.3%], excess +0.15%/yr | 18.0% [13.3%, 23.9%], excess +2.15%/yr | 68.5% [61.8%, 74.5%], excess +5.15%/yr | 98.0% [95.0%, 99.2%], excess +10.15%/yr |
| 126, 20 | 3.5% [1.7%, 7.0%], excess +0.12%/yr | 19.0% [14.2%, 25.0%], excess +2.12%/yr | 67.5% [60.7%, 73.6%], excess +5.12%/yr | 98.0% [95.0%, 99.2%], excess +10.12%/yr |
| 252, 5 | 1.5% [0.5%, 4.3%], excess -0.06%/yr | 31.0% [25.0%, 37.7%], excess +1.94%/yr | 87.0% [81.6%, 91.0%], excess +4.94%/yr | 100.0% [98.1%, 100.0%], excess +9.94%/yr |
| 252, 20 | 1.0% [0.3%, 3.6%], excess -0.06%/yr | 32.0% [25.9%, 38.8%], excess +1.94%/yr | 87.5% [82.2%, 91.4%], excess +4.94%/yr | 100.0% [98.1%, 100.0%], excess +9.94%/yr |
| 504, 5 | 2.5% [1.1%, 5.7%], excess +0.06%/yr | 54.0% [47.1%, 60.8%], excess +2.06%/yr | 98.5% [95.7%, 99.5%], excess +5.06%/yr | 100.0% [98.1%, 100.0%], excess +10.06%/yr |
| 504, 20 | 2.5% [1.1%, 5.7%], excess +0.06%/yr | 54.0% [47.1%, 60.8%], excess +2.06%/yr | 98.5% [95.7%, 99.5%], excess +5.06%/yr | 100.0% [98.1%, 100.0%], excess +10.06%/yr |

## How to read this table (2026-11-23)

- **Data:** the real, survivorship-aware universe (`set_sha256 ac053164…`), point-in-time top 500, membership updated every 5 sessions. Only bars before 2025-11-01 were read; 1,325 sessions, with members from 2021-02-01 and 964 stocks ever selected. The roughly 12 months after 2025-11 and all forward data were not read.
- **The candidate is a placebo:** half of the members are chosen by a seeded hash of the ticker, unrelated to returns. Its difference from "all members equally weighted" comes only from real, random sector and size tilts. The "null" column is therefore how often a selection with no information is ruled PROVEN on this sample.
- **"signal_x":** adds x/252 a day to the held stocks, on real returns. This is **synthetic** and only tests whether the rule can see an edge of known size.
- **200 runs a cell**; the seed also decides where the window starts. Every cell uses the same seeds, so effect sizes can be compared directly.
- **Reproducible:** rerunning the 63-day, k=5, null cell with the same seeds gives 200 identical rows.
- **Cost:** 181 s in total, 79 s of it reading data. Point-in-time membership is cached under `runtime/autopoiesis/replay/`, mode 0600.

| Conclusion | Measured |
|---|---|
| False positives rise as the window shortens | PROVEN rate of the null: 63 days 6.0%/5.5%, 126 days 4.5%/3.5%, 252 days 1.5%/1.0%, 504 days 2.5%/2.5% (k=5/20). The rule is nominally one-sided at about 2.5%. **The point estimates at 63 and 126 days are both above nominal**, with Wilson upper bounds of 10.2% and 8.3% |
| The planned criterion is not met everywhere | the criterion was a Wilson upper bound <= 5% at every length. Only 252 days meets it (4.3%; 3.6% at k=20). 504 days has a point estimate of 2.5% but an upper bound of 5.7% |
| Power | 5%/yr: 63 days 47%, 126 days 68%, 252 days 87%, 504 days 98.5%. 2%/yr: 14%, 18%, 31%, 54%. 10%/yr: 90% already at 63 days |
| Rebalancing frequency has no effect here | k=5 and k=20 are almost the same. The placebo selection is fixed and the planted edge does not decay, so frequency cannot show here. For a decaying signal see `2026-11-21-xsection-rebalance.md` |

## Limits

- Window starts are drawn from about 1,200 sessions, so long windows overlap heavily. 200 runs are not 200 independent samples, and the Wilson intervals at long lengths are too narrow.
- The likeliest reason short windows over-reject is that the block bootstrap uses 5-day blocks while the placebo's sector tilt lasts far longer, so the variance is underestimated. This is a conjecture and was not measured separately.
- The planted edge is constant every day. A real signal decays and has turnover, so its power is only lower than the table's.

## What it implies for the v5 design (undecided, left to the next plan)

1. **Three months of forward data cannot be the only confirmatory test.** At 63 days false positives are about 6% and a 5%/yr edge has only 47% power.
2. **A sealed test of about 12 months (252 days) is the first adequate length.** False positives are about 1–1.5% and a 5%/yr edge has 87% power. 2025-11 to 2026-11 is about 12 months and has not been read, so it can be the sealed segment.
3. **An edge as small as 2%/yr is invisible at any feasible length** (54% even at 504 days). A registration should state a minimum detectable effect of about 5%/yr and no lower.

## Correction, 2026-11-24

Item 2 above ("a sealed test of about 12 months is the first adequate length") holds only for a selection with a tracking error of about 2%/yr, which is what the placebo has. The three real v5 candidates measured 6.4–9.3%/yr in development (see `docs/evidence/xsection_v5/dev.md`). For them a one-year holdout has only about 10–15% power for a 5%/yr edge. Power depends on edge divided by tracking error (the information ratio) and on the number of years, not on the number of days alone.
