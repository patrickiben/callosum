use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::path::Path;

use indexmap::IndexMap;
use num_bigint::BigUint;
use serde_json::{json, Value};

use crate::pushout::{
    link_scores, TaggedId,
};
use crate::tfidf::{cosine, SparseVec};
use crate::util::{py_fsum, sha256_str, AppResult};
use crate::vault::{build_vault, norm_title, unkeyed_names};

pub const LINK_SEED: &str = "callosum-link-chance-2026-11-16";
pub const RIDGE: f64 = 1.0;

pub fn not_keys(root: &Path, ids: &[String]) -> AppResult<HashSet<usize>> {
    let built = build_vault(root)?;
    let skip = unkeyed_names(&built.nodes);
    let mut out = HashSet::new();
    for (i, nid) in ids.iter().enumerate() {
        if let Some(node) = built.nodes.get(nid) {
            if skip.contains(&norm_title(&node.label)) {
                out.insert(i);
            }
        }
    }
    Ok(out)
}

pub fn note_links(root: &Path, ids: &[String]) -> AppResult<Vec<HashSet<usize>>> {
    let built = build_vault(root)?;
    let idx: HashMap<&str, usize> = ids.iter().enumerate().map(|(i, k)| (k.as_str(), i)).collect();
    let mut adj = vec![HashSet::new(); ids.len()];
    for (s, t, kind) in &built.edges {
        if kind == "links_to" && s != t {
            if let (Some(&ia), Some(&ib)) = (idx.get(s.as_str()), idx.get(t.as_str())) {
                adj[ia].insert(ib);
                adj[ib].insert(ia);
            }
        }
    }
    Ok(adj)
}

pub fn far_pairs(adj: &[HashSet<usize>]) -> Vec<(usize, usize)> {
    let mut out = Vec::new();
    for i in 0..adj.len() {
        for j in (i + 1)..adj.len() {
            if !adj[i].contains(&j) && adj[i].is_disjoint(&adj[j]) {
                out.push((i, j));
            }
        }
    }
    out
}

pub fn nearest_rank(sorted_asc: &[f64], q: f64) -> f64 {
    let n = sorted_asc.len();
    let idx = ((q * (n as f64)).ceil() as isize - 1).clamp(0, (n as isize) - 1) as usize;
    sorted_asc[idx]
}

pub fn one_to_one<T: Ord + Clone>(pairs: &[(T, T, f64)]) -> Vec<(T, T, f64)> {
    let mut sorted = pairs.to_vec();
    sorted.sort_by(|a, b| {
        b.2.partial_cmp(&a.2)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| a.0.cmp(&b.0))
            .then_with(|| a.1.cmp(&b.1))
    });
    let mut used_a = BTreeSet::new();
    let mut used_b = BTreeSet::new();
    let mut out = Vec::new();
    for (a, b, s) in sorted {
        if !used_a.contains(&a) && !used_b.contains(&b) {
            used_a.insert(a.clone());
            used_b.insert(b.clone());
            out.push((a, b, s));
        }
    }
    out
}

pub fn mutual_best<T: Ord + Clone>(pairs: &[(T, T, f64)]) -> Vec<(T, T, f64)> {
    let mut best_a: BTreeMap<T, (f64, T)> = BTreeMap::new();
    let mut best_b: BTreeMap<T, (f64, T)> = BTreeMap::new();
    for (a, b, s) in pairs {
        let replace_a = match best_a.get(a) {
            None => true,
            Some((bs, bb)) => (-*s).partial_cmp(&-*bs).unwrap_or(std::cmp::Ordering::Equal).then_with(|| b.cmp(bb)).is_lt(),
        };
        if replace_a {
            best_a.insert(a.clone(), (*s, b.clone()));
        }
        let replace_b = match best_b.get(b) {
            None => true,
            Some((bs, ba)) => (-*s).partial_cmp(&-*bs).unwrap_or(std::cmp::Ordering::Equal).then_with(|| a.cmp(ba)).is_lt(),
        };
        if replace_b {
            best_b.insert(b.clone(), (*s, a.clone()));
        }
    }
    let mut out: Vec<(T, T, f64)> = pairs
        .iter()
        .filter(|(a, b, _)| {
            best_a.get(a).is_some_and(|(_, bb)| bb == b)
                && best_b.get(b).is_some_and(|(_, ba)| ba == a)
        })
        .cloned()
        .collect();
    out.sort_by(|x, y| {
        x.0.cmp(&y.0)
            .then_with(|| x.1.cmp(&y.1))
            .then_with(|| x.2.partial_cmp(&y.2).unwrap_or(std::cmp::Ordering::Equal))
    });
    out
}

