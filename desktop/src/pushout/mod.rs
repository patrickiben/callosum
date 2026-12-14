use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::OnceLock;

use rayon::prelude::*;
use regex::Regex;
use serde_json::{json, Value};

use crate::require;
use crate::util::AppResult;
use crate::vault::{build_vault, keys_of, norm_title, unkeyed_names, VaultNode};

pub const DEPTH: usize = 3;
pub const CONFIRMED: &str = "confirmed same by the author";
pub const MARKS_ALLOWED: &[&str] = &["same", "related", "no", "unmarked"];

pub type TaggedId = (String, String); // ("V" | "P", node_id)

#[derive(Debug, Clone)]
pub struct UnionFind {
    parent: BTreeMap<TaggedId, TaggedId>,
}

impl UnionFind {
    pub fn new() -> Self {
        Self {
            parent: BTreeMap::new(),
        }
    }

    pub fn add(&mut self, x: TaggedId) {
        self.parent.entry(x.clone()).or_insert(x);
    }

    pub fn find(&mut self, x: &TaggedId) -> TaggedId {
        self.add(x.clone());
        let mut r = x.clone();
        while self.parent[&r] != r {
            r = self.parent[&r].clone();
        }
        let mut cur = x.clone();
        while self.parent[&cur] != r {
            let nxt = self.parent[&cur].clone();
            self.parent.insert(cur, r.clone());
            cur = nxt;
        }
        r
    }

    pub fn find_ro(&self, x: &TaggedId) -> TaggedId {
        let Some(mut r) = self.parent.get(x).cloned() else {
            return x.clone();
        };
        while let Some(p) = self.parent.get(&r) {
            if p == &r {
                break;
            }
            r = p.clone();
        }
        r
    }

    pub fn union(&mut self, a: &TaggedId, b: &TaggedId) -> TaggedId {
        let mut ra = self.find(a);
        let mut rb = self.find(b);
        if ra != rb {
            if rb < ra {
                std::mem::swap(&mut ra, &mut rb);
            }
            self.parent.insert(rb, ra.clone());
        }
        ra
    }

    pub fn keys(&self) -> Vec<TaggedId> {
        self.parent.keys().cloned().collect()
    }
}

#[derive(Debug, Clone)]
pub struct Pushout {
    pub uf: UnionFind,
    pub members: BTreeMap<TaggedId, Vec<TaggedId>>,
    pub origin: BTreeMap<TaggedId, String>,
    pub edges: Vec<(TaggedId, TaggedId, String, String, Vec<TaggedId>)>,
}

impl Pushout {
    pub fn find(&self, tag: &str, id: &str) -> TaggedId {
        self.uf.find_ro(&(tag.to_string(), id.to_string()))
    }
}

fn side_of(m: &[TaggedId]) -> String {
    let tags: HashSet<&str> = m.iter().map(|(s, _)| s.as_str()).collect();
    if tags.len() == 2 {
        "shared".to_string()
    } else if m[0].0 == "V" {
        "vault".to_string()
    } else {
        "papers".to_string()
    }
}

