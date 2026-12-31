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

> **Paper trading only. Not investment advice.** Any broker URL that is not Alpaca's paper endpoint
> is refused in code, before a client is built.

## Contents

[What it is](#what-it-is) · [Features](#features) · [How it works](#how-it-works) ·
[Quick start](#quick-start) · [Paper trading](#paper-trading) · [Commands](#commands) ·
[What it has shown](#what-it-has-shown-and-what-it-has-not) · [Safety](#safety) ·
[Project layout](#project-layout) · [Documentation](#documentation) ·
[Contributing](#contributing) · [License](#license)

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
  contribution is measured as a pair on identical inputs. That record is why the paper account now
  runs with the model out of trading (`AUTOPOIESIS_LLM_ADJUDICATION=off`).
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

The journal (`runtime/autopoiesis/journal.jsonl`) is the only source of truth; every other piece of
state is derived from it. Rotated generations are archived beside it, never deleted, but no copy
leaves the machine unless you make one. [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) describes the
execution path, the evolution loop and which module owns which fact.

## Quick start

No broker account, model or credentials are needed for any of this.

```bash
git clone https://github.com/liuyime2/autopoiesis.git && cd autopoiesis
python3 -m venv .venv && . .venv/bin/activate
make install                      # pip install -e ".[dev]"
make smoke-offline                # config and CLI end to end, no broker contacted
python examples/minimal_cycle.py  # the Guardian approving one order and refusing another
make check                        # ruff + mypy + the test suite
make verify                       # the full gate: 59 check classes
```

The suite and the gate are long: `make check` took 35 minutes on the shared server where it was last
measured. While working, run one class at a time with `make verify CLASS=<name>`.

On Debian or Ubuntu, run `sudo apt install python3-venv` first. conda also works: the `make`
targets use an active venv first, then conda, and need neither.

> **Install from this repository, not from PyPI.** The `autopoiesis` package on PyPI is an unrelated
> project by another author. This one is not published there.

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
   make smoke                      # read-only broker connection and account inventory
   make install-service            # systemd user units: daemon, Ollama, watchdog, research, report
   make run                        # start the daemon
   make status                     # alive? which strategy? last decision?
   make doctor                     # health of the running system, non-zero on any fault
   ```

On Linux, `loginctl enable-linger $USER` keeps the services running after you log out. The daemon
trades by itself at the open and drops to maintenance at the close. A report is written to
`runtime/autopoiesis/reports/<date>.txt` at 16:30 New York time on weekdays.

`autopoiesis --once` runs a single cycle of the same daemon, with the same Guardian and the same
lock. It is not a preview: during an open session it can submit a paper order.

## Commands

Every task is a `make` target; `make help` lists them all.

| Command | What it does | Needs |
|---|---|---|
| `make check` | lint + mypy + tests | nothing |
| `make smoke-offline` | config and CLI end to end with `--skip-broker` | nothing |
| `make verify` | the gate: 59 check classes; `CLASS=<name>` runs one | nothing¹ |
| `make verify-fast` | the deploy-time tier: 53 of the 59 | nothing¹ |
| `make verify-self-test` | breaks the gate on purpose and checks that it fails | nothing |
| `make fresh-clone ENVFILE=/dev/null` | clones the committed tree and runs everything with credentials removed | nothing |
| `make smoke` | read-only broker connection and account inventory | broker |
| `make install-service` | install the systemd user units | — |
| `make run` / `stop` / `restart` / `status` | control the daemon | broker |
| `make doctor` | health of the running system | broker |
| `make benchmark` | paper PnL and risk against SPY; exit `0` PASS, `1` FAIL, `2` UNKNOWN | journal |
| `make benchmark-llm` | replay recorded cycles through a model and compare it with the rule | journal, model |
| `make daily-report` | one trading day's validation report (`DATE=YYYY-MM-DD`) | journal |
| `make status-page` | a read-only static snapshot of decisions, strategies and risk | journal |
| `make research-xsection` | a registered cross-sectional study (`SPEC=v5\|v6\|v7 PHASE=...`) | cached bars |
| `make basket-evolve` / `rsi-evolve` | search for strategies on cached daily bars | cached bars |

¹ On a deployment the gate also checks the running daemon, so it can fail on a trading result as
well as on the code. On a fresh clone those checks report SKIP. Read which class failed before
concluding that the code is wrong.

## What it has shown, and what it has not

Live figures move while the agent trades, so they are not written here. Run `make benchmark`, or see
the dated snapshot on the [public site](https://liuyime2.github.io/autopoiesis/). The studies behind
this section, failures included, are indexed in [`docs/evidence/`](docs/evidence/README.md).

**Shown: the accounting and the loop are real.** Broker-confirmed fills, a FIFO lot ledger attributed
to the strategy that opened each lot, and one order path through the Guardian, reproducible on a
clean clone ([log](docs/evidence/fresh-clone.log)).

**Shown: volatility is forecastable.** On real bars an EWMA of daily returns cuts the error of a
long-run average by 47% out of sample. That is a statement about risk, not direction: it can size a
position and cannot say which way to go. Used as a floor from the VIX (`make research-vix-ab`), it
trades return for drawdown: on SPY 1.62 points of CAGR for 10.4 points of maximum drawdown, with a
slightly worse Sharpe.

**Not shown: a directional edge.** None of 47 pre-stated price hypotheses and 14 news hypotheses
carried a direction. None of 792 single-symbol rules passed the replay screen. A cross-sectional
momentum portfolio (v6) was opened once on a sealed year and was not proven: −9.65% a year against its
benchmark, with an interval from −85% to +73%.

**Not shown: that the multi-factor basket (v7) works out of sample.** It beats its benchmark on development
data only (+14.7% a year, p = 0.031). On 2017 to 2021, before those years, its alpha was 0.0% a year (95% interval
−16% to +14%), and it pays about 3.2% a year to trade. The basket can hold two index funds instead
(`index-total-market`), which claims the market's return and nothing more.

**Not shown: that the LLM helps.** In the latest 20-case benchmark the default model matched the
rule's result exactly. `make benchmark` prints how many recorded decisions can be attributed to a
model at all, because many predate that record.

## Safety

Limits are read once from the environment by `config.py` and enforced by `guardian.py` on the single
path that can submit an order:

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
| idle cash in T-bill ETFs (`BIL`, `SGOV`; each ≤ $25,000), the cash kept back, and the cap on everything else | `AUTOPOIESIS_BILL_SYMBOLS`, `AUTOPOIESIS_BILL_RESERVE`, `AUTOPOIESIS_MAX_NON_BILL_EXPOSURE` | off (see `bills.py`; while on, a buy larger than the account's cash is refused) |
| core volatility-targeted sleeve (symbol, pool ≤ $20,000, target vol %) | `AUTOPOIESIS_SLEEVE_SYMBOL`, `AUTOPOIESIS_SLEEVE_POOL`, `AUTOPOIESIS_SLEEVE_TARGET_VOL` | off (see `sleeve.py`; the account holder's one exception to the screen rule) |
| forward basket (pool ≤ $30,000; weekly targets from `make basket-targets`) | `AUTOPOIESIS_BASKET_POOL`, `AUTOPOIESIS_BASKET_TARGETS_DIR`, `AUTOPOIESIS_BASKET_STRATEGY` (`v6-mom-top10` \| `v7-multifactor-top10` \| `index-total-market`) | off (see `basket.py`, [`index-total-market.spec`](docs/research/specs/index-total-market.spec), [`v6-forward-paper.md`](docs/research/specs/v6-forward-paper.md), [`v7-forward-paper.md`](docs/research/specs/v7-forward-paper.md)) |

- **Paper only.** `config.is_paper_endpoint` is the single definition, and both the CLI and the
  executor go through it.
- **The universe is the account holder's decision.** Widening `AUTOPOIESIS_UNIVERSE` changes which
  symbols pass and nothing else: every other limit still applies.
- **At the daily-loss limit the agent may reduce, never add.** BUY and SHORT are refused; a SELL or
  COVER within the agent's own holding still goes through every other check. Nothing is sold
  automatically, so this does not cap the loss on a held position.
- **By default the agent only sells what it bought**, bounded by its own confirmed fills.
  `AUTOPOIESIS_MANAGE_ACCOUNT=true` lets it manage every position in the account.
- **Limits only get tighter.** Nothing in the code raises a limit; that is the operator's decision,
  made in the env file.
- **No generated code runs.** The model returns structured decisions and strategy parameters checked
  against a schema, never shell commands or code.
- **Market-open and staleness checks** cannot be skipped.

Report a vulnerability as described in [`SECURITY.md`](SECURITY.md).

## Project layout

```
src/autopoiesis/          the package. 75 modules, 4 external dependencies.
  cli.py                  the single entry point
  daemon.py               the trading loop and the maintenance loop
  loop.py                 one cycle: snapshot -> decision -> guardian -> execute
  guardian.py             hard risk limits; no bypass
  llm_decision.py         rule-first decisions, the LLM override, market context
  strategy_engine.py      strategy library, selection, lifecycle
  evaluator.py            FIFO ledger and PnL from broker-confirmed fills
  counterfactual.py       scoring each decision against what the market did next
  curriculum.py           the agent proposing new strategies
  journal.py              append-only record; the source of truth
  models.py               shared schema, imported by 34 modules
  research/               backtests and studies; production may not import it
tools/                    the gate, benchmark, reports, deployment, systemd templates
tests/autopoiesis/        156 test files
examples/                 the smallest runnable example, no broker needed
configs/                  paper.env.example and the registered experiment specs
docs/                     architecture, runbooks, research specs, evidence, the public site
autopoiesis               operator script: services, logs, owner history
```

## Documentation

| Document | What it covers |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | the execution path, the evolution loop, who owns which state |
| [Tools](tools/README.md) | every tool and systemd unit |
| [Evidence](docs/evidence/README.md) | what was measured, including what failed |
| [System report](docs/research/SYSTEM_REPORT.md) | the parts, what each is shown to do, what may be claimed, and how far the profit goal is |
| [Research contract](docs/research-contract.md) | how a study is registered before it runs |
| [Deployment runbook](docs/DEPLOYMENT_RUNBOOK.md) | installing, verifying and rolling back a build |
| [Order recovery](docs/runbooks/ambiguous-order-recovery.md) | what to do when a submission's outcome is unknown |
| [Amplification standard](docs/AMPLIFICATION_STANDARD.md) | the bar for running with more capital |
| [Changelog](CHANGELOG.md) | what changed, by release |

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for how to propose a change, [`AGENTS.md`](AGENTS.md) for the
working principles every change follows, human or AI, and
[`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md).

## License

[Apache License 2.0](LICENSE). This software makes no claim of profit, and nothing in it is
investment advice.
