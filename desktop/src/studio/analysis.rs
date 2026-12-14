use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};

use serde_json::{json, Value};

use crate::link_model::write_connect_run;
use crate::pushout::{
    blend_payload,
    latest_run_file, marks_path, write_blend_run, write_similar_run,
};
use crate::repro::{
    build_scope_table, canonical_marks_for_pair,
    code_manifest, compare_code_manifests, reexecute_analysis, TRACE_SCHEMA,
};
use crate::require;
use crate::util::{
    atomic_write, canonical_json_bytes, canonical_sha256, now_iso, read_json_or, save_json_pretty,
    sha256_bytes, AppError, AppResult,
};
use crate::vault::{
    markdown_files, vault_fingerprint,
};
use super::*;

impl DesktopStudio {
    pub(super) fn analyze_pair(&self, data: &Value) -> AppResult<Value> {
        let (home, ra, rb, ia, ib) = self.pair_paths(data)?;
        fs::create_dir_all(&home)?;
        let kind = data.get("mode").and_then(Value::as_str).unwrap_or("compare");
        require!(
            matches!(kind, "compare" | "load" | "connect" | "similar"),
            "Unknown comparison mode."
        );
        let latest = latest_run_file(&home, "vault_blend_", &ra, &rb, false);
        if latest.is_none() && kind == "load" {
            return Ok(json!({"rebuild": true}));
        }
        if kind != "load" {
            require!(
                !markdown_files(&ra)?.is_empty() && !markdown_files(&rb)?.is_empty(),
                "One of the selected maps is empty or unavailable."
            );
        }

        let fresh_blend = kind == "compare" || latest.is_none();
        let mut messages: Vec<String> = Vec::new();
        let file = if fresh_blend {
            let stamp = Self::next_unique_stamp(&home);
            let f = write_blend_run(&home, &ra, &rb, &stamp)?;
            let na = markdown_files(&ra)?.len();
            let nb = markdown_files(&rb)?.len();
            if na * nb <= 4_000_000 {
                let s_stamp = Self::next_unique_stamp(&home);
                if let Err(e) = write_similar_run(&home, &ra, &rb, &s_stamp) {
                    messages.push(format!("Wording comparison unavailable. {}", e));
                }
            } else {
                messages.push(
                    "Over four million potential pairs. Run wording comparison separately if needed."
                        .to_string(),
                );
            }
            f
        } else {
            latest.unwrap().0
        };

        if kind == "connect" {
            let stamp = Self::next_unique_stamp(&home);
            let _ = write_connect_run(&home, &ra, &rb, &stamp)?;
        }
        if kind == "similar" {
            let stamp = Self::next_unique_stamp(&home);
            let _ = write_similar_run(&home, &ra, &rb, &stamp)?;
        }

        let mut result = blend_payload(&home, &file)?;
        let mp = marks_path(&home, &ra, &rb);
        let cur_marks = if mp.is_file() {
            sha256_bytes(&fs::read(&mp)?)
        } else {
            "empty".to_string()
        };

        for (k, rfile_opt) in [
            ("graph", Some(file.clone())),
            (
                "connect",
                result["connect"]["file"].as_str().map(ToOwned::to_owned),
            ),
        ] {
            let Some(rf) = rfile_opt else { continue };
            let snap = home.join("out").join(format!("{}.decisions", rf));
            if (k == "graph" && fresh_blend) || (k == "connect" && kind == "connect") {
                atomic_write(&snap, cur_marks.as_bytes())?;
            } else if snap.is_file() && fs::read_to_string(&snap).unwrap_or_default() != cur_marks {
                if k == "graph" {
                    result["stale_join"] = json!(true);
                } else {
                    result["connect"] = Value::Null;
                }
            }
        }
        let stale = result["stale_join"].as_bool().unwrap_or(false)
            || !result["graph_trace"]["holds"].as_bool().unwrap_or(false);
        result["stale"] = json!(stale);
        if stale {
            for side in ["a", "b"] {
                if let Some(arr) = result[side]["nodes"].as_array_mut() {
                    for nd in arr {
                        if let Some(obj) = nd.as_object_mut() {
                            for k in ["t", "x", "sec", "fm"] {
                                obj.remove(k);
                            }
                        }
                    }
                }
            }
        }
        result["messages"] = json!(messages);
        save_json_pretty(&self.recent, &json!([ia["id"], ib["id"]]))?;
        if let Ok(mut cache) = self.last_analyzed.lock() {
            cache.insert(
                (
                    ia["id"].as_str().unwrap_or("").to_string(),
                    ib["id"].as_str().unwrap_or("").to_string(),
                ),
                result.clone(),
            );
        }
        Ok(result)
    }

