use std::collections::{HashMap, HashSet};
use std::fs;
use std::path::{Path, PathBuf};

use serde_json::{json, Value};

use crate::io_formats::format_latex_table;
use crate::link_model::not_keys;
use crate::pushout::join_notes_from_private;
use crate::require;
use crate::tfidf::{cosine_with_zero_kind, note_docs_ablated, tfidf};
use crate::topology::calibrate_rule_b;
use crate::util::{
    canonical_sha256, clean_str, now_iso, py_round, read_json_or, save_json_pretty,
    uid_hex8, AppError, AppResult,
};
use crate::vault::{build_vault, note_facts, vault_fingerprint};
use super::*;

pub struct BlindEvalStore {
    dir: PathBuf,
}

impl BlindEvalStore {
    pub fn new(workspace_root: &Path) -> AppResult<Self> {
        let dir = workspace_root.join("blind_eval");
        fs::create_dir_all(&dir)?;
        Ok(Self { dir })
    }

    pub(super) fn path_of(&self, sid: &str) -> AppResult<PathBuf> {
        require!(
            !sid.is_empty() && sid.len() <= 32 && sid.chars().all(|c| c.is_ascii_alphanumeric()),
            "Invalid blind evaluation session identifier."
        );
        Ok(self.dir.join(format!("{}.json", sid)))
    }

    pub fn list_sessions(&self) -> AppResult<Vec<Value>> {
        let mut files: Vec<PathBuf> = fs::read_dir(&self.dir)?
            .filter_map(Result::ok)
            .map(|e| e.path())
            .filter(|p| p.extension().and_then(|s| s.to_str()) == Some("json"))
            .collect();
        files.sort();
        files.reverse();
        let mut out = Vec::new();
        for p in files {
            let d = read_json_or(&p, Value::Null)?;
            if d.is_null() {
                continue;
            }
            let marked_n = d["marks"]
                .as_object()
                .map(|m| {
                    m.values()
                        .filter(|v| v.as_str().is_some_and(|s| VALID_MARKS.contains(&s)))
                        .count()
                })
                .unwrap_or(0);
            let total_items = d["items"].as_array().map(Vec::len).unwrap_or(0);
            let arm_counts = if d["status"].as_str() == Some("unblinded") {
                d["arm_counts"].clone()
            } else {
                json!({"total_items": total_items})
            };
            out.push(json!({
                "id": d["id"],
                "created": d["created"],
                "status": d["status"],
                "unblinded_at": d["unblinded_at"],
                "vaults": d["vaults"],
                "protocol": d["protocol"],
                "protocol_sha256": d["protocol_sha256"],
                "population_sha256": d["population_sha256"],
                "arm_counts": arm_counts,
                "total_items": total_items,
                "marked_items": marked_n,
            }));
        }
        Ok(out)
    }

