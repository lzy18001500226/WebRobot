"""Install the pinned official Windows CLI; browser extension approval stays manual."""

import argparse
import hashlib
import json
import platform
import shutil
import subprocess
import urllib.request
import zipfile
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LOCK = json.loads((HERE / "config" / "upstream-lock.json").read_text(encoding="utf-8"))
RUNTIME = ROOT / "runtime" / "open-browser-use" / LOCK["version"]
BINARY = RUNTIME / "bin" / "open-browser-use.exe"


def install(register=False):
    if platform.system() != "Windows" or platform.machine().lower() not in ("amd64", "x86_64"):
        raise RuntimeError("This installer is pinned for Windows x64 only.")
    RUNTIME.mkdir(parents=True, exist_ok=True)
    for asset in LOCK["assets"]:
        archive = RUNTIME / asset["name"]
        if not archive.exists():
            url = LOCK["release"].replace("/tag/", "/download/") + "/" + asset["name"]
            with urllib.request.urlopen(url, timeout=45) as response:
                data = response.read()
            if hashlib.sha256(data).hexdigest() != asset["sha256"]:
                raise RuntimeError("Downloaded checksum mismatch: " + asset["name"])
            archive.write_bytes(data)
        if hashlib.sha256(archive.read_bytes()).hexdigest() != asset["sha256"]:
            raise RuntimeError("Existing checksum mismatch: " + str(archive))
        destination = RUNTIME / asset["extract_to"]
        with zipfile.ZipFile(archive) as source:
            for entry in source.infolist():
                if not (destination / entry.filename).resolve().is_relative_to(destination.resolve()):
                    raise RuntimeError("Unsafe archive path: " + entry.filename)
            source.extractall(destination)
        print("Verified: " + asset["name"], flush=True)
    subprocess.run([str(BINARY), "version"], cwd=ROOT, check=True)
    if register:
        # Upstream rewrites the ZIP with its stable key; retain the original checksum-verified file.
        prepared_zip = RUNTIME / "extension-install.zip"
        original_zip = next(RUNTIME / a["name"] for a in LOCK["assets"] if a["extract_to"] == "extension")
        shutil.copyfile(original_zip, prepared_zip)
        subprocess.run([
            str(BINARY), "setup", "--zip", str(prepared_zip), "--browser", "chrome",
            "--no-open", "--path", str(BINARY),
        ], cwd=ROOT, check=True, timeout=180)
        # Use the keyed install ZIP, not the unkeyed original extension directory.
        ready = RUNTIME / "extension-ready"
        with zipfile.ZipFile(prepared_zip) as source:
            for entry in source.infolist():
                if not (ready / entry.filename).resolve().is_relative_to(ready.resolve()):
                    raise RuntimeError("Unsafe prepared archive path: " + entry.filename)
            source.extractall(ready)
        print("Load unpacked in Chrome: " + str(ready), flush=True)
    print("Browser extension approval and runtime validation are separate steps.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--register", action="store_true", help="Register the native host and prepare the keyed extension; does not install the browser extension.")
    install(parser.parse_args().register)
