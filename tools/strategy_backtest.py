"""Backtest registered fund portfolios, the tuning of them, and one confirmation each (research only; no broker).

    python tools/strategy_backtest.py --phase fetch   --spec docs/research/specs/<spec>
    python tools/strategy_backtest.py --phase dev     --spec ...     fixed rules
    python tools/strategy_backtest.py --phase walk    --spec ...     settings re-chosen every year on earlier years only
    python tools/strategy_backtest.py --phase confirm --spec ...     fixed rules on a window no design used, once
    python tools/strategy_backtest.py --phase summary

The spec must be byte-identical to its registration and carries the portfolios as JSON in `plan:`. No price after
2025-10-31 is fetched or read. A test passes when its alpha is above zero in the whole window and in both halves, and
its p-value is below 5% after Holm's correction over every test the ledger holds for that kind of phase, this run
included. `confirm` is written to the ledger before a price is read, so a crash uses it up too.

The ledger is `runtime/autopoiesis/allocation_trials.jsonl`, not `signal_trials.jsonl`, which the daemon reads.
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import sys
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_name, "4")

import numpy as np

from autopoiesis.atomicio import write_text_atomic
from autopoiesis.research import allocation as al
from autopoiesis.research import prereg
from autopoiesis.research.statistics import holm_adjust
from autopoiesis.research.trials import read_trials, record_trial, trial_session

DATA = ROOT / "runtime" / "autopoiesis" / "funds"
LEDGER = ROOT / "runtime" / "autopoiesis" / "allocation_trials.jsonl"
#: Later prices are kept for the forward record. Nothing here may use them to choose.
LAST_DAY = date(2025, 10, 31)
LEVEL = 0.05
FRENCH = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"


def names_in(plan: dict[str, Any]) -> list[str]:
    """Every price file a plan reads: benchmark and holdings, streams included."""
    found = {plan["benchmark"], plan["bill"], *plan.get("controls", [])}
    for test in plan["tests"].values():
        for book in books(test):
            found |= {*book.get("fixed", {}), *book.get("assets", [])}
    return sorted(found)


def books(test: dict[str, Any]) -> list[dict[str, Any]]:
    """The portfolios of a test: itself, or every candidate of every part of the account."""
    return [c for part in test["parts"] for c in part["candidates"]] if "parts" in test else [test]


def settings(book: dict[str, Any]) -> list[dict[str, Any]]:
    """The book once per setting of its grid."""
    grid = book.get("grid")
    if not grid:
        return [book]
    return [{**book, "rule": dict(zip(grid, values, strict=True))} for values in itertools.product(*grid.values())]


def fetch(plan: dict[str, Any], folder: Path) -> None:
    """Adjusted closes from yfinance and Ken French's series, up to LAST_DAY. Files that exist are kept."""
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    wanted = [n for n in names_in(plan) if not (folder / f"{n}.csv").exists()]
    funds = [n for n in wanted if not n.startswith(("french-", "stream-"))]
    if any(n.startswith("french-") for n in wanted):
        for name, series in french().items():
            write(folder / f"{name}.csv", series)
    if funds:
        import yfinance

        table = yfinance.download(funds, start="1985-01-01", end="2025-11-01", auto_adjust=True, progress=False)["Close"]
        for name in funds:
            write(folder / f"{name}.csv", {i.date(): float(v) for i, v in table[name].dropna().items()})
    absent = [n for n in wanted if not (folder / f"{n}.csv").exists()]
    if absent:
        raise SystemExit(f"no source for {', '.join(absent)}")
    print(f"{len(wanted)} files fetched, {len(names_in(plan)) - len(wanted)} already there")


def write(path: Path, series: dict[date, float]) -> None:
    kept = {d: v for d, v in sorted(series.items()) if d <= LAST_DAY}
    if not kept:
        raise SystemExit(f"{path.stem}: the source returned nothing")
    write_text_atomic(path, "date,value\n" + "".join(f"{d},{v!r}\n" for d, v in kept.items()))


