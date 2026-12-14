use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet, VecDeque};

use rayon::prelude::*;
use serde_json::{json, Value};

use crate::require;
use crate::util::{py_fmean, py_fsum, AppResult, PyMt19937};

pub const ALPHA_SWEEP_GRID: [f64; 9] = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9];
pub const ALPHA_DEFAULT_GRID: [f64; 3] = [0.3, 0.6, 0.9];

/// Arbitrary-width bit vector over F_2 for exact H_1 triangle boundary reduction.
#[derive(Clone, Default)]
struct F2Vec {
    words: Vec<u64>,
}

impl F2Vec {
    fn single_bit(bit: usize, num_words: usize) -> Self {
        let mut words = vec![0u64; num_words.max((bit / 64) + 1)];
        words[bit / 64] |= 1u64 << (bit % 64);
        Self { words }
    }

    fn zero(num_words: usize) -> Self {
        Self {
            words: vec![0u64; num_words],
        }
    }

    fn xor_assign(&mut self, other: &Self) {
        if other.words.len() > self.words.len() {
            self.words.resize(other.words.len(), 0);
        }
        for (a, &b) in self.words.iter_mut().zip(other.words.iter()) {
            *a ^= b;
        }
    }

    fn highest_bit(&self) -> Option<usize> {
        for (wi, &w) in self.words.iter().enumerate().rev() {
            if w != 0 {
                let bit_in_word = 63 - (w.leading_zeros() as usize);
                return Some(wi * 64 + bit_in_word);
            }
        }
        None
    }
}

pub fn topology(n: usize, sim: &BTreeMap<(usize, usize), f64>) -> AppResult<Value> {
    topology_with_int_zeros(n, sim, &HashSet::new())
}

pub fn topology_with_int_zeros(
    n: usize,
    sim: &BTreeMap<(usize, usize), f64>,
    int_zeros: &HashSet<(usize, usize)>,
) -> AppResult<Value> {
    let mut order: Vec<(usize, usize)> = Vec::with_capacity(n * (n.saturating_sub(1)) / 2);
    for i in 0..n {
        for j in (i + 1)..n {
            order.push((i, j));
        }
    }
    order.sort_by(|a, b| {
        let sa = -sim[a];
        let sb = -sim[b];
        sa.partial_cmp(&sb)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| a.cmp(b))
    });

    let mut edge_idx: HashMap<(usize, usize), usize> = HashMap::with_capacity(order.len());
    for (idx, &e) in order.iter().enumerate() {
        edge_idx.insert(e, idx);
    }
    let weights: Vec<(f64, bool)> = order
        .iter()
        .map(|e| {
            let iz = int_zeros.contains(e);
            (if iz { 0.0 } else { -sim[e] }, iz)
        })
        .collect();

    let mut parent: Vec<usize> = (0..n).collect();
    let root_of = |parent: &[usize], mut x: usize| -> usize {
        while x != parent[x] {
            x = parent[x];
        }
        x
    };

    let fmt_w = |(w, iz): (f64, bool)| -> Value {
        if iz {
            json!(0)
        } else {
            json!(w)
        }
    };

    let mut non_tree_bit: HashMap<usize, usize> = HashMap::new();
    let mut merges: Vec<Value> = Vec::new();
    let mut births: Vec<(f64, bool)> = Vec::new();
    for (i, &(u, v)) in order.iter().enumerate() {
        let a = root_of(&parent, u);
        let b = root_of(&parent, v);
        if a != b {
            parent[a] = b;
            merges.push(fmt_w(weights[i]));
        } else {
            non_tree_bit.insert(i, births.len());
            births.push(weights[i]);
        }
    }

    let num_words = (births.len() + 63) / 64;
    let coord_map: HashMap<usize, F2Vec> = non_tree_bit
        .into_iter()
        .map(|(ei, bit)| (ei, F2Vec::single_bit(bit, num_words)))
        .collect();

    let mut triangles: Vec<Vec<F2Vec>> = vec![Vec::new(); order.len()];
    for i in 0..n {
        for j in (i + 1)..n {
            let a = edge_idx[&(i, j)];
            for k in (j + 1)..n {
                let b = edge_idx[&(i, k)];
                let c = edge_idx[&(j, k)];
                let end = a.max(b).max(c);
                let mut col = F2Vec::zero(num_words);
                for ei in [a, b, c] {
                    if let Some(bv) = coord_map.get(&ei) {
                        col.xor_assign(bv);
                    }
                }
                triangles[end].push(col);
            }
        }
    }

    let mut reduced: HashMap<usize, F2Vec> = HashMap::new();
    let mut bars: Vec<((f64, bool), (f64, bool))> = Vec::new();
    for (end, cols) in triangles.into_iter().enumerate() {
        for mut col in cols {
            while let Some(p) = col.highest_bit() {
                if let Some(pivot_col) = reduced.get(&p) {
                    col.xor_assign(pivot_col);
                } else {
                    if births[p].0 < weights[end].0 {
                        bars.push((births[p], weights[end]));
                    }
                    reduced.insert(p, col);
                    break;
                }
            }
        }
    }
    require!(
        reduced.len() == births.len(),
        "The final filled graph still has an unpaired loop."
    );
    bars.sort_by(|a, b| {
        a.0 .0
            .partial_cmp(&b.0 .0)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| a.1 .0.partial_cmp(&b.1 .0).unwrap_or(std::cmp::Ordering::Equal))
    });
    let mean = if sim.is_empty() {
        json!(0)
    } else {
        json!(py_fsum(sim.values().copied()) / (sim.len() as f64))
    };
    let bars_json: Vec<Value> = bars
        .iter()
        .map(|&(b, d)| json!([fmt_w(b), fmt_w(d)]))
        .collect();
    Ok(json!({
        "merges": merges,
        "bars": bars_json,
        "mean": mean,
    }))
}

