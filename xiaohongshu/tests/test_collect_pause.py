import contextlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from xiaohongshu.scripts.archive_visible_batch import write_json
from xiaohongshu.scripts.collect_visible import collect, snapshot_visible
from xiaohongshu.scripts.preview_incremental import read_json


class CapturePauseTests(unittest.TestCase):
    def test_first_snapshot_initializes_empty_catalog_and_rejects_wrong_author(self):
        with TemporaryDirectory() as tmp:
            account = Path(tmp) / "xiaohongshu" / "account"
            run = account / "runs" / "first"
            run.mkdir(parents=True)
            folder = "xiaohongshu.scripts.collect_visible"
            listing = {"note_ids": ["a" * 24], "listing_evidence": {"bottom_reached": True}}
            with patch(f"{folder}.PlaywrightSession") as session, patch(f"{folder}.invoke", return_value=listing):
                session.return_value.evaluate.return_value = {"status": None}
                with contextlib.redirect_stdout(io.StringIO()):
                    snapshot_visible(run, "test", "b" * 24)
                self.assertEqual(read_json(account / "catalog.json"), {"profile_id": "b" * 24, "notes": {}})
                second = account / "runs" / "second"
                second.mkdir()
                with self.assertRaisesRegex(ValueError, "archive_profile_mismatch"):
                    snapshot_visible(second, "test", "c" * 24)

    def test_redirect_after_note_error_pauses_before_next_note(self):
        first, second, third, fourth, profile = (value * 24 for value in "abcde")
        ids = [first, second, third, fourth]
        with TemporaryDirectory() as tmp:
            account = Path(tmp) / "xiaohongshu" / "account"
            run = account / "runs" / "current"
            captures = run / "visible-captures"
            captures.mkdir(parents=True)
            saved = captures / (first + ".json")
            write_json(saved, {"id": first})
            initial = saved.read_bytes(), saved.stat().st_mtime_ns
            write_json(account / "catalog.json", {"profile_id": profile, "notes": {}})
            write_json(run / "visible-snapshot.json", {"profile_id": profile, "note_ids": ids})
            plan = run / "archive-plan.json"
            write_json(plan, {"profile_id": profile, "planned_note_ids": ids})

            grid = {"links": dict.fromkeys(ids, "target"), "missing": []}
            blocked = {"status": "website_access_restricted", "path": "/website-login/error", "code": "300013"}
            folder = "xiaohongshu.scripts.collect_visible"
            with patch(f"{folder}.PlaywrightSession") as session, patch(f"{folder}.invoke") as invoke:
                session.return_value.evaluate.side_effect = [{"status": None, "path": "/explore"}, blocked]
                invoke.side_effect = [grid, {"archivable": False, "complete": False, "incomplete": ["comments"],
                                             "record": {"id": second}},
                                      RuntimeError("note_identity_not_verified (comments; note=false; author=false)"),
                                      AssertionError("opened another note after a restriction")]
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(collect(run, plan, "test", 0), 1)
            report = read_json(next(run.glob("capture-report-*.json")))
            self.assertEqual(report["paused"], "website_access_restricted")
            self.assertEqual(report["errors"][-1]["access"], blocked)
            self.assertEqual(report["pending_unvisited"], [fourth])
            self.assertEqual((saved.read_bytes(), saved.stat().st_mtime_ns), initial)
            self.assertTrue(list((run / "partial-captures").glob(f"{second}-*.json")))
