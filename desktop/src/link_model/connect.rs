use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs;
use std::path::Path;

use serde_json::{json, Value};

use crate::pushout::{
    check_run_trace, compute_blend, joined_adjacency, latest_run_file, marks_path,
    read_marks_ordered, slug, split_marks, write_run_trace, TaggedId,
};
use crate::require;
use crate::tfidf::{cosine, note_docs_ablated, tfidf, SparseVec, THRESHOLD};
use crate::util::{atomic_write, py_round, AppError, AppResult};
use crate::vault::strip_wikilinks;
use super::*;

pub fn write_connect_run(
    home: &Path,
    root_a: &Path,
    root_b: &Path,
    stamp: &str,
) -> AppResult<String> {
    let out_dir = home.join("out");
    fs::create_dir_all(&out_dir)?;
    let mp = marks_path(home, root_a, root_b);
    let (marks, _) = read_marks_ordered(&mp, root_a, root_b);
    let (known_same, related, rejected) = split_marks(&marks);

    // 1. Proposed same-thing pairs via mutual_best >= THRESHOLD
    let (a_ids, a_titles, a_docs_raw) = note_docs_ablated(root_a, false, true, false, &[])?;
    let (b_ids, b_titles, b_docs_raw) = note_docs_ablated(root_b, false, true, false, &[])?;
    let mut raw_all = Vec::with_capacity(a_docs_raw.len() + b_docs_raw.len());
    raw_all.extend(a_docs_raw);
    raw_all.extend(b_docs_raw);
    let (_, raw_vecs) = tfidf(&raw_all);
    let (va_raw, vb_raw) = raw_vecs.split_at(a_ids.len());
    let out_a = not_keys(root_a, &a_ids)?;
    let out_b = not_keys(root_b, &b_ids)?;

    let mut wording: HashMap<(String, String), f64> = HashMap::new();
    let mut eligible = Vec::new();
    for (i, u) in va_raw.iter().enumerate() {
        for (j, v) in vb_raw.iter().enumerate() {
            let s = cosine(u, v);
            wording.insert((a_ids[i].clone(), b_ids[j].clone()), s);
            if s >= THRESHOLD && !out_a.contains(&i) && !out_b.contains(&j) {
                eligible.push((a_ids[i].clone(), b_ids[j].clone(), s));
            }
        }
    }
    let best = mutual_best(&eligible);
    let stable = compute_blend(root_a, root_b, &known_same, &related, &rejected)?;
    let stable_left: HashSet<String> = stable
        .matches
        .iter()
        .filter_map(|m| m["a"].as_str().map(ToOwned::to_owned))
        .collect();
    let stable_right: HashSet<String> = stable
        .matches
        .iter()
        .filter_map(|m| m["b"].as_str().map(ToOwned::to_owned))
        .collect();

    let prop: Vec<(String, String, f64)> = best
        .into_iter()
        .filter(|(a, b, _)| {
            let mk = marks.get(&(a.clone(), b.clone())).map(String::as_str);
            !matches!(mk, Some("same" | "related" | "no"))
                && !stable_left.contains(a)
                && !stable_right.contains(b)
        })
        .collect();

    let mut all_same = known_same.clone();
    for (a, b, _) in &prop {
        let pair = (a.clone(), b.clone());
        if !all_same.contains(&pair) {
            all_same.push(pair);
        }
    }
    let joined_blend = compute_blend(root_a, root_b, &all_same, &related, &rejected)?;
    let p = &joined_blend.pushout;
    let adj = joined_adjacency(p, &joined_blend.links);

    // Strip wikilinks for link_chance TF-IDF features (matching link_chance.py LINK.sub(" ", t))
    let (_, _, a_docs_nolink) = note_docs_ablated(root_a, true, true, false, &[])?;
    let (_, _, b_docs_nolink) = note_docs_ablated(root_b, true, true, false, &[])?;
    let mut nolink_all = Vec::with_capacity(a_docs_nolink.len() + b_docs_nolink.len());
    nolink_all.extend(a_docs_nolink);
    nolink_all.extend(b_docs_nolink);
    let (_, tf_nolink) = tfidf(&nolink_all);
    let tf_a: HashMap<String, SparseVec> = a_ids
        .iter()
        .cloned()
        .zip(tf_nolink[..a_ids.len()].iter().cloned())
        .collect();
    let tf_b: HashMap<String, SparseVec> = b_ids
        .iter()
        .cloned()
        .zip(tf_nolink[a_ids.len()..].iter().cloned())
        .collect();

    let node_a: HashMap<String, TaggedId> = a_ids.iter().map(|id| (id.clone(), p.find("V", id))).collect();
    let node_b: HashMap<String, TaggedId> = b_ids.iter().map(|id| (id.clone(), p.find("P", id))).collect();
    let invert_v: HashMap<TaggedId, String> = node_a.iter().map(|(k, v)| (v.clone(), k.clone())).collect();

    let note_set_a: HashSet<&String> = a_ids.iter().collect();
    let note_set_b: HashSet<&String> = b_ids.iter().collect();
    let linked_a: HashSet<(String, String)> = joined_blend
        .ae
        .iter()
        .filter(|(s, t, k)| k == "links_to" && s != t && note_set_a.contains(s) && note_set_a.contains(t))
        .map(|(s, t, _)| if s < t { (s.clone(), t.clone()) } else { (t.clone(), s.clone()) })
        .collect();
    let linked_b: HashSet<(String, String)> = joined_blend
        .be
        .iter()
        .filter(|(s, t, k)| k == "links_to" && s != t && note_set_b.contains(s) && note_set_b.contains(t))
        .map(|(s, t, _)| if s < t { (s.clone(), t.clone()) } else { (t.clone(), s.clone()) })
        .collect();

    let mut inside: Vec<(&str, String, String, u8)> = Vec::new();
    for (x, a) in a_ids.iter().enumerate() {
        for b in &a_ids[(x + 1)..] {
            inside.push(("V", a.clone(), b.clone(), u8::from(linked_a.contains(&(a.clone(), b.clone())))));
        }
    }
    for (x, a) in b_ids.iter().enumerate() {
        for b in &b_ids[(x + 1)..] {
            inside.push(("P", a.clone(), b.clone(), u8::from(linked_b.contains(&(a.clone(), b.clone())))));
        }
    }

    let split_of = |tag: &str, a: &str, b: &str| -> usize {
        if tag == "P" {
            let u = &node_b[a];
            let v = &node_b[b];
            if let (Some(va), Some(vb)) = (invert_v.get(u), invert_v.get(v)) {
                let (s1, s2) = if va < vb { (va.as_str(), vb.as_str()) } else { (vb.as_str(), va.as_str()) };
                return hfold("V", s1, s2);
            }
        }
        hfold(tag, a, b)
    };

    let fold_classes: HashSet<(usize, u8)> = inside
        .iter()
        .map(|(tag, a, b, y)| (split_of(tag, a, b), *y))
        .collect();
    require!(
        fold_classes.len() == 10,
        "More internal links and unlinked notes are needed for five-fold comparison. Use shared titles, similar wording or two-step paths for now."
    );

    let mut per_fold = Vec::with_capacity(5);
    let mut all_preds = Vec::new();
    let mut all_truths = Vec::new();
    for f in 0..5 {
        let mut hide: HashSet<(TaggedId, TaggedId)> = HashSet::new();
        for (tag, a, b, y) in &inside {
            if *y == 1 && split_of(tag, a, b) == f {
                let u = if *tag == "V" { &node_a[a] } else { &node_b[a] };
                let v = if *tag == "V" { &node_a[b] } else { &node_b[b] };
                hide.insert((u.clone(), v.clone()));
                hide.insert((v.clone(), u.clone()));
            }
        }
        let mut tr = adj.clone();
        for (u, nbrs) in tr.iter_mut() {
            nbrs.retain(|v| !hide.contains(&(u.clone(), v.clone())));
        }
        let mut train_r = Vec::new();
        let mut train_y = Vec::new();
        let mut test_r = Vec::new();
        let mut test_y = Vec::new();
        for (tag, a, b, y) in &inside {
            let is_test = split_of(tag, a, b) == f;
            let (ta, tb, ua, ub) = if *tag == "V" {
                (&tf_a[a], &tf_a[b], &node_a[a], &node_a[b])
            } else {
                (&tf_b[a], &tf_b[b], &node_b[a], &node_b[b])
            };
            let row = pair_feat(&tr, ta, tb, ua, ub, *y == 1 && !is_test);
            if is_test {
                test_r.push(row);
                test_y.push(*y);
            } else {
                train_r.push(row);
                train_y.push(*y);
            }
        }
        let model = RidgeLinkModel::fit(&train_r, &train_y);
        let preds: Vec<f64> = test_r.iter().map(|r| model.chance(*r)).collect();
        let pos_p: Vec<f64> = preds.iter().zip(&test_y).filter(|(_, &y)| y == 1).map(|(&q, _)| q).collect();
        let neg_p: Vec<f64> = preds.iter().zip(&test_y).filter(|(_, &y)| y == 0).map(|(&q, _)| q).collect();
        let pos_t: Vec<f64> = test_r.iter().zip(&test_y).filter(|(_, &y)| y == 1).map(|(r, _)| r.t).collect();
        let neg_t: Vec<f64> = test_r.iter().zip(&test_y).filter(|(_, &y)| y == 0).map(|(r, _)| r.t).collect();
        per_fold.push((
            mann_whitney_auc(&pos_p, &neg_p).unwrap_or(0.5),
            mann_whitney_auc(&pos_t, &neg_t).unwrap_or(0.5),
        ));
        all_preds.extend(preds);
        all_truths.extend(test_y);
    }

    // Calibration bins
    let mut cal_pairs: Vec<(f64, u8)> = all_preds.into_iter().zip(all_truths).collect();
    cal_pairs.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal));
    let mut calibration = Vec::new();
    for q in 0..10 {
        let lo = q * cal_pairs.len() / 10;
        let hi = (q + 1) * cal_pairs.len() / 10;
        if hi > lo {
            let part = &cal_pairs[lo..hi];
            let mean_c = part.iter().map(|(p, _)| *p).sum::<f64>() / (part.len() as f64);
            let share_l = part.iter().map(|(_, t)| *t as f64).sum::<f64>() / (part.len() as f64);
            calibration.push(json!({
                "pairs": part.len(),
                "mean_chance": py_round(mean_c, 4),
                "share_linked": py_round(share_l, 4),
            }));
        }
    }

    // Full model fit
    let full_rows: Vec<FeatRow> = inside
        .iter()
        .map(|(tag, a, b, y)| {
            let (ta, tb, ua, ub) = if *tag == "V" {
                (&tf_a[a], &tf_a[b], &node_a[a], &node_a[b])
            } else {
                (&tf_b[a], &tf_b[b], &node_b[a], &node_b[b])
            };
            pair_feat(&adj, ta, tb, ua, ub, *y == 1)
        })
        .collect();
    let full_y: Vec<u8> = inside.iter().map(|(_, _, _, y)| *y).collect();
    let full_model = RidgeLinkModel::fit(&full_rows, &full_y);

    let prop_ix: HashMap<(String, String), usize> = prop
        .iter()
        .enumerate()
        .map(|(k, (a, b, _))| ((a.clone(), b.clone()), k))
        .collect();
    let title_a: HashMap<&str, &str> = a_ids.iter().zip(&a_titles).map(|(k, t)| (k.as_str(), t.as_str())).collect();
    let title_b: HashMap<&str, &str> = b_ids.iter().zip(&b_titles).map(|(k, t)| (k.as_str(), t.as_str())).collect();

    let mut members_info: HashMap<TaggedId, Vec<(&str, String, String, String)>> = HashMap::new();
    for (nid, n) in &joined_blend.an {
        let lbl = n.title_field.as_ref().filter(|s| !s.is_empty()).unwrap_or(&n.label).clone();
        members_info.entry(p.find("V", nid)).or_default().push(("V", nid.clone(), lbl, n.kind.clone()));
    }
    for (nid, n) in &joined_blend.bn {
        let lbl = n.title_field.as_ref().filter(|s| !s.is_empty()).unwrap_or(&n.label).clone();
        members_info.entry(p.find("P", nid)).or_default().push(("P", nid.clone(), lbl, n.kind.clone()));
    }
    let is_glued = |w: &TaggedId| -> bool {
        let Some(ms) = members_info.get(w) else { return false; };
        ms.iter().any(|x| x.0 == "V") && ms.iter().any(|x| x.0 == "P")
    };
    let item_json = |w: &TaggedId| -> Value {
        let ms = &members_info[w];
        let v = ms.iter().find(|x| x.0 == "V");
        let pv = ms.iter().find(|x| x.0 == "P");
        let kind = v.or(pv).map(|x| x.3.as_str()).unwrap_or("note");
        if let (Some(v), Some(pv)) = (v, pv) {
            let key = (v.1.clone(), pv.1.clone());
            let g_kind = if prop_ix.contains_key(&key) {
                "proposed"
            } else if marks.get(&key).map(String::as_str) == Some("same") {
                "confirmed"
            } else {
                "exact"
            };
            json!({
                "links": adj[w].len(),
                "a": v.1,
                "b": pv.1,
                "k": kind,
                "l": format!("{} = {}", v.2, pv.2),
                "glued": g_kind,
                "p": prop_ix.get(&key),
            })
        } else {
            let one = v.or(pv).unwrap();
            json!({
                "links": adj[w].len(),
                "a": v.map(|x| &x.1),
                "b": pv.map(|x| &x.1),
                "k": kind,
                "l": one.2,
                "glued": Value::Null,
                "p": Value::Null,
            })
        }
    };

    let mut cand = Vec::new();
    for (i, a) in a_ids.iter().enumerate() {
        if out_a.contains(&i) {
            continue;
        }
        let ua = &node_a[a];
        for (j, b) in b_ids.iter().enumerate() {
            if out_b.contains(&j) {
                continue;
            }
            let ub = &node_b[b];
            if ua == ub || adj[ua].contains(ub) {
                continue;
            }
            let r = pair_feat(&adj, &tf_a[a], &tf_b[b], ua, ub, false);
            cand.push((full_model.chance(r), a.clone(), b.clone(), ua.clone(), ub.clone()));
        }
    }
    let mut strict: Vec<_> = cand
        .iter()
        .filter(|(_, a, b, ua, ub)| {
            !is_glued(ua)
                && !is_glued(ub)
                && wording.get(&(a.clone(), b.clone())).copied().unwrap_or(0.0) < THRESHOLD
        })
        .cloned()
        .collect();
    strict.sort_by(|x, y| {
        y.0.partial_cmp(&x.0)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| x.1.cmp(&y.1))
            .then_with(|| x.2.cmp(&y.2))
    });

    let mut items = Vec::new();
    for (ch, a, b, ua, ub) in strict.iter().take(100) {
        let mut shared: Vec<&TaggedId> = adj[ua].intersection(&adj[ub]).collect();
        shared.sort_by(|w1, w2| adj[*w1].len().cmp(&adj[*w2].len()).then_with(|| (*w1).cmp(*w2)));
        let through: Vec<Value> = shared.into_iter().take(6).map(item_json).collect();
        items.push(json!({
            "a": a,
            "b": b,
            "a_title": title_a.get(a.as_str()).copied().unwrap_or(a),
            "b_title": title_b.get(b.as_str()).copied().unwrap_or(b),
            "chance": ch,
            "wording": wording.get(&(a.clone(), b.clone())).copied().unwrap_or(0.0),
            "shared": adj[ua].intersection(&adj[ub]).count(),
            "through": through,
        }));
    }

    let count_levels = |list: &[(f64, String, String, TaggedId, TaggedId)]| -> Value {
        json!({
            "0.5": list.iter().filter(|c| c.0 >= 0.5).count(),
            "0.25": list.iter().filter(|c| c.0 >= 0.25).count(),
            "0.1": list.iter().filter(|c| c.0 >= 0.1).count(),
            "0.05": list.iter().filter(|c| c.0 >= 0.05).count(),
        })
    };

    let comb_aucs: Vec<f64> = per_fold.iter().map(|(c, _)| py_round(*c, 4)).collect();
    let word_aucs: Vec<f64> = per_fold.iter().map(|(_, t)| py_round(*t, 4)).collect();
    let folds_higher = per_fold.iter().filter(|(c, t)| c > t).count();

    let counts = json!({
        "a": {"root": root_a.to_string_lossy()},
        "b": {"root": root_b.to_string_lossy()},
        "cutoff": THRESHOLD,
        "proposed": prop.len(),
        "join": {
            "glued": joined_blend.matches.len(),
            "related": related.len(),
            "notes_a": a_ids.len(),
            "notes_b": b_ids.len(),
        },
        "coefficients": {
            "intercept": py_round(full_model.beta[0], 4),
            "t": py_round(full_model.beta[1], 4),
            "ra": py_round(full_model.beta[2], 4),
            "deg": py_round(full_model.beta[3], 4),
        },
        "inside": {
            "pairs": inside.len(),
            "linked": inside.iter().filter(|x| x.3 == 1).count(),
        },
        "heldout_auc": {
            "combination": comb_aucs,
            "wording_alone": word_aucs,
            "folds_combination_higher": folds_higher,
        },
        "calibration_heldout": calibration,
        "across": {"pairs_not_linked": cand.len(), "at_least": count_levels(&cand)},
        "connections": {"pairs": strict.len(), "at_least": count_levels(&strict), "kept": items.len()},
    });

    let proposed_json: Vec<Value> = prop
        .iter()
        .map(|(a, b, s)| {
            json!({
                "a": a,
                "b": b,
                "a_title": title_a.get(a.as_str()).copied().unwrap_or(a),
                "b_title": title_b.get(b.as_str()).copied().unwrap_or(b),
                "wording": s,
            })
        })
        .collect();

    let priv_val = json!({
        "a": {"root": root_a.to_string_lossy()},
        "b": {"root": root_b.to_string_lossy()},
        "cutoff": THRESHOLD,
        "proposed": proposed_json,
        "connections": items,
    });

    let fname_base = format!("vault_connect_{}__{}_{}", slug(root_a), slug(root_b), stamp);
    let counts_name = format!("{}_counts.json", fname_base);
    let priv_name = format!("{}_private.json", fname_base);
    atomic_write(&out_dir.join(&counts_name), (serde_json::to_string_pretty(&counts)? + "\n").as_bytes())?;
    atomic_write(&out_dir.join(&priv_name), (serde_json::to_string(&priv_val)? + "\n").as_bytes())?;
    write_run_trace(home, &format!("out/{}", counts_name), root_a, root_b, &mp)?;
    Ok(counts_name)
}

