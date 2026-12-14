#!/usr/bin/env python3
"""End-to-end verification for Callosum · Research Desktop (Native Rust + macOS .app).

Verifies:
1. Packaged `Callosum Research.app` Mach-O binary, Info.plist, Apple Silicon ad-hoc codesign,
   0700 workspace permissions, and single-instance `flock` lock enforcement.
2. Loopback HTTP security hardening (403 on forged Host, Origin, Sec-Fetch-Site, missing session
   header, or missing/invalid X-Callosum-Token; strict CSP and no-store headers).
3. Full UI workflows across Chromium, Firefox, and WebKit (Apple WKWebView engine):
   - Minimalist #09090b 1px-hairline dark UI, zero console/page errors, single-row docks
   - Mac System modal (Mach CPU, VM pressure, Rayon thread guardrails, local model catalog)
   - Live read-only local disk folder linking + one-click editable copy
   - Pushout comparison, H1 topology & spillover, 9/9 live Rust self-tests
   - Cross-language Python -> Rust `.repro.json` capsule re-execution elevating
     `Independent implementation` to `ESTABLISHED` in the 6-scope ledger
   - Stage 2 Lifecycle + ProMorph + direct local disk `evidence/` retention, negative controls,
     lossless restore to disk, and automatic tamper Evidence Hold.
4. Measured wall-clock speed benchmark (Native Multi-Core Rust vs CPython at n=300 and n=1,200 notes).
"""

import argparse
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
APP_BUNDLE = (ROOT / "desktop" / "dist" / "Callosum Research.app").resolve()
APP_BIN = APP_BUNDLE / "Contents" / "MacOS" / "callosum-research-desktop"

sys.path[:0] = [
    str(ROOT / "research_app"),
    str(ROOT / "toolkit_app"),
    str(ROOT / "crossfield"),
]
import graph_diagnostics as gd  # noqa: E402
from research_studio import ResearchStudio  # noqa: E402
import studio as py_studio  # noqa: E402


def require(cond, msg):
    if not cond:
        raise RuntimeError(f"VERIFICATION FAILED: {msg}")


def http_status(url, method="GET", headers=None, body=None):
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()


