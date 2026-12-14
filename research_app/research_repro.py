"""Complete computational reproducibility engine for Callosum · Research.

Goes beyond input provenance hashing to provide:
1. Code & runtime environment lock manifests (Python/Pyodide version + exact SHA-256 of every
   analytical module, baseline pre-run rules file, and upstream reference script).
2. Live deterministic known-answer self-tests executable directly inside the browser WASM runtime.
3. Path-independent canonical pair-marks serialization (closing the provenance gap where manual
   glue/link marks change pushout results without changing vault file trees).
4. Portable, self-contained .repro.json capsules embedding exact vault trees, canonical marks,
   frozen parameters/seeds, code lock, and canonical result digests.
5. True sandboxed re-execution verification (for both workspace .trace.json files and portable
   .repro.json capsules) checking three independent pillars:
      - Code & runtime identity
      - Input tree & marks integrity
      - Bit-exact computational reproduction (recomputed result_sha256 == recorded result_sha256)
"""

import base64
import contextlib
import hashlib
import io
import json
import math
import os
from pathlib import Path
import platform
import sys
import tempfile

import crossfield_baseline
import crossfield_blend
import crossfield_bridge
import graph_diagnostics as gd
import lab
import match_blind
import records
import research_analysis as ra
import runs
import studio
import vault_blend
import vault_match

REPRO_CAPSULE_SCHEMA = "callosum-repro-capsule/1"
TRACE_SCHEMA = "callosum-trace/1"
MAX_CAPSULE_RAW_BYTES = 25_000_000

TRACKED_CODE_FILES = (
    "research_app/graph_diagnostics.py",
    "research_app/research_io.py",
    "research_app/research_analysis.py",
    "research_app/research_repro.py",
    "research_app/lifecycle_store.py",
    "research_app/research_studio.py",
    "toolkit_app/block_model.py",
    "toolkit_app/graph_burn.py",
    "toolkit_app/lab.py",
    "toolkit_app/lenses.py",
    "toolkit_app/link_chance.py",
    "toolkit_app/link_scores.py",
    "toolkit_app/match_blind.py",
    "toolkit_app/records.py",
    "toolkit_app/result_trace.py",
    "toolkit_app/runs.py",
    "toolkit_app/studio.py",
    "toolkit_app/vault_blend.py",
    "toolkit_app/vault_connect.py",
    "toolkit_app/vault_match.py",
    "toolkit_app/vault_similar.py",
    "crossfield/crossfield_bridge.py",
    "crossfield/crossfield_baseline.py",
    "crossfield/crossfield_blend.py",
    "crossfield/out/baseline_prerun_2026-11-14.md",
    "engine/lbd_roc.py",
)


def app_root():
    return Path(__file__).resolve().parents[1]


