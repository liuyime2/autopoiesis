from datetime import datetime, timezone

from autopoiesis.guardian import Guardian
from autopoiesis.models import StrategyResult, StrategySpec
from autopoiesis.strategy_admission import StrategyAdmission
from autopoiesis.strategy_engine import StrategyLibrary


def make_spec(*, strategy_id="test-strat", symbols=("SPY",), max_position_value=500, kind="FIXED_SIZE", quantity=1, action="BUY", reference_price=100):
    params = {}
    if kind == "FIXED_SIZE":
        params = {"action": action, "quantity": quantity, "confidence": 0.8}
    if action == "HOLD":
        params["quantity"] = 0
    if kind == "TREND_FOLLOW":
        params = {"reference_price": reference_price, "threshold_pct": 0.02, "quantity": quantity, "confidence": 0.8}
    return StrategySpec(
        strategy_id=strategy_id,
        name="Test Strategy",
        kind=kind,
        symbols=symbols,
        parameters=params,
        max_position_value=max_position_value,
        enabled=True,
        created_at=datetime(2026, 6, 10, 12, 0, tzinfo=timezone.utc),
        rationale="test",
    )


def admission_fixture(tmp_path):
    library = StrategyLibrary(tmp_path / "strategies")
    guardian = Guardian(allowlist={"SPY"}, max_position_value=1_000, max_daily_loss=500)
    return library, StrategyAdmission(guardian=guardian, strategy_library=library)


def admit_baseline(library, admission):
    result = admission.admit(make_spec(strategy_id="baseline", max_position_value=1, kind="HOLD_BASELINE"))
    assert result.accepted is True
    assert library.load("baseline").lifecycle == "BASELINE"


def test_strategy_admission_starts_with_hold_baseline(tmp_path):
    library, admission = admission_fixture(tmp_path)

    trading = admission.admit(make_spec(strategy_id="too-early"))
    baseline = admission.admit(make_spec(strategy_id="baseline", max_position_value=1, kind="HOLD_BASELINE"))

    assert trading.accepted is False
    assert "HOLD_BASELINE" in trading.reason
    assert baseline.accepted is True
    assert library.load("baseline").lifecycle == "BASELINE"


def test_strategy_admission_saves_guardian_approved_strategy_after_baseline(tmp_path):
    library, admission = admission_fixture(tmp_path)
    admit_baseline(library, admission)

    result = admission.admit(make_spec(strategy_id="approved"))

    assert result.accepted is True
    assert result.strategy_id == "approved"
    assert library.load("approved").strategy_id == "approved"
    assert library.load("approved").lifecycle == "PROBATION"


def test_strategy_admission_rejects_non_allowlisted_strategy_after_progression(tmp_path):
    library, admission = admission_fixture(tmp_path)
    admit_baseline(library, admission)

    result = admission.admit(make_spec(strategy_id="bad-symbol", symbols=("TSLA",)))

    assert result.accepted is False
    assert "allowlist" in result.reason
    assert [strategy.strategy_id for strategy in library.list()] == ["baseline"]


def test_strategy_admission_rejects_strategy_over_hard_limit_after_progression(tmp_path):
    library, admission = admission_fixture(tmp_path)
    admit_baseline(library, admission)

    result = admission.admit(make_spec(strategy_id="too-large", max_position_value=5_000))

    assert result.accepted is False
    assert "hard limit" in result.reason
    assert [strategy.strategy_id for strategy in library.list()] == ["baseline"]


def test_strategy_admission_rejects_duplicate_strategy_id(tmp_path):
    library, admission = admission_fixture(tmp_path)
    admit_baseline(library, admission)
    original = make_spec(strategy_id="duplicate", max_position_value=500)
    changed = make_spec(strategy_id="duplicate", max_position_value=900)

    first = admission.admit(original)
    second = admission.admit(changed)

    assert first.accepted is True
    assert second.accepted is False
    assert "already exists" in second.reason
    assert library.load("duplicate").max_position_value == 500


def test_strategy_admission_requires_tiny_fixed_size_first(tmp_path):
    library, admission = admission_fixture(tmp_path)
    admit_baseline(library, admission)

    trend = admission.admit(make_spec(strategy_id="trend", kind="TREND_FOLLOW"))
    large_fixed = admission.admit(make_spec(strategy_id="large-fixed", kind="FIXED_SIZE", quantity=2))
    tiny_fixed = admission.admit(make_spec(strategy_id="tiny-fixed", kind="FIXED_SIZE", quantity=1))

    assert trend.accepted is False
    assert "first trading skill" in trend.reason
    assert large_fixed.accepted is False
    assert "tiny exposure" in large_fixed.reason
    assert tiny_fixed.accepted is True
    assert library.load("tiny-fixed").lifecycle == "PROBATION"


