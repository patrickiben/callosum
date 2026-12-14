use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet, VecDeque};
use std::path::Path;

use rayon::prelude::*;
use serde_json::{json, Value};

use crate::require;
use crate::util::{casefold, AppResult};
use crate::vault::{
    build_vault, norm_title, note_facts, require_clean_folder, scan_raw_notes, unkeyed_names,
    vault_fingerprint,
};

/// Native multi-core Rayon Brandes cap (10x browser WASM's 500-note cap).
pub const DESKTOP_BETWEENNESS_MAX_N: usize = 5000;

pub fn wcc(n: usize, uadj: &[Vec<usize>]) -> (Vec<Vec<usize>>, Vec<usize>) {
    let mut comp_id = vec![usize::MAX; n];
    let mut comps: Vec<Vec<usize>> = Vec::new();
    for start in 0..n {
        if comp_id[start] != usize::MAX {
            continue;
        }
        let cid = comps.len();
        comp_id[start] = cid;
        let mut q = VecDeque::new();
        q.push_back(start);
        let mut members = vec![start];
        while let Some(u) = q.pop_front() {
            for &v in &uadj[u] {
                if comp_id[v] == usize::MAX {
                    comp_id[v] = cid;
                    members.push(v);
                    q.push_back(v);
                }
            }
        }
        members.sort_unstable();
        comps.push(members);
    }
    let mut order: Vec<usize> = (0..comps.len()).collect();
    order.sort_by(|&a, &b| {
        comps[b]
            .len()
            .cmp(&comps[a].len())
            .then_with(|| comps[a][0].cmp(&comps[b][0]))
    });
    let mut remap = vec![0usize; comps.len()];
    for (new_idx, &old_idx) in order.iter().enumerate() {
        remap[old_idx] = new_idx;
    }
    let sorted_comps = order.into_iter().map(|i| comps[i].clone()).collect();
    let mapped_ids = comp_id.into_iter().map(|c| remap[c]).collect();
    (sorted_comps, mapped_ids)
}

pub fn tarjan_scc(n: usize, out_adj: &[Vec<usize>]) -> (Vec<Vec<usize>>, Vec<usize>) {
    let mut index_counter = 0usize;
    let mut indices = vec![usize::MAX; n];
    let mut lowlink = vec![0usize; n];
    let mut on_stack = vec![false; n];
    let mut tarjan_stack = Vec::new();
    let mut sccs: Vec<Vec<usize>> = Vec::new();

    for start in 0..n {
        if indices[start] != usize::MAX {
            continue;
        }
        indices[start] = index_counter;
        lowlink[start] = index_counter;
        index_counter += 1;
        tarjan_stack.push(start);
        on_stack[start] = true;
        let mut call_stack = vec![(start, 0usize)];

        while let Some((u, pos)) = call_stack.last_mut() {
            let u_val = *u;
            let nbrs = &out_adj[u_val];
            if *pos < nbrs.len() {
                let v = nbrs[*pos];
                *pos += 1;
                if indices[v] == usize::MAX {
                    indices[v] = index_counter;
                    lowlink[v] = index_counter;
                    index_counter += 1;
                    tarjan_stack.push(v);
                    on_stack[v] = true;
                    call_stack.push((v, 0));
                } else if on_stack[v] && indices[v] < lowlink[u_val] {
                    lowlink[u_val] = indices[v];
                }
            } else {
                call_stack.pop();
                if let Some(&(parent, _)) = call_stack.last() {
                    if lowlink[u_val] < lowlink[parent] {
                        lowlink[parent] = lowlink[u_val];
                    }
                }
                if lowlink[u_val] == indices[u_val] {
                    let mut comp = Vec::new();
                    while let Some(w) = tarjan_stack.pop() {
                        on_stack[w] = false;
                        comp.push(w);
                        if w == u_val {
                            break;
                        }
                    }
                    comp.sort_unstable();
                    sccs.push(comp);
                }
            }
        }
    }

    sccs.sort_by(|a, b| b.len().cmp(&a.len()).then_with(|| a[0].cmp(&b[0])));
    let mut scc_size = vec![1usize; n];
    for comp in &sccs {
        let sz = comp.len();
        for &u in comp {
            scc_size[u] = sz;
        }
    }
    (sccs, scc_size)
}

