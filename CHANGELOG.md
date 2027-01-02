# Changelog

Notable changes, newest first. The reasoning and the measurements behind each one are in the commit
message.

## Unreleased

### Added

- **`make rounds`**: small rounds that start each other. Each tries one change on the whole chain (real prices and filings, scores, learned weights, targets
  file, the real daemon against a simulated broker) and keeps it only if it helps on worlds not used before and breaks no goal that held.
- [`METHOD.md`](docs/research/METHOD.md) says how this system looks for alpha, and `research/explore.py` lets the rounds do it: a language model writes
  scoring formulas with reasons, chance writes as many, both pass a screen that reads no return, and one counted look compares them.
- `research/formula.py` is the language they are written in. The text is never run: our own interpreter reads it and knows only arithmetic on data that ends the day
  before. The formulas may read 26 accounts of the SEC filings (3 measures before) and what a company is worth.
- Result: three batches were 1.5, -0.3 and 1.2 standard errors ahead of chance where 2 were asked. None is kept, and this direction has stopped by its own rule.
- `tools/fetch_managers.py` reads the SEC's Form 13F data sets, and `rounds.py signal` looks once at one registered signal held by itself, or as often as wanted at synthetic effects.
- `tools/fetch_public.py` reads free sources the system did not have: news (GDELT), lobbying (lda.gov), failed deliveries and late reports (SEC). `rounds.py signal` now judges several
  registered signals with equal weights as one, because one alone of 4% a year is found in 22% of worlds and seven together in 83%.
- A ticker in the SEC's files now goes to the company with the most Form 4 reports on it that year. Until now a file name or a slip could give WFC to a property fund of Wells Fargo or
  AXP to AirXpanders: 1% to 2% of the companies judged, in the accounts and texts of every earlier test too. Those results are not redone.
- The report has a section from first principles: the bar of 4% a year is about ten times what published signals still have, and the next profit report answers far sooner than profit does.
- The synthetic worlds of `make rounds` had half the real noise, so the share of planted effects found was too high (90%, now about 25% at 4% a year; 80% is reached at 6% to 8%).
  With one more change kept it is about 40%, and the loop has stopped. They are made another way, a round stops when its worlds are not like the real portfolio, and `rounds.py signal` refuses a look that the worlds say could not see enough.
- `research/long_only.py` turns the learned portfolio into what the account may hold, at most 60 names bought and none sold short. The basket setting
  `own-alpha` exists for the simulation only: nothing writes live targets for it.
- **`make backtest`** tests portfolios of any fund after cost and against the market, re-tunes on earlier years only, and opens
  each confirmation window once. Thirteen tests: nothing that can be bought passed on its design years.
- `tools/fetch_filings.py` reads company accounts as first filed with the SEC. Three registered signals from them (`f1` to `f3`): none passes.
- `tools/fetch_filing_texts.py` and `tools/fetch_insiders.py` read what companies write and what their managers do with their own
  shares. Two registered signals (`t1`, `t2`): neither passes.
- **`make rehearse`** runs the real daemon against a simulated broker: 29 bad days, the newest real session order by order, the full
  journal on a machine up to 10 times slower, failing outside data, and an install that is taken back. `deploy_release.py`
  refuses code that has not passed it. `deploy_release.py --rollback COMMIT` installs an earlier release again; the documented
  way back was refused by the tool.
- **`make alpha-loop`** tests one portfolio that learns which signals to trust from its own past returns, as a whole and once.
- `tools/own_alpha.py` chooses among all 65 basic signals from its own past, and `tools/text_model.py` learns from the words of filings and
  earnings releases. Five registered tests ([`learned-alpha-2026-12-28`](docs/evidence/learned-alpha-2026-12-28/README.md)): none passes.
- `tools/fetch_releases.py` reads earnings releases from the SEC, and `tools/read_releases.py` has a local language model answer fixed questions about them.
- **`index-total-market`**, a basket setting that holds VTI and ITOT instead of selected stocks. v7 pays about 3.2% a year to
  trade and showed no alpha before its design years. This claims the market's return, not more.