def test_strategy_admission_allows_trend_after_fixed_size(tmp_path):
    library, admission = admission_fixture(tmp_path)
    admit_baseline(library, admission)
    fixed = admission.admit(make_spec(strategy_id="tiny-fixed", kind="FIXED_SIZE", quantity=1))

    trend = admission.admit(make_spec(strategy_id="trend", kind="TREND_FOLLOW", quantity=1))

    assert fixed.accepted is True
    assert trend.accepted is True
    assert library.load("trend").lifecycle == "PROBATION"


def test_strategy_admission_rejects_non_exploratory_first_fixed_size(tmp_path):
    library, admission = admission_fixture(tmp_path)
    admit_baseline(library, admission)

    result = admission.admit(make_spec(strategy_id="hold-fixed", kind="FIXED_SIZE", action="HOLD", quantity=0))

    assert result.accepted is False
    assert "tiny exposure" in result.reason


def test_strategy_admission_rejects_duplicate_trend_follow_params(tmp_path):
    library, admission = admission_fixture(tmp_path)
    admit_baseline(library, admission)
    assert admission.admit(make_spec(strategy_id="tiny-fixed", kind="FIXED_SIZE", quantity=1)).accepted is True
    assert admission.admit(make_spec(strategy_id="trend-a", kind="TREND_FOLLOW", quantity=1, reference_price=100)).accepted is True

    duplicate = admission.admit(make_spec(strategy_id="trend-b", kind="TREND_FOLLOW", quantity=1, reference_price=100))
    distinct = admission.admit(make_spec(strategy_id="trend-c", kind="TREND_FOLLOW", quantity=1, reference_price=101))

    assert duplicate.accepted is False
    assert "duplicate TREND_FOLLOW" in duplicate.reason
    assert distinct.accepted is True


def _queued_candidate(library, strategy_id, *, lifecycle="PROBATION", quantity=1,
                      created_at="2026-06-10T12:00:00+00:00"):
    """Write a strategy straight into the library, as a previous admission would have.

    `quantity` varies so a newcomer under test is not refused as a behavioural twin
    first, which would mask the rule being tested.
    """
    library.save(
        make_spec(strategy_id=strategy_id, quantity=quantity).model_copy(
            update={
                "lifecycle": lifecycle,
                "created_at": datetime.fromisoformat(created_at),
            }
        )
    )


def _served(strategy_id, cumulative):
    return StrategyResult(
        strategy_id=strategy_id,
        cycles=3,
        cumulative_cycles=cumulative,
        submitted_orders=1,
        rejected_orders=0,
        errors=0,
        score=0.5,
        evaluated_at=datetime.now(tz=timezone.utc),
        trade_attempts=1,
    )


def test_a_candidate_is_refused_when_the_probation_queue_is_already_full(tmp_path):
    """The gate's other refusals are all candidate-intrinsic; this one is about capacity.

    716 market-open cycles could serve about 51 candidates and 68 were admitted, so the
    queue grew by 17 - and 7 were admitted across a weekend, when there is no market
    and therefore no capacity at all. Because `select` serves probation first and only
    considers the incumbent otherwise, a candidate that cannot be served is a claim on
    the cycles the one ACTIVE strategy needs.
    """
    library, admission = admission_fixture(tmp_path)
    admit_baseline(library, admission)
    admission.max_probation_queue = 3
    for i in range(3):
        _queued_candidate(library, f"queued-{i}")
    results = [_served(f"queued-{i}", 0) for i in range(3)]

    result = admission.admit(make_spec(strategy_id="newcomer", quantity=7), results)

    assert result.accepted is False
    assert "probation" in result.reason
    assert "3 candidate(s)" in result.reason
    assert library.list() == sorted(library.list(), key=lambda s: s.strategy_id)
    assert not library.exists("newcomer")


def test_a_candidate_is_admitted_one_below_the_cap(tmp_path):
    """So the rule cannot pass by refusing everything."""
    library, admission = admission_fixture(tmp_path)
    admit_baseline(library, admission)
    admission.max_probation_queue = 3
    for i in range(2):
        _queued_candidate(library, f"queued-{i}")
    results = [_served(f"queued-{i}", 0) for i in range(2)]

    result = admission.admit(make_spec(strategy_id="newcomer", quantity=7), results)

    assert result.accepted is True


