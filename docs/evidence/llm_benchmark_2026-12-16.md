# Autopoiesis LLM Benchmark (2026-12-17T12:13:04Z)

Produced by: `make benchmark-llm` (`tools/benchmark_llm.py`).

Cases evaluated: 20 real recorded cycles (buckets: pos_rule_buy=5, neg_rule_buy=5, risk_cited_buy=5, hold_control=5).

| Model | Think | Variant | Valid | p50 | Max | Pos BUY kept | Neg BUY vetoed | HOLD kept | Risk halts | Probe PnL | Rule Base | Excess vs Rule |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `gemma4:e4b` | `False` | `baseline` | 20/20 | 1.815s | 28.152s | 5/5 | 0/5 | 5/5 | 0 | -2.23% | -2.23% | -0.00% |
| `qwen3.5:9b` | `False` | `baseline` | 19/20 | 5.47s | 120.106s | 3/5 | 1/4 | 5/5 | 4 | -3.07% | -2.23% | -0.83% |
| `qwen3:30b-a3b-instruct-2507-q4_K_M` | `False` | `baseline` | 20/20 | 5.095s | 25.639s | 5/5 | 0/5 | 5/5 | 0 | -2.23% | -2.23% | -0.00% |

## Curriculum Proposal Benchmark

- `gemma4:e4b`: elapsed=40.269s calls=1 kind=RULE id=rule-xlf-z60-probe-001 lookback=60 accepted=True reason=approved
- `qwen3.5:9b`: elapsed=63.865s calls=2 kind=RULE id=rule-aapl-zscore-buyhold-002 lookback=60 accepted=True reason=approved
- `qwen3:30b-a3b-instruct-2507-q4_K_M`: elapsed=57.349s calls=2 kind=RULE id=rule-msft-z60-buyhold-002 lookback=60 accepted=False reason=signal family (('MSFT',), 'z_score', 'BUY', 'HOLD') already has 2 live members (rule-msft-z50-buyhold-001, rule-msft-z55-buyhold-001); another lookback or threshold of the same rule is the same hypothesis tested again, not a new one. Propose a different signal, direction or symbol.
