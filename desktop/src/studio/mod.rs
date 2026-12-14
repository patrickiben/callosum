use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::Mutex;

use chrono::Duration as ChronoDuration;
use regex::Regex;
use serde_json::{json, Value};

use crate::blind_eval::BlindEvalStore;
use crate::diagnostics::DESKTOP_BETWEENNESS_MAX_N;
use crate::lifecycle::LifecycleStore;
use crate::pushout::{
    check_run_trace, marks_path,
};
use crate::require;
use crate::stage1::Stage1Store;
use crate::util::{
    atomic_write, canonical_sha256, casefold, clean_json_str, clean_str,
    ensure_private_dir, nfc, now_iso, read_json_or, save_json_pretty,
    sha256_bytes, today_iso, uid_hex8, AppError, AppResult,
};
use crate::vault::{
    build_vault, markdown_files, note_facts, rel_posix, require_clean_folder, safe_title,
    split_frontmatter, strip_fenced_code, strip_wikilinks,
};

pub fn research_benchmark() -> Vec<(&'static str, Vec<(&'static str, &'static str)>)> {
    vec![
        (
            "Topology & Community Structure",
            vec![
                ("Articulation cuts", "---\narea: structural-topology\nyear: 2025\nlayer: anchor\n---\nCut vertices whose removal splits a connected component into disjoint biconnected blocks. Separates peripheral trees from cyclic cores alongside [[Spanning forests]] and [[Null configuration models]]."),
                ("Null configuration models", "---\narea: statistical-networks\nyear: 2024\nlayer: anchor\n---\nDegree-sequence reference ensembles preserving vertex degrees while randomizing stub pairings. Benchmarks [[Degree correction]], [[Modularity limits]], and [[Held-out link validation]]."),
                ("Held-out link validation", "---\narea: inference\nyear: 2025\nlayer: anchor\n---\nCross-validated edge masking where structural predictors are recomputed inside each training fold without leaking held-out adjacency into [[Resource allocation]] or [[BIC model selection]]."),
                ("Simplicial filtrations", "---\narea: algebraic-topology\nyear: 2024\nlayer: theory\n---\nNested flag complexes ordered by descending pairwise similarity thresholds so stronger ties enter first. Tracks component merges via [[Spanning forests]] and loop births in [[Cycle persistence]]."),
                ("Cycle persistence", "---\narea: algebraic-topology\nyear: 2025\nlayer: theory\n---\nOne-dimensional H1 intervals over F2 extracted by reducing triangle boundaries against non-tree chords. Quantified across filtrations by [[Bottleneck stability]] and [[Simplicial filtrations]]."),
                ("Spanning forests", "---\narea: graph-algorithms\nyear: 2023\nlayer: theory\n---\nMaximal acyclic subgraphs providing canonical basis coordinates for fundamental cycles. Connects [[Simplicial filtrations]] to [[Cycle persistence]] and [[Articulation cuts]]."),
                ("Bottleneck stability", "---\narea: algebraic-topology\nyear: 2025\nlayer: metric\n---\nSupremum norm matching distance between persistence barcodes with diagonal unmatched cost (d - b)/2. Evaluated before and after [[Mean-centered thresholds]] on [[Cycle persistence]]."),
                ("Mean-centered thresholds", "---\narea: calibration\nyear: 2025\nlayer: metric\n---\nTranslating each similarity matrix by its own mean dyad weight so baseline scale shifts do not dominate [[Bottleneck stability]]."),
                ("Stochastic block models", "---\narea: statistical-networks\nyear: 2024\nlayer: model\n---\nLatent group partitions governing Poisson edge rates between vertex classes. Refined for heterogeneous hubs by [[Degree correction]] and scored via [[BIC model selection]]."),
                ("Degree correction", "---\narea: statistical-networks\nyear: 2024\nlayer: model\n---\nVertex propensity parameters separating degree heterogeneity from block affinity in [[Stochastic block models]] relative to [[Null configuration models]]."),
                ("Modularity limits", "---\narea: statistical-networks\nyear: 2023\nlayer: limit\n---\nResolution threshold below which small dense subgraphs coalesce under [[Null configuration models]] unless tested against explicit [[Stochastic block models]]."),
                ("BIC model selection", "---\narea: inference\nyear: 2025\nlayer: metric\n---\nPenalized likelihood -2 log L + p ln N charging for block matrix and vertex parameters in [[Stochastic block models]] alongside [[Held-out link validation]]."),
                ("Resource allocation", "---\narea: link-prediction\nyear: 2024\nlayer: score\n---\nTwo-hop structural index summing inverse intermediary degrees 1/k_u over common neighbors. Discounts hubs more sharply than Adamic-Adar and couples to [[Triadic closure]] and [[Articulation cuts]]."),
                ("Triadic closure", "---\narea: structural-topology\nyear: 2023\nlayer: score\n---\nOpen two-path completion measured by local clustering and global transitivity ratios. Informs [[Resource allocation]] and [[Held-out link validation]]."),
            ],
        ),
        (
            "Contagion & Directed Spillover",
            vec![
                ("Articulation cuts", "---\narea: network-contagion\nyear: 2025\nlayer: anchor\n---\nSingle-vertex bottlenecks where node removal isolates downstream compartments and halts cascade arrival. Governs [[Bridge bottlenecks]] and optimal [[Seeding schedules]]."),
                ("Null configuration models", "---\narea: network-contagion\nyear: 2024\nlayer: anchor\n---\nIn-degree and out-degree matched ensembles separating directional asymmetry from raw hub connectivity in [[Out-degree dilution]] and [[Asymmetric cascades]]."),
                ("Held-out link validation", "---\narea: causal-critique\nyear: 2025\nlayer: anchor\n---\nOut-of-sample dyad recovery auditing whether inferred pathways reflect observed topology or [[Observational confounding]] during [[Source identification]]."),
                ("Variance decomposition", "---\narea: econometrics-spillover\nyear: 2024\nlayer: operator\n---\nNormalized forecast-error shares accumulated across powers h = 0..9 of the row-scaled transition matrix. Summarizes static network connectedness alongside [[Impulse horizons]] and [[Directional net balance]]."),
                ("Impulse horizons", "---\narea: econometrics-spillover\nyear: 2024\nlayer: operator\n---\nCumulative absolute off-diagonal responses summed through step h = 15 from unit innovations. Tracks attenuation under [[Out-degree dilution]] and [[Variance decomposition]]."),
                ("Directional net balance", "---\narea: econometrics-spillover\nyear: 2025\nlayer: metric\n---\nOutgoing minus incoming spillover percentages summing identically to zero across the vertex set. Flips sign under arc reversal in [[Asymmetric cascades]] and [[Variance decomposition]]."),
                ("Asymmetric cascades", "---\narea: network-contagion\nyear: 2025\nlayer: dynamics\n---\nOrientation-dependent propagation where reversing directed arcs exchanges net broadcasters and absorbers. Tested against [[Null configuration models]] and [[Directional net balance]]."),
                ("Out-degree dilution", "---\narea: network-contagion\nyear: 2024\nlayer: dynamics\n---\nEqual division of outgoing weight alpha / k_out attenuating per-target shock arrival from broad hubs. Shapes [[Impulse horizons]] and [[Asymmetric cascades]]."),
                ("Graph burning", "---\narea: discrete-diffusion\nyear: 2024\nlayer: covering\n---\nMinimum discrete rounds b(G) to cover every vertex by igniting one new source per step while active fires advance one hop. Equivalent to [[Radius ball covers]] and schedules in [[Seeding schedules]]."),
                ("Radius ball covers", "---\narea: discrete-diffusion\nyear: 2024\nlayer: covering\n---\nExact covering formulation of [[Graph burning]] using metric balls of decreasing radii k-1 down to 0 across [[Bridge bottlenecks]]."),
                ("Seeding schedules", "---\narea: discrete-diffusion\nyear: 2025\nlayer: covering\n---\nOrdered source sequences balancing central connectors against isolated components across [[Articulation cuts]] and [[Graph burning]]."),
                ("Bridge bottlenecks", "---\narea: network-contagion\nyear: 2023\nlayer: topology\n---\nCut edges delaying contagion transit between weakly coupled modules near [[Articulation cuts]] and [[Threshold percolation]]."),
                ("Threshold percolation", "---\narea: network-contagion\nyear: 2023\nlayer: dynamics\n---\nComplex contagion rule requiring multiple active neighbors before state adoption, stalling at [[Bridge bottlenecks]] despite high global density."),
                ("Observational confounding", "---\narea: causal-critique\nyear: 2025\nlayer: limit\n---\nHomophily and latent common exposures mimicking directed contagion in static cross-sectional graphs. Limits [[Source identification]] and [[Held-out link validation]]."),
                ("Source identification", "---\narea: causal-critique\nyear: 2025\nlayer: limit\n---\nSeparating genuine ignition origins from high-centrality early relays under [[Observational confounding]] and [[Seeding schedules]]."),
            ],
        ),
    ]
}