def test_a_candidate_that_has_served_its_budget_does_not_hold_the_queue(tmp_path):
    """The backlog is the population still owed service, not the count of PROBATION files.

    A candidate that has served `PROBATION_CYCLES` leaves the queue while its lifecycle
    still reads PROBATION, so counting files would pin the backlog at every candidate
    ever admitted and the gate could never reopen.
    """
    from autopoiesis.strategy_engine import PROBATION_CYCLES

    library, admission = admission_fixture(tmp_path)
    admit_baseline(library, admission)
    admission.max_probation_queue = 1
    _queued_candidate(library, "served-its-budget")
    _queued_candidate(library, "paused-not-queued", lifecycle="PAUSED")
    _queued_candidate(library, "retired-not-queued", lifecycle="RETIRED")

    served = [_served("served-its-budget", PROBATION_CYCLES)]

    assert admission.probation_backlog(served) == 0
    result = admission.admit(make_spec(strategy_id="newcomer", quantity=7), served)
    assert result.accepted is True


def test_a_fresh_library_refuses_nothing_for_capacity(tmp_path):
    _library, admission = admission_fixture(tmp_path)

    result = admission.admit(make_spec(strategy_id="first", max_position_value=1, kind="HOLD_BASELINE"))

    assert result.accepted is True
    assert "probation" not in result.reason


def _trend_follow(library, strategy_id, *, reference_price, threshold_pct,
                  lifecycle="PROBATION", quantity=1):
    """Write a queued TREND_FOLLOW straight into the library, as admission would.

    `make_spec` hardcodes `threshold_pct` to 0.02 and does not take a lifecycle, and the
    property under test is exactly which thresholds put the price inside the band - so this
    writes the spec the way `_queued_candidate` does, through `model_copy`.
    """
    spec = make_spec(strategy_id=strategy_id, kind="TREND_FOLLOW",
                     reference_price=reference_price, quantity=quantity).model_copy(
        update={
            "lifecycle": lifecycle,
            "parameters": {
                "reference_price": reference_price,
                "threshold_pct": threshold_pct,
                "quantity": quantity,
                "confidence": 0.8,
            },
        }
    )
    library.save(spec)
    return spec


def test_a_candidate_that_cannot_act_does_not_hold_the_capacity_budget(tmp_path):
    """The selector filters non-actionable candidates before serving them, so one that
    cannot emit an order at this price is never served and can never spend the 13 cycles
    it is holding.

    Measured on the live library: 14 candidates in probation short of budget, of which 6
    could not act at SPY 769.72 - TREND_FOLLOW strategies whose trigger band brackets the
    market, all admitted the day before `26c341d` began refusing that shape. They were a
    standing claim on 78 cycles that could never be spent, and since the backlog gates
    admission they also helped refuse new candidates (24 refusals citing "17 candidate(s)
    are in probation").

    The predicate is `_declared_actions`, shared with the selector and with
    `_reference_price_rejection_reason`, so the two agree by construction.
    """
    library, admission = admission_fixture(tmp_path)
    admission.set_market_prices({"SPY": 100.0})

    # A band of 99..101 brackets the price exactly, so it can only ever HOLD.
    _trend_follow(library, "banded", reference_price=100.0, threshold_pct=0.01)
    library.save(make_spec(strategy_id="actable").model_copy(update={"lifecycle": "PROBATION"}))

    assert admission.probation_backlog() == 1, "the banded candidate is not in the queue"
    assert admission.dormant_probation() == 1


def test_a_dormant_candidate_returns_to_the_queue_when_the_market_leaves_its_band(tmp_path):
    """Reversible by design, and the reason nothing is retired here.

    `StrategySelector` treats dormancy as price-dependent and reversible: "when the market
    leaves the band the strategy becomes selectable again. Nothing is retired here." The
    budget count has to behave the same way, or a temporary condition would cost a
    candidate its queue position permanently.
    """
    library, admission = admission_fixture(tmp_path)
    _trend_follow(library, "banded", reference_price=100.0, threshold_pct=0.01)

    admission.set_market_prices({"SPY": 100.0})
    assert admission.probation_backlog() == 0, "inside the band: not queued"
    assert admission.dormant_probation() == 1

    # 105 is outside [99.00, 101.00], so the rule can act.
    admission.set_market_prices({"SPY": 105.0})
    assert admission.probation_backlog() == 1, "outside the band: queued again"
    assert admission.dormant_probation() == 0

    assert library.exists("banded"), "nothing was retired or deleted"


