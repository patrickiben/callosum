use std::fs;
use std::os::unix::fs::symlink;
use std::path::PathBuf;
use std::process::Command;

use base64::engine::general_purpose::STANDARD as B64;
use base64::Engine;
use callosum_research_desktop::studio::DesktopStudio;
use callosum_research_desktop::util::{
    canonical_sha256, expand_tilde, py_format_float, py_round, uid_hex8,
};
use serde_json::{json, Value};

fn temp_dir(tag: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!(
        "callosum-edge-{}-{}-{}",
        tag,
        std::process::id(),
        uid_hex8()
    ));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).expect("create temp dir");
    dir
}

#[test]
fn test_py_round_format_float_and_expand_tilde() {
    let py_check = r#"
import json
vals = [
    (2.675, 2), (0.005, 2), (0.5, 0), (1.5, 0), (2.5, 0), (-0.5, 0), (-1.5, 0),
    (0.1234565, 6), (0.1234555, 6), (1.0000005, 6), (0.0000005, 6), (1.2345, 3),
    (-0.285, 2), (0.285, 2), (3.141592653589793, 6), (0.0, 4), (-0.0, 4), (12345.6789, 0)
]
fvals = [
    0.0, -0.0, 1.0, -1.0, 1e-4, 9.999999999999999e-5, 1e-5,
    2.704831322475343e-6, 1e15, 1e16, 1.5e100, 1e-100
]
print(json.dumps({
    "rounds": [round(x, d) for x, d in vals],
    "fmts": [json.dumps(f) for f in fvals],
}))
"#;
    let out = Command::new("python3")
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .args(["-IB", "-c", py_check])
        .output()
        .expect("run python reference check");
    assert!(out.status.success());
    let py_ref: Value = serde_json::from_slice(&out.stdout).unwrap();

    let round_cases: [(f64, i32); 18] = [
        (2.675, 2),
        (0.005, 2),
        (0.5, 0),
        (1.5, 0),
        (2.5, 0),
        (-0.5, 0),
        (-1.5, 0),
        (0.1234565, 6),
        (0.1234555, 6),
        (1.0000005, 6),
        (0.0000005, 6),
        (1.2345, 3),
        (-0.285, 2),
        (0.285, 2),
        (3.141592653589793, 6),
        (0.0, 4),
        (-0.0, 4),
        (12345.6789, 0),
    ];
    for (idx, &(x, d)) in round_cases.iter().enumerate() {
        let got = py_round(x, d);
        let want = py_ref["rounds"][idx].as_f64().unwrap();
        assert_eq!(
            got.to_bits(),
            want.to_bits(),
            "py_round({}, {}) mismatch: Rust={:?} ({:#x}) vs Python={:?} ({:#x})",
            x,
            d,
            got,
            got.to_bits(),
            want,
            want.to_bits()
        );
    }

    let fcases = [
        0.0,
        -0.0,
        1.0,
        -1.0,
        1e-4,
        9.999999999999999e-5,
        1e-5,
        2.704831322475343e-6,
        1e15,
        1e16,
        1.5e100,
        1e-100,
    ];
    for (idx, &f) in fcases.iter().enumerate() {
        let got = py_format_float(f);
        let want = py_ref["fmts"][idx].as_str().unwrap();
        assert_eq!(got, want, "py_format_float({:?}) mismatch", f);
    }

    if let Ok(home) = std::env::var("HOME") {
        assert_eq!(expand_tilde("~"), PathBuf::from(&home));
        assert_eq!(expand_tilde("~/Notes/Vault"), PathBuf::from(&home).join("Notes/Vault"));
    }
    assert_eq!(expand_tilde("/tmp/demo"), PathBuf::from("/tmp/demo"));
}

