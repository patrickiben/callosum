use std::collections::{BTreeMap, HashMap, HashSet};
use std::sync::OnceLock;

use regex::Regex;
use serde_json::{json, Value};

use crate::require;
use crate::util::{
    casefold, clean_str,
    sha256_str, today_iso, AppError, AppResult,
};

pub const FIELDS: &[(&str, &str)] = &[
    ("project", "Study name"),
    ("lead", "Initial question"),
    ("origin", "Source and competing explanation"),
    ("search", "Prior art and search strategy"),
    ("control", "Known work, search control and remaining gap"),
    ("conflict", "Overlap with other work and submission restrictions"),
    ("route", "Article type, submission route, timing and fallback"),
    ("release", "Dissemination plan"),
    ("shape", "How readers and venue requirements change this study"),
    ("question", "Final research question"),
    ("estimand", "Estimand or precise proposition"),
    ("stakes", "Who needs the answer and why"),
    ("outcomes", "Consequences of positive, negative and uncertain answers"),
    ("done", "Done means"),
    ("dead", "Dead means"),
    ("feasible", "Feasibility, access and cost"),
    ("obligations", "Method, evidence and reporting commitments"),
    ("risk", "Biggest risk and cheapest decisive test"),
    ("choice", "Author decision"),
    ("decision", "Reason and timing relative to measurement"),
    ("author", "Decision made by"),
];

pub const VFIELDS: &[(&str, &str)] = &[
    ("name", "Outlet or channel"),
    ("role", "Choice"),
    ("audience", "Readership and scope"),
    ("rule", "Relevant policy and article requirements"),
    ("source", "Official page"),
    ("date", "Date checked"),
    ("implication", "Design consequence"),
    ("snapshot", "Saved policy file digest"),
];

pub const ROUTE_DETAILS: &[(&str, &str)] = &[
    ("medium", "Format"),
    ("access", "Access, timing, cost and rights"),
    ("fit", "Reason for this option"),
    ("barrier", "Constraint or incompatibility"),
];

pub const REQUIRED: &[&str] = &[
    "project",
    "lead",
    "search",
    "control",
    "route",
    "release",
    "shape",
    "question",
    "estimand",
    "stakes",
    "outcomes",
    "done",
    "dead",
    "obligations",
    "choice",
    "decision",
    "author",
];

fn field_label(key: &str) -> &'static str {
    FIELDS
        .iter()
        .chain(VFIELDS.iter())
        .chain(ROUTE_DETAILS.iter())
        .find(|(k, _)| *k == key)
        .map(|(_, l)| *l)
        .unwrap_or("")
}

fn all_outlet_fields() -> Vec<(&'static str, &'static str)> {
    let mut v = VFIELDS.to_vec();
    v.extend_from_slice(ROUTE_DETAILS);
    v
}

pub fn present(val: &str) -> bool {
    let f = casefold(val.trim());
    !matches!(
        f.as_str(),
        "" | "open" | "tbd" | "unknown" | "n/a" | "?" | "pending" | "-" | "none"
    )
}

/// Exact Lean 4 `Callosum.release_iff` gap predicate (`records.py::gaps`).
pub fn gaps(q: &Value) -> Vec<String> {
    let mut notes: Vec<String> = REQUIRED
        .iter()
        .filter(|&&k| !present(q.get(k).and_then(Value::as_str).unwrap_or("")))
        .map(|&k| field_label(k).to_string())
        .collect();

    let empty_vec = Vec::new();
    let venues = q
        .get("venues")
        .and_then(Value::as_array)
        .unwrap_or(&empty_vec);
    let chosen: Vec<&Value> = venues
        .iter()
        .filter(|j| j.get("role").and_then(Value::as_str) == Some("target"))
        .collect();

    if chosen.len() != 1 {
        notes.push("One primary manuscript outlet".to_string());
    } else {
        for &(k, label) in VFIELDS {
            if k != "snapshot" && k != "role" {
                if !present(chosen[0].get(k).and_then(Value::as_str).unwrap_or("")) {
                    notes.push(format!("Target · {}", label));
                }
            }
        }
        if !chosen[0]
            .get("barrier")
            .and_then(Value::as_str)
            .unwrap_or("")
            .trim()
            .is_empty()
        {
            notes.push("Resolve the primary outlet constraint".to_string());
        }
    }

    for (idx, v) in venues.iter().enumerate() {
        let i = idx + 1;
        if v.get("role").and_then(Value::as_str) == Some("share") {
            if !v
                .get("barrier")
                .and_then(Value::as_str)
                .unwrap_or("")
                .trim()
                .is_empty()
            {
                notes.push(format!("Resolve channel {} constraint", i));
            }
            for k in ["name", "audience", "implication"] {
                if !present(v.get(k).and_then(Value::as_str).unwrap_or("")) {
                    notes.push(format!("Channel {} · {}", i, field_label(k)));
                }
            }
        }
    }

    let choice_ok = q.get("choice").and_then(Value::as_str) == Some("start");
    let decided_ok = !q
        .get("decided")
        .and_then(Value::as_str)
        .unwrap_or("")
        .is_empty();
    if !choice_ok || !decided_ok {
        notes.push("Decision to start".to_string());
    }
    notes
}

