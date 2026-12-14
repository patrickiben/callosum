"""Exercise the packaged HTML with synthetic maps in fresh Playwright contexts."""
import argparse
from itertools import combinations
import json
from math import isclose, sqrt
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "docs/Callosum.html"


def check_export(d):
    assert d["schema"] == "callosum-math/1"
    names = d["names"]
    assert len(names) == len(set(names)) == 21
    assert {n for n, group in zip(names, d["groups"], strict=True)
            if group == "shared"} == {"Cooking", "Hiking", "Photography"}
    assert len(set(map(tuple, d["arrows"]))) == len(d["arrows"]) == 27
    edges = {tuple(sorted(e)) for e in d["arrows"]}
    assert set(map(tuple, d["edges"])) == edges and len(d["edges"]) == 25
    neighbors = [set() for _ in names]
    for a, b in edges:
        neighbors[a].add(b)
        neighbors[b].add(a)
    pairs = d["pairs"]
    assert len(pairs) == 210
    assert {(i, j) for i, j, *_ in pairs} == set(combinations(range(len(names)), 2))
    squares = []
    for i, j, similarity, wording in pairs:
        left, right = neighbors[i], neighbors[j]
        common = len(left & right)
        expected = common / len(left | right) if left or right else 0
        assert expected == similarity and 0 <= wording <= 1
        squares.append((expected - wording) ** 2)
    assert isclose(d["rms"], sqrt(sum(squares) / len(squares)), rel_tol=1e-12)
    assert set(d["scenarios"]) == {"0.3", "0.6", "0.9"}
    for scenarios in d["scenarios"].values():
        assert len(scenarios) == 2
        for scenario in scenarios:
            assert len(scenario["net"]) == len(names)
            assert abs(sum(scenario["net"])) < 1e-10


