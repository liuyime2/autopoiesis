# Autopoiesis LLM Benchmark (2026-12-03T15:22:39Z)

Produced by: `make benchmark-llm` (`tools/benchmark_llm.py`).

Cases evaluated: 20 real recorded cycles (buckets: pos_rule_buy=5, neg_rule_buy=5, risk_cited_buy=5, hold_control=5).

| Model | Think | Variant | Valid | p50 | Max | Pos BUY kept | Neg BUY vetoed | Risk halts | Probe PnL | Rule Base | Excess vs Rule |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `gemma4:e4b` | `False` | `baseline` | 20/20 | 1.609s | 2.024s | 5/5 | 0/5 | 0 | +2.42% | +2.42% | +0.00% |
| `gemma4:e4b` | `False` | `vol-hold-fix` | 20/20 | 1.602s | 1.823s | 5/5 | 0/5 | 0 | +2.42% | +2.42% | +0.00% |
