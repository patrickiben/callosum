use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::fs;
use std::path::Path;
use std::sync::OnceLock;

use indexmap::IndexMap;

use rayon::prelude::*;
use regex::Regex;
use serde_json::{json, Value};

use crate::require;
use crate::util::{casefold, nfkc, py_fsum, sha256_str, strip_accents, AppResult};
use crate::vault::{build_vault, markdown_files, rel_posix, split_frontmatter, strip_fenced_code, strip_wikilinks};

pub const BASELINE_PRERUN_MD: &str = include_str!("../../crossfield/out/baseline_prerun_2026-11-14.md");
pub const THRESHOLD: f64 = 0.30;
pub const CUTS: [f64; 9] = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9];
pub const TOP_TERMS: usize = 5;
pub const SHUFFLE_SEED: &str = "vault-similar-shuffle";

pub const STOP_WORDS: &[&str] = &[
    "a", "about", "after", "all", "also", "an", "and", "any", "are", "as", "at", "be", "been",
    "being", "between", "both", "but", "by", "can", "could", "did", "do", "does", "each", "for",
    "from", "had", "has", "have", "he", "her", "his", "how", "i", "if", "in", "into", "is", "it",
    "its", "may", "more", "most", "no", "not", "of", "on", "or", "other", "our", "she", "should",
    "so", "some", "such", "than", "that", "the", "their", "them", "then", "there", "these", "they",
    "this", "those", "through", "to", "up", "us", "very", "via", "was", "we", "were", "what",
    "when", "where", "which", "while", "who", "why", "will", "with", "would", "you", "your",
];

pub type SparseVec = IndexMap<String, f64>;

struct TfidfRegexes {
    url: Regex,
    token: Regex,
    prerun_stop: Regex,
    prerun_thr: Regex,
}

fn rx() -> &'static TfidfRegexes {
    static RX: OnceLock<TfidfRegexes> = OnceLock::new();
    RX.get_or_init(|| TfidfRegexes {
        url: Regex::new(r"https?://\S+|www\.\S+").unwrap(),
        token: Regex::new(r"[\p{L}\p{N}]+").unwrap(),
        prerun_stop: Regex::new(r"(?ms)^```stopwords\n(.*?)^```").unwrap(),
        prerun_thr: Regex::new(r"(?m)^threshold:\s*([0-9.]+)\s*$").unwrap(),
    })
}

fn stop_set() -> &'static HashSet<&'static str> {
    static SET: OnceLock<HashSet<&'static str>> = OnceLock::new();
    SET.get_or_init(|| STOP_WORDS.iter().copied().collect())
}

pub fn verify_prerun_lock() -> AppResult<()> {
    let stop_cap = rx()
        .prerun_stop
        .captures(BASELINE_PRERUN_MD)
        .and_then(|c| c.get(1))
        .map(|m| m.as_str())
        .unwrap_or("");
    let parsed_stop: BTreeSet<&str> = stop_cap.split_whitespace().collect();
    let code_stop: BTreeSet<&str> = STOP_WORDS.iter().copied().collect();
    let thr = rx()
        .prerun_thr
        .captures(BASELINE_PRERUN_MD)
        .and_then(|c| c.get(1))
        .and_then(|m| m.as_str().parse::<f64>().ok())
        .unwrap_or(-1.0);
    require!(
        parsed_stop == code_stop && (thr - THRESHOLD).abs() < 1e-12,
        "STOP: baseline stop words or threshold differ from baseline_prerun_2026-11-14.md."
    );
    Ok(())
}

pub fn prerun_sha256() -> String {
    sha256_str(BASELINE_PRERUN_MD)
}

pub fn tokens(text: &str) -> Vec<String> {
    let s1 = nfkc(text);
    let s2 = rx().url.replace_all(&s1, " ");
    let s3 = casefold(&strip_accents(&s2));
    let stops = stop_set();
    rx().token
        .find_iter(&s3)
        .map(|m| m.as_str())
        .filter(|t| {
            t.chars().count() >= 2
                && t.chars().any(|c| c.is_alphabetic())
                && !stops.contains(t)
        })
        .map(ToOwned::to_owned)
        .collect()
}

pub fn parse_extra_stopwords(raw: &str) -> Vec<String> {
    if raw.trim().is_empty() {
        return Vec::new();
    }
    let folded = casefold(&strip_accents(raw));
    let mut set = BTreeSet::new();
    for m in rx().token.find_iter(&folded) {
        let w = m.as_str();
        if w.chars().count() >= 2 {
            set.insert(w.to_string());
        }
    }
    set.into_iter().collect()
}

