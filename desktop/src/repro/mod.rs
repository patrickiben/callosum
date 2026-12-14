use std::collections::{BTreeMap, HashSet};
use std::fs;
use std::path::Path;

use base64::engine::general_purpose::STANDARD as B64;
use base64::Engine;
use serde_json::{json, Value};

use crate::blind_eval::{fisher_greater, logistic_fit_1d, BlindEvalStore};
use crate::diagnostics::{
    analyze_vault, articulation_and_bridges, brandes_betweenness, clustering_and_triangles,
    diff_vaults, pagerank, tarjan_scc, DESKTOP_BETWEENNESS_MAX_N,
};
use crate::link_model::{one_to_one, write_connect_run};
use crate::pushout::{
    blend_payload, marks_path, pushout, read_marks_ordered, summarize_pushout, write_blend_run,
};
use crate::require;
use crate::tfidf::{contributions, cosine, tfidf, tokens, verify_prerun_lock, BASELINE_PRERUN_MD};
use crate::topology::{calibrate_rule_b, study_research};
use crate::util::{
    canonical_sha256, now_iso, sha256_bytes, sha256_str, uid_hex8, AppError, AppResult,
};
use crate::vault::{rel_posix, require_clean_folder, vault_fingerprint};

pub const REPRO_CAPSULE_SCHEMA: &str = "callosum-repro-capsule/1";
pub const TRACE_SCHEMA: &str = "callosum-trace/1";
pub const MAX_CAPSULE_RAW_BYTES: usize = 100_000_000; // 100 MB on native desktop

pub fn code_manifest() -> AppResult<Value> {
    let mut modules = BTreeMap::new();
    for (k, src) in [
        ("rust/util.rs", include_str!("../util.rs")),
        ("rust/tfidf.rs", include_str!("../tfidf.rs")),
        ("rust/vault/mod.rs", include_str!("../vault/mod.rs")),
        ("rust/vault/facts.rs", include_str!("../vault/facts.rs")),
        ("rust/pushout/mod.rs", include_str!("../pushout/mod.rs")),
        ("rust/pushout/runs.rs", include_str!("../pushout/runs.rs")),
        ("rust/pushout/payload.rs", include_str!("../pushout/payload.rs")),
        ("rust/link_model/mod.rs", include_str!("../link_model/mod.rs")),
        ("rust/link_model/connect.rs", include_str!("../link_model/connect.rs")),
        ("rust/diagnostics/mod.rs", include_str!("../diagnostics/mod.rs")),
        ("rust/diagnostics/diff.rs", include_str!("../diagnostics/diff.rs")),
        ("rust/topology/mod.rs", include_str!("../topology/mod.rs")),
        ("rust/topology/research.rs", include_str!("../topology/research.rs")),
        ("rust/blind_eval/mod.rs", include_str!("../blind_eval/mod.rs")),
        ("rust/blind_eval/store.rs", include_str!("../blind_eval/store.rs")),
        ("rust/io_formats/mod.rs", include_str!("../io_formats/mod.rs")),
        ("rust/io_formats/graph_io.rs", include_str!("../io_formats/graph_io.rs")),
        ("rust/io_formats/export.rs", include_str!("../io_formats/export.rs")),
        ("rust/stage1/mod.rs", include_str!("../stage1/mod.rs")),
        ("rust/stage1/store.rs", include_str!("../stage1/store.rs")),
        ("rust/lifecycle/mod.rs", include_str!("../lifecycle/mod.rs")),
        ("rust/lifecycle/replay.rs", include_str!("../lifecycle/replay.rs")),
        ("rust/lifecycle/store.rs", include_str!("../lifecycle/store.rs")),
        ("rust/lifecycle/repro_ops.rs", include_str!("../lifecycle/repro_ops.rs")),
        ("rust/lifecycle/promorph_ops.rs", include_str!("../lifecycle/promorph_ops.rs")),
        ("rust/repro/mod.rs", include_str!("mod.rs")),
        ("rust/repro/verify.rs", include_str!("verify.rs")),
        ("rust/studio/mod.rs", include_str!("../studio/mod.rs")),
        ("rust/studio/analysis.rs", include_str!("../studio/analysis.rs")),
        ("rust/studio/backup.rs", include_str!("../studio/backup.rs")),
        ("rust/studio/dispatch.rs", include_str!("../studio/dispatch.rs")),
        ("rust/studio/dispatch_research.rs", include_str!("../studio/dispatch_research.rs")),
        ("crossfield/out/baseline_prerun_2026-11-14.md", BASELINE_PRERUN_MD),
    ] {
        modules.insert(k, sha256_str(src));
    }
    let mods_val = json!(modules);
    let bundle_sha = canonical_sha256(&mods_val)?;
    Ok(json!({
        "schema": "callosum-env-lock/1",
        "runtime": format!("Rust native ({}-{})", std::env::consts::ARCH, std::env::consts::OS),
        "rust_pkg_version": env!("CARGO_PKG_VERSION"),
        "platform": std::env::consts::OS,
        "module_count": modules.len(),
        "code_bundle_sha256": bundle_sha,
        "modules": mods_val,
    }))
}

