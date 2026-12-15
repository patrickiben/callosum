"""Standalone workspace controller for Callosum · Research.

Extends toolkit_app/studio.Studio without modifying any original Callosum files.
Provides a realistic two-vault network-science research benchmark, exact single-vault diagnostics,
two-snapshot SHA-256 diffing, BibTeX/RIS/GraphML/JSON-LD/CSV/LaTeX I/O, Rule B within-vault null
calibration, corpus-ablation topology/spillover studies, strictly blinded pair evaluation,
and verifiable SHA-256 provenance manifests.
"""

import hashlib
import json
from pathlib import Path

import graph_diagnostics as gd
import lifecycle_store as lc
import records
from records import clean, digest, now, read, save, uid
import research_analysis as ra
import research_io as rio
import research_repro as rrepro
import studio

RESEARCH_BENCHMARK = [
    (
        "Topology & Community Structure",
        {
            "Articulation cuts": (
                "---\narea: structural-topology\nyear: 2025\nlayer: anchor\n---\n"
                "Cut vertices whose removal splits a connected component into disjoint biconnected blocks. "
                "Separates peripheral trees from cyclic cores alongside [[Spanning forests]] and [[Null configuration models]]."
            ),
            "Null configuration models": (
                "---\narea: statistical-networks\nyear: 2024\nlayer: anchor\n---\n"
                "Degree-sequence reference ensembles preserving vertex degrees while randomizing stub pairings. "
                "Benchmarks [[Degree correction]], [[Modularity limits]], and [[Held-out link validation]]."
            ),
            "Held-out link validation": (
                "---\narea: inference\nyear: 2025\nlayer: anchor\n---\n"
                "Cross-validated edge masking where structural predictors are recomputed inside each training fold "
                "without leaking held-out adjacency into [[Resource allocation]] or [[BIC model selection]]."
            ),
            "Simplicial filtrations": (
                "---\narea: algebraic-topology\nyear: 2024\nlayer: theory\n---\n"
                "Nested flag complexes ordered by descending pairwise similarity thresholds so stronger ties enter first. "
                "Tracks component merges via [[Spanning forests]] and loop births in [[Cycle persistence]]."
            ),
            "Cycle persistence": (
                "---\narea: algebraic-topology\nyear: 2025\nlayer: theory\n---\n"
                "One-dimensional H1 intervals over F2 extracted by reducing triangle boundaries against non-tree chords. "
                "Quantified across filtrations by [[Bottleneck stability]] and [[Simplicial filtrations]]."
            ),
            "Spanning forests": (
                "---\narea: graph-algorithms\nyear: 2023\nlayer: theory\n---\n"
                "Maximal acyclic subgraphs providing canonical basis coordinates for fundamental cycles. "
                "Connects [[Simplicial filtrations]] to [[Cycle persistence]] and [[Articulation cuts]]."
            ),
            "Bottleneck stability": (
                "---\narea: algebraic-topology\nyear: 2025\nlayer: metric\n---\n"
                "Supremum norm matching distance between persistence barcodes with diagonal unmatched cost (d - b)/2. "
                "Evaluated before and after [[Mean-centered thresholds]] on [[Cycle persistence]]."
            ),
            "Mean-centered thresholds": (
                "---\narea: calibration\nyear: 2025\nlayer: metric\n---\n"
                "Translating each similarity matrix by its own mean dyad weight so baseline scale shifts do not "
                "dominate [[Bottleneck stability]]."
            ),
            "Stochastic block models": (
                "---\narea: statistical-networks\nyear: 2024\nlayer: model\n---\n"
                "Latent group partitions governing Poisson edge rates between vertex classes. "
                "Refined for heterogeneous hubs by [[Degree correction]] and scored via [[BIC model selection]]."
            ),
            "Degree correction": (
                "---\narea: statistical-networks\nyear: 2024\nlayer: model\n---\n"
                "Vertex propensity parameters separating degree heterogeneity from block affinity in [[Stochastic block models]] "
                "relative to [[Null configuration models]]."
            ),
            "Modularity limits": (
                "---\narea: statistical-networks\nyear: 2023\nlayer: limit\n---\n"
                "Resolution threshold below which small dense subgraphs coalesce under [[Null configuration models]] "
                "unless tested against explicit [[Stochastic block models]]."
            ),
            "BIC model selection": (
                "---\narea: inference\nyear: 2025\nlayer: metric\n---\n"
                "Penalized likelihood -2 log L + p ln N charging for block matrix and vertex parameters in "
                "[[Stochastic block models]] alongside [[Held-out link validation]]."
            ),
            "Resource allocation": (
                "---\narea: link-prediction\nyear: 2024\nlayer: score\n---\n"
                "Two-hop structural index summing inverse intermediary degrees 1/k_u over common neighbors. "
                "Discounts hubs more sharply than Adamic-Adar and couples to [[Triadic closure]] and [[Articulation cuts]]."
            ),
            "Triadic closure": (
                "---\narea: structural-topology\nyear: 2023\nlayer: score\n---\n"
                "Open two-path completion measured by local clustering and global transitivity ratios. "
                "Informs [[Resource allocation]] and [[Held-out link validation]]."
            ),
        },
    ),
    (
        "Contagion & Directed Spillover",
        {
            "Articulation cuts": (
                "---\narea: network-contagion\nyear: 2025\nlayer: anchor\n---\n"
                "Single-vertex bottlenecks where node removal isolates downstream compartments and halts cascade arrival. "
                "Governs [[Bridge bottlenecks]] and optimal [[Seeding schedules]]."
            ),
            "Null configuration models": (
                "---\narea: network-contagion\nyear: 2024\nlayer: anchor\n---\n"
                "In-degree and out-degree matched ensembles separating directional asymmetry from raw hub connectivity "
                "in [[Out-degree dilution]] and [[Asymmetric cascades]]."
            ),
            "Held-out link validation": (
                "---\narea: causal-critique\nyear: 2025\nlayer: anchor\n---\n"
                "Out-of-sample dyad recovery auditing whether inferred pathways reflect observed topology or "
                "[[Observational confounding]] during [[Source identification]]."
            ),
            "Variance decomposition": (
                "---\narea: econometrics-spillover\nyear: 2024\nlayer: operator\n---\n"
                "Normalized forecast-error shares accumulated across powers h = 0..9 of the row-scaled transition matrix. "
                "Summarizes static network connectedness alongside [[Impulse horizons]] and [[Directional net balance]]."
            ),
            "Impulse horizons": (
                "---\narea: econometrics-spillover\nyear: 2024\nlayer: operator\n---\n"
                "Cumulative absolute off-diagonal responses summed through step h = 15 from unit innovations. "
                "Tracks attenuation under [[Out-degree dilution]] and [[Variance decomposition]]."
            ),
            "Directional net balance": (
                "---\narea: econometrics-spillover\nyear: 2025\nlayer: metric\n---\n"
                "Outgoing minus incoming spillover percentages summing identically to zero across the vertex set. "
                "Flips sign under arc reversal in [[Asymmetric cascades]] and [[Variance decomposition]]."
            ),
            "Asymmetric cascades": (
                "---\narea: network-contagion\nyear: 2025\nlayer: dynamics\n---\n"
                "Orientation-dependent propagation where reversing directed arcs exchanges net broadcasters and absorbers. "
                "Tested against [[Null configuration models]] and [[Directional net balance]]."
            ),
            "Out-degree dilution": (
                "---\narea: network-contagion\nyear: 2024\nlayer: dynamics\n---\n"
                "Equal division of outgoing weight alpha / k_out attenuating per-target shock arrival from broad hubs. "
                "Shapes [[Impulse horizons]] and [[Asymmetric cascades]]."
            ),
            "Graph burning": (
                "---\narea: discrete-diffusion\nyear: 2024\nlayer: covering\n---\n"
                "Minimum discrete rounds b(G) to cover every vertex by igniting one new source per step while active fires "
                "advance one hop. Equivalent to [[Radius ball covers]] and schedules in [[Seeding schedules]]."
            ),
            "Radius ball covers": (
                "---\narea: discrete-diffusion\nyear: 2024\nlayer: covering\n---\n"
                "Exact covering formulation of [[Graph burning]] using metric balls of decreasing radii k-1 down to 0 "
                "across [[Bridge bottlenecks]]."
            ),
            "Seeding schedules": (
                "---\narea: discrete-diffusion\nyear: 2025\nlayer: covering\n---\n"
                "Ordered source sequences balancing central connectors against isolated components across [[Articulation cuts]] "
                "and [[Graph burning]]."
            ),
            "Bridge bottlenecks": (
                "---\narea: network-contagion\nyear: 2023\nlayer: topology\n---\n"
                "Cut edges delaying contagion transit between weakly coupled modules near [[Articulation cuts]] "
                "and [[Threshold percolation]]."
            ),
            "Threshold percolation": (
                "---\narea: network-contagion\nyear: 2023\nlayer: dynamics\n---\n"
                "Complex contagion rule requiring multiple active neighbors before state adoption, stalling at "
                "[[Bridge bottlenecks]] despite high global density."
            ),
            "Observational confounding": (
                "---\narea: causal-critique\nyear: 2025\nlayer: limit\n---\n"
                "Homophily and latent common exposures mimicking directed contagion in static cross-sectional graphs. "
                "Limits [[Source identification]] and [[Held-out link validation]]."
            ),
            "Source identification": (
                "---\narea: causal-critique\nyear: 2025\nlayer: limit\n---\n"
                "Separating genuine ignition origins from high-centrality early relays under [[Observational confounding]] "
                "and [[Seeding schedules]]."
            ),
        },
    ),
]


