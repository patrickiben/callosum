use std::collections::{HashMap, HashSet};
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::OnceLock;

use regex::Regex;
use serde_json::{json, Value};

use crate::require;
use crate::util::{
    canonical_json_string, clean_json_str, clean_str, uid_hex8, AppError, AppResult,
};
use super::*;

pub fn fictional_walkthrough_events(project: &str) -> AppResult<Vec<Value>> {
    let mut events: Vec<Value> = Vec::new();
    pub(super) fn add_rec(
        events: &mut Vec<Value>,
        project: &str,
        ident: &str,
        title: &str,
        kind: &str,
        parents: &[&str],
        owner: &str,
        notes: &str,
        extra: &[(&str, &str)],
        state: &str,
    ) -> AppResult<()> {
        let nodes = replay(events, false);
        let map: HashMap<String, Value> = nodes
            .into_iter()
            .map(|n| (n["id"].as_str().unwrap_or("").to_string(), n))
            .collect();
        let disputed: Vec<&str> = parents
            .iter()
            .copied()
            .filter(|p| {
                map.get(*p)
                    .and_then(|n| n["status"].as_str())
                    .is_some_and(|st| TRACED.contains(&st))
            })
            .collect();
        let mut obj = serde_json::Map::new();
        for &df in DETAIL_FIELDS {
            obj.insert(df.to_string(), json!(""));
        }
        for &(k, v) in extra {
            obj.insert(k.to_string(), json!(v));
        }
        obj.insert("owner".to_string(), json!(owner));
        obj.insert("notes".to_string(), json!(notes));
        obj.insert("op".to_string(), json!("record"));
        obj.insert("id".to_string(), json!(ident));
        obj.insert("family".to_string(), json!(ident));
        obj.insert("version".to_string(), json!(1));
        obj.insert("replaces".to_string(), json!(""));
        obj.insert("kind".to_string(), json!(kind));
        obj.insert("title".to_string(), json!(title));
        obj.insert("parents".to_string(), json!(parents));
        obj.insert("disputedInputs".to_string(), json!(disputed));
        obj.insert("stage1".to_string(), Value::Null);
        obj.insert("state".to_string(), json!(state));
        let stamp = format!("2026-12-01T10:{:02}:00+00:00", events.len());
        let ev = make_event(events, Value::Object(obj), project, Some(&stamp))?;
        events.push(ev);
        Ok(())
    }

    add_rec(
        &mut events,
        project,
        "question",
        "Shaded library routes (fictional)",
        "Question",
        &[],
        "Research team",
        "Which walking route to the library has more shade at noon?",
        &[("scope", "Difference in shaded metres per 100 metres between East and West routes.")],
        "Recorded",
    )?;
    add_rec(
        &mut events,
        project,
        "survey",
        "Block-level shade survey",
        "Source",
        &["question"],
        "Sam",
        "Two volunteers recorded shade lengths on each block (30m + 32m east vs 31m + 27m west).",
        &[("location", "Fictional field notebook · pp. 4–7")],
        "Recorded",
    )?;
    add_rec(
        &mut events,
        project,
        "design",
        "Boundary & unit alignment",
        "Decision",
        &["question"],
        "Maya",
        "Verify both routes share identical start/end crossings and measurement units.",
        &[],
        "Recorded",
    )?;
    let chk_stamp = format!("2026-12-01T10:{:02}:00+00:00", events.len());
    let chk = make_event(
        &events,
        json!({
            "op": "check",
            "target": "design",
            "outcome": "verified",
            "reviewer": "Alex · fictional",
            "test": "Walked both endpoints independently.",
            "evidence": "Crossings match on map & field notes.",
            "finding": "Endpoints and units match.",
            "limitations": "Fictional walkthrough only.",
            "change": "Keep this version",
            "problem": "",
            "impact": "",
        }),
        project,
        Some(&chk_stamp),
    )?;
    events.push(chk);
    add_rec(
        &mut events,
        project,
        "east_run",
        "East vs West calculation",
        "Run",
        &["survey", "design"],
        "Sam",
        "Sum block shade shares per 100 metres and verify block-level totals independently.",
        &[("model", "Exact sum"), ("settings", "seed=none, units=metres")],
        "Recorded",
    )?;
    add_rec(
        &mut events,
        project,
        "finding",
        "Noon shade contrast",
        "Result",
        &["east_run"],
        "Maya",
        "East route yields +4 m shade per 100 m over West route at solar noon (fictional).",
        &[],
        "Active",
    )?;
    Ok(events)
}

