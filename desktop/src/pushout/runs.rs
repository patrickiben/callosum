use std::collections::{BTreeMap, HashMap};
use std::fs::{self};
use std::path::{Path, PathBuf};

use serde_json::{json, Value};

use crate::require;
use crate::tfidf::{cosine, note_docs_ablated, tfidf, THRESHOLD};
use crate::util::{atomic_write, now_iso, sha256_bytes, AppError, AppResult};
use crate::vault::VaultNode;
use super::*;

pub fn scored_pairs(
    p: &Pushout,
    an: &BTreeMap<String, VaultNode>,
    bn: &BTreeMap<String, VaultNode>,
    links: &[(String, String)],
    root_a: &Path,
    root_b: &Path,
) -> AppResult<Vec<Value>> {
    let adj = joined_adjacency(p, links);
    let mut in_b: HashMap<TaggedId, Vec<String>> = HashMap::new();
    for (y, n) in bn {
        if n.kind == "note" {
            in_b.entry(p.find("P", y)).or_default().push(y.clone());
        }
    }

    let (a_ids, _, a_docs) = note_docs_ablated(root_a, false, true, false, &[])?;
    let (b_ids, _, b_docs) = note_docs_ablated(root_b, false, true, false, &[])?;
    let mut all_docs = Vec::with_capacity(a_docs.len() + b_docs.len());
    all_docs.extend(a_docs);
    all_docs.extend(b_docs);
    let (_, vecs) = tfidf(&all_docs);
    let va_map: HashMap<&str, _> = a_ids
        .iter()
        .zip(vecs[..a_ids.len()].iter())
        .map(|(k, v)| (k.as_str(), v))
        .collect();
    let vb_map: HashMap<&str, _> = b_ids
        .iter()
        .zip(vecs[a_ids.len()..].iter())
        .map(|(k, v)| (k.as_str(), v))
        .collect();

    let a_notes: Vec<&String> = an
        .iter()
        .filter(|(_, n)| n.kind == "note")
        .map(|(k, _)| k)
        .collect();

    let mut out: Vec<(f64, String, String, Value)> = a_notes
        .par_iter()
        .flat_map(|x| {
            let cx = p.find("V", x);
            let cands = two_steps(&adj, &cx);
            let mut local = Vec::new();
            for cy in cands {
                let Some(ys) = in_b.get(&cy) else {
                    continue;
                };
                let Some((aa, ra, ja, cn)) = link_scores(&adj, &cx, &cy) else {
                    continue;
                };
                let shared: Vec<Value> = adj[&cx]
                    .intersection(&adj[&cy])
                    .map(|c| {
                        let m = &p.members[c];
                        let ma = m
                            .iter()
                            .filter(|(s, _)| s == "V")
                            .map(|(_, id)| id.clone())
                            .min();
                        let mb = m
                            .iter()
                            .filter(|(s, _)| s == "P")
                            .map(|(_, id)| id.clone())
                            .min();
                        json!({
                            "a": ma,
                            "b": mb,
                            "links": adj[c].len(),
                        })
                    })
                    .collect();
                for y in ys {
                    let sim = match (va_map.get(x.as_str()), vb_map.get(y.as_str())) {
                        (Some(u), Some(v)) => Some(cosine(u, v)),
                        _ => None,
                    };
                    local.push((
                        ra,
                        (*x).clone(),
                        y.clone(),
                        json!({
                            "a": x,
                            "b": y,
                            "ra": ra,
                            "aa": aa,
                            "ja": ja,
                            "cn": cn,
                            "sim": sim,
                            "through": shared,
                        }),
                    ));
                }
            }
            local
        })
        .collect();

    out.sort_by(|x, y| {
        y.0.partial_cmp(&x.0)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| x.1.cmp(&y.1))
            .then_with(|| x.2.cmp(&y.2))
    });
    Ok(out.into_iter().map(|(_, _, _, v)| v).collect())
}

