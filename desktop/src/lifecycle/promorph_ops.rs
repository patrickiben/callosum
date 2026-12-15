use std::collections::HashMap;
use std::path::Path;

use serde_json::{json, Value};

use crate::require;
use crate::util::{
    canonical_sha256, clean_str, AppError, AppResult,
};
use super::*;

impl LifecycleStore {
    pub fn promorph_decompose(
        &self,
        data: &Value,
        stage1_lookup: &dyn Fn(&str) -> Option<Value>,
    ) -> AppResult<Value> {
        let raw_sub = req_field(data, "subtasks", true, 20_000)?;
        let lines: Vec<&str> = raw_sub
            .lines()
            .map(str::trim)
            .filter(|l| !l.is_empty())
            .collect();
        require!(
            lines.len() <= 24,
            "Decompose into at most 24 subtasks per pass."
        );

        let mut project_id = data
            .get("project")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_string();
        let mut parent_id = data
            .get("parent")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_string();

        let mut proj = if project_id.is_empty() {
            let title = req_field(data, "problem", true, 220)?;
            let goal_raw = req_field(data, "goal", false, 4000)?;
            let goal = if goal_raw.is_empty() {
                title.clone()
            } else {
                goal_raw
            };
            let ow_raw = req_field(data, "owner", false, 120)?;
            let owner = if ow_raw.is_empty() {
                "Program Lead".to_string()
            } else {
                ow_raw
            };
            let deliv = req_field(data, "deliverable", false, 2000)?;
            let created = self.create_project(
                &json!({"title": title, "notes": goal, "scope": deliv, "owner": owner}),
                None,
                stage1_lookup,
            )?;
            project_id = created["project"].as_str().unwrap_or("").to_string();
            parent_id = created["anchor"]["root"].as_str().unwrap_or("").to_string();
            created
        } else {
            let loaded = self.get_project(&project_id, None, stage1_lookup)?;
            if parent_id.is_empty() {
                parent_id = loaded["anchor"]["root"].as_str().unwrap_or("").to_string();
            }
            loaded
        };

        let default_cycle = ["Source", "Decision", "Task", "Run", "Result", "Check"];
        let mut created_ids: Vec<String> = Vec::new();
        let chain_flag = data
            .get("chain_gate")
            .and_then(Value::as_bool)
            .unwrap_or(false);
        let def_ctx_raw = req_field(data, "default_context_mode", false, 40)?;
        let def_ctx_override = if CONTEXT_MODES.contains(&def_ctx_raw.as_str()) {
            def_ctx_raw
        } else {
            String::new()
        };
        let def_budget_override = req_field(data, "token_budget", false, 40)?;
        let def_ro_override = req_field(data, "read_only", false, 1200)?;
        let def_stop_override = req_field(data, "stop_rule", false, 1200)?;
        let def_gate_override = req_field(data, "verify_gate", false, 1200)?;

        for (idx, line) in lines.iter().enumerate() {
            let parts: Vec<&str> = line.split('|').map(str::trim).collect();
            let st_title = clean_str(parts[0], 220)?.trim().to_string();
            require!(
                !st_title.is_empty(),
                "Empty subtask title on line {}.",
                idx + 1
            );
            let st_role = if parts.len() > 1 {
                clean_str(parts[1], 120)?.trim().to_string()
            } else {
                String::new()
            };
            let st_deliv = if parts.len() > 2 {
                clean_str(parts[2], 1200)?.trim().to_string()
            } else {
                String::new()
            };
            let st_kind = if parts.len() > 3 && KINDS[1..].contains(&parts[3]) {
                parts[3]
            } else {
                default_cycle[idx.min(default_cycle.len() - 1)]
            };
            let st_ctx = if parts.len() > 4 && CONTEXT_MODES.contains(&parts[4]) {
                parts[4].to_string()
            } else {
                def_ctx_override.clone()
            };
            let st_ws = if parts.len() > 5 {
                clean_str(parts[5], 1200)?.trim().to_string()
            } else {
                String::new()
            };
            let (def_role, _) = promorph_role(st_kind);
            let role_final = if st_role.is_empty() {
                def_role.to_string()
            } else {
                st_role
            };
            let mandate = format!(
                "As {}, I own “{}” and deliver {} before downstream work proceeds.",
                role_final,
                st_title,
                if st_deliv.is_empty() {
                    "a verified artifact"
                } else {
                    &st_deliv
                }
            );
            let is_gate = chain_flag
                && idx + 1 == lines.len()
                && created_ids.len() >= 2
                && matches!(st_kind, "Result" | "Check");
            let parents = if is_gate {
                created_ids.clone()
            } else {
                vec![parent_id.clone()]
            };
            let eff_deliv = if st_deliv.is_empty() {
                st_title.clone()
            } else {
                st_deliv
            };

            let mut pm_obj = serde_json::Map::new();
            pm_obj.insert("role".to_string(), json!(role_final));
            pm_obj.insert("mandate".to_string(), json!(mandate));
            pm_obj.insert("deliverable".to_string(), json!(eff_deliv));
            if !st_ctx.is_empty() {
                pm_obj.insert("context_mode".to_string(), json!(st_ctx));
            }
            if !def_budget_override.is_empty() {
                pm_obj.insert("token_budget".to_string(), json!(def_budget_override));
            }
            if !def_ro_override.is_empty() {
                pm_obj.insert("read_only".to_string(), json!(def_ro_override));
            }
            if !st_ws.is_empty() {
                pm_obj.insert("write_scope".to_string(), json!(st_ws));
            }
            if !def_stop_override.is_empty() {
                pm_obj.insert("stop_rule".to_string(), json!(def_stop_override));
            }
            if !def_gate_override.is_empty() {
                pm_obj.insert("verify_gate".to_string(), json!(def_gate_override));
            }

            proj = self.add_or_revise_step(
                &project_id,
                &json!({
                    "title": st_title,
                    "kind": st_kind,
                    "parents": parents,
                    "owner": role_final,
                    "scope": eff_deliv,
                    "notes": mandate,
                    "state": "Planned",
                    "exception": format!("ProMorph subtask #{}", idx + 1),
                    "promorph": Value::Object(pm_obj),
                }),
                stage1_lookup,
            )?;
            if let Some(last_id) = proj["nodes"]
                .as_array()
                .and_then(|a| a.last())
                .and_then(|n| n["id"].as_str())
            {
                created_ids.push(last_id.to_string());
            }
        }
        proj["promorph_created"] = json!(created_ids);
        Ok(proj)
    }

