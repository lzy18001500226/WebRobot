"""Run a resumable visible-profile batch for a new or existing account."""

from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.sync_run import run_sync
from xiaohongshu.scripts.archive_visible_batch import archive_batch, write_json
from xiaohongshu.scripts.collect_visible import collect, snapshot_visible
from xiaohongshu.scripts.merge_note_comments import merge
from xiaohongshu.scripts.plan_history import plan_history
from xiaohongshu.scripts.preview_incremental import read_json


def sync(run, job, session):
    account = run.parent.parent
    snapshot_path = run / "visible-snapshot.json"
    if not snapshot_path.exists():
        snapshot_visible(run, session, job["profile_id"])
    snapshot = read_json(snapshot_path)
    if snapshot["profile_id"] != job["profile_id"]:
        raise ValueError("snapshot_profile_mismatch")

    refresh = job["mode"] == "comments"
    plan_path = run / "archive-plan.json"
    if not plan_path.exists():
        limit = job["limit"] or len(snapshot["note_ids"])
        plan = plan_history(account, snapshot, limit)
        if refresh:
            notes = read_json(account / "catalog.json")["notes"]
            plan["planned_note_ids"] = [key for key in snapshot["note_ids"] if key in notes][:limit]
        write_json(plan_path, plan)
    ids = read_json(plan_path)["planned_note_ids"]
    if not ids:
        return {"selected": 0, "complete": True}
    status = collect(run, plan_path, session, 2.5, comments_only=refresh, comment_steps=220)
    if refresh:
        merges = []
        for note in ids:
            capture = run / "comment-captures" / f"{note}.json"
            if capture.is_file():
                merges.append(merge(run, capture, apply=True))
        return {"selected": len(ids), "updated": sum(row["wrote"] for row in merges),
                "added_comments": sum(row["new_comments"] for row in merges),
                "added_replies": sum(row["new_replies"] for row in merges),
                "complete": status == 0 and len(merges) == len(ids)}
    result = archive_batch(run, plan_path)
    result["complete"] = status == 0 and not (result["missing_capture"] or result["failed"])
    return result


if __name__ == "__main__":
    raise SystemExit(run_sync("xiaohongshu", sync))