#[test]
fn test_extended_cross_language_capsule_parity() {
    let repo_root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .unwrap()
        .to_path_buf();
    let td = temp_dir("ext-parity");

    let py_gen = r#"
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
st.action("mark", {"a": a, "b": b, "file": analyzed["file"], "i": 0, "j": 0, "mark": "related"}, None)
analyzed1b = st.action("analyze", {"a": a, "b": b, "mode": "compare"}, None)
st.action("mark", {"a": a, "b": b, "file": analyzed1b["file"], "i": 1, "j": 1, "mark": "no"}, None)
analyzed2 = st.action("analyze", {"a": a, "b": b, "mode": "compare"}, None)
jf2 = analyzed2["file"]
st.action("analyze", {"a": a, "b": b, "file": jf2, "mode": "connect"}, None)

bc = st.action("blind-create", {
    "a": a, "b": b, "file": jf2,
    "comparator": "link_model",
    "bar_mode": "rule_b",
    "rule_b_rate": 0.15,
}, None)
sid = bc["id"]
for idx, it in enumerate(bc["items"]):
    j = ("same", "connected", "no")[idx % 3]
    st.action("blind-mark", {"id": sid, "code": it["code"], "mark": j}, None)
st.action("blind-unblind", {"id": sid}, None)
cap_lm = st.action("export-capsule", {"kind": "blind-eval", "id": sid}, None)
(out_dir / "blind_link_model.repro.json").write_text(json.dumps(cap_lm), encoding="utf-8")

cap_focus = st.action("export-capsule", {
    "kind": "topology-and-spillover",
    "a": a, "b": b, "file": jf2,
    "focus": {"side": "a", "index": 0},
    "hops": 2,
    "strip_links": False,
    "strip_code": False,
    "include_frontmatter": True,
    "extra_stopwords": "graph, cycle; spectral",
    "alpha_sweep": False,
}, None)
(out_dir / "topo_focus_ablated.repro.json").write_text(json.dumps(cap_focus), encoding="utf-8")

va = st.action("create", {"name": "Unicode & Edge A", "notes": [
    {"title": "Poincaré Dual", "body": "---\nyear: 2026\ntags: [töp, alpha]\n---\nSelf [[Poincaré Dual]] and [[Missing Note]] and [[Café]] #inline-tag doi:10.1000/abc.1"},
    {"title": "Café", "body": "Links back to [[Poincaré Dual]] and [[Isolated Hub]].\n```python\n[[Fake Code Link]]\n```"},
    {"title": "Isolated Hub", "body": "Alone except incoming."},
    {"title": "Orphan", "body": "Zero links anywhere."},
]}, None)
vb = st.action("create", {"name": "Unicode & Edge B", "notes": [
    {"title": "Poincaré Dual", "body": "---\nyear: 2027\n---\nUpdated text linking [[Café]] and [[New Bridge]]."},
    {"title": "Café", "body": "Links to [[New Bridge]]."},
    {"title": "New Bridge", "body": "Fresh note."},
]}, None)
(out_dir / "unicode_diag.repro.json").write_text(
    json.dumps(st.action("export-capsule", {"kind": "diagnostics", "id": va["id"]}, None)),
    encoding="utf-8",
)
(out_dir / "unicode_diff.repro.json").write_text(
    json.dumps(st.action("export-capsule", {"kind": "vault-diff", "a": va["id"], "b": vb["id"]}, None)),
    encoding="utf-8",
)
"#;
    let gen_out = Command::new("python3")
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .args([
            "-IB",
            "-c",
            py_gen,
            repo_root.to_str().unwrap(),
            td.to_str().unwrap(),
        ])
        .output()
        .expect("generate extended Python capsules");
    assert!(
        gen_out.status.success(),
        "Python extended capsule gen failed:\n{}",
        String::from_utf8_lossy(&gen_out.stderr)
    );

    let studio = DesktopStudio::open(&td.join("rust_ws")).unwrap();
    for fname in [
        "blind_link_model.repro.json",
        "topo_focus_ablated.repro.json",
        "unicode_diag.repro.json",
        "unicode_diff.repro.json",
    ] {
        let raw = fs::read_to_string(td.join(fname)).unwrap();
        let ver = studio
            .dispatch("verify-repro", &json!({"doc": raw}))
            .expect("verify-repro");
        assert_eq!(
            ver["reproduced"],
            json!(true),
            "Extended capsule {} failed bit-exact parity: {}",
            fname,
            serde_json::to_string_pretty(&ver).unwrap()
        );
        assert_eq!(ver["inputs_hold"], json!(true));
    }

    let _ = fs::remove_dir_all(&td);
}

