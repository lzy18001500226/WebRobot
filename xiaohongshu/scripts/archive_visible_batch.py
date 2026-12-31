"""Archive verified visible Xiaohongshu captures without redownloading completed notes."""

import argparse
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import httpx

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from xiaohongshu.scripts.archive_sample import candidates, verify
from xiaohongshu.scripts.preview_incremental import add_comment, read_json, validate_id


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def comment_lines(note):
    return "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in note["comments"])


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def tasks_from(note, note_id):
    if (note.get("id") != note_id or not note.get("owner") or note.get("blocked")
            or note.get("source") != f"https://www.xiaohongshu.com/explore/{note_id}" or not note.get("title")):
        raise ValueError("note_identity_not_verified")
    state = note["comment_state"]
    rows = {}
    for row in note["comments"]:
        add_comment(rows, row["id"], row["parent"])
        if not isinstance(row["text"], str):
            raise ValueError("missing_comment_text")
    mismatch = state.get("coverage") == "visible_terminal_count_mismatch" and len(rows) < state["declared"]
    if (not state["ended"] or state["pending"] or state.get("loading")
            or (len(rows) != state["declared"] and not mismatch)
            or len(rows) != len(note["comments"])):
        raise ValueError("comment_coverage_incomplete")
    if any(parent not in rows or rows[parent] is not None for parent in rows.values() if parent is not None):
        raise ValueError("missing_root_comment")

    images = sorted(note["images"], key=lambda item: item["slot"])
    if [row["slot"] for row in images] != list(range(note["gallery_count"])):
        raise ValueError("gallery_slots_incomplete")
    tasks = [{"stem": f"image-{row['slot'] + 1:03d}", "kind": "image", "url": row["url"]} for row in images]
    video = note.get("video")
    if video:
        tasks.append({"stem": "video", "kind": "video", "url": video["media_url"],
                      "expected_duration_ms": round(video["duration"] * 1000)})
    if not tasks or any(not candidates([task["url"]]) for task in tasks):
        raise ValueError("media_not_observed")
    return tasks


def verified_receipt(folder, task):
    path = folder / (task["stem"] + ".receipt.json")
    if not path.is_file():
        return None
    receipt = read_json(path)
    file = folder / receipt["file"]
    if (file.resolve(strict=True).parent != folder.resolve(strict=True) or file.stem != task["stem"]
            or file.stat().st_size != receipt["bytes"] or digest(file) != receipt["sha256"]
            or receipt["source_path"] != urlsplit(task["url"]).path or not receipt["verification"]):
        raise ValueError(f"invalid_existing_receipt: {task['stem']}")
    return receipt


def download(client, folder, task):
    with TemporaryDirectory(dir=folder, prefix="fetch-") as temp:
        part = Path(temp) / "asset.part"
        with client.stream("GET", task["url"]) as response:
            if response.status_code != 200:
                raise ValueError(f"media_http_{response.status_code}: {task['stem']}")
            with part.open("wb") as file:
                for chunk in response.iter_bytes():
                    file.write(chunk)
        validation, ext = verify(part, task)
        target = folder / (task["stem"] + ext)
        if target.exists():
            raise ValueError(f"media_file_exists_without_receipt: {task['stem']}")
        receipt = {"file": target.name, "bytes": part.stat().st_size, "sha256": digest(part),
                   "source_path": urlsplit(task["url"]).path, "verification": validation}
        part.rename(target)
        write_json(folder / (task["stem"] + ".receipt.json"), receipt)
        return receipt