pub struct LifecycleStore {
    base: PathBuf,
    evidence_base: PathBuf,
}

impl LifecycleStore {
    pub fn new(workspace_root: &Path) -> AppResult<Self> {
        let base = workspace_root.join("lifecycle");
        let evidence_base = workspace_root.join("lifecycle_evidence");
        fs::create_dir_all(&base)?;
        fs::create_dir_all(&evidence_base)?;
        Ok(Self {
            base,
            evidence_base,
        })
    }

    pub(super) fn proj_file(&self, project_id: &str) -> AppResult<PathBuf> {
        require!(
            (3..=40).contains(&project_id.len())
                && project_id
                    .chars()
                    .all(|c| c.is_ascii_alphanumeric() || c == '_' || c == '-'),
            "Invalid project identifier."
        );
        Ok(self.base.join(format!("{}.jsonl", project_id)))
    }

    pub(super) fn evidence_dir(&self, project_id: &str, run_id: &str) -> AppResult<PathBuf> {
        let _ = self.proj_file(project_id)?;
        require!(
            run_id.len() == 16 && run_id.chars().all(|c| matches!(c, '0'..='9' | 'a'..='f')),
            "Invalid archive run ID."
        );
        Ok(self.evidence_base.join(project_id).join(run_id))
    }

    pub(super) fn read_events(&self, project_id: &str) -> AppResult<Vec<Value>> {
        let p = self.proj_file(project_id)?;
        require!(p.is_file(), "Lifecycle project not found.");
        let raw = fs::read_to_string(&p)?;
        let mut events = Vec::new();
        for line in raw.lines() {
            if !line.trim().is_empty() {
                events.push(serde_json::from_str(line)?);
            }
        }
        require!(!events.is_empty(), "Lifecycle project has no events.");
        verify_chain(&events)?;
        Ok(events)
    }

    pub(super) fn append_event(&self, project_id: &str, ev: &Value) -> AppResult<()> {
        let p = self.proj_file(project_id)?;
        if let Some(parent) = p.parent() {
            fs::create_dir_all(parent)?;
        }
        let mut line = canonical_json_string(ev)?;
        line.push('\n');
        let mut f = OpenOptions::new().create(true).append(true).open(&p)?;
        f.write_all(line.as_bytes())?;
        f.sync_all()?;
        Ok(())
    }

    pub(super) fn check_stage1_drift(
        events: &[Value],
        stage1_lookup: &dyn Fn(&str) -> Option<Value>,
    ) -> bool {
        let root = events
            .iter()
            .rev()
            .find(|e| e["op"].as_str() == Some("record") && e["kind"].as_str() == Some("Question"));
        let Some(s1) = root.and_then(|r| r.get("stage1")).filter(|v| v.is_object()) else {
            return false;
        };
        let Some(sid) = s1["id"].as_str().filter(|s| !s.is_empty()) else {
            return false;
        };
        let Some(cur) = stage1_lookup(sid) else {
            return true;
        };
        cur["version"] != s1["version"] || cur["choice"].as_str() != Some("start")
    }

    pub(super) fn audit_live_archives(&self, project_id: &str, mut events: Vec<Value>) -> AppResult<Vec<Value>> {
        let nodes = replay(&events, false);
        for v in nodes {
            if v["current"] != v["id"] {
                continue;
            }
            let Some(r) = v.get("repro").filter(|x| x.is_object()) else {
                continue;
            };
            if r["copy"].is_null() || !r["failure"].as_str().unwrap_or("").is_empty() {
                continue;
            }
            let run_id = r["copy"]["run"].as_str().unwrap_or("");
            let rows = r["plan"]["rows"].as_array().cloned().unwrap_or_default();
            let manifest = r["copy"]["manifest"].as_array().cloned().unwrap_or_default();
            let dir = self.evidence_dir(project_id, run_id)?;
            if let Err(exc) = verify_evidence_archive(&dir, &rows, &manifest) {
                let ev = make_event(
                    &events,
                    json!({
                        "op": "reproduction",
                        "phase": "loss",
                        "target": v["id"],
                        "subject": v["hash"],
                        "plan": r["plan"]["hash"],
                        "archive": r["copy"]["hash"],
                        "reviewer": "Local archive audit",
                        "reason": exc.message(),
                        "kind": "evidence",
                        "automatic": true,
                    }),
                    project_id,
                    None,
                )?;
                self.append_event(project_id, &ev)?;
                events.push(ev);
            }
        }
        Ok(events)
    }

