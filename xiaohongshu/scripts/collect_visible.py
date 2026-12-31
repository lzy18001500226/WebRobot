"""Save selected Xiaohongshu details from a named, logged-in browser tab."""

import argparse
from datetime import datetime
import json
from pathlib import Path
import re
from subprocess import TimeoutExpired
import sys
import time

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.browser.playwright_session import PlaywrightSession
from xiaohongshu.scripts.archive_visible_batch import tasks_from, write_json
from xiaohongshu.scripts.merge_note_comments import index_rows
from xiaohongshu.scripts.preview_incremental import read_json, validate_id

ROOT = Path(__file__).resolve().parents[2]
PAGES = Path(__file__).resolve().parents[1] / "page"
MANUAL_PAUSE = {"website_login_required", "verification_required", "website_access_restricted"}
PROFILE_SCAN_BUDGET_MS = 110000
PROFILE_SCAN_TIMEOUT = 145


def browser_access(browser):
    return browser.evaluate(r"""(() => {
      const text = document.body?.innerText ?? '';
      const path = location.pathname;
      const restricted = path === '/website-login/error' || document.title === '安全限制'
        || /检测到异常访问[\s，,]*为保障账号安全[\s\S]{0,50}本次访问已被限制/.test(text);
      const status = location.hostname !== 'www.xiaohongshu.com' ? 'select_the_dedicated_xiaohongshu_tab'
        : restricted ? 'website_access_restricted'
        : /请完成验证|拖动滑块|依次点击文字|访问太频繁/.test(text) ? 'verification_required'
        : /扫码登录|登录后查看更多|登录后查看全部/.test(text) ? 'website_login_required' : null;
      return {status, path: status === 'select_the_dedicated_xiaohongshu_tab' ? null : path,
        code: restricted ? (text.match(/\b300013\b/)?.[0] ?? null) : null};
    })()""")


def record_browser_error(browser, report, error, **location):
    reason = re.sub(r"https?://\S+", "<url>", str(error).split("\n", 1)[0])
    observation = {**location, "reason": reason}
    try:
        access = browser_access(browser)
    except (OSError, RuntimeError, TimeoutExpired):
        access = None
    if access:
        observation["access"] = access
    if access and access["status"] in MANUAL_PAUSE:
        observation.update(reason=access["status"], initial_reason=reason)
    report["errors"].append(observation)
    if observation["reason"] in MANUAL_PAUSE:
        report["paused"] = observation["reason"]
    elif reason != "note_not_available" or not access or access["status"]:
        report["paused"] = "browser_state_unverified"


def invoke(browser, filename, args, timeout):
    callback = (PAGES / filename).read_text(encoding="utf-8")
    result = browser.run(f"async (page) => ({callback})(page, {json.dumps(args, ensure_ascii=False)})", timeout=timeout)
    if not isinstance(result, dict) or result.get("ok") is not True:
        raise RuntimeError(result.get("error", "invalid_capture_result") if isinstance(result, dict) else "invalid_capture_result")
    return result["value"]


def account_run(run):
    run = run.resolve(strict=True)
    account = run.parent.parent
    if run.parent.name != "runs" or account.parent.name != "xiaohongshu":
        raise ValueError("expected_account_run")
    return run, account


def initialize_catalog(account, profile_id):
    profile_id = validate_id(profile_id)
    target = account / "catalog.json"
    if target.exists():
        if read_json(target)["profile_id"] != profile_id:
            raise ValueError("archive_profile_mismatch")
        return
    if (account / "posts").exists() and any((account / "posts").iterdir()):
        raise ValueError("missing_catalog_for_existing_posts")
    with target.open("x", encoding="utf-8") as stream:
        json.dump({"profile_id": profile_id, "notes": {}}, stream)


def snapshot_visible(run, session, profile_id=None):
    run, account = account_run(run)
    destination = run / "visible-snapshot.json"
    if destination.exists():
        raise ValueError("snapshot_exists_use_a_new_run_directory")
    if profile_id:
        initialize_catalog(account, profile_id)
    profile_id = validate_id(read_json(account / "catalog.json")["profile_id"])
    when = datetime.now().astimezone()
    browser = PlaywrightSession(session, ROOT / "output" / "playwright" / f"xhs-list-{when:%Y%m%d-%H%M%S-%f}", compact=True)
    if status := browser_access(browser)["status"]:
        raise RuntimeError(status)
    listing = invoke(browser, "discover_cards.js", {"profile_id": profile_id,
                     "scan_budget_ms": PROFILE_SCAN_BUDGET_MS}, timeout=PROFILE_SCAN_TIMEOUT)
    if not listing["note_ids"] or not listing["listing_evidence"]["bottom_reached"]:
        raise ValueError("profile_list_did_not_reach_a_stable_bottom")
    write_json(destination, {"platform": "xiaohongshu", "profile_id": profile_id,
                             "profile_url": f"https://www.xiaohongshu.com/user/profile/{profile_id}",
                             "method": "visible browser profile cards", "observed_at": when.isoformat(), **listing})
    print(json.dumps({"observed_notes": len(listing["note_ids"]), "snapshot": str(destination)}))
    return 0


