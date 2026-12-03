from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import cast

from autopoiesis.atomicio import file_lock, write_text_atomic
from autopoiesis.coerce import is_number
from autopoiesis.evaluator import PNL_EVIDENCE_STRATEGY_REALIZED_VERIFIED
from autopoiesis.models import Action, DataSnapshot, StrategyResult, StrategySpec, TradeDecision


class StrategyLibrary:
    def __init__(self, directory: Path | str):
        self.directory = Path(directory)
        self.rejected: list[tuple[str, str]] = []
        """(filename, error) for files that failed to parse.

        Previously these were `continue`d in silence, so a file torn by a
        non-atomic write simply made the strategy vanish from the selector for
        that cycle - which surfaced as a phantom HOLD with no diagnosis.
        """

    def save(self, strategy: StrategySpec) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        with file_lock(self._lock_path()):
            write_text_atomic(self._path(strategy.strategy_id), strategy.model_dump_json(indent=2) + "\n")

    def exists(self, strategy_id: str) -> bool:
        return self._path(strategy_id).exists()

    def try_load(self, strategy_id: str) -> StrategySpec | None:
        path = self._path(strategy_id)
        if not path.exists():
            return None
        return StrategySpec.model_validate_json(path.read_text(encoding="utf-8"))

    def load(self, strategy_id: str) -> StrategySpec:
        return StrategySpec.model_validate_json(self._path(strategy_id).read_text(encoding="utf-8"))

    def list(self) -> list[StrategySpec]:
        if not self.directory.exists():
            return []
        strategies = []
        self.rejected = []
        for path in sorted(self.directory.glob("*.json")):
            try:
                strategies.append(StrategySpec.model_validate_json(path.read_text(encoding="utf-8")))
            except Exception as exc:
                self.rejected.append((path.name, f"{type(exc).__name__}: {exc}"))
        return strategies

    def _path(self, strategy_id: str) -> Path:
        return self.directory / f"{strategy_id}.json"

    def _lock_path(self) -> Path:
        return self.directory / ".library.lock"


@dataclass(frozen=True)
class StrategyLifecycleDecision:
    strategy: StrategySpec
    new_lifecycle: str
    reason: str
    #: Fields to write alongside the lifecycle, for transitions that carry state rather than
    #: only a label. Returning a strategy to probation needs `probation_restarts` bumped,
    #: because `cumulative_cycles` is journal-derived and monotone: without this the
    #: candidate is transitioned back and still reads as budget-spent, so it is "fixed" into
    #: a state the selector still will not serve. Measured 2026-10-06.
    update: dict[str, object] = field(default_factory=dict)


#: Selected cycles a candidate is guaranteed before the probation queue moves on.
#: One number, because it is one concept: `StrategySelector` guarantees a candidate
#: this many cycles, and `StrategyLifecycleManager` may not judge it degenerate before
#: then. They were separate literals in separate classes - 13 and 5 - so every candidate
#: that had not attempted a trade was paused at cycle 5 and never reached either the
#: budget it was guaranteed or the ten informative decisions needed to be screened. On
#: the live record that ended 0 promotions out of 24 admissions.
#:
#: 13 is what the evidence gate needs, not a round number: the offline screen refuses to
#: judge below ten informative decisions, and a FIXED_SIZE produces them at an observed
#: 0.75-0.91 per selected cycle.
PROBATION_CYCLES = 13

#: Selected cycles granted to conditional `RULE` probation candidates when `probation_cycles`
#: uses the library default. Measured 2026-12-03: conditional RULEs (`lookback=45..70`,
#: `threshold=1.0..1.5%`) fired on 8-16% of bars, so 8 of 10 RULE probation candidates were
#: paused at cycle 13 (~65 midday minutes) before observing market transitions. Granting 39 cycles
#: (~3.25 hours) inside the `52`-cycle queue ceiling keeps them testable without stalling the queue.
RULE_PROBATION_CYCLES = PROBATION_CYCLES * 3


def _effective_probation_cycles(strategy: StrategySpec, base_cycles: int) -> int:
    """Return the minimum probation cycle budget for `strategy`."""
    if strategy.kind == "RULE" and base_cycles == PROBATION_CYCLES:
        return RULE_PROBATION_CYCLES
    return base_cycles

#: How many times a candidate may be returned to probation for want of an outcome before
#: the lifecycle stops believing another attempt would produce one.
#:
#: `probation_restarts` scaled the probation budget without bound (`PROBATION_CYCLES * (1 +
#: restarts)`), which made probation unreachable for exactly the strategies that had been
#: served longest. Measured on the live library 2026-10-12: `trend-follow-buy-010` at 692
#: cumulative cycles and 319 restarts needed 4160 cycles to leave the queue, while the
#: lifecycle gate it was held against is the flat `PROBATION_CYCLES`. So it could not be
#: served its way out, the queue could not drain, and the admission gate refused every new
#: candidate for the whole session - 15 curriculum proposals, none admissible. It held 151
#: of the 155 probation cycles served today, which is why 16 of 24 probation candidates
#: had never been served once.
#:
#: The bound is on how often a candidate is *handed another budget*, not on how it is judged.
#: A candidate that submits orders is still decided on outcomes by the screen and the
#: promotion gate, untouched, and nothing here can promote anything. The same bound stops a
#: PAUSED strategy being re-opened indefinitely, which is what actually drove the counter:
#: `self_evolution_probe.py` is the check that this did not quietly shorten the evidence run.
MAX_PROBATION_RESTARTS = 3

#: Selected cycles between which an actionable ACTIVE strategy is served.
#:
#: Probation has absolute priority in `StrategySelector.select`, and admission holds the
#: probation backlog at `PROBATION_CYCLES`, so the queue is effectively never empty and a
#: promoted strategy is unreachable - measured at 5.6e-05 of cycles. One promotion in the
#: current era had been selected 0 times in the 146 cycles after it.
#:
#: Five, rather than a reordering, because the split between discovery and use is a real
#: trade with no obviously correct answer, and the loop cannot learn the answer without
#: running it. Twenty per cent is enough for the incumbent to open and close lots and leaves
#: discovery four fifths of the throughput.
INCUMBENT_SHARE = 5


