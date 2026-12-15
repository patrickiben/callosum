"""Comprehensive unit and known-answer tests for Callosum · Research Python backend."""

import json
import math
from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "research_app"), str(ROOT / "toolkit_app"), str(ROOT / "crossfield")]

import graph_diagnostics as gd  # noqa: E402
import lenses  # noqa: E402
import research_analysis as ra  # noqa: E402
import research_io as rio  # noqa: E402
import research_studio as rstudio  # noqa: E402
import studio  # noqa: E402


def require(cond, msg):
    if not cond:
        raise AssertionError(msg)


def test_hand_worked_graph_algorithms():
    # Directed graph: 0 -> 1 -> 2 -> 0 (3-cycle) plus bridge 2 -> 3 -> 4 (tail, 4 is dangling sink)
    out_adj = [[1], [2], [0, 3], [4], []]
    uadj_sets = [{1, 2}, {0, 2}, {0, 1, 3}, {2, 4}, {3}]
    uadj = [sorted(s) for s in uadj_sets]

    wccs, _ = gd._wcc(5, uadj)
    require(len(wccs) == 1 and wccs[0] == [0, 1, 2, 3, 4], f"WCC mismatch: {wccs}")

    sccs, scc_sz = gd._tarjan_scc(5, out_adj)
    require(sccs[0] == [0, 1, 2] and scc_sz == [3, 3, 3, 1, 1], f"Tarjan SCC mismatch: {sccs}, {scc_sz}")

    is_ap, bridges = gd._articulation_and_bridges(5, uadj)
    # Removing 2 disconnects {3,4} from {0,1}; removing 3 disconnects {4}; bridges are (2,3) and (3,4).
    require(is_ap == [False, False, True, True, False], f"Articulation points mismatch: {is_ap}")
    require(bridges == [(2, 3), (3, 4)], f"Bridges mismatch: {bridges}")

    pr, meta = gd.pagerank(5, out_adj, damping=0.85, tol=1e-12)
    require(meta["converged"] and meta["l1_residual"] < 1e-12, f"PageRank did not converge: {meta}")
    require(abs(sum(pr) - 1.0) < 1e-12, f"PageRank mass error: {sum(pr)}")

    # Hand-worked undirected betweenness on 5-node graph:
    # Node 2 lies on all paths between {0,1} (2 nodes) and {3,4} (2 nodes): 2*2 = 4 shortest paths out of C(4,2)=6 -> 4/6 = 2/3.
    # Node 3 lies on all paths between {0,1,2} (3 nodes) and {4} (1 node): 3*1 = 3 shortest paths out of 6 -> 3/6 = 1/2.
    btw_u = gd.brandes_betweenness(5, uadj, directed=False)
    require(math.isclose(btw_u[2], 4.0 / 6.0, rel_tol=1e-12), f"Undirected betweenness[2] != 2/3: {btw_u}")
    require(math.isclose(btw_u[3], 3.0 / 6.0, rel_tol=1e-12), f"Undirected betweenness[3] != 1/2: {btw_u}")
    require(btw_u[0] == 0.0 and btw_u[1] == 0.0 and btw_u[4] == 0.0, f"Leaf/triangle betweenness != 0: {btw_u}")

    # Hand-worked directed betweenness on 0 -> 1 -> 2 -> 0, 2 -> 3 -> 4 (denom = 4*3 = 12):
    # Shortest directed paths passing strictly through vertex 2:
    # (0->3), (0->4), (1->0), (1->3), (1->4) => 5 ordered pairs -> 5 / 12.
    btw_d = gd.brandes_betweenness(5, out_adj, directed=True)
    require(math.isclose(btw_d[2], 5.0 / 12.0, rel_tol=1e-12), f"Directed betweenness[2] != 5/12: {btw_d}")

    local_c, tri, trans, _ = gd.clustering_and_triangles(5, uadj_sets)
    require(tri == 1, f"Triangle count != 1: {tri}")
    # Open wedges: deg(0)=2 -> 1, deg(1)=2 -> 1, deg(2)=3 -> 3, deg(3)=2 -> 1, deg(4)=1 -> 0 => total 6 wedges, 3 closed -> transitivity = 0.5
    require(math.isclose(trans, 0.5, rel_tol=1e-12), f"Transitivity != 0.5: {trans}")
    require(math.isclose(local_c[0], 1.0) and math.isclose(local_c[2], 1.0 / 3.0), f"Local clustering: {local_c}")


