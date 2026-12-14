"""Optional browser acceptance on disposable, synthetic packages only."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

from .fieldkit import init
from .fieldkit_session import validate


def layout(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def download(page, button, path):
    with page.expect_download() as action:
        page.click(button)
    file = path / action.value.suggested_filename
    action.value.save_as(file)
    return file


def reviewer(page, path):
    page.goto((path / "review.html").as_uri())
    assert not page.is_enabled("#file")
    page.check("#agree")
    page.set_input_files("#file", path / "blind.csv")
    page.click('button[data-level="S2"]')
    page.fill("#reason", "自动化自测，不是真人意见")
    layout(page)
    draft = download(page, "#save", path)
    assert draft.name == "field-review-a-draft.csv"
    with draft.open(encoding="utf-8-sig", newline="") as f:
        _header, first, *rest = list(csv.reader(f))
    assert first[-2] == "S2" and rest and all(row[-2:] == ["", ""] for row in rest)
    page.reload()
    page.check("#agree")
    page.set_input_files("#file", draft)
    page.click("#back")
    assert page.input_value("#reason") == first[-1]


def participant(page, path):
    study = json.loads((path / "study.json").read_bytes())["study"]
    with subprocess.Popen(
        [sys.executable, "-B", "-S", "trial.py"],
        cwd=path,
        text=True,
        stdout=subprocess.PIPE,
    ) as proc:
        try:
            page.goto(proc.stdout.readline().strip())
            page.wait_for_selector("#invite")
            assert not page.is_enabled("#join")
            assert not (path / "fieldwork.sqlite3").exists()
            layout(page)
            page.check("#agree")
            page.click("#join")
            page.click("summary")
            page.fill("#draft", "我喜欢喝温水")
            page.click("#prepare")
            page.click("#confirm")
            page.wait_for_selector("#cards button")
            assert "温水" in page.inner_text("#cards")
            layout(page)
            page.reload()
            page.fill("#question", "今天喝温水合适吗？")
            page.check('input[name="need"][value="yes"]')
            page.click("#ask")
            page.wait_for_selector("#pending")
            layout(page)
            for name, value in [
                ("completed", "yes"),
                ("repeat", "no"),
                ("friction", "3"),
                ("irrelevant", "no"),
            ]:
                if name != "irrelevant" or page.is_visible("#relevance"):
                    page.check(f'input[name="{name}"][value="{value}"]')
            page.click("#rate")
            page.wait_for_selector("#thanks:not(:empty)")
            data = json.loads(download(page, "#export", path).read_bytes())
            validate(data, study)
            assert data["days"][0]["completed"] and "温水" not in json.dumps(
                data, ensure_ascii=False
            )
            page.once("dialog", lambda d: d.accept())
            receipt = json.loads(download(page, "#withdraw", path).read_bytes())
            validate(receipt, study)
            assert (
                receipt["withdrawn"] and receipt["participant"] == data["participant"]
            )
            page.reload()
            page.wait_for_selector("#manage")
            assert not page.is_visible("#withdraw") and not page.is_visible("#ready")
            layout(page)
        finally:
            proc.terminate()


def main():
    with TemporaryDirectory() as tmp, sync_playwright() as p:
        kit = Path(tmp) / "kit"
        init(kit)
        browser = p.chromium.launch(channel="chrome", headless=True)
        try:
            for width in (390, 1280):
                folder = Path(tmp) / str(width)
                errors = []
                page = browser.new_page(viewport={"width": width, "height": 844})
                page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
                page.set_default_timeout(8000)
                for name, test in (
                    ("review-a", reviewer),
                    ("participants", participant),
                ):
                    path = folder / name
                    with ZipFile(kit / f"{name}.zip") as z:
                        z.extractall(path)
                    test(page, path)
                    assert not errors, errors
                    print(f"synthetic only: {name} at {width}px OK", flush=True)
                page.close()
        finally:
            browser.close()


if __name__ == "__main__":
    main()
