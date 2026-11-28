# v7 forward paper basket: weekly buffered multi-factor execution (2026-11-27)

The pre-registered v7 spec (`v7-multifactor-top10.spec`, registered `bbb8c0580b0907ca`)
proved on the strictly `< 2025-11-01` development panel (`docs/evidence/xsection_v7/dev.md`)
that blending momentum, idiosyncratic momentum, and 1D/5D idiosyncratic reversal
(`MOM_IDIOMOM_IDIOREV1_5`) with a `1.5x` rank buffer reduces tracking error from `18.4%` (`v6`)
to `13.85%` and raises the information ratio to `+1.06` (`p = 0.0310`, `PROVEN = True`).

## Operational constraint & empirical calibration (`< 2025-11-01` dev only)

Under the live forward-paper constraints authorised on 2026-11-24 (`$30,000` fixed pool, integer
shares, `25%` drift band, Saturday weekly rebalance via `basket-targets.timer`, `MAX_TARGETS = 60`):

| Variant (`< 2025-11-01` dev, `$30k` int, `BAND=0.25`) | Names | Excess / yr | TE / yr | IR | Two-sided `p` | 95% CI | `PROVEN` |
|---|---:|---:|---:|---:|---:|---:|---|
| `v6` weekly `MOM_12_1` | 50.0 | +13.31% | 18.18% | +0.73 | 0.1800 | [-5.2%, +29.8%] | False |
| `v7` 5-tranche weekly snapshot | 93.9 | +12.44% | 13.31% | +0.93 | 0.0650 | [-0.8%, +25.3%] | False |
| `v7` weekly EW buffered `1.5x` | 50.0 | +15.75% | 14.54% | +1.08 | 0.0320 | [+1.8%, +28.6%] | True |

Because holding five daily tranches (~94 names at ~$320/name) on a weekly cadence dilutes the
short-horizon reversal leg and fragments `$30,000` integer shares below `MAX_TARGETS`, forward
paper runs **`v7` weekly equal-weight `MOM_IDIOMOM_IDIOREV1_5` with `1.5x` rank buffer**
(`keep = 10`, `50` names, `$600`/name) when `AUTOPOIESIS_BASKET_STRATEGY=v7-multifactor-top10`.

## What stays unchanged

- `v6-mom-top10.spec` Looks 2 and 3 (2028-11-17 and 2030-11-15) remain frozen and untouched.
- Guardian limits (`max_daily_loss = 500`, `BASKET_POOL_CAP = 30_000`) and `_session_is_open` checks
  remain unchanged and mandatory on every order.
- Forward paper P&L is real execution evidence only, never substituted for a pre-registered research look.
