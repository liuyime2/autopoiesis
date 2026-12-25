# Gate ablation, two more tapes and a second reader, fixed 2026-12-25 before any was run

Known when this was written: C1 on AAPL (single rule 7/400 false passes; 72-rule search 33/600 over both
runs; detection 6% at 20% a year and 60% at 80%) and the headline test with gemma4:e4b. The time of one
gate call was measured on two AAPL paths and its verdicts were not looked at. Nothing here changes the gate.

## A1. C1 on two more tapes
SYNTHETIC paths as in C1, made from SPY and from IWM adjusted daily bars (cutoff 2025-11-01).
- Single rule: 400 paths per tape at 0, 20 and 80% a year planted.
- Search: 200 no-signal paths per tape, all 72 rules.
C1's false-pass result carries over iff, over the 400 search paths, the 95% Wilson upper bound is at
most 10% while accepting any positive out-of-sample return passes at least 90%.
Detection is reported and not judged: the same yearly edge is larger against a calmer tape's noise.

## A2. What each layer of the gate does
The gate's verdict is an ordered list of rejections. Each layer is removed alone, on the A1 paths:
(1) fewer than 5 out-of-sample trades; (2) overfit; (3) no positive return; (4) fails at 3x cost;
(5) the bootstrap test, all of it; (6) only the correction for the number of rules (raw p used instead).
The verdict rebuilt from the parts must equal the gate's own verdict for every rule; otherwise A2 is void.
- A layer stops false discoveries iff at least 8 of the 400 no-signal search paths pass only without it
  (exact paired test, p below 0.05/6).
- Its cost is the detection gained without it on the single-rule paths, in points, at 20 and 80%.
- A layer that does not stop false discoveries and costs 2 points or more at 80% is proposed for
  removal to the account holder. It is not removed here.

## C3b. A second reader
The same headlines, questions, scoring code and tests as `news_spec.md`; only the reader changes, to
qwen3:8b (published in April 2025, before the window opens on 2026-06-01).
- Reads correctly iff the overnight check is above zero with p < 0.0167.
- Not tradable after the open iff H1 is not above zero with p < 0.0167.
C3 holds for a second model iff both. The window was already read once with the first model, so this
tests the reader and not the market period.
