"""Collect public Douyin works and available comment branches through connected Edge.

Successful API pages are saved before the next request. Reusing --run-dir replays
those pages locally and requests only missing pages. This is not a media downloader
or a complete-caption extractor. No desktop input or screenshots are used.
"""

import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
import time
import uuid

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from douyin.core.collection import Collector
from douyin.core.run_state import ACCOUNTS, PAGE_SCRIPTS, ROOT, now, read_json, save_json
from scripts.browser.edge_connection import edge_selector
from scripts.browser.obu import call_json as cli


class EdgeSession:
    transport = "open_browser_use_edge_page_fetch"

    def __init__(self, creator, retained=None):
        self.creator = creator
        self.session_id = retained["session_id"] if retained else "webrobot-douyin-full-" + uuid.uuid4().hex[:10]
        self.selectors, self.connection = edge_selector()
        self.common = [*self.selectors, "--session-id", self.session_id, "--timeout", "24s"]
        self.tab_id = None
        self.created = False
        self.recoveries = []
        self.retained = retained

    def attach(self):
        cli("call", *self.common, "--method", "attach", "--params", json.dumps({"tabId": self.tab_id}))

    def load_collector(self):
        loaded = self.evaluate((PAGE_SCRIPTS / "browser_collect.js").read_text(encoding="utf-8"))
        if not loaded or not loaded.get("ready"):
            raise RuntimeError("collector_not_ready")
        self.evaluate("window.WebRobotDouyin.intervalMs=0; window.WebRobotDouyin.timeoutMs=15000; true")

    def evaluate(self, expression, await_promise=False):
        result = cli("call", *self.common, "--method", "executeCdp", "--params", json.dumps({
            "target": {"tabId": self.tab_id}, "method": "Runtime.evaluate",
            "commandParams": {"expression": expression, "returnByValue": True,
                              "awaitPromise": await_promise, "timeout": 20000},
            "timeoutMs": 22000,
        }))
        if result.get("exceptionDetails"):
            details = result["exceptionDetails"]
            raise RuntimeError((details.get("exception") or {}).get("description") or details.get("text", "evaluation_failed"))
        return result.get("result", {}).get("value")

    def open(self):
        cli("name-session", *self.common, "--name", "WebRobot Douyin collection")
        # Own a new background tab; never navigate or close the user's existing tabs.
        url = "https://www.douyin.com/user/" + self.creator["sec_user_id"]
        retained_tab = None
        if self.retained:
            retained_tab = next((tab for tab in cli("tabs", *self.common)
                                 if tab["id"] == self.retained["tab_id"] and tab.get("url", "").split("?")[0] == url), None)
            if retained_tab is None:
                raise RuntimeError("Retained collection tab is unavailable; keep this run's pages and restart with a new session.")
        self.created = True
        if retained_tab:
            self.tab_id = retained_tab["id"]
        else:
            result = cli("open-tab", *self.common, "--url", url)
            self.tab_id = result["tab"]["id"]
        self.attach()
        for attempt in range(20):
            try:
                page = self.evaluate("({host:location.hostname, ready:document.readyState})")
                if page and page["host"] == "www.douyin.com" and page["ready"] != "loading":
                    self.load_collector()
                    return
            except RuntimeError:
                if attempt == 19:
                    raise
                self.attach()
            time.sleep(1)
        raise RuntimeError("creator_page_did_not_become_interactive")

    def request(self, path, params):
        expression = "window.WebRobotDouyin.request(" + json.dumps(path) + "," + json.dumps(params) + ")"
        try:
            return self.evaluate(expression, True)
        except RuntimeError as exc:
            transient = ("Detached while handling command", "Debugger unattached", "Execution context was destroyed")
            if not any(reason in str(exc) for reason in transient):
                raise
            # A read-only GET may be replayed once after a debugger/context detach.
            # Do not retry authentication, CAPTCHA, API refusal, or arbitrary errors.
            self.recoveries.append({"time": now(), "reason": str(exc), "path": path})
            time.sleep(3)
            self.attach()
            if self.evaluate("location.hostname") != "www.douyin.com":
                raise RuntimeError("Recovery refused: tab left www.douyin.com") from exc
            self.load_collector()
            return self.evaluate(expression, True)

    def close(self, handoff=False):
        if self.tab_id is not None:
            try:
                self.evaluate("delete window.WebRobotDouyin; true")
            except Exception:
                pass
        if self.created:
            keep = [{"tabId": self.tab_id, "status": "handoff"}] if handoff and self.tab_id is not None else []
            cli("finalize-tabs", *self.common, "--keep", json.dumps(keep))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account", default="56893968747")
    parser.add_argument("--run-dir", type=Path, help="An existing run resumes immutable saved pages; omit for a new snapshot.")
    parser.add_argument("--interval", type=float, default=3.0, help="Minimum seconds between requests (at least 3).")
    args = parser.parse_args()
    if args.interval < 3:
        parser.error("--interval must be at least 3 seconds")
    matches = [creator for creator in read_json(ACCOUNTS)["creators"] if creator["douyin_id"] == args.account]
    if len(matches) != 1:
        parser.error("--account must identify exactly one configured creator")
    creator = matches[0]
    run_dir = args.run_dir.resolve() if args.run_dir else ROOT / "data" / "douyin" / args.account / "runs" / ("edge-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    run_dir.mkdir(parents=True, exist_ok=True)
    metadata = run_dir / "run.json"
    if metadata.exists():
        if read_json(metadata)["creator"] != creator:
            raise ValueError("run_creator_mismatch")
    else:
        if any(run_dir.iterdir()):
            raise ValueError("Refusing a nonempty run directory without run.json")
        save_json(metadata, {"creator": creator, "created_at": now(), "interval_seconds": args.interval})
    previous_report = run_dir / "report.json"
    previous = None
    if previous_report.exists():
        previous = read_json(previous_report)
        save_json(run_dir / "attempts" / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + "-previous-report.json"), previous)
    retained = previous if previous and previous.get("tab_cleanup") == "handoff" else None
    session = EdgeSession(creator, retained)
    collector = Collector(creator, run_dir, session, args.interval)
    collector.progress()
    print("Run: " + str(run_dir), flush=True)
    handoff = False
    code = 0
    try:
        session.open()
        collector.progress(tab_id=session.tab_id)
        collector.collect_works()
        collector.collect_comments()
        # ingest creates per-post folders but expects its root to exist.
        (run_dir / "archive").mkdir(exist_ok=True)
        collector.finish()
    except (Exception, KeyboardInterrupt) as exc:
        message = type(exc).__name__ + ": " + str(exc)
        handoff = "verification_required" in message or "api_status_" in message
        collector.comments.update(error=message, finished=False)
        save_json(run_dir / "comments-export.json", collector.comments)
        collector.progress(status="verification_required" if handoff else "interrupted", error=message)
        print(message, flush=True)
        code = 2 if handoff else 1
    finally:
        try:
            session.close(handoff)
            collector.progress(tab_cleanup="handoff" if handoff else "closed_owned_tab")
        except Exception as exc:
            collector.progress(tab_cleanup_error=str(exc))
            code = code or 1
        print("Report: " + str(run_dir / "report.json"), flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
