use std::collections::BTreeMap;
use std::fs;
use std::path::{Component, Path, PathBuf};

use base64::engine::general_purpose::STANDARD as B64;
use base64::Engine;
use serde_json::{json, Value};

use crate::require;
use crate::util::{
    atomic_write, canonical_sha256, ensure_private_dir, read_json_or, save_json_pretty, uid_hex8,
    AppError, AppResult,
};
use crate::vault::rel_posix;

use super::DesktopStudio;

const ACCEPTED_BACKUP_FORMATS: &[&str] = &["callosum-research-workspace/1", "callosum-workspace/1"];
const MAX_BACKUP_ENTRIES: usize = 50_000;
const MAX_BACKUP_RAW_BYTES: usize = 200_000_000; // 200 MB on native desktop

fn is_runtime_ephemeral(rel: &str) -> bool {
    matches!(
        rel,
        ".desktop.lock" | ".launcher-session.json" | ".DS_Store"
    ) || rel.starts_with(".writing-")
        || rel.starts_with(".restore-staging-")
        || rel.starts_with(".restore-prev-")
        || rel.ends_with("/.DS_Store")
}

fn validate_backup_rel_path(name: &str) -> AppResult<PathBuf> {
    require!(
        !name.is_empty() && !name.starts_with('/') && !name.contains('\\') && !name.contains('\0'),
        "Invalid workspace path in backup."
    );
    let mut out = PathBuf::new();
    for comp in Path::new(name).components() {
        match comp {
            Component::Normal(s) => out.push(s),
            _ => return Err(AppError::input("Invalid workspace path in backup.")),
        }
    }
    require!(!out.as_os_str().is_empty(), "Invalid workspace path in backup.");
    Ok(out)
}

fn collect_snapshot_entries(
    base: &Path,
    dir: &Path,
    entries: &mut BTreeMap<String, Value>,
    total_bytes: &mut usize,
) -> AppResult<()> {
    let mut list: Vec<PathBuf> = fs::read_dir(dir)?
        .filter_map(Result::ok)
        .map(|e| e.path())
        .collect();
    list.sort();
    for p in list {
        let rel = rel_posix(base, &p);
        if is_runtime_ephemeral(&rel) {
            continue;
        }
        let meta = fs::symlink_metadata(&p)?;
        if meta.file_type().is_symlink() {
            continue;
        }
        if meta.is_dir() {
            entries.insert(rel, Value::Null);
            collect_snapshot_entries(base, &p, entries, total_bytes)?;
        } else if meta.is_file() {
            let raw = fs::read(&p)?;
            *total_bytes += raw.len();
            require!(
                *total_bytes <= MAX_BACKUP_RAW_BYTES,
                "Workspace exceeds the 200 MB backup limit."
            );
            entries.insert(rel, Value::String(B64.encode(&raw)));
        }
    }
    Ok(())
}

fn remap_restored_library_roots(workspace_root: &Path) -> AppResult<()> {
    let lib_path = workspace_root.join("library.json");
    if !lib_path.is_file() {
        return Ok(());
    }
    let val = read_json_or(&lib_path, json!([]))?;
    let Some(mut rows) = val.as_array().cloned() else {
        return Ok(());
    };
    let mut changed = false;
    for row in &mut rows {
        if row["kind"].as_str() == Some("linked") {
            continue;
        }
        if let Some(old_root) = row["root"].as_str() {
            let norm = old_root.replace('\\', "/");
            if let Some(pos) = norm.rfind("/brains/") {
                let tail = &norm[(pos + "/brains/".len())..];
                if !tail.is_empty()
                    && !tail.contains('/')
                    && !tail.contains("..")
                    && workspace_root.join("brains").join(tail).is_dir()
                {
                    let new_root = fs::canonicalize(workspace_root.join("brains").join(tail))?;
                    let new_str = new_root.to_string_lossy().into_owned();
                    if new_str != old_root {
                        row["root"] = json!(new_str);
                        changed = true;
                    }
                }
            }
        }
    }
    if changed {
        save_json_pretty(&lib_path, &Value::Array(rows))?;
    }
    Ok(())
}

impl DesktopStudio {
    pub(super) fn backup_workspace(&self) -> AppResult<Value> {
        let mut entries: BTreeMap<String, Value> = BTreeMap::new();
        let mut total_bytes = 0usize;
        collect_snapshot_entries(&self.root, &self.root, &mut entries, &mut total_bytes)?;
        let entries_val = json!(entries);
        let digest = canonical_sha256(&entries_val)?;
        let st = self.state()?;
        Ok(json!({
            "format": "callosum-research-workspace/1",
            "sha256": digest,
            "summary": {
                "maps": st["brains"].as_array().map(Vec::len).unwrap_or(0),
                "archived": st["archived"].as_array().map(Vec::len).unwrap_or(0),
                "saved": st["saved"].as_array().map(Vec::len).unwrap_or(0),
                "questions": st["questions"].as_array().map(Vec::len).unwrap_or(0),
                "blind_sessions": st["blind_sessions"].as_array().map(Vec::len).unwrap_or(0),
                "lifecycle_projects": st["lifecycle_projects"].as_array().map(Vec::len).unwrap_or(0),
            },
            "entries": entries_val,
        }))
    }

