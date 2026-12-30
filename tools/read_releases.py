"""Have the language model on this machine read earnings releases (`research/releases.py`). CPU only, no broker, reads no price.

    python tools/read_releases.py --replay runtime/autopoiesis/replay --first 2023-07-01 --last 2025-10-31

It asks an Ollama server on this machine and refuses any other address. One line per release is added to
`sec-releases-read/<fingerprint>.jsonl`; what is there is not asked again, so it can be stopped and started at any time. Releases
are read in an order drawn by chance, so that a run that is not finished is a fair sample. The text is never written out.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import queue
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src")]

from autopoiesis.research import releases

MODEL = "llama3:latest"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("--replay", type=Path, default=ROOT / "runtime" / "autopoiesis" / "replay")
    p.add_argument("--server", nargs="+", default=["http://127.0.0.1:11434"], help="each is given one release at a time")
    p.add_argument("--first", default="2023-07-01")
    p.add_argument("--last", default="2025-10-31")
    p.add_argument("--companies", type=Path, help="JSON list of CIK numbers; others are left out")
    p.add_argument("--limit", type=int, default=0)
    args = p.parse_args(argv)
    if not all(s.startswith(("http://127.0.0.1:", "http://localhost:")) for s in args.server):
        raise SystemExit("only a model on this machine is asked")
    found = [next((m["digest"] for m in requests.get(f"{s}/api/tags", timeout=60).json()["models"] if m["name"] == MODEL), None) for s in args.server]
    digest = found[0]
    if digest is None or len(set(found)) > 1:
        raise SystemExit(f"{MODEL} is not the same on every server")
    free: queue.Queue[str] = queue.Queue()
    for server in args.server:
        free.put(server)
    folder, print_ = args.replay / "sec-releases", releases.fingerprint(MODEL, digest)
    wanted = set(json.loads(args.companies.read_text(encoding="utf-8"))) if args.companies else None
    rows = [r for r in json.loads((folder / "index.json").read_text(encoding="utf-8"))
            if args.first <= r[2] <= args.last and (wanted is None or r[0] in wanted)]
    rows.sort(key=lambda r: hashlib.sha256(r[1].encode()).hexdigest())
    out = args.replay / "sec-releases-read" / f"{print_}.jsonl"
    out.parent.mkdir(mode=0o700, exist_ok=True)
    out.touch(mode=0o600)
    have = {json.loads(line)["adsh"] for line in out.read_text(encoding="utf-8").splitlines()} if out.exists() else set()
    todo = [r for r in rows if r[1] not in have][:args.limit or None]
    print(json.dumps({"model": MODEL, "fingerprint": print_, "releases": len(rows), "to read": len(todo)}), flush=True)
    lock, done = threading.Lock(), Counter()

    def one(row: list) -> None:
        cik, adsh, day, _ = row
        body = gzip.decompress((folder / f"{adsh}.html.gz").read_bytes()).decode("utf-8", "replace")
        got, began = None, time.monotonic()
        readable = bool(releases.excerpt(body))
        if readable:
            server = free.get()
            try:
                reply = requests.post(f"{server}/api/chat", json=releases.request(MODEL, body), timeout=1800)
            finally:
                free.put(server)
            reply.raise_for_status()
            got = releases.answer(reply.json()["message"]["content"])
        line = json.dumps({"adsh": adsh, "cik": cik, "filed": day, "answer": got, "text": readable, "seconds": round(time.monotonic() - began, 1)})
        with lock:
            with out.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
            done["answered" if got else "refused" if readable else "no text"] += 1
            if sum(done.values()) % 100 == 0:
                print(f"{sum(done.values())} of {len(todo)}: {dict(done)}", flush=True)

    with ThreadPoolExecutor(len(args.server)) as pool:
        list(pool.map(one, todo))
    print(json.dumps(done))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
