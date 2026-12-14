use std::collections::{HashMap, HashSet};
use std::path::Path;

use serde_json::{json, Value};

use crate::diagnostics::{analyze_vault, DESKTOP_BETWEENNESS_MAX_N};
use crate::util::{py_round, AppError, AppResult};
use crate::vault::{build_vault, note_facts, scan_raw_notes};
use super::*;

pub(super) fn xml_escape(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for c in s.chars() {
        if (c as u32) < 0x20 && !matches!(c, '\t' | '\n' | '\r') {
            continue;
        }
        match c {
            '&' => out.push_str("&amp;"),
            '<' => out.push_str("&lt;"),
            '>' => out.push_str("&gt;"),
            '"' => out.push_str("&quot;"),
            _ => out.push(c),
        }
    }
    out
}

pub fn export_vault(root: &Path, name: &str, fmt: &str) -> AppResult<Value> {
    let diag = analyze_vault(root, DESKTOP_BETWEENNESS_MAX_N)?;
    let built = build_vault(root)?;
    let note_keys: Vec<String> = built
        .nodes
        .iter()
        .filter(|(_, v)| v.kind == "note")
        .map(|(k, _)| k.clone())
        .collect();
    let facts = note_facts(root, &built.nodes);
    let (_, raw_fm) = scan_raw_notes(root, &note_keys)?;
    let idx: HashMap<&str, usize> = note_keys
        .iter()
        .enumerate()
        .map(|(i, k)| (k.as_str(), i))
        .collect();
    let row_by_file: HashMap<&str, &Value> = diag["nodes"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(|r| Some((r["file"].as_str()?, r)))
        .collect();
    let mut dir_edges: Vec<(usize, usize)> = built
        .edges
        .iter()
        .filter(|(u, v, k)| k == "links_to" && u != v && idx.contains_key(u.as_str()) && idx.contains_key(v.as_str()))
        .map(|(u, v, _)| (idx[u.as_str()], idx[v.as_str()]))
        .collect();
    dir_edges.sort_unstable();
    dir_edges.dedup();

    let clean_name = clean_title(name, "vault");

    match fmt {
        "graphml" => {
            let mut lines = vec![
                r#"<?xml version="1.0" encoding="UTF-8"?>"#.to_string(),
                r#"<graphml xmlns="http://graphml.graphdrawing.org/xmlns">"#.to_string(),
            ];
            for (kid, aname, atype) in [
                ("d_label", "label", "string"),
                ("d_file", "file", "string"),
                ("d_sha", "sha256", "string"),
                ("d_in", "in_degree", "int"),
                ("d_out", "out_degree", "int"),
                ("d_pr", "pagerank", "double"),
                ("d_btw", "betweenness_undir", "double"),
                ("d_dbtw", "betweenness_dir", "double"),
                ("d_clu", "clustering", "double"),
                ("d_ap", "is_articulation", "boolean"),
            ] {
                lines.push(format!(
                    r#"  <key id="{}" for="node" attr.name="{}" attr.type="{}" />"#,
                    kid, aname, atype
                ));
            }
            lines.push(format!(
                r#"  <graph id="{}" edgedefault="directed">"#,
                xml_escape(&clean_title(name, "Callosum"))
            ));
            for (i, k) in note_keys.iter().enumerate() {
                let rel = &k[5..];
                let row = row_by_file[rel];
                lines.push(format!(r#"    <node id="n{}">"#, i));
                let mut pairs = vec![
                    ("d_label", row["title"].as_str().unwrap_or("").to_string()),
                    ("d_file", rel.to_string()),
                    ("d_sha", row["sha256"].as_str().unwrap_or("").to_string()),
                    ("d_in", row["in_deg"].to_string()),
                    ("d_out", row["out_deg"].to_string()),
                    ("d_pr", format!("{:.10}", row["pagerank"].as_f64().unwrap_or(0.0))),
                ];
                if let Some(b) = row["betweenness"].as_f64() {
                    pairs.push(("d_btw", format!("{:.10}", b)));
                }
                if let Some(db) = row["directed_betweenness"].as_f64() {
                    pairs.push(("d_dbtw", format!("{:.10}", db)));
                }
                pairs.push(("d_clu", format!("{:.10}", row["clustering"].as_f64().unwrap_or(0.0))));
                pairs.push((
                    "d_ap",
                    if row["is_articulation"].as_bool().unwrap_or(false) {
                        "true".to_string()
                    } else {
                        "false".to_string()
                    },
                ));
                for (dk, dv) in pairs {
                    lines.push(format!(
                        r#"      <data key="{}">{}</data>"#,
                        dk,
                        xml_escape(&dv)
                    ));
                }
                lines.push("    </node>".to_string());
            }
            for (ei, &(u, v)) in dir_edges.iter().enumerate() {
                lines.push(format!(
                    r#"    <edge id="e{}" source="n{}" target="n{}" />"#,
                    ei, u, v
                ));
            }
            lines.push("  </graph>".to_string());
            lines.push("</graphml>".to_string());
            Ok(json!({
                "filename": format!("{}.graphml", clean_name),
                "mime": "application/xml",
                "content": lines.join("\n") + "\n",
            }))
        }
        "jsonld" => {
            let mut out_map: Vec<Vec<String>> = vec![Vec::new(); note_keys.len()];
            for &(u, v) in &dir_edges {
                out_map[u].push(format!("urn:callosum:node:{}", v));
            }
            let mut graph_items = Vec::with_capacity(note_keys.len());
            for (i, k) in note_keys.iter().enumerate() {
                let rel = &k[5..];
                let row = row_by_file[rel];
                let mut item = serde_json::Map::new();
                item.insert("@id".to_string(), json!(format!("urn:callosum:node:{}", i)));
                item.insert("@type".to_string(), json!("Topic"));
                item.insert("name".to_string(), row["title"].clone());
                item.insert("file".to_string(), json!(rel));
                item.insert("sha256".to_string(), row["sha256"].clone());
                item.insert("inDegree".to_string(), row["in_deg"].clone());
                item.insert("outDegree".to_string(), row["out_deg"].clone());
                item.insert(
                    "pagerank".to_string(),
                    json!(py_round(row["pagerank"].as_f64().unwrap_or(0.0), 10)),
                );
                item.insert(
                    "clustering".to_string(),
                    json!(py_round(row["clustering"].as_f64().unwrap_or(0.0), 10)),
                );
                item.insert("isArticulationPoint".to_string(), row["is_articulation"].clone());
                if let Some(b) = row["betweenness"].as_f64() {
                    item.insert("betweennessUndirected".to_string(), json!(py_round(b, 10)));
                    item.insert(
                        "betweennessDirected".to_string(),
                        json!(py_round(row["directed_betweenness"].as_f64().unwrap_or(0.0), 10)),
                    );
                }
                if let Some(f) = facts.get(k).filter(|f| !f.x.is_empty()) {
                    item.insert("description".to_string(), json!(f.x));
                }
                if let Some(fm) = raw_fm.get(k).filter(|m| !m.is_empty()) {
                    item.insert("frontmatter".to_string(), json!(fm));
                }
                if !out_map[i].is_empty() {
                    let targets: Vec<Value> = out_map[i].iter().map(|t| json!({"@id": t})).collect();
                    item.insert("linksTo".to_string(), Value::Array(targets));
                }
                graph_items.push(Value::Object(item));
            }
            let doc = json!({
                "@context": {
                    "schema": "https://schema.org/",
                    "name": "schema:name",
                    "description": "schema:description",
                    "linksTo": {"@id": "https://callosum.local/ns#linksTo", "@type": "@id"},
                },
                "name": name,
                "fingerprint": diag["fingerprint"],
                "summary": diag["summary"],
                "@graph": graph_items,
            });
            Ok(json!({
                "filename": format!("{}.jsonld", clean_name),
                "mime": "application/ld+json",
                "content": serde_json::to_string_pretty(&doc)? + "\n",
            }))
        }
        "csv_nodes" => {
            let mut wtr = csv::Writer::from_writer(Vec::new());
            wtr.write_record([
                "title",
                "file",
                "sha256",
                "in_degree",
                "out_degree",
                "undirected_degree",
                "pagerank",
                "betweenness_undirected",
                "betweenness_directed",
                "clustering",
                "is_articulation",
                "unkeyed",
                "scc_size",
                "wcc_id",
            ])
            .map_err(|e| AppError::internal(e.to_string()))?;
            for r in diag["nodes"].as_array().unwrap() {
                wtr.write_record(&[
                    r["title"].as_str().unwrap_or("").to_string(),
                    r["file"].as_str().unwrap_or("").to_string(),
                    r["sha256"].as_str().unwrap_or("").to_string(),
                    r["in_deg"].to_string(),
                    r["out_deg"].to_string(),
                    r["undir_deg"].to_string(),
                    format!("{:.10}", r["pagerank"].as_f64().unwrap_or(0.0)),
                    r["betweenness"].as_f64().map_or(String::new(), |v| format!("{:.10}", v)),
                    r["directed_betweenness"].as_f64().map_or(String::new(), |v| format!("{:.10}", v)),
                    format!("{:.10}", r["clustering"].as_f64().unwrap_or(0.0)),
                    if r["is_articulation"].as_bool().unwrap_or(false) { "True".to_string() } else { "False".to_string() },
                    if r["unkeyed"].as_bool().unwrap_or(false) { "True".to_string() } else { "False".to_string() },
                    r["scc_size"].to_string(),
                    r["wcc_id"].to_string(),
                ])
                .map_err(|e| AppError::internal(e.to_string()))?;
            }
            let bytes = wtr.into_inner().map_err(|e| AppError::internal(e.to_string()))?;
            Ok(json!({
                "filename": format!("{}-nodes.csv", clean_name),
                "mime": "text/csv",
                "content": String::from_utf8_lossy(&bytes),
            }))
        }
        "csv_edges" => {
            let mut wtr = csv::Writer::from_writer(Vec::new());
            wtr.write_record(["source", "target", "source_file", "target_file"])
                .map_err(|e| AppError::internal(e.to_string()))?;
            let titles: Vec<String> = note_keys
                .iter()
                .map(|k| {
                    facts
                        .get(k)
                        .map(|f| f.t.clone())
                        .filter(|s| !s.is_empty())
                        .or_else(|| built.nodes[k].title_field.clone().filter(|s| !s.is_empty()))
                        .unwrap_or_else(|| built.nodes[k].label.clone())
                })
                .collect();
            for &(u, v) in &dir_edges {
                wtr.write_record([
                    &titles[u],
                    &titles[v],
                    &note_keys[u][5..],
                    &note_keys[v][5..],
                ])
                .map_err(|e| AppError::internal(e.to_string()))?;
            }
            let bytes = wtr.into_inner().map_err(|e| AppError::internal(e.to_string()))?;
            Ok(json!({
                "filename": format!("{}-edges.csv", clean_name),
                "mime": "text/csv",
                "content": String::from_utf8_lossy(&bytes),
            }))
        }
        "bibtex" => {
            let bib_safe = |val: &str| -> String {
                val.replace('{', "(")
                    .replace('}', ")")
                    .split_whitespace()
                    .collect::<Vec<_>>()
                    .join(" ")
            };
            let mut blocks = Vec::new();
            let mut used_keys = HashSet::new();
            for (i, k) in note_keys.iter().enumerate() {
                let fact = facts.get(k);
                let fm = raw_fm.get(k);
                let title = fact
                    .map(|f| f.t.clone())
                    .filter(|s| !s.is_empty())
                    .or_else(|| built.nodes[k].title_field.clone().filter(|s| !s.is_empty()))
                    .unwrap_or_else(|| built.nodes[k].label.clone());
                let etype: String = fm
                    .and_then(|m| m.get("entry_type"))
                    .map(|s| s.to_lowercase().chars().filter(char::is_ascii_alphabetic).collect())
                    .filter(|s: &String| !s.is_empty())
                    .unwrap_or_else(|| "misc".to_string());
                let raw_ck: String = fm
                    .and_then(|m| m.get("citekey"))
                    .map(|s| s.chars().filter(|c| c.is_ascii_alphanumeric() || *c == '_' || *c == '-').collect())
                    .filter(|s: &String| !s.is_empty())
                    .unwrap_or_else(|| {
                        let slug_t: String = title
                            .chars()
                            .map(|c| if c.is_ascii_alphanumeric() { c } else { '_' })
                            .collect::<String>()
                            .trim_matches('_')
                            .chars()
                            .take(32)
                            .collect();
                        if slug_t.is_empty() {
                            format!("node_{}", i + 1)
                        } else {
                            slug_t
                        }
                    });
                let mut ck = raw_ck.clone();
                let mut n_idx = 2usize;
                while used_keys.contains(&ck.to_lowercase()) {
                    ck = format!("{}_{}", raw_ck, n_idx);
                    n_idx += 1;
                }
                used_keys.insert(ck.to_lowercase());
                let mut lines = vec![
                    format!("@{}{{{},", etype, ck),
                    format!("  title = {{{}}},", bib_safe(&title)),
                ];
                if let Some(m) = fm {
                    for fk in [
                        "author", "authors", "year", "journal", "venue", "booktitle", "doi", "url",
                        "publisher", "keywords",
                    ] {
                        if let Some(val) = m.get(fk).filter(|v| !v.is_empty()) {
                            let out_k = match fk {
                                "authors" => "author",
                                "venue" => "journal",
                                _ => fk,
                            };
                            lines.push(format!("  {} = {{{}}},", out_k, bib_safe(val)));
                        }
                    }
                }
                if let Some(f) = fact.filter(|f| !f.x.is_empty()) {
                    let snippet: String = f.x.chars().take(300).collect();
                    lines.push(format!("  note = {{{}}},", bib_safe(&snippet)));
                }
                if let Some(last) = lines.last_mut() {
                    if last.ends_with(',') {
                        last.pop();
                    }
                }
                lines.push("}".to_string());
                blocks.push(lines.join("\n"));
            }
            Ok(json!({
                "filename": format!("{}.bib", clean_name),
                "mime": "application/x-bibtex",
                "content": blocks.join("\n\n") + "\n",
            }))
        }
        "latex" => {
            let s = &diag["summary"];
            let rows: Vec<Vec<String>> = diag["nodes"]
                .as_array()
                .unwrap()
                .iter()
                .take(25)
                .map(|r| {
                    vec![
                        r["title"].as_str().unwrap_or("").to_string(),
                        r["in_deg"].to_string(),
                        r["out_deg"].to_string(),
                        format!("{:.5}", r["pagerank"].as_f64().unwrap_or(0.0)),
                        r["betweenness"]
                            .as_f64()
                            .map_or_else(|| "—".to_string(), |v| format!("{:.5}", v)),
                        format!("{:.4}", r["clustering"].as_f64().unwrap_or(0.0)),
                        if r["is_articulation"].as_bool().unwrap_or(false) {
                            "yes".to_string()
                        } else {
                            "no".to_string()
                        },
                    ]
                })
                .collect();
            let tree_sha = diag["fingerprint"]["tree_sha256"].as_str().unwrap_or("");
            let note = format!(
                "|V| = {}, |E_dir| = {}, |E_undir| = {}, reciprocity = {:.1}%, WCCs = {}, SCCs = {} ({} cyclic), triangles = {}, transitivity = {:.4}. Tree SHA-256: {}.",
                s["notes"],
                s["directed_edges"],
                s["undirected_edges"],
                100.0 * s["reciprocity"].as_f64().unwrap_or(0.0),
                s["wcc_count"],
                s["scc_count"],
                s["cycle_scc_count"],
                s["triangles"],
                s["transitivity"].as_f64().unwrap_or(0.0),
                &tree_sha[..tree_sha.len().min(16)]
            );
            let tex = format_latex_table(
                &format!(
                    "Exact node centrality and cut diagnostics for {} (top {} by PageRank).",
                    name,
                    rows.len()
                ),
                &format!("tab:diag-{}", clean_name.to_lowercase().replace(' ', "-")),
                &["Node", "k_in", "k_out", "PageRank", "Betweenness", "Clustering", "Cut"],
                "lrrrrrc",
                &rows,
                &note,
            )?;
            Ok(json!({
                "filename": format!("{}-diagnostics.tex", clean_name),
                "mime": "application/x-tex",
                "content": tex,
            }))
        }
        _ => Err(AppError::input(format!("Unknown export format: {}", fmt))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_bibtex_graphml_and_xxe_rejection() {
        let bib = r#"@article{bonato2014, title={Burning a graph}, author={Bonato, A. and Janssen, J.}, year={2014}, journal={WAW}}"#;
        let parsed = parse_bibtex(bib, true, true, true).unwrap();
        assert_eq!(parsed["entries"].as_u64(), Some(1));
        assert!(parsed["notes"].as_array().unwrap().len() >= 3);

        let bad_xml = r#"<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><graphml><graph/></graphml>"#;
        assert!(parse_graphml(bad_xml).is_err());
    }
}