    pub fn list_projects(
        &self,
        stage1_lookup: &dyn Fn(&str) -> Option<Value>,
    ) -> AppResult<Vec<Value>> {
        let mut out = Vec::new();
        for entry in fs::read_dir(&self.base)?.flatten() {
            let p = entry.path();
            if p.extension().and_then(|s| s.to_str()) != Some("jsonl") {
                continue;
            }
            let pid = p.file_stem().and_then(|s| s.to_str()).unwrap_or("").to_string();
            match self.read_events(&pid) {
                Ok(events) => {
                    let drift = Self::check_stage1_drift(&events, stage1_lookup);
                    let nodes = replay(&events, drift);
                    let a = compute_anchor(&events)?;
                    let root_title = nodes
                        .iter()
                        .find(|n| n["id"] == a["root"])
                        .and_then(|n| n["title"].as_str())
                        .unwrap_or(&pid)
                        .to_string();
                    let cur_nodes: Vec<&Value> =
                        nodes.iter().filter(|n| n["current"] == n["id"]).collect();
                    let checked = cur_nodes
                        .iter()
                        .filter(|n| n["status"].as_str() == Some("Checked"))
                        .count();
                    let issues = cur_nodes
                        .iter()
                        .filter(|n| {
                            matches!(
                                n["status"].as_str(),
                                Some("Issue" | "Review" | "New decision")
                            )
                        })
                        .count();
                    out.push(json!({
                        "id": pid,
                        "title": root_title,
                        "statement": a["statement"],
                        "events": events.len(),
                        "steps": cur_nodes.len(),
                        "checked": checked,
                        "issues": issues,
                        "updated": events.last().unwrap()["at"],
                        "head": events.last().unwrap()["hash"],
                        "fictional": pid == "example",
                        "stage1_drift": drift,
                    }));
                }
                Err(e) => {
                    out.push(json!({
                        "id": pid,
                        "title": pid,
                        "error": e.message(),
                        "events": 0,
                        "steps": 0,
                        "checked": 0,
                        "issues": 1,
                        "updated": "",
                    }));
                }
            }
        }
        out.sort_by(|a, b| {
            let fa = a["id"].as_str() == Some("example");
            let fb = b["id"].as_str() == Some("example");
            fb.cmp(&fa).then_with(|| {
                b["updated"]
                    .as_str()
                    .unwrap_or("")
                    .cmp(a["updated"].as_str().unwrap_or(""))
            })
        });
        Ok(out)
    }

    pub fn get_project(
        &self,
        project_id: &str,
        position: Option<usize>,
        stage1_lookup: &dyn Fn(&str) -> Option<Value>,
    ) -> AppResult<Value> {
        let events = self.read_events(project_id)?;
        let events = self.audit_live_archives(project_id, events)?;
        let total = events.len();
        let pos = position.unwrap_or(total);
        require!(
            (1..=total).contains(&pos),
            "History position must be between 1 and {}.",
            total
        );
        let sliced = &events[..pos];
        let drift = if pos == total {
            Self::check_stage1_drift(sliced, stage1_lookup)
        } else {
            false
        };
        let nodes = replay(sliced, drift);
        let a = compute_anchor(sliced)?;
        let chain = verify_chain(sliced)?;
        Ok(json!({
            "project": project_id,
            "position": pos,
            "total": total,
            "historical": pos < total,
            "head": sliced.last().unwrap()["hash"],
            "chain": chain,
            "anchor": a,
            "stage1_drift": drift,
            "fictional": project_id == "example",
            "nodes": nodes,
            "events": sliced,
        }))
    }

    pub fn load_fictional(
        &self,
        stage1_lookup: &dyn Fn(&str) -> Option<Value>,
    ) -> AppResult<Value> {
        let pid = "example";
        let p = self.proj_file(pid)?;
        if !p.is_file() {
            for ev in fictional_walkthrough_events(pid)? {
                self.append_event(pid, &ev)?;
            }
        }
        self.get_project(pid, None, stage1_lookup)
    }

