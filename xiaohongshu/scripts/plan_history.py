"""Plan a bounded history batch using a visible catalogue and local archive state."""

import argparse
import json
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from xiaohongshu.scripts.archive_sample import tasks_for
from xiaohongshu.scripts.archive_visible_batch import digest
from xiaohongshu.scripts.preview_incremental import read_json, validate_id


def plan_history(account, snapshot, limit):
    profile = validate_id(snapshot["profile_id"])
    if snapshot["platform"] != "xiaohongshu":
        raise ValueError("not_xiaohongshu_snapshot")
    catalog = read_json(account / "catalog.json")
    if catalog["profile_id"] != profile:
        raise ValueError("archive_profile_mismatch")
    observed = {validate_id(note) for note in snapshot["note_ids"]}
    archives = set(catalog["notes"]) & observed
    pending = observed - archives
    reuse = {}
    media_only = {}
    partial = set()
    for probe in sorted(account.glob("probe-*")):
        source_path, validation_path = probe / "probe.json", probe / "media-validation.json"
        if not source_path.is_file() or not validation_path.is_file():
            continue
        source, validation = read_json(source_path), read_json(validation_path)
        if source["creator"]["profileId"] != profile:
            continue
        for sample in source["samples"]:
            note_id = sample["noteId"]
            if note_id not in pending:
                continue
            partial.add(note_id)
            notes = [item["noteCard"] for item in sample.get("detail", {}).get("items", [])
                     if item["noteCard"]["noteId"] == note_id]
            if len(notes) != 1:
                continue
            expected = {task["stem"] for task in tasks_for(notes[0])}
            files = {row["stem"]: row for row in validation["files"] if row["note_id"] == note_id}
            if not expected or expected != files.keys():
                continue
            for row in files.values():
                path = (probe / row["path"]).resolve()
                if (not path.is_relative_to(probe / "posts" / note_id) or not path.is_file()
                        or path.stat().st_size != row["bytes"] or digest(path) != row["sha256"]):
                    break
            else:
                record = {"probe_directory": str(probe), "verified_media": len(files)}
                if sample.get("rootComplete") and sample.get("repliesComplete"):
                    reuse[note_id] = record
                else:
                    media_only[note_id] = record
    ordered = sorted(reuse, reverse=True) + sorted(media_only.keys() - reuse.keys(), reverse=True) + sorted(
        pending - reuse.keys() - media_only.keys(), reverse=True)
    return {"platform": "xiaohongshu", "profile_id": profile, "source": "visible_note_catalogue",
            "observed_notes": len(observed), "formal_archives": len(archives), "pending_notes": len(pending),
            "pending_note_ids": ordered, "ready_legacy": reuse, "legacy_media_to_reuse": {
                note_id: data for note_id, data in media_only.items() if note_id not in reuse},
            "partial_legacy": sorted(partial - reuse.keys()),
            "planned_note_ids": ordered[:limit]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account-root", required=True, type=Path)
    parser.add_argument("--snapshot", required=True, type=Path)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")
    try:
        result = plan_history(args.account_root.resolve(strict=True), read_json(args.snapshot), args.limit)
        if args.output:
            with args.output.open("x", encoding="utf-8") as file:
                file.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        print(json.dumps({k: v for k, v in result.items() if k != "pending_note_ids"}, ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Plan stopped: {error}\n")


if __name__ == "__main__":
    main()
