"""Checks shared by detail caption collection and archive import."""

import hashlib
import re
import unicodedata

from .run_state import read_json

CAPTION_METHOD = "edge_detail_text_with_emoji"


def normalized(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def list_prefix(original):
    return normalized(re.split(r"版本过低|升级后可展示", original, maxsplit=1)[0].rstrip(".… \n"))


def is_truncated(text):
    return bool(re.search(r"版本过低|升级后可展示", text))


def verify_caption(text, original):
    known, current = list_prefix(original), normalized(text)
    return bool(known and current.startswith(known) and len(current) > len(known) and not is_truncated(text))


def is_archived(post_dir, source_url):
    try:
        info = read_json(post_dir / "caption.full.json")
        text = (post_dir / "caption.full.txt").read_bytes()
        return (info["source_url"] == source_url and info["status"] == "verified" and info.get("method") == CAPTION_METHOD
                and info["sha256"] == hashlib.sha256(text).hexdigest())
    except (OSError, ValueError, KeyError, TypeError):
        return False
