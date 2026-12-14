use std::fs;
use std::path::PathBuf;
use std::process::Command;

use callosum_research_desktop::studio::DesktopStudio;
use serde_json::json;

fn temp_test_dir(tag: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!(
        "callosum-rust-test-{}-{}-{}",
        tag,
        std::process::id(),
        callosum_research_desktop::util::uid_hex8()
    ));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).expect("create temp test dir");
    dir
}

#[test]
fn test_rust_studio_end_to_end_and_cross_language_capsule_parity() {
    let ws = temp_test_dir("ws");
    let studio = DesktopStudio::open(&ws).expect("open DesktopStudio");

    // 1. Open state & live selftests
    let open_state = studio.dispatch("state", &json!({})).expect("state rpc");
    assert_eq!(open_state["desktop"], json!(true));

    let selftests = studio
        .dispatch("repro-selftests", &json!({}))
        .expect("repro-selftests");
    assert_eq!(
        selftests["all_passed"],
        json!(true),
        "live selftests failed: {}",
        serde_json::to_string_pretty(&selftests).unwrap()
    );

    let bench = studio
        .dispatch("research-example", &json!({}))
        .expect("research-example");
    let matched = bench.as_array().expect("2 benchmark vaults");
    assert_eq!(matched.len(), 2);
    let a = matched[0]["id"].as_str().expect("vault A id").to_string();
    let b = matched[1]["id"].as_str().expect("vault B id").to_string();

    // Run pushout comparison + 5-fold connect model
    let analyzed_cmp = studio
        .dispatch(
            "analyze",
            &json!({"a": a, "b": b, "mode": "compare"}),
        )
        .expect("analyze compare");
    let join_file = analyzed_cmp["file"].as_str().expect("join file").to_string();
    let analyzed = studio
        .dispatch(
            "analyze",
            &json!({"a": a, "b": b, "file": join_file, "mode": "connect"}),
        )
        .expect("analyze connect");
    assert!(!analyzed["connect"].is_null());

    // 2. Run all 5 core research analyses in Rust
    let diag = studio
        .dispatch("diagnostics", &json!({"id": a}))
        .expect("diagnostics");
    assert!(diag["summary"]["notes"].as_u64().unwrap_or(0) >= 14);

    let diff = studio
        .dispatch("diff-vaults", &json!({"a": a, "b": b}))
        .expect("diff-vaults");
    assert!(diff["counts"]["unchanged_notes"].as_u64().is_some());

    let cal = studio
        .dispatch(
            "rule-b",
            &json!({"a": a, "b": b, "file": join_file, "rate": 0.05}),
        )
        .expect("rule-b");
    assert!(cal["cutoff"].as_f64().is_some());

    let topo = studio
        .dispatch(
            "methods-research",
            &json!({"a": a, "b": b, "file": join_file}),
        )
        .expect("methods-research");
    assert_eq!(topo["names"].as_array().unwrap().len(), 26);

    let blind_created = studio
        .dispatch(
            "blind-create",
            &json!({
                "a": a,
                "b": b,
                "file": join_file,
                "comparator": "ra",
                "bar_mode": "rule_b",
                "rule_b_rate": 0.10
            }),
        )
        .expect("blind-create");
    let sid = blind_created["id"]
        .as_str()
        .expect("blind session id")
        .to_string();
    let items = blind_created["items"]
        .as_array()
        .expect("blind items")
        .clone();
    assert!(!items.is_empty());
    for (idx, it) in items.iter().enumerate() {
        let code = it["code"].as_str().unwrap();
        let mark = match idx % 3 {
            0 => "same",
            1 => "connected",
            _ => "no",
        };
        studio
            .dispatch(
                "blind-mark",
                &json!({"id": sid, "code": code, "mark": mark}),
            )
            .expect("blind-mark");
    }
    let unblinded = studio
        .dispatch("blind-unblind", &json!({"id": sid}))
        .expect("blind-unblind");
    assert_eq!(unblinded["status"], json!("unblinded"));

    // 3. Export all 5 capsules from Rust, verify in Rust, AND verify in Python CLI!
    let repo_root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .expect("repo root")
        .to_path_buf();
    let capsule_dir = temp_test_dir("rust-capsules");

    let kinds = [
        ("diagnostics", json!({"kind": "diagnostics", "id": a})),
        ("vault-diff", json!({"kind": "vault-diff", "a": a, "b": b})),
        (
            "rule-b-calibration",
            json!({"kind": "rule-b-calibration", "a": a, "b": b, "file": join_file, "rate": 0.05}),
        ),
        (
            "topology-and-spillover",
            json!({"kind": "topology-and-spillover", "a": a, "b": b, "file": join_file}),
        ),
        ("blind-eval", json!({"kind": "blind-eval", "id": sid})),
    ];

    for (k, req) in &kinds {
        let exported = studio
            .dispatch("export-capsule", req)
            .expect("export-capsule");
        let rust_ver = studio
            .dispatch("verify-repro", &json!({"doc": exported}))
            .expect("verify-repro in Rust");
        assert_eq!(
            rust_ver["reproduced"],
            json!(true),
            "Rust self-verify failed for {}: {}",
            k,
            serde_json::to_string_pretty(&rust_ver).unwrap()
        );
        assert_eq!(
            rust_ver["negative_controls"]["all_caught"],
            json!(true),
            "Negative controls failed for {}: {}",
            k,
            serde_json::to_string_pretty(&rust_ver).unwrap()
        );

        let cap_file = capsule_dir.join(format!("{}.repro.json", k));
        fs::write(
            &cap_file,
            serde_json::to_string_pretty(&exported).unwrap(),
        )
        .expect("write capsule");
        let py_out = Command::new("python3")
            .env("PYTHONDONTWRITEBYTECODE", "1")
            .args([
                "-IB",
                repo_root
                    .join("verification/reproduce_capsule.py")
                    .to_str()
                    .unwrap(),
                cap_file.to_str().unwrap(),
            ])
            .output()
            .expect("run python reproduce_capsule.py");
        if !py_out.status.success() {
            panic!(
                "Python reproduce_capsule.py FAILED on Rust capsule `{}`!\nSTDOUT:\n{}\nSTDERR:\n{}",
                k,
                String::from_utf8_lossy(&py_out.stdout),
                String::from_utf8_lossy(&py_out.stderr)
            );
        }
    }

    // 4. Reverse direction: Export all 5 capsules from Python ResearchStudio and verify in Rust!
    let py_cap_dir = temp_test_dir("py-capsules");
    let py_script = r#"
import json, pathlib, sys
repo = pathlib.Path(sys.argv[1])
out_dir = pathlib.Path(sys.argv[2])
ws = out_dir / "py_ws"
sys.path.insert(0, str(repo / "toolkit_app"))
sys.path.insert(0, str(repo / "crossfield"))
sys.path.insert(0, str(repo / "research_app"))
from research_studio import ResearchStudio

st = ResearchStudio(ws)
matched = st.action("research-example", {}, None)
a, b = matched[0]["id"], matched[1]["id"]
analyzed = st.action("analyze", {"a": a, "b": b, "mode": "compare"}, None)
jf = analyzed["file"]
bc = st.action("blind-create", {
    "a": a, "b": b, "file": jf,
    "comparator": "ra",
    "bar_mode": "rule_b",
    "rule_b_rate": 0.10,
}, None)
sid = bc["id"]
for idx, it in enumerate(bc["items"]):
    j = ("same", "connected", "no")[idx % 3]
    st.action("blind-mark", {"id": sid, "code": it["code"], "mark": j}, None)
st.action("blind-unblind", {"id": sid}, None)

specs = [
    ("diagnostics", {"kind": "diagnostics", "id": a}),
    ("vault-diff", {"kind": "vault-diff", "a": a, "b": b}),
    ("rule-b-calibration", {"kind": "rule-b-calibration", "a": a, "b": b, "file": jf, "rate": 0.05}),
    ("topology-and-spillover", {"kind": "topology-and-spillover", "a": a, "b": b, "file": jf}),
    ("blind-eval", {"kind": "blind-eval", "id": sid}),
]
for name, req in specs:
    res = st.action("export-capsule", req, None)
    (out_dir / f"{name}.repro.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
"#;
    let py_gen = Command::new("python3")
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .args([
            "-IB",
            "-c",
            py_script,
            repo_root.to_str().unwrap(),
            py_cap_dir.to_str().unwrap(),
        ])
        .output()
        .expect("generate python capsules");
    assert!(
        py_gen.status.success(),
        "Python capsule generation failed:\n{}",
        String::from_utf8_lossy(&py_gen.stderr)
    );

    for (k, _) in &kinds {
        let cap_text =
            fs::read_to_string(py_cap_dir.join(format!("{}.repro.json", k))).expect("read py cap");
        let ver = studio
            .dispatch("verify-repro", &json!({"doc": cap_text}))
            .expect("verify Python capsule in Rust");
        assert_eq!(
            ver["reproduced"],
            json!(true),
            "Rust verify-repro mismatch on Python `{}` capsule:\n{}",
            k,
            serde_json::to_string_pretty(&ver).unwrap()
        );
        let indep = ver["scope_table"]
            .as_array()
            .unwrap()
            .iter()
            .find(|r| r["scope"] == json!("Independent implementation"))
            .expect("Independent implementation row");
        assert_eq!(indep["status"], json!("established"));
    }

    // 5. Desktop-exclusive superpowers: linked folder + Lifecycle disk archive + tamper hold + Mac telemetry
    let ext_vault = temp_test_dir("ext-obsidian");
    fs::write(
        ext_vault.join("Alpha.md"),
        "# Alpha\nLinks to [[Beta]] and doi:10.1000/xyz123.\n",
    )
    .unwrap();
    fs::write(ext_vault.join("Beta.md"), "# Beta\n#topology\n").unwrap();

    let linked = studio
        .dispatch(
            "link-folder",
            &json!({"path": ext_vault.to_str().unwrap(), "name": "Live Disk Vault"}),
        )
        .expect("link-folder");
    let linked_id = linked["linked"]["id"].as_str().unwrap().to_string();
    assert_eq!(linked["linked"]["kind"], json!("linked"));
    assert_eq!(linked["linked"]["editable"], json!(false));

    // Attempting to mutate a read-only linked vault must fail loudly!
    let write_attempt = studio.dispatch(
        "edit-note",
        &json!({"id": linked_id, "file": "Alpha.md", "body": "Nope"}),
    );
    assert!(write_attempt.is_err(), "linked vault must reject direct writes");

    // Editable copy succeeds and allows writes
    let copied = studio
        .dispatch("copy-linked-vault", &json!({"id": linked_id}))
        .expect("copy-linked-vault");
    let copied_id = copied["created"]["id"].as_str().unwrap().to_string();
    let note_info = studio
        .dispatch("note", &json!({"id": copied_id, "file": "Alpha.md"}))
        .expect("read note");
    studio
        .dispatch(
            "edit-note",
            &json!({
                "id": copied_id,
                "file": "Alpha.md",
                "body": "# Alpha\nEditable copy works via [[Beta]].\n",
                "hash": note_info["hash"]
            }),
        )
        .expect("edit-note on editable copy");

    // Lifecycle + ProMorph + disk archive retention + tamper Evidence Hold + restore
    let lc_proj = studio
        .dispatch(
            "lc-create",
            &json!({
                "project": "Rust Desktop Study",
                "title": "Do cross-vault bridges survive 5,000-node spectral pruning?",
                "notes": "Test full-disk spectral bridge stability on Apple Silicon.",
                "owner": "Lead",
                "scope": "Desktop native graph corpus"
            }),
        )
        .expect("lc-create");
    let pid = lc_proj["project"].as_str().unwrap().to_string();
    let root_id = lc_proj["anchor"]["root"].as_str().unwrap().to_string();

    let pm = studio
        .dispatch(
            "lc-promorph",
            &json!({
                "project": pid,
                "parent": root_id,
                "subtasks": "Lock raw vault SHA-256 | Corpus Curator | PLAN.json | Source\nRun multi-core Brandes | Compute Operator | results.csv | Run\nVerify negative controls | Independent Auditor | Audit report | Check"
            }),
        )
        .expect("lc-promorph");
    let nodes = pm["nodes"].as_array().unwrap();
    assert!(nodes.len() >= 4);
    let run_step_id = nodes
        .iter()
        .find(|n| n["kind"] == json!("Run"))
        .unwrap()["id"]
        .as_str()
        .unwrap()
        .to_string();

    // Declare & retain directly from local disk folder
    let ev_dir = temp_test_dir("ev-src");
    fs::write(ev_dir.join("results.csv"), "pair,score\na-b,0.912\n").unwrap();
    studio
        .dispatch(
            "lc-repro",
            &json!({
                "project": pid,
                "target": run_step_id,
                "phase": "plan",
                "reviewer": "Patrick",
                "claim": "Spectral bridge score is 0.912",
                "contract": "Exact CSV match",
                "design": "Clean workspace rerun",
                "recipe": "cargo test --release",
                "census": "results.csv | bridge_scores"
            }),
        )
        .expect("lc-repro plan");

    let retained = studio
        .dispatch(
            "lc-repro",
            &json!({
                "project": pid,
                "target": run_step_id,
                "phase": "capture",
                "reviewer": "Patrick",
                "authorized": true,
                "source_dir": ev_dir.to_str().unwrap()
            }),
        )
        .expect("lc-repro capture from local disk");
    let run_node = retained["nodes"]
        .as_array()
        .unwrap()
        .iter()
        .find(|n| n["id"] == json!(run_step_id))
        .unwrap();
    let ev_run_id = run_node["repro"]["copy"]["run"]
        .as_str()
        .unwrap()
        .to_string();

    // Run archive negative controls
    let tested = studio
        .dispatch(
            "lc-repro",
            &json!({
                "project": pid,
                "target": run_step_id,
                "phase": "test",
                "reviewer": "Patrick"
            }),
        )
        .expect("lc-repro test");
    let tested_node = tested["nodes"]
        .as_array()
        .unwrap()
        .iter()
        .find(|n| n["id"] == json!(run_step_id))
        .unwrap();
    assert!(!tested_node["repro"]["test"].is_null());

    // Restore retained archive to a fresh directory
    let restore_dst = temp_test_dir("ev-restored").join("unpacked");
    let restored = studio
        .dispatch(
            "lc-restore-evidence",
            &json!({
                "project": pid,
                "target": run_step_id,
                "dest": restore_dst.to_str().unwrap()
            }),
        )
        .expect("lc-restore-evidence");
    assert_eq!(
        fs::read_to_string(restore_dst.join("results.csv")).unwrap(),
        "pair,score\na-b,0.912\n",
        "restored payload: {}",
        restored
    );

    // Tamper with the retained disk archive -> verify automatic Evidence Hold ("Issue" status)!
    let archive_file = ws
        .join("lifecycle_evidence")
        .join(&pid)
        .join(&ev_run_id)
        .join("results.csv");
    fs::write(&archive_file, "pair,score\na-b,0.000\n").unwrap();
    let after_tamper = studio
        .dispatch("lc-get", &json!({"project": pid}))
        .expect("lc-get after tamper");
    let tampered_node = after_tamper["nodes"]
        .as_array()
        .unwrap()
        .iter()
        .find(|n| n["id"] == json!(run_step_id))
        .unwrap();
    assert_eq!(tampered_node["status"], json!("Issue"));

    // Mac system telemetry & budget planner
    let sys = studio
        .dispatch("desktop-system", &json!({"policy": "balanced"}))
        .expect("desktop-system");
    assert!(sys["live"]["physical"].as_u64().unwrap_or(0) >= 1);
    assert!(sys["budget"]["recommended_threads"].as_u64().unwrap_or(0) >= 1);

    let _ = fs::remove_dir_all(&ws);
    let _ = fs::remove_dir_all(&capsule_dir);
    let _ = fs::remove_dir_all(&py_cap_dir);
    let _ = fs::remove_dir_all(&ext_vault);
    let _ = fs::remove_dir_all(&ev_dir);
    let _ = fs::remove_dir_all(restore_dst.parent().unwrap());
}
