use std::collections::{BTreeSet, HashMap, HashSet};

use serde_json::{json, Value};

use crate::require;
use crate::util::{
    canonical_sha256, casefold, now_iso, AppError, AppResult,
};
use super::*;

pub fn make_event(
    history: &[Value],
    mut body: Value,
    project: &str,
    stamp: Option<&str>,
) -> AppResult<Value> {
    let seq = history.len() + 1;
    let prev = history
        .last()
        .and_then(|e| e["hash"].as_str())
        .unwrap_or("")
        .to_string();
    let at = stamp.map(ToOwned::to_owned).unwrap_or_else(now_iso);
    let obj = body
        .as_object_mut()
        .ok_or_else(|| AppError::internal("Event body must be JSON object."))?;
    obj.insert("project".to_string(), json!(project));
    obj.insert("seq".to_string(), json!(seq));
    obj.insert("at".to_string(), json!(at));
    obj.insert("previous".to_string(), json!(prev));
    obj.insert("schema".to_string(), json!(1));
    let hash = canonical_sha256(&Value::Object(obj.clone()))?;
    obj.insert("hash".to_string(), json!(hash));
    Ok(body)
}

pub fn verify_chain(events: &[Value]) -> AppResult<Value> {
    let mut prev = String::new();
    for (idx, ev) in events.iter().enumerate() {
        let seq = idx + 1;
        require!(
            ev["seq"].as_u64() == Some(seq as u64),
            "Sequence gap at event {}.",
            seq
        );
        require!(
            ev["previous"].as_str() == Some(prev.as_str()),
            "Hash-chain break at event {}.",
            seq
        );
        let mut copy = ev.as_object().cloned().unwrap_or_default();
        let recorded = copy
            .remove("hash")
            .and_then(|v| v.as_str().map(ToOwned::to_owned))
            .unwrap_or_default();
        let expected = canonical_sha256(&Value::Object(copy))?;
        require!(
            recorded == expected,
            "Tampered event hash at event {}.",
            seq
        );
        prev = expected;
    }
    Ok(json!({
        "valid": true,
        "events": events.len(),
        "head": prev,
    }))
}

