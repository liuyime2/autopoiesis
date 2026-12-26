"""The stage that decides whether a candidate deserved to trade at all.

The objective's loop names `hypothesis -> candidate -> offline validation ->
shadow/probation -> live validation`. The middle stage did not exist: a candidate
went straight from admission into PROBATION and then traded real (paper) orders,
with the Guardian as the only gate.

The obvious way to build it - replay the strategy's own rule against historical
prices - would have been theatre, and it is worth recording why. In this system a
strategy is *not an executable rule*. ``parameters["action"]`` is never checked on
the execution path, and TREND_FOLLOW's ``reference_price``/``threshold_pct`` are
read only by validation and admission, never at trade time: the selected strategy
is handed to the model as context and the model decides. So a rule-replay would
have graded a rule the live system never runs, and would have produced a confident
number about the wrong object.

What is real is the decision the strategy actually produced. When a strategy is
selected, the system acts, and every action has since been scored by
`counterfactual.py` against the first real broker quote at or after the horizon.
That is a genuine offline screen over genuine recorded behaviour: it cannot be
fitted, there is no rule to overfit, and every number traces to a journalled row.

Three properties keep it honest:

* **It can only reject.** Promotion to ACTIVE still requires prospective live
  cycles through probation. This stage never promotes anything, so a favourable
  backtest - or a favourable screen - cannot short-circuit live evidence.

* **It cannot manufacture evidence.** Verdicts come from journalled rows, and a
  candidate with too few scored decisions returns
  ``INCONCLUSIVE_INSUFFICIENT_EVIDENCE`` rather than a pass. With the live journal
  most candidates are exactly that, which is the truthful answer and is the reason
  this is a screen and not a gate that decides.

* **It is after cost**, because the verdicts it reads were computed after cost.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from autopoiesis import coerce

#: A candidate needs this many *informative* decisions before its record can say
#: anything at all. Below it, silence is the honest answer.
DEFAULT_MIN_SCORED_DECISIONS = 10


#: A strategy whose recorded decisions were right less often than this is
#: rejected. The bar is deliberately low: this filters the clearly bad, it is not
#: a claim about which strategy is best.
DEFAULT_MIN_GOOD_HOLD_RATIO = 0.5

#: Scored *trades* a candidate needs before a pass may license it to add. A hold that is followed by
#: a fall is "right", so a strategy that rarely acts can pass on holds alone (2026-10-31:
#: `trend-follow-20260824-001`, 43 right holds, no trades). This is the smaller of the two guards; the
#: one that mattered for the TLT accumulation is MIN_SCREEN_DAYS below.
MIN_TRADE_EVIDENCE = 5

#: Distinct trading days a pass must rest on. Decisions inside one day are not independent: they
#: share that day's market, and the day-adjusted gate already removes the day's base rate but then
#: counted every cycle as a separate observation. Measured 2026-10-31: `trend-follow-tlt-buy-001`
#: passed with 86 scored decisions (72 right, se 0.048) that came from 125 cycles on **8** days, and
#: then bought TLT 28 times in a week, 216 -> 249 shares. Ten days is the fewest that makes a
#: day-level standard error mean something; below it the verdict is INCONCLUSIVE.
MIN_SCREEN_DAYS = 10
#: A day-adjusted margin this close to zero is zero: floating-point residue is not skill.
MARGIN_ZERO = 1e-9
#: The screen runs again on every new day, so each threshold has to hold over all those looks.
#: Measured 2026-11-26 on synthetic no-skill records over 31 recorded SPY days
#: (docs/evidence/gate_calibration/2026-11-26-sequential/): at 1.645 and 2.0 a no-skill record
#: passed at some look 6-10% of the time and was rejected 8-11%; at these values 2.5-4.0% and
#: 1.1-2.3%. Recall at half skill falls from 56% to 37%. A longer history means more looks.
PASS_SE_MULTIPLE = 2.0
REJECT_SE_MULTIPLE = 2.58

PASS_SCREENED = "PASS_SCREENED"
REJECT_POOR_DECISIONS = "REJECT_POOR_DECISIONS"
INCONCLUSIVE = "INCONCLUSIVE_INSUFFICIENT_EVIDENCE"

# Re-exported, not redeclared: this was the third hand-written copy of the verdict set,
# and it had drifted from `calibration`'s. See `counterfactual` for the account.
from autopoiesis.counterfactual import (
    DEFAULT_DEAD_BAND_PCT,
    FALSE_TRADE,
    GOOD_HOLD,
    GOOD_TRADE,
    INFORMATIVE,
    MISSED_ALPHA,
    NEUTRAL,
)


@dataclass(frozen=True)
class DecisionRecord:
    """One recorded decision and the verdict that was scored against it later."""

    cycle_id: str
    action: str
    verdict: str
    net_return_pct: float | None
    #: The trading day the decision was made on, ISO date. None for a row recorded before
    #: rows carried a decision time.
    day: str | None = None
    #: True when the verdict is on the rule's recorded action, which need not have been
    #: filled (the model may have overridden it). Graded like any other; a correct trade is
    #: counted in `shadow_good_trades` so it is not reported as an executed fill.
    paired: bool = False


@dataclass
class OfflineValidationResult:
    strategy_id: str
    verdict: str
    reason: str
    decisions: int = 0
    scored: int = 0
    good_holds: int = 0
    missed_alpha: int = 0
    false_trades: int = 0
    good_trades: int = 0
    neutral: int = 0
    good_hold_ratio: float | None = None
    mean_net_pct: float | None = None
    #: What a decision of the same action on the same days would have scored on average,
    #: from the day's direction alone - see `day_direction`. None when a scored decision has
    #: no day or no base rate, which leaves the raw gate in force.
    expected_ratio: float | None = None
    #: `correct_outcome_ratio - expected_ratio`: skill beyond what the market handed out.
    day_margin: float | None = None
    #: Standard error of `day_margin` under "no skill", for the rejection threshold.
    day_margin_se: float | None = None
    #: Cluster-robust standard error with days as clusters, for the pass threshold.
    day_margin_se_clustered: float | None = None
    #: Correct trades graded on the rule's action (`DecisionRecord.paired`). Kept apart from
    #: `good_trades` so a hypothetical trade is never reported as a fill, and still correct.
    shadow_good_trades: int = 0
    cycles: list[str] = field(default_factory=list)

    @property
    def rejected(self) -> bool:
        return self.verdict == REJECT_POOR_DECISIONS

    @property
    def correct_outcomes(self) -> int:
        """Scored decisions that went the right way, whichever action was taken.

        `good_hold_ratio` is `good_holds / scored`, which for a strategy that only trades
        is zero by construction - a filled order is never a hold. Reading the pass
        condition off that ratio therefore made passing impossible for any trader, which
        is the same selection inversion the `in_flight_order` defect had one level down:
        the instrument rewarded not acting and could not register acting well.
        """
        return self.good_holds + self.good_trades + self.shadow_good_trades

    @property
    def correct_outcome_ratio(self) -> float:
        return round(self.correct_outcomes / self.scored, 6) if self.scored else 0.0

    def to_payload(self) -> dict:
        return {
            "strategy_id": self.strategy_id,
            "verdict": self.verdict,
            "reason": self.reason,
            "decisions": self.decisions,
            "scored": self.scored,
            "good_holds": self.good_holds,
            "missed_alpha": self.missed_alpha,
            "false_trades": self.false_trades,
            "good_trades": self.good_trades,
            "shadow_good_trades": self.shadow_good_trades,
            "neutral": self.neutral,
            "good_hold_ratio": self.good_hold_ratio,
            "mean_net_pct": self.mean_net_pct,
            "expected_ratio": self.expected_ratio,
            "day_margin": self.day_margin,
            "day_margin_se": self.day_margin_se,
            "day_margin_se_clustered": self.day_margin_se_clustered,
        }

    @classmethod
    def from_payload(cls, strategy_id: str, payload: dict, where: str) -> OfflineValidationResult:
        """The inverse of `to_payload`, kept beside it so the two cannot drift.

        The daemon used to rebuild this by hand and left out `good_trades`, `neutral` and
        `mean_net_pct`, so on that path `correct_outcome_ratio` read as `good_holds / scored`
        and a trading strategy's RETIRED reason understated how often it had been right.
        """
        def count(name: str) -> int:
            return coerce.field_int(payload.get(name), f"{where}.{name}")

        return cls(
            strategy_id=strategy_id,
            verdict=str(payload.get("verdict", "")),
            reason=str(payload.get("reason", "")),
            decisions=count("decisions"),
            scored=count("scored"),
            good_holds=count("good_holds"),
            missed_alpha=count("missed_alpha"),
            false_trades=count("false_trades"),
            good_trades=count("good_trades"),
            shadow_good_trades=count("shadow_good_trades"),
            neutral=count("neutral"),
            good_hold_ratio=coerce.field_float(payload.get("good_hold_ratio"), f"{where}.good_hold_ratio"),
            mean_net_pct=coerce.field_float(payload.get("mean_net_pct"), f"{where}.mean_net_pct"),
            expected_ratio=coerce.field_float(payload.get("expected_ratio"), f"{where}.expected_ratio"),
            day_margin=coerce.field_float(payload.get("day_margin"), f"{where}.day_margin"),
            day_margin_se=coerce.field_float(payload.get("day_margin_se"), f"{where}.day_margin_se"),
            day_margin_se_clustered=coerce.field_float(payload.get("day_margin_se_clustered"), f"{where}.day_margin_se_clustered"),
        )


def collect_decisions(
    counterfactual_events: Iterable[object],
    strategy_id: str,
    *, strategy=None,
) -> list[DecisionRecord]:
    """Pull this strategy's decisions and verdicts out of the journalled rows.

    The latest event wins per cycle, so a re-run supersedes its own earlier
    result rather than being double-counted. The journal is the only source; this
    recomputes nothing, so the screen cannot disagree with what was recorded.
    """
    latest: dict[str, DecisionRecord] = {}
    from autopoiesis.learning_evidence import row_eligible

    for event in counterfactual_events:
        payload = coerce.field_dict(coerce.field_of(event, "payload"), "event.payload")
        for row in coerce.field_dict_tuple(payload.get("rows"), "payload.rows"):
            cycle_id = coerce.field_str(row.get("cycle_id"), "row.cycle_id")
            if not cycle_id:
                continue
            if coerce.field_str(row.get("strategy_id"), "row.strategy_id") != strategy_id:
                latest.pop(cycle_id, None)
                continue
            if not row_eligible(row, strategy):
                latest.pop(cycle_id, None)
                continue
            decided_at = row.get("decided_at")
            # A strategy is judged on what its own rule decided. Where the cycle recorded the
            # rule's action, its verdict is the rule's: a model override is the model's
            # decision, measured as such (`override_value_pct`), and must not be charged to -
            # or credited to - the strategy it overrode. That is also what stops a HOLD that
            # vetoed this strategy's SELL from being graded as the strategy's HOLD.
            rule_action = row.get("rule_action")
            rule_verdict = row.get("rule_verdict")
            paired = bool(rule_action) and bool(rule_verdict)
            latest[cycle_id] = DecisionRecord(
                cycle_id=cycle_id,
                action=coerce.field_str(rule_action if paired else row.get("action"), "row.action"),
                verdict=coerce.field_str(rule_verdict if paired else row.get("verdict"), "row.verdict"),
                net_return_pct=coerce.field_float(row.get("net_return_pct"), "row.net_return_pct"),
                day=str(decided_at)[:10] if decided_at else None,
                paired=paired,
            )
    return [latest[key] for key in sorted(latest)]


def screen_index(
    counterfactual_events: Iterable[object],
) -> tuple[list[dict[str, object]], dict[str, list[dict[str, object]]]]:
    """The rows a screen pass needs, read once: every one, and those of each strategy.

    Both are shaped as events, so `day_direction` takes the first and `collect_decisions` an entry
    of the second and each returns what it returns for the whole history. A pass used to hand both
    the whole history for every strategy. Measured 2026-12-25: 244,670 journalled rows (18,995
    after this) times 247 strategies times two took 523 s, on the thread that trades.

    Kept per cycle *and* symbol, because `day_direction` skips other symbols' rows before it looks
    for the latest; in order of last appearance, because the latest row of a cycle decides whose
    it is.
    """
    latest: dict[tuple[str, str | None], dict] = {}
    for event in counterfactual_events:
        payload = coerce.field_dict(coerce.field_of(event, "payload"), "event.payload")
        for row in coerce.field_dict_tuple(payload.get("rows"), "payload.rows"):
            cycle_id = coerce.field_str(row.get("cycle_id"), "row.cycle_id")
            if not cycle_id:
                continue
            symbol = row.get("symbol")
            key = (cycle_id, None if symbol is None else str(symbol).upper())
            latest.pop(key, None)
            latest[key] = row
    owner = {cycle_id: row for (cycle_id, _), row in latest.items()}
    by_strategy: dict[str, list[dict]] = {}
    for row in owner.values():
        strategy_id = coerce.field_str(row.get("strategy_id"), "row.strategy_id")
        if strategy_id:
            by_strategy.setdefault(strategy_id, []).append(row)
    return (
        [{"payload": {"rows": list(latest.values())}}],
        {sid: [{"payload": {"rows": rows}}] for sid, rows in by_strategy.items()},
    )


def day_direction(
    counterfactual_events: Iterable[object],
    *,
    dead_band_pct: float = DEFAULT_DEAD_BAND_PCT,
    symbol: str | None = None,
) -> dict[str, float]:
    """Per trading day, the share of the market's 24-hour moves that rose.

    Every verdict is a one-share probe over the next 24 hours, so on a day the market rose
    every BUY is right and every HOLD and SELL wrong, whoever made it. Measured on the live
    journal on 2026-10-07: on 9 of 13 days this share was 0.0-0.04 or 0.98-1.0, and each
    strategy's raw ratio sat within about 0.12 of what its days alone predicted. A raw ratio
    is therefore mostly a record of which days a strategy happened to trade on; this is the
    base rate it has to be read against.

    Read from each row's `net_return_pct` - the probe's move, which depends on the price and
    not on the decision - over every cycle that day, whatever its action or strategy. The
    first version derived it from verdicts instead, which made it a statement about the
    decisions being graded: with one strategy on a day, the strategy was measured against
    itself and its margin was zero by construction. Moves inside the dead band say nothing
    and are left out, as they are from the verdicts. Latest row per cycle.
    """
    latest: dict[str, tuple[str, float]] = {}
    from autopoiesis.learning_evidence import row_eligible

    for event in counterfactual_events:
        payload = coerce.field_dict(coerce.field_of(event, "payload"), "event.payload")
        for row in coerce.field_dict_tuple(payload.get("rows"), "payload.rows"):
            if symbol is not None:
                row_symbol = row.get("symbol")
                if row_symbol is not None and str(row_symbol).upper() != str(symbol).upper():
                    continue
            cycle_id = coerce.field_str(row.get("cycle_id"), "row.cycle_id")
            if not row_eligible(row):
                latest.pop(cycle_id, None)
                continue
            decided_at = row.get("decided_at")
            net = coerce.field_float(row.get("net_return_pct"), "row.net_return_pct")
            if cycle_id and decided_at and net is not None:
                latest[cycle_id] = (str(decided_at)[:10], net)
    totals: dict[str, list[int]] = {}
    for day, net in latest.values():
        if abs(net) > dead_band_pct:
            entry = totals.setdefault(day, [0, 0])
            entry[0] += 1
            entry[1] += 1 if net > 0 else 0
    return {day: up / total for day, (total, up) in totals.items()}


def _expected_correct(action: str, p_up: float) -> float:
    """How often a decision with no skill is right on a day whose up-share is `p_up`."""
    # A COVER is a buy and a SHORT a sell: each is right when the price goes its way.
    return p_up if action in {"BUY", "COVER"} else 1.0 - p_up


def validate(
    decisions: Iterable[DecisionRecord],
    *,
    strategy_id: str,
    min_scored: int = DEFAULT_MIN_SCORED_DECISIONS,
    min_good_hold_ratio: float = DEFAULT_MIN_GOOD_HOLD_RATIO,
    day_up: dict[str, float] | None = None,
    min_trades: int = MIN_TRADE_EVIDENCE,
) -> OfflineValidationResult:
    """`_screen`, then the rule that a pass must rest on scored trades as well as scored holds."""
    result = _screen(
        decisions, strategy_id=strategy_id, min_scored=min_scored,
        min_good_hold_ratio=min_good_hold_ratio, day_up=day_up,
    )
    trades = result.good_trades + result.shadow_good_trades + result.false_trades
    if result.verdict == PASS_SCREENED and trades < min_trades:
        result.verdict = INCONCLUSIVE
        result.reason = (
            f"{result.reason}; but only {trades} of the {result.scored} scored decisions were trades "
            f"(a pass that may license adding needs {min_trades}): this is how good its holds were, "
            f"not how good its buys would be"
        )
    return result


def _screen(
    decisions: Iterable[DecisionRecord],
    *,
    strategy_id: str,
    min_scored: int = DEFAULT_MIN_SCORED_DECISIONS,
    min_good_hold_ratio: float = DEFAULT_MIN_GOOD_HOLD_RATIO,
    day_up: dict[str, float] | None = None,
) -> OfflineValidationResult:
    """Screen a candidate on the decisions it has actually produced.

    With `day_up` (see `day_direction`) covering every day the strategy was scored on, the
    gate reads skill beyond the day rather than the raw ratio: PASS when the strategy did at
    least as well as a decision of the same action on the same days would have by default,
    REJECT only when it did worse by more than `REJECT_SE_MULTIPLE` standard errors (the larger
    of the per-decision and the across-days one), INCONCLUSIVE between. A PASS further needs the
    margin to clear `PASS_SE_MULTIPLE` across-days standard errors.
    Otherwise the raw-ratio gate applies, and the reason says so.

    Scored means the counterfactual reached a verdict: a hold before a fall, a hold
    before a rally, or a filled order that lost. PENDING and GAP rows are excluded
    because they say nothing about whether the decision was right.
    """
    records = list(decisions)
    result = OfflineValidationResult(
        strategy_id=strategy_id, verdict=INCONCLUSIVE, reason="", decisions=len(records)
    )
    if not records:
        result.reason = (
            "no recorded decisions for this strategy, so there is nothing to "
            "validate; this is a first-cycle candidate"
        )
        return result

    neutral = [d for d in records if d.verdict == NEUTRAL]
    result.neutral = len(neutral)
    # NEUTRAL is excluded from the ratio on purpose. It means the move did not
    # clear the cost, so the decision taught us nothing either way - it is
    # silence, not evidence of a bad decision. Counting it as a failure rejected
    # tiny-fixed-size-001 on 15 neutral decisions, and that strategy is the
    # largest PnL contributor on record (+362.66).
    scored = [d for d in records if d.verdict in INFORMATIVE]
    result.scored = len(scored)
    result.cycles = [d.cycle_id for d in records]
    for record in scored:
        if record.verdict == GOOD_HOLD:
            result.good_holds += 1
        elif record.verdict == MISSED_ALPHA:
            result.missed_alpha += 1
        elif record.verdict == FALSE_TRADE:
            result.false_trades += 1
        elif record.verdict == GOOD_TRADE:
            if getattr(record, "paired", False):
                result.shadow_good_trades += 1
            else:
                result.good_trades += 1

    nets = [d.net_return_pct for d in scored if d.net_return_pct is not None]
    if nets:
        result.mean_net_pct = round(sum(nets) / len(nets), 6)

    if result.scored < min_scored:
        extra = (
            f"; a further {result.neutral} moved less than cost and so say nothing"
            if result.neutral
            else ""
        )
        result.reason = (
            f"only {result.scored} informative decision(s) out of "
            f"{result.decisions}, below the {min_scored} needed to say anything; "
            f"not a pass and not a rejection{extra}"
        )
        return result

    # One bar, on correct outcomes, whatever action produced them. The comment above
    # already stated the intent - "so a strategy cannot buy a good ratio by trading
    # constantly and luckily" - and the ratio is what expresses it.
    #
    # There used to be a second, independent test above this one:
    #
    #     if result.false_trades:
    #         return REJECT_POOR_DECISIONS
    #
    # It tested for the *presence* of a losing fill rather than its weight, and the
    # ratio was still applied afterwards, so it only ever removed strategies that had
    # already cleared the ratio bar. Over the 13 strategies on this journal with >=10
    # scored decisions it rejected exactly three, and every one of them was a trader
    # with a good ratio:
    #
    #     tiny-fixed-size-001   0.857   3 losing of 21   broker-verified +362.66
    #     fixed-size-buy-001    0.762   3 losing of 21   16 profitable fills
    #     fixed-size-sell-005   0.583   5 losing of 12
    #
    # The champion of the whole system was rejected by the evidence gate for having lost
    # three times out of twenty-one, which is what a 0.857 correct-outcome ratio means.
    # Nothing is admitted here that the ratio would not admit: the passing set becomes
    # exactly "correct-outcome ratio >= 0.5", which is the sentence the code already
    # claimed to implement.
    result.good_hold_ratio = round(result.good_holds / result.scored, 6)

    # Every scored decision needs its day's base rate. One day is enough: the base rate is
    # computed over every strategy's outcomes that day, not this strategy's alone, so it is
    # not the strategy measured against itself.
    if day_up is not None and all(d.day in day_up for d in scored):
        return _day_adjusted_verdict(result, scored, day_up)

    if result.correct_outcome_ratio < min_good_hold_ratio:
        result.verdict = REJECT_POOR_DECISIONS
        lost = (
            f", {result.false_trades} of them filled trades that lost money"
            if result.false_trades
            else ""
        )
        result.reason = (
            f"only {result.correct_outcomes} of {result.scored} scored decisions went "
            f"the right way ({result.good_holds} correct hold(s), "
            f"{result.good_trades} profitable fill(s){_shadow(result)}{lost}; ratio "
            f"{result.correct_outcome_ratio:.3f} < {min_good_hold_ratio:.2f})"
        )
        return result

    result.verdict = PASS_SCREENED
    holds = f"{result.good_holds} correct hold(s)"
    trades = f", {result.good_trades} profitable fill(s)" if result.good_trades else ""
    trades += _shadow(result)
    lost = f"{result.false_trades} were losing trades" if result.false_trades else "none were losing trades"
    result.reason = (
        f"{result.correct_outcomes} of {result.scored} scored decisions went the right "
        f"way ({holds}{trades}) and {lost}; a screen, not a promotion"
    )
    return result


def _shadow(result: OfflineValidationResult) -> str:
    """The correct trades that were graded on the rule's action, for a reason string."""
    n = result.shadow_good_trades
    return f", {n} shadow trade(s) right" if n else ""


