use std::collections::HashSet;
use std::ffi::CString;
use std::fs;
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::{Mutex, OnceLock};
use std::time::{Duration, Instant};

use regex::Regex;
use serde_json::{json, Value};

use crate::require;
use crate::util::{now_utc_z, AppError, AppResult};

const MIB: u64 = 1024 * 1024;

#[cfg(target_os = "macos")]
mod mach_ffi {
    use libc::{c_int, c_uint};
    extern "C" {
        pub fn mach_host_self() -> c_uint;
        pub fn host_statistics(
            host_priv: c_uint,
            flavor: c_int,
            host_info_out: *mut c_uint,
            host_info_outCnt: *mut c_uint,
        ) -> c_int;
    }
}

#[cfg(target_os = "macos")]
fn cpu_ticks() -> AppResult<[u32; 4]> {
    let mut values = [0u32; 4];
    let mut count: libc::c_uint = 4;
    let rc = unsafe {
        let host = mach_ffi::mach_host_self();
        mach_ffi::host_statistics(host, 3, values.as_mut_ptr(), &mut count)
    };
    require!(rc == 0 && count == 4, "Cannot read macOS Mach CPU ticks.");
    Ok(values)
}

#[cfg(not(target_os = "macos"))]
fn cpu_ticks() -> AppResult<[u32; 4]> {
    Ok([100, 20, 880, 0])
}

fn run_sys_cmd(bin: &str, args: &[&str]) -> AppResult<String> {
    let out = Command::new(bin)
        .args(args)
        .env("LC_ALL", "C")
        .env("PATH", "/usr/bin:/usr/sbin:/bin")
        .output()
        .map_err(|e| AppError::input(format!("System command failed: {}", e)))?;
    require!(out.status.success(), "System counter command exited non-zero.");
    Ok(String::from_utf8_lossy(&out.stdout).into_owned())
}

fn free_disk_mib(root: &Path) -> u64 {
    let c_path = CString::new(root.to_string_lossy().as_bytes()).ok();
    let Some(cp) = c_path else {
        return 0;
    };
    unsafe {
        let mut st: libc::statvfs = std::mem::zeroed();
        if libc::statvfs(cp.as_ptr(), &mut st) == 0 {
            let avail_bytes = (st.f_bavail as u128) * (st.f_frsize as u128);
            (avail_bytes / (MIB as u128)) as u64
        } else {
            0
        }
    }
}

fn parse_vm_stat() -> AppResult<std::collections::HashMap<String, u64>> {
    static PAGE_RE: OnceLock<Regex> = OnceLock::new();
    static ROW_RE: OnceLock<Regex> = OnceLock::new();
    let page_re = PAGE_RE.get_or_init(|| Regex::new(r"page size of (\d+) bytes").unwrap());
    let row_re = ROW_RE.get_or_init(|| Regex::new(r"(?m)^([^:\n]+):\s+(\d+)").unwrap());
    let raw = run_sys_cmd("/usr/bin/vm_stat", &[])?;
    let page: u64 = page_re
        .captures(&raw)
        .and_then(|c| c.get(1))
        .and_then(|m| m.as_str().parse().ok())
        .unwrap_or(16384);
    let mut map = std::collections::HashMap::new();
    for cap in row_re.captures_iter(&raw) {
        if let (Some(k), Some(v)) = (cap.get(1), cap.get(2)) {
            if let Ok(pages) = v.as_str().parse::<u64>() {
                map.insert(k.as_str().trim().to_string(), pages.saturating_mul(page));
            }
        }
    }
    Ok(map)
}

struct CachedSample {
    when: Instant,
    swap_total: u64,
    value: Value,
}

static SAMPLE_CACHE: OnceLock<Mutex<Option<CachedSample>>> = OnceLock::new();