- **Idle cash in T-bill ETFs** (`bills.py`), off by default. It comes with a cap on every other holding and refuses a buy larger than
  the account's cash. The interest is not skill.
- PnL by the strategy that opened each lot, beside the figure booked to the seller, in `doctor` and the daily report.
- **`v8`, a low-turnover version of the basket**, registered for its cost and compared with `v7` by `make v8-shadow`. It is not traded.
- **`make signal-breadth`** judges a registered signal on every member with common risk removed. It finds a
  planted edge of 5% a year 99% of the time, against 8% for the single-symbol search.
- `tools/fetch_universe_history.py` fetches 2016-2021 as it was listed then. The broker's asset list lacks about half of the
  large companies acquired in those years.
- `fetch_universe_bars.py --feed sip` reaches back to 2016; `--adjustment raw` serves the minimum-price rule.
- Beta, alpha and its t-value beside the raw account-against-SPY figures in `make benchmark`.
- **Volatility-targeted core sleeve and forward basket.** Two books with fixed capital beside the
  model-driven one. The basket trades weekly targets from the `v7-multifactor-top10` family and can
  blend in a challenger that clears the `BasketGenome` gate (`make basket-evolve`,
  `make basket-targets`).
- **Registered cross-sectional research**: a survivorship-aware universe, specs hashed before they
  run, a holdout that opens once, and calibration of the verdict rule itself.
- **`make benchmark-llm`** compares local models on recorded decisions without placing an order.
- **Two gate tiers.** `make verify` runs all 59 classes. `make verify-fast` runs 53 and is for
  install time. `AGENTS.md` §19 says what each is evidence for.
- **`make record-deployment`**, and a gate class that fails until the installed build has a recorded
  full-gate pass.
- Gate classes that check the runtime directory is private to its owner and that the installed
  Ollama unit matches its template.
- A feature-request template, and supported versions in `SECURITY.md`.

### Changed
- The daily research timer is no longer started. Its last new result was on 2026-12-04; every run since repeated 11 candidates.
- `AUTOPOIESIS_LLM_ADJUDICATION=off` lets a rule hold or reduce, not buy. The model answered 5,352 trading cycles in December,
  taking 11.5 hours, and acted on 3, each a sale the rule also wanted. The paper account now runs with it off.
- The model runs on the CPU, and the gate refuses a pin to any GPU but 0. It was allowed GPUs 0 to 4 and pinned to 2 and 3.
- `make rsi-evolve` no longer rejects a rule for being weaker out of sample than in sample. The check was not shown
  to stop false passes in 400 no-signal searches, and it rejected real edges. Still 0 of 792 real candidates pass.
- The default model is `gemma4:e4b` with thinking off: 1.84 s median per decision against 40.5 s
  before.
- `HOLD`-only symbols no longer cost a model call.
- Decision and curriculum prompts are bounded, so a book of 50 or more positions fits the context
  window.
- Conditional `RULE` strategies get 39 probation cycles rather than 13, because they trigger on few
  bars.
- The curriculum is told which rule families are full and is steered to neglected symbols.
- The public site shows measured returns and a verdict once 60 trading days are covered, and
  `UNKNOWN` before that.
- **Repository cleanup for open source (2026-12-24).** Dated plans, raw run output, operations logs
  and three unused tools left the tree; they remain in git history at `deeac3f`. The README,
  architecture, evidence index and tools guide were rewritten, and evidence notes written in Chinese
  were translated.

### Fixed
- **Seven faults in the prices and filings research learns from**, found after the first look of the rounds looked too good
  ([`rounds`](docs/evidence/rounds/README.md), round 16). No company that failed from 2021 on was in them, the price rule read adjusted prices, the broker had
  adjusted some days wrongly (Novartis -82%), filings under an earlier ticker were lost or went to another company, the prices of a failed company went on with those of whoever took its ticker, shares given to holders counted as losses, and a few funds and duplicates were in.
- **Four defects found by `make rehearse` before they reached the account**
  ([`rehearsal-2026-12-28`](docs/evidence/rehearsal-2026-12-28/README.md)). Cash was read before the resting orders, so a fill in
  between counted twice. A refused fund order waited for the next day. The rollback in the runbook was refused by the tool.
  One failed read of the exchange clock put the daemon to sleep for 11 minutes as if the market were closed.
