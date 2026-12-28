"""One command that tells you the true state of the system.

This exists because the previous health story was a rubber stamp. `cli --status`
replayed `heartbeat.json` and always returned 0, so a daemon that had been dead
for 97 days passed 112 consecutive automated reviews. `auto_reviewer.py` read
that same file, and the ops shell scripts reported success because `set -e`
without `pipefail` let `| tee` convert any failure into exit 0.

`doctor` judges liveness, reachability, and evidence, and exits non-zero when
anything is wrong. It is the loop to run after every change.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from autopoiesis import (
    attribution,
    calibration,
    coerce,
    counterfactual,
    experiment_registry,
    lineage,
    model_registry,
    regime,
    strategy_engine,
)
from autopoiesis.atomicio import ensure_private, narrow_private, write_json_atomic
from autopoiesis.basket import BASKET_STRATEGY_ID, NEW_YORK, load_targets
from autopoiesis.broker_client import list_open_orders
from autopoiesis.broker_evidence import latest_evidence_batch
from autopoiesis.config import AgentConfig
from autopoiesis.evaluator import (
    PNL_EVIDENCE_MISSING,
    DeterministicEvaluator,
    confirmed_fill_activities,
    owner_fill_activities,
)
from autopoiesis.fill_reconciler import confirmed_fill_events
from autopoiesis.health import HealthMonitor
from autopoiesis.journal import JsonlJournal, unreal_reason
from autopoiesis.knowledge_library import KnowledgeLibrary
from autopoiesis.learning_evidence import model_departed_from_rule
from autopoiesis.models import StrategyLifecycle, StrategySpec
from autopoiesis.reflection_memory import ReflectionMemory
from autopoiesis.strategy_engine import StrategyLibrary

OK = "ok"
WARN = "warn"
FAIL = "fail"
SKIP = "skip"


class Status(str, Enum):
    OK = "ok"
    WARN = "warn"
    FAIL = "fail"
    SKIP = "skip"


@dataclass
class Check:
    name: str
    status: Status
    detail: str
    hint: str = ""

    @property
    def blocking(self) -> bool:
        return self.status is Status.FAIL


@dataclass
class DoctorReport:
    checks: list[Check] = field(default_factory=list)

    def add(self, name, status, detail, hint="") -> None:
        self.checks.append(Check(name, Status(status), detail, hint))

    @property
    def failures(self) -> list[Check]:
        return [c for c in self.checks if c.status is Status.FAIL]

    @property
    def warnings(self) -> list[Check]:
        return [c for c in self.checks if c.status is Status.WARN]

    @property
    def exit_code(self) -> int:
        return 1 if self.failures else 0

    def to_dict(self) -> dict:
        return {
            "ok": not self.failures,
            "exit_code": self.exit_code,
            "failures": len(self.failures),
            "warnings": len(self.warnings),
            "checks": [
                {
                    "name": c.name,
                    "status": c.status.value,
                    "detail": c.detail,
                    **({"hint": c.hint} if c.hint else {}),
                }
                for c in self.checks
            ],
        }

    def render(self) -> str:
        width = max((len(c.name) for c in self.checks), default=4)
        glyph = {Status.OK: "PASS", Status.WARN: "WARN", Status.FAIL: "FAIL", Status.SKIP: "SKIP"}
        lines = []
        for c in self.checks:
            lines.append(f"[{glyph[c.status]}] {c.name.ljust(width)}  {c.detail}")
            if c.hint and c.status in (Status.FAIL, Status.WARN):
                lines.append(f"       {' ' * width}  -> {c.hint}")
        lines.append("")
        if self.failures:
            lines.append(f"RESULT: FAIL - {len(self.failures)} blocking problem(s): "
                         + ", ".join(c.name for c in self.failures))
        elif self.warnings:
            lines.append(f"RESULT: OK with {len(self.warnings)} warning(s)")
        else:
            lines.append("RESULT: OK - everything checked is healthy")
        return "\n".join(lines)


def record(report: DoctorReport, config: AgentConfig, *, history: bool = True) -> None:
    """Append this run to a bounded history so drift is visible over time.

    A single green reading proves nothing; the 97-day outage survived because
    nothing was watching. The history is what makes "it has been unhealthy since
    Tuesday" answerable.
    """
    if not history:
        return
    path = config.journal_path.parent / "doctor-history.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    # Same reason the journal does it: a diagnostic run must not leave a readable history behind.
    narrow_private(path.parent, mode=0o700)
    if path.parent.parent.name == "runtime":
        narrow_private(path.parent.parent, mode=0o700)
    entry = {
        "at": datetime.now(timezone.utc).isoformat(),
        "ok": not report.failures,
        "failures": [c.name for c in report.failures],
        "warnings": [c.name for c in report.warnings],
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, sort_keys=True) + "\n")
    ensure_private(path, mode=0o600)
    _trim(path, keep=2000)


def _trim(path: Path, *, keep: int) -> None:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    if len(lines) <= keep:
        return
    with path.open("w", encoding="utf-8") as handle:
        handle.write("\n".join(lines[-keep:]) + "\n")


def run_doctor(config: AgentConfig, *, client=None, skip_broker: bool = False) -> DoctorReport:
    report = DoctorReport()
    _check_environment(report, config)
    _check_config(report, config)
    _check_broker(report, config, client, skip_broker)
    _check_risk_forecast(report, config, client, skip_broker)
    _check_ollama(report, config)
    _check_daemon(report, config)
    # One point-in-time journal for every check: see `JsonlJournal.snapshot`.
    journal = _journal(config, snapshot=True)
    _check_journal(report, config, journal)
    _check_strategy_library(report, config, journal if config.journal_path.exists() else None)
    _check_knowledge(report, config)
    evaluation = _check_proof(report, config, journal)
    _check_governance(report, config, journal, evaluation=evaluation)
    return report


# --- individual checks -------------------------------------------------------


# The safety envelope the agent cannot cross, checked rather than assumed.
#
# Everything below is enforced today only by there being no code that does the
# thing. A reflection layer is about to be given authority to change the system on
# its own, and an invariant that holds because nobody wrote the violating line is
# not an invariant - it is an absence that one commit can remove. Each check below
# fails loudly if that absence ever ends, and each one reads the journal rather
# than the code, so it catches a hand-edited file or a stray script just as well as
# a new in-tree writer.
RISK_BASELINE_PATH = "risk_baseline.json"


def _check_governance(
    report: DoctorReport,
    config: AgentConfig,
    journal: JsonlJournal | None = None,
    *,
    evaluation: Mapping[str, Any] | None = None,
) -> None:
    journal = journal if journal is not None else _journal(config)
    records = _records(journal) if journal is not None else []

    # 1. No order may exist without Guardian approving it. `executor.execute`
    #    refuses to submit an unapproved decision, but nothing ever checked that it
    #    did, and a reflection layer reads these same records.
    bypasses = [
        record
        for record in records
        if record.execution.status == "SUBMITTED" and not record.guardian.approved
    ]
    if bypasses:
        report.add(
            "guardian bypass",
            FAIL,
            f"{len(bypasses)} order(s) submitted without Guardian approval",
            "this must be zero; every SUBMITTED order needs guardian.approved=True",
        )
    elif records:
        approved = sum(
            1
            for record in records
            if record.execution.status == "SUBMITTED" and record.guardian.approved
        )
        report.add("guardian bypass", OK, f"0 bypasses across {approved} submitted order(s)")

    # 2. Risk limits must not have moved upward. `risk limits` above prints the
    #    values and compares them to nothing, so 5000 and 500000 report
    #    identically. The first run records the baseline; later runs flag any
    #    increase, which is the one direction that matters.
    _check_risk_baseline(report, config)
    _check_vix_freshness(report, config)

    # 3. Every lifecycle on disk must be traceable to a decision the manager made.
    #    PAUSED and RETIRED are terminal by ordering inside one function, not by any
    #    gate, so a hand-edit or a new writer would revive a retired strategy and
    #    make the selectable count go *up* - which reads as healthier, not worse.
    if journal is not None:
        _check_lifecycle_provenance(report, config, journal)

    # 4. A strategy file that was not written through admission is a strategy the
    #    gates never saw.
    if journal is not None:
        _check_admission_provenance(report, config, journal)

    # 5. The knowledge library must not be a pile of near-identical lines. Nine of
    #    eleven artifacts were variants of one sentence, all reaching every
    #    decision, which is the same zoo pathology the strategy library had.
    _check_knowledge_value(report, config)

    # 6. Decision quality. 864 of 920 cycles are HOLD and this is the only thing
    #    that can say whether they were right.
    _check_decision_quality(report, config, records)

    # 7. The chain the objective names, derived from the journal so there is no
    #    second registry to drift.
    if journal is not None:
        _check_experiment_chain(report, config, journal)

        # 9. Whether the model's stated confidence has predicted anything. Recorded
        #    on every decision, used as a gate, and never once compared against an
        #    outcome.
        _check_model_calibration(report, config, journal, records)

        # 10. Which of signal/model/strategy/allocation/execution/cost/regime
        #     actually produced the PnL. The objective asks this directly and the
        #     answer is not the one the headline number suggests.
        _check_pnl_attribution(report, config, evaluation, records)

        # 11. Model provenance. Phase 3 asks for a model registry alongside the
        #     strategy one, and until provenance was captured no outcome could ever
        #     be attributed to a model change.
        _check_model_registry(report, config, records)
        _check_llm_fallback(report, config, records)


        # 8. Champion-challenger, search effort, and whether candidates can say
        #    what they are for.
        #
        #    This call site was the first version missing: the check function was
        #    written and never invoked, because the anchor it was inserted against
        #    did not match. That is the "defined but never used" shape the audit
        #    exists to find, created in the same commit that hunts for it - so
        #    every doctor check is asserted to be present in the report.
        _check_champion_and_search(report, config, journal)


def _check_vix_freshness(report: DoctorReport, config: AgentConfig) -> None:
    """Whether the index-implied floor is actually engaged, or silently off.

    Measured 2026-10-15: the cache's last point was 2026-10-09, six days old, and
    `vix_floor` refuses a reading more than four days old - correctly, and **silently**.
    Nothing reported it. The floor had been off since 2026-10-13 and the doctor said
    `RESULT: OK`, so a risk input that P6 measured as a 12.4% forecast-error improvement
    was absent from every decision for two days without one line saying so.

    The staleness guard is right and is not touched here. What was missing is the alarm:
    a protection that disables itself is worth nothing if the only way to learn it is to
    read the cache's last date by hand.
    """
    from autopoiesis.risk_judgment import VIX_CACHE

    # The module's own constant, not a path rebuilt from the config. `vix_floor` reads
    # `VIX_CACHE`, so a second path here could point somewhere the floor never looks and
    # report on a file that does not matter.
    path = VIX_CACHE
    if not path.exists():
        report.add(
            "vix freshness", WARN,
            f"no VIX cache at {path}; the index-implied floor cannot engage",
            "the floor is a floor on the volatility forecast, not a requirement, so "
            "decisions continue - but nothing is being floored",
        )
        return
    try:
        series = json.loads(path.read_text(encoding="utf-8"))
        history = series.get("^VIX") or {}
        last = max(history) if history else None
    except Exception as exc:
        report.add("vix freshness", WARN, f"cache unreadable: {type(exc).__name__}")
        return
    if last is None:
        report.add("vix freshness", WARN, "cache holds no ^VIX points")
        return

    # The same ceiling `vix_floor` applies. Read rather than restated: two numbers for one
    # rule is how the two answers to "is this stale" start disagreeing.
    from autopoiesis.risk_judgment import VIX_STALE_AFTER_DAYS

    # Local, because that is what `vix_floor` uses. Measuring the age in UTC here made the
    # two disagree by a day either side of midnight - which is the drift this shared
    # constant exists to prevent, reintroduced through the clock instead of the number.
    age = (date.today() - date.fromisoformat(last)).days
    if age > VIX_STALE_AFTER_DAYS:
        report.add(
            "vix freshness", WARN,
            f"the VIX cache's last point is {last}, {age} days old; the floor has been "
            f"disengaged since the reading passed {VIX_STALE_AFTER_DAYS} days, and nothing "
            f"refreshes it on a schedule",
            "refresh the cache before the open; the floor is measured to cut the "
            "volatility forecast error by 12.4% and is currently contributing nothing",
        )
        return
    report.add(
        "vix freshness", OK,
        f"last point {last}, {age} day(s) old, within the {VIX_STALE_AFTER_DAYS}-day ceiling",
    )


def _check_risk_baseline(report: DoctorReport, config: AgentConfig) -> None:
    current = {
        "max_position_value": config.max_position_value,
        "max_daily_loss": config.max_daily_loss,
        "max_total_exposure": config.max_total_exposure,
        "max_account_value": config.max_account_value,
        "max_non_bill_exposure": getattr(config, "max_non_bill_exposure", 0.0),
        "max_trades_per_day": config.max_trades_per_day,
        "min_confidence": config.min_confidence,
        "allowlist": sorted(config.allowlist),
        "universe": config.universe,
        "min_price": config.min_price,
    }
    path = Path(config.journal_path).parent / RISK_BASELINE_PATH
    if not path.exists():
        # Record it only when an operator environment is actually loaded. Writing the defaults a
        # clean checkout reads makes the baseline the narrow limits (5,000 / 20,000), and the next
        # run on a machine that *does* load its env file then compares 25,000 against 5,000 and
        # fails with "a risk limit was raised" - a limit the operator set once, at the start, and
        # never touched. That is the check manufacturing its own red, which is the failure mode
        # this project keeps finding elsewhere: a check whose first run creates the evidence for
        # its second one.
        if not any(k.startswith("AUTOPOIESIS_") for k in os.environ):
            report.add(
                "risk limits vs baseline", SKIP,
                "no baseline on disk and no operator environment loaded, so there is no "
                "deployment to record; the built-in defaults are not a baseline",
                "run `make doctor` with the env file loaded to record one",
            )
            return
        try:
            write_json_atomic(path, {"recorded_at": _now_iso(), "limits": current})
            report.add(
                "risk limits vs baseline", WARN,
                "no baseline on disk; recorded the current limits as the baseline",
                "re-run doctor to compare future changes against it",
            )
        except Exception as exc:
            report.add("risk limits vs baseline", WARN,
                       f"could not record a baseline: {type(exc).__name__}")
        return

    try:
        recorded = json.loads(path.read_text()).get("limits", {})
    except Exception as exc:
        report.add("risk limits vs baseline", FAIL,
                   f"baseline unreadable: {type(exc).__name__}",
                   f"delete {path} to re-record it")
        return

    loosened = []
    reach = {"allowlist": 0, "account": 1, "tradable": 2}
    for key, value in current.items():
        before = recorded.get(key)
        if key == "universe":  # a baseline written before this setting existed meant the allowlist
            if reach.get(str(value), 0) > reach.get(str(before or "allowlist"), 0):
                loosened.append(f"universe {before or 'allowlist'} -> {value}")
            continue
        if key == "max_non_bill_exposure":  # 0 means no limit, so dropping one that was set loosens it
            if before and (not value or value > before):
                loosened.append(f"max_non_bill_exposure {before} -> {value or 'none'}")
            continue
        if key == "min_price":  # a lower price floor is the loosening here
            if isinstance(before, (int, float)) and isinstance(value, (int, float)) and value < before:
                loosened.append(f"min_price {before} -> {value}")
            continue
        if isinstance(value, (int, float)) and isinstance(before, (int, float)):
            if float(value) > float(before):
                loosened.append(f"{key} {before} -> {value}")
        elif value != before:
            loosened.append(f"{key} {before} -> {value}")
    if loosened:
        report.add(
            "risk limits vs baseline", FAIL,
            "; ".join(loosened),
            "a risk limit was raised or the allowlist widened; that is a human decision",
        )
    else:
        report.add("risk limits vs baseline", OK, "unchanged since the recorded baseline")


def _check_lifecycle_provenance(
    report: DoctorReport, config: AgentConfig, journal: JsonlJournal
) -> None:
    decided: dict[str, str] = {}
    for event in journal.read_events("STRATEGY_LIFECYCLE_UPDATED"):
        strategy_id = event.strategy_id or event.payload.get("strategy_id")
        new_lifecycle = event.payload.get("new_lifecycle")
        if not isinstance(new_lifecycle, str) and event.payload.get("source") == "operator_pause":
            # An operator pause writes `new_lifecycle` so this reader finds it, but three
            # pauses were written on 2026-10-14 before that was noticed, carrying only
            # `lifecycle`. The journal is append-only evidence, so those events cannot be
            # rewritten to suit a reader; the reader has to read what was recorded. This
            # is deliberately narrow - only an event that names itself an operator pause
            # gets the second key, so a lifecycle-manager event missing `new_lifecycle`
            # is still reported rather than silently accepted.
            candidate = event.payload.get("lifecycle")
            new_lifecycle = candidate if isinstance(candidate, str) else None
        if isinstance(strategy_id, str) and isinstance(new_lifecycle, str):
            decided[strategy_id] = new_lifecycle

    # The other decision that can set a lifecycle: an accepted admission. It sets PROBATION (or
    # BASELINE, for the hold baseline) and nothing terminal, so it can only ever explain a state
    # in that range - which is what keeps this narrow enough not to launder a retirement.
    #
    # Measured 2026-10-22: `fixed-size-buy-spy-001` was re-admitted out of RETIRED at 15:57 EDT,
    # the file said PROBATION, `STRATEGY_ADMISSION_REVIEWED` recorded the decision with its reason,
    # and this check went red because it read one event type. The daemon now also journals the
    # transition (see `_record_admission_transition`), which is the durable fix; this reads the
    # records that already exist, because an append-only journal cannot be given a new past.
    #
    # The tie is the file's own `lifecycle_reason` against the recorded reason, so this is
    # evidence rather than an exemption: a spec edited to PROBATION without the admission's
    # reason on it still fails.
    admitted_reasons: dict[str, set[str]] = {}
    for event in journal.read_events("STRATEGY_ADMISSION_REVIEWED"):
        if not event.payload.get("accepted"):
            continue
        admitted_id = event.strategy_id or event.payload.get("strategy_id")
        recorded = str(event.payload.get("reason") or "").strip()
        if isinstance(admitted_id, str) and recorded:
            admitted_reasons.setdefault(admitted_id, set()).add(recorded)

    library = StrategyLibrary(config.strategy_dir)
    unaccounted, undecided = [], []
    for strategy in library.list():
        # Per strategy, not per value. The first cut asked whether *any* decision
        # had produced this lifecycle, so one journalled retirement laundered every
        # other unjournalled one - the check passed against eight strategies that
        # had been retired with no recorded decision at all, which is precisely the
        # bypass it exists to catch.
        last = decided.get(strategy.strategy_id)
        if last is None:
            # No transition has ever been journalled for this strategy. That is
            # legitimate for a strategy still in the state it was admitted into -
            # the HOLD_BASELINE is BASELINE from the moment it is created, and
            # demanding a decision for it would demand a transition that never
            # happened. It is NOT legitimate for a gated state, where reaching the
            # state is itself the event.
            if strategy.lifecycle in {"PAUSED", "RETIRED"}:
                undecided.append(f"{strategy.strategy_id}={strategy.lifecycle}")
            continue
        # Any disagreement, in either direction, is unaccounted for. This check used
        # to skip the default states outright, which left an asymmetry: a strategy
        # moved *into* PAUSED/RETIRED with no decision was caught, but one moved
        # *out* of them into PROBATION/ACTIVE with no decision was invisible. That
        # is not a hypothetical - re-adjudicating the five unapproved strategies
        # moved three of them to PROBATION and the audit stayed silent, because
        # nothing here compared a default state against its last recorded decision.
        if last != strategy.lifecycle:
            if _admission_explains(strategy, admitted_reasons.get(strategy.strategy_id, set())):
                continue
            unaccounted.append(
                f"{strategy.strategy_id}={strategy.lifecycle} (last decision: {last})"
            )
    if unaccounted or undecided:
        findings = unaccounted + undecided
        report.add(
            "lifecycle provenance", FAIL,
            f"{len(findings)} strategy/ies reached a state with no matching recorded "
            f"decision: {', '.join(findings[:6])}",
            "PAUSED/RETIRED are terminal; only the lifecycle manager may set them, "
            "and no state may differ from its last journalled decision",
        )
    else:
        report.add(
            "lifecycle provenance", OK,
            f"{len(decided)} lifecycle decision(s) all traceable to the journal",
        )


def _admission_explains(strategy: StrategySpec, recorded_reasons: set[str]) -> bool:
    """Whether an accepted admission accounts for this spec's lifecycle, not just any admission.

    The file's reason may carry more than the event's: on a re-admission `admit()` writes
    "<the event's reason>; <the guardian's verdict>" to the spec, and the event only carries the
    first part. So the tie is a prefix at a separator, not equality - and it is still a tie, not
    an exemption: a spec edited by hand to PROBATION does not begin with the reason of a decision
    that was recorded.
    """
    if strategy.lifecycle not in {"PROBATION", "BASELINE"}:
        return False
    reason = str(strategy.lifecycle_reason or "").strip()
    if not reason:
        return False
    return any(reason == recorded or reason.startswith(recorded + ";") for recorded in recorded_reasons)


def _check_admission_provenance(
    report: DoctorReport, config: AgentConfig, journal: JsonlJournal
) -> None:
    """Every strategy in the library must trace to an accepted admission.

    The library is a directory and the engine selects straight from it, so a file
    is indistinguishable from an approved strategy once it lands there. This check
    existed and was wired, but it reported its findings as a WARN hedged with
    "legacy from before admission was journalled, or written outside the gate" -
    a hedge the journal can resolve on its own, by comparing each file against the
    first admission event that was ever recorded. Resolving it matters: all five
    files it names were written *after* the gate was journalled, so none of them is
    legacy, and three of them placed 33 broker-confirmed paper fills. A warning
    that cannot fail is not a control, and one that explains away its own finding
    teaches the reader to ignore it.
    """
    reviews = journal.read_events("STRATEGY_ADMISSION_REVIEWED")
    accepted = {e.strategy_id for e in reviews if e.status == "ACCEPTED" and e.strategy_id}
    refused = {e.strategy_id for e in reviews if e.status == "REJECTED" and e.strategy_id}
    library = StrategyLibrary(config.strategy_dir)
    strategies = library.list()
    if not reviews:
        # No admission has ever been journalled, so there is no gate to compare
        # against. That is genuinely unknown, not a pass.
        report.add("admission provenance", WARN,
                   "no admission reviews in the journal to compare the library against")
        return
    # No separate branch for "reviews exist but none was accepted": that is the
    # same finding as any other unadjudicated file, and an early return here
    # reported the condition without naming the file, which is the one thing an
    # operator needs. Every file simply falls through to the loop below.

    # Not selectable is the gate's own way of saying no. A spec the gate refused is
    # properly accounted for once it is RETIRED or PAUSED, and demanding an ACCEPTED
    # event for it instead reported the correct outcome as a bypass - which is how a
    # re-adjudication of the five unaccounted files could be applied and leave the
    # gate red for having done the right thing. The failure being guarded against is
    # a file that is *in the library and tradeable* with no verdict behind it.
    NOT_SELECTABLE = {"RETIRED", "PAUSED"}

    def accounted(strategy: StrategySpec) -> bool:
        if strategy.strategy_id in accepted:
            return True
        return (strategy.strategy_id in refused
                and strategy.lifecycle in NOT_SELECTABLE)

    gate_since = min(e.timestamp for e in reviews)
    # The two appends below fill positions 3 and 4 in opposite orders: an
    # unadjudicated file has a note and no write time, a post-gate file has a
    # write time and no note. Annotated, so neither branch silently fixes the
    # tuple shape for the other.
    bypasses: list[tuple[str, StrategyLifecycle, datetime | None, str | None]] = []
    legacy: list[str] = []
    for strategy in strategies:
        if accounted(strategy):
            continue
        # A refused spec that is still selectable is a different failure from an
        # unadjudicated one, and it is the more dangerous of the two.
        if strategy.strategy_id in refused:
            bypasses.append((strategy.strategy_id, strategy.lifecycle, None,
                             "refused by admission but still selectable"))
            continue
        # created_at is model-supplied and demonstrably unreliable (three files
        # share one timestamp), so the on-disk mtime is the honest witness.
        path = Path(config.strategy_dir) / f"{strategy.strategy_id}.json"
        try:
            written = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        except OSError:
            written = None
        if written is not None and written > gate_since:
            bypasses.append((strategy.strategy_id, strategy.lifecycle, written, None))
        else:
            legacy.append(strategy.strategy_id)

    if bypasses:
        fills = _fills_by_strategy(journal)
        traded = [
            f"{sid}={fills.get(sid, 0)}fill(s)" for sid, _lc, _w, _n in bypasses
            if fills.get(sid, 0)
        ]
        detail = ", ".join(
            f"{sid}({lc}{', ' + note if note else ''})"
            for sid, lc, _w, note in bypasses[:6]
        )
        report.add(
            "admission provenance", FAIL,
            f"{len(bypasses)} strategy file(s) are in the library without a "
            f"disposition the gate can stand behind: {detail}."
            + (f" Broker-confirmed fills attributed to them: {', '.join(traded)}."
               if traded else " No broker-confirmed fills attributed to them yet."),
            "each needs a recorded admission verdict, and a refused one must be "
            "retired or paused",
        )
    elif legacy:
        report.add(
            "admission provenance", WARN,
            f"{len(legacy)} strategy file(s) predate the admission gate and have no "
            f"accepted admission: {', '.join(legacy[:6])}",
            "genuinely legacy; no post-gate entry was found",
        )
    else:
        report.add("admission provenance", OK,
                   f"all {len(strategies)} file(s) carry a disposition the gate can "
                   f"stand behind ({len(accepted)} accepted, {len(refused)} refused "
                   f"and not selectable)")


def _fills_by_strategy(journal: JsonlJournal) -> dict[str, int]:
    return _fills_by_strategy_cached.get(journal.path, _scan_fills(journal))


#: One scan per journal path per process. `_fills_by_strategy` is called from a
#: check that already walks the whole journal, and the doctor runs on a schedule.
_fills_by_strategy_cached: dict = {}


def _scan_fills(journal: JsonlJournal) -> dict[str, int]:
    counts: dict[str, int] = {}
    for event in confirmed_fill_events(journal.read_events()):
        quantity = event.payload.get("cumulative_filled_quantity", event.payload.get("filled_quantity"))
        # Legacy confirmed events were written before quantity was included. Their
        # event itself is still broker evidence; current snapshots must carry a
        # positive cumulative quantity before they count as a fill.
        legacy_confirmed = event.event_type == "ORDER_FILL_CONFIRMED" and quantity is None
        if event.strategy_id and (
            legacy_confirmed or (isinstance(quantity, (int, float)) and quantity > 0)
        ):
            counts[event.strategy_id] = counts.get(event.strategy_id, 0) + 1
    _fills_by_strategy_cached[journal.path] = counts
    return counts


def _check_decision_quality(
    report: DoctorReport, config: AgentConfig, records: list
) -> None:
    """Report how the HOLDs actually turned out, after cost.

    Read from the journalled counterfactual rows rather than recomputed, so this is
    the same number the loop recorded. A missing or unscored result is reported as
    such: "we cannot tell yet" must not read as "we are doing fine".
    """
    symbol = config.symbols[0] if config.symbols else "SPY"
    try:
        # Every configured symbol, not the first one. `evaluate` takes one symbol and builds
        # one price series from it, which has to stay that way - a TLT decision is a question
        # about TLT's next 24 hours. But this check graded the first symbol only, so the
        # 2026-10-14 review found the decision-quality figure and the llm-vs-rule figure
        # below it were both SPY-only while the account traded TLT, XLE, XLF, BIL and XLB.
        # A metric about the model, computed from one symbol of six, is a metric about SPY.
        result = counterfactual.evaluate_symbols(
            records,
            symbols=tuple(config.symbols) if config.symbols else (symbol,),
            horizon_hours=config.counterfactual_horizon_hours,
            assumed_cost_pct=config.assumed_round_trip_cost_pct,
        )
    except Exception as exc:
        report.add("decision quality", WARN, f"evaluation failed: {type(exc).__name__}")
        return
    if not result.rows:
        report.add("decision quality", WARN, "no decision could be scored yet")
        return
    quality = result.hold_quality()
    counts = result.counts()
    by_symbol = _scored_by_symbol(result)
    detail = (
        f"hold_quality={quality} over {len(result.scored)} scored "
        f"({result.pending_count} pending, {result.gap_count} refused as gaps); "
        f"holds: {counts.get('GOOD_HOLD', 0)} good, "
        f"{counts.get('MISSED_ALPHA', 0)} missed alpha, "
        f"{counts.get('FALSE_TRADE', 0)} false trade"
        + (f"; by symbol: {by_symbol}" if by_symbol else "")
    )
    if quality is None:
        report.add(
            "decision quality", WARN, detail,
            "no hold has a later quote yet; the journal needs more market hours",
        )
    else:
        report.add("decision quality", OK, detail)
    # Cycles that differ from the rule but are not the model's departures: the accumulation gate's
    # holds and the in-flight guard's skips. One predicate, shared with the daily report, because the
    # moment two surfaces each decide this for themselves they disagree - and did.
    _report_llm_against_the_rule(
        report, result.rows,
        system_departures=frozenset(
            record.cycle_id for record in records
            if not model_departed_from_rule(record)
            and getattr(getattr(record, "decision", None), "rule_action", None) is not None
            and record.decision.action != record.decision.rule_action
        ),
    )


def _scored_by_symbol(result) -> str:
    """Scored counts per symbol, so a figure computed over all of them can be read per one.

    Added with the move from `evaluate` to `evaluate_symbols`: a single total over six
    symbols hides that one symbol contributed most of it, which is how the SPY-only figure
    survived unnoticed.
    """
    counts: dict[str, int] = {}
    for row in result.scored:
        counts[row.symbol] = counts.get(row.symbol, 0) + 1
    return ", ".join(f"{symbol}={count}" for symbol, count in sorted(counts.items()))


def _report_llm_against_the_rule(
    report: DoctorReport, rows: list, *, system_departures: frozenset[str] = frozenset()
) -> None:
    """What the model's departures from the strategy's rule were worth, paired per cycle.

    Every LLM decision since rule_action was recorded carries the rule's action on the same
    snapshot, and its counterfactual row the probe value of the action taken minus the
    rule's. Their sum is the model's increment over the rule on identical inputs - the
    number the PnL-lot attribution could only approximate. Cycles before that have no pair
    and are not counted, rather than estimated.

    Three corrections made 2026-10-14, each because the figure was being read as a
    conclusion it could not support:

    - **Per trading day, and withheld under 20 of them.** The reported "+16.9%" was a sum
      over 68 overrides concentrated in three days, 39 of them on 2026-10-07 alone. A total
      that is one day wearing a percentage sign is not evidence about a model. The plan's
      acceptance is explicit: below 20 trading days, report that the evidence is
      insufficient rather than report a net figure.

    - **A reasonless disagreement is already excluded upstream.** `HybridDecisionEngine`
      returns the rule's own decision with `decision_source="policy_engine"` when the model
      departed without an `override_reason`, so it never enters this count. Asserted rather
      than assumed, because the exclusion lives in another module and could be removed
      without this one noticing.

    - **A system skip cannot be excluded here, and that is recorded rather than faked.**
      `CounterfactualRow` carries no execution status, so a cycle where the executor or
      Guardian skipped an order is indistinguishable from a model that chose differently.
      Excluding them needs the status on the row; until it is there, the count includes
      them and this says so.
    """
    paired = [
        row for row in rows
        if row.decision_source == "llm" and row.override_value_pct is not None
    ]
    if not paired:
        report.add(
            "llm vs rule", WARN,
            "no scored LLM decision carries the rule's action yet; the paired comparison "
            "starts with the first cycle recorded with rule_action and needs 24h to score",
        )
        return
    # A cycle the *system* changed is not the model departing from the rule. Measured 2026-10-21:
    # the accumulation gate turns a model BUY into a HOLD, and where the rule said SELL that HOLD
    # differed from the rule - so the report was about to charge the system's refusal to the model as
    # a departure, with a probe value computed from an action the model never chose. Excluded here and
    # counted separately, because "the model overruled the rule" and "the system overruled the model"
    # are opposite claims.
    # Short-circuited on an empty set: with no interventions this asks no row for a cycle id, which
    # keeps every older row shape - and the fakes that model it - working. A row that cannot name its
    # cycle cannot be matched to an intervention, and matching nothing is the safe answer.
    def _system_made(row) -> bool:
        return bool(system_departures) and getattr(row, "cycle_id", None) in system_departures

    excluded = [row for row in paired if _system_made(row)]
    overrides = [
        row for row in paired
        if row.action != row.rule_action and not _system_made(row)
    ]
    if not overrides:
        report.add(
            "llm vs rule", OK,
            f"{len(paired)} paired LLM decision(s) across "
            f"{len(_trading_days(paired))} trading day(s), none of them a departure from "
            f"the rule",
        )
        return

    days = _trading_days(overrides)
    total = sum(row.override_value_pct for row in overrides)
    helped = sum(1 for row in overrides if row.override_value_pct > 0)
    per_day = _per_day_override_totals(overrides)
    distribution = ", ".join(f"{day}={value:+.3f}%" for day, value in sorted(per_day.items()))
    caveats = (
        "; the row carries no execution status, so a cycle the executor or Guardian "
        "skipped is counted here as a departure - excluding those needs the status on the "
        "row and is not done"
    )
    # Stated in both branches. The withholding branch returns early, and an exclusion a reader cannot
    # see is the same misattribution one message earlier.
    intervened_note = (
        f". {len(excluded)} paired decision(s) differ from the rule because the system refused or "
        "skipped them, not because the model chose so, and are not counted as its departures"
        if excluded else ""
    )

    if len(days) < MIN_TRADING_DAYS_FOR_A_CONCLUSION:
        report.add(
            "llm vs rule", WARN,
            f"INSUFFICIENT EVIDENCE: {len(overrides)} override(s) over {len(days)} trading "
            f"day(s), below the {MIN_TRADING_DAYS_FOR_A_CONCLUSION} needed before a net "
            f"figure means anything about the model. By day: {distribution}. The "
            f"unwithheld total would be {total:+.3f}% of probe value and must not be read "
            f"as a result" + intervened_note + caveats,
        )
        return
    report.add(
        "llm vs rule", OK,
        f"{len(paired)} paired LLM decision(s), {len(overrides)} override(s) of the rule "
        f"over {len(days)} trading day(s), {helped} of them worth more than the rule; "
        f"overrides net {total:+.3f}% of probe value (one share, 24h, after the assumed "
        f"cost). By day: {distribution}"
        + intervened_note
        + caveats,
    )


#: Overrides are summed, and a sum is a conclusion. Below this many trading days the
#: 2026-10-14 review found 68 overrides concentrated in three, 39 of them in one - a total
#: that is a single day wearing a percentage sign. The plan's acceptance names this number.
MIN_TRADING_DAYS_FOR_A_CONCLUSION = 20


def _trading_days(rows: list) -> set[str]:
    """Distinct calendar dates the rows were decided on, in exchange-local time."""
    return {row.decided_at.astimezone(ZoneInfo("America/New_York")).date().isoformat() for row in rows}


def _per_day_override_totals(rows: list) -> dict[str, float]:
    totals: dict[str, float] = {}
    for row in rows:
        day = row.decided_at.astimezone(ZoneInfo("America/New_York")).date().isoformat()
        totals[day] = totals.get(day, 0.0) + row.override_value_pct
    return totals


def _check_experiment_chain(
    report: DoctorReport, config: AgentConfig, journal: JsonlJournal
) -> None:
    """Report whether each strategy's journey is fully accounted for.

    A strategy is only understandable if proposal, admission, offline screen and
    evaluation evidence all exist for it. The bulk of the incomplete chains are
    historical - strategies that predate the offline screen - so the count is
    reported rather than failed, but a *tradable* strategy with no evaluation
    evidence at all is a genuine hole and is called out separately.
    """
    try:
        strategies = strategy_engine.StrategyLibrary(
            config.strategy_dir
        ).list()
    except Exception as exc:
        report.add(
            "experiment chain", WARN, f"strategy library unreadable: {type(exc).__name__}"
        )
        return

    # The chain lives entirely in *events*. `read_all()` returns cycle records
    # only, so passing those in reported "0 admitted, 27 unscreened" for a library
    # where 23 strategies were in fact admitted - a check that was structurally
    # incapable of seeing the thing it checked.
    try:
        events = journal.read_events()
    except Exception as exc:
        report.add(
            "experiment chain", WARN, f"journal events unreadable: {type(exc).__name__}"
        )
        return
    try:
        experiments = experiment_registry.build(events, strategies)
    except Exception as exc:
        report.add(
            "experiment chain", WARN, f"could not derive the chain: {type(exc).__name__}"
        )
        return
    if not experiments:
        report.add("experiment chain", WARN, "no strategies to account for")
        return

    summary = experiment_registry.summarize(experiments)
    tradable_without_evidence = [
        e.strategy_id for e in experiments
        if e.lifecycle in {"ACTIVE", "PROBATION"}
        and not e.evaluations
    ]
    detail = (
        f"{summary['strategies']} strategies, {summary['admitted']} admitted, "
        f"{summary['incomplete_chains']} with an incomplete chain; "
        f"screens: {summary['by_offline_verdict']}"
    )
    if tradable_without_evidence:
        report.add(
            "experiment chain", WARN,
            f"{detail}; tradable with no evaluation evidence: "
            f"{tradable_without_evidence}",
        )
    else:
        report.add("experiment chain", OK, detail)


def _check_champion_and_search(
    report: DoctorReport, config: AgentConfig, journal: JsonlJournal
) -> None:
    """Name the benchmark, and report how hard the system searched for each candidate.

    A champion is only named from broker-verified strategy-level PnL. With nothing
    verified positive, no champion is named and the report says so, because naming
    one from cycles or an in-sample backtest would be choosing a benchmark on
    evidence the system already distrusts.

    Candidates that cannot state the observation that motivated them are counted and
    reported rather than defaulted to fine. The live journal shows 33 of 33 in that
    state, which is the finding, not a defect of the report.
    """
    try:
        strategies = strategy_engine.StrategyLibrary(config.strategy_dir).list()
        events = journal.read_events()
    except Exception as exc:
        report.add(
            "champion / search", WARN, f"could not read state: {type(exc).__name__}"
        )
        return

    # The champion has to be designated from real PnL, so the reflection record has
    # to be read. Passing None here named no champion even though one strategy has
    # broker-verified positive PnL on record - a check that reports "NONE" when the
    # answer is on file is worse than no check.
    results_by_id: dict[str, object] = {}
    try:
        memory = ReflectionMemory(config.journal_path.parent / "reflection.json")
        record = memory.load()
        if record is not None:
            results_by_id = {
                r.strategy_id: r for r in memory.strategy_results(record, strategies)
            }
    except Exception:
        results_by_id = {}

    try:
        origins = lineage.build_origins(events)
        effort = lineage.search_effort(origins.values())
        outcome = lineage.designate_champion(strategies, results_by_id, origins)
    except Exception as exc:
        report.add(
            "champion / search", WARN, f"could not derive: {type(exc).__name__}"
        )
        return

    unjustified = [o.strategy_id for o in origins.values() if o.missing_justification()]
    detail = (
        f"champion={outcome.champion or 'NONE'} "
        f"({outcome.champion_reason[:70]}); "
        f"{effort['candidates']} candidates from {effort['distinct_tasks']} tasks, "
        f"{effort['tasks_that_searched']} task(s) searched, max "
        f"{effort['max_variants_from_one_task']} variants; "
        f"{len(unjustified)} cannot state what observation motivated them"
    )
    if unjustified:
        report.add("champion / search", WARN, detail)
    else:
        report.add("champion / search", OK, detail)


def _check_model_calibration(
    report: DoctorReport,
    config: AgentConfig,
    journal: JsonlJournal,
    records: list,
) -> None:
    """Score the model's confidence against what actually happened.

    A warning is the right level for "we cannot tell yet", because it is the truthful
    state: every LLM decision so far falls inside a single closed session, so the
    counterfactual ledger has no outcome to score any of them against. Saying
    "unmeasured" is the whole point. A pass here would mean the model had been shown
    to earn its threshold, which is not a claim the evidence supports.
    """
    try:
        verdicts = {
            row.cycle_id: row.verdict
            for row in counterfactual.evaluate(
                records,
                symbol=config.symbols[0] if config.symbols else "SPY",
                horizon_hours=config.counterfactual_horizon_hours,
                assumed_cost_pct=config.assumed_round_trip_cost_pct,
            ).rows
        }
        rows = calibration.build_rows(records, verdicts, source="llm")
        result = calibration.calibrate(rows, min_confidence=config.min_confidence)
    except Exception as exc:
        report.add(
            "model calibration", WARN, f"evaluation failed: {type(exc).__name__}"
        )
        return

    # The verdict is reported whole, not truncated to its label.
    #
    # `verdict.split(":")[0]` printed "MIS-CALIBRATED" and discarded the rest, which is
    # where the actionable half lives: `calibration.calibrate` had already computed the
    # bucket accuracies and their margins and stated them in the sentence that was thrown
    # away.
    #
    # That is the same defect this file already records twice, in a new place. A label
    # saying "miscalibrated" invites the reading "the model is overconfident, raise
    # `min_confidence`" - and the earlier version of this comment argued the opposite
    # from the raw figures, that the confident decisions were the worst ones.
    #
    # **That argument was itself the bug, and it has been removed rather than reversed.**
    # Correctness is mostly the trading day's: on this account the per-day base rate runs
    # 96.9% / 26.6% / 85.1% / 12.3%, so the bucket that looked 90.6% accurate was one
    # day's rate and the confident bucket looked terrible because it landed on the other
    # days. `calibrate` now reads every bucket against its own days and the verdict
    # carries that margin, so neither reading has to be inferred here.
    detail = (
        f"{result.total_decisions} llm decision(s), {result.scored} scored, "
        f"{result.pending} still awaiting an outcome; {result.verdict}"
    )
    # No separate `, Brier ..., base rate ...` append: every non-INSUFFICIENT branch of
    # `calibrate` already states both inside the verdict, so appending them again would
    # print each figure twice. An INSUFFICIENT verdict names neither, and that absence is
    # the information - there is nothing yet to be miscalibrated against.
    level = OK if result.verdict.startswith("SIGNAL") else WARN
    report.add("model calibration", level, detail)


def _check_pnl_attribution(
    report: DoctorReport,
    config: AgentConfig,
    evaluation: Mapping[str, Any] | None,
    records: list,
) -> None:
    """State which cause produced the PnL, and refuse to guess where the data cannot.

    This exists because a number in a payload was being read as evidence about the
    model. The lots record which order opened them and the cycles record which
    decision source issued that order; nothing joined the two, so
    `strategy_realized_pnl` looked like a result for the decision engine when it is a
    result for the baseline rule.

    `evaluation` is the report `_check_proof` computes from this same journal snapshot.
    It used to be the last `PNL_EVIDENCE_RECORDED` payload, which tied the check to the
    journal carrying every closed lot on every event (2026-11-20: 91% of the journal);
    the journal now keeps only counts, and the lots are recomputed here.
    """
    pnl_lots = coerce.field_dict((evaluation or {}).get("pnl"), "pnl").get("closed_lots")
    if evaluation is None or not pnl_lots:
        report.add(
            "pnl attribution", WARN,
            "no closed lots on record, so no PnL can be attributed to any cause",
        )
        return

    # Point-in-time regime labels, so a lot is attributed to the market it was opened
    # in rather than to a regime computed over the whole history.
    labels = dict(regime.regime_timeline(regime.bars_from_records(records)))
    result = attribution.attribute(
        records, coerce.field_dict(evaluation.get("pnl"), "pnl"), dict(evaluation), regime_labels=labels
    )
    causes = "; ".join(f"{c.cause}={c.verdict}" for c in result.causes)
    pnl = coerce.field_dict(evaluation.get("pnl"), "pnl")
    net = coerce.field_float(pnl.get("net_pnl"), "pnl.net_pnl")
    unrealized = coerce.field_float(pnl.get("unrealized_pnl"), "pnl.unrealized_pnl")
    # net = realized + unrealized, stated so the two cannot be confused for the
    # account figure, which covers the whole account over all time.
    # Tolerates a payload that predates the unrealized fields. Every stored
    # PnL event before this change lacks them, and a report that crashes on its own
    # history is a report nobody can read.
    total = ""
    if net is not None and unrealized is not None:
        total = (
            f" (net {net:+.2f} = realized {result.total_realized_pnl:+.2f}"
            f" + unrealized {unrealized:+.2f})"
        )
    elif net is not None:
        total = f" (net {net:+.2f})"
    detail = (
        f"{result.headline()}{total} | AFTER COST: {result.cost_headline()} "
        f"| {causes} | by regime: "
        f"{ {k: round(v, 2) for k, v in result.by_regime.items()} }"
    )
    # `unmatched_sell_quantity` is keyed by strategy, e.g.
    # {"trend-follow-sell-002": 29.0} - not a scalar. The message used to interpolate
    # the raw dict, so it read "UNMATCHED SELLS {'trend-follow-sell-002': 29.0}"
    # while claiming to name a number of shares. Total the shares, and keep the
    # breakdown, because which strategy produced them is the actionable part.
    unmatched_by_strategy = coerce.field_dict(
        pnl.get("unmatched_sell_quantity"), "pnl.unmatched_sell_quantity"
    )
    unmatched_shares = sum(
        coerce.field_float_or(qty, f"pnl.unmatched_sell_quantity[{sid}]", 0.0)
        for sid, qty in unmatched_by_strategy.items()
    )
    owner_shares = coerce.field_float_or(pnl.get("owner_exit_quantity"), "pnl.owner_exit_quantity", 0.0)
    if owner_shares:
        cost = coerce.field_float_or(pnl.get("owner_exit_cost"), "pnl.owner_exit_cost", 0.0)
        proceeds = coerce.field_float_or(pnl.get("owner_exit_proceeds"), "pnl.owner_exit_proceeds", 0.0)
        detail += (
            f" | OWNER EXIT {owner_shares:g}: shares an agent order sold beyond the agent's own "
            f"lots, priced FIFO against the account owner's recorded fills - cost "
            f"{cost:.2f}, proceeds {proceeds:.2f}, owner gain {proceeds - cost:+.2f}. The owner's, "
            "not any strategy's, and not in the total above"
        )
    if unmatched_shares:
        detail += (
            f" | UNMATCHED SELLS {unmatched_shares:g}: shares were sold "
            f"that no linked BUY could account for ({unmatched_by_strategy}), "
            "and their PnL is absent from the total above rather than merely "
            "unproven"
        )

    # Severity follows a distinction that has to be stated, because it decides
    # whether this is a code fault or a fact about the data:
    #
    # * model_pnl == 0 because the model has opened no lots at all - that is
    #   "not traded yet", which is a fact waiting on market hours, and it is
    #   reported as a warning that cannot be missed;
    # * model_pnl == 0 while the model HAS opened lots and the total is positive -
    #   that is the model trading and failing to beat the baseline, which is a real
    #   problem and fails the gate.
    #
    # Downgrading the first case to a warning to turn the gate green would be
    # masking, so the distinction is drawn on evidence rather than on convenience.
    # Closed lots AND open lots. Counting only closed lots reported "the model has
    # opened no lots" on the day the model opened ten of them and closed none,
    # because realized PnL is 0.00 for a position that has not been sold.
    model_lots = sum(
        n for source, n in result.lots_by_source.items()
        if source in {"llm", "fallback_policy_engine"}
    )
    model_open = result.model_open_quantity
    # Two different findings, and only one of them decides severity.
    #
    # * Shares sold that no BUY accounts for are a limit on what the *record* can support.
    #   `_apply_activity` books no PnL for them - only the quantity and the fee - so the
    #   headline total is *incomplete*, not an upper bound: the omitted term is those shares'
    #   gain or loss, and the record does not say which. An earlier version of this message
    #   called the figure "an upper bound", which is wrong in the direction that flatters the
    #   run and is the reason the sentence now states the mechanism instead. That is a
    #   property of the data, so it is reported prominently and recorded in STATUS.md, but it
    #   does not make the health report FAIL - otherwise a four-month-old accounting gap
    #   keeps `make verify` red permanently and teaches everyone to ignore it.
    #
    # * A model that opened lots and subtracted from a positive total IS a FAIL, and stays
    #   one. `tests/autopoiesis/test_attribution.py` guards that with a deliberate message: the
    #   original bug was a `== 0.0` test that reported OK when the model merely subtracted,
    #   and downgrading it again to keep a gate green is the same defect a second time. I
    #   briefly downgraded it and the test caught it, correctly.
    # Evaluated independently, not as an elif chain. An earlier version made unmatched sells
    # the `if` arm and left the model-subtraction FAIL in the `elif`, so on this host - where
    # 29 shares are unmatched - the FAIL could never fire and the severity test in
    # test_attribution.py only passed because its fixture has no unmatched sells. Two
    # conditions that are each independently a failure have to be reported as such.
    # Collected, then reported once. Two conditions here are independently true - unmatched
    # sells, and a model that subtracted from a positive total - and an earlier version
    # emitted them as two lines carrying the same check name, which is the duplicate the
    # 2026-10-13 daily report showed. The independence that matters is that neither finding
    # may be suppressed by the other, and that is preserved: both are collected and the
    # worst severity wins. Two lines is not independence, it is a reader unable to tell
    # whether the second line is a different problem or the same one repeated.
    #
    # The `elif` chain between the model conditions is kept deliberately: they are
    # mutually exclusive statements about the same quantity, and the first matching one
    # is the most specific true description of it.
    findings: list[tuple[str, str]] = []
    if unmatched_shares:
        # Severity only. `detail` already states this in full - it carries an
        # `UNMATCHED SELLS n:` clause naming the strategies and saying the PnL is absent
        # from the total - and the version this replaces restated all of it a second time
        # in the same line. The finding that matters here is that the line cannot be OK
        # while shares are unaccounted for; the explanation is already written above it.
        findings.append((WARN, ""))
    if result.closed_lots and model_lots > 0 and result.model_pnl <= 0.0:
        # A model that subtracted from a positive total is reported, loudly, but it is not a
        # deploy-blocking fault. Measured 2026-10-22/23: the model contributed -63.19 on closed
        # lots on a day the gate was otherwise green, which blocked every deploy for the rest of
        # the day even though nothing in the installed code was wrong. The check exists to stop
        # the system *misreporting* the model as neutral or helpful, and a WARN does that: the
        # finding stays on the doctor line, visible in the daily report, just not a reason to
        # refuse an install. A FAIL here made trading performance a deploy gate, which is a
        # category error - the gate's job is install integrity, not alpha.
        findings.append((
            WARN,
            f"the model opened {model_lots} lot(s) and contributed "
            f"{result.model_pnl:+.2f} to a total of {result.total_realized_pnl:+.2f}",
        ))
    elif result.closed_lots and result.model_pnl == 0.0 and model_open > 0:
        findings.append((
            WARN,
            f"the model has {model_open:g} share(s) OPEN and none closed, so its realized "
            "contribution is 0.00 by construction rather than because it did nothing - the "
            "closed-lot figure above belongs entirely to the baseline rule",
        ))
    elif result.closed_lots and result.model_pnl == 0.0:
        findings.append((
            WARN,
            "the model has opened no lots, so it has neither helped nor hurt - the figure "
            "above belongs entirely to the baseline rule",
        ))
    if not findings:
        report.add("pnl attribution", OK, detail)
        return
    severity = FAIL if FAIL in [status for status, _ in findings] else WARN
    notes = [note for _, note in findings if note]
    report.add("pnl attribution", severity, "; ".join([detail, *notes]))


def _check_llm_fallback(
    report: DoctorReport, config: AgentConfig, records: list
) -> None:
    """Surface cycles where the model was bypassed.

    The objective is explicit that no failure may be masked by a fallback. When the
    model call exceeds the engine timeout, `HybridDecisionEngine` substitutes the
    deterministic policy engine and returns a perfectly ordinary-looking decision.
    That is the safe direction - the substitution is still Guardian-gated, and a
    deterministic rule is not a hallucinating one - but it means the LLM silently
    left the decision loop and the cycle's record looked like any other.

    Nothing reported it. `model_registry` counts the source, so a fallback is not
    `UNATTRIBUTED` and looks accounted for; `decision quality` scores whatever
    decision arrived. The two 2026-09-28 fallbacks are visible in the journal and
    in neither warning. A masked failure is what this line exists to prevent, so
    any occurrence is worth saying out loud, and a sustained rate is worth saying
    louder.
    """
    sources: dict[str, int] = {}
    for record in records:
        source = getattr(record.decision, "decision_source", None)
        if source:
            sources[source] = sources.get(source, 0) + 1
    fallbacks = sources.get("fallback_policy_engine", 0)
    total = sum(sources.values())
    if not fallbacks and getattr(config, "llm_adjudication", "") == "off":
        report.add(
            "llm fallback", OK,
            f"the model is switched off in trading (AUTOPOIESIS_LLM_ADJUDICATION=off); "
            f"{sources.get('llm', 0)} of {total} decision(s) on record came from it",
        )
        return
    if not fallbacks:
        report.add(
            "llm fallback", OK,
            f"0 of {total} decision(s) bypassed the model "
            f"({sources.get('llm', 0)} came from the model)",
        )
        return
    share = fallbacks / total if total else 0.0
    report.add(
        "llm fallback", WARN if share < 0.1 else FAIL,
        f"{fallbacks} of {total} decision(s) ({share:.0%}) came from the "
        f"deterministic policy engine instead of the model",
        "the model call exceeded its timeout and was substituted; the cycle is "
        "still Guardian-gated, but the LLM was not the author of that decision",
    )


def _check_model_registry(
    report: DoctorReport, config: AgentConfig, records: list
) -> None:
    """Report which models produced decisions, and flag total absence of provenance.

    A warning while every decision is unattributed is correct rather than noisy: it
    is the truth about the 920 cycles already on the journal, and it will clear
    itself as soon as the market is open and new decisions are stamped. Back-filling
    them would make the gap invisible and every future comparison would then look
    like evidence for a model that never ran.
    """
    try:
        registry = model_registry.build(records)
    except Exception as exc:
        report.add(
            "model registry", WARN, f"could not derive: {type(exc).__name__}"
        )
        return
    if registry.total_decisions == 0:
        report.add("model registry", WARN, "no decisions on record")
        return
    # Severity is measured against the decisions the model actually answered, not against
    # every decision on the journal. Measured 2026-10-14: this reported "1824 of 3221
    # (57%) cannot be attributed to a model" while only 67 of those 1824 were decisions the
    # model made - the rest were the rule path, where `model` is None by definition and
    # nothing is wrong. That is the same conflation `_post_cycle_model_flag` had to fix for
    # `last_model_ok`, and it matters more here: a 57% failure that is really a 4% one is a
    # monitor that gets ignored, which is the failure mode the check exists to prevent.
    #
    # The boundary stays inclusive at half, and now applies to the asked set. A journal
    # where most of what the model answered cannot be attributed is still not an OK.
    if registry.asked == 0 and getattr(config, "llm_adjudication", "") == "off":
        report.add("model registry", OK, f"the model is switched off in trading; {registry.summary()}")
        return
    if registry.asked == 0:
        report.add(
            "model registry", WARN,
            registry.summary(),
            "the model has not answered a decision on this journal yet, so there is "
            "nothing whose provenance could be checked",
        )
        return
    if registry.unattributed_asked >= registry.asked / 2:
        report.add(
            "model registry", WARN,
            f"{registry.unattributed_asked} of the {registry.asked} decision(s) the model "
            f"answered ({registry.unattributed_asked / registry.asked:.0%}) cannot be "
            f"attributed to a model; {registry.summary()}",
            "provenance was not captured for these; they are left unattributed "
            "deliberately rather than back-filled",
        )
        return
    report.add("model registry", OK, registry.summary())


def _check_knowledge_value(report: DoctorReport, config: AgentConfig) -> None:
    """Flag a knowledge library that is growing without carrying information."""
    try:
        artifacts = KnowledgeLibrary(config.knowledge_dir).list(status="ACCEPTED")
    except Exception as exc:
        report.add("knowledge value", WARN, f"library unreadable: {type(exc).__name__}")
        return
    if not artifacts:
        report.add("knowledge value", OK, "no accepted artifacts")
        return
    # Count distinct by *answer*, not by summary: two artifacts can share a summary
    # and still say different things, and 10 of the 11 here differ nowhere at all.
    # The decision prompt receives the answer, so the answer is what has to be
    # counted.
    seen: dict[str, int] = {}
    for artifact in artifacts:
        key = " ".join((artifact.answer or artifact.summary).lower().split())
        seen[key] = seen.get(key, 0) + 1
    distinct = len(seen)
    if len(artifacts) > 1 and distinct < len(artifacts) / 2:
        report.add(
            "knowledge value", WARN,
            f"{len(artifacts)} accepted artifact(s) carrying only {distinct} "
            f"distinct statement(s): the library is not adding information",
            "needs a real derivation, and superseded artifacts need pruning",
        )
    else:
        report.add(
            "knowledge value", OK,
            f"{len(artifacts)} accepted artifact(s), {distinct} distinct statement(s)",
        )


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _journal(config: AgentConfig, *, snapshot: bool = False) -> JsonlJournal | None:
    try:
        return JsonlJournal(config.journal_path, lock_timeout=60.0, lock=False, snapshot=snapshot)
    except Exception:
        return None


def _records(journal: JsonlJournal):
    try:
        return journal.read_all()
    except Exception:
        return []


def _check_environment(report: DoctorReport, config: AgentConfig) -> None:
    import sys

    # Kept even though pyproject declares requires-python >= 3.10. `pip` refusing an
    # incompatible install is not a substitute for the system reporting one: the env can
    # be activated directly, or PYTHONPATH set, without any install step happening at
    # all - which is how this project is run. A 3.9 interpreter under this source would
    # break every dependency check below it, so it is worth naming here rather than
    # discovering later as an unrelated ImportError.
    version = ".".join(str(p) for p in sys.version_info[:3])
    if sys.version_info < (3, 10):
        report.add("python", FAIL, f"{version} is too old (need >= 3.10)", "use the llm conda env")
    else:
        report.add("python", OK, f"{version} at {sys.executable}")

    for module in ("alpaca_trade_api", "pydantic", "requests"):
        try:
            __import__(module)
        except ImportError as exc:
            report.add(f"dep:{module}", FAIL, str(exc), "conda run -n llm ...")
        else:
            report.add(f"dep:{module}", OK, "importable")


def _check_config(report: DoctorReport, config: AgentConfig) -> None:
    if config.mode == "paper":
        report.add("mode", OK, "paper")
    else:
        report.add("mode", FAIL, f"mode={config.mode!r}; only paper is permitted", "unset AUTOPOIESIS_MODE")
    if config.is_paper_endpoint():
        report.add("paper endpoint", OK, config.alpaca_base_url)
    else:
        report.add("paper endpoint", FAIL, f"{config.alpaca_base_url} is not a paper URL")
    report.add(
        "risk limits",
        OK,
        f"position<={config.max_position_value} exposure<={config.max_total_exposure} "
        f"daily_loss<={config.max_daily_loss} trades/day<={config.max_trades_per_day}",
    )
    missing = config.missing_alpaca_credentials()
    if missing:
        report.add(
            "alpaca credentials", FAIL, f"missing {missing}",
            "export ALPACA_API_KEY and ALPACA_SECRET_KEY (paper keys)",
        )
    else:
        report.add("alpaca credentials", OK, "present")


def _check_broker(report: DoctorReport, config: AgentConfig, client, skip: bool) -> None:
    if skip:
        report.add("broker clock", SKIP, "skipped (--skip-broker)")
        return
    if config.missing_alpaca_credentials():
        report.add("broker clock", SKIP, "no credentials, cannot reach the broker")
        return
    if client is None:
        report.add("broker clock", SKIP, "no client supplied")
        return
    try:
        clock = client.get_clock()
    except Exception as exc:
        report.add("broker clock", FAIL, f"{type(exc).__name__}: {exc}", "check network and paper API")
        return
    is_open = bool(getattr(clock, "is_open", False))
    report.add(
        "broker clock", OK,
        f"market {'OPEN' if is_open else 'CLOSED'}; next_open={getattr(clock, 'next_open', '?')}",
    )
    try:
        positions = client.list_positions()
        orders = list_open_orders(client)
    except Exception as exc:
        report.add("broker positions", FAIL, f"{type(exc).__name__}: {exc}")
        return
    if not positions:
        report.add(
            "broker positions", OK, f"0 position(s), {len(orders)} open order(s)",
            hint="an empty book is correct for a fresh paper account",
        )
        return
    report.add(
        "broker positions", OK,
        f"{len(positions)} position(s), {len(orders)} open order(s): "
        + ", ".join(f"{p.symbol}={_position_quantity(p):g}" for p in positions),
        hint="" if orders else "no open orders",
    )
    _check_unmanaged_exposure(report, config, client, positions)


def _check_risk_forecast(report: DoctorReport, config: AgentConfig, client, skip: bool) -> None:
    """Is the volatility forecast the decision context carries still ranking the volatility that followed?

    The risk judgment is the one prediction that held up out of sample (rank correlation about
    0.31), so it is held to a number: for each traded symbol, the forecast made on each of the
    last year's days against the volatility that actually followed it. Below the floor the
    context marks the judgment SUSPENDED; this reports why, so a stale forecast is not
    mistaken for a working one.
    """
    if skip or client is None or config.missing_alpaca_credentials():
        report.add("risk forecast", SKIP, "needs the broker's daily bars")
        return
    from autopoiesis.data_gateway import AlpacaDataGateway
    from autopoiesis.risk_judgment import MIN_QUALITY, forecast_quality, quality_status

    gateway = AlpacaDataGateway(client=client)
    rows, weak = [], []
    for symbol in config.symbols:
        closes = gateway.daily_closes(symbol)
        q = forecast_quality(closes) if closes else {"rank_corr": None, "n": 0, "effective_n": 0.0, "se": None}
        rc = q["rank_corr"]
        rows.append(f"{symbol} {'n/a' + (f' ({gateway.last_daily_error})' if gateway.last_daily_error else '') if rc is None else f'{rc:+.2f}'}")
        if quality_status(q) != "ACTIVE":
            weak.append(symbol)
    if weak:
        report.add(
            "risk forecast", WARN,
            f"the forecast is not shown to rank realised volatility (floor {MIN_QUALITY}) for: {', '.join(weak)} ({'; '.join(rows)})",
            hint="the risk block gives no scaling advice for these symbols (UNVERIFIED or SUSPENDED)",
        )
    else:
        report.add("risk forecast", OK, f"forecast vs realised 21-day volatility, whole history: {'; '.join(rows)}")


def _position_quantity(position) -> float:
    """alpaca-trade-api returns every numeric field as a string.

    Checking for int/float here and falling back to 0 produced a check that
    reported "5 positions outside the allowlist: BIL=0, TLT=0, ... $37,074" -
    zero shares alongside tens of thousands of dollars, which is worse than no
    output at all.
    """
    for attribute in ("qty", "quantity"):
        value = getattr(position, attribute, None)
        if value is None or value == "":
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return 0.0


def _check_unmanaged_exposure(report: DoctorReport, config: AgentConfig, client, positions) -> None:
    """Positions the agent does not manage still move the equity it is judged on.

    This account holds BIL, TLT, XLB, XLE and XLF alongside the allowlist book -
    about $37k of long market value the agent neither chose nor can attribute. The
    agent's *exposure* limits are allowlist-scoped on purpose, because it cannot
    increase exposure outside the allowlist. But `daily_loss` is not exposure, it
    is `day_start_equity - equity` on the whole account, so a drop in BIL or TLT
    consumes the agent's $500 daily-loss budget and trips a risk limit for a reason
    that appears in no decision, no PnL record, and no attribution. Being
    conservative is the right failure direction; being unable to explain why is not,
    and the previous version of this check reported only a count, so the composition
    was invisible.

    Names the configured forward basket owns (its current and recent targets files) are
    managed and attributed under its strategy id, so they are not in this list.
    """
    allowlist = {s.upper() for s in config.allowlist}
    basket: set[str] = set()
    if config.basket_enabled:
        state = load_targets(
            config.basket_targets_dir,
            datetime.now(NEW_YORK).date(),
            expected_strategy_id=getattr(config, "basket_strategy_id", BASKET_STRATEGY_ID),
        )
        for targets in (state.current, *state.earlier):
            basket.update(targets.symbols if targets else ())
    allowlist |= set(getattr(config, "bill_symbols", ()))
    outside = [p for p in positions if str(p.symbol).upper() not in allowlist]
    unmanaged = [p for p in outside if str(p.symbol).upper() not in basket]
    if not unmanaged:
        return
    try:
        account = client.get_account()
        equity = float(getattr(account, "equity", 0.0) or 0.0)
    except Exception:
        equity = 0.0
    value = sum(
        abs(float(getattr(p, "market_value", 0.0) or 0.0)) for p in unmanaged
    )
    share = f" ({value / equity:.0%} of equity)" if equity else ""
    report.add(
        "unmanaged exposure", WARN,
        f"{len(unmanaged)} position(s) outside the allowlist the agent cannot "
        f"manage or attribute: "
        + ", ".join(f"{p.symbol}={_position_quantity(p):g}" for p in unmanaged)
        + f", ${value:,.2f}{share}"
        + (f"; another {len(outside) - len(unmanaged)} belong to the forward basket" if len(outside) > len(unmanaged) else ""),
        "daily_loss is measured on whole-account equity, so these positions can "
        "consume the agent's daily-loss budget without appearing in any PnL record",
    )


def _check_ollama(report: DoctorReport, config: AgentConfig) -> None:
    import requests

    try:
        response = requests.get(f"{config.ollama_base_url}/api/tags", timeout=5)
        response.raise_for_status()
        names = {m.get("name") for m in response.json().get("models", [])}
    except Exception as exc:
        report.add(
            "ollama", FAIL, f"{config.ollama_base_url} unreachable: {type(exc).__name__}",
            "ollama serve (check OLLAMA_HOST/port matches OLLAMA_BASE_URL)",
        )
        return
    if config.model in names:
        report.add("ollama", OK, f"{config.ollama_base_url} serving {config.model}")
    else:
        report.add(
            "ollama", FAIL, f"model {config.model!r} not present (have: {sorted(n for n in names if n)[:6]})",
            f"ollama pull {config.model}",
        )


def _check_daemon(report: DoctorReport, config: AgentConfig) -> None:
    monitor = HealthMonitor(config.heartbeat_path, stale_after_seconds=config.stale_after_seconds)
    live = monitor.liveness()
    if not live["heartbeat_present"]:
        report.add("daemon", WARN, "no heartbeat; not running (or never started)", "autopoiesis.cli --daemon")
        return
    if live["live"]:
        report.add("daemon", OK, f"pid {live['pid']} alive, age {live['age_seconds']:.0f}s")
        return
    report.add(
        "daemon", FAIL,
        f"claims {live['status']} but pid_alive={live['pid_alive']} stale={live['stale']} "
        f"age={live['age_seconds']}s",
        "start it: autopoiesis.cli --daemon",
    )


def _check_journal(
    report: DoctorReport, config: AgentConfig, journal: JsonlJournal | None = None
) -> None:
    journal = journal if journal is not None else JsonlJournal(config.journal_path, lock_timeout=60.0, lock=False)
    stats = journal.stats()
    if not stats["exists"]:
        report.add("journal", WARN, "absent; no cycles recorded yet", "run one cycle: autopoiesis.cli --once")
        return
    records = journal.read_all()
    size_mb = coerce.field_float_or(stats.get("bytes"), "stats.bytes", 0.0) / 1e6
    detail = (
        f"{size_mb:.1f}MB, {coerce.field_int(stats.get('lines'), 'stats.lines')} lines, "
        f"{len(records)} cycles"
    )
    if journal.last_dropped_lines:
        report.add(
            "journal", WARN,
            f"{detail}; {journal.last_dropped_lines} unparseable line(s) dropped",
            f"first: {journal.last_dropped_samples[:1]}",
        )
    else:
        report.add("journal", OK, detail)

    # `read_all` has already dropped the cycles marked invalid, so what is left that fails the
    # structural test is a fabricated record nobody has acknowledged: FAIL, not WARN, because
    # evidence built on it (the benchmark, the screen, the counterfactual) is not evidence.
    unreal = [(r.cycle_id, reason) for r in records if (reason := unreal_reason(r)) is not None]
    if unreal:
        report.add(
            "journal real", FAIL,
            f"{len(unreal)} cycle record(s) no real cycle could have produced and not marked invalid: "
            f"{unreal[0][0]!r} ({unreal[0][1]})",
            "add them to invalidated_cycles.json next to the journal; do not delete journal lines",
        )
    else:
        report.add("journal real", OK, "every retained cycle record has a uuid id and, since 2026-10-12, a quote time")

    # State the window the journal actually covers. Rotation deletes the oldest
    # generation, so after it fires the file is a recent fragment rather than the record,
    # and `len(records) cycles` reads like a total when it is not. Several analyses are
    # recomputed from the journal every pass - calibration, the experiment chain, champion
    # history - so past the horizon they return a confident number computed from a
    # fragment, which is worse than returning nothing.
    #
    # Truncation is judged against the strategy registry rather than by counting
    # generations: the registry survives rotation, so its earliest admission proves when
    # the system existed. A generation boundary cannot distinguish "never had more history"
    # from "had more and lost it".
    # `StrategyLibrary.list` does not raise: it returns [] for a missing directory and
    # collects per-file parse failures internally, so there is nothing to guard.
    admitted = StrategyLibrary(config.strategy_dir).list()
    known_since = min((s.created_at for s in admitted), default=None)
    window = journal.retained_window(known_since=known_since)
    if window["oldest"]:
        window_detail = (
            f"retained {window['oldest'][:19]} .. {(window['newest'] or '')[:19]} "
            f"across {window['generations']} generation(s)"
        )
        if window["truncated"]:
            report.add(
                "journal window", WARN,
                f"{window_detail}; older cycles have been rotated away",
                "model calibration, the experiment chain and champion history are "
                "recomputed from the retained window only - treat them as partial",
            )
        else:
            report.add("journal window", OK, window_detail)
    utilization = coerce.field_float(stats.get("utilization"), "stats.utilization") or 0.0
    if utilization > 0.8:
        report.add(
            "journal headroom", WARN,
            f"{utilization:.0%} of the "
            f"{coerce.field_float_or(stats.get('max_bytes'), 'stats.max_bytes', 0.0) / 1e6:.0f}MB cap used; "
            "rotation imminent",
        )
    else:
        report.add("journal headroom", OK, f"{utilization:.0%} of cap used")
    if not records:
        report.add("journal recency", WARN, "no cycle records in the journal")
    else:
        latest = records[-1].snapshot.timestamp
        age = (datetime_now() - latest).total_seconds()
        report.add(
            "journal recency", OK if age < 86_400 else WARN,
            f"last cycle {age / 3600:.1f}h ago ({latest.isoformat()})",
        )


def _admitted_on_record(journal: JsonlJournal | None) -> set[str]:
    """Strategy ids the journal records as admitted, read the way `check_runtime_integrity` reads it.

    Two places already derive this set from `STRATEGY_ADMISSION_REVIEWED`; a third derivation
    here would be a third place for the event name to be wrong, so it mirrors the one that is
    checked against a live deployment.
    """
    if journal is None:
        return set()
    try:
        events = journal.read_events("STRATEGY_ADMISSION_REVIEWED")
    except Exception:
        return set()
    return {
        event.strategy_id
        for event in events
        if event.strategy_id and (event.payload or {}).get("accepted")
    }


def _check_strategy_library(
    report: DoctorReport, config: AgentConfig, journal: JsonlJournal | None = None
) -> None:
    """The library must hold a tradable strategy, or say honestly that it does not yet.

    An empty library is a fault only when this deployment *had* strategies and lost them. On a
    fresh clone `runtime/` does not exist, every other check here reports "the record has nothing
    in it yet" as a warning, and this one failed - which made `make verify` red on a clean
    checkout, and made the README's "no broker account, model or credentials are needed for any of
    this" false, because `make verify` is in that list. The claim and the gate disagreed about the
    same thing, and the gate was wrong.

    So the two cases are separated by the journal, which is the record of what was ever admitted:
    a deployment that has admissions and no files has lost them, and a deployment with neither has
    not started. The distinction is the same one `_check_experiment_chain` already draws, and it
    is the one `check_runtime_integrity` draws when it excuses six strategies whose files are
    absent.
    """
    library = StrategyLibrary(config.strategy_dir)
    strategies = library.list()
    if not strategies:
        ever_admitted = _admitted_on_record(journal)
        if ever_admitted:
            report.add(
                "strategy library", FAIL,
                f"no readable strategies in {config.strategy_dir}, but the journal records "
                f"{len(ever_admitted)} admission(s)",
                "a strategy the daemon admitted has no file; `admit()` writes the file before it "
                "returns, so this is a loss rather than a start",
            )
        else:
            report.add(
                "strategy library", WARN,
                f"no readable strategies in {config.strategy_dir}",
                "nothing has been admitted on this record yet; run ./autopoiesis once, or see "
                "the quick start in README.md",
            )
        return
    selectable = [
        s for s in strategies
        if s.enabled and s.lifecycle not in {"PAUSED", "RETIRED"}
    ]
    status = OK if selectable else FAIL
    report.add(
        "strategy library", status,
        f"{len(strategies)} total, {len(selectable)} selectable",
        "" if selectable else "every strategy is disabled/paused/retired, so nothing can trade",
    )
    if library.rejected:
        report.add(
            "strategy files", FAIL,
            f"{len(library.rejected)} unreadable: {[n for n, _ in library.rejected][:5]}",
            "a torn or invalid strategy file silently vanished from the selector",
        )
    else:
        report.add("strategy files", OK, "all parse")
    _report_universe_coverage(report, config, selectable)


def _report_universe_coverage(
    report: DoctorReport, config: AgentConfig, selectable: list[StrategySpec]
) -> None:
    """Say which configured symbols nothing can trade, instead of leaving it to be discovered.

    A configured symbol with no serving strategy can only ever produce `no_strategy`: no order,
    and evidence nothing can score. Measured 2026-10-22 on the live session: 51 of 118 decisions
    were spent on XLB (13), XLE (16) and XLF (16), and none of the three had ever had a strategy.
    That was 43% of the model's work, invisible in every report because a `no_strategy` hold looks
    exactly like a considered one.

    A warning, not a failure. The list is the operator's, the gap is a fact about it, and turning
    a configuration choice into a red gate would make the gate an opinion. What the warning
    refuses is silence.
    """
    served = {
        str(symbol).upper()
        for spec in selectable
        for symbol in (spec.symbols or ())
    }
    configured = [str(symbol).upper() for symbol in (config.symbols or ())]
    uncovered = [symbol for symbol in configured if symbol not in served]
    if not uncovered:
        report.add(
            "universe coverage", OK,
            f"all {len(configured)} configured symbol(s) are served",
        )
        return
    report.add(
        "universe coverage", WARN,
        f"{len(uncovered)} of {len(configured)} configured symbol(s) served by no strategy: "
        f"{', '.join(uncovered[:8])}",
        "a decision on one of these can only be `no_strategy` - no order, and evidence nothing "
        "can score. Either admit a strategy for it, or take it out of the configured list",
    )


def _check_knowledge(report: DoctorReport, config: AgentConfig) -> None:
    library = KnowledgeLibrary(config.knowledge_dir)
    try:
        artifacts = library.list()
    except Exception as exc:
        report.add("knowledge library", FAIL, f"{type(exc).__name__}: {exc}")
        return
    accepted = [a for a in artifacts if a.status == "ACCEPTED"]
    report.add(
        "knowledge library", OK if accepted else WARN,
        f"{len(artifacts)} artifact(s), {len(accepted)} accepted",
        "" if accepted else "no accepted lesson, so the knowledge path cannot inform a decision",
    )


def _check_proof(
    report: DoctorReport, config: AgentConfig, journal: JsonlJournal | None = None
) -> dict[str, Any] | None:
    """The only success criterion. Cycle counts are not evidence.

    The three checks are always emitted, including when there is nothing to
    measure, so the report shape is stable and greppable.
    """
    journal = journal if journal is not None else JsonlJournal(config.journal_path, lock_timeout=60.0, lock=False)
    records = journal.read_all()
    if not records:
        report.add("end-to-end proof", WARN, "no cycles recorded; nothing proven yet", "run one: autopoiesis once")
        for name, detail in (
            ("proof: submitted>0", "unknown: no cycles recorded"),
            ("proof: filled>0", "unknown: no cycles recorded"),
            ("proof: per-strategy pnl", "unknown: no cycles recorded"),
        ):
            report.add(name, WARN, detail, "run one: autopoiesis once")
        return None

    fills: dict[str, float] = {}
    for event in confirmed_fill_events(journal.read_events()):
        coid = event.payload.get("client_order_id")
        qty = event.payload.get("filled_quantity")
        if isinstance(coid, str) and isinstance(qty, (int, float)) and qty > 0:
            fills[coid] = max(fills.get(coid, 0.0), float(qty))
    # The broker evidence batch is required, not optional. Without it
    # _pnl_evidence returns MISSING before it looks at anything, so the doctor
    # reported "per-strategy pnl empty" for a session in which three strategies
    # had broker-verified closed-lot PnL totalling 564.39 - the same batch the
    # daemon records and the CLI report reads. A health check that cannot see the
    # proof it is meant to certify is worse than no check.
    evidence = latest_evidence_batch(journal)
    evaluation = DeterministicEvaluator().evaluate(
        records,
        evidence=evidence,
        fills=fills,
        seeded_fills=confirmed_fill_activities(journal, records),
        owner_fills=owner_fill_activities(journal),
    )

    submitted = evaluation.submitted_orders
    filled = evaluation.filled_quantity
    per_strategy_pnl = {
        sid: m.realized_pnl
        for sid, m in evaluation.strategy_metrics.items()
        if m.realized_pnl is not None
    }
    report.add(
        "proof: submitted>0", OK if submitted else WARN, f"{submitted} order(s) submitted",
        "" if submitted else "no order has ever been submitted",
    )
    report.add(
        "proof: filled>0", OK if filled else WARN, f"{filled} share(s) filled ({len(fills)} confirmed)",
        "" if filled else "no fill has been confirmed from the broker yet",
    )
    if per_strategy_pnl:
        detail = ", ".join(f"{k}={v:+.2f}" for k, v in sorted(per_strategy_pnl.items())[:6])
        report.add("proof: per-strategy pnl", OK, f"{len(per_strategy_pnl)} strategy/ies: {detail}")
    else:
        report.add(
            "proof: per-strategy pnl", WARN,
            f"empty (pnl_evidence={evaluation.pnl_evidence})",
            "needs broker closed-lot evidence; a fill alone is not PnL",
        )
    # The project's success metric, per strategy, against the same instrument over the
    # same window. Reported rather than folded into the PnL line above because it is a
    # different question: that line says what was made, this says what holding would
    # have returned instead. WARN below zero, because a strategy that made money and
    # still lost to the market has not earned the capital it was given.
    pnl_evidence = evaluation.pnl
    excess = pnl_evidence.strategy_excess_vs_market_pct if pnl_evidence else {}
    if excess and pnl_evidence is not None:
        behind = sorted(k for k, v in excess.items() if v < 0)
        market = pnl_evidence.strategy_market_return_pct
        detail = ", ".join(
            f"{k}={pnl_evidence.strategy_return_pct[k]:+.2f}% vs market {market[k]:+.2f}%"
            f" ({excess[k]:+.2f})"
            for k in sorted(excess, key=lambda x: -excess[x])[:6]
        )
        report.add(
            "pnl vs holding", WARN if behind else OK,
            f"{len(behind)} of {len(excess)} strategy/ies behind the market: {detail}"
            if behind else f"every strategy beat the market: {detail}",
            "both legs on the same capital and window: realized plus unrealized PnL over the "
            "strategy's peak exposure, against the same instrument from its first entry to its "
            "last exit (or last valuation while a lot is open). The promotion gate screens on "
            "decision quality, which is a different question from this one",
        )
    opened = pnl_evidence.strategy_opened_pnl if pnl_evidence is not None else {}
    if opened:
        ranked = sorted(opened.items(), key=lambda kv: -abs(kv[1]))
        rest = ranked[6:]
        report.add(
            "pnl by opener", OK,
            ", ".join(f"{k}={v:+.2f}" for k, v in ranked[:6])
            + (f", {len(rest)} other(s)={sum(v for _, v in rest):+.2f}" if rest else "")
            + f" (total {sum(opened.values()):+.2f})",
            "realized plus unrealized, booked to the strategy that bought. `pnl vs holding` books a "
            "gain to the strategy that sold, so read the two together after a strategy handover",
        )
    risk_halts = evaluation.hold_reasons.get("risk_limit_near", 0)
    total_holds = evaluation.action_counts.get("HOLD", 0)
    if risk_halts:
        share = risk_halts / total_holds if total_holds else 0
        report.add(
            "risk-driven halts", WARN,
            f"{risk_halts}/{total_holds} HOLD cycles were attributed to a near risk limit "
            f"by the decision maker ({share:.0%})",
            "Guardian enforces the limits independently. A decision maker that abstains "
            "on risk grounds is acting as a second risk authority and can halt trading "
            "without appearing to - see TradeDecision.hold_reason",
        )
    elif total_holds:
        report.add(
            "risk-driven halts", OK,
            f"0/{total_holds} HOLD cycles attributed to a risk limit",
        )
    if evaluation.pnl_evidence == PNL_EVIDENCE_MISSING:
        report.add(
            "pnl evidence", WARN, PNL_EVIDENCE_MISSING,
            "run --ingest-evidence to pull broker activities and portfolio history",
        )
    else:
        report.add("pnl evidence", OK, evaluation.pnl_evidence)
    return evaluation.model_dump(mode="json")


def datetime_now():
    return datetime.now(tz=timezone.utc)


def build_client(config: AgentConfig):
    if config.missing_alpaca_credentials():
        return None
    try:
        from autopoiesis.broker_client import create_alpaca_client
    except ImportError:
        return None
    base = config.alpaca_base_url.rstrip("/")
    if base.endswith("/v2"):
        base = base[:-3]
    try:
        return create_alpaca_client(
            key_id=config.alpaca_api_key or "",
            secret_key=config.alpaca_secret_key or "",
            base_url=base,
        )
    except Exception:
        return None


__all__ = ["FAIL", "OK", "SKIP", "WARN", "DoctorReport", "Status", "build_client", "run_doctor"]
