use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs::{self};
use std::path::{Path, PathBuf};

use serde_json::{json, Value};

use crate::require;
use crate::util::{py_round, AppResult};
use crate::vault::{note_facts, note_facts_json, VaultNode};
use super::*;

pub fn blend_payload(home: &Path, name: &str) -> AppResult<Value> {
    let cpath = home.join("out").join(name);
    let (g, an_keys, bn_keys) = join_notes_from_private(home, name)?;
    require!(cpath.is_file(), "That blend's counts file is not on disk.");
    let c: Value = serde_json::from_str(&fs::read_to_string(&cpath)?)?;

    let aix: HashMap<String, usize> = an_keys.iter().enumerate().map(|(i, k)| (k.clone(), i)).collect();
    let bix: HashMap<String, usize> = bn_keys.iter().enumerate().map(|(i, k)| (k.clone(), i)).collect();

    let build_side = |side_key: &str, keys: &[String], ix: &HashMap<String, usize>| -> Value {
        let root_str = g[side_key]["root"].as_str().unwrap_or("");
        let root_path = PathBuf::from(root_str);
        let nodes_obj = g[side_key]["nodes"].as_object().unwrap();
        let mut typed_nodes = BTreeMap::new();
        for (k, v) in nodes_obj {
            if let Ok(vn) = serde_json::from_value::<VaultNode>(v.clone()) {
                typed_nodes.insert(k.clone(), vn);
            }
        }
        let nf = note_facts(&root_path, &typed_nodes);
        let edges: Vec<Value> = g[side_key]["edges"]
            .as_array()
            .map(|arr| {
                arr.iter()
                    .filter_map(|e| {
                        let s = e[0].as_str()?;
                        let t = e[1].as_str()?;
                        Some(json!([*ix.get(s)?, *ix.get(t)?]))
                    })
                    .collect()
            })
            .unwrap_or_default();
        let mut out_nodes = Vec::with_capacity(keys.len());
        let mut note_cnt = 0usize;
        for key in keys {
            let v = &nodes_obj[key];
            if v["kind"].as_str() == Some("note") {
                note_cnt += 1;
            }
            let mut obj = serde_json::Map::new();
            obj.insert("k".to_string(), v["kind"].clone());
            obj.insert("l".to_string(), json!(v["label"].as_str().unwrap_or("")));
            obj.insert("f".to_string(), v.get("folder").cloned().unwrap_or(Value::Null));
            if let Some(rel) = key.strip_prefix("note:") {
                obj.insert("file".to_string(), json!(rel));
            }
            if let Some(f) = nf.get(key) {
                if let Some(fm_map) = note_facts_json(f).as_object() {
                    for (fk, fv) in fm_map {
                        obj.insert(fk.clone(), fv.clone());
                    }
                }
            }
            out_nodes.push(Value::Object(obj));
        }
        let vname = root_path
            .file_name()
            .and_then(|s| s.to_str())
            .unwrap_or("vault")
            .replace('_', " ");
        json!({
            "name": vname,
            "root": root_str,
            "edges": edges,
            "nodes": out_nodes,
            "notes": note_cnt,
        })
    };

    let side_a = build_side("a", &an_keys, &aix);
    let side_b = build_side("b", &bn_keys, &bix);
    let ra_path = PathBuf::from(g["a"]["root"].as_str().unwrap_or(""));
    let rb_path = PathBuf::from(g["b"]["root"].as_str().unwrap_or(""));
    let mp = marks_path(home, &ra_path, &rb_path);
    let (marks_now, bad_marks) = read_marks_ordered(&mp, &ra_path, &rb_path);

    let mut glue = Vec::new();
    if let Some(m_arr) = g["matches"].as_array() {
        for (i, m) in m_arr.iter().enumerate() {
            let ka = m["a"].as_str().unwrap_or("");
            let kb = m["b"].as_str().unwrap_or("");
            if let (Some(&ia), Some(&ib)) = (aix.get(ka), bix.get(kb)) {
                let how_arr = m["how"].as_array().unwrap();
                let ex: Vec<&Value> = how_arr
                    .iter()
                    .filter(|h| h[0].as_str() != Some(CONFIRMED))
                    .collect();
                let pick = ex.first().copied().unwrap_or(&how_arr[0]);
                let ha = pick[0].as_str().unwrap_or("");
                let hb = pick[1].as_str().unwrap_or("");
                let kind = if ha == hb {
                    ha.to_string()
                } else {
                    format!("{} = {}", ha, hb)
                };
                let confirmed = how_arr.iter().any(|h| h[0].as_str() == Some(CONFIRMED));
                let mk = marks_now
                    .get(&(ka.to_string(), kb.to_string()))
                    .filter(|v| v.as_str() != "unmarked")
                    .cloned();
                glue.push(json!({
                    "n": i,
                    "a": ia,
                    "b": ib,
                    "kind": kind,
                    "confirmed": confirmed,
                    "exact": !ex.is_empty(),
                    "mark": mk,
                }));
            }
        }
    }

    let links: Vec<Value> = g["links"]
        .as_array()
        .map(|arr| {
            arr.iter()
                .filter_map(|l| {
                    let x = l[0].as_str()?;
                    let y = l[1].as_str()?;
                    Some(json!([*aix.get(x)?, *bix.get(y)?]))
                })
                .collect()
        })
        .unwrap_or_default();

    let ambiguous: Vec<Value> = g["ambiguous"]
        .as_array()
        .map(|arr| {
            arr.iter()
                .filter_map(|l| {
                    let x = l[0].as_str()?;
                    let y = l[1].as_str()?;
                    Some(json!({"a": *aix.get(x)?, "b": *bix.get(y)?}))
                })
                .collect()
        })
        .unwrap_or_default();

    let now_set = |val: &str| -> HashSet<(String, String)> {
        marks_now
            .iter()
            .filter(|(_, mk)| mk.as_str() == val)
            .map(|(k, _)| k.clone())
            .collect()
    };
    let j_same: HashSet<(String, String)> = g["matches"]
        .as_array()
        .map(|arr| {
            arr.iter()
                .filter(|m| {
                    m["how"]
                        .as_array()
                        .is_some_and(|ha| ha.iter().any(|h| h[0].as_str() == Some(CONFIRMED)))
                })
                .map(|m| {
                    (
                        m["a"].as_str().unwrap_or("").to_string(),
                        m["b"].as_str().unwrap_or("").to_string(),
                    )
                })
                .collect()
        })
        .unwrap_or_default();
    let j_rel: HashSet<(String, String)> = g["links"]
        .as_array()
        .map(|arr| {
            arr.iter()
                .map(|l| {
                    (
                        l[0].as_str().unwrap_or("").to_string(),
                        l[1].as_str().unwrap_or("").to_string(),
                    )
                })
                .collect()
        })
        .unwrap_or_default();
    let j_all: HashSet<(String, String)> = g["matches"]
        .as_array()
        .map(|arr| {
            arr.iter()
                .map(|m| {
                    (
                        m["a"].as_str().unwrap_or("").to_string(),
                        m["b"].as_str().unwrap_or("").to_string(),
                    )
                })
                .collect()
        })
        .unwrap_or_default();
    let now_s = now_set("same");
    let now_r = now_set("related");
    let now_n = now_set("no");
    let rej_or_rel: HashSet<(String, String)> = now_n.union(&now_r).cloned().collect();
    let pending_same = now_s.difference(&j_same).count();
    let pending_rel = now_r.difference(&j_rel).count();
    let withdrawn = j_same.difference(&now_s).count() + j_rel.difference(&now_r).count();
    let glue_out = j_all.intersection(&rej_or_rel).count();
    let stale_join = (pending_same + pending_rel + withdrawn + glue_out) > 0;

    let an_obj = g["a"]["nodes"].as_object().unwrap();
    let bn_obj = g["b"]["nodes"].as_object().unwrap();
    let node_title = |obj: &serde_json::Map<String, Value>, k: &str| -> String {
        let v = &obj[k];
        v.get("title_field")
            .and_then(|s| s.as_str())
            .filter(|s| !s.is_empty())
            .or_else(|| v.get("label").and_then(|s| s.as_str()))
            .unwrap_or("")
            .to_string()
    };

    let scored: Vec<Value> = g["scored"]
        .as_array()
        .map(|arr| {
            arr.iter()
                .filter_map(|r| {
                    let ka = r["a"].as_str()?;
                    let kb = r["b"].as_str()?;
                    let &ia = aix.get(ka)?;
                    let &ib = bix.get(kb)?;
                    let ra_v = r["ra"].as_f64().unwrap_or(0.0);
                    let sim_v = r["sim"].as_f64().map(|x| py_round(x, 3));
                    let through: Vec<Value> = r["through"]
                        .as_array()
                        .map(|tarr| {
                            tarr.iter()
                                .map(|t| {
                                    let ta = t["a"].as_str();
                                    let tb = t["b"].as_str();
                                    let info = ta
                                        .and_then(|k| an_obj.get(k))
                                        .or_else(|| tb.and_then(|k| bn_obj.get(k)));
                                    json!({
                                        "l": info.and_then(|v| v["label"].as_str()).unwrap_or(""),
                                        "k": info.and_then(|v| v["kind"].as_str()).unwrap_or(""),
                                        "links": t["links"],
                                        "a": ta.and_then(|k| aix.get(k).copied()),
                                        "b": tb.and_then(|k| bix.get(k).copied()),
                                    })
                                })
                                .collect()
                        })
                        .unwrap_or_default();
                    Some(json!({
                        "a": ia,
                        "b": ib,
                        "a_title": node_title(an_obj, ka),
                        "b_title": node_title(bn_obj, kb),
                        "score": py_round(ra_v, 3),
                        "shared": r["cn"],
                        "ra": ra_v,
                        "aa": r["aa"],
                        "ja": r["ja"],
                        "sim": sim_v,
                        "through": through,
                    }))
                })
                .collect()
        })
        .unwrap_or_default();

    let similar = build_similar_for(home, &ra_path, &rb_path, &aix, &bix, &marks_now, bad_marks);
    let connect = crate::link_model::build_connect_for(home, &ra_path, &rb_path, &aix, &bix, &marks_now);
    let kept = build_kept_for(home, &ra_path, &rb_path, &aix, &bix);
    let tri_idx = |key: &str| -> Value {
        let Some(arr) = g.get(key).and_then(|v| v.as_array()) else {
            return Value::Null;
        };
        let mapped: Vec<Value> = arr
            .iter()
            .filter_map(|row| {
                let x = row[0].as_str()?;
                let y = row[1].as_str()?;
                Some(json!([*aix.get(x)?, *bix.get(y)?, row[2]]))
            })
            .collect();
        Value::Array(mapped)
    };

    let decisions: Vec<Value> = marks_now
        .iter()
        .filter_map(|((x, y), m)| {
            if m == "unmarked" {
                return None;
            }
            Some(json!({"a": *aix.get(x)?, "b": *bix.get(y)?, "mark": m}))
        })
        .collect();

    let graph_trace = check_run_trace(home, &format!("out/{}", name));
    let trace_holds = graph_trace["holds"].as_bool().unwrap_or(false);

    Ok(json!({
        "home": home.to_string_lossy(),
        "kind": "vaults",
        "recorded": true,
        "file": name,
        "ambiguous": ambiguous,
        "similar": similar,
        "connect": connect,
        "kept": kept,
        "decisions": decisions,
        "links": links,
        "depth": DEPTH,
        "exact": c["matches_exact"],
        "confirmed": c["matches_confirmed"],
        "indirect": {"counts": c["indirect"], "pairs": tri_idx("indirect")},
        "indirect_links": {"counts": c["indirect_with_related_links"], "pairs": tri_idx("indirect_with_related_links")},
        "pending": {
            "same": pending_same,
            "related": pending_rel,
            "withdrawn": withdrawn,
            "glue_out": glue_out,
        },
        "stale_join": stale_join,
        "stale": stale_join || !trace_holds,
        "scored": scored,
        "scored_info": c["scored"],
        "baseline": true,
        "a": side_a,
        "b": side_b,
        "glue": glue,
        "glued_classes": c["joined"]["glued_classes"],
        "joined": c["joined"],
        "by_kind": c["matches_by_kind"],
        "bridges": [],
        "bridge_rule": false,
        "bridges_recorded": false,
        "problems": [],
        "messages": [],
        "graph_trace": graph_trace,
        "bridges_trace": Value::Null,
    }))
}