def french() -> dict[str, dict[date, float]]:
    """T-bill rate, market level and the 49 industries' levels, from the published daily files."""
    import io
    import urllib.request
    import zipfile

    def table(name: str) -> tuple[list[str], dict[date, list[float]]]:
        with urllib.request.urlopen(f"{FRENCH}{name}_CSV.zip", timeout=120) as reply:
            archive = zipfile.ZipFile(io.BytesIO(reply.read()))
        lines = archive.read(archive.namelist()[0]).decode("latin1").splitlines()
        head = next(i for i, line in enumerate(lines) if line.startswith(","))
        rows: dict[date, list[float]] = {}
        for line in lines[head + 1:]:
            cells = [c.strip() for c in line.split(",")]
            if len(cells[0]) != 8 or not cells[0].isdigit():
                break
            rows[date(int(cells[0][:4]), int(cells[0][4:6]), int(cells[0][6:]))] = [float(c) / 100 for c in cells[1:]]
        return [c.strip() for c in lines[head].split(",")[1:]], rows

    def level(moves: dict[date, float]) -> dict[date, float]:
        out, value = {}, 1.0
        for day, move in sorted(moves.items()):
            if move > -0.99:  # -99.99 marks a missing value
                value *= 1 + move
                out[day] = value
        return out

    columns, factors = table("F-F_Research_Data_Factors_daily")
    market, bill = columns.index("Mkt-RF"), columns.index("RF")
    out = {"french-bill": {d: r[bill] for d, r in factors.items()},
           "french-market": level({d: r[market] + r[bill] for d, r in factors.items()})}
    industries, moves = table("49_Industry_Portfolios_daily")
    for j, name in enumerate(industries):
        out[f"french-{name}"] = level({d: r[j] for d, r in moves.items()})
    return out


class Run:
    """One window of a plan: the prices, the benchmark's excess return and the first session traded."""

    def __init__(self, plan: dict[str, Any], folder: Path):
        end = min(date.fromisoformat(plan["end"]), LAST_DAY)
        self.plan, self.cost = plan, float(plan.get("cost", 0.001))
        holdings = [n for n in names_in(plan) if n != plan["bill"]]
        self.prices, self.digest = al.load_prices(folder, holdings, plan["benchmark"], plan["bill"], end)
        self.days = np.array(self.prices.days)
        self.bill = self.prices.bill
        self.market = self.prices.pick([plan["benchmark"]]).returns()[:, 0] - self.bill

    def first(self, test: dict[str, Any]) -> int:
        """The plan's start, or later: the month after `min_assets` funds have a year of closes."""
        first = int(np.searchsorted(self.days, date.fromisoformat(test.get("start", self.plan["start"]))))
        if test.get("min_assets"):
            ready = (np.cumsum(~np.isnan(self.prices.pick(test["assets"]).close), 0) >= al.MIN_CLOSES).sum(1) >= test["min_assets"]
            while not (ready[first - 1] and self.days[first].month != self.days[first - 1].month):
                first += 1
        return first

    def fixed(self, test: dict[str, Any]) -> dict[str, Any]:
        first = self.first(test)
        returns, turnover, invested = al.run_rule(self.prices, test, first, self.cost)
        return {**self.judge(returns, first), "turnover": turnover, "invested_pct": invested * 100, "returns": returns, "first": first}

    def tuned(self, test: dict[str, Any]) -> dict[str, Any]:
        """The test's settings re-chosen each year. With `parts`, every combination of the parts' candidates."""
        first, labels, table = self.first(test), [], []
        groups = [(p["share"], p["candidates"]) for p in test["parts"]] if "parts" in test else [(1.0, [test])]
        streams = [[(json.dumps(b.get("rule") or b.get("label") or b.get("fixed")), share, al.run_rule(self.prices, b, first, self.cost)[0])
                    for c in candidates for b in settings(c)] for share, candidates in groups]
        for combination in itertools.product(*streams):
            labels.append(" + ".join(label for label, _, _ in combination))
            table.append(sum(share * returns for _, share, returns in combination))
        returns = np.array(table).T
        years = np.array([d.year for d in self.days[first:]])
        excess, market = returns - self.bill[first:, None], self.market[first:]
        column, picks = al.walk_forward(excess, market, years, int(test["first_year"]))
        start = len(self.days) - len(column)
        chosen = returns[-len(column):][np.arange(len(column)), column]
        every = [al.market_alpha(excess[-len(column):, j], market[-len(column):], draws=8)["alpha_pct"] for j in range(len(labels))]
        return {**self.judge(chosen, start, test.get("split")), "settings": len(labels), "hindsight_pct": max(every),
                "median_setting_pct": float(np.median(every)), "picks": [labels[p] for p in picks], "returns": chosen, "first": start}

    def judge(self, returns: np.ndarray, first: int, split: str | None = None) -> dict[str, Any]:
        excess, market = returns - self.bill[first:], self.market[first:]
        early = self.days[first:] <= date.fromisoformat(split or self.plan["split"])
        if min(early.sum(), (~early).sum()) < al.BLOCK:
            raise ValueError(f"the split leaves {early.sum()} and {(~early).sum()} sessions; both halves are judged")
        halves = [al.market_alpha(excess[k], market[k], draws=8)["alpha_pct"] for k in (early, ~early)]
        controls = {}
        if self.plan.get("controls"):
            others = self.prices.pick(self.plan["controls"]).returns()[first:] - self.bill[first:, None]
            controls = {"controlled": al.controlled_alpha(excess, np.column_stack([market, others]))}
        return {**controls, "from": str(self.days[first]), "to": str(self.days[-1]), **al.describe(returns, self.bill[first:]),
                **al.market_alpha(excess, market), "halves_pct": halves}


