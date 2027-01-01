# tools/

Operator utilities. None of them is on the trading path, and `src/autopoiesis/` imports none of
them. Most are run through a `make` target; `make help` lists those.

Every file in this directory is named below. The gate class `tools-readme-accurate` fails when a
tool is missing here or when this file names one that does not exist.

## The gate

| File | What it does |
| --- | --- |
| `verify.py` | The project gate: 59 check classes, non-zero exit on any failure. `make verify` runs all, `make verify-fast` the install-time tier, `make verify CLASS=<name>` one. `--list` names every class; `--self-test` breaks the gate on purpose and checks that it notices |
| `audit_defects.py` | 62 assertions that recorded regressions are still fixed, and that no operator script assigns a risk limit or forces a strategy's state. `make audit` |
| `replay_audit.py` | Recomputes the main PnL figures from the raw journal text without production code, and compares |
| `self_evolution_probe.py` | Replays the whole daemon and checks that every evolution stage fired. Used by the gate |
| `selection_pressure_probe.py` | Checks that a rejected strategy is retired with its ratio in the reason, and that missing evidence is not treated as failure |
| `replay_safety_probe.py` | Checks that replayed fills can never reach the account or the PnL record |
| `shutdown_budget.py` | Derives the service's stop window from the timeouts declared in the source; `install-service` writes it into the unit |
| `check_workflow_jobs.py` | Checks that every job in a workflow file is under `jobs:` |
| `check_runtime_integrity.py` | Checks that each strategy's state is explained by a journalled decision. `make integrity` |

The probes verify mechanisms. They say nothing about whether a strategy makes money.

## Measuring

| File | What it does |
| --- | --- |
| `benchmark.py` | `make benchmark`: does the agent beat holding SPY, after costs, within the risk budget, over 60 trading days? |
| `benchmark_llm.py` | `make benchmark-llm`: replays recorded decisions through local models and compares speed, validity and probe return. Sends no order |
| `daily_report.py` | `make daily-report [DATE=YYYY-MM-DD]`: the day's cycles, overrides, refusals and verdicts, written to `runtime/autopoiesis/reports/` |
| `status_page.py` | `make status-page`: a private read-only HTML view of the same numbers |
| `provenance.py` | What `make reproduce` records: commit, configuration, package versions, metrics |
| `why.py` | `make why STRATEGY=<id>`: why a strategy was refused, why it cannot trade, what evidence it lacks |

`make benchmark` needs no credentials and no network, but it does need a journal. Its exit code is
the contract:

| Code | Meaning |
| --- | --- |
| 0 | the target is met |
| 1 | the target is failed |
| 2 | not measurable: no record, or too few days |

## The public site

`figures.py` runs five collectors (`gate_summary.py`, `test_summary.py`, `record_summary.py`,
`signal_summary.py`, `benchmark_json.py`) and writes `docs/site/figures.json`. A collector that fails
is recorded as an error, not left out. `project_site.py` renders the pages from that file and reads
nothing else. `make refresh-figures` does both; `make site` only renders.

## Market data

All of these are read-only towards the broker. None falls back to generated prices.

| File | What it does |
| --- | --- |
| `fetch_replay_bars.py` | `make fetch-replay-bars`: historical bars for one symbol and window, with provenance. Needs credentials |
| `fetch_universe_bars.py` | `make fetch-universe UNIVERSE_END=YYYY-MM-DD`: adjusted daily bars for active and delisted US listings, with fingerprints. `UNIVERSE_EXCLUDE_ETP=1` leaves out ETFs; use it only for families registered after v6. Known gaps: `docs/evidence/universe-2026-11-21.md` |
| `refresh_vix.py` | `make vix-refresh` merges new VIX closes into the cache; `make vix-check` fails when it is too old, in which case the volatility floor does not apply |
| `refresh_dividends.py` | `make dividends-refresh` merges cash distributions, so a decision across an ex-date is scored on total return; `make dividends-check` reports coverage |
| `refresh_information.py` | Earnings dates, valuation, analyst targets, dividends and implied volatility per symbol, each source marked `ok`, `empty` or `error` |
| `alpaca_smoke.py` | `make smoke`: clock, balances, positions and open orders of the paper account. Keep its output private |
| `broker_latency_sample.py` | `make broker-latency-sample COUNT=20`: latency of clock and account reads, at most 50 iterations |