def _day_adjusted_verdict(
    result: OfflineValidationResult,
    scored: list[DecisionRecord],
    day_up: dict[str, float],
    min_days: int = MIN_SCREEN_DAYS,
) -> OfflineValidationResult:
    expectations = [_expected_correct(d.action, day_up[d.day or ""]) for d in scored]
    n = len(scored)
    expected = sum(expectations) / n
    # Unrounded: the 6-decimal ratio left a residue of +2.9e-7 on a record that was exactly as
    # good as its days, and with no spread across days that residue cleared the pass threshold.
    margin = result.correct_outcomes / n - expected
    se = (sum(p * (1.0 - p) for p in expectations) ** 0.5) / n
    # How many days the scored decisions come from. The standard error above treats every cycle as
    # an independent observation, and cycles inside a day share a market.
    days = len({d.day for d in scored})
    # Cluster-robust standard error with days as clusters: a zero-skill strategy can
    # otherwise pass, or be rejected, on what is really one good or bad day.
    # Each day contributes its
    # own margin; the se is the standard deviation of those day-level margins.
    by_day: dict[str, list[DecisionRecord]] = {}
    for d in scored:
        by_day.setdefault(d.day or "", []).append(d)
    day_margins = []
    for day, ds in by_day.items():
        day_n = len(ds)
        day_correct = sum(1 for x in ds if x.verdict in {GOOD_HOLD, GOOD_TRADE})
        day_ratio = day_correct / day_n
        day_expected = sum(_expected_correct(x.action, day_up[x.day or ""]) for x in ds) / day_n
        day_margins.append(day_ratio - day_expected)
    if len(day_margins) >= 2:
        import statistics
        se_clustered = statistics.stdev(day_margins) / (len(day_margins) ** 0.5)
    else:
        se_clustered = se
    result.expected_ratio = round(expected, 6)
    result.day_margin = round(margin, 6)
    result.day_margin_se = round(se, 6)
    result.day_margin_se_clustered = round(se_clustered, 6)
    summary = (
        f"{result.correct_outcomes} of {result.scored} right against {expected * result.scored:.1f} "
        f"expected from the days alone (margin {margin:+.3f}, se {se:.3f} over {days} day(s))"
        f"{_shadow(result)}"
    )
    if se == 0.0:
        # Every decision fell on days that went entirely one way, so the days decided every
        # outcome and the record says nothing about the rule. Not a pass: passing on this
        # would promote a strategy for having traded on the right days.
        result.reason = f"{summary}: the days decided every outcome, so this says nothing"
    elif margin < -REJECT_SE_MULTIPLE * max(se, se_clustered):
        # REJECT retires the strategy for good, so it has to clear the wider of the two
        # errors: cycles inside a day share a market and are not independent.
        result.verdict = REJECT_POOR_DECISIONS
        result.reason = (
            f"{summary}: worse than its days by more than {REJECT_SE_MULTIPLE} standard errors "
            f"(across days {se_clustered:.3f})"
        )
    elif margin >= 0 and days < min_days:
        result.reason = (
            f"{summary}: decisions on {days} day(s) are not {result.scored} independent observations, "
            f"and a pass needs {min_days} days; neither a pass nor a rejection yet"
        )
    elif margin >= -MARGIN_ZERO and (margin - PASS_SE_MULTIPLE * se_clustered) <= MARGIN_ZERO:
        result.reason = (
            f"{summary}: margin {margin:+.3f} does not clear {PASS_SE_MULTIPLE} * se_clustered "
            f"{se_clustered:.3f}; not skill, just noise"
        )
    elif margin >= 0:
        result.verdict = PASS_SCREENED
        result.reason = f"{summary}: no worse than its days; a screen, not a promotion"
    else:
        result.reason = (
            f"{summary}: below its days but within noise, so neither a pass nor a rejection"
        )
    return result