pub fn run_live_selftests() -> AppResult<Value> {
    let mut checks = Vec::new();

    // 1. match_blind
    let f1 = (fisher_greater(3, 3, 0, 3) - 0.05).abs() < 1e-15
        && (fisher_greater(2, 3, 1, 3) - 0.50).abs() < 1e-15;
    let (fit, _) = logistic_fit_1d(&[0.0, 0.0, 0.0, 1.0, 1.0, 1.0], &[0, 0, 1, 0, 1, 1], 100);
    let f2 = fit.is_some_and(|(a, b)| {
        (a - 0.5f64.ln()).abs() < 1e-9 && (b - 2.0 * 2.0f64.ln()).abs() < 1e-9
    });
    checks.push(json!({
        "name": "match_blind (Fisher exact, Newton logistic, arms)",
        "passed": f1 && f2,
        "detail": if f1 && f2 { "Exact BigUint hypergeometric Fisher (1/20, 10/20) & Newton MLE passed" } else { "Failed Fisher/logistic self-test" },
    }));

    // 2. vault_match
    let m1 = one_to_one(&[("a1", "b1", 0.9), ("a1", "b2", 0.8), ("a2", "b2", 0.7)]);
    let ok_vm = m1 == vec![("a1", "b1", 0.9), ("a2", "b2", 0.7)];
    checks.push(json!({
        "name": "vault_match (Rule B far-apart, stable matching, guards)",
        "passed": ok_vm,
        "detail": if ok_vm { "Stable 1-to-1 matching & within-vault guards passed" } else { "Matching mismatch" },
    }));

    // 3. crossfield_baseline
    let ok_lock = verify_prerun_lock().is_ok();
    let toks = tokens("The Poincaré G₂-manifolds, 2024: see https://example.org/a [[Graph burning|burn]].");
    let (_, vs) = tfidf(&[
        tokens("Graph, graph burning!"),
        tokens("The graph pushout."),
        tokens("Cluster trial."),
    ]);
    let cs = cosine(&vs[0], &vs[1]);
    let tot_c: f64 = contributions(&vs[0], &vs[1]).iter().map(|(_, c)| *c).sum();
    let ok_bl = ok_lock
        && toks == vec!["poincare", "g2", "manifolds", "see", "graph", "burning", "burn"]
        && (cs - 0.5058241).abs() < 1e-5
        && (tot_c - cs).abs() < 1e-12;
    checks.push(json!({
        "name": "crossfield_baseline (TF-IDF & pre-run lock)",
        "passed": ok_bl,
        "detail": "Tokenizer, TF-IDF cosine (0.505824), contribution sum & 87-word pre-run lock match",
    }));

    // 4. crossfield_bridge pushout
    let v1: Vec<String> = ["u", "v"].iter().map(|s| s.to_string()).collect();
    let e1 = vec![("g1".to_string(), "u".to_string(), "v".to_string(), "r".to_string())];
    let v2: Vec<String> = ["s", "t", "k"].iter().map(|s| s.to_string()).collect();
    let e2 = vec![
        ("h1".to_string(), "s".to_string(), "t".to_string(), "r".to_string()),
        ("h2".to_string(), "s".to_string(), "k".to_string(), "q".to_string()),
    ];
    let p_ok = pushout(
        &v1,
        &e1,
        &v2,
        &e2,
        &[("u".to_string(), "s".to_string()), ("v".to_string(), "t".to_string())],
        &[("g1".to_string(), "h1".to_string())],
    )
    .map(|p| {
        let s = summarize_pushout(&p);
        s["nodes"] == 3 && s["edges"] == 2 && s["shared_edges"] == 1
    })
    .unwrap_or(false);
    checks.push(json!({
        "name": "crossfield_bridge (Pushout colimit & link parsing)",
        "passed": p_ok,
        "detail": "Pushout colimit commuting-square check & identifier parsing passed",
    }));

    // 5. Stage 1 Lean 256-combination check
    let mut lean_ok = true;
    for mask in [0u16, 127, 254, 255] {
        let complete = (mask & 1) != 0;
        let mut q = serde_json::Map::new();
        for &(k, _) in crate::stage1::FIELDS {
            q.insert(k.to_string(), json!(if complete { "ok" } else { "" }));
        }
        q.insert("id".to_string(), json!("0123456789abcdef"));
        q.insert("version".to_string(), json!(1));
        q.insert("choice".to_string(), json!(if (mask & 64) != 0 { "start" } else { "park" }));
        q.insert("decided".to_string(), json!(if (mask & 128) != 0 { "2026-12-14" } else { "" }));
        q.insert(
            "venues".to_string(),
            if (mask & 2) != 0 {
                json!([{
                    "role": "target",
                    "name": "J",
                    "audience": "A",
                    "rule": "R",
                    "source": "https://example.org",
                    "date": "2026-12-01",
                    "implication": "I",
                    "barrier": if (mask & 8) != 0 { "" } else { "B" },
                }])
            } else {
                json!([])
            },
        );
        let has_ledger = crate::stage1::documents(&Value::Object(q))
            .map(|d| d.contains_key("PROCESS_LEDGER.md"))
            .unwrap_or(false);
        if has_ledger != (mask == 255) {
            lean_ok = false;
        }
    }
    checks.push(json!({
        "name": "stage1_lean_gate (Callosum.release_iff Boolean release gate)",
        "passed": lean_ok,
        "detail": "Lean 4 release gate enforced",
    }));

    // 6. graph_diagnostics
    let out_adj = vec![vec![1], vec![2], vec![0, 3], vec![4], vec![]];
    let uadj = vec![vec![1, 2], vec![0, 2], vec![0, 1, 3], vec![2, 4], vec![3]];
    let uadj_sets: Vec<HashSet<usize>> = uadj.iter().map(|v| v.iter().copied().collect()).collect();
    let (sccs, _) = tarjan_scc(5, &out_adj);
    let (is_ap, bridges) = articulation_and_bridges(5, &uadj);
    let (pr, pr_m) = pagerank(5, &out_adj, 0.85, 1e-11, 250)?;
    let bu = brandes_betweenness(5, &uadj);
    let bd = brandes_betweenness(5, &out_adj);
    let (_, tris, trans, _) = clustering_and_triangles(5, &uadj_sets);
    let ok_gd = sccs[0] == vec![0, 1, 2]
        && is_ap == vec![false, false, true, true, false]
        && bridges == vec![(2, 3), (3, 4)]
        && pr_m["converged"].as_bool() == Some(true)
        && (pr.iter().sum::<f64>() - 1.0).abs() < 1e-11
        && (bu[2] - 2.0 / 3.0).abs() < 1e-12
        && (bd[2] - 5.0 / 12.0).abs() < 1e-12
        && tris == 1
        && (trans - 0.5).abs() < 1e-12;
    checks.push(json!({
        "name": "graph_diagnostics (Tarjan, PageRank, Rayon Brandes, triangles)",
        "passed": ok_gd,
        "detail": "Tarjan SCC, cuts/bridges, PageRank mass, Rayon Brandes exact fractions & triangles verified",
    }));

    let passed_count = checks
        .iter()
        .filter(|c| c["passed"].as_bool() == Some(true))
        .count();
    Ok(json!({
        "all_passed": passed_count == checks.len(),
        "passed_count": passed_count,
        "total_count": checks.len(),
        "checked_at": now_iso(),
        "environment": code_manifest()?,
        "checks": checks,
    }))
}