pub fn parse_bars(v: &Value) -> Vec<(f64, f64)> {
    v.as_array()
        .map(|arr| {
            arr.iter()
                .filter_map(|p| Some((p[0].as_f64()?, p[1].as_f64()?)))
                .collect()
        })
        .unwrap_or_default()
}

pub fn bottleneck(x: &[(f64, f64)], y: &[(f64, f64)]) -> f64 {
    let a = x.len();
    let b = y.len();
    if a == 0 || b == 0 {
        return x
            .iter()
            .chain(y.iter())
            .map(|&(c, d)| (d - c) / 2.0)
            .fold(0.0f64, f64::max);
    }
    let tot = a + b;
    let mut costs = vec![vec![0.0f64; tot]; tot];
    for (i, &(u, v)) in x.iter().enumerate() {
        for (j, &(w, z)) in y.iter().enumerate() {
            costs[i][j] = (u - w).abs().max((v - z).abs());
        }
        let diag = (v - u) / 2.0;
        for j in b..tot {
            costs[i][j] = diag;
        }
    }
    for i in a..tot {
        for (j, &(w, z)) in y.iter().enumerate() {
            costs[i][j] = (z - w) / 2.0;
        }
        for j in b..tot {
            costs[i][j] = 0.0;
        }
    }

    let mut values: Vec<f64> = costs.iter().flat_map(|row| row.iter().copied()).collect();
    values.sort_by(|p, q| p.partial_cmp(q).unwrap_or(std::cmp::Ordering::Equal));
    values.dedup();

    let permits = |bound: f64| -> bool {
        let mut assigned: Vec<Option<usize>> = vec![None; tot];
        fn augment(
            i: usize,
            bound: f64,
            costs: &[Vec<f64>],
            seen: &mut [bool],
            assigned: &mut [Option<usize>],
        ) -> bool {
            for (j, &c) in costs[i].iter().enumerate() {
                if c > bound || seen[j] {
                    continue;
                }
                seen[j] = true;
                let can = match assigned[j] {
                    None => true,
                    Some(prev) => augment(prev, bound, costs, seen, assigned),
                };
                if can {
                    assigned[j] = Some(i);
                    return true;
                }
            }
            false
        }
        for i in 0..tot {
            let mut seen = vec![false; tot];
            if !augment(i, bound, &costs, &mut seen, &mut assigned) {
                return false;
            }
        }
        true
    };

    let mut lo = 0usize;
    let mut hi = values.len() - 1;
    while lo < hi {
        let mid = (lo + hi) / 2;
        if permits(values[mid]) {
            hi = mid;
        } else {
            lo = mid + 1;
        }
    }
    values[lo]
}