pub fn articulation_and_bridges(n: usize, uadj: &[Vec<usize>]) -> (Vec<bool>, Vec<(usize, usize)>) {
    let mut disc = vec![usize::MAX; n];
    let mut low = vec![0usize; n];
    let mut parent = vec![usize::MAX; n];
    let mut child_count = vec![0usize; n];
    let mut is_ap = vec![false; n];
    let mut bridges = Vec::new();
    let mut timer = 0usize;

    for start in 0..n {
        if disc[start] != usize::MAX {
            continue;
        }
        disc[start] = timer;
        low[start] = timer;
        timer += 1;
        let mut stack = vec![(start, 0usize)];
        while let Some((u, pos)) = stack.last_mut() {
            let u_val = *u;
            let nbrs = &uadj[u_val];
            if *pos < nbrs.len() {
                let v = nbrs[*pos];
                *pos += 1;
                if disc[v] == usize::MAX {
                    parent[v] = u_val;
                    child_count[u_val] += 1;
                    disc[v] = timer;
                    low[v] = timer;
                    timer += 1;
                    stack.push((v, 0));
                } else if v != parent[u_val] && disc[v] < low[u_val] {
                    low[u_val] = disc[v];
                }
            } else {
                stack.pop();
                let p = parent[u_val];
                if p != usize::MAX {
                    if low[u_val] < low[p] {
                        low[p] = low[u_val];
                    }
                    if parent[p] != usize::MAX && low[u_val] >= disc[p] {
                        is_ap[p] = true;
                    }
                    if low[u_val] > disc[p] {
                        bridges.push((p.min(u_val), p.max(u_val)));
                    }
                } else if child_count[u_val] > 1 {
                    is_ap[u_val] = true;
                }
            }
        }
    }
    bridges.sort_unstable();
    (is_ap, bridges)
}

pub fn pagerank(
    n: usize,
    out_adj: &[Vec<usize>],
    damping: f64,
    tol: f64,
    max_iter: usize,
) -> AppResult<(Vec<f64>, Value)> {
    require!(
        damping > 0.0 && damping < 1.0,
        "PageRank damping factor must lie strictly between 0 and 1."
    );
    if n == 0 {
        return Ok((
            Vec::new(),
            json!({"converged": true, "iterations": 0, "l1_residual": 0.0, "damping": damping, "mass_error": 0.0}),
        ));
    }
    let nf = n as f64;
    let mut r = vec![1.0 / nf; n];
    let out_deg: Vec<usize> = out_adj.iter().map(Vec::len).collect();
    let mut residual = 0.0;
    let mut converged = false;
    let mut iters = 0usize;
    let base = (1.0 - damping) / nf;

    for it in 1..=max_iter {
        iters = it;
        let dangling: f64 = (0..n)
            .filter(|&i| out_deg[i] == 0)
            .map(|i| r[i])
            .sum();
        let mut nxt = vec![base + damping * dangling / nf; n];
        for u in 0..n {
            let deg = out_deg[u];
            if deg > 0 {
                let share = damping * r[u] / (deg as f64);
                for &v in &out_adj[u] {
                    nxt[v] += share;
                }
            }
        }
        residual = nxt
            .iter()
            .zip(r.iter())
            .map(|(a, b)| (a - b).abs())
            .sum();
        r = nxt;
        if residual < tol {
            converged = true;
            break;
        }
    }
    let mass_err = (r.iter().sum::<f64>() - 1.0).abs();
    require!(
        mass_err <= 1e-9,
        "PageRank probability mass drifted by {:.3e}",
        mass_err
    );
    Ok((
        r,
        json!({
            "converged": converged,
            "iterations": iters,
            "l1_residual": residual,
            "damping": damping,
            "mass_error": mass_err,
        }),
    ))
}

