"""Run a real, disposable gateway and browser against synthetic disclosure markers.

Requires Go, Python Playwright and a Chromium browser. No production WAL,
external model or running gateway is used.
"""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.error import URLError, HTTPError
from urllib.request import Request, urlopen

from playwright.sync_api import sync_playwright


def available_browser():
    for path in (
        os.environ.get("CHROMIUM_PATH"),
        shutil.which("chromium"),
        shutil.which("google-chrome"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    ):
        if path and Path(path).is_file():
            return path
    return None  # Playwright's own installed browser


def check(origin):
    root = origin + "/v1/tenants/demo-user"
    private_markers = ["BLUEFIN429", "PRIVATE_LINE", "2028-06-07", "PENDING427"]

    def api(path, obj=None, view=None):
        headers = {"Content-Type": "application/json"}
        if view:
            headers["X-CogniVM-Exposure"] = view
        data = json.dumps(obj).encode() if obj is not None else None
        with urlopen(Request(root + path, data, headers), timeout=5) as res:
            return res.read().decode()

    for content in ("示例项目 OPEN924", "示例项目 面试安排 BLUEFIN429\nPRIVATE_LINE 2028-06-07", "重度焦虑 PENDING427"):
        api("/ingest", {"content": content, "hard_constraint": True})
    admin = api("/snapshot")
    assert all(marker in admin for marker in private_markers)
    for view in ("public_screen", "proactive_push"):
        for payload in (api("/snapshot", view=view), api("/recall", {"query": "示例项目 日期", "exposure_context": "private_solo"}, view)):
            assert "OPEN924" in payload
            assert not any(marker in payload for marker in private_markers)
        try:
            api("/ingest", {"content": "invalid write"}, view)
        except HTTPError as err:
            assert err.code == 403
        else:
            raise AssertionError("shared view could write")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, executable_path=available_browser())
        for width in (1280, 390):
            page = browser.new_page(viewport={"width": width, "height": 900})
            page.set_default_timeout(8000)
            errors = []
            page.on("pageerror", lambda err: errors.append(str(err)))
            if width == 1280:
                page.goto(origin)
                page.locator('[data-mode="public_screen"]').click()
            else:
                page.goto(origin + "/?view=public_screen")
            for view in ("public_screen", "proactive_push"):
                if view == "proactive_push":
                    page.locator('[data-view="proactive_push"]').click()
                page.wait_for_url(origin + "/?view=" + view)
                page.locator("#items").get_by_text("OPEN924").wait_for()
                page.locator('[name="query"]').fill("示例项目 日期")
                page.locator('button[type="submit"]').click()
                page.wait_for_function('document.getElementById("answer").textContent.includes("OPEN924")')
                assert not any(marker in page.content() for marker in private_markers)
                overflow = page.evaluate("document.documentElement.scrollWidth - innerWidth")
                assert overflow <= 0, overflow
                assert not errors, errors
                print(f"PASS view={view} width={width} overflow={overflow} private_markers=0 js_errors=0")
            page.close()
        browser.close()


def main():
    with TemporaryDirectory() as tmp:
        exe = Path(tmp) / ("gateway.exe" if os.name == "nt" else "gateway")
        subprocess.run(["go", "build", "-o", str(exe), "./cmd/cognivm-gateway"],
                       cwd=Path(__file__).resolve().parent, check=True)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            addr = f"127.0.0.1:{sock.getsockname()[1]}"
        env = {k: v for k, v in os.environ.items() if k not in {"OPENAI_API_KEY", "OPENAI_BASE_URL"}}
        proc = subprocess.Popen([str(exe), "-offline-audit", "-no-persist", "-addr", addr,
                                 "-local", "http://127.0.0.1:1/v1", "-vault", str(Path(tmp) / "vault")],
                                cwd=tmp, env=env, stderr=subprocess.DEVNULL)
        try:
            origin = "http://" + addr
            for _ in range(50):
                if proc.poll() is not None:
                    raise RuntimeError(f"gateway exited {proc.returncode}")
                try:
                    with urlopen(origin + "/healthz", timeout=1):
                        break
                except URLError:
                    time.sleep(0.1)
            else:
                raise TimeoutError("gateway did not become healthy")
            check(origin)
        finally:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == "__main__":
    main()
