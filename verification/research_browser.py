"""End-to-end Playwright verification for standalone Callosum · Research across Chromium, Firefox, and WebKit."""
import argparse
from itertools import combinations
import json
from math import isclose, sqrt
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "docs/research/Callosum-Research.html"


def require(cond, msg):
    if not cond:
        raise RuntimeError(f"RESEARCH BROWSER CHECK FAILED: {msg}")


def check_research_export(d):
    require(d.get("schema") == "callosum-research-math/1", f"Unexpected schema: {d.get('schema')}")
    names = d["names"]
    require(len(names) == len(set(names)) == 26, f"Expected 26 joined benchmark topics, got {len(names)}")
    shared = {n for n, group in zip(names, d["groups"], strict=True) if group == "shared"}
    require(
        shared == {"Articulation cuts", "Held-out link validation", "Null configuration models"},
        f"Unexpected shared anchors: {shared}",
    )
    pairs = d["pairs"]
    require(len(pairs) == 325, f"Expected C(26,2)=325 pairs, got {len(pairs)}")
    require(
        {(i, j) for i, j, *_ in pairs} == set(combinations(range(len(names)), 2)),
        "Pair index coverage mismatch",
    )
    edges = {tuple(sorted(e)) for e in d["edges"]}
    neighbors = [set() for _ in names]
    for a, b in edges:
        neighbors[a].add(b)
        neighbors[b].add(a)
    squares = []
    for i, j, similarity, wording in pairs:
        left, right = neighbors[i], neighbors[j]
        common = len(left & right)
        expected = common / len(left | right) if left or right else 0.0
        require(isclose(expected, similarity, abs_tol=1e-12) and 0.0 <= wording <= 1.0, f"Bad pair ({i},{j})")
        squares.append((expected - wording) ** 2)
    require(isclose(d["rms"], sqrt(sum(squares) / len(squares)), rel_tol=1e-12), "RMS mismatch")
    expected_alphas = {f"{k / 10:.1f}" for k in range(1, 10)}
    require(set(d["scenarios"]) == expected_alphas, f"Expected 9-pt alpha sweep, got {set(d['scenarios'])}")
    for sc_pair in d["scenarios"].values():
        require(len(sc_pair) == 2, "Expected forward and reversed spillover scenarios")
        for sc in sc_pair:
            require(len(sc["net"]) == len(names) and abs(sum(sc["net"])) < 1e-9, "Spillover net conservation failed")


