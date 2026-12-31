"""Build, calibrate and test the signal learned from the words of company filings or earnings releases (`research/text_model.py`). No broker, no order.

    python tools/text_model.py prepare                  word changes of every filing (or --source releases) on disk. Reads no return
    python tools/text_model.py calibrate                REAL filings and returns of other companies, then PLANTED (synthetic) effects
    python tools/text_model.py history --spec S         the one registered look at 2018-01..2025-10
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import multiprocessing
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]

for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_name, "1")

import numpy as np

import alpha_loop as alpha_tool
import signal_breadth
from autopoiesis.research import alpha_loop, breadth, filings, prereg, text_model
from autopoiesis.research.trials import read_trials, record_trial, trial_session

#: What is read: the table of word changes it becomes, and the folder of word counts.
SOURCES = {"filings": ("filing-changes.npz", "sec-filing-words"), "releases": ("release-changes.npz", "sec-release-words")}
JUDGED_FROM = date(2018, 1, 2)
PACE = 0.25   # of the way to the new weights a week: a filing is news for a quarter, and trading costs


@dataclass(frozen=True)
class Setting:
    """Which companies and years, and how they are held. The defaults are those of `t3` and `t4`; a spec may name others."""

    phases: tuple[str, ...] = ("confirm", "dev")
    ranks: tuple[int, int] = (0, breadth.TOP_N)
    even_risk: bool = False
    cost: float = breadth.COST
    judged_from: date = JUDGED_FROM


USUAL = Setting()
SIGNAL = {"terms": [{"field": "text_learned", "window": 252, "sign": 1}]}


def _counts(path: str) -> dict[str, int]:
    return dict(json.loads(gzip.decompress(Path(path).read_bytes())))


def _change(job: tuple[str, str, dict[str, int]]) -> Any:
    now, before = _counts(job[0]), _counts(job[1])
    if min(sum(now.values()), sum(before.values())) < filings.MIN_WORDS:
        return None
    return text_model.change(now, before, job[2])


def _count(job: tuple[str, str]) -> None:
    raw, out = Path(job[0]), Path(job[1])
    if not out.exists():
        text = gzip.decompress(raw.read_bytes()).decode("utf-8", "replace")
        part = out.with_suffix(".part")
        part.write_bytes(gzip.compress(json.dumps(filings.words(text)).encode(), 6, mtime=0))
        part.chmod(0o600)
        part.replace(out)


def listed(replay: Path, source: str, workers: int) -> list[dict[str, Any]]:
    """Every filing or release on disk, with its company's ticker."""
    index = [r for path in sorted((replay / "sec-financial-statements").glob("*.zip")) for r in filings.read_index(path) if r["filed"] <= "2025-10-31"]
    known = filings.issuers(replay / "sec-insider-transactions")
    if source == "filings":
        return filings.named(index, known)
    # A release is from the company whose number it was filed under; its ticker is the one its accounts of about that time name.
    accounts: dict[int, list[tuple[str, str]]] = {}
    for r in sorted(index, key=lambda r: r["filed"]):
        if r["ticker"]:
            accounts.setdefault(r["cik"], []).append((r["filed"], r["ticker"]))
    rows = [{"cik": cik, "form": "release", "month": day[:4] + day[5:7], "adsh": adsh, "ticker": filings.nearest(accounts[cik], day) if cik in accounts else "", "filed": day}
            for cik, adsh, day, _ in json.loads((replay / "sec-releases" / "index.json").read_text(encoding="utf-8"))]
    out = replay / SOURCES[source][1]
    out.mkdir(mode=0o700, exist_ok=True)
    with ProcessPoolExecutor(workers) as pool:
        list(pool.map(_count, [(str(replay / "sec-releases" / f"{r['adsh']}.html.gz"), str(out / f"{r['adsh']}.json.gz")) for r in rows], chunksize=32))
    return filings.named(rows, known)