class StrategyLifecycleManager:
    def __init__(
        self,
        *,
        min_active_cycles: int = 5,
        probation_cycles: int = PROBATION_CYCLES,
        max_error_rate: float = 0.25,
        max_rejection_rate: float = 0.5,
        severe_failure_rate: float = 0.75,
        #: Scored decisions required before decision quality alone can promote a
        #: strategy. Matches the offline screen's own minimum, so the two cannot
        #: disagree about what counts as evidence.
        min_promotion_scored_decisions: int = 10,
    ):
        self.min_active_cycles = min_active_cycles
        self.probation_cycles = probation_cycles
        self.max_error_rate = max_error_rate
        self.max_rejection_rate = max_rejection_rate
        self.severe_failure_rate = severe_failure_rate
        self.min_promotion_scored_decisions = min_promotion_scored_decisions

    def review(
        self,
        strategies: list[StrategySpec],
        results: list[StrategyResult],
        evidence: dict[str, object] | None = None,
    ) -> list[StrategyLifecycleDecision]:
        result_by_id = {result.strategy_id: result for result in results}
        evidence_by_id = dict(evidence or {})
        decisions = []
        for strategy in strategies:
            result = result_by_id.get(strategy.strategy_id)
            decision = self._review_one(
                strategy, result, evidence_by_id.get(strategy.strategy_id)
            )
            if decision is not None:
                decisions.append(decision)
        decisions.extend(self._retire_behavioural_duplicates(strategies, result_by_id))
        return decisions

    def _retire_behavioural_duplicates(
        self, strategies: list[StrategySpec], result_by_id: dict[str, StrategyResult]
    ) -> list[StrategyLifecycleDecision]:
        """Retire the weaker copy of any pair that would emit an identical order.

        Nine of the thirteen selectable strategies in the live library were
        FIXED_SIZE/SPY/BUY/qty=1/5000 differing only in confidence, and all nine
        emit a byte-identical order. Admission now refuses such a duplicate, but the
        nine already in the library have to go, and hand-editing the files is
        exactly the bypass this project removed.

        The survivor is chosen by evidence - most cycles, then most submitted
        orders, then oldest - so the copy with the history is the one kept, and the
        decision is journaled with the reason. It is a retirement rather than a
        deletion: the file stays, the lifecycle is terminal, and provenance is
        auditable.
        """
        groups: dict[tuple, list[StrategySpec]] = {}
        for strategy in strategies:
            if strategy.lifecycle in {"PAUSED", "RETIRED", "BASELINE"} or not strategy.enabled:
                continue
            signature = behavioural_signature(strategy)
            if signature is not None:
                groups.setdefault(signature, []).append(strategy)

        def evidence_rank(strategy: StrategySpec) -> tuple:
            """Rank by verifiable evidence, in the order the evidence actually counts.

            The first cut ranked on cycles first and was wrong in a way only real
            data revealed: fixed-size-probe-0002 won with 3 cycles, 0 submitted
            orders and no PnL, over fixed-size-buy-001 which holds +120.37 of
            broker-verified realized PnL. Cycles in a reflection window are an
            artefact of which records happen to be in that window; orders actually
            placed and PnL actually realized are the evidence.
            """
            result = result_by_id.get(strategy.strategy_id)
            # Read the verified PnL once, so "is this copy the evidenced one" and
            # "what did it earn" cannot drift apart the way a `verified` flag plus
            # a second `result.realized_pnl` lookup could.
            verified_pnl = (
                result.realized_pnl
                if result is not None and result.pnl_evidence == PNL_EVIDENCE_STRATEGY_REALIZED_VERIFIED
                else None
            )
            return (
                1 if verified_pnl is not None else 0,
                verified_pnl if verified_pnl is not None else 0.0,
                result.submitted_orders if result is not None else 0,
                result.filled_quantity if result is not None else 0.0,
                result.cycles if result is not None else 0,
                # Oldest first, so the longest-lived copy survives a full tie.
                -strategy.created_at.timestamp(),
            )
        decisions: list[StrategyLifecycleDecision] = []
        for signature, members in groups.items():
            if len(members) < 2:
                continue
            ordered = sorted(members, key=evidence_rank, reverse=True)
            keeper, duplicates = ordered[0], ordered[1:]
            for duplicate in duplicates:
                keeper_cycles = result_by_id.get(keeper.strategy_id)
                duplicate_cycles = result_by_id.get(duplicate.strategy_id)
                detail = (
                    f"; kept {keeper.strategy_id} which has "
                    f"{keeper_cycles.cycles if keeper_cycles is not None else 0} cycle(s) "
                    f"against this one's "
                    f"{duplicate_cycles.cycles if duplicate_cycles is not None else 0}"
                    if keeper_cycles is not None and duplicate_cycles is not None
                    else f"; kept {keeper.strategy_id}"
                )
                decisions.append(
                    StrategyLifecycleDecision(
                        duplicate,
                        "RETIRED",
                        f"behavioural duplicate of {keeper.strategy_id}: identical kind, "
                        f"symbols, action, quantity and max_position_value{detail}",
                    )
                )
        return decisions

    def _review_one(
        self,
        strategy: StrategySpec,
        result: StrategyResult | None,
        evidence: object | None = None,
    ) -> StrategyLifecycleDecision | None:
        from autopoiesis.learning_evidence import ELIGIBILITY_VERSION, capture

        clean_result = bool(result is not None and getattr(result, "eligibility_version", 0) == ELIGIBILITY_VERSION
                            and getattr(result, "behavior_digest", None) == capture(strategy).behavior_digest)
        if strategy.lifecycle in {"BASELINE", "PAUSED", "RETIRED"}:
            return None
        # A screen verdict that says REJECT retires the strategy here, in the rule set,
        # rather than in `AgentDaemon._apply_offline_rejection`.
        #
        # It used to live there, and that was an asymmetry with no principled basis: any
        # other caller of `review()` got the promotion gate but not the rejection veto, so a
        # replay harness or a fresh process could read `REJECT_POOR_DECISIONS` on the record
        # and see the strategy still sitting in PROBATION with nothing anywhere saying why.
        # Measured over 847 real bars: 580 scored decisions, 304 of them losing trades,
        # `correct_outcome_ratio` 0.476, verdict REJECT_POOR_DECISIONS - and the lifecycle
        # returned no ruling at all. One authoritative rule, not a rule plus a side effect.
        #
        # RETIRED rather than the PAUSED the daemon used, because RETIRED is terminal in
        # these rules while PAUSED is not, and a strategy whose own recorded decisions were
        # 48% correct has earned a final answer rather than another probation. That is the
        # one behavioural difference this change makes, and it is deliberate.
        rejection = self._evidence_rejection_reason(evidence)
        if rejection is not None:
            return StrategyLifecycleDecision(strategy, "RETIRED", rejection)
        if result is None:
            return None
        if result.pnl_evidence == PNL_EVIDENCE_STRATEGY_REALIZED_VERIFIED and not clean_result:
            return None

        # Clean broker PnL can retire without recent cycles, so its loss rule is evaluated
        # before the cycle-count gate. A strategy can open a lot in one window and
        # have it closed in a later one, leaving zero cycles in the reflection
        # window; requiring cycles > 0 first meant the only PnL-driven transition
        # in the system was unreachable for exactly the strategies that had real
        # PnL to report. Every other rule below is cycle-based and keeps its gate.
        if (
            clean_result
            and
            result.pnl_evidence == PNL_EVIDENCE_STRATEGY_REALIZED_VERIFIED
            and result.realized_pnl is not None
            and result.realized_pnl < 0
        ):
            return StrategyLifecycleDecision(strategy, "RETIRED", "broker-verified negative realized PnL")

        if result.cycles <= 0:
            return None

        # Charge the strategy only for rejections that are its own fault. Using
        # rejected_orders here is what retired strategies for obeying the daily
        # trade limit, after which auto-fix.sh force-re-enabled them outside the
        # admission gate. A result that does not carry the split is read as
        # "all rejections are the strategy's fault", the conservative direction.
        fault_rejections = (
            result.strategy_fault_rejections
            if result.strategy_fault_rejections is not None
            else result.rejected_orders
        )
        failure_rate = (result.errors + fault_rejections) / result.cycles
        rejection_rate = fault_rejections / result.cycles
        if failure_rate >= self.severe_failure_rate:
            return StrategyLifecycleDecision(strategy, "RETIRED", f"severe operational failure rate {failure_rate:.2f}")
        if result.errors / result.cycles > self.max_error_rate:
            return StrategyLifecycleDecision(strategy, "PAUSED", "error rate above lifecycle threshold")
        if rejection_rate > self.max_rejection_rate:
            return StrategyLifecycleDecision(strategy, "PAUSED", "Guardian rejection rate above lifecycle threshold")

        # Service, not freshness: every rule inside this block asks how much the
        # candidate has been given, which is `cumulative_cycles`. Left on the windowed
        # count, a candidate that has served its whole probation budget but has few
        # cycles in the current 50-record window received no verdict at all - not a
        # refusal, an absence - and waited for a coincidence. `min_active_cycles` is
        # still the bar for a *promoted* strategy in
        # `_is_degenerate_no_exploration`, which has no probation budget left to serve.
        probation_budget = _effective_probation_cycles(strategy, self.probation_cycles)
        if strategy.lifecycle == "PROBATION" and result.cumulative_cycles >= probation_budget:
            if self._is_degenerate_no_exploration(strategy, result):
                return StrategyLifecycleDecision(strategy, "PAUSED", "probation produced no exploration evidence")
            # PnL has to be able to *promote* as well as retire, or it is only a
            # veto and the lifecycle is not evidence-driven in the direction that
            # matters. Probation is still earned by cycles - a single lucky trade
            # does not shorten it - but once the cycle bar is met, broker-verified
            # realized PnL is what decides the outcome, and the journal records
            # which. Attribution and the offline screen still gate promotion;
            # raw accounting labels cannot substitute for clean learning evidence.
            if (
                clean_result
                and self._promotion_evidence_gate(evidence) is None
                and result.pnl_evidence == PNL_EVIDENCE_STRATEGY_REALIZED_VERIFIED
                and result.realized_pnl is not None
            ):
                return StrategyLifecycleDecision(
                    strategy,
                    "ACTIVE",
                    (
                        f"probation completed on {result.cycles} cycles with "
                        f"broker-verified realized PnL {result.realized_pnl:+.2f}"
                    ),
                )
            # Phase 6: promotion must rest on verifiable evidence of having *acted*
            # and of the outcome being *known*.
            #
            # The fallback this replaces returned ACTIVE with the reason "probation
            # completed with acceptable operational metrics" - which means only that
            # the strategy did not error and was not rejected much. A strategy that
            # existed, never submitted an order, never opened a lot and therefore
            # has no PnL of any kind was being promoted to ACTIVE on the grounds
            # that it had not crashed. The objective requires every promotion to rest
            # on verifiable evidence rather than on the absence of trouble, and a
            # strategy with no orders has no evidence at all.
            #
            # The remaining path is decision-quality evidence: the counterfactual
            # ledger's scored verdicts for the decisions this strategy actually
            # produced. That is a real bar rather than an infinite probation - a
            # long-only strategy may never close a lot, but its decisions are still
            # scored against the market.
            # **Returning to probation, not `None`.** A candidate that has spent its whole
            # budget without ever submitting an order is not judged - it is untried, and it
            # cannot be tried, because `_needs_probation` is now false so the selector no
            # longer serves it. `None` left it budget-spent, evidence-less and unreviewable:
            # out of the queue, not ACTIVE, not PAUSED, not RETIRED.
            #
            # Measured on the live library 2026-10-06: `fixed-size-sell-20260724-001`, the
            # only servable SELL route, cumulative_cycles 15 against a 13 budget,
            # submitted_orders 0, trade_attempts 8 - all of them shadow intents or
            # position-cap refusals. It was therefore never served, could never trade, and
            # so the 17-share over-cap position could never be reduced by the system at all.
            # The trap is self-sealing: the service that would have produced evidence is the
            # service the stranding removed.
            #
            # Not promotion - a strategy that never opened a lot has no evidence of any
            # kind, and the fallback that promoted on "it did not crash" is what this branch
            # replaced. Not retirement - it has not failed, it has not been tried. Returning
            # it to probation is the only outcome that is true and that lets it become
            # judgeable.
            #
            # Deliberately unbounded here, and that is a decision rather than an omission.
            # Serving a strategy does not cause a trade - the decision comes from the model -
            # so more service cannot manufacture the evidence this branch waits for: measured
            # on the live library 2026-10-12, `trend-follow-buy-010` was returned 319 times
            # and ran 151 selected cycles in one session without submitting one order. What
            # ended that loop was not a verdict on the candidate but a bound on how often it
            # could be *handed another budget*: `MAX_PROBATION_RESTARTS` in the selector, and
            # the same bound on re-opening in `_reconsider_paused`. Both leave this rule's
            # judgement alone, because a candidate that needs many chances is exactly the one
            # whose evidence is still coming.
            #
            # A terminal verdict for the unevaluable case was tried here and removed. It
            # retired the replay's own strategy after 3 retries instead of 20+ cycles, so
            # `tools/self_evolution_probe.py` could no longer score a single decision and
            # reported "no evidence reached the lifecycle" - a true statement about a shorter
            # evidence run, caused by a rule that was not needed to close the loop. The
            # candidate ends PAUSED either way, which holds no probation slot.
            if result.submitted_orders <= 0:
                # A candidate that has been *judged on its decisions* is not in this
                # branch's case, and returning it to probation is what kept the queue
                # closed. This rule exists for a candidate with no outcome to judge; the
                # counterfactual ledger scores the decisions a strategy actually produced,
                # and the paragraph above already names that as "a real bar rather than an
                # infinite probation". It never got consulted, because this check runs
                # first.
                #
                # Measured 2026-10-15 with the market open, against the live library:
                # `trend-follow-20260824-001` had 43 informative scored decisions (all
                # GOOD_HOLD) and had been returned 98 times; `trend-follow-20260804-001`
                # had 15 (all GOOD_TRADE) and 69. Neither had ever submitted an order,
                # because Guardian's own limits refused every one it emitted - 63 refusals
                # for the daily trade cap in a single session - and weakening those is not
                # on the table. So the two candidates with the most evidence were the two
                # that could never leave.
                #
                # With enough scored decisions the candidate falls through to the same
                # promotion gate the rest of the lifecycle uses, which either promotes it
                # or states why not. Nothing here widens a limit, and a candidate with too
                # few scored decisions behaves exactly as before.
                scored = 0
                if evidence is not None:
                    scored = getattr(evidence, "scored", 0) or 0
                if scored < self.min_promotion_scored_decisions:
                    return StrategyLifecycleDecision(
                        strategy,
                        "PROBATION",
                        (
                            f"served its full {result.cumulative_cycles}-cycle probation "
                            f"budget without submitting an order and only {scored} scored "
                            f"decision(s), below the {self.min_promotion_scored_decisions} "
                            f"needed to judge it; returns to probation to be served again"
                        ),
                        update={"probation_restarts": strategy.probation_restarts + 1},
                    )
            if not clean_result:
                return None
            gate = self._promotion_evidence_gate(evidence)
            if gate is not None:
                return None
            return StrategyLifecycleDecision(
                strategy,
                "ACTIVE",
                (
                    f"probation completed on {result.cycles} cycles with "
                    f"{result.submitted_orders} submitted order(s) and decision "
                    "quality that cleared the evidence gate"
                ),
            )
        # A promoted strategy that has stopped acting is just as stuck as one
        # that never started. This used to be checked only during PROBATION.
        if self._is_degenerate_no_exploration(strategy, result):
            return StrategyLifecycleDecision(strategy, "PAUSED", "no exploration evidence over the evaluation window")
        return None

    def _evidence_rejection_reason(self, evidence: object | None) -> str | None:
        """Why this strategy's own recorded decisions retire it, or None.

        Strictly one thing: a verdict of REJECT. `INCONCLUSIVE` must never fire here. It
        means "cannot tell yet", and treating silence as failure is the error the admission
        gate made once already - a first-cycle candidate told INCONCLUSIVE came back paused,
        because silence was being read as a bad decision. A rule that retires on silence
        would empty the library.

        The counts go in the reason so the journal says what happened in numbers, rather than
        asserting that a strategy was bad.
        """
        if evidence is None:
            return None
        if getattr(evidence, "verdict", None) != "REJECT_POOR_DECISIONS":
            return None
        scored = getattr(evidence, "scored", 0) or 0
        correct = getattr(evidence, "correct_outcomes", None)
        ratio = getattr(evidence, "correct_outcome_ratio", None)
        detail = [f"{scored} scored decision(s)"]
        if correct is not None:
            detail.append(f"{correct} correct")
        if ratio is not None:
            detail.append(f"correct_outcome_ratio {float(ratio):.3f}")
        return (
            "offline validation rejected its own recorded decisions: "
            + ", ".join(detail)
        )

    def _promotion_evidence_gate(self, evidence: object | None) -> str | None:
        """Why this strategy may not be promoted, or None if it may.

        Returns a *reason* rather than a boolean so the lifecycle journal can say
        what is missing. A gate that can only say no leaves an operator - or a later
        reader of the journal - with a strategy stuck in probation and no account of
        why.

        Deliberately strict about the absent case. No evidence at all is treated as
        "not yet", never as "assumed fine": this is the direction that is safe, and
        it is the direction a previous version got wrong by defaulting to promotion.
        """
        if evidence is None:
            return "no offline validation evidence has been computed for it yet"
        verdict = getattr(evidence, "verdict", None)
        scored = getattr(evidence, "scored", 0) or 0

        # Volume is checked *before* the verdict. A PASS_SCREENED verdict carrying
        # three scored decisions promoted a strategy on the first version of this
        # gate, because the verdict short-circuited the count. The screen does not
        # issue such a verdict - it requires ten - so the two were believed to agree.
        # A gate that depends on an upstream invariant nobody documented is one
        # refactor away from promoting on three data points.
        if scored < self.min_promotion_scored_decisions:
            return (
                f"only {scored} scored decision(s), below the "
                f"{self.min_promotion_scored_decisions} needed to judge"
            )
        if verdict == "PASS_SCREENED":
            return None
        if verdict == "REJECT_POOR_DECISIONS":
            return "offline validation rejected its recorded decisions"
        return (
            f"offline validation verdict is {verdict!r}, which is not a pass; "
            "promotion requires clean attribution and decision quality that cleared the evidence gate"
        )

    def _is_degenerate_no_exploration(self, strategy: StrategySpec, result: StrategyResult) -> bool:
        """A tradable strategy that never tried to trade is not working.

        Previously guarded by `if strategy.kind != "FIXED_SIZE": return False`,
        which exempts every TREND_FOLLOW strategy, and by a
        `lifecycle == "PROBATION"` requirement that is permanently false once
        the strategy is promoted. The strategy holding the top score in the
        recorded run was a promoted TREND_FOLLOW, so both guards missed it.

        A candidate on probation is required to clear the *probation* budget, not
        `min_active_cycles`. Those were the same rule at two numbers - 13 guaranteed,
        5 judged - so a candidate with no signal on a quiet stretch was called degenerate
        at cycle 5, having had less than half the cycles it was promised and none of the
        chance to produce the ten informative decisions the screen needs. Twelve of the
        seventeen strategies ever paused here had attempted no trade at all.

        The budget is counted in `cumulative_cycles` rather than the windowed `cycles`,
        for the same reason `_needs_probation` counts it that way: `cycles` is the
        reflection window and tops out at 7 for any single strategy, so both thresholds
        were unreachable against it.

        A candidate's *attempts* are counted the same way. `trade_attempts` is also
        windowed, and on 2026-10-04 that misfired on the promotion path:
        `trend-follow-buy-010`, which had served 15 cycles, made one BUY in its lifetime
        and passed the screen on 10 scored decisions, was paused for "no exploration
        evidence" because its single BUY fell outside the last 50 records.
        """
        if strategy.kind == "HOLD_BASELINE" or strategy.lifecycle == "BASELINE":
            return False
        if result is None:
            return False
        if strategy.lifecycle == "PROBATION":
            return (
                result.cumulative_cycles >= _effective_probation_cycles(strategy, self.probation_cycles)
                and result.cumulative_trade_attempts == 0
            )
        return result.cycles >= self.min_active_cycles and result.trade_attempts == 0


