"""Can the next profit report be foretold from accounts that were public, and how sharp is such a test? Reads no price and no return.

Label: the profit of twelve months in the next report is above that of this one, so the coming quarter beats the same quarter a year before.
Companies: the 500 largest until 2021 and the 1,500 largest from 2022, so the kept companies stay unread. Nothing filed after 2025-10-31.
Run: OMP_NUM_THREADS=1 PYTHONPATH=src:tools python foretell_profit.py <replay folder>
"""

import bisect
import json
import multiprocessing
import sys
from datetime import date
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

REPLAY = Path(sys.argv[1])
NONE = float("nan")


def read():
    volume = {}
    for name in ("universe-2016-v2", "universe-2020-v2"):
        volume |= json.loads((REPLAY / f"{name}-months.json").read_text())
    months = sorted(volume)
    largest = {m: set(sorted(volume[m], key=lambda t: -volume[m][t])[:500 if m < "2022" else 1500]) for m in months}
    for name, first, last in (("filings-2016-v3.json", "0", "2021-12-31"), ("filings-v3.json", "2022-01-01", "2025-10-31")):
        filed = json.loads((REPLAY / name).read_text())
        keys = sorted({k for t in list(filed)[:3000] for _, m in filed[t] for k in m if not k.endswith("_year_ago")} - {"accruals", "cash_profit"})
        for ticker, reports in filed.items():
            r = [(day, m) for day, m in reports if day <= "2025-10-31"]
            for i in range(len(r) - 1):
                (day, m), (after, n) = r[i], r[i + 1]
                size = m.get("assets") or 0
                gap = (date.fromisoformat(after) - date.fromisoformat(day)).days
                if not first <= day <= last or ticker not in largest[months[max(bisect.bisect_right(months, day[:7]) - 2, 0)]]:
                    continue
                if not 40 <= gap <= 150 or size <= 0 or "income" not in m or "income" not in n:
                    continue
                x = [v for k in keys for v in (m.get(k, NONE) / size, (m.get(k, NONE) - m.get(k + "_year_ago", NONE)) / size)]
                changes = [(r[j][1].get("income", NONE) - r[j - 1][1].get("income", NONE)) / size if j > 0 else NONE for j in range(i, i - 4, -1)]
                yield day, after, x + changes, changes[0], n["income"] > m["income"]


def sign(v):
    return np.column_stack([np.nan_to_num(np.sign(v)), np.isnan(v)])


def foretell(quarter):
    """Learns from reports whose outcome was filed before the quarter began, then speaks about the quarter."""
    train, test = AFTER < f"{quarter[:4]}-{3 * int(quarter[-1]) - 2:02d}-01", QUARTER == quarter
    if train.sum() < 2500 or test.sum() < 100:
        return None
    trees = HistGradientBoostingClassifier(max_iter=150, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, l2_regularization=10, random_state=0)
    full = trees.fit(X[train], Y[train]).predict_proba(X[test])[:, 1]
    plain = LogisticRegression().fit(sign(LAST[train]), Y[train]).predict_proba(sign(LAST[test]))[:, 1]
    y = Y[test]
    return [roc_auc_score(y, full), roc_auc_score(y, plain), np.mean((full > 0.5) == y), np.mean((plain > 0.5) == y), len(y)]


rows = list(read())
DAY, AFTER, LAST, Y = np.array([r[0] for r in rows]), np.array([r[1] for r in rows]), np.array([r[3] for r in rows]), np.array([r[4] for r in rows])
X = np.clip(np.array([r[2] for r in rows]), -50, 50)
QUARTER = np.array([f"{d[:4]}Q{(int(d[5:7]) - 1) // 3 + 1}" for d in DAY])
with multiprocessing.get_context("fork").Pool(20) as pool:
    got = np.array([g for g in pool.map(foretell, sorted(set(QUARTER))) if g])
print(f"{len(got)} quarters, {int(got[:, 4].sum())} reports foretold")
for what, v in (("order right (AUC), 27 accounts", got[:, 0]), ("order right (AUC), last change only", got[:, 1]), ("lead", got[:, 0] - got[:, 1]),
                ("direction right, 27 accounts", got[:, 2]), ("direction right, last change only", got[:, 3]), ("lead", got[:, 2] - got[:, 3])):
    print(f"{what}: {v.mean():.3f} (s.e. {v.std(ddof=1) / len(v) ** 0.5:.3f}), above zero in {np.mean(v > 0):.0%} of quarters")