pub(super) fn build_similar_for(
    home: &Path,
    ra_path: &Path,
    rb_path: &Path,
    aix: &HashMap<String, usize>,
    bix: &HashMap<String, usize>,
    marks_now: &BTreeMap<(String, String), String>,
    bad_marks: usize,
) -> Value {
    let Some((fname, _, counts)) = latest_run_file(home, "vault_similar_", ra_path, rb_path, true)
    else {
        return Value::Null;
    };
    let ppath = home
        .join("out")
        .join(fname.replace("_counts.json", "_private.json"));
    let trace = check_run_trace(home, &format!("out/{}", fname));
    if !trace["holds"].as_bool().unwrap_or(false) || !ppath.is_file() {
        return Value::Null;
    }
    let Ok(raw) = fs::read_to_string(&ppath) else {
        return Value::Null;
    };
    let Ok(g) = serde_json::from_str::<Value>(&raw) else {
        return Value::Null;
    };
    let swapped = g["a"]["root"].as_str() != Some(&ra_path.to_string_lossy());
    let mut cands = Vec::new();
    let mut lost = 0usize;
    if let Some(arr) = g["candidates"].as_array() {
        for (n, c) in arr.iter().enumerate() {
            let (a, b, at, bt) = if swapped {
                (
                    c["b"].as_str().unwrap_or(""),
                    c["a"].as_str().unwrap_or(""),
                    c["b_title"].as_str().unwrap_or(""),
                    c["a_title"].as_str().unwrap_or(""),
                )
            } else {
                (
                    c["a"].as_str().unwrap_or(""),
                    c["b"].as_str().unwrap_or(""),
                    c["a_title"].as_str().unwrap_or(""),
                    c["b_title"].as_str().unwrap_or(""),
                )
            };
            if let (Some(&ia), Some(&ib)) = (aix.get(a), bix.get(b)) {
                let mk = marks_now
                    .get(&(a.to_string(), b.to_string()))
                    .filter(|m| m.as_str() != "unmarked")
                    .cloned();
                let sc = py_round(c["score"].as_f64().unwrap_or(0.0), 3);
                cands.push(json!({
                    "n": n,
                    "a": ia,
                    "b": ib,
                    "a_title": at,
                    "b_title": bt,
                    "words": c["words"],
                    "score": sc,
                    "mark": mk,
                    "side_a": if swapped { "b" } else { "a" },
                    "side_b": if swapped { "a" } else { "b" },
                }));
            } else {
                lost += 1;
            }
        }
    }
    cands.sort_by(|x, y| {
        y["score"]
            .as_f64()
            .unwrap_or(0.0)
            .partial_cmp(&x["score"].as_f64().unwrap_or(0.0))
            .unwrap_or(std::cmp::Ordering::Equal)
    });
    json!({
        "file": fname,
        "candidates": cands,
        "lost": lost,
        "missing": false,
        "marks_file": marks_path(home, ra_path, rb_path).file_name().unwrap().to_string_lossy(),
        "unreadable_marks": bad_marks,
        "count": counts["candidates"],
        "pairs": counts["pairs"],
        "threshold": counts["threshold"],
        "trace": trace,
    })
}

