"""The v5 cross-sectional candidates. All panels here are synthetic (labelled)."""
from __future__ import annotations

import math
import random

from autopoiesis.research import xsection


def _panel(returns: dict[str, list[float]]) -> dict:
    n = len(next(iter(returns.values())))
    return {"returns": returns, "first": dict.fromkeys(returns, 0), "calendar": list(range(n)),
            "grid": [0], "members": [sorted(returns)]}


def test_no_score_reads_a_return_at_or_after_its_session():
    rng = random.Random(5)
    base = {f"S{i}": [rng.gauss(0, 0.02) for _ in range(400)] for i in range(20)}  # synthetic
    t = 300
    for name in xsection.CANDIDATES:
        before = xsection.selector(name, _panel(base))(t, sorted(base))
        changed = {s: r[:t] + [rng.gauss(0, 0.5) for _ in r[t:]] for s, r in base.items()}  # synthetic future
        after = xsection.selector(name, _panel(changed))(t, sorted(base))
        assert before == after, name


def test_each_score_holds_the_half_it_names():
    t = 300
    up = [0.002] * t  # synthetic: steady winner
    down = [-0.002] * t  # synthetic: steady loser
    quiet = [0.0005 if i % 2 else -0.0005 for i in range(t)]  # synthetic: low volatility
    loud = [0.03 if i % 2 else -0.03 for i in range(t)]  # synthetic: high volatility
    p = _panel({"UP": up, "DOWN": down})
    assert xsection.selector("MOM_12_1", p)(t, ["DOWN", "UP"]) == ["UP"]
    assert xsection.selector("REV_1M", p)(t, ["DOWN", "UP"]) == ["DOWN"]
    q = _panel({"QUIET": quiet, "LOUD": loud})
    assert xsection.selector("LOWVOL_3M", q)(t, ["LOUD", "QUIET"]) == ["QUIET"]


def test_a_name_without_enough_history_is_not_selected():
    t = 300
    p = _panel({"NEW": [0.01] * t, "OLD": [0.0] * t})  # synthetic
    p["first"]["NEW"] = 100  # 200 sessions of its own history, MOM_12_1 needs 252
    assert xsection.selector("MOM_12_1", p)(t, ["NEW", "OLD"]) == ["OLD"]


def _tool():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
    import run_xsection_v5

    return run_xsection_v5


def _registered(tmp_path, name):
    import shutil
    from pathlib import Path

    spec = tmp_path / name
    shutil.copy(Path(__file__).resolve().parents[2] / "docs/research/specs" / name, spec)
    return spec, tmp_path / "registry", tmp_path / "out"


def test_v6_look1_refuses_an_unregistered_spec_and_a_second_open(tmp_path):
    import pytest

    from autopoiesis.research import prereg

    tool = _tool()
    spec, registry, out = _registered(tmp_path, "v6-mom-top10.spec")
    argv = ["--phase", "look1", "--spec", str(spec), "--registry", str(registry), "--out", str(out)]
    with pytest.raises(SystemExit, match="does not match its registration"):
        tool.main(argv)
    prereg.register(spec, registry)
    out.mkdir()
    (out / "look1.json").write_text("{}\n")  # a previous open
    with pytest.raises(SystemExit, match="has been opened"):
        tool.main(argv)


def test_the_v5_holdout_is_closed_and_v6_has_no_v5_phases(tmp_path):
    import pytest

    from autopoiesis.research import prereg

    tool = _tool()
    spec, registry, out = _registered(tmp_path, "v5-xsection-top500.spec")
    prereg.register(spec, registry)
    with pytest.raises(SystemExit, match="closed unopened"):
        tool.main(["--phase", "holdout", "--spec", str(spec), "--registry", str(registry), "--out", str(out)])
    v6, _, _ = _registered(tmp_path, "v6-mom-top10.spec")
    prereg.register(v6, registry)
    with pytest.raises(SystemExit, match="not registered for this family"):
        tool.main(["--phase", "power", "--spec", str(v6), "--registry", str(registry), "--out", str(out)])
    assert not out.exists()  # nothing was opened


def test_keep_ten_holds_a_tenth_by_score():
    t = 300
    p = _panel({f"S{i:02d}": [0.0001 * i] * t for i in range(20)})  # synthetic: S19 rose most
    assert xsection.selector("MOM_12_1", p, keep=10)(t, sorted(p["returns"])) == ["S19", "S18"]


