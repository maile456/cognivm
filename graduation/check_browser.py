"""Browser acceptance using a fresh in-memory desk and only fictional records."""

import json
from pathlib import Path
from threading import Event, Thread

from playwright.sync_api import sync_playwright

from .desk import Desk, make_server


def check_semantic(page, click):
    """Use an actual local encoder, not a stubbed HTTP response."""
    page.select_option("#domain", "travel")
    # A positive smoke example; the full trial retains near-topic errors.
    page.fill("#text", "我每天晨泳的地点")
    state = click("#inspect")
    assert state["semantic_enabled"] and state["cards"] is None
    assert not page.is_visible("#semantic")
    page.check("#remember")
    assert not page.is_checked("#semantic")
    page.check("#semantic")
    page.uncheck("#remember")
    assert not page.is_checked("#semantic") and not page.is_visible("#semantic")
    page.check("#remember")
    page.check("#semantic")
    [rule] = click("#correct")["boundaries"]
    assert rule["semantic"] and "含语义" in page.inner_text("#boundaries")
    public = click("[data-mode=public_screen]")
    assert public["cards"] == [] and not public["boundaries"]
    assert "cards_revision" not in public and "semantic_enabled" not in public
    click("[data-mode=private_solo]")
    page.fill("#text", "我一早去哪里游泳")
    decision = click("#inspect")["decision"]
    assert decision["level"] == "S3" and "semantic" in decision["stage"]
    assert not page.is_visible("#semantic")
    assert not click('button:has-text("撤销纠偏")')["boundaries"]
    page.fill("#text", "我一早去哪里游泳")
    result = click("#inspect")["decision"]
    assert result["level"] < "S3" and "semantic" not in result["stage"]
    click("[data-mode=private_solo]")
    page.select_option("#domain", "food")


def check_decisions(page, click):
    """Use visible controls, not direct dispatch, for new consent paths."""
    page.fill("#text", "饮料甜度我选少")
    click("#observe")
    page.fill("#text", "糖。")
    click("#inspect")
    assert click("#combine")["cards"] is None
    assert page.input_value("#text") == "饮料甜度我选少糖。"
    card = click("#consent")["cards"][0]
    assert card["hint"]
    click('button:has-text("授权公屏摘要")')
    assert click("#browse")["suggestions"] == [card["hint"]]
    assert click('button:has-text("授权只读 Agent")')["cards"][0]["agent_granted"]
    click('button:has-text("撤销 Agent")')
    page.fill("#text", "这次饮料全糖")
    click("#inspect")
    page.check("#temporary")
    temp, base = click("#consent")["cards"]
    assert temp["temporary"] and base["inactive"]
    click('#cards article:first-child button:has-text("级联删除")')
    assert click("#browse")["suggestions"] == [card["hint"]]
    click('button:has-text("级联删除")')
    page.fill("#text", "我周末去上的陶艺课")
    click("#inspect")
    page.check("#remember")
    [rule] = click("#correct")["boundaries"]
    assert rule["id"][:8] in page.inner_text("#boundaries")
    click("[data-mode=public_screen]")
    assert not page.text_content("#boundaries")
    click("[data-mode=private_solo]")
    assert not click('button:has-text("撤销纠偏")')["boundaries"]