/// Sample live macOS CPU, Mach VM memory pressure, swapouts, and free workspace disk (`compute.py::sample`).
pub fn sample_mac_capacity(root: &Path, force: bool) -> AppResult<Value> {
    let cache = SAMPLE_CACHE.get_or_init(|| Mutex::new(None));
    if !force {
        if let Ok(guard) = cache.lock() {
            if let Some(ref c) = *guard {
                if c.when.elapsed() < Duration::from_secs(3) {
                    return Ok(c.value.clone());
                }
            }
        }
    }

    let before_vm = parse_vm_stat()?;
    let ticks_a = cpu_ticks()?;
    std::thread::sleep(Duration::from_millis(120));
    let ticks_b = cpu_ticks()?;
    let after_vm = parse_vm_stat()?;

    let mut delta = [0u64; 4];
    let mut sum_delta = 0u64;
    for i in 0..4 {
        delta[i] = ticks_b[i].wrapping_sub(ticks_a[i]) as u64;
        sum_delta += delta[i];
    }
    let busy_permille = if sum_delta > 0 {
        (((sum_delta.saturating_sub(delta[2])) * 1000 + sum_delta - 1) / sum_delta).min(1000)
    } else {
        0
    };

    let sysctl_raw = run_sys_cmd(
        "/usr/sbin/sysctl",
        &[
            "-n",
            "hw.physicalcpu",
            "hw.logicalcpu",
            "hw.memsize",
            "kern.memorystatus_vm_pressure_level",
        ],
    )?;
    let nums: Vec<u64> = sysctl_raw
        .split_whitespace()
        .filter_map(|s| s.parse::<u64>().ok())
        .collect();
    require!(nums.len() == 4, "macOS sysctl counters unavailable.");
    let (physical, logical, ram_bytes, pressure_code) = (nums[0], nums[1], nums[2], nums[3]);

    let free_b = before_vm
        .get("Pages free")
        .copied()
        .unwrap_or(0)
        .min(after_vm.get("Pages free").copied().unwrap_or(0));
    let reclaim_b = [
        before_vm.get("Pages inactive").copied().unwrap_or(0),
        after_vm.get("Pages inactive").copied().unwrap_or(0),
        before_vm.get("File-backed pages").copied().unwrap_or(0),
        after_vm.get("File-backed pages").copied().unwrap_or(0),
    ]
    .into_iter()
    .min()
    .unwrap_or(0);
    let room_b = ram_bytes.min(free_b + reclaim_b / 2);
    let swap_after = after_vm.get("Swapouts").copied().unwrap_or(0);
    let mut swap_delta = swap_after.saturating_sub(before_vm.get("Swapouts").copied().unwrap_or(0));

    let pressure = match pressure_code {
        1 => "normal",
        2 => "warning",
        4 => "critical",
        _ => "unknown",
    };
    let disk_mib = free_disk_mib(root);

    let mut guard = cache.lock().unwrap();
    if let Some(ref prior) = *guard {
        if prior.when.elapsed() <= Duration::from_secs(18) {
            swap_delta = swap_delta.max(swap_after.saturating_sub(prior.swap_total));
        }
    }

    let val = json!({
        "schema": "local-capacity/1",
        "at": now_utc_z(),
        "physical": physical,
        "logical": logical,
        "rayon_threads": rayon::current_num_threads(),
        "busy_permille": busy_permille,
        "busy_percent": (busy_permille as f64) / 10.0,
        "total_mib": ram_bytes / MIB,
        "room_mib": room_b / MIB,
        "free_mib": free_b / MIB,
        "pressure": pressure,
        "swap_bytes": swap_delta,
        "disk_free_mib": disk_mib,
    });
    *guard = Some(CachedSample {
        when: Instant::now(),
        swap_total: swap_after,
        value: val.clone(),
    });
    Ok(val)
}

/// Compute safe CPU/RAM/Disk budgets across `responsive`, `balanced`, and `focused` policies (`compute.py::budget`).
pub fn compute_budget_plan(live: &Value, policy: &str) -> AppResult<Value> {
    let (c_div, r_div) = match policy {
        "responsive" => (4u64, 8u64),
        "balanced" => (8u64, 16u64),
        "focused" => (16u64, 32u64),
        _ => return Err(AppError::input("Policy must be responsive, balanced, or focused.")),
    };
    let phys = live["physical"].as_u64().unwrap_or(1);
    let busy = live["busy_permille"].as_u64().unwrap_or(0);
    let total_mib = live["total_mib"].as_u64().unwrap_or(0);
    let room_mib = live["room_mib"].as_u64().unwrap_or(0);
    let disk_mib = live["disk_free_mib"].as_u64().unwrap_or(0);

    let ceildiv = |n: u64, d: u64| (n + d - 1) / d;
    let reserve_cpu = if phys > 1 { 1.max(ceildiv(phys, c_div)) } else { 0 };
    let reserve_ram = 1024.max(ceildiv(total_mib, r_div));
    let avail_cpu = (((1000u64.saturating_sub(busy)) * phys) / 1000).saturating_sub(reserve_cpu);
    let avail_ram = room_mib.saturating_sub(reserve_ram);
    let avail_disk = disk_mib.saturating_sub(5120);

    let mut reasons = Vec::new();
    let pressure = live["pressure"].as_str().unwrap_or("unknown");
    if pressure != "normal" {
        reasons.push(format!(
            "Memory pressure is {}. Wait before launching heavy runs.",
            pressure
        ));
    }
    if live["swap_bytes"].as_u64().unwrap_or(0) > 0 {
        reasons.push("Active swap writes detected. Let memory use settle.".to_string());
    }
    if disk_mib < 5120 {
        reasons.push("Free disk is below the 5 GiB checkpoint reserve.".to_string());
    }
    let rec_threads = avail_cpu.max(1);
    Ok(json!({
        "policy": policy,
        "available_cores": avail_cpu,
        "available_ram_mib": avail_ram,
        "available_disk_mib": avail_disk,
        "reserve_cores": reserve_cpu,
        "reserve_ram_mib": reserve_ram,
        "recommended_threads": rec_threads,
        "env_exports": format!(
            "RAYON_NUM_THREADS={t} OMP_NUM_THREADS={t} OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1",
            t = rec_threads
        ),
        "warnings": reasons,
    }))
}

