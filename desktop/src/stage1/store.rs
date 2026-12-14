use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::OnceLock;

use regex::Regex;
use serde_json::{json, Value};

use crate::require;
use crate::util::{
    atomic_write, clean_json_str, clean_str, now_iso, read_json_or, save_json_pretty, today_iso, uid_hex8, AppError, AppResult,
};
use super::*;

pub struct Stage1Store {
    root: PathBuf,
}

impl Stage1Store {
    pub fn new(workspace_root: &Path) -> AppResult<Self> {
        let root = workspace_root.join("questions");
        fs::create_dir_all(&root)?;
        Ok(Self { root })
    }

    pub(super) fn path_of(&self, ident: &str) -> AppResult<PathBuf> {
        require!(
            ident.len() == 16 && ident.chars().all(|c| matches!(c, '0'..='9' | 'a'..='f')),
            "Unknown question."
        );
        Ok(self.root.join(ident))
    }

    pub fn index(&self) -> AppResult<Vec<Value>> {
        let mut out = Vec::new();
        for entry in fs::read_dir(&self.root)?.flatten() {
            let cur = entry.path().join("current.json");
            if cur.is_file() {
                let q = read_json_or(&cur, Value::Null)?;
                if q.is_object() {
                    out.push(json!({
                        "id": q["id"],
                        "version": q["version"],
                        "project": q["project"],
                        "lead": q["lead"],
                        "question": q["question"],
                        "choice": q["choice"],
                        "updated": q["updated"],
                        "source": q["source"],
                    }));
                }
            }
        }
        out.sort_by(|a, b| {
            b["updated"]
                .as_str()
                .unwrap_or("")
                .cmp(a["updated"].as_str().unwrap_or(""))
        });
        Ok(out)
    }

    pub fn get(&self, ident: &str) -> AppResult<Value> {
        let q = read_json_or(&self.path_of(ident)?.join("current.json"), Value::Null)?;
        require!(!q.is_null(), "This question is missing.");
        Ok(q)
    }

    pub(super) fn write_record(&self, mut q: Value) -> AppResult<Value> {
        let ident = q["id"].as_str().unwrap_or("").to_string();
        let d = self.path_of(&ident)?;
        let next_ver = q["version"].as_u64().unwrap_or(0) + 1;
        q["updated"] = json!(now_iso());
        q["version"] = json!(next_ver);
        q["missing"] = json!(gaps(&q));
        save_json_pretty(&d.join("current.json"), &q)?;
        Ok(q)
    }

    pub fn create(&self, project: &str, lead: &str, source: &str) -> AppResult<Value> {
        let proj = clean_str(project, 200)?.trim().to_string();
        let ld = clean_str(lead, 32_000)?.trim().to_string();
        require!(
            !proj.is_empty() || !ld.is_empty(),
            "Name the project or write your starting question."
        );
        let mut obj = serde_json::Map::new();
        for &(k, _) in FIELDS {
            obj.insert(k.to_string(), json!(""));
        }
        obj.insert("id".to_string(), json!(uid_hex8()));
        obj.insert("created".to_string(), json!(now_iso()));
        obj.insert("project".to_string(), json!(proj));
        obj.insert("lead".to_string(), json!(ld));
        obj.insert("source".to_string(), json!(source));
        obj.insert("version".to_string(), json!(0));
        obj.insert("decided".to_string(), json!(""));
        obj.insert("venues".to_string(), json!([]));
        obj.insert("counts".to_string(), json!([]));
        self.write_record(Value::Object(obj))
    }

    pub(super) fn current_checked(&self, data: &Value) -> AppResult<Value> {
        let ident = data["id"].as_str().unwrap_or("");
        let q = self.get(ident)?;
        require!(
            q["version"].as_u64() == data["version"].as_u64(),
            "This draft changed in a different tab. Copy your unsaved text before reloading."
        );
        Ok(q)
    }