pub fn pushout(
    v1: &[String],
    e1: &[(String, String, String, String)],
    v2: &[String],
    e2: &[(String, String, String, String)],
    s_nodes: &[(String, String)],
    s_edges: &[(String, String)],
) -> AppResult<Pushout> {
    let mut uf = UnionFind::new();
    for v in v1 {
        uf.add(("V".to_string(), v.clone()));
    }
    for v in v2 {
        uf.add(("P".to_string(), v.clone()));
    }
    for (a, b) in s_nodes {
        uf.union(&("V".to_string(), a.clone()), &("P".to_string(), b.clone()));
    }

    let mut members: BTreeMap<TaggedId, Vec<TaggedId>> = BTreeMap::new();
    for x in uf.keys() {
        let r = uf.find(&x);
        members.entry(r).or_default().push(x);
    }
    let origin: BTreeMap<TaggedId, String> = members
        .iter()
        .map(|(r, m)| (r.clone(), side_of(m)))
        .collect();

    let mut ef = UnionFind::new();
    let mut img: HashMap<TaggedId, (TaggedId, TaggedId, String)> = HashMap::new();
    for (sd, ee) in [("V", e1), ("P", e2)] {
        for (eid, s, t, lab) in ee {
            let ek = (sd.to_string(), eid.clone());
            ef.add(ek.clone());
            let rs = uf.find(&(sd.to_string(), s.clone()));
            let rt = uf.find(&(sd.to_string(), t.clone()));
            img.insert(ek, (rs, rt, lab.clone()));
        }
    }
    for (a, b) in s_edges {
        ef.union(&("V".to_string(), a.clone()), &("P".to_string(), b.clone()));
    }
    let mut emembers: BTreeMap<TaggedId, Vec<TaggedId>> = BTreeMap::new();
    for x in ef.keys() {
        let r = ef.find(&x);
        emembers.entry(r).or_default().push(x);
    }

    let mut edges = Vec::with_capacity(emembers.len());
    for (_, mut m) in emembers {
        m.sort();
        let ims: HashSet<(TaggedId, TaggedId, String)> = m.iter().map(|x| img[x].clone()).collect();
        require!(
            ims.len() == 1,
            "S glues edges whose endpoints or labels differ: the square does not commute"
        );
        let (s, t, lab) = ims.into_iter().next().unwrap();
        let sd = side_of(&m);
        edges.push((s, t, lab, sd, m));
    }

    Ok(Pushout {
        uf,
        members,
        origin,
        edges,
    })
}

pub fn summarize_pushout(p: &Pushout) -> Value {
    let mut adj: HashMap<TaggedId, Vec<TaggedId>> = HashMap::new();
    for (s, t, _, _, _) in &p.edges {
        adj.entry(s.clone()).or_default().push(t.clone());
        adj.entry(t.clone()).or_default().push(s.clone());
    }
    let mut seen: HashSet<TaggedId> = HashSet::new();
    let mut comps: Vec<Vec<TaggedId>> = Vec::new();
    for r in p.members.keys() {
        if seen.contains(r) {
            continue;
        }
        seen.insert(r.clone());
        let mut stack = vec![r.clone()];
        let mut comp = Vec::new();
        while let Some(x) = stack.pop() {
            comp.push(x.clone());
            if let Some(nbrs) = adj.get(&x) {
                for y in nbrs {
                    if seen.insert(y.clone()) {
                        stack.push(y.clone());
                    }
                }
            }
        }
        comps.push(comp);
    }

    let mut o_shared = 0usize;
    let mut o_vault = 0usize;
    let mut o_papers = 0usize;
    for s in p.origin.values() {
        match s.as_str() {
            "shared" => o_shared += 1,
            "vault" => o_vault += 1,
            _ => o_papers += 1,
        }
    }
    let shared_edges = p.edges.iter().filter(|e| e.3 == "shared").count();
    let both = comps
        .iter()
        .filter(|c| {
            let mut has_v = false;
            let mut has_p = false;
            for r in *c {
                match p.origin[r].as_str() {
                    "shared" => return true,
                    "vault" => has_v = true,
                    "papers" => has_p = true,
                    _ => {}
                }
            }
            has_v && has_p
        })
        .count();

    json!({
        "nodes": p.members.len(),
        "edges": p.edges.len(),
        "glued_classes": o_shared,
        "a_only": o_vault,
        "b_only": o_papers,
        "shared_edges": shared_edges,
        "components": comps.len(),
        "components_with_both_sides": both,
    })
}