- **Four ways one bad order could stop trading**, found by simulating the switch to index funds
  ([`launch-sim-2026-12-27`](docs/evidence/launch-sim-2026-12-27/README.md)). A refused or lost order blocked every later order and
  then the next start. T-bill ETFs filled the room of a fund that missed its day, for good. A buy not yet filled was not
  counted, which left cash at -$5,171 and holdings $3,619 over the limit. The daily order count never started again.
- An order that the broker refused, or has no trace of after 10 minutes, is now settled without an operator.
  The [runbook](docs/runbooks/ambiguous-order-recovery.md) says exactly when.
- Maintenance halted trading for 1.6 to 3.2 hours of each session between 2026-12-18 and 12-24. The screen and the
  evaluator re-read the whole record for every strategy. One pass now takes 24 s instead of about 12 minutes, with
  identical results, and `autopoiesis doctor` finishes inside its 180 s again.
- The watchdog reported "could not restart" after 60 s, although the unit may take 330 s to stop.
- Trial ledgers are created private to their owner.
- The nightly research job no longer reinstalls the package into the environment the daemon runs from.
- `v7` targets subtracted the market on one session of 252, because the target builder passed one membership date. The names now match the registered score.
- The README and the site suggested `pip install autopoiesis`. That name on PyPI belongs to an
  unrelated package. Install from a clone.
- `runtime/` was readable by other local users. Services now run with `UMask=0077`.
- The offline screen paired trades wrongly, and repeated looks inflated both of its error rates.
- Strategies on probation were paused early when a safety screen changed their action, and restarted
  repeatedly within a day.
- The nightly report ignored that 60 trading days had been covered.

## 0.1.0a1 - 2026-10-10

The first published build of the paper-trading agent. `pyproject.toml` version `0.1.0a1`,
tag `v0.1.0a1`, classifier `Development Status :: 3 - Alpha`.

**What this release is.** A research instrument: one execution path
(`cli → daemon → loop → guardian → executor → journal`), an append-only journal as the only
source of truth, broker-verified paper accounting, a deterministic Guardian with hard limits,
and an evolution loop that can retire its own strategies on recorded evidence. Everything below
was produced by running a command on this host, and the command is named so it can be run again.

### Verified on this build

- The gate: `make verify` reports **59 check classes, 0 failed**, over 1859 test executions in 81
  files. `pytest` reports **1183 passed**; `ruff check src/ tools/ tests/ examples/` and
  `mypy src/autopoiesis` are clean.
- The credential-free path claimed by the README quick start. In a fresh clone at this tag, with
  no broker credentials, no `runtime/` and no env file: `make install`, `make check`,
  `make smoke-offline`, `examples/minimal_cycle.py`, `make release-check`, the site generation and
  `make verify` all exit 0.
- The public site is deployed. `docs/site/` is generated from committed figures and published at
  <https://liuyime2.github.io/autopoiesis/> by the `pages` workflow: five pages, all HTTP 200,
  carrying the same numbers the CLI prints and no account data.
- The package installs and runs. `python -m build --sdist --wheel` succeeds; the sdist carries
  the package, `examples/` and `configs/`; installing that sdist in a clean virtualenv imports
  `autopoiesis`, runs `examples/minimal_cycle.py` and exposes the `autopoiesis` console script.
- The journal no longer deletes its own history when a generation reaches the rotation horizon -
  it is moved into `runtime/autopoiesis/journal-archive/` and read back first, and a rotation
  that cannot archive raises instead of unlinking.
- The scheduled research chain runs end to end: `quant-research.service` fetched 24,287 real
  five-minute SPY bars, searched 134,425 bars of that one instrument over 11 candidates and
  recorded every trial with its symbol. The bar fetch had been failing on a mixed cache for a
  full day before this.

### Not verified, and not claimed

- **Profitability.** `make benchmark` reports the agent **+1.81%** on deployed capital after cost
  against SPY **+2.69%** over the same window, over **19 of a targeted 60** trading days. The
  agent is behind, with its denominator printed. Exit code 1, which is the contract: 0 met,
  1 behind, 2 nothing to measure.