    pub fn export_promorph_roster(
        &self,
        project_id: &str,
        stage1_lookup: &dyn Fn(&str) -> Option<Value>,
    ) -> AppResult<Value> {
        let events = self.read_events(project_id)?;
        let drift = Self::check_stage1_drift(&events, stage1_lookup);
        let nodes_list = replay(&events, drift);
        let nodes_map: HashMap<String, &Value> = nodes_list
            .iter()
            .map(|n| (n["id"].as_str().unwrap_or("").to_string(), n))
            .collect();
        let a = compute_anchor(&events)?;
        let root_id = a["root"].as_str().unwrap_or("");
        let root_title = nodes_map
            .get(root_id)
            .and_then(|n| n["title"].as_str())
            .unwrap_or(project_id);
        let current_nodes: Vec<&Value> = nodes_list
            .iter()
            .filter(|n| n["current"] == n["id"])
            .collect();

        let digest_str = a["digest"].as_str().unwrap_or("");
        let head_str = events.last().unwrap()["hash"].as_str().unwrap_or("");
        let mut lines = vec![
            format!("# ProMorph Context & Project Roster · {}", root_title),
            String::new(),
            format!(
                "- Anchor: {} (`{}`)",
                a["statement"].as_str().unwrap_or(""),
                &digest_str[..digest_str.len().min(12)]
            ),
            format!(
                "- Chain head: `{}` ({} events)",
                &head_str[..head_str.len().min(16)],
                events.len()
            ),
            String::new(),
            "| Role | Context Mode | Budget | Deliverable | Status | Live PM Voice |".to_string(),
            "| --- | --- | --- | --- | --- | --- |".to_string(),
        ];
        for n in &current_nodes {
            let pm = &n["promorph_view"];
            lines.push(format!(
                "| **{}** (`{}`) | `{}` | `{}` | {} | `{}` | {} |",
                pm["role"].as_str().unwrap_or(""),
                n["kind"].as_str().unwrap_or(""),
                pm["context_mode"].as_str().unwrap_or(""),
                pm["token_budget"].as_str().unwrap_or(""),
                n["title"].as_str().unwrap_or(""),
                n["status"].as_str().unwrap_or(""),
                pm["voice"].as_str().unwrap_or("")
            ));
        }
        lines.extend([
            String::new(),
            "## Role Mandates & Context Engineering Contracts".to_string(),
            String::new(),
        ]);
        for n in &current_nodes {
            let pm = &n["promorph_view"];
            let deps_vec: Vec<String> = n["parents"]
                .as_array()
                .map(|arr| {
                    arr.iter()
                        .filter_map(|p| {
                            let pid = p.as_str()?;
                            let pn = nodes_map.get(pid)?;
                            Some(format!(
                                "{} ({})",
                                pn["promorph_view"]["role"].as_str().unwrap_or(""),
                                pn["title"].as_str().unwrap_or("")
                            ))
                        })
                        .collect()
                })
                .unwrap_or_default();
            let deps = if deps_vec.is_empty() {
                "None (Project Root)".to_string()
            } else {
                deps_vec.join(", ")
            };
            lines.push(format!(
                "### {} — {} (`{}`)",
                pm["role"].as_str().unwrap_or(""),
                n["title"].as_str().unwrap_or(""),
                n["status"].as_str().unwrap_or("")
            ));
            lines.push(format!(
                "- **Mandate:** {}",
                pm["mandate"].as_str().unwrap_or("")
            ));
            lines.push(format!(
                "- **Deliverable:** {}",
                pm["deliverable"].as_str().unwrap_or("")
            ));
            lines.push(format!(
                "- **Context policy:** `{}` · budget `{}`",
                pm["context_mode"].as_str().unwrap_or(""),
                pm["token_budget"].as_str().unwrap_or("")
            ));
            lines.push(format!(
                "- **Read-only guardrails:** {}",
                pm["read_only"].as_str().unwrap_or("")
            ));
            lines.push(format!(
                "- **Authorized write scope:** {}",
                pm["write_scope"].as_str().unwrap_or("")
            ));
            lines.push(format!(
                "- **Stop / compaction rule:** {}",
                pm["stop_rule"].as_str().unwrap_or("")
            ));
            lines.push(format!(
                "- **Verification gate:** {}",
                pm["verify_gate"].as_str().unwrap_or("")
            ));
            lines.push(format!("- **Depends on:** {}", deps));
            lines.push(format!(
                "- **Current status:** {}",
                pm["voice"].as_str().unwrap_or("")
            ));
            lines.push(String::new());
        }
        Ok(json!({"markdown": lines.join("\n")}))
    }

