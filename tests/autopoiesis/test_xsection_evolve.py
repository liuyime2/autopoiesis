"""Tests for causal BasketGenome cross-sectional evolution, parity, non-leakage, and blending."""

from __future__ import annotations

import json
import math
import random
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

from autopoiesis import basket as prod_basket
from autopoiesis.research import xsection
from autopoiesis.research.manifest import dataset_fingerprint
from autopoiesis.research.xsection_evolve import (
    BasketGenome,
    CausalPanelCache,
    append_basket_trial,
    compute_genome_target_weights,
    evaluate_basket_genome,
    load_basket_trials,
    propose_basket_genomes,
    simulate_genome_series,
    v7_baseline_genome,
)
from basket_evolve import run_evolution
from basket_targets import blend_target_weights, select_genome_targets


def _synthetic_panel(n_sessions: int = 340, n_syms: int = 24, seed: int = 1234):
    """SYNTHETIC multi-asset daily panel for unit & causal parity tests."""
    rng = random.Random(seed)
    start_day = date(2023, 1, 2)
    calendar = [start_day + timedelta(days=i) for i in range(n_sessions)]
    names = [f"SYM{i:02d}" for i in range(n_syms)]
    returns: dict[str, list[float]] = {}
    for i, sym in enumerate(names):
        vol = 0.008 + 0.002 * (i % 5)
        drift = 0.0004 if i < 6 else -0.0001
        returns[sym] = [drift + vol * rng.gauss(0.0, 1.0) for _ in range(n_sessions)]
    grid = list(range(0, n_sessions, 5))
    members = [list(names) for _ in grid]
    first = dict.fromkeys(names, 0)
    return {
        "calendar": calendar,
        "grid": grid,
        "members": members,
        "first": first,
        "returns": returns,
    }


def _write_synthetic_universe(root: Path, *, n_sessions: int = 340, n_syms: int = 24) -> tuple[Path, date, date]:
    """SYNTHETIC daily bar cache directory matching universe-1Day-adjall layout."""
    rng = random.Random(42)
    udir = root / "universe-syn"
    udir.mkdir(parents=True, exist_ok=True)
    start_day = date(2023, 1, 2)
    calendar = [start_day + timedelta(days=i) for i in range(n_sessions)]
    names = ["SPY", *[f"S{i:02d}" for i in range(n_syms)]]
    members_map: dict[str, list[str]] = {}
    for i in range(0, n_sessions, 5):
        members_map[calendar[i].isoformat()] = names[1:]
    for sym in names:
        price = 50.0 + rng.random() * 50.0
        rows = []
        for d in calendar:
            price *= 1.0 + 0.0002 + 0.012 * rng.gauss(0.0, 1.0)
            rows.append({
                "t": f"{d.isoformat()}T00:00:00+00:00",
                "o": round(price, 4),
                "h": round(price * 1.01, 4),
                "l": round(price * 0.99, 4),
                "c": round(price, 4),
                "v": 500_000,
            })
        (udir / f"{sym}.json").write_text(json.dumps({"bars": rows}), encoding="utf-8")
    set_sha = dataset_fingerprint("synthetic-universe", [])
    (udir / "manifest.json").write_text(
        json.dumps({"set_sha256": set_sha, "symbols": names, "end": calendar[-1].isoformat()}),
        encoding="utf-8",
    )
    cutoff = calendar[-1] + timedelta(days=1)
    cache_name = f"universe-membership-{set_sha[:12]}-{cutoff.isoformat()}-top500-step5.json"
    (root / cache_name).write_text(
        json.dumps({"set_sha256": set_sha, "cutoff": cutoff.isoformat(), "members": members_map}),
        encoding="utf-8",
    )
    return udir, calendar[260], calendar[-1]


def test_v7_genome_matches_xsection_overlapping_tranches_exact_parity():
    panel = _synthetic_panel()
    start, end = 260, 340
    ref_bench, ref_strat, ref_stats = xsection.overlapping_tranche_series(
        panel, start, end, "MOM_IDIOMOM_IDIOREV1_5", keep=4, buffer_mult=1.5, tranches=5
    )
    v7_scaled = BasketGenome(
        name="v7-parity",
        factors={"mom_12_1": 1.0, "idio_mom_12_1": 1.0, "idio_rev_1d": 0.5, "idio_rev_5d": 0.5},
        keep=4,
        buffer_mult=1.5,
        tranches=5,
        weighting="equal",
    )
    cache = CausalPanelCache.build(panel, start, end, workers=1)
    bench, strat, stats = simulate_genome_series(cache, v7_scaled)
    assert bench == pytest.approx(ref_bench, abs=1e-12)
    assert strat == pytest.approx(ref_strat, abs=1e-12)
    assert stats["mean_turnover"] == pytest.approx(ref_stats["mean_turnover"], abs=1e-12)


