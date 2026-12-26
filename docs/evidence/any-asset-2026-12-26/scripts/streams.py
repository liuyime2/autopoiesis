"""Join the two windows `names.py` wrote into one price file per number of names, for `make backtest`.

    python streams.py <folder of names.py output> <funds folder>
"""
import csv
import pathlib
import sys

source, target = map(pathlib.Path, sys.argv[1:])
for names in (10, 25, 50, 100, 250):
    rows = [r for phase in ("history", "dev") for r in csv.DictReader((source / f"{phase}-{names}.csv").open())]
    assert [r["date"] for r in rows] == sorted({r["date"] for r in rows})
    level, lines = 1.0, ["date,value"]
    for r in rows:
        level *= 1 + float(r["net"])
        lines.append(f"{r['date']},{level!r}")
    path = target / f"stream-v8-{names}.csv"
    path.write_text("\n".join(lines) + "\n")
    path.chmod(0o600)
    print(path.name, len(rows), rows[0]["date"], rows[-1]["date"])
