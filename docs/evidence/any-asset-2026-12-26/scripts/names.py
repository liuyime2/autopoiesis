"""Daily net returns of v8's registered score holding the top 10, 25, 50, 100 or 250 of 500 members. REAL bars to 2025-10-31.

    python names.py <runtime dir> <dev|history> <names> <out.csv>
"""
import datetime as dt
import pathlib
import sys

sys.path[:0] = ["src", "tools"]
from run_gate_calibration import load_universe_panel
from run_xsection_v5 import window

from autopoiesis.research import xsection as X

root, phase, names, out = pathlib.Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]), pathlib.Path(sys.argv[4])
cache, before, first, last = {
    "dev": ("universe-1Day-adjall", dt.date(2025, 11, 1), dt.date(2021, 8, 2), dt.date(2025, 10, 31)),
    "history": ("universe-2016-asof-all", dt.date(2021, 7, 31), dt.date(2017, 1, 3), dt.date(2021, 7, 30)),
}[phase]
panel, _ = load_universe_panel(root / "replay" / cache, before, 500, 5, 8)
start, end = window(panel["calendar"], first, last)
market, net, stats = X.overlapping_tranche_series(panel, start, end, next(iter(X.V8.values())), keep=500 // names,
                                                  buffer_mult=X.V8_BUFFER, tranches=X.V8_TRANCHES, cost=.002)
days = panel["calendar"][start:end]
assert len(days) == len(net), (len(days), len(net))
out.write_text("date,market,net\n" + "".join(f"{d},{m!r},{x!r}\n" for d, m, x in zip(days, map(float, market), map(float, net), strict=True)))
print(phase, names, "one-way turnover a year %.1f" % (stats["mean_turnover"] * 252))