    pub fn create_project(
        &self,
        data: &Value,
        stage1_record: Option<&Value>,
        stage1_lookup: &dyn Fn(&str) -> Option<Value>,
    ) -> AppResult<Value> {
        let pid = uid_hex8();
        let (title, notes, scope, owner, s1_meta) = if let Some(s1) = stage1_record {
            let missing_empty = s1["missing"].as_array().is_some_and(Vec::is_empty);
            require!(
                s1["choice"].as_str() == Some("start") && missing_empty,
                "Approve and pass the Stage 1 Lean gate before handing off to Stage 2."
            );
            let t = clean_str(
                s1["project"]
                    .as_str()
                    .filter(|s| !s.is_empty())
                    .unwrap_or("Stage 1 Study"),
                220,
            )?
            .trim()
            .to_string();
            let n = clean_str(
                s1["question"]
                    .as_str()
                    .filter(|s| !s.is_empty())
                    .or_else(|| s1["lead"].as_str().filter(|s| !s.is_empty()))
                    .unwrap_or(&t),
                16_000,
            )?
            .trim()
            .to_string();
            let sc = clean_str(s1["estimand"].as_str().unwrap_or(""), 16_000)?
                .trim()
                .to_string();
            let ow = clean_str(
                s1["author"]
                    .as_str()
                    .filter(|s| !s.is_empty())
                    .unwrap_or("Author"),
                180,
            )?
            .trim()
            .to_string();
            let meta = json!({
                "id": s1["id"],
                "version": s1["version"],
                "question": {
                    "done": s1["done"].as_str().unwrap_or(""),
                    "stakes": s1["stakes"].as_str().unwrap_or(""),
                    "dead": s1["dead"].as_str().unwrap_or(""),
                }
            });
            (t, n, sc, ow, meta)
        } else {
            (
                req_field(data, "title", true, 220)?,
                req_field(data, "notes", true, 16_000)?,
                req_field(data, "scope", false, 16_000)?,
                req_field(data, "owner", false, 180)?,
                Value::Null,
            )
        };

        let ident = uid_hex8();
        let mut obj = serde_json::Map::new();
        for &df in DETAIL_FIELDS {
            obj.insert(df.to_string(), json!(""));
        }
        obj.insert("owner".to_string(), json!(owner));
        obj.insert("notes".to_string(), json!(notes));
        obj.insert("scope".to_string(), json!(scope));
        obj.insert("op".to_string(), json!("record"));
        obj.insert("id".to_string(), json!(ident));
        obj.insert("family".to_string(), json!(ident));
        obj.insert("version".to_string(), json!(1));
        obj.insert("replaces".to_string(), json!(""));
        obj.insert("kind".to_string(), json!("Question"));
        obj.insert("title".to_string(), json!(title));
        obj.insert("parents".to_string(), json!([]));
        obj.insert("disputedInputs".to_string(), json!([]));
        obj.insert("stage1".to_string(), s1_meta);
        obj.insert("state".to_string(), json!("Active"));
        let ev = make_event(&[], Value::Object(obj), &pid, None)?;
        self.append_event(&pid, &ev)?;
        self.get_project(&pid, None, stage1_lookup)
    }

