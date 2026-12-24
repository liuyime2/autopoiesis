# v5 candidates: power of a holdout on their own noise (synthetic injection, real residuals)

commit `256253f891831b93f4cc56cb67a40407de0cf83b`, 1515 s, development sessions 2021-08-02 .. 2025-10-31 (1069), 500 runs a cell; tracking error MOM_12_1 6.44%, REV_1M 6.42%, LOWVOL_3M 9.29%

PROVEN rate of the injected candidate (Holm over all three). `single`: only that candidate has the edge; `all`: every candidate has it.

| L, IR | single MOM_12_1 | single REV_1M | single LOWVOL_3M | all: any |
|---|---:|---:|---:|---:|
| 252, 0 | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] |
| 252, 0.25 | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] |
| 252, 0.5 | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] |
| 252, 0.75 | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] |
| 252, 1 | 0.0% [0.0%, 0.8%] | 1.2% [0.6%, 2.6%] | 0.8% [0.3%, 2.0%] | 2.0% [1.1%, 3.6%] |
| 252, 1.5 | 19.4% [16.2%, 23.1%] | 23.4% [19.9%, 27.3%] | 19.0% [15.8%, 22.7%] | 46.6% [42.3%, 51.0%] |
| 252, 2 | 33.6% [29.6%, 37.9%] | 65.8% [61.5%, 69.8%] | 53.2% [48.8%, 57.5%] | 83.0% [79.5%, 86.0%] |
| 504, 0 | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] |
| 504, 0.25 | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] |
| 504, 0.5 | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] |
| 504, 0.75 | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] | 0.0% [0.0%, 0.8%] |
| 504, 1 | 1.0% [0.4%, 2.3%] | 8.4% [6.3%, 11.2%] | 3.4% [2.1%, 5.4%] | 12.8% [10.2%, 16.0%] |
| 504, 1.5 | 29.2% [25.4%, 33.3%] | 89.8% [86.8%, 92.2%] | 57.2% [52.8%, 61.5%] | 100.0% [99.2%, 100.0%] |
| 504, 2 | 61.4% [57.1%, 65.6%] | 100.0% [99.2%, 100.0%] | 97.4% [95.6%, 98.5%] | 100.0% [99.2%, 100.0%] |

## Interpretation (2026-11-24)

**Reproduction**: a `--runs 20` rerun into a scratch directory matched this table's first 20 seeds row by row over 56 cells and 1,120 rows (0 mismatches). The run took 1515 s (16 workers).
The first attempt deadlocked for 8 h 47 min in Python 3.10's `ProcessPoolExecutor` (CPython gh-105829); 256253f moved to `multiprocessing.Pool`, and this table comes from the run after that fix.

**Sanity**: at IR=0 the PROVEN rate is 0/500 at both lengths and in every mode (Wilson upper bound 0.8%), below the 11-23 placebo; power rises monotonically with IR and L.

**Information ratio required (one candidate has the edge, Holm over 3, two-sided α=0.05 → first step z=2.394)**:

| Holding period | IR for 50% power | IR for 80% power | Simulation (single, three candidates) |
|---|---:|---:|---|
| 1 year (L=252) | normal approximation 2.39 | 3.24 | 34%–66% at IR=2; 0%–1.2% at IR=1 |
| 2 years (L=504) | 1.69 | 2.29 | 29%–90% at IR=1.5; 61%–100% at IR=2 |

**Correction to the 07:16 estimate**: "about 10–15% power for 5%/yr over one year" in dev.md is optimistic. 5%/yr against a TE of 6.4% is IR≈0.78; the normal approximation (first two-sided Holm step) gives about 5% and the simulation 0/500.

**Limits of this simulation (must be read)**: 1,069 development sessions hold only about 4 non-overlapping one-year windows. The simulated windows overlap heavily, and the spread of window means is only 0.4–0.7× the iid level (L=252) and 0.25–0.55× (L=504). The sampling noise of the mean is therefore underestimated and the power curve is too steep near the threshold (too low at IR=1, too high above it). The position of the threshold (IR≈2–2.4 for one year) agrees with the normal approximation and is robust; specific probabilities near the threshold should not be quoted.

**What it implies for v6**: textbook factors have a long-run IR of about 0.3–0.5, while a one-year holdout needs IR≈2.4 to pass half the time. Either (a) raise the IR (combine signals, more breadth, less TE unrelated to the signal), or (b) lengthen the holdout or accumulate evidence over several independent holdouts, or both. The holdout (2025-11..2026-11) stays sealed.
