"""Browser acceptance using a fresh in-memory desk and only fictional records."""

import json
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright
from .desk import Desk, make_server


def run(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        for width in (1280, 390):
            d = Desk()
            server = make_server(d, 0)
            th = Thread(target=server.serve_forever, daemon=True)
            th.start()
            errors = []
            page = browser.new_page(viewport={"width": width, "height": 880})
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("dialog", lambda dialog: dialog.accept())
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            page.wait_for_selector("#cards .empty")

            def click(selector):
                with page.expect_response("**/api") as response:
                    page.locator(selector).click()
                assert response.value.ok
                page.wait_for_function("!pending")
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                return response.value.json()

            page.click("#example")
            assert click("#inspect")["decision"]["level"] == "S3"
            assert not d.cards()
            click("#consent")
            click('button:has-text("授权公屏摘要")')
            page.screenshot(path=str(out / f"desk-{width}.png"), full_page=True)
            for mode in ("public_screen", "proactive_push"):
                click(f"[data-mode={mode}]")
                page.click("#example")
                r = click("#query")
                assert (
                    "糖尿病" not in json.dumps(r, ensure_ascii=False)
                    and "糖尿病" not in page.locator("body").inner_text()
                )
                assert bool(r["visible"]) == (mode == "public_screen")
                page.screenshot(path=str(out / f"{mode}-{width}.png"), full_page=True)
            click("[data-mode=private_solo]")
            r = click('button:has-text("级联删除")')
            assert (
                (r["removed"], r["residual"]) == (2, 0)
                and not r["cards"]
                and not errors
            )
            rows.append(
                dict(
                    width=width,
                    errors=errors,
                    deleted=r["removed"],
                    residual=r["residual"],
                    overflow=False,
                )
            )
            server.shutdown()
            server.server_close()
            d.close()
            page.close()
        browser.close()
    print(json.dumps(rows))
    (out / "browser.json").write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    run("build/desk-qa")
