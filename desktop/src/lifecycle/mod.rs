use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::fs::{self, OpenOptions};
use std::io::{Read, Write};
use std::os::unix::fs::{MetadataExt, OpenOptionsExt, PermissionsExt};
use std::path::Path;
use std::sync::OnceLock;

use base64::engine::general_purpose::STANDARD as B64;
use base64::Engine;
use regex::Regex;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};

use crate::require;
use crate::util::{
    casefold, clean_json_str, nfc,
    sha256_bytes, uid_hex8, AppError, AppResult,
};

pub const KINDS: &[&str] = &[
    "Question", "Source", "Decision", "Task", "Run", "Result", "Check", "Handoff",
];
pub const STATES: &[&str] = &["Planned", "Active", "Recorded", "Paused"];
pub const SCOPES: &[&str] = &[
    "replay",
    "regenerate",
    "witness",
    "implementation",
    "validity",
    "replication",
];
pub const TRACED: &[&str] = &["Issue", "Review", "New decision", "Pending"];
pub const DETAIL_FIELDS: &[&str] = &[
    "owner",
    "notes",
    "location",
    "filename",
    "sha256",
    "scope",
    "model",
    "effort",
    "settings",
    "cost",
    "exception",
    "reason",
];
pub const CHECK_FIELDS: &[&str] = &[
    "reviewer",
    "test",
    "evidence",
    "finding",
    "limitations",
    "change",
    "problem",
    "impact",
];

/// Desktop base64 inline upload limit raised to 250 MB; direct local folder capture has NO size cap!
pub const MAX_INLINE_ARCHIVE_BYTES: usize = 250_000_000;

pub const CONTEXT_MODES: &[&str] = &["isolated", "minimal_anchor", "witness_only", "full_branch"];
pub const PROMORPH_EXTRA_KEYS: &[&str] = &[
    "context_mode",
    "token_budget",
    "read_only",
    "write_scope",
    "stop_rule",
    "verify_gate",
];

pub fn promorph_ctx_defaults(
    kind: &str,
) -> (
    &'static str,
    &'static str,
    &'static str,
    &'static str,
    &'static str,
    &'static str,
) {
    match kind {
        "Question" => (
            "full_branch",
            "32k",
            "Keep original Stage 1 decisions immutable.",
            "Anchor & scope contract only",
            "Stop and pin a new Anchor revision whenever core scope changes.",
            "Signed project anchor + completion criteria.",
        ),
        "Source" => (
            "witness_only",
            "16k",
            "Treat all raw primary files as read-only; never edit originals.",
            "Read-only manifest & SHA-256 inventory",
            "Stop immediately on missing file, schema mismatch, or unverified provenance.",
            "Exact file census + SHA-256 manifest.",
        ),
        "Decision" => (
            "minimal_anchor",
            "24k",
            "Preserve pinned anchor and raw input definitions unchanged.",
            "Written contract / estimand spec",
            "Stop if assumptions conflict with upstream inputs or lack a falsification test.",
            "Explicit boundary & unit contract.",
        ),
        "Run" => (
            "isolated",
            "32k",
            "Read-only upstream inputs; no silent fallback or parameter drift.",
            "Deterministic output artifacts & run log",
            "Stop on first invariant violation, NaN, or unexpected step-count blowup.",
            "Clean reproducible run + deterministic hashes.",
        ),
        "Result" => (
            "full_branch",
            "32k",
            "Do not alter primary data or hide failed controls.",
            "Verified summary & exact bounds/limits",
            "Stop if any upstream input is under Review, Issue, or open Evidence Hold.",
            "Every claim traced to checked upstream hashes.",
        ),
        "Check" => (
            "isolated",
            "16k",
            "Clean-room verification only; zero shared scratch caches or author bias.",
            "Read-only verification verdict & control log",
            "Stop and flag Issue on first failed positive/negative control or unverified claim.",
            "Independent positive + negative control pass.",
        ),
        "Handoff" => (
            "isolated",
            "16k",
            "Keep all shared originals strictly read-only.",
            "Declared relative target paths only (or text-only)",
            "Stop at acceptance test or first blocking conflict; never touch undeclared files.",
            "Acceptance test pass + explicit handoff Release.",
        ),
        _ => (
            "minimal_anchor",
            "24k",
            "Do not alter upstream checked artifacts.",
            "Scoped subtask plan or patch",
            "Stop after 2 failed attempts or scope creep; save a branch checkpoint.",
            "Concrete definition of done checked against parent.",
        ),
    }
}

