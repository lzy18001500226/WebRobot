"""Reject partial CLI results and login/fetch failures before counting a page."""

from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from douyin.scripts.playwright_collect import PlaywrightCollectorSession
from scripts.browser.playwright_session import PlaywrightSession, parse_result


class PlaywrightTransportTests(unittest.TestCase):
    def test_result_parser_keeps_nested_comment_text(self):
        text = '### Result\r\n{"ok":true,"value":{"comments":[{"text":"### Error inside text"}]}}\r\n### Ran Playwright code\r\ncode'
        self.assertEqual(parse_result(text)["value"]["comments"][0]["text"], "### Error inside text")

    def test_truncation_and_cli_error_are_not_empty_success(self):
        for text in ('### Result\n{"ok":true,"value":',
                     '### Error\nTimeout', '### Result\n{} junk',
                     '### Result\n{}\n### Error\nfailed'):
            with self.subTest(text=text), self.assertRaises(RuntimeError):
                parse_result(text)

    def test_logged_out_session_does_not_load_or_fetch(self):
        session = object.__new__(PlaywrightCollectorSession)
        session.creator = {"sec_user_id": "test"}
        session.browser = Mock()
        session.browser.evaluate.return_value = {
            "host": "www.douyin.com", "url": "https://www.douyin.com/user/test",
            "self_link_present": False}
        with self.assertRaisesRegex(RuntimeError, "website_login_required"):
            session.open()
        self.assertEqual(session.browser.evaluate.call_count, 1)

    def test_compact_keeps_failed_callbacks_but_skips_successful_transcripts(self):
        ok = CompletedProcess([], 0, '### Result\n{"ok":true,"value":{"rows":[1]}}\n', '')
        refused = CompletedProcess([], 0, '### Result\n{"ok":false,"error":"verification_required"}\n', '')
        with TemporaryDirectory() as directory:
            output = Path(directory)
            with patch('scripts.browser.playwright_session.shutil.which', return_value='npx.cmd'), \
                    patch('scripts.browser.playwright_session.subprocess.run', side_effect=[ok, refused]):
                session = PlaywrightSession('test', output, compact=True)
                self.assertEqual(session.evaluate('1'), {'rows': [1]})
                self.assertEqual(list(output.iterdir()), [])
                with self.assertRaisesRegex(RuntimeError, 'verification_required'):
                    session.evaluate('2')
                self.assertTrue((output / '00002.js').is_file())
                self.assertIn('verification_required', (output / '00002.log').read_text(encoding='utf-8'))


if __name__ == "__main__":
    unittest.main()