def canonical_json_bytes(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def canonical_sha256(obj):
    return hashlib.sha256(canonical_json_bytes(obj)).hexdigest()


def code_manifest():
    """Exact runtime identity and SHA-256 digests of every analytical module and rules file."""
    root = app_root()
    files = {}
    for rel in TRACKED_CODE_FILES:
        p = root / rel
        if p.is_file():
            files[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    bundle_sha = canonical_sha256(files)
    is_wasm = sys.platform == "emscripten"
    return dict(
        schema="callosum-env-lock/1",
        runtime="pyodide-0.29.3 (WebAssembly)" if is_wasm else f"CPython ({platform.system()})",
        python_version=platform.python_version(),
        platform=sys.platform,
        module_count=len(files),
        code_bundle_sha256=bundle_sha,
        modules=files,
    )


def run_live_selftests():
    """Execute deterministic known-answer checks directly in the active Python/WASM runtime."""
    checks = []

    def record_check(name, fn):
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                ok, detail = fn()
            checks.append(dict(name=name, passed=bool(ok), detail=str(detail)))
        except Exception as exc:
            checks.append(dict(name=name, passed=False, detail=f"{type(exc).__name__}: {exc}"))

    def chk_match_blind():
        fails, n = match_blind.selftest()
        return not fails, f"{n}/{n} known-answer invariants passed" if not fails else "; ".join(fails)

    def chk_vault_match():
        fails, n = vault_match.selftest_math()
        return not fails, f"{n}/{n} math & guard checks passed" if not fails else "; ".join(fails)

    def chk_baseline():
        fails = crossfield_baseline.selftest()
        return not fails, "Tokenizer, TF-IDF cosine, contribution sum & pre-run rules match" if not fails else "; ".join(fails)

    def chk_bridge():
        fails = crossfield_bridge.selftest()
        return not fails, "Pushout colimit, LaTeX/title normalization & distance checks passed" if not fails else "; ".join(fails)

    def chk_blend():
        ok = bool(crossfield_blend.selftest())
        return ok, "Planted-vault pushout & exclusion rules passed" if ok else "crossfield_blend.selftest() returned False"

    def chk_graph_diag():
        # 5-node directed cycle + bridge tail: 0->1->2->0, 2->3->4
        out_adj = [[1], [2], [0, 3], [4], []]
        uadj = [[1, 2], [0, 2], [0, 1, 3], [2, 4], [3]]
        uadj_sets = [set(x) for x in uadj]
        sccs, _ = gd._tarjan_scc(5, out_adj)
        is_ap, bridges = gd._articulation_and_bridges(5, uadj)
        pr, pr_meta = gd.pagerank(5, out_adj)
        bu = gd.brandes_betweenness(5, uadj, directed=False)
        bd = gd.brandes_betweenness(5, out_adj, directed=True)
        _, tris, trans, _ = gd.clustering_and_triangles(5, uadj_sets)
        ok = (
            sccs[0] == [0, 1, 2]
            and [i for i, f in enumerate(is_ap) if f] == [2, 3]
            and bridges == [(2, 3), (3, 4)]
            and pr_meta["converged"]
            and abs(sum(pr) - 1.0) < 1e-11
            and all(math.isclose(a, b, abs_tol=1e-12) for a, b in zip(bu, [0.0, 0.0, 2.0 / 3.0, 0.5, 0.0]))
            and all(
                math.isclose(a, b, abs_tol=1e-12)
                for a, b in zip(bd, [1.0 / 12.0, 0.25, 5.0 / 12.0, 0.25, 0.0])
            )
            and tris == 1
            and math.isclose(trans, 0.5, abs_tol=1e-12)
        )
        return (
            ok,
            "Tarjan SCC, cuts/bridges, PageRank mass, Brandes (all 5 undir & dir exact fractions) & triangles verified"
            if ok
            else f"Mismatch: bu={bu}, bd={bd}, tris={tris}, trans={trans}",
        )

    record_check("match_blind (Fisher exact, Newton logistic, arms)", chk_match_blind)
    record_check("vault_match (Rule B far-apart, stable matching, guards)", chk_vault_match)
    record_check("crossfield_baseline (TF-IDF & pre-run lock)", chk_baseline)
    record_check("crossfield_bridge (Pushout colimit & link parsing)", chk_bridge)
    record_check("crossfield_blend (Planted-vault join rules)", chk_blend)
    record_check("graph_diagnostics (Tarjan, PageRank, Brandes, triangles)", chk_graph_diag)

    env = code_manifest()
    return dict(
        all_passed=all(c["passed"] for c in checks),
        passed_count=sum(1 for c in checks if c["passed"]),
        total_count=len(checks),
        checked_at=records.now(),
        environment=env,
        checks=checks,
    )


def canonical_marks_for_pair(home, root_a, root_b):
    """Path-independent sorted list of active pair marks [[key_a, key_b, mark], ...] + SHA-256."""
    mp = lab.marks_path(home, root_a, root_b)
    if not mp.is_file():
        return [], canonical_sha256([])
    marks_map = vault_blend.read_marks(mp, root_a, root_b)
    rows = sorted(
        [[ka, kb, mk] for (ka, kb), mk in marks_map.items() if mk != "unmarked"],
        key=lambda r: (r[0], r[1], r[2]),
    )
    return rows, canonical_sha256(rows)


def serialize_vault_tree(root):
    """Read a clean vault directory into deterministic base64 entries, PLAN.json inventory, and fingerprint."""
    base = gd._require_clean_folder(root)
    fp = gd.vault_fingerprint(base)
    files = {}
    inventory = []
    total = 0
    for dp, dirs, fns in os.walk(base):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d != "__pycache__")
        for fn in sorted(fns):
            if fn.startswith("."):
                continue
            p = Path(dp) / fn
            if not p.is_file():
                continue
            raw = p.read_bytes()
            total += len(raw)
            if total > MAX_CAPSULE_RAW_BYTES:
                raise ValueError("Vault exceeds the 25 MB self-contained reproducibility capsule limit.")
            rel = p.relative_to(base).as_posix()
            files[rel] = base64.b64encode(raw).decode("ascii")
            inventory.append(
                dict(
                    path=rel,
                    bytes=len(raw),
                    sha256=hashlib.sha256(raw).hexdigest(),
                )
            )
    inventory.sort(key=lambda r: r["path"])
    return dict(fingerprint=fp, files=files, inventory=inventory)


def materialize_vault_tree(dest_dir, files_dict, expected_tree_sha=None):
    """Safely unpack a capsule's vault files into dest_dir and verify exact SHA-256 tree digest."""
    dest = Path(dest_dir).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    if not isinstance(files_dict, dict):
        raise ValueError("Capsule vault entries must be a dictionary of relative paths to base64 bytes.")
    total = 0
    for rel, b64 in files_dict.items():
        if not isinstance(rel, str) or not rel or rel.startswith("/") or ".." in Path(rel).parts:
            raise ValueError(f"Unsafe relative path in capsule: {rel!r}")
        target = (dest / rel).resolve()
        if dest not in target.parents:
            raise ValueError(f"Path traversal blocked in capsule: {rel!r}")
        if not isinstance(b64, str):
            raise ValueError(f"Invalid base64 payload for {rel!r}")
        raw = base64.b64decode(b64, validate=True)
        total += len(raw)
        if total > MAX_CAPSULE_RAW_BYTES:
            raise ValueError("Capsule exceeds the 25 MB unpack limit.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    fp = gd.vault_fingerprint(dest)
    if expected_tree_sha is not None and fp["tree_sha256"] != expected_tree_sha:
        raise ValueError(
            f"Unpacked vault tree SHA-256 mismatch: expected {expected_tree_sha[:16]}…, got {fp['tree_sha256'][:16]}…."
        )
    return fp


def _write_canonical_marks(home, root_a, root_b, canonical_marks):
    """Materialize path-independent canonical marks into a fresh sandbox comparison home."""
    if not canonical_marks:
        return
    mp = lab.marks_path(home, root_a, root_b)
    mp.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for ka, kb, mk in canonical_marks:
        lines.append(
            json.dumps(
                dict(
                    when="2026-01-01T00:00:00Z",
                    by="repro-sandbox",
                    run="repro",
                    mark=mk,
                    pair=[[str(root_a), ka], [str(root_b), kb]],
                ),
                ensure_ascii=False,
            )
        )
    mp.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ------------------------------------------------------------------ canonical result extractors
def canonical_result_for(kind, raw):
    """Strip volatile UI/timestamp/path metadata to produce the exact mathematical payload to hash."""
    if kind == "diagnostics":
        return dict(
            fingerprint=raw["fingerprint"],
            summary=raw["summary"],
            nodes=raw["nodes"],
            articulation_points=raw["articulation_points"],
            bridges=raw["bridges"],
            cycle_sccs=raw["cycle_sccs"],
            dead_links=raw["dead_links"],
            frontmatter_keys=raw["frontmatter_keys"],
            unkeyed_notes=raw["unkeyed_notes"],
        )
    if kind == "vault-diff":
        return dict(
            fingerprint_a=raw["fingerprint_a"],
            fingerprint_b=raw["fingerprint_b"],
            counts=raw["counts"],
            deltas=raw["deltas"],
            added_notes=raw["added_notes"],
            removed_notes=raw["removed_notes"],
            modified_notes=raw["modified_notes"],
            added_edges=raw["added_edges"],
            removed_edges=raw["removed_edges"],
            top_pagerank_movers=raw["top_pagerank_movers"],
        )
    if kind == "rule-b-calibration":
        return dict(
            rate=raw["rate"],
            cutoff=raw["cutoff"],
            null_distribution=raw["null_distribution"],
            cross_vault=raw["cross_vault"],
            proposals=[
                {
                    k: p[k]
                    for k in (
                        "a_key",
                        "b_key",
                        "a_title",
                        "b_title",
                        "score",
                        "p_null",
                        "already_glued",
                        "in_one_to_one",
                        "is_mutual_best",
                        "words",
                    )
                }
                for p in raw["proposals"]
            ],
            ablation=raw["ablation"],
        )
    if kind == "topology-and-spillover":
        return dict(
            names=raw["names"],
            groups=raw["groups"],
            scope=raw["scope"],
            ablation=raw["ablation"],
            arrows=raw["arrows"],
            edges=raw["edges"],
            raw=raw["raw"],
            native=raw["native"],
            centered=raw["centered"],
            rms=raw["rms"],
            rho=raw["rho"],
            separation=raw["separation"],
            burn=raw["burn"],
            bic=raw["bic"],
            scenarios=raw["scenarios"],
        )
    if kind == "blind-eval":
        return dict(
            protocol=raw["protocol"],
            arm_counts=raw["arm_counts"],
            items=[
                dict(
                    pos=it["pos"],
                    code=it["code"],
                    a_key=it["a_key"],
                    b_key=it["b_key"],
                    arm=it["arm"],
                    model_score=it["model_score"],
                    tfidf_score=it["tfidf_score"],
                    mark=it["mark"],
                )
                for it in raw["items"]
            ],
            comparison=raw["evaluation"]["comparison"],
            probability=raw["evaluation"]["probability"],
        )
    raise ValueError(f"Unsupported reproducibility analysis kind: {kind!r}")


# ------------------------------------------------------------------ sandboxed re-execution
def reexecute_analysis(kind, vault_roots, parameters, canonical_marks=(), blind_marks=None):
    """Re-execute an analysis completely from scratch on materialized vault_roots and return canonical payload."""
    engine = studio.ENGINE
    if kind == "diagnostics":
        if len(vault_roots) != 1:
            raise ValueError("Diagnostics reproduction requires exactly 1 input vault.")
        res = gd.analyze_vault(vault_roots[0], engine)
        return canonical_result_for(kind, res)

    if kind == "vault-diff":
        if len(vault_roots) != 2:
            raise ValueError("Snapshot diff reproduction requires exactly 2 input vaults.")
        res = gd.diff_vaults(vault_roots[0], vault_roots[1], engine)
        return canonical_result_for(kind, res)

    if kind in ("rule-b-calibration", "topology-and-spillover", "blind-eval"):
        if len(vault_roots) != 2:
            raise ValueError(f"{kind} reproduction requires exactly 2 input vaults.")
        ra_path, rb_path = Path(vault_roots[0]).resolve(), Path(vault_roots[1]).resolve()
        with tempfile.TemporaryDirectory(prefix="callosum_repro_") as td:
            home = Path(td) / "home"
            home.mkdir(parents=True)
            _write_canonical_marks(home, ra_path, rb_path, canonical_marks)
            stamp = "20260101T000000Z"
            blend = runs.blend_vaults(home, ra_path, rb_path, stamp, reader_home=engine)
            if blend["exit"]:
                raise RuntimeError(f"Sandbox pushout join failed: {blend['stderr'] or blend['stdout']}")
            join_file = blend["result"].split("/")[-1]

            if kind == "rule-b-calibration":
                abl = parameters.get("ablation") or {}
                res = ra.calibrate_rule_b(
                    home,
                    join_file,
                    ra_path,
                    rb_path,
                    engine,
                    rate=float(parameters["rate"]),
                    strip_links=bool(abl.get("strip_links", True)),
                    strip_code=bool(abl.get("strip_code", True)),
                    include_frontmatter=bool(abl.get("include_frontmatter", False)),
                    extra_stopwords=abl.get("extra_stopwords", ()),
                )
                return canonical_result_for(kind, res)

            if kind == "topology-and-spillover":
                abl = parameters.get("ablation") or {}
                scope = parameters.get("scope") or {}
                focus = scope.get("focus") if scope.get("kind") == "neighborhood" else None
                hops = int(scope.get("hops", 2)) if focus else 2
                res = ra.study_research(
                    home,
                    join_file,
                    ra_path,
                    rb_path,
                    engine,
                    focus=focus,
                    hops=hops,
                    strip_links=bool(abl.get("strip_links", True)),
                    strip_code=bool(abl.get("strip_code", True)),
                    include_frontmatter=bool(abl.get("include_frontmatter", False)),
                    extra_stopwords=abl.get("extra_stopwords", ()),
                    alpha_sweep=bool(abl.get("alpha_sweep", True)),
                )
                return canonical_result_for(kind, res)

            if kind == "blind-eval":
                prot = parameters.get("protocol") or {}
                if prot.get("comparator") == "link_model":
                    conn = runs.connect_vaults(home, ra_path, rb_path, stamp, reader_home=engine)
                    if conn["exit"]:
                        raise RuntimeError(f"Sandbox 5-fold connect model failed: {conn['stderr'] or conn['stdout']}")
                analyzed = lab.blend_payload(home, join_file)
                store = ra.BlindEvalStore(Path(td) / "blind_ws")
                params = dict(prot, a="va", b="vb")
                created = store.create_session(
                    home,
                    join_file,
                    ra_path,
                    rb_path,
                    (parameters.get("vault_a_name", "Vault A"), parameters.get("vault_b_name", "Vault B")),
                    engine,
                    analyzed,
                    params,
                )
                marks_in = blind_marks or {}
                for code, mk in marks_in.items():
                    if mk:
                        store.set_mark(created["id"], code, mk)
                unblinded = store.unblind(created["id"])
                return canonical_result_for(kind, unblinded)

    raise ValueError(f"Cannot re-execute unknown analysis kind: {kind!r}")


def compare_code_manifests(recorded_env, current_env):
    """Compare recorded code_manifest against current runtime; return (holds, findings)."""
    findings = []
    if not isinstance(recorded_env, dict) or not isinstance(recorded_env.get("modules"), dict):
        return False, ["Manifest does not include an executable code lock (legacy provenance-only trace)."]
    rec_mods = recorded_env["modules"]
    cur_mods = current_env["modules"]
    changed = sorted(k for k in set(rec_mods) | set(cur_mods) if rec_mods.get(k) != cur_mods.get(k))
    if changed:
        findings.append(
            f"Code digest mismatch across {len(changed)} module(s): {', '.join(changed[:8])}"
            + (f" (+{len(changed) - 8} more)" if len(changed) > 8 else "")
        )
    py_diff = recorded_env.get("python_version") != current_env.get("python_version")
    if py_diff:
        findings.append(
            f"Python version differs (recorded {recorded_env.get('python_version')}, current {current_env.get('python_version')})."
        )
    return len(changed) == 0, findings


def build_scope_table(inputs_ok, code_ok, reproduced, controls_res=None):
    """Exact 6-scope separation matching Tree of Life Cycle (reproducibility.py SCOPES) + negative-control check."""
    rows = [
        dict(
            key="witness",
            scope="Verified from retained witnesses",
            status="established" if (inputs_ok and code_ok) else ("drifted" if inputs_ok and not code_ok else "failed"),
            meaning=f"SHA-256 match on every primary vault file, canonical pair-marks ledger, and all {len(TRACKED_CODE_FILES)} code & pre-run rule modules.",
        ),
        dict(
            key="replay",
            scope="Replayed derived results",
            status="established" if reproduced else "failed",
            meaning="Recorded canonical result_sha256 matches recomputed output bit-for-bit under the frozen parameters.",
        ),
        dict(
            key="regenerate",
            scope="Regenerated from primary inputs",
            status="established" if (inputs_ok and reproduced) else "failed",
            meaning="Unpacked primary notes only into an isolated sandbox (zero prior outputs exposed) and re-ran from scratch.",
        ),
    ]
    if controls_res is not None:
        rows.append(
            dict(
                key="controls",
                scope="Archive & negative-control checks",
                status="established" if controls_res["all_caught"] else "failed",
                meaning=f"{controls_res['caught']}/{controls_res['total']} deliberate corruptions rejected loudly on throwaway copies (missing file, 1-byte flip, tampered summary).",
            )
        )
    rows.extend(
        [
            dict(
                key="implementation",
                scope="Independent implementation",
                status="out_of_scope",
                meaning="Not established by re-running the same codebase; requires a separate clean-room implementation.",
            ),
            dict(
                key="validity",
                scope="Mathematical validity",
                status="out_of_scope",
                meaning="Not established by bit-exact replay; requires domain and methodological review of estimands and assumptions.",
            ),
            dict(
                key="replication",
                scope="Third-party replication",
                status="out_of_scope",
                meaning="Not established by local verification; requires an independent investigator and separate environment.",
            ),
        ]
    )
    return rows


def run_negative_controls(capsule_doc):
    """Challenge the capsule verifier on 3 isolated corrupted copies (never modifying original data)."""
    checks = []
    raw_vaults = capsule_doc.get("vaults") or []
    first_vault = raw_vaults[0] if raw_vaults else None
    first_files = (first_vault.get("files") or {}) if isinstance(first_vault, dict) else {}
    first_rel = sorted(first_files)[0] if first_files else None

    # Control 1: Missing primary input file with old summary left intact
    if first_rel is not None:
        mut = json.loads(json.dumps(capsule_doc))
        del mut["vaults"][0]["files"][first_rel]
        r1 = verify_repro_capsule(mut, run_controls=False)
        caught = (not r1["inputs_hold"]) and (not r1["fully_reproduced"])
        checks.append(
            dict(
                id="missing_primary_file",
                label="Missing primary file (stale summary intact)",
                caught=caught,
                detail=f"Removed {first_rel}; verifier reported inputs_hold={r1['inputs_hold']}, fully_reproduced={r1['fully_reproduced']}.",
            )
        )

        # Control 2: Single-byte perturbation inside primary input file
        mut2 = json.loads(json.dumps(capsule_doc))
        orig_bytes = base64.b64decode(mut2["vaults"][0]["files"][first_rel])
        flipped = bytes([orig_bytes[0] ^ 0x01]) + orig_bytes[1:] if orig_bytes else b"X"
        mut2["vaults"][0]["files"][first_rel] = base64.b64encode(flipped).decode("ascii")
        r2 = verify_repro_capsule(mut2, run_controls=False)
        caught2 = (not r2["inputs_hold"]) and (not r2["fully_reproduced"])
        checks.append(
            dict(
                id="single_byte_perturbation",
                label="1-byte input flip (stale summary intact)",
                caught=caught2,
                detail=f"Flipped 1 byte in {first_rel}; verifier reported inputs_hold={r2['inputs_hold']}, fully_reproduced={r2['fully_reproduced']}.",
            )
        )

    # Control 3: Tampered recorded result_sha256 with ALL primary inputs & marks 100% intact
    # (Proves re-execution detects output divergence even when provenance input hashes still hold!)
    mut3 = json.loads(json.dumps(capsule_doc))
    rec = str(mut3.get("result_sha256") or "0" * 64)
    mut3["result_sha256"] = ("1" if rec[0] != "1" else "2") + rec[1:]
    # Re-seal envelope so ONLY output-reproduction (not envelope mismatch alone) is challenged!
    body3 = {k: v for k, v in mut3.items() if k != "capsule_sha256"}
    mut3["capsule_sha256"] = canonical_sha256(body3)
    r3 = verify_repro_capsule(mut3, run_controls=False)
    caught3 = r3["inputs_hold"] and (not r3["reproduced"]) and (not r3["fully_reproduced"])
    checks.append(
        dict(
            id="tampered_result_summary",
            label="Tampered output digest with intact primary inputs",
            caught=caught3,
            detail=f"Inputs held ({r3['inputs_hold']}), re-execution caught output divergence (reproduced={r3['reproduced']}).",
        )
    )

    return dict(
        all_caught=bool(checks) and all(c["caught"] for c in checks),
        caught=sum(1 for c in checks if c["caught"]),
        total=len(checks),
        checks=checks,
    )


def verify_repro_capsule(capsule_doc, run_controls=False):
    """Unpack a self-contained .repro.json capsule into an isolated sandbox, re-execute, and verify bit-for-bit."""
    if not isinstance(capsule_doc, dict) or capsule_doc.get("schema") != REPRO_CAPSULE_SCHEMA:
        raise ValueError(f"Expected a self-contained Callosum reproducibility capsule ({REPRO_CAPSULE_SCHEMA}).")

    findings = []
    check_copy = {k: v for k, v in capsule_doc.items() if k != "capsule_sha256"}
    expected_cap_sha = canonical_sha256(check_copy)
    manifest_ok = capsule_doc.get("capsule_sha256") == expected_cap_sha
    if not manifest_ok:
        findings.append("Capsule SHA-256 envelope mismatch (file was edited after export).")

    cur_env = code_manifest()
    code_holds, code_findings = compare_code_manifests(capsule_doc.get("environment"), cur_env)
    findings.extend(code_findings)

    raw_vaults = capsule_doc.get("vaults")
    if not isinstance(raw_vaults, list) or not raw_vaults:
        raise ValueError("Reproducibility capsule contains no embedded input vaults.")

    canonical_marks = capsule_doc.get("canonical_marks", [])
    marks_sha = canonical_sha256(canonical_marks)
    marks_ok = marks_sha == capsule_doc.get("marks_sha256", canonical_sha256([]))
    if not marks_ok:
        findings.append("Embedded pair marks SHA-256 does not match capsule marks_sha256.")

    input_checks = []
    inputs_ok = marks_ok
    reproduced = False
    recomputed_sha = None
    reexec_error = None

    with tempfile.TemporaryDirectory(prefix="callosum_cap_") as td:
        vault_roots = []
        for idx, v in enumerate(raw_vaults):
            vdir = Path(td) / f"vault_{idx}"
            try:
                fp = materialize_vault_tree(vdir, v.get("files"), v.get("tree_sha256"))
                input_checks.append(
                    dict(
                        name=v.get("name", f"Vault {idx + 1}"),
                        status="holds",
                        expected_sha256=v.get("tree_sha256"),
                        current_sha256=fp["tree_sha256"],
                        files=fp["files"],
                    )
                )
                vault_roots.append(vdir)
            except Exception as exc:
                inputs_ok = False
                findings.append(f"Embedded vault “{v.get('name', idx)}” failed integrity check: {exc}")
                input_checks.append(dict(name=v.get("name", f"Vault {idx + 1}"), status="corrupted"))

        if inputs_ok and len(vault_roots) == len(raw_vaults):
            try:
                recomputed = reexecute_analysis(
                    capsule_doc.get("kind"),
                    vault_roots,
                    capsule_doc.get("parameters") or {},
                    canonical_marks=canonical_marks,
                    blind_marks=capsule_doc.get("blind_marks"),
                )
                recomputed_sha = canonical_sha256(recomputed)
                reproduced = recomputed_sha == capsule_doc.get("result_sha256")
                if not reproduced:
                    findings.append(
                        f"Re-executed output SHA-256 diverged (expected {str(capsule_doc.get('result_sha256'))[:16]}…, "
                        f"recomputed {recomputed_sha[:16]}…)."
                    )
            except Exception as exc:
                reexec_error = str(exc)
                findings.append(f"Sandboxed re-execution failed: {exc}")

    controls_res = run_negative_controls(capsule_doc) if (run_controls and manifest_ok and inputs_ok and reproduced) else None
    if controls_res is not None and not controls_res["all_caught"]:
        findings.append("One or more negative-control corruption checks were not caught.")

    fully = bool(manifest_ok and inputs_ok and reproduced and (controls_res is None or controls_res["all_caught"]))
    return dict(
        mode="capsule",
        holds=fully,
        fully_reproduced=fully,
        manifest_holds=manifest_ok,
        code_holds=code_holds,
        inputs_hold=inputs_ok,
        reproduced=reproduced,
        negative_controls=controls_res,
        scope_table=build_scope_table(inputs_ok, code_holds, reproduced, controls_res),
        kind=capsule_doc.get("kind"),
        written=capsule_doc.get("written"),
        recorded_environment=capsule_doc.get("environment"),
        current_environment=cur_env,
        result_sha256=capsule_doc.get("result_sha256"),
        recorded_result_sha256=capsule_doc.get("result_sha256"),
        recomputed_result_sha256=recomputed_sha,
        reexec_error=reexec_error,
        inputs=input_checks,
        findings=findings,
    )


def build_repro_capsule(kind, vaults_meta, folder_fn, parameters, canonical_payload, canonical_marks=(), blind_marks=None):
    """Build a complete self-contained .repro.json capsule (vault bytes + PLAN.json inventory + marks + code lock + digest)."""
    env = code_manifest()
    vault_blocks = []
    evidence_plan = []
    for idx, vm in enumerate(vaults_meta):
        root = folder_fn(vm)
        ser = serialize_vault_tree(root)
        prefix = f"vault_{idx}"
        vault_blocks.append(
            dict(
                id=vm["id"],
                name=vm["name"],
                kind=vm["kind"],
                tree_sha256=ser["fingerprint"]["tree_sha256"],
                file_count=ser["fingerprint"]["files"],
                bytes=ser["fingerprint"]["bytes"],
                files=ser["files"],
            )
        )
        for item in ser["inventory"]:
            rel_path = f"{prefix}/{item['path']}"
            evidence_plan.append(
                dict(
                    id=rel_path,
                    path=rel_path,
                    bytes=item["bytes"],
                    sha256=item["sha256"],
                )
            )
    payload_bytes = canonical_json_bytes(canonical_payload)
    result_sha = hashlib.sha256(payload_bytes).hexdigest()
    marks_list = list(canonical_marks or [])
    capsule = dict(
        schema=REPRO_CAPSULE_SCHEMA,
        kind=kind,
        written=records.now(),
        by="Callosum · Research",
        environment=env,
        parameters=parameters,
        canonical_marks=marks_list,
        marks_sha256=canonical_sha256(marks_list),
        vaults=vault_blocks,
        evidence_inventory=evidence_plan,
        result_sha256=result_sha,
        result_bytes=len(payload_bytes),
    )
    if blind_marks is not None:
        capsule["blind_marks"] = dict(blind_marks)
    capsule["capsule_sha256"] = canonical_sha256(capsule)
    return capsule

