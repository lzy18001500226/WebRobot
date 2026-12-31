"""Check the actual extension connection and exercise an owned local page."""

import argparse
import base64
import ctypes
from ctypes import wintypes
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import threading
import time
import uuid

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.browser.install import BINARY, HERE, ROOT
from scripts.browser.obu import call_json as cli


def desktop_state(browser="chrome"):
    """Read-only observations; no native input, activation, resizing, or screenshots."""
    if os.name != "nt":
        return {"available": False}
    user = ctypes.windll.user32
    kernel = ctypes.windll.kernel32
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    for name in ("IsWindowVisible", "IsIconic", "IsZoomed"):
        getattr(user, name).argtypes = [wintypes.HWND]
        getattr(user, name).restype = wintypes.BOOL
    user.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user.GetAncestor.restype = wintypes.HWND
    user.WindowFromPoint.argtypes = [wintypes.POINT]
    user.WindowFromPoint.restype = wintypes.HWND
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                                wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    point = wintypes.POINT()
    if not user.GetCursorPos(ctypes.byref(point)):
        raise ctypes.WinError()
    windows = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    @callback_type
    def visit(hwnd, _):
        if not user.IsWindowVisible(hwnd):
            return True
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        process = kernel.OpenProcess(0x1000, False, pid.value)
        if not process:
            return True
        try:
            size = wintypes.DWORD(32768)
            name = ctypes.create_unicode_buffer(size.value)
            if not kernel.QueryFullProcessImageNameW(process, 0, name, ctypes.byref(size)):
                return True
            if Path(name.value).name.lower() != ("msedge.exe" if browser == "edge" else "chrome.exe"):
                return True
        finally:
            kernel.CloseHandle(process)
        class_name = ctypes.create_unicode_buffer(256)
        user.GetClassNameW(hwnd, class_name, 256)
        if class_name.value != "Chrome_WidgetWin_1":
            return True
        rect = wintypes.RECT()
        user.GetClientRect(hwnd, ctypes.byref(rect))
        origin = wintypes.POINT(0, 0)
        user.ClientToScreen(hwnd, ctypes.byref(origin))
        roots = []
        if rect.right > 100 and rect.bottom > 100 and not user.IsIconic(hwnd):
            for fx, fy in [(0.2, 0.2), (0.8, 0.2), (0.5, 0.5), (0.2, 0.8), (0.8, 0.8)]:
                p = wintypes.POINT(origin.x + int(rect.right * fx), origin.y + int(rect.bottom * fy))
                top = user.WindowFromPoint(p)
                roots.append(int(user.GetAncestor(top, 2) or 0))
        windows.append({
            "hwnd": int(hwnd), "minimized": bool(user.IsIconic(hwnd)),
            "maximized": bool(user.IsZoomed(hwnd)),
            "client_size": [rect.right, rect.bottom],
            # This checks five hit-test points, not every pixel or compositor state.
            "five_points_covered": bool(roots) and all(root and root != int(hwnd) for root in roots),
        })
        return True

    user.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    if not user.EnumWindows(visit, 0):
        raise ctypes.WinError()
    return {"available": True, "cursor": [point.x, point.y],
            "foreground_hwnd": int(user.GetForegroundWindow() or 0), "browser_windows": windows}