pub fn replay(events: &[Value], drift: bool) -> Vec<Value> {
    let mut order: Vec<String> = Vec::new();
    let mut versions: HashMap<String, Value> = HashMap::new();
    let mut live: HashMap<String, String> = HashMap::new();

    for ev in events {
        let op = ev["op"].as_str().unwrap_or("");
        match op {
            "record" => {
                let id = ev["id"].as_str().unwrap_or("").to_string();
                let fam = ev["family"].as_str().unwrap_or(&id).to_string();
                let mut v = ev.clone();
                let disputed = v
                    .get("disputedInputs")
                    .and_then(Value::as_array)
                    .is_some_and(|a| !a.is_empty());
                let seq = v["seq"].as_u64().unwrap_or(0);
                let obj = v.as_object_mut().unwrap();
                obj.insert("checks".to_string(), json!([]));
                obj.insert("checkpoints".to_string(), json!([]));
                obj.insert("boundary".to_string(), json!(if disputed { seq } else { 0 }));
                obj.insert("issue".to_string(), json!(false));
                obj.insert("checked".to_string(), json!(false));
                obj.insert("verifiedAt".to_string(), json!(0));
                order.push(id.clone());
                versions.insert(id.clone(), v);
                live.insert(fam, id);
            }
            "reproduction" => {
                let target = ev["target"].as_str().unwrap_or("");
                let phase = ev["phase"].as_str().unwrap_or("");
                let has_children = versions.values().any(|ch| {
                    ch["parents"]
                        .as_array()
                        .is_some_and(|pa| pa.iter().any(|p| p.as_str() == Some(target)))
                });
                if let Some(node) = versions.get_mut(target) {
                    if phase == "plan" && has_children {
                        node["boundary"] = ev["seq"].clone();
                    }
                    reduce_repro(node, ev);
                }
            }
            "hold" => {
                let target = ev["target"].as_str().unwrap_or("");
                if let Some(node) = versions.get_mut(target) {
                    node["hold"] = ev.clone();
                }
            }
            "release" => {
                let target = ev["target"].as_str().unwrap_or("");
                if let Some(node) = versions.get_mut(target) {
                    node["released"] = ev.clone();
                }
            }
            "checkpoint" => {
                let target = ev["target"].as_str().unwrap_or("");
                if let Some(node) = versions.get_mut(target) {
                    node["checkpoints"].as_array_mut().unwrap().push(ev.clone());
                }
            }
            "check" => {
                let target = ev["target"].as_str().unwrap_or("");
                if let Some(node) = versions.get_mut(target) {
                    node["checks"].as_array_mut().unwrap().push(ev.clone());
                    match ev["outcome"].as_str().unwrap_or("") {
                        "issue" => {
                            node["issue"] = json!(true);
                            node["boundary"] = ev["seq"].clone();
                            node["checked"] = json!(false);
                        }
                        "verified" => {
                            node["issue"] = json!(false);
                            node["verifiedAt"] = ev["seq"].clone();
                            node["checked"] = json!(true);
                        }
                        _ => {}
                    }
                }
            }
            _ => {}
        }
    }

    for key in &order {
        let parents_ids: Vec<String> = versions[key]["parents"]
            .as_array()
            .map(|a| a.iter().filter_map(|x| x.as_str().map(ToOwned::to_owned)).collect())
            .unwrap_or_default();
        let mut open_ev: Vec<String> = Vec::new();
        let mut old_inputs: Vec<String> = Vec::new();
        let mut blocked: Vec<String> = Vec::new();
        let mut max_parent_bound = 0u64;

        for pid in &parents_ids {
            if let Some(p) = versions.get(pid) {
                if let Some(arr) = p["openEvidence"].as_array() {
                    for item in arr {
                        if let Some(s) = item.as_str() {
                            if !open_ev.contains(&s.to_string()) {
                                open_ev.push(s.to_string());
                            }
                        }
                    }
                }
                if p["id"] != p["current"] {
                    old_inputs.push(pid.clone());
                }
                let pst = p["status"].as_str().unwrap_or("");
                if TRACED.contains(&pst) || pst == "Replaced" {
                    blocked.push(pid.clone());
                }
                max_parent_bound = max_parent_bound.max(p["boundary"].as_u64().unwrap_or(0));
            }
        }

        let v = versions.get_mut(key).unwrap();
        let fam = v["family"].as_str().unwrap_or(key).to_string();
        let cur_id = live[&fam].clone();
        v["current"] = json!(cur_id);
        let has_open_repro = v.get("repro").is_some_and(|r| {
            !r.is_null()
                && (r["review"].is_null()
                    || !r["failure"].as_str().unwrap_or("").is_empty())
        });
        if has_open_repro && !open_ev.contains(key) {
            open_ev.push(key.clone());
        }
        let bound = v["boundary"].as_u64().unwrap_or(0).max(max_parent_bound);
        v["openEvidence"] = json!(open_ev);
        v["oldInputs"] = json!(old_inputs);
        v["blocked"] = json!(blocked);
        v["boundary"] = json!(bound);

        let repro_fail = v
            .get("repro")
            .and_then(|r| r["failure"].as_str())
            .is_some_and(|s| !s.is_empty());
        let seq = v["seq"].as_u64().unwrap_or(0);
        let ver_at = v["verifiedAt"].as_u64().unwrap_or(0);

        let status: String = (if cur_id != *key {
            "Replaced"
        } else if v["issue"].as_bool().unwrap_or(false) || repro_fail {
            "Issue"
        } else if v.get("stage1").is_some_and(|s| !s.is_null()) && drift {
            "New decision"
        } else if !blocked.is_empty() || bound >= seq.max(ver_at) {
            "Review"
        } else if v.get("dispatch").is_some_and(|d| !d.is_null()) {
            if v.get("released").is_some_and(|r| !r.is_null()) {
                "Released"
            } else if v.get("hold").is_some_and(|h| !h.is_null()) {
                "Stop requested"
            } else {
                "Reserved"
            }
        } else if v["checked"].as_bool().unwrap_or(false) {
            if !open_ev.is_empty() {
                "Review"
            } else {
                "Checked"
            }
        } else if v.get("replyTo").and_then(Value::as_str).is_some_and(|s| !s.is_empty()) {
            "Pending"
        } else {
            v["state"].as_str().unwrap_or("Recorded")
        })
        .to_string();
        v["status"] = json!(status);

        let kind = v["kind"].as_str().unwrap_or("Task");
        let (def_role, def_mandate) = promorph_role(kind);
        let (def_ctx, def_bud, def_ro, def_ws, def_stop, def_gate) = promorph_ctx_defaults(kind);
        let pm = v.get("promorph");
        let role = pm
            .and_then(|p| p["role"].as_str())
            .filter(|s| !s.is_empty())
            .unwrap_or(def_role)
            .to_string();
        let mandate = pm
            .and_then(|p| p["mandate"].as_str())
            .filter(|s| !s.is_empty())
            .unwrap_or(def_mandate)
            .to_string();
        let deliverable = pm
            .and_then(|p| p["deliverable"].as_str())
            .filter(|s| !s.is_empty())
            .or_else(|| v["scope"].as_str().filter(|s| !s.is_empty()))
            .or_else(|| v["title"].as_str())
            .unwrap_or("")
            .to_string();
        let ctx_mode = pm
            .and_then(|p| p["context_mode"].as_str())
            .filter(|s| CONTEXT_MODES.contains(s))
            .unwrap_or(def_ctx)
            .to_string();
        let token_budget = pm
            .and_then(|p| p["token_budget"].as_str())
            .filter(|s| !s.is_empty())
            .unwrap_or(def_bud)
            .to_string();
        let read_only = pm
            .and_then(|p| p["read_only"].as_str())
            .filter(|s| !s.is_empty())
            .unwrap_or(def_ro)
            .to_string();
        let dispatch_loc = if v.get("dispatch").is_some_and(|d| !d.is_null()) {
            v["location"].as_str().filter(|s| !s.is_empty())
        } else {
            None
        };
        let write_scope = pm
            .and_then(|p| p["write_scope"].as_str())
            .filter(|s| !s.is_empty())
            .or(dispatch_loc)
            .unwrap_or(def_ws)
            .to_string();
        let stop_rule = pm
            .and_then(|p| p["stop_rule"].as_str())
            .filter(|s| !s.is_empty())
            .unwrap_or(def_stop)
            .to_string();
        let verify_gate = pm
            .and_then(|p| p["verify_gate"].as_str())
            .filter(|s| !s.is_empty())
            .unwrap_or(def_gate)
            .to_string();

        let voice = if status == "Issue" {
            "Blocked by an active issue or evidence hold — downstream owners must pause.".to_string()
        } else if status == "New decision" {
            "Paused: upstream Stage 1 scope changed; waiting for Lead reconciliation.".to_string()
        } else if !blocked.is_empty() {
            format!(
                "Waiting on {} upstream owner(s) to clear review or hold.",
                blocked.len()
            )
        } else if !open_ev.is_empty() {
            "Cannot sign off yet — retained evidence reconstruction is still open.".to_string()
        } else if status == "Checked" {
            "Deliverable verified and signed off for downstream handoff.".to_string()
        } else if status == "Replaced" {
            "Superseded by a newer revision; kept for audit history.".to_string()
        } else if status == "Reserved" {
            "Assigned out; waiting for return and explicit release.".to_string()
        } else {
            "In progress — preparing deliverable for independent check.".to_string()
        };

        v["promorph_view"] = json!({
            "role": role,
            "mandate": mandate,
            "deliverable": deliverable,
            "voice": voice,
            "context_mode": ctx_mode,
            "token_budget": token_budget,
            "read_only": read_only,
            "write_scope": write_scope,
            "stop_rule": stop_rule,
            "verify_gate": verify_gate,
        });
    }

    order
        .into_iter()
        .filter_map(|k| versions.remove(&k))
        .collect()
}