def test_io_and_frontmatter_and_xxe():
    bib = """
    @article{zomorodian2005,
      author = {Afra Zomorodian and Gunnar Carlsson},
      title = {Computing {Persistent} Homology},
      journal = {Discrete & Computational Geometry},
      year = {2005},
      keywords = {persistence; homology}
    }
    @article{karrer2011,
      author = {Brian Karrer and Mark Newman},
      title = {Stochastic blockmodels and community structure in networks},
      journal = {Physical Review E},
      year = {2005},
      keywords = {blockmodels; networks}
    }
    """
    parsed_bib = rio.parse_bibtex(bib)
    require(parsed_bib["entries"] == 2 and parsed_bib["hubs"] >= 4, f"BibTeX parse mismatch: {parsed_bib}")

    ris = """TY  - JOUR
TI  - Measuring Financial Asset Return and Volatility Spillovers
AU  - Diebold, Francis X.
AU  - Yilmaz, Kamil
JO  - Economic Journal
PY  - 2009/01/01
KW  - spillover; variance decomposition
ER  - 
"""
    parsed_ris = rio.parse_ris(ris)
    require(parsed_ris["entries"] == 1 and len(parsed_ris["notes"]) >= 4, f"RIS parse mismatch: {parsed_ris}")

    # Unsafe XXE GraphML must fail loud
    xxe = '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><graphml/>'
    failed_xxe = False
    try:
        rio.parse_graphml(xxe)
    except ValueError:
        failed_xxe = True
    require(failed_xxe, "XXE DOCTYPE was not rejected!")

    # LaTeX escaping check
    tex = rio.format_latex_table("Test 50% & $1 #tag_1", "tab:t", ["A_1", "B%"], "lr", [["x & y", "100%"]])
    require(r"50\% \& \$1 \#tag\_1" in tex and r"x \& y & 100\% \\" in tex, f"LaTeX escape failed:\n{tex}")