pub fn promorph_role(kind: &str) -> (&'static str, &'static str) {
    match kind {
        "Question" => (
            "Program Lead",
            "I own the core objective, scope boundaries, and final go/no-go decision.",
        ),
        "Source" => (
            "Data Steward",
            "I own raw input integrity, provenance, and keeping originals untouched.",
        ),
        "Decision" => (
            "Scope Architect",
            "I own design assumptions, definitions, units, and boundary contracts.",
        ),
        "Task" => (
            "Workstream Owner",
            "I own breaking this deliverable down and unblocking dependencies.",
        ),
        "Run" => (
            "Execution Engineer",
            "I own deterministic execution, parameters, seeds, and run logs.",
        ),
        "Result" => (
            "Results Analyst",
            "I own summarizing verified outputs and surfacing exact limits.",
        ),
        "Check" => (
            "Red-Team Reviewer",
            "I own independent verification, negative controls, and sign-off.",
        ),
        "Handoff" => (
            "External Specialist",
            "I own one isolated assignment within frozen targets and acceptance tests.",
        ),
        _ => ("Workstream Owner", "I own this deliverable."),
    }
}

fn req_field(data: &Value, key: &str, required: bool, limit: usize) -> AppResult<String> {
    let text = clean_json_str(data.get(key), limit)?.trim().to_string();
    require!(
        !required || !text.is_empty(),
        "Fill in the required field: {}.",
        key
    );
    Ok(text)
}

fn choice_str<'a>(val: Option<&'a str>, allowed: &[&str]) -> AppResult<&'a str> {
    let v = val.unwrap_or("");
    require!(allowed.contains(&v), "Choose one of the available options.");
    Ok(v)
}

pub fn validate_relative_path(path: &str) -> AppResult<String> {
    require!(
        !path.is_empty()
            && path.len() <= 750
            && path.chars().all(|c| !c.is_control())
            && !path.contains('\\')
            && !path.contains(':')
            && path
                .split('/')
                .all(|p| !p.is_empty() && p != "." && p != ".." && p.trim() == p),
        "Use a clean relative path without traversal or empty segments."
    );
    Ok(path.to_string())
}

pub fn parse_census(text: &str) -> AppResult<Vec<Value>> {
    static HEX64: OnceLock<Regex> = OnceLock::new();
    let hex_re = HEX64.get_or_init(|| Regex::new(r"^[0-9a-f]{64}$").unwrap());
    let mut rows = Vec::new();
    let mut ids = HashSet::new();
    let mut paths = HashSet::new();
    let mut joins: HashMap<String, usize> = HashMap::new();

    for (idx, raw_line) in text.lines().enumerate() {
        let line_no = idx + 1;
        if raw_line.trim().is_empty() {
            continue;
        }
        let parts: Vec<&str> = raw_line.split('|').map(str::trim).collect();
        require!(parts.len() <= 4, "Too many columns on census line {}.", line_no);
        let path = validate_relative_path(parts[0])?;
        let fname = path.rsplit('/').next().unwrap_or(&path);
        require!(
            fname != ".DS_Store",
            "Finder metadata (.DS_Store) cannot be a research file."
        );
        let ident = parts
            .get(1)
            .copied()
            .filter(|s| !s.is_empty())
            .unwrap_or(&path)
            .to_string();
        let join = parts.get(2).copied().unwrap_or("").to_string();
        let sha = parts.get(3).copied().unwrap_or("").to_string();
        let key = casefold(&nfc(&path));
        require!(
            paths.insert(key) && ids.insert(ident.clone()),
            "Duplicate path or ID on census line {}.",
            line_no
        );
        require!(
            sha.is_empty() || hex_re.is_match(&sha),
            "Invalid SHA-256 on census line {}.",
            line_no
        );
        if !join.is_empty() {
            *joins.entry(join.clone()).or_default() += 1;
        }
        rows.push(json!({
            "path": path,
            "id": ident,
            "join": join,
            "pinned": sha,
        }));
    }
    require!(
        !rows.is_empty(),
        "Declare at least one expected file before retaining copies."
    );
    for k in &paths {
        let bits: Vec<&str> = k.split('/').collect();
        for j in 1..bits.len() {
            let prefix = bits[..j].join("/");
            require!(
                !paths.contains(&prefix),
                "One expected file path is also a directory prefix of another."
            );
        }
    }
    require!(
        joins.values().all(|&v| v >= 2),
        "Each shared-input label must appear on at least two separate files."
    );
    Ok(rows)
}