    pub fn export_bundle(
        &self,
        project_id: &str,
        kind: &str,
        target_id: Option<&str>,
        stage1_lookup: &dyn Fn(&str) -> Option<Value>,
    ) -> AppResult<Value> {
        let events = self.read_events(project_id)?;
        let drift = Self::check_stage1_drift(&events, stage1_lookup);
        let nodes_list = replay(&events, drift);
        let last_node_id = nodes_list
            .last()
            .and_then(|n| n["id"].as_str())
            .unwrap_or("")
            .to_string();
        let nodes_map: HashMap<String, Value> = nodes_list
            .iter()
            .map(|n| (n["id"].as_str().unwrap_or("").to_string(), n.clone()))
            .collect();

        match kind {
            "stage3" => {
                let tid = target_id
                    .filter(|s| !s.is_empty())
                    .or_else(|| events.last().and_then(|e| e["target"].as_str()))
                    .unwrap_or(&last_node_id);
                build_stage3_brief(project_id, &events, &nodes_map, &nodes_list, tid)
            }
            "structure" => {
                let anon: Vec<Value> = nodes_list
                    .iter()
                    .map(|n| {
                        json!({
                            "id": n["id"],
                            "kind": n["kind"],
                            "version": n["version"],
                            "status": n["status"],
                            "parents": n["parents"],
                            "has_repro": n.get("repro").is_some_and(Value::is_object),
                            "repro_label": n.get("repro").and_then(|r| r["label"].as_str()).unwrap_or(""),
                        })
                    })
                    .collect();
                Ok(json!({
                    "schema": "callosum-lifecycle-structure/1",
                    "project": project_id,
                    "head": events.last().unwrap()["hash"],
                    "nodes": anon,
                }))
            }
            "recovery" => {
                let tid = target_id.filter(|s| !s.is_empty()).unwrap_or(&last_node_id);
                let a = compute_anchor(&events)?;
                let n = nodes_map
                    .get(tid)
                    .ok_or_else(|| AppError::input("Choose one of the available steps."))?;
                let cps = n["checkpoints"].as_array().cloned().unwrap_or_default();
                let mut lines = vec![
                    "CALLOSUM · STAGE 2 RECOVERY PACKET".to_string(),
                    format!(
                        "Project: {} · Events: {} · Head: {}",
                        project_id,
                        events.len(),
                        events.last().unwrap()["hash"].as_str().unwrap_or("")
                    ),
                    format!(
                        "Focus: {} ({} · v{} · {})",
                        n["id"].as_str().unwrap_or(""),
                        n["title"].as_str().unwrap_or(""),
                        n["version"],
                        n["status"].as_str().unwrap_or("")
                    ),
                    String::new(),
                    format!(
                        "Anchor: {} ({})",
                        a["statement"].as_str().unwrap_or(""),
                        a["digest"].as_str().unwrap_or("")
                    ),
                ];
                if let Some(est) = a["estimate"].as_str().filter(|s| !s.is_empty()) {
                    lines.push(format!("Target: {}", est));
                }
                if let Some(bnd) = a["boundaries"].as_str().filter(|s| !s.is_empty()) {
                    lines.push(format!("Preserve: {}", bnd));
                }
                lines.push(String::new());
                if let Some(last_cp) = cps.last() {
                    lines.push("LATEST CHECKPOINT".to_string());
                    lines.push(format!(
                        "#{} by {} at {}",
                        last_cp["seq"],
                        last_cp["reviewer"].as_str().unwrap_or(""),
                        last_cp["at"].as_str().unwrap_or("")
                    ));
                    lines.push(format!(
                        "Established: {}",
                        last_cp["done"].as_str().unwrap_or("")
                    ));
                    lines.push(format!("Open: {}", last_cp["open"].as_str().unwrap_or("")));
                    lines.push(format!("Next: {}", last_cp["next"].as_str().unwrap_or("")));
                } else {
                    lines.push("NO CHECKPOINT RECORDED YET".to_string());
                }
                Ok(json!({"text": lines.join("\n") + "\n"}))
            }
            _ => Ok(json!({
                "schema": "callosum-lifecycle-log/1",
                "project": project_id,
                "chain": verify_chain(&events)?,
                "events": events,
            })),
        }
    }

    pub fn restore_evidence_to_disk(
        &self,
        project_id: &str,
        target_id: &str,
        dest_dir: &Path,
    ) -> AppResult<Value> {
        let events = self.read_events(project_id)?;
        let nodes_list = replay(&events, false);
        let n = nodes_list
            .into_iter()
            .find(|nd| nd["id"].as_str() == Some(target_id))
            .ok_or_else(|| AppError::input("Step not found."))?;
        let r = n
            .get("repro")
            .filter(|x| x.is_object() && !x["copy"].is_null())
            .ok_or_else(|| AppError::input("No retained evidence archive on this step."))?;
        require!(
            !dest_dir.exists(),
            "Destination already exists; choose a brand-new folder: {}",
            dest_dir.display()
        );
        let src = self.evidence_dir(
            project_id,
            r["copy"]["run"].as_str().unwrap_or(""),
        )?;
        let rows = r["plan"]["rows"].as_array().unwrap();
        let manifest = copy_evidence_set(rows, dest_dir, Some(&src), None)?;
        Ok(json!({
            "dest": dest_dir.to_string_lossy(),
            "files": manifest.len(),
            "inventory": canonical_sha256(&json!(manifest))?,
        }))
    }
}