def exercise(browser, output=None, hosted=False):
    context = browser.new_context(
        offline=not hosted,
        viewport={"width": 1440, "height": 920},
        reduced_motion="reduce",
        accept_downloads=True,
    )
    page = context.new_page()
    page.set_default_timeout(40000)
    errors = []
    page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
    page.on("console", lambda msg: errors.append(f"console.error: {msg.text}") if msg.type == "error" else None)

    base = "https://example.invalid/callosum/research/"
    if hosted:
        def serve(route):
            url = route.request.url
            if url in (base, base + "Callosum-Research.html"):
                path = APP if url != base else ROOT / "docs/research/index.html"
                route.fulfill(path=path, content_type="text/html; charset=utf-8")
            else:
                errors.append(f"unexpected request: {url}")
                route.abort()

        context.route("**/*", serve)
    else:
        page.on(
            "request",
            lambda r: errors.append(f"outbound request: {r.url}") if r.url.startswith(("http:", "https:")) else None,
        )

    def button(name):
        return page.locator(f'[data-act="{name}"]').first

    def shot(name):
        if output:
            page.screenshot(path=output / f"{name}.png", animations="disabled")

    try:
        page.goto(base if hosted else APP.as_uri())
        button("researchExample").wait_for()
        require(page.locator("#demo").is_visible() == hosted, "Hosted demo banner visibility mismatch")
        require(page.evaluate("document.body.classList.contains('dark')"), "True obsidian dark mode should default ON")
        shot("01_welcome")

        # 1. Load 2-vault research benchmark & verify pushout + home reset + deduped bridges + drawer + palettes
        button("researchExample").click()
        button("math").wait_for()
        counts = page.evaluate("[result.a.notes, result.b.notes, result.glue.length, result.scored.length, entries('pairs').length]")
        require(counts == [14, 15, 3, 44, 43], f"Unexpected benchmark counts: {counts}")
        require(button("toggleArrows").get_attribute("aria-pressed") == "true", "Directed arrows should default ON")
        shot("02_pushout_okabe")

        # Regression check: clicking top-left Home brand button must ALWAYS return to Home (never stay stuck on compare)
        button("goHome").click()
        button("run").wait_for()
        require(page.evaluate("result === null"), "Home button did not clear active comparison")
        button("run").click()
        button("math").wait_for()

        # Collapsible glass inspector drawer check (full-bleed graph mode)
        page.locator('.inspector [data-act="toggleDrawer"]').click()
        require(page.evaluate("document.querySelector('#main').classList.contains('drawer-collapsed')"), "Drawer did not collapse")
        shot("02b_fullbleed_collapsed")
        page.locator('.drawer-reopen').click()
        require(page.evaluate("!document.querySelector('#main').classList.contains('drawer-collapsed')"), "Drawer did not reopen")

        # Light-paper mode toggle & mobile spatial layout overflow check
        button("theme").click()
        require(page.evaluate("!document.body.classList.contains('dark')"), "Light mode toggle failed")
        shot("02c_light_compare")
        button("theme").click()
        require(page.evaluate("document.body.classList.contains('dark')"), "Return to dark obsidian mode failed")
        page.set_viewport_size({"width": 390, "height": 844})
        require(page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), "Mobile spatial compare overflow")
        require(page.locator(".inspector").is_visible() and page.locator(".stage-dock-wrap").is_visible(), "Mobile dock or inspector clipped")
        shot("02d_mobile_compare")
        page.set_viewport_size({"width": 1440, "height": 920})

        # Verify colorblind palettes & redundant geometric encodings
        button("openPalette").click()
        page.locator('[data-act="setPalette"][data-id="ibm"]').wait_for()
        page.locator('[data-act="setPalette"][data-id="ibm"]').click()
        require(page.evaluate("document.body.dataset.palette") == "ibm", "IBM palette not applied")
        page.locator('[data-act="setPalette"][data-id="mono"]').click()
        require(page.evaluate("document.body.dataset.palette") == "mono", "Mono palette not applied")
        shot("03_palette_modal_mono")
        page.locator('[data-act="setPalette"][data-id="okabe"]').click()
        page.keyboard.press("Escape")
        button("toggleQuietEdges").click()
        require(button("toggleQuietEdges").get_attribute("aria-pressed") == "true", "Quiet edges toggle failed")
        button("toggleQuietEdges").click()

        # 2. Rule B within-vault distance >= 3 null calibration + trace export
        page.locator('[data-act="mode"][data-id="ruleb"]').click()
        button("runRuleB").wait_for()
        button("runRuleB").click()
        button("exportRuleBTrace").wait_for()
        rb_info = page.evaluate("[ruleBData.null_distribution.far_pairs_total > 20, ruleBData.cutoff > 0]")
        require(rb_info == [True, True], f"Rule B calibration invalid: {rb_info}")
        shot("04_rule_b_calibration")
        with page.expect_download() as rb_trace_dl:
            button("exportRuleBTrace").click()
        trace_file = rb_trace_dl.value.path()
        trace_json = json.loads(trace_file.read_text(encoding="utf-8"))
        require(trace_json["schema"] == "callosum-trace/1" and trace_json["kind"] == "rule-b-calibration", "Bad trace")
        with page.expect_download() as rb_cap_dl:
            button("exportRuleBCapsule").click()
        capsule_file = rb_cap_dl.value.path()
        capsule_json = json.loads(capsule_file.read_text(encoding="utf-8"))
        require(
            capsule_json["schema"] == "callosum-repro-capsule/1" and len(capsule_json["vaults"]) == 2,
            "Bad Rule B reproducibility capsule",
        )

        # 3. Topology, H1 Persistence (F2), 9-point Directed Spillover & Corpus Ablation toggles
        button("math").click()
        button("saveMath").wait_for()
        shot("05_topology_lenses")
        with page.expect_download() as math_dl:
            button("saveMath").click()
        math_data = json.loads(math_dl.value.path().read_bytes())
        check_research_export(math_data)

        # Toggle frontmatter inclusion ablation and confirm RMS/rho recomputes cleanly
        page.locator("#frontmatterToggle").check()
        page.wait_for_function("study && study.ablation.include_frontmatter === true")
        page.locator("#frontmatterToggle").uncheck()
        page.wait_for_function("study && study.ablation.include_frontmatter === false")

        page.locator('[data-act="mathTab"][data-id="shape"]').click()
        page.locator("#barcode svg.axis").wait_for()
        shot("06_h1_barcodes")

        page.locator('[data-act="mathTab"][data-id="spread"]').click()
        page.locator(".spillviz svg.spillmap").wait_for()
        shot("07_directed_spillover")

        # Mobile 390x844 horizontal-overflow check inside wide modal
        page.set_viewport_size({"width": 390, "height": 844})
        require(page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), "Mobile page overflow")
        require(page.locator("dialog").evaluate("el => el.scrollWidth <= el.clientWidth + 2"), "Mobile modal overflow")
        page.set_viewport_size({"width": 1440, "height": 920})

        button("applySpill").click()
        page.locator(".plothead .clearspill").wait_for()
        shot("08_spillover_canvas_overlay")
        page.locator(".plothead .clearspill").click()

        # 4. Single-vault Structural Audit (Diagnostics) & GraphML export
        button("openDiag").click()
        page.locator('[data-act="exportVaultFmt"][data-id="graphml"]').wait_for()
        diag_summary = page.evaluate("[diagData.summary.notes, diagData.summary.notes_with_frontmatter]")
        require(diag_summary == [14, 14], f"Expected 14/14 raw frontmatter notes, got {diag_summary}")
        shot("09_structural_diagnostics")
        with page.expect_download() as gml_dl:
            page.locator('[data-act="exportVaultFmt"][data-id="graphml"]').click()
        gml_txt = gml_dl.value.path().read_text(encoding="utf-8")
        require("<graphml" in gml_txt and "pagerank" in gml_txt, "Invalid GraphML export")
        page.keyboard.press("Escape")

        # 5. Two-Snapshot SHA-256 Diff
        button("openDiff").click()
        button("exportDiffLatex").wait_for()
        shot("10_snapshot_diff")
        page.keyboard.press("Escape")

        # 6. Full Reproducibility Hub: clean-sandbox capsule re-execution + 3 negative controls + live self-tests + backup
        button("privacy").click()
        page.locator("#traceVerifyFile").set_input_files(str(capsule_file))
        button("runTraceCheck").click()
        page.locator("#traceCheckOut").filter(has_text="REPRODUCED FROM SCRATCH").wait_for()
        page.locator("#traceCheckOut").filter(has_text="3/3 deliberate corruptions rejected loudly").wait_for()
        page.locator("#traceCheckOut").filter(has_text="Independent implementation").wait_for()
        page.locator("#traceCheckOut").filter(has_text="Mathematical validity").wait_for()
        page.locator("#traceCheckOut").filter(has_text="Third-party replication").wait_for()
        page.locator("#traceCheckOut").filter(has_text="OUT OF SCOPE").wait_for()
        shot("11_repro_capsule_verified")

        # Also verify workspace .trace.json re-execution
        page.locator("#traceVerifyFile").set_input_files(str(trace_file))
        button("runTraceCheck").click()
        page.locator("#traceCheckOut").filter(has_text="WORKSPACE TRACE REPRODUCED").wait_for()

        # Live Code Lock & 6 deterministic known-answer self-tests in WASM runtime
        page.locator('[data-act="setReproTab"][data-id="env"]').click()
        button("runLiveSelfTests").wait_for()
        button("runLiveSelfTests").click()
        page.locator("dialog").filter(has_text="6 / 6 suites passed").wait_for()
        shot("11b_code_lock_selftests")

        # Workspace backup + corrupt SHA rejection
        page.locator('[data-act="setReproTab"][data-id="backup"]').click()
        button("backupWorkspace").wait_for()
        with page.expect_download() as bk_dl:
            button("backupWorkspace").click()
        bk_path = bk_dl.value.path()
        bk_obj = json.loads(bk_path.read_text(encoding="utf-8"))
        require(bk_obj["format"] == "callosum-research-workspace/1" and len(bk_obj["sha256"]) == 64, "Bad backup")
        bad_bk = bk_path.with_name("corrupt-backup.json")
        bad_bk.write_text(json.dumps(dict(bk_obj, sha256="0" * 64)), encoding="utf-8")
        page.locator("#restoreFile").set_input_files(str(bad_bk))
        button("confirmRestore").click()
        page.locator("dialog .err").filter(has_text="incomplete or changed").wait_for()
        page.keyboard.press("Escape")

        # 7. Blinded Pair Evaluation (strict information barrier before unblinding -> Fisher test after unblinding)
        page.locator('nav [data-go="blind"]').click()
        button("openBlindBuilder").wait_for()
        shot("11c_blind_landing")
        button("openBlindBuilder").click()
        button("createBlindSession").wait_for()
        # Use Rule B r = 0.10 so we have plenty of discordant items on the 14x15 benchmark
        page.locator("#blRuleBRate").select_option("0.10")
        button("createBlindSession").click()
        button("confirmUnblind").wait_for()
        # CRITICAL SECURITY / BLINDING CHECK: zero arm labels or scores may exist in client activeBlind during blinding!
        leaked = page.evaluate(
            "Boolean(activeBlind.evaluation || activeBlind.key_export || activeBlind.arm_counts || "
            "activeBlind.items.some(it => 'arm' in it || 'model_score' in it || 'tfidf_score' in it))"
        )
        require(not leaked, "STRICT BLINDING VIOLATION: arm labels or scores leaked before unblinding!")
        shot("12_blind_marking_sealed")

        # Mark first 6 items and unblind
        codes = page.evaluate("activeBlind.items.slice(0, 6).map(it => it.code)")
        for idx, c in enumerate(codes):
            mk = "connected" if idx % 2 == 0 else "no"
            page.locator(f'[data-act="markBlindItem"][data-id="{c}:{mk}"]').click()
            page.wait_for_function(f"activeBlind.items.find(it => it.code === '{c}')?.mark === '{mk}'")
        button("confirmUnblind").click()
        button("runUnblindNow").wait_for()
        button("runUnblindNow").click()
        button("dlBlindLatex").wait_for()
        require(page.evaluate("activeBlind.status === 'unblinded' && Boolean(activeBlind.evaluation)"), "Unblind failed")
        shot("13_blind_unblinded_report")

        # 8. Literature BibTeX import in Vaults & Audit
        page.locator('nav [data-go="vaults"]').click()
        button("openResearchImport").wait_for()
        button("openResearchImport").click()
        button("fillImportSample").click()
        button("previewResearchImport").click()
        page.locator("#impPreviewBox .tip").wait_for()
        button("commitResearchImport").click()
        page.wait_for_function("state.brains.length === 3")
        shot("14_vaults_library")

        # 8b. Saved landing visual check
        page.locator('nav [data-go="saved"]').click()
        button("goCompare").wait_for()
        shot("14b_saved_landing")

        # 9. Stage 1 Lean-gated Study Record
        page.locator('nav [data-go="studies"]').click()
        button("newQ").wait_for()
        shot("14c_studies_landing")
        button("newQ").click()
        page.locator("#project").fill("Cross-Graph Spillover Identification Study")
        page.locator("#lead").fill("Does 2-hop Resource Allocation outperform within-vault Rule B TF-IDF on discordant bridges?")
        button("createQ").click()
        button("export").wait_for()
        shot("15_stage1_study")
        button("export").click()
        page.locator('[data-act="getExport"][data-id="QUESTION_RECORD.md"]').wait_for()
        require(
            page.locator('[data-id="PROCESS_LEDGER.md"]').count() == 0,
            "Lean gate failed: PROCESS_LEDGER.md emitted on incomplete Stage 1 draft!",
        )
        page.keyboard.press("Escape")

        # 9b. Stage 2 Tree of Life Cycle + ProMorph PM decomposition + History slider + Stage 3 Brief
        page.locator('nav [data-go="lifecycle"]').click()
        button("lcOpenProMorph").wait_for()
        shot("16_lifecycle_landing")
        button("lcOpenProMorph").click()
        button("lcFillProMorph").wait_for()
        button("lcFillProMorph").click()
        button("lcRunProMorph").click()
        page.locator(".lc-node").first.wait_for()
        lc_counts = page.evaluate("[activeProject.nodes.length, activeProject.chain.valid, lcProMorph]")
        require(lc_counts == [5, True, True], f"Unexpected ProMorph tree state: {lc_counts}")
        dock_tops = page.evaluate("[...document.querySelectorAll('.dock > button')].map(b => Math.round(b.getBoundingClientRect().top))")
        require(dock_tops and (max(dock_tops) - min(dock_tops)) <= 2, f"Lifecycle dock wrapped across rows: {dock_tops}")
        shot("17_lifecycle_promorph_dag")

        # Open Step Reproducibility modal from Inspector and verify 4-step stepper renders
        button("lcOpenRepro").click()
        page.locator(".rp-steps").wait_for()
        shot("18_lifecycle_step_repro")
        page.keyboard.press("Escape")

        # Export ProMorph PM Roster (.md) and Stage 3 Brief (.md)
        button("lcOpenExport").click()
        with page.expect_download() as pm_dl:
            page.locator('[data-act="lcExportNow"][data-id="promorph"]').click()
        pm_md = pm_dl.value.path().read_text(encoding="utf-8")
        require("Red-Team Reviewer" in pm_md and "Data Steward" in pm_md, "ProMorph roster missing roles")
        with page.expect_download() as s3_dl:
            page.locator('dialog [data-act="lcExportNow"][data-id="stage3"]').click()
        s3_md = s3_dl.value.path().read_text(encoding="utf-8")
        require("Stage 3 Brief" in s3_md and "6-Scope Epistemic Ledger" in s3_md, "Invalid Stage 3 brief export")
        page.keyboard.press("Escape")

        # 10. Reload persistence check
        page.reload()
        button("privacy").wait_for()
        persisted = page.evaluate("[state.brains.length, state.blind_sessions.length, state.questions.length, state.lifecycle_projects.length]")
        expected_persisted = [0, 0, 0, 0] if hosted else [3, 1, 1, 1]
        require(persisted == expected_persisted, f"Persistence mismatch after reload: {persisted} != {expected_persisted}")
        require(not errors, f"Browser/page errors encountered: {errors}")
        print(
            browser.browser_type.name,
            browser.version,
            "hosted-demo" if hosted else "offline-file",
            "325 pairs, 9-pt spillover, Rule B, strict blinding, BibTeX I/O, trace verify & Lean gate PASSED",
            flush=True,
        )
    except Exception:
        print("FAILED AT", page.url[:160], page.locator("body").inner_text()[:900], errors, flush=True)
        raise
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screens", type=Path)
    parser.add_argument("--browser", choices=["chromium", "firefox", "webkit"], default="chromium")
    args = parser.parse_args()
    if args.screens:
        args.screens.mkdir(parents=True, exist_ok=True)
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
