use std::collections::{HashMap, HashSet};
use std::sync::OnceLock;

use regex::Regex;
use serde_json::{json, Value};

use crate::require;
use crate::util::{casefold, nfc, AppError, AppResult};

pub fn latex_escape(val: &str) -> String {
    let collapsed = val.split_whitespace().collect::<Vec<_>>().join(" ");
    let s = if collapsed.is_empty() { "—" } else { &collapsed };
    let mut out = String::with_capacity(s.len() + 8);
    for c in s.chars() {
        match c {
            '\\' => out.push_str(r"\textbackslash{}"),
            '&' => out.push_str(r"\&"),
            '%' => out.push_str(r"\%"),
            '$' => out.push_str(r"\$"),
            '#' => out.push_str(r"\#"),
            '_' => out.push_str(r"\_"),
            '{' => out.push_str(r"\{"),
            '}' => out.push_str(r"\}"),
            '~' => out.push_str(r"\textasciitilde{}"),
            '^' => out.push_str(r"\textasciicircum{}"),
            _ => out.push(c),
        }
    }
    out
}

pub fn format_latex_table<S: AsRef<str>>(
    caption: &str,
    label: &str,
    headers: &[&str],
    align: &str,
    rows: &[Vec<S>],
    note: &str,
) -> AppResult<String> {
    require!(
        headers.len() == align.chars().count(),
        "LaTeX table header count must match column alignment specification."
    );
    let safe_label: String = label
        .chars()
        .filter(|c| c.is_ascii_alphanumeric() || matches!(c, '_' | ':' | '-'))
        .collect();
    let lbl = if safe_label.is_empty() {
        "tab:callosum"
    } else {
        &safe_label
    };
    let head_row = headers
        .iter()
        .map(|h| latex_escape(h))
        .collect::<Vec<_>>()
        .join(" & ");
    let mut lines = vec![
        "% Requires \\usepackage{booktabs}".to_string(),
        "\\begin{table}[htbp]".to_string(),
        "  \\centering".to_string(),
        format!("  \\caption{{{}}}", latex_escape(caption)),
        format!("  \\label{{{}}}", lbl),
        format!("  \\begin{{tabular}}{{{}}}", align),
        "    \\toprule".to_string(),
        format!("    {} \\\\", head_row),
        "    \\midrule".to_string(),
    ];
    for r in rows {
        let cells = r
            .iter()
            .map(|c| latex_escape(c.as_ref()))
            .collect::<Vec<_>>()
            .join(" & ");
        lines.push(format!("    {} \\\\", cells));
    }
    lines.push("    \\bottomrule".to_string());
    lines.push("  \\end{tabular}".to_string());
    if !note.is_empty() {
        lines.push(format!(
            "  \\par\\smallskip\\footnotesize\\emph{{Note.}} {}",
            latex_escape(note)
        ));
    }
    lines.push("\\end{table}".to_string());
    Ok(lines.join("\n") + "\n")
}

