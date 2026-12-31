"""Append verified comment IDs without changing the original note archive."""

import argparse
import json
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from xiaohongshu.scripts.archive_visible_batch import digest, write_json
from xiaohongshu.scripts.preview_incremental import add_comment, read_json, validate_id


def index_rows(rows):
    parents = {}
    indexed = {}
    for row in rows:
        cid = row["id"]
        add_comment(parents, cid, row["parent"])
        if not isinstance(row["text"], str) or cid in indexed:
            raise ValueError("invalid_comment_text_or_duplicate_id")
        indexed[cid] = row
    if any(parent not in parents or parents[parent] is not None for parent in parents.values() if parent is not None):
        raise ValueError("comment_reply_missing_root")
    return indexed


def merge(run, capture, *, apply=False):
    run = run.resolve(strict=True)
    capture = capture.resolve(strict=True)
    root = run.parent.parent
    if run.parent != root / "runs" or root.parent.name != "xiaohongshu" or not capture.is_relative_to(run):
        raise ValueError("capture_must_be_in_account_run")
    observation = read_json(capture)
    note_id = validate_id(observation["id"])
    if (not observation["owner"] or observation["blocked"]
            or observation["source"] != f"https://www.xiaohongshu.com/explore/{note_id}"):
        raise ValueError("comment_source_unverified")
    catalog = read_json(root / "catalog.json")
    if catalog["profile_id"] != observation["profile_id"] or note_id not in catalog["notes"]:
        raise ValueError("note_not_in_matching_formal_archive")
    state = observation["comment_state"]
    new_rows = index_rows(observation["comments"])
    if not state["ended"] or state["pending"] or state["declared"] != len(new_rows):
        raise ValueError("comment_sample_not_complete")

    post = root / "posts" / note_id
    if post.resolve(strict=True) != post:
        raise ValueError("unsafe_post_directory")
    manifest = read_json(post / "manifest.json")
    if manifest != catalog["notes"][note_id]:
        raise ValueError("archive_post_manifest_mismatch")
    original = post / "comments.jsonl"
    baseline = index_rows(json.loads(line) for line in original.read_text(encoding="utf-8").splitlines())
    target = post / "comments-current.json"
    prior = baseline
    if target.exists():
        cache = read_json(target)
        if (cache["note_id"] != note_id or cache["original_sha256"] != digest(original)):
            raise ValueError("comment_rollup_baseline_changed")
        prior = index_rows(cache["comments"])
        if any(prior.get(cid) != row for cid, row in baseline.items()):
            raise ValueError("comment_rollup_lost_original_rows")

    for cid in prior.keys() & new_rows.keys():
        if prior[cid]["parent"] != new_rows[cid]["parent"]:
            raise ValueError("comment_parent_changed")
    additions = [row for cid, row in new_rows.items() if cid not in prior]
    combined = list(prior.values()) + additions
    wrote = bool(apply and additions)
    if wrote:
        write_json(target, {"note_id": note_id, "original_sha256": digest(original),
                            "last_capture": str(capture.relative_to(root)), "last_capture_sha256": digest(capture),
                            "comments": combined})
    return {"note_id": note_id, "initial_rows": len(prior), "visible_in_capture": len(new_rows),
            "new_comments": sum(row["parent"] is None for row in additions),
            "new_replies": sum(row["parent"] is not None for row in additions), "total": len(combined),
            "wrote": wrote, "output": str(target)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--apply", action="store_true", help="Save added rows in the separate comment rollup")
    args = parser.parse_args()
    try:
        print(json.dumps(merge(args.run_dir, args.capture, apply=args.apply), ensure_ascii=False, indent=2))
    except (OSError, KeyError, ValueError, TypeError) as error:
        parser.exit(1, f"Merge stopped: {error}\n")


if __name__ == "__main__":
    main()