pub fn joined_adjacency(
    p: &Pushout,
    links: &[(String, String)],
) -> BTreeMap<TaggedId, BTreeSet<TaggedId>> {
    let mut adj: BTreeMap<TaggedId, BTreeSet<TaggedId>> = BTreeMap::new();
    for k in p.members.keys() {
        adj.entry(k.clone()).or_default();
    }
    for (s, t, _, _, _) in &p.edges {
        if s != t {
            adj.entry(s.clone()).or_default().insert(t.clone());
            adj.entry(t.clone()).or_default().insert(s.clone());
        }
    }
    for (a, b) in links {
        let sa = p.find("V", a);
        let sb = p.find("P", b);
        if sa != sb {
            adj.entry(sa.clone()).or_default().insert(sb.clone());
            adj.entry(sb).or_default().insert(sa);
        }
    }
    adj
}

pub fn exact_cross_pairs(
    p: &Pushout,
    notes_a: &[String],
    notes_b: &[String],
    extra_links: &[(String, String)],
    depth: usize,
) -> BTreeMap<(String, String), usize> {
    let adj = joined_adjacency(p, extra_links);
    let mut b_class: HashMap<TaggedId, Vec<String>> = HashMap::new();
    for w in notes_b {
        b_class.entry(p.find("P", w)).or_default().push(w.clone());
    }
    let mut out = BTreeMap::new();
    for n in notes_a {
        let src = p.find("V", n);
        let mut dist: HashMap<TaggedId, usize> = HashMap::new();
        dist.insert(src.clone(), 0);
        let mut frontier = vec![src];
        for d in 1..=depth {
            let mut nxt = Vec::new();
            for x in &frontier {
                if let Some(nbrs) = adj.get(x) {
                    for y in nbrs {
                        if !dist.contains_key(y) {
                            dist.insert(y.clone(), d);
                            nxt.push(y.clone());
                        }
                    }
                }
            }
            frontier = nxt;
        }
        for (c, dd) in dist {
            if let Some(ws) = b_class.get(&c) {
                for w in ws {
                    out.insert((n.clone(), w.clone()), dd);
                }
            }
        }
    }
    out
}

/// Four exact link scores from `link_scores.py` (`figures/lbd_roc.py`): `(AA, RA, JA, CN)`.
pub fn link_scores<T: Ord>(
    adj: &BTreeMap<T, BTreeSet<T>>,
    a: &T,
    b: &T,
) -> Option<(f64, f64, f64, usize)> {
    let na = adj.get(a)?;
    let nb = adj.get(b)?;
    let cn: Vec<&T> = na.intersection(nb).collect();
    if cn.is_empty() {
        return None;
    }
    let mut aa = 0.0;
    let mut ra = 0.0;
    for c in &cn {
        let deg = adj.get(*c).map(|s| s.len()).unwrap_or(0);
        if deg > 1 {
            aa += 1.0 / ((deg as f64) + 1e-9).ln();
        }
        if deg > 0 {
            ra += 1.0 / (deg as f64);
        }
    }
    let union_len = na.union(nb).count();
    let ja = (cn.len() as f64) / (union_len.max(1) as f64);
    Some((aa, ra, ja, cn.len()))
}

pub fn two_steps<T: Ord + Clone>(adj: &BTreeMap<T, BTreeSet<T>>, a: &T) -> BTreeSet<T> {
    let mut two = BTreeSet::new();
    let Some(na) = adj.get(a) else {
        return two;
    };
    for c in na {
        if let Some(nc) = adj.get(c) {
            for b in nc {
                if b != a && !na.contains(b) {
                    two.insert(b.clone());
                }
            }
        }
    }
    two
}

pub fn slug(path: &Path) -> String {
    static SLUG_RE: OnceLock<Regex> = OnceLock::new();
    let re = SLUG_RE.get_or_init(|| Regex::new(r"[^A-Za-z0-9]+").unwrap());
    let name = path.file_name().and_then(|s| s.to_str()).unwrap_or("vault");
    let s = re.replace_all(name, "-").trim_matches('-').to_string();
    if s.is_empty() {
        "vault".to_string()
    } else {
        s
    }
}