pub struct DesktopStudio {
    pub root: PathBuf,
    library: PathBuf,
    pins: PathBuf,
    forecasts: PathBuf,
    recent: PathBuf,
    stage1: Stage1Store,
    blind: BlindEvalStore,
    lifecycle: LifecycleStore,
    lock: Mutex<()>,
    last_analyzed: Mutex<HashMap<(String, String), Value>>,
}

impl DesktopStudio {
    pub fn open(root: &Path) -> AppResult<Self> {
        ensure_private_dir(root)?;
        let resolved = fs::canonicalize(root)?;
        Ok(Self {
            library: resolved.join("library.json"),
            pins: resolved.join("saved.json"),
            forecasts: resolved.join("forecasts.json"),
            recent: resolved.join("last-pair.json"),
            stage1: Stage1Store::new(&resolved)?,
            blind: BlindEvalStore::new(&resolved)?,
            lifecycle: LifecycleStore::new(&resolved)?,
            root: resolved,
            lock: Mutex::new(()),
            last_analyzed: Mutex::new(HashMap::new()),
        })
    }

    fn stage1_lookup(&self, qid: &str) -> Option<Value> {
        self.stage1.get(qid).ok()
    }

    pub fn state(&self) -> AppResult<Value> {
        let rows = read_json_or(&self.library, json!([]))?;
        let mut out = Vec::new();
        let mut hidden = Vec::new();
        if let Some(arr) = rows.as_array() {
            for b in arr {
                if b["archived"].as_bool().unwrap_or(false) {
                    hidden.push(b.clone());
                    continue;
                }
                let p = Path::new(b["root"].as_str().unwrap_or(""));
                let (avail, count) =
                    match require_clean_folder(p).and_then(|c| markdown_files(&c)) {
                        Ok(v) => (true, v.len()),
                        Err(_) => (false, 0),
                    };
                let mut item = b.clone();
                if let Some(obj) = item.as_object_mut() {
                    obj.insert("available".to_string(), json!(avail));
                    obj.insert("count".to_string(), json!(count));
                }
                out.push(item);
            }
        }
        Ok(json!({
            "desktop": true,
            "engine": format!("Rust {} · {} Rayon threads", env!("CARGO_PKG_VERSION"), rayon::current_num_threads()),
            "betweenness_cap": DESKTOP_BETWEENNESS_MAX_N,
            "brains": out,
            "archived": hidden,
            "questions": self.stage1.index()?,
            "saved": read_json_or(&self.pins, json!([]))?,
            "forecasts": read_json_or(&self.forecasts, json!([]))?,
            "blind_sessions": self.blind.list_sessions()?,
            "lifecycle_projects": self.lifecycle.list_projects(&|qid| self.stage1_lookup(qid))?,
            "today": today_iso(),
            "last": read_json_or(&self.recent, json!([]))?,
            "location": self.root.to_string_lossy(),
        }))
    }