fn list_evidence_files(root: &Path) -> AppResult<BTreeSet<String>> {
    let meta = fs::symlink_metadata(root)
        .map_err(|_| AppError::input("Missing or linked folder."))?;
    require!(
        meta.is_dir() && !meta.file_type().is_symlink(),
        "Missing or linked folder."
    );
    let mut found = BTreeSet::new();
    fn walk(base: &Path, dir: &Path, found: &mut BTreeSet<String>) -> AppResult<()> {
        for entry in fs::read_dir(dir)? {
            let entry = entry?;
            let p = entry.path();
            let ft = fs::symlink_metadata(&p)?.file_type();
            require!(
                !ft.is_symlink() && (ft.is_file() || ft.is_dir()),
                "Symlinks or special files cannot be retained."
            );
            if ft.is_dir() {
                walk(base, &p, found)?;
            } else if p.file_name().and_then(|s| s.to_str()) != Some(".DS_Store") {
                let rel = crate::vault::rel_posix(base, &p);
                found.insert(validate_relative_path(&rel)?);
            }
        }
        Ok(())
    }
    walk(root, root, &mut found)?;
    Ok(found)
}

fn compare_manifest(rows: &[Value], manifest: &[Value]) -> AppResult<()> {
    require!(rows.len() == manifest.len(), "Wrong item count.");
    let mut shared: HashMap<String, String> = HashMap::new();
    for (r, m) in rows.iter().zip(manifest.iter()) {
        require!(
            r["id"] == m["id"] && r["path"] == m["path"],
            "Identity or order changed."
        );
        let pinned = r["pinned"].as_str().unwrap_or("");
        let actual_sha = m["sha256"].as_str().unwrap_or("");
        require!(
            pinned.is_empty() || actual_sha == pinned,
            "Input SHA-256 differs for {}.",
            r["id"].as_str().unwrap_or("?")
        );
        let j = r["join"].as_str().unwrap_or("");
        if !j.is_empty() {
            let expected = shared
                .entry(j.to_string())
                .or_insert_with(|| actual_sha.to_string());
            require!(
                expected == actual_sha,
                "Different bytes for shared input {}.",
                j
            );
        }
    }
    Ok(())
}

fn check_exact_set(want: &BTreeSet<String>, got: &BTreeSet<String>) -> AppResult<()> {
    let missing: Vec<String> = want.difference(got).cloned().collect();
    let extra: Vec<String> = got.difference(want).cloned().collect();
    require!(
        missing.is_empty() && extra.is_empty(),
        "Evidence set differs. Missing {} ({}); unexpected {}.",
        missing.len(),
        if missing.is_empty() {
            "none".to_string()
        } else {
            missing.iter().take(4).cloned().collect::<Vec<_>>().join(", ")
        },
        extra.len()
    );
    Ok(())
}