fn safe_catalog_text(s: &str) -> Option<String> {
    static ALLOW_RE: OnceLock<Regex> = OnceLock::new();
    static SECRET_RE: OnceLock<Regex> = OnceLock::new();
    let allow = ALLOW_RE.get_or_init(|| Regex::new(r"^[\w][\w. /:@+()–-]{0,119}$").unwrap());
    let secret = SECRET_RE.get_or_init(|| {
        Regex::new(r"(?i)\b(?:sk-|pk-|bearer |oauth|token:|api.key|AIza|ghp_)").unwrap()
    });
    let tr = s.trim();
    if tr.is_empty()
        || tr.contains("://")
        || tr.contains("..")
        || !allow.is_match(tr)
        || secret.is_match(tr)
    {
        None
    } else {
        Some(tr.to_string())
    }
}

fn read_bounded_json(path: &Path, limit: u64) -> Option<Value> {
    let sm = fs::symlink_metadata(path).ok()?;
    if sm.file_type().is_symlink() || !sm.is_file() || sm.len() > limit {
        return None;
    }
    let raw = fs::read(path).ok()?;
    if (raw.len() as u64) > limit {
        return None;
    }
    serde_json::from_slice(&raw).ok()
}

/// Safely discover installed local agent/model catalogs (`~/.codex`, `~/.claude`, `~/.qwen`, `~/.ollama`, live `127.0.0.1:11434`).
pub fn discover_local_models() -> Value {
    let home = std::env::var("HOME").map(PathBuf::from).unwrap_or_default();
    let mut providers = Vec::new();

    // 1. Codex (~/.codex/models_cache.json)
    if let Some(d) = read_bounded_json(&home.join(".codex/models_cache.json"), 24_000_000) {
        if let Some(arr) = d["models"].as_array() {
            let mut models = Vec::new();
            for m in arr {
                if m["visibility"].as_str() != Some("list")
                    || m["disabled"].as_bool().unwrap_or(false)
                {
                    continue;
                }
                let Some(slug) = m["slug"].as_str().and_then(safe_catalog_text) else {
                    continue;
                };
                let disp = m["display_name"]
                    .as_str()
                    .and_then(safe_catalog_text)
                    .unwrap_or_else(|| slug.clone());
                let efforts: Vec<String> = m["supported_reasoning_levels"]
                    .as_array()
                    .map(|lv| {
                        lv.iter()
                            .filter_map(|e| e["effort"].as_str().and_then(safe_catalog_text))
                            .collect()
                    })
                    .filter(|v: &Vec<String>| !v.is_empty())
                    .unwrap_or_else(|| vec!["Default".to_string()]);
                models.push(json!({
                    "name": disp,
                    "slug": slug,
                    "efforts": efforts,
                    "context_window": m["context_window"].as_u64(),
                }));
            }
            if !models.is_empty() {
                providers.push(json!({
                    "provider": "Codex",
                    "source": "~/.codex/models_cache.json",
                    "count": models.len(),
                    "models": models,
                }));
            }
        }
    }

    // 2. Claude Code (~/.claude/cache/model-catalog/*-cc*.json)
    let claude_dir = home.join(".claude/cache/model-catalog");
    if claude_dir.is_dir() {
        let mut best: Option<(i64, Value)> = None;
        if let Ok(entries) = fs::read_dir(&claude_dir) {
            for e in entries.flatten() {
                let fname = e.file_name().to_string_lossy().into_owned();
                if fname.ends_with("-cc.json") || fname.ends_with("-ccd.json") {
                    if let Some(d) = read_bounded_json(&e.path(), 4_000_000) {
                        let fetched = d["fetchedAt"].as_i64().unwrap_or(0);
                        if best.as_ref().map_or(true, |(bf, _)| fetched > *bf) {
                            best = Some((fetched, d));
                        }
                    }
                }
            }
        }
        if let Some((_, d)) = best {
            if let Some(arr) = d["catalog"]["config"]["models"].as_array() {
                let mut models = Vec::new();
                for m in arr {
                    let sec = m["section"].as_str().unwrap_or("");
                    if !matches!(sec, "main" | "overflow")
                        || m["disabled"].as_bool().unwrap_or(false)
                    {
                        continue;
                    }
                    let Some(id) = m["id"].as_str().and_then(safe_catalog_text) else {
                        continue;
                    };
                    let raw_name = m["name"].as_str().unwrap_or(&id);
                    let disp = safe_catalog_text(&format!(
                        "Claude {}",
                        raw_name.strip_prefix("Claude ").unwrap_or(raw_name)
                    ))
                    .unwrap_or_else(|| id.clone());
                    let efforts: Vec<String> = m["thinking"]["effort_options"]
                        .as_array()
                        .map(|eo| {
                            eo.iter()
                                .filter(|x| !x["disabled"].as_bool().unwrap_or(false))
                                .filter_map(|x| x["id"].as_str().and_then(safe_catalog_text))
                                .collect()
                        })
                        .filter(|v: &Vec<String>| !v.is_empty())
                        .unwrap_or_else(|| vec!["Default".to_string()]);
                    models.push(json!({
                        "name": disp,
                        "slug": id,
                        "efforts": efforts,
                        "context_window": m["runtime"]["max_input_tokens"].as_u64(),
                    }));
                }
                if !models.is_empty() {
                    providers.push(json!({
                        "provider": "Claude Code",
                        "source": "~/.claude/cache/model-catalog",
                        "count": models.len(),
                        "models": models,
                    }));
                }
            }
        }
    }

    // 3. Qwen Code (~/.qwen/settings.json)
    if let Some(d) = read_bounded_json(&home.join(".qwen/settings.json"), 4_000_000) {
        if let Some(mp) = d["modelProviders"].as_object() {
            let mut seen = HashSet::new();
            let mut models = Vec::new();
            for items in mp.values().filter_map(Value::as_array) {
                for c in items {
                    if let Some(ident) = c["id"].as_str().and_then(safe_catalog_text) {
                        if seen.insert(ident.clone()) {
                            models.push(json!({
                                "name": ident,
                                "slug": ident,
                                "efforts": ["Default"],
                                "context_window": c["generationConfig"]["contextWindowSize"].as_u64(),
                            }));
                        }
                    }
                }
            }
            if !models.is_empty() {
                providers.push(json!({
                    "provider": "Qwen Code",
                    "source": "~/.qwen/settings.json",
                    "count": models.len(),
                    "models": models,
                }));
            }
        }
    }

    // 4. Local Ollama manifests & live 127.0.0.1:11434 status
    let ollama_live = probe_local_ollama();
    let ollama_root = home.join(".ollama/models/manifests");
    let mut ollama_models = Vec::new();
    if ollama_root.is_dir() {
        for e in walkdir::WalkDir::new(&ollama_root)
            .max_depth(4)
            .follow_links(false)
            .into_iter()
            .flatten()
        {
            if e.file_type().is_file()
                && !e.file_name().to_string_lossy().starts_with('.')
            {
                if let Ok(rel) = e.path().strip_prefix(&ollama_root) {
                    let parts: Vec<String> = rel
                        .components()
                        .map(|c| c.as_os_str().to_string_lossy().into_owned())
                        .collect();
                    if parts.len() >= 3 {
                        let tag = parts.last().unwrap();
                        let model_name = &parts[parts.len() - 2];
                        let slug_raw = format!("{}:{}", model_name, tag);
                        if let Some(slug) = safe_catalog_text(&slug_raw) {
                            ollama_models.push(json!({
                                "name": slug,
                                "slug": slug,
                                "efforts": ["Local"],
                                "context_window": Value::Null,
                            }));
                        }
                    }
                }
            }
        }
    }
    if !ollama_models.is_empty() || ollama_live["running"].as_bool() == Some(true) {
        providers.push(json!({
            "provider": "Ollama (Local)",
            "source": if ollama_live["running"].as_bool() == Some(true) { "http://127.0.0.1:11434 (running)" } else { "~/.ollama/models (daemon stopped)" },
            "count": ollama_models.len(),
            "models": ollama_models,
        }));
    }

    json!({
        "checked_at": now_utc_z(),
        "ollama_daemon": ollama_live,
        "providers": providers,
    })
}