    fn get_vault(&self, key: &str) -> AppResult<Value> {
        let rows = read_json_or(&self.library, json!([]))?;
        if let Some(arr) = rows.as_array() {
            for item in arr {
                if item["id"].as_str() == Some(key) {
                    return Ok(item.clone());
                }
            }
        }
        Err(AppError::input("Choose a map from your library."))
    }

    fn register_vault(&self, name: &str, path: &Path, kind: &str) -> AppResult<Value> {
        let resolved = require_clean_folder(path)?;
        let mut existing = read_json_or(&self.library, json!([]))?
            .as_array()
            .cloned()
            .unwrap_or_default();
        if kind == "linked" {
            require!(
                !resolved.starts_with(&self.root) && !self.root.starts_with(&resolved),
                "Choose just the notes folder, outside Callosum’s private storage."
            );
            let files = markdown_files(&resolved)?;
            require!(
                !files.is_empty(),
                "Select a folder containing Markdown (.md) notes."
            );
        }
        let resolved_str = resolved.to_string_lossy().into_owned();
        if let Some(idx) = existing
            .iter()
            .position(|b| b["root"].as_str() == Some(resolved_str.as_str()))
        {
            if existing[idx]["archived"].as_bool().unwrap_or(false) {
                existing[idx]["archived"] = json!(false);
                save_json_pretty(&self.library, &Value::Array(existing.clone()))?;
            }
            return Ok(existing[idx].clone());
        }
        let clean_n = clean_str(name, 120)?.trim().to_string();
        let final_name = if clean_n.is_empty() {
            resolved
                .file_name()
                .and_then(|s| s.to_str())
                .unwrap_or("Vault")
                .to_string()
        } else {
            clean_n
        };
        let entry = json!({
            "id": uid_hex8(),
            "name": final_name,
            "root": resolved_str,
            "kind": kind,
            "editable": kind != "linked",
            "created": now_iso(),
        });
        existing.push(entry.clone());
        save_json_pretty(&self.library, &Value::Array(existing))?;
        Ok(entry)
    }