pub(super) fn build_kept_for(
    home: &Path,
    ra_path: &Path,
    rb_path: &Path,
    aix: &HashMap<String, usize>,
    bix: &HashMap<String, usize>,
) -> Vec<Value> {
    let kp = kept_path(home, ra_path, rb_path);
    if !kp.is_file() {
        return Vec::new();
    }
    let Ok(raw) = fs::read_to_string(&kp) else {
        return Vec::new();
    };
    let ra = ra_path.to_string_lossy().into_owned();
    let rb = rb_path.to_string_lossy().into_owned();
    let mut cur: BTreeMap<(String, String), Value> = BTreeMap::new();
    for line in raw.lines() {
        let Ok(m) = serde_json::from_str::<Value>(line) else {
            continue;
        };
        let Some(arr) = m.get("pair").and_then(|v| v.as_array()) else {
            continue;
        };
        let mut w = HashMap::new();
        for it in arr {
            if let Some(ia) = it.as_array() {
                if ia.len() == 2 {
                    if let (Some(r), Some(n)) = (ia[0].as_str(), ia[1].as_str()) {
                        w.insert(r.to_string(), n.to_string());
                    }
                }
            }
        }
        if !w.contains_key(&ra) || !w.contains_key(&rb) {
            continue;
        }
        let key = (w[&ra].clone(), w[&rb].clone());
        if m.get("kept").and_then(|v| v.as_bool()) == Some(true) {
            cur.insert(key, m);
        } else if m.get("kept").and_then(|v| v.as_bool()) == Some(false) {
            cur.remove(&key);
        }
    }
    let mut out = Vec::new();
    for ((x, y), e) in cur {
        if let (Some(&ia), Some(&ib)) = (aix.get(&x), bix.get(&y)) {
            let list_k = e["list"].as_str().unwrap_or("");
            let list_name = match list_k {
                "manual" => "Picked together",
                "across" => "Across the brains",
                "matches" => "Matches by name",
                "pairs" => "Two links apart",
                "similar" => "Similar notes",
                _ => "",
            };
            let when = e["when"].as_str().unwrap_or("");
            out.push(json!({
                "a": ia,
                "b": ib,
                "list": list_k,
                "list_name": list_name,
                "number": e.get("number").cloned().unwrap_or(Value::Null),
                "when": &when[..when.len().min(10)],
                "line": e["line"],
            }));
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_pushout_and_link_scores_known_answers() {
        let mut adj: BTreeMap<&str, BTreeSet<&str>> = BTreeMap::new();
        let mut link = |a: &'static str, b: &'static str| {
            adj.entry(a).or_default().insert(b);
            adj.entry(b).or_default().insert(a);
        };
        for t in ["p", "q", "x0", "x1", "x2", "x3", "x4", "x5", "x6", "x7"] {
            link("H", t);
        }
        for mid in ["S", "T"] {
            link(mid, "r");
            link(mid, "s");
        }
        link("p", "U");
        link("U", "q");

        let hub = link_scores(&adj, &"x0", &"x1").unwrap();
        let small = link_scores(&adj, &"r", &"s").unwrap();
        let both = link_scores(&adj, &"p", &"q").unwrap();
        assert!((hub.1 - 0.1).abs() < 1e-12);
        assert!((small.1 - 1.0).abs() < 1e-12);
        assert!((both.1 - 0.6).abs() < 1e-12);
        assert!(link_scores(&adj, &"r", &"x0").is_none());
    }
}