def test_end_to_end_research_studio():
    with tempfile.TemporaryDirectory() as tmp:
        ws = rstudio.ResearchStudio(tmp)

        # 1. Research benchmark loads 2 vaults (14 + 15 = 29 notes, 3 shared anchors -> 26 joined topics)
        ex = ws.action("research-example", {}, None)
        require(len(ex) == 2, f"Expected 2 benchmark vaults, got {ex}")
        id_a, id_b = ex[0]["id"], ex[1]["id"]

        # 2. Diagnostics verifies raw YAML frontmatter even when keys repeat values across notes
        diag_a = ws.action("diagnostics", {"id": id_a}, None)
        fm_map = {x["key"]: x["count"] for x in diag_a["frontmatter_keys"]}
        require(fm_map.get("area") == 14 and fm_map.get("year") == 14 and fm_map.get("layer") == 14, f"Raw frontmatter undercounted: {fm_map}")
        require(diag_a["trace"]["schema"] == "callosum-trace/1", "Missing trace on diagnostics")

        # Verify trace holds before modification
        ver_ok = ws.action("verify-trace", {"trace": diag_a["trace"]}, None)
        require(ver_ok["holds"] is True and not ver_ok["findings"], f"Trace should hold: {ver_ok}")

        # 3. Export formats (GraphML, JSON-LD, CSV, BibTeX, LaTeX) + round-trip GraphML & JSON-LD import
        for fmt in ("graphml", "jsonld", "csv_nodes", "csv_edges", "bibtex", "latex"):
            exp = ws.action("export-graph", {"id": id_a, "format": fmt}, None)
            require(len(exp["content"]) > 80, f"Empty export for {fmt}")
            if fmt in ("graphml", "jsonld"):
                imp = ws.action("import-graph", {"format": fmt, "text": exp["content"], "name": f"RT {fmt}"}, None)
                require(imp["brain"]["count"] == 14, f"Round-trip {fmt} count mismatch: {imp}")

        # CSV edge list import + snapshot diff
        csv_imp = ws.action(
            "import-graph",
            {"format": "csv", "name": "CSV Graph", "text": "source,target\nAlpha,Beta\nBeta,Gamma\nGamma,Alpha\n"},
            None,
        )
        require(csv_imp["brain"]["count"] == 3, f"CSV import mismatch: {csv_imp}")
        diff_res = ws.action("diff-vaults", {"a": id_a, "b": id_b}, None)
        require(diff_res["counts"]["added_notes"] == 12 and diff_res["counts"]["removed_notes"] == 11, f"Diff counts: {diff_res['counts']}")
        require(r"\toprule" in diff_res["latex"], "Diff missing LaTeX export")

        # 4. Compare + 0-ULP agreement with lenses.study under default preprocessing + 9-point alpha sweep
        comp = ws.action("analyze", {"a": id_a, "b": id_b, "mode": "compare"}, None)
        require(len(comp["glue"]) == 3, f"Expected 3 shared anchors, got {len(comp['glue'])}")

        home, path_a, path_b = ws.pair({"a": id_a, "b": id_b})
        ref_study = lenses.study(home, comp["file"], path_a, path_b, studio.ENGINE, strip_links=True)
        res_study = ws.action(
            "methods-research",
            {
                "a": id_a,
                "b": id_b,
                "file": comp["file"],
                "strip_links": True,
                "strip_code": True,
                "include_frontmatter": False,
                "extra_stopwords": "",
                "alpha_sweep": True,
            },
            None,
        )
        require(res_study["rms"] == ref_study["rms"], f"0-ULP RMS mismatch: {res_study['rms']} vs {ref_study['rms']}")
        require(res_study["rho"] == ref_study["rho"], f"0-ULP rho mismatch: {res_study['rho']} vs {ref_study['rho']}")
        require(res_study["native"] == ref_study["native"], "0-ULP bottleneck mismatch")
        require(len(res_study["scenarios"]) == 9, f"Expected 9-point alpha sweep, got {list(res_study['scenarios'])}")

        # Ablation toggle changes TF-IDF weights deterministically
        abl_study = ws.action(
            "methods-research",
            {
                "a": id_a,
                "b": id_b,
                "file": comp["file"],
                "strip_links": False,
                "strip_code": True,
                "include_frontmatter": True,
                "extra_stopwords": "network,networks,graph",
                "alpha_sweep": False,
            },
            None,
        )
        require(abl_study["rms"] != res_study["rms"] and len(abl_study["scenarios"]) == 3, "Ablation flags had no effect!")

        # 5. Rule B within-vault far-apart calibration
        rb = ws.action("rule-b", {"a": id_a, "b": id_b, "file": comp["file"], "rate": 0.05}, None)
        require(rb["null_distribution"]["far_pairs_total"] >= 50, f"Expected >=50 far-apart pairs: {rb['null_distribution']}")
        require(0.0 < rb["cutoff"] <= 1.0, f"Invalid Rule B cutoff: {rb['cutoff']}")

        # 6. Strict Blinded Pair Evaluation (information barrier + Fisher + post-unblind lock)
        blind = ws.action(
            "blind-create",
            {
                "a": id_a,
                "b": id_b,
                "file": comp["file"],
                "comparator": "ra",
                "bar_mode": "rule_b",
                "rule_b_rate": 0.10,
                "alpha": 0.05,
                "min_marked_per_arm": 2,
                "min_yes_and_no_for_curve": 2,
                "random_seed": "seed-r1",
                "shuffle_seed": "seed-s1",
            },
            None,
        )
        require(blind["status"] == "blinding" and blind["total_items"] >= 4, f"Blind create unexpected: {blind}")
        # CRITICAL: confirm zero score/arm leakage while blinding!
        raw_json = json.dumps(blind)
        for forbidden_key in ('"arm":', '"model_score":', '"tfidf_score":', '"secret_key":', '"arm_counts":'):
            require(forbidden_key not in raw_json, f"INFORMATION LEAK IN BLINDING MODE: {forbidden_key}")

        # Mark all items deterministically and unblind
        sid = blind["id"]
        choices = ("same", "connected", "no")
        for idx, it in enumerate(blind["items"]):
            ws.action("blind-mark", {"id": sid, "code": it["code"], "mark": choices[idx % 3]}, None)
        unblinded = ws.action("blind-unblind", {"id": sid}, None)
        require(unblinded["status"] == "unblinded" and "evaluation" in unblinded, "Unblind missing evaluation")
        require("arm" in unblinded["items"][0] and r"\toprule" in unblinded["latex_export"], "Unblind missing key/LaTeX")

        # Post-unblind edits MUST fail loud!
        locked_ok = False
        try:
            ws.action("blind-mark", {"id": sid, "code": blind["items"][0]["code"], "mark": "no"}, None)
        except ValueError:
            locked_ok = True
        require(locked_ok, "Post-unblind mark modification was not blocked!")

        # 7. Modify a note in Vault A and confirm provenance trace detects exact drift!
        notes_a = ws.action("notes", {"id": id_a}, None)
        cur_note = ws.action("note", {"id": id_a, "file": notes_a[0]["file"]}, None)
        ws.action(
            "edit-note",
            {
                "id": id_a,
                "file": cur_note["file"],
                "title": cur_note["title"],
                "body": "Edited content.",
                "hash": cur_note["hash"],
            },
            None,
        )
        ver_changed = ws.action("verify-trace", {"trace": diag_a["trace"]}, None)
        require(ver_changed["holds"] is False and len(ver_changed["findings"]) == 1, f"Trace failed to detect vault edit: {ver_changed}")


