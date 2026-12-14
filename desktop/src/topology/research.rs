use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::path::Path;

use serde_json::{json, Value};

use crate::link_model::{
    block_model_bic, far_pairs, merged_if_all_glued, mutual_best, not_keys, note_links, one_to_one,
};
use crate::pushout::join_notes_from_private;
use crate::require;
use crate::tfidf::{
    contributions, cosine, cosine_with_zero_kind, note_docs_ablated, parse_extra_stopwords, tfidf,
    SparseVec,
};
use crate::util::{casefold, py_fmean, py_fsum, py_round, AppError, AppResult};
use super::*;

pub fn neighborhood_bfs(
    adj: &[BTreeSet<usize>],
    names: &[String],
    seed: usize,
    hops: usize,
    limit: usize,
) -> (Vec<usize>, usize, bool) {
    let mut visited: HashSet<usize> = HashSet::new();
    visited.insert(seed);
    let mut selected = vec![seed];
    let mut frontier = vec![seed];
    let mut total_reachable = 1usize;

    for _ in 0..hops {
        let mut layer: HashSet<usize> = HashSet::new();
        for &u in &frontier {
            for &v in &adj[u] {
                if !visited.contains(&v) {
                    layer.insert(v);
                }
            }
        }
        if layer.is_empty() {
            break;
        }
        let mut ordered: Vec<usize> = layer.into_iter().collect();
        ordered.sort_by(|&a, &b| {
            adj[b]
                .len()
                .cmp(&adj[a].len())
                .then_with(|| casefold(&names[a]).cmp(&casefold(&names[b])))
                .then_with(|| a.cmp(&b))
        });
        for &v in &ordered {
            visited.insert(v);
        }
        total_reachable += ordered.len();
        if selected.len() < limit {
            let take = (limit - selected.len()).min(ordered.len());
            selected.extend_from_slice(&ordered[..take]);
        }
        frontier = ordered;
    }
    selected.sort_unstable();
    (selected, total_reachable, total_reachable > limit)
}

