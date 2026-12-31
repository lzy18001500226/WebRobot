"""Regression checks for preserving full article bodies and comment attachments."""

import copy
import csv
import tempfile
import unittest
from pathlib import Path

from douyin.core.archive import comment_media_tasks, ingest, read_json


class ArchiveTests(unittest.TestCase):
    def test_reimport_preserves_full_article_and_deduplicates_comments(self):
        export = {"creator": {}, "collected_at": "2026-11-17", "pages": [], "works": [
            {"aweme_id": "123", "create_time": 0, "desc": "caption", "article_info": {
                "has_more": True, "article_content": '{"markdown":"preview"}'}}
        ]}
        article = {"articles": [{"aweme_id": "123", "complete": True, "markdown": "full body", "html": "<p>full body</p>"}]}
        row = {"aweme_id": "123", "parent_comment_id": None, "comment": {"cid": "456", "text": "raw comment"}}
        comments = {"comments": [row, row], "posts": [{"aweme_id": "123", "complete": True}]}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ingest(copy.deepcopy(export), root, articles_export=article)
            ingest(copy.deepcopy(export), root, comments_export=comments)
            self.assertEqual((root / "posts/123/article.md").read_text(), "full body")
            self.assertEqual((root / "posts/123/article.html").read_text(), "<p>full body</p>")
            self.assertFalse(read_json(root / "posts/123/post.json")["article_info"]["has_more"])
            self.assertEqual(len((root / "posts/123/comments.jsonl").read_text().splitlines()), 1)
            with (root / "comments.csv").open(encoding="utf-8-sig", newline="") as stream:
                self.assertEqual(len(list(csv.DictReader(stream))), 1)

    def test_comment_images_and_stickers_are_download_tasks(self):
        row = {"aweme_id": "123", "comment": {"cid": "456", "image_list": [
            {"origin_url": {"url_list": ["https://example.org/image"]}}],
            "sticker": {"animate_url": {"url_list": ["https://example.org/sticker"]}}}}
        tasks = comment_media_tasks({"comments": [row, row]})
        self.assertEqual(len(tasks), 2)
        self.assertEqual({t["stem"] for t in tasks}, {"comment-456-image-001", "comment-456-sticker"})


if __name__ == "__main__":
    unittest.main()