pub fn write_blend_run(
    home: &Path,
    root_a: &Path,
    root_b: &Path,
    stamp: &str,
) -> AppResult<String> {
    let out_dir = home.join("out");
    fs::create_dir_all(&out_dir)?;
    let mp = marks_path(home, root_a, root_b);
    let (marks_map, _) = read_marks_ordered(&mp, root_a, root_b);
    let (same, related, rejected) = split_marks(&marks_map);
    let b = compute_blend(root_a, root_b, &same, &related, &rejected)?;
    let scored = scored_pairs(&b.pushout, &b.an, &b.bn, &b.links, root_a, root_b)?;

    let confirmed_count = b
        .matches
        .iter()
        .filter(|m| {
            m["how"]
                .as_array()
                .is_some_and(|arr| arr.iter().all(|h| h[0].as_str() == Some(CONFIRMED)))
        })
        .count();

    let mut by_kind: BTreeMap<String, usize> = BTreeMap::new();
    for m in &b.matches {
        if let Some(arr) = m["how"].as_array() {
            let ex: Vec<&Value> = arr
                .iter()
                .filter(|h| h[0].as_str() != Some(CONFIRMED))
                .collect();
            let pick = ex.first().copied().unwrap_or(&arr[0]);
            let ha = pick[0].as_str().unwrap_or("");
            let hb = pick[1].as_str().unwrap_or("");
            let label = if ha == hb {
                ha.to_string()
            } else {
                format!("{} = {}", ha, hb)
            };
            *by_kind.entry(label).or_default() += 1;
        }
    }

    let by_dist = |cr: &BTreeMap<(String, String), usize>| -> Value {
        let mut c = [0usize; 4];
        for &d in cr.values() {
            if d <= DEPTH {
                c[d] += 1;
            }
        }
        json!({
            "depth": DEPTH,
            "pairs": cr.len(),
            "by_distance": {
                "0": c[0],
                "1": c[1],
                "2": c[2],
                "3": c[3],
            }
        })
    };

    let tri = |cr: &BTreeMap<(String, String), usize>| -> Vec<Value> {
        cr.iter().map(|((x, y), d)| json!([x, y, d])).collect()
    };

    let sims_above = scored
        .iter()
        .filter(|r| r["sim"].as_f64().is_some_and(|v| v >= THRESHOLD))
        .count();
    let mut by_cn: BTreeMap<String, usize> = BTreeMap::new();
    for r in &scored {
        if let Some(cn) = r["cn"].as_u64() {
            *by_cn.entry(cn.to_string()).or_default() += 1;
        }
    }
    let top_ra = scored.first().and_then(|r| r["ra"].as_f64());

    let fname_base = format!("vault_blend_{}__{}_{}", slug(root_a), slug(root_b), stamp);
    let counts_name = format!("{}_counts.json", fname_base);
    let priv_name = format!("{}_private.json", fname_base);

    let counts_val = json!({
        "a": {"root": root_a.to_string_lossy(), "nodes": b.an.len(), "edges": b.ae.len()},
        "b": {"root": root_b.to_string_lossy(), "nodes": b.bn.len(), "edges": b.be.len()},
        "matches": b.matches.len(),
        "matches_exact": b.matches.len().saturating_sub(confirmed_count),
        "matches_confirmed": confirmed_count,
        "ambiguous_withheld": b.ambiguous.len(),
        "exact_found": b.exact_found,
        "exact_rejected_by_the_author": b.exact_rejected,
        "exact_made_links_by_the_author": b.exact_made_links,
        "exact_confirmed_by_the_author": b.exact_confirmed,
        "exact_unreviewed": b.matches.len().saturating_sub(confirmed_count + b.exact_confirmed),
        "notes_whose_name_is_not_a_key": {"a": b.unkeyed_a, "b": b.unkeyed_b},
        "matches_by_kind": by_kind,
        "links_related": b.links.len(),
        "marks_skipped": b.skipped,
        "marks_file": if mp.is_file() { Some(mp.to_string_lossy().into_owned()) } else { None },
        "joined": b.joined,
        "indirect": by_dist(&b.cross),
        "indirect_with_related_links": by_dist(&b.cross_links),
        "scored": {
            "computed": true,
            "pairs": scored.len(),
            "ordered_by": "Resource allocation",
            "by_shared_neighbors": by_cn,
            "top_value": top_ra,
            "similarity": {
                "computed": true,
                "threshold": THRESHOLD,
                "at_or_above_threshold": sims_above,
            }
        }
    });

    let priv_val = json!({
        "ambiguous": b.ambiguous,
        "a": {"root": root_a.to_string_lossy(), "nodes": b.an, "edges": b.ae},
        "b": {"root": root_b.to_string_lossy(), "nodes": b.bn, "edges": b.be},
        "matches": b.matches,
        "links": b.links,
        "joined": b.joined,
        "indirect": tri(&b.cross),
        "indirect_with_related_links": tri(&b.cross_links),
        "scored": scored,
    });

    let c_path = out_dir.join(&counts_name);
    let p_path = out_dir.join(&priv_name);
    require!(
        !c_path.exists() && !p_path.exists(),
        "A result with this time stamp already exists. Open the blend again."
    );
    atomic_write(&c_path, (serde_json::to_string_pretty(&counts_val)? + "\n").as_bytes())?;
    atomic_write(&p_path, (serde_json::to_string(&priv_val)? + "\n").as_bytes())?;
    write_run_trace(home, &format!("out/{}", counts_name), root_a, root_b, &mp)?;
    Ok(counts_name)
}

