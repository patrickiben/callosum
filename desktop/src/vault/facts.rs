use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs;
use std::path::Path;

use indexmap::IndexMap;
use regex::Regex;
use serde_json::{json, Value};

use crate::util::{sha256_bytes, AppResult};
use super::*;

pub fn plain_markdown(md: &str) -> String {
    let s1 = Regex::new(r"!?\[\[([^\]|]*\|)?([^\]]*)\]\]")
        .unwrap()
        .replace_all(md, "$2");
    let s2 = rx().md_link.replace_all(&s1, "$1");
    let s3 = Regex::new(r"`{1,3}").unwrap().replace_all(&s2, "");
    let s4 = rx().md_emph.replace_all(&s3, "$2");
    s4.replace('>', " ")
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
}

pub fn scan_raw_notes(
    root: &Path,
    note_keys: &[String],
) -> AppResult<(HashMap<String, String>, HashMap<String, IndexMap<String, String>>)> {
    let base = fs::canonicalize(root)?;
    let mut hashes = HashMap::new();
    let mut fm_per_note = HashMap::new();
    for key in note_keys {
        let Some(rel) = key.strip_prefix("note:") else {
            continue;
        };
        let Ok(p) = fs::canonicalize(base.join(rel)) else {
            continue;
        };
        if !p.starts_with(&base) || !p.is_file() {
            continue;
        }
        let raw = fs::read(&p)?;
        let normalized_lf = normalize_crlf(&raw);
        hashes.insert(key.clone(), sha256_bytes(&normalized_lf));
        let text = String::from_utf8_lossy(&normalized_lf);
        let mut fdict = IndexMap::new();
        if let Some(cap) = rx().fm_block.captures(&text) {
            if let Some(m) = cap.get(1) {
                for line in m.as_str().lines() {
                    if let Some(km) = rx().fm_key.captures(line) {
                        let k = km.get(1).unwrap().as_str().to_lowercase();
                        let v = km
                            .get(2)
                            .unwrap()
                            .as_str()
                            .trim()
                            .trim_matches(|c| c == '\'' || c == '"');
                        if !v.is_empty() {
                            fdict.insert(k, v.to_string());
                        }
                    }
                }
            }
        }
        fm_per_note.insert(key.clone(), fdict);
    }
    Ok((hashes, fm_per_note))
}

pub(super) fn normalize_crlf(bytes: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(bytes.len());
    let mut i = 0;
    while i < bytes.len() {
        if bytes[i] == b'\r' && i + 1 < bytes.len() && bytes[i + 1] == b'\n' {
            out.push(b'\n');
            i += 2;
        } else {
            out.push(bytes[i]);
            i += 1;
        }
    }
    out
}

pub fn note_facts(
    root: &Path,
    nodes: &BTreeMap<String, VaultNode>,
) -> HashMap<String, NoteFacts> {
    let Ok(base) = fs::canonicalize(root) else {
        return HashMap::new();
    };
    let mut raw: HashMap<String, NoteFacts> = HashMap::new();
    for (nid, n) in nodes {
        if n.kind != "note" {
            continue;
        }
        let Some(rel) = nid.strip_prefix("note:") else {
            continue;
        };
        let Ok(f) = fs::canonicalize(base.join(rel)) else {
            continue;
        };
        if !f.starts_with(&base) || !f.is_file() {
            continue;
        }
        let Ok(bytes) = fs::read(&f) else {
            continue;
        };
        let text = String::from_utf8_lossy(&bytes);
        let (fm_text, body_str) = split_frontmatter(&text);
        let mut fm = BTreeMap::new();
        for line in fm_text.lines() {
            if let Some(km) = rx().fm_key.captures(line) {
                let k = km.get(1).unwrap().as_str().to_lowercase();
                let v = km
                    .get(2)
                    .unwrap()
                    .as_str()
                    .trim()
                    .trim_matches(|c| c == '\'' || c == '"');
                if !v.is_empty() {
                    fm.insert(k, v.to_string());
                }
            }
        }
        let mut lines: Vec<&str> = body_str.trim().lines().collect();
        if lines.first().is_some_and(|l| l.starts_with("# ")) {
            lines.remove(0);
        }
        let sec: Vec<String> = lines
            .iter()
            .filter(|l| l.starts_with("## ") || l.starts_with("### "))
            .map(|l| plain_markdown(l.trim_start_matches('#')))
            .take(10)
            .collect();
        let mut paras: Vec<String> = Vec::new();
        let mut cur: Vec<&str> = Vec::new();
        for l in &lines {
            let tr = l.trim();
            if l.starts_with('#') || tr.is_empty() {
                if !cur.is_empty() {
                    paras.push(cur.join(" "));
                    cur.clear();
                }
                if l.starts_with('#') && !paras.is_empty() {
                    break;
                }
                continue;
            }
            cur.push(tr);
        }
        if !cur.is_empty() {
            paras.push(cur.join(" "));
        }
        let plain = plain_markdown(&paras.join(" "));
        let x = truncate_chars(&plain, 700);
        let fm_t = fm.remove("title").unwrap_or_default();
        let t = if !fm_t.is_empty() {
            fm_t
        } else if let Some(tf) = n.title_field.as_ref().filter(|s| !s.is_empty()) {
            tf.clone()
        } else {
            n.label.clone()
        };
        raw.insert(nid.clone(), NoteFacts { t, fm, x, sec });
    }

    if raw.len() > 1 {
        let mut seen: HashMap<String, HashSet<String>> = HashMap::new();
        for v in raw.values() {
            for (k, val) in &v.fm {
                seen.entry(k.clone()).or_default().insert(val.clone());
            }
        }
        let same: HashSet<String> = seen
            .into_iter()
            .filter_map(|(k, vals)| (vals.len() == 1).then_some(k))
            .collect();
        for v in raw.values_mut() {
            v.fm.retain(|k, _| !same.contains(k));
            for val in v.fm.values_mut() {
                *val = truncate_chars(val, 160);
            }
        }
    } else {
        for v in raw.values_mut() {
            for val in v.fm.values_mut() {
                *val = truncate_chars(val, 160);
            }
        }
    }
    raw
}

pub(super) fn truncate_chars(s: &str, max_chars: usize) -> String {
    let count = s.chars().count();
    if count <= max_chars {
        s.to_string()
    } else {
        let mut t: String = s.chars().take(max_chars).collect();
        t.push('…');
        t
    }
}

pub fn note_facts_json(facts: &NoteFacts) -> Value {
    json!({
        "t": facts.t,
        "fm": facts.fm,
        "x": facts.x,
        "sec": facts.sec,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_wikilink_and_identifiers_match_known_answers() {
        assert_eq!(parse_wikilink("Note"), "Note");
        assert_eq!(parse_wikilink("Note|alias"), "Note");
        assert_eq!(parse_wikilink("Note#Heading|alias"), "Note");
        assert_eq!(parse_wikilink("Note\\|alias"), "Note");
        assert_eq!(parse_wikilink("#Heading"), "");
        assert_eq!(parse_wikilink("folder/Note.md"), "folder/Note");
        assert!(find_dois("(doi:10.1016/S0140-6736(20)30183-5).").contains("10.1016/s0140-6736(20)30183-5"));
        assert!(find_arxiv("arXiv:math.DG/0702389").contains("math/0702389"));
        assert!(arxiv_from_dois(&find_dois("10.48550/arXiv.2307.07697")).contains("2307.07697"));
        assert_eq!(norm_title("Schrödinger!"), "schrodinger");
    }
}