    pub(super) fn build_provenance_trace(
        &self,
        kind: &str,
        vaults_meta: &[Value],
        parameters: Value,
        canonical_payload: &Value,
        marks_sha256: Option<String>,
    ) -> AppResult<Value> {
        let payload_bytes = canonical_json_bytes(canonical_payload)?;
        let payload_sha = sha256_bytes(&payload_bytes);
        let mut inputs = Vec::with_capacity(vaults_meta.len());
        for vm in vaults_meta {
            let root = Path::new(vm["root"].as_str().unwrap_or(""));
            let fp = vault_fingerprint(root)?;
            inputs.push(json!({
                "id": vm["id"],
                "name": vm["name"],
                "kind": vm["kind"],
                "tree_sha256": fp.tree_sha256,
                "files": fp.files,
                "bytes": fp.bytes,
            }));
        }
        let mut manifest = json!({
            "schema": TRACE_SCHEMA,
            "kind": kind,
            "written": now_iso(),
            "by": "Callosum · Research (Native Rust Desktop)",
            "environment": code_manifest()?,
            "inputs": inputs,
            "parameters": parameters,
            "marks_sha256": marks_sha256,
            "result_sha256": payload_sha,
            "result_bytes": payload_bytes.len(),
        });
        let trace_sha = canonical_sha256(&manifest)?;
        manifest["trace_sha256"] = json!(trace_sha);
        Ok(manifest)
    }

