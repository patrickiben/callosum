use std::collections::{BTreeMap, HashMap, HashSet};
use std::sync::OnceLock;

use regex::Regex;
use serde_json::{json, Value};

use crate::require;
use crate::util::{casefold, AppError, AppResult};
use super::*;

pub fn parse_graphml(text: &str) -> AppResult<Value> {
    require!(!text.trim().is_empty(), "GraphML input is empty.");
    static UNSAFE_XML: OnceLock<Regex> = OnceLock::new();
    let unsafe_re = UNSAFE_XML.get_or_init(|| Regex::new(r"(?i)<!\s*(?:DOCTYPE|ENTITY)\b").unwrap());
    require!(
        !unsafe_re.is_match(text),
        "XML DOCTYPE/ENTITY declarations are not allowed."
    );
    let doc = roxmltree::Document::parse(text)
        .map_err(|e| AppError::input(format!("Invalid GraphML XML: {}", e)))?;

    let mut keys: HashMap<String, String> = HashMap::new();
    for el in doc.descendants().filter(|n| n.is_element() && n.tag_name().name() == "key") {
        if let Some(kid) = el.attribute("id") {
            let aname = el.attribute("attr.name").unwrap_or(kid);
            keys.insert(kid.to_string(), aname.to_string());
        }
    }

    let graph_el = doc
        .descendants()
        .find(|n| n.is_element() && n.tag_name().name() == "graph")
        .ok_or_else(|| AppError::input("No <graph> element found in GraphML file."))?;

    let mut used = HashSet::new();
    let mut node_order: Vec<String> = Vec::new();
    let mut id_to_title: HashMap<String, String> = HashMap::new();
    let mut node_attrs: HashMap<String, BTreeMap<String, String>> = HashMap::new();
    let mut node_links: HashMap<String, Vec<String>> = HashMap::new();

    for el in graph_el.children().filter(|n| n.is_element() && n.tag_name().name() == "node") {
        let nid = el
            .attribute("id")
            .filter(|s| !s.is_empty())
            .ok_or_else(|| AppError::input("A GraphML <node> is missing its id attribute."))?;
        let mut attrs = BTreeMap::new();
        for child in el.children().filter(|c| c.is_element() && c.tag_name().name() == "data") {
            let k = child.attribute("key").unwrap_or("attr");
            let kname = keys.get(k).cloned().unwrap_or_else(|| k.to_string());
            attrs.insert(kname, child.text().unwrap_or("").trim().to_string());
        }
        let raw_label = attrs
            .get("label")
            .or_else(|| attrs.get("title"))
            .or_else(|| attrs.get("name"))
            .filter(|s| !s.is_empty())
            .map(String::as_str)
            .unwrap_or(nid);
        let title = unique_title(raw_label, &mut used);
        node_order.push(nid.to_string());
        id_to_title.insert(nid.to_string(), title);
        node_attrs.insert(nid.to_string(), attrs);
        node_links.insert(nid.to_string(), Vec::new());
    }
    require!(
        !id_to_title.is_empty(),
        "GraphML file contains no <node> elements."
    );

    let default_directed = !graph_el
        .attribute("edgedefault")
        .unwrap_or("directed")
        .trim()
        .eq_ignore_ascii_case("undirected");
    let mut edge_count = 0usize;
    for el in graph_el.children().filter(|n| n.is_element() && n.tag_name().name() == "edge") {
        let src = el.attribute("source").unwrap_or("");
        let dst = el.attribute("target").unwrap_or("");
        require!(
            id_to_title.contains_key(src) && id_to_title.contains_key(dst),
            "GraphML edge references unknown node ({} -> {}).",
            src,
            dst
        );
        if src == dst {
            continue;
        }
        let is_dir = el
            .attribute("directed")
            .map(|d| !d.trim().eq_ignore_ascii_case("false"))
            .unwrap_or(default_directed);
        node_links
            .get_mut(src)
            .unwrap()
            .push(id_to_title[dst].clone());
        edge_count += 1;
        if !is_dir {
            node_links
                .get_mut(dst)
                .unwrap()
                .push(id_to_title[src].clone());
            edge_count += 1;
        }
    }

    let mut notes = Vec::with_capacity(node_order.len());
    for nid in node_order {
        let mut attrs = node_attrs.remove(&nid).unwrap();
        let desc = attrs
            .remove("description")
            .or_else(|| attrs.remove("note"))
            .or_else(|| attrs.remove("text"))
            .unwrap_or_default();
        let mut fm = vec![("graphml_id".to_string(), YamlVal::Str(nid.clone()))];
        for (k, v) in attrs {
            if !matches!(k.to_lowercase().as_str(), "label" | "title" | "name") && !v.is_empty() {
                fm.push((k, YamlVal::Str(v)));
            }
        }
        let body = if desc.is_empty() { Vec::new() } else { vec![desc] };
        notes.push(json!({
            "title": id_to_title[&nid],
            "body": build_md(&fm, &body, &node_links[&nid]),
        }));
    }
    Ok(json!({"notes": notes, "nodes": notes.len(), "edges": edge_count}))
}