    pub fn create_session(
        &self,
        home: &Path,
        file: &str,
        root_a: &Path,
        root_b: &Path,
        names: (&str, &str),
        analyzed_result: &Value,
        params: &Value,
    ) -> AppResult<Value> {
        let comparator = params
            .get("comparator")
            .and_then(Value::as_str)
            .unwrap_or("ra");
        let comp_label = comparator_label(comparator).ok_or_else(|| {
            AppError::input("Choose a valid comparator arm (ra, aa, ja, or link_model).")
        })?;
        let bar_mode = params
            .get("bar_mode")
            .and_then(Value::as_str)
            .unwrap_or("fixed");
        require!(
            bar_mode == "fixed" || bar_mode == "rule_b",
            "Choose either fixed or rule_b for the TF-IDF baseline bar."
        );
        let alpha = parse_num_param(params.get("alpha"), 0.05)?;
        require!(
            alpha.is_finite() && (0.001..=0.25).contains(&alpha),
            "Significance level alpha must lie between 0.001 and 0.25."
        );
        let min_marked = parse_pos_int(params.get("min_marked_per_arm"), 3)?;
        let min_curve = parse_pos_int(params.get("min_yes_and_no_for_curve"), 3)?;
        let random_seed = clean_str(
            params
                .get("random_seed")
                .and_then(Value::as_str)
                .unwrap_or("callosum-random-v1"),
            120,
        )?
        .trim()
        .to_string();
        let shuffle_seed = clean_str(
            params
                .get("shuffle_seed")
                .and_then(Value::as_str)
                .unwrap_or("callosum-shuffle-v1"),
            120,
        )?
        .trim()
        .to_string();
        require!(
            !random_seed.is_empty() && !shuffle_seed.is_empty(),
            "Provide non-empty deterministic random_seed and shuffle_seed strings."
        );

        let (a_ids, a_titles, a_docs) = note_docs_ablated(root_a, true, true, false, &[])?;
        let (b_ids, b_titles, b_docs) = note_docs_ablated(root_b, true, true, false, &[])?;
        let out_a = not_keys(root_a, &a_ids)?;
        let out_b = not_keys(root_b, &b_ids)?;
        let mut all_docs = Vec::with_capacity(a_docs.len() + b_docs.len());
        all_docs.extend(a_docs);
        all_docs.extend(b_docs);
        let (_, vecs) = tfidf(&all_docs);
        let (va, vb) = vecs.split_at(a_ids.len());

        let (rb_rate, bar_cutoff): (Option<f64>, f64) = if bar_mode == "rule_b" {
            let r = parse_num_param(params.get("rule_b_rate"), 0.05)?;
            let rb = calibrate_rule_b(home, file, root_a, root_b, r, true, true, false, "")?;
            (Some(r), rb["cutoff"].as_f64().unwrap_or(0.30))
        } else {
            let cut = parse_num_param(params.get("bar_cutoff"), 0.30)?;
            require!(
                cut.is_finite() && (0.01..=0.99).contains(&cut),
                "Fixed TF-IDF cutoff must lie between 0.01 and 0.99."
            );
            (None, cut)
        };

        let (g, an, bn) = join_notes_from_private(home, file)?;
        require!(
            g["a"]["root"].as_str() == Some(&root_a.to_string_lossy())
                && g["b"]["root"].as_str() == Some(&root_b.to_string_lossy()),
            "This comparison file does not match the selected vault order. Refresh first."
        );
        let glued_keys: HashSet<(String, String)> = g["matches"]
            .as_array()
            .map(|arr| {
                arr.iter()
                    .map(|x| {
                        (
                            x["a"].as_str().unwrap_or("").to_string(),
                            x["b"].as_str().unwrap_or("").to_string(),
                        )
                    })
                    .collect()
            })
            .unwrap_or_default();

        let mut comp_lookup: HashMap<(String, String), f64> = HashMap::new();
        if matches!(comparator, "ra" | "aa" | "ja") {
            if let Some(arr) = analyzed_result["scored"].as_array() {
                for s_item in arr {
                    if let (Some(ia), Some(ib)) = (s_item["a"].as_u64(), s_item["b"].as_u64()) {
                        let ka = &an[ia as usize];
                        let kb = &bn[ib as usize];
                        comp_lookup.insert(
                            (ka.clone(), kb.clone()),
                            s_item[comparator].as_f64().unwrap_or(0.0),
                        );
                    }
                }
            }
        } else {
            let conn = &analyzed_result["connect"];
            let items_arr = conn["items"].as_array().filter(|a| !a.is_empty()).ok_or_else(|| {
                AppError::input(
                    "Run the 5-fold link model on this comparison before selecting it as comparator.",
                )
            })?;
            for c_item in items_arr {
                if let (Some(ia), Some(ib)) = (c_item["a"].as_u64(), c_item["b"].as_u64()) {
                    comp_lookup.insert(
                        (an[ia as usize].clone(), bn[ib as usize].clone()),
                        c_item["chance"].as_f64().unwrap_or(0.0),
                    );
                }
            }
        }

        let mut pairs: Vec<(usize, usize, f64, f64)> = Vec::new();
        let mut tfidf_int_zeros: HashSet<(String, String)> = HashSet::new();
        let mut pairs_json = Vec::new();
        for (i, ka) in a_ids.iter().enumerate() {
            if out_a.contains(&i) {
                continue;
            }
            for (j, kb) in b_ids.iter().enumerate() {
                if out_b.contains(&j) || glued_keys.contains(&(ka.clone(), kb.clone())) {
                    continue;
                }
                let ms = py_round(comp_lookup.get(&(ka.clone(), kb.clone())).copied().unwrap_or(0.0), 8);
                let (raw_cos, ts_iz) = cosine_with_zero_kind(&va[i], &vb[j]);
                let ts = py_round(raw_cos.min(1.0), 8);
                if ts_iz {
                    tfidf_int_zeros.insert((ka.clone(), kb.clone()));
                }
                let ts_json = if ts_iz { json!(0) } else { json!(ts) };
                pairs.push((i, j, ms, ts));
                pairs_json.push(json!([i, j, ms, ts_json]));
            }
        }
        require!(
            !pairs.is_empty(),
            "No eligible cross-vault pairs remain after excluding already-matched identities."
        );
        let k_bar = pairs.iter().filter(|p| p.3 >= bar_cutoff).count();
        require!(
            k_bar > 0,
            "Zero cross-vault pairs reach the TF-IDF bar ({:.4}). Lower the bar or increase Rule B tail rate.",
            bar_cutoff
        );

        let (items, arm_counts) = build_arms(
            &a_ids,
            &b_ids,
            &a_titles,
            &b_titles,
            &pairs,
            bar_cutoff,
            &random_seed,
            &shuffle_seed,
        )?;
        require!(
            !items.is_empty(),
            "At k = {}, the comparator top-k and TF-IDF bar lists are identical (0 discordant pairs), so there are no M-only or T-only items to blind-test.",
            k_bar
        );

        let built_a = build_vault(root_a)?;
        let built_b = build_vault(root_b)?;
        let facts_a = note_facts(root_a, &built_a.nodes);
        let facts_b = note_facts(root_b, &built_b.nodes);
        let fp_a = vault_fingerprint(root_a)?;
        let fp_b = vault_fingerprint(root_b)?;

        let protocol = json!({
            "comparator": comparator,
            "comparator_label": comp_label,
            "bar_mode": bar_mode,
            "bar_cutoff": py_round(bar_cutoff, 6),
            "rule_b_rate": rb_rate,
            "random_seed": random_seed,
            "shuffle_seed": shuffle_seed,
            "alpha": alpha,
            "min_marked_per_arm": min_marked,
            "min_yes_and_no_for_curve": min_curve,
            "exclude_already_glued": true,
        });
        let protocol_sha = canonical_sha256(&protocol)?;
        let pop_sha = canonical_sha256(&json!({
            "a_tree": fp_a.tree_sha256,
            "b_tree": fp_b.tree_sha256,
            "pairs": pairs_json,
            "bar": py_round(bar_cutoff, 6),
        }))?;

        let sid = uid_hex8();
        let mut public_items = Vec::with_capacity(items.len());
        let mut secret_key = serde_json::Map::new();
        let mut marks_map = serde_json::Map::new();
        for (idx, it) in items.iter().enumerate() {
            let pos = idx + 1;
            marks_map.insert(it.code.clone(), Value::Null);
            public_items.push(json!({
                "pos": pos,
                "code": it.code,
                "a_key": it.a,
                "b_key": it.b,
                "a_file": &it.a[5..],
                "b_file": &it.b[5..],
                "a_title": it.a_title,
                "b_title": it.b_title,
                "a_excerpt": facts_a.get(&it.a).map(|f| f.x.as_str()).unwrap_or(""),
                "b_excerpt": facts_b.get(&it.b).map(|f| f.x.as_str()).unwrap_or(""),
            }));
            let tfidf_val = if tfidf_int_zeros.contains(&(it.a.clone(), it.b.clone())) {
                json!(0)
            } else {
                json!(it.tfidf)
            };
            secret_key.insert(
                it.code.clone(),
                json!({
                    "arm": it.arm,
                    "a": it.a,
                    "b": it.b,
                    "model": it.model,
                    "tfidf": tfidf_val,
                }),
            );
        }

        let doc = json!({
            "id": sid,
            "created": now_iso(),
            "status": "blinding",
            "unblinded_at": Value::Null,
            "vaults": {
                "a_id": params["a"],
                "b_id": params["b"],
                "a_name": names.0,
                "b_name": names.1,
                "a_fingerprint": fp_a,
                "b_fingerprint": fp_b,
            },
            "protocol": protocol,
            "protocol_sha256": protocol_sha,
            "population_sha256": pop_sha,
            "known_answer_tests": KNOWN_ANSWER_COUNT,
            "arm_counts": arm_counts,
            "items": public_items,
            "marks": marks_map,
            "secret_key": secret_key,
            "evaluation": Value::Null,
        });
        save_json_pretty(&self.path_of(&sid)?, &doc)?;
        self.public_view(&sid)
    }