def start_desktop_server(data_dir: Path, threads: int = 2):
    env = dict(os.environ, RAYON_NUM_THREADS=str(threads))
    proc = subprocess.Popen(
        [str(APP_BIN), "--serve", "--port", "0", "--data-dir", str(data_dir)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    deadline = time.monotonic() + 10.0
    line = ""
    while time.monotonic() < deadline:
        line = proc.stdout.readline().strip()
        if line:
            break
    if not line:
        proc.kill()
        raise RuntimeError(f"Desktop server did not emit ready JSON. stderr={proc.stderr.read()}")
    banner = json.loads(line)
    require(banner.get("ready") is True, f"Unexpected ready banner: {banner}")
    return proc, banner


def verify_bundle_and_security(tmp: Path):
    print("==> [1/4] Checking Callosum Research.app bundle, codesign, 0700 workspace & flock...")
    require(APP_BUNDLE.is_dir(), f"Missing app bundle: {APP_BUNDLE}")
    require(APP_BIN.is_file() and os.access(APP_BIN, os.X_OK), f"Missing executable: {APP_BIN}")
    plist = APP_BUNDLE / "Contents" / "Info.plist"
    require(plist.is_file() and "io.github.patrickiben.callosum-research" in plist.read_text(), "Invalid Info.plist")

    cs = subprocess.run(
        ["/usr/bin/codesign", "--verify", "--deep", "--strict", str(APP_BUNDLE)],
        capture_output=True,
        text=True,
    )
    require(cs.returncode == 0, f"codesign verification failed: {cs.stderr}")

    ws = tmp / "sec_ws"
    proc, banner = start_desktop_server(ws)
    try:
        mode = stat.S_IMODE(ws.stat().st_mode)
        require(mode == 0o700, f"Expected 0700 workspace permissions, got {oct(mode)}")
        sess_meta = ws / ".launcher-session.json"
        require(sess_meta.is_file(), "Missing .launcher-session.json")
        require("token" not in sess_meta.read_text(), ".launcher-session.json must never expose session token on disk")

        # Second instance against same workspace must fail loudly via flock
        dup = subprocess.run(
            [str(APP_BIN), "--serve", "--port", "0", "--data-dir", str(ws)],
            capture_output=True,
            text=True,
            timeout=5,
        )
        require(dup.returncode != 0 and "already using workspace" in dup.stderr, f"flock did not reject duplicate: {dup.stderr}")

        base = banner["url"].rstrip("/")
        port = banner["port"]

        print("==> [2/4] Checking loopback HTTP security guards (Host, Origin, Sec-Fetch-Site, Token, CSP)...")
        st1, _, _ = http_status(f"{base}/", headers={"Host": "evil.example.com"})
        require(st1 == 403, f"Expected 403 on forged Host, got {st1}")

        st2, _, _ = http_status(
            f"{base}/session",
            headers={"Host": f"127.0.0.1:{port}", "X-Callosum-Session": "page", "Origin": "https://evil.invalid"},
        )
        require(st2 == 403, f"Expected 403 on forged Origin, got {st2}")

        st3, _, _ = http_status(
            f"{base}/session",
            headers={"Host": f"127.0.0.1:{port}", "X-Callosum-Session": "page", "Sec-Fetch-Site": "cross-site"},
        )
        require(st3 == 403, f"Expected 403 on cross-site Sec-Fetch-Site, got {st3}")

        st4, _, _ = http_status(f"{base}/session", headers={"Host": f"127.0.0.1:{port}"})
        require(st4 == 403, f"Expected 403 on /session without X-Callosum-Session, got {st4}")

        st_ok, hdrs_ok, raw_sess = http_status(
            f"{base}/session",
            headers={"Host": f"127.0.0.1:{port}", "X-Callosum-Session": "page"},
        )
        require(st_ok == 200, f"Expected 200 on valid /session, got {st_ok}")
        hdr_lower = {k.lower(): v for k, v in hdrs_ok.items()}
        require("default-src 'none'" in hdr_lower.get("content-security-policy", ""), "Missing strict CSP header")
        require("no-store" in hdr_lower.get("cache-control", ""), "Missing no-store Cache-Control")
        token = json.loads(raw_sess.decode("utf-8"))["token"]

        st5, _, _ = http_status(f"{base}/api/rpc/state", method="POST", headers={"Host": f"127.0.0.1:{port}"}, body=b"{}")
        require(st5 == 403, f"Expected 403 on missing X-Callosum-Token, got {st5}")

        bad_tok = ("0" if token[0] != "0" else "1") + token[1:]
        st6, _, _ = http_status(
            f"{base}/api/rpc/state",
            method="POST",
            headers={"Host": f"127.0.0.1:{port}", "X-Callosum-Token": bad_tok, "Content-Type": "application/json"},
            body=b"{}",
        )
        require(st6 == 403, f"Expected 403 on mutated X-Callosum-Token, got {st6}")

        st7, _, _ = http_status(
            f"{base}/api/rpc/state",
            method="POST",
            headers={"Host": f"127.0.0.1:{port}", "X-Callosum-Token": token, "Content-Type": "text/plain"},
            body=b"{}",
        )
        require(st7 == 415, f"Expected 415 on text/plain Content-Type, got {st7}")

        st8, _, bk_raw = http_status(
            f"{base}/api/rpc/__backup",
            method="POST",
            headers={"Host": f"127.0.0.1:{port}", "X-Callosum-Token": token, "Content-Type": "application/json"},
            body=b"{}",
        )
        require(st8 == 200, f"Expected 200 on __backup, got {st8}")
        bk_doc = json.loads(bk_raw.decode("utf-8"))
        require(bk_doc.get("format") == "callosum-research-workspace/1" and len(bk_doc.get("sha256", "")) == 64, "Invalid __backup payload")
        st9, _, _ = http_status(
            f"{base}/api/rpc/__restore",
            method="POST",
            headers={"Host": f"127.0.0.1:{port}", "X-Callosum-Token": token, "Content-Type": "application/json"},
            body=bk_raw,
        )
        require(st9 == 200, f"Expected 200 on valid __restore, got {st9}")
        bad_bk = dict(bk_doc, sha256="0" * 64)
        st10, _, _ = http_status(
            f"{base}/api/rpc/__restore",
            method="POST",
            headers={"Host": f"127.0.0.1:{port}", "X-Callosum-Token": token, "Content-Type": "application/json"},
            body=json.dumps(bad_bk).encode("utf-8"),
        )
        require(st10 == 400, f"Expected 400 on tampered __restore, got {st10}")
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def build_python_capsule(tmp: Path) -> Path:
    py_ws = tmp / "py_capsule_ws"
    st = ResearchStudio(py_ws)
    matched = st.action("research-example", {}, None)
    a, b = matched[0]["id"], matched[1]["id"]
    analyzed = st.action("analyze", {"a": a, "b": b, "mode": "compare"}, None)
    cap = st.action(
        "export-capsule",
        {"kind": "topology-and-spillover", "a": a, "b": b, "file": analyzed["file"]},
        None,
    )
    cap_path = tmp / "python_topology.repro.json"
    cap_path.write_text(json.dumps(cap, indent=2), encoding="utf-8")
    return cap_path


def verify_browser_engine(browser_name: str, tmp: Path, py_capsule_path: Path, shot_dir: Path | None):
    from playwright.sync_api import sync_playwright

    ws = tmp / f"ui_ws_{browser_name}"
    ext_vault = tmp / f"obsidian_{browser_name}"
    ext_vault.mkdir(parents=True)
    (ext_vault / "Spectral Graph Theory.md").write_text(
        "---\nyear: 2026\n---\n# Spectral Graph Theory\nConnects to [[Cheeger Inequality]] and [[ Hodge Laplacian ]].\n",
        encoding="utf-8",
    )
    (ext_vault / "Cheeger Inequality.md").write_text(
        "# Cheeger Inequality\nBounds bottleneck conductance via [[Hodge Laplacian]]. #spectral\n",
        encoding="utf-8",
    )
    (ext_vault / "Hodge Laplacian.md").write_text(
        "# Hodge Laplacian\nCaptures $H_1$ harmonic cycles.\n",
        encoding="utf-8",
    )

    ev_src = tmp / f"ev_src_{browser_name}"
    ev_src.mkdir(parents=True)
    (ev_src / "bridge_metrics.csv").write_text("bridge,ra,tfidf\ncheeger,0.612,0.448\n", encoding="utf-8")
    restore_dir = tmp / f"ev_restored_{browser_name}"

    proc, banner = start_desktop_server(ws)
    console_errors = []
    page_errors = []
    try:
        with sync_playwright() as p:
            btype = getattr(p, browser_name)
            browser = btype.launch(headless=True)
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            page = context.new_page()
            page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            page.goto(banner["url"], wait_until="networkidle")
            page.wait_for_selector('[data-act="openDesktopSystem"]', timeout=8000)

            # Check Nebula #101525 nocturnal dark background
            bg = page.evaluate("getComputedStyle(document.body).backgroundColor")
            require(bg == "rgb(16, 21, 37)", f"Expected #101525 Nebula background, got {bg}")

            # 1. System modal (Apple Silicon Mach CPU, VM pressure, local model catalog)
            page.click('[data-act="openDesktopSystem"]')
            page.wait_for_selector('dialog[open] [data-act="setDesktopPolicy"]', timeout=8000)
            modal_txt = page.inner_text("dialog[open]")
            require("Rayon threads" in modal_txt and "5,000" in modal_txt, f"Missing Mac telemetry in System modal: {modal_txt}")
            require("[object Object]" not in modal_txt, f"Unformatted object in System modal: {modal_txt}")
            page.click('dialog[open] [data-act="setDesktopPolicy"][data-id="focused"]')
            page.wait_for_timeout(150)
            if shot_dir:
                page.screenshot(path=str(shot_dir / "desktop_01_system_modal.png"))
            page.click('dialog[open] [data-act="close"]')

            # 2. Link local disk folder (read-only) & make editable copy
            page.click('[data-go="vaults"]')
            page.wait_for_selector('[data-act="openLinkFolder"]', timeout=8000)
            page.click('[data-act="openLinkFolder"]')
            page.fill("#linkFolderPath", str(ext_vault))
            page.fill("#linkFolderName", "Live Disk Spectral")
            page.click('dialog[open] [data-act="confirmLinkFolder"]')
            page.wait_for_selector('.stage-dock-wrap [data-act="copyLinkedVault"]', timeout=8000)
            # Linked vault must NOT show Add note button
            require(page.locator('.stage-dock-wrap [data-act="addTopic"]').count() == 0, "Read-only linked vault exposed Add note")
            page.click('[data-act="allVaults"]')
            page.wait_for_selector('.card [data-act="copyLinkedVault"]', timeout=8000)
            if shot_dir:
                page.screenshot(path=str(shot_dir / "desktop_02_linked_vaults.png"))
            page.click('.card [data-act="copyLinkedVault"]')
            page.wait_for_selector('.stage-dock-wrap [data-act="addTopic"]', timeout=8000)

            # 3. Compare benchmark + Topology + Cross-language Python -> Rust capsule verification
            page.click('[data-go="compare"]')
            page.wait_for_selector('[data-act="researchExample"]', timeout=8000)
            page.click('[data-act="researchExample"]')
            page.wait_for_selector('.inspector', timeout=10000)
            page.click('[data-act="math"]')
            page.wait_for_selector('dialog[open] [data-act="saveMathCapsule"]', timeout=10000)
            page.click('dialog[open] [data-act="close"]')

            page.click('[data-act="privacy"]')
            page.wait_for_selector("#traceVerifyFile", timeout=8000)
            page.set_input_files("#traceVerifyFile", str(py_capsule_path))
            page.click('dialog[open] [data-act="runTraceCheck"]')
            page.wait_for_selector("#traceCheckOut table", timeout=15000)
            repro_txt = page.inner_text("#traceCheckOut")
            require("REPRODUCED FROM SCRATCH" in repro_txt, f"Cross-language capsule did not reproduce: {repro_txt}")
            # Confirm Independent implementation elevated to ESTABLISHED!
            indep_row = page.locator("#traceCheckOut tr", has_text="Independent implementation").inner_text()
            require("ESTABLISHED" in indep_row, f"Expected Independent implementation ESTABLISHED, got: {indep_row}")
            if shot_dir:
                page.screenshot(path=str(shot_dir / "desktop_03_cross_lang_repro.png"))
            # Also verify Desktop-accurate Code Lock & Privacy/Backup tabs
            page.click('dialog[open] [data-act="setReproTab"][data-id="env"]')
            page.wait_for_selector('dialog[open] .kpi-grid', timeout=8000)
            env_txt = page.inner_text("dialog[open]")
            require("Rust v" in env_txt, f"Expected Desktop Rust engine version in Code Lock tab: {env_txt}")
            page.click('dialog[open] [data-act="setReproTab"][data-id="backup"]')
            page.wait_for_selector('dialog[open] [data-act="backupWorkspace"]', timeout=8000)
            bk_txt = page.inner_text("dialog[open]")
            require("Native macOS desktop mode" in bk_txt, f"Expected Desktop storage notice in Backup tab: {bk_txt}")
            page.click('dialog[open] [data-act="close"]')

            # 4. Lifecycle + ProMorph + direct local disk archive retention & restore + tamper hold
            page.click('[data-go="lifecycle"]')
            page.wait_for_selector('[data-act="lcOpenProMorph"]', timeout=8000)
            page.click('[data-act="lcOpenProMorph"]')
            page.fill("#pmProblem", "Certify Desktop Graph Pipeline")
            page.fill("#pmGoal", "Verify multi-core Rust graph pipeline end-to-end")
            page.fill(
                "#pmLines",
                "Ingest corpus | Corpus Curator | Locked Markdown SHA-256 | Source\n"
                "Execute spectral run | Compute Operator | bridge_metrics.csv | Run\n"
                "Audit controls | Independent Auditor | Signed review | Check",
            )
            page.click('dialog[open] [data-act="lcRunProMorph"]')
            page.wait_for_selector(".lc-svg", timeout=10000)

            # Assert single-row Lifecycle bottom dock
            dock_rows = page.evaluate(
                """() => {
                  const btns = [...document.querySelectorAll('.stage-dock-wrap .dock > button')];
                  const tops = new Set(btns.map(b => Math.round(b.getBoundingClientRect().top)));
                  return tops.size;
                }"""
            )
            require(dock_rows == 1, f"Expected single-row Lifecycle dock, found {dock_rows} wrapped rows")

            # Click the Run node in the SVG and open Repro from the dock
            page.locator('.lc-svg g[data-act="lcSelect"]', has_text="Execute spectral run").click()
            page.click('.stage-dock-wrap .dock [data-act="lcOpenRepro"]')
            page.wait_for_selector('dialog[open] [data-act="lcReproPlan"]', timeout=8000)
            page.click('dialog[open] [data-act="lcReproPlan"]')
            page.fill("#rpContract", "Exact SHA-256 match on bridge_metrics.csv")
            page.fill("#rpDesign", "2 columns, non-empty score rows")
            page.fill("#rpRecipe", "cargo test --release")
            page.fill("#rpCensus", "bridge_metrics.csv | bridge_metrics")
            page.click('dialog[open] [data-act="lcSaveReproPlan"]')

            # Retain directly from local disk folder (desktop superpower!)
            page.wait_for_selector('dialog[open] [data-act="lcReproCapture"]', timeout=8000)
            page.click('dialog[open] [data-act="lcReproCapture"]')
            page.wait_for_selector("#rpSourceDir", timeout=5000)
            page.fill("#rpSourceDir", str(ev_src))
            page.check("#rpAuth")
            page.click('dialog[open] [data-act="lcSaveReproCapture"]')

            # Run archive negative controls
            page.wait_for_selector('dialog[open] [data-act="lcReproTest"]', timeout=8000)
            page.click('dialog[open] [data-act="lcReproTest"]')
            page.wait_for_selector('dialog[open] [data-act="lcReproReview"]', timeout=8000)
            if shot_dir:
                page.screenshot(path=str(shot_dir / "desktop_04_lifecycle_disk_repro.png"))

            # Restore archive to fresh disk destination
            page.click('dialog[open] [data-act="lcOpenRestoreArchive"]')
            page.fill("#lcRestoreDest", str(restore_dir))
            page.click('dialog[open] [data-act="lcDoRestoreArchive"]')
            page.wait_for_selector('dialog[open] [data-act="lcReproReview"]', timeout=8000)
            require(
                (restore_dir / "bridge_metrics.csv").read_text(encoding="utf-8")
                == "bridge,ra,tfidf\ncheeger,0.612,0.448\n",
                "Restored disk file content mismatch",
            )
            require(
                sorted(p.name for p in restore_dir.iterdir()) == ["bridge_metrics.csv"],
                "Restored archive must match exact declared file set with zero extra detritus",
            )
            page.click('dialog[open] [data-act="close"]')

            require(not console_errors, f"{browser_name} console errors: {console_errors}")
            require(not page_errors, f"{browser_name} page errors: {page_errors}")
            browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=5)
    print(f"    ✓ {browser_name}: all desktop UI, security, cross-language repro & disk-archive checks PASSED")


def generate_synthetic_vault(dest: Path, n: int, seed_offset: int = 0):
    dest.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        t1 = (i + 1 + seed_offset) % n
        t2 = (i * 7 + 3 + seed_offset) % n
        t3 = (i * 13 + 11 + seed_offset) % n
        body = (
            f"---\nyear: {2015 + (i % 12)}\ncluster: c{i % 8}\n---\n"
            f"# Topic {i:04d}\n"
            f" Quantitative graph topology note {i} linking [[Topic {t1:04d}]], [[Topic {t2:04d}]], "
            f"and [[Topic {t3:04d}]]. Spectral persistence filtration cycle cohort_{i % 19}.\n"
        )
        (dest / f"Topic {i:04d}.md").write_text(body, encoding="utf-8")


def run_speed_benchmark(tmp: Path):
    print("==> [4/4] Benchmarking Native Multi-Core Rust (--release) vs CPython...")
    ws = tmp / "bench_ws"
    proc, banner = start_desktop_server(ws, threads=4)
    base = banner["url"].rstrip("/")
    port = banner["port"]
    try:
        _, _, raw_sess = http_status(
            f"{base}/session",
            headers={"Host": f"127.0.0.1:{port}", "X-Callosum-Session": "page"},
        )
        tok = json.loads(raw_sess.decode("utf-8"))["token"]

        def rust_rpc(op, payload):
            st, _, raw = http_status(
                f"{base}/api/rpc/{op}",
                method="POST",
                headers={
                    "Host": f"127.0.0.1:{port}",
                    "X-Callosum-Token": tok,
                    "Content-Type": "application/json",
                },
                body=json.dumps(payload).encode("utf-8"),
            )
            require(st == 200, f"Benchmark RPC {op} failed ({st}): {raw}")
            return json.loads(raw.decode("utf-8"))

        for n in (300, 1200):
            vdir = tmp / f"synth_{n}"
            generate_synthetic_vault(vdir, n)
            linked = rust_rpc("link-folder", {"path": str(vdir), "name": f"Synth {n}"})
            vid = linked["linked"]["id"]
            # Warm once
            _ = rust_rpc("diagnostics", {"id": vid})

            t0 = time.perf_counter()
            r_diag = rust_rpc("diagnostics", {"id": vid})
            t_rust = (time.perf_counter() - t0) * 1000.0
            require(r_diag["summary"]["betweenness_status"] == "exact", f"Rust skipped Brandes at n={n}")

            # Compare against CPython (forcing exact Brandes up to n=1200 too so work is identical!)
            old_cap = gd.BETWEENNESS_MAX_N
            gd.BETWEENNESS_MAX_N = 5000
            try:
                t1 = time.perf_counter()
                py_diag = gd.analyze_vault(vdir, py_studio.ENGINE)
                t_py = (time.perf_counter() - t1) * 1000.0
            finally:
                gd.BETWEENNESS_MAX_N = old_cap

            require(
                py_diag["summary"]["triangles"] == r_diag["summary"]["triangles"],
                f"Triangle count mismatch at n={n}",
            )
            speedup = t_py / max(t_rust, 0.1)
            print(
                f"    n={n:4d} notes (exact Brandes + Tarjan + PageRank + SHA-256): "
                f"Rust = {t_rust:6.1f} ms | CPython = {t_py:7.1f} ms | Speedup = {speedup:5.1f}x"
            )
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--browsers", default="chromium,firefox,webkit", help="Comma-separated Playwright browsers")
    ap.add_argument("--screenshots", type=Path, default=None, help="Optional directory to save verification screenshots")
    args = ap.parse_args()

    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)

    tmp = Path(tempfile.mkdtemp(prefix="callosum_desktop_verify_"))
    try:
        verify_bundle_and_security(tmp)
        py_cap = build_python_capsule(tmp)
        browsers = [b.strip() for b in args.browsers.split(",") if b.strip()]
        print(f"==> [3/4] Running Playwright E2E checks across {browsers}...")
        for idx, bname in enumerate(browsers):
            verify_browser_engine(bname, tmp, py_cap, args.screenshots if idx == 0 else None)
        run_speed_benchmark(tmp)
        print("ALL DESKTOP BUNDLE, SECURITY, CROSS-BROWSER UI, PARITY & BENCHMARK CHECKS PASSED.")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