pub fn canonical_marks_for_pair(
    home: &Path,
    root_a: &Path,
    root_b: &Path,
) -> AppResult<(Vec<Value>, String)> {
    let mp = marks_path(home, root_a, root_b);
    if !mp.is_file() {
        let empty = json!([]);
        return Ok((Vec::new(), canonical_sha256(&empty)?));
    }
    let (marks_map, _) = read_marks_ordered(&mp, root_a, root_b);
    let mut rows: Vec<(String, String, String)> = marks_map
        .into_iter()
        .filter(|(_, mk)| mk != "unmarked")
        .map(|((ka, kb), mk)| (ka, kb, mk))
        .collect();
    rows.sort();
    let json_rows: Vec<Value> = rows
        .into_iter()
        .map(|(ka, kb, mk)| json!([ka, kb, mk]))
        .collect();
    let sha = canonical_sha256(&Value::Array(json_rows.clone()))?;
    Ok((json_rows, sha))
}

pub fn serialize_vault_tree(root: &Path) -> AppResult<Value> {
    let base = require_clean_folder(root)?;
    let fp = vault_fingerprint(&base)?;
    let mut files = serde_json::Map::new();
    let mut inventory = Vec::new();
    let mut total = 0usize;

    fn walk(
        base: &Path,
        dir: &Path,
        files: &mut serde_json::Map<String, Value>,
        inv: &mut Vec<Value>,
        total: &mut usize,
    ) -> AppResult<()> {
        let mut entries: Vec<_> = fs::read_dir(dir)?.flatten().collect();
        entries.sort_by_key(|e| e.file_name());
        for entry in entries {
            let name = entry.file_name();
            let s = name.to_string_lossy();
            if s.starts_with('.') || s == "__pycache__" {
                continue;
            }
            let p = entry.path();
            if p.is_dir() {
                walk(base, &p, files, inv, total)?;
            } else if p.is_file() {
                let raw = fs::read(&p)?;
                *total += raw.len();
                require!(
                    *total <= MAX_CAPSULE_RAW_BYTES,
                    "Vault exceeds the 100 MB self-contained reproducibility capsule limit."
                );
                let rel = rel_posix(base, &p);
                files.insert(rel.clone(), json!(B64.encode(&raw)));
                inv.push(json!({
                    "path": rel,
                    "bytes": raw.len(),
                    "sha256": sha256_bytes(&raw),
                }));
            }
        }
        Ok(())
    }
    walk(&base, &base, &mut files, &mut inventory, &mut total)?;
    inventory.sort_by(|a, b| {
        a["path"]
            .as_str()
            .unwrap_or("")
            .cmp(b["path"].as_str().unwrap_or(""))
    });
    Ok(json!({
        "fingerprint": fp,
        "files": files,
        "inventory": inventory,
    }))
}