def exercise(browser, output=None, hosted=False):
    context = browser.new_context(offline=not hosted, viewport={"width": 1360, "height": 900},
                                  reduced_motion="reduce", accept_downloads=True)
    page = context.new_page()
    page.set_default_timeout(30000)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("console", lambda msg: print(msg.text[:240]) if msg.type == "error" else None)
    base = "https://example.invalid/project/"
    if hosted:
        # Simulate a project subpath. No requests leave the test process.
        def serve(route):
            url = route.request.url
            if url in (base, base + "Callosum.html"):
                path = APP if url != base else ROOT / "docs/index.html"
                route.fulfill(path=path, content_type="text/html; charset=utf-8")
            else:
                errors.append(url)
                route.abort()
        context.route("**/*", serve)
    else:
        page.on("request", lambda r: errors.append(r.url) if r.url.startswith(("http:", "https:")) else None)

    def button(name):
        return page.locator(f'[data-act="{name}"]').first

    def shot(name):
        if output:
            page.screenshot(path=output / (name + ".png"), animations="disabled")

    try:
        page.goto(base if hosted else APP.as_uri())
        button("example").wait_for()
        assert page.locator("#demo").is_visible() == hosted
        button("example").click()
        button("math").wait_for()
        assert page.evaluate("[result.glue.length, result.scored.length, result.similar.candidates.length]") == [3, 29, 4]
        # Default nav stays focused: Research tab is hidden until enabled.
        assert page.locator('nav [data-go="research"]').count() == 0
        # Toggle directed arrows on the comparison graph.
        button("toggleArrows").click()
        assert button("toggleArrows").get_attribute("aria-pressed") == "true"
        button("toggleArrows").click()
        shot("compare")
        button("math").click()
        button("saveMath").wait_for()
        shot("explain")
        with page.expect_download() as saved:
            button("saveMath").click()
        data = json.loads(saved.value.path().read_bytes())
        check_export(data)
        assert data["strip_links"] is True and data["scope"]["kind"] == "full"
        # Toggle [[link]] inclusion and verify wording scores respond.
        page.locator("#stripLinksToggle").uncheck()
        page.wait_for_function("study && study.strip_links === false")
        page.locator("#stripLinksToggle").check()
        page.wait_for_function("study && study.strip_links === true")
        if output:
            saved.value.save_as(output / "calculations.json")
        print(browser.browser_type.name, browser.version, "demo" if hosted else "file",
              "210 pairs verified, RMS", data["rms"], flush=True)
        page.locator('[data-act="mathTab"][data-id="shape"]').click()
        page.locator('[data-act="level"][data-id="math"]').click()
        page.locator("dialog .reading p").filter(has_text="Pairwise RMS").wait_for()
        shot("loops")
        page.locator('[data-act="mathTab"][data-id="spread"]').click()
        page.locator(".spillviz svg line").first.wait_for()
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert page.locator("dialog").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        page.set_viewport_size({"width": 1360, "height": 900})
        # Apply spillover overlay directly onto the main comparison canvas, then clear it.
        button("applySpill").click()
        page.locator(".plothead .clearspill").wait_for()
        page.locator(".plothead .clearspill").click()
        # One-click 2-hop Subgraph Lens from a selected topic.
        page.locator('[data-act="detail"][data-id="0"]').click()
        button("mathFocus").click()
        page.wait_for_function("study?.scope?.kind === 'neighborhood'")
        assert page.evaluate("study.scope.included < study.scope.total && study.scope.included >= 2")
        button("mathWhole").click()
        page.wait_for_function("study?.scope?.kind === 'full'")
        page.keyboard.press("Escape")
        page.locator('[data-act="mode"][data-id="across"]').click()
        button("model").click()
        page.wait_for_function("result?.connect?.items?.length === 49")
        # Workspace backup + Research mode toggle inside On this device.
        button("privacy").click()
        with page.expect_download() as backup_dl:
            button("backupWorkspace").click()
        backup_path = backup_dl.value.path()
        backup_obj = json.loads(backup_path.read_text(encoding="utf-8"))
        assert backup_obj["format"] == "callosum-workspace/1" and len(backup_obj["sha256"]) == 64
        # Corrupt backup must be rejected cleanly without breaking the session.
        bad_path = backup_path.with_name("bad-backup.json")
        bad_obj = dict(backup_obj, sha256="0" * 64)
        bad_path.write_text(json.dumps(bad_obj), encoding="utf-8")
        page.locator("#restoreFile").set_input_files(str(bad_path))
        button("confirmRestore").click()
        page.locator("dialog .err").filter(has_text="incomplete or changed").wait_for()
        # Valid backup restores cleanly.
        page.locator("#restoreFile").set_input_files(str(backup_path))
        button("confirmRestore").click()
        page.locator("h1").filter(has_text="My maps").wait_for()
        button("privacy").click()
        page.locator("#researchToggle").check()
        page.keyboard.press("Escape")
        page.locator('nav [data-go="research"]').wait_for()
        page.locator('nav [data-go="research"]').click()
        button("newQ").click()
        page.locator("#project").fill("Example study")
        page.locator("#lead").fill("Which trails have more shade?")
        button("createQ").click()
        button("export").click()
        page.locator('[data-act=getExport][data-id="QUESTION_RECORD.md"]').wait_for()
        assert page.locator('[data-id="PROCESS_LEDGER.md"]').count() == 0
        with page.expect_download() as record:
            page.locator('[data-act=getExport][data-id="QUESTION_RECORD.md"]').click()
        assert "Example study" in record.value.path().read_text(encoding="utf-8")
        page.keyboard.press("Escape")
        page.reload()
        button("privacy").wait_for()
        assert page.evaluate("[state.brains.length,state.questions.length]") == ([0, 0] if hosted else [2, 1])
        assert not errors, errors
        print("Subgraph lens, spillover graph, arrows, backup/restore, Research toggle, link model, mobile and reload checks passed", flush=True)
    except Exception:
        print("Stopped at", page.url[:160], page.locator("body").inner_text()[:850], errors, flush=True)
        raise
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screens", type=Path)
    parser.add_argument("--browser", choices=["chromium", "firefox", "webkit"], default="chromium")
    args = parser.parse_args()
    if args.screens:
        args.screens.mkdir()
    with sync_playwright() as driver:
        browser = getattr(driver, args.browser).launch()
        try:
            exercise(browser, args.screens)
            if args.browser == "chromium":
                exercise(browser, hosted=True)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