    pub fn update(&self, data: &Value) -> AppResult<Value> {
        static URL_RE: OnceLock<Regex> = OnceLock::new();
        static DATE_RE: OnceLock<Regex> = OnceLock::new();
        let url_re = URL_RE.get_or_init(|| {
            Regex::new(r"^https?://[^/\s:@]+(?::\d+)?(?:[/?#][^\s]*)?$").unwrap()
        });
        let date_re = DATE_RE.get_or_init(|| Regex::new(r"^\d{4}-\d{2}-\d{2}$").unwrap());

        let mut q = self.current_checked(data)?;
        let fields_in = data
            .get("fields")
            .and_then(Value::as_object)
            .ok_or_else(|| AppError::input("Missing question fields."))?;
        let mut changes: HashMap<String, String> = HashMap::new();
        for &(k, _) in FIELDS {
            let lim = if k == "project" { 200 } else { 32_000 };
            changes.insert(k.to_string(), clean_json_str(fields_in.get(k), lim)?);
        }
        require!(
            matches!(changes["choice"].as_str(), "" | "start" | "park" | "drop"),
            "Choose start, park or drop."
        );
        let raw_venues = data
            .get("venues")
            .and_then(Value::as_array)
            .ok_or_else(|| AppError::input("Limit the comparison to 60 journals."))?;
        require!(raw_venues.len() <= 60, "Limit the comparison to 60 journals.");

        let outlet_fields = all_outlet_fields();
        let today = today_iso();
        let mut venues = Vec::with_capacity(raw_venues.len());
        let mut target_cnt = 0usize;
        for row in raw_venues {
            let mut v = serde_json::Map::new();
            for &(k, _) in &outlet_fields {
                v.insert(k.to_string(), json!(clean_json_str(row.get(k), 32_000)?));
            }
            let role = v["role"].as_str().unwrap_or("");
            require!(
                matches!(role, "target" | "alternative" | "candidate" | "share"),
                "Unknown outlet role."
            );
            if role == "target" {
                target_cnt += 1;
                let med = v["medium"].as_str().unwrap_or("");
                require!(
                    matches!(
                        med,
                        "" | "Journal article"
                            | "Conference paper"
                            | "Preprint"
                            | "Report"
                            | "Other manuscript"
                    ),
                    "Choose a manuscript format for the primary outlet. Add other products as dissemination channels."
                );
            }
            let dt = v["date"].as_str().unwrap_or("");
            if !dt.is_empty() {
                require!(
                    date_re.is_match(dt) && dt <= today.as_str(),
                    "Policy checks must be dated today or earlier."
                );
            }
            let src = v["source"].as_str().unwrap_or("");
            if !src.is_empty() {
                require!(
                    url_re.is_match(src),
                    "Use a journal URL beginning with https:// or http://."
                );
            }
            venues.push(Value::Object(v));
        }
        require!(target_cnt <= 1, "Choose one target.");

        let venues_val = Value::Array(venues);
        let changed = FIELDS
            .iter()
            .any(|&(k, _)| q[k].as_str().unwrap_or("") != changes[k])
            || q["venues"] != venues_val;

        if changed {
            let ident = q["id"].as_str().unwrap_or("").to_string();
            let ver = q["version"].as_u64().unwrap_or(1);
            let major = !q["choice"].as_str().unwrap_or("").is_empty()
                || ["question", "estimand", "route", "stakes", "decision"]
                    .iter()
                    .any(|&k| changes[k] != q[k].as_str().unwrap_or(""));
            if major {
                save_json_pretty(
                    &self
                        .path_of(&ident)?
                        .join("versions")
                        .join(format!("{:06}.json", ver)),
                    &q,
                )?;
            }
            let scope_changed = q["venues"] != venues_val
                || FIELDS.iter().any(|&(k, _)| {
                    !matches!(k, "decision" | "choice" | "author")
                        && changes[k] != q[k].as_str().unwrap_or("")
                });
            if scope_changed && q["choice"].as_str() == Some("start") && changes["choice"] == "start"
            {
                changes.insert("choice".to_string(), String::new());
            }
            if changes["choice"] != q["choice"].as_str().unwrap_or("")
                || changes["decision"] != q["decision"].as_str().unwrap_or("")
                || changes["author"] != q["author"].as_str().unwrap_or("")
            {
                q["decided"] = json!(if changes["choice"].is_empty() {
                    String::new()
                } else {
                    now_iso()
                });
            }
            for (k, v) in changes {
                q[k] = json!(v);
            }
            q["venues"] = venues_val;
            return self.write_record(q);
        }
        Ok(q)
    }

