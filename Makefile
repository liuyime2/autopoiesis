# One entry point for every check. `make verify` is the gate the objective asks
# for; the individual targets exist so a single failing class can be re-run while
# working on it.
#
# Nothing here swallows a failure. No `-` prefix, and no piping into something that
# discards the exit status, because a verification command that cannot fail is believed
# rather than run. `make verify-self-test` proves that claim by breaking the gate on
# purpose.
#
# The two exceptions are `smoke-offline`'s `--check-env` and `--doctor` lines, which
# carry `|| true` deliberately and are commented where they appear: both report missing
# credentials and exit non-zero on a machine that has none, which is correct. That
# target checks that the install works, not that a deployment is configured, so it
# requires the report to have been produced rather than clean. Every other target -
# every check that could hide a defect - runs without one.

SHELL := /bin/bash

# One interpreter, discovered rather than assumed - the same resolution `autopoiesis` performs,
# in the same order: an explicit CONDA_BIN, then PATH, then the usual install prefixes.
#
# The first version was a bare `conda run -n llm`, which meant every target below it died with
# "conda: command not found" on any shell where conda was not already on PATH - 19 of 28
# targets, including verify, test, lint and install. The project's own runbook records that
# this environment does not have conda on PATH and tells the reader to export CONDA_BIN,
# which the Makefile never read. Every figure this repository quotes came from a shell where
# the author had activated the environment by hand.
CONDA_ENV ?= llm
CONDA_BIN ?= $(shell command -v conda 2>/dev/null)
ifeq ($(strip $(CONDA_BIN)),)
  CONDA_BIN := $(firstword $(wildcard /opt/conda/bin/conda                                       $(HOME)/miniconda3/bin/conda                                       $(HOME)/miniforge3/bin/conda                                       $(HOME)/anaconda3/bin/conda))
endif

# An active venv wins over conda: someone who created a venv and ran `make install` in it
# has said which interpreter they mean, and `conda run -n llm` would silently ignore it - or
# fail outright on a machine that has conda but no `llm` env.
ifneq ($(strip $(VIRTUAL_ENV)),)
  CONDA_BIN :=
endif

