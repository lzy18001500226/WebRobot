"""Check durable resume and rejection of incomplete/malformed API pagination."""

import tempfile
import unittest
from unittest.mock import Mock, patch

from douyin.core.collection import Collector, validate_page
from douyin.core.run_state import ROOT
from douyin.scripts.edge_collect import EdgeSession


class Session:
    session_id = "local-test"
    transport = "test_only"
    connection = {"kind": "test_only"}
    recoveries = []

    def __init__(self, result):
        self.result = result
        self.calls = 0

    def request(self, path, params):
        self.calls += 1
        return self.result


class CollectionTests(unittest.TestCase):
    def setUp(self):
        directory = ROOT / "runtime" / "tests"
        directory.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=directory)
        from pathlib import Path
        self.path = Path(self.temp.name)
        self.creator = {"sec_user_id": "test"}

    def tearDown(self):
        self.temp.cleanup()

    def test_resume_reuses_saved_response_without_network(self):
        response = {"status_code": 0, "has_more": 0, "cursor": 20, "comments": [{"cid": "1"}]}
        session = Session(response)
        collector = Collector(self.creator, self.path, session, 3)
        first, filename = collector.page("/test", {"cursor": "0"}, "comments")
        self.assertTrue((self.path / filename).is_file())
        resumed = Collector(self.creator, self.path, session, 3)
        second, _ = resumed.page("/test", {"cursor": "0"}, "comments")
        self.assertEqual(first, second)
        self.assertEqual(session.calls, 1)
        self.assertEqual(resumed.report["network_requests"], 0)

    def test_malformed_data_is_not_empty_success(self):
        for response in (
            {"status_code": 0, "comments": []},
            {"status_code": 0, "has_more": 1, "cursor": 20, "comments": None},
            {"status_code": 0, "has_more": 1, "comments": []},
            {"status_code": 0, "has_more": 0, "comments": [{"text": "missing_id"}]},
            {"status_code": 1, "has_more": 0, "comments": []},
        ):
            with self.subTest(response=response), self.assertRaises(ValueError):
                validate_page(response, "comments")
        self.assertEqual(validate_page({"status_code": 0, "has_more": 0, "comments": None}, "comments"), [])

    def test_bad_page_does_not_poison_resume(self):
        session = Session({"status_code": 1})
        collector = Collector(self.creator, self.path, session, 3)
        with self.assertRaisesRegex(ValueError, "invalid_api_status"):
            collector.page("/test", {"cursor": "0"}, "comments")
        self.assertEqual(len(list((self.path / "invalid-pages").glob("*.json"))), 1)
        session.result = {"status_code": 0, "has_more": 0, "comments": []}
        resumed = Collector(self.creator, self.path, session, 3)
        row, _ = resumed.page("/test", {"cursor": "0"}, "comments")
        self.assertEqual(row, session.result)
        self.assertEqual(session.calls, 2)

    def test_cursor_cycle_does_not_mark_work_complete(self):
        session = Session({"status_code": 0, "has_more": 1, "max_cursor": "0", "aweme_list": [{"aweme_id": "a"}]})
        collector = Collector(self.creator, self.path, session, 3)
        with self.assertRaisesRegex(ValueError, "cursor_cycle"):
            collector.collect_works()
        self.assertFalse(collector.works["complete"])
        self.assertEqual(len(collector.works["works"]), 1)
        self.assertEqual(session.calls, 1)

    def test_transport_recovery_is_bounded_and_does_not_retry_verification(self):
        session = object.__new__(EdgeSession)
        session.recoveries = []
        session.attach = Mock()
        session.load_collector = Mock()
        session.evaluate = Mock(side_effect=[RuntimeError("Detached while handling command"), "www.douyin.com", RuntimeError("Debugger unattached")])
        with patch("douyin.scripts.edge_collect.time.sleep"), self.assertRaisesRegex(RuntimeError, "Debugger unattached"):
            session.request("/test", {})
        self.assertEqual(session.attach.call_count, 1)
        self.assertEqual(session.evaluate.call_count, 3)
        session.attach.reset_mock()
        session.evaluate = Mock(side_effect=RuntimeError("verification_required"))
        with self.assertRaisesRegex(RuntimeError, "verification_required"):
            session.request("/test", {})
        session.attach.assert_not_called()


if __name__ == "__main__":
    unittest.main()