    pub fn public_view(&self, sid: &str) -> AppResult<Value> {
        let p = self.path_of(sid)?;
        let doc = read_json_or(&p, Value::Null)?;
        require!(!doc.is_null(), "Blind evaluation session not found.");
        let marks = doc["marks"].as_object().unwrap();
        let marked_n = marks
            .values()
            .filter(|v| v.as_str().is_some_and(|s| VALID_MARKS.contains(&s)))
            .count();

        let a_name = doc["vaults"]["a_name"].as_str().unwrap_or("Vault A");
        let b_name = doc["vaults"]["b_name"].as_str().unwrap_or("Vault B");
        let mut md_lines = vec![
            format!("# Callosum: pairs of notes to judge, one from {} and one from {}", a_name, b_name),
            String::new(),
            "Each item is a pair of notes. They come from two ways of finding pairs and from a random draw, shuffled. Nothing here says which way found an item.".to_string(),
            String::new(),
            "After \"Your call:\", write **same** (they are the same thing), **connected**, or **no** (not connected). Leave it blank to skip. Keep each \"## Item\" heading as it is.".to_string(),
            String::new(),
        ];

        let items_arr = doc["items"].as_array().unwrap();
        let mut out_items = Vec::with_capacity(items_arr.len());
        let unblinded = doc["status"].as_str() == Some("unblinded");
        let key_obj = doc["secret_key"].as_object().unwrap();

        for it in items_arr {
            let code = it["code"].as_str().unwrap_or("");
            let mk = marks.get(code).cloned().unwrap_or(Value::Null);
            md_lines.push(format!("## Item {} [{}]", it["pos"], code));
            md_lines.push(String::new());
            md_lines.push(format!(
                "- {}: **{}** (`{}`)",
                a_name,
                it["a_title"].as_str().unwrap_or(""),
                it["a_file"].as_str().unwrap_or("")
            ));
            md_lines.push(format!(
                "- {}: **{}** (`{}`)",
                b_name,
                it["b_title"].as_str().unwrap_or(""),
                it["b_file"].as_str().unwrap_or("")
            ));
            md_lines.push(format!("- **Your call:** {}", mk.as_str().unwrap_or("")));
            md_lines.push(String::new());

            let mut item_copy = it.clone();
            if let Some(obj) = item_copy.as_object_mut() {
                obj.insert("mark".to_string(), mk);
                if unblinded {
                    let kv = &key_obj[code];
                    obj.insert("arm".to_string(), kv["arm"].clone());
                    obj.insert("model_score".to_string(), kv["model"].clone());
                    obj.insert("tfidf_score".to_string(), kv["tfidf"].clone());
                }
            }
            out_items.push(item_copy);
        }

        let mut base = json!({
            "id": doc["id"],
            "created": doc["created"],
            "status": doc["status"],
            "unblinded_at": doc["unblinded_at"],
            "vaults": doc["vaults"],
            "protocol": doc["protocol"],
            "protocol_sha256": doc["protocol_sha256"],
            "population_sha256": doc["population_sha256"],
            "known_answer_tests": doc["known_answer_tests"],
            "total_items": items_arr.len(),
            "marked_items": marked_n,
            "items": out_items,
            "markdown_list": md_lines.join("\n") + "\n",
        });

        if unblinded {
            let obj = base.as_object_mut().unwrap();
            obj.insert("arm_counts".to_string(), doc["arm_counts"].clone());
            obj.insert("evaluation".to_string(), doc["evaluation"].clone());
            let mut counts_exp = serde_json::Map::new();
            counts_exp.insert("protocol_sha256".to_string(), doc["protocol_sha256"].clone());
            counts_exp.insert("population_sha256".to_string(), doc["population_sha256"].clone());
            counts_exp.insert("items".to_string(), json!(items_arr.len()));
            counts_exp.insert("known_answer_tests".to_string(), doc["known_answer_tests"].clone());
            counts_exp.insert("cutoff".to_string(), doc["protocol"]["bar_cutoff"].clone());
            if let Some(ac) = doc["arm_counts"].as_object() {
                for (k, v) in ac {
                    counts_exp.insert(k.clone(), v.clone());
                }
            }
            obj.insert("counts_export".to_string(), Value::Object(counts_exp));
            obj.insert(
                "key_export".to_string(),
                json!({
                    "protocol_sha256": doc["protocol_sha256"],
                    "population_sha256": doc["population_sha256"],
                    "key": doc["secret_key"],
                }),
            );

            let ev = &doc["evaluation"];
            let arms_res = &ev["comparison"]["arms"];
            let mut tex_rows = Vec::new();
            for (arm_k, label) in [
                ("M", "Comparator only (M \\ T)"),
                ("T", "TF-IDF bar only (T \\ M)"),
                ("R", "Random neither (R)"),
            ] {
                let ar = &arms_res[arm_k];
                let rate_str = ar["share_yes"]
                    .as_f64()
                    .map(|s| format!("{:.1}%", 100.0 * s))
                    .unwrap_or_else(|| "—".to_string());
                tex_rows.push(vec![
                    label.to_string(),
                    ar["items"].to_string(),
                    ar["marked"].to_string(),
                    ar["same"].to_string(),
                    ar["connected"].to_string(),
                    ar["no"].to_string(),
                    rate_str,
                ]);
            }
            let pm_str = ev["comparison"]["p_model_higher"]
                .as_f64()
                .map(|p| format!("{:.4}", p))
                .unwrap_or_else(|| "—".to_string());
            let note = format!(
                "k = {} at TF-IDF bar {:.4} ({} concordant pairs excluded from discordant arms). One-sided Fisher exact p (M > T) = {} at alpha = {}. Verdict: {}.",
                doc["arm_counts"]["k"],
                doc["protocol"]["bar_cutoff"].as_f64().unwrap_or(0.3),
                doc["arm_counts"]["on_both_lists"],
                pm_str,
                doc["protocol"]["alpha"],
                ev["comparison"]["verdict"].as_str().unwrap_or("")
            );
            let sid_short = &sid[..sid.len().min(8)];
            let latex = format_latex_table(
                &format!(
                    "Blinded pair evaluation: {} vs. TF-IDF baseline ({} and {}).",
                    doc["protocol"]["comparator_label"].as_str().unwrap_or(""),
                    a_name,
                    b_name
                ),
                &format!("tab:blind-{}", sid_short),
                &["Arm", "Items", "Marked", "Same", "Connected", "No", "Positive rate"],
                "lrrrrrr",
                &tex_rows,
                &note,
            )?;
            obj.insert("latex_export".to_string(), json!(latex));
        }

        Ok(base)
    }