pub(super) fn reduce_repro(node: &mut Value, ev: &Value) {
    let phase = ev["phase"].as_str().unwrap_or("");
    if phase == "plan" {
        if node.get("repro").is_some_and(|r| !r.is_null())
            || node["checked"].as_bool().unwrap_or(false)
        {
            node["boundary"] = ev["seq"].clone();
            node["checked"] = json!(false);
        }
        node["repro"] = json!({
            "plan": ev,
            "copy": Value::Null,
            "test": Value::Null,
            "review": Value::Null,
            "failure": "",
        });
    }
    if node.get("repro").is_none_or(Value::is_null) {
        return;
    }
    match phase {
        "capture" => node["repro"]["copy"] = ev.clone(),
        "test" => node["repro"]["test"] = ev.clone(),
        "review" => node["repro"]["review"] = ev.clone(),
        "loss" => {
            node["repro"]["failure"] = ev["reason"].clone();
            node["boundary"] = ev["seq"].clone();
            node["checked"] = json!(false);
        }
        _ => {}
    }
    node["repro"]["latest"] = ev.clone();
    let label = if !node["repro"]["failure"].as_str().unwrap_or("").is_empty() {
        "Evidence hold"
    } else if !node["repro"]["review"].is_null() {
        "Reconstructed"
    } else if !node["repro"]["test"].is_null() {
        "Controls passed"
    } else if !node["repro"]["copy"].is_null() {
        "Files retained"
    } else {
        "Plan saved"
    };
    node["repro"]["label"] = json!(label);
}

