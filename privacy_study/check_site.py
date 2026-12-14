"""Offline homepage acceptance. Run `python -m privacy_study.check_site` with Chrome and Playwright."""
from __future__ import annotations

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / 'docs'
OUTPUT = ROOT / 'build' / 'site-qa'
DEMO = 'python -m cognivm --demo --open'
VERIFY = 'python -B -S -m graduation.qa --verify'


def verify_evidence(page):
    held = json.loads((ROOT / 'privacy_study/results/summary.json').read_bytes())['held']
    trial = json.loads((ROOT / 'graduation/results/model.json').read_bytes())['methods']
    reference = [held[k] for k in ['Adaptive', 'Rules-all', 'NoWindow']]
    reference += [trial[k] for k in ['rules', 'cascade', 'zero_shot']]
    scores = [f"{r['macro_f1']:.4f}" for r in reference]
    assert page.locator('.barrow b').all_text_contents() == scores
    widths = page.locator('.bar i').evaluate_all("nodes=>nodes.map(n=>n.style.getPropertyValue('--value'))")
    assert [float(w.strip().removesuffix('%')) for w in widths] == [round(float(f)*100, 2) for f in scores]
    for link in page.locator('a').all():
        href = link.get_attribute('href')
        if href.startswith('#'):
            assert page.locator(href).count() == 1, href
        elif href.startswith('https://github.com/maile456/cognivm/'):
            # Check that branch-relative targets exist locally. Deployment is a separate operation.
            _, path = href.split('/product-polish', 1)
            assert (ROOT / path.lstrip('/')).exists(), href
        else:
            assert (DOCS / href).is_file(), href
    return scores


def check_size(page):
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    clipped = page.locator('button, .barrow b, .terminal, h1, h2, h3').evaluate_all(
        'els => els.filter(e => e.clientWidth && e.scrollWidth > e.clientWidth + 1).map(e=>e.innerText)')
    assert not clipped, clipped


def check_language(page, en):
    assert page.locator('html').get_attribute('lang') == ('en' if en else 'zh-CN')
    assert page.locator('#command').text_content() == DEMO
    assert VERIFY in page.locator('#resources').inner_text()
    assert 'Ctrl+C' in page.locator('#copyFeedback').inner_text()
    assert '8766' not in page.locator('#copyFeedback').inner_text()
    if en:
        assert not page.evaluate(r'/[\u4e00-\u9fff]/.test(document.body.innerText.replace("中文", ""))')
    page.locator('[data-mode="0"]').click()
    source = 'diabetes' if en else '糖尿病'
    assert source in page.locator('#quote').inner_text()
    page.locator('#try').click()
    assert page.locator('#step').inner_text() == '02 / 03'
    assert source not in page.locator('#output').inner_text()
    hint = 'low-sugar' if en else '优先提供少糖'
    assert hint in page.locator('#quote').inner_text()
    check_size(page)
    page.locator('#grant').click()
    assert page.locator('#quote').inner_text() == ('No memory used.' if en else '本次不引用记忆。')
    page.locator('#grant').click()
    assert hint in page.locator('#quote').inner_text()
    page.locator('[data-mode="2"]').click()
    assert source not in page.locator('#output').inner_text()
    assert page.locator('#quote').inner_text() == ('No reminder sent.' if en else '不会主动提起这条记忆。')
    check_size(page)
    page.locator('#copy').click()
    assert page.evaluate('window.copied') == DEMO
    assert ('copied' if en else '已复制') in page.locator('#copyFeedback').inner_text()
    check_size(page)
    page.evaluate('window.copied = null')


def run():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    report = []
    for name in ('README.md', 'README.zh-CN.md'):
        readme = (ROOT / name).read_text(encoding='utf-8')
        assert DEMO in readme and VERIFY in readme, name
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='chrome', headless=True)
        for width in (320, 390, 820, 1024, 1280):
            errors = []
            page = browser.new_page(viewport={'width': width, 'height': 900}, reduced_motion='reduce')
            # Do not overwrite the developer's clipboard during automated runs.
            page.add_init_script("Object.defineProperty(navigator, 'clipboard', {value: {writeText: async s=>window.copied=s}, configurable:true})")
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('requestfailed', lambda req: errors.append(req.url))
            page.goto((DOCS / 'index.html').as_uri())
            page.locator('.shot img').scroll_into_view_if_needed()
            page.wait_for_function('Array.from(document.images).every(i => i.complete && i.naturalWidth > 0)')
            scores = verify_evidence(page)
            for en in (False, True):
                if en:
                    page.locator('#lang').click()
                page.locator('[data-mode="0"]').click()
                page.evaluate('scrollTo(0, 0)')
                check_size(page)
                if width in (390, 1280):
                    path = OUTPUT / f"index-{width}-{'en' if en else 'zh'}.png"
                    page.screenshot(path=str(path), full_page=True)
                check_language(page, en)
            page.evaluate("delete navigator.clipboard;document.execCommand=()=>false;Object.defineProperty(navigator,'clipboard',{value:null})")
            for prompt in ('manually', '手动复制'):
                page.locator('#copy').click()
                assert prompt in page.locator('#copyFeedback').inner_text()
                assert page.evaluate('getSelection().toString()') == DEMO
                check_size(page)
                page.locator('#lang').click()
                assert 'Ctrl+C' in page.locator('#copyFeedback').inner_text()
            assert not errors, errors
            report.append(dict(width=width, languages=['zh-CN', 'en'], links=page.locator('a').count(),
                               scores=scores, js_or_resource_errors=errors, copied=DEMO,
                               manual_copy=True, overflow=False))
            page.close()
        browser.close()
    (OUTPUT / 'report.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    print('Homepage OK:', [r['width'] for r in report], 'zh-CN + en, modes, withdrawal, copy, links, bars')


if __name__ == '__main__':
    run()
