"""Archive exported Douyin API data and download its media. No summarization."""

from __future__ import annotations

import asyncio
import csv
import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import av
import httpx
from PIL import Image, ImageSequence


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def save_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def urls(container):
    if not isinstance(container, dict):
        return []
    return list(dict.fromkeys(x for x in reversed(container.get("url_list") or []) if isinstance(x, str) and x.startswith("http")))


def video_urls(video):
    if not isinstance(video, dict):
        return []
    result = []
    for key in ("play_addr_h264", "play_addr_256", "play_addr"):
        result.extend(urls(video.get(key)))
    for entry in sorted(video.get("bit_rate") or [], key=lambda x: x.get("bit_rate", 0), reverse=True):
        result.extend(urls(entry.get("play_addr")))
    return list(dict.fromkeys(result))


def media_tasks(work):
    tasks = []
    if work.get("article_info"):
        article = json.loads(work["article_info"].get("article_content") or "{}")
        cover = urls((work.get("video") or {}).get("origin_cover"))
        if cover:
            tasks.append({"stem": "cover", "kind": "image", "urls": cover})
        for index, address in enumerate(dict.fromkeys(re.findall(r"!\[[^\]]*\]\((https?://\S+?)(?:\s+[^)]*)?\)", article.get("markdown", ""))), 1):
            tasks.append({"stem": f"article-{index:03d}", "kind": "image", "urls": [address.replace("\\u0026", "&")]})
        for task in tasks:
            task["aweme_id"] = work["aweme_id"]
        return tasks
    images = work.get("images") or []
    if images:
        for index, image in enumerate(images, 1):
            tasks.append({"stem": f"{index:03d}", "kind": "image", "urls": urls(image), "expected_width": image.get("width"), "expected_height": image.get("height")})
            if image.get("video"):
                tasks.append({"stem": f"{index:03d}_live", "kind": "video", "urls": video_urls(image["video"]), "expected_duration_ms": image["video"].get("duration")})
    else:
        video = work.get("video") or {}
        cover = next((urls(video.get(key)) for key in ("raw_cover", "origin_cover", "cover") if urls(video.get(key))), [])
        if cover:
            tasks.append({"stem": "cover", "kind": "image", "urls": cover})
        tasks.append({"stem": "video", "kind": "video", "urls": video_urls(video), "expected_duration_ms": video.get("duration") or work.get("duration")})
    for task in tasks:
        task["aweme_id"] = work["aweme_id"]
    return tasks


def comment_media_tasks(comments_export):
    tasks, seen = [], set()
    for row in (comments_export or {}).get("comments", []):
        comment = row["comment"]
        key = (str(row["aweme_id"]), str(comment["cid"]))
        if key in seen:
            continue
        seen.add(key)
        for index, image in enumerate(comment.get("image_list") or [], 1):
            source = image.get("origin_url") or image
            tasks.append({"aweme_id": key[0], "stem": f"comment-{key[1]}-image-{index:03d}", "kind": "image", "urls": urls(source)})
        sticker = comment.get("sticker") or {}
        if sticker:
            candidates = urls(sticker.get("animate_url")) + urls(sticker.get("static_url"))
            tasks.append({"aweme_id": key[0], "stem": f"comment-{key[1]}-sticker", "kind": "image", "urls": list(dict.fromkeys(candidates))})
    return tasks


def verify_media(path, task):
    if task["kind"] == "image":
        with Image.open(path) as image:
            image.load()
            result = {"kind": "image", "width": image.width, "height": image.height, "format": image.format}
            if getattr(image, "is_animated", False):
                result["frames"] = 0
                for frame in ImageSequence.Iterator(image):
                    frame.load()
                    result["frames"] += 1
            extension = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".gif", "AVIF": ".avif"}.get(image.format, ".img")
            for dim in ("width", "height"):
                expected = task.get("expected_" + dim)
                if expected and result[dim] != expected:
                    result["dimension_note"] = "Decoded page-provided rendition differs from API dimensions."
            return result, extension
    frames = 0
    last_video_time = 0.0
    audio_samples = 0
    audio_seconds = 0.0
    with av.open(str(path)) as container:
        if not container.streams.video:
            raise ValueError("No video stream")
        stream = container.streams.video[0]
        width, height = stream.width, stream.height
        duration = float(container.duration / av.time_base) if container.duration else None
        for frame in container.decode(video=0):
            frames += 1
            if frame.time is not None:
                last_video_time = float(frame.time)
    if not frames:
        raise ValueError("Video contains no decodable frames")
    with av.open(str(path)) as container:
        has_audio = bool(container.streams.audio)
        if has_audio:
            for frame in container.decode(audio=0):
                audio_samples += frame.samples
                audio_seconds += frame.samples / frame.sample_rate
    expected = (task.get("expected_duration_ms") or 0) / 1000
    if expected and (duration is None or abs(duration - expected) > max(0.5, expected * 0.01)):
        raise ValueError(f"Video duration mismatch: expected {expected}, decoded container {duration}")
    return {"kind": "video", "duration_seconds": duration, "expected_duration_seconds": expected, "frames": frames, "last_video_frame_seconds": last_video_time, "width": width, "height": height, "has_audio": has_audio, "audio_samples": audio_samples, "decoded_audio_seconds": audio_seconds}, ".mp4"