pub fn compute_anchor(events: &[Value]) -> AppResult<Value> {
    let root = events
        .iter()
        .rev()
        .find(|e| e["op"].as_str() == Some("record") && e["kind"].as_str() == Some("Question"))
        .ok_or_else(|| AppError::input("Lifecycle project has no Question root."))?;
    let anchors: Vec<&Value> = events
        .iter()
        .filter(|e| e["op"].as_str() == Some("anchor"))
        .collect();
    let last = anchors.last().copied();
    let s1_q = &root["stage1"]["question"];

    let statement = last
        .and_then(|l| l["statement"].as_str())
        .filter(|s| !s.is_empty())
        .or_else(|| root["notes"].as_str().filter(|s| !s.is_empty()))
        .or_else(|| root["title"].as_str())
        .unwrap_or("");
    let boundaries = last
        .and_then(|l| l["boundaries"].as_str())
        .unwrap_or("");
    let success = last
        .and_then(|l| l["success"].as_str())
        .filter(|s| !s.is_empty())
        .or_else(|| s1_q["done"].as_str())
        .unwrap_or("");
    let author = last
        .and_then(|l| l["reviewer"].as_str())
        .filter(|s| !s.is_empty())
        .or_else(|| root["owner"].as_str())
        .unwrap_or("");
    let approval = last.and_then(|l| l["hash"].as_str()).unwrap_or("");
    let review = last.is_some_and(|l| l["target"] != root["id"]);

    let mut item = json!({
        "root": root["id"],
        "rootHash": root["hash"],
        "version": anchors.len(),
        "statement": statement,
        "boundaries": boundaries,
        "success": success,
        "question": root["notes"].as_str().unwrap_or(""),
        "estimate": root["scope"].as_str().unwrap_or(""),
        "stakes": s1_q["stakes"].as_str().unwrap_or(""),
        "review": review,
        "author": author,
        "approval": approval,
    });
    let digest = canonical_sha256(&item)?;
    item["digest"] = json!(digest);
    Ok(item)
}

pub(super) fn trace_upstream(nodes: &[Value], target_id: &str) -> Vec<String> {
    let mut seen: HashSet<String> = HashSet::new();
    seen.insert(target_id.to_string());
    for n in nodes.iter().rev() {
        let nid = n["id"].as_str().unwrap_or("");
        if seen.contains(nid) {
            if let Some(arr) = n["parents"].as_array() {
                for p in arr {
                    if let Some(ps) = p.as_str() {
                        seen.insert(ps.to_string());
                    }
                }
            }
        }
    }
    nodes
        .iter()
        .filter_map(|n| {
            let k = n["id"].as_str()?;
            seen.contains(k).then(|| k.to_string())
        })
        .collect()
}

pub(super) fn similar_step(a: &Value, b: &Value) -> bool {
    if a["kind"] != b["kind"] {
        return false;
    }
    let pa: BTreeSet<&str> = a["parents"]
        .as_array()
        .map(|arr| arr.iter().filter_map(Value::as_str).collect())
        .unwrap_or_default();
    let pb: BTreeSet<&str> = b["parents"]
        .as_array()
        .map(|arr| arr.iter().filter_map(Value::as_str).collect())
        .unwrap_or_default();
    if pa != pb {
        return false;
    }
    let terms = |s: &str| -> HashSet<String> {
        casefold(s)
            .split(|c: char| !c.is_alphanumeric())
            .filter(|w| !w.is_empty())
            .map(ToOwned::to_owned)
            .collect()
    };
    let left = terms(a["title"].as_str().unwrap_or(""));
    let right = terms(b["title"].as_str().unwrap_or(""));
    let sa = a["scope"].as_str().unwrap_or("");
    let sb = b["scope"].as_str().unwrap_or("");
    left == right
        || (!sa.is_empty() && casefold(sa) == casefold(sb))
        || (!left.is_empty()
            && (left.intersection(&right).count() as f64)
                / (left.union(&right).count() as f64)
                >= 0.75)
}