fn probe_local_ollama() -> Value {
    let addr: SocketAddr = "127.0.0.1:11434".parse().unwrap();
    let Ok(mut stream) = TcpStream::connect_timeout(&addr, Duration::from_millis(200)) else {
        return json!({"running": false});
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(300)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(200)));
    if stream
        .write_all(b"GET /api/version HTTP/1.1\r\nHost: 127.0.0.1:11434\r\nConnection: close\r\n\r\n")
        .is_err()
    {
        return json!({"running": false});
    }
    let mut resp = String::new();
    let _ = stream.read_to_string(&mut resp);
    let body = resp.split("\r\n\r\n").nth(1).unwrap_or("");
    let ver = serde_json::from_str::<Value>(body)
        .ok()
        .and_then(|v| v["version"].as_str().map(ToOwned::to_owned));
    json!({
        "running": ver.is_some(),
        "version": ver,
    })
}

/// Native macOS Finder folder chooser safe to call from any background worker thread via `/usr/bin/osascript`.
/// Passes prompt out-of-band via AppleScript `on run argv` (zero string interpolation / injection surface).
pub fn choose_folder_dialog(prompt: &str) -> AppResult<Option<PathBuf>> {
    let clean_prompt: String = prompt
        .chars()
        .filter(|&c| !c.is_control())
        .take(240)
        .collect();
    let out = Command::new("/usr/bin/osascript")
        .args([
            "-e",
            "on run argv",
            "-e",
            "POSIX path of (choose folder with prompt (item 1 of argv))",
            "-e",
            "end run",
            "--",
            &clean_prompt,
        ])
        .output()
        .map_err(|e| AppError::input(format!("Could not open macOS folder dialog: {}", e)))?;
    if !out.status.success() {
        let stderr = String::from_utf8_lossy(&out.stderr);
        if stderr.contains("-128") || stderr.to_lowercase().contains("canceled") {
            return Ok(None);
        }
        return Err(AppError::input(
            "Native folder dialog unavailable in headless mode; paste the folder path directly.",
        ));
    }
    let chosen = String::from_utf8_lossy(&out.stdout).trim().to_string();
    if chosen.is_empty() {
        Ok(None)
    } else {
        Ok(Some(PathBuf::from(chosen)))
    }
}