def collect(run, plan_path, session, interval, *, comments_only=False, comment_steps=45):
    run, account = account_run(run)
    plan, snapshot = read_json(plan_path), read_json(run / "visible-snapshot.json")
    catalog = read_json(account / "catalog.json")
    profile_id = validate_id(snapshot["profile_id"])
    if any(source["profile_id"] != profile_id for source in (catalog, plan)):
        raise ValueError("profile_mismatch")
    ids = [validate_id(note) for note in plan["planned_note_ids"]]
    if len(set(ids)) != len(ids) or not set(ids) <= set(snapshot["note_ids"]):
        raise ValueError("invalid_note_set_for_snapshot")
    captures = run / ("comment-captures" if comments_only else "visible-captures")
    if comments_only and not set(ids) <= catalog["notes"].keys():
        raise ValueError("comment_refresh_requires_formal_archive")
    expected = [note for note in ids if (comments_only or note not in catalog["notes"])
                and not (captures / f"{note}.json").is_file()]
    report = {"mode": "comments" if comments_only else "archive", "expected": len(ids), "pending_at_start": len(expected),
              "captured": [], "comment_gaps": [],
              "incomplete": [], "errors": []}
    if not expected:
        print(json.dumps(report, ensure_ascii=False))
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    browser = PlaywrightSession(session, ROOT / "output" / "playwright" / f"xhs-capture-{stamp}", compact=True)
    attempted = set()
    try:
        if status := browser_access(browser)["status"]:
            raise RuntimeError(status)
        found = invoke(browser, "discover_cards.js", {"profile_id": profile_id, "note_ids": expected,
                       "scan_budget_ms": PROFILE_SCAN_BUDGET_MS}, timeout=PROFILE_SCAN_TIMEOUT)
        report["profile_scan"] = found.get("scan")
        report["not_found_in_web_grid"] = found["missing"]
        for offset, note in enumerate(expected):
            if note not in found["links"]:
                continue
            if offset:
                time.sleep(interval)
            try:
                attempted.add(note)
                result = invoke(browser, "capture_visible_note.js", {"profile_id": profile_id,
                                "note_id": note, "url": found["links"][note], "comments_only": comments_only,
                                "comment_steps": comment_steps}, timeout=max(125, 30 + comment_steps * 4))
                value = result["record"]
                accepted = result["complete"] if comments_only else result["archivable"]
                if accepted:
                    if comments_only:
                        index_rows(value["comments"])
                        value = {key: value[key] for key in ("id", "profile_id", "owner", "blocked", "source",
                                                             "comments", "comment_state")}
                    else:
                        tasks_from(value, note)
                    captures.mkdir(parents=True, exist_ok=True)
                    path = captures / f"{note}.json"
                    if path.exists():
                        raise ValueError("capture_changed_during_run")
                    write_json(path, value)
                    report["captured"].append(note)
                    if not result["complete"]:
                        report["comment_gaps"].append({"note_id": note, "visible": len(value["comments"]),
                                                       "declared": value["comment_state"]["declared"]})
                else:
                    partial = run / "partial-captures"
                    partial.mkdir(parents=True, exist_ok=True)
                    write_json(partial / f"{note}-{stamp}.json", result)
                    report["incomplete"].append({"note_id": note, "missing": result["incomplete"]})
                print(json.dumps({"note": note, "captured": accepted, "complete": result["complete"]}), flush=True)
            except TimeoutExpired:
                report["errors"].append({"note_id": note, "reason": "browser_operation_timeout"})
                report["paused"] = "browser_operation_timeout"
                break
            except RuntimeError as error:
                record_browser_error(browser, report, error, note_id=note)
                if report.get("paused"):
                    break
            except (OSError, ValueError, KeyError) as error:
                report["errors"].append({"note_id": note, "reason": str(error)})
    except TimeoutExpired:
        report["errors"].append({"phase": "discovery", "reason": "browser_operation_timeout"})
        report["paused"] = "browser_operation_timeout"
    except RuntimeError as error:
        record_browser_error(browser, report, error, phase="discovery")
    except (OSError, ValueError) as error:
        report["errors"].append({"phase": "discovery", "reason": str(error)})
    finally:
        report["pending_unvisited"] = [note for note in expected if note not in attempted]
        write_json(run / f"capture-report-{stamp}.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(bool(report["incomplete"] or report["errors"] or report.get("not_found_in_web_grid")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--session", required=True)
    parser.add_argument("--profile-id", help="Creator profile ID for the first --snapshot-only run")
    parser.add_argument("--interval", type=float, default=2.5)
    parser.add_argument("--comment-steps", type=int, default=45, help="Maximum UI actions per note's comment panel")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--comments-only", action="store_true", help="Capture fresh comments for formally archived notes")
    mode.add_argument("--snapshot-only", action="store_true", help="Save the current visible profile cards to a new run")
    args = parser.parse_args()
    if not 0 <= args.interval < float("inf"):
        parser.error("--interval must be a finite nonnegative value")
    if args.comment_steps < 1:
        parser.error("--comment-steps must be positive")
    if not args.snapshot_only and args.plan is None:
        parser.error("--plan is required for note or comment capture")
    if args.profile_id and not args.snapshot_only:
        parser.error("--profile-id is only used with --snapshot-only")
    try:
        if args.snapshot_only:
            return snapshot_visible(args.run_dir, args.session, args.profile_id)
        return collect(args.run_dir, args.plan, args.session, args.interval, comments_only=args.comments_only,
                       comment_steps=args.comment_steps)
    except TimeoutExpired:
        parser.exit(1, "Capture stopped: browser_operation_timeout\n")
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        parser.exit(1, f"Capture stopped: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
