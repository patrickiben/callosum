use std::collections::HashSet;
use std::fs;
use std::path::Path;

use base64::engine::general_purpose::STANDARD as B64;
use base64::Engine;
use serde_json::{json, Value};

use crate::require;
use crate::util::{
    canonical_sha256, now_iso, uid_hex8, AppError, AppResult,
};
use super::*;

pub fn build_repro_capsule(
    kind: &str,
    vault_items: &[Value],
    parameters: Value,
    canonical_payload: &Value,
    canonical_marks: Vec<Value>,
    blind_marks: Option<Value>,
) -> AppResult<Value> {
    let payload_sha = canonical_sha256(canonical_payload)?;
    let payload_bytes = crate::util::canonical_json_bytes(canonical_payload)?.len();
    let marks_sha = canonical_sha256(&Value::Array(canonical_marks.clone()))?;
    let mut embedded_vaults = Vec::with_capacity(vault_items.len());
    for vm in vault_items {
        let root = Path::new(vm["root"].as_str().unwrap_or(""));
        let ser = serialize_vault_tree(root)?;
        embedded_vaults.push(json!({
            "id": vm["id"],
            "name": vm["name"],
            "kind": vm["kind"],
            "tree_sha256": ser["fingerprint"]["tree_sha256"],
            "file_count": ser["fingerprint"]["files"],
            "bytes": ser["fingerprint"]["bytes"],
            "inventory": ser["inventory"],
            "files": ser["files"],
        }));
    }
    let mut cap = json!({
        "schema": REPRO_CAPSULE_SCHEMA,
        "kind": kind,
        "written": now_iso(),
        "by": "Callosum · Research (Native Rust Desktop)",
        "environment": code_manifest()?,
        "parameters": parameters,
        "canonical_marks": canonical_marks,
        "marks_sha256": marks_sha,
        "blind_marks": blind_marks,
        "vaults": embedded_vaults,
        "result_sha256": payload_sha,
        "result_bytes": payload_bytes,
    });
    let cap_sha = canonical_sha256(&cap)?;
    cap["capsule_sha256"] = json!(cap_sha);
    Ok(cap)
}

pub fn compare_code_manifests(recorded: &Value, current: &Value) -> (bool, bool, Vec<String>) {
    let mut findings = Vec::new();
    let Some(rec_mods) = recorded.get("modules").and_then(Value::as_object) else {
        return (
            false,
            false,
            vec!["Manifest does not include an executable code lock.".to_string()],
        );
    };
    let rec_rt = recorded["runtime"].as_str().unwrap_or("");
    let cross_lang = rec_rt.contains("pyodide") || rec_rt.contains("CPython");
    if cross_lang {
        findings.push(format!(
            "Cross-runtime verification: capsule recorded in {}, re-executed natively in {}.",
            rec_rt,
            current["runtime"].as_str().unwrap_or("Rust")
        ));
        return (false, true, findings);
    }
    let cur_mods = current["modules"].as_object().unwrap();
    let all_keys: HashSet<&String> = rec_mods.keys().chain(cur_mods.keys()).collect();
    let mut changed: Vec<String> = all_keys
        .into_iter()
        .filter(|k| rec_mods.get(*k) != cur_mods.get(*k))
        .cloned()
        .collect();
    changed.sort();
    if !changed.is_empty() {
        findings.push(format!(
            "Code digest mismatch across {} module(s): {}",
            changed.len(),
            changed.iter().take(8).cloned().collect::<Vec<_>>().join(", ")
        ));
    }
    (changed.is_empty(), false, findings)
}