- **Any directional edge.** 61 hypotheses about what predicts returns have been through a
  family-wise gate; none carried a direction. The one judgment that holds is volatility, which
  is a statement about risk, not direction.
- **The VIX floor is not a Sharpe improvement.** 4 of 4 instruments significant, and an A/B
  test against itself shows it buys back drawdown with return. It is fused and labelled as that.
- **Live trading.** Not present. `AUTOPOIESIS_MODE=live` is refused by the loader, and the
  Guardian's limits are not weakenable by any configuration value - a non-finite limit is now
  rejected where it is read and where the Guardian is constructed.

### Fixed in this release

- A NaN risk limit silently disabled the Guardian: every comparison against it is False, so a
  10,000-unit buy that a 5,000 limit correctly refused was **approved**. Rejected at both the
  loader and the Guardian's constructor.
- Cost was defined three times, two of them wrong. The round-trip charge was halved a second
  time (0.18 owed against 35.82 charged basis on this record) and the benchmark computed its own
  figure. One definition now, from the evaluator; the reported agent figure fell 0.04 points
  as a result.
- `make daily-report` called `_headline(report)` after the verdict moved to the agent level, so
  the entry point a timer invokes raised `TypeError` while its unit tests stayed green.
- The research merge keyed deduplication on the timestamp alone. Correct with five SPY files,
  wrong with seventeen instruments: 852,937 of 988,704 bars were dropped and the survivors were
  fragments of different assets interleaved. The search is now scoped to one instrument, and the
  instrument is part of a trial's identity.
- The read-only panel read only the live journal generation and reported 881 cycles where the
  record holds 2,060, described `PAUSED` as terminal when the daemon reopens it, and judged the
  daemon by the heartbeat's own status word. It is now one snapshot per run, read across every
  generation, judged by age and pid, with atomic writes and tests.
- An empty strategy library failed the gate on a fresh clone, contradicting the README's own
  claim that no credentials are needed for the quick start.
- `FillReconciler` confirmed a broker order's quantity and price against a pending order without
  checking that the order was the one asked for. A broker answering a `client_order_id` lookup
  with a different order would have that order's fill recorded against this one, and nothing
  downstream could tell: the confirmation is well-formed and only the numbers are somebody else's.
  A reported, different id is now refused; an absent one is not, because refusing on absence would
  turn one wrong fill into none.
- A workflow's `release` job appended at column 0 instead of under `jobs:` is valid YAML, ran
  nowhere, and failed nothing locally. `workflow-jobs-reachable` checks it, and it caught the
  mistake it was written for.
- The operator script was still named `minictrl` after the project renamed to `autopoiesis`.

### Known gaps

- 29 shares an agent order sold beyond the agent's own lots are priced and reported separately;
  their gain is **not** in any total above, and the gap's direction is unknown.
- 1077 of 2060 decisions cannot be attributed to a model or a rule, because they predate
  provenance capture.
- No off-machine copy of the journal exists. The archive keeps the record from being deleted on
  this host; nothing has shipped it anywhere else, and no test claims otherwise.
- The public site asserts the properties an accessible page needs - landmarks, one `h1`,
  `aria-current`, a skip link, a visible focus ring, `prefers-reduced-motion`, both colour
  schemes - but has not been opened in a browser, checked with a screen reader, or measured for
  contrast by a tool. It is published and unaccepted.
- `runtime/` is not published. The site's figures are aggregates over the record; the record
  itself, and any position, is not on the site and not in the repository.

### Added
- `make benchmark`: the falsifiable target - beat SPY buy-and-hold within the risk budget,
  after costs, over a rolling 60-trading-day window. Exit code 0 met / 1 behind / 2 nothing
  to measure. Currently 1 (behind).
