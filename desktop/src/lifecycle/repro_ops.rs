use std::collections::HashMap;
use std::path::Path;

use serde_json::{json, Value};

use crate::require;
use crate::util::{
    canonical_sha256, casefold, expand_tilde, sha256_str, uid_hex8, AppError, AppResult,
};
use super::*;

impl LifecycleStore {
    pub fn repro_action(
        &self,
        project_id: &str,
        data: &Value,
        local_source_override: Option<&Path>,
        stage1_lookup: &dyn Fn(&str) -> Option<Value>,
    ) -> AppResult<Value> {
        let events = self.read_events(project_id)?;
        let nodes_list = replay(&events, false);
        let nodes: HashMap<String, Value> = nodes_list
            .into_iter()
            .map(|n| (n["id"].as_str().unwrap_or("").to_string(), n))
            .collect();
        let key = data
            .get("target")
            .and_then(Value::as_str)
            .filter(|k| nodes.contains_key(*k))
            .ok_or_else(|| AppError::input("Select a current work step."))?;
        let v = &nodes[key];
        require!(
            v["current"].as_str() == Some(key) && v.get("dispatch").is_none_or(Value::is_null),
            "Select a current work step."
        );
        let phase = choice_str(
            data.get("phase").and_then(Value::as_str),
            &["plan", "capture", "test", "review", "loss"],
        )?;
        let reviewer = req_field(data, "reviewer", true, 180)?;
        let r_opt = v.get("repro").filter(|x| x.is_object());

        let body = if phase == "plan" {
            let rows = parse_census(&req_field(data, "census", true, 500_000)?)?;
            let timing = choice_str(
                Some(data.get("timing").and_then(Value::as_str).unwrap_or("before")),
                &["before", "existing"],
            )?;
            let anchor_digest = compute_anchor(&events)?["digest"]
                .as_str()
                .unwrap_or("")
                .to_string();
            json!({
                "op": "reproduction",
                "phase": "plan",
                "target": key,
                "subject": v["hash"],
                "reviewer": reviewer,
                "claim": req_field(data, "claim", true, 4000)?,
                "contract": req_field(data, "contract", true, 4000)?,
                "design": req_field(data, "design", true, 4000)?,
                "recipe": req_field(data, "recipe", true, 4000)?,
                "storage": req_field(data, "storage", false, 2000)?,
                "rows": rows,
                "anchor": anchor_digest,
                "timing": timing,
                "reason": req_field(data, "reason", r_opt.is_some(), 1800)?,
                "supersedes": r_opt.and_then(|r| r["plan"]["hash"].as_str()).unwrap_or(""),
            })
        } else {
            let r = r_opt.ok_or_else(|| AppError::input("Save an evidence plan first."))?;
            let plan = &r["plan"];
            let copy = &r["copy"];
            if phase == "loss" {
                let lkind = choice_str(
                    Some(data.get("kind").and_then(Value::as_str).unwrap_or("evidence")),
                    &["evidence", "result", "both"],
                )?;
                json!({
                    "op": "reproduction",
                    "phase": "loss",
                    "target": key,
                    "subject": v["hash"],
                    "reviewer": reviewer,
                    "plan": plan["hash"],
                    "reason": req_field(data, "reason", true, 3000)?,
                    "kind": lkind,
                })
            } else {
                require!(
                    r["failure"].as_str().unwrap_or("").is_empty(),
                    "Preserve this failed chain and start a new plan version for the repair."
                );
                if phase == "capture" {
                    require!(
                        copy.is_null(),
                        "Files already retained for this plan; start a new plan version to replace."
                    );
                    require!(
                        data.get("authorized").and_then(Value::as_bool) == Some(true),
                        "Confirm permission and privacy check before retaining copies."
                    );
                    let run_id = uid_hex8();
                    let dest = self.evidence_dir(project_id, &run_id)?;
                    let rows = plan["rows"].as_array().unwrap();
                    let src_from_data = data
                        .get("source_dir")
                        .and_then(Value::as_str)
                        .filter(|s| !s.trim().is_empty())
                        .map(|s| expand_tilde(s.trim()));
                    let eff_src = local_source_override.or(src_from_data.as_deref());
                    let manifest = copy_evidence_set(
                        rows,
                        &dest,
                        eff_src,
                        data.get("files").and_then(Value::as_array).map(Vec::as_slice),
                    )?;
                    let inv = canonical_sha256(&json!(manifest))?;
                    json!({
                        "op": "reproduction",
                        "phase": "capture",
                        "target": key,
                        "subject": v["hash"],
                        "reviewer": reviewer,
                        "plan": plan["hash"],
                        "run": run_id,
                        "manifest": manifest,
                        "inventory": inv,
                        "authorized": true,
                    })
                } else {
                    require!(!copy.is_null(), "Retain declared files first.");
                    let arch_dir = self.evidence_dir(
                        project_id,
                        copy["run"].as_str().unwrap_or(""),
                    )?;
                    let rows = plan["rows"].as_array().unwrap();
                    let manifest = copy["manifest"].as_array().unwrap();
                    if let Err(exc) = verify_evidence_archive(&arch_dir, rows, manifest) {
                        json!({
                            "op": "reproduction",
                            "phase": "loss",
                            "target": key,
                            "subject": v["hash"],
                            "reviewer": reviewer,
                            "plan": plan["hash"],
                            "archive": copy["hash"],
                            "reason": exc.message(),
                            "kind": "evidence",
                        })
                    } else if phase == "test" {
                        match run_archive_controls(rows, manifest, &arch_dir) {
                            Ok(controls) => json!({
                                "op": "reproduction",
                                "phase": "test",
                                "target": key,
                                "subject": v["hash"],
                                "reviewer": reviewer,
                                "plan": plan["hash"],
                                "archive": copy["hash"],
                                "controls": controls,
                            }),
                            Err(exc) => json!({
                                "op": "reproduction",
                                "phase": "loss",
                                "target": key,
                                "subject": v["hash"],
                                "reviewer": reviewer,
                                "plan": plan["hash"],
                                "archive": copy["hash"],
                                "reason": format!("Controls failed: {}", exc.message()),
                                "kind": "evidence",
                            }),
                        }
                    } else {
                        require!(
                            !r["test"].is_null(),
                            "Run negative-control archive tests first."
                        );
                        require!(
                            r["review"].is_null(),
                            "Assessment already recorded; start a new plan to revise."
                        );
                        let mut scopes = serde_json::Map::new();
                        for &s in SCOPES {
                            let sv = choice_str(
                                Some(
                                    data.get(s)
                                        .and_then(Value::as_str)
                                        .unwrap_or("not tested"),
                                ),
                                &["not tested", "supported", "limited"],
                            )?;
                            scopes.insert(s.to_string(), json!(sv));
                        }
                        require!(
                            scopes["regenerate"].as_str() == Some("supported")
                                || scopes["witness"].as_str() == Some("supported"),
                            "Mark either 'regenerate' or 'witness' supported, or flag a gap instead."
                        );
                        let clean_f = req_field(data, "clean", true, 4000)?;
                        let pos_f = req_field(data, "positive", true, 4000)?;
                        let neg_f = req_field(data, "negative", true, 4000)?;
                        let lim_f = req_field(data, "limits", true, 4000)?;
                        require!(
                            casefold(&pos_f) != casefold(&neg_f),
                            "Positive and negative controls must describe distinct outcomes."
                        );
                        require!(
                            data.get("isolated").and_then(Value::as_bool) == Some(true),
                            "Confirm clean isolated reconstruction conditions."
                        );
                        json!({
                            "op": "reproduction",
                            "phase": "review",
                            "target": key,
                            "subject": v["hash"],
                            "reviewer": reviewer,
                            "plan": plan["hash"],
                            "archive": copy["hash"],
                            "clean": clean_f,
                            "positive": pos_f,
                            "negative": neg_f,
                            "limits": lim_f,
                            "scopes": scopes,
                            "controls": r["test"]["hash"],
                            "isolated": true,
                        })
                    }
                }
            }
        };

        let ev = make_event(&events, body, project_id, None)?;
        self.append_event(project_id, &ev)?;
        self.get_project(project_id, None, stage1_lookup)
    }