pub fn parse_jsonld(text: &str) -> AppResult<Value> {
    require!(!text.trim().is_empty(), "JSON-LD input is empty.");
    let doc: Value = serde_json::from_str(text)
        .map_err(|e| AppError::input(format!("Invalid JSON-LD: {}", e)))?;
    let raw_items: Vec<&Value> = if let Some(arr) = doc.get("@graph").and_then(Value::as_array) {
        arr.iter().filter(|x| x.is_object()).collect()
    } else if let Some(arr) = doc.as_array() {
        arr.iter().filter(|x| x.is_object()).collect()
    } else if doc.is_object() {
        vec![&doc]
    } else {
        return Err(AppError::input(
            "JSON-LD must be an object, array, or contain a @graph array.",
        ));
    };
    require!(
        !raw_items.is_empty(),
        "No node objects found in JSON-LD input."
    );

    let mut used = HashSet::new();
    let mut id_to_title: HashMap<String, String> = HashMap::new();
    let mut records_list = Vec::with_capacity(raw_items.len());
    for (pos, obj) in raw_items.into_iter().enumerate() {
        let oid = obj
            .get("@id")
            .or_else(|| obj.get("id"))
            .and_then(Value::as_str)
            .map(ToOwned::to_owned)
            .unwrap_or_else(|| format!("node_{}", pos + 1));
        let fallback_name = oid
            .rsplit('/')
            .next()
            .unwrap_or(&oid)
            .rsplit('#')
            .next()
            .unwrap_or(&oid);
        let raw_val = obj
            .get("name")
            .or_else(|| obj.get("title"))
            .or_else(|| obj.get("rdfs:label"))
            .or_else(|| obj.get("label"));
        let raw_name = match raw_val {
            Some(Value::String(s)) => s.as_str(),
            Some(Value::Object(m)) => m.get("@value").and_then(Value::as_str).unwrap_or(fallback_name),
            Some(Value::Array(a)) => a.first().and_then(Value::as_str).unwrap_or(fallback_name),
            _ => fallback_name,
        };
        let title = unique_title(raw_name, &mut used);
        id_to_title.insert(oid.clone(), title.clone());
        records_list.push((oid, title, obj));
    }

    let mut notes = Vec::with_capacity(records_list.len());
    let mut edge_count = 0usize;
    for (oid, title, obj) in records_list {
        let mut fm = vec![("jsonld_id".to_string(), YamlVal::Str(oid.clone()))];
        if let Some(tv) = obj.get("@type") {
            let tstr = match tv {
                Value::Array(a) => a
                    .iter()
                    .filter_map(Value::as_str)
                    .collect::<Vec<_>>()
                    .join(", "),
                Value::String(s) => s.clone(),
                _ => tv.to_string(),
            };
            fm.push(("type".to_string(), YamlVal::Str(tstr)));
        }
        let mut body = Vec::new();
        let mut links = Vec::new();
        let mut collect_ref = |val: &Value| -> bool {
            let r_opt = if let Some(m) = val.as_object() {
                m.get("@id").and_then(Value::as_str)
            } else {
                val.as_str()
            };
            if let Some(r) = r_opt {
                if let Some(tgt) = id_to_title.get(r) {
                    if tgt != &title {
                        links.push(tgt.clone());
                        edge_count += 1;
                        return true;
                    }
                }
            }
            false
        };

        for (k, v) in obj.as_object().unwrap() {
            if matches!(
                k.as_str(),
                "@context" | "@id" | "id" | "@type" | "name" | "title" | "rdfs:label" | "label"
            ) {
                continue;
            }
            if matches!(k.as_str(), "description" | "abstract" | "note" | "text") {
                if let Some(s) = v.as_str() {
                    body.push(s.to_string());
                    continue;
                }
            }
            if let Some(arr) = v.as_array() {
                let mut scalars = Vec::new();
                for elem in arr {
                    if !collect_ref(elem) {
                        match elem {
                            Value::String(s) => scalars.push(s.clone()),
                            Value::Number(n) => scalars.push(n.to_string()),
                            Value::Bool(b) => scalars.push(b.to_string()),
                            _ => {}
                        }
                    }
                }
                if !scalars.is_empty() {
                    fm.push((k.clone(), YamlVal::List(scalars)));
                }
            } else if !collect_ref(v) {
                match v {
                    Value::String(s) => fm.push((k.clone(), YamlVal::Str(s.clone()))),
                    Value::Number(n) => fm.push((k.clone(), YamlVal::Str(n.to_string()))),
                    Value::Bool(b) => fm.push((k.clone(), YamlVal::Str(b.to_string()))),
                    _ => {}
                }
            }
        }
        notes.push(json!({"title": title, "body": build_md(&fm, &body, &links)}));
    }
    Ok(json!({"notes": notes, "nodes": notes.len(), "edges": edge_count}))
}