pub fn merged_if_all_glued<T: Ord + Clone>(pairs: &[(T, T, f64)]) -> Value {
    let mut parent: BTreeMap<(u8, T), (u8, T)> = BTreeMap::new();
    fn find<T: Ord + Clone>(parent: &mut BTreeMap<(u8, T), (u8, T)>, x: (u8, T)) -> (u8, T) {
        parent.entry(x.clone()).or_insert_with(|| x.clone());
        let mut cur = x;
        while parent[&cur] != cur {
            let gp = parent[&parent[&cur]].clone();
            parent.insert(cur.clone(), gp.clone());
            cur = gp;
        }
        cur
    }
    for (a, b, _) in pairs {
        let ra = find(&mut parent, (0, a.clone()));
        let rb = find(&mut parent, (1, b.clone()));
        parent.insert(ra, rb);
    }
    let keys: Vec<(u8, T)> = parent.keys().cloned().collect();
    let mut groups: BTreeMap<(u8, T), Vec<(u8, T)>> = BTreeMap::new();
    for x in keys {
        let r = find(&mut parent, x.clone());
        groups.entry(r).or_default().push(x);
    }
    let mut a_merged = 0usize;
    let mut b_merged = 0usize;
    let mut max_a = 0usize;
    let mut max_b = 0usize;
    for g in groups.values() {
        let na = g.iter().filter(|(s, _)| *s == 0).count();
        let nb = g.iter().filter(|(s, _)| *s == 1).count();
        if na > 1 {
            a_merged += na;
        }
        if nb > 1 {
            b_merged += nb;
        }
        max_a = max_a.max(na);
        max_b = max_b.max(nb);
    }
    json!({
        "groups": groups.len(),
        "a_notes_merged": a_merged,
        "b_notes_merged": b_merged,
        "largest_group_a": max_a,
        "largest_group_b": max_b,
    })
}

/// Degree-corrected stochastic block model BIC (`block_model.py::bic`).
pub fn block_model_bic<G: Ord + Clone + std::hash::Hash>(
    adj: &BTreeMap<usize, BTreeSet<usize>>,
    groups: &BTreeMap<usize, G>,
) -> f64 {
    let n = adj.len();
    if n == 0 {
        return 0.0;
    }
    let mut k_deg: BTreeMap<usize, usize> = BTreeMap::new();
    let mut kappa: IndexMap<G, usize> = IndexMap::new();
    let mut mrs: IndexMap<(G, G), usize> = IndexMap::new();
    let mut unique_groups: BTreeSet<G> = BTreeSet::new();

    for (i, nbrs) in adj {
        let ki = nbrs.len();
        k_deg.insert(*i, ki);
        let gi = groups[i].clone();
        unique_groups.insert(gi.clone());
        *kappa.entry(gi.clone()).or_default() += ki;
        for j in nbrs {
            let gj = groups[j].clone();
            *mrs.entry((gi.clone(), gj)).or_default() += 1;
        }
    }
    let m = (k_deg.values().sum::<usize>() as f64) / 2.0;
    let sum_k_ln_k = py_fsum(
        k_deg
            .values()
            .filter(|&&x| x > 0)
            .map(|&x| (x as f64) * (x as f64).ln()),
    );
    let group_part = 0.5
        * py_fsum(
            mrs.values()
                .filter(|&&v| v > 0)
                .map(|&v| (v as f64) * (v as f64).ln()),
        )
        - py_fsum(
            kappa
                .values()
                .filter(|&&v| v > 0)
                .map(|&v| (v as f64) * (v as f64).ln()),
        );
    let loglik = sum_k_ln_k + group_part - m;
    let k_cnt = unique_groups.len();
    let p = (k_cnt * (k_cnt + 1)) / 2 + n - k_cnt;
    let cap_n = ((n * (n + 1)) / 2) as f64;
    -2.0 * loglik + (p as f64) * cap_n.ln()
}

