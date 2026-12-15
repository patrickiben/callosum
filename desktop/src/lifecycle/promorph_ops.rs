use std::collections::{HashMap, HashSet};
use std::path::Path;
use std::sync::OnceLock;

use regex::Regex;
use serde_json::{json, Value};

use crate::require;
use crate::util::{
    canonical_sha256, casefold, clean_str, py_round, sha256_bytes, AppError, AppResult,
};
use super::*;

pub fn context_mode_label(mode: &str) -> &'static str {
    match mode {
        "isolated" => "Isolated clean-room",
        "minimal_anchor" => "Anchored minimal",
        "witness_only" => "Witness-only (raw)",
        "full_branch" => "Synthesized branch",
        _ => "Anchored minimal",
    }
}

pub fn parse_token_budget(raw: &str) -> usize {
    static RE_K: OnceLock<Regex> = OnceLock::new();
    static RE_N: OnceLock<Regex> = OnceLock::new();
    let s = raw.trim().to_ascii_lowercase();
    if s.is_empty() {
        return 24_000;
    }
    let rek = RE_K.get_or_init(|| Regex::new(r"^([0-9]+(?:\.[0-9]+)?)\s*k$").unwrap());
    if let Some(cap) = rek.captures(&s) {
        if let Ok(v) = cap[1].parse::<f64>() {
            let rounded = py_round(v * 1000.0, 0) as isize;
            return rounded.max(1) as usize;
        }
    }
    let ren = RE_N.get_or_init(|| Regex::new(r"^([0-9]+)$").unwrap());
    if let Some(cap) = ren.captures(&s) {
        if let Ok(v) = cap[1].parse::<usize>() {
            return v.max(1);
        }
    }
    24_000
}

fn extract_write_paths(write_scope: &str) -> Vec<String> {
    static EXT_RE: OnceLock<Regex> = OnceLock::new();
    let raw = write_scope.trim();
    let lower = raw.to_ascii_lowercase();
    if raw.is_empty()
        || lower.starts_with("read-only")
        || lower.starts_with("text-only")
        || lower.starts_with("text only")
        || lower.starts_with("none")
    {
        return Vec::new();
    }
    let ext_re = EXT_RE.get_or_init(|| Regex::new(r"\.[A-Za-z0-9]{1,10}$").unwrap());
    let mut out: Vec<String> = Vec::new();
    for part in raw.split(|c| matches!(c, ',' | ';' | '\n')) {
        let mut tok = part.trim().trim_matches(|c| matches!(c, '`' | '"' | '\''));
        if tok.is_empty() || tok.contains(' ') {
            continue;
        }
        while let Some(rest) = tok.strip_prefix("./") {
            tok = rest;
        }
        tok = tok.trim_end_matches('/');
        if tok.is_empty() {
            continue;
        }
        if tok.contains('/') || ext_re.is_match(tok) {
            let key = casefold(tok);
            if !out.contains(&key) {
                out.push(key);
            }
        }
    }
    out
}

fn paths_overlap(pa: &str, pb: &str) -> bool {
    pa == pb
        || (pa.starts_with(pb) && pa.as_bytes().get(pb.len()) == Some(&b'/'))
        || (pb.starts_with(pa) && pb.as_bytes().get(pa.len()) == Some(&b'/'))
}

fn md_cell(text: &str) -> String {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .replace('|', r"\|")
}