def archive_batch(run, plan_path=None):
    run = run.resolve(strict=True)
    root = run.parent.parent
    if run.parent != root / "runs" or root.parent.name != "xiaohongshu":
        raise ValueError("expected_account_runs_directory")
    snapshot = read_json(run / "visible-snapshot.json")
    plan = read_json(plan_path or run / "delta-preview.json")
    if (plan["platform"] != "xiaohongshu" or snapshot["platform"] != "xiaohongshu"
            or plan["profile_id"] != snapshot["profile_id"]):
        raise ValueError("profile_mismatch")
    ids = [validate_id(value) for value in plan["planned_note_ids" if plan_path else "notes_not_in_baseline"]]
    if len(ids) != len(set(ids)) or not set(ids) <= set(snapshot["note_ids"]):
        raise ValueError("invalid_note_set_for_snapshot")
    index = root / "catalog.json"
    old = read_json(index) if index.exists() else {"profile_id": plan["profile_id"], "notes": {}}
    if old["profile_id"] != plan["profile_id"]:
        raise ValueError("archive_profile_mismatch")
    records = dict(old["notes"])
    stats = {"expected": len(ids), "imported": [], "reused": [], "missing_capture": [], "failed": [], "comment_gaps": [],
             "downloads": 0, "media_reused": 0}
    with httpx.Client(timeout=30, headers={"Referer": "https://www.xiaohongshu.com/"}) as client:
        for note_id in ids:
            path = run / "visible-captures" / (note_id + ".json")
            if not path.is_file():
                stats["missing_capture"].append(note_id)
                continue
            try:
                note = read_json(path)
                tasks = tasks_from(note, note_id)
                state = note["comment_state"]
                if state.get("coverage") == "visible_terminal_count_mismatch":
                    stats["comment_gaps"].append({"note_id": note_id, "visible": len(note["comments"]), "declared": state["declared"]})
                post = root / "posts" / note_id
                if post.is_symlink() or post.resolve() != post:
                    raise ValueError("unsafe_post_path")
                if post.exists():
                    manifest = read_json(post / "manifest.json")
                    if manifest["capture_sha256"] != digest(path):
                        raise ValueError("archived_note_differs_from_this_capture")
                    if ((post / "caption.txt").read_text(encoding="utf-8") != note["title"] + "\n\n" + note["caption"] + "\n"
                            or (post / "comments.jsonl").read_text(encoding="utf-8") != comment_lines(note)):
                        raise ValueError("archived_text_differs_from_capture")
                    if ((post / "media").resolve() != post / "media"
                            or not all(verified_receipt(post / "media", task) for task in tasks)):
                        raise ValueError("archive_has_missing_media_receipts")
                    records[note_id] = manifest
                    stats["reused"].append(note_id)
                    continue

                staged = run / "staged-posts" / note_id
                media = staged / "media"
                if staged.resolve() != staged or media.resolve() != media:
                    raise ValueError("unsafe_staged_directory")
                if not media.exists():
                    media.parent.mkdir(parents=True, exist_ok=True)
                    previous = run / "prepared-media" / note_id
                    if previous.is_dir():
                        if previous.resolve() != previous or media.parent.resolve() != media.parent:
                            raise ValueError("unsafe_prepared_media_path")
                        previous.rename(media)
                    else:
                        media.mkdir()
                receipts = []
                for task in tasks:
                    receipt = verified_receipt(media, task)
                    if receipt:
                        stats["media_reused"] += 1
                    else:
                        receipt = download(client, media, task)
                        stats["downloads"] += 1
                    receipts.append(receipt)
                (staged / "caption.txt").write_text(note["title"] + "\n\n" + note["caption"] + "\n", encoding="utf-8")
                (staged / "source.txt").write_text(note["source"] + "\n", encoding="utf-8")
                (staged / "comments.jsonl").write_text(comment_lines(note), encoding="utf-8")
                manifest = {"note_id": note_id, "title": note["title"], "source": note["source"],
                            "visible_date": note["published"], "capture_sha256": digest(path),
                            "capture_path": str(path.relative_to(root)), "media": len(receipts),
                            "comments": len(note["comments"]), "replies": sum(row["parent"] is not None for row in note["comments"])}
                if state.get("coverage") == "visible_terminal_count_mismatch":
                    manifest["comment_coverage"] = state["coverage"]
                    manifest["comments_declared"] = state["declared"]
                write_json(staged / "manifest.json", manifest)
                post.parent.mkdir(exist_ok=True)
                if staged.resolve() != staged or post.parent.resolve() != post.parent:
                    raise ValueError("unsafe_archive_move")
                staged.rename(post)
                records[note_id] = manifest
                stats["imported"].append(note_id)
            except (OSError, ValueError, KeyError, TypeError, httpx.HTTPError) as error:
                reason = type(error).__name__ if isinstance(error, httpx.HTTPError) else str(error)
                stats["failed"].append({"note_id": note_id, "reason": reason})
    if records != old["notes"]:
        write_json(index, old | {"notes": records})
    stats["archive_items"] = len(records)
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--plan", type=Path, help="An archive plan selecting IDs in the same visible snapshot")
    args = parser.parse_args()
    result = archive_batch(args.run_dir, args.plan)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result["failed"] or result["missing_capture"]))


if __name__ == "__main__":
    raise SystemExit(main())