fn tied_ranks_0based(vec: &[f64]) -> Vec<f64> {
    let mut idx: Vec<usize> = (0..vec.len()).collect();
    idx.sort_by(|&a, &b| vec[a].partial_cmp(&vec[b]).unwrap_or(std::cmp::Ordering::Equal));
    let mut result = vec![0.0f64; vec.len()];
    let mut i = 0usize;
    while i < idx.len() {
        let mut j = i + 1;
        while j < idx.len() && vec[idx[j]] == vec[idx[i]] {
            j += 1;
        }
        let avg = ((i + j - 1) as f64) * 0.5;
        for &k in &idx[i..j] {
            result[k] = avg;
        }
        i = j;
    }
    result
}

pub fn concordance(
    a: &BTreeMap<(usize, usize), f64>,
    b: &BTreeMap<(usize, usize), f64>,
) -> Option<f64> {
    let keys: Vec<(usize, usize)> = a
        .keys()
        .filter(|k| b.contains_key(k))
        .copied()
        .collect();
    if keys.len() < 10 {
        return None;
    }
    let xv: Vec<f64> = keys.iter().map(|k| a[k]).collect();
    let yv: Vec<f64> = keys.iter().map(|k| b[k]).collect();
    let x = tied_ranks_0based(&xv);
    let y = tied_ranks_0based(&yv);
    let mx = py_fmean(&x);
    let my = py_fmean(&y);
    let sxy = py_fsum(x.iter().zip(&y).map(|(u, v)| (u - mx) * (v - my)));
    let sxx = py_fsum(x.iter().map(|u| (u - mx) * (u - mx)));
    let syy = py_fsum(y.iter().map(|v| (v - my) * (v - my)));
    if sxx == 0.0 || syy == 0.0 {
        return None;
    }
    Some(sxy / (sxx * syy).sqrt())
}

pub fn separation(
    sim: &BTreeMap<(usize, usize), f64>,
    n: usize,
    group: &[usize],
    draws: usize,
) -> Value {
    if group.len() < 2 || group.len() >= n {
        return Value::Null;
    }
    let mut dense = vec![0.0f64; n * n];
    for (&(i, j), &val) in sim {
        dense[i * n + j] = val;
        dense[j * n + i] = val;
    }
    let score = |g: &[usize]| -> f64 {
        let mut in_g = vec![false; n];
        for &u in g {
            in_g[u] = true;
        }
        let mut within_vals = Vec::with_capacity(g.len() * g.len().saturating_sub(1) / 2);
        for idx in 0..g.len() {
            let u = g[idx];
            for &v in &g[(idx + 1)..] {
                within_vals.push(dense[u * n + v]);
            }
        }
        let mut out_vals = Vec::with_capacity(g.len() * (n - g.len()));
        for &u in g {
            for v in 0..n {
                if !in_g[v] {
                    out_vals.push(dense[u * n + v]);
                }
            }
        }
        let within = py_fsum(within_vals);
        let outside = py_fsum(out_vals);
        let k = g.len();
        let within_pairs = (k * (k - 1) / 2) as f64;
        let out_pairs = (k * (n - k)) as f64;
        within / within_pairs - outside / out_pairs
    };

    let obs = score(group);
    let mut rng = PyMt19937::from_py_uint(1);
    let samples: Vec<Vec<usize>> = (0..draws)
        .map(|_| rng.sample_range(n, group.len()))
        .collect();
    let ref_scores: Vec<f64> = samples.par_iter().map(|s| score(s)).collect();
    let mean = py_fmean(&ref_scores);
    let var = py_fsum(ref_scores.iter().map(|&v| (v - mean) * (v - mean))) / (draws as f64);
    let sd = var.sqrt();
    let ge = ref_scores.iter().filter(|&&v| v >= obs).count();
    let z = if sd > 0.0 {
        json!((obs - mean) / sd)
    } else {
        Value::Null
    };
    json!({
        "observed": obs,
        "z": z,
        "p": ((1 + ge) as f64) / ((1 + draws) as f64),
        "mean": mean,
    })
}

