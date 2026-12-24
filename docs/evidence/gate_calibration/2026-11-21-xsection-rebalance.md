# Gate power by breadth 2026-11-21-xsection-rebalance (synthetic; see gate_calibration.breadth_run)

commit `1aaeeb0921f99b352008356b979ed3ae8edf2f5b`, 512 s, panel sha256 `a1e881636fd92197`, 459 symbols with complete history

| N, every | null | signal_5pct | signal_10pct |
|---:|---|---|---|
| 200, 1 | 0% [0%, 4%], excess -1.20%/yr | 26% [18%, 35%], excess +1.34%/yr | 96% [90%, 98%], excess +3.82%/yr |
| 200, 5 | 0% [0%, 4%], excess -0.91%/yr | 22% [15%, 31%], excess +1.12%/yr | 80% [71%, 87%], excess +2.95%/yr |
| 200, 21 | 1% [0%, 5%], excess -0.64%/yr | 4% [2%, 10%], excess +0.34%/yr | 19% [13%, 28%], excess +1.17%/yr |
| 459, 1 | 0% [0%, 4%], excess -1.38%/yr | 30% [22%, 40%], excess +1.44%/yr | 100% [96%, 100%], excess +3.89%/yr |
| 459, 5 | 0% [0%, 4%], excess -0.97%/yr | 26% [18%, 35%], excess +1.17%/yr | 90% [83%, 94%], excess +3.04%/yr |
| 459, 21 | 1% [0%, 5%], excess -0.67%/yr | 5% [2%, 11%], excess +0.40%/yr | 31% [23%, 41%], excess +1.34%/yr |

## How to read this (synthetic data: about the gate and the sample, not about the market)

- Same construction as `2026-11-20-xsection.md`, with a rebalancing interval k added (1 = daily, 5 = weekly, 21 = monthly).
- The scenario list differs from 11-20, so the seed offsets differ. The daily rows agree with the same cells of 11-20 within their intervals: at N=200 the "10%" row is 96% against 98%, and the "5%" row 26% against 22%.
- **The planted edge is tied only to the current day's rank**, a signal that lasts one day. The conclusions below hold only for such a signal.

| Conclusion | Measured (N=459) |
|---|---|
| Slower rebalancing saves cost | with no signal: daily −1.38%/yr, weekly −0.97%/yr, monthly −0.67%/yr |
| But it loses more edge | excess of the "10%" row after cost: daily +3.89%/yr, weekly +3.04%/yr, monthly +1.34%/yr |
| Power | "10%" row: daily 100%, weekly 90%, monthly 31%. False positives are <= 1/100 in every combination |

## What it implies

1. For a signal that decays in a day, the rebalancing cost saved does not buy back the edge lost. Weekly rebalancing keeps most of the power (90%); monthly rebalancing is nearly blind.
2. This is **not "daily rebalancing is better"**: the frequency has to match how long the signal lasts. A real signal decays more slowly and its best frequency is slower too. So every cross-sectional candidate should treat rebalancing frequency as a parameter evaluated inside its registered walk-forward test, and the decay should be measured from data rather than assumed.