- Community files: `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, issue and PR
  templates.

### Changed
- `STATUS.md` and `docs/superpowers/` moved to `docs/history/`. Git history is kept, not
  rewritten.
- `autopoiesis` and `make` run in a plain venv; conda is optional.
- CI runs mypy, matching `make check`.
- The gate has 59 check classes. `fact-docs-current`, which made archived audit documents
  restate live counts, is retired; `screen-direction-neutral` is new.
- The offline screen reads each strategy against what its days alone would have scored,
  rejecting only when it is worse beyond noise.
- `make benchmark` compares each strategy with SPY on the same capital over its own window.

### Fixed
- Orders the Guardian refused were graded as trades; a SELL was credited the round-trip cost
  instead of charged it.
- The daemon read screens back from the journal without `good_trades`, and a maintenance
  pass screened on the ledger as it stood before that pass recorded anything.
- The daemon's heartbeat reported the fingerprint of the code on disk rather than the code it
  had loaded, so the "daemon runs superseded code" check could never fail.
- The RSI kernel review's headline - every SELL scored 0.000 - came from reading the oldest
  counterfactual row per cycle; corrected to 26.5% SELL vs 66.2% BUY.

### Added (2026-10-08, night)
- `AUTOPOIESIS_UNIVERSE` (`allowlist` | `account` | `tradable`), `AUTOPOIESIS_MIN_PRICE`,
  `AUTOPOIESIS_ATTENTION_SLOTS`: the account holder can widen what the Guardian lets through to
  every held symbol, or to any active US stock on a major exchange priced at least $5, with the
  broker's most-active liquid names looked at each round. Default unchanged. The risk baseline now
  records the universe and the price floor, so a widening is flagged until a human re-approves it.

### Added (2026-10-08, evening)
- `risk_judgment`: an EWMA volatility forecast per symbol in the decision context, with its own
  measured quality (rank correlation with the volatility that followed, over up to ten years,
  with its standard error) and an evidence-earned status: ACTIVE only when the pessimistic end
  of that correlation clears 0.10, SUSPENDED only when the optimistic end falls below it,
  UNVERIFIED otherwise. A doctor check (`risk forecast`) reports it.
- `research/signal_test`: the gate every hypothesis about what predicts returns has to pass, with
  a ledger that makes the bar rise with the number of hypotheses tried.
- `docs/evidence/signal-research-2026-10-08/`: why no brain showed judgment - 47 hypotheses on
  real bars (intraday, daily, cross-sectional), the news event study, the volatility result.

### Added (2026-10-08)
- `AUTOPOIESIS_MANAGE_ACCOUNT` (default `false`): the agent may manage every position in the
  account, a SELL then bounded by the account's position instead of the agent's own fills.
- During the session the daemon sleeps only the rest of the interval after a round, so trading
  several symbols does not stretch the interval.
- The market context reads about three days of history per traded symbol.

### Added (2026-10-07, later)
- The strategy's own rule decides first; the model may override it only with a reason, and
  every decision records both (`rule_action`, `override_reason`). doctor reports `llm vs rule`.
- A `market` block in the decision context: regime, trend, volatility, 1h and 1d returns.
- Each lesson is shown on half of cycles; a lesson with no measured effect after 10 trading
  days is retired.
- PAUSED strategies are re-examined on evidence, one per pass, never into immediate re-pause.
- SHORT and COVER, behind `AUTOPOIESIS_SHORTS` (default off) and a Guardian rule with its own
  limits; short lots in the ledger; shorts in the counterfactual and the backtest.
- A `RULE` strategy kind: a constrained, parameter-only DSL the curriculum may propose.
- `autopoiesis owner-history`: prices an agent sale beyond its own lots against the account
  owner's recorded fills, reported as the owner's exit.
- `docs/evidence/research_trials-2026-10-07.jsonl`: every research trial, 0 of 59 passed.

### Fixed (2026-10-07, later)
- `PositionSnapshot` rejected a negative market value, so the first real short would have
  failed every later snapshot.
- An owner-history ingest was read as the latest evidence batch.

- `[project.urls]`, authors, keywords and classifiers in `pyproject.toml`; the README's clone
  command names the repository and shows the CI badge.

## 0.1.0

The paper-trading agent as recovered and refactored: one execution path
(`cli → daemon → loop → guardian → executor → journal`), an append-only journal as the only
source of truth, broker-verified PnL, and an evolution loop that can retire its own
strategies.