    fn create_vault(&self, name: &str, notes: &[Value], kind: &str) -> AppResult<Value> {
        let clean_n = clean_str(name, 120)?.trim().to_string();
        require!(!clean_n.is_empty(), "Give your map a name.");
        require!(!notes.is_empty(), "Add at least one note.");
        let mut data: BTreeMap<String, (String, String)> = BTreeMap::new();
        for n in notes {
            let title = safe_title(n["title"].as_str().unwrap_or(""))?;
            let cf = casefold(&title);
            require!(
                !data.contains_key(&cf),
                "Two notes have the title “{}”. Give them distinct names.",
                title
            );
            let body = clean_json_str(n.get("body"), 2_000_000)?;
            data.insert(cf, (title, body));
        }
        let path = self.root.join("brains").join(uid_hex8());
        fs::create_dir_all(&path)?;
        for (title, body) in data.values() {
            atomic_write(&path.join(format!("{}.md", title)), body.as_bytes())?;
        }
        self.register_vault(&clean_n, &path, kind)
    }

    fn map_view(&self, key: &str) -> AppResult<Value> {
        let item = self.get_vault(key)?;
        let root = require_clean_folder(Path::new(item["root"].as_str().unwrap_or("")))?;
        let built = build_vault(&root)?;
        let note_keys: Vec<String> = built
            .nodes
            .iter()
            .filter(|(_, n)| n.kind == "note")
            .map(|(k, _)| k.clone())
            .collect();
        let idx: HashMap<&str, usize> = note_keys
            .iter()
            .enumerate()
            .map(|(i, k)| (k.as_str(), i))
            .collect();
        let tips = note_facts(&root, &built.nodes);
        let notes: Vec<Value> = note_keys
            .iter()
            .map(|k| {
                json!({
                    "title": built.nodes[k].label,
                    "file": &k[5..],
                    "text": tips.get(k).map(|f| f.x.as_str()).unwrap_or(""),
                })
            })
            .collect();
        let edges: Vec<Value> = built
            .edges
            .iter()
            .filter_map(|(x, y, kind)| {
                if kind != "links_to" || x == y {
                    return None;
                }
                Some(json!([*idx.get(x.as_str())?, *idx.get(y.as_str())?]))
            })
            .collect();
        Ok(json!({"notes": notes, "edges": edges}))
    }

    fn note_op(&self, data: &Value, write: bool) -> AppResult<Value> {
        let b = self.get_vault(data["id"].as_str().unwrap_or(""))?;
        if write && b["kind"].as_str() == Some("linked") {
            return Err(AppError::input(
                "Linked folders are read-only. Make an editable copy first to modify notes.",
            ));
        }
        let root = require_clean_folder(Path::new(b["root"].as_str().unwrap_or("")))?;
        let current = data.get("file").and_then(Value::as_str).unwrap_or("");
        let f = if !current.is_empty() {
            let valid_files: HashSet<String> = markdown_files(&root)?
                .into_iter()
                .map(|p| nfc(&p.to_string_lossy()))
                .collect();
            let cand = root.join(current);
            let canon = fs::canonicalize(&cand)
                .map_err(|_| AppError::input("This note is no longer in the map."))?;
            require!(
                canon.starts_with(&root) && valid_files.contains(&nfc(&canon.to_string_lossy())),
                "This note is no longer in the map."
            );
            canon
        } else if write {
            let title = safe_title(data["title"].as_str().unwrap_or(""))?;
            let cand = root.join(format!("{}.md", title));
            require!(
                !cand.exists(),
                "This title is already in use. Edit the original note or use another title."
            );
            cand
        } else {
            return Err(AppError::input("Choose a note."));
        };

        let mut previous = if !current.is_empty() {
            fs::read(&f)?
        } else {
            Vec::new()
        };
        if write {
            if !current.is_empty() {
                let prev_hash = sha256_bytes(&previous);
                require!(
                    data.get("hash").and_then(Value::as_str) == Some(prev_hash.as_str()),
                    "This note changed on disk. Copy your edits and reopen it."
                );
                let arch = self
                    .root
                    .join("versions")
                    .join(b["id"].as_str().unwrap_or("v"))
                    .join(format!("{}.md", prev_hash));
                if !arch.exists() {
                    atomic_write(&arch, &previous)?;
                }
            }
            let body = clean_json_str(data.get("body"), 2_000_000)?;
            atomic_write(&f, body.as_bytes())?;
            previous = fs::read(&f)?;
        }
        let stem = f.file_stem().and_then(|s| s.to_str()).unwrap_or("");
        let rel = rel_posix(&root, &f);
        Ok(json!({
            "title": stem,
            "file": rel,
            "body": String::from_utf8_lossy(&previous),
            "hash": sha256_bytes(&previous),
        }))
    }

