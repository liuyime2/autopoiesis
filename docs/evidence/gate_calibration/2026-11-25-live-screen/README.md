# E1/E2 of the live screen (2026-11-25)

Subject: `offline_validation.validate` at the deployed version `02a3d5e`, the screen that decides pausing, retiring and scaling in the RSI loop.
The calibration since 11-20 covered only the research gates (v4, cross-section, v5/v6), not this one.

## The defect

`elif record.verdict == GOOD_TRADE and not paired` in `_screen` (commit `41886bb`, 11-05, step 1.5):
a **correct trade** in a paired decision (one scored on the rule's action) is not counted in `good_trades`, hence not in `correct_outcomes`,
but still counts in the denominator `scored`. The intent was "not evidence of a fill"; the effect was "counted as wrong".
`paired_check.py` (synthetic records): 60 trades, all correct: unpaired → PASS; paired → REJECT, "0 of 60 right".

## Effect on the live record (`live_impact.py`, read-only)

Of 2,842 paired cycles, 877 correct rule trades were counted as wrong. Of 119 strategies with a record, 30 are currently ruled REJECT,
and **24 of those stop being REJECT once correct trades count** (all become INCONCLUSIVE, none becomes PASS); 6 stay REJECT.
Of the 24, 6 have a lifecycle reason that cites the screen; the other 18 were paused or retired for another reason.
The daemon appends to the journal on every run, so a rerun gives different counts; these were read during the 2026-11-25 session.

## E1 / E2 (`screen_spec.md` written first, `screen_cal.py`, 1,000 runs a cell, two runs byte-identical)

The strategies are **synthetic**; the market outcomes are the real ones in the journal. Only SPY has "at least 20 usable days", so the conclusion covers only SPY.

| Strategy | Current, unpaired PASS / REJECT | Current, paired PASS / REJECT | Corrected count, paired PASS / REJECT |
|---|---|---|---|
| no skill, per cycle | 1.2% / 5.9% | 0% / 100% | 1.2% / 5.9% |
| no skill, fixed per day | 1.6% / 6.3% | 0% / 100% | 1.6% / 6.3% |
| no skill, with HOLD | 2.6% / 5.8% | 0% / 100% | 2.6% / 5.8% |
| skill q=0.25 | 10.2% / 0.9% | 0% / 100% | 10.2% / 0.9% |
| skill q=0.5 | 31.4% / 0.2% | 0% / 100% | 31.4% / 0.2% |
| skill q=1.0 | 87.1% / 0% | **0% / 100%** | 5.2% / 0% |

(The synthetic strategies produce only BUY/SELL or HOLD; "corrected + unpaired" equals "current + unpaired".)

## Verdict

1. **The current screen cannot tell anything apart on paired records**: no skill and perfect skill are both rejected 100% of the time. E1's PASS rate is 0 only because nothing can pass.
2. **A second defect**: even with correct trades counted, PASS also needs at least 5 trades of "fill evidence" (`good_trades + false_trades`),
   which excludes correct paired trades, so a paired strategy has to make up the number with losing trades, and a perfect one passes only 5.2% of the time.
3. **E2 also fails unpaired**: recall at q=0.5 is 31.4% against a criterion of >= 80%.
4. The unpaired no-skill REJECT rate is about 6%, above the nominal 2.3% or so of a one-sided 2-standard-error test. Intraday correlation may make the standard error too small; not verified separately.
5. Fixing item 1 does not make any existing strategy pass, and it is not evidence of profit.

## Not done

Everything above was written before the fix. The fix is below; at the time of writing it was not deployed, and what to do about strategies already misjudged was the account holder's decision.

## Independent reproduction of the research gate

Rerunning `tools/run_gate_calibration.py` on a fresh checkout of commit `55ea947` (default 200 null runs, 100 per effect, 8 processes, 666 s):
data fingerprint, seeds, summary and per-run results are **all identical** to the original `2026-11-20.json`.

## Reproducing it

The scripts and their JSON are no longer in the tree; see the [evidence index](../../README.md) for how to retrieve them. Run them in this directory,
with `PYTHONPATH` pointing at the `src` of a `02a3d5e` checkout and `AUTOPOIESIS_RUNTIME` at a runtime directory that holds the journal and the strategy library.
The journal is live state and is not in the repository; `screen_cal.py` and `after_fix.py` read only rows before 2026-11-25 and write the data fingerprint into their JSON.

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$DEPLOYED_SRC python screen_cal.py /tmp/screen_cal.json
```

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$DEPLOYED_SRC python after_fix.py $FIXED_SRC/autopoiesis/offline_validation.py /tmp/after_fix.json
```

## After the fix (branch `fix/screen-paired-trades`, `after_fix.py`, 4,000 runs a cell, two runs byte-identical)

Changes: a correct paired trade counts in `shadow_good_trades` and as correct; the trade evidence for PASS includes it; REJECT uses
`max(se, se_clustered)`.

| Paired records, PASS / REJECT | Current `02a3d5e` | After the fix |
|---|---|---|
| null_cycle | 0.0% / 100.0% | 1.6% / 3.4% |
| null_day | 0.0% / 100.0% | 1.8% / 3.0% |
| null_hold | 0.0% / 100.0% | 2.6% / 2.5% |
| skill0.25 | 0.0% / 100.0% | 9.7% / 0.3% |
| skill0.5 | 0.0% / 100.0% | 31.7% / 0.0% |
| skill1.0 | 0.0% / 100.0% | 88.0% / 0.0% |

| Criterion | Result |
|---|---|
| Paired and unpaired verdicts agree | 24,000 pairs, 0 disagreements |
| Wilson upper bound of no-skill PASS <= 5% | passes (<= 3.2%) |
| No-skill REJECT <= 4% | passes (2.5–3.4%) |
| REJECT at skill q>=0.25 below no skill; perfect skill PASS >= 80% | passes (<= 0.3%; 88.0%) |
| Recall at q=0.5 >= 80% | **fails (31.7%)**, expected in the plan; a limit of a 20-day sample, not addressed here |

Read-only recomputation on the live record (rows before 2026-11-25): of 30 REJECT, **26 become INCONCLUSIVE, 4 stay REJECT, and no strategy becomes PASS**.
Five of them have a lifecycle reason that cites the screen:

| Strategy | State |
|---|---|
| `fixed-size-buy-spy-001` | RETIRED |
| `fixed-size-buy-tlt-001` | RETIRED |
| `trend-follow-20260808-001` | RETIRED |
| `trend-follow-20260826-001` | RETIRED |
| `trend-follow-tlt-001` | RETIRED |
