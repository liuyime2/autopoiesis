# System review, 2026-12-24: scripts and outputs

The findings are in [`docs/research/SYSTEM_REVIEW_2026-12-24.md`](../../research/SYSTEM_REVIEW_2026-12-24.md).
`scripts/` holds the study code as it was run, which is terse and not linted. `results/` holds its output.

Set `LAB` to a working directory and `AUTOPOIESIS_RUNTIME` to a runtime directory that has the bar
caches and the journal, then run the scripts from the repository root. The study needs the
`research` extra. Order: `build.py $LAB/dev.npz`, `lab.py`, `feat.py`, then any `e*.py`;
`live.py $LAB/live.pkl`, then `livepnl.py`, `attrib.py`, `live2.py` with that file as argument.
The Ken French CSV files go in `$LAB/ff/`.

| Script | Question |
| --- | --- |
| `e1`, `e2`, `e4`-`e6` | v7 parity, execution delay, cost, factor ablation, learned weights, portfolio shape |
| `e3`, `e7`, `e8` | long history, volatility target, capital allocation |
| `v8`, `e9`, `e10`, `power` | low-turnover variants, multiple-testing check, cost split, time to proof |
| `e12`, `live_mkt` | the live target builder against the registered v7 score |
| `e11` | momentum, profitability and value together since 1963 |
| `live`, `livepnl`, `attrib`, `live2`, `slip`, `veto`, `evo` | the live paper record |
| `news`, `ev`, `items`, `score_news`, `news_eval` | the headline test fixed in `news_spec.md` before its returns were read; `READER` and `READER_URL` choose the model, and `news_eval_qwen3_8b.txt` is the second one |
| `ablation` | the gate on SPY and IWM paths and with each layer removed, fixed in `ablation_spec.md`; it describes the gate up to `774fdb3`, which still had the overfit check |
| `gate_recheck` | the gate after that check was removed: the same paths, and the 792 real candidates |
| `c1`, `c1_followup`, `c2`, `c4`, `c4_explore` | the claim experiments fixed in `claims_spec.md`; `c4_explore` was written after C4's result |
| `etf_fetch`, `etf_eval` | the composite in funds that can be bought, fixed in `etf_spec.md`; needs Alpaca credentials |
| `premium` | what market exposure itself has paid |
| `exposure` | stock holdings now and beta by recent window, from the journal |
| `c7` | whether breadth makes a planted edge detectable, fixed in `breadth_spec.md`; real returns, synthetic effect |
| `propose`, `c8` | model against random signals, fixed in `proposer_spec.md`; the voided first set and why are in `proposer_amendment.md` |
| `earnings_dates`, `dates_check` | dates for `s1`, their coverage, and a check of them against volume |
| `delisted_check`, `history_topup`, `membership` | whether companies that ended are in the 2016-2021 bars; reads no return |
| `bond_sleeve` | what the unmanaged TLT position adds to a 40% stock account; descriptive |
| `history` | the one look at v7 and v8 on 2017-01..2021-07 (`v7-v8-history-asof.spec`) |

Known limits:

- `slip.py` prints a one-sided annual cost. Buying and selling both pay, so v7 at 8 bps costs 3.2% a year.
- Every DEV result reuses the data that chose v7. `results/trials.jsonl` lists portfolio trials, but
  runs made only through `lab.py` (`e1`, `e2`) and the rank-correlation tests are not in it.
- Headlines are the vendor's and are not stored here. The feed served about seven months.
- The model's January 2025 cutoff comes from a third-party copy of a transparency form.