pub fn parse_edgelist_csv(text: &str) -> AppResult<Value> {
    require!(!text.trim().is_empty(), "CSV/TSV input is empty.");
    let cleaned = text.trim_start_matches('\u{feff}').trim();
    let first_line = cleaned.lines().next().unwrap_or("");
    let delim = if first_line.contains('\t') { b'\t' } else { b',' };
    let mut rdr = csv::ReaderBuilder::new()
        .delimiter(delim)
        .has_headers(false)
        .flexible(true)
        .from_reader(cleaned.as_bytes());
    let mut rows: Vec<Vec<String>> = Vec::new();
    for rec in rdr.records() {
        let r = rec.map_err(|e| AppError::input(format!("Invalid CSV/TSV: {}", e)))?;
        rows.push(r.iter().map(ToOwned::to_owned).collect());
    }
    require!(
        rows.len() >= 2,
        "CSV/TSV requires a header row and at least one data row."
    );
    let header: Vec<String> = rows[0].iter().map(|c| c.trim().to_lowercase()).collect();
    let col_idx = |cands: &[&str]| -> Option<usize> {
        cands.iter().find_map(|c| header.iter().position(|h| h == c))
    };
    let src_i = col_idx(&["source", "from", "u", "citing", "head"]);
    let dst_i = col_idx(&["target", "to", "v", "cited", "tail"]);
    let title_i = col_idx(&["title", "node", "name", "label", "topic"]);
    let links_i = col_idx(&["links", "neighbors", "targets", "cites"]);
    let body_i = col_idx(&["body", "note", "abstract", "description", "text"]);

    let mut used = HashSet::new();
    let mut canon_to_title: HashMap<String, String> = HashMap::new();
    let mut order: Vec<String> = Vec::new();
    let mut node_map: HashMap<String, (Vec<String>, Vec<String>)> = HashMap::new();

    pub(super) fn ensure_node(
        raw: &str,
        used: &mut HashSet<String>,
        canon_to_title: &mut HashMap<String, String>,
        order: &mut Vec<String>,
        node_map: &mut HashMap<String, (Vec<String>, Vec<String>)>,
    ) -> String {
        let clean = clean_title(raw, "Untitled");
        let ck = casefold(&clean);
        if let Some(t) = canon_to_title.get(&ck) {
            return t.clone();
        }
        let t = unique_title(&clean, used);
        canon_to_title.insert(ck, t.clone());
        order.push(t.clone());
        node_map.insert(t.clone(), (Vec::new(), Vec::new()));
        t
    }

    let mut edge_count = 0usize;
    if let (Some(si), Some(di)) = (src_i, dst_i) {
        for r in &rows[1..] {
            if si.max(di) >= r.len() {
                continue;
            }
            let s_raw = r[si].trim();
            let d_raw = r[di].trim();
            if s_raw.is_empty() || d_raw.is_empty() {
                continue;
            }
            let u = ensure_node(s_raw, &mut used, &mut canon_to_title, &mut order, &mut node_map);
            let v = ensure_node(d_raw, &mut used, &mut canon_to_title, &mut order, &mut node_map);
            if u != v {
                node_map.get_mut(&u).unwrap().1.push(v);
                edge_count += 1;
            }
            if let Some(bi) = body_i.filter(|&bi| bi < r.len()) {
                let b = r[bi].trim();
                if !b.is_empty() {
                    node_map.get_mut(&u).unwrap().0.push(b.to_string());
                }
            }
        }
    } else if let Some(ti) = title_i {
        for r in &rows[1..] {
            if ti >= r.len() || r[ti].trim().is_empty() {
                continue;
            }
            let u = ensure_node(
                r[ti].trim(),
                &mut used,
                &mut canon_to_title,
                &mut order,
                &mut node_map,
            );
            if let Some(bi) = body_i.filter(|&bi| bi < r.len()) {
                let b = r[bi].trim();
                if !b.is_empty() {
                    node_map.get_mut(&u).unwrap().0.push(b.to_string());
                }
            }
            if let Some(li) = links_i.filter(|&li| li < r.len()) {
                for target in r[li].split([';', '|', ',']) {
                    let tr = target.trim();
                    if !tr.is_empty() {
                        let v = ensure_node(
                            tr,
                            &mut used,
                            &mut canon_to_title,
                            &mut order,
                            &mut node_map,
                        );
                        if u != v {
                            node_map.get_mut(&u).unwrap().1.push(v);
                            edge_count += 1;
                        }
                    }
                }
            }
        }
    } else {
        return Err(AppError::input(
            "CSV/TSV header must contain either (source, target) or (title[, links, body]).",
        ));
    }

    require!(
        !node_map.is_empty(),
        "No valid nodes or edges found in CSV/TSV."
    );
    let notes: Vec<Value> = order
        .into_iter()
        .map(|t| {
            let (bodies, links) = &node_map[&t];
            let mut dedup_b = Vec::new();
            let mut seen_b = HashSet::new();
            for b in bodies {
                if seen_b.insert(b.clone()) && dedup_b.len() < 5 {
                    dedup_b.push(b.clone());
                }
            }
            json!({"title": t, "body": build_md(&[], &dedup_b, links)})
        })
        .collect();
    Ok(json!({"notes": notes, "nodes": notes.len(), "edges": edge_count}))
}