def test_v6_alpha_binds_on_a_family_of_one():
    rng = random.Random(3)
    rs = {f"S{i:02d}": [0.0004 * (i >= 18) + rng.gauss(0, 0.01) for _ in range(500)] for i in range(20)}  # synthetic
    p = _panel(rs)
    p["grid"], p["members"] = list(range(0, 500, 5)), [sorted(rs)] * 100
    loose = xsection.run_family(p, 260, 500, xsection.V6, every=1, keep=10)
    strict = xsection.run_family(p, 260, 500, xsection.V6, every=1, keep=10, alpha=1e-9)
    r = loose["MOM_12_1_TOP10"]
    assert set(loose) == {"MOM_12_1_TOP10"} and r["holm_p"] == r["p_two_sided"]  # Holm over one
    assert strict["MOM_12_1_TOP10"]["proven"] is False and strict["MOM_12_1_TOP10"]["alpha"] == 1e-9
    assert r["annual_ci_low"] <= r["annual_excess"] <= r["annual_ci_high"]


def _diffs():
    rng = random.Random(9)
    return {c: [0.0004 + rng.gauss(0, 0.004) for _ in range(600)] for c in ("A", "B", "C")}  # synthetic


def test_a_residual_run_is_demeaned_and_adds_exactly_ir_times_te():
    d = _diffs()
    zero = xsection.residual_run(d, 600, seed=1, inject_ir={})
    one = xsection.residual_run(d, 600, seed=1, inject_ir={"A": 1.0})
    for c in d:
        assert abs(zero[c]["annual_excess"]) < 1e-9  # the full window of a demeaned series
    assert abs(one["A"]["annual_excess"] - xsection.tracking_error(d["A"])) < 1e-9
    assert one["B"]["annual_excess"] == zero["B"]["annual_excess"]  # only A was injected


def test_a_residual_run_is_reproducible_from_its_seed():
    d = _diffs()
    assert xsection.residual_run(d, 300, seed=4, inject_ir={"B": 0.5}) == xsection.residual_run(
        d, 300, seed=4, inject_ir={"B": 0.5})


def test_panel_scores_are_causal_and_rank_buffer_reduces_turnover():
    rng = random.Random(11)
    base = {f"S{i:02d}": [rng.gauss(0, 0.015) for _ in range(400)] for i in range(20)}  # synthetic
    t = 300
    for name in xsection.PANEL_CANDIDATES:
        before = xsection.selector(name, _panel(base), keep=10)(t, sorted(base))
        changed = {s: r[:t] + [rng.gauss(0, 0.5) for _ in r[t:]] for s, r in base.items()}  # synthetic future
        after = xsection.selector(name, _panel(changed), keep=10)(t, sorted(base))
        assert before == after, name

    assert xsection.apply_rank_buffer(["A", "B", "C", "D"], ["C", "D"], 2, buffer_mult=1.5) == ["C", "A"]
    assert xsection.apply_rank_buffer(["A", "B", "C", "D"], ["C", "D"], 2, buffer_mult=1.0) == ["A", "B"]

    p = _panel(base)
    p["grid"], p["members"] = list(range(0, 400, 5)), [sorted(base)] * 80
    unbuf = xsection.run_family(p, 260, 400, xsection.V7, every=1, keep=10, buffer_mult=1.0)
    buf = xsection.run_family(p, 260, 400, xsection.V7, every=1, keep=10, buffer_mult=1.5)
    tr = xsection.run_family(p, 260, 400, xsection.V7, every=1, keep=10, buffer_mult=1.5, tranches=5)
    assert set(buf) == {"MOM_IDIOMOM_IDIOREV1_5_TOP10"}
    assert set(tr) == {"MOM_IDIOMOM_IDIOREV1_5_TOP10"}
    v8 = {"family": xsection.V8, "every": 1, "keep": 10, "buffer_mult": xsection.V8_BUFFER, "tranches": 5}
    cheap, dear = xsection.run_family(p, 260, 400, **v8), xsection.run_family(p, 260, 400, cost=xsection.V8_COST, **v8)
    low = cheap["LOW_TURNOVER_TOP10"]
    assert low["mean_turnover"] < tr["MOM_IDIOMOM_IDIOREV1_5_TOP10"]["mean_turnover"]
    charged = low["annual_excess"] - dear["LOW_TURNOVER_TOP10"]["annual_excess"]
    assert math.isclose(charged, 252 * low["mean_turnover"] * (xsection.V8_COST - xsection.COST), rel_tol=1e-9)
    assert buf["MOM_IDIOMOM_IDIOREV1_5_TOP10"]["mean_turnover"] <= unbuf["MOM_IDIOMOM_IDIOREV1_5_TOP10"]["mean_turnover"]
    assert tr["MOM_IDIOMOM_IDIOREV1_5_TOP10"]["mean_turnover"] < buf["MOM_IDIOMOM_IDIOREV1_5_TOP10"]["mean_turnover"]