/// Native macOS Finder Save sheet safe to call from any background worker thread via `/usr/bin/osascript`.
/// Passes prompt and default filename out-of-band via AppleScript `on run argv` (zero string interpolation).
pub fn save_file_dialog(prompt: &str, default_name: &str) -> AppResult<Option<PathBuf>> {
    let clean_prompt: String = prompt
        .chars()
        .filter(|&c| !c.is_control())
        .take(240)
        .collect();
    let clean_name: String = default_name
        .chars()
        .filter(|&c| !c.is_control() && c != '/' && c != '\\' && c != ':')
        .take(180)
        .collect();
    let final_name = if clean_name.is_empty() {
        "export.txt".to_string()
    } else {
        clean_name
    };
    let out = Command::new("/usr/bin/osascript")
        .args([
            "-e",
            "on run argv",
            "-e",
            "POSIX path of (choose file name with prompt (item 1 of argv) default name (item 2 of argv))",
            "-e",
            "end run",
            "--",
            &clean_prompt,
            &final_name,
        ])
        .output()
        .map_err(|e| AppError::input(format!("Could not open macOS save dialog: {}", e)))?;
    if !out.status.success() {
        let stderr = String::from_utf8_lossy(&out.stderr);
        if stderr.contains("-128") || stderr.to_lowercase().contains("canceled") {
            return Ok(None);
        }
        return Err(AppError::input(
            "Native save dialog unavailable in headless mode.",
        ));
    }
    let chosen = String::from_utf8_lossy(&out.stdout).trim().to_string();
    if chosen.is_empty() {
        Ok(None)
    } else {
        Ok(Some(PathBuf::from(chosen)))
    }
}
