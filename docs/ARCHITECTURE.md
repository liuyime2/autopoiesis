# Architecture

## What this system is

A paper-trading agent that decides on its own, every five minutes while the market is
open, and then revises its own strategy library from what followed those decisions.
The unusual part is the second half: the system is permitted to delete its own
strategies. One that cannot demonstrate worth does not stay in the library just
because it is there.

It is not an assistant that suggests trades. An order reaches the broker only through
one path, and the risk gate on that path has no bypass and no way to be talked out of a
refusal.

Live trading is forbidden. `AGENTS.md` §16 holds that until paper behaviour has been
audited and the hard risk controls verified; standing evidence is measured live by
`autopoiesis doctor` (`--doctor`) and `make benchmark` (`docs/evidence/`), not asserted here.

## The canonical execution path

```
cli → daemon → loop → guardian → executor → journal
```

One path, not a family of them. `cli` reads configuration from one place and refuses
anything that is not paper; `daemon` owns the loop and the maintenance pass; `loop`
turns one broker snapshot into one decision; `guardian` decides whether that decision
may leave; `executor` is the only code that talks to the broker; `journal` is the only
code that writes history.

Shadow mode swaps `executor` for one that journals an intent instead of calling the
broker, and changes nothing above it. That is deliberate rather than convenient: a
shadow mode with its own simplified decision path would be grading a different system
from the one that will trade, and could pass while the real path failed. A shadow order
carries `status="SHADOWED"` and `order_id=None`, so it cannot be reconciled to a
broker fill and cannot reach the PnL ledger even by accident.

### One cycle

1. **Observe.** One broker snapshot: price, positions, account, clock. `source: alpaca`.
   Nothing synthesised.
2. **Understand.** The selector picks a strategy and hands the model a context
   carrying the measured facts about the current position - the risk limits and what
   they leave for this symbol, the exposure headroom, the cost basis, how many shares
   can actually be sold. The arithmetic is Guardian's, so the context and the gate
   cannot disagree about whether a buy fits.
3. **Act.** The selected strategy's own rule decides first, and the model is shown that
   decision (`rule_decision`) beside a `market` block of recent returns, volatility and
   regime from the agent's own record. The model may override the rule only by giving an
   `override_reason`; an override without one is discarded and the rule's decision taken.
   A `risk` block says how volatile the symbol is forecast to be over the next month and how
   good that forecast has been on ten years of the symbol's own history; it informs how much to
   risk, never which way to go, and it gives no scaling advice unless the forecast is shown to
   work (`ACTIVE`; otherwise `UNVERIFIED` or `SUSPENDED`).
   Every decision records `rule_action` beside the action taken, so the model's
   contribution is a paired comparison on identical inputs. If the model cannot be reached
   the policy engine decides, labelled `fallback_policy_engine` - recorded, not disguised.
   With `AUTOPOIESIS_LLM_ADJUDICATION=off`, the paper account's setting since 2026-12-28, the
   model is not called at all and a rule may hold or reduce, not buy.
   Actions are BUY, SELL (reduce a long), HOLD, and - behind `AUTOPOIESIS_SHORTS`, off by
   default - SHORT and COVER.
4. **Gate.** Guardian refuses on: per-symbol position value, total exposure (gross), exposure outside
   T-bill ETFs and a buy beyond the account's cash (both only while idle cash is held in T-bills), daily
   loss (a SELL or COVER within the agent's own holding is the one order let through at the limit;
   the core sleeve is not), trades per day, confidence below minimum, a stale snapshot, a symbol outside
   the mandate (the allowlist by default; the account's holdings, or any active US stock on a
   major exchange at a price floor, when the account holder widens `AUTOPOIESIS_UNIVERSE`), a sell
   the agent does not own, or any mode that is not paper. A SHORT is
   refused while the account holds any long in the symbol (Alpaca would sell that long
   first) and is capped like a long; a COVER only up to what the agent itself shorted.
5. **Settle.** The order is submitted or journalled as an intent, and the cycle is
   written to the journal.

