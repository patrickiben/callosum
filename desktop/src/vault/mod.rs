use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::OnceLock;

use regex::Regex;
use serde::{Deserialize, Serialize};

use crate::require;
use crate::util::{casefold, clean_str, nfc, nfkc, sha256_bytes, sha256_str, strip_accents, AppError, AppResult};

pub const FRONT_PAGES: &[&str] = &["readme", "index"];

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct VaultNode {
    pub kind: String, // "note" | "tag" | "unresolved" | "identifier"
    pub label: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub folder: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub title_field: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub idkind: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct NoteFacts {
    pub t: String,
    pub fm: BTreeMap<String, String>,
    pub x: String,
    pub sec: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct VaultFingerprint {
    pub tree_sha256: String,
    pub files: usize,
    pub bytes: u64,
}

#[derive(Debug, Clone)]
pub struct BuiltVault {
    pub nodes: BTreeMap<String, VaultNode>,
    pub edges: Vec<(String, String, String)>,
    pub stats: BTreeMap<String, usize>,
}

struct VaultRegexes {
    wiki: Regex,
    fence: Regex,
    inline_code: Regex,
    tag: Regex,
    doi: Regex,
    arx_new: Regex,
    arx_old: Regex,
    arx_doi: Regex,
    oa: Regex,
    fm_block: Regex,
    fm_title: Regex,
    fm_tags: Regex,
    fm_key: Regex,
    safe_punct: Regex,
    md_link: Regex,
    md_emph: Regex,
}

fn rx() -> &'static VaultRegexes {
    static RX: OnceLock<VaultRegexes> = OnceLock::new();
    RX.get_or_init(|| VaultRegexes {
        wiki: Regex::new(r"(!?)\[\[([^\[\]\n]+?)\]\]").unwrap(),
        fence: Regex::new(r"(?ms)^(```|~~~).*?^(?:```|~~~)[^\n]*$").unwrap(),
        inline_code: Regex::new(r"`[^`\n]*`").unwrap(),
        tag: Regex::new(r#"(?m)(?:^|\s)#([^\s#!@$%^&*()=+\[\]{};:'",.<>?\\|`~]+)"#).unwrap(),
        doi: Regex::new(r#"(?i)10\.\d{4,9}/[^\s"<>{}\\|\[\]&?#]+"#).unwrap(),
        arx_new: Regex::new(r"(?i)(?:arxiv\s*[:.]?\s*(?:abs/|pdf/)?|arxiv\.org/(?:abs|pdf|html)/)(\d{4}\.\d{4,5})(?:v\d+)?").unwrap(),
        arx_old: Regex::new(r"(?i)(?:arxiv\s*[:.]?\s*|arxiv\.org/(?:abs|pdf)/)([a-z][a-z\-]*(?:\.[a-z]{2})?/\d{7})(?:v\d+)?").unwrap(),
        arx_doi: Regex::new(r"(?i)^10\.48550/arxiv\.(.+)$").unwrap(),
        oa: Regex::new(r"(?i)openalex\.org/(?:[a-z]+/)?([WASICTPF]\d{3,})\b").unwrap(),
        fm_block: Regex::new(r"(?s)\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\z)").unwrap(),
        fm_title: Regex::new(r"(?m)^title\s*:\s*(.+?)\s*$").unwrap(),
        fm_tags: Regex::new(r"^(?:tags?|Tags?)\s*:\s*(.*)$").unwrap(),
        fm_key: Regex::new(r"^([A-Za-z_][\w-]*)\s*:\s*(.*)$").unwrap(),
        safe_punct: Regex::new(r#"[\\/\[\]#|:*?"<>]"#).unwrap(),
        md_link: Regex::new(r"!?\[([^\]]*)\]\([^)]*\)").unwrap(),
        md_emph: Regex::new(r"(\*\*|__|\*|_)(.+?)(\*\*|__|\*|_)").unwrap(),
    })
}

pub fn safe_title(raw: &str) -> AppResult<String> {
    let cleaned = clean_str(raw, 120)?;
    let collapsed = nfc(&cleaned.split_whitespace().collect::<Vec<_>>().join(" "));
    require!(
        !collapsed.is_empty()
            && !collapsed.starts_with('.')
            && !rx().safe_punct.is_match(&collapsed)
            && collapsed.len() <= 220,
        "Give each note a short, unique title without brackets, slashes or file punctuation."
    );
    Ok(collapsed)
}

pub fn require_clean_folder(raw_root: &Path) -> AppResult<PathBuf> {
    let meta = fs::symlink_metadata(raw_root)
        .map_err(|_| AppError::input("This folder is unavailable."))?;
    require!(
        !meta.file_type().is_symlink(),
        "Use a notes folder without symbolic links, or import copies."
    );
    let resolved = fs::canonicalize(raw_root)
        .map_err(|_| AppError::input("This folder is unavailable."))?;
    require!(resolved.is_dir(), "This folder is unavailable.");
    check_no_symlinks_recursive(&resolved, &resolved)?;
    Ok(resolved)
}

fn check_no_symlinks_recursive(base: &Path, dir: &Path) -> AppResult<()> {
    for entry in fs::read_dir(dir)? {
        let entry = entry?;
        let name = entry.file_name();
        let s = name.to_string_lossy();
        if s.starts_with('.') || s == "__pycache__" {
            continue;
        }
        let ft = entry.file_type()?;
        require!(
            !ft.is_symlink(),
            "Use a notes folder without symbolic links, or import copies."
        );
        if ft.is_dir() {
            let p = entry.path();
            if p.starts_with(base) {
                check_no_symlinks_recursive(base, &p)?;
            }
        }
    }
    Ok(())
}

pub fn markdown_files(root: &Path) -> AppResult<Vec<PathBuf>> {
    if !root.is_dir() {
        return Ok(Vec::new());
    }
    let base = require_clean_folder(root)?;
    let mut out = Vec::new();
    collect_md_files(&base, &base, &mut out)?;
    out.sort();
    Ok(out)
}

fn collect_md_files(base: &Path, dir: &Path, out: &mut Vec<PathBuf>) -> AppResult<()> {
    let mut entries: Vec<_> = fs::read_dir(dir)?.filter_map(Result::ok).collect();
    entries.sort_by_key(|e| e.file_name());
    for entry in entries {
        let name = entry.file_name();
        let s = name.to_string_lossy();
        if s.starts_with('.') || s == "__pycache__" {
            continue;
        }
        let ft = entry.file_type()?;
        if ft.is_symlink() {
            return Err(AppError::input(
                "Use a notes folder without symbolic links, or import copies.",
            ));
        }
        let p = entry.path();
        if ft.is_dir() {
            collect_md_files(base, &p, out)?;
        } else if ft.is_file()
            && p.extension()
                .and_then(|e| e.to_str())
                .is_some_and(|e| e.eq_ignore_ascii_case("md"))
            && p.starts_with(base)
        {
            out.push(p);
        }
    }
    Ok(())
}

pub fn vault_fingerprint(root: &Path) -> AppResult<VaultFingerprint> {
    let base = require_clean_folder(root)?;
    let mut rows = Vec::new();
    let mut total_bytes = 0u64;
    collect_fp_rows(&base, &base, &mut rows, &mut total_bytes)?;
    rows.sort();
    let joined = rows.concat();
    Ok(VaultFingerprint {
        tree_sha256: sha256_str(&joined),
        files: rows.len(),
        bytes: total_bytes,
    })
}

fn collect_fp_rows(
    base: &Path,
    dir: &Path,
    rows: &mut Vec<String>,
    total_bytes: &mut u64,
) -> AppResult<()> {
    let mut entries: Vec<_> = fs::read_dir(dir)?.filter_map(Result::ok).collect();
    entries.sort_by_key(|e| e.file_name());
    for entry in entries {
        let name = entry.file_name();
        let s = name.to_string_lossy();
        if s.starts_with('.') || s == "__pycache__" {
            continue;
        }
        let ft = entry.file_type()?;
        require!(
            !ft.is_symlink(),
            "Use a notes folder without symbolic links, or import copies."
        );
        let p = entry.path();
        if ft.is_dir() {
            collect_fp_rows(base, &p, rows, total_bytes)?;
        } else if ft.is_file() {
            let data = fs::read(&p)?;
            *total_bytes += data.len() as u64;
            let digest = sha256_bytes(&data);
            let rel = rel_posix(&base, &p);
            rows.push(format!("{}\t{}\n", rel, digest));
        }
    }
    Ok(())
}

pub fn rel_posix(base: &Path, child: &Path) -> String {
    child
        .strip_prefix(base)
        .unwrap_or(child)
        .components()
        .map(|c| c.as_os_str().to_string_lossy().into_owned())
        .collect::<Vec<_>>()
        .join("/")
}

pub fn norm_title(s: &str) -> String {
    if s.is_empty() {
        return String::new();
    }
    let folded = casefold(&strip_accents(&nfkc(&nfc(s))));
    let cleaned: String = folded
        .chars()
        .map(|c| if c.is_alphanumeric() { c } else { ' ' })
        .collect();
    cleaned.split_whitespace().collect::<Vec<_>>().join(" ")
}

pub fn split_frontmatter(text: &str) -> (String, String) {
    if text.starts_with("---") {
        if let Some(m) = rx().fm_block.captures(text) {
            let fm = m.get(1).map(|x| x.as_str()).unwrap_or("").to_string();
            let end = m.get(0).map(|x| x.end()).unwrap_or(0);
            return (fm, text[end..].to_string());
        }
    }
    (String::new(), text.to_string())
}

pub fn strip_fenced_code(s: &str) -> String {
    rx().fence.replace_all(s, " ").into_owned()
}

pub fn strip_all_code(s: &str) -> String {
    let no_fence = strip_fenced_code(s);
    rx().inline_code.replace_all(&no_fence, " ").into_owned()
}

pub fn strip_wikilinks(s: &str) -> String {
    rx().wiki.replace_all(s, " ").into_owned()
}

pub fn parse_wikilink(inner: &str) -> String {
    let before_pipe = if let Some(idx) = inner.find("\\|") {
        let p2 = inner.find('|').unwrap_or(usize::MAX);
        if idx < p2 {
            &inner[..idx]
        } else {
            &inner[..p2]
        }
    } else if let Some(idx) = inner.find('|') {
        &inner[..idx]
    } else {
        inner
    };
    let mut target = before_pipe.split('#').next().unwrap_or("").trim().to_string();
    if target.len() >= 3 && target[target.len() - 3..].eq_ignore_ascii_case(".md") {
        target.truncate(target.len() - 3);
    }
    target
}

pub fn fm_tags(fm: &str) -> BTreeSet<String> {
    let mut tags = BTreeSet::new();
    let lines: Vec<&str> = fm.lines().collect();
    let mut i = 0usize;
    while i < lines.len() {
        if let Some(cap) = rx().fm_tags.captures(lines[i]) {
            let rest = cap.get(1).map(|m| m.as_str().trim()).unwrap_or("");
            let mut vals = Vec::new();
            if !rest.is_empty() {
                let inner = rest.trim_matches(|c| c == '[' || c == ']');
                for v in inner.split(|c: char| c == ',' || c.is_whitespace()) {
                    if !v.is_empty() {
                        vals.push(v.to_string());
                    }
                }
            } else {
                let mut j = i + 1;
                while j < lines.len() {
                    let trimmed = lines[j].trim_start();
                    if let Some(after_dash) = trimmed.strip_prefix('-') {
                        vals.push(after_dash.trim().to_string());
                        j += 1;
                    } else {
                        break;
                    }
                }
                if j > i + 1 {
                    i = j - 1;
                }
            }
            for v in vals {
                let t = v
                    .trim()
                    .trim_matches(|c| c == '\'' || c == '"')
                    .trim_start_matches('#')
                    .trim();
                if !t.is_empty() {
                    tags.insert(casefold(t));
                }
            }
        }
        i += 1;
    }
    tags
}

pub fn inline_tags(body_no_code: &str) -> BTreeSet<String> {
    let mut out = BTreeSet::new();
    for cap in rx().tag.captures_iter(body_no_code) {
        if let Some(m) = cap.get(1) {
            let t = m.as_str().trim_matches('/');
            if !t.is_empty() && !t.chars().all(|c| c.is_ascii_digit() || c == '/') {
                out.insert(casefold(t));
            }
        }
    }
    out
}

fn trim_doi_punct(s: &str) -> &str {
    s.trim_end_matches(&['.', ',', ';', ':', '\'', '"', '*'][..])
}

fn clean_doi(raw: &str) -> String {
    let decoded = urlencoding::decode(raw)
        .map(|c| c.into_owned())
        .unwrap_or_else(|_| raw.to_string());
    let mut d = trim_doi_punct(decoded.trim()).to_string();
    for (close, open) in [(')', '('), (']', '[')] {
        while d.ends_with(close)
            && d.chars().filter(|&c| c == close).count() > d.chars().filter(|&c| c == open).count()
        {
            d.pop();
            d = trim_doi_punct(&d).to_string();
        }
    }
    d.to_lowercase()
}

pub fn find_dois(text: &str) -> BTreeSet<String> {
    let unescaped = Regex::new(r"\\([_%#&$])")
        .unwrap()
        .replace_all(text, "$1");
    rx().doi
        .find_iter(&unescaped)
        .map(|m| clean_doi(m.as_str()))
        .filter(|d| d.len() > 8)
        .collect()
}

pub fn find_arxiv(text: &str) -> BTreeSet<String> {
    let mut out = BTreeSet::new();
    for cap in rx().arx_new.captures_iter(text) {
        if let Some(m) = cap.get(1) {
            out.insert(m.as_str().to_string());
        }
    }
    let old_sub = Regex::new(r"^([a-z\-]+)\.[a-z]{2}/").unwrap();
    for cap in rx().arx_old.captures_iter(text) {
        if let Some(m) = cap.get(1) {
            let low = m.as_str().to_lowercase();
            out.insert(old_sub.replace(&low, "$1/").into_owned());
        }
    }
    out
}

pub fn arxiv_from_dois(dois: &BTreeSet<String>) -> BTreeSet<String> {
    let mut out = BTreeSet::new();
    for d in dois {
        if let Some(cap) = rx().arx_doi.captures(d) {
            if let Some(m) = cap.get(1) {
                for a in find_arxiv(&format!("arXiv:{}", m.as_str())) {
                    out.insert(a);
                }
            }
        }
    }
    out
}

pub fn find_openalex(text: &str) -> BTreeSet<String> {
    rx().oa
        .captures_iter(text)
        .filter_map(|c| c.get(1).map(|m| m.as_str().to_uppercase()))
        .collect()
}

pub fn build_vault(root: &Path) -> AppResult<BuiltVault> {
    let base = require_clean_folder(root)?;
    let files = markdown_files(&base)?;
    let mut rels = Vec::with_capacity(files.len());
    let mut texts = HashMap::with_capacity(files.len());
    for f in &files {
        let r = nfc(&rel_posix(&base, f));
        let raw = String::from_utf8_lossy(&fs::read(f)?).into_owned();
        texts.insert(r.clone(), raw);
        rels.push(r);
    }

    let mut by_path: HashMap<String, String> = HashMap::new();
    let mut by_name: HashMap<String, Vec<String>> = HashMap::new();
    let mut by_title: HashMap<String, Vec<String>> = HashMap::new();
    let mut fm_title_map: HashMap<String, String> = HashMap::new();

    for r in &rels {
        let stem = &r[..r.len().saturating_sub(3)];
        by_path.insert(casefold(stem), r.clone());
        let base_stem = stem.rsplit('/').next().unwrap_or(stem);
        by_name.entry(casefold(base_stem)).or_default().push(r.clone());
        let (fm, _) = split_frontmatter(&texts[r]);
        if let Some(cap) = rx().fm_title.captures(&fm) {
            if let Some(m) = cap.get(1) {
                let tf = nfc(m.as_str().trim().trim_matches(|c| c == '\'' || c == '"'));
                if !tf.is_empty() {
                    by_title.entry(casefold(&tf)).or_default().push(r.clone());
                    fm_title_map.insert(r.clone(), tf);
                }
            }
        }
    }

    let pick = |cands: &[String], src_rel: &str| -> String {
        if cands.len() == 1 {
            return cands[0].clone();
        }
        let src_dir = src_rel.rsplit_once('/').map(|(d, _)| d).unwrap_or("");
        for p in cands {
            let p_dir = p.rsplit_once('/').map(|(d, _)| d).unwrap_or("");
            if p_dir == src_dir {
                return p.clone();
            }
        }
        cands
            .iter()
            .min_by(|a, b| {
                a.matches('/')
                    .count()
                    .cmp(&b.matches('/').count())
                    .then_with(|| a.cmp(b))
            })
            .unwrap()
            .clone()
    };

    let resolve = |tgt: &str, src_rel: &str| -> Option<(String, &'static str, usize)> {
        let key = casefold(nfc(tgt).replace('\\', "/").trim_matches('/'));
        let mut c: Vec<String> = if key.contains('/') {
            by_path
                .iter()
                .filter(|(k, _)| *k == &key || k.ends_with(&format!("/{}", key)))
                .map(|(_, p)| p.clone())
                .collect()
        } else {
            by_name.get(&key).cloned().unwrap_or_default()
        };
        c.sort();
        if !c.is_empty() {
            let n = c.len();
            return Some((pick(&c, src_rel), "file name", n));
        }
        let tkey = casefold(nfc(tgt).trim());
        let mut tc = by_title.get(&tkey).cloned().unwrap_or_default();
        tc.sort();
        if !tc.is_empty() {
            let n = tc.len();
            return Some((pick(&tc, src_rel), "title field", n));
        }
        None
    };

    let mut nodes: BTreeMap<String, VaultNode> = BTreeMap::new();
    let mut edge_set: BTreeSet<(String, String, String)> = BTreeSet::new();
    let mut stats: BTreeMap<String, usize> = BTreeMap::new();

    for r in &rels {
        let base_name = r.rsplit('/').next().unwrap_or(r);
        let label = base_name[..base_name.len().saturating_sub(3)].to_string();
        let folder = if let Some((top, _)) = r.split_once('/') {
            top.to_string()
        } else {
            "(top level)".to_string()
        };
        nodes.insert(
            format!("note:{}", r),
            VaultNode {
                kind: "note".to_string(),
                label,
                folder: Some(folder),
                title_field: Some(fm_title_map.get(r).cloned().unwrap_or_default()),
                idkind: None,
            },
        );
    }

    for r in &rels {
        let src = format!("note:{}", r);
        let text = &texts[r];
        let (fm, body) = split_frontmatter(text);
        let body_nc = strip_all_code(&body);
        let combined = format!("{}\n{}", fm, body_nc);
        for cap in rx().wiki.captures_iter(&combined) {
            *stats.entry("link occurrences".to_string()).or_default() += 1;
            let inner = cap.get(2).map(|m| m.as_str()).unwrap_or("");
            let tgt = parse_wikilink(inner);
            if tgt.is_empty() {
                *stats
                    .entry("link occurrences to a heading in the same note (skipped)".to_string())
                    .or_default() += 1;
                continue;
            }
            if let Some((hit, how, n)) = resolve(&tgt, r) {
                *stats
                    .entry(format!("link occurrences resolved by {}", how))
                    .or_default() += 1;
                if n > 1 {
                    *stats
                        .entry("link occurrences resolved among several same-named notes".to_string())
                        .or_default() += 1;
                }
                edge_set.insert((src.clone(), format!("note:{}", hit), "links_to".to_string()));
            } else {
                *stats
                    .entry("link occurrences unresolved".to_string())
                    .or_default() += 1;
                let unid = format!("unresolved:{}", casefold(&nfc(&tgt)));
                nodes.entry(unid.clone()).or_insert_with(|| VaultNode {
                    kind: "unresolved".to_string(),
                    label: tgt.clone(),
                    folder: None,
                    title_field: None,
                    idkind: None,
                });
                edge_set.insert((src.clone(), unid, "links_to".to_string()));
            }
        }
        for t in fm_tags(&fm).union(&inline_tags(&body_nc)) {
            let tid = format!("tag:{}", t);
            nodes.entry(tid.clone()).or_insert_with(|| VaultNode {
                kind: "tag".to_string(),
                label: t.clone(),
                folder: None,
                title_field: None,
                idkind: None,
            });
            edge_set.insert((src.clone(), tid, "tagged".to_string()));
        }
        let dois = find_dois(text);
        for d in &dois {
            let did = format!("doi:{}", d);
            nodes.entry(did.clone()).or_insert_with(|| VaultNode {
                kind: "identifier".to_string(),
                label: d.clone(),
                folder: None,
                title_field: None,
                idkind: Some("doi".to_string()),
            });
            edge_set.insert((src.clone(), did, "mentions".to_string()));
        }
        for a in find_arxiv(text).union(&arxiv_from_dois(&dois)) {
            let aid = format!("arxiv:{}", a);
            nodes.entry(aid.clone()).or_insert_with(|| VaultNode {
                kind: "identifier".to_string(),
                label: a.clone(),
                folder: None,
                title_field: None,
                idkind: Some("arxiv".to_string()),
            });
            edge_set.insert((src.clone(), aid, "mentions".to_string()));
        }
        for w in find_openalex(text) {
            let wid = format!("openalex:{}", w);
            nodes.entry(wid.clone()).or_insert_with(|| VaultNode {
                kind: "identifier".to_string(),
                label: w,
                folder: None,
                title_field: None,
                idkind: Some("openalex".to_string()),
            });
            edge_set.insert((src.clone(), wid, "mentions".to_string()));
        }
    }

    Ok(BuiltVault {
        nodes,
        edges: edge_set.into_iter().collect(),
        stats,
    })
}

pub fn unkeyed_names(nodes: &BTreeMap<String, VaultNode>) -> HashSet<String> {
    let mut counts: HashMap<String, usize> = HashMap::new();
    for n in nodes.values() {
        if n.kind == "note" {
            *counts.entry(norm_title(&n.label)).or_default() += 1;
        }
    }
    let mut out: HashSet<String> = FRONT_PAGES.iter().map(|s| (*s).to_string()).collect();
    for (t, c) in counts {
        if c > 1 {
            out.insert(t);
        }
    }
    out
}

pub fn keys_of(n: &VaultNode, skip: &HashSet<String>) -> Vec<((String, String), String)> {
    if n.kind == "identifier" {
        let idk = n.idkind.clone().unwrap_or_default();
        return vec![((idk.clone(), n.label.clone()), idk)];
    }
    if n.kind == "note" {
        let t = norm_title(&n.label);
        let tf = norm_title(n.title_field.as_deref().unwrap_or(""));
        let mut out = Vec::new();
        if !t.is_empty() && !skip.contains(&t) {
            out.push((
                ("title".to_string(), t.clone()),
                "title: note file name".to_string(),
            ));
        }
        if !tf.is_empty() && tf != t && !skip.contains(&tf) {
            out.push((
                ("title".to_string(), tf),
                "title: note title field".to_string(),
            ));
        }
        return out;
    }
    if n.kind == "unresolved" {
        let t = norm_title(&n.label);
        if !t.is_empty() && !skip.contains(&t) {
            return vec![(
                ("title".to_string(), t),
                "title: unresolved link name".to_string(),
            )];
        }
    }
    Vec::new()
}


mod facts;
pub use self::facts::*;
