"""Archive exported Douyin data and optionally download its media."""

import argparse
import asyncio
import json
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from douyin.core.archive import download, ingest, read_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--works", type=Path, required=True)
    parser.add_argument("--comments", type=Path)
    parser.add_argument("--articles", type=Path)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--workers", type=int, default=3, choices=range(1, 5))
    args = parser.parse_args()
    root = args.root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    comments = read_json(args.comments) if args.comments else None
    works = ingest(read_json(args.works), root, comments, read_json(args.articles) if args.articles else None)
    ok = asyncio.run(download(works, root, args.workers, comments)) if args.download else True
    print(json.dumps({"root": str(root), "works": len(works), "download_ok": ok if args.download else None,
                      "comments_imported": bool(args.comments)}), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