## The evolution loop

This is the part that makes it a self-evolving system rather than a trading bot. Every
stage writes journal events, so each step is auditable after the fact and countable
now.

```
decision → counterfactual → calibration → reflection → curriculum
          → admission → offline screen → probation → promotion/retirement
          → knowledge → back into the decision context
```

| Stage | What it produces |
|---|---|
| Counterfactual | Every decision scored against what the market did next: `GOOD_HOLD`, `MISSED_ALPHA`, `GOOD_TRADE`, `FALSE_TRADE`; a refused order is `NOT_EXECUTED`. Paired cycles also carry the rule's verdict and `override_value_pct` |
| Calibration | Whether the model's stated confidence predicts its decisions turning out right |
| Reflection | A window summary plus per-strategy evidence |
| Curriculum | The model proposing a strategy the library lacks |
| Admission | Whether that proposal is admissible at all |
| Offline screen | Whether the candidate's own rule did better than its days alone would have. Each day's up-share comes from the market's moves, and a correct trade counts whether it was filled or graded on the rule's action. A strategy is rejected only when worse than its days by 2.58 standard errors (the wider of per-decision and across-days), and passes only when better by 2.0 across-days standard errors |
| Lifecycle | Promotion, pausing, retirement, each with its reason |
| Signal gate | Whether a hypothesis about what predicts returns is real: selected on the earlier 60% of days, read once on the later 40%, same sign in both, an interval from resampling whole days, and a significance bar that counts every hypothesis the ledger has ever seen (`research/signal_test.py`) |
| Knowledge | What the model is told about its own reliability. Lessons are de-duplicated by content, each is shown on half of cycles, and one with no measured effect after 10 trading days is retired |

`make doctor` prints the live counts for each stage.

**Promotion is evidence-gated and cannot be earned by inaction.** A candidate reaches
`ACTIVE` on broker-verified realised PnL, or on decision quality that clears the
evidence gate. It does not reach it by not crashing: an earlier version promoted on
"acceptable operational metrics", which meant a strategy that existed, never submitted
an order, and therefore had no PnL of any kind was being promoted for having avoided
trouble.

**A pause is not forever, but reopening is bounded.** A PAUSED strategy returns to probation
only after three days, on a day-adjusted PASS, with room in the queue, and only if the rules
would not pause it again at once - one per maintenance pass.

**The system may remove itself.** Retirement reasons recorded on this journal:
`probation produced no exploration evidence`, `behaviourally identical to existing
strategy`, `broker-verified negative realised PnL`.

**Retirement has to select for the right thing, not merely fire.** A strategy is retired
when its failure rate reaches 0.75 and paused when its error rate passes 0.25, where the
failure rate is `(errors + strategy-fault rejections) / cycles`. That makes the *numerator*
a selection criterion, so anything counted there is a reason to die. The loop's guard
against re-submitting an order it has not seen filled was journalled into `record.error`,
which retired and paused the strategies that trade most - a strategy that wants to trade
while its order is pending is precisely one that trades. On this journal the three
FIXED_SIZE strategies holding 14, 12 and 3 informative decisions were all dead, and the
two with no errors at all were the only survivors. Guardian rejections already split
system-caused from strategy-fault for exactly this reason
(`SYSTEM_REJECTION_REASONS`); the error channel now carries only genuine failures. The rule
generalises: **a measurement that can retire a strategy must not also record the risk system
working.**

## Where a measurement has to be able to go

The system's own instruction is that a measurement nothing reads is a log line, not
self-evolution. Three defects during this work were the same shape - a fact was
computed, reported, and never reached anything that could act on it:

- the model's calibration was measured and reported by `doctor` for days while nothing
  consumed it. It now reaches the model through the knowledge library, the channel
  lessons already travelled on.
- the model was expected to divide a position value by a limit to discover it was over
  one. It is now told.
- the per-symbol limit was enforced on the order rather than the position, so it never
  bound anything, and the agent quietly filled its mandate with small orders. The
  variable was named `position_value` while measuring the order.

