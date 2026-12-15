use std::path::Path;

use serde_json::{json, Value};

use crate::diagnostics::{analyze_vault, diff_vaults, DESKTOP_BETWEENNESS_MAX_N};
use crate::io_formats::format_latex_table;
use crate::repro::{
    build_repro_capsule, canonical_marks_for_pair, canonical_result_for,
    code_manifest, materialize_vault_tree,
    run_live_selftests, verify_repro_capsule, REPRO_CAPSULE_SCHEMA, TRACE_SCHEMA,
};
use crate::require;
use crate::topology::{calibrate_rule_b, study_research};
use crate::util::{
    clean_json_str, read_json_or, uid_hex8, AppError, AppResult,
};
use super::*;

impl DesktopStudio {
    pub(super) fn dispatch_research_locked(&self, op: &str, data: &Value) -> AppResult<Value> {
        match op {
            "methods-research" => {
                let (home, ra, rb, ia, ib) = self.pair_paths(data)?;
                let file = data["file"].as_str().unwrap_or("");
                self.verify_pair_inputs(&home, file, &ra, &rb)?;
                let hops = data
                    .get("hops")
                    .and_then(Value::as_u64)
                    .map(|x| x as usize)
                    .unwrap_or(2);
                let strip_links = data
                    .get("strip_links")
                    .and_then(Value::as_bool)
                    .unwrap_or(true);
                let strip_code = data
                    .get("strip_code")
                    .and_then(Value::as_bool)
                    .unwrap_or(true);
                let include_fm = data
                    .get("include_frontmatter")
                    .and_then(Value::as_bool)
                    .unwrap_or(false);
                let extra_sw = clean_json_str(data.get("extra_stopwords"), 1000)?;
                let alpha_sweep = data
                    .get("alpha_sweep")
                    .and_then(Value::as_bool)
                    .unwrap_or(true);

                let mut res = study_research(
                    &home,
                    file,
                    &ra,
                    &rb,
                    data.get("focus"),
                    hops,
                    strip_links,
                    strip_code,
                    include_fm,
                    &extra_sw,
                    alpha_sweep,
                )?;
                self.verify_pair_inputs(&home, file, &ra, &rb)?;
                let (_, marks_sha) = canonical_marks_for_pair(&home, &ra, &rb)?;
                let canon = canonical_result_for("topology-and-spillover", &res)?;
                let params = json!({"scope": res["scope"], "ablation": res["ablation"]});
                res["trace"] = self.build_provenance_trace(
                    "topology-and-spillover",
                    &[ia, ib],
                    params,
                    &canon,
                    Some(marks_sha),
                )?;
                Ok(res)
            }
            "rule-b" => {
                let (home, ra, rb, ia, ib) = self.pair_paths(data)?;
                let file = data["file"].as_str().unwrap_or("");
                self.verify_pair_inputs(&home, file, &ra, &rb)?;
                if data.get("rate").is_some_and(Value::is_boolean) {
                    return Err(AppError::input(
                        "Rule B tail rate must be a finite number between 0.001 and 0.50.",
                    ));
                }
                let rate = match data.get("rate") {
                    None | Some(Value::Null) => 0.05,
                    Some(Value::Number(n)) => n.as_f64().unwrap_or(f64::NAN),
                    Some(Value::String(s)) => s.parse::<f64>().unwrap_or(f64::NAN),
                    _ => f64::NAN,
                };
                let strip_links = data
                    .get("strip_links")
                    .and_then(Value::as_bool)
                    .unwrap_or(true);
                let strip_code = data
                    .get("strip_code")
                    .and_then(Value::as_bool)
                    .unwrap_or(true);
                let include_fm = data
                    .get("include_frontmatter")
                    .and_then(Value::as_bool)
                    .unwrap_or(false);
                let extra_sw = clean_json_str(data.get("extra_stopwords"), 1000)?;
                let mut res = calibrate_rule_b(
                    &home,
                    file,
                    &ra,
                    &rb,
                    rate,
                    strip_links,
                    strip_code,
                    include_fm,
                    &extra_sw,
                )?;

                let mut tex_rows: Vec<Vec<String>> = res["proposals"]
                    .as_array()
                    .unwrap()
                    .iter()
                    .take(20)
                    .map(|p| {
                        let terms: Vec<&str> = p["words"]
                            .as_array()
                            .map(|a| a.iter().take(3).filter_map(Value::as_str).collect())
                            .unwrap_or_default();
                        vec![
                            p["a_title"].as_str().unwrap_or("").to_string(),
                            p["b_title"].as_str().unwrap_or("").to_string(),
                            format!("{:.4}", p["score"].as_f64().unwrap_or(0.0)),
                            format!("{:.4}", p["p_null"].as_f64().unwrap_or(0.0)),
                            if p["in_one_to_one"].as_bool().unwrap_or(false) { "yes".to_string() } else { "no".to_string() },
                            if p["is_mutual_best"].as_bool().unwrap_or(false) { "yes".to_string() } else { "no".to_string() },
                            if terms.is_empty() { "—".to_string() } else { terms.join(", ") },
                        ]
                    })
                    .collect();
                if tex_rows.is_empty() {
                    tex_rows.push(vec![
                        "(No pairs above cutoff)".to_string(),
                        "—".to_string(),
                        "—".to_string(),
                        "—".to_string(),
                        "—".to_string(),
                        "—".to_string(),
                        "—".to_string(),
                    ]);
                }
                let nd = &res["null_distribution"];
                let note = format!(
                    "Calibrated on {} within-vault pairs at link distance >= 3 ({} in {}, {} in {}); reads zero cross-vault scores.",
                    nd["far_pairs_total"],
                    nd["far_pairs_a"],
                    ia["name"].as_str().unwrap_or(""),
                    nd["far_pairs_b"],
                    ib["name"].as_str().unwrap_or("")
                );
                res["latex"] = json!(format_latex_table(
                    &format!(
                        "Rule B within-vault null-calibrated TF-IDF proposals at tail rate r = {} (cutoff = {:.4}).",
                        rate,
                        res["cutoff"].as_f64().unwrap_or(0.0)
                    ),
                    "tab:rule-b",
                    &["Vault A note", "Vault B note", "TF-IDF cos", "p_null", "1-to-1", "Mutual", "Top terms"],
                    "llrrccc",
                    &tex_rows,
                    &note,
                )?);

                let (_, marks_sha) = canonical_marks_for_pair(&home, &ra, &rb)?;
                let canon = canonical_result_for("rule-b-calibration", &res)?;
                let params = json!({"rate": rate, "ablation": res["ablation"]});
                res["trace"] = self.build_provenance_trace(
                    "rule-b-calibration",
                    &[ia, ib],
                    params,
                    &canon,
                    Some(marks_sha),
                )?;
                Ok(res)
            }

            // Blinded evaluation
            "blind-sessions" => Ok(json!(self.blind.list_sessions()?)),
            "blind-get" => self.blind.public_view(data["id"].as_str().unwrap_or("")),
            "blind-create" => {
                let (home, ra, rb, ia, ib) = self.pair_paths(data)?;
                let file = data["file"].as_str().unwrap_or("");
                self.verify_pair_inputs(&home, file, &ra, &rb)?;
                let need_connect = data.get("comparator").and_then(Value::as_str) == Some("link_model");
                let key = (
                    ia["id"].as_str().unwrap_or("").to_string(),
                    ib["id"].as_str().unwrap_or("").to_string(),
                );
                let cached = self.last_analyzed.lock().ok().and_then(|c| c.get(&key).cloned());
                let analyzed = match cached {
                    Some(a)
                        if a["file"].as_str() == Some(file)
                            && (!need_connect || !a["connect"].is_null()) =>
                    {
                        a
                    }
                    _ => self.analyze_pair(&json!({
                        "a": ia["id"],
                        "b": ib["id"],
                        "file": file,
                        "mode": if need_connect { "connect" } else { "compare" },
                    }))?,
                };
                self.blind.create_session(
                    &home,
                    analyzed["file"].as_str().unwrap_or(file),
                    &ra,
                    &rb,
                    (
                        ia["name"].as_str().unwrap_or("Vault A"),
                        ib["name"].as_str().unwrap_or("Vault B"),
                    ),
                    &analyzed,
                    data,
                )
            }
            "blind-mark" => self.blind.set_mark(
                data["id"].as_str().unwrap_or(""),
                data["code"].as_str().unwrap_or(""),
                data.get("mark").and_then(Value::as_str),
            ),
            "blind-import-md" => self.blind.import_markdown_marks(
                data["id"].as_str().unwrap_or(""),
                data["markdown"].as_str().unwrap_or(""),
            ),
            "blind-unblind" => self.blind.unblind(data["id"].as_str().unwrap_or("")),

            // Reproducibility engine
            "repro-env" => code_manifest(),
            "repro-selftests" => run_live_selftests(),
            "export-capsule" => {
                let kind = data.get("kind").and_then(Value::as_str).unwrap_or("").trim();
                match kind {
                    "diagnostics" => {
                        let item = self.get_vault(data["id"].as_str().unwrap_or(""))?;
                        let root = Path::new(item["root"].as_str().unwrap_or(""));
                        let res = analyze_vault(root, DESKTOP_BETWEENNESS_MAX_N)?;
                        let canon = canonical_result_for(kind, &res)?;
                        build_repro_capsule(
                            kind,
                            &[item],
                            json!({"betweenness_cap": DESKTOP_BETWEENNESS_MAX_N}),
                            &canon,
                            Vec::new(),
                            None,
                        )
                    }
                    "vault-diff" => {
                        let ia = self.get_vault(data["a"].as_str().unwrap_or(""))?;
                        let ib = self.get_vault(data["b"].as_str().unwrap_or(""))?;
                        let res = diff_vaults(
                            Path::new(ia["root"].as_str().unwrap_or("")),
                            Path::new(ib["root"].as_str().unwrap_or("")),
                            DESKTOP_BETWEENNESS_MAX_N,
                        )?;
                        let canon = canonical_result_for(kind, &res)?;
                        build_repro_capsule(kind, &[ia, ib], json!({}), &canon, Vec::new(), None)
                    }
                    "rule-b-calibration" => {
                        let (home, ra, rb, ia, ib) = self.pair_paths(data)?;
                        let file = data["file"].as_str().unwrap_or("");
                        self.verify_pair_inputs(&home, file, &ra, &rb)?;
                        let rate = data.get("rate").and_then(Value::as_f64).unwrap_or(0.05);
                        let res = calibrate_rule_b(
                            &home,
                            file,
                            &ra,
                            &rb,
                            rate,
                            data.get("strip_links").and_then(Value::as_bool).unwrap_or(true),
                            data.get("strip_code").and_then(Value::as_bool).unwrap_or(true),
                            data.get("include_frontmatter").and_then(Value::as_bool).unwrap_or(false),
                            &clean_json_str(data.get("extra_stopwords"), 1000)?,
                        )?;
                        let (marks, _) = canonical_marks_for_pair(&home, &ra, &rb)?;
                        let canon = canonical_result_for(kind, &res)?;
                        build_repro_capsule(
                            kind,
                            &[ia, ib],
                            json!({"rate": rate, "ablation": res["ablation"]}),
                            &canon,
                            marks,
                            None,
                        )
                    }
                    "topology-and-spillover" => {
                        let (home, ra, rb, ia, ib) = self.pair_paths(data)?;
                        let file = data["file"].as_str().unwrap_or("");
                        self.verify_pair_inputs(&home, file, &ra, &rb)?;
                        let res = study_research(
                            &home,
                            file,
                            &ra,
                            &rb,
                            data.get("focus"),
                            data.get("hops").and_then(Value::as_u64).unwrap_or(2) as usize,
                            data.get("strip_links").and_then(Value::as_bool).unwrap_or(true),
                            data.get("strip_code").and_then(Value::as_bool).unwrap_or(true),
                            data.get("include_frontmatter").and_then(Value::as_bool).unwrap_or(false),
                            &clean_json_str(data.get("extra_stopwords"), 1000)?,
                            data.get("alpha_sweep").and_then(Value::as_bool).unwrap_or(true),
                        )?;
                        let (marks, _) = canonical_marks_for_pair(&home, &ra, &rb)?;
                        let canon = canonical_result_for(kind, &res)?;
                        build_repro_capsule(
                            kind,
                            &[ia, ib],
                            json!({"scope": res["scope"], "ablation": res["ablation"]}),
                            &canon,
                            marks,
                            None,
                        )
                    }
                    "blind-eval" => {
                        let pub_v = self.blind.public_view(data["id"].as_str().unwrap_or(""))?;
                        require!(
                            pub_v["status"].as_str() == Some("unblinded"),
                            "Lock marks and unblind the session before exporting a reproducibility capsule."
                        );
                        let ia = self.get_vault(pub_v["vaults"]["a_id"].as_str().unwrap_or(""))?;
                        let ib = self.get_vault(pub_v["vaults"]["b_id"].as_str().unwrap_or(""))?;
                        let (home, ra, rb, _, _) = self.pair_paths(&json!({"a": ia["id"], "b": ib["id"]}))?;
                        let (marks, _) = canonical_marks_for_pair(&home, &ra, &rb)?;
                        let canon = canonical_result_for(kind, &pub_v)?;
                        let mut bmarks = serde_json::Map::new();
                        if let Some(arr) = pub_v["items"].as_array() {
                            for it in arr {
                                if let Some(c) = it["code"].as_str() {
                                    bmarks.insert(c.to_string(), it["mark"].clone());
                                }
                            }
                        }
                        build_repro_capsule(
                            kind,
                            &[ia.clone(), ib.clone()],
                            json!({
                                "protocol": pub_v["protocol"],
                                "vault_a_name": ia["name"],
                                "vault_b_name": ib["name"],
                            }),
                            &canon,
                            marks,
                            Some(Value::Object(bmarks)),
                        )
                    }
                    _ => Err(AppError::input(format!("Unsupported capsule kind: {}", kind))),
                }
            }
            "verify-trace" | "verify-repro" => {
                let raw_val = data.get("doc").or_else(|| data.get("trace")).ok_or_else(|| {
                    AppError::input("Choose a valid Callosum .repro.json capsule or .trace.json file.")
                })?;
                let parsed: Value = if let Some(s) = raw_val.as_str() {
                    serde_json::from_str(s).map_err(|e| {
                        AppError::input(format!("Invalid JSON in reproducibility file: {}", e))
                    })?
                } else {
                    raw_val.clone()
                };
                match parsed["schema"].as_str() {
                    Some(REPRO_CAPSULE_SCHEMA) => verify_repro_capsule(
                        &parsed,
                        data.get("run_controls").and_then(Value::as_bool).unwrap_or(true),
                    ),
                    Some(TRACE_SCHEMA) => self.verify_trace_manifest(
                        &parsed,
                        data.get("reexecute").and_then(Value::as_bool).unwrap_or(true),
                    ),
                    _ => Err(AppError::input(format!(
                        "Expected schema '{}' (.repro.json) or '{}' (.trace.json).",
                        REPRO_CAPSULE_SCHEMA, TRACE_SCHEMA
                    ))),
                }
            }
            "import-capsule-vaults" => {
                let raw_val = data.get("doc").ok_or_else(|| {
                    AppError::input("Choose a valid .repro.json capsule to import vaults from.")
                })?;
                let parsed: Value = if let Some(s) = raw_val.as_str() {
                    serde_json::from_str(s)
                        .map_err(|e| AppError::input(format!("Invalid JSON in capsule file: {}", e)))?
                } else {
                    raw_val.clone()
                };
                require!(
                    parsed["schema"].as_str() == Some(REPRO_CAPSULE_SCHEMA),
                    "Choose a valid .repro.json capsule to import vaults from."
                );
                let ver = verify_repro_capsule(&parsed, false)?;
                require!(
                    ver["inputs_hold"].as_bool() == Some(true),
                    "Capsule embedded vaults failed SHA-256 verification; nothing imported."
                );
                let mut created_list = Vec::new();
                if let Some(arr) = parsed["vaults"].as_array() {
                    for (idx, v) in arr.iter().enumerate() {
                        let vdir = self.root.join("brains").join(uid_hex8());
                        let fmap = v["files"].as_object().unwrap();
                        let fp = materialize_vault_tree(&vdir, fmap, v["tree_sha256"].as_str())?;
                        let fallback = format!("Capsule Vault {}", idx + 1);
                        let vname = v["name"]
                            .as_str()
                            .filter(|s| !s.trim().is_empty())
                            .unwrap_or(&fallback);
                        let mut entry =
                            self.register_vault(&format!("{} (capsule)", vname), &vdir, "imported")?;
                        entry["available"] = json!(true);
                        entry["count"] = json!(fp.files);
                        entry["tree_sha256"] = json!(fp.tree_sha256);
                        created_list.push(entry);
                    }
                }
                Ok(json!({"imported": created_list, "state": self.state()?}))
            }

            // Stage 1 Studies
            "new-question" => {
                let src = data.get("source").and_then(Value::as_str).unwrap_or("");
                if !src.is_empty() {
                    let pins = read_json_or(&self.pins, json!([]))?;
                    let exists = pins
                        .as_array()
                        .is_some_and(|arr| arr.iter().any(|r| r["id"].as_str() == Some(src)));
                    require!(exists, "Select an existing saved pair.");
                }
                self.stage1.create(
                    data["project"].as_str().unwrap_or(""),
                    data.get("lead").and_then(Value::as_str).unwrap_or(""),
                    src,
                )
            }
            "get-question" => self.stage1.get(data["id"].as_str().unwrap_or("")),
            "save-question" => self.stage1.update(data),
            "export" => self.stage1.export(data),
            "literature" => self.stage1.import_counts(data),

            // Stage 2 Tree of Life Cycle + ProMorph
            "lc-list" => Ok(json!(
                self.lifecycle
                    .list_projects(&|qid| self.stage1_lookup(qid))?
            )),
            "lc-get" => self.lifecycle.get_project(
                data["project"].as_str().unwrap_or(""),
                data.get("position")
                    .and_then(Value::as_u64)
                    .map(|p| p as usize),
                &|qid| self.stage1_lookup(qid),
            ),
            "lc-example" => self.lifecycle.load_fictional(&|qid| self.stage1_lookup(qid)),
            "lc-create" => {
                let s1 = data
                    .get("stage1_id")
                    .and_then(Value::as_str)
                    .filter(|s| !s.is_empty())
                    .and_then(|qid| self.stage1_lookup(qid));
                self.lifecycle
                    .create_project(data, s1.as_ref(), &|qid| self.stage1_lookup(qid))
            }
            "lc-record" => self.lifecycle.add_or_revise_step(
                data["project"].as_str().unwrap_or(""),
                data,
                &|qid| self.stage1_lookup(qid),
            ),
            "lc-check" => self.lifecycle.add_check(
                data["project"].as_str().unwrap_or(""),
                data,
                &|qid| self.stage1_lookup(qid),
            ),
            "lc-repro" => self.lifecycle.repro_action(
                data["project"].as_str().unwrap_or(""),
                data,
                None,
                &|qid| self.stage1_lookup(qid),
            ),
            "lc-anchor" => self.lifecycle.anchor_or_checkpoint(
                data["project"].as_str().unwrap_or(""),
                "anchor",
                data,
                &|qid| self.stage1_lookup(qid),
            ),
            "lc-checkpoint" => self.lifecycle.anchor_or_checkpoint(
                data["project"].as_str().unwrap_or(""),
                "checkpoint",
                data,
                &|qid| self.stage1_lookup(qid),
            ),
            "lc-handoff" => self.lifecycle.create_handoff(
                data["project"].as_str().unwrap_or(""),
                data,
                &|qid| self.stage1_lookup(qid),
            ),
            "lc-hold" => self.lifecycle.hold_or_release_handoff(
                data["project"].as_str().unwrap_or(""),
                "hold",
                data,
                &|qid| self.stage1_lookup(qid),
            ),
            "lc-release" => self.lifecycle.hold_or_release_handoff(
                data["project"].as_str().unwrap_or(""),
                "release",
                data,
                &|qid| self.stage1_lookup(qid),
            ),
            "lc-promorph" => self
                .lifecycle
                .promorph_decompose(data, &|qid| self.stage1_lookup(qid)),
            "lc-promorph-roster" => self.lifecycle.export_promorph_roster(
                data["project"].as_str().unwrap_or(""),
                &|qid| self.stage1_lookup(qid),
            ),
            "lc-context-brief" => self.lifecycle.get_context_brief(
                data["project"].as_str().unwrap_or(""),
                data.get("target").and_then(Value::as_str),
                &|qid| self.stage1_lookup(qid),
            ),
            "lc-hygiene" => self.lifecycle.get_context_hygiene(
                data["project"].as_str().unwrap_or(""),
                &|qid| self.stage1_lookup(qid),
            ),
            "lc-export" => self.lifecycle.export_bundle(
                data["project"].as_str().unwrap_or(""),
                data.get("kind").and_then(Value::as_str).unwrap_or("log"),
                data.get("target").and_then(Value::as_str),
                &|qid| self.stage1_lookup(qid),
            ),

            _ => Err(AppError::input(format!("Unknown workspace action: {}", op))),
        }
    }
}