def prepare(replay: Path, source: str, workers: int, table: str | None = None) -> None:
    table, words_in = table or SOURCES[source][0], SOURCES[source][1]
    index = listed(replay, source, workers)
    folder = replay / words_in
    have = {p.name[:-8] for p in folder.glob("*.json.gz")}
    pairs = list(filings.with_year_before([r for r in index if r["adsh"] in have]))
    path = lambda adsh: str(folder / f"{adsh}.json.gz")  # noqa: E731
    with ProcessPoolExecutor(workers) as pool:
        early = [path(f["adsh"]) for f, _ in pairs if f["filed"] < text_model.FIRST_FIT.isoformat()]
        words = text_model.vocabulary(list(pool.map(_counts, early, chunksize=32)))
        column = {w: i for i, w in enumerate(words)}
        rows = list(pool.map(_change, [(path(f["adsh"]), path(b), column) for f, b in pairs], chunksize=32))
    keep = [i for i, r in enumerate(rows) if r is not None]
    part = replay / (table + ".part.npz")
    np.savez(part, x=np.stack([rows[i] for i in keep]), tickers=[pairs[i][0]["ticker"] for i in keep],
             filed=[pairs[i][0]["filed"] for i in keep], words=words)
    part.chmod(0o600)
    part.replace(replay / table)
    digest = hashlib.sha256((replay / table).read_bytes()).hexdigest()[:12]
    print(json.dumps({"source": source, "read": len(keep), "too short": len(rows) - len(keep), "words": len(words), "read before": len(early), "sha256": digest}))


def load(replay: Path, table: str, how: Setting = USUAL) -> tuple[text_model.Filings, list[tuple[breadth.Panel, int, int]]]:
    with np.load(replay / table) as f:
        told = text_model.Filings([str(t) for t in f["tickers"]], [date.fromisoformat(str(d)) for d in f["filed"]], f["x"])
    return told, [signal_breadth.load(phase, replay, ranks=how.ranks) for phase in how.phases]


def result(told: text_model.Filings, windows: list[tuple[breadth.Panel, int, int]], bases: list[dict], *, swap: Any = None,
           plant: Any = None, how: Setting = USUAL) -> tuple[Any, Any, list, float]:
    """Daily net and gross return over both windows, the models, and the share of members with a score.

    `swap` gives companies each other's filings and `plant` adds a return a session after a filing: SYNTHETIC, for calibration.
    """
    if swap is not None:
        told = text_model.Filings([swap.get(t, t) for t in told.tickers], told.filed, told.x)
    panels = []
    for panel, start, end in windows:
        panels.append((_planted(panel, told, plant) if plant is not None else panel, start, end))
    seen = [text_model.outcomes(p, told, a, b, base) for (p, a, b), base in zip(panels, bases, strict=True)]
    score, models = text_model.walk(told, seen)
    net, gross, have, total = [], [], 0, 0
    signal = breadth.parse_signal(SIGNAL)
    for (panel, start, end), base in zip(panels, bases, strict=True):
        kept = panel.filings
        text_model.attach(panel, told, score)
        steps = alpha_loop.positions(panel, alpha_loop.signal_scores([signal]), start, end, base, PACE, how.even_risk)
        have += sum(int((s.scores[:, 0] != 0).sum()) for s in steps if panel.calendar[s.t] >= how.judged_from)
        total += sum(len(s.cols) for s in steps if panel.calendar[s.t] >= how.judged_from)
        panel.filings = kept
        for s in steps:
            if panel.calendar[s.t] >= how.judged_from:
                r = s.returns[:, 0].copy()
                gross.append(r.copy())
                r[0] -= how.cost * s.traded[0]
                net.append(r)
    return np.concatenate(net), np.concatenate(gross), models, have / total


def _planted(panel: breadth.Panel, told: text_model.Filings, plant: Any) -> breadth.Panel:
    import copy

    out = copy.copy(panel)
    out.returns = panel.returns.copy()
    column = {s: i for i, s in enumerate(panel.symbols)}
    calendar = np.array([d.toordinal() for d in panel.calendar])
    for ticker, day, extra in zip(told.tickers, told.filed, plant, strict=True):
        at = int(np.searchsorted(calendar, day.toordinal()))
        if ticker in column and at + 2 < len(calendar):
            out.returns[at + 2:at + 65, column[ticker]] += extra
    return out


_TOLD: text_model.Filings
_WINDOWS: list
_BASES: list
_HOW: Setting