pub fn marks_path(home: &Path, root_a: &Path, root_b: &Path) -> PathBuf {
    let mut pair = [slug(root_a), slug(root_b)];
    pair.sort();
    home.join("out")
        .join(format!("vault_marks_{}__{}.jsonl", pair[0], pair[1]))
}

pub fn kept_path(home: &Path, root_a: &Path, root_b: &Path) -> PathBuf {
    let mut pair = [slug(root_a), slug(root_b)];
    pair.sort();
    home.join("out")
        .join(format!("vault_kept_{}__{}.jsonl", pair[0], pair[1]))
}

pub fn read_marks_ordered(
    path: &Path,
    root_a: &Path,
    root_b: &Path,
) -> (BTreeMap<(String, String), String>, usize) {
    let mut cur = BTreeMap::new();
    let mut bad = 0usize;
    if !path.is_file() {
        return (cur, 0);
    }
    let Ok(raw) = fs::read_to_string(path) else {
        return (cur, 1);
    };
    let ra = root_a.to_string_lossy().into_owned();
    let rb = root_b.to_string_lossy().into_owned();
    for line in raw.lines() {
        if line.trim().is_empty() {
            continue;
        }
        let Ok(m) = serde_json::from_str::<Value>(line) else {
            bad += 1;
            continue;
        };
        let Some(mark) = m.get("mark").and_then(|v| v.as_str()) else {
            bad += 1;
            continue;
        };
        if !MARKS_ALLOWED.contains(&mark) {
            bad += 1;
            continue;
        }
        let Some(arr) = m.get("pair").and_then(|v| v.as_array()) else {
            bad += 1;
            continue;
        };
        if arr.len() != 2 {
            bad += 1;
            continue;
        }
        let mut where_map = HashMap::new();
        for item in arr {
            if let Some(ia) = item.as_array() {
                if ia.len() == 2 {
                    if let (Some(r), Some(n)) = (ia[0].as_str(), ia[1].as_str()) {
                        where_map.insert(r.to_string(), n.to_string());
                    }
                }
            }
        }
        if where_map.len() == 2 && where_map.contains_key(&ra) && where_map.contains_key(&rb) {
            cur.insert((where_map[&ra].clone(), where_map[&rb].clone()), mark.to_string());
        }
    }
    (cur, bad)
}

pub fn split_marks(
    cur: &BTreeMap<(String, String), String>,
) -> (
    Vec<(String, String)>,
    Vec<(String, String)>,
    Vec<(String, String)>,
) {
    let mut same = Vec::new();
    let mut related = Vec::new();
    let mut no = Vec::new();
    for (k, mk) in cur {
        match mk.as_str() {
            "same" => same.push(k.clone()),
            "related" => related.push(k.clone()),
            "no" => no.push(k.clone()),
            _ => {}
        }
    }
    (same, related, no)
}

pub fn append_jsonl_line(path: &Path, mut obj: Value) -> AppResult<usize> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let line_no = if path.is_file() {
        fs::read_to_string(path)?.lines().count() + 1
    } else {
        1
    };
    if let Some(map) = obj.as_object_mut() {
        map.insert("line".to_string(), json!(line_no));
    }
    let mut s = serde_json::to_string(&obj)?;
    s.push('\n');
    let mut f = OpenOptions::new().create(true).append(true).open(path)?;
    f.write_all(s.as_bytes())?;
    f.sync_all()?;
    Ok(line_no)
}