fn clean_title(text: &str, fallback: &str) -> String {
    static PUNCT_RE: OnceLock<Regex> = OnceLock::new();
    let re = PUNCT_RE.get_or_init(|| Regex::new(r#"[\\/\[\]#|:*?"<>]"#).unwrap());
    let norm = nfc(&text.split_whitespace().collect::<Vec<_>>().join(" "));
    let no_punct = re.replace_all(&norm, " ");
    let mut t = no_punct
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .trim_start_matches('.')
        .trim()
        .to_string();
    if t.is_empty() {
        t = fallback.to_string();
    }
    t = t.chars().take(110).collect::<String>().trim().to_string();
    while t.len() > 200 {
        t.pop();
        t = t.trim().to_string();
    }
    if t.is_empty() {
        fallback.to_string()
    } else {
        t
    }
}

fn unique_title(desired: &str, used: &mut HashSet<String>) -> String {
    let base = clean_title(desired, "Untitled");
    let mut cand = base.clone();
    let mut n = 2usize;
    while used.contains(&casefold(&cand)) {
        let suffix = format!(" ({})", n);
        let prefix: String = base.chars().take(110usize.saturating_sub(suffix.len())).collect();
        cand = format!("{}{}", prefix.trim(), suffix);
        n += 1;
    }
    used.insert(casefold(&cand));
    cand
}

fn yaml_escape(val: &str) -> String {
    let s = val.lines().collect::<Vec<_>>().join(" ").trim().to_string();
    if s.is_empty() {
        return "\"\"".to_string();
    }
    let low = s.to_lowercase();
    let special = s.chars().any(|c| {
        matches!(
            c,
            ':' | '#' | '"' | '\'' | '[' | ']' | '{' | '}' | ',' | '&' | '*' | '!' | '?' | '|' | '>' | '<' | '%' | '@' | '`'
        )
    });
    if special || matches!(low.as_str(), "true" | "false" | "null" | "yes" | "no") {
        serde_json::to_string(&s).unwrap_or_else(|_| format!("\"{}\"", s))
    } else {
        s
    }
}

#[derive(Clone)]
enum YamlVal {
    Str(String),
    List(Vec<String>),
}

fn build_md(frontmatter: &[(String, YamlVal)], body_lines: &[String], links: &[String]) -> String {
    let mut parts = Vec::new();
    if !frontmatter.is_empty() {
        let mut fm = vec!["---".to_string()];
        for (k, v) in frontmatter {
            let clean_k: String = k
                .chars()
                .map(|c| if c.is_ascii_alphanumeric() || c == '_' || c == '-' { c } else { '_' })
                .collect::<String>()
                .trim_matches('_')
                .to_string();
            if clean_k.is_empty() {
                continue;
            }
            match v {
                YamlVal::Str(s) if !s.trim().is_empty() => {
                    fm.push(format!("{}: {}", clean_k, yaml_escape(s)));
                }
                YamlVal::List(items) => {
                    let non_empty: Vec<String> = items
                        .iter()
                        .map(|x| x.trim())
                        .filter(|x| !x.is_empty())
                        .map(yaml_escape)
                        .collect();
                    if !non_empty.is_empty() {
                        fm.push(format!("{}: [{}]", clean_k, non_empty.join(", ")));
                    }
                }
                _ => {}
            }
        }
        if fm.len() > 1 {
            fm.push("---".to_string());
            parts.push(fm.join("\n"));
        }
    }
    let body: Vec<&str> = body_lines
        .iter()
        .map(|s| s.trim())
        .filter(|s| !s.is_empty())
        .collect();
    if !body.is_empty() {
        parts.push(body.join("\n\n"));
    }
    let mut seen = HashSet::new();
    let mut link_lines = Vec::new();
    for t in links {
        let tr = t.trim();
        if !tr.is_empty() && seen.insert(casefold(tr)) {
            link_lines.push(format!("[[{}]]", tr));
        }
    }
    if !link_lines.is_empty() {
        parts.push(link_lines.join("\n"));
    }
    if parts.is_empty() {
        String::new()
    } else {
        parts.join("\n\n") + "\n"
    }
}

struct LitRecord {
    entry_type: String,
    citekey: String,
    title: String,
    authors: Vec<String>,
    year: String,
    venue: String,
    doi: String,
    url: String,
    publisher: String,
    keywords: Vec<String>,
    abstract_text: String,
}

fn records_to_literature_notes(
    records: &[LitRecord],
    source_label: &str,
    link_authors: bool,
    link_venues: bool,
    link_keywords: bool,
) -> Value {
    let mut used = HashSet::new();
    let mut order: Vec<String> = Vec::new();
    let mut specs: HashMap<String, (Vec<(String, YamlVal)>, Vec<String>, Vec<String>)> = HashMap::new();
    let mut hub_nodes: HashMap<(&str, String), String> = HashMap::new();

    fn ensure_hub(
        kind_label: &'static str,
        raw_name: &str,
        source_label: &str,
        used: &mut HashSet<String>,
        order: &mut Vec<String>,
        specs: &mut HashMap<String, (Vec<(String, YamlVal)>, Vec<String>, Vec<String>)>,
        hub_nodes: &mut HashMap<(&'static str, String), String>,
    ) -> String {
        let clean = clean_title(raw_name, "Untitled");
        let canon = (kind_label, casefold(&clean));
        if let Some(existing) = hub_nodes.get(&canon) {
            return existing.clone();
        }
        let t = unique_title(&clean, used);
        hub_nodes.insert(canon, t.clone());
        let cap_kind = format!("{}{}", &kind_label[..1].to_uppercase(), &kind_label[1..]);
        order.push(t.clone());
        specs.insert(
            t.clone(),
            (
                vec![
                    ("type".to_string(), YamlVal::Str(kind_label.to_string())),
                    ("source".to_string(), YamlVal::Str(source_label.to_string())),
                ],
                vec![format!("{} entity node extracted from {}.", cap_kind, source_label)],
                Vec::new(),
            ),
        );
        t
    }

    for rec in records {
        let desired = if !rec.title.is_empty() {
            &rec.title
        } else if !rec.citekey.is_empty() {
            &rec.citekey
        } else {
            "Untitled Record"
        };
        let title = unique_title(desired, &mut used);
        let mut fm = vec![
            ("type".to_string(), YamlVal::Str("publication".to_string())),
            ("entry_type".to_string(), YamlVal::Str(rec.entry_type.clone())),
        ];
        for (k, v) in [
            ("citekey", &rec.citekey),
            ("year", &rec.year),
            ("venue", &rec.venue),
            ("doi", &rec.doi),
            ("url", &rec.url),
            ("publisher", &rec.publisher),
        ] {
            if !v.is_empty() {
                fm.push((k.to_string(), YamlVal::Str(v.clone())));
            }
        }
        if !rec.authors.is_empty() {
            fm.push(("authors".to_string(), YamlVal::List(rec.authors.clone())));
        }
        if !rec.keywords.is_empty() {
            fm.push(("keywords".to_string(), YamlVal::List(rec.keywords.clone())));
        }

        let mut body = Vec::new();
        if !rec.abstract_text.is_empty() {
            body.push(rec.abstract_text.clone());
        } else {
            let auth_str = rec.authors.iter().take(4).cloned().collect::<Vec<_>>().join(", ");
            let summary: Vec<&str> = [auth_str.as_str(), rec.year.as_str(), rec.venue.as_str()]
                .into_iter()
                .filter(|s| !s.is_empty())
                .collect();
            if !summary.is_empty() {
                body.push(summary.join(" · "));
            }
        }

        let mut links = Vec::new();
        if link_authors {
            for a in &rec.authors {
                if !a.is_empty() && !a.eq_ignore_ascii_case("others") {
                    links.push(ensure_hub(
                        "author",
                        a,
                        source_label,
                        &mut used,
                        &mut order,
                        &mut specs,
                        &mut hub_nodes,
                    ));
                }
            }
        }
        if link_venues && !rec.venue.is_empty() {
            links.push(ensure_hub(
                "venue",
                &rec.venue,
                source_label,
                &mut used,
                &mut order,
                &mut specs,
                &mut hub_nodes,
            ));
        }
        if link_keywords {
            for kw in &rec.keywords {
                if kw.chars().count() >= 2 {
                    links.push(ensure_hub(
                        "keyword",
                        kw,
                        source_label,
                        &mut used,
                        &mut order,
                        &mut specs,
                        &mut hub_nodes,
                    ));
                }
            }
        }
        order.push(title.clone());
        specs.insert(title, (fm, body, links));
    }

    let notes: Vec<Value> = order
        .into_iter()
        .map(|t| {
            let (fm, body, links) = &specs[&t];
            json!({"title": t, "body": build_md(fm, body, links)})
        })
        .collect();
    json!({
        "notes": notes,
        "entries": records.len(),
        "hubs": hub_nodes.len(),
    })
}

fn is_escaped(bytes: &[u8], pos: usize) -> bool {
    let mut bs = 0usize;
    let mut k = pos;
    while k > 0 && bytes[k - 1] == b'\\' {
        bs += 1;
        k -= 1;
    }
    bs % 2 == 1
}

fn strip_tex(s: &str) -> String {
    static CMD_RE: OnceLock<Regex> = OnceLock::new();
    let re = CMD_RE.get_or_init(|| Regex::new(r"\\[a-zA-Z]+\s*\{([^{}]*)\}").unwrap());
    let s1 = re.replace_all(s, "$1");
    let s2 = s1.replace(['{', '}'], "");
    s2.split_whitespace().collect::<Vec<_>>().join(" ")
}

pub fn parse_bibtex(
    text: &str,
    link_authors: bool,
    link_venues: bool,
    link_keywords: bool,
) -> AppResult<Value> {
    require!(!text.trim().is_empty(), "BibTeX input is empty.");
    static ENTRY_RE: OnceLock<Regex> = OnceLock::new();
    static FIELD_RE: OnceLock<Regex> = OnceLock::new();
    static BARE_RE: OnceLock<Regex> = OnceLock::new();
    static AND_RE: OnceLock<Regex> = OnceLock::new();
    let entry_re = ENTRY_RE.get_or_init(|| Regex::new(r"^@([A-Za-z]+)\s*([{(])").unwrap());
    let field_re = FIELD_RE.get_or_init(|| Regex::new(r"^([A-Za-z0-9_.:-]+)\s*=\s*").unwrap());
    let bare_re = BARE_RE.get_or_init(|| Regex::new(r"^[^,}\)\s#]+").unwrap());
    let and_re = AND_RE.get_or_init(|| Regex::new(r"(?i)\s+and\s+").unwrap());

    let bytes = text.as_bytes();
    let n = bytes.len();
    let mut i = 0usize;
    let mut entries = Vec::new();

    while i < n {
        let Some(rel_at) = text[i..].find('@') else {
            break;
        };
        let at = i + rel_at;
        let Some(m) = entry_re.captures(&text[at..]) else {
            i = at + 1;
            continue;
        };
        let etype = m.get(1).unwrap().as_str().to_lowercase();
        let opener = m.get(2).unwrap().as_str().as_bytes()[0];
        let closer = if opener == b'{' { b'}' } else { b')' };
        let mut pos = at + m.get(0).unwrap().end();

        if matches!(etype.as_str(), "comment" | "preamble" | "string") {
            let mut depth = 1usize;
            let mut in_quote = false;
            while pos < n && depth > 0 {
                let ch = bytes[pos];
                if ch == b'"' && !is_escaped(bytes, pos) {
                    in_quote = !in_quote;
                } else if !in_quote {
                    if ch == opener {
                        depth += 1;
                    } else if ch == closer {
                        depth -= 1;
                    }
                }
                pos += 1;
            }
            require!(depth == 0, "Unclosed BibTeX @{} block near byte {}.", etype, at);
            i = pos;
            continue;
        }

        let rel_comma = text[pos..]
            .find(',')
            .ok_or_else(|| AppError::input(format!("Malformed BibTeX entry near byte {}.", at)))?;
        let comma = pos + rel_comma;
        let citekey = text[pos..comma].trim().to_string();
        require!(
            !citekey.is_empty() && !citekey.contains(['{', '}', '\n', '\r']),
            "Malformed BibTeX citation key near byte {}.",
            at
        );
        pos = comma + 1;
        let mut fields: HashMap<String, String> = HashMap::new();

        while pos < n {
            while pos < n && matches!(bytes[pos], b' ' | b'\t' | b'\r' | b'\n' | b',') {
                pos += 1;
            }
            require!(pos < n, "Unclosed BibTeX entry @{}{{{}}}.", etype, citekey);
            if bytes[pos] == closer {
                pos += 1;
                break;
            }
            let fm = field_re.captures(&text[pos..]).ok_or_else(|| {
                let end = (pos + 24).min(n);
                AppError::input(format!(
                    "Malformed BibTeX field near '{}' in entry {}.",
                    text[pos..end].trim(),
                    citekey
                ))
            })?;
            let fkey = fm.get(1).unwrap().as_str().to_lowercase();
            pos += fm.get(0).unwrap().end();
            let mut val_parts = Vec::new();
            while pos < n {
                while pos < n && matches!(bytes[pos], b' ' | b'\t' | b'\r' | b'\n') {
                    pos += 1;
                }
                if pos >= n {
                    break;
                }
                let ch = bytes[pos];
                if ch == b'{' {
                    let mut depth = 1usize;
                    let start = pos + 1;
                    pos += 1;
                    while pos < n && depth > 0 {
                        if bytes[pos] == b'{' && !is_escaped(bytes, pos) {
                            depth += 1;
                        } else if bytes[pos] == b'}' && !is_escaped(bytes, pos) {
                            depth -= 1;
                        }
                        pos += 1;
                    }
                    require!(
                        depth == 0,
                        "Unbalanced braces in BibTeX entry {}, field {}.",
                        citekey,
                        fkey
                    );
                    val_parts.push(text[start..(pos - 1)].to_string());
                } else if ch == b'"' {
                    pos += 1;
                    let start = pos;
                    let mut depth = 0usize;
                    while pos < n {
                        if bytes[pos] == b'{' && !is_escaped(bytes, pos) {
                            depth += 1;
                        } else if bytes[pos] == b'}' && !is_escaped(bytes, pos) {
                            depth = depth.saturating_sub(1);
                        } else if bytes[pos] == b'"' && depth == 0 && !is_escaped(bytes, pos) {
                            break;
                        }
                        pos += 1;
                    }
                    require!(
                        pos < n,
                        "Unclosed quote in BibTeX entry {}, field {}.",
                        citekey,
                        fkey
                    );
                    val_parts.push(text[start..pos].to_string());
                    pos += 1;
                } else if let Some(bm) = bare_re.find(&text[pos..]) {
                    val_parts.push(bm.as_str().to_string());
                    pos += bm.end();
                } else {
                    break;
                }
                while pos < n && matches!(bytes[pos], b' ' | b'\t' | b'\r' | b'\n') {
                    pos += 1;
                }
                if pos < n && bytes[pos] == b'#' {
                    pos += 1;
                    continue;
                }
                break;
            }
            fields.insert(fkey, strip_tex(&val_parts.join(" ")));
        }
        entries.push((etype, citekey, fields));
        i = pos;
    }

    require!(
        !entries.is_empty(),
        "No BibTeX entries found. Expecting @article{{...}} or similar blocks."
    );

    let recs: Vec<LitRecord> = entries
        .into_iter()
        .map(|(etype, citekey, f)| {
            let authors = f
                .get("author")
                .map(|s| {
                    and_re
                        .split(s)
                        .map(str::trim)
                        .filter(|a| !a.is_empty())
                        .map(ToOwned::to_owned)
                        .collect()
                })
                .unwrap_or_default();
            let keywords = f
                .get("keywords")
                .map(|s| {
                    s.split([';', ','])
                        .map(str::trim)
                        .filter(|k| !k.is_empty())
                        .map(ToOwned::to_owned)
                        .collect()
                })
                .unwrap_or_default();
            let venue = f
                .get("journal")
                .or_else(|| f.get("booktitle"))
                .cloned()
                .unwrap_or_default();
            LitRecord {
                entry_type: etype,
                title: f.get("title").cloned().unwrap_or_else(|| citekey.clone()),
                citekey,
                authors,
                year: f.get("year").cloned().unwrap_or_default(),
                venue,
                doi: f.get("doi").cloned().unwrap_or_default(),
                url: f.get("url").cloned().unwrap_or_default(),
                publisher: f.get("publisher").cloned().unwrap_or_default(),
                keywords,
                abstract_text: f.get("abstract").cloned().unwrap_or_default(),
            }
        })
        .collect();

    Ok(records_to_literature_notes(
        &recs,
        "BibTeX",
        link_authors,
        link_venues,
        link_keywords,
    ))
}

pub fn parse_ris(
    text: &str,
    link_authors: bool,
    link_venues: bool,
    link_keywords: bool,
) -> AppResult<Value> {
    require!(!text.trim().is_empty(), "RIS input is empty.");
    let cleaned = text.trim_start_matches('\u{feff}');
    static TY_RE: OnceLock<Regex> = OnceLock::new();
    static LINE_RE: OnceLock<Regex> = OnceLock::new();
    static YEAR_RE: OnceLock<Regex> = OnceLock::new();
    let ty_re = TY_RE.get_or_init(|| Regex::new(r"(?m)^TY\s+-\s+").unwrap());
    let line_re = LINE_RE.get_or_init(|| Regex::new(r"^([A-Z0-9]{2})\s+-\s?(.*)$").unwrap());
    let year_re = YEAR_RE.get_or_init(|| Regex::new(r"\b(1[89]\d{2}|20\d{2})\b").unwrap());
    require!(
        ty_re.is_match(cleaned),
        "No RIS records found. Expecting lines starting with 'TY  - '."
    );

    let mut raw_recs: Vec<HashMap<String, Vec<String>>> = Vec::new();
    let mut cur: Option<HashMap<String, Vec<String>>> = None;
    let mut last_tag: Option<String> = None;

    for raw_line in cleaned.lines() {
        let line = raw_line.trim_end();
        if line.trim().is_empty() {
            continue;
        }
        if let Some(m) = line_re.captures(line) {
            let tag = m.get(1).unwrap().as_str().to_string();
            let val = m.get(2).unwrap().as_str().trim().to_string();
            if tag == "TY" {
                if let Some(prev) = cur.take() {
                    raw_recs.push(prev);
                }
                let mut map = HashMap::new();
                map.insert("TY".to_string(), vec![val]);
                cur = Some(map);
                last_tag = Some("TY".to_string());
            } else if tag == "ER" {
                if let Some(prev) = cur.take() {
                    raw_recs.push(prev);
                }
                last_tag = None;
            } else if let Some(ref mut map) = cur {
                map.entry(tag.clone()).or_default().push(val);
                last_tag = Some(tag);
            }
        } else if let (Some(ref mut map), Some(ref lt)) = (&mut cur, &last_tag) {
            if matches!(lt.as_str(), "AB" | "N2" | "TI" | "T1") {
                if let Some(last_val) = map.get_mut(lt).and_then(|v| v.last_mut()) {
                    *last_val = format!("{} {}", last_val, line.trim()).trim().to_string();
                }
            }
        }
    }
    if let Some(prev) = cur {
        raw_recs.push(prev);
    }
    require!(!raw_recs.is_empty(), "No non-empty RIS records found.");

    let mut parsed = Vec::with_capacity(raw_recs.len());
    for (idx, r) in raw_recs.into_iter().enumerate() {
        let first = |tags: &[&str]| -> String {
            tags.iter()
                .filter_map(|t| r.get(*t))
                .flatten()
                .find(|v| !v.is_empty())
                .cloned()
                .unwrap_or_default()
        };
        let all_vals = |tags: &[&str]| -> Vec<String> {
            tags.iter()
                .filter_map(|t| r.get(*t))
                .flatten()
                .filter(|v| !v.is_empty())
                .cloned()
                .collect()
        };
        let year_raw = first(&["PY", "Y1", "DA"]);
        let year = year_re
            .captures(&year_raw)
            .and_then(|c| c.get(1))
            .map(|m| m.as_str().to_string())
            .unwrap_or_else(|| year_raw.chars().take(4).collect());
        let mut keywords = Vec::new();
        for raw_kw in all_vals(&["KW"]) {
            for piece in raw_kw.split([';', ',']) {
                let p = piece.trim();
                if !p.is_empty() {
                    keywords.push(p.to_string());
                }
            }
        }
        let ty = first(&["TY"]).to_lowercase();
        let ck = first(&["ID", "AN"]);
        let ti = first(&["TI", "T1", "CT"]);
        parsed.push(LitRecord {
            entry_type: if ty.is_empty() { "jour".to_string() } else { ty },
            citekey: if ck.is_empty() { format!("ris_{}", idx + 1) } else { ck },
            title: if ti.is_empty() { format!("RIS Record {}", idx + 1) } else { ti },
            authors: all_vals(&["AU", "A1", "A2"]),
            year,
            venue: first(&["JO", "JF", "T2", "JA", "BT"]),
            doi: first(&["DO"]),
            url: first(&["UR", "L1"]),
            publisher: first(&["PB"]),
            keywords,
            abstract_text: all_vals(&["AB", "N2"]).join(" "),
        });
    }

    Ok(records_to_literature_notes(
        &parsed,
        "RIS",
        link_authors,
        link_venues,
        link_keywords,
    ))
}


mod graph_io;
pub use self::graph_io::*;
mod export;
pub use self::export::*;