def _world(job: tuple[int, float]) -> dict[str, float]:
    seed, pct = job
    rng = np.random.default_rng((20261229, seed))
    names = sorted(set(_TOLD.tickers))
    swap = dict(zip(names, [names[i] for i in rng.permutation(len(names))], strict=True))
    plant = None
    if pct:
        words = rng.choice(_TOLD.x.shape[1], 100, replace=False)
        told = _TOLD.x[:, words]
        s = (told / np.maximum(told.std(axis=0), 1e-9)) @ rng.choice((-1.0, 1.0), 100)
        plant = np.clip(s / s.std(), -3, 3) * pct / 100 / 252
    net, _, _, _ = result(_TOLD, _WINDOWS, _BASES, swap=swap, plant=plant, how=_HOW)
    return alpha_loop.verdict(net)


def calibrate(replay: Path, table: str, worlds: int, workers: int, bar: float, how: Setting) -> None:
    global _TOLD, _WINDOWS, _BASES, _HOW
    _HOW = how
    _TOLD, _WINDOWS = load(replay, table, how)
    _BASES = [{} for _ in _WINDOWS]
    for (panel, start, end), base in zip(_WINDOWS, _BASES, strict=True):
        text_model.outcomes(panel, text_model.Filings([], [], _TOLD.x[:0]), start, end, base)
    print(f"{how}\nREAL {table} and returns, each company given another's filings; PLANTED (synthetic) effects on 100 words. {worlds} worlds a row, bar p < {bar}.")
    cases = (0.0, 4.0, 8.0)
    with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("fork")) as pool:
        done = list(pool.map(_world, [(i, pct) for pct in cases for i in range(worlds)]))
    for k, pct in enumerate(cases):
        got = done[k * worlds:(k + 1) * worlds]
        print(f"one s.d. of the words is worth {pct:.0f}% a year for a quarter: earns {np.mean([g['annual_pct'] for g in got]):+.2f}%/yr after cost "
              f"(spread {np.std([g['annual_pct'] for g in got]):.2f}, stated s.e. {np.mean([g['se_pct'] for g in got]):.2f}), "
              f"passes {np.mean([passes(g, bar) for g in got]):.0%}, p < 0.05 in {np.mean([g['p_one_sided'] < 0.05 for g in got]):.0%}", flush=True)


def passes(got: dict[str, float], bar: float) -> bool:
    return got["p_one_sided"] < bar and got["first_half_pct"] > 0 and got["second_half_pct"] > 0


def beside(replay: Path, spec: dict[str, Any], windows: list, bases: list[dict], how: Setting) -> dict[str, Any]:
    """Daily net return over the same sessions, traded at the same pace, of what the same companies' filings gave before."""
    term = lambda field, sign: {"field": field, "window": 252, "sign": sign}  # noqa: E731
    others = {"likeness to the year before": {"terms": [term("text_same", 1)]},
              "figures only": {"terms": [term("cash_profit", 1), term("accruals", -1), term("profit_change", 1)]}}
    nets: dict[str, list] = {name: [] for name in others}
    for (panel, start, end), base, names in zip(windows, bases, json.loads(spec["beside"]), strict=True):
        merged: dict[str, list] = {}
        for name in names:
            for ticker, rows in json.loads((replay / name).read_text(encoding="utf-8")).items():
                merged.setdefault(ticker, []).extend(rows)
        breadth.attach_filings(panel, alpha_tool.together(merged))
        steps = alpha_loop.positions(panel, alpha_loop.signal_scores([breadth.parse_signal(s) for s in others.values()]), start, end, base, PACE, how.even_risk)
        for s in steps:
            if panel.calendar[s.t] >= how.judged_from:
                daily = s.returns.copy()
                daily[0] -= how.cost * s.traded
                for k, name in enumerate(others):
                    nets[name].append(daily[:, k])
    return {name: np.concatenate(rows) for name, rows in nets.items()}


