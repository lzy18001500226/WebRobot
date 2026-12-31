"""Verify that incomplete pages and repeated runs do not alter history."""

import unittest

from douyin.core.comment_updates import merge_exports


def post(work_id, complete=True):
    return {"aweme_id": work_id, "complete": complete, "root_complete": complete}


def row(work_id, cid, parent=None):
    return {"aweme_id": work_id, "comment": {"cid": cid}, "parent_comment_id": parent}


class CommentUpdateTests(unittest.TestCase):
    def test_merges_new_records_once_without_importing_incomplete_works(self):
        known = row("1", "10")
        base = {"account": {"douyin_id": "8"}, "posts": [post("1"), post("2")], "comments": [known]}
        reply = row("1", "11", "10")
        new_root = row("1", "12")
        incoming = {"posts": [post("1"), post("2", False)],
                    "comments": [known, reply, new_root, row("2", "13")]}
        first = merge_exports(base, incoming)
        self.assertEqual(first["comments"], [known, reply, new_root])
        self.assertEqual(first["merge"]["added_comments"], 1)
        self.assertEqual(first["merge"]["added_replies"], 1)
        self.assertEqual(first["merge"]["unmerged_rows"], 1)
        self.assertEqual(base["comments"], [known])
        repeated = merge_exports(first, incoming)
        self.assertEqual(repeated["comments"], first["comments"])
        self.assertEqual(repeated["merge"]["added_comments"], 0)
        self.assertEqual(repeated["merge"]["added_replies"], 0)

    def test_rejects_a_reply_without_its_parent(self):
        base = {"account": {"douyin_id": "8"}, "posts": [post("1")], "comments": []}
        incoming = {"posts": [post("1")], "comments": [row("1", "11", "10")]}
        with self.assertRaisesRegex(ValueError, "missing_root_comment"):
            merge_exports(base, incoming)
