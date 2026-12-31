"""Shared batch selection and checkpoints for the platform sync scripts."""

import argparse
from datetime import datetime
import json
from pathlib import Path
import re
from subprocess import TimeoutExpired
import sys

ROOT = Path(__file__).resolve().parents[1]


def read_record(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_record(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def lock_platform(stream):
    # Edge commands share the selected tab, so only one batch may drive it at a time.
    if sys.platform == "win32":
        import msvcrt
        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)


def run_sync(platform, sync):
    parser = argparse.ArgumentParser(description=f"Sync {platform} using an existing Playwright session.")
    parser.add_argument("--session", required=True, help="Logged-in Edge session with the creator page selected")
    parser.add_argument("--account", required=True, help="Account directory name under data/<platform>")
    parser.add_argument("--profile-id", help="Creator ID from the profile URL. Required for a new account")
    parser.add_argument("--limit", type=int, help="Maximum works per batch (default 1, 0 for all)")
    parser.add_argument("--comments-only", action="store_true", help="Refresh comments on archived works")
    parser.add_argument("--resume-from", type=Path, help="Resume the saved plan in a sync run directory")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.account) or not re.fullmatch(r"[A-Za-z0-9_-]+", args.session):
        parser.error("Invalid account or session name")
    if args.limit is not None and args.limit < 0:
        parser.error("--limit must be nonnegative")
    if args.resume_from and (args.limit is not None or args.comments_only):
        parser.error("--resume-from uses the saved mode and limit")
    account = ROOT / "data" / platform / args.account
    runs = account / "runs"
    if runs.resolve() != runs:
        parser.error("Unexpected account or runs directory link")
    try:
        if args.resume_from:
            run = args.resume_from.resolve(strict=True)
            if run.parent != runs or not run.name.startswith("sync-"):
                parser.error("Choose a sync batch under the specified account")
            job = read_record(run / "job.json")
            if job["platform"] != platform or (args.profile_id and args.profile_id != job["profile_id"]):
                parser.error("The saved batch belongs to another platform or profile")
        else:
            index, key = ("creator.json", "sec_user_id") if platform == "douyin" else ("catalog.json", "profile_id")
            saved = read_record(account / index)[key] if (account / index).is_file() else None
            profile = args.profile_id or saved
            if not profile or not re.fullmatch(r"[A-Za-z0-9_-]+", profile):
                parser.error("Supply --profile-id from the creator URL for the first run")
            if saved and saved != profile:
                parser.error("The account directory belongs to another profile")
            if args.comments_only and not saved:
                parser.error("Archive works before refreshing their comments")
            job = {"platform": platform, "profile_id": profile, "mode": "comments" if args.comments_only else "new",
                   "limit": args.limit if args.limit is not None else 1}
            run = runs / datetime.now().strftime("sync-%Y%m%d-%H%M%S-%f")
            run.mkdir(parents=True, exist_ok=False)
            write_record(run / "job.json", job)
        print(f"Run: {run}", flush=True)
        with (account.parent / ".sync.lock").open("a+b") as lock:
            lock_platform(lock)
            if (run / "done.json").exists():
                print(json.dumps({"status": "already_completed", "run": str(run)}, ensure_ascii=False))
                return 0
            result = sync(run, job, args.session)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            if not result["complete"]:
                return 1
            write_record(run / "done.json", result)
            return 0
    except (OSError, KeyError, ValueError, RuntimeError, TimeoutExpired) as error:
        print(f"Sync stopped: {error}", file=sys.stderr)
        return 1
