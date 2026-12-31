"""Check that new batches are validated, imported once, and recover from write errors."""

import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

from douyin.core.archive import ingest, media_tasks, read_json, sha256, verify_media, work_url
from douyin.core.new_works import INDEX_FILES, NewWorksImport
from douyin.core.run_state import save_json
from douyin.scripts.caption_collect import save_caption
from douyin.scripts.sync import initialize_archive


class NewWorksTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "archive"
        self.run = self.root / "runs" / "run-1"
        self.run.mkdir(parents=True)
        self.creator = {"douyin_id": "99", "nickname": "Example"}
        self.old = self.make_work("101", "Old caption")
        self.new = self.make_work("102", "新图文前缀……版本过低，升级后可展示全部信息")
        ingest(self.work_export([self.old]), self.root, self.comment_export("101", "201"))
        save_json(self.root / "media-status.json", {"complete": True, "total": 0, "results": []})
        save_json(self.run / "run.json", {"creator": self.creator})
        save_json(self.run / "works-export.json", self.work_export([self.old, self.new]))
        save_json(self.run / "comments-export.json", self.comment_export("102", "202"))
        self.batch = NewWorksImport(self.run)

    def make_work(self, work_id, caption):
        return {"aweme_id": work_id, "create_time": 1700000000, "desc": caption,
                "images": [{"url_list": ["https://example.org/image.png"], "width": 2, "height": 2}]}

    def work_export(self, works):
        return {"creator": self.creator, "collected_at": "2026-12-03", "complete": True, "pages": [], "works": works}

    def comment_export(self, work_id, cid):
        return {"posts": [{"aweme_id": work_id, "complete": True, "root_complete": True}],
                "comments": [{"aweme_id": work_id, "parent_comment_id": None, "comment": {"cid": cid, "text": "Example"}}]}

    def indexes(self):
        return {name: (self.root / name).read_bytes() for name in INDEX_FILES}

    def ready_batch(self):
        self.batch.prepare()
        post = self.batch.stage / "posts" / "102"
        job = {"id": "102", "url": work_url(self.new)}
        save_caption(post, job, {"text": "新图文前缀。这里是详细说明。", "expanded": True, "emoji": 0})
        media = post / "media"
        media.mkdir()
        file = media / "001.png"
        Image.new("RGB", (2, 2)).save(file)
        validation, _ = verify_media(file, media_tasks(self.new)[0])
        save_json(media / "001.receipt.json", {"file": file.name, "sha256": sha256(file),
                  "bytes": file.stat().st_size, "validation": validation})
        save_json(self.batch.stage / "media-status.json", {"complete": True, "total": 1, "results": [
            {"aweme_id": "102", "stem": "001", "status": "ok", "file": file.relative_to(self.batch.stage).as_posix()}
        ]})
        return file

    def test_previews_only_new_ids_and_applies_once(self):
        self.assertEqual([row["id"] for row in self.batch.preview()["new_works"]], ["102"])
        self.assertFalse(self.batch.stage.exists())
        self.ready_batch()
        self.assertEqual(self.batch.prepare()["status"], "already_prepared")
        self.assertEqual(self.batch.apply()["new_ids"], ["102"])
        self.assertTrue((self.root / "posts" / "102" / "media" / "001.png").is_file())
        with (self.root / "comments.csv").open(encoding="utf-8-sig", newline="") as stream:
            self.assertEqual([row["cid"] for row in csv.DictReader(stream)], ["201", "202"])
        first = self.indexes()
        self.assertEqual(NewWorksImport(self.run).apply()["status"], "nothing_to_import")
        self.assertEqual(self.indexes(), first)

    def test_rejects_missing_caption_and_changed_media_before_importing(self):
        before = self.indexes()
        self.batch.prepare()
        with self.assertRaisesRegex(ValueError, "full_caption_required"):
            self.batch.apply()
        file = self.ready_batch()
        file.write_bytes(file.read_bytes() + b"extra")
        with self.assertRaisesRegex(ValueError, "media_receipt_mismatch"):
            self.batch.apply()
        self.assertEqual(self.indexes(), before)
        self.assertFalse((self.root / "posts" / "102").exists())

    def test_restores_indexes_and_staged_files_after_write_failure(self):
        self.ready_batch()
        before = self.indexes()
        replace = Path.replace

        def fail_at_comments_csv(source, target):
            if target == self.root / "comments.csv":
                raise OSError("simulated index write failure")
            return replace(source, target)

        with patch.object(Path, "replace", fail_at_comments_csv), self.assertRaisesRegex(OSError, "simulated"):
            self.batch.apply()
        self.assertEqual(self.indexes(), before)
        self.assertTrue((self.batch.stage / "posts" / "102" / "media" / "001.png").is_file())
        self.assertFalse((self.root / "posts" / "102").exists())
        self.assertFalse(self.batch.lock.exists())

    def test_refuses_to_prepare_unfinished_comments(self):
        comments = read_json(self.run / "comments-export.json")
        comments["posts"][0]["complete"] = False
        save_json(self.run / "comments-export.json", comments)
        with self.assertRaisesRegex(ValueError, "new_works_comments_not_complete"):
            self.batch.prepare()
        self.assertFalse(self.batch.stage.exists())

    def test_first_run_selects_only_the_requested_works_and_reuses_the_archive(self):
        root = self.root.parent / "fresh"
        run = root / "runs" / "first"
        run.mkdir(parents=True)
        creator = self.creator | {"sec_user_id": "example-author"}
        initialize_archive(root, creator)
        save_json(run / "run.json", {"creator": creator})
        save_json(run / "works-export.json", self.work_export([self.old, self.new]) | {"creator": creator})
        save_json(run / "comments-export.json", self.comment_export("102", "202"))
        batch = NewWorksImport(run, selected_ids=["102"])
        self.assertEqual(batch.prepare()["status"], "prepared")
        self.assertEqual([item["id"] for item in batch.preview()["new_works"]], ["102"])
        before = [(root / name).stat().st_mtime_ns for name in INDEX_FILES]
        initialize_archive(root, creator)
        self.assertEqual(before, [(root / name).stat().st_mtime_ns for name in INDEX_FILES])
        with self.assertRaisesRegex(ValueError, "archive_creator_mismatch"):
            initialize_archive(root, creator | {"sec_user_id": "another-author"})