class StrategySelector:
    """Pick one strategy for a cycle, probation first.

    `min_probation_cycles` is the number of selected cycles a candidate is guaranteed
    before the queue moves on, and it is set to what a candidate *needs* rather than
    to a round number. The offline screen refuses to judge a strategy below ten
    informative decisions, and a FIXED_SIZE produces them at an observed 0.75-0.91 per
    selected cycle - so 11 to 13 selected cycles. The budget was 3, which produced
    about two informative decisions against a gate of ten: every candidate was judged
    before it could be measured, and the screen returned INCONCLUSIVE for all of them.

    The cost is deliberate and was accepted rather than discovered. Probation has
    absolute priority in `select`, so a deeper budget takes cycles from whatever else
    is eligible. At 13, five tradeable candidates x 13 is 65 cycles - about one
    trading day at the observed 66 market-open cycles per day - during which the one
    ACTIVE strategy trades nothing. It is not a one-time cost: a newly admitted
    candidate re-enters probation and claims 13 cycles again, so at the current
    admission rate this is a standing claim of roughly 20-40% of throughput.

    What it buys is the only thing that has ever been missing. Zero trading
    strategies have passed the offline screen in this project's history, because none
    could reach its evidence gate; and the profit on record is 87.7% a single exit at
    one price, which is not evidence that any strategy has a repeatable edge. A day of
    the incumbent's throughput to find out whether anything else does is the trade.
    """

    def __init__(
        self,
        *,
        min_probation_cycles: int = PROBATION_CYCLES,
        exploration_floor_cycles: int = 5,
        incumbent_share: int = INCUMBENT_SHARE,
    ):
        self.min_probation_cycles = min_probation_cycles
        self.exploration_floor_cycles = exploration_floor_cycles
        self.incumbent_share = incumbent_share

    def select(
        self,
        strategies: list[StrategySpec],
        results: list[StrategyResult] | None = None,
        last_price: float | None = None,
        served: int | None = None,
        symbol: str | None = None,
    ) -> StrategySpec | None:
        """Pick the strategy to serve this cycle.

        `served` is the monotone count of service already served, and it is what the
        incumbent cadence is measured against. `None` derives it from `results`, which is
        what the first version did unconditionally - and that is the defect this parameter
        exists to fix. `cumulative_cycles` reaches the selector out of
        `reflection.json`, which is rewritten only on the reflection interval, so the sum
        was frozen for the whole 30-minute window and `served % incumbent_share == 0` was a
        constant condition across the ~6 cycles it covered. The rule stopped being a cadence
        and became a batch gate: every cycle in a qualifying window, or none. Measured live
        on 2026-10-05, `served` was 146, `146 % 5 == 1`, and the incumbent was selected 0
        times in 8 cycles.

        The caller that knows the per-cycle count passes it. The default keeps the old
        derivation so every existing caller and test means exactly what it meant before.
        """
        eligible = [
            strategy
            for strategy in strategies
            if strategy.enabled and strategy.lifecycle not in {"PAUSED", "RETIRED"}
        ]
        # And it has to be a strategy that covers the symbol this cycle is about.
        #
        # This check did not exist. Every strategy in the library declared `symbols=('SPY',)`
        # while the daemon rotated ten symbols - the configured six plus `attention_slots` of the
        # broker's most-active names - so a SPY-anchored TREND_FOLLOW was selected for BIL, TLT,
        # XLB, XLE, XLF, SOXS, NOK, BITO and ONDS cycles and evaluated at 6.65, not 777. Its
        # reference band is SPY terms; against 91.50 it has no meaning, and the executor's own
        # coverage check then declined the cycle with "snapshot symbol is outside strategy
        # universe". Measured on 2026-10-12: **238 of the day's 266 service cycles (89%) were a
        # strategy evaluated against a symbol it does not cover.**
        #
        # Nothing was lost money-wise - every one of those 238 cycles returned HOLD, and Guardian
        # would have reviewed an order anyway. What was lost is the cycle budget, and with it
        # most of the evidence the system was built to collect. The same defect read as
        # "no exploration evidence" and paused strategies that had never been run on their own
        # market at all: `fixed-size-probe-0001` was served 180 cycles, effectively none of them
        # on SPY, and paused for producing no orders. It also decided which candidates looked
        # actionable, since `_declared_actions` is priced on the cycled symbol - which is why 16
        # candidates had never been served once and why one monopolised the queue.
        #
        # `None` keeps the old behaviour so every existing caller and test means what it meant.
        if symbol is not None:
            eligible = [strategy for strategy in eligible if symbol in (strategy.symbols or ())]
        if not eligible:
            return None

        result_by_id = {result.strategy_id: result for result in results or []}
        tradable = [strategy for strategy in eligible if strategy.kind != "HOLD_BASELINE" and strategy.lifecycle != "BASELINE"]
        # A promoted strategy that never trades has not been promoted.
        #
        # Measured on the live library: the probation queue is non-empty on 5.6e-05 of
        # cycles at a steady-state backlog of 13 with a 53% actionable fraction, and the
        # queue cannot be drained because serving a candidate is what lowers the backlog,
        # which is what reopens admission. So the one ACTIVE strategy was selected 0 times
        # in the 146 cycles after it was promoted, and promotion had no consequence.
        #
        # Reserved rather than reordered. Serving the incumbent first would fund
        # exploitation entirely from discovery; the share leaves four fifths of throughput
        # with probation, which is enough for the incumbent to open and close lots (35
        # lots came from 62 orders over 1179 cycles) while the admission cap added for
        # the opposite reason keeps doing its job.
        #
        # Counted on `cumulative_cycles`, which is the journal's own monotone count of
        # service served, so the cadence is stateless: nothing to persist, nothing to
        # reset, and it cannot drift from the record. It is deliberately *not* the
        # windowed count - that is the instrument that made probation unfinishable twice.
        if served is None:
            served = sum(r.cumulative_cycles for r in results or [])
        if (
            self.incumbent_share > 0
            and served % self.incumbent_share == 0
            and last_price is not None
        ):
            actionable_incumbents = [
                strategy
                for strategy in tradable
                if strategy.lifecycle == "ACTIVE" and self._declared_actions(strategy, last_price)
            ]
            if actionable_incumbents:
                return sorted(
                    actionable_incumbents, key=lambda s: (s.created_at, s.strategy_id)
                )[0]
        probation = [strategy for strategy in tradable if self._needs_probation(strategy, result_by_id.get(strategy.strategy_id))]
        # A candidate that cannot trade at this price would spend the cycle on a HOLD.
        #
        # The queue is oldest-first, so it is the one place in this method that is blind
        # to whether a strategy can act: argmax over scores naturally avoids a strategy
        # that has never traded, while the queue serves whatever has been waiting
        # longest. Measured on the live library, 9 of the 15 probation candidates could
        # not have fired anywhere in the recent price range (759.37-772.39) because
        # their trigger band contains it, so those cycles could produce nothing at any
        # queue depth. Filtering them is therefore what makes the budget mean anything:
        # at 13 cycles per candidate, a budget spent on dormant candidates would buy
        # nothing, and this filter keeps all 13 on candidates that can use them.
        #
        # `_declared_actions` is the same predicate the admission gate uses to refuse a
        # TREND_FOLLOW anchored so close to spot that its band swallows the price, so the
        # two agree by construction rather than by two implementations agreeing. It is
        # price-dependent and reversible: when the market leaves the band the strategy
        # becomes selectable again. Nothing is retired here.
        actionable = [
            strategy for strategy in probation if self._declared_actions(strategy, last_price)
        ]
        if actionable:
            # Fair rotation, but a strategy that supplies a capability the library
            # otherwise lacks is not an interchangeable peer. Curriculum builds a
            # SELL strategy precisely because the library could not sell, and then
            # a strict oldest-first queue defers exercising it behind five
            # near-duplicate BUY strategies - three probation cycles each, about
            # 105 minutes at the shipped 5-minute interval. A capability the
            # library is otherwise missing has no other route to being tried, so it
            # is served first, and only then does the queue return to oldest-first.
            unexercised = self._uncovered_capabilities(tradable, last_price)
            if unexercised:
                for strategy in sorted(actionable, key=lambda s: (s.created_at, s.strategy_id)):
                    if self._supplies_capability(strategy, unexercised, last_price):
                        return strategy
            return sorted(actionable, key=lambda strategy: (strategy.created_at, strategy.strategy_id))[0]

        candidates = tradable or eligible
        # Same reasoning as the probation queue, applied to the path it falls through
        # to. Without this, skipping an untradeable probation queue buys nothing: the
        # argmax below has no score to separate the candidates yet, `max` returns the
        # first of equals, and the untradeable strategy is served anyway.
        #
        # Falls back to the unfiltered list when nothing can act, because an empty
        # candidate set would raise rather than trade. Skipping must never become
        # stopping.
        actionable_candidates = [
            strategy for strategy in candidates if self._declared_actions(strategy, last_price)
        ]
        if actionable_candidates:
            candidates = actionable_candidates
        scores = {result.strategy_id: result.score for result in results or []}
        # A candidate counts as explored only if it has a history that shows it
        # tried. Having no result at all is unevaluated, not explored - otherwise
        # a brand-new strategy suppresses the floor and the argmax falls back to
        # a stale score.
        explored = [
            s for s in candidates
            if (result := result_by_id.get(s.strategy_id)) is not None and result.trade_attempts > 0
        ]
        if not explored and self._exploration_floor_engaged(result_by_id):
            probe = self._probe_strategy(candidates)
            if probe is not None:
                return probe
        return max(candidates, key=lambda strategy: scores.get(strategy.strategy_id, 0.0))

    def _exploration_floor_engaged(self, result_by_id: dict[str, StrategyResult]) -> bool:
        """Only take over once there is a real window to have learned from.

        With no history at all the agent has no basis for scoring anything, and
        waiting for a score it can never earn is how the previous version
        latched. Once several full windows have passed with zero attempts
        anywhere, a bounded probe is the correct research move.
        """
        results = list(result_by_id.values())
        if not results:
            return False
        return any(r.cycles >= self.exploration_floor_cycles for r in results)

    def _probe_strategy(self, candidates: list[StrategySpec]) -> StrategySpec | None:
        """Smallest, most predictable BUY, so the cost of evidence is bounded.

        Preference order: an explicit FIXED_SIZE buy, then anything else that
        buys. Never a SELL: there is no position evidence to sell, and an
        unhedged short is not a probe. A TREND_FOLLOW spec has no `action` key,
        so its direction is implied by price versus reference_price and may be a
        SELL - it is only eligible when its parameters say so explicitly.
        """
        buys = [s for s in candidates if _is_buy_strategy(s)]
        if not buys:
            return None
        return min(buys, key=lambda s: (0 if s.kind == "FIXED_SIZE" else 1, _probe_quantity(s), s.created_at, s.strategy_id))

    @staticmethod
    def _declared_actions(strategy: StrategySpec, last_price: float | None = None) -> set[str]:
        """The actions a strategy can express.

        With a real price, coverage is what the strategy would actually emit right
        now. A TREND_FOLLOW derives its side from price, so it covers both actions
        only in the abstract: the live one is anchored to a June reference of 735.01
        and SPY trades at 767, so it emits BUY and would keep emitting BUY while
        price stays above 727.6. Counting it as an exit is what let the library
        report SELL as covered while being unable to sell - the same
        nominal-versus-executable error already fixed in the curriculum.
        """
        if strategy.kind == "HOLD_BASELINE":
            return set()
        if strategy.kind == "TREND_FOLLOW":
            if last_price is None:
                return {"BUY", "SELL"}
            produced = _produced_action(strategy, last_price)
            return {produced} if produced else set()
        if strategy.kind == "RULE":
            # Which side fires depends on recent prices the probe does not have, so a RULE
            # declares both of its mapped actions, like an unpriced TREND_FOLLOW.
            mapped = {str(strategy.parameters.get(k, "")).upper() for k in ("when_above", "when_below")}
            return mapped & {"BUY", "SELL"}
        action = str(strategy.parameters.get("action", "")).upper()
        return {action} if action in {"BUY", "SELL"} else set()

    @classmethod
    def _uncovered_capabilities(
        cls, strategies: list[StrategySpec], last_price: float | None = None
    ) -> set[str]:
        """Actions the whole library expresses exactly once, or not at all.

        A capability with several routes has other chances to be tried. One with a
        single route - or none - does not, and that is the strategy the queue was
        about to keep deferring.

        **Counted over strategies that can actually be served.** It used to count the
        whole library, so `PAUSED` and `RETIRED` strategies counted as routes for
        actions the system cannot currently express. Measured on 2026-10-06, the first
        live session after execution was enabled: `SELL` counted 5 routes, of which
        four were unservable -

            fixed-size-sell-001           RETIRED
            fixed-size-sell-005           PAUSED   (2026-10-02, error rate)
            fixed-size-sell-006           PAUSED   (2026-10-02, error rate)
            trend-follow-sell-002         PAUSED   (2026-09-29, no exploration evidence)
            fixed-size-sell-20260724-001  PROBATION   <- the only real route

        so `SELL` did not read as uncovered, the single real route was never preferred
        over older HOLD-only candidates, and the position could not be reduced at all -
        the agent could not buy because the cap forbids it and would not serve the only
        thing it could sell. Same shape as `probation_backlog` in `b86990b`: one
        predicate applied to a different population on each side.

        `enabled` is honoured too, for the same reason - a disabled strategy is not a
        route.

        Deliberately *not* filtered by `_needs_probation`: a candidate past its budget is
        on its way to ACTIVE and remains a genuine route. The defect was about lifecycles
        that cannot be served at all.
        """
        counts: dict[str, int] = {"BUY": 0, "SELL": 0}
        for strategy in strategies:
            if not strategy.enabled or strategy.lifecycle in {"PAUSED", "RETIRED"}:
                continue
            for action in cls._declared_actions(strategy, last_price):
                counts[action] = counts.get(action, 0) + 1
        return {action for action, count in counts.items() if count <= 1}

    @classmethod
    def _supplies_capability(
        cls, strategy: StrategySpec, uncovered: set[str], last_price: float | None = None
    ) -> bool:
        return bool(cls._declared_actions(strategy, last_price) & uncovered)

    def _needs_probation(self, strategy: StrategySpec, result: StrategyResult | None) -> bool:
        """Has this candidate had its probation budget yet?

        Measured against `cumulative_cycles` - cycles this strategy has been selected
        for across the whole journal - and not `cycles`, which counts only the
        reflection window. The window is 50 records shared by everything that traded in
        it and currently tops out at 7 for any one strategy, so a 13-cycle budget
        compared against it can never be met. That made probation endless: candidates
        never left the queue, the queue never emptied, and because the queue has
        absolute priority the one ACTIVE strategy was selected 0 times in the 146
        cycles after its promotion.
        """
        if strategy.lifecycle != "PROBATION":
            return False
        if result is None:
            return True
        # Each return to probation grants one further budget, because `cumulative_cycles`
        # is journal-derived and monotone - it cannot be reset by the transition, so a
        # returned strategy would read as budget-spent forever. That was measured
        # immediately after the return was introduced (2026-10-06): the strategy was
        # correctly transitioned back to PROBATION and `_needs_probation` still answered
        # false, so the selector still would not serve it.
        #
        # The grant is capped at `MAX_PROBATION_RESTARTS`. Unscaled, it outran the evidence
        # it was trying to buy: the required budget grows 13 cycles per restart while service
        # accrues at best 1 cycle per opportunity, so a strategy restarted more than a handful
        # of times could never leave the queue and held it against every other candidate. The
        # lifecycle gate this queue feeds is the flat `PROBATION_CYCLES`, so the two answers
        # to "has this candidate had its budget" disagreed - and only the queue's answer had
        # any effect on whether a verdict was ever reached. Capped, both read the same number
        # and both are finite.
        base_budget = _effective_probation_cycles(strategy, self.min_probation_cycles)
        ceiling = self.min_probation_cycles * (1 + MAX_PROBATION_RESTARTS)
        granted = min(
            ceiling,
            base_budget * (1 + min(strategy.probation_restarts, MAX_PROBATION_RESTARTS)),
        )
        return result.cumulative_cycles < granted