pub fn make_plan(q: &Value) -> Value {
    let gs = |k: &str| q.get(k).and_then(Value::as_str).unwrap_or("").to_string();
    let missing = gaps(q);
    let mut choice = gs("choice");
    let mut decision = gs("decision");
    if choice == "start" && !missing.is_empty() {
        choice.clear();
        decision.push_str(&format!("\nStart held for review · {}", missing.join(" · ")));
    }
    decision.push_str(&format!("\n{} · {}", gs("author"), gs("decided")));

    let outlet_fields = all_outlet_fields();
    let empty_vec = Vec::new();
    let venues = q
        .get("venues")
        .and_then(Value::as_array)
        .unwrap_or(&empty_vec);
    let journals = venues
        .iter()
        .map(|v| {
            outlet_fields
                .iter()
                .filter_map(|&(k, label)| {
                    let val = v.get(k).and_then(Value::as_str).unwrap_or("");
                    (!val.is_empty()).then(|| format!("{} · {}", label, val))
                })
                .collect::<Vec<_>>()
                .join("\n")
        })
        .collect::<Vec<_>>()
        .join("\n\n");

    json!({
        "schema": "study-plan/2",
        "plan": {
            "project": gs("project"),
            "lead": format!("{}\n{}", gs("lead"), gs("origin")),
            "search": format!("{}\n{}", gs("search"), gs("control")),
            "route": format!("{}\n{}", gs("route"), gs("conflict")),
            "release": gs("release"),
            "shape": gs("shape"),
            "question": gs("question"),
            "estimand": gs("estimand"),
            "stakes": gs("stakes"),
            "outcomes": gs("outcomes"),
            "done": gs("done"),
            "dead": gs("dead"),
            "obligations": format!("{}\n{}\n{}", gs("obligations"), gs("feasible"), gs("risk")),
            "choice": choice,
            "decision": decision,
            "journals": journals,
        },
        "recheck": {},
    })
}