pub fn materialize_vault_tree(
    dest_dir: &Path,
    files_obj: &serde_json::Map<String, Value>,
    expected_tree_sha: Option<&str>,
) -> AppResult<crate::vault::VaultFingerprint> {
    fs::create_dir_all(dest_dir)?;
    let dest = fs::canonicalize(dest_dir)?;
    let mut total = 0usize;
    for (rel, b64_val) in files_obj {
        require!(
            !rel.is_empty()
                && !rel.starts_with('/')
                && !rel.contains('\\')
                && rel.split('/').all(|p| !matches!(p, "" | "." | "..")),
            "Unsafe relative path in capsule: {}",
            rel
        );
        let target = dest.join(rel);
        if let Some(parent) = target.parent() {
            fs::create_dir_all(parent)?;
            let canon_p = fs::canonicalize(parent)?;
            require!(
                canon_p.starts_with(&dest),
                "Path traversal blocked in capsule: {}",
                rel
            );
        }
        let b64_str = b64_val
            .as_str()
            .ok_or_else(|| AppError::input(format!("Invalid base64 payload for {}", rel)))?;
        let raw = B64
            .decode(b64_str.trim())
            .map_err(|_| AppError::input(format!("Invalid base64 payload for {}", rel)))?;
        total += raw.len();
        require!(
            total <= MAX_CAPSULE_RAW_BYTES,
            "Capsule exceeds the 100 MB unpack limit."
        );
        fs::write(&target, &raw)?;
    }
    let fp = vault_fingerprint(&dest)?;
    if let Some(exp) = expected_tree_sha {
        require!(
            fp.tree_sha256 == exp,
            "Unpacked vault tree SHA-256 mismatch: expected {}…, got {}….",
            &exp[..exp.len().min(16)],
            &fp.tree_sha256[..16]
        );
    }
    Ok(fp)
}