pub fn mann_whitney_auc(pos: &[f64], neg: &[f64]) -> Option<f64> {
    if pos.is_empty() || neg.is_empty() {
        return None;
    }
    let mut allv: Vec<(f64, u8)> = Vec::with_capacity(pos.len() + neg.len());
    for &s in pos {
        allv.push((s, 1));
    }
    for &s in neg {
        allv.push((s, 0));
    }
    allv.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal));
    let mut rank_sum = 0.0;
    let mut i = 0usize;
    while i < allv.len() {
        let mut j = i;
        while j + 1 < allv.len() && allv[j + 1].0 == allv[i].0 {
            j += 1;
        }
        let r = ((i + j) as f64) / 2.0 + 1.0;
        let pos_ties = allv[i..=j].iter().filter(|t| t.1 == 1).count() as f64;
        rank_sum += r * pos_ties;
        i = j + 1;
    }
    let npos = pos.len() as f64;
    let nneg = neg.len() as f64;
    Some((rank_sum - npos * (npos + 1.0) / 2.0) / (npos * nneg))
}

fn solve_linear(a: &[Vec<f64>], b: &[f64]) -> Vec<f64> {
    let n = b.len();
    let mut m: Vec<Vec<f64>> = a
        .iter()
        .enumerate()
        .map(|(i, row)| {
            let mut r = row.clone();
            r.push(b[i]);
            r
        })
        .collect();
    for c in 0..n {
        let p = (c..n)
            .max_by(|&r1, &r2| {
                m[r1][c]
                    .abs()
                    .partial_cmp(&m[r2][c].abs())
                    .unwrap_or(std::cmp::Ordering::Equal)
            })
            .unwrap_or(c);
        m.swap(c, p);
        if m[c][c].abs() > 0.0 {
            for r in 0..n {
                if r != c {
                    let f = m[r][c] / m[c][c];
                    for k in c..=n {
                        m[r][k] -= f * m[c][k];
                    }
                }
            }
        }
    }
    (0..n).map(|i| m[i][n] / m[i][i]).collect()
}

pub fn ridge_logit_fit(x_rows: &[Vec<f64>], y: &[u8], ridge: f64, iters: usize) -> Vec<f64> {
    let d = x_rows[0].len() + 1;
    let mut beta = vec![0.0; d];
    for _ in 0..iters {
        let mut g = vec![0.0; d];
        let mut h = vec![vec![0.0; d]; d];
        for (x, &yy) in x_rows.iter().zip(y.iter()) {
            let mut xx = Vec::with_capacity(d);
            xx.push(1.0);
            xx.extend_from_slice(x);
            let z: f64 = beta
                .iter()
                .zip(xx.iter())
                .map(|(b, v)| b * v)
                .sum::<f64>()
                .clamp(-30.0, 30.0);
            let p = 1.0 / (1.0 + (-z).exp());
            let w = p * (1.0 - p);
            let diff = (yy as f64) - p;
            for a in 0..d {
                g[a] += diff * xx[a];
                for c in a..d {
                    h[a][c] += w * xx[a] * xx[c];
                }
            }
        }
        for a in 0..d {
            for c in 0..a {
                h[a][c] = h[c][a];
            }
            if a > 0 {
                g[a] -= ridge * beta[a];
                h[a][a] += ridge;
            }
        }
        let step = solve_linear(&h, &g);
        let mut max_s = 0.0f64;
        for i in 0..d {
            beta[i] += step[i];
            max_s = max_s.max(step[i].abs());
        }
        if max_s < 1e-10 {
            break;
        }
    }
    beta
}