pub fn spill(n: usize, arrows: &[(usize, usize)], alpha: f64, reverse: bool) -> Value {
    let mut pairs: Vec<(usize, usize)> = arrows
        .iter()
        .filter(|&&(u, v)| u != v)
        .map(|&(u, v)| if reverse { (v, u) } else { (u, v) })
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect();
    pairs.sort_unstable();
    let mut deg = vec![0usize; n];
    for &(u, _) in &pairs {
        deg[u] += 1;
    }
    let edges: Vec<(usize, usize, f64)> = pairs
        .iter()
        .map(|&(u, v)| (u, v, alpha / (deg[u] as f64)))
        .collect();

    let mut power = vec![vec![0.0f64; n]; n];
    for i in 0..n {
        power[i][i] = 1.0;
    }
    let mut energy = vec![vec![0.0f64; n]; n];
    let mut irf = vec![0.0f64; n];

    for h in 0..16 {
        for i in 0..n {
            for j in 0..n {
                let val = power[i][j];
                if h < 10 {
                    energy[i][j] += val * val;
                }
                if i != j {
                    irf[j] += val.abs();
                }
            }
        }
        if h == 15 {
            break;
        }
        let mut nxt = vec![vec![0.0f64; n]; n];
        for &(u, v, w) in &edges {
            for j in 0..n {
                nxt[v][j] += w * power[u][j];
            }
        }
        power = nxt;
    }

    let theta: Vec<Vec<f64>> = energy
        .iter()
        .map(|row| {
            let s = py_fsum(row.iter().copied());
            row.iter().map(|&x| x / s).collect()
        })
        .collect();
    let out: Vec<f64> = (0..n)
        .map(|j| 100.0 * py_fsum((0..n).filter(|&i| i != j).map(|i| theta[i][j])))
        .collect();
    let inc: Vec<f64> = (0..n)
        .map(|i| 100.0 * py_fsum((0..n).filter(|&j| i != j).map(|j| theta[i][j])))
        .collect();
    let net: Vec<f64> = out.iter().zip(&inc).map(|(a, b)| a - b).collect();
    let total = py_fmean(&inc);
    json!({
        "total": total,
        "to": out,
        "received": inc,
        "net": net,
        "irf": irf,
        "degree": deg,
    })
}