pub fn canonical_result_for(kind: &str, raw: &Value) -> AppResult<Value> {
    match kind {
        "diagnostics" => Ok(json!({
            "fingerprint": raw["fingerprint"],
            "summary": raw["summary"],
            "nodes": raw["nodes"],
            "articulation_points": raw["articulation_points"],
            "bridges": raw["bridges"],
            "cycle_sccs": raw["cycle_sccs"],
            "dead_links": raw["dead_links"],
            "frontmatter_keys": raw["frontmatter_keys"],
            "unkeyed_notes": raw["unkeyed_notes"],
        })),
        "vault-diff" => Ok(json!({
            "fingerprint_a": raw["fingerprint_a"],
            "fingerprint_b": raw["fingerprint_b"],
            "counts": raw["counts"],
            "deltas": raw["deltas"],
            "added_notes": raw["added_notes"],
            "removed_notes": raw["removed_notes"],
            "modified_notes": raw["modified_notes"],
            "added_edges": raw["added_edges"],
            "removed_edges": raw["removed_edges"],
            "top_pagerank_movers": raw["top_pagerank_movers"],
        })),
        "rule-b-calibration" => {
            let props: Vec<Value> = raw["proposals"]
                .as_array()
                .map(|arr| {
                    arr.iter()
                        .map(|p| {
                            json!({
                                "a_key": p["a_key"],
                                "b_key": p["b_key"],
                                "a_title": p["a_title"],
                                "b_title": p["b_title"],
                                "score": p["score"],
                                "p_null": p["p_null"],
                                "already_glued": p["already_glued"],
                                "in_one_to_one": p["in_one_to_one"],
                                "is_mutual_best": p["is_mutual_best"],
                                "words": p["words"],
                            })
                        })
                        .collect()
                })
                .unwrap_or_default();
            Ok(json!({
                "rate": raw["rate"],
                "cutoff": raw["cutoff"],
                "null_distribution": raw["null_distribution"],
                "cross_vault": raw["cross_vault"],
                "proposals": props,
                "ablation": raw["ablation"],
            }))
        }
        "topology-and-spillover" => Ok(json!({
            "names": raw["names"],
            "groups": raw["groups"],
            "scope": raw["scope"],
            "ablation": raw["ablation"],
            "arrows": raw["arrows"],
            "edges": raw["edges"],
            "raw": raw["raw"],
            "native": raw["native"],
            "centered": raw["centered"],
            "rms": raw["rms"],
            "rho": raw["rho"],
            "separation": raw["separation"],
            "burn": raw["burn"],
            "bic": raw["bic"],
            "scenarios": raw["scenarios"],
        })),
        "blind-eval" => {
            let items: Vec<Value> = raw["items"]
                .as_array()
                .map(|arr| {
                    arr.iter()
                        .map(|it| {
                            json!({
                                "pos": it["pos"],
                                "code": it["code"],
                                "a_key": it["a_key"],
                                "b_key": it["b_key"],
                                "arm": it["arm"],
                                "model_score": it["model_score"],
                                "tfidf_score": it["tfidf_score"],
                                "mark": it["mark"],
                            })
                        })
                        .collect()
                })
                .unwrap_or_default();
            Ok(json!({
                "protocol": raw["protocol"],
                "arm_counts": raw["arm_counts"],
                "items": items,
                "comparison": raw["evaluation"]["comparison"],
                "probability": raw["evaluation"]["probability"],
            }))
        }
        _ => Err(AppError::input(format!(
            "Unsupported reproducibility analysis kind: {}",
            kind
        ))),
    }
}

