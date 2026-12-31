"""Fill known caption gaps from public Douyin details in a named Edge session."""

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from douyin.core.captions import CAPTION_METHOD, is_archived, list_prefix, verify_caption
from douyin.core.run_state import ACCOUNTS, PAGE_SCRIPTS, ROOT, now, read_json, save_json
from scripts.browser.playwright_session import PlaywrightSession

def save_caption(post_dir, job, row):
    text = row["text"].strip()
    payload = (text + "\n").encode("utf-8")
    destination = post_dir / "caption.full.txt"
    temporary = post_dir / "caption.full.txt.tmp"
    temporary.write_bytes(payload)
    temporary.replace(destination)
    save_json(post_dir / "caption.full.json", {"status": "verified", "source_url": job["url"],
              "collected_at": now(), "method": CAPTION_METHOD, "expanded": row["expanded"], "emoji_images": row["emoji"],
              "validation": "detail_author_matches; extends_list_prefix; no_version_truncation_notice",
              "characters": len(text), "sha256": hashlib.sha256(payload).hexdigest()})


def save_backfill_status(root, records):
    pending = [{"work_id": row["aweme_id"], "source_url": row["source_url"]} for row in records
               if not is_archived(root / "posts" / row["aweme_id"], row["source_url"])]
    save_json(root / "caption-backfill-status.json", {"checked_at": now(), "method": CAPTION_METHOD,
              "scope": "Known truncated list captions in caption-quality.json",
              "known_truncated": len(records), "verified_full_files": len(records) - len(pending),
              "pending": pending})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account", default="56893968747")
    parser.add_argument("--session", required=True, help="A dedicated Playwright CLI session with its Douyin tab selected")
    parser.add_argument("--archive-root", type=Path, help="Read and write captions in an archive for the selected account")
    parser.add_argument("--limit", type=int, default=0, help="Limit pending works, 0 means all")
    parser.add_argument("--work", help="Select just one known work from the gap list")
    args = parser.parse_args()
    creators = read_json(ACCOUNTS)["creators"]
    creator = next((row for row in creators if row["douyin_id"] == args.account), None)
    if creator is None or args.limit < 0:
        parser.error("Specify a configured account and a nonnegative limit")
    root = args.archive_root.resolve() if args.archive_root else ROOT / "data" / "douyin" / args.account
    return collect_captions(root, creator, args.session, limit=args.limit, work=args.work)


def collect_captions(root, creator, session_id, *, limit=0, work=None):
    owner = read_json(root / "creator.json")
    if (str(owner["douyin_id"]) != str(creator["douyin_id"])
            or owner.get("sec_user_id", creator["sec_user_id"]) != creator["sec_user_id"]):
        raise ValueError("The archive does not belong to the selected account")
    known = read_json(root / "caption-quality.json")["records"]
    jobs = []
    already_saved = 0
    for row in known:
        work_id, url = row["aweme_id"], row["source_url"]
        if work and work_id != work:
            continue
        if not work_id.isdigit() or not re.fullmatch(r"https://www\.douyin\.com/(note|video)/" + work_id, url):
            raise ValueError("unexpected_work_source")
        if is_archived(root / "posts" / work_id, url):
            already_saved += 1
        else:
            original = (root / "posts" / work_id / "caption.txt").read_text(encoding="utf-8-sig")
            jobs.append({"id": work_id, "url": url, "prefix": list_prefix(original)})
    if work and not jobs and not already_saved:
        raise ValueError("The requested work is not in the caption gap list")
    jobs.sort(key=lambda job: (root / "posts" / job["id"] / "caption.full.json").is_file())
    if limit:
        jobs = jobs[:limit]
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    evidence = ROOT / "output" / "playwright" / ("caption-" + stamp)
    session = PlaywrightSession(session_id, evidence)
    read_detail = (PAGE_SCRIPTS / "caption_page.js").read_text(encoding="utf-8")
    status = {"attempted": 0, "verified": 0, "already_saved": already_saved, "planned": len(jobs), "failures": []}
    print(f"Evidence: {evidence}", flush=True)
    try:
        for start in range(0, len(jobs), 3):
            chunk = jobs[start:start + 3]
            by_id = {job["id"]: job for job in chunk}
            payload = json.dumps(chunk, ensure_ascii=False)
            path = json.dumps("/user/" + creator["sec_user_id"])
            follow_on = json.dumps(start > 0)
            result = session.run(f"async (page) => ({read_detail})(page, {payload}, {path}, {follow_on})", timeout=120)
            for row in result["observed"]:
                job = by_id[row["id"]]
                post_dir = root / "posts" / job["id"]
                original = (post_dir / "caption.txt").read_text(encoding="utf-8-sig")
                status["attempted"] += 1
                if row.get("text") and verify_caption(row["text"], original):
                    save_caption(post_dir, job, row)
                    status["verified"] += 1
                else:
                    status["failures"].append({"work_id": row["id"], "reason": row.get("error", "does_not_extend_list_prefix")})
            blocked = result.get("blocked")
            if blocked:
                status.update(blocked=blocked, stopped_at=result.get("stopped_at"))
            save_json(evidence / "progress.json", status)
            print(json.dumps({key: status[key] for key in ("attempted", "verified", "planned")}), flush=True)
            if blocked:
                break
    except (Exception, KeyboardInterrupt) as error:
        status["error"] = str(error)
        raise
    finally:
        save_json(evidence / "progress.json", status)
        save_backfill_status(root, known)
    code = 2 if status.get("blocked") else int(bool(status["failures"]))
    print(json.dumps(status, ensure_ascii=False), flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