    fn mentions_op(
        &self,
        key: &str,
        selection: Option<&[Value]>,
        expected: Option<&str>,
    ) -> AppResult<Value> {
        let item = self.get_vault(key)?;
        require!(
            item["kind"].as_str() != Some("linked"),
            "Make an editable copy to add links."
        );
        let root = require_clean_folder(Path::new(item["root"].as_str().unwrap_or("")))?;
        let graph = self.map_view(key)?;
        let notes = graph["notes"].as_array().unwrap();
        let titles: Vec<String> = notes
            .iter()
            .map(|n| {
                Path::new(n["file"].as_str().unwrap_or(""))
                    .file_stem()
                    .and_then(|s| s.to_str())
                    .unwrap_or("")
                    .to_string()
            })
            .collect();
        let mut names: HashMap<String, Vec<usize>> = HashMap::new();
        for (i, t) in titles.iter().enumerate() {
            if t.chars().count() >= 3 {
                names.entry(casefold(t)).or_default().push(i);
            }
        }
        let unique: HashMap<String, usize> = names
            .into_iter()
            .filter_map(|(k, v)| (v.len() == 1).then(|| (k, v[0])))
            .collect();
        let mut words: Vec<String> = unique.values().map(|&i| titles[i].clone()).collect();
        words.sort_by(|a, b| b.len().cmp(&a.len()).then_with(|| a.cmp(b)));
        if words.is_empty() {
            return Ok(json!({"rows": []}));
        }
        require!(
            words.len() <= 3000,
            "Use a smaller selection for title suggestions (up to 3,000 titles)."
        );
        let pattern = format!(
            r"(?i)\b(?:{})\b",
            words
                .iter()
                .map(|w| regex::escape(w))
                .collect::<Vec<_>>()
                .join("|")
        );
        let matcher = Regex::new(&pattern).map_err(|e| AppError::internal(e.to_string()))?;
        let mut existing_pairs: HashSet<(usize, usize)> = graph["edges"]
            .as_array()
            .unwrap()
            .iter()
            .filter_map(|e| Some((e[0].as_u64()? as usize, e[1].as_u64()? as usize)))
            .collect();

        let mut rows = Vec::new();
        let mut versions = Vec::with_capacity(notes.len());
        for (i, n) in notes.iter().enumerate() {
            let raw = fs::read(root.join(n["file"].as_str().unwrap_or("")))?;
            versions.push(sha256_bytes(&raw));
            let (_, body) = split_frontmatter(&String::from_utf8_lossy(&raw));
            let piece = strip_wikilinks(&strip_fenced_code(&body));
            for m in matcher.find_iter(&piece) {
                let Some(&j) = unique.get(&casefold(m.as_str())) else {
                    continue;
                };
                if i == j || !existing_pairs.insert((i, j)) {
                    continue;
                }
                let left: String = piece[..m.start()]
                    .chars()
                    .rev()
                    .take(76)
                    .collect::<Vec<_>>()
                    .into_iter()
                    .rev()
                    .collect();
                let right: String = piece[m.end()..].chars().take(76).collect();
                rows.push(json!({
                    "i": i,
                    "j": j,
                    "source": titles[i],
                    "target": titles[j],
                    "left": left,
                    "word": m.as_str(),
                    "right": right,
                }));
                if rows.len() >= 81 {
                    break;
                }
            }
            if rows.len() >= 81 {
                break;
            }
        }
        let revision = canonical_sha256(&json!([titles, versions, rows]))?;
        let Some(sel) = selection else {
            let more = rows.len() > 80;
            rows.truncate(80);
            return Ok(json!({"rows": rows, "more": more, "revision": revision}));
        };
        require!(
            expected == Some(revision.as_str()),
            "These notes changed. Find links again before adding them."
        );
        let cap = rows.len().min(80);
        require!(!sel.is_empty(), "Choose at least one suggestion.");
        let mut indices = Vec::new();
        for x in sel {
            let ix = x
                .as_u64()
                .ok_or_else(|| AppError::input("Choose at least one suggestion."))?
                as usize;
            require!(ix < cap, "Choose at least one suggestion.");
            indices.push(ix);
        }
        indices.sort_unstable();
        indices.dedup();
        let mut chosen: BTreeMap<usize, Vec<String>> = BTreeMap::new();
        for &ix in &indices {
            let tgt = rows[ix]["target"].as_str().unwrap_or("");
            chosen
                .entry(rows[ix]["i"].as_u64().unwrap() as usize)
                .or_default()
                .push(format!("[[{}]]", tgt));
        }
        for (i, links) in chosen {
            let draft = self.note_op(
                &json!({"id": key, "file": notes[i]["file"]}),
                false,
            )?;
            require!(
                draft["hash"].as_str() == Some(versions[i].as_str()),
                "These notes changed. Find links again."
            );
            let new_body = format!(
                "{}\n\n{}\n",
                draft["body"].as_str().unwrap_or(""),
                links.join(" ")
            );
            self.note_op(
                &json!({
                    "id": key,
                    "file": draft["file"],
                    "hash": draft["hash"],
                    "body": new_body,
                }),
                true,
            )?;
        }
        Ok(json!({"added": indices.len()}))
    }