def test_without_a_market_price_the_backlog_counts_every_candidate(tmp_path):
    """Missing data degrades to the permissive side, never the blocking one.

    The class already takes this position for the reference-price checks - "the checks are
    skipped rather than guessed" - and refusing admission because no price was available
    would be a worse failure than counting too many.
    """
    library, admission = admission_fixture(tmp_path)
    _trend_follow(library, "banded", reference_price=100.0, threshold_pct=0.01)
    library.save(make_spec(strategy_id="actable").model_copy(update={"lifecycle": "PROBATION"}))

    assert admission.probation_backlog() == 2
    assert admission.dormant_probation() == 0, "dormancy is unknowable without a price"


def test_the_capacity_refusal_names_both_the_queued_and_the_dormant_counts(tmp_path):
    """Otherwise "14 candidates in probation" beside a backlog of 8 is unexplainable."""
    library, admission = admission_fixture(tmp_path)
    admission.set_market_prices({"SPY": 100.0})
    _trend_follow(library, "banded", reference_price=100.0, threshold_pct=0.01)
    admission.max_probation_queue = 1
    for i in range(2):
        library.save(make_spec(strategy_id=f"queued-{i}").model_copy(
            update={"lifecycle": "PROBATION", "quantity": 3 + i}
        ))

    backlog, dormant = admission.probation_backlog(), admission.dormant_probation()
    reason = admission._capacity_rejection_reason(
        backlog, dormant=dormant, total=backlog + dormant
    )

    assert reason is not None
    assert f"{backlog} candidate(s)" in reason
    assert "further candidate(s) in probation cannot act" in reason
    assert str(backlog + dormant) in reason.replace(" further", f" ({dormant}) further"), (
        "the total must be recoverable from the message"
    )


def _rule(strategy_id, symbol, *, lookback=60, signal="return_over_n"):
    return StrategySpec(
        strategy_id=strategy_id, name="Rule", kind="RULE", symbols=(symbol,),
        parameters={
            "signal": signal, "lookback": lookback, "threshold_pct": 0.003,
            "when_above": "BUY", "when_below": "SELL", "quantity": 1, "confidence": 0.8,
        },
        max_position_value=500, enabled=True,
        created_at=datetime(2026, 11, 7, 12, 0, tzinfo=timezone.utc), rationale="test",
    )


def _permission_fixture(tmp_path, **kwargs):
    library = StrategyLibrary(tmp_path / "strategies")
    guardian = Guardian(
        allowlist={"SPY", "TLT", "XLB", "XLE", "QQQ"}, max_position_value=1_000, max_daily_loss=500,
    )
    admission = StrategyAdmission(guardian=guardian, strategy_library=library, **kwargs)
    admit_baseline(library, admission)
    return library, admission


def test_the_sleeve_symbol_and_hold_only_symbols_are_refused_and_others_admitted(tmp_path):
    _, admission = _permission_fixture(tmp_path, core_sleeve_symbol="SPY", hold_only_symbols=["TLT"])

    spy = admission.admit(make_spec(strategy_id="spy", symbols=("SPY",)))
    tlt = admission.admit(make_spec(strategy_id="tlt", symbols=("TLT",)))
    xlb = admission.admit(make_spec(strategy_id="xlb", symbols=("XLB",)))

    assert spy.accepted is False and "core sleeve" in spy.reason
    assert tlt.accepted is False and "hold-only" in tlt.reason
    assert xlb.accepted is True


def test_spy_is_admissible_when_no_sleeve_owns_it(tmp_path):
    _, admission = _permission_fixture(tmp_path, core_sleeve_symbol="")

    assert admission.admit(make_spec(strategy_id="spy", symbols=("SPY",))).accepted is True


def test_a_symbol_outside_the_admissible_set_is_refused_with_the_set_named(tmp_path):
    _, admission = _permission_fixture(tmp_path, admissible_symbols=["XLB", "XLE"])

    qqq = admission.admit(make_spec(strategy_id="qqq", symbols=("QQQ",)))

    assert qqq.accepted is False
    assert "XLB, XLE" in qqq.reason


def test_a_hold_baseline_is_exempt_from_symbol_ownership(tmp_path):
    """A baseline never trades, and a fresh library's first admission is one, on SPY."""
    library = StrategyLibrary(tmp_path / "strategies")
    guardian = Guardian(allowlist={"SPY"}, max_position_value=1_000, max_daily_loss=500)
    admission = StrategyAdmission(
        guardian=guardian, strategy_library=library, core_sleeve_symbol="SPY", admissible_symbols=[],
    )

    admit_baseline(library, admission)