def test_causal_scoring_does_not_leak_future_returns():
    panel = _synthetic_panel()
    eval_t = 290
    g = BasketGenome(
        name="lowvol-blend",
        factors={"mom_12_1": 1.0, "low_vol_63": 0.5, "trend_quality_12_1": 0.5},
        keep=4,
        buffer_mult=1.5,
        tranches=5,
        weighting="inv_vol",
    )
    held_before, weights_before = compute_genome_target_weights(
        panel, eval_t, panel["members"][0], g
    )
    mutated = {**panel, "returns": {s: list(vals) for s, vals in panel["returns"].items()}}
    for s in mutated["returns"]:
        for idx in range(eval_t, len(mutated["calendar"])):
            mutated["returns"][s][idx] = -0.25 if idx % 2 == 0 else 0.35
    held_after, weights_after = compute_genome_target_weights(
        mutated, eval_t, mutated["members"][0], g
    )
    assert held_before == held_after
    assert weights_before == weights_after


def test_inv_vol_weights_and_champion_challenger_blend_are_basket_valid():
    panel = _synthetic_panel()
    # Set SYM00 very low vol, SYM01 very high vol on [200, 260)
    for idx in range(200, 260):
        panel["returns"]["SYM00"][idx] = 0.0005 if idx % 2 == 0 else -0.0005
        panel["returns"]["SYM01"][idx] = 0.06 if idx % 2 == 0 else -0.06
    g = BasketGenome(
        name="inv-vol-test",
        factors={"low_vol_63": 1.0},
        keep=4,
        buffer_mult=1.0,
        tranches=1,
        weighting="inv_vol",
    )
    held, chal_w = compute_genome_target_weights(panel, 260, ["SYM00", "SYM01", "SYM02", "SYM03"], g)
    assert math.isclose(sum(chal_w.values()), 1.0, rel_tol=1e-6)
    assert prod_basket._validate_weights(chal_w, held) is not None

    champ_w = {"SYM10": 0.5, "SYM11": 0.5}
    blended_syms, blended_w = blend_target_weights(champ_w, chal_w, challenger_share=0.2, max_targets=prod_basket.MAX_TARGETS)
    assert len(blended_syms) <= prod_basket.MAX_TARGETS
    assert blended_w["SYM10"] == pytest.approx(0.4, abs=1e-5)
    assert math.isclose(sum(blended_w.values()), 1.0, rel_tol=1e-5)
    assert prod_basket._validate_weights(blended_w, blended_syms) is not None


def test_propose_basket_genomes_deduplicates_and_retries_invalid_output():
    seen_prompts: list[str] = []
    v7 = v7_baseline_genome()
    prior = [{**v7.to_dict(), "ir": 1.06, "annual_excess": 0.147, "max_drawdown": -0.15, "verdict_reason": "PROVEN_BASELINE"}]

    def fake_transport(prompt: str, _schema: dict) -> str:
        seen_prompts.append(prompt)
        if len(seen_prompts) == 1:
            return json.dumps({**v7.to_dict(), "name": "dup-v7", "rationale": "repeat"})
        return json.dumps({
            "name": "trendq-lowvol-inv",
            "factors": {"trend_quality_12_1": 1.0, "low_vol_63": 0.5},
            "keep": 10,
            "buffer_mult": 1.5,
            "tranches": 5,
            "weighting": "inv_vol",
            "rationale": "combine vol-adjusted momentum with inverse-vol sizing",
        })

    proposed = propose_basket_genomes(
        champion_metrics=prior[0],
        prior_trials=prior,
        count=1,
        transport=fake_transport,
    )
    assert len(seen_prompts) == 2
    assert "PRIOR OUTPUT REJECTED:" in seen_prompts[1]
    assert len(proposed) == 1
    assert proposed[0].weighting == "inv_vol"


def test_trial_ledger_and_evolution_runner_deduplicate_cached_trials(tmp_path):
    udir, first, last = _write_synthetic_universe(tmp_path)
    ledger = tmp_path / "basket_trials.jsonl"
    cutoff = last + timedelta(days=1)

    res1 = run_evolution(
        universe_dir=udir,
        ledger_path=ledger,
        cutoff=cutoff,
        first=first,
        last=last,
        workers=1,
        sweep=True,
    )
    assert res1["backtests_run"] == 6
    assert res1["repeats_cached"] == 0
    assert len(load_basket_trials(ledger)) == 7  # 1 champion + 6 sweep candidates

    res2 = run_evolution(
        universe_dir=udir,
        ledger_path=ledger,
        cutoff=cutoff,
        first=first,
        last=last,
        workers=1,
        sweep=True,
    )
    assert res2["backtests_run"] == 0
    assert res2["repeats_cached"] == 6


def test_append_basket_trial_and_select_genome_targets_on_synthetic_bars(tmp_path):
    udir, _, last = _write_synthetic_universe(tmp_path, n_sessions=300, n_syms=12)
    from autopoiesis.replay import load_bars

    manifest = json.loads((udir / "manifest.json").read_text(encoding="utf-8"))
    bars = {s: load_bars(udir / f"{s}.json") for s in manifest["symbols"]}
    g = BasketGenome(name="syn-lowvol", factors={"low_vol_63": 1.0}, keep=4, weighting="inv_vol")
    members, held, w = select_genome_targets(bars, last + timedelta(days=1), genome=g)
    assert len(members) >= 4
    assert held and set(w) == set(held)
    assert math.isclose(sum(w.values()), 1.0, rel_tol=1e-5)

    p = tmp_path / "trials.jsonl"
    append_basket_trial(p, {"genome_id": g.genome_id, "name": g.name})
    assert len(load_basket_trials(p)) == 1
