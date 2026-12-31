"""Project-local Open Browser Use CLI entry point, without global PATH changes."""

import json
from pathlib import Path
import subprocess
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.browser.install import BINARY, ROOT


def call_json(*args):
    result = subprocess.run([str(BINARY), *args], cwd=ROOT, capture_output=True,
                            text=True, encoding="utf-8", timeout=25)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout).strip())
    payload = json.loads(result.stdout) if result.stdout.strip() else None
    if isinstance(payload, dict) and payload.get("jsonrpc") == "2.0":
        if payload.get("error"):
            raise RuntimeError(json.dumps(payload["error"]))
        return payload.get("result")
    return payload


def main():
    if not BINARY.is_file():
        raise SystemExit("Run scripts/browser/install.py first.")
    args = sys.argv[1:]
    # Upstream 1.1.0 cannot resolve Edge profile selectors. Route only after
    # verifying that its single live host is actually a child of Edge.
    if "--browser" in args and args[args.index("--browser") + 1].lower() == "edge":
        from scripts.browser.edge_connection import edge_selector
        index = args.index("--browser")
        args = args[:index] + args[index + 2:]
        if "--profile" in args or "--socket" in args:
            raise SystemExit("The Edge adapter currently supports one connected profile and does not accept extra profile/socket selectors.")
        try:
            selectors, _ = edge_selector()
        except RuntimeError as exc:
            raise SystemExit(str(exc))
        args += selectors
    return subprocess.run([str(BINARY), *args], cwd=ROOT).returncode


if __name__ == "__main__":
    raise SystemExit(main())