/// Multi-core Rayon exact unweighted Brandes betweenness centrality normalized to [0, 1].
/// Reduces per-source dependency vectors in deterministic source order `0..n` so floating-point
/// summation matches sequential Brandes bit-for-bit!
pub fn brandes_betweenness(n: usize, adj: &[Vec<usize>]) -> Vec<f64> {
    if n == 0 {
        return Vec::new();
    }
    let per_source: Vec<Vec<f64>> = (0..n)
        .into_par_iter()
        .map(|s| {
            let mut stack = Vec::with_capacity(n);
            let mut pred: Vec<Vec<usize>> = vec![Vec::new(); n];
            let mut sigma = vec![0.0f64; n];
            sigma[s] = 1.0;
            let mut dist = vec![-1i32; n];
            dist[s] = 0;
            let mut q = VecDeque::with_capacity(n);
            q.push_back(s);
            while let Some(v) = q.pop_front() {
                stack.push(v);
                let dv = dist[v];
                for &w in &adj[v] {
                    if dist[w] < 0 {
                        q.push_back(w);
                        dist[w] = dv + 1;
                    }
                    if dist[w] == dv + 1 {
                        sigma[w] += sigma[v];
                        pred[w].push(v);
                    }
                }
            }
            let mut delta = vec![0.0f64; n];
            while let Some(w) = stack.pop() {
                let coeff = (1.0 + delta[w]) / sigma[w];
                for &v in &pred[w] {
                    delta[v] += sigma[v] * coeff;
                }
            }
            delta[s] = 0.0;
            delta
        })
        .collect();

    let mut cb = vec![0.0f64; n];
    for delta in per_source {
        for w in 0..n {
            cb[w] += delta[w];
        }
    }
    let scale = if n > 2 {
        1.0 / (((n - 1) * (n - 2)) as f64)
    } else {
        0.0
    };
    cb.into_iter().map(|val| val * scale).collect()
}

pub fn clustering_and_triangles(
    n: usize,
    uadj_sets: &[HashSet<usize>],
) -> (Vec<f64>, usize, f64, f64) {
    let mut local = vec![0.0f64; n];
    let mut closed_triples = 0usize;
    let mut open_wedges = 0usize;
    for u in 0..n {
        let mut nbrs: Vec<usize> = uadj_sets[u].iter().copied().collect();
        nbrs.sort_unstable();
        let d = nbrs.len();
        if d < 2 {
            continue;
        }
        let mut links = 0usize;
        for (idx, &v) in nbrs.iter().enumerate() {
            let sv = &uadj_sets[v];
            for &w in &nbrs[(idx + 1)..] {
                if sv.contains(&w) {
                    links += 1;
                }
            }
        }
        let possible = d * (d - 1) / 2;
        local[u] = (links as f64) / (possible as f64);
        closed_triples += links;
        open_wedges += possible;
    }
    let triangles = closed_triples / 3;
    let transitivity = if open_wedges > 0 {
        (closed_triples as f64) / (open_wedges as f64)
    } else {
        0.0
    };
    let mean_local = if n > 0 {
        local.iter().sum::<f64>() / (n as f64)
    } else {
        0.0
    };
    (local, triangles, transitivity, mean_local)
}