pub fn build_connect_for(
    home: &Path,
    ra_path: &Path,
    rb_path: &Path,
    aix: &HashMap<String, usize>,
    bix: &HashMap<String, usize>,
    marks_now: &BTreeMap<(String, String), String>,
) -> Value {
    let Some((fname, _, c)) = latest_run_file(home, "vault_connect_", ra_path, rb_path, true) else {
        return Value::Null;
    };
    let trace = check_run_trace(home, &format!("out/{}", fname));
    if !trace["holds"].as_bool().unwrap_or(false) {
        return Value::Null;
    }
    let ppath = home
        .join("out")
        .join(fname.replace("_counts.json", "_private.json"));
    let Ok(raw) = fs::read_to_string(&ppath) else {
        return Value::Null;
    };
    let Ok(g) = serde_json::from_str::<Value>(&raw) else {
        return Value::Null;
    };
    let swapped = g["a"]["root"].as_str() != Some(&ra_path.to_string_lossy());
    let place = |t: &Value| -> Value {
        let (pa, pb) = if swapped {
            (t["b"].as_str(), t["a"].as_str())
        } else {
            (t["a"].as_str(), t["b"].as_str())
        };
        json!({
            "l": t["l"],
            "k": t["k"],
            "links": t["links"],
            "glued": t["glued"],
            "p": t["p"],
            "a": pa.and_then(|k| aix.get(k).copied()),
            "b": pb.and_then(|k| bix.get(k).copied()),
        })
    };
    let mut items = Vec::new();
    let mut lost = 0usize;
    if let Some(arr) = g["connections"].as_array() {
        for conn in arr {
            let (x, y, at, bt) = if swapped {
                (
                    conn["b"].as_str().unwrap_or(""),
                    conn["a"].as_str().unwrap_or(""),
                    conn["b_title"].as_str().unwrap_or(""),
                    conn["a_title"].as_str().unwrap_or(""),
                )
            } else {
                (
                    conn["a"].as_str().unwrap_or(""),
                    conn["b"].as_str().unwrap_or(""),
                    conn["a_title"].as_str().unwrap_or(""),
                    conn["b_title"].as_str().unwrap_or(""),
                )
            };
            if let (Some(&ia), Some(&ib)) = (aix.get(x), bix.get(y)) {
                let through: Vec<Value> = conn["through"]
                    .as_array()
                    .map(|ta| ta.iter().map(place).collect())
                    .unwrap_or_default();
                items.push(json!({
                    "a": ia,
                    "b": ib,
                    "a_title": at,
                    "b_title": bt,
                    "chance": py_round(conn["chance"].as_f64().unwrap_or(0.0), 3),
                    "sim": py_round(conn["wording"].as_f64().unwrap_or(0.0), 3),
                    "shared": conn["shared"],
                    "through": through,
                }));
            } else {
                lost += 1;
            }
        }
    }
    let prop: Vec<Value> = g["proposed"]
        .as_array()
        .map(|arr| {
            arr.iter()
                .enumerate()
                .map(|(k, q)| {
                    let (xa, xb, at, bt) = if swapped {
                        (
                            q["b"].as_str().unwrap_or(""),
                            q["a"].as_str().unwrap_or(""),
                            q["b_title"].as_str().unwrap_or(""),
                            q["a_title"].as_str().unwrap_or(""),
                        )
                    } else {
                        (
                            q["a"].as_str().unwrap_or(""),
                            q["b"].as_str().unwrap_or(""),
                            q["a_title"].as_str().unwrap_or(""),
                            q["b_title"].as_str().unwrap_or(""),
                        )
                    };
                    let mk = marks_now
                        .get(&(xa.to_string(), xb.to_string()))
                        .filter(|m| m.as_str() != "unmarked")
                        .cloned();
                    json!({
                        "n": k,
                        "a": aix.get(xa).copied(),
                        "b": bix.get(xb).copied(),
                        "mark": mk,
                        "a_title": at,
                        "b_title": bt,
                        "wording": py_round(q["wording"].as_f64().unwrap_or(0.0), 3),
                    })
                })
                .collect()
        })
        .unwrap_or_default();

    json!({
        "file": fname,
        "items": items,
        "lost": lost,
        "proposed": prop,
        "at_least": c["connections"]["at_least"],
        "pairs": c["connections"]["pairs"],
        "folds_higher": c["heldout_auc"]["folds_combination_higher"],
        "heldout": c["heldout_auc"],
        "coefficients": c["coefficients"],
        "calibration": c["calibration_heldout"],
        "inside": c["inside"],
        "trace": trace,
    })
}

#[allow(dead_code)]
pub(super) fn _strip_unused_warning() {
    let _ = AppError::input("");
    let _ = strip_wikilinks("");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_auc_and_logit_fit_known_answers() {
        assert!((mann_whitney_auc(&[3.0, 2.0], &[1.0, 2.0]).unwrap() - 0.875).abs() < 1e-12);
        assert_eq!(mann_whitney_auc(&[5.0, 6.0], &[1.0, 2.0]), Some(1.0));
        assert_eq!(mann_whitney_auc(&[1.0, 1.0], &[1.0, 1.0]), Some(0.5));

        let b = ridge_logit_fit(
            &[vec![0.0], vec![0.0], vec![0.0], vec![1.0], vec![1.0], vec![1.0]],
            &[0, 0, 1, 0, 1, 1],
            0.0,
            100,
        );
        assert!((b[0] - 0.5f64.ln()).abs() < 1e-9);
        assert!((b[1] - 2.0 * 2.0f64.ln()).abs() < 1e-9);
    }
}
