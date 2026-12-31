"""Add newly observed comment IDs to a historical export."""

from collections import Counter


def merge_exports(baseline, incoming):
    base_posts = {str(post["aweme_id"]): post for post in baseline["posts"]}
    incoming_posts = {str(post["aweme_id"]): post for post in incoming["posts"]}
    completed = {work_id: post for work_id, post in incoming_posts.items()
                 if post.get("complete") and post.get("root_complete")
                 and all(branch.get("complete") for branch in post.get("replies", []))}
    comments = {}

    def add(row):
        work_id = str(row["aweme_id"])
        cid = row["comment"]["cid"]
        if cid is None or not str(cid):
            raise ValueError("missing_comment_id")
        key = (work_id, str(cid))
        previous = comments.get(key)
        if previous is None:
            comments[key] = row
            return True
        if str(previous["parent_comment_id"]) != str(row["parent_comment_id"]):
            raise ValueError("conflicting_parent_comment_id")
        return False

    for row in baseline["comments"]:
        if str(row["aweme_id"]) not in base_posts:
            raise ValueError("baseline_comment_has_no_work")
        add(row)
    counts = {"baseline": len(comments), "added_comments": 0, "added_replies": 0,
              "existing_ids": 0, "unmerged_rows": 0, "completed_works_checked": len(completed)}
    for row in incoming["comments"]:
        if str(row["aweme_id"]) not in completed:
            counts["unmerged_rows"] += 1
        elif not add(row):
            counts["existing_ids"] += 1
        else:
            field = "added_comments" if row["parent_comment_id"] is None else "added_replies"
            counts[field] += 1

    root_counts, reply_counts = Counter(), Counter()
    for (work_id, _), row in comments.items():
        parent_id = row["parent_comment_id"]
        if parent_id is None:
            root_counts[work_id] += 1
        else:
            parent = comments.get((work_id, str(parent_id)))
            if not parent or parent["parent_comment_id"] is not None:
                raise ValueError("missing_root_comment")
            reply_counts[work_id] += 1
    posts = base_posts | completed
    counts["total"] = len(comments)
    return {"schema_version": 1, "account": baseline["account"], "scope": "historical_comment_union",
            "comments": list(comments.values()),
            "posts": [post | {"root_count": root_counts[work_id], "reply_count": reply_counts[work_id]}
                      for work_id, post in posts.items()], "merge": counts}