class StrategyExecutor:
    def decide(
        self,
        strategy: StrategySpec,
        snapshot: DataSnapshot,
        prices: Sequence[float] | None = None,
    ) -> TradeDecision:
        from autopoiesis.learning_evidence import capture

        decision = self._decide(strategy, snapshot, prices)
        return decision.model_copy(update={
            "strategy_id": strategy.strategy_id, "strategy_provenance": capture(strategy),
        })

    def _decide(
        self, strategy: StrategySpec, snapshot: DataSnapshot,
        prices: Sequence[float] | None = None,
    ) -> TradeDecision:
        """`prices` are earlier observed prices, oldest first, ending before `snapshot`.

        Only a RULE reads them; the other kinds ignore them.
        """
        if snapshot.symbol not in strategy.symbols:
            return self._hold(snapshot, strategy, "snapshot symbol is outside strategy universe")
        if strategy.kind == "RULE":
            return self._rule(strategy, snapshot, prices or ())

        if strategy.kind == "HOLD_BASELINE":
            return self._hold(snapshot, strategy, "hold baseline")
        if strategy.kind == "FIXED_SIZE":
            return self._fixed_size(strategy, snapshot)
        if strategy.kind == "TREND_FOLLOW":
            return self._trend_follow(strategy, snapshot)
        return self._hold(snapshot, strategy, "unsupported strategy kind")

    def _rule(
        self, strategy: StrategySpec, snapshot: DataSnapshot, prices: Sequence[float]
    ) -> TradeDecision:
        p = strategy.parameters
        lookback = int(p["lookback"])
        value = rule_signal([*prices, snapshot.last_price], str(p["signal"]), lookback)
        if value is None:
            return self._hold(snapshot, strategy, f"fewer than {lookback} bars of history")
        threshold = float(p["threshold_pct"])
        if value > threshold:
            action = str(p["when_above"]).upper()
        elif value < -threshold:
            action = str(p["when_below"]).upper()
        else:
            return self._hold(snapshot, strategy, f"{p['signal']} {value:+.3f}% inside +/-{threshold}%")
        if action == "HOLD":
            return self._hold(snapshot, strategy, f"{p['signal']} {value:+.3f}% maps to HOLD")
        quantity = int(p["quantity"])
        if action in {"BUY", "SHORT"}:
            # The same entry cap FIXED_SIZE applies: bounds opening risk, never an exit.
            quantity = max(0, min(quantity, int(strategy.max_position_value // snapshot.last_price)))
            if quantity <= 0:
                return self._hold(snapshot, strategy, "position size is zero after risk cap")
        return TradeDecision(
            symbol=snapshot.symbol, action=cast("Action", action), quantity=quantity,
            confidence=float(p["confidence"]),
            rationale=f"strategy:{strategy.strategy_id} {p['signal']} {value:+.3f}% vs +/-{threshold}%",
            strategy_id=strategy.strategy_id,
        )

    def _fixed_size(self, strategy: StrategySpec, snapshot: DataSnapshot) -> TradeDecision:
        # `TradeDecision.action` is a Literal, so pydantic rejects an action this
        # strategy never declared. Validating here instead would duplicate that
        # rule in a second place; the cast only records that the check exists.
        action = cast("Action", str(strategy.parameters["action"]).upper())
        quantity = int(strategy.parameters["quantity"]) if action != "HOLD" else 0
        if action == "BUY":
            # The cap bounds new exposure, so it applies to entries only. Applying
            # it to a SELL meant a strategy whose max_position_value was below the
            # share price could never exit: the cap zeroed the quantity and the
            # exit was silently rewritten to HOLD, and a larger exit was silently
            # truncated. A limit on opening risk must never be a reason to stay in
            # the position. Guardian still bounds the SELL by real holdings.
            max_quantity = int(strategy.max_position_value // snapshot.last_price)
            quantity = max(0, min(quantity, max_quantity))
            if quantity <= 0:
                return self._hold(snapshot, strategy, "position size is zero after risk cap")
        return TradeDecision(
            symbol=snapshot.symbol,
            action=action,
            quantity=quantity,
            confidence=float(strategy.parameters["confidence"]),
            rationale=f"strategy:{strategy.strategy_id} fixed size",
            strategy_id=strategy.strategy_id,
        )

    def _trend_follow(self, strategy: StrategySpec, snapshot: DataSnapshot) -> TradeDecision:
        reference_price = float(strategy.parameters["reference_price"])
        threshold_pct = float(strategy.parameters["threshold_pct"])
        quantity = int(strategy.parameters["quantity"])
        max_quantity = int(strategy.max_position_value // snapshot.last_price)
        quantity = max(0, min(quantity, max_quantity))

        if quantity <= 0:
            return self._hold(snapshot, strategy, "position size is zero after risk cap")
        action: Action
        if snapshot.last_price >= reference_price * (1 + threshold_pct):
            action = "BUY"
        elif snapshot.last_price <= reference_price * (1 - threshold_pct):
            action = "SELL"
        else:
            action = "HOLD"
            quantity = 0

        return TradeDecision(
            symbol=snapshot.symbol,
            action=action,
            quantity=quantity,
            confidence=float(strategy.parameters["confidence"]),
            rationale=f"strategy:{strategy.strategy_id} trend follow vs {reference_price}",
            strategy_id=strategy.strategy_id,
        )

    def _hold(self, snapshot: DataSnapshot, strategy: StrategySpec, reason: str) -> TradeDecision:
        return TradeDecision(
            symbol=snapshot.symbol,
            action="HOLD",
            quantity=0,
            confidence=0.0,
            rationale=f"strategy:{strategy.strategy_id} {reason}",
            strategy_id=strategy.strategy_id,
        )


def _is_buy_strategy(strategy: StrategySpec) -> bool:
    action = str(strategy.parameters.get("action", "")).upper()
    if action:
        return action == "BUY"
    # A TREND_FOLLOW spec carries no `action`. Its direction is implied by price
    # versus reference_price, so it is only an explicit buy if it says so.
    return str(strategy.parameters.get("direction", "")).upper() == "BUY"


def _probe_quantity(strategy: StrategySpec) -> int:
    for key in ("quantity", "shares"):
        value = strategy.parameters.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return max(1, int(value))
    return 1


def rule_signal(prices: Sequence[float], signal: str, lookback: int) -> float | None:
    """A RULE's signal at the last price; None without `lookback` + 1 prices.

    return_over_n: percent change from the price `lookback` bars ago.
    price_vs_sma: percent distance of the last price from the mean of the `lookback` bars before it.
    z_score: standard deviations of the last price from the mean of the `lookback` bars before it.
    vol_adj_return: cumulative return over `lookback` bars divided by realized volatility over the
    same window (dimensionless signal-to-noise ratio).
    Pure, so the live executor and the research backtest compute the same number from the same prices.
    """
    if len(prices) < lookback + 1 or prices[-1] <= 0:
        return None
    last = prices[-1]
    if signal == "return_over_n":
        base = prices[-1 - lookback]
        return (last / base - 1.0) * 100.0 if base > 0 else None
    if signal == "price_vs_sma":
        window = prices[-1 - lookback:-1]
        base = sum(window) / len(window)
        return (last / base - 1.0) * 100.0 if base > 0 else None
    if signal == "z_score":
        window = prices[-1 - lookback:-1]
        mean = sum(window) / len(window)
        variance = sum((x - mean) ** 2 for x in window) / len(window)
        stdev = math.sqrt(variance)
        return (last - mean) / stdev if stdev > 0 else 0.0
    if signal == "vol_adj_return":
        span = prices[-1 - lookback:]
        if any(p <= 0 for p in span):
            return None
        rets = [span[i + 1] / span[i] - 1.0 for i in range(lookback)]
        vol = math.sqrt(sum(r * r for r in rets) / len(rets)) * math.sqrt(lookback)
        cum_ret = span[-1] / span[0] - 1.0
        return cum_ret / vol if vol > 0 else 0.0
    return None


def _produced_action(strategy: StrategySpec, last_price: float) -> str | None:
    """The action this strategy would emit at `last_price`, or None if it holds.

    Only the strategy's own sizing and threshold logic is consulted. Guardian is
    not simulated: it stays authoritative at execution time, and the selector is
    deciding what to exercise, not what would be approved.
    """
    from autopoiesis.models import AccountSnapshot, DataSnapshot

    try:
        symbol = strategy.symbols[0]
        snapshot = DataSnapshot(
            symbol=symbol,
            timestamp=datetime.now(tz=timezone.utc),
            market_open=True,
            last_price=last_price,
            source="selector_capability_probe",
            account=AccountSnapshot(
                equity=0.0, cash=0.0, buying_power=0.0, portfolio_value=0.0, daily_loss=0.0
            ),
        )
        decision = StrategyExecutor().decide(strategy, snapshot)
    except Exception:
        return None
    return decision.action if decision.action in {"BUY", "SELL"} else None


def behavioural_signature(strategy: StrategySpec) -> tuple | None:
    """What a strategy would actually do, or None if it cannot be reduced to one.

    Two strategies with the same signature emit the same order on the same
    snapshot, so keeping both is a zoo rather than an ensemble. `name` and
    `confidence` are excluded: the first is cosmetic and the second is an admission
    gate that every admitted strategy has already passed, and neither changes the
    action or the quantity.

    TREND_FOLLOW used to return None, on the grounds that its side is derived from
    the price at decision time and so could not be compared without a snapshot. The
    consequence was that *no* TREND_FOLLOW was ever compared to *any* other one: 12
    of them sat in the registry and the zoo check was blind to all of it. Three were
    exact duplicates - `trend-follow-20260611-001/-002/-003` shared
    reference_price 100.0, threshold 0.02 and quantity 1, and `-004/-005` shared
    150.0 and 0.01.

    The side being dynamic does not make two strategies uncomparable, because the
    *rule* is fully determined by the declared parameters: the same reference, the
    same threshold and the same quantity produce the same action on every snapshot.
    So the signature is built from those, and `confidence` is still excluded for the
    same reason as above - it is an admission gate, not a behaviour.
    """
    if strategy.kind == "HOLD_BASELINE":
        return ("HOLD_BASELINE", tuple(sorted(strategy.symbols)))
    if strategy.kind == "TREND_FOLLOW":
        reference = strategy.parameters.get("reference_price")
        threshold = strategy.parameters.get("threshold_pct")
        quantity = strategy.parameters.get("quantity")
        if not (is_number(reference) and is_number(threshold) and is_number(quantity)):
            return None
        return (
            strategy.kind,
            tuple(sorted(strategy.symbols)),
            round(float(reference), 6),
            round(float(threshold), 6),
            int(quantity),
            round(float(strategy.max_position_value), 2),
        )
    if strategy.kind == "RULE":
        p = strategy.parameters
        return (
            strategy.kind,
            tuple(sorted(strategy.symbols)),
            str(p.get("signal")),
            int(p.get("lookback", 0) or 0),
            round(float(p.get("threshold_pct", 0) or 0), 6),
            str(p.get("when_above", "")).upper(),
            str(p.get("when_below", "")).upper(),
            int(p.get("quantity", 0) or 0),
            round(float(strategy.max_position_value), 2),
        )
    action = str(strategy.parameters.get("action", "")).upper()
    if action not in {"BUY", "SELL", "SHORT", "COVER", "HOLD"}:
        return None
    return (
        strategy.kind,
        tuple(sorted(strategy.symbols)),
        action,
        int(strategy.parameters.get("quantity", 0) or 0),
        round(float(strategy.max_position_value), 2),
    )
