# Autopoiesis LLM Benchmark (2026-12-04T05:51:32Z)

Produced by: `make benchmark-llm` (`tools/benchmark_llm.py`).

Cases evaluated: 20 real recorded cycles (buckets: pos_rule_buy=5, neg_rule_buy=5, risk_cited_buy=5, hold_control=5).

| Model | Think | Variant | Valid | p50 | Max | Pos BUY kept | Neg BUY vetoed | HOLD kept | Risk halts | Probe PnL | Rule Base | Excess vs Rule |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `gemma4:e4b` | `False` | `baseline` | 20/20 | 1.528s | 1.814s | 5/5 | 0/5 | 5/5 | 0 | +0.32% | +0.32% | +0.00% |
| `gemma4:e4b` | `False` | `vol-hold-fix` | 20/20 | 1.544s | 2.0s | 5/5 | 0/5 | 5/5 | 0 | +0.32% | +0.32% | +0.00% |
| `qwen3:4b-instruct` | `False` | `baseline` | 20/20 | 2.546s | 18.437s | 2/5 | 2/5 | 5/5 | 5 | -3.52% | +0.32% | -3.83% |
| `qwen3:4b-instruct` | `False` | `vol-hold-fix` | 20/20 | 2.427s | 3.008s | 5/5 | 0/5 | 5/5 | 0 | +0.32% | +0.32% | +0.00% |
| `qwen3:14b` | `False` | `baseline` | 20/20 | 3.417s | 23.979s | 5/5 | 0/5 | 5/5 | 1 | -1.10% | +0.32% | -1.41% |
| `qwen3:14b` | `False` | `vol-hold-fix` | 20/20 | 3.482s | 6.766s | 5/5 | 0/5 | 5/5 | 2 | +0.26% | +0.32% | -0.05% |
| `qwen3.5:9b` | `False` | `baseline` | 20/20 | 3.548s | 23.646s | 0/5 | 5/5 | 5/5 | 9 | +0.00% | +0.32% | -0.32% |
| `qwen3.5:9b` | `False` | `vol-hold-fix` | 20/20 | 3.591s | 21.933s | 1/5 | 5/5 | 5/5 | 7 | +1.69% | +0.32% | +1.37% |
| `qwen3:30b-a3b-instruct-2507-q4_K_M` | `False` | `baseline` | 20/20 | 2.226s | 28.453s | 1/5 | 5/5 | 5/5 | 5 | +1.76% | +0.32% | +1.44% |
| `qwen3:30b-a3b-instruct-2507-q4_K_M` | `False` | `vol-hold-fix` | 20/20 | 2.453s | 3.498s | 5/5 | 1/5 | 5/5 | 0 | +1.37% | +0.32% | +1.05% |
| `qwen3.5:35b` | `False` | `baseline` | 20/20 | 3.343s | 47.618s | 0/5 | 5/5 | 5/5 | 13 | +0.00% | +0.32% | -0.32% |
| `qwen3.5:35b` | `False` | `vol-hold-fix` | 20/20 | 3.381s | 4.104s | 0/5 | 5/5 | 5/5 | 10 | +1.68% | +0.32% | +1.36% |

## Curriculum Proposal Benchmark

- `gemma4:e4b`: elapsed=34.985s calls=1 kind=RULE id=rule-spy-price-vs-sma-001 lookback=60 accepted=True reason=approved
- `qwen3:4b-instruct`: elapsed=23.586s calls=1 kind=RULE id=rule-aapl-price-vs-sma-buyhold-001 lookback=60 accepted=True reason=approved
- `qwen3:14b`: elapsed=49.041s calls=2 kind=RULE id=rule-nvda-price-vs-sma-001 lookback=60 accepted=False reason=strategy_id already exists; duplicate admission rejected
- `qwen3.5:9b`: elapsed=32.984s calls=1 kind=RULE id=rule-spy-price-vs-sma-buyhold-001 lookback=55 accepted=True reason=approved
- `qwen3:30b-a3b-instruct-2507-q4_K_M`: elapsed=34.826s calls=1 kind=RULE id=rule-spy-price-vs-sma-buyhold-001 lookback=60 accepted=True reason=approved
- `qwen3.5:35b`: elapsed=56.958s calls=1 kind=RULE id=rule-spy-price-vs-sma-probe-001 lookback=60 accepted=True reason=approved
