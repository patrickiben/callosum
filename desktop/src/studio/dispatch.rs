use std::fs;
use std::path::Path;

use chrono::{Duration as ChronoDuration, Local, NaiveDate};
use serde_json::{json, Value};

use crate::diagnostics::{analyze_vault, diff_vaults, DESKTOP_BETWEENNESS_MAX_N};
use crate::io_formats::{
    export_vault, format_latex_table, parse_bibtex, parse_edgelist_csv, parse_graphml,
    parse_jsonld, parse_ris,
};
use crate::macos_system::{
    choose_folder_dialog, compute_budget_plan, discover_local_models, sample_mac_capacity,
    save_file_dialog,
};
use crate::pushout::{
    append_jsonl_line, join_notes_from_private, kept_path, marks_path, read_marks_ordered,
    MARKS_ALLOWED,
};
use crate::repro::canonical_result_for;
use crate::require;
use crate::util::{
    atomic_write, clean_json_str, clean_str, expand_tilde, now_iso, now_stamp_compact,
    read_json_or, save_json_pretty, uid_hex8, AppError, AppResult,
};
use crate::vault::{
    markdown_files, rel_posix, require_clean_folder,
};
use super::*;

impl DesktopStudio {
    pub fn dispatch(&self, op: &str, data: &Value) -> AppResult<Value> {
        let _guard = self
            .lock
            .lock()
            .map_err(|_| AppError::internal("Workspace lock poisoned."))?;

        match op {
            "state" => self.state(),
            "__backup" => self.backup_workspace(),
            "__restore" => self.restore_workspace(data),

            // Desktop-exclusive operations
            "desktop-system" => {
                let force = data.get("force").and_then(Value::as_bool).unwrap_or(false);
                let policy = data
                    .get("policy")
                    .and_then(Value::as_str)
                    .unwrap_or("balanced");
                let live = sample_mac_capacity(&self.root, force)?;
                let budget = compute_budget_plan(&live, policy)?;
                let catalog = discover_local_models();
                Ok(json!({
                    "live": live,
                    "budget": budget,
                    "catalog": catalog,
                    "workspace": self.root.to_string_lossy(),
                    "betweenness_cap": DESKTOP_BETWEENNESS_MAX_N,
                }))
            }
            "pick-folder" => {
                let prompt = data
                    .get("prompt")
                    .and_then(Value::as_str)
                    .unwrap_or("Choose a folder");
                match choose_folder_dialog(prompt)? {
                    Some(p) => Ok(json!({"cancelled": false, "path": p.to_string_lossy()})),
                    None => Ok(json!({"cancelled": true, "path": Value::Null})),
                }
            }
            "save-export" => {
                let name = clean_str(
                    data.get("name").and_then(Value::as_str).unwrap_or("export.txt"),
                    180,
                )?;
                let text = data
                    .get("text")
                    .and_then(Value::as_str)
                    .ok_or_else(|| AppError::input("Missing export content."))?;
                require!(
                    text.len() <= 100_000_000,
                    "Export exceeds 100 MB safety limit."
                );
                let Some(dest) = save_file_dialog("Save Callosum · Research export", &name)? else {
                    return Ok(json!({"cancelled": true}));
                };
                if dest.exists() {
                    require!(
                        !fs::symlink_metadata(&dest)?.file_type().is_symlink(),
                        "Refusing to overwrite symlink."
                    );
                }
                atomic_write(&dest, text.as_bytes())?;
                Ok(json!({
                    "cancelled": false,
                    "path": dest.to_string_lossy(),
                    "bytes": text.len(),
                }))
            }
            "link-folder" => {
                let raw_path = data
                    .get("path")
                    .and_then(Value::as_str)
                    .map(str::trim)
                    .unwrap_or("");
                let target = if raw_path.is_empty() {
                    let Some(chosen) = choose_folder_dialog("Select a Markdown vault folder to link (read-only)")? else {
                        return Ok(json!({"cancelled": true}));
                    };
                    chosen
                } else {
                    expand_tilde(raw_path)
                };
                let name = data.get("name").and_then(Value::as_str).unwrap_or("");
                let entry = self.register_vault(name, &target, "linked")?;
                Ok(json!({
                    "cancelled": false,
                    "linked": entry,
                    "state": self.state()?,
                }))
            }
            "copy-linked-vault" => {
                let item = self.get_vault(data["id"].as_str().unwrap_or(""))?;
                let src_root = require_clean_folder(Path::new(item["root"].as_str().unwrap_or("")))?;
                let md = markdown_files(&src_root)?;
                require!(!md.is_empty(), "No Markdown notes found in linked folder.");
                let dest = self.root.join("brains").join(uid_hex8());
                fs::create_dir_all(&dest)?;
                for f in md {
                    let rel = rel_posix(&src_root, &f);
                    let target = dest.join(&rel);
                    if let Some(p) = target.parent() {
                        fs::create_dir_all(p)?;
                    }
                    fs::copy(&f, &target)?;
                }
                let desired_name = format!(
                    "{} (editable copy)",
                    item["name"].as_str().unwrap_or("Vault")
                );
                let created = self.register_vault(&desired_name, &dest, "local")?;
                Ok(json!({"created": created, "state": self.state()?}))
            }
            "lc-restore-evidence" => {
                let pid = data["project"].as_str().unwrap_or("");
                let tid = data["target"].as_str().unwrap_or("");
                let dest_raw = data.get("dest").and_then(Value::as_str).unwrap_or("").trim();
                let dest = if dest_raw.is_empty() {
                    let Some(parent) = choose_folder_dialog("Choose parent folder to restore retained evidence archive into")? else {
                        return Ok(json!({"cancelled": true}));
                    };
                    parent.join(format!("restored-{}-{}", pid, &now_stamp_compact()))
                } else {
                    expand_tilde(dest_raw)
                };
                self.lifecycle.restore_evidence_to_disk(pid, tid, &dest)
            }

            // Core Vaults & Comparisons
            "research-example" => {
                let mut rows = read_json_or(&self.library, json!([]))?
                    .as_array()
                    .cloned()
                    .unwrap_or_default();
                let mut unarchived = false;
                for r in &mut rows {
                    if r["kind"].as_str() == Some("example")
                        && r["archived"].as_bool().unwrap_or(false)
                    {
                        r["archived"] = json!(false);
                        unarchived = true;
                    }
                }
                if unarchived {
                    save_json_pretty(&self.library, &Value::Array(rows.clone()))?;
                }
                let bench = research_benchmark();
                let mut matched: Vec<Value> = Vec::new();
                for (bname, notes_spec) in bench {
                    if let Some(existing) = rows
                        .iter()
                        .find(|r| r["kind"].as_str() == Some("example") && r["name"].as_str() == Some(bname))
                    {
                        matched.push(existing.clone());
                    } else {
                        let notes_json: Vec<Value> = notes_spec
                            .into_iter()
                            .map(|(t, body)| json!({"title": t, "body": body}))
                            .collect();
                        matched.push(self.create_vault(bname, &notes_json, "example")?);
                    }
                }
                Ok(json!(matched))
            }
            "create" => {
                let name = data["name"].as_str().unwrap_or("");
                let notes = data["notes"]
                    .as_array()
                    .ok_or_else(|| AppError::input("Add at least one note."))?;
                self.create_vault(name, notes, "local")
            }
            "map" => self.map_view(data["id"].as_str().unwrap_or("")),
            "notes" => {
                let item = self.get_vault(data["id"].as_str().unwrap_or(""))?;
                let root = require_clean_folder(Path::new(item["root"].as_str().unwrap_or("")))?;
                let list: Vec<Value> = markdown_files(&root)?
                    .into_iter()
                    .map(|p| {
                        let stem = p.file_stem().and_then(|s| s.to_str()).unwrap_or("").to_string();
                        json!({"file": rel_posix(&root, &p), "title": stem})
                    })
                    .collect();
                Ok(json!(list))
            }
            "note" => self.note_op(data, false),
            "edit-note" => self.note_op(data, true),
            "mentions" => self.mentions_op(data["id"].as_str().unwrap_or(""), None, None),
            "add-mentions" => {
                let indices = data["indices"]
                    .as_array()
                    .ok_or_else(|| AppError::input("Choose at least one suggestion."))?;
                self.mentions_op(
                    data["id"].as_str().unwrap_or(""),
                    Some(indices),
                    data["revision"].as_str(),
                )
            }
            "archive" => {
                let mut rows = read_json_or(&self.library, json!([]))?
                    .as_array()
                    .cloned()
                    .unwrap_or_default();
                let hide = data["hide"]
                    .as_bool()
                    .ok_or_else(|| AppError::input("Choose archive or restore."))?;
                let target_id = data["id"].as_str().unwrap_or("");
                let mut found = false;
                for r in &mut rows {
                    if r["id"].as_str() == Some(target_id) {
                        r["archived"] = json!(hide);
                        found = true;
                    }
                }
                require!(found, "Map unavailable.");
                save_json_pretty(&self.library, &Value::Array(rows))?;
                self.state()
            }
            "rename" => {
                let name = clean_json_str(data.get("name"), 120)?.trim().to_string();
                require!(!name.is_empty(), "A name is required.");
                let mut rows = read_json_or(&self.library, json!([]))?
                    .as_array()
                    .cloned()
                    .unwrap_or_default();
                let target_id = data["id"].as_str().unwrap_or("");
                for r in &mut rows {
                    if r["id"].as_str() == Some(target_id) {
                        r["name"] = json!(name);
                    }
                }
                save_json_pretty(&self.library, &Value::Array(rows))?;
                self.state()
            }
            "analyze" => self.analyze_pair(data),
            "mark" | "keep" => {
                let (home, ra, rb, ia, ib) = self.pair_paths(data)?;
                let file = data["file"].as_str().unwrap_or("");
                self.verify_pair_inputs(&home, file, &ra, &rb)?;
                let (g, an, bn) = join_notes_from_private(&home, file)?;
                require!(
                    g["a"]["root"].as_str() == Some(&ra.to_string_lossy())
                        && g["b"]["root"].as_str() == Some(&rb.to_string_lossy()),
                    "Reopen this comparison."
                );
                let i_idx = data["i"]
                    .as_u64()
                    .ok_or_else(|| AppError::input("That pair is not in this join."))?
                    as usize;
                let j_idx = data["j"]
                    .as_u64()
                    .ok_or_else(|| AppError::input("That pair is not in this join."))?
                    as usize;
                require!(
                    i_idx < an.len() && j_idx < bn.len(),
                    "That pair is not in this join."
                );
                let x = &an[i_idx];
                let y = &bn[j_idx];
                require!(
                    g["a"]["nodes"][x]["kind"].as_str() == Some("note")
                        && g["b"]["nodes"][y]["kind"].as_str() == Some("note"),
                    "Only a pair of notes can be marked or saved."
                );

                if op == "mark" {
                    let m = data["mark"].as_str().unwrap_or("");
                    require!(MARKS_ALLOWED.contains(&m), "Choose a valid relationship.");
                    let mp = marks_path(&home, &ra, &rb);
                    if m == "same" {
                        let (cur_m, _) = read_marks_ordered(&mp, &ra, &rb);
                        let conflict = cur_m.iter().any(|((u, v), k)| {
                            k == "same" && (u == x || v == y) && (u != x || v != y)
                        });
                        require!(
                            !conflict,
                            "One of these notes already has a confirmed match. Clear that match first."
                        );
                    }
                    append_jsonl_line(
                        &mp,
                        json!({
                            "when": now_iso(),
                            "by": "Callosum",
                            "run": file,
                            "mark": m,
                            "pair": [[ra.to_string_lossy(), x], [rb.to_string_lossy(), y]],
                        }),
                    )?;
                    return Ok(json!({"ok": true}));
                }

                let mut cards = read_json_or(&self.pins, json!([]))?
                    .as_array()
                    .cloned()
                    .unwrap_or_default();
                let mut identity = vec![
                    vec![ia["id"].as_str().unwrap_or("").to_string(), x.clone()],
                    vec![ib["id"].as_str().unwrap_or("").to_string(), y.clone()],
                ];
                identity.sort();
                let id_val = json!(identity);
                if cards.iter().any(|v| v["identity"] == id_val) {
                    return Ok(Value::Array(cards));
                }
                let list_k = data["list"].as_str().unwrap_or("");
                require!(
                    matches!(list_k, "manual" | "across" | "matches" | "pairs" | "similar"),
                    "That list is not one of the page's lists."
                );
                let score_num = match data.get("score") {
                    None | Some(Value::Null) => Value::Null,
                    Some(Value::String(s)) if s.is_empty() => Value::Null,
                    Some(Value::Number(n)) => json!(n.as_f64().unwrap_or(0.0)),
                    Some(Value::String(s)) => s
                        .parse::<f64>()
                        .map(|f| json!(f))
                        .unwrap_or(Value::Null),
                    _ => Value::Null,
                };
                let kp = kept_path(&home, &ra, &rb);
                let line_no = append_jsonl_line(
                    &kp,
                    json!({
                        "when": now_iso(),
                        "by": "Callosum",
                        "kept": true,
                        "list": list_k,
                        "number": score_num,
                        "join": file,
                        "pair": [[ra.to_string_lossy(), x], [rb.to_string_lossy(), y]],
                    }),
                )?;
                let title_of = |nd: &Value| -> String {
                    nd.get("title_field")
                        .and_then(Value::as_str)
                        .filter(|s| !s.is_empty())
                        .or_else(|| nd["label"].as_str())
                        .unwrap_or("")
                        .to_string()
                };
                let card = json!({
                    "id": uid_hex8(),
                    "identity": id_val,
                    "brains": [ia["id"], ib["id"]],
                    "date": now_iso(),
                    "join": file,
                    "source": {"file": kp.file_name().unwrap().to_string_lossy(), "kept": true, "line": line_no},
                    "titles": [title_of(&g["a"]["nodes"][x]), title_of(&g["b"]["nodes"][y])],
                    "kind": list_k,
                    "why": clean_json_str(data.get("why"), 2000)?,
                    "note": "",
                });
                cards.insert(0, card);
                save_json_pretty(&self.pins, &Value::Array(cards.clone()))?;
                Ok(Value::Array(cards))
            }
            "annotate" | "unkeep" => {
                let mut cards = read_json_or(&self.pins, json!([]))?
                    .as_array()
                    .cloned()
                    .unwrap_or_default();
                let cid = data["id"].as_str().unwrap_or("");
                let pos = cards
                    .iter()
                    .position(|c| c["id"].as_str() == Some(cid))
                    .ok_or_else(|| AppError::input("The pair was already removed."))?;
                if op == "annotate" {
                    cards[pos]["note"] = json!(clean_json_str(data.get("note"), 32_000)?);
                } else {
                    let fc = read_json_or(&self.forecasts, json!([]))?;
                    let open_fc = fc.as_array().is_some_and(|arr| {
                        arr.iter()
                            .any(|v| v["id"].as_str() == Some(cid) && v["outcome"].is_null())
                    });
                    require!(
                        !open_fc,
                        "Record the outcome or mark it unknown before removing this idea."
                    );
                    require!(
                        !cid.is_empty()
                            && cid.len() <= 32
                            && cid.chars().all(|c| c.is_ascii_alphanumeric()),
                        "Invalid saved card identifier."
                    );
                    let card = cards.remove(pos);
                    save_json_pretty(
                        &self.root.join("unsaved").join(format!("{}.json", cid)),
                        &card,
                    )?;
                }
                save_json_pretty(&self.pins, &Value::Array(cards.clone()))?;
                Ok(Value::Array(cards))
            }
            "forecast" | "outcome" => {
                let ident = data["id"].as_str().unwrap_or("");
                let mut history = read_json_or(&self.forecasts, json!([]))?
                    .as_array()
                    .cloned()
                    .unwrap_or_default();
                let today = Local::now().date_naive();
                if op == "forecast" {
                    require!(
                        !history.iter().any(|v| v["id"].as_str() == Some(ident)),
                        "A forecast already exists for this idea."
                    );
                    let pins = read_json_or(&self.pins, json!([]))?;
                    let card = pins
                        .as_array()
                        .and_then(|arr| arr.iter().find(|r| r["id"].as_str() == Some(ident)))
                        .filter(|c| !c["note"].as_str().unwrap_or("").trim().is_empty())
                        .ok_or_else(|| {
                            AppError::input("Save a plan with a specific first step first.")
                        })?;
                    let p = data["percent"]
                        .as_i64()
                        .filter(|&x| (0..=100).contains(&x))
                        .ok_or_else(|| AppError::input("Give a whole percentage from 0 to 100."))?;
                    let is_ex = card["brains"].as_array().is_some_and(|bs| {
                        bs.iter().any(|bid| {
                            self.get_vault(bid.as_str().unwrap_or(""))
                                .ok()
                                .is_some_and(|v| v["kind"].as_str() == Some("example"))
                        })
                    });
                    let due = (today + ChronoDuration::days(14))
                        .format("%Y-%m-%d")
                        .to_string();
                    history.push(json!({
                        "id": ident,
                        "event": "first-step-14d/v1",
                        "plan": card["note"],
                        "percent": p,
                        "at": now_iso(),
                        "date": today.format("%Y-%m-%d").to_string(),
                        "due": due,
                        "outcome": Value::Null,
                        "example": is_ex,
                    }));
                } else {
                    let item = history
                        .iter_mut()
                        .find(|v| v["id"].as_str() == Some(ident) && v["outcome"].is_null())
                        .ok_or_else(|| AppError::input("No open forecast for this idea."))?;
                    let ans = data["outcome"].as_str().unwrap_or("");
                    require!(
                        matches!(ans, "yes" | "no" | "unknown"),
                        "Choose an outcome."
                    );
                    if ans == "no" {
                        if let Ok(due_d) =
                            NaiveDate::parse_from_str(item["due"].as_str().unwrap_or(""), "%Y-%m-%d")
                        {
                            require!(
                                today > due_d,
                                "Leave this open until the end of the due date."
                            );
                        }
                    }
                    item["outcome"] = json!(ans);
                    item["resolved"] = json!(now_iso());
                }
                save_json_pretty(&self.forecasts, &Value::Array(history))?;
                self.state()
            }

            // Research Diagnostics, Diff, I/O, Topology, Rule B
            "diagnostics" => {
                let item = self.get_vault(data["id"].as_str().unwrap_or(""))?;
                let root = Path::new(item["root"].as_str().unwrap_or(""));
                let mut res = analyze_vault(root, DESKTOP_BETWEENNESS_MAX_N)?;
                let canon = canonical_result_for("diagnostics", &res)?;
                let trace = self.build_provenance_trace(
                    "diagnostics",
                    std::slice::from_ref(&item),
                    json!({"betweenness_cap": DESKTOP_BETWEENNESS_MAX_N}),
                    &canon,
                    None,
                )?;
                res["id"] = item["id"].clone();
                res["name"] = item["name"].clone();
                res["trace"] = trace;
                Ok(res)
            }
            "diff-vaults" => {
                let ka = data.get("a").and_then(Value::as_str).unwrap_or("");
                let kb = data.get("b").and_then(Value::as_str).unwrap_or("");
                require!(
                    !ka.is_empty() && !kb.is_empty() && ka != kb,
                    "Choose two distinct vaults or snapshots to diff."
                );
                let ia = self.get_vault(ka)?;
                let ib = self.get_vault(kb)?;
                let ra = Path::new(ia["root"].as_str().unwrap_or(""));
                let rb = Path::new(ib["root"].as_str().unwrap_or(""));
                let mut res = diff_vaults(ra, rb, DESKTOP_BETWEENNESS_MAX_N)?;
                res["a"] = json!({"id": ia["id"], "name": ia["name"]});
                res["b"] = json!({"id": ib["id"], "name": ib["name"]});
                let mut tex_rows: Vec<Vec<String>> = res["top_pagerank_movers"]
                    .as_array()
                    .unwrap()
                    .iter()
                    .take(15)
                    .map(|m| {
                        vec![
                            m["title"].as_str().unwrap_or("").to_string(),
                            format!("{:.5}", m["pr_a"].as_f64().unwrap_or(0.0)),
                            format!("{:.5}", m["pr_b"].as_f64().unwrap_or(0.0)),
                            format!("{:+.5}", m["delta"].as_f64().unwrap_or(0.0)),
                            format!("{:+}", m["in_delta"].as_i64().unwrap_or(0)),
                            format!("{:+}", m["out_delta"].as_i64().unwrap_or(0)),
                        ]
                    })
                    .collect();
                if tex_rows.is_empty() {
                    tex_rows.push(vec![
                        "(No shared nodes)".to_string(),
                        "—".to_string(),
                        "—".to_string(),
                        "—".to_string(),
                        "—".to_string(),
                        "—".to_string(),
                    ]);
                }
                let c = &res["counts"];
                let note = format!(
                    "Notes: +{} / -{} / {} SHA-256 modified / {} unchanged. Directed edges: +{} / -{} / {} persisted.",
                    c["added_notes"],
                    c["removed_notes"],
                    c["modified_notes"],
                    c["unchanged_notes"],
                    c["added_edges"],
                    c["removed_edges"],
                    c["persisted_edges"]
                );
                res["latex"] = json!(format_latex_table(
                    &format!(
                        "Snapshot structural diff: {} to {}.",
                        ia["name"].as_str().unwrap_or(""),
                        ib["name"].as_str().unwrap_or("")
                    ),
                    "tab:vault-diff",
                    &["Node", "PR (base)", "PR (upd)", "Delta PR", "Delta k_in", "Delta k_out"],
                    "lrrrrr",
                    &tex_rows,
                    &note,
                )?);
                let canon = canonical_result_for("vault-diff", &res)?;
                res["trace"] = self.build_provenance_trace(
                    "vault-diff",
                    &[ia, ib],
                    json!({}),
                    &canon,
                    None,
                )?;
                Ok(res)
            }
            "import-graph" => {
                let fmt = data
                    .get("format")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .trim()
                    .to_lowercase();
                let text = clean_json_str(data.get("text"), 16_000_000)?;
                let preview = data.get("preview").and_then(Value::as_bool).unwrap_or(false);
                let la = data
                    .get("link_authors")
                    .and_then(Value::as_bool)
                    .unwrap_or(true);
                let lv = data
                    .get("link_venues")
                    .and_then(Value::as_bool)
                    .unwrap_or(true);
                let lk = data
                    .get("link_keywords")
                    .and_then(Value::as_bool)
                    .unwrap_or(true);
                let parsed = match fmt.as_str() {
                    "bibtex" => parse_bibtex(&text, la, lv, lk)?,
                    "ris" => parse_ris(&text, la, lv, lk)?,
                    "graphml" => parse_graphml(&text)?,
                    "jsonld" => parse_jsonld(&text)?,
                    "csv" => parse_edgelist_csv(&text)?,
                    _ => {
                        return Err(AppError::input(
                            "Supported formats: bibtex, ris, graphml, jsonld, csv.",
                        ))
                    }
                };
                let notes = parsed["notes"].as_array().unwrap();
                let mut meta = parsed.as_object().cloned().unwrap();
                meta.remove("notes");
                if preview {
                    let samples: Vec<Value> = notes
                        .iter()
                        .take(12)
                        .map(|n| n["title"].clone())
                        .collect();
                    return Ok(json!({
                        "ok": true,
                        "format": fmt,
                        "note_count": notes.len(),
                        "sample_titles": samples,
                        "meta": meta,
                    }));
                }
                let raw_name = clean_json_str(data.get("name"), 120)?.trim().to_string();
                let name = if raw_name.is_empty() {
                    format!("Imported {} graph", fmt.to_uppercase())
                } else {
                    raw_name
                };
                let mut created = self.create_vault(&name, notes, "imported")?;
                created["available"] = json!(true);
                created["count"] = json!(notes.len());
                Ok(json!({"brain": created, "meta": meta}))
            }
            "export-graph" => {
                let item = self.get_vault(data["id"].as_str().unwrap_or(""))?;
                let fmt = data
                    .get("format")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .trim()
                    .to_lowercase();
                export_vault(
                    Path::new(item["root"].as_str().unwrap_or("")),
                    item["name"].as_str().unwrap_or("vault"),
                    &fmt,
                )
            }
            _ => self.dispatch_research_locked(op, data),
        }
    }
}