## Module responsibilities

| Group | Modules |
|---|---|
| Entry and runtime | `cli` `daemon` `config` `health` `scheduler` `atomicio` `versioning` |
| Decision and execution | `loop` `llm_decision` `policy_engine` `guardian` `executor` `shadow` |
| What to look at | `attention` `information` `regime` `risk_judgment` `signal_ledger` |
| Fixed-capital books | `sleeve` (volatility-targeted core) `basket` (forward cross-sectional basket) `bills` (idle cash in T-bill ETFs) |
| Broker data | `broker_client` `data_gateway` `broker_evidence` `fill_reconciler` `order_reconciler` `submission_state` `trade_counter` |
| Record and accounting | `journal` `evaluator` `attribution` `equity_curve` `reflection_memory` `counterfactual` |
| Strategy lifecycle | `strategy_engine` `strategy_admission` `strategy_pause` `offline_validation` `model_registry` `experiment_registry` `lineage` |
| Self-evolution | `curriculum` `knowledge_library` `knowledge_admission` `learning_evidence` `calibration` |
| Shared schema | `models` `coerce` |
| Health reporting | `doctor` |
| Replay | `replay`: the real loop over real bars against a simulated account |
| Research | `research/`: backtests, registered studies, statistics |

`coerce` is the single implementation of reading a typed value out of an untyped
payload. It reports the field name and the offending value when a record is unreadable
instead of raising a bare `invalid literal for int()`.

**Production never imports `research/`.** A component that both searches and trades can grade
itself, so the search runs as a separate systemd unit and the gate class
`production-research-separation` fails the build if production code imports it. What crosses the
boundary is a file: `tools/basket_targets.py` writes targets, `basket.py` reads them.

## State, and which thing owns it

One writer each.

| Fact | Owner | Notes |
|---|---|---|
| What was decided and what happened | `journal` | append-only; rotations read as one history |
| Current config | `config.py` | nothing else reads environment variables |
| Risk limits | `guardian` | the only code that may refuse a trade |
| Strategy library | `strategies/` on disk | admission is the only door in |
| What the model is told it learned | `knowledge_library` | admission-reviewed before use |
| Health | `doctor` | measured, never asserted |

Everything lives under `runtime/autopoiesis/`, which is gitignored and private to its owner.

| Path | Role | Can be regenerated |
| --- | --- | --- |
| `journal.jsonl` | the source of truth, append-only | no |
| `journal-archive/*.jsonl` | generations that left the rotation horizon | no |
| `strategies/*.json` | strategy specs and lifecycle | from the journal and admission |
| `reflection.json` | evaluation snapshot | yes |
| `heartbeat.json` | liveness and the source fingerprint of the running code | yes |
| `curriculum_state.json` | curriculum de-duplication state | yes |
| `risk_baseline.json` | daily-loss baseline | yes |
| `doctor-history.jsonl` | watchdog history | no |
| `research_trials.jsonl`, `signal_trials.jsonl`, `basket_trials.jsonl` | research trial ledgers | no |

### Journal rotation is an archive, not a deletion

A generation that leaves the rotation horizon is moved to `journal-archive/` with `os.replace`,
on the same filesystem, so there is no half-written copy. `JsonlJournal.history_paths()` is the
one place that knows what a generation is: it reads the archive first, oldest first, so every
reader sees the whole sequence. If a rotation cannot write the archive, the append that triggered
it fails; the alternative would be to lose history quietly.

The archive is on this machine only. `make journal-local-backup` and `make journal-drill` make and
test copies on the same host; nothing ships the record elsewhere.

## The broker client

Every Alpaca client goes through `broker_client.create_alpaca_client`. It accepts only the paper
endpoint, requires the audited `alpaca-trade-api==3.2.0`, disables SDK retries, and gives each
request a fresh `urllib3.Timeout(total=7, connect=2, read=5)`. Those are connect and
read-inactivity budgets, not a wall-clock deadline for the process.