    pub fn set_mark(&self, sid: &str, code: &str, mark: Option<&str>) -> AppResult<Value> {
        let p = self.path_of(sid)?;
        let mut doc = read_json_or(&p, Value::Null)?;
        require!(!doc.is_null(), "Blind evaluation session not found.");
        require!(
            doc["status"].as_str() == Some("blinding"),
            "This evaluation is already unblinded and locked. Start a new session to re-evaluate."
        );
        require!(
            doc["marks"].as_object().is_some_and(|m| m.contains_key(code)),
            "Unknown item code."
        );
        let cleaned = match mark {
            None | Some("") => Value::Null,
            Some(m) if VALID_MARKS.contains(&m) => json!(m),
            Some(_) => return Err(AppError::input("Mark must be 'same', 'connected', 'no', or empty.")),
        };
        doc["marks"][code] = cleaned;
        save_json_pretty(&p, &doc)?;
        self.public_view(sid)
    }

    pub fn import_markdown_marks(&self, sid: &str, md_text: &str) -> AppResult<Value> {
        let p = self.path_of(sid)?;
        let mut doc = read_json_or(&p, Value::Null)?;
        require!(!doc.is_null(), "Blind evaluation session not found.");
        require!(
            doc["status"].as_str() == Some("blinding"),
            "This evaluation is already unblinded and locked."
        );
        let cleaned_md = clean_str(md_text, 2_000_000)?;
        let parsed = parse_markdown_marks(&cleaned_md);
        let secret_keys: HashSet<String> = doc["secret_key"]
            .as_object()
            .unwrap()
            .keys()
            .cloned()
            .collect();
        let parsed_keys: HashSet<String> = parsed.keys().cloned().collect();
        require!(
            parsed_keys == secret_keys,
            "The item codes in this Markdown file do not match this session's blinded list."
        );
        let unclear: Vec<String> = parsed
            .iter()
            .filter(|(_, v)| v.as_deref() == Some("unclear"))
            .map(|(k, _)| k.clone())
            .collect();
        require!(
            unclear.is_empty(),
            "Unrecognized call text on item(s) {}. Use 'same', 'connected', 'no', or leave blank.",
            unclear.iter().take(5).cloned().collect::<Vec<_>>().join(", ")
        );
        let marks_mut = doc["marks"].as_object_mut().unwrap();
        for (k, val) in parsed {
            marks_mut.insert(k, val.map_or(Value::Null, |s| json!(s)));
        }
        save_json_pretty(&p, &doc)?;
        self.public_view(sid)
    }