    pub fn add_or_revise_step(
        &self,
        project_id: &str,
        data: &Value,
        stage1_lookup: &dyn Fn(&str) -> Option<Value>,
    ) -> AppResult<Value> {
        static HEX64: OnceLock<Regex> = OnceLock::new();
        let hex_re = HEX64.get_or_init(|| Regex::new(r"^[0-9a-f]{64}$").unwrap());

        let events = self.read_events(project_id)?;
        let nodes_list = replay(&events, false);
        let nodes: HashMap<String, Value> = nodes_list
            .iter()
            .map(|n| (n["id"].as_str().unwrap_or("").to_string(), n.clone()))
            .collect();

        let old = data.get("replaces").and_then(Value::as_str).unwrap_or("");
        let prior = if !old.is_empty() {
            let p = nodes
                .get(old)
                .ok_or_else(|| AppError::input("Revise only the latest version of a step."))?;
            require!(
                p["current"].as_str() == Some(old),
                "Revise only the latest version of a step."
            );
            Some(p)
        } else {
            None
        };

        let parents_arr = data
            .get("parents")
            .and_then(Value::as_array)
            .ok_or_else(|| AppError::input("Select distinct current input steps."))?;
        let mut parents = Vec::with_capacity(parents_arr.len());
        let mut seen_p = HashSet::new();
        for pv in parents_arr {
            let k = pv
                .as_str()
                .ok_or_else(|| AppError::input("Select distinct current input steps."))?;
            require!(
                seen_p.insert(k.to_string())
                    && nodes
                        .get(k)
                        .is_some_and(|n| n["current"].as_str() == Some(k)),
                "Select distinct current input steps."
            );
            parents.push(k.to_string());
        }
        if parents.is_empty() && prior.and_then(|p| p["kind"].as_str()) != Some("Question") {
            return Err(AppError::input("Choose at least one input step."));
        }

        let kind = if let Some(p) = prior {
            p["kind"].as_str().unwrap_or("Task").to_string()
        } else {
            choice_str(data.get("kind").and_then(Value::as_str), &KINDS[1..])?.to_string()
        };

        if let Some(p) = prior {
            let prior_fam = p["family"].as_str().unwrap_or("");
            let mut reached: HashSet<String> = parents.iter().cloned().collect();
            for nd in nodes_list.iter().rev() {
                let nid = nd["id"].as_str().unwrap_or("");
                if reached.contains(nid) {
                    require!(
                        nd["family"].as_str() != Some(prior_fam),
                        "A step cannot depend on itself or its own descendant."
                    );
                    if let Some(pa) = nd["parents"].as_array() {
                        for up in pa.iter().filter_map(Value::as_str) {
                            reached.insert(up.to_string());
                        }
                    }
                }
            }
            let _ = req_field(data, "reason", true, 2000)?;
        }

        let mut info = serde_json::Map::new();
        for &df in DETAIL_FIELDS {
            info.insert(df.to_string(), json!(req_field(data, df, false, 16_000)?));
        }
        let sha_val = info["sha256"].as_str().unwrap_or("");
        let fn_val = info["filename"].as_str().unwrap_or("");
        if !sha_val.is_empty() {
            require!(
                hex_re.is_match(sha_val),
                "Use a valid 64-hex SHA-256 fingerprint."
            );
        }
        require!(
            (!sha_val.is_empty()) == (!fn_val.is_empty()),
            "Provide both filename and SHA-256, or leave both blank."
        );

        let reply_to = data.get("replyTo").and_then(Value::as_str).unwrap_or("");
        if !reply_to.is_empty() {
            require!(
                nodes
                    .get(reply_to)
                    .and_then(|n| n.get("dispatch"))
                    .is_some_and(|d| !d.is_null()),
                "Reply must target a reserved handoff."
            );
        }

        let ident = uid_hex8();
        let family = prior
            .and_then(|p| p["family"].as_str())
            .unwrap_or(&ident)
            .to_string();
        let version = prior.and_then(|p| p["version"].as_u64()).unwrap_or(0) + 1;
        let state = choice_str(
            Some(data.get("state").and_then(Value::as_str).unwrap_or("Recorded")),
            STATES,
        )?;
        let disputed: Vec<String> = parents
            .iter()
            .filter(|k| {
                nodes
                    .get(*k)
                    .and_then(|n| n["status"].as_str())
                    .is_some_and(|st| TRACED.contains(&st))
            })
            .cloned()
            .collect();

        info.insert("op".to_string(), json!("record"));
        info.insert("id".to_string(), json!(ident));
        info.insert("family".to_string(), json!(family));
        info.insert("version".to_string(), json!(version));
        info.insert("replaces".to_string(), json!(old));
        info.insert("kind".to_string(), json!(kind));
        info.insert("title".to_string(), json!(req_field(data, "title", true, 220)?));
        info.insert("parents".to_string(), json!(parents));
        info.insert("disputedInputs".to_string(), json!(disputed));
        info.insert(
            "stage1".to_string(),
            prior
                .and_then(|p| p.get("stage1"))
                .cloned()
                .unwrap_or(Value::Null),
        );
        info.insert("state".to_string(), json!(state));
        if !reply_to.is_empty() {
            info.insert("replyTo".to_string(), json!(reply_to));
        }
        match data.get("promorph") {
            Some(Value::Object(pm_in)) => {
                let r = clean_json_str(pm_in.get("role"), 120)?.trim().to_string();
                let m = clean_json_str(pm_in.get("mandate"), 1200)?.trim().to_string();
                let d = clean_json_str(pm_in.get("deliverable"), 1200)?
                    .trim()
                    .to_string();
                let mut extras: Vec<(&str, String)> = Vec::new();
                for &ek in PROMORPH_EXTRA_KEYS {
                    let mut val = clean_json_str(pm_in.get(ek), 1200)?.trim().to_string();
                    if ek == "context_mode" && !val.is_empty() && !CONTEXT_MODES.contains(&val.as_str()) {
                        val.clear();
                    }
                    if !val.is_empty() {
                        extras.push((ek, val));
                    }
                }
                if !r.is_empty() || !m.is_empty() || !d.is_empty() || !extras.is_empty() {
                    let mut pm_map = serde_json::Map::new();
                    pm_map.insert("role".to_string(), json!(r));
                    pm_map.insert("mandate".to_string(), json!(m));
                    pm_map.insert("deliverable".to_string(), json!(d));
                    for (ek, val) in extras {
                        pm_map.insert(ek.to_string(), json!(val));
                    }
                    info.insert("promorph".to_string(), Value::Object(pm_map));
                }
            }
            None | Some(Value::Null) => {
                if let Some(prev_pm) = prior.and_then(|p| p.get("promorph")).filter(|v| v.is_object()) {
                    info.insert("promorph".to_string(), prev_pm.clone());
                }
            }
            _ => {}
        }

        let rec = Value::Object(info);
        let exc_empty = rec["exception"].as_str().unwrap_or("").is_empty();
        if exc_empty {
            for existing in nodes.values() {
                if existing["family"] != rec["family"] && similar_step(&rec, existing) {
                    return Err(AppError::input(format!(
                        "Possible duplicate of “{}” ({}). Fill in 'Exception' to justify a parallel branch.",
                        existing["title"].as_str().unwrap_or(""),
                        existing["status"].as_str().unwrap_or("")
                    )));
                }
            }
        }
        let ev = make_event(&events, rec, project_id, None)?;
        self.append_event(project_id, &ev)?;
        self.get_project(project_id, None, stage1_lookup)
    }

