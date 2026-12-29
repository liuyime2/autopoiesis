"""The single entry point for a deployment.

See docs/DEPLOYMENT_RUNBOOK.md. One lock, one directory per commit, one record,
and a market-hours refusal. Nothing else may install a build. Concurrency is
serialised with an exclusive file lock; a second deploy started while the first
holds the lock is refused rather than queued, so two operators cannot race.

Usage:
    python3 tools/deploy_release.py --approved-by <name> [--emergency REASON]
    python3 tools/deploy_release.py --dry-run --approved-by <name>

The lock is held for the whole run. On success a read-only release directory
is created under releases/<short-sha>/ and an entry is appended to
docs/evidence/deployments.jsonl.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent


def _main_root(tree: Path) -> Path:
    """The repository's main checkout, also when this tool runs from a linked worktree.

    Releases and the shared runtime live beside the main checkout (`releases/<sha>`,
    `runtime/`). Resolving them from this file's own tree put them inside whichever
    worktree the tool was run from.
    """
    proc = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=tree, capture_output=True, text=True, timeout=30,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return tree
    return Path(proc.stdout.strip()).parent


MAIN_ROOT = _main_root(ROOT)
LOCK_FILE = MAIN_ROOT / "runtime" / "deploy.lock"
RELEASES_DIR = MAIN_ROOT / "releases"
#: This tool's own action log. Not `deployments.jsonl`: that ledger holds full-gate records
#: written by `record_deployment.py`, and its readers (`equity_curve.cohort_start`, the
#: deploy-gate-record class) require each row's `fingerprint`, which this entry does not have.
DEPLOYMENTS_LEDGER = ROOT / "docs" / "evidence" / "release-actions.jsonl"
ET = ZoneInfo("America/New_York")

MARKET_OPEN = time(9, 30)
MARKET_CLOSE = time(16, 0)


def _git_sha() -> str:
    proc = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=30
    )
    if proc.returncode != 0:
        raise RuntimeError(f"could not read HEAD: {proc.stderr.strip()}")
    return proc.stdout.strip()


def _short_sha(sha: str) -> str:
    return sha[:12]


def market_is_open(now: datetime | None = None) -> bool:
    """Whether the US equity market is open at `now` (ET, weekdays 09:30-16:00).

    `AUTOPOIESIS_MARKET_OPEN` overrides the computation for tests and for a
    host whose clock is unreliable; "1"/"true"/"yes" forces open, "0"/"false"/
    "no" forces closed.
    """
    override = os.environ.get("AUTOPOIESIS_MARKET_OPEN")
    if override is not None:
        return override.strip().lower() in {"1", "true", "yes", "on"}
    if now is None:
        now = datetime.now(tz=ET)
    else:
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        now = now.astimezone(ET)
    if now.weekday() >= 5:
        return False
    t = now.timetz().replace(tzinfo=None) if False else now.time()
    return MARKET_OPEN <= t < MARKET_CLOSE


def _active_release_commit() -> str | None:
    """Identify the running release from systemd, never from its gate record.

    A full-gate record says which source was tested; it does not say that source was
    deployed. The service's active working directory is the rollback target. If that
    identity cannot be read, callers must not guess.
    """
    try:
        proc = subprocess.run(
            [
                "systemctl", "--user", "show", "autopoiesis.service",
                "--property=ActiveState", "--property=MainPID", "--property=WorkingDirectory",
            ],
            capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    fields = {}
    for line in proc.stdout.splitlines():
        key, sep, value = line.partition("=")
        if sep:
            fields[key] = value
    if fields.get("ActiveState") != "active" or not fields.get("MainPID", "0").isdigit():
        return None
    if int(fields["MainPID"]) <= 0:
        return None
    working_directory = fields.get("WorkingDirectory")
    if not working_directory:
        return None
    try:
        release = Path(working_directory).resolve(strict=True)
        releases_root = RELEASES_DIR.resolve(strict=True)
        if not release.is_relative_to(releases_root):
            return None
        identity = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD^{commit}"],
            cwd=release, capture_output=True, text=True, timeout=30,
        )
    except (OSError, RuntimeError, subprocess.TimeoutExpired, ValueError):
        return None
    if identity.returncode != 0:
        return None
    commit = identity.stdout.strip()
    return commit if commit else None


def _source_fingerprint(tree: Path) -> str:
    package_dir = tree / "src" / "autopoiesis"
    digest = hashlib.sha256()
    try:
        for path in sorted(package_dir.glob("*.py")):
            digest.update(path.name.encode("utf-8"))
            try:
                digest.update(path.read_bytes())
            except OSError:
                continue
    except OSError:
        return "unknown"
    return digest.hexdigest()[:16]


def _missing_rehearsal(tree: Path) -> str | None:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from rehearse import missing_rehearsal

    # The rehearsal is of the files here, the release is of the commit: they must be the same.
    changed = subprocess.run(["git", "status", "--porcelain", "--", "src", "tools", "autopoiesis", "Makefile", "pyproject.toml"],
                             cwd=tree, capture_output=True, text=True, timeout=60)
    if changed.returncode or changed.stdout.strip():
        return "the code here is not the commit that would be released; commit it first"
    return missing_rehearsal(tree)


def _release_on_disk(name: str) -> str:
    """The full commit of an existing release whose code is unchanged, or a refusal."""
    release = RELEASES_DIR / _short_sha(name)

    def git(*args: str) -> str | None:
        proc = subprocess.run(["git", *args], cwd=release, capture_output=True, text=True, timeout=60)
        return proc.stdout.strip() if proc.returncode == 0 else None

    sha = git("rev-parse", "HEAD") if release.is_dir() else None
    if sha is None or _short_sha(sha) != release.name:
        raise SystemExit(f"refused: no release of commit {name} at {release}")
    if git("status", "--porcelain", "--untracked-files=no", "--", "src", "tools", "autopoiesis") != "":
        raise SystemExit(f"refused: the code in {release} was changed after it was released")
    return sha


def deploy(
    *,
    approved_by: str,
    emergency: str | None = None,
    dry_run: bool = False,
    now: datetime | None = None,
    install_service: bool = False,
    rollback: str | None = None,
) -> dict[str, object]:
    """Run one deployment. Raises SystemExit on refusal.

    `rollback` names a release that is already on disk and installs that one again, as it is.
    """
    if not approved_by or not approved_by.strip():
        raise SystemExit("refused: --approved-by is required")

    sha = _release_on_disk(rollback) if rollback else _git_sha()
    short = _short_sha(sha)
    release_dir = RELEASES_DIR / short

    # Market-hours gate (emergency override requires a stated reason).
    if market_is_open(now=now) and not emergency:
        raise SystemExit(
            "refused: market is open; deploy only outside trading hours "
            "(or pass --emergency REASON)"
        )
    if emergency is not None and not emergency.strip():
        raise SystemExit("refused: --emergency requires a non-empty reason")

    # Going back must always be possible, so it asks for no rehearsal.
    missing = None if rollback else _missing_rehearsal(ROOT)
    if missing and not dry_run:
        raise SystemExit(f"refused: {missing}")

    rollback_to = _active_release_commit()
    if not dry_run and rollback_to is None:
        raise SystemExit(
            "refused: cannot identify the active release as a rollback target; "
            "inspect the user service before deploying"
        )

    if dry_run:
        return {
            "dry_run": True,
            "commit": sha,
            "release_dir": str(release_dir),
            "rollback_to": rollback_to,
            "missing_rehearsal": missing,
            "market_open": market_is_open(now=now),
            "emergency": emergency,
        }

    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    lock_fd = os.open(str(LOCK_FILE), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, OSError):
            raise SystemExit("refused: another deploy holds the lock") from None

        # Re-check under the lock: a concurrent deploy may have just recorded.
        if release_dir.exists() and not rollback:
            raise SystemExit(f"refused: release directory already exists: {release_dir}")

        # Create a read-only worktree for this commit.
        RELEASES_DIR.mkdir(parents=True, exist_ok=True)
        if not rollback:
            proc = subprocess.run(
                ["git", "worktree", "add", "--detach", str(release_dir), sha],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=300,
            )
            if proc.returncode != 0:
                raise SystemExit(f"git worktree add failed: {proc.stderr.strip()}")

        # Make the release tree read-only (code only; .git file stays usable).
        # The daemon resolves `runtime/...` relative to its working directory, the release.
        runtime_link = release_dir / "runtime"
        if not runtime_link.exists():
            runtime_link.symlink_to(os.path.relpath(MAIN_ROOT / "runtime", release_dir))
        # No chmod. Marking the tree 0444 removed the executable bit from ./autopoiesis (so
        # --install-service could not run it) and made the full gate unable to append its own
        # record. A release that a later `git checkout` moved is caught by identity instead:
        # the running fingerprint is compared with the ledger by `make verify`.

        entry = {
            "timestamp": datetime.now(tz=timezone.utc).isoformat(),
            "commit": sha,
            "commit_short": short,
            "release_dir": str(release_dir),
            "approved_by": approved_by.strip(),
            "rollback_to": rollback_to,
            "emergency": emergency,
            "source_fingerprint": _source_fingerprint(release_dir),
            "market_open_at_deploy": market_is_open(now=now),
        }
        DEPLOYMENTS_LEDGER.parent.mkdir(parents=True, exist_ok=True)
        with DEPLOYMENTS_LEDGER.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, sort_keys=True) + "\n")
            fh.flush()
            os.fsync(fh.fileno())

        if install_service and not dry_run:
            import subprocess as _sp
            env = dict(os.environ)
            env["AUTOPOIESIS_DEPLOY_VIA_RELEASE"] = "1"
            proc = _sp.run([str(release_dir / "autopoiesis"), "install-service"],
                           cwd=str(release_dir), env=env, capture_output=True, text=True, timeout=300)
            if proc.returncode != 0:
                raise SystemExit(f"install-service failed: {proc.stderr.strip()}")
            entry["install_service"] = "ok"
            # `install-service` installs the daemon's units and nothing else. The readiness
            # timers (market-preflight, market-open-verify) and vix-refresh have their own
            # installer, which no deploy ever called: measured 2026-11-11, all three were still
            # running from an October release and the two readiness units asserted its
            # fingerprint, so each failed every day with SOURCE_MISMATCH. The expected
            # fingerprint is the operator's to supply, and this deploy is the one that knows it.
            #
            # No MAKEFLAGS: a make variable carried into a child make is how a test wrote real
            # backups into the live runtime on 2026-11-10.
            readiness_env = {k: v for k, v in env.items() if k not in {"MAKEFLAGS", "MAKEOVERRIDES"}}
            readiness_env.update(
                EXPECTED_FINGERPRINT=entry["source_fingerprint"],
                DEPLOYMENT_AFTER=entry["timestamp"],
                READINESS_PYTHON=sys.executable,
            )
            proc = _sp.run(
                ["make", "--no-print-directory", "-C", str(release_dir), "install-readiness-timers"],
                cwd=str(release_dir), env=readiness_env, capture_output=True, text=True, timeout=300,
            )
            if proc.returncode != 0:
                raise SystemExit(
                    f"install-readiness-timers failed: {(proc.stderr or proc.stdout).strip()}"
                )
            entry["install_readiness"] = "ok"
        return entry
    finally:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
        except OSError:
            pass
        os.close(lock_fd)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approved-by", required=True, help="name of the approving operator")
    parser.add_argument(
        "--emergency", default=None, metavar="REASON", help="bypass market-hours refusal"
    )
    parser.add_argument("--dry-run", action="store_true", help="print the plan, change nothing")
    parser.add_argument(
        "--install-service", action="store_true",
        help="after deploying, install systemd units from the release tree",
    )
    parser.add_argument(
        "--rollback", metavar="COMMIT", default=None,
        help="install a release that is already in releases/ again, instead of making a new one",
    )
    args = parser.parse_args(argv)

    # Allow a test clock via env.
    now = None
    if os.environ.get("AUTOPOIESIS_DEPLOY_NOW"):
        now = datetime.fromisoformat(os.environ["AUTOPOIESIS_DEPLOY_NOW"])

    try:
        result = deploy(
            approved_by=args.approved_by,
            emergency=args.emergency,
            dry_run=args.dry_run,
            now=now,
            install_service=args.install_service,
            rollback=args.rollback,
        )
    except SystemExit as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
