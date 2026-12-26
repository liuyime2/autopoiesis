"""Share of (member, weekly reset) pairs with each measure, by year. Reads no return.

    PYTHONPATH=src python coverage.py <replay folder> [dev|confirm]
"""
import collections
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, "tools")
import signal_breadth as tool
from autopoiesis.research import breadth, filings

replay, phase = Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "dev"
panel, start, end = tool.load(phase, replay)
breadth.attach_filings(panel, json.loads((replay / ("filings.json" if phase == "dev" else "filings-confirm.json")).read_text()))
have, total, missing = collections.defaultdict(collections.Counter), collections.Counter(), collections.Counter()
for t in range(start, end, breadth.EVERY):
    u = t - breadth.DELAY
    cols, year = breadth.eligible(panel, u), panel.calendar[t].year
    total[year] += len(cols)
    for name in filings.MEASURES:
        x = np.isfinite(breadth.FIELDS[name][0](panel, u, 252, cols))
        have[name][year] += int(x.sum())
        if name == "cash_profit":
            missing.update(panel.symbols[c] for c in cols[~x])
for name, by in have.items():
    print(f"{name}: {sum(by.values()) / sum(total.values()):.1%}", {y: f"{by[y] / total[y]:.0%}" for y in sorted(total)})
print("missing most often:", len(missing), "names;", [f"{s} {n}" for s, n in missing.most_common(45)])
