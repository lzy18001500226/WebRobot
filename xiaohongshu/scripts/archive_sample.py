"""Download and validate detail samples exported by the authenticated XHS page.

This does not fetch account lists, sign API requests, or log in. It consumes the
camelCase objects returned by the website's own API client (probe schema v1).
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit

import av
import httpx
from PIL import Image


def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def candidates(values):
    result = []
    for address in values:
        if not address:
            continue
        parsed = urlsplit(address)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("invalid_media_url")
        if not (parsed.hostname.endswith(".xhscdn.com") or parsed.hostname.endswith(".xiaohongshu.com")):
            raise ValueError("unexpected_media_host")
        if parsed.scheme == "http":
            result.append("https:" + address[5:])
        result.append(address)
    return list(dict.fromkeys(result))


def tasks_for(note):
    note_id = note["noteId"]
    for index, picture in enumerate(note.get("imageList", []), 1):
        addresses = [picture.get("urlDefault")]
        addresses += [x["url"] for x in picture.get("infoList", []) if x.get("imageScene") == "WB_DFT"]
        yield {"note_id": note_id, "stem": f"image-{index:03d}", "kind": "image", "urls": candidates(addresses),
               "api_width": picture.get("width"), "api_height": picture.get("height")}
    if note.get("type") == "video":
        media = note.get("video", {}).get("media", {})
        streams = [stream for group in media.get("stream", {}).values() for stream in group]
        if not streams:
            raise ValueError("no_video_stream")
        stream = max(streams, key=lambda x: (x.get("width", 0) * x.get("height", 0), x.get("avgBitrate", 0)))
        yield {"note_id": note_id, "stem": "video", "kind": "video", "urls": candidates([stream.get("masterUrl"), *stream.get("backupUrls", [])]),
               "expected_size": stream.get("size"), "expected_duration_ms": stream.get("duration")}


def verify(path, task):
    if task["kind"] == "image":
        with Image.open(path) as picture:
            picture.load()
            result = {"width": picture.width, "height": picture.height, "format": picture.format}
            extension = {"WEBP": ".webp", "JPEG": ".jpg", "PNG": ".png", "AVIF": ".avif"}.get(picture.format, ".img")
            result["matches_api_dimensions"] = (picture.width, picture.height) == (task.get("api_width"), task.get("api_height"))
            return result, extension
    frames, audio_samples, end_time = 0, 0, 0.0
    with av.open(str(path)) as container:
        video_streams = list(container.streams.video)
        audio_streams = list(container.streams.audio)
        if not video_streams or not audio_streams:
            raise ValueError("missing_video_or_audio_stream")
        for frame in container.decode(*video_streams, *audio_streams):
            if isinstance(frame, av.VideoFrame):
                frames += 1
                end_time = max(end_time, float(frame.time or 0))
            elif isinstance(frame, av.AudioFrame):
                audio_samples += frame.samples
        duration = float(container.duration or 0) / av.time_base
    expected = task.get("expected_duration_ms", 0) / 1000
    if not frames or not audio_samples or (expected and abs(duration - expected) > max(1, expected * .02)):
        raise ValueError("incomplete_video_decode_or_duration")
    if task.get("expected_size") and path.stat().st_size != task["expected_size"]:
        raise ValueError("video_size_mismatch")
    return {"duration_seconds": duration, "video_frames": frames, "last_video_frame_seconds": end_time,
            "audio_samples": audio_samples, "video_streams": len(video_streams), "audio_streams": len(audio_streams)}, ".mp4"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    args = parser.parse_args()
    source = args.probe.resolve()
    data = json.loads(source.read_text(encoding="utf-8"))
    if data.get("schemaVersion") != 1 or data.get("platform") != "xiaohongshu":
        raise ValueError("unsupported_probe_schema")
    report = {"source": str(source), "whole_account_complete": False, "files": [], "errors": []}
    with httpx.Client(follow_redirects=True, timeout=30, headers={"Referer": "https://www.xiaohongshu.com/", "User-Agent": "Mozilla/5.0"}) as client:
        for sample in data["samples"]:
            for item in sample.get("detail", {}).get("items", []):
                note = item["noteCard"]
                folder = source.parent / "posts" / note["noteId"]
                folder.mkdir(parents=True, exist_ok=True)
                save_json(folder / "detail.json", note)
                (folder / "caption.txt").write_text(note.get("title", "") + "\n\n" + note.get("desc", ""), encoding="utf-8")
                for task in tasks_for(note):
                    part = folder / (task["stem"] + ".part")
                    errors = []
                    for address in task["urls"]:
                        try:
                            with client.stream("GET", address) as response:
                                response.raise_for_status()
                                with part.open("wb") as output:
                                    for chunk in response.iter_bytes():
                                        output.write(chunk)
                            checked, extension = verify(part, task)
                            final = folder / (task["stem"] + extension)
                            part.replace(final)
                            with final.open("rb") as stream:
                                digest = hashlib.file_digest(stream, "sha256").hexdigest()
                            report["files"].append({**task, "path": str(final.relative_to(source.parent)), "used_url": address,
                                                    "bytes": final.stat().st_size, "sha256": digest, "verification": checked})
                            print(f"OK {note['noteId']}/{final.name}", flush=True)
                            break
                        except Exception as error:
                            errors.append(type(error).__name__ + ": " + str(error))
                    else:
                        report["errors"].append({"note_id": note["noteId"], "stem": task["stem"], "errors": errors or ["no_media_url"]})
    report["sample_media_complete"] = not report["errors"] and bool(report["files"])
    save_json(source.parent / "media-validation.json", report)
    print(json.dumps({"files": len(report["files"]), "bytes": sum(x["bytes"] for x in report["files"]), "errors": report["errors"]}, ensure_ascii=False))
    if report["errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