    fn pair_paths(&self, data: &Value) -> AppResult<(PathBuf, PathBuf, PathBuf, Value, Value)> {
        let ia = self.get_vault(data["a"].as_str().unwrap_or(""))?;
        let ib = self.get_vault(data["b"].as_str().unwrap_or(""))?;
        let ra = require_clean_folder(Path::new(ia["root"].as_str().unwrap_or("")))?;
        let rb = require_clean_folder(Path::new(ib["root"].as_str().unwrap_or("")))?;
        require!(
            ra != rb && !ra.starts_with(&rb) && !rb.starts_with(&ra),
            "Choose two separate folders without overlap."
        );
        let mut ids = [
            ia["id"].as_str().unwrap_or("").to_string(),
            ib["id"].as_str().unwrap_or("").to_string(),
        ];
        ids.sort();
        let home = self
            .root
            .join("comparisons")
            .join(format!("{}-{}", ids[0], ids[1]));
        Ok((home, ra, rb, ia, ib))
    }

    fn verify_pair_inputs(
        &self,
        home: &Path,
        file: &str,
        ra: &Path,
        rb: &Path,
    ) -> AppResult<()> {
        let _ = require_clean_folder(ra)?;
        let _ = require_clean_folder(rb)?;
        let snap = home.join("out").join(format!("{}.decisions", file));
        let mp = marks_path(home, ra, rb);
        let cur_marks = if mp.is_file() {
            sha256_bytes(&fs::read(&mp)?)
        } else {
            "empty".to_string()
        };
        let snap_ok = snap.is_file() && fs::read_to_string(&snap).unwrap_or_default() == cur_marks;
        let trace_ok = check_run_trace(home, &format!("out/{}", file))["holds"]
            .as_bool()
            .unwrap_or(false);
        require!(
            file.starts_with("vault_blend_")
                && file.ends_with("_counts.json")
                && snap_ok
                && trace_ok,
            "The inputs changed on disk. Refresh this comparison first."
        );
        Ok(())
    }

    fn next_unique_stamp(home: &Path) -> String {
        let mut base = chrono::Utc::now();
        loop {
            let s = base.format("%Y%m%dT%H%M%SZ").to_string();
            let conflict = fs::read_dir(home.join("out"))
                .ok()
                .is_some_and(|mut it| {
                    it.any(|e| {
                        e.ok()
                            .is_some_and(|x| x.file_name().to_string_lossy().contains(&s))
                    })
                });
            if !conflict {
                return s;
            }
            base += ChronoDuration::seconds(1);
        }
    }

}

mod analysis;
mod backup;
mod dispatch;
mod dispatch_research;