pub fn write_similar_run(
    home: &Path,
    root_a: &Path,
    root_b: &Path,
    stamp: &str,
) -> AppResult<String> {
    let out_dir = home.join("out");
    fs::create_dir_all(&out_dir)?;
    let (cands, mut counts) = crate::tfidf::similar_vaults(root_a, root_b)?;
    let fname_base = format!("vault_similar_{}__{}_{}", slug(root_a), slug(root_b), stamp);
    let counts_name = format!("{}_counts.json", fname_base);
    let priv_name = format!("{}_private.json", fname_base);
    if let Some(obj) = counts.as_object_mut() {
        obj.insert("a".to_string(), json!({"root": root_a.to_string_lossy()}));
        obj.insert("b".to_string(), json!({"root": root_b.to_string_lossy()}));
        obj.insert("rules_sha256".to_string(), json!(crate::tfidf::prerun_sha256()));
    }
    let priv_val = json!({
        "a": {"root": root_a.to_string_lossy()},
        "b": {"root": root_b.to_string_lossy()},
        "shuffle": crate::tfidf::SHUFFLE_SEED,
        "candidates": cands,
    });
    let c_path = out_dir.join(&counts_name);
    let p_path = out_dir.join(&priv_name);
    atomic_write(&c_path, (serde_json::to_string_pretty(&counts)? + "\n").as_bytes())?;
    atomic_write(&p_path, (serde_json::to_string(&priv_val)? + "\n").as_bytes())?;
    let mp = marks_path(home, root_a, root_b);
    write_run_trace(home, &format!("out/{}", counts_name), root_a, root_b, &mp)?;
    Ok(counts_name)
}

pub fn write_run_trace(
    home: &Path,
    rel_result: &str,
    root_a: &Path,
    root_b: &Path,
    marks_file: &Path,
) -> AppResult<()> {
    let fpa = crate::vault::vault_fingerprint(root_a)?;
    let fpb = crate::vault::vault_fingerprint(root_b)?;
    let marks_sha = if marks_file.is_file() {
        Some(sha256_bytes(&fs::read(marks_file)?))
    } else {
        None
    };
    let trace_path = home.join(format!("{}.trace.json", rel_result));
    let doc = json!({
        "result": rel_result,
        "written": now_iso(),
        "a_root": root_a.to_string_lossy(),
        "b_root": root_b.to_string_lossy(),
        "a_tree_sha256": fpa.tree_sha256,
        "b_tree_sha256": fpb.tree_sha256,
        "marks_sha256": marks_sha,
    });
    atomic_write(&trace_path, (serde_json::to_string_pretty(&doc)? + "\n").as_bytes())
}