#[derive(Debug, Clone)]
pub struct BlendRunOutput {
    pub an: BTreeMap<String, VaultNode>,
    pub ae: Vec<(String, String, String)>,
    pub bn: BTreeMap<String, VaultNode>,
    pub be: Vec<(String, String, String)>,
    pub matches: Vec<Value>,
    pub joined: Value,
    pub ambiguous: Vec<(String, String)>,
    pub links: Vec<(String, String)>,
    pub pushout: Pushout,
    pub cross: BTreeMap<(String, String), usize>,
    pub cross_links: BTreeMap<(String, String), usize>,
    pub unkeyed_a: usize,
    pub unkeyed_b: usize,
    pub exact_found: usize,
    pub exact_rejected: usize,
    pub exact_made_links: usize,
    pub exact_confirmed: usize,
    pub skipped: usize,
}

pub fn compute_blend(
    root_a: &Path,
    root_b: &Path,
    same: &[(String, String)],
    related: &[(String, String)],
    rejected: &[(String, String)],
) -> AppResult<BlendRunOutput> {
    let va = build_vault(root_a)?;
    let vb = build_vault(root_b)?;
    let skip_a = unkeyed_names(&va.nodes);
    let skip_b = unkeyed_names(&vb.nodes);
    let unkeyed_a = va
        .nodes
        .values()
        .filter(|n| n.kind == "note" && skip_a.contains(&norm_title(&n.label)))
        .count();
    let unkeyed_b = vb
        .nodes
        .values()
        .filter(|n| n.kind == "note" && skip_b.contains(&norm_title(&n.label)))
        .count();

    let mut idx: HashMap<(String, String), BTreeSet<(String, String)>> = HashMap::new();
    for (nid, n) in &vb.nodes {
        for (k, how) in keys_of(n, &skip_b) {
            idx.entry(k).or_default().insert((nid.clone(), how));
        }
    }
    let mut hows: BTreeMap<(String, String), BTreeSet<(String, String)>> = BTreeMap::new();
    for (aid, n) in &va.nodes {
        for (k, how_a) in keys_of(n, &skip_a) {
            if let Some(targets) = idx.get(&k) {
                for (bid, how_b) in targets {
                    hows.entry((aid.clone(), bid.clone()))
                        .or_default()
                        .insert((how_a.clone(), how_b.clone()));
                }
            }
        }
    }
    let exact_found = hows.len();
    let rej_set: HashSet<&(String, String)> = rejected.iter().collect();
    let rel_set: HashSet<&(String, String)> = related.iter().collect();
    let out_no: Vec<(String, String)> = hows.keys().filter(|k| rej_set.contains(k)).cloned().collect();
    let out_rel: Vec<(String, String)> = hows.keys().filter(|k| rel_set.contains(k)).cloned().collect();
    for k in out_no.iter().chain(out_rel.iter()) {
        hows.remove(k);
    }

    let chosen: BTreeSet<(String, String)> = same
        .iter()
        .filter(|(a, b)| va.nodes.contains_key(a) && vb.nodes.contains_key(b))
        .cloned()
        .collect();
    let left: HashSet<&String> = chosen.iter().map(|(a, _)| a).collect();
    let right: HashSet<&String> = chosen.iter().map(|(_, b)| b).collect();
    require!(
        left.len().min(right.len()) == chosen.len(),
        "Conflicting identities. Each note can be the same as only one other note."
    );

    let options: Vec<(String, String)> = hows
        .keys()
        .filter(|(a, b)| !left.contains(a) && !right.contains(b))
        .cloned()
        .collect();
    let mut nx: HashMap<String, usize> = HashMap::new();
    let mut ny: HashMap<String, usize> = HashMap::new();
    for (a, b) in &options {
        *nx.entry(a.clone()).or_default() += 1;
        *ny.entry(b.clone()).or_default() += 1;
    }
    let unique: HashSet<(String, String)> = options
        .into_iter()
        .filter(|(a, b)| nx.get(a) == Some(&1) && ny.get(b) == Some(&1))
        .collect();
    let ambiguous: Vec<(String, String)> = hows
        .keys()
        .filter(|k| !chosen.contains(*k) && !unique.contains(*k))
        .cloned()
        .collect();
    for k in &ambiguous {
        hows.remove(k);
    }
    let exact_confirmed = hows.keys().filter(|k| chosen.contains(*k)).count();
    let mut skipped = 0usize;
    for (a, b) in same {
        if va.nodes.contains_key(a) && vb.nodes.contains_key(b) {
            hows.entry((a.clone(), b.clone()))
                .or_default()
                .insert((CONFIRMED.to_string(), CONFIRMED.to_string()));
        } else {
            skipped += 1;
        }
    }
    let links: Vec<(String, String)> = related
        .iter()
        .filter(|(a, b)| va.nodes.contains_key(a) && vb.nodes.contains_key(b))
        .cloned()
        .collect();
    skipped += related.len().saturating_sub(links.len());

    let s_nodes: Vec<(String, String)> = hows.keys().cloned().collect();
    let sset: HashSet<&(String, String)> = s_nodes.iter().collect();
    let a_e: Vec<(String, String, String, String)> = va
        .edges
        .iter()
        .enumerate()
        .map(|(i, (s, t, lab))| (format!("a{:05}", i), s.clone(), t.clone(), lab.clone()))
        .collect();
    let b_e: Vec<(String, String, String, String)> = vb
        .edges
        .iter()
        .enumerate()
        .map(|(i, (s, t, lab))| (format!("b{:05}", i), s.clone(), t.clone(), lab.clone()))
        .collect();
    let mut by_lab: HashMap<&str, Vec<&(String, String, String, String)>> = HashMap::new();
    for e in &b_e {
        by_lab.entry(e.3.as_str()).or_default().push(e);
    }
    let mut s_edges = Vec::new();
    for e1 in &a_e {
        if let Some(cands) = by_lab.get(e1.3.as_str()) {
            for e2 in cands {
                let p1 = (e1.1.clone(), e2.1.clone());
                let p2 = (e1.2.clone(), e2.2.clone());
                if sset.contains(&p1) && sset.contains(&p2) {
                    s_edges.push((e1.0.clone(), e2.0.clone()));
                }
            }
        }
    }

    let v1: Vec<String> = va.nodes.keys().cloned().collect();
    let v2: Vec<String> = vb.nodes.keys().cloned().collect();
    let p = pushout(&v1, &a_e, &v2, &b_e, &s_nodes, &s_edges)?;
    let joined = summarize_pushout(&p);
    let matches: Vec<Value> = s_nodes
        .iter()
        .map(|(a, b)| {
            let how_list: Vec<Vec<String>> = hows[&(a.clone(), b.clone())]
                .iter()
                .map(|(ha, hb)| vec![ha.clone(), hb.clone()])
                .collect();
            json!({"a": a, "b": b, "how": how_list})
        })
        .collect();

    let na: Vec<String> = va
        .nodes
        .iter()
        .filter(|(_, n)| n.kind == "note")
        .map(|(k, _)| k.clone())
        .collect();
    let nb: Vec<String> = vb
        .nodes
        .iter()
        .filter(|(_, n)| n.kind == "note")
        .map(|(k, _)| k.clone())
        .collect();
    let cross = exact_cross_pairs(&p, &na, &nb, &[], DEPTH);
    let cross_links = if links.is_empty() {
        cross.clone()
    } else {
        exact_cross_pairs(&p, &na, &nb, &links, DEPTH)
    };

    Ok(BlendRunOutput {
        an: va.nodes,
        ae: va.edges,
        bn: vb.nodes,
        be: vb.edges,
        matches,
        joined,
        ambiguous,
        links,
        pushout: p,
        cross,
        cross_links,
        unkeyed_a,
        unkeyed_b,
        exact_found,
        exact_rejected: out_no.len(),
        exact_made_links: out_rel.len(),
        exact_confirmed,
        skipped,
    })
}


mod runs;
pub use self::runs::*;
mod payload;
pub use self::payload::*;