pub fn build_scope_table(
    inputs_ok: bool,
    code_ok: bool,
    cross_lang: bool,
    reproduced: bool,
    controls_res: Option<&Value>,
) -> Vec<Value> {
    let mut rows = vec![
        json!({
            "key": "witness",
            "scope": "Verified from retained witnesses",
            "status": if inputs_ok && (code_ok || (cross_lang && reproduced)) { "established" } else if inputs_ok { "drifted" } else { "failed" },
            "meaning": if cross_lang && inputs_ok {
                "SHA-256 match on every primary vault file and canonical pair-marks ledger (cross-language Python ↔ Rust verification)."
            } else {
                "SHA-256 match on every primary vault file, canonical pair-marks ledger, and engine code lock."
            },
        }),
        json!({
            "key": "replay",
            "scope": "Replayed derived results",
            "status": if reproduced { "established" } else { "failed" },
            "meaning": "Recorded canonical result_sha256 matches recomputed output bit-for-bit under the frozen parameters.",
        }),
        json!({
            "key": "regenerate",
            "scope": "Regenerated from primary inputs",
            "status": if inputs_ok && reproduced { "established" } else { "failed" },
            "meaning": "Unpacked primary notes only into an isolated sandbox (zero prior outputs exposed) and re-ran from scratch.",
        }),
    ];
    if let Some(ctrl) = controls_res {
        let ok = ctrl["all_caught"].as_bool().unwrap_or(false);
        rows.push(json!({
            "key": "controls",
            "scope": "Archive & negative-control checks",
            "status": if ok { "established" } else { "failed" },
            "meaning": format!("{}/{} deliberate corruptions rejected loudly on throwaway copies (missing file, 1-byte flip, tampered summary).", ctrl["caught"], ctrl["total"]),
        }));
    }
    rows.push(json!({
        "key": "implementation",
        "scope": "Independent implementation",
        "status": if cross_lang && inputs_ok && reproduced { "established" } else { "out_of_scope" },
        "meaning": if cross_lang && inputs_ok && reproduced {
            "Established: Python/Pyodide capsule reproduced bit-for-bit by the independent clean-room native Rust engine."
        } else {
            "Not established by re-running the same codebase; requires cross-verifying between the Python and native Rust engines."
        },
    }));
    rows.push(json!({
        "key": "validity",
        "scope": "Mathematical validity",
        "status": "out_of_scope",
        "meaning": "Not established by bit-exact replay; requires domain and methodological review of estimands and assumptions.",
    }));
    rows.push(json!({
        "key": "replication",
        "scope": "Third-party replication",
        "status": "out_of_scope",
        "meaning": "Not established by local verification; requires an independent investigator and separate environment.",
    }));
    rows
}