# When conda is unavailable entirely, fall back to the active environment's python rather than
# failing every target. A clone on a machine with no conda at all can then still run the gate,
# which is what docs/evidence/run-fresh-clone.sh relies on.
ifeq ($(strip $(CONDA_BIN)),)
  CONDA_RUN :=
  RUN_HINT := (a venv is active or conda is absent; using the active environment's python)
else
  CONDA_RUN := $(CONDA_BIN) run -n $(CONDA_ENV) --no-capture-output
  RUN_HINT :=
endif

PY := PYTHONPATH=src $(CONDA_RUN) python

# The credentials file, resolved the same way `autopoiesis` resolves it. It used to be
# `$(XDG_CONFIG_HOME)/autopoiesis/env`, which becomes `/autopoiesis/env` when XDG_CONFIG_HOME is
# unset - the state CI and the runbook are in - so `make` silently proceeded with no
# credentials and no warning, while `autopoiesis` looked in the right place. Two entry points
# disagreeing about the configuration is exactly what this refactor set out to remove.
#
# One path and one spelling. The name is stated on its own line below because the
# `one-credentials-path` check requires an instruction that names the file on the same line as a
# shell verb - and an `ENVFILE ?= ...` continuation that carries the path inside a `wildcard` has
# no verb on that line at all. Collapsing it to satisfy a word count would have been the wrong
# fix; naming the path where the check and a reader both find it is the right one.
# `=` rather than shell `${...}`: `make` expands `$(...)` itself and leaves a literal `${...}`
# alone, so the earlier `?= ${XDG_CONFIG_HOME:-$HOME/.config}/autopoiesis/env` resolved to
# `/autopoiesis/env` in every recipe and `make` silently proceeded with no credentials at all -
# which is the exact failure the line above this one records. Verified by printing the expanded
# variable, not by the gate going green.
AUTOPOIESIS_ENV_FILE ?= $(if $(XDG_CONFIG_HOME),$(XDG_CONFIG_HOME),$(HOME)/.config)/autopoiesis/env
ENVFILE ?= $(AUTOPOIESIS_ENV_FILE)

# Credentials live outside the repo. Every target that touches the broker or the
# model loads them from there; nothing reads a checked-in secret.
ifneq (,$(wildcard $(ENVFILE)))
include $(ENVFILE)
export
endif

.DEFAULT_GOAL := help
.PHONY: help setup install check lint lint-files type test test-provenance-host smoke smoke-offline fast fast-no-broker daily-report benchmark benchmark-llm broker-latency-sample \
        verify verify-fast verify-self-test record-deployment doctor audit integrity classes classes-list \
        install-service run stop restart status validate-data evaluate pipeline reproduce clean clean-pyc \
        site refresh-figures benchmark-json dist release-check fresh-clone example-cycle cli-help \
        attest-archive-baseline fetch-replay-bars research-search research-run basket-evolve \
        journal-backup journal-local-backup journal-restore journal-drill journal-prune \
        research-register research-verify research-check-tape research-xsection basket-targets v8-shadow signal-breadth alpha-loop rehearse rehearse-short rehearse-day rehearse-capture rounds round rounds-show rounds-funds backtest rsi-evolve

help:
	@echo "Interpreter: $(if $(strip $(CONDA_RUN)),$(CONDA_BIN) run -n $(CONDA_ENV),$$(command -v python3) - active environment)$(RUN_HINT)"
	@echo "Config:      $(ENVFILE)$(if $(wildcard $(ENVFILE)), [present],[absent - broker checks will skip])"
	@echo ""
	@echo "Setup:"
	@echo "  make setup           create the '$(CONDA_ENV)' environment and install into it"
	@echo "  make install         install this package and its dev dependencies"
	@echo ""
	@echo "Verify:"
	@echo "make verify           run every check class; non-zero on any failure"
	@echo "make verify-self-test prove the gate can fail, then exit"
	@echo "make test             unit and integration tests only"
	@echo "make classes          list the check classes and their test files"
	@echo "make lint             ruff over src/ tools/ tests/ examples/"
	@echo "make lint-files FILES=...  run ruff on selected files for fast failure isolation"
	@echo "make type             mypy over src/autopoiesis; non-zero on any finding"
	@echo "make check            lint + type + test (no broker, no credentials)"
	@echo "make test             unit and integration tests only"
	@echo "make smoke            read-only broker whole-account and asset inventory"
	@echo "make broker-latency-sample COUNT=20 read-only clock/account operation latency against paper"
	@echo "make smoke-offline    the widest check needing no broker and no credentials"
	@echo "make fast             lint + test + smoke + verify"
	@echo "make fast-no-broker   lint + test + smoke-offline, no credentials needed"
	@echo "make reproduce        write runtime/autopoiesis/reproduce.txt (provenance)"
	@echo "make test-provenance-host  opt-in real journal/ledger/broker-clock provenance checks"
	@echo "make clean            remove caches; clean-pyc removes only bytecode"
	@echo "make integrity        runtime state integrity only"
	@echo "make doctor           health and evidence checks"
	@echo "make attest-archive-baseline  attest existing journal history using explicit operator evidence"
	@echo "make fetch-replay-bars       fetch real paper-account bars (SYMBOL, REPLAY_START, REPLAY_END)"
	@echo "make fetch-universe          fetch active and delisted listed equities' daily bars (UNIVERSE_END; UNIVERSE_EXCLUDE_ETP=1)"
	@echo "make basket-targets          write the forward basket's targets for the next session (AUTOPOIESIS_BASKET_STRATEGY)"
	@echo "make research-xsection       run a registered cross-sectional family (PHASE=dev|power; SPEC=v6 PHASE=dev|look1; SPEC=v7|v8 PHASE=dev)"
	@echo "make signal-breadth          judge a registered signal on every member: PHASE=dev|confirm SPEC=<spec>, or calibrate|summary"
	@echo "make rounds                  small rounds that follow each other until every goal holds; sends no order (also round, rounds-show, rounds-funds)"
	@echo "make rehearse                every bad day against a simulated broker; a deploy asks for its pass (also -short, -day, -capture)"
	@echo "make alpha-loop              the portfolio that learns which signals to trust: PHASE=calibrate|coverage|history SPEC=<spec>"
	@echo "make backtest                fund portfolios and yearly re-tuning: PHASE=fetch|dev|walk|confirm SPEC=<spec>, or summary"
	@echo "make v8-shadow               trading cost of the v7 and v8 target lists; reads names, not returns"
	@echo "make research-run            install, fetch real bars, then run the offline alpha search"
	@echo "make audit            the 15-defect regression audit"
	@echo "make validate-data    parse and check the inputs before anything consumes them"
	@echo "make evaluate         score the current paper record: strategies, PnL, counterfactuals"
	@echo "make pipeline         validate-data -> test -> evaluate -> reproduce (run make install first)"
	@echo "make status-page      a read-only static snapshot of current state"
	@echo "make install-service install the systemd user units"
	@echo "make run|stop|restart the trading daemon"
	@echo "make status           daemon and account status"
	@echo ""
	@echo "Per-class: make verify CLASS=<name>, e.g."
	@echo "  make verify CLASS=pnl-accounting"
	@echo "  make verify CLASS=point-in-time-no-leakage"

verify:
	@$(PY) tools/verify.py $(if $(CLASS),--only $(CLASS),)

# The deploy-time tier. Same gate, minus the classes that read the journalled history and the
# bulk of the test suite - about 23 minutes down to about 2 on 2026-10-18. What it is evidence
# for is narrower, and AGENTS.md 19 states exactly how narrow: it confirms the tree being
# installed, not the tree's behaviour. The full gate still has to be green on the commit being
# deployed, and the deployment record is where that is written down.
verify-fast:
	@$(PY) tools/verify.py --fast

# Run the full gate and write down the verdict it produced, for the build being deployed.
# `deploy-gate-record` fails when the installed fingerprint has no such record, so this is the
# step that turns AGENTS.md 19's first half from a sentence into something a deploy can fail on.
record-deployment:
	@$(PY) tools/record_deployment.py $(if $(NOTE),--note "$(NOTE)",)

attest-archive-baseline:
	@test -n "$$AUTOPOIESIS_OPERATOR_ID" || (echo "AUTOPOIESIS_OPERATOR_ID is required" >&2; exit 2)
	@test -n "$$AUTOPOIESIS_EVIDENCE_REFERENCE" || (echo "AUTOPOIESIS_EVIDENCE_REFERENCE is required" >&2; exit 2)
	@test -n "$$AUTOPOIESIS_ATTESTATION_REASON" || (echo "AUTOPOIESIS_ATTESTATION_REASON is required" >&2; exit 2)
	@$(PY) -m autopoiesis.cli --attest-archive-baseline

# Replay research consumes only real historical bars. Keep fetch and search behind Make so the
# interpreter, configuration, and command order are explicit. Date bounds are required rather
# than inheriting the fetch script's fixed historical defaults.
REPLAY_SYMBOL ?= SPY
REPLAY_START ?=
REPLAY_END ?=
REPLAY_INTERVAL ?= 5Min
REPLAY_ROLLING ?= 0
REPLAY_CACHE ?= runtime/autopoiesis/replay
SPEC ?= $(AUTOPOIESIS_RESEARCH_SPEC)
PREREGISTRY ?= $(if $(AUTOPOIESIS_PREREGISTRY),$(AUTOPOIESIS_PREREGISTRY),runtime/autopoiesis/preregistered)
RESEARCH_TRIALS ?= $(if $(AUTOPOIESIS_RESEARCH_TRIALS),$(AUTOPOIESIS_RESEARCH_TRIALS),runtime/autopoiesis/research_trials.jsonl)

fetch-replay-bars:
	@test -n "$(REPLAY_START)" || (echo "REPLAY_START is required (UTC ISO-8601)" >&2; exit 2)
	@test -n "$(REPLAY_END)" || (echo "REPLAY_END is required (UTC ISO-8601)" >&2; exit 2)
	@$(PY) tools/fetch_replay_bars.py "$(REPLAY_SYMBOL)" "$(REPLAY_START)" "$(REPLAY_END)" "$(REPLAY_INTERVAL)" $(if $(filter 1 true yes,$(REPLAY_ROLLING)),ROLLING,) --cache "$(REPLAY_CACHE)"

# A survivorship-free daily universe (active and delisted listed equities) for cross-sectional
# research. Needs credentials and network; nothing in the trading path or the gate reads it.
# UNIVERSE_EXCLUDE_ETP=1 leaves out exchange-traded products, into universe-1Day-adjall-noetp/
# (families registered after v6 only; v5/v6 refetch without it).
UNIVERSE_END ?=
UNIVERSE_EXCLUDE_ETP ?=
fetch-universe:
	@test -n "$(UNIVERSE_END)" || (echo "UNIVERSE_END=YYYY-MM-DD (last session to include) is required" >&2; exit 2)
	@$(PY) tools/fetch_universe_bars.py --end "$(UNIVERSE_END)" $(if $(filter 1 true yes,$(UNIVERSE_EXCLUDE_ETP)),--exclude-etp,)

research-search:
	@test -n "$(SPEC)" || (echo "SPEC=<registered supported .spec> is required" >&2; exit 2)
	@$(PY) -m autopoiesis.research.driver "$(REPLAY_CACHE)" "$(REPLAY_SYMBOL)" "$(SPEC)" --registry "$(PREREGISTRY)" --trials "$(RESEARCH_TRIALS)"

rsi-evolve:
	@$(PY) tools/rsi_evolve.py --bars-dir "$(REPLAY_CACHE)" --trials "$(RESEARCH_TRIALS)" --calibrate

research-run:
	@test -n "$(SPEC)" || (echo "SPEC=<registered supported .spec> is required" >&2; exit 2)
	@contract_args="$$( $(PY) tools/check_research_tape.py "$(SPEC)" --registry "$(PREREGISTRY)" --fetch-arguments )" || exit $$?; \
	  readarray -t fields <<< "$$contract_args"; \
	  $(MAKE) research-install && \
	  $(MAKE) fetch-replay-bars REPLAY_SYMBOL="$${fields[0]}" REPLAY_START="$${fields[1]}" REPLAY_END="$${fields[2]}" REPLAY_INTERVAL="$${fields[3]}" REPLAY_ROLLING=0 && \
	  $(MAKE) research-search REPLAY_SYMBOL="$${fields[0]}"

# Must stay green. If this ever fails, the gate cannot be trusted and every other
# result from it is meaningless.
# --- status page ----------------------------------------------------------------------------
#
# A read-only static snapshot of the same numbers the CLI computes. It has no order path and
# reads no credentials: a page that could trade would be a second execution path, and the
# Guardian's single-path property is worth more than a button.

status-page:
	@$(PY) tools/status_page.py $(if $(SITE),$(SITE),)
	@echo "wrote runtime/autopoiesis/report/site/index.html (read-only; no order path)"

# --- research -------------------------------------------------------------------------------
#
# The research tree reads real bars, real filings and real headlines, and it needs numpy, pandas
# and yfinance to do it - which the runtime deliberately does not carry (see pyproject's `research`
# extra). So each target says what it installs rather than leaving a contributor to find out by
# hitting ModuleNotFoundError.
#
# Every one of these writes to the signal ledger when SIGNAL_LEDGER is set, so a failed hypothesis
# leaves the same trace as a passing one. That is the whole protocol: a search that only records
# what worked is not a search, it is a highlight reel.

RESEARCH_DIR := docs/evidence/signal-research-2026-10-08
LEDGER ?= runtime/autopoiesis/signal_trials.jsonl

#: Installs only what is missing: the nightly job runs this in the environment the daemon trades from.
research-install:
	@if $(CONDA_RUN) python -c "import numpy, pandas, yfinance" 2>/dev/null; then \
	  echo "the research extra (numpy, pandas, yfinance) is already installed"; \
	else \
	  $(CONDA_RUN) python -m pip install -e ".[research]" && \
	  echo "installed the research extra (numpy, pandas, yfinance); the runtime set is unchanged"; \
	fi

# The three price searches from the 2026-10-08 study, over the cached panel.
research-signals: research-install
	@PYTHONPATH=src SIGNAL_LEDGER=$(LEDGER) $(CONDA_RUN) python $(RESEARCH_DIR)/signal_research.py SPY

research-long: research-install
	@PYTHONPATH=src SIGNAL_LEDGER=$(LEDGER) $(CONDA_RUN) python $(RESEARCH_DIR)/part2/long_history.py \
		runtime/autopoiesis/replay/YAHOO.pkl

# The vol fusion tests, which are what the VIX floor was built on.
research-vix: research-install
	@PYTHONPATH=src SIGNAL_LEDGER=$(LEDGER) $(CONDA_RUN) python $(RESEARCH_DIR)/part2/vix_fusion.py \
		runtime/autopoiesis/replay/YAHOO.pkl
	@PYTHONPATH=src SIGNAL_LEDGER=$(LEDGER) $(CONDA_RUN) python $(RESEARCH_DIR)/part2/vix_shock.py \
		runtime/autopoiesis/replay/YAHOO.pkl

# The six-meridian resonance, which measured 0.27% and is recorded as UNDERPOWERED.
research-six: research-install
	@PYTHONPATH=src SIGNAL_LEDGER=$(LEDGER) $(CONDA_RUN) python $(RESEARCH_DIR)/part2/six_meridians.py \
		runtime/autopoiesis/replay/YAHOO.pkl SPY

# Staged fundamentals (earnings dates, surprises, sector, consensus) from Yahoo Finance.
research-vix-ab: research-install
	@PYTHONPATH=src $(CONDA_RUN) python $(RESEARCH_DIR)/part2/vix_ab.py runtime/autopoiesis/replay/YAHOO.pkl

research-fundamentals: research-install
	@PYTHONPATH=src $(CONDA_RUN) python $(RESEARCH_DIR)/part2/stage_fundamentals.py \
		runtime/autopoiesis/replay/FUNDAMENTALS.json SPY QQQ AAPL MSFT NVDA

research-help:
	@echo "Research targets (each installs the research extra first):"
	@echo "  make research-signals       the 2026-10-08 price searches over the cached panel"
	@echo "  make research-long          the same hypotheses on 28 years of ETFs"
	@echo "  make research-vix           the vol-fusion tests the VIX floor rests on"
	@echo "  make research-six           the six-meridian resonance"
	@echo "  make research-vix-ab        the VIX floor against itself, same basis"
	@echo "  make research-fundamentals  earnings dates, surprises, sector, consensus"

verify-self-test:
	@$(PY) tools/verify.py --self-test

TEST_ARGS ?=
test:
	@$(PY) -m pytest -q $(TEST_ARGS)

# Explicit integration against this host's runtime, including broker clock when configured.
# Ordinary tests use synthetic files and never access these production-host inputs.
test-provenance-host:
	@AUTOPOIESIS_TEST_HOST_PROVENANCE=1 $(PY) -m pytest -q \
		tests/autopoiesis/test_provenance_unified.py -k 'real_record or real_ledger'

doctor:
	@./autopoiesis doctor

# The VIX floor refuses a reading more than four days old, and nothing refreshed the cache
# on a schedule until 2026-10-15 - so the floor was silently disengaged from 2026-10-13
# while the doctor said OK. P6 measured it as a 12.4% forecast-error improvement.
# `--check` is the pre-open gate: it exits non-zero when the reading is stale.
vix-refresh:
	@$(PY) tools/refresh_vix.py

vix-check:
	@$(PY) tools/refresh_vix.py --check

# Cash distributions, so a decision scored across an ex-date is scored against the total
# return rather than a price that fell by the distribution.
dividends-refresh:
	@$(PY) tools/refresh_dividends.py

dividends-check:
	@$(PY) tools/refresh_dividends.py --check

# Take one strategy out of service, audited. STRATEGY_IDS is required; REASON is
# required, because a pause nobody can explain is indistinguishable from a mistake.
# The lifecycle is written to the strategy file and `StrategyLibrary.list()` re-reads
# that directory every cycle, so the running daemon sees this on its next cycle - no
# restart, no deploy, and nothing unreviewed enters the trading path.
STRATEGY_IDS ?=
PAUSE_REASON ?=
PAUSE_ACTOR ?= operator
# Default to the live runtime tree the daemon serves from, overridable so the same
# entry point can be pointed at a copy for rehearsal.
PAUSE_STRATEGY_DIR ?= runtime/autopoiesis/strategies
PAUSE_JOURNAL ?= runtime/autopoiesis/journal.jsonl
pause-strategy:
	@test -n "$(STRATEGY_IDS)" || { echo "PAUSE: set STRATEGY_IDS=<id> [id ...]"; exit 2; }
	@test -n "$(PAUSE_REASON)" || { echo "PAUSE: set PAUSE_REASON='<why>'"; exit 2; }
	@$(PY) -m autopoiesis.strategy_pause $(STRATEGY_IDS) \
		--reason "$(PAUSE_REASON)" --actor "$(PAUSE_ACTOR)" \
		--strategy-dir "$(PAUSE_STRATEGY_DIR)" --journal "$(PAUSE_JOURNAL)"

# Does the system beat SPY buy-and-hold, after costs, inside the stated risk budget?
# The falsifiable target the whole project is measured against. No credentials needed.
benchmark:
	@$(PY) tools/benchmark.py

# Reproducible LLM decision and curriculum benchmark on recorded journal counterfactuals.
LLM_MODELS ?=
LLM_THINK ?= false
LLM_VARIANTS ?= baseline,legacy-vol-clause
LLM_PER_BUCKET ?= 5
LLM_OUT_JSON ?=
LLM_OUT_MD ?=
benchmark-llm:
	@$(PY) tools/benchmark_llm.py \
		$(if $(LLM_MODELS),--models "$(LLM_MODELS)",) \
		--think "$(LLM_THINK)" \
		--variants "$(LLM_VARIANTS)" \
		--per-bucket "$(LLM_PER_BUCKET)" \
		$(if $(LLM_OUT_JSON),--out-json "$(LLM_OUT_JSON)",) \
		$(if $(LLM_OUT_MD),--out-md "$(LLM_OUT_MD)",)

# Read-only request timing against the configured Alpaca paper host. COUNT is the
# number of iterations, capped at 50; each makes one clock and one account operation.
COUNT ?= 20
broker-latency-sample:
	@$(PY) tools/broker_latency_sample.py --count "$(COUNT)"

# One trading day's validation report: did it start at the open, who decided, where the model
# overrode the rule and why, shorts, and the benchmark. Reads only. DATE=YYYY-MM-DD for another day.
daily-report:
	@$(PY) tools/daily_report.py $(if $(DATE),--date $(DATE),)

audit:
	@$(PY) tools/audit_defects.py

integrity:
	@$(PY) tools/check_runtime_integrity.py

# The classes the gate actually runs, which is not CHECK_CLASSES: the bespoke checks are
# appended in verify.py's main() and never appear in that tuple. Printing the tuple
# under-reported the gate, which is the drift the class-count gate exists to catch, reported
# by the command meant to show the count.
#
# `classes` and `classes-list` were byte-identical rules describing different things, and the
# comment above claimed a distinction that no longer existed. One target now, printing the
# full table; the alias remains because both names are in use, and it delegates rather than
# duplicating the command.
classes:
	@$(PY) tools/verify.py --list

classes-list: classes

install-service:
	@./autopoiesis install-service

why:
	@$(PY) tools/why.py $(if $(STRATEGY),STRATEGY=$(STRATEGY),)

run:
	@systemctl --user start autopoiesis.service

stop:
	@systemctl --user stop autopoiesis.service

restart:
	@systemctl --user restart autopoiesis.service

status:
	@./autopoiesis status

clean-pyc:
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
	find . -name '*.pyc' -delete

# ---------------------------------------------------------------------------
# Fast iteration loop.
#
# `make fast` is the loop a developer runs on every edit: static check, unit
# tests, smoke test against the real broker, then the gate. It is ordered by
# increasing cost so a mistake is caught by the cheapest thing that can catch
# it. `make fast-no-broker` is the same minus the broker call, for when the
# market is closed or credentials are absent - it is not a weaker claim about
# the code, only about connectivity.
# ---------------------------------------------------------------------------

lint:
	@$(CONDA_RUN) ruff check src/ tools/ tests/ examples/

lint-files:
	@test -n "$(FILES)" || (echo "FILES is required" >&2; exit 2)
	@$(CONDA_RUN) ruff check $(RUFF_ARGS) $(FILES)

# Type checking, and now part of `make check`.
#
# It used to be `-@$(CONDA_RUN) mypy ...`: the leading `-` swallowed the exit code,
# so mypy reported 95 findings on every run without failing anything. That is the
# worst of both - the debt was visible but nothing stopped it growing, and a
# passing `make type` meant nothing at all. It is now 0 findings and blocking, so a
# regression is caught by the fast loop rather than discovered at review time.
type:
	@$(CONDA_RUN) mypy src/autopoiesis

check: lint type test

# The fresh-clone harness uses the same declared entry points as a contributor.
FRESH_CLONE_DEST ?=
fresh-clone:
	@bash docs/evidence/run-fresh-clone.sh $(if $(FRESH_CLONE_DEST),"$(FRESH_CLONE_DEST)",)

example-cycle:
	@$(PY) examples/minimal_cycle.py

cli-help:
	@$(PY) -m autopoiesis.cli --help

# Smoke: read-only whole-account paper broker and asset inventory, independent of
# stock quotes. Quote/decision readiness is audited by the market-readiness targets.
smoke:
	@$(CONDA_RUN) python tools/alpaca_smoke.py

fast-no-broker: lint test smoke-offline

# Offline smoke: the widest check that runs with no broker and no credentials, so a new
# developer can verify the install before they have a paper account.
#
# `--skip-broker` belongs to `--doctor` and does nothing on `--once`; `_run_once` still
# requires credentials, so the previous version of this target could not have run in a
# fresh environment. Found by cloning and running, not by reading the Makefile.
# Verifies the install, not the deployment. `--check-env` and `--doctor` both report
# missing credentials and exit non-zero on a machine that has none, which is correct -
# so the target checks the report was produced, not that it was clean. What it proves is
# that the package imports, config loads, and the CLI runs end to end without a broker.
smoke-offline:
	@PYTHONPATH=src $(CONDA_RUN) python -c "import autopoiesis, autopoiesis.cli; print('import ok')"
	@PYTHONPATH=src $(CONDA_RUN) python -m autopoiesis.cli --check-env > /dev/null || true
	@PYTHONPATH=src $(CONDA_RUN) python -m autopoiesis.cli --doctor --skip-broker --quiet || true
	@echo "offline smoke ok: package imports, config loads, CLI runs with no broker"

fast: lint test smoke verify

# ---------------------------------------------------------------------------
# Fresh-clone path. These are the only commands a new developer needs.
# ---------------------------------------------------------------------------

setup:
	@echo "Create an environment, then: make install"
	@echo "  python3 -m venv .venv && . .venv/bin/activate && make install"
	@echo "  (or: conda create -n llm python=3.10 -y && conda activate llm && make install)"
	@echo "  export XDG_CONFIG_HOME=\$$HOME/.config"
	@echo "  mkdir -p $$XDG_CONFIG_HOME/autopoiesis"
	@echo "  # put ALPACA_API_KEY / ALPACA_SECRET_KEY / ALPACA_BASE_URL there"
	@echo "Then: make check"

install:
	@$(CONDA_RUN) python -m pip install -e ".[dev]"

# Record what produced a result: commit, dependency versions, config, and the
# journal's own record of what ran. Written to runtime/, which is gitignored,
# because it describes one machine's run rather than the repository.
# Record what produced a result, so any run can be traced back to the code and
# configuration that made it. The objective names the fields explicitly: config, commit
# hash, environment, seed, dataset version, output path and core metrics. Each is read
# from live state rather than typed in, so the record cannot drift from the run.
#
# `seed` and `dataset version` are reported as absent rather than invented. This agent
# makes no stochastic decision of its own - the only randomness in the path is the
# model, whose sampling is temperature-driven and not seeded anywhere in the codebase -
# and its "dataset" is the live broker, whose version is a point in time. Writing
# `seed: none` and `dataset: live broker at <iso>` states the fact; writing a number
# would be a fabrication.
# The pipeline the objective names, in one command. Each stage is independently runnable
# and each is a real check rather than a step that prints "ok": validate-data parses the
# inputs, test runs the suite, evaluate scores what the journal actually records, reproduce
# writes the provenance of this run. Nothing here is a placeholder - before this target,
# `evaluate` existed only as a script the README never mentioned.
pipeline: validate-data test evaluate reproduce

# Validate the inputs before anything consumes them. This agent's dataset is the live
# broker, so there is nothing to download; what can be wrong is the state that stands in
# for it. A clone with no runtime directory has nothing to validate, which is reported as
# such rather than as a failure - otherwise this stage could never pass before the first
# cycle, which is when it is most useful.
validate-data:
	@if [ ! -d runtime/autopoiesis ]; then \
		echo "validate-data: no runtime/autopoiesis; nothing recorded yet (run 'make run' first)"; \
	else \
		$(CONDA_RUN) python tools/check_runtime_integrity.py && \
		echo "validate-data: runtime state parses and is internally consistent"; \
	fi

# Collect the configured target measurement. Account-only history leaves agent
# performance UNKNOWN (exit 2), not a proven pass or failure. A complete JSON
# report must match its process exit, status, comparison_status and satisfied
# fields; a Python exception also exits 1 and must fail this stage. Successful
# collection preserves the verdict and never means the profitability target passed.
EVAL_REPORT := runtime/autopoiesis/evaluate.txt

evaluate:
	@mkdir -p runtime/autopoiesis
	@if [ ! -f runtime/autopoiesis/journal.jsonl ]; then \
		echo "evaluate: no journal yet; run 'make run' for at least one cycle first"; \
	else \
		rc=0; $(PY) -m autopoiesis.cli --verify-profit-target > $(EVAL_REPORT) || rc=$$?; \
		if $(PY) -c 'import json, sys; p = json.load(open(sys.argv[1])); rc = int(sys.argv[2]); expected = {0: ("satisfied", "PASS", True), 1: ("not satisfied", "FAIL", False), 2: ("unproven", "UNKNOWN", False)}; valid = isinstance(p, dict) and rc in expected and p.get("exit_code") == rc and (p.get("status"), p.get("comparison_status")) == expected[rc][:2] and p.get("satisfied") is expected[rc][2]; sys.exit(0 if valid else 1)' $(EVAL_REPORT) $$rc; then \
			cat $(EVAL_REPORT); \
			echo "evaluate: measurement collected; the report contains the target verdict"; \
		else \
			cat $(EVAL_REPORT); \
			echo "evaluate: FAILED (exit $$rc): invalid or inconsistent measurement"; \
			if [ $$rc -ne 0 ]; then exit $$rc; fi; \
			exit 1; \
		fi; \
	fi
reproduce:
	@mkdir -p runtime/autopoiesis
	@umask 077 && $(PY) tools/provenance.py > runtime/autopoiesis/reproduce.txt
	@echo "wrote runtime/autopoiesis/reproduce.txt"
	@sed -n '1,10p' runtime/autopoiesis/reproduce.txt


clean: clean-pyc
	@rm -rf .pytest_cache .ruff_cache .mypy_cache
	@find . -name "*.egg-info" -type d -prune -exec rm -rf {} +

# --- release -------------------------------------------------------------------------------
#
# A release is a claim about what a stranger can do with the published artefacts, so it is
# verified by *installing* them rather than by listing them. `tar tzf` says what is in the sdist;
# it does not say the thing works once it is out of the archive, and an sdist that is missing
# `examples/` is exactly the failure this target was added for - measured as zero example files
# in the 0.1.0 build, while `examples/minimal_cycle.py` is the fifth command in the README's
# quick start.
#
# The wheel is built too, because a package that builds as an sdist and fails as a wheel is a
# package half of whose consumers cannot install.

dist:
	@$(PY) -m pip install -q build
	@rm -rf dist
	@$(PY) -m build --sdist --wheel
	@echo "built:" && ls -1 dist/

# Install the sdist just built into a throwaway virtualenv and run what the README claims an
# installed copy can do. The venv is under runtime/ so `clean` removes it and the repository is
# untouched.
release-check: dist
	@rm -rf runtime/release-check
	@$(PY) -m venv runtime/release-check
	@runtime/release-check/bin/pip install -q dist/*.tar.gz
	@runtime/release-check/bin/python -c "import autopoiesis, autopoiesis.cli" \
		&& echo "import from the installed sdist: ok"
	@# Unpacked rather than globbed: `dist/autopoiesis-*` matches the wheel as well as the sdist,
	@# and a shell glob that expands to two words is a `cd` that fails for a reason unrelated to
	@# what is being checked.
	@rm -rf runtime/release-src && mkdir -p runtime/release-src
	@tar -xzf dist/autopoiesis-*.tar.gz -C runtime/release-src
	@runtime/release-check/bin/python runtime/release-src/autopoiesis-*/examples/minimal_cycle.py > /dev/null \
		&& echo "examples/minimal_cycle.py from the sdist: ok"
	@test -f runtime/release-src/autopoiesis-*/configs/paper.env.example \
		&& echo "configs/paper.env.example from the sdist: ok"
	@test -f runtime/release-src/autopoiesis-*/examples/minimal_cycle.py \
		&& echo "examples/ from the sdist: ok"
	@# A disposable example registration proves installed storage, not a research result.
	@installed_python="$(CURDIR)/runtime/release-check/bin/python"; \
	  workspace="$(CURDIR)/runtime/release-check/workspace"; \
	  spec=( "$(CURDIR)"/runtime/release-src/autopoiesis-*/configs/research.spec.example ); \
	  mkdir -p "$$workspace" && cd "$$workspace" && \
	  env -i AUTOPOIESIS_ENV_FILE="$$workspace/absent.env" XDG_CONFIG_HOME="$$workspace/config" \
	  "$$installed_python" -c 'import os, subprocess, sys, sysconfig; from pathlib import Path; import autopoiesis; from autopoiesis.research import prereg; \
	assert "PYTHONPATH" not in os.environ and "AUTOPOIESIS_PREREGISTRY" not in os.environ; \
	assert not Path(os.environ["AUTOPOIESIS_ENV_FILE"]).exists(); \
	site = Path(sysconfig.get_path("purelib")).resolve(); \
	assert site.is_relative_to(Path(sys.prefix).resolve()); \
	assert all(Path(module.__file__).resolve().is_relative_to(site) for module in (autopoiesis, prereg)); \
	spec = Path(sys.argv[1]); \
	subprocess.run([sys.executable, "-m", "autopoiesis.research.prereg", "register", str(spec)], check=True); \
	subprocess.run([sys.executable, "-m", "autopoiesis.research.prereg", "verify", str(spec)], check=True); \
	registry = Path.cwd() / "runtime/autopoiesis/preregistered"; digest = prereg.spec_hash(spec); \
	assert (registry / (digest + ".spec")).is_file() and (registry / (digest + ".json")).is_file(); \
	print("installed example register/verify in the working-directory registry: ok")' "$${spec[0]}"
	@echo "release-check: the sdist installs and runs what the README claims it runs"


# --- the public site ------------------------------------------------------------------------
#
# The site is a published claim, so the figures are *published*: `make refresh-figures` runs the
# commands on an operator's machine and writes docs/site/figures.json, and `make site` renders
# from that file. Both are committed together.
#
# Why not read runtime state at generation time: the site must build on a fresh clone, where
# `runtime/` does not exist, and reading the live journal would publish one deployment's numbers
# as the project's. The date field in the file is what tells a reader how old a published
# measurement is.

site:
	@$(PY) tools/project_site.py

refresh-figures:
	@$(PY) tools/figures.py
	@$(PY) tools/project_site.py
	@echo "figures published; commit docs/site/figures.json with the pages it produced"

benchmark-json:
	@$(PY) tools/benchmark_json.py


# --- journal snapshot and recovery ------------------------------------------------------------
#
# The journal is the only source of truth, so a copy of it has to be checkable rather than assumed.
# `make journal-drill` snapshots the record to a scratch directory, restores it to a second one,
# and compares them - byte for byte, and then on the figures the ledger produces: closed lots,
# realized and unrealized PnL, the assumed cost. Restore refuses to write to the live runtime
# directory, which is the failure this exists to prevent.
#
# This proves a snapshot can be taken and restored on this host. It does not ship anything
# anywhere: an off-site copy is a deployment decision these targets make possible and do not make.

JOURNAL_RUNTIME ?= runtime/autopoiesis
BACKUP_ROOT ?= runtime/backups

journal-backup:
	@test -n "$(DEST)" || (echo "DEST=<snapshot dir> is required" >&2; exit 2)
	@$(PY) tools/journal_snapshot.py --runtime "$(JOURNAL_RUNTIME)" snapshot "$(DEST)"

journal-local-backup:
	@env -u ALPACA_API_KEY -u ALPACA_SECRET_KEY -u APCA_API_KEY_ID -u APCA_API_SECRET_KEY \
	  -u OPENAI_API_KEY -u ANTHROPIC_API_KEY AUTOPOIESIS_ENV_FILE=/dev/null \
	  $(PY) tools/journal_snapshot.py --runtime "$(JOURNAL_RUNTIME)" backup "$(BACKUP_ROOT)"

journal-restore:
	@test -n "$(SRC)" || (echo "SRC=<snapshot dir> is required" >&2; exit 2)
	@test -n "$(DEST)" || (echo "DEST=<scratch dir> is required" >&2; exit 2)
	@$(PY) tools/journal_snapshot.py --runtime "$(JOURNAL_RUNTIME)" restore "$(SRC)" "$(DEST)"

journal-drill:
	@$(PY) tools/journal_snapshot.py --runtime "$(JOURNAL_RUNTIME)" drill

JOURNAL_BACKUP_KEEP_DAYS ?= 7
JOURNAL_BACKUP_MAX_BYTES ?= 85GB

journal-prune:
	@$(PY) tools/journal_snapshot.py prune "$(BACKUP_ROOT)" \
	  --keep-days "$(JOURNAL_BACKUP_KEEP_DAYS)" \
	  --max-bytes "$(JOURNAL_BACKUP_MAX_BYTES)" \
	  $(if $(EXECUTE),--execute,)


# --- pre-registered research -----------------------------------------------------------------
#
# A hypothesis stated after the data was examined is a description of the data. Registering the spec
# writes a copy named by its own SHA-256 before the run, and `verify` recomputes the hash afterwards,
# so a spec edited to match the result is a different file and the verification says so.
#
# `make research-check-tape` runs the data-quality gate over the tape a run is about to consume: a
# duplicate timestamp (which breaks the fingerprint), a non-chronological series, an unusable price,
# or a bar outside the declared window. Run it after fetching and before searching - a verdict from a
# tape that is not the tape the spec declared is a number with no meaning that looks like one.

research-register:
	@test -n "$(SPEC)" || (echo "SPEC=<path to a .spec file> is required" >&2; exit 2)
	@$(PY) -m autopoiesis.research.prereg register "$(SPEC)" --registry "$(PREREGISTRY)"

research-verify:
	@test -n "$(SPEC)" || (echo "SPEC=<path to a .spec file> is required" >&2; exit 2)
	@$(PY) -m autopoiesis.research.prereg verify "$(SPEC)" --registry "$(PREREGISTRY)"

# The registered v5 cross-sectional family (docs/research/specs/v5-xsection-top500.spec).
# PHASE=holdout runs once; the tool refuses a second open. UNIVERSE_DIR overrides the cache.
#: The forward basket's weekly targets (tools/basket_targets.py); run by basket-targets.timer.
basket-targets:
	@$(PY) tools/basket_targets.py --registry "$(PREREGISTRY)"

#: What v7 and v8 would pay to trade, recomputed from the forward bars (tools/basket_shadow.py).
v8-shadow:
	@$(PY) tools/basket_shadow.py --registry "$(PREREGISTRY)"

#: One registered signal, scored on every member with common risk removed (tools/signal_breadth.py).
#: PHASE=confirm opens once per spec. REPLAY_DIR overrides the bar caches' parent.
signal-breadth:
	@test -n "$(PHASE)" || (echo "PHASE=dev|confirm (with SPEC=<registered .spec>), calibrate or summary is required" >&2; exit 2)
	@$(PY) tools/signal_breadth.py --phase "$(PHASE)" --registry "$(PREREGISTRY)" $(if $(SPEC),--spec "$(SPEC)") $(if $(REPLAY_DIR),--replay "$(REPLAY_DIR)") $(if $(BREADTH_LEDGER),--ledger "$(BREADTH_LEDGER)")

alpha-loop:
	@test -n "$(PHASE)" || (echo "PHASE=calibrate, or coverage|history with SPEC=<registered .spec>, is required" >&2; exit 2)
	@$(PY) tools/alpha_loop.py "$(PHASE)" --registry "$(PREREGISTRY)" $(if $(SPEC),--spec "$(SPEC)") $(if $(REPLAY_DIR),--replay "$(REPLAY_DIR)") $(if $(BREADTH_LEDGER),--ledger "$(BREADTH_LEDGER)")

#: Small rounds that follow each other until every goal of docs/research/goals.json holds (tools/rounds.py). Sends no order, deploys nothing.
rounds:
	@$(PY) tools/rounds.py run --settings "$(ENVFILE)" $(ROUNDS_ARGS)

round:
	@$(PY) tools/rounds.py run --limit 1 --settings "$(ENVFILE)" $(ROUNDS_ARGS)

rounds-show:
	@$(PY) tools/rounds.py show

rounds-funds:
	@set -a; . "$(ENVFILE)"; set +a; $(PY) tools/rounds.py funds $(ROUNDS_ARGS)

#: The real daemon against a simulated broker (tools/rehearse.py). A deploy is refused until `rehearse` has passed
#: on the same code. REHEARSE_ARGS passes options on, for example "--workers 14" or "--market FILE".
rehearse:
	@$(PY) tools/rehearse.py all --settings "$(ENVFILE)" $(REHEARSE_ARGS)

rehearse-short:
	@$(PY) tools/rehearse.py short $(REHEARSE_ARGS)

rehearse-day:
	@$(PY) tools/rehearse.py day --settings "$(ENVFILE)" $(REHEARSE_ARGS)

rehearse-capture:
	@set -a; . "$(ENVFILE)"; set +a; $(PY) tools/rehearse.py capture $(REHEARSE_ARGS)

#: Fund portfolios, yearly re-tuning and one confirmation each (tools/strategy_backtest.py). FUNDS_DIR and
#: ALLOCATION_LEDGER override the price folder and the ledger.
backtest:
	@test -n "$(PHASE)" || (echo "PHASE=fetch|dev|walk|confirm (with SPEC=<registered .spec>) or summary is required" >&2; exit 2)
	@$(PY) tools/strategy_backtest.py --phase "$(PHASE)" --registry "$(PREREGISTRY)" $(if $(SPEC),--spec "$(SPEC)") $(if $(FUNDS_DIR),--data "$(FUNDS_DIR)") $(if $(ALLOCATION_LEDGER),--ledger "$(ALLOCATION_LEDGER)")

#: Evolve and screen cross-sectional BasketGenome challengers on frozen DEV bars.
basket-evolve:
	@$(PY) tools/basket_evolve.py --sweep

research-xsection:
	@test -n "$(PHASE)" || (echo "PHASE=dev|power (v5), dev|look1 (SPEC=v6), or dev (SPEC=v7|v8) is required" >&2; exit 2)
	@$(PY) tools/run_xsection_v5.py --phase "$(PHASE)" --spec docs/research/specs/$(if $(filter v8,$(SPEC)),v8-low-turnover.spec,$(if $(filter v7,$(SPEC)),v7-multifactor-top10.spec,$(if $(filter v6,$(SPEC)),v6-mom-top10.spec,v5-xsection-top500.spec))) --registry "$(PREREGISTRY)" $(if $(UNIVERSE_DIR),--universe "$(UNIVERSE_DIR)")

research-check-tape:
	@test -n "$(SPEC)" || (echo "SPEC=<path to a .spec file> is required" >&2; exit 2)
	@test -n "$(REPLAY_CACHE)" || (echo "REPLAY_CACHE=<bar cache dir> is required" >&2; exit 2)
	@$(PY) tools/check_research_tape.py "$(SPEC)" "$(REPLAY_CACHE)" --symbol "$(REPLAY_SYMBOL)" --registry "$(PREREGISTRY)"

# Read-only observations of the actual paper process. Required source identity is
# deliberately supplied by the operator; it is never inferred into a passing verdict.
EXPECTED_FINGERPRINT ?=
DEPLOYMENT_AFTER ?=
READINESS_OUTPUT ?=
SCHEDULED ?= 0
READINESS_ROOT ?= $(CURDIR)
READINESS_PYTHON ?=
READINESS_ENVFILE ?= $(ENVFILE)
#: Ask the systemd user manager where it reads units from, the way `install-service` does.
#:
#: This was `$(if $(XDG_CONFIG_HOME),$(XDG_CONFIG_HOME),$(HOME)/.config)/systemd/user`,
#: which trusts the *shell's* XDG_CONFIG_HOME. The manager resolves unit paths from its own
#: start-time environment and on this host reports none, so it searches
#: $HOME/.config/systemd/user. Measured 2026-10-13: `make install-readiness-timers` without
#: an explicit `READINESS_UNIT_DIR` wrote four validated unit files to
#: /localscratch/liuyime2/ohome/.config/systemd/user and exited 0, and systemd never read
#: one of them - the installer reported success and the timers were dead files. The unit
#: bytes had to be restored by hand and the install repeated. `tools/systemd_unit_dir.sh`
#: already asks the manager rather than assuming; this now asks it too.
READINESS_UNIT_DIR ?= $(shell tools/systemd_unit_dir.sh 2>/dev/null)
export EXPECTED_FINGERPRINT DEPLOYMENT_AFTER DATE READINESS_OUTPUT SCHEDULED
export READINESS_ROOT READINESS_PYTHON READINESS_ENVFILE READINESS_UNIT_DIR

.PHONY: fetch-universe market-preflight market-open-verify source-fingerprint install-readiness-timers
market-preflight:
	@$(PY) -c 'import os, runpy, sys; assert os.environ["SCHEDULED"] in {"0", "1"}, "SCHEDULED must be 0 or 1"; args = ["--phase", "preopen", "--expected-fingerprint", os.environ["EXPECTED_FINGERPRINT"]]; args += ["--session-date", os.environ["DATE"]] if os.environ.get("DATE") else []; args += ["--output", os.environ["READINESS_OUTPUT"]] if os.environ.get("READINESS_OUTPUT") else []; args += ["--scheduled"] if os.environ["SCHEDULED"] == "1" else []; sys.exit(runpy.run_path("tools/market_readiness.py")["main"](args))'

market-open-verify:
	@$(PY) -c 'import os, runpy, sys; assert os.environ["SCHEDULED"] in {"0", "1"}, "SCHEDULED must be 0 or 1"; args = ["--phase", "open", "--expected-fingerprint", os.environ["EXPECTED_FINGERPRINT"]]; args += ["--after", os.environ["DEPLOYMENT_AFTER"]] if os.environ.get("DEPLOYMENT_AFTER") else []; args += ["--session-date", os.environ["DATE"]] if os.environ.get("DATE") else []; args += ["--output", os.environ["READINESS_OUTPUT"]] if os.environ.get("READINESS_OUTPUT") else []; args += ["--scheduled"] if os.environ["SCHEDULED"] == "1" else []; sys.exit(runpy.run_path("tools/market_readiness.py")["main"](args))'

source-fingerprint:
	@$(PY) -c 'from autopoiesis.daemon import source_fingerprint; print(source_fingerprint())'

# Explicitly requested installation only. Validate every substituted value before
# rendering, verify all four units, then reload and enable the two reporting timers.
install-readiness-timers:
	@test -n "$(READINESS_UNIT_DIR)" || (echo "FATAL: could not determine a systemd user unit directory." >&2; \
	  echo "       Run 'tools/systemd_unit_dir.sh' to see why." >&2; exit 2)
	@$(PY) tools/install_market_readiness.py

# Narrow type verification for operator tools without running a repository gate.
type-files:
	@test -n "$(FILES)" || (echo "FILES is required" >&2; exit 2)
	@$(CONDA_RUN) mypy $(FILES)
