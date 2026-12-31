"""Preview an additive comment update or save it to a separate local export."""

import argparse
import json
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from douyin.core.comment_updates import merge_exports
from douyin.core.run_state import read_json, save_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path, help="Original or previously merged comments export")
    parser.add_argument("--run-dir", required=True, type=Path, help="Collector run containing run.json and comments-export.json")
    parser.add_argument("--output", type=Path, help="Save the merge to a new file. Omit to preview the counts.")
    args = parser.parse_args()

    baseline = read_json(args.base)
    run = read_json(args.run_dir / "run.json")
    if str(baseline["account"]["douyin_id"]) != str(run["creator"]["douyin_id"]):
        parser.error("The baseline and incoming run belong to different authors.")
    merged = merge_exports(baseline, read_json(args.run_dir / "comments-export.json"))
    if args.output:
        if args.output.exists():
            parser.error("Use a new output file to preserve previous exports.")
        merged["merge_sources"] = {"base": str(args.base.resolve()), "incoming": str(args.run_dir.resolve())}
        save_json(args.output, merged)
    print(json.dumps(merged["merge"], ensure_ascii=False))


if __name__ == "__main__":
    main()