pub fn study_research(
    home: &Path,
    file: &str,
    root_a: &Path,
    root_b: &Path,
    focus: Option<&Value>,
    hops: usize,
    strip_links: bool,
    strip_code: bool,
    include_frontmatter: bool,
    extra_stopwords: &str,
    alpha_sweep: bool,
) -> AppResult<Value> {
    require!(
        (1..=3).contains(&hops),
        "Choose between 1 and 3 steps out."
    );
    let extra_sw = parse_extra_stopwords(extra_stopwords);
    let (g, an, bn) = join_notes_from_private(home, file)?;
    require!(
        g["a"]["root"].as_str() == Some(&root_a.to_string_lossy())
            && g["b"]["root"].as_str() == Some(&root_b.to_string_lossy()),
        "Reopen this comparison."
    );
    let ai: HashMap<&str, usize> = an.iter().enumerate().map(|(i, k)| (k.as_str(), i)).collect();
    let bi: HashMap<&str, usize> = bn.iter().enumerate().map(|(i, k)| (k.as_str(), i)).collect();
    let mut match_map: HashMap<String, String> = HashMap::new();
    if let Some(marr) = g["matches"].as_array() {
        for x in marr {
            let ka = x["a"].as_str().unwrap_or("");
            let kb = x["b"].as_str().unwrap_or("");
            if ka.starts_with("note:") && kb.starts_with("note:") {
                match_map.insert(kb.to_string(), ka.to_string());
            }
        }
    }

    let mut ids: HashMap<(&str, String), usize> = HashMap::new();
    let mut full_names: Vec<String> = Vec::new();
    let mut full_groups: Vec<String> = Vec::new();
    let mut full_refs: Vec<Value> = Vec::new();

    for (side, keys_map) in [("a", &ai), ("b", &bi)] {
        let nodes_obj = g[side]["nodes"].as_object().unwrap();
        for (key, node) in nodes_obj {
            if node["kind"].as_str() != Some("note") {
                continue;
            }
            if side == "b" {
                if let Some(ma) = match_map.get(key) {
                    let j = ids[&("a", ma.clone())];
                    ids.insert((side, key.clone()), j);
                    full_groups[j] = "shared".to_string();
                    full_refs[j]["b"] = json!(keys_map[key.as_str()]);
                    continue;
                }
            }
            let idx = full_names.len();
            ids.insert((side, key.clone()), idx);
            let title = node
                .get("title_field")
                .and_then(|v| v.as_str())
                .filter(|s| !s.is_empty())
                .or_else(|| node["label"].as_str())
                .unwrap_or("")
                .to_string();
            full_names.push(title);
            full_groups.push(side.to_string());
            full_refs.push(if side == "a" {
                json!({"a": keys_map[key.as_str()], "b": Value::Null})
            } else {
                json!({"a": Value::Null, "b": keys_map[key.as_str()]})
            });
        }
    }

    let total_n = full_names.len();
    let mut full_arrows: BTreeSet<(usize, usize)> = BTreeSet::new();
    for side in ["a", "b"] {
        if let Some(earr) = g[side]["edges"].as_array() {
            for e in earr {
                if e[2].as_str() != Some("links_to") {
                    continue;
                }
                let u = e[0].as_str().unwrap_or("");
                let v = e[1].as_str().unwrap_or("");
                if let (Some(&i), Some(&j)) = (
                    ids.get(&(side, u.to_string())),
                    ids.get(&(side, v.to_string())),
                ) {
                    if i != j {
                        full_arrows.insert((i, j));
                    }
                }
            }
        }
    }
    let mut full_undir: BTreeSet<(usize, usize)> = full_arrows
        .iter()
        .map(|&(i, j)| (i.min(j), i.max(j)))
        .collect();
    if let Some(larr) = g["links"].as_array() {
        for l in larr {
            let u = l[0].as_str().unwrap_or("");
            let v = l[1].as_str().unwrap_or("");
            if let (Some(&i), Some(&j)) = (
                ids.get(&("a", u.to_string())),
                ids.get(&("b", v.to_string())),
            ) {
                if i != j {
                    full_undir.insert((i.min(j), i.max(j)));
                }
            }
        }
    }
    let mut full_adj = vec![BTreeSet::new(); total_n];
    for &(i, j) in &full_undir {
        full_adj[i].insert(j);
        full_adj[j].insert(i);
    }

    let (selected, remap, scope): (Vec<usize>, HashMap<usize, usize>, Value) = if let Some(foc) =
        focus.filter(|v| !v.is_null())
    {
        let side = foc["side"]
            .as_str()
            .filter(|&s| s == "a" || s == "b")
            .ok_or_else(|| AppError::input("Choose a valid topic to focus on."))?;
        let idx = foc["index"]
            .as_u64()
            .ok_or_else(|| AppError::input("Choose a valid topic to focus on."))?
            as usize;
        let keys = if side == "a" { &an } else { &bn };
        require!(
            idx < keys.len() && ids.contains_key(&(side, keys[idx].clone())),
            "That topic is not in this comparison."
        );
        let seed = ids[&(side, keys[idx].clone())];
        let (sel, reach, truncated) = neighborhood_bfs(&full_adj, &full_names, seed, hops, 48);
        require!(
            sel.len() >= 2,
            "Only one topic is within {} {} of “{}”. Pick a connected topic.",
            hops,
            if hops == 1 { "step" } else { "steps" },
            full_names[seed]
        );
        let rm: HashMap<usize, usize> = sel.iter().enumerate().map(|(ni, &oi)| (oi, ni)).collect();
        let sc = json!({
            "kind": "neighborhood",
            "seed": full_names[seed],
            "seed_index": rm[&seed],
            "focus": {"side": side, "index": idx},
            "hops": hops,
            "included": sel.len(),
            "total": total_n,
            "reachable": reach,
            "truncated": truncated,
        });
        (sel, rm, sc)
    } else {
        require!(
            total_n <= 48,
            "This comparison has {} joined topics. Exact loop filtration and 1,000-draw permutation separation are bounded at 48 topics. Focus on a 1–3 hop neighborhood (up to 48 topics); no topics were silently dropped.",
            total_n
        );
        require!(total_n >= 2, "At least two joined topics are required.");
        let sel: Vec<usize> = (0..total_n).collect();
        let rm: HashMap<usize, usize> = sel.iter().map(|&i| (i, i)).collect();
        let sc = json!({
            "kind": "full",
            "included": total_n,
            "total": total_n,
            "truncated": false,
        });
        (sel, rm, sc)
    };

    let n = selected.len();
    let names: Vec<String> = selected.iter().map(|&i| full_names[i].clone()).collect();
    let groups: Vec<String> = selected.iter().map(|&i| full_groups[i].clone()).collect();
    let node_refs: Vec<Value> = selected.iter().map(|&i| full_refs[i].clone()).collect();
    let arrows: Vec<(usize, usize)> = full_arrows
        .iter()
        .filter_map(|&(i, j)| Some((*remap.get(&i)?, *remap.get(&j)?)))
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect();
    let undirected: Vec<(usize, usize)> = full_undir
        .iter()
        .filter_map(|&(i, j)| {
            let ri = *remap.get(&i)?;
            let rj = *remap.get(&j)?;
            Some((ri.min(rj), ri.max(rj)))
        })
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect();

    let mut adj: BTreeMap<usize, BTreeSet<usize>> = (0..n).map(|i| (i, BTreeSet::new())).collect();
    for &(i, j) in &undirected {
        adj.get_mut(&i).unwrap().insert(j);
        adj.get_mut(&j).unwrap().insert(i);
    }

    let mut docs = Vec::new();
    let mut doc_indices = Vec::new();
    for (side, root) in [("a", root_a), ("b", root_b)] {
        let (keys, _, toks) = note_docs_ablated(
            root,
            strip_links,
            strip_code,
            include_frontmatter,
            &extra_sw,
        )?;
        for k in keys {
            doc_indices.push(ids[&(side, k)]);
        }
        docs.extend(toks);
    }

    let mut full_vectors: Vec<SparseVec> = vec![SparseVec::new(); total_n];
    for (i, vec) in doc_indices.into_iter().zip(tfidf(&docs).1) {
        for (term, w) in vec {
            *full_vectors[i].entry(term).or_default() += w;
        }
    }
    let mut vectors: Vec<SparseVec> = selected
        .iter()
        .map(|&i| full_vectors[i].clone())
        .collect();
    for vec in &mut vectors {
        let norm = py_fsum(vec.values().map(|&c| c * c)).sqrt();
        if norm > 0.0 {
            for val in vec.values_mut() {
                *val /= norm;
            }
        }
    }

    let mut structure: BTreeMap<(usize, usize), f64> = BTreeMap::new();
    let mut text_sim: BTreeMap<(usize, usize), f64> = BTreeMap::new();
    let mut text_int_zeros: HashSet<(usize, usize)> = HashSet::new();
    let mut pairs_json = Vec::new();
    let mut examples_json = Vec::new();
    let mut sq_diffs = Vec::new();

    for i in 0..n {
        for j in (i + 1)..n {
            let inter = adj[&i].intersection(&adj[&j]).count();
            let uni = adj[&i].union(&adj[&j]).count().max(1);
            let st_val = (inter as f64) / (uni as f64);
            let (raw_tx, tx_iz) = cosine_with_zero_kind(&vectors[i], &vectors[j]);
            let tx_val = raw_tx.min(1.0);
            structure.insert((i, j), st_val);
            text_sim.insert((i, j), tx_val);
            if tx_iz {
                text_int_zeros.insert((i, j));
            }
            sq_diffs.push((st_val - tx_val).powi(2));
            let tx_json = if tx_iz { json!(0) } else { json!(tx_val) };
            pairs_json.push(json!([i, j, st_val, tx_json]));
            let ex_terms: Vec<String> = contributions(&vectors[i], &vectors[j])
                .into_iter()
                .take(5)
                .map(|(t, _)| t)
                .collect();
            examples_json.push(json!(ex_terms));
        }
    }

    let raw_struct = topology(n, &structure)?;
    let raw_text = topology_with_int_zeros(n, &text_sim, &text_int_zeros)?;
    let bars_s = parse_bars(&raw_struct["bars"]);
    let bars_t = parse_bars(&raw_text["bars"]);
    let mean_s = raw_struct["mean"].as_f64().unwrap_or(0.0);
    let mean_t = raw_text["mean"].as_f64().unwrap_or(0.0);
    let cent_s: Vec<(f64, f64)> = bars_s.iter().map(|&(x, y)| (x + mean_s, y + mean_s)).collect();
    let cent_t: Vec<(f64, f64)> = bars_t.iter().map(|&(x, y)| (x + mean_t, y + mean_t)).collect();
    let native_bn = bottleneck(&bars_s, &bars_t);
    let centered_bn = bottleneck(&cent_s, &cent_t);

    let mut sep_rows = Vec::new();
    for side in ["a", "shared", "b"] {
        let cohort: Vec<usize> = groups
            .iter()
            .enumerate()
            .filter(|(_, g)| g.as_str() == side)
            .map(|(i, _)| i)
            .collect();
        sep_rows.push(json!({
            "group": side,
            "count": cohort.len(),
            "results": [
                separation(&structure, n, &cohort, 1000),
                separation(&text_sim, n, &cohort, 1000),
            ],
        }));
    }

    let burn = burning_number(&adj, 40_000)?;
    let bic = if !undirected.is_empty() {
        let g_one: BTreeMap<usize, u8> = (0..n).map(|i| (i, 0u8)).collect();
        let g_grp: BTreeMap<usize, String> =
            groups.iter().enumerate().map(|(i, g)| (i, g.clone())).collect();
        json!([block_model_bic(&adj, &g_one), block_model_bic(&adj, &g_grp)])
    } else {
        Value::Null
    };

    let alphas: &[f64] = if alpha_sweep {
        &ALPHA_SWEEP_GRID
    } else {
        &ALPHA_DEFAULT_GRID
    };
    let mut scenarios = serde_json::Map::new();
    if !arrows.is_empty() {
        let computed: Vec<(String, Value, Value)> = alphas
            .par_iter()
            .map(|&c| {
                let fwd = spill(n, &arrows, c, false);
                let rev = spill(n, &arrows, c, true);
                (format!("{:.1}", c), fwd, rev)
            })
            .collect();
        for (key, fwd, rev) in computed {
            let sum_f: f64 = fwd["net"]
                .as_array()
                .unwrap()
                .iter()
                .filter_map(Value::as_f64)
                .sum();
            let sum_r: f64 = rev["net"]
                .as_array()
                .unwrap()
                .iter()
                .filter_map(Value::as_f64)
                .sum();
            require!(
                sum_f.abs() <= 1e-9 && sum_r.abs() <= 1e-9,
                "Spillover net conservation invariant violated."
            );
            scenarios.insert(key, json!([fwd, rev]));
        }
    }

    let rms = py_fmean(&sq_diffs).sqrt();
    let rho = concordance(&structure, &text_sim);

    Ok(json!({
        "schema": "callosum-research-math/1",
        "names": names,
        "groups": groups,
        "node_refs": node_refs,
        "scope": scope,
        "strip_links": strip_links,
        "ablation": {
            "strip_links": strip_links,
            "strip_code": strip_code,
            "include_frontmatter": include_frontmatter,
            "extra_stopwords": extra_sw,
            "alpha_sweep": alpha_sweep,
        },
        "arrows": arrows.iter().map(|&(u, v)| json!([u, v])).collect::<Vec<_>>(),
        "edges": undirected.iter().map(|&(u, v)| json!([u, v])).collect::<Vec<_>>(),
        "raw": [raw_struct, raw_text],
        "native": native_bn,
        "centered": centered_bn,
        "pairs": pairs_json,
        "examples": examples_json,
        "rms": rms,
        "rho": rho,
        "separation": sep_rows,
        "burn": burn,
        "bic": bic,
        "scenarios": scenarios,
    }))
}

