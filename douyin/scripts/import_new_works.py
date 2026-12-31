"""Preview, prepare, or import the new works in a completed collection run."""

import argparse
import json
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from douyin.core.new_works import NewWorksImport


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True, type=Path, help="A run under the target account's runs directory")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--prepare", action="store_true", help="Build the isolated archive for new IDs")
    modes.add_argument("--apply", action="store_true", help="Validate the prepared files and import them")
    args = parser.parse_args()
    try:
        batch = NewWorksImport(args.run_dir)
        if args.apply:
            result = batch.apply()
        elif args.prepare:
            result = batch.prepare()
        else:
            result = batch.preview()
    except (OSError, ValueError, KeyError, RuntimeError) as error:
        parser.exit(1, f"Import stopped: {error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