pub fn check_run_trace(home: &Path, rel_result: &str) -> Value {
    let tp = home.join(format!("{}.trace.json", rel_result));
    let Ok(raw) = fs::read_to_string(&tp) else {
        return json!({"result": rel_result, "written": Value::Null, "holds": false, "findings": ["Trace missing"]});
    };
    let Ok(doc) = serde_json::from_str::<Value>(&raw) else {
        return json!({"result": rel_result, "written": Value::Null, "holds": false, "findings": ["Trace unreadable"]});
    };
    let mut findings = Vec::new();
    let ra = PathBuf::from(doc["a_root"].as_str().unwrap_or(""));
    let rb = PathBuf::from(doc["b_root"].as_str().unwrap_or(""));
    match crate::vault::vault_fingerprint(&ra) {
        Ok(fp) => {
            if Some(fp.tree_sha256.as_str()) != doc["a_tree_sha256"].as_str() {
                findings.push("Vault A changed on disk since this run.".to_string());
            }
        }
        Err(e) => findings.push(format!("Vault A unavailable: {}", e)),
    }
    match crate::vault::vault_fingerprint(&rb) {
        Ok(fp) => {
            if Some(fp.tree_sha256.as_str()) != doc["b_tree_sha256"].as_str() {
                findings.push("Vault B changed on disk since this run.".to_string());
            }
        }
        Err(e) => findings.push(format!("Vault B unavailable: {}", e)),
    }
    json!({
        "result": rel_result,
        "written": doc["written"],
        "holds": findings.is_empty(),
        "findings": findings,
    })
}

pub fn latest_run_file(home: &Path, prefix: &str, root_a: &Path, root_b: &Path, unordered: bool) -> Option<(String, String, Value)> {
    let out_dir = home.join("out");
    let entries = fs::read_dir(&out_dir).ok()?;
    let ra = root_a.to_string_lossy().into_owned();
    let rb = root_b.to_string_lossy().into_owned();
    let mut best: Option<(String, String, Value)> = None;
    for entry in entries.filter_map(Result::ok) {
        let fname = entry.file_name().to_string_lossy().into_owned();
        if !fname.starts_with(prefix) || !fname.ends_with("_counts.json") {
            continue;
        }
        let stem = &fname[..fname.len() - "_counts.json".len()];
        let stamp = stem.rsplit('_').next().unwrap_or("").to_string();
        if stamp.len() != 16 || !stamp.ends_with('Z') {
            continue;
        }
        let Ok(raw) = fs::read_to_string(entry.path()) else {
            continue;
        };
        let Ok(c) = serde_json::from_str::<Value>(&raw) else {
            continue;
        };
        let ca = c["a"]["root"].as_str().unwrap_or("");
        let cb = c["b"]["root"].as_str().unwrap_or("");
        let matches = if unordered {
            (ca == ra && cb == rb) || (ca == rb && cb == ra)
        } else {
            ca == ra && cb == rb
        };
        if matches {
            if best.as_ref().map_or(true, |b| stamp > b.1) {
                best = Some((fname, stamp, c));
            }
        }
    }
    best
}

pub fn join_notes_from_private(home: &Path, file: &str) -> AppResult<(Value, Vec<String>, Vec<String>)> {
    require!(
        file.starts_with("vault_blend_") && file.ends_with("_counts.json"),
        "That is not a join of this study."
    );
    let ppath = home
        .join("out")
        .join(file.replace("_counts.json", "_private.json"));
    require!(ppath.is_file(), "That join's private file is not on disk.");
    let g: Value = serde_json::from_str(&fs::read_to_string(&ppath)?)?;
    let an: Vec<String> = g["a"]["nodes"]
        .as_object()
        .ok_or_else(|| AppError::input("Malformed join nodes."))?
        .keys()
        .cloned()
        .collect();
    let bn: Vec<String> = g["b"]["nodes"]
        .as_object()
        .ok_or_else(|| AppError::input("Malformed join nodes."))?
        .keys()
        .cloned()
        .collect();
    Ok((g, an, bn))
}