def check_library(page, desk, click):
    """Filter a mixed library on-device without triggering a recall or a write."""
    page.click("#query")
    assert "请输入" in page.inner_text("#notice")
    assert page.evaluate("document.activeElement.id") == "text"
    page.fill("#text", "我喜欢少糖饮料")
    with page.expect_response("**/api") as response:
        page.press("#text", "Control+Enter")
    assert response.value.json()["decision"]["level"] == "S1"
    page.locator("#consent:enabled").wait_for()
    assert not desk.cards()
    page.check("#public")
    click("#consent")
    assert "优先显示原文" in page.inner_text("#cards")
    assert not page.locator("#cards button.primary").count()

    # Fixture setup outside the browser keeps the test fast and deterministic.
    for i in range(12):
        item = desk.dispatch(
            {"op": "inspect", "text": f"演示路线 Route-{i}", "domain": "travel"}
        )
        desk.dispatch({"op": "consent", "nonce": item["nonce"]})
    page.reload()
    page.wait_for_selector("#cards article")
    assert page.locator("#cards article").count() == 12
    requests = []

    def record(request):
        requests.append(request.url)

    page.on("request", record)
    try:
        page.click("#more")
        assert page.locator("#cards article").count() == 13
        assert not page.is_visible("#more")
        page.fill("#search", "route-11")
        assert "Route-11" in page.inner_text("#cards")
        assert page.inner_text("#count") == "1 / 13 条"
        page.select_option("#filterDomain", "food")
        assert page.inner_text("#count") == "0 / 13 条"
        assert page.is_visible("#cards .empty")
        page.fill("#search", "无糖")  # Only the proposed summary contains 无糖.
        page.select_option("#filterScope", "public")
        assert page.inner_text("#count") == "1 / 13 条"
        page.select_option("#filterScope", "granted")
        assert page.inner_text("#count") == "0 / 13 条"
        page.click("#resetFilters")
        assert page.inner_text("#count") == "13 条"
        page.fill("#search", "Route-11")
        page.select_option("#filterDomain", "travel")
        page.select_option("#filterScope", "private")
        assert page.inner_text("#count") == "1 / 13 条"
        assert not requests
    finally:
        page.remove_listener("request", record)
    click("[data-mode=public_screen]")
    assert not page.locator("#cards article").count()
    for selector in ("#search", "#filterDomain", "#filterScope"):
        assert not page.is_visible(selector) and not page.input_value(selector)
    assert not page.inner_text("#count")
    click("[data-mode=private_solo]")
    assert page.inner_text("#count") == "13 条"
    for card in desk.cards():
        desk.remove(card["id"])
    # Another window already deleted the record. Do not leave stale copies
    # on display after the user attempts to manage it.
    with page.expect_response("**/api") as failed:
        page.locator('#cards button:has-text("级联删除")').first.click()
    page.locator("#query:enabled").wait_for()
    assert failed.value.status == 400 and failed.value.json()["stale_card"]
    assert not page.locator("#cards article").count()
    assert not page.input_value("#search") and not page.input_value("#text")
    page.reload()
    page.wait_for_selector("#cards .empty")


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
        assert (
            response.value.status == 409 and not page.locator("#cards article").count()
        )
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


def run(out, *, encoder=None):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        for width in (1280, 390):
            d = Desk(semantic=encoder)
            server = make_server(d, 0)
            th = Thread(target=server.serve_forever, daemon=True)
            th.start()
            errors = []
            context = browser.new_context(viewport={"width": width, "height": 880})
            page = context.new_page()
            page.set_default_timeout(10000)
            page.on("pageerror", lambda e, dest=errors: dest.append(str(e)))
            page.on("dialog", lambda dialog: dialog.accept())
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            page.wait_for_selector("#cards .empty")
            assert page.inner_text("#storage") == "临时库"

            def click(selector, page=page):
                with page.expect_response("**/api") as response:
                    page.locator(selector).click()
                assert response.value.ok
                page.locator("#query:enabled").wait_for()
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                return response.value.json()

            if encoder is not None:
                check_semantic(page, click)
            check_decisions(page, click)
            check_library(page, d, click)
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
                if mode == "public_screen":
                    hint = r["visible"]
                    page.fill("#text", "还是老样子吧")
                    assert not click("#query")["visible"]
                    page.fill("#text", "还是老样子吧")
                    page.select_option("#publicTask", "less_sugar")
                    assert click("#query")["visible"] == hint
                    assert page.input_value("#publicTask") == "auto"
                    page.click("#example")
                    page.select_option("#publicTask", "off")
                    assert not click("#query")["visible"]
                    page.click("#example")
                    assert click("#query")["visible"] == hint
                else:
                    assert not page.is_visible("#taskChoice")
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
                {
                    "width": width,
                    "errors": errors,
                    "deleted": r["removed"],
                    "residual": r["residual"],
                    "overflow": False,
                    "stale_tab_blocked": True,
                    "independent_draft": True,
                    "late_reply_hidden": True,
                    "local_filters": True,
                    "private_search_cleared": True,
                    "keyboard_preview": True,
                    "decisions": True,
                    "one_turn_task": True,
                    "stale_card_hidden": True,
                    "semantic_opt_in": encoder is not None,
                }
            )
            server.shutdown()
            server.server_close()
            d.close()
            context.close()
        browser.close()
    print(json.dumps(rows))
    (out / "browser.json").write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--semantic-model", type=Path)
    parser.add_argument("--out", default="build/desk-qa")
    args = parser.parse_args()
    encoder = None
    if args.semantic_model:
        from cognivm.semantic import LocalEncoder

        encoder = LocalEncoder(args.semantic_model)
    run(args.out, encoder=encoder)