pub fn documents(q: &Value) -> AppResult<BTreeMap<String, String>> {
    let gs = |k: &str| q.get(k).and_then(Value::as_str).unwrap_or("");
    let group = |title: &str, keys: &[&str]| -> Vec<String> {
        let mut out = vec![format!("## {}", title)];
        for &k in keys {
            let v = gs(k).trim();
            out.push(format!(
                "### {}\n\n{}",
                field_label(k),
                if v.is_empty() { "Open" } else { v }
            ));
        }
        out
    };

    let ref_src = gs("source");
    let stamp = format!(
        "Callosum · {} · revision {} · saved {}",
        gs("id"),
        q.get("version").and_then(Value::as_u64).unwrap_or(1),
        gs("updated")
    );
    let mut report = vec![
        format!(
            "# Question record · {}",
            if gs("project").is_empty() {
                "Untitled"
            } else {
                gs("project")
            }
        ),
        stamp.clone(),
        "Private working record. The author decides which claims the evidence supports.".to_string(),
        format!(
            "Opened {}. Decision recorded {}.",
            gs("created"),
            if gs("decided").is_empty() {
                "pending"
            } else {
                gs("decided")
            }
        ),
        if !ref_src.is_empty() {
            format!(
                "Source · saved pair {} (private). Its discovery score does not establish novelty or usefulness.",
                ref_src
            )
        } else {
            "Source · direct entry".to_string()
        },
    ];
    report.extend(group(
        "RQ0–RQ2 · Lead and evidence",
        &["lead", "origin", "search", "control"],
    ));
    report.push("## RQ7 · Potential journals".to_string());

    if let Some(counts) = q.get("counts").and_then(Value::as_array) {
        for c in counts {
            report.push(format!(
                "Literature import · {} · {} entries · {} repeats · {} missing or unusable outlets · SHA-256 {}",
                c["date"].as_str().unwrap_or(""),
                c["rows"],
                c["duplicates"],
                c["skipped"],
                c["sha256"].as_str().unwrap_or("")
            ));
            if let Some(jarr) = c["journals"].as_array() {
                let jlines: Vec<String> = jarr
                    .iter()
                    .map(|r| format!("- {} ({})", r["name"].as_str().unwrap_or(""), r["count"]))
                    .collect();
                report.push(jlines.join("\n"));
            }
        }
    }

    let outlet_fields = all_outlet_fields();
    let vfield_keys: HashSet<&str> = VFIELDS.iter().map(|(k, _)| *k).collect();
    let empty_vec = Vec::new();
    let venues = q
        .get("venues")
        .and_then(Value::as_array)
        .unwrap_or(&empty_vec);
    if venues.is_empty() {
        report.push("Manuscript outlet open.".to_string());
    }
    for v in venues {
        let vname = v.get("name").and_then(Value::as_str).unwrap_or("");
        let vrole = v.get("role").and_then(Value::as_str).unwrap_or("");
        report.push(format!(
            "### {} · {}",
            if vname.is_empty() { "Unnamed" } else { vname },
            vrole
        ));
        for &(k, label) in &outlet_fields {
            if k == "name" || k == "role" {
                continue;
            }
            let val = v.get(k).and_then(Value::as_str).unwrap_or("");
            if vfield_keys.contains(k) || !val.is_empty() {
                report.push(format!(
                    "{} — {}",
                    label,
                    if val.is_empty() { "Open" } else { val }
                ));
            }
        }
    }

    report.extend(group(
        "Submission and dissemination",
        &["route", "release", "shape"],
    ));
    report.extend(group(
        "RQ3–RQ5 · Fit, stakes and feasibility",
        &["conflict", "stakes", "outcomes", "feasible", "risk"],
    ));
    report.extend(group(
        "RQ6 · Author decision and precise target",
        &[
            "question",
            "estimand",
            "done",
            "dead",
            "obligations",
            "choice",
            "author",
            "decision",
        ],
    ));

    let missing = gaps(q);
    report.push("## Handoff status".to_string());
    if !missing.is_empty() {
        let bullets: Vec<String> = missing.iter().map(|k| format!("- {}", k)).collect();
        report.push(format!("Open items\n\n{}", bullets.join("\n")));
    } else {
        report.push(
            "Author selected start. Scientific adequacy and evidence still require review."
                .to_string(),
        );
    }

    let plan = make_plan(q);
    let mut docs = BTreeMap::new();
    docs.insert("QUESTION_RECORD.md".to_string(), report.join("\n\n") + "\n");
    docs.insert(
        "Study-plan.json".to_string(),
        serde_json::to_string_pretty(&plan)? + "\n",
    );

    if missing.is_empty() {
        let mut methods = vec![
            format!("# Process ledger · {}", gs("project")),
            stamp,
            "Research plan. Preserve the original question record and date any departure."
                .to_string(),
            "## RP9 · Study location and provenance\n\nOpen".to_string(),
        ];
        methods.extend(group(
            "RP0 · Stage 1 commitments",
            &["question", "estimand", "stakes", "outcomes", "done", "dead"],
        ));
        methods.push("### Deciding methodological question\n\nOpen".to_string());
        methods.push(format!(
            "### Outlet and dissemination evidence\n\n{}",
            plan["plan"]["journals"].as_str().unwrap_or("")
        ));
        methods.extend(group(
            "RP2 · Design obligations",
            &["route", "release", "shape", "obligations", "feasible"],
        ));
        methods.push(
            "### How will the method identify the target?\n\nSpecify design or proof, estimator, assumptions, comparison, time, precision and sensitivity checks. Price an alternative.".to_string()
        );
        methods.push(
            "| Target or constraint | Method | Check | Article location or public output |\n|---|---|---|---|\n| | | | |".to_string()
        );
        methods.extend(group("RP1 · Risk to test first", &["risk"]));
        methods.push(
            "### Before a run\n\nRecord a dated go, stop and rethink rule. Keep estimated, actual and verification costs separate.".to_string()
        );
        methods.push(
            "## Communicating the result\n\nState the target and reader stakes in the abstract and opening. At the close, answer on the same terms with uncertainty and limits. Test the hardest step with a fresh reader before sharing.".to_string()
        );
        docs.insert("PROCESS_LEDGER.md".to_string(), methods.join("\n\n") + "\n");
    }

    Ok(docs)
}