class ResearchStudio(studio.Studio):
    """Workspace service for Callosum · Research."""

    def __init__(self, root):
        super().__init__(root)
        self.blind = ra.BlindEvalStore(self.root)
        self.lifecycle = lc.LifecycleStore(self.root, stage1_reader=self._read_stage1_question)
        self._last_analyzed = {}

    def _read_stage1_question(self, qid):
        try:
            return self.action("get-question", {"id": qid}, None)
        except Exception:
            return None

    def folder(self, item):
        return Path(item["root"])

    def state(self):
        st = super().state()
        st["blind_sessions"] = self.blind.list_sessions()
        st["lifecycle_projects"] = self.lifecycle.list_projects()
        return st

    def build_provenance_trace(self, kind, vaults_meta, parameters, canonical_payload, marks_sha256=None):
        """Construct an immutable reproducibility trace with code lock, input/marks digests, and canonical output SHA-256."""
        payload_bytes = rrepro.canonical_json_bytes(canonical_payload)
        payload_sha = hashlib.sha256(payload_bytes).hexdigest()
        inputs = []
        for vm in vaults_meta:
            root = self.folder(vm)
            fp = gd.vault_fingerprint(root)
            inputs.append(
                dict(
                    id=vm["id"],
                    name=vm["name"],
                    kind=vm["kind"],
                    tree_sha256=fp["tree_sha256"],
                    files=fp["files"],
                    bytes=fp["bytes"],
                )
            )
        manifest = dict(
            schema=rrepro.TRACE_SCHEMA,
            kind=kind,
            written=now(),
            by="Callosum · Research",
            environment=rrepro.code_manifest(),
            inputs=inputs,
            parameters=parameters,
            marks_sha256=marks_sha256,
            result_sha256=payload_sha,
            result_bytes=len(payload_bytes),
        )
        manifest["trace_sha256"] = rrepro.canonical_sha256(manifest)
        return manifest

    def verify_trace_manifest(self, trace_doc, reexecute=True):
        """Verify envelope, code lock, vault trees, pair marks, AND re-execute from scratch against current workspace."""
        if not isinstance(trace_doc, dict) or trace_doc.get("schema") != rrepro.TRACE_SCHEMA:
            raise ValueError("Choose a valid Callosum .trace.json manifest (schema callosum-trace/1).")
        check_copy = {k: v for k, v in trace_doc.items() if k != "trace_sha256"}
        expected_trace_sha = rrepro.canonical_sha256(check_copy)
        findings = []
        manifest_ok = trace_doc.get("trace_sha256") == expected_trace_sha
        if not manifest_ok:
            findings.append("Trace manifest SHA-256 does not match its fields (file was edited after export).")

        cur_env = rrepro.code_manifest()
        code_holds, code_findings = rrepro.compare_code_manifests(trace_doc.get("environment"), cur_env)
        findings.extend(code_findings)

        raw_inputs = trace_doc.get("inputs")
        if not isinstance(raw_inputs, list) or not raw_inputs:
            findings.append("Trace manifest contains no input vault records to verify.")
            raw_inputs = []

        rows = {r["id"]: r for r in read(self.library, [])}
        name_buckets = {}
        for r in rows.values():
            if not r.get("archived"):
                name_buckets.setdefault(r["name"], []).append(r)
        input_checks = []
        matched_items = []
        inputs_ok = bool(raw_inputs)
        for inp in raw_inputs:
            if not isinstance(inp, dict):
                inputs_ok = False
                findings.append("Malformed input entry in trace manifest.")
                continue
            item = rows.get(inp.get("id"))
            if item is None:
                cands = name_buckets.get(inp.get("name"), [])
                if len(cands) == 1:
                    item = cands[0]
                elif len(cands) > 1:
                    inputs_ok = False
                    findings.append(
                        f"Multiple active vaults share the name “{inp.get('name')}” and the original vault id is absent."
                    )
                    input_checks.append(dict(name=inp.get("name", "?"), status="ambiguous"))
                    continue
            if not item:
                inputs_ok = False
                findings.append(f"Input vault “{inp.get('name', inp.get('id', '?'))}” is absent from this workspace.")
                input_checks.append(dict(name=inp.get("name", "?"), status="missing"))
                continue
            try:
                fp = gd.vault_fingerprint(self.folder(item))
            except Exception as exc:
                inputs_ok = False
                findings.append(f"Input vault “{item['name']}” could not be read: {exc}")
                input_checks.append(dict(name=item["name"], status="unreadable"))
                continue
            matches = fp["tree_sha256"] == inp.get("tree_sha256")
            if not matches:
                inputs_ok = False
                findings.append(
                    f"Input vault “{item['name']}” changed since {trace_doc.get('written', 'export')} "
                    f"(expected {str(inp.get('tree_sha256'))[:12]}…, current {fp['tree_sha256'][:12]}…; "
                    f"files {inp.get('files')} -> {fp['files']})."
                )
            matched_items.append(item)
            input_checks.append(
                dict(
                    name=item["name"],
                    id=item["id"],
                    status="holds" if matches else "changed",
                    expected_sha256=inp.get("tree_sha256"),
                    current_sha256=fp["tree_sha256"],
                    expected_files=inp.get("files"),
                    current_files=fp["files"],
                )
            )

        canonical_marks = []
        if inputs_ok and len(matched_items) == 2 and trace_doc.get("marks_sha256") is not None:
            home, ra_p, rb_p = self.pair({"a": matched_items[0]["id"], "b": matched_items[1]["id"]})
            canonical_marks, cur_marks_sha = rrepro.canonical_marks_for_pair(home, ra_p, rb_p)
            if cur_marks_sha != trace_doc.get("marks_sha256"):
                inputs_ok = False
                findings.append(
                    "Pair pushout marks (vault_marks_*.jsonl) changed since export even though vault file trees matched."
                )

        reproduced = False
        recomputed_sha = None
        reexec_error = None
        kind = trace_doc.get("kind")
        if (
            reexecute
            and inputs_ok
            and len(matched_items) == len(raw_inputs)
            and kind in ("diagnostics", "vault-diff", "rule-b-calibration", "topology-and-spillover")
        ):
            try:
                recomputed = rrepro.reexecute_analysis(
                    kind,
                    [self.folder(it) for it in matched_items],
                    trace_doc.get("parameters") or {},
                    canonical_marks=canonical_marks,
                )
                recomputed_sha = rrepro.canonical_sha256(recomputed)
                reproduced = recomputed_sha == trace_doc.get("result_sha256")
                if not reproduced:
                    findings.append(
                        f"Re-executed output SHA-256 diverged (expected {str(trace_doc.get('result_sha256'))[:16]}…, "
                        f"recomputed {recomputed_sha[:16]}…)."
                    )
            except Exception as exc:
                reexec_error = str(exc)
                findings.append(f"Workspace re-execution failed: {exc}")

        fully = bool(manifest_ok and inputs_ok and reproduced)
        return dict(
            mode="trace",
            holds=fully and code_holds,
            fully_reproduced=fully,
            manifest_holds=manifest_ok,
            code_holds=code_holds,
            inputs_hold=inputs_ok,
            reproduced=reproduced,
            negative_controls=None,
            scope_table=rrepro.build_scope_table(inputs_ok, code_holds, reproduced, None),
            kind=kind,
            written=trace_doc.get("written"),
            parameters=trace_doc.get("parameters"),
            recorded_environment=trace_doc.get("environment"),
            current_environment=cur_env,
            result_sha256=trace_doc.get("result_sha256"),
            recorded_result_sha256=trace_doc.get("result_sha256"),
            recomputed_result_sha256=recomputed_sha,
            reexec_error=reexec_error,
            inputs=input_checks,
            findings=findings,
        )

    def build_capsule_for_request(self, data):
        """Construct a self-contained portable .repro.json capsule for any supported analysis."""
        kind = str(data.get("kind", "")).strip()
        if kind == "diagnostics":
            item = self.get(data["id"])
            res = gd.analyze_vault(self.folder(item), studio.ENGINE)
            canonical = rrepro.canonical_result_for(kind, res)
            return rrepro.build_repro_capsule(
                kind, [item], self.folder, {"betweenness_cap": gd.BETWEENNESS_MAX_N}, canonical
            )

        if kind == "vault-diff":
            ia, ib = self.get(data["a"]), self.get(data["b"])
            res = gd.diff_vaults(self.folder(ia), self.folder(ib), studio.ENGINE)
            canonical = rrepro.canonical_result_for(kind, res)
            return rrepro.build_repro_capsule(kind, [ia, ib], self.folder, {}, canonical)

        if kind == "rule-b-calibration":
            home, a_path, b_path = self.pair(data)
            ia, ib = self.get(data["a"]), self.get(data["b"])
            self.verify_inputs(home, data["file"], a_path, b_path)
            rate = float(data.get("rate", 0.05))
            res = ra.calibrate_rule_b(
                home,
                data["file"],
                a_path,
                b_path,
                studio.ENGINE,
                rate=rate,
                strip_links=bool(data.get("strip_links", True)),
                strip_code=bool(data.get("strip_code", True)),
                include_frontmatter=bool(data.get("include_frontmatter", False)),
                extra_stopwords=clean(str(data.get("extra_stopwords", "")), 1000),
            )
            marks, _ = rrepro.canonical_marks_for_pair(home, a_path, b_path)
            canonical = rrepro.canonical_result_for(kind, res)
            return rrepro.build_repro_capsule(
                kind, [ia, ib], self.folder, dict(rate=rate, ablation=res["ablation"]), canonical, canonical_marks=marks
            )

        if kind == "topology-and-spillover":
            home, a_path, b_path = self.pair(data)
            ia, ib = self.get(data["a"]), self.get(data["b"])
            self.verify_inputs(home, data["file"], a_path, b_path)
            res = ra.study_research(
                home,
                data["file"],
                a_path,
                b_path,
                studio.ENGINE,
                focus=data.get("focus"),
                hops=data.get("hops", 2),
                strip_links=bool(data.get("strip_links", True)),
                strip_code=bool(data.get("strip_code", True)),
                include_frontmatter=bool(data.get("include_frontmatter", False)),
                extra_stopwords=clean(str(data.get("extra_stopwords", "")), 1000),
                alpha_sweep=bool(data.get("alpha_sweep", True)),
            )
            marks, _ = rrepro.canonical_marks_for_pair(home, a_path, b_path)
            canonical = rrepro.canonical_result_for(kind, res)
            return rrepro.build_repro_capsule(
                kind,
                [ia, ib],
                self.folder,
                dict(scope=res["scope"], ablation=res["ablation"]),
                canonical,
                canonical_marks=marks,
            )

        if kind == "blind-eval":
            pub = self.blind.public_view(data["id"])
            if pub["status"] != "unblinded":
                raise ValueError("Lock marks and unblind the session before exporting a reproducibility capsule.")
            ia, ib = self.get(pub["vaults"]["a_id"]), self.get(pub["vaults"]["b_id"])
            home, a_path, b_path = self.pair({"a": ia["id"], "b": ib["id"]})
            marks, _ = rrepro.canonical_marks_for_pair(home, a_path, b_path)
            canonical = rrepro.canonical_result_for(kind, pub)
            blind_marks = {it["code"]: it["mark"] for it in pub["items"]}
            return rrepro.build_repro_capsule(
                kind,
                [ia, ib],
                self.folder,
                dict(protocol=pub["protocol"], vault_a_name=ia["name"], vault_b_name=ib["name"]),
                canonical,
                canonical_marks=marks,
                blind_marks=blind_marks,
            )

        raise ValueError(f"Unsupported capsule kind: {kind!r}")

    def action(self, op, data, picker):
        if op == "analyze":
            res = super().action(op, data, picker)
            pair_key = (data.get("a"), data.get("b"))
            self._last_analyzed[pair_key] = res
            return res

        with self.lock:
            if op == "research-example":
                maps = read(self.library, [])
                sample = [b for b in maps if b["kind"] == "example"]
                if any(b.get("archived") for b in sample):
                    for b in sample:
                        b["archived"] = False
                    save(self.library, maps)
                bench_names = {name for name, _ in RESEARCH_BENCHMARK}
                matched = [b for b in sample if b["name"] in bench_names]
                for name, notes in RESEARCH_BENCHMARK:
                    if not any(b["name"] == name for b in matched):
                        matched.append(
                            self.create(name, [dict(title=k, body=v) for k, v in notes.items()], "example")
                        )
                return matched[:2]

            if op == "diagnostics":
                item = self.get(data["id"])
                root = self.folder(item)
                res = gd.analyze_vault(root, studio.ENGINE)
                res["id"] = item["id"]
                res["name"] = item["name"]
                res["trace"] = self.build_provenance_trace(
                    "diagnostics",
                    [item],
                    {"betweenness_cap": gd.BETWEENNESS_MAX_N},
                    rrepro.canonical_result_for("diagnostics", res),
                )
                return res

            if op == "diff-vaults":
                if not data.get("a") or not data.get("b") or data["a"] == data["b"]:
                    raise ValueError("Choose two distinct vaults or snapshots to diff.")
                ia, ib = self.get(data["a"]), self.get(data["b"])
                ra_path, rb_path = self.folder(ia), self.folder(ib)
                res = gd.diff_vaults(ra_path, rb_path, studio.ENGINE)
                res["a"] = dict(id=ia["id"], name=ia["name"])
                res["b"] = dict(id=ib["id"], name=ib["name"])
                tex_rows = [
                    [
                        m["title"],
                        f"{m['pr_a']:.5f}",
                        f"{m['pr_b']:.5f}",
                        f"{m['delta']:+.5f}",
                        f"{m['in_delta']:+d}",
                        f"{m['out_delta']:+d}",
                    ]
                    for m in res["top_pagerank_movers"][:15]
                ]
                c = res["counts"]
                res["latex"] = rio.format_latex_table(
                    caption=f"Snapshot structural diff: {ia['name']} to {ib['name']}.",
                    label="tab:vault-diff",
                    headers=["Node", "PR (base)", "PR (upd)", "Delta PR", "Delta k_in", "Delta k_out"],
                    align="lrrrrr",
                    rows=tex_rows or [["(No shared nodes)", "—", "—", "—", "—", "—"]],
                    note=(
                        f"Notes: +{c['added_notes']} / -{c['removed_notes']} / {c['modified_notes']} SHA-256 modified / "
                        f"{c['unchanged_notes']} unchanged. Directed edges: +{c['added_edges']} / -{c['removed_edges']} / "
                        f"{c['persisted_edges']} persisted."
                    ),
                )
                res["trace"] = self.build_provenance_trace(
                    "vault-diff",
                    [ia, ib],
                    {},
                    rrepro.canonical_result_for("vault-diff", res),
                )
                return res

            if op == "import-graph":
                fmt = str(data.get("format", "")).strip().lower()
                text = clean(data.get("text", ""), 8_000_000)
                preview_only = bool(data.get("preview", False))
                la = bool(data.get("link_authors", True))
                lv = bool(data.get("link_venues", True))
                lk = bool(data.get("link_keywords", True))
                if fmt == "bibtex":
                    parsed = rio.parse_bibtex(text, link_authors=la, link_venues=lv, link_keywords=lk)
                elif fmt == "ris":
                    parsed = rio.parse_ris(text, link_authors=la, link_venues=lv, link_keywords=lk)
                elif fmt == "graphml":
                    parsed = rio.parse_graphml(text)
                elif fmt == "jsonld":
                    parsed = rio.parse_jsonld(text)
                elif fmt == "csv":
                    parsed = rio.parse_edgelist_csv(text)
                else:
                    raise ValueError("Supported formats: bibtex, ris, graphml, jsonld, csv.")
                if preview_only:
                    return dict(
                        ok=True,
                        format=fmt,
                        note_count=len(parsed["notes"]),
                        sample_titles=[n["title"] for n in parsed["notes"][:12]],
                        meta={k: v for k, v in parsed.items() if k != "notes"},
                    )
                name = clean(data.get("name", ""), 120).strip() or f"Imported {fmt.upper()} graph"
                created = self.create(name, parsed["notes"], "imported")
                return dict(
                    brain=dict(created, available=True, count=len(parsed["notes"])),
                    meta={k: v for k, v in parsed.items() if k != "notes"},
                )

            if op == "export-graph":
                item = self.get(data["id"])
                fmt = str(data.get("format", "")).strip().lower()
                return rio.export_vault(self.folder(item), item["name"], studio.ENGINE, fmt)

            if op == "methods-research":
                home, a_path, b_path = self.pair(data)
                ia, ib = self.get(data["a"]), self.get(data["b"])
                focus = data.get("focus")
                hops = data.get("hops", 2)
                strip_links = data.get("strip_links", True)
                strip_code = data.get("strip_code", True)
                include_frontmatter = data.get("include_frontmatter", False)
                extra_stopwords = clean(str(data.get("extra_stopwords", "")), 1000)
                alpha_sweep = data.get("alpha_sweep", True)

                def verify():
                    self.verify_inputs(home, data["file"], a_path, b_path)

                verify()
                try:
                    res = ra.study_research(
                        home,
                        data["file"],
                        a_path,
                        b_path,
                        studio.ENGINE,
                        focus=focus,
                        hops=hops,
                        strip_links=strip_links,
                        strip_code=strip_code,
                        include_frontmatter=include_frontmatter,
                        extra_stopwords=extra_stopwords,
                        alpha_sweep=alpha_sweep,
                    )
                except SystemExit as exc:
                    raise ValueError("Cannot read this vault pair. Refresh first.") from exc
                verify()
                _, marks_sha = rrepro.canonical_marks_for_pair(home, a_path, b_path)
                res["trace"] = self.build_provenance_trace(
                    "topology-and-spillover",
                    [ia, ib],
                    dict(scope=res["scope"], ablation=res["ablation"]),
                    rrepro.canonical_result_for("topology-and-spillover", res),
                    marks_sha256=marks_sha,
                )
                return res

            if op == "rule-b":
                home, a_path, b_path = self.pair(data)
                ia, ib = self.get(data["a"]), self.get(data["b"])
                self.verify_inputs(home, data["file"], a_path, b_path)
                raw_rate = data.get("rate", 0.05)
                if isinstance(raw_rate, bool):
                    raise ValueError("Rule B tail rate must be a finite number between 0.001 and 0.50.")
                try:
                    rate = float(raw_rate)
                except (TypeError, ValueError):
                    raise ValueError("Rule B tail rate must be a finite number between 0.001 and 0.50.") from None
                strip_links = bool(data.get("strip_links", True))
                strip_code = bool(data.get("strip_code", True))
                include_frontmatter = bool(data.get("include_frontmatter", False))
                extra_stopwords = clean(str(data.get("extra_stopwords", "")), 1000)
                res = ra.calibrate_rule_b(
                    home,
                    data["file"],
                    a_path,
                    b_path,
                    studio.ENGINE,
                    rate=rate,
                    strip_links=strip_links,
                    strip_code=strip_code,
                    include_frontmatter=include_frontmatter,
                    extra_stopwords=extra_stopwords,
                )
                tex_rows = [
                    [
                        p["a_title"],
                        p["b_title"],
                        f"{p['score']:.4f}",
                        f"{p['p_null']:.4f}",
                        "yes" if p["in_one_to_one"] else "no",
                        "yes" if p["is_mutual_best"] else "no",
                        ", ".join(p["words"][:3]) or "—",
                    ]
                    for p in res["proposals"][:20]
                ]
                nd = res["null_distribution"]
                res["latex"] = rio.format_latex_table(
                    caption=f"Rule B within-vault null-calibrated TF-IDF proposals at tail rate r = {rate:g} (cutoff = {res['cutoff']:.4f}).",
                    label="tab:rule-b",
                    headers=["Vault A note", "Vault B note", "TF-IDF cos", "p_null", "1-to-1", "Mutual", "Top terms"],
                    align="llrrccc",
                    rows=tex_rows or [["(No pairs above cutoff)", "—", "—", "—", "—", "—", "—"]],
                    note=(
                        f"Calibrated on {nd['far_pairs_total']} within-vault pairs at link distance >= 3 "
                        f"({nd['far_pairs_a']} in {ia['name']}, {nd['far_pairs_b']} in {ib['name']}); "
                        f"reads zero cross-vault scores."
                    ),
                )
                _, marks_sha = rrepro.canonical_marks_for_pair(home, a_path, b_path)
                res["trace"] = self.build_provenance_trace(
                    "rule-b-calibration",
                    [ia, ib],
                    dict(rate=rate, ablation=res["ablation"]),
                    rrepro.canonical_result_for("rule-b-calibration", res),
                    marks_sha256=marks_sha,
                )
                return res

            if op == "blind-sessions":
                return self.blind.list_sessions()

            if op == "blind-get":
                return self.blind.public_view(data["id"])

            if op == "blind-create":
                home, a_path, b_path = self.pair(data)
                ia, ib = self.get(data["a"]), self.get(data["b"])
                self.verify_inputs(home, data["file"], a_path, b_path)
                need_connect = data.get("comparator") == "link_model"
                analyzed = self._last_analyzed.get((data["a"], data["b"]))
                if (
                    not analyzed
                    or analyzed.get("file") != data["file"]
                    or (need_connect and not analyzed.get("connect"))
                ):
                    analyzed = self.analyze(
                        dict(a=data["a"], b=data["b"], file=data["file"], mode="connect" if need_connect else "compare")
                    )
                    self._last_analyzed[(data["a"], data["b"])] = analyzed
                return self.blind.create_session(
                    home,
                    analyzed["file"],
                    a_path,
                    b_path,
                    (ia["name"], ib["name"]),
                    studio.ENGINE,
                    analyzed,
                    data,
                )

            if op == "blind-mark":
                return self.blind.set_mark(data["id"], data["code"], data.get("mark"))

            if op == "blind-import-md":
                return self.blind.import_markdown_marks(data["id"], data["markdown"])

            if op == "blind-unblind":
                return self.blind.unblind(data["id"])

            if op == "repro-env":
                return rrepro.code_manifest()

            if op == "repro-selftests":
                return rrepro.run_live_selftests()

            if op == "export-capsule":
                return self.build_capsule_for_request(data)

            if op in ("verify-trace", "verify-repro"):
                raw = data.get("doc") if "doc" in data else data.get("trace")
                if isinstance(raw, str):
                    try:
                        raw = json.loads(raw)
                    except ValueError as exc:
                        raise ValueError(f"Invalid JSON in reproducibility file: {exc}") from None
                if not isinstance(raw, dict):
                    raise ValueError("Choose a valid Callosum .repro.json capsule or .trace.json file.")
                if raw.get("schema") == rrepro.REPRO_CAPSULE_SCHEMA:
                    return rrepro.verify_repro_capsule(raw, run_controls=bool(data.get("run_controls", True)))
                if raw.get("schema") == rrepro.TRACE_SCHEMA:
                    return self.verify_trace_manifest(raw, reexecute=bool(data.get("reexecute", True)))
                raise ValueError(
                    "Expected schema 'callosum-repro-capsule/1' (.repro.json) or 'callosum-trace/1' (.trace.json)."
                )

            if op == "import-capsule-vaults":
                raw = data.get("doc")
                if isinstance(raw, str):
                    try:
                        raw = json.loads(raw)
                    except ValueError as exc:
                        raise ValueError(f"Invalid JSON in capsule file: {exc}") from None
                if not isinstance(raw, dict) or raw.get("schema") != rrepro.REPRO_CAPSULE_SCHEMA:
                    raise ValueError("Choose a valid .repro.json capsule to import vaults from.")
                ver = rrepro.verify_repro_capsule(raw, run_controls=False)
                if not ver["inputs_hold"]:
                    raise ValueError("Capsule embedded vaults failed SHA-256 verification; nothing imported.")
                created_list = []
                for idx, v in enumerate(raw["vaults"]):
                    vdir = self.root / "brains" / uid()
                    fp = rrepro.materialize_vault_tree(vdir, v["files"], v["tree_sha256"])
                    vname = clean(str(v.get("name") or f"Capsule Vault {idx + 1}"), 110).strip() or f"Capsule Vault {idx + 1}"
                    entry = self.register(f"{vname} (capsule)", vdir, "imported")
                    created_list.append(dict(entry, available=True, count=fp["files"], tree_sha256=fp["tree_sha256"]))
                return dict(imported=created_list, state=self.state())

            # Stage 2 Tree of Life Cycle operations
            if op == "lc-list":
                return self.lifecycle.list_projects()
            if op == "lc-get":
                return self.lifecycle.get_project(data["project"], data.get("position"))
            if op == "lc-example":
                return self.lifecycle.load_fictional()
            if op == "lc-create":
                s1 = self._read_stage1_question(data["stage1_id"]) if data.get("stage1_id") else None
                return self.lifecycle.create_project(data, stage1_record=s1)
            if op == "lc-record":
                return self.lifecycle.add_or_revise_step(data["project"], data)
            if op == "lc-check":
                return self.lifecycle.add_check(data["project"], data)
            if op == "lc-repro":
                return self.lifecycle.repro_action(data["project"], data)
            if op == "lc-anchor":
                return self.lifecycle.anchor_or_checkpoint(data["project"], "anchor", data)
            if op == "lc-checkpoint":
                return self.lifecycle.anchor_or_checkpoint(data["project"], "checkpoint", data)
            if op == "lc-handoff":
                return self.lifecycle.create_handoff(data["project"], data)
            if op == "lc-hold":
                return self.lifecycle.hold_or_release_handoff(data["project"], "hold", data)
            if op == "lc-release":
                return self.lifecycle.hold_or_release_handoff(data["project"], "release", data)
            if op == "lc-promorph":
                return self.lifecycle.promorph_decompose(data)
            if op == "lc-promorph-roster":
                return self.lifecycle.export_promorph_roster(data["project"])
            if op == "lc-context-brief":
                return self.lifecycle.get_context_brief(data["project"], data.get("target"))
            if op == "lc-hygiene":
                return self.lifecycle.get_context_hygiene(data["project"])
            if op == "lc-export":
                return self.lifecycle.export_bundle(data["project"], data.get("kind", "log"), data.get("target"))

        return super().action(op, data, picker)