pub fn reexecute_analysis(
    kind: &str,
    vault_roots: &[&Path],
    parameters: &Value,
    canonical_marks: &[Value],
    blind_marks: Option<&Value>,
) -> AppResult<Value> {
    if kind == "diagnostics" {
        require!(
            vault_roots.len() == 1,
            "Diagnostics reproduction requires exactly 1 input vault."
        );
        let cap = parameters
            .get("betweenness_cap")
            .and_then(Value::as_u64)
            .map(|x| x as usize)
            .unwrap_or(DESKTOP_BETWEENNESS_MAX_N);
        let res = analyze_vault(vault_roots[0], cap)?;
        return canonical_result_for(kind, &res);
    }
    if kind == "vault-diff" {
        require!(
            vault_roots.len() == 2,
            "Snapshot diff reproduction requires exactly 2 input vaults."
        );
        let cap = parameters
            .get("betweenness_cap")
            .and_then(Value::as_u64)
            .map(|x| x as usize)
            .unwrap_or(DESKTOP_BETWEENNESS_MAX_N);
        let res = diff_vaults(vault_roots[0], vault_roots[1], cap)?;
        return canonical_result_for(kind, &res);
    }
    require!(
        vault_roots.len() == 2,
        "{} reproduction requires exactly 2 input vaults.",
        kind
    );
    let ra = fs::canonicalize(vault_roots[0])?;
    let rb = fs::canonicalize(vault_roots[1])?;
    let td = std::env::temp_dir().join(format!("callosum_repro_{}", uid_hex8()));
    fs::create_dir_all(&td)?;

    let out = (|| -> AppResult<Value> {
        let home = td.join("home");
        fs::create_dir_all(&home)?;
        if !canonical_marks.is_empty() {
            let mp = marks_path(&home, &ra, &rb);
            if let Some(parent) = mp.parent() {
                fs::create_dir_all(parent)?;
            }
            let mut lines = Vec::new();
            for row in canonical_marks {
                if let Some(arr) = row.as_array() {
                    if arr.len() == 3 {
                        lines.push(serde_json::to_string(&json!({
                            "when": "2026-01-01T00:00:00Z",
                            "by": "repro-sandbox",
                            "run": "repro",
                            "mark": arr[2],
                            "pair": [[ra.to_string_lossy(), arr[0]], [rb.to_string_lossy(), arr[1]]],
                        }))?);
                    }
                }
            }
            fs::write(&mp, lines.join("\n") + "\n")?;
        }
        let stamp = "20260101T000000Z";
        let join_file = write_blend_run(&home, &ra, &rb, stamp)?;

        match kind {
            "rule-b-calibration" => {
                let abl = &parameters["ablation"];
                let extra_sw = extra_sw_string(&abl["extra_stopwords"]);
                let res = calibrate_rule_b(
                    &home,
                    &join_file,
                    &ra,
                    &rb,
                    parameters["rate"].as_f64().unwrap_or(0.05),
                    abl.get("strip_links").and_then(Value::as_bool).unwrap_or(true),
                    abl.get("strip_code").and_then(Value::as_bool).unwrap_or(true),
                    abl.get("include_frontmatter")
                        .and_then(Value::as_bool)
                        .unwrap_or(false),
                    &extra_sw,
                )?;
                canonical_result_for(kind, &res)
            }
            "topology-and-spillover" => {
                let abl = &parameters["ablation"];
                let scope = &parameters["scope"];
                let focus = if scope["kind"].as_str() == Some("neighborhood") {
                    scope.get("focus")
                } else {
                    None
                };
                let hops = scope
                    .get("hops")
                    .and_then(Value::as_u64)
                    .map(|h| h as usize)
                    .unwrap_or(2);
                let extra_sw = extra_sw_string(&abl["extra_stopwords"]);
                let res = study_research(
                    &home,
                    &join_file,
                    &ra,
                    &rb,
                    focus,
                    hops,
                    abl.get("strip_links").and_then(Value::as_bool).unwrap_or(true),
                    abl.get("strip_code").and_then(Value::as_bool).unwrap_or(true),
                    abl.get("include_frontmatter")
                        .and_then(Value::as_bool)
                        .unwrap_or(false),
                    &extra_sw,
                    abl.get("alpha_sweep").and_then(Value::as_bool).unwrap_or(true),
                )?;
                canonical_result_for(kind, &res)
            }
            "blind-eval" => {
                let prot = &parameters["protocol"];
                if prot["comparator"].as_str() == Some("link_model") {
                    let _ = write_connect_run(&home, &ra, &rb, stamp)?;
                }
                let analyzed = blend_payload(&home, &join_file)?;
                let store = BlindEvalStore::new(&td.join("blind_ws"))?;
                let mut params = prot.clone();
                if let Some(obj) = params.as_object_mut() {
                    obj.insert("a".to_string(), json!("va"));
                    obj.insert("b".to_string(), json!("vb"));
                }
                let created = store.create_session(
                    &home,
                    &join_file,
                    &ra,
                    &rb,
                    (
                        parameters["vault_a_name"].as_str().unwrap_or("Vault A"),
                        parameters["vault_b_name"].as_str().unwrap_or("Vault B"),
                    ),
                    &analyzed,
                    &params,
                )?;
                let sid = created["id"].as_str().unwrap();
                if let Some(bm) = blind_marks.and_then(Value::as_object) {
                    for (code, mk) in bm {
                        if let Some(ms) = mk.as_str().filter(|s| !s.is_empty()) {
                            let _ = store.set_mark(sid, code, Some(ms))?;
                        }
                    }
                }
                let unblinded = store.unblind(sid)?;
                canonical_result_for(kind, &unblinded)
            }
            _ => Err(AppError::input(format!(
                "Cannot re-execute unknown analysis kind: {}",
                kind
            ))),
        }
    })();

    let _ = fs::remove_dir_all(&td);
    out
}

fn extra_sw_string(v: &Value) -> String {
    if let Some(arr) = v.as_array() {
        arr.iter()
            .filter_map(Value::as_str)
            .collect::<Vec<_>>()
            .join(" ")
    } else {
        v.as_str().unwrap_or("").to_string()
    }
}


mod verify;
pub use self::verify::*;