pub fn analyze_vault(root: &Path, betweenness_cap: usize) -> AppResult<Value> {
    let clean_root = require_clean_folder(root)?;
    let fp = vault_fingerprint(&clean_root)?;
    let built = build_vault(&clean_root)?;
    let note_keys: Vec<String> = built
        .nodes
        .iter()
        .filter(|(_, v)| v.kind == "note")
        .map(|(k, _)| k.clone())
        .collect();
    let n = note_keys.len();
    let idx: HashMap<&str, usize> = note_keys
        .iter()
        .enumerate()
        .map(|(i, k)| (k.as_str(), i))
        .collect();
    let facts = note_facts(&clean_root, &built.nodes);
    let (hashes, raw_fm) = scan_raw_notes(&clean_root, &note_keys)?;
    let unkeyed = unkeyed_names(&built.nodes);

    let titles: Vec<String> = note_keys
        .iter()
        .map(|k| {
            facts
                .get(k)
                .map(|f| f.t.clone())
                .filter(|s| !s.is_empty())
                .or_else(|| {
                    built.nodes[k]
                        .title_field
                        .clone()
                        .filter(|s| !s.is_empty())
                })
                .unwrap_or_else(|| built.nodes[k].label.clone())
        })
        .collect();
    let files: Vec<String> = note_keys.iter().map(|k| k[5..].to_string()).collect();
    let is_unkeyed: Vec<bool> = note_keys
        .iter()
        .map(|k| unkeyed.contains(&norm_title(&built.nodes[k].label)))
        .collect();

    let mut dir_set: BTreeSet<(usize, usize)> = BTreeSet::new();
    let mut self_loop_set: BTreeSet<String> = BTreeSet::new();
    for (u, v, kind) in &built.edges {
        if kind == "links_to" {
            if let (Some(&iu), Some(&iv)) = (idx.get(u.as_str()), idx.get(v.as_str())) {
                if iu != iv {
                    dir_set.insert((iu, iv));
                } else {
                    self_loop_set.insert(titles[iu].clone());
                }
            }
        }
    }
    let dir_edges: Vec<(usize, usize)> = dir_set.iter().copied().collect();
    let self_loops: Vec<String> = self_loop_set.into_iter().collect();
    let undir_edges: Vec<(usize, usize)> = dir_edges
        .iter()
        .map(|&(u, v)| (u.min(v), u.max(v)))
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect();

    let mut out_adj = vec![Vec::new(); n];
    let mut in_deg = vec![0usize; n];
    let mut uadj_sets: Vec<HashSet<usize>> = vec![HashSet::new(); n];
    for &(u, v) in &dir_edges {
        out_adj[u].push(v);
        in_deg[v] += 1;
    }
    for &(u, v) in &undir_edges {
        uadj_sets[u].insert(v);
        uadj_sets[v].insert(u);
    }
    let uadj: Vec<Vec<usize>> = uadj_sets
        .iter()
        .map(|s| {
            let mut v: Vec<usize> = s.iter().copied().collect();
            v.sort_unstable();
            v
        })
        .collect();
    let out_deg: Vec<usize> = out_adj.iter().map(Vec::len).collect();
    let undir_deg: Vec<usize> = uadj.iter().map(Vec::len).collect();

    let (wccs, node_wcc) = wcc(n, &uadj);
    let (sccs, scc_size) = tarjan_scc(n, &out_adj);
    let (is_ap, bridges) = articulation_and_bridges(n, &uadj);
    let (pr, pr_meta) = pagerank(n, &out_adj, 0.85, 1e-11, 250)?;

    let (btw_undir, btw_dir, btw_status): (Vec<Option<f64>>, Vec<Option<f64>>, String) =
        if n <= betweenness_cap {
            let bu = brandes_betweenness(n, &uadj);
            let bd = brandes_betweenness(n, &out_adj);
            (
                bu.into_iter().map(Some).collect(),
                bd.into_iter().map(Some).collect(),
                "exact".to_string(),
            )
        } else {
            (
                vec![None; n],
                vec![None; n],
                format!("skipped_over_{}", betweenness_cap),
            )
        };

    let (local_c, triangles, transitivity, mean_clustering) =
        clustering_and_triangles(n, &uadj_sets);

    let reciprocal = dir_edges
        .iter()
        .filter(|&&(u, v)| dir_set.contains(&(v, u)))
        .count();
    let reciprocity = if !dir_edges.is_empty() {
        (reciprocal as f64) / (dir_edges.len() as f64)
    } else {
        0.0
    };
    let dir_density = if n > 1 {
        (dir_edges.len() as f64) / ((n * (n - 1)) as f64)
    } else {
        0.0
    };
    let undir_density = if n > 1 {
        (2.0 * (undir_edges.len() as f64)) / ((n * (n - 1)) as f64)
    } else {
        0.0
    };

    let mut unresolved_sources: HashMap<String, Vec<String>> = HashMap::new();
    let mut tag_counts: BTreeMap<String, usize> = BTreeMap::new();
    for (u, v, kind) in &built.edges {
        if kind == "links_to" {
            if let (Some(&iu), Some(vn)) = (idx.get(u.as_str()), built.nodes.get(v)) {
                if vn.kind == "unresolved" {
                    unresolved_sources
                        .entry(vn.label.clone())
                        .or_default()
                        .push(titles[iu].clone());
                }
            }
        } else if kind == "tagged_with" {
            if let Some(vn) = built.nodes.get(v) {
                if vn.kind == "tag" {
                    *tag_counts.entry(vn.label.clone()).or_default() += 1;
                }
            }
        }
    }

    let mut dead_entries: Vec<(String, Vec<String>)> = unresolved_sources.into_iter().collect();
    dead_entries.sort_by(|a, b| {
        b.1.len()
            .cmp(&a.1.len())
            .then_with(|| casefold(&a.0).cmp(&casefold(&b.0)))
    });
    let dead_link_refs: usize = dead_entries.iter().map(|(_, s)| s.len()).sum();
    let dead_links: Vec<Value> = dead_entries
        .into_iter()
        .map(|(target, srcs)| {
            let mut uniq: Vec<String> = srcs.iter().cloned().collect::<BTreeSet<_>>().into_iter().collect();
            uniq.truncate(12);
            json!({"target": target, "count": srcs.len(), "sources": uniq})
        })
        .collect();

    let mut fm_keys_order: Vec<String> = Vec::new();
    let mut fm_counts: HashMap<String, usize> = HashMap::new();
    let mut notes_with_fm = 0usize;
    for k in &note_keys {
        if let Some(fdict) = raw_fm.get(k) {
            if !fdict.is_empty() {
                notes_with_fm += 1;
            }
            for fk in fdict.keys() {
                if !fm_counts.contains_key(fk) {
                    fm_keys_order.push(fk.clone());
                }
                *fm_counts.entry(fk.clone()).or_default() += 1;
            }
        }
    }
    fm_keys_order.sort_by(|a, b| fm_counts[b].cmp(&fm_counts[a]));
    let frontmatter_keys: Vec<Value> = fm_keys_order
        .into_iter()
        .take(50)
        .map(|k| json!({"key": k, "count": fm_counts[&k]}))
        .collect();

    let orphans: Vec<String> = (0..n).filter(|&i| undir_deg[i] == 0).map(|i| titles[i].clone()).collect();
    let sinks: Vec<String> = (0..n).filter(|&i| in_deg[i] > 0 && out_deg[i] == 0).map(|i| titles[i].clone()).collect();
    let sources: Vec<String> = (0..n).filter(|&i| out_deg[i] > 0 && in_deg[i] == 0).map(|i| titles[i].clone()).collect();
    let unkeyed_notes: Vec<String> = (0..n)
        .filter(|&i| is_unkeyed[i])
        .map(|i| format!("{} ({})", titles[i], files[i]))
        .collect();
    let ap_names: Vec<String> = (0..n).filter(|&i| is_ap[i]).map(|i| titles[i].clone()).collect();
    let bridge_names: Vec<Value> = bridges
        .iter()
        .take(150)
        .map(|&(u, v)| json!([titles[u], titles[v]]))
        .collect();
    let cycle_sccs: Vec<Value> = sccs
        .iter()
        .filter(|c| c.len() > 1)
        .take(60)
        .map(|comp| json!(comp.iter().map(|&u| titles[u].clone()).collect::<Vec<_>>()))
        .collect();
    let cycle_scc_count = sccs.iter().filter(|c| c.len() > 1).count();

    let mut node_order: Vec<usize> = (0..n).collect();
    node_order.sort_by(|&a, &b| {
        pr[b]
            .partial_cmp(&pr[a])
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| undir_deg[b].cmp(&undir_deg[a]))
            .then_with(|| casefold(&titles[a]).cmp(&casefold(&titles[b])))
    });

    let node_rows: Vec<Value> = node_order
        .into_iter()
        .map(|i| {
            json!({
                "index": i,
                "title": titles[i],
                "file": files[i],
                "sha256": hashes.get(&note_keys[i]).cloned().unwrap_or_default(),
                "in_deg": in_deg[i],
                "out_deg": out_deg[i],
                "undir_deg": undir_deg[i],
                "pagerank": pr[i],
                "betweenness": btw_undir[i],
                "directed_betweenness": btw_dir[i],
                "clustering": local_c[i],
                "is_articulation": is_ap[i],
                "unkeyed": is_unkeyed[i],
                "scc_size": scc_size[i],
                "wcc_id": node_wcc[i],
            })
        })
        .collect();

    Ok(json!({
        "fingerprint": fp,
        "summary": {
            "notes": n,
            "directed_edges": dir_edges.len(),
            "undirected_edges": undir_edges.len(),
            "self_loops": self_loops.len(),
            "directed_density": dir_density,
            "undirected_density": undir_density,
            "reciprocity": reciprocity,
            "mean_undir_degree": if n > 0 { 2.0 * (undir_edges.len() as f64) / (n as f64) } else { 0.0 },
            "max_in_degree": in_deg.into_iter().max().unwrap_or(0),
            "max_out_degree": out_deg.into_iter().max().unwrap_or(0),
            "wcc_count": wccs.len(),
            "largest_wcc": wccs.first().map(Vec::len).unwrap_or(0),
            "scc_count": sccs.len(),
            "largest_scc": sccs.first().map(Vec::len).unwrap_or(0),
            "cycle_scc_count": cycle_scc_count,
            "articulation_count": ap_names.len(),
            "bridge_count": bridges.len(),
            "triangles": triangles,
            "transitivity": transitivity,
            "mean_clustering": mean_clustering,
            "orphan_count": orphans.len(),
            "sink_count": sinks.len(),
            "source_count": sources.len(),
            "unkeyed_count": unkeyed_notes.len(),
            "notes_with_frontmatter": notes_with_fm,
            "dead_link_targets": dead_links.len(),
            "dead_link_refs": dead_link_refs,
            "tag_count": tag_counts.len(),
            "pagerank_meta": pr_meta,
            "betweenness_status": btw_status,
        },
        "nodes": node_rows,
        "articulation_points": ap_names,
        "bridges": bridge_names,
        "cycle_sccs": cycle_sccs,
        "self_loops": self_loops.into_iter().take(60).collect::<Vec<_>>(),
        "orphans": orphans.into_iter().take(150).collect::<Vec<_>>(),
        "sinks": sinks.into_iter().take(150).collect::<Vec<_>>(),
        "sources": sources.into_iter().take(150).collect::<Vec<_>>(),
        "unkeyed_notes": unkeyed_notes.into_iter().take(150).collect::<Vec<_>>(),
        "dead_links": dead_links.into_iter().take(150).collect::<Vec<_>>(),
        "tags": tag_counts.into_iter().take(50).map(|(k, v)| json!({"tag": k, "count": v})).collect::<Vec<_>>(),
        "frontmatter_keys": frontmatter_keys,
    }))
}


mod diff;
pub use self::diff::*;