pub(super) fn build_handoff_prompt(
    events: &[Value],
    nodes_map: &HashMap<String, Value>,
    nodes_list: &[Value],
    target_id: &str,
    data: &Value,
) -> AppResult<String> {
    let a = compute_anchor(events)?;
    require!(
        !a["review"].as_bool().unwrap_or(false),
        "Reconcile the project anchor against the revised question before issuing a handoff."
    );
    let n = nodes_map
        .get(target_id)
        .ok_or_else(|| AppError::input("Choose one of the available steps."))?;
    let included = trace_upstream(nodes_list, target_id);
    let recipient = req_field(data, "recipient", true, 120)?;
    let question = req_field(data, "question", true, 4000)?;
    let targets = req_field(data, "targets", false, 2000)?;
    let acceptance = req_field(data, "acceptance", true, 2000)?;
    let protect = req_field(data, "protect", false, 2000)?;

    let mut lines = vec![
        format!(
            "SELF-CONTAINED RESEARCH HANDOFF · {}",
            n["title"].as_str().unwrap_or("")
        ),
        format!(
            "Recipient: {} · Source step: {} (v{}, {})",
            recipient,
            n["id"].as_str().unwrap_or(""),
            n["version"],
            n["status"].as_str().unwrap_or("")
        ),
        format!(
            "History head SHA-256: {}",
            events.last().unwrap()["hash"].as_str().unwrap_or("")
        ),
        format!(
            "Project anchor SHA-256: {}",
            a["digest"].as_str().unwrap_or("")
        ),
        String::new(),
        "PROJECT ANCHOR".to_string(),
        a["statement"].as_str().unwrap_or("").to_string(),
    ];
    if let Some(est) = a["estimate"].as_str().filter(|s| !s.is_empty()) {
        lines.push(format!("Target / estimand: {}", est));
    }
    if let Some(bnd) = a["boundaries"].as_str().filter(|s| !s.is_empty()) {
        lines.push(format!("Preserve: {}", bnd));
    }
    if let Some(suc) = a["success"].as_str().filter(|s| !s.is_empty()) {
        lines.push(format!("Completion test: {}", suc));
    }
    lines.extend([
        String::new(),
        "ASSIGNED QUESTION (SINGLE TASK ONLY)".to_string(),
        question,
        String::new(),
        format!(
            "Proposed file targets: {}",
            if targets.is_empty() {
                "Text only (no file edits)"
            } else {
                &targets
            }
        ),
        format!(
            "Protected context / do not modify: {}",
            if protect.is_empty() {
                "Keep all original inputs read-only"
            } else {
                &protect
            }
        ),
        format!("Acceptance test: {}", acceptance),
        String::new(),
        "OBLIGATIONS (FOLLOW-RULES & REPRODUCIBLE-RESEARCH)".to_string(),
        "- Work strictly within this assigned scope; stop at the acceptance test or first blocking conflict.".to_string(),
        "- State exact inputs, versions, units, normalization, positive control, and negative control.".to_string(),
        "- Separate what was verified from witnesses, replayed, regenerated, independently implemented, or mathematically proved.".to_string(),
        String::new(),
        "BRANCH ANCESTRY (step <- inputs)".to_string(),
    ]);
    for k in included {
        let nd = &nodes_map[&k];
        let ps: Vec<&str> = nd["parents"]
            .as_array()
            .map(|a| a.iter().filter_map(Value::as_str).collect())
            .unwrap_or_default();
        lines.push(format!(
            "  {} ({}: {} [{}]) <- {}",
            k,
            nd["kind"].as_str().unwrap_or(""),
            nd["title"].as_str().unwrap_or(""),
            nd["status"].as_str().unwrap_or(""),
            if ps.is_empty() {
                "root".to_string()
            } else {
                ps.join(", ")
            }
        ));
    }
    Ok(lines.join("\n") + "\n")
}