pub fn tfidf(docs: &[Vec<String>]) -> (HashMap<String, f64>, Vec<SparseVec>) {
    let n = docs.len() as f64;
    let mut tfs: Vec<IndexMap<String, usize>> = Vec::with_capacity(docs.len());
    let mut df: HashMap<String, usize> = HashMap::new();
    for d in docs {
        let mut tf = IndexMap::new();
        for tok in d {
            *tf.entry(tok.clone()).or_default() += 1;
        }
        for term in tf.keys() {
            *df.entry(term.clone()).or_default() += 1;
        }
        tfs.push(tf);
    }
    let idf: HashMap<String, f64> = df
        .into_iter()
        .map(|(t, k)| (t, ((1.0 + n) / (1.0 + k as f64)).ln() + 1.0))
        .collect();

    let vecs = tfs
        .into_par_iter()
        .map(|tf| {
            let mut w = SparseVec::with_capacity(tf.len());
            for (t, c) in tf {
                let val = (c as f64) * idf[&t];
                w.insert(t, val);
            }
            let norm = py_fsum(w.values().map(|&x| x * x)).sqrt();
            if norm > 0.0 {
                for val in w.values_mut() {
                    *val /= norm;
                }
                w
            } else {
                SparseVec::new()
            }
        })
        .collect();
    (idf, vecs)
}

/// Returns `(cosine_value, is_python_int_zero)`: in Python `crossfield_baseline.py::cosine`,
/// `if not u or not v: return 0.0` (float), whereas `sum(...)` over zero shared terms between
/// two non-empty vectors returns integer `0`.
pub fn cosine_with_zero_kind(u: &SparseVec, v: &SparseVec) -> (f64, bool) {
    if u.is_empty() || v.is_empty() {
        return (0.0, false);
    }
    // Note Python: `if len(u) > len(v): u, v = v, u` (strict `>`, keeps `u` when `len(u) == len(v)`)
    let (small, large) = if u.len() > v.len() { (v, u) } else { (u, v) };
    let mut terms = Vec::new();
    for (term, &x) in small {
        if let Some(&y) = large.get(term) {
            terms.push(x * y);
        }
    }
    if !terms.is_empty() {
        (py_fsum(terms), false)
    } else {
        (0.0, true)
    }
}

pub fn cosine(u: &SparseVec, v: &SparseVec) -> f64 {
    cosine_with_zero_kind(u, v).0
}

pub fn contributions(u: &SparseVec, v: &SparseVec) -> Vec<(String, f64)> {
    let (small, large) = if u.len() <= v.len() { (u, v) } else { (v, u) };
    let mut out = Vec::new();
    for (term, &x) in small {
        if let Some(&y) = large.get(term) {
            out.push((term.clone(), x * y));
        }
    }
    out.sort_by(|a, b| {
        b.1.partial_cmp(&a.1)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| a.0.cmp(&b.0))
    });
    out
}

pub fn note_docs_ablated(
    root: &Path,
    strip_links: bool,
    strip_code: bool,
    include_frontmatter: bool,
    extra_stopwords: &[String],
) -> AppResult<(Vec<String>, Vec<String>, Vec<Vec<String>>)> {
    verify_prerun_lock()?;
    let built = build_vault(root)?;
    let base = fs::canonicalize(root)?;
    let md_files = markdown_files(&base)?;
    let mut paths: BTreeMap<String, std::path::PathBuf> = BTreeMap::new();
    for p in md_files {
        let rel = crate::util::nfc(&rel_posix(&base, &p));
        paths.insert(format!("note:{}", rel), p);
    }
    let notes: Vec<String> = built
        .nodes
        .iter()
        .filter(|(_, n)| n.kind == "note")
        .map(|(k, _)| k.clone())
        .collect();
    let path_keys: Vec<String> = paths.keys().cloned().collect();
    require!(
        path_keys == notes,
        "The notes on disk differ from the vault graph's notes. Refresh first."
    );

    let extra_set: HashSet<&str> = extra_stopwords.iter().map(String::as_str).collect();
    let mut titles = Vec::with_capacity(notes.len());
    let mut docs = Vec::with_capacity(notes.len());

    for nid in &notes {
        let raw = String::from_utf8_lossy(&fs::read(&paths[nid])?).into_owned();
        let (fm_raw, mut body) = split_frontmatter(&raw);
        if strip_code {
            body = strip_fenced_code(&body);
        }
        if strip_links {
            body = strip_wikilinks(&body);
        }
        let vn = &built.nodes[nid];
        let title = vn
            .title_field
            .as_ref()
            .filter(|s| !s.is_empty())
            .cloned()
            .unwrap_or_else(|| vn.label.clone());
        titles.push(title.clone());
        let full_text = if include_frontmatter && !fm_raw.is_empty() {
            format!("{}\n{}\n{}", title, fm_raw, body)
        } else {
            format!("{}\n{}", title, body)
        };
        let mut toks = tokens(&full_text);
        if !extra_set.is_empty() {
            toks.retain(|t| !extra_set.contains(t.as_str()));
        }
        docs.push(toks);
    }

    Ok((notes, titles, docs))
}