    pub fn unblind(&self, sid: &str) -> AppResult<Value> {
        let p = self.path_of(sid)?;
        let mut doc = read_json_or(&p, Value::Null)?;
        require!(!doc.is_null(), "Blind evaluation session not found.");
        if doc["status"].as_str() == Some("unblinded") {
            return self.public_view(sid);
        }
        let any_marked = doc["marks"]
            .as_object()
            .unwrap()
            .values()
            .any(|v| v.as_str().is_some_and(|s| VALID_MARKS.contains(&s)));
        require!(
            any_marked,
            "Mark at least one item before unblinding and locking this session."
        );
        let alpha = doc["protocol"]["alpha"].as_f64().unwrap_or(0.05);
        let min_marked = doc["protocol"]["min_marked_per_arm"].as_u64().unwrap_or(3) as usize;
        let min_curve = doc["protocol"]["min_yes_and_no_for_curve"]
            .as_u64()
            .unwrap_or(3) as usize;
        let cutoff = doc["protocol"]["bar_cutoff"].as_f64().unwrap_or(0.30);

        let comp = compare_arms(
            doc["secret_key"].as_object().unwrap(),
            doc["marks"].as_object().unwrap(),
            alpha,
            min_marked,
        );
        let prob = probability_curve(
            doc["secret_key"].as_object().unwrap(),
            doc["marks"].as_object().unwrap(),
            min_curve,
            cutoff,
        );
        doc["status"] = json!("unblinded");
        doc["unblinded_at"] = json!(now_iso());
        doc["evaluation"] = json!({
            "protocol_sha256": doc["protocol_sha256"],
            "population_sha256": doc["population_sha256"],
            "known_answer_tests": doc["known_answer_tests"],
            "comparison": comp,
            "probability": prob,
        });
        save_json_pretty(&p, &doc)?;
        self.public_view(sid)
    }
}

