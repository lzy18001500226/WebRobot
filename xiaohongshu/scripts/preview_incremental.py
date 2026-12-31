"""Compare a visible Xiaohongshu snapshot with a previous platform export."""

import argparse
import json
from pathlib import Path
import re


ID = re.compile(r"[0-9a-f]{24}\Z")


def validate_id(value):
    if not isinstance(value, str) or ID.fullmatch(value) is None:
        raise ValueError("invalid_xiaohongshu_id")
    return value


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def add_comment(rows, cid, parent):
    cid = validate_id(cid)
    parent = validate_id(parent) if parent is not None else None
    if cid in rows and rows[cid] != parent:
        raise ValueError("conflicting_comment_parent")
    rows[cid] = parent


def baseline_comments(sample):
    rows = {}
    for page in sample.get("comments", []):
        for comment in page.get("comments", []):
            add_comment(rows, comment["id"], None)
            for reply in comment.get("subComments", []):
                add_comment(rows, reply["id"], comment["id"])
    reply_sample = sample.get("replySample")
    if reply_sample:
        for page in reply_sample["pages"]:
            for reply in page.get("comments", []):
                add_comment(rows, reply["id"], reply_sample["rootCommentId"])
    return rows


def compare(baseline, snapshot):
    if baseline["platform"] != "xiaohongshu" or snapshot["platform"] != "xiaohongshu":
        raise ValueError("expected_xiaohongshu_snapshots")
    profile = validate_id(baseline["creator"]["profileId"])
    if profile != snapshot["profile_id"]:
        raise ValueError("creator_profile_mismatch")
    old_notes = {validate_id(note["noteId"]) for page in baseline["listPages"] for note in page["notes"]}
    current_notes = {validate_id(note) for note in snapshot["note_ids"]}
    if not current_notes:
        raise ValueError("snapshot_has_no_observed_notes")
    samples = {sample["noteId"]: sample for sample in baseline.get("samples", [])}
    results = []
    for current in snapshot.get("comment_samples", []):
        note = validate_id(current["note_id"])
        if note not in current_notes:
            raise ValueError("comment_sample_outside_observed_notes")
        earlier = samples.get(note, {})
        old_rows = baseline_comments(earlier)
        rows = {}
        for row in current["comments"]:
            add_comment(rows, row["id"], row["parent"])
        if any(parent not in rows or rows[parent] is not None for parent in rows.values() if parent is not None):
            raise ValueError("missing_root_in_visible_comment_sample")
        if any(rows[cid] != old_rows[cid] for cid in rows.keys() & old_rows.keys()):
            raise ValueError("changed_parent_in_visible_comment_sample")
        added = rows.keys() - old_rows.keys()
        baseline_complete = bool(earlier.get("rootComplete") and earlier.get("repliesComplete"))
        visible_sample_complete = bool(current["end"] and not current["controls_pending"]
                                       and len(rows) == current["visible_count"])
        results.append({"note_id": note, "baseline_ids": len(old_rows), "visible_ids": len(rows),
                        "baseline_complete": baseline_complete, "visible_sample_complete": visible_sample_complete,
                        "ids_not_in_baseline": sorted(added), "distinct_root_additions": sum(rows[cid] is None for cid in added),
                        "distinct_reply_additions": sum(rows[cid] is not None for cid in added)})
    return {"platform": "xiaohongshu", "profile_id": profile, "baseline_notes": len(old_notes),
            "observed_notes": len(current_notes), "also_in_baseline": len(current_notes & old_notes),
            "notes_not_in_baseline": sorted(current_notes - old_notes), "baseline_not_seen_in_snapshot": sorted(old_notes - current_notes),
            "listing_evidence": snapshot["listing_evidence"], "comment_samples": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--snapshot", required=True, type=Path)
    parser.add_argument("--output", type=Path, help="Optional new file for the comparison; previous exports stay intact")
    args = parser.parse_args()
    try:
        result = compare(read_json(args.baseline), read_json(args.snapshot))
        text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            with args.output.open("x", encoding="utf-8") as file:
                file.write(text)
        print(text, end="")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Comparison stopped: {exc}\n")


if __name__ == "__main__":
    main()