def history(spec_path: Path, registry: Path | None, replay: Path, ledger: Path) -> None:
    spec, sha, _ = prereg.load_verified_spec(spec_path, registry)
    row, bar = {"name": spec_path.stem, "spec_sha256": sha, "family": spec["family"], "phase": "history"}, float(spec["level"])
    table = spec.get("table", SOURCES[spec["source"]][0])
    how = Setting(tuple(json.loads(spec["phases"])) if "phases" in spec else ("confirm", "dev"),
                  tuple(json.loads(spec["ranks"])) if "ranks" in spec else (0, breadth.TOP_N),
                  spec.get("even_risk") == "yes", float(spec.get("bps", 10)) / 1e4, date.fromisoformat(spec.get("judged_from", "2018-01-02")))
    with trial_session(ledger):
        if any(r.get("spec_sha256") == sha for r in read_trials(ledger, strict=True)):
            raise SystemExit("this spec was already opened; the window is not read twice")
        if hashlib.sha256((replay / table).read_bytes()).hexdigest()[:12] != spec["changes_sha256"]:
            raise SystemExit("the word changes are not the registered ones; the window stays closed")
        told, windows = load(replay, table, how)
        bases: list[dict] = [{} for _ in windows]
        if not record_trial({**row, "verdict": "OPENED"}, path=ledger):
            raise SystemExit("the attempt could not be recorded, so the window stays closed")
        net, gross, models, covered = result(told, windows, bases, how=how)
        got = {**alpha_loop.verdict(net), "before_cost_pct": float(gross.mean()) * 25200, "covered": covered}
        verdict = "PASS" if passes(got, bar) else "NO"
        if not record_trial({**row, **got, "bar": bar, "verdict": verdict}, path=ledger):
            raise SystemExit("the result could not be recorded; it does not count")
    print(f"{row['name']}: {got['annual_pct']:+.2f}%/yr after cost (s.e. {got['se_pct']:.2f}), before {got['before_cost_pct']:+.2f}, p {got['p_one_sided']:.4f}, "
          f"halves {got['first_half_pct']:+.2f} / {got['second_half_pct']:+.2f}, {covered:.0%} covered, {len(models)} models: {verdict}")
    print("For information, not tests:")
    for name, other in beside(replay, spec, windows, bases, how).items():
        gap = alpha_loop.verdict(net - other)
        print(f"  {name:28s} {other.mean() * 25200:+.2f}%/yr; the learned words are ahead by {gap['annual_pct']:+.2f} (s.e. {gap['se_pct']:.2f})")
    with np.load(replay / table) as f:
        words = [str(w) for w in f["words"]]
    order = np.argsort(models[-1][2])
    print("  last model, words that came before worse returns:", ", ".join(words[i] for i in order[:25]))
    print("  and before better:", ", ".join(words[i] for i in order[::-1][:25]))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("phase", choices=["prepare", "calibrate", "history"])
    p.add_argument("--source", choices=list(SOURCES), default="filings")
    p.add_argument("--spec", type=Path)
    p.add_argument("--registry", type=Path, default=None)
    p.add_argument("--replay", type=Path, default=signal_breadth.REPLAY)
    p.add_argument("--ledger", type=Path, default=signal_breadth.LEDGER)
    p.add_argument("--worlds", type=int, default=40)
    p.add_argument("--workers", type=int, default=12)
    p.add_argument("--bar", type=float, default=0.01)
    p.add_argument("--table", default=None, help="name of the table of word changes, when not the usual one")
    p.add_argument("--phases", nargs="+", default=["confirm", "dev"])
    p.add_argument("--ranks", nargs=2, type=int, default=[0, breadth.TOP_N])
    p.add_argument("--even-risk", action="store_true")
    p.add_argument("--bps", type=float, default=10.0)
    p.add_argument("--judged-from", type=date.fromisoformat, default=JUDGED_FROM)
    args = p.parse_args(argv)
    if args.phase == "prepare":
        prepare(args.replay, args.source, args.workers, args.table)
    elif args.phase == "calibrate":
        calibrate(args.replay, args.table or SOURCES[args.source][0], args.worlds, args.workers, args.bar,
                  Setting(tuple(args.phases), tuple(args.ranks), args.even_risk, args.bps / 1e4, args.judged_from))
    elif args.spec is None:
        p.error("--spec is required")
    else:
        history(args.spec, args.registry, args.replay, args.ledger)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