    pub fn anchor_or_checkpoint(
        &self,
        project_id: &str,
        kind: &str,
        data: &Value,
        stage1_lookup: &dyn Fn(&str) -> Option<Value>,
    ) -> AppResult<Value> {
        let events = self.read_events(project_id)?;
        let drift = Self::check_stage1_drift(&events, stage1_lookup);
        let nodes_list = replay(&events, drift);
        let nodes: HashMap<String, Value> = nodes_list
            .into_iter()
            .map(|n| (n["id"].as_str().unwrap_or("").to_string(), n))
            .collect();
        let a = compute_anchor(&events)?;
        let root_id = a["root"].as_str().unwrap_or("");

        let body = if kind == "anchor" {
            require!(
                nodes[root_id]["status"].as_str() != Some("New decision"),
                "Reconcile the Stage 1 decision before pinning a statement."
            );
            json!({
                "op": "anchor",
                "target": root_id,
                "version": a["version"].as_u64().unwrap_or(0) + 1,
                "previousAnchor": a["digest"],
                "reviewer": req_field(data, "reviewer", true, 160)?,
                "reason": req_field(data, "reason", true, 1200)?,
                "statement": req_field(data, "statement", true, 4000)?,
                "boundaries": req_field(data, "boundaries", false, 4000)?,
                "success": req_field(data, "success", false, 4000)?,
            })
        } else {
            let key = data
                .get("target")
                .and_then(Value::as_str)
                .filter(|k| nodes.contains_key(*k))
                .ok_or_else(|| AppError::input("Choose one of the available steps."))?;
            require!(
                nodes[key]["current"].as_str() == Some(key),
                "Save checkpoints on the current version."
            );
            json!({
                "op": "checkpoint",
                "target": key,
                "anchorHash": a["digest"],
                "reviewer": req_field(data, "reviewer", true, 160)?,
                "done": req_field(data, "done", true, 4000)?,
                "open": req_field(data, "open", true, 4000)?,
                "next": req_field(data, "next", true, 4000)?,
                "evidence": req_field(data, "evidence", false, 2000)?,
            })
        };
        let ev = make_event(&events, body, project_id, None)?;
        self.append_event(project_id, &ev)?;
        self.get_project(project_id, None, stage1_lookup)
    }

