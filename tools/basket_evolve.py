"""Evolve and screen cross-sectional BasketGenome challengers on real cached universe data.

Research only (no broker orders; reads bars strictly before DEV cutoff 2025-11-01 by default).
Every evaluated hypothesis (passes and failures alike) is appended to
`runtime/autopoiesis/basket_trials.jsonl` with deduplication by `(genome_id, universe_sha256, cutoff)`.

Usage:
    python tools/basket_evolve.py --sweep
    python tools/basket_evolve.py --llm --count 4 --model gemma4:e4b
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

from autopoiesis.atomicio import narrow_private, write_text_atomic
from autopoiesis.research.xsection import SEED, V7_ALPHA
from autopoiesis.research.xsection_evolve import (
    BasketGenome,
    CausalPanelCache,
    append_basket_trial,
    default_dev_sweep_genomes,
    evaluate_basket_genome,
    load_basket_trials,
    load_fast_universe_panel,
    propose_basket_genomes,
    utc_now_iso,
    v7_baseline_genome,
)

DEFAULT_UNIVERSE = ROOT / "runtime" / "autopoiesis" / "replay" / "universe-1Day-adjall"
DEFAULT_LEDGER = ROOT / "runtime" / "autopoiesis" / "basket_trials.jsonl"
DEFAULT_CUTOFF = date(2025, 11, 1)
DEFAULT_FIRST = date(2021, 8, 2)
DEFAULT_LAST = date(2025, 10, 31)


def _window(calendar: list[date], first: date, last: date) -> tuple[int, int]:
    idx = [i for i, d in enumerate(calendar) if first <= d <= last]
    if not idx:
        raise SystemExit(f"no session in {first}..{last}")
    return idx[0], idx[-1] + 1


def _trial_key(genome_id: str, set_sha: str, first: str, last: str) -> tuple[str, str, str, str]:
    return (genome_id, set_sha, first, last)


def _format_markdown(
    champion: dict[str, Any],
    trials: list[dict[str, Any]],
    *,
    first: str,
    last: str,
    set_sha: str,
    elapsed_s: float,
) -> str:
    lines = [
        f"# Cross-Sectional BasketGenome Evolution ({first} .. {last})",
        "",
        f"Universe: `set_sha256={set_sha[:16]}` (`{champion.get('sessions', 0)}` sessions), runtime `{elapsed_s:.1f}s`.",
        "",
        "| candidate | id | wt | keep | buf | excess/yr | IR | Sharpe | MaxDD | H1 | H2 | p(1x) | p(2x) | turnover | beats v7 | reason |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for row in [champion, *trials]:
        lines.append(
            f"| {row['name']} | `{row['genome_id']}` | {row['weighting']} | {row['keep']} | "
            f"{row['buffer_mult']:.2f} | {row['annual_excess']:+.2%} | {row['ir']:.2f} | "
            f"{row['sharpe']:.2f} | {row['max_drawdown']:.2%} | {row['h1_annual_excess']:+.2%} | "
            f"{row['h2_annual_excess']:+.2%} | {row['p_two_sided']:.4f} | {row['p_two_sided_2x']:.4f} | "
            f"{row['mean_turnover']:.1%} | {row['beats_champion']} | {row['verdict_reason']} |"
        )
    return "\n".join(lines) + "\n"


def run_evolution(
    *,
    universe_dir: Path,
    ledger_path: Path,
    cutoff: date = DEFAULT_CUTOFF,
    first: date = DEFAULT_FIRST,
    last: date = DEFAULT_LAST,
    workers: int = 8,
    sweep: bool = False,
    use_llm: bool = False,
    llm_count: int = 3,
    model: str = "gemma4:e4b",
    base_url: str = "http://127.0.0.1:11434",
    think: str = "false",
    extra_genomes: list[BasketGenome] | None = None,
    transport: Any | None = None,
) -> dict[str, Any]:
    t0 = time.monotonic()
    panel, facts = load_fast_universe_panel(universe_dir, cutoff, top_n=500, grid_step=5, workers=workers)
    start, end = _window(panel["calendar"], first, last)
    first_s = panel["calendar"][start].isoformat()
    last_s = panel["calendar"][end - 1].isoformat()
    set_sha = str(facts["set_sha256"])

    existing = load_basket_trials(ledger_path)
    by_key = {
        _trial_key(str(r["genome_id"]), str(r.get("set_sha256", "")), str(r.get("first", "")), str(r.get("last", ""))): r
        for r in existing
    }

    cache = CausalPanelCache.build(panel, start, end, workers=workers)
    champ_genome = v7_baseline_genome()
    champ_row, champ_diffs = evaluate_basket_genome(cache, champ_genome, alpha=V7_ALPHA)
    champ_row = {
        **champ_row,
        "set_sha256": set_sha,
        "first": first_s,
        "last": last_s,
        "tested_at": utc_now_iso(),
        "source": "champion",
    }
    if _trial_key(champ_genome.genome_id, set_sha, first_s, last_s) not in by_key:
        append_basket_trial(ledger_path, champ_row)
        by_key[_trial_key(champ_genome.genome_id, set_sha, first_s, last_s)] = champ_row
        existing.append(champ_row)

    candidates: list[tuple[str, BasketGenome]] = []
    if sweep:
        candidates.extend(("sweep", g) for g in default_dev_sweep_genomes())
    if extra_genomes:
        candidates.extend(("explicit", g) for g in extra_genomes)
    if use_llm:
        llm_genomes = propose_basket_genomes(
            champion_metrics=champ_row,
            prior_trials=existing,
            count=llm_count,
            transport=transport,
            base_url=base_url,
            model=model,
            think=think,
        )
        candidates.extend((f"llm:{model}", g) for g in llm_genomes)

    evaluated: list[dict[str, Any]] = []
    backtests_run = 0
    repeats_cached = 0
    for source_label, genome in candidates:
        key = _trial_key(genome.genome_id, set_sha, first_s, last_s)
        if key in by_key:
            evaluated.append({**by_key[key], "cached": True})
            repeats_cached += 1
            continue
        row, _ = evaluate_basket_genome(
            cache,
            genome,
            alpha=V7_ALPHA,
            champion_metrics=champ_row,
            champion_diffs=champ_diffs,
        )
        backtests_run += 1
        record = {
            **row,
            "set_sha256": set_sha,
            "first": first_s,
            "last": last_s,
            "tested_at": utc_now_iso(),
            "source": source_label,
        }
        append_basket_trial(ledger_path, record)
        by_key[key] = record
        existing.append(record)
        evaluated.append({**record, "cached": False})

    winners = [r for r in evaluated if r.get("beats_champion")]
    winners.sort(key=lambda r: (float(r.get("ir", 0.0)), float(r.get("max_drawdown", -1.0))), reverse=True)
    return {
        "seed": SEED,
        "universe": facts,
        "first": first_s,
        "last": last_s,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "backtests_run": backtests_run,
        "repeats_cached": repeats_cached,
        "champion": champ_row,
        "trials": evaluated,
        "winners": winners,
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("--universe", type=Path, default=DEFAULT_UNIVERSE)
    p.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER)
    p.add_argument("--cutoff", default=DEFAULT_CUTOFF.isoformat())
    p.add_argument("--first", default=DEFAULT_FIRST.isoformat())
    p.add_argument("--last", default=DEFAULT_LAST.isoformat())
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--sweep", action="store_true", help="Evaluate built-in principled v7 extensions")
    p.add_argument("--llm", action="store_true", help="Propose additional BasketGenomes via local Ollama")
    p.add_argument("--count", type=int, default=3, help="Number of LLM hypotheses per pass")
    p.add_argument("--model", default="gemma4:e4b")
    p.add_argument("--think", default="false")
    p.add_argument("--out-json", type=Path, default=None)
    p.add_argument("--out-md", type=Path, default=None)
    p.add_argument("--emit-challenger", type=Path, default=None, help="Write top winning BasketGenome JSON if proven")
    p.add_argument("--json", action="store_true")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if not args.sweep and not args.llm:
        args.sweep = True
    from autopoiesis.config import AgentConfig

    try:
        cfg = AgentConfig.from_env()
        base_url = cfg.ollama_base_url
    except (ValueError, KeyError, OSError):
        base_url = "http://127.0.0.1:11434"

    result = run_evolution(
        universe_dir=args.universe,
        ledger_path=args.ledger,
        cutoff=date.fromisoformat(args.cutoff),
        first=date.fromisoformat(args.first),
        last=date.fromisoformat(args.last),
        workers=args.workers,
        sweep=args.sweep,
        use_llm=args.llm,
        llm_count=args.count,
        model=args.model,
        base_url=base_url,
        think=args.think,
    )
    md = _format_markdown(
        result["champion"],
        result["trials"],
        first=result["first"],
        last=result["last"],
        set_sha=result["universe"]["set_sha256"],
        elapsed_s=result["elapsed_s"],
    )
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(args.out_json, json.dumps(result, indent=2, sort_keys=True) + "\n")
    if args.out_md is not None:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(args.out_md, md)
    if args.emit_challenger is not None and result["winners"]:
        args.emit_challenger.parent.mkdir(parents=True, exist_ok=True)
        narrow_private(args.emit_challenger.parent, mode=0o700)
        write_text_atomic(args.emit_challenger, json.dumps(result["winners"][0], indent=2, sort_keys=True) + "\n")
        narrow_private(args.emit_challenger, mode=0o600)
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(md, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