pub fn check_evidence_dir(manifest: &[Value], root: &Path) -> AppResult<usize> {
    let meta = fs::symlink_metadata(root)
        .map_err(|_| AppError::input("Missing or linked evidence folder."))?;
    require!(
        meta.is_dir() && !meta.file_type().is_symlink(),
        "Missing or linked evidence folder."
    );
    require!(!manifest.is_empty(), "Empty or invalid evidence inventory.");
    let mut ids = HashSet::new();
    let mut paths = HashSet::new();

    for row in manifest {
        let name = row["id"].as_str().unwrap_or("");
        let rel = row["path"].as_str().unwrap_or("");
        let size = row["bytes"].as_u64().unwrap_or(0);
        let expected = row["sha256"].as_str().unwrap_or("");
        require!(
            !name.trim().is_empty() && ids.insert(name.to_string()),
            "Missing or repeated record ID."
        );
        require!(
            !rel.is_empty() && !Path::new(rel).is_absolute() && paths.insert(rel.to_string()),
            "Invalid relative path."
        );
        require!(size > 0, "Expected file size must be a positive integer.");

        let mut p = root.to_path_buf();
        for part in rel.split('/') {
            require!(
                !matches!(part, "" | "." | "..") && !part.contains('\\'),
                "Path escape detected."
            );
            p.push(part);
            if let Ok(sm) = fs::symlink_metadata(&p) {
                require!(!sm.file_type().is_symlink(), "{} symlink rejected", name);
            }
        }
        require!(p.is_file(), "{} missing", name);

        let mut f = fs::File::open(&p)?;
        let before = f.metadata()?;
        require!(before.len() == size, "{} size", name);
        let mut hasher = Sha256::new();
        let mut buf = vec![0u8; 256 * 1024];
        loop {
            let n = f.read(&mut buf)?;
            if n == 0 {
                break;
            }
            hasher.update(&buf[..n]);
        }
        let after = fs::metadata(&p)?;
        require!(
            (before.dev(), before.ino(), before.len(), before.mtime_nsec())
                == (after.dev(), after.ino(), after.len(), after.mtime_nsec()),
            "{} changed during check",
            name
        );
        let hex = format!("{:x}", hasher.finalize());
        require!(hex == expected, "{} checksum", name);
    }
    Ok(ids.len())
}

fn copy_stream<R: Read>(mut reader: R, dest_path: &Path) -> AppResult<(u64, String)> {
    if let Some(parent) = dest_path.parent() {
        fs::create_dir_all(parent)?;
        let _ = fs::set_permissions(parent, fs::Permissions::from_mode(0o700));
    }
    let mut f = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(dest_path)?;
    let mut hasher = Sha256::new();
    let mut size = 0u64;
    let mut buf = vec![0u8; 256 * 1024];
    loop {
        let n = reader.read(&mut buf)?;
        if n == 0 {
            break;
        }
        hasher.update(&buf[..n]);
        f.write_all(&buf[..n])?;
        size += n as u64;
    }
    f.sync_all()?;
    require!(
        size > 0,
        "Empty file {}; supply nonempty bytes or flag a gap.",
        dest_path
            .file_name()
            .and_then(|s| s.to_str())
            .unwrap_or("file")
    );
    Ok((size, format!("{:x}", hasher.finalize())))
}

pub fn copy_evidence_set(
    rows: &[Value],
    dest: &Path,
    local_source: Option<&Path>,
    inline_files: Option<&[Value]>,
) -> AppResult<Vec<Value>> {
    let want: BTreeSet<String> = rows
        .iter()
        .filter_map(|r| r["path"].as_str().map(ToOwned::to_owned))
        .collect();

    if let Some(src) = local_source {
        let seen = list_evidence_files(src)?;
        let src_canon = fs::canonicalize(src)?;
        if let Some(dest_parent) = dest.parent() {
            fs::create_dir_all(dest_parent)?;
            let dp_canon = fs::canonicalize(dest_parent)?;
            require!(
                !dp_canon.starts_with(&src_canon),
                "Keep the new archive outside the source folder."
            );
        }
        check_exact_set(&want, &seen)?;
        require!(!dest.exists(), "Archive directory already exists.");
        fs::create_dir_all(dest)?;
        fs::set_permissions(dest, fs::Permissions::from_mode(0o700))?;
        let mut manifest = Vec::with_capacity(rows.len());
        for r in rows {
            let rel = r["path"].as_str().unwrap();
            let f = fs::File::open(src.join(rel))?;
            let (bytes, sha) = copy_stream(f, &dest.join(rel))?;
            manifest.push(json!({
                "id": r["id"],
                "path": rel,
                "bytes": bytes,
                "sha256": sha,
            }));
        }
        compare_manifest(rows, &manifest)?;
        verify_evidence_archive(dest, rows, &manifest)?;
        Ok(manifest)
    } else {
        let files = inline_files
            .ok_or_else(|| AppError::input("Select the declared files or a local folder to retain."))?;
        let mut blobs: BTreeMap<String, String> = BTreeMap::new();
        for v in files {
            let rel = validate_relative_path(v["path"].as_str().unwrap_or(""))?;
            let content = v["content"]
                .as_str()
                .ok_or_else(|| AppError::input("Select the declared files to retain."))?;
            require!(
                blobs.insert(rel, content.to_string()).is_none(),
                "Duplicate file in selection."
            );
        }
        let seen: BTreeSet<String> = blobs.keys().cloned().collect();
        check_exact_set(&want, &seen)?;

        let mut decoded: HashMap<String, Vec<u8>> = HashMap::new();
        let mut total = 0usize;
        for (k, b64) in &blobs {
            let raw = B64
                .decode(b64.trim())
                .map_err(|_| AppError::input(format!("Invalid base64 bytes for {}.", k)))?;
            require!(!raw.is_empty(), "Empty file {}; supply nonempty bytes.", k);
            total += raw.len();
            require!(
                total <= MAX_INLINE_ARCHIVE_BYTES,
                "Inline upload exceeds 250 MB; choose a local disk folder instead."
            );
            decoded.insert(k.clone(), raw);
        }
        let prelim: Vec<Value> = rows
            .iter()
            .map(|r| {
                let rel = r["path"].as_str().unwrap();
                json!({
                    "id": r["id"],
                    "path": rel,
                    "sha256": sha256_bytes(&decoded[rel]),
                })
            })
            .collect();
        compare_manifest(rows, &prelim)?;

        require!(!dest.exists(), "Archive directory already exists.");
        fs::create_dir_all(dest)?;
        fs::set_permissions(dest, fs::Permissions::from_mode(0o700))?;
        let mut manifest = Vec::with_capacity(rows.len());
        for r in rows {
            let rel = r["path"].as_str().unwrap();
            let (bytes, sha) = copy_stream(decoded[rel].as_slice(), &dest.join(rel))?;
            manifest.push(json!({
                "id": r["id"],
                "path": rel,
                "bytes": bytes,
                "sha256": sha,
            }));
        }
        compare_manifest(rows, &manifest)?;
        verify_evidence_archive(dest, rows, &manifest)?;
        Ok(manifest)
    }
}

