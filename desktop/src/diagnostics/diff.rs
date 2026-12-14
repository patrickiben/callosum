use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::path::Path;

use serde_json::{json, Value};

use crate::util::{casefold, AppResult};
use crate::vault::{
    build_vault, scan_raw_notes,
};
use super::*;

pub fn diff_vaults(root_a: &Path, root_b: &Path, betweenness_cap: usize) -> AppResult<Value> {
    let diag_a = analyze_vault(root_a, betweenness_cap)?;
    let diag_b = analyze_vault(root_b, betweenness_cap)?;

    let raw_entries = |root: &Path| -> AppResult<_> {
        let built = build_vault(root)?;
        let note_keys: Vec<String> = built
            .nodes
            .iter()
            .filter(|(_, v)| v.kind == "note")
            .map(|(k, _)| k.clone())
            .collect();
        let (hashes, _) = scan_raw_notes(root, &note_keys)?;
        Ok((built.nodes, built.edges, note_keys, hashes))
    };

    let (nodes_a, edges_a, keys_a, hashes_a) = raw_entries(root_a)?;
    let (nodes_b, edges_b, keys_b, hashes_b) = raw_entries(root_b)?;

    let mut dup_titles: HashSet<String> = HashSet::new();
    for (ns, ks) in [(&nodes_a, &keys_a), (&nodes_b, &keys_b)] {
        let mut seen: HashMap<String, usize> = HashMap::new();
        for k in ks {
            let t = ns[k]
                .title_field
                .as_ref()
                .filter(|s| !s.is_empty())
                .unwrap_or(&ns[k].label);
            *seen.entry(casefold(t)).or_default() += 1;
        }
        for (c, cnt) in seen {
            if cnt > 1 {
                dup_titles.insert(c);
            }
        }
    }

    let extract = |nodes: &BTreeMap<String, crate::vault::VaultNode>,
                   edges: &[(String, String, String)],
                   note_keys: &[String],
                   hashes: &HashMap<String, String>| {
        let mut by_title: BTreeMap<String, (String, String, String)> = BTreeMap::new();
        let mut key_to_title: HashMap<String, String> = HashMap::new();
        for k in note_keys {
            let rel = &k[5..];
            let t = nodes[k]
                .title_field
                .as_ref()
                .filter(|s| !s.is_empty())
                .unwrap_or(&nodes[k].label);
            let canon = casefold(t);
            let label = if dup_titles.contains(&canon) || by_title.contains_key(&canon) {
                format!("{} ({})", t, rel)
            } else {
                t.clone()
            };
            by_title.insert(
                casefold(&label),
                (
                    label.clone(),
                    hashes.get(k).cloned().unwrap_or_default(),
                    rel.to_string(),
                ),
            );
            key_to_title.insert(k.clone(), label);
        }
        let mut elinks: BTreeSet<(String, String)> = BTreeSet::new();
        for (u, v, kind) in edges {
            if kind == "links_to" && u != v {
                if let (Some(tu), Some(tv)) = (key_to_title.get(u), key_to_title.get(v)) {
                    elinks.insert((tu.clone(), tv.clone()));
                }
            }
        }
        (by_title, elinks)
    };

    let (na, ea) = extract(&nodes_a, &edges_a, &keys_a, &hashes_a);
    let (nb, eb) = extract(&nodes_b, &edges_b, &keys_b, &hashes_b);

    let mut added_notes: Vec<String> = nb
        .iter()
        .filter(|(k, _)| !na.contains_key(*k))
        .map(|(_, v)| v.0.clone())
        .collect();
    added_notes.sort();
    let mut removed_notes: Vec<String> = na
        .iter()
        .filter(|(k, _)| !nb.contains_key(*k))
        .map(|(_, v)| v.0.clone())
        .collect();
    removed_notes.sort();

    let mut modified_notes = Vec::new();
    let mut unchanged_notes = Vec::new();
    let mut shared_keys = Vec::new();
    for (k, vb) in &nb {
        if let Some(va) = na.get(k) {
            shared_keys.push(k.clone());
            if va.1 != vb.1 {
                modified_notes.push(vb.0.clone());
            } else {
                unchanged_notes.push(vb.0.clone());
            }
        }
    }
    modified_notes.sort();
    unchanged_notes.sort();

    let added_edges: Vec<(String, String)> = eb.difference(&ea).cloned().collect();
    let removed_edges: Vec<(String, String)> = ea.difference(&eb).cloned().collect();
    let persisted_edges = ea.intersection(&eb).count();

    let row_a: HashMap<&str, &Value> = diag_a["nodes"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(|r| Some((r["file"].as_str()?, r)))
        .collect();
    let row_b: HashMap<&str, &Value> = diag_b["nodes"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(|r| Some((r["file"].as_str()?, r)))
        .collect();

    let mut movers: Vec<Value> = Vec::new();
    for k in &shared_keys {
        let fa = &na[k].2;
        let fb = &nb[k].2;
        if let (Some(ra), Some(rb)) = (row_a.get(fa.as_str()), row_b.get(fb.as_str())) {
            let pra = ra["pagerank"].as_f64().unwrap_or(0.0);
            let prb = rb["pagerank"].as_f64().unwrap_or(0.0);
            let in_a = ra["in_deg"].as_i64().unwrap_or(0);
            let in_b = rb["in_deg"].as_i64().unwrap_or(0);
            let out_a = ra["out_deg"].as_i64().unwrap_or(0);
            let out_b = rb["out_deg"].as_i64().unwrap_or(0);
            movers.push(json!({
                "title": nb[k].0,
                "pr_a": pra,
                "pr_b": prb,
                "delta": prb - pra,
                "in_delta": in_b - in_a,
                "out_delta": out_b - out_a,
            }));
        }
    }
    movers.sort_by(|a, b| {
        let da = a["delta"].as_f64().unwrap_or(0.0).abs();
        let db = b["delta"].as_f64().unwrap_or(0.0).abs();
        db.partial_cmp(&da)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| {
                casefold(a["title"].as_str().unwrap_or(""))
                    .cmp(&casefold(b["title"].as_str().unwrap_or("")))
            })
    });

    let sa = &diag_a["summary"];
    let sb = &diag_b["summary"];
    let idelta = |k: &str| sb[k].as_i64().unwrap_or(0) - sa[k].as_i64().unwrap_or(0);
    let fdelta = |k: &str| sb[k].as_f64().unwrap_or(0.0) - sa[k].as_f64().unwrap_or(0.0);

    Ok(json!({
        "fingerprint_a": diag_a["fingerprint"],
        "fingerprint_b": diag_b["fingerprint"],
        "baseline": sa,
        "updated": sb,
        "deltas": {
            "notes": idelta("notes"),
            "directed_edges": idelta("directed_edges"),
            "undirected_edges": idelta("undirected_edges"),
            "directed_density": fdelta("directed_density"),
            "reciprocity": fdelta("reciprocity"),
            "wcc_count": idelta("wcc_count"),
            "scc_count": idelta("scc_count"),
            "articulation_count": idelta("articulation_count"),
            "bridge_count": idelta("bridge_count"),
            "triangles": idelta("triangles"),
            "orphan_count": idelta("orphan_count"),
            "dead_link_targets": idelta("dead_link_targets"),
        },
        "counts": {
            "added_notes": added_notes.len(),
            "removed_notes": removed_notes.len(),
            "modified_notes": modified_notes.len(),
            "unchanged_notes": unchanged_notes.len(),
            "added_edges": added_edges.len(),
            "removed_edges": removed_edges.len(),
            "persisted_edges": persisted_edges,
        },
        "added_notes": added_notes.into_iter().take(250).collect::<Vec<_>>(),
        "removed_notes": removed_notes.into_iter().take(250).collect::<Vec<_>>(),
        "modified_notes": modified_notes.into_iter().take(250).collect::<Vec<_>>(),
        "added_edges": added_edges.into_iter().take(250).map(|(u, v)| json!([u, v])).collect::<Vec<_>>(),
        "removed_edges": removed_edges.into_iter().take(250).map(|(u, v)| json!([u, v])).collect::<Vec<_>>(),
        "top_pagerank_movers": movers.into_iter().take(30).collect::<Vec<_>>(),
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_tarjan_pagerank_brandes_and_triangles_exact_fractions() {
        let out_adj = vec![vec![1], vec![2], vec![0, 3], vec![4], vec![]];
        let uadj = vec![vec![1, 2], vec![0, 2], vec![0, 1, 3], vec![2, 4], vec![3]];
        let uadj_sets: Vec<HashSet<usize>> =
            uadj.iter().map(|v| v.iter().copied().collect()).collect();

        let (sccs, _) = tarjan_scc(5, &out_adj);
        let (is_ap, bridges) = articulation_and_bridges(5, &uadj);
        let (pr, pr_meta) = pagerank(5, &out_adj, 0.85, 1e-11, 250).unwrap();
        let bu = brandes_betweenness(5, &uadj);
        let bd = brandes_betweenness(5, &out_adj);
        let (_, tris, trans, _) = clustering_and_triangles(5, &uadj_sets);

        assert_eq!(sccs[0], vec![0, 1, 2]);
        assert_eq!(is_ap, vec![false, false, true, true, false]);
        assert_eq!(bridges, vec![(2, 3), (3, 4)]);
        assert_eq!(pr_meta["converged"].as_bool(), Some(true));
        assert!((pr.iter().sum::<f64>() - 1.0).abs() < 1e-11);
        for (g, w) in bu.iter().zip([0.0, 0.0, 2.0 / 3.0, 0.5, 0.0]) {
            assert!((g - w).abs() < 1e-12);
        }
        for (g, w) in bd
            .iter()
            .zip([1.0 / 12.0, 0.25, 5.0 / 12.0, 0.25, 0.0])
        {
            assert!((g - w).abs() < 1e-12);
        }
        assert_eq!(tris, 1);
        assert!((trans - 0.5).abs() < 1e-12);
    }
}
