"""First-run and incremental Douyin batches using the existing collector and importer."""

import asyncio
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from douyin.core.archive import download, ingest
from douyin.core.captions import is_truncated
from douyin.core.collection import Collector
from douyin.core.comment_updates import merge_exports
from douyin.core.new_works import INDEX_FILES, NewWorksImport, jsonl, works_index
from douyin.core.run_state import ROOT, now, read_json, save_json
from douyin.scripts.caption_collect import collect_captions
from douyin.scripts.playwright_collect import PlaywrightCollectorSession
from scripts.sync_run import run_sync


def initialize_archive(account, creator):
    existing = [name for name in INDEX_FILES if (account / name).exists()]
    if existing:
        if len(existing) != len(INDEX_FILES):
            raise ValueError("incomplete_existing_archive_indexes")
        owner = read_json(account / "creator.json")
        if str(owner["douyin_id"]) != creator["douyin_id"] or owner.get("sec_user_id") != creator["sec_user_id"]:
            raise ValueError("archive_creator_mismatch")
        return
    posts = account / "posts"
    if posts.exists() and any(posts.iterdir()):
        raise ValueError("missing_indexes_for_existing_posts")
    posts.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=account) as tmp:
        folder = Path(tmp)
        ingest({"creator": creator, "collected_at": now(), "works": [], "pages": [], "complete": False},
               folder, {"comments": [], "posts": []})
        save_json(folder / "media-status.json", {"complete": True, "total": 0, "results": []})
        moved = []
        try:
            for name in INDEX_FILES:
                (folder / name).rename(account / name)
                moved.append(name)
        except (OSError, KeyboardInterrupt):
            for name in reversed(moved):
                (account / name).rename(folder / name)
            raise


def update_comments(account, creator, incoming):
    by_work = {post["aweme_id"]: [] for post in incoming["posts"]}
    for row in incoming["comments"]:
        by_work[row["aweme_id"]].append(row)
    totals = {"added_comments": 0, "added_replies": 0}
    for post in incoming["posts"]:
        work_id = post["aweme_id"]
        directory = account / "posts" / work_id
        target = directory / "comments-current.json"
        baseline = read_json(target) if target.exists() else {
            "account": creator, "posts": [read_json(directory / "comments-status.json")],
            "comments": jsonl(directory / "comments.jsonl")}
        merged = merge_exports(baseline, {"posts": [post], "comments": by_work[work_id]})
        if len(merged["comments"]) > len(baseline["comments"]):
            save_json(target, merged)
        for field in totals:
            totals[field] += merged["merge"][field]
    return totals


def sync(run, job, session):
    account = run.parent.parent
    creator = {"douyin_id": account.name, "sec_user_id": job["profile_id"]}
    initialize_archive(account, creator)
    if not (run / "run.json").exists():
        save_json(run / "run.json", {"creator": creator, "created_at": now(), "interval_seconds": 5})
    browser = PlaywrightCollectorSession(creator, session, ROOT / "output" / "playwright" / run.name, compact=True)
    collector = Collector(creator, run, browser, 5)
    plan_path = run / "archive-plan.json"
    refresh = job["mode"] == "comments"
    if not plan_path.exists():
        browser.open()
        collector.collect_works()
        archived = works_index(jsonl(account / "works.jsonl"))
        candidates = []
        articles = []
        for row in collector.works["works"]:
            work_id = str(row["aweme_id"])
            if not work_id.isdigit():
                raise ValueError("invalid_work_id")
            if (work_id in archived) != refresh:
                continue
            article = row.get("article_info")
            if not refresh and article and (article.get("has_more") or is_truncated(row.get("desc", ""))):
                articles.append(work_id)
                continue
            candidates.append(work_id)
        selected = candidates[:job["limit"]] if job["limit"] else candidates
        save_json(plan_path, {"selected": selected, "articles_to_review": articles})
    else:
        collector.works = read_json(run / "works-export.json")
    plan = read_json(plan_path)
    ids = plan["selected"]
    summary = {"selected": len(ids), "articles_to_review": plan["articles_to_review"]}
    if not ids:
        collector.progress(status="nothing_selected", phase="finished", works_collected=len(collector.works["works"]))
        return summary | {"complete": True}

    export = run / "comments-export.json"
    if not export.exists() or not read_json(export).get("finished"):
        if not browser.connection.get("website_login_indicator_verified"):
            browser.open()
        works = works_index(collector.works["works"])
        collector.collect_comments([works[key] for key in ids])
    else:
        collector.comments = read_json(export)
    collector.finish(export_archive=False)
    collector.progress(scope="selected_works_comments_and_replies", selected_works=len(ids),
                       coverage="Comment pagination reached the end for the selected works only.")
    summary["reply_count_mismatches"] = collector.report["reply_count_mismatches"]
    if refresh:
        return summary | update_comments(account, creator, collector.comments) | {"complete": True}
    batch = NewWorksImport(run, selected_ids=ids)
    stage = batch.prepare()
    if stage["status"] == "nothing_to_import":
        return summary | {"complete": True, "status": stage["status"]}
    works = read_json(batch.stage / "raw" / "works.json")["works"]
    comments = read_json(batch.stage / "raw" / "comments.json")
    if not asyncio.run(download(works, batch.stage, 3, comments)):
        return summary | {"complete": False, "status": "check_media_status"}
    if read_json(batch.stage / "caption-quality.json")["records"]:
        if collect_captions(batch.stage, creator, session):
            return summary | {"complete": False, "status": "check_caption_backfill_status"}
    return summary | batch.apply() | {"complete": True}


if __name__ == "__main__":
    raise SystemExit(run_sync("douyin", sync))