def verdicts(new: dict[str, dict[str, Any]], earlier: list[dict[str, Any]]) -> dict[str, tuple[float, str]]:
    """Holm over the new tests and every earlier one of the same kind."""
    adjusted = holm_adjust([r["p"] for r in new.values()] + [r["p"] for r in earlier])
    return {name: (q, "PASS" if q < LEVEL and r["alpha_pct"] > 0 and min(r["halves_pct"]) > 0 else "NO")
            for (name, r), q in zip(new.items(), adjusted, strict=False)}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("--phase", choices=["fetch", "dev", "walk", "confirm", "summary"], required=True)
    p.add_argument("--spec", type=Path)
    p.add_argument("--registry", type=Path, default=None)
    p.add_argument("--data", type=Path, default=DATA)
    p.add_argument("--ledger", type=Path, default=LEDGER)
    p.add_argument("--save", type=Path, help="write each test's daily returns here as CSV")
    args = p.parse_args(argv)
    if args.phase == "summary":
        for row in read_trials(args.ledger, strict=True):
            if "p" in row:
                print(f"{row['name']} {row['phase']} {row['test']}: alpha {row['alpha_pct']:+.2f}%/yr, p {row['p']:.4f}, {row['verdict']}")
        return 0
    if args.spec is None:
        p.error("--spec is required")
    spec, sha, _ = prereg.load_verified_spec(args.spec, args.registry)
    plan = json.loads(spec["plan"])
    if args.phase == "fetch":
        fetch(plan, args.data)
        return 0
    kind = "confirm" if spec.get("window") == "confirm" else "design"
    if (args.phase == "confirm") != (kind == "confirm"):
        raise SystemExit(f"this spec declares a {kind} window")
    row = {"name": args.spec.stem, "spec_sha256": sha, "family": spec["family"], "phase": args.phase, "kind": kind}
    tests = {n: t for n, t in plan["tests"].items() if ("grid" in t or "parts" in t) == (args.phase == "walk")}
    if not tests:
        raise SystemExit(f"the spec has no test for {args.phase}")
    with trial_session(args.ledger):
        rows = read_trials(args.ledger, strict=True)
        if kind == "confirm" and any(r.get("spec_sha256") == sha for r in rows):
            raise SystemExit("this confirmation was already opened; it is not read twice")
        if kind == "confirm" and not record_trial({**row, "verdict": "OPENED"}, path=args.ledger):
            raise SystemExit("the attempt could not be recorded, so the window stays closed")
        run = Run(plan, args.data)
        found = {n: run.tuned(t) if args.phase == "walk" else run.fixed(t) for n, t in tests.items()}
        # A rerun of the same spec replaces its earlier rows in the correction, it does not add to them.
        earlier = {(r["spec_sha256"], r["test"]): r for r in rows if r.get("kind") == kind and "p" in r and (r["spec_sha256"], r["test"]) not in {(sha, n) for n in found}}
        judged = verdicts(found, list(earlier.values()))
        for name, result in found.items():
            returns, first = result.pop("returns"), result.pop("first")
            if args.save:
                args.save.mkdir(parents=True, exist_ok=True)
                write_text_atomic(args.save / f"{args.spec.stem}-{name}.csv", "date,net\n" + "".join(
                    f"{d},{x!r}\n" for d, x in zip(run.days[first:], map(float, returns), strict=True)))
            holm, verdict = judged[name]
            if not record_trial({**row, "test": name, **result, "holm_p": holm, "verdict": verdict, "data_sha256": run.digest}, path=args.ledger):
                raise SystemExit("the result could not be recorded; it does not count")
            extra = (f"; {result['settings']} settings, best with hindsight {result['hindsight_pct']:+.2f}, median {result['median_setting_pct']:+.2f}"
                     if "settings" in result else f"; turnover {result['turnover']:.1f} a year, invested {result['invested_pct']:.0f}%")
            if "controlled" in result:
                extra += (f"; after also removing {', '.join(plan['controls'])}: alpha {result['controlled']['alpha_pct']:+.2f}% "
                          f"(t {result['controlled']['t']:.2f})")
            print(f"{name} {result['from']}..{result['to']}: {result['yearly_pct']:.1f}% a year, Sharpe {result['sharpe']:.2f}, worst fall "
                  f"{result['worst_fall_pct']:.0f}%, beta {result['beta']:.2f}, alpha {result['alpha_pct']:+.2f}% [{result['low_pct']:+.2f}, "
                  f"{result['high_pct']:+.2f}], halves {result['halves_pct'][0]:+.2f} / {result['halves_pct'][1]:+.2f}, p {result['p']:.4f}, "
                  f"Holm over {len(found) + len(earlier)} {holm:.4f}: {verdict}{extra}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