## Research

| File | What it does |
| --- | --- |
| `check_research_tape.py` | `make research-check-tape`: refuses a search whose bars do not match its registered spec |
| `replay_self_evolution.py` | Drives the whole daemon over real bars with a simulated account |
| `run_gate_calibration.py` | False-positive rate and power of the verdict rule, on synthetic worlds built from real bars. Evidence about the rule, not about markets |
| `run_xsection_v5.py` | `make research-xsection SPEC=… PHASE=…`: runs a registered cross-sectional family. The v5 holdout is closed; the v6 holdout has been opened once and cannot be opened again |
| `rsi_evolve.py` | `make rsi-evolve`: parameter sweep over cached daily bars |
| `basket_evolve.py` | `make basket-evolve`: searches variants of the basket on development data and emits a challenger only if it clears the gate |
| `fetch_universe_history.py` | Large US listings of a past period as they were then, asked of the tape by ticker and month, so companies that later ended are in it. It takes out adjustments that cannot be right and records who held each ticker. Feeds `make signal-breadth` and `make rounds` |
| `alpha_loop.py` | `make alpha-loop`: one portfolio that moves weight between signals from its own past returns. `calibrate` on synthetic signals, `coverage`, and `history`, which opens its years once |
| `own_alpha.py` | The portfolio that chooses among all basic signals from its own past. `prove` on planted effects, `history` opens its years once |
| `text_model.py` | Learns which words in filings or earnings releases came before good and bad returns. `prepare`, `calibrate`, `history` |
| `fetch_releases.py` | Earnings releases from SEC 8-K filings, kept on this machine. Needs `AUTOPOIESIS_SEC_CONTACT` |
| `read_releases.py` | A language model on this machine answers five fixed questions about each release. CPU, no price, resumable |
| `signal_breadth.py` | `make signal-breadth`: judges one registered signal on all members with common risk removed. Needs a pass on development data before the confirmation window, which opens once |
| `fetch_filings.py` | Company accounts from the SEC's quarterly data sets, for the filing signals and the formulas of the rounds. Needs `AUTOPOIESIS_SEC_CONTACT`, which it sends to sec.gov and never prints |
| `fetch_filing_texts.py` | Word counts of every member's 10-K and 10-Q and how alike each is to the year before. `--phase confirm` reads 2017-2021's members. Never keeps the text. Same contact rule |
| `fetch_insiders.py` | Directors' and officers' own purchases and sales, from the SEC's quarterly Form 4 data sets. Same contact rule |
| `fetch_managers.py` | How many more managers hold each share than a quarter before, from the SEC's Form 13F data sets. Same contact rule |
| `fetch_public.py` | News counts, tone and co-named companies from GDELT, lobbying from lda.gov, failed deliveries and late reports from SEC files already here, by the company's name at the time. No text, no contact address |
| `strategy_backtest.py` | `make backtest`: fund portfolios, yearly re-tuning on earlier years only, and one confirmation each, after cost and against the market. Fetches its own prices, none after 2025-10-31 |
| `basket_shadow.py` | `make v8-shadow`: compares the trading cost of the v7 and v8 target lists for the registered v8 claim. It reads names, never returns |
| `basket_targets.py` | `make basket-targets`: writes the forward basket's weekly target file. It sends no order; `src/autopoiesis/basket.py` reads the file |
| `run_experiment.py`, `run_portfolio_experiment.py` | The finished G4 v2 and v3 experiments, kept so their results can be rerun |

## Deploying

The procedure is in [`docs/DEPLOYMENT_RUNBOOK.md`](../docs/DEPLOYMENT_RUNBOOK.md).

