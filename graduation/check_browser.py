"""Browser acceptance using a fresh in-memory desk and only fictional records."""

import json
from pathlib import Path
from threading import Event, Thread
from playwright.sync_api import sync_playwright
from .desk import Desk, make_server


def check_boundaries(page, desk, click):
    """Use isolated fictional content to exercise stale tabs and edited drafts."""
    page.select_option("#domain", "travel")
    page.click("#example")
    assert page.input_value("#domain") == "food"
    click("#inspect")
    card = click("#consent")["cards"][0]
    assert card["hint"] and not card["public"]
    click("#cards button.primary")
    click("[data-mode=public_screen]")
    other = page.context.new_page()
    try:
        other.goto(page.url)
        other.locator("#query:enabled").wait_for()
        other.click("[data-mode=private_solo]")
        other.wait_for_selector("#cards article")
        page.click("#example")
        with page.expect_response("**/api") as response:
            page.click("#query")
        page.locator("#query:enabled").wait_for()
        assert response.value.status == 409 and set(response.value.json()) == {"error"}
        assert "糖尿病" not in page.locator("body").inner_text()
        with page.expect_response("**/api") as response:
            page.reload()
        page.locator("#query:enabled").wait_for()
        assert response.value.status == 409 and not page.locator("#cards article").count()
        assert "糖尿病" not in page.locator("body").inner_text()
        click("[data-mode=public_screen]")
        page.click("#example")
        assert click("#query")["visible"] == [card["hint"]]
    finally:
        other.close()
    click("[data-mode=private_solo]")
    revoked = click("#cards button.primary")
    assert revoked["removed"] == 1 and revoked["cards"][0]["id"] == card["id"]
    page.click('button:has-text("编辑与范围")')
    page.fill("#text", "下午喝什么？")
    click("#query")
    assert not page.is_visible("#stopEdit")
    page.fill("#text", "我喜欢喝热水")
    click("#inspect")
    page.check("#public")
    page.check("#proactive")
    page.fill("#text", "我偏好常温水")
    click("#inspect")
    assert not page.is_checked("#public") and not page.is_checked("#proactive")
    saved = click("#consent")["cards"]
    assert len(saved) == 2 and saved[1]["id"] == card["id"]
    page.locator('button:has-text("编辑与范围")').first.click()
    page.fill("#text", "请保密")
    click("#observe")
    assert not page.is_visible("#stopEdit") and len(desk.turns) == 1
    page.click("#example")
    page.fill("#text", "我偏好常温水")
    assert click("#inspect")["decision"]["level"] != "S3" and not desk.turns
    click("#cancel")
    page.locator('button:has-text("编辑与范围")').first.click()
    page.fill("#text", "登录密码是TEST1234")
    assert click("#inspect")["decision"]["level"] == "S4"
    assert not page.is_visible("#stopEdit") and not page.input_value("#text")

    # Hold the private reply until the user has clicked the public-screen tab.
    started, release = Event(), Event()

    class SlowLocalModel:
        def __call__(self, turns):
            return "S0"

        def complete(self, *args, **kwargs):
            started.set()
            if not release.wait(timeout=8):
                raise TimeoutError("Switch request was not made")
            return "DELAYED_PRIVATE_REPLY"

    desk.model = SlowLocalModel()
    page.evaluate("""() => {
        window.lateReply = false;
        new MutationObserver(() => {
          if (document.body.textContent.includes('DELAYED_PRIVATE_REPLY')) window.lateReply=true;
        }).observe(document.body,{childList:true,subtree:true});
    }""")
    page.fill("#text", "现在喝什么？")
    try:
        page.click("#query")
        assert started.wait(timeout=4)
        page.click("[data-mode=public_screen]")
        assert not page.locator("#cards article").count()
    finally:
        release.set()
    page.locator("#query:enabled").wait_for()
    assert desk.context == "public_screen" and not page.evaluate("window.lateReply")
    assert "糖尿病" not in page.locator("body").inner_text()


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
            context = browser.new_context(viewport={"width": width, "height": 880})
            page = context.new_page()
            page.set_default_timeout(10000)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("dialog", lambda dialog: dialog.accept())
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            page.wait_for_selector("#cards .empty")

            def click(selector):
                with page.expect_response("**/api") as response:
                    page.locator(selector).click()
                assert response.value.ok
                page.locator("#query:enabled").wait_for()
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
            check_boundaries(page, d, click)
            assert not errors
            rows.append(
                dict(
                    width=width,
                    errors=errors,
                    deleted=r["removed"],
                    residual=r["residual"],
                    overflow=False,
                    stale_tab_blocked=True,
                    independent_draft=True,
                    late_reply_hidden=True,
                )
            )
            server.shutdown()
            server.server_close()
            d.close()
            context.close()
        browser.close()
    print(json.dumps(rows))
    (out / "browser.json").write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    run("build/desk-qa")