pub fn literature_counts(data: &str) -> AppResult<Value> {
    let cleaned = clean_str(data, 6_000_000)?
        .trim_start_matches('\u{feff}')
        .trim()
        .to_string();
    static TY_RE: OnceLock<Regex> = OnceLock::new();
    static ER_RE: OnceLock<Regex> = OnceLock::new();
    static FIELD_RE: OnceLock<Regex> = OnceLock::new();
    static DOI_PFX: OnceLock<Regex> = OnceLock::new();
    let ty_re = TY_RE.get_or_init(|| Regex::new(r"(?m)^TY\s+- ").unwrap());
    let er_re = ER_RE.get_or_init(|| Regex::new(r"(?m)^ER\s+-.*$").unwrap());
    let field_re = FIELD_RE.get_or_init(|| Regex::new(r"(?m)^([A-Z0-9]{2})\s+- (.+)$").unwrap());
    let doi_pfx = DOI_PFX.get_or_init(|| Regex::new(r"(?i)^(https?://(dx\.)?doi\.org/|doi: *)").unwrap());

    let mut rows: Vec<(String, String, String)> = Vec::new();
    if ty_re.is_match(&cleaned) {
        for block in er_re.split(&cleaned) {
            let mut fields: HashMap<String, String> = HashMap::new();
            for cap in field_re.captures_iter(block) {
                fields.insert(
                    cap.get(1).unwrap().as_str().to_string(),
                    cap.get(2).unwrap().as_str().trim().to_string(),
                );
            }
            if fields.is_empty() {
                continue;
            }
            let pick = |names: &[&str]| -> String {
                names
                    .iter()
                    .find_map(|k| fields.get(*k).filter(|v| !v.is_empty()))
                    .cloned()
                    .unwrap_or_default()
            };
            rows.push((
                pick(&["JO", "JF", "T2", "JA"]),
                pick(&["DO"]),
                pick(&["TI", "T1"]),
            ));
        }
    } else {
        let first_line = cleaned.lines().next().unwrap_or("");
        let delim = if first_line.contains('\t') { b'\t' } else { b',' };
        let mut rdr = csv::ReaderBuilder::new()
            .delimiter(delim)
            .flexible(true)
            .from_reader(cleaned.as_bytes());
        let headers: Vec<String> = rdr
            .headers()
            .map_err(|e| AppError::input(format!("Invalid CSV: {}", e)))?
            .iter()
            .map(|h| h.trim().to_lowercase())
            .collect();
        for rec in rdr.records().flatten() {
            let mut map = HashMap::new();
            for (i, val) in rec.iter().enumerate() {
                if let Some(h) = headers.get(i) {
                    map.insert(h.as_str(), val.trim());
                }
            }
            let pick = |names: &[&str]| -> String {
                names
                    .iter()
                    .find_map(|k| map.get(*k).copied().filter(|v| !v.is_empty()))
                    .unwrap_or("")
                    .to_string()
            };
            rows.push((
                pick(&[
                    "journal",
                    "journal title",
                    "publication title",
                    "source title",
                    "source",
                    "publication",
                    "journal name",
                    "venue",
                    "container-title",
                ]),
                pick(&["doi", "digital object identifier"]),
                pick(&["title", "article title"]),
            ));
        }
    }

    let mut seen: HashSet<(u8, String)> = HashSet::new();
    let mut stats: HashMap<String, (String, usize)> = HashMap::new();
    let mut skipped = 0usize;
    let mut duplicates = 0usize;
    let total_rows = rows.len();

    for (journal, doi, title) in rows {
        let j = journal.split_whitespace().collect::<Vec<_>>().join(" ");
        if j.is_empty() || j.chars().count() > 300 {
            skipped += 1;
            continue;
        }
        let d_clean = casefold(&doi_pfx.replace(&doi, ""));
        let t_clean = casefold(&title).split_whitespace().collect::<Vec<_>>().join(" ");
        let key = if !d_clean.is_empty() {
            Some((0u8, d_clean))
        } else if !t_clean.is_empty() {
            Some((1u8, t_clean))
        } else {
            None
        };
        if let Some(k) = key {
            if !seen.insert(k) {
                duplicates += 1;
                continue;
            }
        }
        let entry = stats
            .entry(casefold(&j))
            .or_insert_with(|| (j, 0usize));
        entry.1 += 1;
    }

    require!(
        !stats.is_empty(),
        "No journal names found. Use RIS or a CSV with a Journal, Source title or Publication title column."
    );
    let mut journals: Vec<(String, usize)> = stats.into_values().collect();
    journals.sort_by(|a, b| b.1.cmp(&a.1).then_with(|| a.0.cmp(&b.0)));

    Ok(json!({
        "rows": total_rows,
        "skipped": skipped,
        "duplicates": duplicates,
        "journals": journals.into_iter().map(|(name, count)| json!({"name": name, "count": count})).collect::<Vec<_>>(),
        "sha256": sha256_str(data),
        "date": today_iso(),
    }))
}


mod store;
pub use self::store::*;