    pub fn add_check(
        &self,
        project_id: &str,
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
        let key = data
            .get("target")
            .and_then(Value::as_str)
            .filter(|k| nodes.contains_key(*k))
            .ok_or_else(|| AppError::input("Choose one of the available steps."))?;
        let n = &nodes[key];
        require!(
            n["current"].as_str() == Some(key),
            "Review only the current version."
        );
        let outcome = choice_str(
            data.get("outcome").and_then(Value::as_str),
            &["verified", "issue", "applied"],
        )?;
        if outcome == "verified" {
            require!(
                n["openEvidence"].as_array().is_some_and(Vec::is_empty),
                "Complete reproducibility controls & reconstruction on this branch before marking Checked."
            );
            if let Some(rt) = n.get("replyTo").and_then(Value::as_str).filter(|s| !s.is_empty()) {
                require!(
                    nodes
                        .get(rt)
                        .and_then(|h| h.get("released"))
                        .is_some_and(|r| !r.is_null()),
                    "Release the handoff reservation before accepting a return."
                );
            }
            require!(
                n.get("dispatch").is_none_or(Value::is_null)
                    && n["blocked"].as_array().is_some_and(Vec::is_empty)
                    && n["status"].as_str() != Some("New decision"),
                "Resolve blocked or drifted inputs before independent validation."
            );
        }

        let mut obj = serde_json::Map::new();
        obj.insert("op".to_string(), json!("check"));
        obj.insert("target".to_string(), json!(key));
        obj.insert("outcome".to_string(), json!(outcome));
        for &cf in CHECK_FIELDS {
            let is_req = matches!(cf, "reviewer" | "change")
                || (outcome == "issue" && matches!(cf, "problem" | "impact"))
                || (outcome != "issue" && matches!(cf, "test" | "evidence" | "finding" | "limitations"));
            obj.insert(cf.to_string(), json!(req_field(data, cf, is_req, 16_000)?));
        }
        let ev = make_event(&events, Value::Object(obj), project_id, None)?;
        self.append_event(project_id, &ev)?;
        self.get_project(project_id, None, stage1_lookup)
    }

}