/// Exact branch-and-bound graph burning (`graph_burn.py::burning_number`) for n <= 64.
pub fn burning_number(adj: &BTreeMap<usize, BTreeSet<usize>>, budget: usize) -> AppResult<Value> {
    // Match Python's `sorted(nodes, key=str)` vertex ordering so search step counts & tie-breaks match!
    let mut order: Vec<usize> = adj.keys().copied().collect();
    order.sort_by_key(|v| v.to_string());
    let n = order.len();
    require!(n <= 63, "Burning number domain bounded at 63 topics.");
    let idx_of: HashMap<usize, usize> = order.iter().enumerate().map(|(i, &v)| (v, i)).collect();

    // Connected components & eccentricities
    let mut seen: HashSet<usize> = HashSet::new();
    let mut parts_info = Vec::new();
    for &s in adj.keys() {
        if !seen.insert(s) {
            continue;
        }
        let mut comp = vec![s];
        let mut q = VecDeque::new();
        q.push_back(s);
        while let Some(u) = q.pop_front() {
            if let Some(nbrs) = adj.get(&u) {
                for &v in nbrs {
                    if seen.insert(v) {
                        comp.push(v);
                        q.push_back(v);
                    }
                }
            }
        }
        let mut max_ecc = 0usize;
        let mut min_ecc = usize::MAX;
        for &u in &comp {
            let mut d = HashMap::new();
            d.insert(u, 0usize);
            let mut bq = VecDeque::new();
            bq.push_back(u);
            let mut ecc = 0usize;
            while let Some(cur) = bq.pop_front() {
                let dc = d[&cur];
                ecc = ecc.max(dc);
                if let Some(nbrs) = adj.get(&cur) {
                    for &w in nbrs {
                        if !d.contains_key(&w) {
                            d.insert(w, dc + 1);
                            bq.push_back(w);
                        }
                    }
                }
            }
            max_ecc = max_ecc.max(ecc);
            min_ecc = min_ecc.min(ecc);
        }
        parts_info.push((comp.len(), max_ecc, min_ecc));
    }

    let lb = parts_info.len().max(
        parts_info
            .iter()
            .map(|&(_, diam, _)| (((diam + 1) as f64).sqrt().ceil()) as usize)
            .max()
            .unwrap_or(1),
    );
    let rmax = lb.max(parts_info.iter().map(|&(_, _, rad)| rad + 1).sum::<usize>()) + 1;

    let mut ball = vec![vec![0u64; n]; rmax + 1];
    for (i, &v) in order.iter().enumerate() {
        let mut d = HashMap::new();
        d.insert(v, 0usize);
        let mut q = VecDeque::new();
        q.push_back(v);
        while let Some(u) = q.pop_front() {
            let du = d[&u];
            if du < rmax {
                if let Some(nbrs) = adj.get(&u) {
                    for &w in nbrs {
                        if !d.contains_key(&w) {
                            d.insert(w, du + 1);
                            q.push_back(w);
                        }
                    }
                }
            }
        }
        for (u, dist_uv) in d {
            let bit = 1u64 << idx_of[&u];
            for r in dist_uv..=rmax {
                ball[r][i] |= bit;
            }
        }
    }
    let full: u64 = (1u64 << n) - 1;

    let greedy = |k: usize| -> Option<Vec<usize>> {
        let mut unc = full;
        let mut seq = Vec::new();
        for r in (0..k).rev() {
            if unc == 0 {
                break;
            }
            let best = (0..n)
                .max_by(|&a, &b| {
                    let ca = (ball[r][a] & unc).count_ones();
                    let cb = (ball[r][b] & unc).count_ones();
                    ca.cmp(&cb).then_with(|| b.cmp(&a))
                })
                .unwrap();
            unc &= !ball[r][best];
            seq.push(best);
        }
        (unc == 0).then_some(seq)
    };

    let mut ub_opt = None;
    let mut seq = Vec::new();
    for k in lb..=rmax {
        if let Some(s) = greedy(k) {
            ub_opt = Some(k);
            seq = s;
            break;
        }
    }
    let parts_json: Vec<Value> = parts_info
        .iter()
        .map(|&(sz, diam, rad)| json!({"size": sz, "diameter": diam, "radius": rad}))
        .collect();
    let Some(mut ub) = ub_opt else {
        return Ok(json!({
            "lower_bound": lb,
            "parts": parts_json,
            "upper_bound": Value::Null,
            "exact": false,
            "steps": 0,
            "note": "no cover found with the allowed sources",
        }));
    };

    struct ExactCtx<'a> {
        ball: &'a [Vec<u64>],
        n: usize,
        steps: usize,
        limit: usize,
        exceeded: bool,
    }

    fn rec_exact(
        ctx: &mut ExactCtx<'_>,
        unc: u64,
        avail_mask: u64,
    ) -> Option<Vec<(usize, usize)>> {
        if unc == 0 {
            return Some(Vec::new());
        }
        if avail_mask == 0 {
            return None;
        }
        ctx.steps += 1;
        if ctx.steps > ctx.limit {
            ctx.exceeded = true;
            return None;
        }
        let left = unc.count_ones() as usize;
        let mut cap_sum = 0usize;
        let mut m = avail_mask;
        while m != 0 {
            let r = m.trailing_zeros() as usize;
            m &= m - 1;
            let best_r = (0..ctx.n)
                .map(|x| (ctx.ball[r][x] & unc).count_ones() as usize)
                .max()
                .unwrap_or(0);
            cap_sum += best_r;
        }
        if cap_sum < left {
            return None;
        }

        let mut best_u = 0usize;
        let mut best_opts = usize::MAX;
        let mut ubits = unc;
        while ubits != 0 {
            let u = ubits.trailing_zeros() as usize;
            ubits &= ubits - 1;
            let mut opts = 0usize;
            let mut am = avail_mask;
            while am != 0 {
                let r = am.trailing_zeros() as usize;
                am &= am - 1;
                opts += ctx.ball[r][u].count_ones() as usize;
            }
            if opts < best_opts {
                best_opts = opts;
                best_u = u;
                if opts <= 1 {
                    break;
                }
            }
        }

        let mut radii = Vec::new();
        let mut am = avail_mask;
        while am != 0 {
            let r = am.trailing_zeros() as usize;
            am &= am - 1;
            radii.push(r);
        }
        radii.sort_unstable_by(|a, b| b.cmp(a));

        for r in radii {
            let b_mask = ctx.ball[r][best_u];
            let mut centers: Vec<usize> = (0..ctx.n)
                .filter(|&x| ((b_mask >> x) & 1) == 1)
                .collect();
            centers.sort_by(|&a, &b| {
                let ca = (ctx.ball[r][a] & unc).count_ones();
                let cb = (ctx.ball[r][b] & unc).count_ones();
                cb.cmp(&ca).then_with(|| a.cmp(&b))
            });
            for x in centers {
                if let Some(mut sub) = rec_exact(ctx, unc & !ctx.ball[r][x], avail_mask & !(1u64 << r)) {
                    let mut res = vec![(r, x)];
                    res.append(&mut sub);
                    return Some(res);
                }
                if ctx.exceeded {
                    return None;
                }
            }
        }
        None
    }

    let mut total_steps = 0usize;
    let mut proved = lb;
    let mut finished_loop = true;
    for k in lb..ub {
        let mut ctx = ExactCtx {
            ball: &ball,
            n,
            steps: 0,
            limit: budget.saturating_sub(total_steps),
            exceeded: false,
        };
        let avail = (1u64 << k) - 1;
        let got = rec_exact(&mut ctx, full, avail);
        if ctx.exceeded {
            total_steps = budget;
            finished_loop = false;
            break;
        }
        total_steps += ctx.steps;
        if let Some(mut cover) = got {
            cover.sort_by(|a, b| b.0.cmp(&a.0));
            ub = k;
            seq = cover.into_iter().map(|(_, x)| x).collect();
            finished_loop = false;
            break;
        }
        proved = k + 1;
    }
    if finished_loop {
        proved = ub;
    }
    let is_exact = proved == ub;
    let sequence: Vec<usize> = seq.iter().map(|&i| order[i]).collect();

    // Round-by-round replay invariant verification (fail-loud)
    let mut burned: HashSet<usize> = HashSet::new();
    let mut padded: Vec<Option<usize>> = sequence.iter().copied().map(Some).collect();
    while padded.len() < ub {
        padded.push(None);
    }
    let mut burned_in: Option<usize> = None;
    for (t, x_opt) in padded.into_iter().enumerate() {
        let spread: Vec<usize> = burned
            .iter()
            .flat_map(|u| adj.get(u).into_iter().flatten().copied())
            .collect();
        burned.extend(spread);
        let mut pick = x_opt;
        if pick.is_some_and(|x| burned.contains(&x)) {
            pick = order.iter().copied().find(|v| !burned.contains(v));
        }
        if let Some(x) = pick {
            burned.insert(x);
        }
        if burned.len() == n {
            burned_in = Some(t + 1);
            break;
        }
    }
    require!(
        burned_in.is_some_and(|r| r <= ub),
        "A burning sequence failed round-by-round replay verification."
    );

    Ok(json!({
        "lower_bound": lb,
        "parts": parts_json,
        "upper_bound": ub,
        "lower_bound_proved": proved,
        "exact": is_exact,
        "b": if is_exact { json!(ub) } else { Value::Null },
        "steps": total_steps,
        "sequence": sequence,
    }))
}


mod research;
pub use self::research::*;
