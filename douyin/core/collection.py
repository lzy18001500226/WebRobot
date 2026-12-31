"""Validate and persist Douyin pagination independently of the browser adapter."""

import hashlib
import json
import time

from .run_state import now, read_json, save_json


def validate_page(data, kind):
    if not isinstance(data, dict) or data.get("status_code") != 0:
        raise ValueError("invalid_api_status")
    if data.get("has_more") not in (0, 1, False, True):
        raise ValueError("missing_or_invalid_has_more")
    key, item_key, cursor_key = ("aweme_list", "aweme_id", "max_cursor") if kind == "works" else ("comments", "cid", "cursor")
    rows = data.get(key)
    if rows is None and kind != "works" and not data["has_more"]:
        rows = []
    if not isinstance(rows, list) or any(not isinstance(row, dict) or not row.get(item_key) for row in rows):
        raise ValueError("invalid_" + key)
    if data["has_more"] and data.get(cursor_key) is None:
        raise ValueError("missing_next_cursor")
    return rows


class Collector:
    def __init__(self, creator, run_dir, session, interval):
        self.creator, self.run_dir, self.session = creator, run_dir, session
        self.interval = interval
        self.last_request = 0.0
        self.works = {"schema_version": 1, "creator": creator, "transport": session.transport,
                      "collected_at": now(), "complete": False, "pages": [], "works": []}
        self.comments = {"schema_version": 1, "started_at": now(), "finished": False,
                         "posts": [], "comments": [], "pages": [], "errors": []}
        self.report = {"started_at": now(), "status": "running", "phase": "connect",
                       "creator": creator, "run_directory": str(run_dir), "network_requests": 0,
                       "cached_pages": 0, "pages_validated": 0, "posts_complete": 0,
                       "session_id": session.session_id, "connection": session.connection,
                       "scope": "works_metadata_and_available_root_comments_and_replies",
                       "captions_complete": False, "media_downloaded_this_run": False}

    def progress(self, **fields):
        self.report.update(fields, updated_at=now())
        self.report["transport_recoveries"] = self.session.recoveries
        save_json(self.run_dir / "report.json", self.report)

    def page(self, path, params, kind):
        request = {"path": path, "params": params}
        digest = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()
        destination = self.run_dir / "raw" / (digest + ".json")
        if destination.exists():
            record = read_json(destination)
            if record["request"] != request:
                raise ValueError("cached_request_mismatch")
            data = record["response"]
            validate_page(data, kind)
            self.report["cached_pages"] += 1
        else:
            # Host-side pacing is independent of browser rendering and screenshots.
            time.sleep(max(0, self.last_request + self.interval - time.monotonic()))
            self.last_request = time.monotonic()
            self.report["network_requests"] += 1
            self.progress(current_request={"path": path, "params": params})
            data = self.session.request(path, params)
            record = {"fetched_at": now(), "request": request, "response": data}
            try:
                validate_page(data, kind)
            except ValueError:
                save_json(self.run_dir / "invalid-pages" / destination.name, record)
                raise
            save_json(destination, record)
        self.report["pages_validated"] += 1
        self.progress()
        return data, destination.relative_to(self.run_dir).as_posix()

    def collect_works(self):
        self.progress(phase="works")
        cursor, visited, seen = "0", set(), set()
        for _ in range(10000):
            if cursor in visited:
                raise ValueError("works_cursor_cycle")
            visited.add(cursor)
            data, raw = self.page("/aweme/v1/web/aweme/post/", {
                "sec_user_id": self.creator["sec_user_id"], "count": "18", "max_cursor": cursor,
                "locate_query": "false", "publish_video_strategy_type": "2",
            }, "works")
            rows = validate_page(data, "works")
            self.works["pages"].append({"input_cursor": cursor, "next_cursor": str(data.get("max_cursor", "")),
                                        "has_more": data["has_more"], "count": len(rows), "raw_file": raw})
            for work in rows:
                work_id = str(work["aweme_id"])
                if work_id not in seen:
                    seen.add(work_id)
                    self.works["works"].append(work)
            self.works["complete"] = not bool(data["has_more"])
            save_json(self.run_dir / "works-export.json", self.works)
            self.progress(works_collected=len(seen), works_pages=len(self.works["pages"]))
            if self.works["complete"]:
                return
            cursor = str(data["max_cursor"])
        raise ValueError("works_safety_limit")

    def branch(self, work_id, parent=None):
        cursor, visited, seen, rows, pages = "0", set(), set(), [], []
        api_total = None
        for _ in range(10000):
            if cursor in visited:
                raise ValueError("comments_cursor_cycle")
            visited.add(cursor)
            params = {"cursor": cursor, "count": "20", "item_type": "0"}
            if parent is None:
                path = "/aweme/v1/web/comment/list/"
                params["aweme_id"] = work_id
            else:
                path = "/aweme/v1/web/comment/list/reply/"
                params.update(item_id=work_id, comment_id=parent)
            data, raw = self.page(path, params, "comments")
            page = {"aweme_id": work_id, "parent_comment_id": parent, "input_cursor": cursor,
                    "next_cursor": str(data.get("cursor", "")), "has_more": data["has_more"], "raw_file": raw}
            pages.append(page)
            self.comments["pages"].append(page)
            if api_total is None:
                api_total = data.get("total")
            for comment in validate_page(data, "comments"):
                cid = str(comment["cid"])
                if cid not in seen:
                    seen.add(cid)
                    row = {"aweme_id": work_id, "parent_comment_id": parent, "comment": comment}
                    rows.append(row)
                    self.comments["comments"].append(row)
            if not data["has_more"]:
                return rows, {"count": len(rows), "pages": len(pages), "complete": True,
                              "api_total": api_total, "terminal_has_more": data["has_more"]}
            cursor = str(data["cursor"])
        raise ValueError("comments_safety_limit")

    def collect_comments(self, works=None):
        if works is None:
            works = self.works["works"]
        self.progress(phase="comments")
        self.comments["works_total"] = len(works)
        for work in works:
            work_id = str(work["aweme_id"])
            self.progress(current_work=work_id)
            post = {"aweme_id": work_id, "declared_comment_count": work.get("statistics", {}).get("comment_count", 0),
                    "root_complete": False, "complete": False, "root_count": 0, "reply_count": 0, "replies": []}
            self.comments["posts"].append(post)
            roots, branch = self.branch(work_id)
            post.update(root_complete=True, root_count=branch["count"], api_total=branch["api_total"], root_pagination=branch)
            for row in roots:
                comment = row["comment"]
                if int(comment.get("reply_comment_total") or 0) > 0:
                    parent = str(comment["cid"])
                    self.progress(current_parent=parent)
                    replies, branch = self.branch(work_id, parent)
                    post["replies"].append({"parent_comment_id": parent, "declared": comment["reply_comment_total"], **branch})
                    post["reply_count"] += len(replies)
            post["complete"] = post["root_complete"] and all(branch["complete"] for branch in post["replies"])
            self.comments["processed"] = sum(post["complete"] for post in self.comments["posts"])
            save_json(self.run_dir / "comments-export.json", self.comments)
            self.progress(posts_complete=self.comments["processed"], comments_collected=len(self.comments["comments"]), current_parent=None)
            print(json.dumps({"phase": "comments", "posts": self.comments["processed"],
                              "total": self.comments["works_total"], "comments": len(self.comments["comments"]),
                              "requests": self.report["network_requests"]}), flush=True)
        self.comments.update(finished=True, finished_at=now())
        save_json(self.run_dir / "comments-export.json", self.comments)

    def finish(self, *, export_archive=True):
        posts, rows = self.comments["posts"], self.comments["comments"]
        keys = {(str(row["aweme_id"]), str(row["comment"]["cid"])) for row in rows}
        if len(keys) != len(rows):
            raise ValueError("duplicate_comments_across_branches")
        if not self.works["complete"] or not self.comments["finished"] or not all(post["complete"] for post in posts):
            raise ValueError("incomplete_pagination")
        if export_archive:
            from .archive import ingest

            directory = self.run_dir / "archive"
            directory.mkdir(exist_ok=True)
            ingest(self.works, directory, self.comments)
        mismatches = [{"aweme_id": post["aweme_id"], **branch} for post in posts for branch in post["replies"]
                      if branch["count"] != branch["declared"]]
        truncated = [str(work["aweme_id"]) for work in self.works["works"]
                     if "版本过低" in work.get("desc", "") or "升级后可展示" in work.get("desc", "")]
        self.progress(status="pagination_complete", phase="finished", finished_at=now(), archive_exported=export_archive,
                      unique_comments=len(keys), root_comments=sum(row["parent_comment_id"] is None for row in rows),
                      replies=sum(row["parent_comment_id"] is not None for row in rows),
                      reply_branches=sum(len(post["replies"]) for post in posts),
                      reply_count_mismatches=mismatches, truncated_caption_count=len(truncated),
                      truncated_caption_work_ids=truncated,
                      coverage="All enumerated public works and exposed comment/reply branches reached terminal API pages; hidden or deleted content is not included.")