#[test]
fn test_workspace_backup_restore_tamper_and_browser_root_remapping() {
    let ws1 = temp_dir("bk-ws1");
    let ws2 = temp_dir("bk-ws2");
    let s1 = DesktopStudio::open(&ws1).unwrap();

    // Populate ws1 with a vault + Stage 1 study + symlink-tainted external check
    let created = s1
        .dispatch(
            "create",
            &json!({
                "name": "Local Physics Notes",
                "notes": [
                    {"title": "Spinors", "body": "Links to [[Cohomology]]."},
                    {"title": "Cohomology", "body": "Links to [[Spinors]]."}
                ]
            }),
        )
        .unwrap();
    let vid = created["id"].as_str().unwrap().to_string();
    s1.dispatch(
        "new-question",
        &json!({"project": "Bridge Hypothesis", "lead": "Patrick"}),
    )
    .unwrap();

    // 1. Export backup from ws1 (must exclude ephemeral lock/session files)
    fs::write(ws1.join(".desktop.lock"), b"lock").unwrap();
    let backup = s1.dispatch("__backup", &json!({})).unwrap();
    assert_eq!(backup["format"], json!("callosum-research-workspace/1"));
    assert!(backup["entries"].get(".desktop.lock").is_none());
    assert_eq!(backup["summary"]["maps"], json!(1));
    assert_eq!(backup["summary"]["questions"], json!(1));

    // 2. Restore into fresh ws2 -> root must remap to ws2 & vault must open cleanly
    let s2 = DesktopStudio::open(&ws2).unwrap();
    let restored_state = s2.dispatch("__restore", &backup).unwrap();
    let brains = restored_state["brains"].as_array().unwrap();
    assert_eq!(brains.len(), 1);
    assert_eq!(brains[0]["id"], json!(vid));
    assert_eq!(brains[0]["available"], json!(true));
    assert_eq!(brains[0]["count"], json!(2));
    assert!(brains[0]["root"]
        .as_str()
        .unwrap()
        .starts_with(&fs::canonicalize(&ws2).unwrap().to_string_lossy().into_owned()));
    assert_eq!(restored_state["questions"].as_array().unwrap().len(), 1);
    let diag = s2.dispatch("diagnostics", &json!({"id": vid})).unwrap();
    assert_eq!(diag["summary"]["notes"], json!(2));

    // 3. Tamper 1 byte in backup -> must fail loudly and preserve ws2 intact
    let mut tampered = backup.clone();
    tampered["entries"]["library.json"] = json!(B64.encode(b"[]"));
    assert!(
        s2.dispatch("__restore", &tampered).is_err(),
        "Tampered backup must be rejected"
    );
    assert_eq!(
        s2.dispatch("state", &json!({})).unwrap()["brains"]
            .as_array()
            .unwrap()
            .len(),
        1
    );

    // 4. Simulate browser Callosum-Research.html backup with "/work/brains/<uid>" root
    let lib_json = serde_json::to_string(&json!([{
        "id": "deadbeef",
        "name": "Browser Migrated Vault",
        "root": "/work/brains/cafebabe",
        "kind": "local",
        "editable": true,
        "created": "2026-12-14T00:00:00Z"
    }]))
    .unwrap();
    let browser_entries = json!({
        "library.json": B64.encode(lib_json.as_bytes()),
        "brains": Value::Null,
        "brains/cafebabe": Value::Null,
        "brains/cafebabe/Migrated.md": B64.encode(b"# Migrated\nFrom browser IndexedDB.\n"),
    });
    let browser_backup = json!({
        "format": "callosum-research-workspace/1",
        "sha256": canonical_sha256(&browser_entries).unwrap(),
        "entries": browser_entries,
    });
    let mig_state = s2.dispatch("__restore", &browser_backup).unwrap();
    let mig_brains = mig_state["brains"].as_array().unwrap();
    assert_eq!(mig_brains.len(), 1);
    assert_eq!(mig_brains[0]["name"], json!("Browser Migrated Vault"));
    assert_eq!(mig_brains[0]["available"], json!(true));
    assert_eq!(mig_brains[0]["count"], json!(1));
    let map_res = s2.dispatch("map", &json!({"id": "deadbeef"})).unwrap();
    assert_eq!(map_res["notes"].as_array().unwrap().len(), 1);

    // 5. Symlink-tainted vault directory must report available: false in state()
    let vroot = PathBuf::from(mig_brains[0]["root"].as_str().unwrap());
    symlink("/etc/hosts", vroot.join("escape.md")).unwrap();
    let tainted_state = s2.dispatch("state", &json!({})).unwrap();
    assert_eq!(tainted_state["brains"][0]["available"], json!(false));
    assert_eq!(tainted_state["brains"][0]["count"], json!(0));

    let _ = fs::remove_dir_all(&ws1);
    let _ = fs::remove_dir_all(&ws2);
}