| File | What it does |
| --- | --- |
| `rounds.py` | `make rounds`: tries one change after another on the whole chain, from real prices to the real daemon against a simulated broker, until every goal in `docs/research/goals.json` holds, then formulas a language model writes, held against chance (`docs/research/METHOD.md`). Sends no order, deploys nothing, and refuses the years and companies kept for the full test |
| `rehearse.py` | `make rehearse`: the real daemon against a simulated broker and clock: bad days, the newest real session again order by order, the full journal on a slow machine, failing outside data, install and go back. Writes the line `deploy_release.py` asks for |
| `deploy_release.py` | The single deployment entry point: takes a lock, refuses during market hours, builds one `releases/<sha>` worktree per commit |
| `verify_runtime_identity.py` | Prints commit, directory, pid, source fingerprint and model digest of the running build |
| `record_deployment.py` | `make record-deployment`: runs the full gate and appends the verdict to `docs/evidence/deployments.jsonl` |
| `first_open_check.py` | Read-only checklist for the first market open after a deploy |
| `market_readiness.py` | `make market-preflight` and `make market-open-verify` |
| `install_market_readiness.py` | `make install-readiness-timers`: installs only the readiness and VIX units, and never restarts the trading service |
| `systemd_unit_dir.sh` | Asks the systemd user manager which directory it reads units from |

**The order is install, `make verify`, `make record-deployment`.** Some classes are red before every
install because the daemon still runs the old build. `record_deployment.py` writes nothing when the
gate is red, with one exception: a red gate whose only failure is `deploy-gate-record`, the class
that is asking for the record. The entry stores the failing classes, so the exception is visible.

**Market readiness.** Both targets need the `EXPECTED_FINGERPRINT` that `make source-fingerprint`
prints; open verification also needs `DEPLOYMENT_AFTER`, a timestamp with a time zone.

```bash
make market-preflight EXPECTED_FINGERPRINT=<16-hex> DATE=YYYY-MM-DD
make market-open-verify EXPECTED_FINGERPRINT=<16-hex> DEPLOYMENT_AFTER=<timestamp> DATE=YYYY-MM-DD
```

They never send an order. The collector exits 0 for ready or verified, 1 for failed and 2 for wait;
`make` maps its own failures to 2, so read the reported status, not only the exit code. Under the
timers a consistent wait counts as success. Reports are private files in the runtime's
`readiness/`. Verified means the system behaved as recorded. It is not a claim about profit.

## Journal backup

`journal_snapshot.py` copies the whole record: the live file, its rotations and the archive.

| Command | Effect |
| --- | --- |
| `make journal-local-backup` | Writes and verifies a copy under `runtime/backups/`. Runs hourly from a timer |
| `make journal-drill` | Restores into a scratch directory and compares bytes and ledger figures |
| `make journal-restore SRC=… DEST=…` | Restores a verified copy. Refuses to write over the live runtime |

Old copies are never deleted automatically, so watch the disk. Backups are on the same host and cover
the journal only, not strategies or knowledge.

## systemd units

`./autopoiesis install-service` renders the templates for your paths and installs them.

| Unit | Files |
| --- | --- |
| Trading daemon | `autopoiesis.service.in` |
| Local model server | `ollama.service.in` |
| Watchdog | `watchdog.service.in`, `watchdog.timer` |
| Research on one registered spec, a separate unit so the daemon never grades itself; installed, not started since 2026-12-28 | `research.service.in`, `research.timer` |
| Daily report | `report.service.in`, `report.timer` |
| Hourly journal backup | `backup.service.in`, `backup.timer` |
| Weekly basket targets | `basket-targets.service.in`, `basket-targets.timer` |
| Information refresh | `information-refresh.service.in`, `information-refresh.timer` |
| VIX refresh, installed by `install_market_readiness.py` | `vix-refresh.service.in`, `vix-refresh.timer.in` |
| Readiness checks, same installer | `market-preflight.service.in`, `market-preflight.timer.in`, `market-open-verify.service.in`, `market-open-verify.timer.in` |