    pub(super) fn verify_trace_manifest(&self, trace_doc: &Value, reexecute: bool) -> AppResult<Value> {
        require!(
            trace_doc["schema"].as_str() == Some(TRACE_SCHEMA),
            "Choose a valid Callosum .trace.json manifest (schema {}).",
            TRACE_SCHEMA
        );
        let mut copy = trace_doc
            .as_object()
            .cloned()
            .ok_or_else(|| AppError::input("Invalid trace JSON."))?;
        let rec_trace_sha = copy
            .remove("trace_sha256")
            .and_then(|v| v.as_str().map(ToOwned::to_owned))
            .unwrap_or_default();
        let exp_trace_sha = canonical_sha256(&Value::Object(copy))?;
        let mut findings = Vec::new();
        let manifest_ok = rec_trace_sha == exp_trace_sha;
        if !manifest_ok {
            findings.push(
                "Trace manifest SHA-256 does not match its fields (file was edited after export)."
                    .to_string(),
            );
        }
        let cur_env = code_manifest()?;
        let (code_holds, cross_lang, code_findings) =
            compare_code_manifests(&trace_doc["environment"], &cur_env);
        findings.extend(code_findings);

        let raw_inputs = trace_doc["inputs"].as_array().cloned().unwrap_or_default();
        if raw_inputs.is_empty() {
            findings.push("Trace manifest contains no input vault records to verify.".to_string());
        }
        let lib_rows = read_json_or(&self.library, json!([]))?
            .as_array()
            .cloned()
            .unwrap_or_default();
        let by_id: HashMap<String, Value> = lib_rows
            .iter()
            .filter_map(|r| Some((r["id"].as_str()?.to_string(), r.clone())))
            .collect();
        let mut by_name: HashMap<String, Vec<Value>> = HashMap::new();
        for r in &lib_rows {
            if !r["archived"].as_bool().unwrap_or(false) {
                if let Some(n) = r["name"].as_str() {
                    by_name.entry(n.to_string()).or_default().push(r.clone());
                }
            }
        }

        let mut input_checks = Vec::new();
        let mut matched_items = Vec::new();
        let mut inputs_ok = !raw_inputs.is_empty();
        for inp in &raw_inputs {
            let item_opt = inp["id"]
                .as_str()
                .and_then(|id| by_id.get(id).cloned())
                .or_else(|| {
                    let cands = inp["name"].as_str().and_then(|n| by_name.get(n))?;
                    (cands.len() == 1).then(|| cands[0].clone())
                });
            let Some(item) = item_opt else {
                inputs_ok = false;
                let nm = inp["name"].as_str().unwrap_or("?");
                findings.push(format!("Input vault “{}” is absent or ambiguous in this workspace.", nm));
                input_checks.push(json!({"name": nm, "status": "missing"}));
                continue;
            };
            let root = Path::new(item["root"].as_str().unwrap_or(""));
            match vault_fingerprint(root) {
                Ok(fp) => {
                    let holds = Some(fp.tree_sha256.as_str()) == inp["tree_sha256"].as_str();
                    if !holds {
                        inputs_ok = false;
                        findings.push(format!(
                            "Input vault “{}” changed since export.",
                            item["name"].as_str().unwrap_or("")
                        ));
                    }
                    input_checks.push(json!({
                        "name": item["name"],
                        "id": item["id"],
                        "status": if holds { "holds" } else { "changed" },
                        "expected_sha256": inp["tree_sha256"],
                        "current_sha256": fp.tree_sha256,
                        "expected_files": inp["files"],
                        "current_files": fp.files,
                    }));
                    matched_items.push(item);
                }
                Err(e) => {
                    inputs_ok = false;
                    findings.push(format!("Input vault unreadable: {}", e));
                }
            }
        }

        let mut canonical_marks = Vec::new();
        if inputs_ok && matched_items.len() == 2 && !trace_doc["marks_sha256"].is_null() {
            let (home, ra, rb, _, _) = self.pair_paths(&json!({
                "a": matched_items[0]["id"],
                "b": matched_items[1]["id"],
            }))?;
            let (cm, cur_msha) = canonical_marks_for_pair(&home, &ra, &rb)?;
            if Some(cur_msha.as_str()) != trace_doc["marks_sha256"].as_str() {
                inputs_ok = false;
                findings.push(
                    "Pair pushout marks changed since export even though vault file trees matched."
                        .to_string(),
                );
            }
            canonical_marks = cm;
        }

        let mut reproduced = false;
        let mut recomputed_sha = None;
        let mut reexec_error = None;
        let kind = trace_doc["kind"].as_str().unwrap_or("");
        if reexecute
            && inputs_ok
            && matched_items.len() == raw_inputs.len()
            && matches!(
                kind,
                "diagnostics" | "vault-diff" | "rule-b-calibration" | "topology-and-spillover"
            )
        {
            let roots: Vec<PathBuf> = matched_items
                .iter()
                .map(|it| PathBuf::from(it["root"].as_str().unwrap_or("")))
                .collect();
            let refs: Vec<&Path> = roots.iter().map(PathBuf::as_path).collect();
            match reexecute_analysis(
                kind,
                &refs,
                &trace_doc["parameters"],
                &canonical_marks,
                None,
            ) {
                Ok(rec) => {
                    let sha = canonical_sha256(&rec)?;
                    reproduced = Some(sha.as_str()) == trace_doc["result_sha256"].as_str();
                    if !reproduced {
                        findings.push("Re-executed output SHA-256 diverged.".to_string());
                    }
                    recomputed_sha = Some(sha);
                }
                Err(e) => {
                    reexec_error = Some(e.message().to_string());
                    findings.push(format!("Workspace re-execution failed: {}", e));
                }
            }
        }

        let fully = manifest_ok && inputs_ok && reproduced;
        Ok(json!({
            "mode": "trace",
            "holds": fully && (code_holds || cross_lang),
            "fully_reproduced": fully,
            "manifest_holds": manifest_ok,
            "code_holds": code_holds,
            "cross_language_verified": cross_lang && fully,
            "inputs_hold": inputs_ok,
            "reproduced": reproduced,
            "negative_controls": Value::Null,
            "scope_table": build_scope_table(inputs_ok, code_holds, cross_lang, reproduced, None),
            "kind": kind,
            "written": trace_doc["written"],
            "parameters": trace_doc["parameters"],
            "recorded_environment": trace_doc["environment"],
            "current_environment": cur_env,
            "result_sha256": trace_doc["result_sha256"],
            "recorded_result_sha256": trace_doc["result_sha256"],
            "recomputed_result_sha256": recomputed_sha,
            "reexec_error": reexec_error,
            "inputs": input_checks,
            "findings": findings,
        }))
    }

}