pub fn compile_role_context_brief(
    project_id: &str,
    events: &[Value],
    nodes_list: &[Value],
    nodes_map: &HashMap<String, Value>,
    target_id: &str,
    drift: bool,
) -> AppResult<Value> {
    let a = compute_anchor(events)?;
    let n = nodes_map
        .get(target_id)
        .ok_or_else(|| AppError::input("Choose one of the available options."))?;
    let pm = &n["promorph_view"];
    let mode_raw = pm["context_mode"].as_str().unwrap_or("");
    let mode = if CONTEXT_MODES.contains(&mode_raw) {
        mode_raw
    } else {
        "minimal_anchor"
    };
    let up_all: Vec<String> = trace_upstream(nodes_list, target_id)
        .into_iter()
        .filter(|k| k != target_id)
        .collect();
    let included_ids: Vec<String> = if matches!(mode, "isolated" | "witness_only") {
        let allowed: HashSet<&str> = n["parents"]
            .as_array()
            .map(|arr| {
                arr.iter()
                    .filter_map(Value::as_str)
                    .filter(|p| nodes_map.contains_key(*p))
                    .collect()
            })
            .unwrap_or_default();
        nodes_list
            .iter()
            .filter_map(|nd| nd["id"].as_str())
            .filter(|id| allowed.contains(id))
            .map(ToOwned::to_owned)
            .collect()
    } else if mode == "minimal_anchor" {
        let mut allowed: HashSet<&str> = HashSet::new();
        if let Some(root_id) = a["root"].as_str() {
            if !root_id.is_empty() && root_id != target_id && nodes_map.contains_key(root_id) {
                allowed.insert(root_id);
            }
        }
        if let Some(arr) = n["parents"].as_array() {
            for p in arr.iter().filter_map(Value::as_str) {
                if !p.is_empty() && p != target_id && nodes_map.contains_key(p) {
                    allowed.insert(p);
                }
            }
        }
        nodes_list
            .iter()
            .filter_map(|nd| nd["id"].as_str())
            .filter(|id| allowed.contains(id))
            .map(ToOwned::to_owned)
            .collect()
    } else {
        up_all
    };

    let budget_str = pm["token_budget"]
        .as_str()
        .filter(|s| !s.is_empty())
        .unwrap_or("24k");
    let budget_tokens = parse_token_budget(budget_str);
    let head_hash = events
        .last()
        .and_then(|e| e["hash"].as_str())
        .unwrap_or("");
    let anc_digest = a["digest"].as_str().unwrap_or("");
    let role_lbl = pm["role"]
        .as_str()
        .filter(|s| !s.is_empty())
        .or_else(|| n["kind"].as_str())
        .unwrap_or("Task");
    let mandate_lbl = pm["mandate"]
        .as_str()
        .filter(|s| !s.is_empty())
        .or_else(|| n["notes"].as_str())
        .unwrap_or("");
    let deliv_lbl = pm["deliverable"]
        .as_str()
        .filter(|s| !s.is_empty())
        .or_else(|| n["scope"].as_str().filter(|s| !s.is_empty()))
        .or_else(|| n["title"].as_str())
        .unwrap_or("");
    let ro_lbl = pm["read_only"]
        .as_str()
        .filter(|s| !s.is_empty())
        .unwrap_or("Treat all upstream originals as immutable.");
    let ws_lbl = pm["write_scope"]
        .as_str()
        .filter(|s| !s.is_empty())
        .unwrap_or("Text-only analysis / no file edits.");
    let stop_lbl = pm["stop_rule"]
        .as_str()
        .filter(|s| !s.is_empty())
        .unwrap_or("Stop on first invariant violation or 2nd debug cycle and save a Checkpoint.");
    let gate_lbl = pm["verify_gate"]
        .as_str()
        .filter(|s| !s.is_empty())
        .unwrap_or("Positive + negative control check.");
    let anc_review = a["review"].as_bool().unwrap_or(false);

    let mut lines = vec![
        format!(
            "# ROLE CONTEXT BRIEF · {} — {}",
            role_lbl,
            n["title"].as_str().unwrap_or("")
        ),
        String::new(),
        "## 1. Pinned Identity & Hash Chain".to_string(),
        format!(
            "- Project: `{}` · Chain head: `{}` ({} events)",
            project_id,
            &head_hash[..head_hash.len().min(16)],
            events.len()
        ),
        format!(
            "- Target step: `{}` (v{}, {}, status: `{}`)",
            n["id"].as_str().unwrap_or(""),
            n["version"],
            n["kind"].as_str().unwrap_or(""),
            n["status"].as_str().unwrap_or("")
        ),
        format!(
            "- Project anchor (rev {}, `{}`): {}",
            a["version"],
            &anc_digest[..anc_digest.len().min(12)],
            a["statement"].as_str().unwrap_or("")
        ),
    ];
    if let Some(est) = a["estimate"].as_str().filter(|s| !s.is_empty()) {
        lines.push(format!("- Target estimand / deliverable: {}", est));
    }
    if let Some(bnd) = a["boundaries"].as_str().filter(|s| !s.is_empty()) {
        lines.push(format!("- Anchor invariants to preserve: {}", bnd));
    }
    if let Some(suc) = a["success"].as_str().filter(|s| !s.is_empty()) {
        lines.push(format!("- Project completion test: {}", suc));
    }
    if drift || anc_review {
        lines.push("- **[ANCHOR / STAGE 1 DRIFT]:** Reconcile upstream question/anchor drift before final sign-off.".to_string());
    }
    lines.extend([
        String::new(),
        "## 2. Role Mandate & Output Contract".to_string(),
        format!("- **Role:** {}", role_lbl),
        format!("- **Mandate:** {}", mandate_lbl),
        format!("- **Deliverable:** {}", deliv_lbl),
        format!(
            "- **Context policy:** `{}` ({}) · Target budget: `{}` ({} tokens)",
            mode,
            context_mode_label(mode),
            budget_str,
            budget_tokens
        ),
        String::new(),
        "## 3. Context Engineering Boundaries".to_string(),
        format!("- **Read-only guardrails:** {}", ro_lbl),
        format!("- **Authorized write scope:** {}", ws_lbl),
        format!("- **Stop / compaction trigger:** {}", stop_lbl),
        format!("- **Decisive verification gate:** {}", gate_lbl),
        String::new(),
        format!(
            "## 4. Curated Upstream Context ({} step{} allowed by `{}`)",
            included_ids.len(),
            if included_ids.len() == 1 { "" } else { "s" },
            mode
        ),
    ]);

    if included_ids.is_empty() {
        lines.push("- Root step (no upstream dependencies).".to_string());
    } else {
        for pid in &included_ids {
            let pn = &nodes_map[pid];
            let ppm = &pn["promorph_view"];
            let owner_lbl = ppm["role"]
                .as_str()
                .filter(|s| !s.is_empty())
                .or_else(|| pn["owner"].as_str().filter(|s| !s.is_empty()))
                .unwrap_or("—");
            lines.push(format!(
                "- **{}** (`{}` · {} v{} · `{}` · owner: {})",
                pn["title"].as_str().unwrap_or(""),
                pn["id"].as_str().unwrap_or(""),
                pn["kind"].as_str().unwrap_or(""),
                pn["version"],
                pn["status"].as_str().unwrap_or(""),
                owner_lbl
            ));
            let pn_cur = pn["current"].as_str().unwrap_or("");
            let pn_id = pn["id"].as_str().unwrap_or("");
            let pn_status = pn["status"].as_str().unwrap_or("");
            let pn_open_ev = pn["openEvidence"]
                .as_array()
                .is_some_and(|arr| !arr.is_empty());
            if pn_cur != pn_id {
                let ver_txt = nodes_map
                    .get(pn_cur)
                    .and_then(|cn| cn["version"].as_u64())
                    .map(|v| v.to_string())
                    .unwrap_or_else(|| "?".to_string());
                lines.push(format!(
                    "  - **[STALE INPUT]:** Superseded by `{}` (v{}) — revise step inputs before sign-off.",
                    pn_cur, ver_txt
                ));
            } else if TRACED.contains(&pn_status) || pn_open_ev {
                lines.push(format!(
                    "  - **[UNVERIFIED UPSTREAM]:** Step is `{}` or has open evidence — do not treat as settled.",
                    pn_status
                ));
            }
            let fname = pn["filename"].as_str().unwrap_or("");
            let fsha = pn["sha256"].as_str().unwrap_or("");
            let pscope = pn["scope"].as_str().unwrap_or("");
            let pnotes = pn["notes"].as_str().unwrap_or("");
            if mode == "witness_only" {
                if !fname.is_empty() {
                    lines.push(format!("  - Primary file: `{}` (SHA-256: `{}`)", fname, fsha));
                }
                if let Some(man) = pn
                    .get("repro")
                    .and_then(|r| r.get("copy"))
                    .and_then(|c| c["manifest"].as_array())
                    .filter(|a| !a.is_empty())
                {
                    let inv = pn["repro"]["copy"]["inventory"].as_str().unwrap_or("");
                    lines.push(format!(
                        "  - Retained manifest ({} files, inventory `{}`)",
                        man.len(),
                        &inv[..inv.len().min(12)]
                    ));
                }
                if !pscope.is_empty() {
                    lines.push(format!("  - Scope: {}", pscope));
                }
            } else {
                if !pscope.is_empty() {
                    lines.push(format!("  - Deliverable/scope: {}", pscope));
                }
                if !pnotes.is_empty() && mode != "isolated" {
                    lines.push(format!("  - Summary: {}", pnotes));
                }
                if !fname.is_empty() {
                    lines.push(format!(
                        "  - Pinned file: `{}` (`{}…`)",
                        fname,
                        &fsha[..fsha.len().min(16)]
                    ));
                }
                if let Some(rlbl) = pn
                    .get("repro")
                    .and_then(|r| r["label"].as_str())
                    .filter(|s| !s.is_empty())
                {
                    lines.push(format!("  - Reproducibility: {}", rlbl));
                }
                if mode == "full_branch" {
                    if let Some(last_cp) = pn["checkpoints"].as_array().and_then(|a| a.last()) {
                        lines.push(format!(
                            "  - Latest checkpoint (#{}): Done: {} | Open: {}",
                            last_cp["seq"],
                            last_cp["done"].as_str().unwrap_or(""),
                            last_cp["open"].as_str().unwrap_or("")
                        ));
                    }
                }
            }
        }
    }
    lines.extend([
        String::new(),
        "## 5. Return & Non-Overwrite Protocol".to_string(),
        "- Work strictly within your authorized write scope; never silently edit upstream read-only artifacts.".to_string(),
        "- Label verified facts separately from unverified assumptions or blockers.".to_string(),
        "- Return a concise artifact + exact verification evidence so it can be logged cleanly into the Stage 2 tree.".to_string(),
        String::new(),
    ]);

    let text = lines.join("\n");
    let tokens = 1usize.max((text.chars().count() + 2) / 4);
    let sha = sha256_bytes(text.as_bytes());
    Ok(json!({
        "target": target_id,
        "context_mode": mode,
        "token_budget": budget_str,
        "budget_tokens": budget_tokens,
        "tokens": tokens,
        "over_budget": tokens > budget_tokens,
        "included_ids": included_ids,
        "text": text,
        "sha256": sha,
    }))
}

