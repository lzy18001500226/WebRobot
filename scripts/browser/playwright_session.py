"""Page-scoped access to an already open, named Playwright CLI session.

Uses saved callback files to avoid Windows shell quoting of JavaScript. Compact
runs keep failure diagnostics and leave successful responses to the caller.
This adapter never opens, focuses, or closes the user's everyday browser.
"""

import json
from pathlib import Path
import re
import shutil
import subprocess


def parse_result(output):
    """Accept a complete structured result, never a truncated/failed CLI run."""
    marker = "### Result\n"
    normalized = output.replace("\r\n", "\n")
    if marker not in normalized or re.search(r"^### Error\b", normalized, re.MULTILINE):
        error = normalized.split("### Error", 1)[-1].split("### Ran", 1)[0]
        raise RuntimeError("playwright_cli_failed: " + error.strip()[:1000])
    payload = normalized.split(marker, 1)[1]
    try:
        value, end = json.JSONDecoder().raw_decode(payload)
    except (ValueError, TypeError) as exc:
        raise RuntimeError("playwright_cli_incomplete_json") from exc
    remainder = payload[end:].strip()
    if remainder and not remainder.startswith("### "):
        raise RuntimeError("playwright_cli_unexpected_result_suffix")
    return value


class PlaywrightSession:
    def __init__(self, session_id, output_dir, *, compact=False):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", session_id):
            raise ValueError("invalid_cli_session_name")
        self.session_id = session_id
        self.compact = compact
        self.output_dir = Path(output_dir).resolve()
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.npx = shutil.which("npx.cmd") or shutil.which("npx")
        if not self.npx:
            raise RuntimeError("npx_is_required")
        self.sequence = 0

    def run(self, callback, timeout=45):
        self.sequence += 1
        stem = f"{self.sequence:05d}"
        script = self.output_dir / (stem + ".js")
        script.write_text(callback, encoding="utf-8")
        result = subprocess.run(
            [self.npx, "--yes", "--package", "@playwright/cli@0.1.24", "playwright-cli",
             "-s=" + self.session_id, "run-code", "--filename=" + str(script)],
            cwd=self.output_dir, capture_output=True, text=True, encoding="utf-8",
            timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        log = self.output_dir / (stem + ".log")
        try:
            if result.returncode:
                raise RuntimeError("playwright_cli_exit_" + str(result.returncode))
            value = parse_result(result.stdout)
        except RuntimeError:
            log.write_text(result.stdout + result.stderr, encoding="utf-8")
            raise
        if self.compact and isinstance(value, dict) and value.get("ok") is True:
            try:
                script.unlink(missing_ok=True)
            except OSError:
                pass  # Another process may still be reading the callback file.
        else:
            log.write_text(result.stdout + result.stderr, encoding="utf-8")
        return value

    def evaluate(self, expression):
        envelope = self.run(
            "async (page) => {\n"
            "  try { return {ok: true, value: await page.evaluate("
            + json.dumps(expression, ensure_ascii=False)
            + ")}; } catch (error) { return {ok: false, error: error.message}; }\n}\n"
        )
        if not isinstance(envelope, dict) or envelope.get("ok") is not True:
            raise RuntimeError(envelope.get("error", "invalid_cli_envelope") if isinstance(envelope, dict) else "invalid_cli_envelope")
        return envelope.get("value")