def same_desktop(before, after):
    return (before.get("available") is True and after.get("available") is True
            and before["cursor"] == after["cursor"]
            and before["foreground_hwnd"] == after["foreground_hwnd"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", default="chrome")
    parser.add_argument("--profile")
    parser.add_argument("--smoke", action="store_true", help="Create a local fixture tab, capture it, click its counter, then close only that tab.")
    args = parser.parse_args()
    report = {"time": datetime.now().astimezone().isoformat(), "version": "1.1.0", "browser": args.browser, "status": "started"}
    report_dir = ROOT / "runtime" / "browser-use-validation" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    report_dir.mkdir(parents=True, exist_ok=False)
    failure = None
    selectors = ["--browser", args.browser]
    if args.profile:
        selectors += ["--profile", args.profile]
    session = "webrobot-validation-" + uuid.uuid4().hex[:10]
    common = [*selectors, "--session-id", session, "--timeout", "12s"]
    report["session_id"] = session
    claimed = False
    server = None
    try:
        if args.browser == "edge":
            from scripts.browser.edge_connection import EdgeNotConnected, edge_selector
            if args.profile:
                raise RuntimeError("Edge currently supports one connected profile; --profile is not supported.")
            try:
                selectors, receipt = edge_selector()
            except EdgeNotConnected as exc:
                report.update(status="extension_not_connected", connected_target_count=0)
                print(str(exc))
                return 2
            common = [*selectors, "--session-id", session, "--timeout", "12s"]
            report.update(receipt, connected_target_count=1)
        else:
            profiles = cli("profiles", "--connected", "--json")
            connected = [profile for profile in profiles if profile.get("connected") is True]
            report["connected_target_count"] = len(connected)
            matching = [profile for profile in connected if args.browser.lower() in (
                profile.get("browser", "").lower(), profile.get("browserName", "").lower(),
                profile.get("browserInstance", "").lower())]
            if args.profile:
                matching = [profile for profile in matching if args.profile.lower() in (
                    profile.get("directory", "").lower(), profile.get("displayName", "").lower())]
            if not matching:
                report["status"] = "extension_not_connected"
                print("No extension is connected for the selected browser/profile. Complete the manual installation or open that profile.")
                return 2
            if len(matching) > 1:
                raise RuntimeError("Multiple connected targets. Select --browser and --profile explicitly.")
            if not args.profile:
                if not matching[0].get("directory"):
                    raise RuntimeError("Connected profile has no directory selector; cannot safely pin it.")
                common += ["--profile", matching[0]["directory"]]
            report["profile_directory"] = matching[0]["directory"]
        report["ping"] = cli("ping", *common)
        report["status"] = "connected"
        if not args.smoke:
            return 0

        fixture = (HERE / "fixtures" / "fixture.html").read_bytes()
        unexpected = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/fixture":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(fixture)))
                    self.end_headers()
                    self.wfile.write(fixture)
                else:
                    if self.path != "/favicon.ico":
                        unexpected.append(self.path)
                    self.send_response(404)
                    self.end_headers()

            def log_message(self, *_):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = "http://127.0.0.1:" + str(server.server_port) + "/fixture"
        cli("call", *common, "--method", "nameSession", "--params", json.dumps({"name": "WebRobot validation - OBU"}))
        existing = cli("user-tabs", *common)
        if any(tab.get("url") == url for tab in existing):
            raise RuntimeError("Unexpected existing fixture tab; refusing a duplicate.")
        before_open = desktop_state(args.browser)
        claimed = True
        tab = cli("open-tab", *common, "--url", url)
        tab_id = tab["tab"]["id"]
        after_open = desktop_state(args.browser)
        report["open_desktop_unchanged"] = same_desktop(before_open, after_open)
        report["stage"] = "attach_fixture"
        cli("call", *common, "--method", "attach", "--params", json.dumps({"tabId": tab_id}))

        def cdp(method, params=None):
            report["stage"] = "cdp:" + method
            step = {"method": method}
            report.setdefault("cdp_steps", []).append(step)
            started = time.monotonic()
            try:
                result = cli("cdp", *common, "--tab-id", str(tab_id), "--method", method,
                             "--params", json.dumps(params or {}))
                step["status"] = "passed"
                return result
            except Exception:
                step["status"] = "failed"
                raise
            finally:
                step["seconds"] = round(time.monotonic() - started, 3)

        def evaluate(expression):
            result = cdp("Runtime.evaluate", {"expression": expression, "returnByValue": True, "timeout": 3000})
            if result.get("exceptionDetails"):
                raise RuntimeError("Fixture evaluation failed: " + json.dumps(result["exceptionDetails"]))
            return result["result"].get("value")

        for _ in range(12):
            tree = cdp("Page.getFrameTree")
            if tree["frameTree"]["frame"]["url"] == url:
                break
            time.sleep(0.25)
        else:
            raise RuntimeError("Fixture frame did not reach the expected URL.")

        before_capture = desktop_state(args.browser)
        report["capture_desktop"] = before_capture
        windows = before_capture.get("browser_windows", [])
        report["non_maximized_capture_observed"] = (
            len(windows) == 1 and not windows[0]["maximized"] and not windows[0]["minimized"])
        report["covered_at_five_hit_test_points"] = len(windows) == 1 and windows[0]["five_points_covered"]
        capture = cdp("Page.captureScreenshot", {"format": "png", "fromSurface": True})
        png = base64.b64decode(capture["data"], validate=True)
        if not png.startswith(b"\x89PNG\r\n\x1a\n"):
            raise RuntimeError("Browser returned a non-PNG capture.")
        (report_dir / "before.png").write_bytes(png)
        report["screenshot_before"] = "captured"
        after_capture = desktop_state(args.browser)
        report["capture_desktop_unchanged"] = same_desktop(before_capture, after_capture)
        report["screenshot_bytes"] = len(png)
        button = evaluate("""(() => {
            const e=document.querySelector('#increment'), r=e.getBoundingClientRect();
            const x=r.x+r.width/2, y=r.y+r.height/2;
            return {x,y,visible:r.width>0 && r.height>0 && getComputedStyle(e).visibility==='visible'
                && document.elementFromPoint(x,y)===e, count:document.querySelector('#count').textContent};
        })()""")
        if not button["visible"] or button["count"] != "0":
            raise RuntimeError("Counter button is not visibly hit-testable or not at its initial value.")
        before_click = desktop_state(args.browser)
        for event, buttons in [("mousePressed", 1), ("mouseReleased", 0)]:
            cdp("Input.dispatchMouseEvent", {"type": event, "x": button["x"], "y": button["y"],
                                            "button": "left", "buttons": buttons, "clickCount": 1})
        after_click = desktop_state(args.browser)
        report["click_desktop_unchanged"] = same_desktop(before_click, after_click)
        report["counter_after_click"] = evaluate("document.querySelector('#count').textContent")
        report["unexpected_fixture_requests"] = unexpected
        if report["counter_after_click"] != "1" or unexpected:
            raise RuntimeError("Fixture click did not have the expected isolated effect.")
        capture = cdp("Page.captureScreenshot", {"format": "png", "fromSurface": True})
        (report_dir / "after.png").write_bytes(base64.b64decode(capture["data"], validate=True))
        report["screenshot_after"] = "captured"
        report["real_site_login_reuse"] = "not_tested"
        report["status"] = "local_fixture_passed"
        report["stage"] = "finished"
        return 0
    except Exception as exc:
        failure = type(exc).__name__ + ": " + str(exc)
        report["status"] = "failed"
        report["error"] = failure
        return 1
    finally:
        if claimed:
            try:
                cli("finalize-tabs", *common, "--keep", "[]")
                report["fixture_tab_cleanup"] = "passed"
            except Exception as exc:
                report["fixture_tab_cleanup"] = "failed: " + str(exc)
                report["status"] = "failed"
        if server:
            server.shutdown()
            server.server_close()
        destination = report_dir / "report.json"
        destination.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        print("Report: " + str(destination))
        if report["status"] == "failed" and not failure:
            raise RuntimeError("Fixture cleanup failed; inspect the report.")


if __name__ == "__main__":
    raise SystemExit(main())