pub fn analyze_context_hygiene(
    project_id: &str,
    events: &[Value],
    nodes_list: &[Value],
    nodes_map: &HashMap<String, Value>,
    drift: bool,
) -> AppResult<Value> {
    let a = compute_anchor(events)?;
    let live_nodes: Vec<&Value> = nodes_list
        .iter()
        .filter(|n| n["current"] == n["id"])
        .collect();
    let mut depths: HashMap<String, usize> = HashMap::new();
    for n in nodes_list {
        let nid = n["id"].as_str().unwrap_or("").to_string();
        let d = n["parents"]
            .as_array()
            .filter(|arr| !arr.is_empty())
            .map(|arr| {
                arr.iter()
                    .filter_map(Value::as_str)
                    .map(|p| depths.get(p).copied().unwrap_or(0))
                    .max()
                    .unwrap_or(0)
                    + 1
            })
            .unwrap_or(0);
        depths.insert(nid, d);
    }

    let mut findings: Vec<Value> = Vec::new();
    let mut total_tokens = 0usize;
    let mut up_sets: HashMap<String, HashSet<String>> = HashMap::new();
    let mut write_paths: HashMap<String, Vec<String>> = HashMap::new();
    let anc_review = a["review"].as_bool().unwrap_or(false);

    if drift || anc_review {
        findings.push(json!({
            "sev": "warn",
            "id": a["root"],
            "title": "Project anchor / Stage 1 drift requires reconciliation",
            "detail": "Upstream Stage 1 study or root Question changed since the last pinned Anchor.",
        }));
    }

    for n in &live_nodes {
        let nid = n["id"].as_str().unwrap_or("");
        let ntitle = n["title"].as_str().unwrap_or("");
        let nkind = n["kind"].as_str().unwrap_or("");
        let nstatus = n["status"].as_str().unwrap_or("");
        let pm = &n["promorph_view"];
        let brief = compile_role_context_brief(project_id, events, nodes_list, nodes_map, nid, drift)?;
        total_tokens += brief["tokens"].as_u64().unwrap_or(0) as usize;
        up_sets.insert(
            nid.to_string(),
            trace_upstream(nodes_list, nid).into_iter().collect(),
        );
        write_paths.insert(
            nid.to_string(),
            extract_write_paths(pm["write_scope"].as_str().unwrap_or("")),
        );

        if brief["over_budget"].as_bool().unwrap_or(false) {
            findings.push(json!({
                "sev": "warn",
                "id": nid,
                "title": format!("Context budget overrun on “{}”", ntitle),
                "detail": format!(
                    "Compiled brief (~{} tok) exceeds declared budget {} ({} tok).",
                    brief["tokens"],
                    brief["token_budget"].as_str().unwrap_or(""),
                    brief["budget_tokens"]
                ),
            }));
        }
        if matches!(nkind, "Check" | "Handoff")
            && pm["context_mode"].as_str() == Some("full_branch")
        {
            findings.push(json!({
                "sev": "warn",
                "id": nid,
                "title": format!("Isolation leak on “{}”", ntitle),
                "detail": format!("{} step uses full_branch; switch to isolated clean-room to prevent confirmation bias.", nkind),
            }));
        }
        let d = depths.get(nid).copied().unwrap_or(0);
        let has_cp = n["checkpoints"]
            .as_array()
            .is_some_and(|arr| !arr.is_empty());
        if d >= 3 && !has_cp && nstatus != "Checked" {
            findings.push(json!({
                "sev": "info",
                "id": nid,
                "title": format!("Deep branch without checkpoint · “{}” (depth {})", ntitle, d),
                "detail": "Save a branch checkpoint so downstream roles can resume without carrying raw thread history.",
            }));
        }
        let old_len = n["oldInputs"].as_array().map(Vec::len).unwrap_or(0);
        let blk_len = n["blocked"].as_array().map(Vec::len).unwrap_or(0);
        if old_len > 0 {
            findings.push(json!({
                "sev": "bad",
                "id": nid,
                "title": format!("Stale superseded inputs on “{}”", ntitle),
                "detail": format!("{} upstream input(s) were revised — revise this step onto current versions.", old_len),
            }));
        } else if blk_len > 0 {
            findings.push(json!({
                "sev": "bad",
                "id": nid,
                "title": format!("Blocked upstream context on “{}”", ntitle),
                "detail": format!("{} upstream step(s) are in Review/Issue/Hold — pause before handing off.", blk_len),
            }));
        }
    }

    for i in 0..live_nodes.len() {
        let id_a = live_nodes[i]["id"].as_str().unwrap_or("");
        let pa_list = &write_paths[id_a];
        if pa_list.is_empty() {
            continue;
        }
        for j in (i + 1)..live_nodes.len() {
            let id_b = live_nodes[j]["id"].as_str().unwrap_or("");
            let pb_list = &write_paths[id_b];
            if pb_list.is_empty() {
                continue;
            }
            if up_sets[id_a].contains(id_b) || up_sets[id_b].contains(id_a) {
                continue;
            }
            let mut overlap_hit: Option<&str> = None;
            'outer: for pa in pa_list {
                for pb in pb_list {
                    if paths_overlap(pa, pb) {
                        overlap_hit = Some(pa.as_str());
                        break 'outer;
                    }
                }
            }
            if let Some(ov) = overlap_hit {
                findings.push(json!({
                    "sev": "bad",
                    "id": id_a,
                    "title": format!("Parallel write-scope collision on “{}”", ov),
                    "detail": format!(
                        "Concurrent steps “{}” and “{}” overlap in authorized write scope.",
                        live_nodes[i]["title"].as_str().unwrap_or(""),
                        live_nodes[j]["title"].as_str().unwrap_or("")
                    ),
                }));
            }
        }
    }

    Ok(json!({
        "project": project_id,
        "active_count": live_nodes.len(),
        "total_tokens": total_tokens,
        "stage1_drift": drift,
        "anchor_review": anc_review,
        "findings": findings,
    }))
}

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
            (1..=24).contains(&lines.len()),
            "Decompose into between 1 and 24 subtasks per pass."
        );

        let mut project_id = req_field(data, "project", false, 80)?;
        let mut parent_id = req_field(data, "parent", false, 80)?;

        let default_cycle = ["Source", "Decision", "Task", "Run", "Result", "Check"];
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

        // Pre-parse and validate every subtask line atomically before writing any project or event
        let mut parsed_specs: Vec<(usize, String, String, String, &str, String, String, String)> =
            Vec::with_capacity(lines.len());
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
            let st_gate = if parts.len() > 6 && !parts[6].is_empty() {
                clean_str(parts[6], 1200)?.trim().to_string()
            } else {
                def_gate_override.clone()
            };
            parsed_specs.push((
                idx, st_title, st_role, st_deliv, st_kind, st_ctx, st_ws, st_gate,
            ));
        }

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
            let events = self.read_events(&project_id)?;
            let nodes_list = replay(&events, false);
            let nodes_map: HashMap<String, Value> = nodes_list
                .into_iter()
                .map(|n| (n["id"].as_str().unwrap_or("").to_string(), n))
                .collect();
            if parent_id.is_empty() {
                parent_id = compute_anchor(&events)?["root"]
                    .as_str()
                    .unwrap_or("")
                    .to_string();
            }
            let pnode = nodes_map
                .get(&parent_id)
                .ok_or_else(|| AppError::input("Decompose only the latest current version of a step."))?;
            require!(
                pnode["current"].as_str() == Some(parent_id.as_str()),
                "Decompose only the latest current version of a step."
            );
            require!(
                pnode.get("dispatch").is_none_or(Value::is_null),
                "Cannot decompose an external handoff reservation into internal subtasks."
            );
            self.get_project(&project_id, None, stage1_lookup)?
        };

        let total_specs = parsed_specs.len();
        let mut created_ids: Vec<String> = Vec::with_capacity(total_specs);
        for (idx, st_title, st_role, st_deliv, st_kind, st_ctx, st_ws, st_gate) in parsed_specs {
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
                && idx + 1 == total_specs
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
            if !st_gate.is_empty() {
                pm_obj.insert("verify_gate".to_string(), json!(st_gate));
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

    pub fn get_context_brief(
        &self,
        project_id: &str,
        target_id: Option<&str>,
        stage1_lookup: &dyn Fn(&str) -> Option<Value>,
    ) -> AppResult<Value> {
        let events = self.read_events(project_id)?;
        let drift = Self::check_stage1_drift(&events, stage1_lookup);
        let nodes_list = replay(&events, drift);
        let last_id = nodes_list
            .last()
            .and_then(|n| n["id"].as_str())
            .unwrap_or("")
            .to_string();
        let nodes_map: HashMap<String, Value> = nodes_list
            .iter()
            .map(|n| (n["id"].as_str().unwrap_or("").to_string(), n.clone()))
            .collect();
        let tid = target_id.filter(|s| !s.is_empty()).unwrap_or(&last_id);
        compile_role_context_brief(project_id, &events, &nodes_list, &nodes_map, tid, drift)
    }

    pub fn get_context_hygiene(
        &self,
        project_id: &str,
        stage1_lookup: &dyn Fn(&str) -> Option<Value>,
    ) -> AppResult<Value> {
        let events = self.read_events(project_id)?;
        let drift = Self::check_stage1_drift(&events, stage1_lookup);
        let nodes_list = replay(&events, drift);
        let nodes_map: HashMap<String, Value> = nodes_list
            .iter()
            .map(|n| (n["id"].as_str().unwrap_or("").to_string(), n.clone()))
            .collect();
        analyze_context_hygiene(project_id, &events, &nodes_list, &nodes_map, drift)
    }

    pub fn export_promorph_roster(
        &self,
        project_id: &str,
        stage1_lookup: &dyn Fn(&str) -> Option<Value>,
    ) -> AppResult<Value> {
        let events = self.read_events(project_id)?;
        let drift = Self::check_stage1_drift(&events, stage1_lookup);
        let nodes_list = replay(&events, drift);
        let nodes_owned: HashMap<String, Value> = nodes_list
            .iter()
            .map(|n| (n["id"].as_str().unwrap_or("").to_string(), n.clone()))
            .collect();
        let hygiene = analyze_context_hygiene(project_id, &events, &nodes_list, &nodes_owned, drift)?;
        let a = compute_anchor(&events)?;
        let root_id = a["root"].as_str().unwrap_or("");
        let root_title = nodes_owned
            .get(root_id)
            .and_then(|n| n["title"].as_str())
            .unwrap_or(project_id);
        let current_nodes: Vec<&Value> = nodes_list
            .iter()
            .filter(|n| n["current"] == n["id"])
            .collect();

        let digest_str = a["digest"].as_str().unwrap_or("");
        let head_str = events.last().unwrap()["hash"].as_str().unwrap_or("");
        let findings_arr = hygiene["findings"].as_array().cloned().unwrap_or_default();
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
            format!(
                "- Context footprint: ~{} est. brief tokens across {} active roles · {} hygiene alert(s)",
                hygiene["total_tokens"],
                hygiene["active_count"],
                findings_arr.len()
            ),
            String::new(),
            "| Role | Context Mode | Budget | Deliverable | Status | Live PM Voice |".to_string(),
            "| --- | --- | --- | --- | --- | --- |".to_string(),
        ];
        for n in &current_nodes {
            let pm = &n["promorph_view"];
            lines.push(format!(
                "| **{}** (`{}`) | `{}` | `{}` | {} | `{}` | {} |",
                md_cell(pm["role"].as_str().unwrap_or("")),
                md_cell(n["kind"].as_str().unwrap_or("")),
                md_cell(pm["context_mode"].as_str().unwrap_or("")),
                md_cell(pm["token_budget"].as_str().unwrap_or("")),
                md_cell(n["title"].as_str().unwrap_or("")),
                md_cell(n["status"].as_str().unwrap_or("")),
                md_cell(pm["voice"].as_str().unwrap_or(""))
            ));
        }
        lines.extend([
            String::new(),
            "## Context Hygiene Audit".to_string(),
            String::new(),
        ]);
        if findings_arr.is_empty() {
            lines.push("- **CLEAN:** Zero parallel write-scope collisions, clean-room isolation held across checks, and all briefs within token budget.".to_string());
        } else {
            for f in &findings_arr {
                lines.push(format!(
                    "- **[{}]** {} — {}",
                    f["sev"].as_str().unwrap_or("info").to_ascii_uppercase(),
                    f["title"].as_str().unwrap_or(""),
                    f["detail"].as_str().unwrap_or("")
                ));
            }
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
                            let pn = nodes_owned.get(pid)?;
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
        Ok(json!({"markdown": lines.join("\n"), "hygiene": hygiene}))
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