pub fn verify_evidence_archive(root: &Path, rows: &[Value], manifest: &[Value]) -> AppResult<usize> {
    compare_manifest(rows, manifest)?;
    let want: BTreeSet<String> = rows
        .iter()
        .filter_map(|r| r["path"].as_str().map(ToOwned::to_owned))
        .collect();
    let got = list_evidence_files(root)?;
    check_exact_set(&want, &got)?;
    check_evidence_dir(manifest, root)
}

pub fn run_archive_controls(rows: &[Value], manifest: &[Value], root: &Path) -> AppResult<Vec<String>> {
    let td = std::env::temp_dir().join(format!("callosum-lc-ctrl-{}", uid_hex8()));
    fs::create_dir_all(&td)?;
    let res = (|| -> AppResult<Vec<String>> {
        let clone = td.join("rebuild");
        let actual = copy_evidence_set(rows, &clone, Some(root), None)?;
        require!(actual == manifest, "Clean copy differed from recorded inventory.");
        let first_rel = manifest[0]["path"].as_str().unwrap();
        let target = clone.join(first_rel);
        let moved = td.join("removed_tmp");
        fs::rename(&target, &moved)?;
        match verify_evidence_archive(&clone, rows, manifest) {
            Err(e) if e.message().contains("Missing 1") => {}
            Err(e) => return Err(AppError::input(format!("Control rejected for unexpected reason: {}", e))),
            Ok(_) => return Err(AppError::input("Deliberately missing file was accepted.")),
        }
        fs::rename(&moved, &target)?;
        let mut bytes = fs::read(&target)?;
        bytes[0] ^= 0x01;
        fs::write(&target, &bytes)?;
        match verify_evidence_archive(&clone, rows, manifest) {
            Err(e) if e.message().contains("checksum") => {}
            Err(e) => return Err(AppError::input(format!("Control rejected for unexpected reason: {}", e))),
            Ok(_) => return Err(AppError::input("Deliberately flipped byte was accepted.")),
        }
        Ok(vec![
            "fresh byte copy matched".to_string(),
            "missing file rejected".to_string(),
            "1-byte flip rejected".to_string(),
        ])
    })();
    let _ = fs::remove_dir_all(&td);
    res
}


mod replay;
mod store;
mod repro_ops;
mod promorph_ops;
pub use self::replay::*;
pub use self::store::*;
