"""Prepare, validate, and import new works into an existing Douyin archive."""

import csv
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory, mkdtemp

from .archive import comment_media_tasks, ingest, media_tasks, read_json, sha256, work_url
from .captions import is_archived, is_truncated, verify_caption
from .comment_updates import merge_exports
from .run_state import now, save_json

INDEX_FILES = ("catalog.csv", "works.jsonl", "comments.csv", "comments-status.json", "media-status.json", "creator.json")


def indexed(items, key):
    result = {key(item): item for item in items}
    if len(result) != len(items):
        raise ValueError("duplicate_archive_id")
    return result


def works_index(items):
    result = indexed(items, lambda item: str(item["aweme_id"]))
    if not all(work_id.isdigit() for work_id in result):
        raise ValueError("invalid_work_id")
    return result


def jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        rows = list(reader)
        return reader.fieldnames, rows


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def comment_key(row):
    return str(row["aweme_id"]), str(row["comment"]["cid"])


def media_key(row):
    return str(row["aweme_id"]), row["stem"]


class NewWorksImport:
    def __init__(self, run_directory, *, selected_ids=None):
        self.run = Path(run_directory).resolve(strict=True)
        self.root = self.run.parent.parent
        self.stage = self.run / "new-works"
        if self.run.parent != self.root / "runs" or self.stage.resolve() != self.stage:
            raise ValueError("run_must_be_in_account_runs_directory")
        self.lock = self.root / ".new-works-import.lock"
        if self.lock.exists():
            raise ValueError(f"archive_import_in_progress_or_needs_recovery: {self.lock}")
        self.creator = read_json(self.root / "creator.json")
        self.source = read_json(self.run / "works-export.json")
        source_id = str(self.source["creator"]["douyin_id"])
        run_id = str(read_json(self.run / "run.json")["creator"]["douyin_id"])
        if source_id != str(self.creator["douyin_id"]) or source_id != run_id:
            raise ValueError("archive_and_run_creator_mismatch")
        if self.source.get("complete") is not True:
            raise ValueError("work_list_has_not_completed_pagination")
        self.works = works_index(self.source["works"])
        if selected_ids is not None:
            if len(set(selected_ids)) != len(selected_ids) or not set(selected_ids) <= self.works.keys():
                raise ValueError("invalid_work_selection")
            self.works = {work_id: self.works[work_id] for work_id in selected_ids}

    def selection(self):
        old = works_index(jsonl(self.root / "works.jsonl"))
        return old, {work_id: row for work_id, row in self.works.items() if work_id not in old}

    def preview(self):
        old, new = self.selection()
        return {"status": "preview" if new else "nothing_to_import", "account": self.creator["douyin_id"],
                "source_works": len(self.works), "archive_works": len(old), "already_archived": len(self.works) - len(new),
                "new_works": [{"id": work_id, "url": work_url(row)} for work_id, row in new.items()],
                "stage": str(self.stage)}

    def selected_comments(self, new):
        source = read_json(self.run / "comments-export.json")
        posts = [row for row in source["posts"] if str(row["aweme_id"]) in new]
        by_id = works_index(posts)
        if by_id.keys() != new.keys() or not all(post.get("complete") and post.get("root_complete")
                                                and all(branch.get("complete") for branch in post.get("replies", []))
                                                for post in posts):
            raise ValueError("new_works_comments_not_complete")
        rows = [row for row in source["comments"] if str(row["aweme_id"]) in new]
        subset = {"schema_version": 1, "account": self.source["creator"], "scope": "selected_new_works",
                  "finished": True, "posts": posts, "comments": rows}
        checked = merge_exports({"account": subset["account"], "posts": [], "comments": []}, subset)
        if checked["merge"]["total"] != len(rows):
            raise ValueError("duplicate_comment_id_in_run")
        return subset

    def check_stage(self, new, comments):
        if read_json(self.stage / "raw" / "works.json")["works"] != list(new.values()):
            raise ValueError("prepared_works_no_longer_match_run_selection")
        if read_json(self.stage / "raw" / "comments.json") != comments:
            raise ValueError("prepared_comments_no_longer_match_run_selection")

    def prepare(self):
        _, new = self.selection()
        if not new:
            return self.preview()
        comments = self.selected_comments(new)
        if self.stage.exists():
            self.check_stage(new, comments)
            return self.preview() | {"status": "already_prepared"}
        subset = self.source | {"scope": "selected_new_works", "pages": [], "works": list(new.values())}
        gaps = [{"aweme_id": work_id, "source_url": work_url(row)} for work_id, row in new.items()
                if not row.get("article_info") and is_truncated(row.get("desc", ""))]
        articles = [work_id for work_id, row in new.items() if row.get("article_info")]
        with TemporaryDirectory(dir=self.run, prefix="prepare-") as temp:
            batch = Path(temp) / "new-works"
            batch.mkdir()
            save_json(batch / "raw" / "works.json", subset)
            save_json(batch / "raw" / "comments.json", comments)
            ingest(subset, batch, comments)
            save_json(batch / "caption-quality.json", {"scope": "selected_new_works", "truncated_count": len(gaps), "records": gaps})
            batch.rename(self.stage)
        return self.preview() | {"status": "prepared", "caption_gaps": len(gaps), "articles_to_review": articles}

    def check_payload(self, new, comments):
        self.check_stage(new, comments)
        work_rows = works_index(jsonl(self.stage / "works.jsonl"))
        if work_rows.keys() != new.keys():
            raise ValueError("prepared_work_index_mismatch")
        comment_status = works_index(comments["posts"])
        full_captions = 0
        for work_id, original in new.items():
            post = self.stage / "posts" / work_id
            captured = work_rows[work_id]
            if post.resolve(strict=True) != post or read_json(post / "post.json") != captured:
                raise ValueError(f"post_index_mismatch: {work_id}")
            if (post / "source.txt").read_text(encoding="utf-8").strip() != work_url(original):
                raise ValueError(f"post_source_mismatch: {work_id}")
            caption = (post / "caption.txt").read_text(encoding="utf-8")
            if caption != original.get("desc", ""):
                raise ValueError(f"list_caption_changed: {work_id}")
            if is_truncated(caption):
                if not is_archived(post, work_url(original)) or not verify_caption(
                        (post / "caption.full.txt").read_text(encoding="utf-8"), caption):
                    raise ValueError(f"full_caption_required: {work_id}")
                full_captions += 1
            if original.get("article_info") and (not captured.get("article_info")
                    or captured["article_info"].get("has_more") not in (False, 0)
                    or not (post / "article.md").read_text(encoding="utf-8").strip()):
                raise ValueError(f"full_article_required: {work_id}")
            expected_comments = [row for row in comments["comments"] if str(row["aweme_id"]) == work_id]
            if (jsonl(post / "comments.jsonl") != expected_comments
                    or read_json(post / "comments-status.json") != comment_status[work_id]):
                raise ValueError(f"post_comments_mismatch: {work_id}")

        media = read_json(self.stage / "media-status.json")
        tasks = [task for work in work_rows.values() for task in media_tasks(work)] + comment_media_tasks(comments)
        expected = indexed(tasks, media_key)
        indexed_media = indexed(media["results"], media_key)
        if not media.get("complete") or indexed_media.keys() != expected.keys() or media["total"] != len(expected):
            raise ValueError("prepared_media_not_complete")
        for (work_id, stem), row in indexed_media.items():
            relative = Path(row["file"])
            file = (self.stage / relative).resolve(strict=True)
            media_dir = self.stage / "posts" / work_id / "media"
            if (file.parent != media_dir or relative != file.relative_to(self.stage)
                    or file.stem != stem or row["status"] != "ok"):
                raise ValueError(f"invalid_media_path: {work_id}/{stem}")
            receipt = read_json(media_dir / (stem + ".receipt.json"))
            if (receipt["file"] != file.name or not receipt.get("validation")
                    or file.stat().st_size != receipt["bytes"] or sha256(file) != receipt["sha256"]):
                raise ValueError(f"media_receipt_mismatch: {work_id}/{stem}")
        return work_rows, media, full_captions

    def prepare_indexes(self, destination, old, work_rows, comments, media):
        catalog_fields, catalog = csv_rows(self.root / "catalog.csv")
        staged_fields, staged_catalog = csv_rows(self.stage / "catalog.csv")
        if (catalog_fields != staged_fields or works_index(catalog).keys() != old.keys()
                or works_index(staged_catalog).keys() != work_rows.keys()):
            raise ValueError("catalog_does_not_match_work_index")
        write_csv(destination / "catalog.csv", catalog_fields, staged_catalog + catalog)
        with (destination / "works.jsonl").open("w", encoding="utf-8") as stream:
            for row in (work_rows | old).values():
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")

        fields, historical_comments = csv_rows(self.root / "comments.csv")
        staged_fields, staged_comments = csv_rows(self.stage / "comments.csv")
        key = lambda row: (row["aweme_id"], row["cid"])
        historical_ids = indexed(historical_comments, key)
        staged_ids = indexed(staged_comments, key)
        if (fields != staged_fields or historical_ids.keys() & staged_ids.keys()
                or staged_ids.keys() != {comment_key(row) for row in comments["comments"]}):
            raise ValueError("comment_index_mismatch")
        comment_rows = historical_comments + staged_comments
        write_csv(destination / "comments.csv", fields, comment_rows)
        status = read_json(self.root / "comments-status.json")
        save_json(destination / "comments-status.json", status | {"scope": "historical_comment_union",
                  "unique_comments": len(comment_rows), "posts_recorded": status["posts_recorded"] + len(work_rows),
                  "posts_complete": status["posts_complete"] + len(work_rows)})

        old_media = read_json(self.root / "media-status.json")
        results = old_media["results"] + media["results"]
        indexed(results, media_key)
        save_json(destination / "media-status.json", old_media | {"total": len(results), "results": results})
        save_json(destination / "creator.json", self.creator | {"works_count": len(old) + len(work_rows),
                  "scope": "historical_work_union", "pagination_complete": False, "latest_import_at": now()})
        return len(comment_rows), len(results)

    def apply(self):
        old, new = self.selection()
        if not new:
            return self.preview()
        if not self.stage.is_dir():
            raise ValueError("prepare_new_works_before_importing")
        if (self.stage / "promotion.json").exists():
            raise ValueError("stage_already_imported_but_archive_index_is_missing_works")
        comments = self.selected_comments(new)
        work_rows, media, full_captions = self.check_payload(new, comments)
        root_posts = self.root / "posts"
        if root_posts.resolve(strict=True) != root_posts:
            raise ValueError("archive_posts_must_be_a_local_directory")
        dirs = [(self.stage / "posts" / work_id, root_posts / work_id) for work_id in new]
        if any(target.exists() or target.is_symlink() for _, target in dirs):
            raise ValueError("work_directory_already_exists_outside_index")

        with self.lock.open("x", encoding="utf-8") as token:
            token.write(str(self.run) + "\n")
        recovery_required = False
        try:
            if self.selection() != (old, new):
                raise ValueError("archive_changed_before_import")
            with TemporaryDirectory(dir=self.stage, prefix="indexes-") as temp:
                prepared = Path(temp)
                files = {name: self.root / name for name in INDEX_FILES}
                if any(path.resolve(strict=True) != path for path in files.values()):
                    raise ValueError("archive_index_must_be_a_local_file")
                original_hashes = {name: sha256(path) for name, path in files.items()}
                comment_count, media_count = self.prepare_indexes(prepared, old, work_rows, comments, media)
                backups = Path(mkdtemp(dir=self.stage, prefix="previous-indexes-"))
                for name, path in files.items():
                    if sha256(path) != original_hashes[name]:
                        raise ValueError(f"index_changed_while_preparing_import: {name}")
                    shutil.copy2(path, backups / name)
                moved, replaced = [], []
                result = {"status": "imported", "archive": str(self.root), "run": str(self.run),
                          "new_ids": list(new), "archive_works": len(old) + len(new), "archive_comments": comment_count,
                          "archive_media": media_count, "new_media": media["total"], "full_captions_verified": full_captions,
                          "previous_indexes": str(backups), "imported_at": now()}
                try:
                    for source, target in dirs:
                        source.rename(target)
                        moved.append((source, target))
                    for name, target in files.items():
                        if sha256(target) != sha256(backups / name):
                            raise ValueError(f"index_changed_during_import: {name}")
                        (prepared / name).replace(target)
                        replaced.append(name)
                    save_json(self.stage / "promotion.json", result)
                except (Exception, KeyboardInterrupt):
                    recovery_required = True
                    try:
                        for name in reversed(replaced):
                            restored = prepared / name
                            shutil.copy2(backups / name, restored)
                            restored.replace(files[name])
                        for source, target in reversed(moved):
                            target.rename(source)
                    except OSError as error:
                        raise RuntimeError(f"archive_recovery_required; index backups: {backups}") from error
                    recovery_required = False
                    raise
                return result
        finally:
            if not recovery_required:
                self.lock.unlink()