pub fn similar_vaults(root_a: &Path, root_b: &Path) -> AppResult<(Vec<Value>, Value)> {
    let (a_ids, a_titles, a_docs) = note_docs_ablated(root_a, false, true, false, &[])?;
    let (b_ids, b_titles, b_docs) = note_docs_ablated(root_b, false, true, false, &[])?;
    let mut all_docs = Vec::with_capacity(a_docs.len() + b_docs.len());
    all_docs.extend_from_slice(&a_docs);
    all_docs.extend_from_slice(&b_docs);
    let (_, vecs) = tfidf(&all_docs);
    let (va, vb) = vecs.split_at(a_ids.len());

    let rows: Vec<(usize, [usize; 9], Vec<Value>)> = (0..va.len())
        .into_par_iter()
        .map(|i| {
            let mut zeros = 0usize;
            let mut cuts = [0usize; 9];
            let mut local_cands = Vec::new();
            let u = &va[i];
            for (j, v) in vb.iter().enumerate() {
                let s = cosine(u, v);
                if s == 0.0 {
                    zeros += 1;
                }
                for (ci, &c) in CUTS.iter().enumerate() {
                    if s >= c {
                        cuts[ci] += 1;
                    }
                }
                if s >= THRESHOLD {
                    let words: Vec<String> = contributions(u, v)
                        .into_iter()
                        .take(TOP_TERMS)
                        .map(|(t, _)| t)
                        .collect();
                    local_cands.push(json!({
                        "a": a_ids[i],
                        "b": b_ids[j],
                        "a_title": a_titles[i],
                        "b_title": b_titles[j],
                        "score": s,
                        "words": words,
                    }));
                }
            }
            (zeros, cuts, local_cands)
        })
        .collect();

    let mut total_zeros = 0usize;
    let mut total_cuts = [0usize; 9];
    let mut cands = Vec::new();
    for (z, ct, lc) in rows {
        total_zeros += z;
        for idx in 0..9 {
            total_cuts[idx] += ct[idx];
        }
        cands.extend(lc);
    }

    cands.sort_by_cached_key(|c| {
        let a = c["a"].as_str().unwrap_or("");
        let b = c["b"].as_str().unwrap_or("");
        sha256_str(&format!("{}|{}|{}", SHUFFLE_SEED, a, b))
    });

    let notes_a_with: HashSet<&str> = cands.iter().filter_map(|c| c["a"].as_str()).collect();
    let notes_b_with: HashSet<&str> = cands.iter().filter_map(|c| c["b"].as_str()).collect();
    let mut at_map = serde_json::Map::new();
    for (idx, &c) in CUTS.iter().enumerate() {
        at_map.insert(format!("{:.1}", c), json!(total_cuts[idx]));
    }
    let counts = json!({
        "notes_a": a_ids.len(),
        "notes_b": b_ids.len(),
        "pairs": a_ids.len() * b_ids.len(),
        "pairs_at_zero": total_zeros,
        "pairs_at_or_above": at_map,
        "threshold": THRESHOLD,
        "candidates": cands.len(),
        "notes_in_a_with_a_candidate": notes_a_with.len(),
        "notes_in_b_with_a_candidate": notes_b_with.len(),
    });
    Ok((cands, counts))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_baseline_known_answers() {
        verify_prerun_lock().unwrap();
        let got = tokens(
            "The Poincaré G₂-manifolds, 2024: see https://example.org/a [[Graph burning|burn]].",
        );
        assert_eq!(
            got,
            vec!["poincare", "g2", "manifolds", "see", "graph", "burning", "burn"]
        );

        let (_, v) = tfidf(&[
            tokens("Graph, graph burning!"),
            tokens("The graph pushout."),
            tokens("Cluster trial."),
        ]);
        let s = cosine(&v[0], &v[1]);
        assert!((s - 0.5058241).abs() < 1e-5, "got {}", s);

        let (_, v2) = tfidf(&[
            tokens("graph burning graph pushout colimit"),
            tokens("graph pushout functor"),
            tokens("trial"),
        ]);
        let tot: f64 = contributions(&v2[0], &v2[1]).iter().map(|(_, c)| *c).sum();
        let c = cosine(&v2[0], &v2[1]);
        assert!((tot - c).abs() < 1e-12);
    }
}