pub(super) fn build_stage3_brief(
    project_id: &str,
    events: &[Value],
    nodes_map: &HashMap<String, Value>,
    nodes_list: &[Value],
    target_id: &str,
) -> AppResult<Value> {
    let a = compute_anchor(events)?;
    let n = nodes_map
        .get(target_id)
        .ok_or_else(|| AppError::input("Choose one of the available steps."))?;
    let trail_ids = trace_upstream(nodes_list, target_id);
    let r = n.get("repro").unwrap_or(&Value::Null);
    let rv = r.get("review").unwrap_or(&Value::Null);
    let default_scopes = json!({
        "replay": "not tested",
        "regenerate": "not tested",
        "witness": "not tested",
        "implementation": "not tested",
        "validity": "not tested",
        "replication": "not tested",
    });
    let scopes = rv
        .get("scopes")
        .filter(|v| v.is_object())
        .cloned()
        .unwrap_or(default_scopes);
    let label = r
        .get("label")
        .and_then(Value::as_str)
        .unwrap_or("No evidence plan");
    let branch: Vec<Value> = trail_ids
        .iter()
        .map(|k| {
            let b = &nodes_map[k];
            json!({
                "id": k,
                "title": b["title"],
                "kind": b["kind"],
                "version": b["version"],
                "status": b["status"],
                "hash": b["hash"],
                "parents": b["parents"],
            })
        })
        .collect();

    let payload = json!({
        "schema": "callosum-stage3-brief/1",
        "project": project_id,
        "exported": now_iso(),
        "history_head": events.last().unwrap()["hash"],
        "history_events": events.len(),
        "anchor": a,
        "selected_step": {
            "id": n["id"],
            "title": n["title"],
            "kind": n["kind"],
            "version": n["version"],
            "status": n["status"],
            "hash": n["hash"],
            "owner": n["owner"].as_str().unwrap_or(""),
            "scope": n["scope"].as_str().unwrap_or(""),
            "open_evidence": n["openEvidence"],
            "blocked_inputs": n["blocked"],
        },
        "reproducibility": {
            "label": label,
            "plan_hash": r.get("plan").and_then(|p| p["hash"].as_str()).unwrap_or(""),
            "inventory_hash": r.get("copy").and_then(|c| c["inventory"].as_str()).unwrap_or(""),
            "controls": r.get("test").and_then(|t| t.get("controls")).cloned().unwrap_or_else(|| json!([])),
            "scopes": scopes,
            "limits": rv.get("limits").and_then(Value::as_str).unwrap_or(""),
            "hold": r.get("failure").and_then(Value::as_str).unwrap_or(""),
        },
        "branch": branch,
    });

    let mut md = vec![
        format!(
            "# Stage 3 Brief · {}",
            n["title"].as_str().unwrap_or("")
        ),
        String::new(),
        format!(
            "- Project: `{}` · History head: `{}` ({} events)",
            project_id,
            events.last().unwrap()["hash"].as_str().unwrap_or(""),
            events.len()
        ),
        format!(
            "- Step: `{}` (v{}, **{}**) · Hash: `{}`",
            n["id"].as_str().unwrap_or(""),
            n["version"],
            n["status"].as_str().unwrap_or(""),
            n["hash"].as_str().unwrap_or("")
        ),
        format!(
            "- Anchor: {} (`{}`)",
            a["statement"].as_str().unwrap_or(""),
            a["digest"].as_str().unwrap_or("")
        ),
    ];
    if let Some(est) = a["estimate"].as_str().filter(|s| !s.is_empty()) {
        md.push(format!("- Target / estimand: {}", est));
    }
    md.push(format!("- Reproducibility status: **{}**", label));
    if let Some(fail) = r.get("failure").and_then(Value::as_str).filter(|s| !s.is_empty()) {
        md.push(format!("- **EVIDENCE HOLD:** {}", fail));
    }
    md.push(String::new());
    md.push("## 6-Scope Epistemic Ledger".to_string());
    for &s in SCOPES {
        md.push(format!(
            "- {}: `{}`",
            s,
            payload["reproducibility"]["scopes"][s]
                .as_str()
                .unwrap_or("not tested")
        ));
    }
    if let Some(lim) = rv.get("limits").and_then(Value::as_str).filter(|s| !s.is_empty()) {
        md.push(String::new());
        md.push(format!("**Declared limits:** {}", lim));
    }
    md.push(String::new());
    md.push("## Evidence Trail".to_string());
    for b in payload["branch"].as_array().unwrap() {
        let h = b["hash"].as_str().unwrap_or("");
        md.push(format!(
            "- `{}` v{} ({}, {}) — {} (`{}`)",
            b["id"].as_str().unwrap_or(""),
            b["version"],
            b["kind"].as_str().unwrap_or(""),
            b["status"].as_str().unwrap_or(""),
            b["title"].as_str().unwrap_or(""),
            &h[..h.len().min(12)]
        ));
    }
    md.push(String::new());
    md.push("_Review of the original primary evidence remains required before manuscript submission._".to_string());

    Ok(json!({
        "json": payload,
        "markdown": md.join("\n") + "\n",
    }))
}

