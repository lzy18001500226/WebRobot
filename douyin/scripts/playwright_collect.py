"""Resume Douyin API pagination in a logged-in dedicated Playwright CLI session.

Start the named session with the documented persistent profile first. This entry
does not switch to daily Edge or restart a browser behind the user's back.
--resume-from copies validated raw pages into a NEW run, preserving old results.
"""

import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from douyin.core.collection import Collector, validate_page
from douyin.core.run_state import ACCOUNTS, PAGE_SCRIPTS, ROOT, now, read_json, save_json
from scripts.browser.playwright_session import PlaywrightSession


class PlaywrightCollectorSession:
    transport = "playwright_cli_dedicated_edge_page_fetch"

    def __init__(self, creator, session_id, output_dir, *, compact=False):
        self.creator = creator
        self.session_id = session_id
        self.tab_id = "named_session_current_page"
        self.connection = {"kind": self.transport, "session_id": session_id,
                           "uses_daily_edge_extension": False}
        self.recoveries = []
        self.browser = PlaywrightSession(session_id, output_dir, compact=compact)

    def open(self):
        state = self.browser.evaluate("({url:location.href,host:location.hostname,"
            "self_link_present:!!document.querySelector('a[href*=\"/user/self\"]')})")
        expected = "https://www.douyin.com/user/" + self.creator["sec_user_id"]
        if state.get("host") != "www.douyin.com" or state.get("url", "").split("?")[0] != expected:
            raise RuntimeError("named_session_must_show_configured_creator")
        if not state.get("self_link_present"):
            raise RuntimeError("website_login_required")
        loaded = self.browser.evaluate((PAGE_SCRIPTS / "browser_collect.js").read_text(encoding="utf-8"))
        if not loaded or loaded.get("ready") is not True:
            raise RuntimeError("collector_not_ready")
        self.browser.evaluate("window.WebRobotDouyin.intervalMs=0; window.WebRobotDouyin.timeoutMs=15000; true")
        self.connection["website_login_indicator_verified"] = True

    def request(self, path, params):
        if path not in {"/aweme/v1/web/aweme/post/", "/aweme/v1/web/comment/list/",
                         "/aweme/v1/web/comment/list/reply/"}:
            raise ValueError("unsupported_read_endpoint")
        return self.browser.evaluate("window.WebRobotDouyin.request("
                                     + json.dumps(path) + "," + json.dumps(params) + ")")


def seed_pages(source, destination, creator):
    source = source.resolve()
    if read_json(source / "run.json")["creator"] != creator:
        raise ValueError("resume_creator_mismatch")
    count = 0
    for path in sorted((source / "raw").glob("*.json")):
        record = read_json(path)
        request = record["request"]
        kind = "works" if request["path"] == "/aweme/v1/web/aweme/post/" else "comments"
        validate_page(record["response"], kind)
        target = destination / "raw" / path.name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        count += 1
    return {"directory": str(source), "raw_pages_copied": count,
            "note": "Original fetch timestamps retained; this is a resumed collection, not a simultaneous snapshot."}


def main(*, default_session=None, run_prefix="playwright"):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account", default="56893968747")
    parser.add_argument("--session", required=default_session is None, default=default_session,
                        help="The dedicated Playwright CLI browser session")
    parser.add_argument("--resume-from", type=Path)
    parser.add_argument("--interval", type=float, default=5.0)
    parser.add_argument("--compact", action="store_true",
                        help="Keep raw pages, exports, and failure logs; skip regenerated browse copies and successful CLI logs")
    args = parser.parse_args()
    if args.interval < 3:
        parser.error("--interval must be at least 3 seconds")
    matches = [row for row in read_json(ACCOUNTS)["creators"] if row["douyin_id"] == args.account]
    if len(matches) != 1:
        parser.error("--account must identify one configured creator")
    creator = matches[0]
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    run_dir = ROOT / "data" / "douyin" / args.account / "runs" / (run_prefix + "-" + stamp)
    run_dir.mkdir(parents=True, exist_ok=False)
    seed = seed_pages(args.resume_from, run_dir, creator) if args.resume_from else None
    save_json(run_dir / "run.json", {"creator": creator, "created_at": now(),
              "interval_seconds": args.interval, "transport": PlaywrightCollectorSession.transport,
              "resume_source": seed, "compact": args.compact})
    session = PlaywrightCollectorSession(creator, args.session, ROOT / "output" / "playwright" / ("collect-" + stamp),
                                         compact=args.compact)
    collector = Collector(creator, run_dir, session, args.interval)
    collector.progress(resume_source=seed, compact=args.compact)
    print("Run: " + str(run_dir), flush=True)
    code = 0
    try:
        session.open()
        collector.progress(tab_id=session.tab_id)
        collector.collect_works()
        collector.collect_comments()
        collector.finish(export_archive=not args.compact)
    except (Exception, KeyboardInterrupt) as exc:
        message = type(exc).__name__ + ": " + str(exc)
        challenge = "verification_required" in message
        collector.comments.update(error=message, finished=False)
        save_json(run_dir / "comments-export.json", collector.comments)
        collector.progress(status="verification_required" if challenge else "interrupted",
                           comments_collected=len(collector.comments["comments"]),
                           root_comments=sum(row["parent_comment_id"] is None for row in collector.comments["comments"]),
                           replies=sum(row["parent_comment_id"] is not None for row in collector.comments["comments"]),
                           error=message)
        print(message, flush=True)
        code = 2 if challenge else 1
    finally:
        collector.progress(browser_cleanup="kept_named_dedicated_session")
        print("Report: " + str(run_dir / "report.json"), flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