    pub fn create_handoff(
        &self,
        project_id: &str,
        data: &Value,
        stage1_lookup: &dyn Fn(&str) -> Option<Value>,
    ) -> AppResult<Value> {
        let events = self.read_events(project_id)?;
        let nodes_list = replay(&events, false);
        let nodes: HashMap<String, Value> = nodes_list
            .iter()
            .map(|n| (n["id"].as_str().unwrap_or("").to_string(), n.clone()))
            .collect();
        let parent = data
            .get("target")
            .and_then(Value::as_str)
            .filter(|k| nodes.contains_key(*k))
            .ok_or_else(|| AppError::input("Choose one of the available steps."))?;
        require!(
            nodes[parent]["current"].as_str() == Some(parent),
            "Issue a handoff from the current step version."
        );
        let prompt_text = build_handoff_prompt(&events, &nodes, &nodes_list, parent, data)?;
        let prompt_sha = sha256_str(&prompt_text);
        let ident = uid_hex8();

        let owner = req_field(data, "recipient", true, 120)?;
        let notes = req_field(data, "question", true, 4000)?;
        let location = req_field(data, "targets", false, 2000)?;
        let scope = req_field(data, "acceptance", true, 2000)?;
        let title_raw = format!(
            "Handoff → {}: {}",
            owner,
            nodes[parent]["title"].as_str().unwrap_or("")
        );
        let title: String = title_raw.chars().take(200).collect();
        let disputed = if TRACED.contains(&nodes[parent]["status"].as_str().unwrap_or("")) {
            vec![parent]
        } else {
            Vec::new()
        };

        let mut obj = serde_json::Map::new();
        for &df in DETAIL_FIELDS {
            obj.insert(df.to_string(), json!(""));
        }
        obj.insert("owner".to_string(), json!(owner));
        obj.insert("notes".to_string(), json!(notes));
        obj.insert("location".to_string(), json!(location));
        obj.insert("scope".to_string(), json!(scope));
        obj.insert("op".to_string(), json!("record"));
        obj.insert("id".to_string(), json!(ident));
        obj.insert("family".to_string(), json!(ident));
        obj.insert("version".to_string(), json!(1));
        obj.insert("replaces".to_string(), json!(""));
        obj.insert("kind".to_string(), json!("Handoff"));
        obj.insert("title".to_string(), json!(title));
        obj.insert("parents".to_string(), json!([parent]));
        obj.insert("disputedInputs".to_string(), json!(disputed));
        obj.insert("stage1".to_string(), Value::Null);
        obj.insert("state".to_string(), json!("Active"));
        obj.insert(
            "dispatch".to_string(),
            json!({
                "recipient": owner,
                "targets": location,
                "acceptance": scope,
                "prompt": prompt_text,
                "prompt_sha256": prompt_sha,
            }),
        );
        let ev = make_event(&events, Value::Object(obj), project_id, None)?;
        self.append_event(project_id, &ev)?;
        let mut proj = self.get_project(project_id, None, stage1_lookup)?;
        proj["created_handoff"] = json!({
            "id": ident,
            "prompt": prompt_text,
            "prompt_sha256": prompt_sha,
        });
        Ok(proj)
    }

    pub fn hold_or_release_handoff(
        &self,
        project_id: &str,
        op_kind: &str,
        data: &Value,
        stage1_lookup: &dyn Fn(&str) -> Option<Value>,
    ) -> AppResult<Value> {
        let events = self.read_events(project_id)?;
        let nodes_list = replay(&events, false);
        let nodes: HashMap<String, Value> = nodes_list
            .into_iter()
            .map(|n| (n["id"].as_str().unwrap_or("").to_string(), n))
            .collect();
        let key = data
            .get("target")
            .and_then(Value::as_str)
            .filter(|k| nodes.contains_key(*k))
            .ok_or_else(|| AppError::input("Select a handoff reservation."))?;
        require!(
            nodes[key].get("dispatch").is_some_and(|d| !d.is_null()),
            "Select a handoff reservation."
        );
        let op = choice_str(Some(op_kind), &["hold", "release"])?;
        let ev = make_event(
            &events,
            json!({
                "op": op,
                "target": key,
                "reviewer": req_field(data, "reviewer", true, 160)?,
                "reason": req_field(data, "reason", true, 1200)?,
            }),
            project_id,
            None,
        )?;
        self.append_event(project_id, &ev)?;
        self.get_project(project_id, None, stage1_lookup)
    }

}
