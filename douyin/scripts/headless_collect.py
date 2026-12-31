"""Compatibility entry point for the former headless-specific collector name."""

from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from douyin.scripts.playwright_collect import main


if __name__ == "__main__":
    raise SystemExit(main(default_session="webrobot-douyin-headless-20261118", run_prefix="headless"))