def test_adversarial_edge_cases():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        # 1. 0-note, 1-note self-loop, and DFS-root articulation star graph
        v0 = td / "v0"
        v0.mkdir()
        d0 = gd.analyze_vault(v0, studio.ENGINE)
        require(d0["summary"]["notes"] == 0 and d0["summary"]["pagerank_meta"]["converged"], "Empty vault failed")

        v1 = td / "v1"
        v1.mkdir()
        (v1 / "Solo.md").write_text("Self [[Solo]]", encoding="utf-8")
        d1 = gd.analyze_vault(v1, studio.ENGINE)
        require(d1["summary"]["notes"] == 1 and d1["summary"]["self_loops"] == 1 and d1["nodes"][0]["betweenness"] == 0.0, "1-note vault failed")

        vstar = td / "vstar"
        vstar.mkdir()
        (vstar / "A.md").write_text("[[B]] [[C]] [[D]]", encoding="utf-8")
        for leaf in ("B", "C", "D"):
            (vstar / f"{leaf}.md").write_text("leaf", encoding="utf-8")
        ds = gd.analyze_vault(vstar, studio.ENGINE)
        require(ds["articulation_points"] == ["A"] and ds["summary"]["bridge_count"] == 3, f"Star AP/bridges wrong: {ds['articulation_points']}")
        row_a = next(r for r in ds["nodes"] if r["title"] == "A")
        require(math.isclose(row_a["betweenness"], 1.0, abs_tol=1e-12), f"Star undirected Btw wrong: {row_a['betweenness']}")
        require(math.isclose(row_a["directed_betweenness"], 0.0, abs_tol=1e-12), f"Star directed Btw wrong: {row_a['directed_betweenness']}")

        # 2. Symmetric subdirectory duplicate-title diffing
        va = td / "va"
        (va / "sub1").mkdir(parents=True)
        (va / "sub2").mkdir(parents=True)
        (va / "sub1" / "Notes.md").write_text("version from sub1", encoding="utf-8")
        (va / "sub2" / "Notes.md").write_text("version from sub2", encoding="utf-8")
        vb = td / "vb"
        (vb / "sub2").mkdir(parents=True)
        (vb / "sub2" / "Notes.md").write_text("version from sub2", encoding="utf-8")
        diff = gd.diff_vaults(va, vb, studio.ENGINE)
        require(
            diff["counts"]["removed_notes"] == 1
            and diff["counts"]["unchanged_notes"] == 1
            and diff["counts"]["modified_notes"] == 0
            and diff["removed_notes"] == ["Notes (sub1/Notes.md)"],
            f"Duplicate-title diff regression: {diff['counts']} {diff['removed_notes']}",
        )

        # 3. BibTeX escaped backslash parity + GraphML XML-1.0 control-char sanitization
        pb = rio.parse_bibtex("@article{k1,\n  title = {Trailing backslash \\\\},\n  author = {Doe, Jane}\n}\n")
        require(pb["entries"] == 1, "BibTeX backslash parity failed")
        vctrl = td / "vctrl"
        vctrl.mkdir()
        (vctrl / "Clean.md").write_text("---\ntitle: Good\x07Title\n---\nBody", encoding="utf-8")
        gml = rio.export_vault(vctrl, "Ctrl", studio.ENGINE, "graphml")
        require("\x07" not in gml["content"], "Control char leaked into GraphML XML")
        rio.parse_graphml(gml["content"])

        # 4. Empty-inputs trace rejection + swapped-order Rule B rejection + link_model blind-create + bool/NaN guards
        ws = rstudio.ResearchStudio(td / "ws")
        empty_trace = {
            "schema": "callosum-trace/1",
            "kind": "fake",
            "written": "2026-01-01",
            "inputs": [],
            "parameters": {},
            "result_sha256": "0" * 64,
        }
        import hashlib
        empty_trace["trace_sha256"] = hashlib.sha256(
            json.dumps(empty_trace, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        require(ws.verify_trace_manifest(empty_trace)["holds"] is False, "Empty-inputs trace must not hold")

        ex = ws.action("research-example", {}, None)
        id_a, id_b = ex[0]["id"], ex[1]["id"]
        an_ab = ws.action("analyze", {"a": id_a, "b": id_b, "mode": "compare"}, None)
        swapped_blocked = False
        try:
            ws.action("rule-b", {"a": id_b, "b": id_a, "file": an_ab["file"], "rate": 0.05}, None)
        except ValueError:
            swapped_blocked = True
        require(swapped_blocked, "Swapped vault order was not rejected by rule-b")

        for bad_req in (
            ("rule-b", {"a": id_a, "b": id_b, "file": an_ab["file"], "rate": True}),
            ("rule-b", {"a": id_a, "b": id_b, "file": an_ab["file"], "rate": float("nan")}),
            ("blind-create", {"a": id_a, "b": id_b, "file": an_ab["file"], "alpha": float("nan")}),
            ("blind-create", {"a": id_a, "b": id_b, "file": an_ab["file"], "min_marked_per_arm": True}),
        ):
            bad_caught = False
            try:
                ws.action(bad_req[0], bad_req[1], None)
            except ValueError:
                bad_caught = True
            require(bad_caught, f"Bad numeric/bool input not rejected: {bad_req}")

        # link_model blind-create directly after compare-only analyze must auto-fit 5-fold connect model
        bl_lm = ws.action(
            "blind-create",
            {
                "a": id_a,
                "b": id_b,
                "file": an_ab["file"],
                "comparator": "link_model",
                "bar_mode": "rule_b",
                "rule_b_rate": 0.10,
            },
            None,
        )
        require(bl_lm["status"] == "blinding" and bl_lm["total_items"] > 0, "link_model blind-create failed")


def test_reproducibility_capsules_and_controls():
    import subprocess
    import research_repro as rrepro

    # 1. Live 6-suite known-answer self-tests + 26-module code lock
    st = rrepro.run_live_selftests()
    require(st["all_passed"] and st["passed_count"] == 6, f"Live self-tests failed: {st}")
    require(st["environment"]["module_count"] == 26, f"Expected 26 tracked modules, got {st['environment']['module_count']}")

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        ws = rstudio.ResearchStudio(td / "ws")
        ex = ws.action("research-example", {}, None)
        id_a, id_b = ex[0]["id"], ex[1]["id"]
        an = ws.action("analyze", {"a": id_a, "b": id_b, "mode": "compare"}, None)

        # 2. Diagnostics & Diff capsules + negative controls
        for kind, req in (
            ("diagnostics", {"kind": "diagnostics", "id": id_a}),
            ("vault-diff", {"kind": "vault-diff", "a": id_a, "b": id_b}),
        ):
            cap = ws.action("export-capsule", req, None)
            ver = ws.action("verify-repro", {"doc": cap, "run_controls": True}, None)
            require(
                ver["fully_reproduced"]
                and ver["code_holds"]
                and ver["inputs_hold"]
                and ver["reproduced"]
                and ver["negative_controls"]["all_caught"]
                and ver["negative_controls"]["caught"] == 3,
                f"{kind} capsule failed verification: {ver}",
            )

        # 3. Rule B trace re-execution + canonical marks drift detection
        rb = ws.action("rule-b", {"a": id_a, "b": id_b, "file": an["file"], "rate": 0.05}, None)
        vt_ok = ws.action("verify-repro", {"doc": rb["trace"]}, None)
        require(vt_ok["fully_reproduced"] and vt_ok["reproduced"] and vt_ok["code_holds"], f"Workspace trace failed: {vt_ok}")
        ws.action("mark", {"a": id_a, "b": id_b, "file": an["file"], "i": 0, "j": 0, "mark": "related"}, None)
        vt_drift = ws.action("verify-repro", {"doc": rb["trace"]}, None)
        require(not vt_drift["inputs_hold"] and any("marks" in f.lower() for f in vt_drift["findings"]), f"Marks drift missed: {vt_drift}")

        # 4. Topology capsule WITH canonical pair mark + Blind-Eval capsule + CLI verifier + empty-workspace import
        an2 = ws.action("analyze", {"a": id_a, "b": id_b, "mode": "compare"}, None)
        cap_top = ws.action(
            "export-capsule",
            {"kind": "topology-and-spillover", "a": id_a, "b": id_b, "file": an2["file"], "alpha_sweep": True},
            None,
        )
        require(len(cap_top["canonical_marks"]) == 1 and len(cap_top["evidence_inventory"]) == 29, "Bad topology capsule inventory")
        v_top = ws.action("verify-repro", {"doc": cap_top, "run_controls": True}, None)
        require(v_top["fully_reproduced"] and v_top["negative_controls"]["all_caught"], f"Topology capsule failed: {v_top}")

        bl = ws.action(
            "blind-create",
            {"a": id_a, "b": id_b, "file": an2["file"], "comparator": "ra", "bar_mode": "rule_b", "rule_b_rate": 0.10},
            None,
        )
        for idx, it in enumerate(bl["items"][:6]):
            ws.action("blind-mark", {"id": bl["id"], "code": it["code"], "mark": "connected" if idx % 2 == 0 else "no"}, None)
        ws.action("blind-unblind", {"id": bl["id"]}, None)
        cap_bl = ws.action("export-capsule", {"kind": "blind-eval", "id": bl["id"]}, None)
        v_bl = ws.action("verify-repro", {"doc": cap_bl, "run_controls": True}, None)
        require(v_bl["fully_reproduced"] and v_bl["negative_controls"]["all_caught"], f"Blind capsule failed: {v_bl}")

        cap_file = td / "topology.repro.json"
        cap_file.write_text(json.dumps(cap_top), encoding="utf-8")
        clean_dir = td / "clean_extract"
        cli = subprocess.run(
            [sys.executable, "-IB", str(ROOT / "verification/reproduce_capsule.py"), str(cap_file), "--extract-clean", str(clean_dir)],
            capture_output=True,
            text=True,
        )
        require(cli.returncode == 0 and "FULLY REPRODUCED" in cli.stdout and (clean_dir / "PLAN.json").is_file(), cli.stdout + cli.stderr)

        bad_file = td / "bad.repro.json"
        bad_file.write_text(json.dumps(dict(cap_top, result_sha256="0" * 64)), encoding="utf-8")
        bad_extract = td / "bad_extract"
        cli_bad = subprocess.run(
            [
                sys.executable,
                "-IB",
                str(ROOT / "verification/reproduce_capsule.py"),
                str(bad_file),
                "--extract-clean",
                str(bad_extract),
            ],
            capture_output=True,
            text=True,
        )
        require(
            cli_bad.returncode == 1 and not bad_extract.exists(),
            f"CLI accepted or extracted tampered capsule: {cli_bad.stdout} / {cli_bad.stderr}",
        )

        ws_empty = rstudio.ResearchStudio(td / "ws_empty")
        imp = ws_empty.action("import-capsule-vaults", {"doc": cap_top}, None)
        require(
            len(imp["imported"]) == 2 and imp["imported"][0]["tree_sha256"] == cap_top["vaults"][0]["tree_sha256"],
            "import-capsule-vaults did not preserve exact tree_sha256",
        )


def test_stage2_lifecycle_and_promorph():
    import base64

    with tempfile.TemporaryDirectory() as tmp:
        ws = rstudio.ResearchStudio(Path(tmp))
        # 1. Fictional walkthrough + chain check
        ex = ws.action("lc-example", {}, None)
        require(ex["chain"]["valid"] and len(ex["nodes"]) == 5 and len(ex["events"]) == 6, "Bad fictional walkthrough")

        # 2. ProMorph problem -> PM org hierarchy with chained final Red-Team gate
        pm = ws.action(
            "lc-promorph",
            {
                "problem": "Prove 7D spectral gap",
                "goal": "Verified lower bound",
                "subtasks": (
                    "Audit boundary terms | Data Steward | Verified JSON | Source\n"
                    "Lock analytic lemma | Scope Architect | Written proof | Decision\n"
                    "Run interval cert | Execution Engineer | Certified log | Run\n"
                    "Final sign-off | Red-Team Reviewer | Independent pass | Check"
                ),
                "chain_gate": True,
            },
            None,
        )
        pid = pm["project"]
        require(len(pm["nodes"]) == 5 and len(pm["promorph_created"]) == 4, f"ProMorph count mismatch: {pm['nodes']}")
        final_id = pm["promorph_created"][-1]
        final_node = next(n for n in pm["nodes"] if n["id"] == final_id)
        require(
            final_node["promorph_view"]["role"] == "Red-Team Reviewer"
            and set(final_node["parents"]) == set(pm["promorph_created"][:3]),
            f"ProMorph final gate parents wrong: {final_node}",
        )

        # Recursive subtask decomposition inside the exact same tree
        sub_target = pm["promorph_created"][2]
        pm2 = ws.action(
            "lc-promorph",
            {
                "project": pid,
                "parent": sub_target,
                "subtasks": "Edge panel check | Boundary Specialist | Edge proof | Run\nBulk check | Bulk Engineer | Bulk proof | Run",
                "chain_gate": False,
            },
            None,
        )
        require(len(pm2["nodes"]) == 7, "Recursive ProMorph decomposition failed")
        roster = ws.action("lc-promorph-roster", {"project": pid}, None)
        require("Red-Team Reviewer" in roster["markdown"] and "Boundary Specialist" in roster["markdown"], "Roster missing roles")

        # 3. Per-step 4-stage Reproducibility + Checked gate enforcement + live tamper Evidence Hold
        edge_id = pm2["promorph_created"][0]
        ws.action(
            "lc-repro",
            {
                "project": pid,
                "target": edge_id,
                "phase": "plan",
                "reviewer": "Pat",
                "claim": "Edge panel > 0",
                "contract": "lb > 0",
                "design": "1 panel",
                "recipe": "interval cert",
                "census": "edge.json | edge",
            },
            None,
        )
        # Checked must be REFUSED while openEvidence exists
        refused = False
        try:
            ws.action(
                "lc-check",
                {
                    "project": pid,
                    "target": edge_id,
                    "outcome": "verified",
                    "reviewer": "Pat",
                    "test": "t",
                    "evidence": "e",
                    "finding": "f",
                    "limitations": "l",
                    "change": "keep",
                },
                None,
            )
        except ValueError:
            refused = True
        require(refused, "Checked was allowed while openEvidence was unfinished!")

        ws.action(
            "lc-repro",
            {
                "project": pid,
                "target": edge_id,
                "phase": "capture",
                "reviewer": "Pat",
                "authorized": True,
                "files": [{"path": "edge.json", "content": base64.b64encode(b'{"lb":1.25}\n').decode()}],
            },
            None,
        )
        ws.action("lc-repro", {"project": pid, "target": edge_id, "phase": "test", "reviewer": "Pat"}, None)
        ws.action(
            "lc-repro",
            {
                "project": pid,
                "target": edge_id,
                "phase": "review",
                "reviewer": "Pat",
                "isolated": True,
                "regenerate": "supported",
                "replay": "supported",
                "witness": "supported",
                "clean": "fresh tmp",
                "positive": "lb=1.25",
                "negative": "flipped=-1.25",
                "limits": "single panel",
            },
            None,
        )
        checked_proj = ws.action(
            "lc-check",
            {
                "project": pid,
                "target": edge_id,
                "outcome": "verified",
                "reviewer": "Pat",
                "test": "clean run",
                "evidence": "edge.json",
                "finding": "lb=1.25 holds",
                "limitations": "single panel",
                "change": "keep",
            },
            None,
        )
        edge_node = next(n for n in checked_proj["nodes"] if n["id"] == edge_id)
        require(edge_node["status"] == "Checked", f"Expected Checked, got {edge_node['status']}")

        # Corrupt retained evidence file on disk -> live audit must trigger automatic Evidence Hold (Issue)
        run_id = edge_node["repro"]["copy"]["run"]
        ev_file = Path(tmp) / "lifecycle_evidence" / pid / run_id / "edge.json"
        ev_file.write_bytes(b'{"lb":9.99}\n')
        audited = ws.action("lc-get", {"project": pid}, None)
        edge_after = next(n for n in audited["nodes"] if n["id"] == edge_id)
        require(edge_after["status"] == "Issue" and bool(edge_after["repro"]["failure"]), "Live archive tamper did not trigger Evidence Hold!")

        # 4. Handoff -> Return -> must refuse Checked until Release -> Checked
        hf = ws.action(
            "lc-handoff",
            {"project": pid, "target": sub_target, "recipient": "Codex", "question": "Check bulk", "acceptance": "PASS"},
            None,
        )
        hf_id = hf["created_handoff"]["id"]
        ret = ws.action(
            "lc-record",
            {"project": pid, "parents": [hf_id], "replyTo": hf_id, "kind": "Result", "title": "Bulk return", "notes": "OK"},
            None,
        )
        ret_id = ret["nodes"][-1]["id"]
        refused_hf = False
        try:
            ws.action(
                "lc-check",
                {
                    "project": pid,
                    "target": ret_id,
                    "outcome": "verified",
                    "reviewer": "Pat",
                    "test": "t",
                    "evidence": "e",
                    "finding": "f",
                    "limitations": "l",
                    "change": "keep",
                },
                None,
            )
        except ValueError:
            refused_hf = True
        require(refused_hf, "Return was marked Checked before handoff release!")
        ws.action("lc-release", {"project": pid, "target": hf_id, "reviewer": "Pat", "reason": "Stopped"}, None)
        ret_ok = ws.action(
            "lc-check",
            {
                "project": pid,
                "target": ret_id,
                "outcome": "verified",
                "reviewer": "Pat",
                "test": "rechecked",
                "evidence": "diff",
                "finding": "clean",
                "limitations": "scoped",
                "change": "accept",
            },
            None,
        )
        require(next(n for n in ret_ok["nodes"] if n["id"] == ret_id)["status"] == "Checked", "Released return did not check")

        # 5. Stage 3 brief + anonymized structure export
        s3 = ws.action("lc-export", {"project": pid, "kind": "stage3", "target": ret_id}, None)
        require("Stage 3 Brief" in s3["markdown"] and s3["json"]["schema"] == "callosum-stage3-brief/1", "Bad Stage 3 brief")
        anon = ws.action("lc-export", {"project": pid, "kind": "structure"}, None)
        require(anon["schema"] == "callosum-lifecycle-structure/1" and "title" not in anon["nodes"][0], "Structure export leaked titles")

        # 6. Adversarial ProMorph & Context Engineering invariants:
        #    (a) Atomic pre-validation: bad line 2 must NOT create orphan project or append partial subtask!
        projects_before = len(ws.action("lc-list", {}, None))
        events_before = len(ws.action("lc-get", {"project": pid}, None)["events"])
        for bad_pm in (
            {"problem": "Orphan Guard", "subtasks": "Valid 1 | Lead | Out | Source\n   | Missing Title | Out | Run"},
            {"project": pid, "parent": sub_target, "subtasks": "Step A | Role | Out | Task\n | Bad Line 2"},
            {"project": pid, "parent": hf_id, "subtasks": "Illegal handoff child | Role | Out | Task"},
        ):
            caught_pm = False
            try:
                ws.action("lc-promorph", bad_pm, None)
            except ValueError:
                caught_pm = True
            require(caught_pm, f"Invalid lc-promorph was not rejected: {bad_pm}")
        require(len(ws.action("lc-list", {}, None)) == projects_before, "Failed lc-promorph leaked an orphan project!")
        require(len(ws.action("lc-get", {"project": pid}, None)["events"]) == events_before, "Failed lc-promorph appended partial events!")

        #    (b) 7-column ProMorph Context Engineering policies + revision inheritance + Context Brief + All-Pairs Hygiene
        ctx_proj = ws.action(
            "lc-promorph",
            {
                "problem": "Context Engineering | Pipe Audit",
                "goal": "Zero-leak multi-agent context verification",
                "token_budget": "120",
                "read_only": "Keep raw benchmark vaults immutable.",
                "stop_rule": "Stop on 1st failed control.",
                "verify_gate": "Default gate pass.",
                "subtasks": (
                    "Ingest raw witnesses | Data Steward | Census JSON | Source | witness_only | ./outputs/shared/ | Exact SHA-256 match\n"
                    "Parallel worker A | Worker A | Patch A | Run | isolated | outputs/shared/sub_a.json | Unit pass A\n"
                    "Parallel worker B | Worker B | Patch B | Run | minimal_anchor | outputs/shared/sub_a.json, docs/ok.md | Unit pass B\n"
                    "Leaky check | Auditor | Verdict | Check | full_branch | Read-only verdict"
                ),
                "chain_gate": False,
            },
            None,
        )
        cpid = ctx_proj["project"]
        c_ids = ctx_proj["promorph_created"]
        # Revise Parallel worker A WITHOUT passing promorph -> must inherit custom promorph contract!
        rev_proj = ws.action(
            "lc-record",
            {
                "project": cpid,
                "replaces": c_ids[1],
                "parents": [ctx_proj["anchor"]["root"]],
                "title": "Parallel worker A (v2)",
                "notes": "Refined solver tolerance",
                "reason": "Tighter step control",
            },
            None,
        )
        w_a_v2 = rev_proj["nodes"][-1]
        require(
            w_a_v2["promorph_view"]["role"] == "Worker A"
            and w_a_v2["promorph_view"]["context_mode"] == "isolated"
            and w_a_v2["promorph_view"]["write_scope"] == "outputs/shared/sub_a.json"
            and w_a_v2["promorph_view"]["verify_gate"] == "Unit pass A",
            f"Revision lost ProMorph context contract: {w_a_v2['promorph_view']}",
        )
        # Decomposing replaced v1 (c_ids[1]) must fail loud
        old_blocked = False
        try:
            ws.action("lc-promorph", {"project": cpid, "parent": c_ids[1], "subtasks": "Sub | R | D | Task"}, None)
        except ValueError:
            old_blocked = True
        require(old_blocked, "Decomposing superseded v1 step was not blocked!")

        # Check Role Context Brief pruning & token budget overrun (120-token tiny budget < ~220-token brief)
        brief_iso = ws.action("lc-context-brief", {"project": cpid, "target": w_a_v2["id"]}, None)
        brief_min = ws.action("lc-context-brief", {"project": cpid, "target": c_ids[2]}, None)
        require(
            brief_iso["context_mode"] == "isolated"
            and brief_iso["budget_tokens"] == 120
            and brief_iso["over_budget"] is True
            and "Summary:" not in brief_iso["text"],
            f"Isolated Context Brief pruning/budget wrong: {brief_iso}",
        )
        require("Summary:" in brief_min["text"], "minimal_anchor Context Brief omitted parent summary")

        # Check Context Hygiene detects: directory-prefix / sibling write-scope collisions, isolation leak on Check, and budget overrun
        hyg = ws.action("lc-hygiene", {"project": cpid}, None)
        titles_hyg = " | ".join(f["title"] for f in hyg["findings"])
        require(
            "Parallel write-scope collision" in titles_hyg
            and "Isolation leak" in titles_hyg
            and "Context budget overrun" in titles_hyg,
            f"Hygiene missed expected context defects: {hyg}",
        )
        roster_pipe = ws.action("lc-promorph-roster", {"project": cpid}, None)
        require(r"\|" in roster_pipe["markdown"] or "Context Hygiene Audit" in roster_pipe["markdown"], "Roster missing hygiene/escaping")


if __name__ == "__main__":
    test_hand_worked_graph_algorithms()
    test_io_and_frontmatter_and_xxe()
    test_end_to_end_research_studio()
    test_adversarial_edge_cases()
    test_reproducibility_capsules_and_controls()
    test_stage2_lifecycle_and_promorph()
    print("research_app backend tests PASS: all hand-worked, I/O, 0-ULP ablation, Rule B, blind-eval, adversarial, reproducibility capsule, Stage 2 Lifecycle, and ProMorph checks held.")