def work_url(work):
    kind = "article" if work.get("article_info") else ("note" if work.get("images") else "video")
    return f"https://www.douyin.com/{kind}/{work['aweme_id']}"


def ingest(works_export, root, comments_export=None, articles_export=None):
    works = works_export["works"]
    article_overrides = {str(row["aweme_id"]): row for row in (articles_export or {}).get("articles", [])}
    ids = [str(work["aweme_id"]) for work in works]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate work IDs")
    save_json(root / "creator.json", {**works_export["creator"], "collected_at": works_export["collected_at"], "works_count": len(works), "pagination_complete": works_export.get("complete", False), "transport": works_export.get("transport")})
    save_json(root / "works-pagination.json", works_export["pages"])
    with (root / "catalog.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["aweme_id", "created_at", "aweme_type", "image_count", "declared_comment_count", "url", "caption", "directory"])
        writer.writeheader()
        for work in works:
            work_id = str(work["aweme_id"])
            if work_id in article_overrides:
                override = article_overrides[work_id]
                if not override.get("complete"):
                    raise ValueError("Refusing to mark incomplete article as full text")
                work["article_info"] = {**work.get("article_info", {}), "article_content": json.dumps({"markdown": override["markdown"]}, ensure_ascii=False), "has_more": False}
                work["_webrobot_article_source"] = {key: value for key, value in override.items() if key != "markdown"}
            post_dir = root / "posts" / work_id
            post_dir.mkdir(parents=True, exist_ok=True)
            previous_path = post_dir / "post.json"
            if work_id not in article_overrides and (work.get("article_info") or {}).get("has_more") and previous_path.exists():
                previous = read_json(previous_path)
                if previous.get("_webrobot_article_source", {}).get("complete") and previous.get("article_info", {}).get("has_more") is False:
                    work["article_info"] = previous["article_info"]
                    work["_webrobot_article_source"] = previous["_webrobot_article_source"]
            save_json(post_dir / "post.json", work)
            (post_dir / "caption.txt").write_text(work.get("desc", ""), encoding="utf-8")
            if work.get("article_info"):
                info = work["article_info"]
                article = json.loads(info.get("article_content") or "{}")
                (post_dir / ("article-preview.md" if info.get("has_more") else "article.md")).write_text(article.get("markdown", ""), encoding="utf-8")
                if work.get("_webrobot_article_source", {}).get("html"):
                    (post_dir / "article.html").write_text(work["_webrobot_article_source"]["html"], encoding="utf-8")
                save_json(post_dir / "article-status.json", {"complete": not bool(info.get("has_more")), "characters": len(article.get("markdown", "")), "source": work.get("_webrobot_article_source", {"method": "creator_post_list_preview"})})
            source_url = work_url(work)
            (post_dir / "source.txt").write_text(source_url + "\n", encoding="utf-8")
            writer.writerow({"aweme_id": work_id, "created_at": datetime.fromtimestamp(work["create_time"], timezone.utc).isoformat(), "aweme_type": work.get("aweme_type"), "image_count": len(work.get("images") or []), "declared_comment_count": work.get("statistics", {}).get("comment_count", 0), "url": source_url, "caption": work.get("desc", ""), "directory": f"posts/{work_id}"})
    (root / "works.jsonl").write_text("".join(json.dumps(work, ensure_ascii=False) + "\n" for work in works), encoding="utf-8")
    if comments_export:
        groups = {work_id: [] for work_id in ids}
        seen = set()
        for row in comments_export["comments"]:
            key = (str(row["aweme_id"]), str(row["comment"]["cid"]))
            if key not in seen:
                seen.add(key)
                groups[key[0]].append(row)
        for state in comments_export["posts"]:
            work_id = str(state["aweme_id"])
            post_dir = root / "posts" / work_id
            (post_dir / "comments.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in groups[work_id]), encoding="utf-8")
            save_json(post_dir / "comments-status.json", state)
        with (root / "comments.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=["aweme_id", "cid", "parent_comment_id", "nickname", "created_at", "text", "digg_count"])
            writer.writeheader()
            for group in groups.values():
                for row in group:
                    comment = row["comment"]
                    writer.writerow({"aweme_id": row["aweme_id"], "cid": comment["cid"], "parent_comment_id": row["parent_comment_id"], "nickname": (comment.get("user") or {}).get("nickname", ""), "created_at": datetime.fromtimestamp(comment.get("create_time", 0), timezone.utc).isoformat(), "text": comment.get("text", ""), "digg_count": comment.get("digg_count", 0)})
        save_json(root / "comments-status.json", {key: value for key, value in comments_export.items() if key not in ("pages", "comments", "posts") } | {"unique_comments": len(seen), "posts_recorded": len(comments_export["posts"]), "posts_complete": sum(bool(p.get("complete")) for p in comments_export["posts"])})
    return works


async def download(works, root, workers, comments_export=None):
    tasks = [task for work in works for task in media_tasks(work)] + comment_media_tasks(comments_export)
    pending = asyncio.Queue()
    for task in tasks:
        pending.put_nowait(task)
    results = []
    started = time.time()

    def progress():
        save_json(root / "media-progress.json", {"total": len(tasks), "processed": len(results), "ok": sum(r["status"] == "ok" for r in results), "failed": sum(r["status"] != "ok" for r in results), "elapsed_seconds": round(time.time() - started, 1)})

    async with httpx.AsyncClient(follow_redirects=True, timeout=httpx.Timeout(90, connect=25), headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0", "Referer": "https://www.douyin.com/"}, limits=httpx.Limits(max_connections=workers)) as client:
        async def worker():
            while not pending.empty():
                task = pending.get_nowait()
                folder = root / "posts" / task["aweme_id"] / "media"
                folder.mkdir(parents=True, exist_ok=True)
                receipt_path = folder / (task["stem"] + ".receipt.json")
                errors = []
                try:
                    if receipt_path.exists():
                        receipt = read_json(receipt_path)
                        existing = folder / receipt["file"]
                        if existing.exists() and sha256(existing) == receipt["sha256"]:
                            results.append({"aweme_id": task["aweme_id"], "stem": task["stem"], "status": "ok", "resumed": True, "file": str(existing.relative_to(root))})
                            progress()
                            continue
                    if not task["urls"]:
                        raise ValueError("API did not provide a media URL")
                    for candidate in task["urls"]:
                        temp = folder / (task["stem"] + ".part")
                        try:
                            async with client.stream("GET", candidate) as response:
                                response.raise_for_status()
                                if "text/" in response.headers.get("content-type", ""):
                                    raise ValueError("Media endpoint returned text")
                                expected_length = int(response.headers.get("content-length", "0"))
                                with temp.open("wb") as stream:
                                    async for chunk in response.aiter_bytes(1024 * 256):
                                        stream.write(chunk)
                                if not temp.stat().st_size or (expected_length and temp.stat().st_size != expected_length):
                                    raise ValueError("Incomplete HTTP body")
                                validation, extension = await asyncio.to_thread(verify_media, temp, task)
                                target = folder / (task["stem"] + extension)
                                temp.replace(target)
                                save_json(receipt_path, {"file": target.name, "bytes": target.stat().st_size, "sha256": sha256(target), "source_url": candidate, "downloaded_at": datetime.now(timezone.utc).isoformat(), "content_type": response.headers.get("content-type"), "validation": validation})
                                results.append({"aweme_id": task["aweme_id"], "stem": task["stem"], "status": "ok", "file": str(target.relative_to(root))})
                                break
                        except Exception as exc:
                            errors.append(type(exc).__name__ + ": " + str(exc).split(" for url ")[0])
                    else:
                        raise ValueError("All media candidates failed: " + "; ".join(errors))
                except Exception as exc:
                    results.append({"aweme_id": task["aweme_id"], "stem": task["stem"], "status": "failed", "error": str(exc)})
                finally:
                    progress()
                    if len(results) % 25 == 0 or len(results) == len(tasks):
                        print(json.dumps({"processed": len(results), "total": len(tasks), "failed": sum(r["status"] != "ok" for r in results)}), flush=True)
                    pending.task_done()
                    await asyncio.sleep(0.3)
        await asyncio.gather(*(worker() for _ in range(workers)))
    save_json(root / "media-status.json", {"complete": len(results) == len(tasks) and all(r["status"] == "ok" for r in results), "total": len(tasks), "results": results})
    return all(r["status"] == "ok" for r in results)
