# Autopoiesis

**A self-evolving LLM trading agent that has to prove every strategy it keeps — against the
broker's own records — and retires the ones that cannot.**

[![CI](https://github.com/liuyime2/autopoiesis/actions/workflows/ci.yml/badge.svg)](https://github.com/liuyime2/autopoiesis/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)
[![Paper trading only](https://img.shields.io/badge/trading-paper%20only-orange.svg)](#safety)
[![Gate: 59 check classes](https://img.shields.io/badge/gate-59%20check%20classes-brightgreen.svg)](tools/verify.py)
[![Lint: ruff](https://img.shields.io/badge/lint-ruff-261230.svg)](ruff.toml)
[![Types: mypy](https://img.shields.io/badge/types-mypy-2a6db2.svg)](pyproject.toml)
[![Broker: Alpaca](https://img.shields.io/badge/broker-Alpaca%20paper-yellow.svg)](https://alpaca.markets/)
[![LLM: Ollama](https://img.shields.io/badge/LLM-local%20via%20Ollama-black.svg)](https://ollama.com/)

*Autopoiesis* — from the Greek for "self-making": a system that produces and maintains itself.
This agent trades, scores its own decisions against what the market did next, proposes new
strategies, and removes the ones the evidence does not support. Every step is written to an
append-only journal, so whatever the agent claims about itself can be checked.

> **Paper trading only. Not investment advice.**
> Live trading is refused in code: any broker URL that is not Alpaca's paper endpoint is
> rejected before a client is built. `make benchmark` verifies FIFO lot-by-lot paper PnL,
> owner-funded capital segregation, aligned portfolio risk/return against SPY (`ACCOUNT_RISK`),
> and a 60-trading-day target (`UNKNOWN` / exit `2` on a fresh clone with fewer than 60 trading
> days; `PASS` / exit `0` or `FAIL` / exit `1` once `>= 60` trading days are on record).

## Contents

[What it is](#what-it-is) · [Features](#features) · [How it works](#how-it-works) ·
[Quick start](#quick-start) · [Paper trading](#paper-trading) · [Commands](#commands) ·
[Reproducing the results](#reproducing-the-results) · [Safety](#safety) ·
[Project layout](#project-layout) · [Documentation](#documentation) · [License](#license)

## What it is

Most LLM trading demos show a model choosing BUY or SELL. That is the easy part. The hard part
is knowing whether a decision was *any good*, and acting on the answer without fooling
yourself. Autopoiesis is built around that second part:

- **Evidence comes from the broker, not the agent.** PnL is computed from broker-confirmed
  fills, FIFO lot by lot. Nothing the model says about itself counts as evidence.
- **A strategy has to earn its place.** Strategies start on probation, are promoted only on
  measured evidence, and are paused or retired with the numbers written into the reason.
- **The model is scored against a baseline.** Each strategy's own rule decides first. The LLM
  may override it only by stating a reason, and both actions are recorded, so the model's
  contribution is measured as a pair on identical inputs.
- **Hard limits that the agent cannot change.** A deterministic Guardian sits on the only path
  that can submit an order, and it has no bypass.

## Features

| | |
|---|---|
| **Autonomous loop** | Every 5 minutes while the market is open: snapshot → decision → Guardian → order → journal. It starts at the open and drops to maintenance-only at the close. |
| **LLM decisions with a baseline** | A local LLM (via Ollama) sees the strategy's rule decision, the position and limits, and market context (regime, trend, volatility, returns). An override with no reason is discarded. |
| **Self-evolution** | Counterfactual scoring of every decision → calibration → reflection → a curriculum agent proposing new strategies → admission → offline screen → probation → promotion or retirement. |
| **Honest screening** | A strategy is compared with what its trading days alone would have scored, so a rising market does not pass as skill. It passes only when better by 2 standard errors and is rejected only when worse by 2.58. |
| **Lessons with an ablation** | Each lesson in the prompt is shown on half the cycles. One with no measured effect after 10 trading days is retired. |
| **Constrained strategy DSL** | New strategies are parameter-only rules (`RULE`, `TREND_FOLLOW`, …) checked by a schema. The model never writes code. |
| **Bounded short selling** | SHORT/COVER sit behind `AUTOPOIESIS_SHORTS` (`off` / `shadow` / `paper`), with their own Guardian rule. Off by default. |
| **Broker-verified accounting** | FIFO lot ledger, realised and unrealised PnL, owner/agent segregation, aligned SPY risk/return comparison (`ACCOUNT_RISK`), and per-strategy return comparisons (`make benchmark`). |
| **Self-checking** | `make verify` runs 59 check classes over code *and* the running system; `make verify-self-test` breaks the gate on purpose to prove it can fail. A watchdog restarts the daemon, and a report is written after every close. |
| **Reproducible** | One script clones the committed tree into a new venv with no credentials and runs everything; its log is committed. |

## How it works

```mermaid
flowchart LR
    subgraph cycle["Trading cycle, every 5 min"]
        A["Broker snapshot<br/>(Alpaca paper)"] --> B["Strategy rule<br/>decides first"]
        B --> C["LLM may override<br/>with a reason"]
        C --> D{"Guardian<br/>hard limits"}
        D -- approved --> E["Submit order"]
        D -- refused --> F["Journal the refusal"]
        E --> G[("Append-only<br/>journal")]
        F --> G
    end
    subgraph evolve["Maintenance, every 15 min"]
        G --> H["Reconcile fills<br/>FIFO ledger"]
        H --> I["Counterfactual scoring<br/>vs what the market did"]
        I --> J["Reflection + lessons"]
        J --> K["Curriculum proposes<br/>a strategy"]
        K --> L["Admission + offline screen"]
        L --> M["Lifecycle: probation →<br/>active / paused / retired"]
    end
    M -. "strategy library" .-> B
    J -. "lessons" .-> C
```

The journal (`runtime/autopoiesis/journal.jsonl`) is the only source of truth. Every other piece
of state is derived from it and can be regenerated. See
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the execution path, the evolution loop and
which module owns which fact.

Rotation is what keeps it that way. At 64 MiB a generation, the live file and its backups used to
hold about ten days of this host's record, and the rotation after that unlinked the oldest
generation — so the journal stopped being the record of everything that happened and became the
record of the last ten days, while every figure derived from it (model calibration, the
experiment chain, the strategy ledger) kept reporting a number computed from the fragment. A
generation leaving the rotation horizon is now moved into `runtime/autopoiesis/journal-archive/`
instead, and `JsonlJournal.history_paths()` — the one place that knows what a generation is —
reads the archive first, oldest-first, so the reconstructed sequence is the original one.

What that does not give you is a copy anywhere else. Everything above the journal still lives on
this machine only; nothing in the project has shipped the record off it, and no test claims
otherwise. If a rotation cannot write to the archive the append fails with the error rather than
deleting the history to keep trading.

## What it has shown, and what it has not

Everything in this section is reproducible: each figure names the command that produces it. The
numbers move while the agent trades; run the command rather than trusting this page.

**Shown.** The accounting and the loop are real. Broker-confirmed fills, a FIFO lot ledger
attributed to the strategy that opened each lot, and a Guardian on the single order path — all
of it checked by 59 check classes and reproducible on a clean clone with no credentials.

**Shown, and it is the one thing that survives every test.** Volatility is forecastable, and the
forecast is honest about when it stops working. On real bars the last month's volatility ranks the
next month's at rank correlation +0.31 to +0.57 per instrument, and an EWMA of daily returns beats
a long-run average by 47% out of sample. That is a statement about **risk, not direction**: it can
size a position, and it cannot tell you which way to go.

**Not shown: any directional edge.** 47 pre-stated price hypotheses and 14 news hypotheses went
through a family-wise gate; none carried a direction. The closest directional survivor (trailing
volatility against the next 21 days' return) dies once the market's common move is removed — it is
beta. The six-meridian indicator composite (MACD+KDJ+RSI+LWR+BBI+MTM) fires on **0.27%** of bars,
twice bullish in 33 years, and RSI and LWR disagree on 87% of them because `%R` is inverted, so
"six independent signals" is closer to four. It is recorded as UNDERPOWERED, not as a null it did
not earn.

**Benchmarking against holding SPY (`make benchmark`).** `make benchmark` computes broker-confirmed
paper realized and unrealized PnL minus configured assumed costs, owner-funded capital segregation,
aligned continuous portfolio risk/return (`ACCOUNT_RISK`: return, Sharpe ratio, max drawdown vs SPY),
per-strategy peak-exposure comparisons, and the 60-trading-day `TARGET` verdict. A fresh clone or any
record with fewer than 60 trading days reports `UNKNOWN` (exit `2`) rather than guessing; once
`>= 60` trading days and aligned equity history exist, `TARGET` evaluates `PASS` (exit `0`) or
`FAIL` (exit `1`). Per-strategy peak-exposure comparisons remain labelled diagnostics.

**Not shown: that the LLM helps.** A large share of decisions predate provenance capture and
cannot be attributed to a model at all; `make benchmark` prints that coverage with every share it
reports. Where paired comparison is possible, the model's most common override of the
deterministic rule is to refuse a trade the rule would have taken.

A read-only snapshot of the same numbers is generated as static HTML — `make status-page` writes
`runtime/autopoiesis/report/site/` with an overview, the decision trace (the rule's decision, the
model's override and its reason, the Guardian's refusal), the strategy lifecycle transitions with
their reasons, and an evidence page carrying the signal ledger's verdict counts. It has no order
path and reads no credentials; a value that cannot be computed reads UNKNOWN rather than zero.

The pages are one snapshot: the journal is read once per run and every page is rendered from that
read, so a page cannot be from a different instant than the page next to it. It is read through
`JsonlJournal.history_paths()`, so it sees the archived generations too — before that it read only
the live file and reported **881 cycles where the record holds 2,060**, because 1,179 of them sit
in the rotated generations. The daemon row judges the heartbeat by its age and its pid, not by
the `status` word the file carries, which is a record of what it was rather than what it is.
`PAUSED` is described as a holding pattern the loop reopens, because the daemon returns a paused
strategy to probation on journalled evidence, and the page used to call it terminal.

**Portfolio & Risk** (in `make status-page`) prints configured limits and per-strategy historical
exposure diagnostics, realized PnL and assumed costs. A sum of independent historical peaks does not
measure simultaneous exposure or compliance with the portfolio cap; within the static `status-page`
snapshot alone, agent allocated capital, continuous equity and portfolio drawdown read `UNKNOWN`
(use `make benchmark` for aligned `ACCOUNT_RISK` portfolio equity, drawdown and Sharpe).

**System** prints whether the daemon is running judged by age and pid, the source fingerprint of
the code that wrote the heartbeat, and how much of the record these pages can see — the live
journal's size, the archive's generations and bytes, and the statement that there is no copy
anywhere else. It does not print the state of the systemd units: the generator runs without a
shell and cannot ask systemd, and a page that guessed would be reporting a fact it had not
checked.

**Not accepted as a front end.** There is no test in a browser, no accessibility audit and no
responsive check beyond the stylesheet's media query; the pages are a snapshot, not a deployed
site, and they are not published anywhere.

### The VIX floor, stated as what it measured

The decision context carries a `risk` block whose volatility forecast can be raised — never
lowered — by the index's own implied volatility when the index is more worried than the symbol's
own history. It was fused because that relationship is one-sided on 4 of 4 instruments, and because
a floor can only shrink a position.

Measured against itself on the same bars, cost and window:

| | CAGR | Sharpe | max drawdown | floor engaged |
|---|---|---|---|---|
| SPY, no floor | 8.33 | 0.756 | −36.87 | 0% |
| SPY, VIX floor | 6.71 | 0.714 | **−26.52** | 43% |
| TLT, no floor | 2.93 | 0.314 | −39.85 | 0% |
| TLT, VIX floor | **3.49** | **0.394** | **−30.25** | 36% |

So it does what volatility targeting does: **it trades return for drawdown**, and on SPY that is
1.62 CAGR points for 10.4 points of maximum drawdown with a slightly *worse* Sharpe. It is a risk
measure and it is not an edge. `make research-vix-ab` reproduces the table.

## Quick start

No broker account, model or credentials are needed for any of this. Every command below exits 0
from a fresh clone with none of them.

```bash
git clone https://github.com/liuyime2/autopoiesis.git && cd autopoiesis
python3 -m venv .venv && . .venv/bin/activate
make install                    # pip install -e ".[dev]"
make check                      # ruff + mypy + the test suite
make smoke-offline              # config and CLI end to end, no broker contacted
python examples/minimal_cycle.py  # the Guardian approving one order and refusing another
make verify                     # the full gate: 59 check classes
```

On Debian or Ubuntu, run `sudo apt install python3-venv` first. conda also works: the `make`
targets use an active venv first, then conda, and need neither.

`make release-check` builds the source distribution and the wheel and installs the sdist into a
clean virtualenv, so that path is checked rather than assumed: it was how an sdist missing
`examples/` and `configs/` was found, while `tar tzf` reported a healthy archive and the fifth
command above was not in it.

**From a package rather than from a clone.** `pip install autopoiesis` (the current release is
`0.1.0a1`, a pre-release, so `--pre` is needed) gives the `autopoiesis` console script, the
importable package, `examples/` and `configs/`. It does **not** give the gate, the test suite or
the `make` targets: those are a property of the source tree — they need `src/` on the path and a
`runtime/` directory a package install does not create. The README's quick start is clone-based
for that reason, and CI runs the release check on the packaged path separately.

## Paper trading

1. Create a free [Alpaca](https://alpaca.markets/) **paper** account and an API key.
2. Install [Ollama](https://ollama.com/) and pull a model (default: `gemma4:e4b`; set
   `AUTOPOIESIS_MODEL` to use another). Without a model, the deterministic policy engine decides
   and every decision is labelled `fallback_policy_engine`.
3. Put the credentials in `${XDG_CONFIG_HOME:-$HOME/.config}/autopoiesis/env`, mode 600. They are
   never read from the repository. [`configs/paper.env.example`](configs/paper.env.example)
   lists every variable with its default:

   ```bash
   ALPACA_API_KEY=...
   ALPACA_SECRET_KEY=...
   ALPACA_BASE_URL=https://paper-api.alpaca.markets
   ```

4. Check the connection, then run it:

   ```bash
   make smoke                      # read-only broker connection and snapshot checks
   make install-service            # systemd user units: daemon, Ollama, watchdog, research, report
   make run                        # start the daemon
   make status                     # alive? which strategy? last decision?
   make doctor                     # health of the running system, non-zero on any fault
   ```

On Linux, `loginctl enable-linger $USER` keeps the services running after you log out and
starts them at boot. The daemon trades by itself at the open and drops to maintenance at the
close. The report timer writes `runtime/autopoiesis/reports/<date>.txt` at 16:30 New York time
on weekdays.

## Commands

Every task is a `make` target.

| Command | What it does | Needs a broker |
|---|---|---|
| `make check` | lint + mypy + tests | no |
| `make smoke-offline` | config and CLI end to end with `--skip-broker` | no |
| `make verify` | the gate: 59 check classes; `CLASS=<name>` re-runs one | no¹ |
| `make verify-fast` | deploy-time gate tier (53 of 59 check classes) | no¹ |
| `make record-deployment` | run the full gate and append pass verdict to `docs/evidence/deployments.jsonl` | no¹ |
| `make verify-self-test` | breaks the gate on purpose and checks it fails | no |
| `make smoke` | read-only broker connection and snapshot checks | yes |
| `make fast` | check + smoke + the gate | yes |
| `make install-service` | install the systemd user units | no |
| `make run` / `stop` / `restart` / `status` | control the daemon via systemd | yes |
| `make doctor` | health of the running system | yes |
| `make benchmark` | FIFO accounting, aligned `ACCOUNT_RISK` vs SPY, strategy diagnostics, and 60-day target verdict (`exit 0` PASS / `1` FAIL / `2` UNKNOWN) | journal |
| `make benchmark-llm` | reproducible counterfactual benchmark of the LLM decision engine (`baseline` vs prompt variants) | journal |
| `make daily-report` | one trading day's validation report (`DATE=YYYY-MM-DD`) | journal |
| `make status-page` | a read-only static snapshot: overview, portfolio & risk, decisions, strategies, system, evidence | journal |
| `make pipeline` | validate-data → test → evaluate → reproduce | journal |
| `make reproduce` | record commit, config, versions and metrics for a run | no |
| `make basket-targets` | update forward universe cache and write next-session basket targets | research |
| `make rsi-evolve` | offline daily-bar RSI candidate sweep and E1/E2 screen | no |
| `make research-xsection` | cross-sectional family research (`SPEC=v5|v6|v7 PHASE=...`) | no |

¹ On a deployment the gate also checks the running daemon. On a fresh clone, those checks
report SKIP rather than FAIL.

When the gate is red, read which class failed before concluding the code is wrong. Some
classes judge the running system (for example, "is the model adding value?"). Those can fail
on a trading result, while `make check` speaks only about the repository.

Manual `--once` operation runs the same paper daemon with `max_cycles=1`: the shared
strategy selection, frozen strategy provenance, hybrid decision engine, full Guardian
configuration, startup reconciliation, and market scheduler all apply. It acquires the
daemon's exclusive PID lock, so an active daemon refuses a competing single-cycle writer.
During an open session it can submit a paper order and records its results through the
daemon's journal and heartbeat; it also runs normal daemon maintenance. It is an operational
command, with the daemon's exit status, rather than a read-only preview or a printed cycle
report.

When the broker scheduler reports closed, bounded mode exits without a trading cycle.
A successful closed invocation proves that scheduling prevented trading; it does not
prove a successful model decision, Guardian review of an order, broker submission, fill,
or profitability. `make smoke` is read-only connection/data verification. The shared daemon
builder only constructs the pipeline; construction does not run decisions, reconciliation,
maintenance, or execution, although existing journal reads may acquire file locks.

## Reproducing the results

```bash
make fresh-clone ENVFILE=/dev/null
```

This clones the committed tree into a scratch directory, creates a new venv, removes every
credential and inherited project configuration, prevents reloading operator env files,
and runs nine steps through Make: lint, check, smoke-offline, tests, example, CLI help,
provenance, the gate's self-test and the gate. HOME stays unchanged. The output is committed as
[`docs/evidence/fresh-clone.log`](docs/evidence/fresh-clone.log), and the gate checks that log
against the script and the commit it names. CI also runs lint, types, tests,
offline smoke, the self-test and the gate; it does not run the nested clone harness.

Figures about trading, by contrast, come from a running paper account and change as it
trades, so they are not written into these documents. Reproduce them on your own record with
`make benchmark`, `make doctor` and `make daily-report`. The strategy search's full trial
ledger — 59 walk-forward trials on real bars, none of which passed — is in
[`docs/evidence/`](docs/evidence/README.md).

## Safety

Read once from the environment by `config.py` and enforced by `guardian.py` on the single path
that can submit an order:

| Limit | Env var | Default |
|---|---|---|
| max position value | `AUTOPOIESIS_MAX_POSITION_VALUE` | $5,000 |
| max total exposure | `AUTOPOIESIS_MAX_TOTAL_EXPOSURE` | 4× position value |
| max daily loss | `AUTOPOIESIS_MAX_DAILY_LOSS` | $500 |
| max trades per day | `AUTOPOIESIS_MAX_TRADES_PER_DAY` | 10 |
| min confidence | `AUTOPOIESIS_MIN_CONFIDENCE` | 0.5 |
| short selling | `AUTOPOIESIS_SHORTS` | `off` |
| manage the whole account | `AUTOPOIESIS_MANAGE_ACCOUNT` | `false` |
| universe | `AUTOPOIESIS_UNIVERSE` | `allowlist`; `account` adds every held symbol; `tradable` adds any active US stock on a major exchange priced at least `AUTOPOIESIS_MIN_PRICE` ($5) |
| extra symbols looked at per round | `AUTOPOIESIS_ATTENTION_SLOTS` | 0 (the broker's most-active liquid names, filtered) |
| core volatility-targeted sleeve (symbol, pool ≤ $20,000, target vol %) | `AUTOPOIESIS_SLEEVE_SYMBOL`, `AUTOPOIESIS_SLEEVE_POOL`, `AUTOPOIESIS_SLEEVE_TARGET_VOL` | off (see `sleeve.py`; the account holder's one exception to the screen rule) |
| forward basket (pool ≤ $30,000; weekly targets from `make basket-targets`) | `AUTOPOIESIS_BASKET_POOL`, `AUTOPOIESIS_BASKET_TARGETS_DIR`, `AUTOPOIESIS_BASKET_STRATEGY` (`v6-mom-top10` \| `v7-multifactor-top10`) | off (see `basket.py`, [`v6-forward-paper.md`](docs/research/specs/v6-forward-paper.md), [`v7-forward-paper.md`](docs/research/specs/v7-forward-paper.md)) |

- **Paper only.** `config.is_paper_endpoint` is the single definition, and both the CLI and the
  executor go through it.
- **The universe is the account holder's decision.** By default only the allowlist can be
  traded. `AUTOPOIESIS_UNIVERSE=account` adds everything the account holds, and `tradable` adds
  any active US stock on a major exchange priced at least $5 (never a warrant, unit or right).
  Widening changes which symbols pass and nothing else: paper only, market open, a fresh
  snapshot, the position and exposure caps (the exposure cap then measures the whole account),
  daily loss, trades per day and confidence all still apply.
- **At the daily-loss limit the agent may reduce, never add.** Once `daily_loss` (whole-account equity
  against the day's start, so held positions' mark-to-market counts) reaches the limit, BUY and SHORT are
  refused as before, and a SELL or COVER that is within the agent's own holding is let through to every
  other check (market open, fresh snapshot, confidence, trades per day, hold-only). The core sleeve keeps
  the full refusal. It removes a block on exiting; it does not sell anything by itself and does not cap a
  held position's loss.
- **By default the agent only sells what it bought.** A SELL is bounded by the agent's own
  confirmed fills, not by what the account holds. An account holder who wants the agent to
  manage every position sets `AUTOPOIESIS_MANAGE_ACCOUNT=true`, and a SELL is then bounded by the
  account's position. Every other limit still applies. A SHORT is refused while the account holds any long
  in that symbol, and a COVER may only buy back what the agent itself shorted.
- **Limits only get tighter.** Nothing in the code raises a limit. A higher limit is the
  operator's decision, made in the env file.
- **No generated code runs.** The model returns structured decisions and strategy parameters
  checked against a schema, and never shell commands or code.
- **Market-open and staleness checks** cannot be skipped. A stale snapshot is refused.

Report a vulnerability as described in [`SECURITY.md`](SECURITY.md).

## Project layout

```
src/autopoiesis/          the package (import name autopoiesis). 64 modules, 4 external dependencies.
  cli.py                the single entry point
  daemon.py             the trading loop and the maintenance loop
  loop.py               one cycle: snapshot -> decision -> guardian -> execute
  guardian.py           hard risk limits; no bypass
  llm_decision.py       rule-first decisions, the LLM override, market context
  strategy_engine.py    strategy library, selection, lifecycle
  evaluator.py          FIFO ledger and PnL from broker-confirmed fills
  counterfactual.py     scoring each decision against what the market did next
  curriculum.py         the agent proposing new strategies
  journal.py            append-only record; the source of truth
  models.py             shared schema, imported by 33 modules
  research/             walk-forward backtests; production may not import it
tools/                  the gate (verify.py), benchmark, daily report, probes, systemd templates
tests/autopoiesis/       142 test files
examples/               the smallest runnable example, no broker needed
configs/                paper.env.example: every environment variable with its default
docs/                   ARCHITECTURE.md, DEPLOYMENT_RUNBOOK.md, AMPLIFICATION_STANDARD.md, evidence/, research/, acceptance/, site/, superpowers/
autopoiesis                operator script: services, logs, owner history
```

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): how the system is put together.
- [`tools/README.md`](tools/README.md): every tool and what it checks.
- [`CONTRIBUTING.md`](CONTRIBUTING.md): how to propose a change, and the rules a change must keep.
- [`AGENTS.md`](AGENTS.md): the working principles every change follows, human or AI.
- [`docs/site/`](docs/site/index.html): the public site — overview, evidence, architecture,
  safety and how to build it. Generated from `docs/site/figures.json`, which
  `make refresh-figures` produces by running the commands that produced each figure.
- [`CHANGELOG.md`](CHANGELOG.md): what changed, by release.
- The dated record — what was found, measured and retracted, one plan per change — is not part
  of the repository. It is kept outside it, on the operator's machine, because it describes the
  system's argument trail rather than the system. `git log` carries the same history.

## License

[Apache License 2.0](LICENSE). This software makes no claim of profit, and nothing in it is
investment advice. The figures it reports are evidence that the accounting and the loop are
real, not a track record.