pub fn verify_repro_capsule(capsule_doc: &Value, run_controls: bool) -> AppResult<Value> {
    require!(
        capsule_doc["schema"].as_str() == Some(REPRO_CAPSULE_SCHEMA),
        "Expected a self-contained Callosum reproducibility capsule ({}).",
        REPRO_CAPSULE_SCHEMA
    );
    let mut findings = Vec::new();
    let mut copy = capsule_doc
        .as_object()
        .cloned()
        .ok_or_else(|| AppError::input("Invalid capsule JSON."))?;
    let recorded_cap_sha = copy
        .remove("capsule_sha256")
        .and_then(|v| v.as_str().map(ToOwned::to_owned))
        .unwrap_or_default();
    let expected_cap_sha = canonical_sha256(&Value::Object(copy))?;
    let manifest_ok = recorded_cap_sha == expected_cap_sha;
    if !manifest_ok {
        findings.push("Capsule SHA-256 envelope mismatch (file was edited after export).".to_string());
    }

    let cur_env = code_manifest()?;
    let (code_holds, cross_lang, code_findings) =
        compare_code_manifests(&capsule_doc["environment"], &cur_env);
    findings.extend(code_findings);

    let raw_vaults = capsule_doc["vaults"]
        .as_array()
        .filter(|a| !a.is_empty())
        .ok_or_else(|| AppError::input("Reproducibility capsule contains no embedded input vaults."))?;

    let empty_marks = Vec::new();
    let canonical_marks = capsule_doc
        .get("canonical_marks")
        .and_then(Value::as_array)
        .unwrap_or(&empty_marks);
    let marks_sha = canonical_sha256(&Value::Array(canonical_marks.clone()))?;
    let empty_sha = canonical_sha256(&json!([]))?;
    let exp_marks_sha = capsule_doc
        .get("marks_sha256")
        .and_then(Value::as_str)
        .unwrap_or(&empty_sha);
    let mut inputs_ok = marks_sha == exp_marks_sha;
    if !inputs_ok {
        findings.push("Embedded pair marks SHA-256 does not match capsule marks_sha256.".to_string());
    }

    let td = std::env::temp_dir().join(format!("callosum_cap_verify_{}", uid_hex8()));
    fs::create_dir_all(&td)?;
    let mut input_checks = Vec::new();
    let mut unpacked_dirs = Vec::new();

    for (idx, v) in raw_vaults.iter().enumerate() {
        let vdir = td.join(format!("v{}", idx));
        let vname = v["name"].as_str().unwrap_or("vault");
        let exp_sha = v["tree_sha256"].as_str().unwrap_or("");
        match v["files"]
            .as_object()
            .ok_or_else(|| AppError::input("Invalid vault files map."))
            .and_then(|fmap| materialize_vault_tree(&vdir, fmap, None))
        {
            Ok(fp) => {
                let holds = fp.tree_sha256 == exp_sha;
                if !holds {
                    inputs_ok = false;
                    findings.push(format!("Embedded vault “{}” failed SHA-256 tree check.", vname));
                }
                input_checks.push(json!({
                    "name": vname,
                    "status": if holds { "holds" } else { "changed" },
                    "expected_sha256": exp_sha,
                    "current_sha256": fp.tree_sha256,
                    "expected_files": v["file_count"],
                    "current_files": fp.files,
                }));
                unpacked_dirs.push(vdir);
            }
            Err(e) => {
                inputs_ok = false;
                findings.push(format!("Vault “{}” unpack error: {}", vname, e));
                input_checks.push(json!({"name": vname, "status": "corrupt"}));
            }
        }
    }

    let mut reproduced = false;
    let mut recomputed_sha: Option<String> = None;
    let mut reexec_error: Option<String> = None;
    let kind = capsule_doc["kind"].as_str().unwrap_or("");

    if inputs_ok && unpacked_dirs.len() == raw_vaults.len() {
        let refs: Vec<&Path> = unpacked_dirs.iter().map(Path::new).collect();
        match reexecute_analysis(
            kind,
            &refs,
            &capsule_doc["parameters"],
            canonical_marks,
            capsule_doc.get("blind_marks"),
        ) {
            Ok(recomputed) => {
                let sha = canonical_sha256(&recomputed)?;
                reproduced = Some(sha.as_str()) == capsule_doc["result_sha256"].as_str();
                if !reproduced {
                    findings.push(format!(
                        "Re-executed output SHA-256 diverged (expected {}…, recomputed {}…).",
                        &capsule_doc["result_sha256"].as_str().unwrap_or("")[..16.min(capsule_doc["result_sha256"].as_str().unwrap_or("").len())],
                        &sha[..16]
                    ));
                }
                recomputed_sha = Some(sha);
            }
            Err(e) => {
                reexec_error = Some(e.message().to_string());
                findings.push(format!("Clean-sandbox re-execution failed: {}", e));
            }
        }
    }
    let _ = fs::remove_dir_all(&td);

    let controls_res = if run_controls && manifest_ok && inputs_ok && reproduced {
        Some(run_negative_controls(capsule_doc)?)
    } else {
        None
    };
    let controls_ok = controls_res
        .as_ref()
        .map(|c| c["all_caught"].as_bool().unwrap_or(false))
        .unwrap_or(true);
    let fully = manifest_ok && inputs_ok && reproduced && controls_ok;

    Ok(json!({
        "mode": "capsule",
        "holds": fully && (code_holds || cross_lang),
        "fully_reproduced": fully,
        "manifest_holds": manifest_ok,
        "code_holds": code_holds,
        "cross_language_verified": cross_lang && fully,
        "inputs_hold": inputs_ok,
        "reproduced": reproduced,
        "negative_controls": controls_res,
        "scope_table": build_scope_table(inputs_ok, code_holds, cross_lang, reproduced, controls_res.as_ref()),
        "kind": kind,
        "written": capsule_doc["written"],
        "parameters": capsule_doc["parameters"],
        "recorded_environment": capsule_doc["environment"],
        "current_environment": cur_env,
        "result_sha256": capsule_doc["result_sha256"],
        "recorded_result_sha256": capsule_doc["result_sha256"],
        "recomputed_result_sha256": recomputed_sha,
        "reexec_error": reexec_error,
        "inputs": input_checks,
        "findings": findings,
    }))
}