#[derive(Clone, Copy)]
struct FeatRow {
    t: f64,
    ra: f64,
    deg: f64,
}

struct RidgeLinkModel {
    mu: [f64; 3],
    sd: [f64; 3],
    beta: Vec<f64>,
}

impl RidgeLinkModel {
    fn fit(rows: &[FeatRow], y: &[u8]) -> Self {
        let n = rows.len() as f64;
        let mu = [
            rows.iter().map(|r| r.t).sum::<f64>() / n,
            rows.iter().map(|r| r.ra).sum::<f64>() / n,
            rows.iter().map(|r| r.deg).sum::<f64>() / n,
        ];
        let sd_of = |vals: Vec<f64>, m: f64| -> f64 {
            let v = (vals.into_iter().map(|x| (x - m) * (x - m)).sum::<f64>() / n).sqrt();
            if v == 0.0 {
                1.0
            } else {
                v
            }
        };
        let sd = [
            sd_of(rows.iter().map(|r| r.t).collect(), mu[0]),
            sd_of(rows.iter().map(|r| r.ra).collect(), mu[1]),
            sd_of(rows.iter().map(|r| r.deg).collect(), mu[2]),
        ];
        let z_rows: Vec<Vec<f64>> = rows
            .iter()
            .map(|r| {
                vec![
                    (r.t - mu[0]) / sd[0],
                    (r.ra - mu[1]) / sd[1],
                    (r.deg - mu[2]) / sd[2],
                ]
            })
            .collect();
        let beta = ridge_logit_fit(&z_rows, y, RIDGE, 100);
        Self { mu, sd, beta }
    }

    fn chance(&self, r: FeatRow) -> f64 {
        let z0 = (r.t - self.mu[0]) / self.sd[0];
        let z1 = (r.ra - self.mu[1]) / self.sd[1];
        let z2 = (r.deg - self.mu[2]) / self.sd[2];
        let s = (self.beta[0] + self.beta[1] * z0 + self.beta[2] * z1 + self.beta[3] * z2)
            .clamp(-30.0, 30.0);
        1.0 / (1.0 + (-s).exp())
    }
}

fn pair_feat(
    adj: &BTreeMap<TaggedId, BTreeSet<TaggedId>>,
    ta: &SparseVec,
    tb: &SparseVec,
    ua: &TaggedId,
    ub: &TaggedId,
    present: bool,
) -> FeatRow {
    let sc = link_scores(adj, ua, ub);
    let linked = present
        && adj.get(ua).is_some_and(|s| s.contains(ub))
        && adj.get(ub).is_some_and(|s| s.contains(ua));
    let rem = usize::from(linked);
    let ka = adj.get(ua).map(|s| s.len()).unwrap_or(0).saturating_sub(rem);
    let kb = adj.get(ub).map(|s| s.len()).unwrap_or(0).saturating_sub(rem);
    FeatRow {
        t: cosine(ta, tb),
        ra: sc.map(|v| v.1).unwrap_or(0.0),
        deg: (((ka + 1) * (kb + 1)) as f64).ln(),
    }
}

fn hfold(tag: &str, a: &str, b: &str) -> usize {
    let digest = sha256_str(&format!("{}|{}|{}|{}", LINK_SEED, tag, a, b));
    let n = BigUint::parse_bytes(digest.as_bytes(), 16).unwrap_or_default();
    let rem = n % 5u32;
    rem.to_u32_digits().first().copied().unwrap_or(0) as usize
}


mod connect;
pub use self::connect::*;