pub fn calibrate_rule_b(
    home: &Path,
    file: &str,
    root_a: &Path,
    root_b: &Path,
    rate: f64,
    strip_links: bool,
    strip_code: bool,
    include_frontmatter: bool,
    extra_stopwords: &str,
) -> AppResult<Value> {
    require!(
        rate.is_finite() && (0.001..=0.5).contains(&rate),
        "Rule B tail rate must be a finite number between 0.001 and 0.50."
    );
    let extra_sw = parse_extra_stopwords(extra_stopwords);
    let (a_ids, a_titles, a_docs) = note_docs_ablated(
        root_a,
        strip_links,
        strip_code,
        include_frontmatter,
        &extra_sw,
    )?;
    let (b_ids, b_titles, b_docs) = note_docs_ablated(
        root_b,
        strip_links,
        strip_code,
        include_frontmatter,
        &extra_sw,
    )?;
    let out_a = not_keys(root_a, &a_ids)?;
    let out_b = not_keys(root_b, &b_ids)?;

    let mut all_docs = Vec::with_capacity(a_docs.len() + b_docs.len());
    all_docs.extend(a_docs);
    all_docs.extend(b_docs);
    let (_, vecs) = tfidf(&all_docs);
    let (va, vb) = vecs.split_at(a_ids.len());

    let adj_a = note_links(root_a, &a_ids)?;
    let adj_b = note_links(root_b, &b_ids)?;
    let fp_a: Vec<(usize, usize)> = far_pairs(&adj_a)
        .into_iter()
        .filter(|(i, j)| !out_a.contains(i) && !out_a.contains(j))
        .collect();
    let fp_b: Vec<(usize, usize)> = far_pairs(&adj_b)
        .into_iter()
        .filter(|(i, j)| !out_b.contains(i) && !out_b.contains(j))
        .collect();

    let mut null_pairs: Vec<(f64, bool)> = Vec::with_capacity(fp_a.len() + fp_b.len());
    for &(i, j) in &fp_a {
        null_pairs.push(cosine_with_zero_kind(&va[i], &va[j]));
    }
    for &(i, j) in &fp_b {
        null_pairs.push(cosine_with_zero_kind(&vb[i], &vb[j]));
    }
    let need = (1.0 / rate).ceil() as usize;
    require!(
        null_pairs.len() >= need,
        "Rule B at tail rate {} requires at least {} within-vault far-apart pairs (distance >= 3); these vaults contain {} ({} in A, {} in B).",
        rate,
        need,
        null_pairs.len(),
        fp_a.len(),
        fp_b.len()
    );

    null_pairs.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal));
    let null_scores: Vec<f64> = null_pairs.iter().map(|p| p.0).collect();
    let n_null = null_scores.len();
    let nr_idx = |q: f64| -> usize {
        let k = ((q * (n_null as f64)).ceil() as isize - 1).clamp(0, (n_null - 1) as isize);
        k as usize
    };
    let fmt_null = |idx: usize| -> Value {
        let (v, iz) = null_pairs[idx];
        if iz {
            json!(0)
        } else {
            json!(py_round(v, 6))
        }
    };
    let cut_idx = nr_idx(1.0 - rate);
    let cutoff = null_scores[cut_idx];

    let bisect_left = |arr: &[f64], x: f64| -> usize {
        arr.partition_point(|&val| val < x)
    };

    let mut ref_rates = serde_json::Map::new();
    for r_ref in [0.10_f64, 0.05_f64, 0.01_f64] {
        if n_null >= ((1.0_f64 / r_ref).ceil() as usize) {
            let idx_ref = nr_idx(1.0 - r_ref);
            let c_ref = null_scores[idx_ref];
            ref_rates.insert(
                format!("{:.2}", r_ref),
                json!({
                    "cutoff": fmt_null(idx_ref),
                    "null_at_or_above": n_null - bisect_left(&null_scores, c_ref),
                }),
            );
        }
    }

    let (g, an, bn) = join_notes_from_private(home, file)?;
    require!(
        g["a"]["root"].as_str() == Some(&root_a.to_string_lossy())
            && g["b"]["root"].as_str() == Some(&root_b.to_string_lossy()),
        "This comparison file does not match the selected vault order. Refresh first."
    );
    let glued: HashSet<(String, String)> = g["matches"]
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
    let ai_map: HashMap<&str, usize> = an.iter().enumerate().map(|(i, k)| (k.as_str(), i)).collect();
    let bi_map: HashMap<&str, usize> = bn.iter().enumerate().map(|(i, k)| (k.as_str(), i)).collect();
    require!(
        a_ids.iter().all(|k| ai_map.contains_key(k.as_str()))
            && b_ids.iter().all(|k| bi_map.contains_key(k.as_str())),
        "Vault files changed since this comparison was computed. Refresh first."
    );

    let mut eligible_count = 0usize;
    let mut passed_tuples: Vec<(usize, usize, f64)> = Vec::new();
    let mut proposals: Vec<(usize, usize, Value)> = Vec::new();

    for (i, nid_a) in a_ids.iter().enumerate() {
        if out_a.contains(&i) {
            continue;
        }
        for (j, nid_b) in b_ids.iter().enumerate() {
            if out_b.contains(&j) {
                continue;
            }
            let s = cosine(&va[i], &vb[j]).min(1.0);
            eligible_count += 1;
            if s >= cutoff {
                passed_tuples.push((i, j, s));
                let ge = n_null - bisect_left(&null_scores, s);
                let p_emp = ((1 + ge) as f64) / ((1 + n_null) as f64);
                let top_words: Vec<String> = contributions(&va[i], &vb[j])
                    .into_iter()
                    .take(5)
                    .map(|(t, _)| t)
                    .collect();
                proposals.push((
                    i,
                    j,
                    json!({
                        "a": ai_map[nid_a.as_str()],
                        "b": bi_map[nid_b.as_str()],
                        "a_key": nid_a,
                        "b_key": nid_b,
                        "a_title": a_titles[i],
                        "b_title": b_titles[j],
                        "score": py_round(s, 6),
                        "p_null": py_round(p_emp, 6),
                        "already_glued": glued.contains(&(nid_a.clone(), nid_b.clone())),
                        "words": top_words,
                    }),
                ));
            }
        }
    }

    proposals.sort_by(|a, b| {
        let sa = a.2["score"].as_f64().unwrap_or(0.0);
        let sb = b.2["score"].as_f64().unwrap_or(0.0);
        sb.partial_cmp(&sa)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| {
                casefold(a.2["a_title"].as_str().unwrap_or(""))
                    .cmp(&casefold(b.2["a_title"].as_str().unwrap_or("")))
            })
            .then_with(|| {
                casefold(a.2["b_title"].as_str().unwrap_or(""))
                    .cmp(&casefold(b.2["b_title"].as_str().unwrap_or("")))
            })
    });

    let m_1to1 = one_to_one(&passed_tuples);
    let m_mutual = mutual_best(&passed_tuples);
    let collapse = merged_if_all_glued(&passed_tuples);
    let one_set: HashSet<(usize, usize)> = m_1to1.iter().map(|&(i, j, _)| (i, j)).collect();
    let mut_set: HashSet<(usize, usize)> = m_mutual.iter().map(|&(i, j, _)| (i, j)).collect();

    let total_passed = proposals.len();
    let novel_unmatched = proposals
        .iter()
        .filter(|(_, _, p)| !p["already_glued"].as_bool().unwrap_or(false))
        .count();

    let final_props: Vec<Value> = proposals
        .into_iter()
        .take(120)
        .map(|(ia, ib, mut p)| {
            if let Some(obj) = p.as_object_mut() {
                obj.insert("in_one_to_one".to_string(), json!(one_set.contains(&(ia, ib))));
                obj.insert("is_mutual_best".to_string(), json!(mut_set.contains(&(ia, ib))));
            }
            p
        })
        .collect();

    Ok(json!({
        "rate": rate,
        "cutoff": fmt_null(cut_idx),
        "null_distribution": {
            "far_pairs_a": fp_a.len(),
            "far_pairs_b": fp_b.len(),
            "far_pairs_total": n_null,
            "unkeyed_excluded_a": out_a.len(),
            "unkeyed_excluded_b": out_b.len(),
            "null_min": fmt_null(0),
            "null_median": fmt_null(nr_idx(0.5)),
            "null_p90": fmt_null(nr_idx(0.9)),
            "null_max": fmt_null(n_null - 1),
            "null_at_or_above_cutoff": n_null - bisect_left(&null_scores, cutoff),
            "reference_rates": ref_rates,
        },
        "cross_vault": {
            "eligible_pairs": eligible_count,
            "passed_cutoff": total_passed,
            "novel_unmatched": novel_unmatched,
            "one_to_one_matching": m_1to1.len(),
            "mutual_best": m_mutual.len(),
            "if_all_glued": collapse,
        },
        "proposals": final_props,
        "ablation": {
            "strip_links": strip_links,
            "strip_code": strip_code,
            "include_frontmatter": include_frontmatter,
            "extra_stopwords": extra_sw,
        },
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_topology_cycle_and_burning_number() {
        // 4-cycle has 1 H_1 bar: born when 4th cycle edge enters (-0.8), killed when diagonal chord enters (-0.2)
        let mut sim = BTreeMap::new();
        sim.insert((0, 1), 0.9);
        sim.insert((1, 2), 0.9);
        sim.insert((2, 3), 0.9);
        sim.insert((0, 3), 0.8);
        sim.insert((0, 2), 0.2);
        sim.insert((1, 3), 0.1);
        let top = topology(4, &sim).unwrap();
        let bars = parse_bars(&top["bars"]);
        assert_eq!(bars, vec![(-0.8, -0.2)]);
        assert!((bottleneck(&bars, &[]) - 0.3).abs() < 1e-12);

        // Path of 10 has b(P_10) = ceil(sqrt(10)) = 4
        let mut path10: BTreeMap<usize, BTreeSet<usize>> = BTreeMap::new();
        for i in 0..10 {
            let mut s = BTreeSet::new();
            if i > 0 {
                s.insert(i - 1);
            }
            if i + 1 < 10 {
                s.insert(i + 1);
            }
            path10.insert(i, s);
        }
        let b = burning_number(&path10, 40_000).unwrap();
        assert_eq!(b["exact"].as_bool(), Some(true));
        assert_eq!(b["b"].as_u64(), Some(4));
    }
}