pub fn run_negative_controls(capsule_doc: &Value) -> AppResult<Value> {
    let mut checks = Vec::new();
    let first_rel = capsule_doc["vaults"]
        .as_array()
        .and_then(|a| a.first())
        .and_then(|v| v["files"].as_object())
        .and_then(|m| m.keys().min().cloned());

    if let Some(rel) = first_rel {
        // 1. Missing file
        let mut mut1 = capsule_doc.clone();
        mut1["vaults"][0]["files"]
            .as_object_mut()
            .unwrap()
            .remove(&rel);
        let r1 = verify_repro_capsule(&mut1, false)?;
        let c1 = !r1["inputs_hold"].as_bool().unwrap_or(true)
            && !r1["fully_reproduced"].as_bool().unwrap_or(true);
        checks.push(json!({
            "id": "missing_primary_file",
            "label": "Missing primary file (stale summary intact)",
            "caught": c1,
            "detail": format!("Removed {}; inputs_hold={}, fully_reproduced={}.", rel, r1["inputs_hold"], r1["fully_reproduced"]),
        }));

        // 2. 1-byte flip
        let mut mut2 = capsule_doc.clone();
        let orig = B64
            .decode(mut2["vaults"][0]["files"][&rel].as_str().unwrap_or(""))
            .unwrap_or_default();
        let mut flipped = if orig.is_empty() { vec![b'X'] } else { orig };
        flipped[0] ^= 0x01;
        mut2["vaults"][0]["files"][&rel] = json!(B64.encode(&flipped));
        let r2 = verify_repro_capsule(&mut2, false)?;
        let c2 = !r2["inputs_hold"].as_bool().unwrap_or(true)
            && !r2["fully_reproduced"].as_bool().unwrap_or(true);
        checks.push(json!({
            "id": "single_byte_perturbation",
            "label": "1-byte input flip (stale summary intact)",
            "caught": c2,
            "detail": format!("Flipped 1 byte in {}; inputs_hold={}, fully_reproduced={}.", rel, r2["inputs_hold"], r2["fully_reproduced"]),
        }));
    }

    // 3. Tampered result_sha256 with re-sealed envelope
    let mut mut3 = capsule_doc.clone();
    let rec = mut3["result_sha256"]
        .as_str()
        .unwrap_or("0000000000000000000000000000000000000000000000000000000000000000")
        .to_string();
    let first_ch = if rec.starts_with('1') { '2' } else { '1' };
    mut3["result_sha256"] = json!(format!("{}{}", first_ch, &rec[1..]));
    let mut body3 = mut3.as_object().cloned().unwrap();
    body3.remove("capsule_sha256");
    let resealed = canonical_sha256(&Value::Object(body3))?;
    mut3["capsule_sha256"] = json!(resealed);
    let r3 = verify_repro_capsule(&mut3, false)?;
    let c3 = r3["inputs_hold"].as_bool().unwrap_or(false)
        && !r3["reproduced"].as_bool().unwrap_or(true)
        && !r3["fully_reproduced"].as_bool().unwrap_or(true);
    checks.push(json!({
        "id": "tampered_result_summary",
        "label": "Tampered output digest with intact primary inputs",
        "caught": c3,
        "detail": format!("Inputs held ({}), re-execution caught output divergence (reproduced={}).", r3["inputs_hold"], r3["reproduced"]),
    }));

    let caught = checks
        .iter()
        .filter(|c| c["caught"].as_bool() == Some(true))
        .count();
    Ok(json!({
        "all_caught": !checks.is_empty() && caught == checks.len(),
        "caught": caught,
        "total": checks.len(),
        "checks": checks,
    }))
}