    pub(super) fn restore_workspace(&self, payload: &Value) -> AppResult<Value> {
        let fmt = payload.get("format").and_then(Value::as_str).unwrap_or("");
        require!(
            ACCEPTED_BACKUP_FORMATS.contains(&fmt),
            "Choose a Callosum or Callosum-Research workspace backup file."
        );
        let entries = payload
            .get("entries")
            .and_then(Value::as_object)
            .ok_or_else(|| AppError::input("Backup is missing workspace entries."))?;
        require!(
            entries.len() <= MAX_BACKUP_ENTRIES,
            "Invalid backup entries."
        );
        let expected_sha = payload.get("sha256").and_then(Value::as_str).unwrap_or("");
        let actual_sha = canonical_sha256(&Value::Object(entries.clone()))?;
        require!(
            expected_sha == actual_sha,
            "This backup file looks incomplete or changed, so nothing was replaced."
        );

        let tag = uid_hex8();
        let staging = self.root.join(format!(".restore-staging-{}", tag));
        let prev = self.root.join(format!(".restore-prev-{}", tag));
        ensure_private_dir(&staging)?;

        let unpack_res: AppResult<()> = (|| {
            let mut total = 0usize;
            for (name, val) in entries {
                if is_runtime_ephemeral(name) {
                    continue;
                }
                let rel = validate_backup_rel_path(name)?;
                let dst = staging.join(&rel);
                if val.is_null() {
                    fs::create_dir_all(&dst)?;
                } else {
                    let b64 = val
                        .as_str()
                        .ok_or_else(|| AppError::input("Invalid file data in backup."))?;
                    let raw = B64
                        .decode(b64.as_bytes())
                        .map_err(|_| AppError::input("Invalid base64 file data in backup."))?;
                    total += raw.len();
                    require!(
                        total <= MAX_BACKUP_RAW_BYTES,
                        "Backup exceeds the 200 MB restore limit."
                    );
                    if let Some(parent) = dst.parent() {
                        fs::create_dir_all(parent)?;
                    }
                    atomic_write(&dst, &raw)?;
                }
            }
            // Validate candidate workspace can open and compute state cleanly before replacing live files
            let candidate = DesktopStudio::open(&staging)?;
            let _ = candidate.state()?;
            Ok(())
        })();

        if let Err(e) = unpack_res {
            let _ = fs::remove_dir_all(&staging);
            return Err(e);
        }

        // Move live non-ephemeral workspace items aside into `prev` (preserving `.desktop.lock` & `.launcher-session.json` in place!)
        ensure_private_dir(&prev)?;
        let mut moved_live: Vec<String> = Vec::new();
        for entry in fs::read_dir(&self.root)? {
            let entry = entry?;
            let name = entry.file_name().to_string_lossy().into_owned();
            if is_runtime_ephemeral(&name) {
                continue;
            }
            fs::rename(entry.path(), prev.join(&name))?;
            moved_live.push(name);
        }

        let swap_res: AppResult<Value> = (|| {
            for entry in fs::read_dir(&staging)? {
                let entry = entry?;
                let name = entry.file_name().to_string_lossy().into_owned();
                if is_runtime_ephemeral(&name) {
                    continue;
                }
                fs::rename(entry.path(), self.root.join(&name))?;
            }
            remap_restored_library_roots(&self.root)?;
            if let Ok(mut cache) = self.last_analyzed.lock() {
                cache.clear();
            }
            // Recreate standard subdirs if absent in backup
            for sub in ["questions", "blind_eval", "lifecycle", "lifecycle_evidence"] {
                fs::create_dir_all(self.root.join(sub))?;
            }
            self.state()
        })();

        match swap_res {
            Ok(st) => {
                let _ = fs::remove_dir_all(&staging);
                let _ = fs::remove_dir_all(&prev);
                Ok(st)
            }
            Err(err) => {
                // Roll back cleanly to previous live workspace state
                for entry in fs::read_dir(&self.root).into_iter().flatten().flatten() {
                    let name = entry.file_name().to_string_lossy().into_owned();
                    if !is_runtime_ephemeral(&name) {
                        let p = entry.path();
                        let _ = if p.is_dir() {
                            fs::remove_dir_all(&p)
                        } else {
                            fs::remove_file(&p)
                        };
                    }
                }
                for name in moved_live {
                    let _ = fs::rename(prev.join(&name), self.root.join(&name));
                }
                let _ = fs::remove_dir_all(&staging);
                let _ = fs::remove_dir_all(&prev);
                Err(err)
            }
        }
    }
}