pub(super) fn parse_num_param(v: Option<&Value>, default: f64) -> AppResult<f64> {
    match v {
        None | Some(Value::Null) => Ok(default),
        Some(Value::Bool(_)) => Err(AppError::input("Numeric parameter cannot be boolean.")),
        Some(Value::Number(n)) => n
            .as_f64()
            .ok_or_else(|| AppError::input("Invalid numeric parameter.")),
        Some(Value::String(s)) => s
            .trim()
            .parse::<f64>()
            .map_err(|_| AppError::input("Invalid numeric parameter.")),
        _ => Err(AppError::input("Invalid numeric parameter.")),
    }
}

pub(super) fn parse_pos_int(v: Option<&Value>, default: usize) -> AppResult<usize> {
    let val = match v {
        None | Some(Value::Null) => default as i64,
        Some(Value::Bool(_)) => {
            return Err(AppError::input(
                "Minimum mark thresholds must be positive integers.",
            ))
        }
        Some(Value::Number(n)) => n
            .as_i64()
            .ok_or_else(|| AppError::input("Minimum mark thresholds must be positive integers."))?,
        Some(Value::String(s)) => s
            .trim()
            .parse::<i64>()
            .map_err(|_| AppError::input("Minimum mark thresholds must be positive integers."))?,
        _ => {
            return Err(AppError::input(
                "Minimum mark thresholds must be positive integers.",
            ))
        }
    };
    require!(
        val >= 1,
        "Minimum mark thresholds must be positive integers."
    );
    Ok(val as usize)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_match_blind_known_answers() {
        assert!((fisher_greater(3, 3, 0, 3) - 0.05).abs() < 1e-15);
        assert!((fisher_greater(2, 3, 1, 3) - 0.50).abs() < 1e-15);

        let (fit, _) = logistic_fit_1d(&[0.0, 0.0, 0.0, 1.0, 1.0, 1.0], &[0, 0, 1, 0, 1, 1], 100);
        let (a, b) = fit.unwrap();
        assert!((a - 0.5f64.ln()).abs() < 1e-9);
        assert!((b - 2.0 * 2.0f64.ln()).abs() < 1e-9);
        assert!(logistic_fit_1d(&[0.0, 1.0, 2.0], &[0, 1, 1], 100).0.is_none());

        let txt = "## Item 1 [aaaaaaaa]\n- **Your call:** same\n\n## Item 2 [bbbbbbbb]\n- **Your call:** Connected, loosely\n\n## Item 3 [cccccccc]\n- **Your call:** \n\n## Item 4 [dddddddd]\n- **Your call:** not really\n\n## Item 5 [eeeeeeee]\n- **Your call:** maybe\n";
        let pm = parse_markdown_marks(txt);
        assert_eq!(pm["aaaaaaaa"], Some("same".to_string()));
        assert_eq!(pm["bbbbbbbb"], Some("connected".to_string()));
        assert_eq!(pm["cccccccc"], None);
        assert_eq!(pm["dddddddd"], Some("no".to_string()));
        assert_eq!(pm["eeeeeeee"], Some("unclear".to_string()));
    }
}
