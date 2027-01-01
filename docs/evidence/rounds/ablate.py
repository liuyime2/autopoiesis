"""Take one part at a time out of the learned system. SYNTHETIC effects on real returns; no return the system earned is worked out or printed.

    PYTHONPATH=src:tools python docs/evidence/rounds/ablate.py REPLAY > ablation.json

Every version meets the same 96 worlds, which no round has used. `sure` is what a world earns over its standard error, so the difference
between two versions is paired. That a part helps to find planted effects does not say that there are real ones.
"""

import json
import sys
from pathlib import Path

import numpy as np

import rounds
from autopoiesis.research import alpha_loop
from autopoiesis.research.trials import read_trials

BLOCKS = (1000, 1001)
kept = read_trials(rounds.LEDGER, strict=True)[-1]["setting"]
PARTS = {
    "whole system": {},
    "words of reports and releases": {"also": ()},
    "even risk": {"even_risk": False},
    "companies 501 to 1500": {"ranks": (0, 500)},
    "15 of the 20 sources of common risk": {"factors": 5},
    "memory of 2018 to 2021": {"memory": False},
    "every signal at the same risk": {"even_signals": False},
}

if __name__ == "__main__":
    bench, out = rounds.Bench(Path(sys.argv[1]), {}, 24, Path("/dev/null")), {}
    for name, change in PARTS.items():
        how = rounds.Setting(**{**kept, **change})
        net = np.concatenate([whole["net"] for _, whole in rounds.plans(bench.tables(how), how)])
        sets = [bench.worlds(how, b) for b in BLOCKS]
        got = {k: float(np.mean([s[k] for s in sets])) for k in ("found", "found_text", "false_passes", "reaches_account_pct") if k in sets[0]}
        got["error_pct"] = alpha_loop.verdict(net)["se_pct"]
        got |= {k: [x for s in sets for x in s[k]] for k in ("sure", "sure_text") if k in sets[0]}
        for k in ("sure", "sure_text"):
            if k in got and "whole system" in out:
                gap = np.array(out["whole system"][k]) - np.array(got[k])
                got[k + "_lost"], got[k + "_lost_se"] = float(gap.mean()), float(gap.std(ddof=1) / len(gap) ** 0.5)
        got["learning_ahead_t"] = [s["lead_t"] for s in sets]
        out[name] = got
        print(name, {k: v if isinstance(v, list) else round(v, 3) for k, v in got.items() if k not in ("sure", "sure_text")}, file=sys.stderr, flush=True)
    print(json.dumps(out))