    pub fn import_counts(&self, data: &Value) -> AppResult<Value> {
        let mut q = self.current_checked(data)?;
        let raw_text = data
            .get("data")
            .and_then(Value::as_str)
            .unwrap_or("");
        let c = literature_counts(raw_text)?;
        let c_sha = c["sha256"].as_str().unwrap_or("");
        let already = q["counts"]
            .as_array()
            .is_some_and(|arr| arr.iter().any(|x| x["sha256"].as_str() == Some(c_sha)));
        if !already {
            if q["choice"].as_str() == Some("start") {
                let ident = q["id"].as_str().unwrap_or("").to_string();
                let ver = q["version"].as_u64().unwrap_or(1);
                save_json_pretty(
                    &self
                        .path_of(&ident)?
                        .join("versions")
                        .join(format!("{:06}.json", ver)),
                    &q,
                )?;
                q["choice"] = json!("");
                q["decided"] = json!("");
            }
            q["counts"].as_array_mut().unwrap().push(c);
            return self.write_record(q);
        }
        Ok(q)
    }

    pub fn export(&self, data: &Value) -> AppResult<Value> {
        let q = self.current_checked(data)?;
        let docs = documents(&q)?;
        require!(
            docs["Study-plan.json"].len() <= 5_000_000,
            "Plans can be up to 5 MB. Shorten long entries before exporting."
        );
        let ident = q["id"].as_str().unwrap_or("");
        let ver = q["version"].as_u64().unwrap_or(1);
        let d = self
            .path_of(ident)?
            .join("exports")
            .join(format!("revision-{:06}", ver));
        fs::create_dir_all(&d)?;
        for (name, body) in &docs {
            let f = d.join(name);
            if f.exists() {
                let on_disk = fs::read_to_string(&f)?;
                require!(
                    &on_disk == body,
                    "The exported copy was edited outside Callosum. It has been preserved. Save a new revision to export again."
                );
            }
        }
        for (name, body) in &docs {
            let f = d.join(name);
            if !f.exists() {
                atomic_write(&f, body.as_bytes())?;
            }
        }
        Ok(json!({
            "directory": d.to_string_lossy(),
            "docs": docs,
        }))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_lean4_stage1_exporter_admits_exclusively_255_of_256_combinations() {
        let mut admitted = Vec::new();
        for mask in 0u16..256 {
            let complete = (mask & 1) != 0;
            let one_target = (mask & 2) != 0;
            let target_ready = (mask & 4) != 0;
            let target_clear = (mask & 8) != 0;
            let share_ready = (mask & 16) != 0;
            let share_clear = (mask & 32) != 0;
            let start = (mask & 64) != 0;
            let stamped = (mask & 128) != 0;

            let mut q = serde_json::Map::new();
            for &(k, _) in FIELDS {
                q.insert(k.to_string(), json!(if complete { "Recorded detail" } else { "" }));
            }
            q.insert("id".to_string(), json!("0123456789abcdef"));
            q.insert("version".to_string(), json!(1));
            q.insert("created".to_string(), json!("2026-12-14T10:00:00Z"));
            q.insert("updated".to_string(), json!("2026-12-14T10:00:00Z"));
            q.insert("choice".to_string(), json!(if start { "start" } else { "park" }));
            q.insert(
                "decided".to_string(),
                json!(if stamped { "2026-12-14T10:00:00Z" } else { "" }),
            );

            let mut venues = Vec::new();
            if one_target {
                venues.push(json!({
                    "role": "target",
                    "name": if target_ready { "Journal A" } else { "" },
                    "audience": if target_ready { "Network scientists" } else { "" },
                    "rule": if target_ready { "Open code" } else { "" },
                    "source": if target_ready { "https://example.org" } else { "" },
                    "date": if target_ready { "2026-12-01" } else { "" },
                    "implication": if target_ready { "Include capsule" } else { "" },
                    "barrier": if target_clear { "" } else { "Closed round" },
                }));
            }
            venues.push(json!({
                "role": "share",
                "name": if share_ready { "arXiv" } else { "" },
                "audience": if share_ready { "Preprint readers" } else { "" },
                "implication": if share_ready { "Deposit before submission" } else { "" },
                "barrier": if share_clear { "" } else { "Embargo conflict" },
            }));
            q.insert("venues".to_string(), Value::Array(venues));

            let docs = documents(&Value::Object(q)).unwrap();
            if docs.contains_key("PROCESS_LEDGER.md") {
                admitted.push(mask);
            }
        }
        assert_eq!(admitted, vec![255]);
    }
}
