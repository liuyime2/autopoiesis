# v5 cross-section, dev (real returns; spec `a7e1e87d2d34961e`)

commit `63598a4e1091e578805580d55ef8f3b9216b4551`, 123 s, sessions 2021-08-02 .. 2025-10-31 (1069), universe `ac0531645963ae97`

| candidate | excess/yr | CI low/yr | p | Holm p | PROVEN | rebalances | mean turnover |
|---|---:|---:|---:|---:|---|---:|---:|
| MOM_12_1 | +2.75% | -3.52% | 0.4120 | 1.0000 | False | 54 | 18.4% |
| REV_1M | +0.42% | -4.72% | 0.8310 | 1.0000 | False | 54 | 51.4% |
| LOWVOL_3M | -2.14% | -9.95% | 0.6300 | 1.0000 | False | 54 | 13.5% |

## Reading the development segment (2026-11-24, measured)

- Run exactly as registered; nothing was tuned. None of the three candidates is significant (Holm p = 1.0). By the registered rule the development segment is only reported, never used to add, drop or adjust a candidate.
- **Tracking error** (daily difference of candidate minus equal weight, annualised standard deviation, same segment, measured with `selection_series`): MOM_12_1 6.44%, REV_1M 6.42%, LOWVOL_3M 9.29%. The placebos in the 11-23 power study (seeds 1, 2, 3) had only 1.96%, 1.47% and 1.72%.
- **Conclusion: the power study underestimated the noise of real candidates by about 3.5 to 5 times.** Its "87% power for 5%/yr at 252 days" applies only to a selection with a tracking error of about 2%. A rough estimate at 6.4%: over a one-year holdout the standard error of the annual excess is about 6.4%, a 5%/yr edge has a t of about 0.8 and power of about 10–15%, less after Holm. To be ruled PROVEN within a year the true edge would have to be about 15%/yr or more. This is a normal approximation, not a simulation.
- The sealed segment (2025-11-01 to 2026-11-20) **has not been opened**.
