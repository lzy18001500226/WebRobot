"""Paths and atomic JSON records for Douyin collection runs."""

import json
from datetime import datetime
from pathlib import Path

PLATFORM = Path(__file__).resolve().parents[1]
ROOT = PLATFORM.parent
ACCOUNTS = PLATFORM / "config" / "accounts.json"
PAGE_SCRIPTS = PLATFORM / "page"


def now():
    return datetime.now().astimezone().isoformat()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)