def test_admissible_strategy_symbols_removes_what_other_paths_own():
    from types import SimpleNamespace

    from autopoiesis.strategy_admission import admissible_strategy_symbols

    live = SimpleNamespace(
        symbols=("SPY", "BIL", "TLT", "XLB", "XLE", "XLF"),
        allowlist=frozenset({"SPY", "BIL", "TLT", "XLB", "XLE", "XLF", "QQQ", "NVDA"}),
        hold_only_symbols=frozenset({"TLT"}), sleeve_symbol="SPY", sleeve_enabled=True,
    )
    no_sleeve = SimpleNamespace(**{**vars(live), "sleeve_enabled": False})

    # Configured symbols first (in order), then the rest of the allowlist; sleeve, hold-only and
    # cash ETFs are never in it.
    assert admissible_strategy_symbols(live) == ("XLB", "XLE", "XLF", "NVDA", "QQQ")
    assert admissible_strategy_symbols(no_sleeve) == ("SPY", "XLB", "XLE", "XLF", "NVDA", "QQQ")


def test_a_third_live_member_of_one_rule_family_is_refused(tmp_path):
    """Seven SPY return_over_n rules differing only in lookback were one hypothesis."""
    library, admission = _permission_fixture(tmp_path)
    library.save(make_spec(strategy_id="probe", symbols=("XLB",)).model_copy(update={"lifecycle": "PROBATION"}))
    assert admission.admit(_rule("xlb-rv60", "XLB", lookback=60)).accepted is True
    assert admission.admit(_rule("xlb-rv66", "XLB", lookback=66)).accepted is True

    third = admission.admit(_rule("xlb-rv72", "XLB", lookback=72))
    other_symbol = admission.admit(_rule("xle-rv72", "XLE", lookback=72))

    assert third.accepted is False
    assert "xlb-rv60" in third.reason and "xlb-rv66" in third.reason
    assert other_symbol.accepted is True


def test_a_retired_member_does_not_hold_a_family_slot(tmp_path):
    library, admission = _permission_fixture(tmp_path)
    library.save(make_spec(strategy_id="probe", symbols=("XLB",)).model_copy(update={"lifecycle": "PROBATION"}))
    for sid, lookback in (("old-1", 55), ("old-2", 58)):
        library.save(_rule(sid, "XLB", lookback=lookback).model_copy(update={"lifecycle": "RETIRED"}))

    assert admission.admit(_rule("xlb-rv60", "XLB", lookback=60)).accepted is True


def test_dormancy_is_judged_at_each_candidates_own_price(tmp_path):
    """A TREND_FOLLOW anchored near XLB's price must not be judged at SPY's."""
    library = StrategyLibrary(tmp_path / "strategies")
    guardian = Guardian(allowlist={"SPY", "XLB"}, max_position_value=1_000, max_daily_loss=500)
    admission = StrategyAdmission(guardian=guardian, strategy_library=library)
    xlb = make_spec(strategy_id="tf-xlb", symbols=("XLB",), kind="TREND_FOLLOW", reference_price=52.0)
    library.save(xlb.model_copy(update={"lifecycle": "PROBATION"}))

    admission.set_market_prices({"SPY": 737.0, "XLB": 52.1})
    at_own_price = (admission.probation_backlog(), admission.dormant_probation())
    admission.set_market_prices({"SPY": 737.0})
    without_its_price = (admission.probation_backlog(), admission.dormant_probation())

    # 52.1 is inside XLB's +-2% band around 52.0: dormant at its own price. At SPY's 737 it
    # would have been counted as servable (a BUY far above the band).
    assert at_own_price == (0, 1)
    assert without_its_price == (1, 0)


def test_unservable_core_sleeve_symbol_does_not_hold_probation_capacity(tmp_path):
    """Strategies on a symbol owned by CoreSleeve are unservable and must not hold queue budget."""
    library, admission = _permission_fixture(tmp_path, core_sleeve_symbol="SPY")
    library.save(_rule("rule-spy-zombie", "SPY").model_copy(update={"lifecycle": "PROBATION"}))
    library.save(_rule("rule-xlb-live", "XLB").model_copy(update={"lifecycle": "PROBATION"}))

    assert admission.probation_backlog() == 1
    assert admission.dormant_probation() == 0
