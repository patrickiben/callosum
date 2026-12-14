"""Exact single-graph diagnostics, hygiene audit, tree fingerprinting, and two-snapshot diffing.

Standard library only. Every algorithm is deterministic and exact:
- Iterative Tarjan strongly connected components (directed)
- Iterative Tarjan articulation points and bridge edges (undirected skeleton)
- Exact dangling-redistribution PageRank with L1 residual convergence reporting
- Exact Brandes unweighted betweenness centrality (undirected and directed; skipped loudly above 500 notes)
- Exact triangle count, global transitivity, and per-vertex local clustering
- Raw-file YAML frontmatter schema coverage, dead [[wikilinks]], and pushout unkeyed-name audit
"""

from collections import Counter, deque
import hashlib
import os
from pathlib import Path
import re

import lab
import vault_blend

BETWEENNESS_MAX_N = 500
_RAW_FM_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)
_FM_KEY_RE = re.compile(r"^([A-Za-z_][\w-]*)\s*:\s*(.*)$")


def _require_clean_folder(raw_root):
    p = Path(raw_root)
    if p.is_symlink():
        raise ValueError("Use a notes folder without symbolic links, or import copies.")
    resolved = p.resolve()
    if not resolved.is_dir():
        raise ValueError("This folder is unavailable.")
    if any(
        child.is_symlink()
        for child in resolved.rglob("*")
        if not any(part.startswith(".") for part in child.relative_to(resolved).parts)
    ):
        raise ValueError("Use a notes folder without symbolic links, or import copies.")
    return resolved


def vault_fingerprint(root):
    """Deterministic SHA-256 tree hash over normalized relative paths and raw file bytes."""
    base = _require_clean_folder(root)
    rows = []
    total_bytes = 0
    for dp, dirs, files in os.walk(base):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d != "__pycache__")
        for fn in sorted(files):
            if fn.startswith("."):
                continue
            fp = Path(dp) / fn
            if not fp.is_file():
                continue
            data = fp.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            rel = fp.relative_to(base).as_posix()
            rows.append(f"{rel}\t{digest}\n")
            total_bytes += len(data)
    rows.sort()
    tree_sha = hashlib.sha256("".join(rows).encode("utf-8")).hexdigest()
    return dict(tree_sha256=tree_sha, files=len(rows), bytes=total_bytes)


def _scan_raw_notes(root, note_keys):
    """Read normalized LF SHA-256 hashes and raw YAML frontmatter keys directly from disk."""
    base = Path(root).resolve()
    hashes = {}
    fm_per_note = {}
    for key in note_keys:
        rel = key[5:]
        p = (base / rel).resolve()
        if base not in p.parents or not p.is_file():
            continue
        raw_bytes = p.read_bytes().replace(b"\r\n", b"\n")
        hashes[key] = hashlib.sha256(raw_bytes).hexdigest()
        text = raw_bytes.decode("utf-8", errors="replace")
        m = _RAW_FM_RE.match(text)
        fdict = {}
        if m:
            for line in m.group(1).splitlines():
                km = _FM_KEY_RE.match(line)
                if km and km.group(2).strip():
                    fdict[km.group(1).lower()] = km.group(2).strip().strip("'\"")
        fm_per_note[key] = fdict
    return hashes, fm_per_note


def _wcc(n, uadj):
    """Weakly connected components sorted by (-size, min_node)."""
    comp_id = [-1] * n
    comps = []
    for start in range(n):
        if comp_id[start] != -1:
            continue
        q = deque([start])
        comp_id[start] = len(comps)
        members = [start]
        while q:
            u = q.popleft()
            for v in uadj[u]:
                if comp_id[v] == -1:
                    comp_id[v] = comp_id[start]
                    members.append(v)
                    q.append(v)
        comps.append(sorted(members))
    order = sorted(range(len(comps)), key=lambda i: (-len(comps[i]), comps[i][0]))
    remap = {old: new for new, old in enumerate(order)}
    return [comps[i] for i in order], [remap[c] for c in comp_id]


def _tarjan_scc(n, out_adj):
    """Iterative Tarjan algorithm for exact strongly connected components."""
    index_counter = 0
    indices = [-1] * n
    lowlink = [0] * n
    on_stack = [False] * n
    tarjan_stack = []
    sccs = []

    for start in range(n):
        if indices[start] != -1:
            continue
        call_stack = [(start, 0)]
        indices[start] = lowlink[start] = index_counter
        index_counter += 1
        tarjan_stack.append(start)
        on_stack[start] = True

        while call_stack:
            u, pos = call_stack[-1]
            nbrs = out_adj[u]
            if pos < len(nbrs):
                call_stack[-1] = (u, pos + 1)
                v = nbrs[pos]
                if indices[v] == -1:
                    indices[v] = lowlink[v] = index_counter
                    index_counter += 1
                    tarjan_stack.append(v)
                    on_stack[v] = True
                    call_stack.append((v, 0))
                elif on_stack[v] and indices[v] < lowlink[u]:
                    lowlink[u] = indices[v]
            else:
                call_stack.pop()
                if call_stack:
                    parent = call_stack[-1][0]
                    if lowlink[u] < lowlink[parent]:
                        lowlink[parent] = lowlink[u]
                if lowlink[u] == indices[u]:
                    comp = []
                    while True:
                        w = tarjan_stack.pop()
                        on_stack[w] = False
                        comp.append(w)
                        if w == u:
                            break
                    sccs.append(sorted(comp))

    sccs.sort(key=lambda c: (-len(c), c[0]))
    scc_size = [1] * n
    for comp in sccs:
        sz = len(comp)
        for u in comp:
            scc_size[u] = sz
    return sccs, scc_size


def _articulation_and_bridges(n, uadj):
    """Iterative Tarjan lowlink DFS on simple undirected graph for exact cut vertices and bridge edges."""
    disc = [-1] * n
    low = [0] * n
    parent = [-1] * n
    child_count = [0] * n
    is_ap = [False] * n
    bridges = []
    timer = 0

    for start in range(n):
        if disc[start] != -1:
            continue
        disc[start] = low[start] = timer
        timer += 1
        stack = [(start, 0)]
        while stack:
            u, pos = stack[-1]
            nbrs = uadj[u]
            if pos < len(nbrs):
                stack[-1] = (u, pos + 1)
                v = nbrs[pos]
                if disc[v] == -1:
                    parent[v] = u
                    child_count[u] += 1
                    disc[v] = low[v] = timer
                    timer += 1
                    stack.append((v, 0))
                elif v != parent[u] and disc[v] < low[u]:
                    low[u] = disc[v]
            else:
                stack.pop()
                p = parent[u]
                if p != -1:
                    if low[u] < low[p]:
                        low[p] = low[u]
                    if parent[p] != -1 and low[u] >= disc[p]:
                        is_ap[p] = True
                    if low[u] > disc[p]:
                        bridges.append((min(p, u), max(p, u)))
                elif child_count[u] > 1:
                    is_ap[u] = True

    bridges.sort()
    return is_ap, bridges


def pagerank(n, out_adj, damping=0.85, tol=1e-11, max_iter=250):
    """Exact power-iteration PageRank with uniform dangling-node redistribution."""
    if not (0.0 < damping < 1.0):
        raise ValueError("PageRank damping factor must lie strictly between 0 and 1.")
    if n == 0:
        return [], dict(converged=True, iterations=0, l1_residual=0.0, damping=damping, mass_error=0.0)
    r = [1.0 / n] * n
    out_deg = [len(out_adj[i]) for i in range(n)]
    residual = 0.0
    converged = False
    iters = 0
    base = (1.0 - damping) / n
    for it in range(1, max_iter + 1):
        iters = it
        dangling = sum(r[i] for i in range(n) if out_deg[i] == 0)
        nxt = [base + damping * dangling / n] * n
        for u in range(n):
            deg = out_deg[u]
            if deg:
                share = damping * r[u] / deg
                for v in out_adj[u]:
                    nxt[v] += share
        residual = sum(abs(a - b) for a, b in zip(nxt, r))
        r = nxt
        if residual < tol:
            converged = True
            break
    mass_err = abs(sum(r) - 1.0)
    if mass_err > 1e-9:
        raise ArithmeticError(f"PageRank probability mass drifted by {mass_err:.3e}")
    return r, dict(converged=converged, iterations=iters, l1_residual=residual, damping=damping, mass_error=mass_err)


def brandes_betweenness(n, adj, directed=False):
    """Exact unweighted Brandes betweenness centrality, normalized to [0, 1].

    For undirected graphs, divides by (n-1)(n-2)/2 * 2 = (n-1)(n-2) because every
    unordered pair is traversed from both endpoints. For directed graphs, divides
    by (n-1)(n-2) over ordered pairs (s, t) with s != v != t.
    """
    if n == 0:
        return []
    cb = [0.0] * n
    for s in range(n):
        stack = []
        pred = [[] for _ in range(n)]
        sigma = [0.0] * n
        sigma[s] = 1.0
        dist = [-1] * n
        dist[s] = 0
        q = deque([s])
        while q:
            v = q.popleft()
            stack.append(v)
            dv = dist[v]
            for w in adj[v]:
                if dist[w] < 0:
                    q.append(w)
                    dist[w] = dv + 1
                if dist[w] == dv + 1:
                    sigma[w] += sigma[v]
                    pred[w].append(v)
        delta = [0.0] * n
        while stack:
            w = stack.pop()
            coeff = (1.0 + delta[w]) / sigma[w]
            for v in pred[w]:
                delta[v] += sigma[v] * coeff
            if w != s:
                cb[w] += delta[w]
    scale = 1.0 / ((n - 1) * (n - 2)) if n > 2 else 0.0
    if not directed:
        # Both undirected (counted twice, denom (n-1)(n-2)/2) and directed (counted once, denom (n-1)(n-2))
        # simplify to multiplying raw cb by 1 / ((n-1)*(n-2)).
        return [val * scale for val in cb]
    return [val * scale for val in cb]


def clustering_and_triangles(n, uadj_sets):
    """Exact per-node local clustering, global transitivity, and exact triangle count."""
    local = [0.0] * n
    closed_triples = 0
    open_wedges = 0
    for u in range(n):
        nbrs = sorted(uadj_sets[u])
        d = len(nbrs)
        if d < 2:
            continue
        links = 0
        for idx, v in enumerate(nbrs):
            sv = uadj_sets[v]
            for w in nbrs[idx + 1 :]:
                if w in sv:
                    links += 1
        possible = d * (d - 1) // 2
        local[u] = links / possible
        closed_triples += links
        open_wedges += possible
    triangles = closed_triples // 3
    transitivity = (closed_triples / open_wedges) if open_wedges else 0.0
    mean_local = (sum(local) / n) if n else 0.0
    return local, triangles, transitivity, mean_local


def analyze_vault(root, engine):
    """Compute exact structural diagnostics, centrality, hygiene audit, and SHA-256 fingerprint."""
    root = _require_clean_folder(root)
    fp = vault_fingerprint(root)
    cb = vault_blend.load_reader(engine)
    nodes, edges, _ = cb.build_vault(str(root))
    note_keys = sorted(k for k, v in nodes.items() if v["kind"] == "note")
    n = len(note_keys)
    idx = {k: i for i, k in enumerate(note_keys)}
    facts = lab.note_facts(root, nodes)
    hashes, raw_fm = _scan_raw_notes(root, note_keys)
    unkeyed = vault_blend.unkeyed_names(cb, nodes)

    titles = [facts.get(k, {}).get("t") or nodes[k].get("title_field") or nodes[k]["label"] for k in note_keys]
    files = [k[5:] for k in note_keys]
    is_unkeyed = [cb.norm_title(nodes[k]["label"]) in unkeyed for k in note_keys]

    dir_edges = sorted(
        {(idx[u], idx[v]) for u, v, kind in edges if kind == "links_to" and u in idx and v in idx and u != v}
    )
    self_loops = sorted(
        {titles[idx[u]] for u, v, kind in edges if kind == "links_to" and u in idx and u == v}
    )
    dir_set = set(dir_edges)
    undir_edges = sorted({(min(u, v), max(u, v)) for u, v in dir_edges})

    out_adj = [[] for _ in range(n)]
    in_deg = [0] * n
    uadj_sets = [set() for _ in range(n)]
    for u, v in dir_edges:
        out_adj[u].append(v)
        in_deg[v] += 1
    for u, v in undir_edges:
        uadj_sets[u].add(v)
        uadj_sets[v].add(u)
    uadj = [sorted(s) for s in uadj_sets]
    out_deg = [len(out_adj[i]) for i in range(n)]
    undir_deg = [len(uadj[i]) for i in range(n)]

    wccs, node_wcc = _wcc(n, uadj)
    sccs, scc_size = _tarjan_scc(n, out_adj)
    is_ap, bridges = _articulation_and_bridges(n, uadj)
    pr, pr_meta = pagerank(n, out_adj)
    if n <= BETWEENNESS_MAX_N:
        btw_undir = brandes_betweenness(n, uadj, directed=False)
        btw_dir = brandes_betweenness(n, out_adj, directed=True)
        btw_status = "exact"
    else:
        btw_undir = [None] * n
        btw_dir = [None] * n
        btw_status = f"skipped_over_{BETWEENNESS_MAX_N}"
    local_c, triangles, transitivity, mean_clustering = clustering_and_triangles(n, uadj_sets)

    reciprocal = sum(1 for u, v in dir_edges if (v, u) in dir_set)
    reciprocity = (reciprocal / len(dir_edges)) if dir_edges else 0.0
    dir_density = (len(dir_edges) / (n * (n - 1))) if n > 1 else 0.0
    undir_density = (2 * len(undir_edges) / (n * (n - 1))) if n > 1 else 0.0

    unresolved_sources = {}
    tag_counts = Counter()
    for u, v, kind in edges:
        if kind == "links_to" and u in idx and v in nodes and nodes[v]["kind"] == "unresolved":
            label = nodes[v]["label"]
            unresolved_sources.setdefault(label, []).append(titles[idx[u]])
        elif kind == "tagged_with" and v in nodes and nodes[v]["kind"] == "tag":
            tag_counts[nodes[v]["label"]] += 1

    dead_links = [
        dict(target=t, count=len(srcs), sources=sorted(set(srcs))[:12])
        for t, srcs in sorted(unresolved_sources.items(), key=lambda kv: (-len(kv[1]), kv[0].casefold()))
    ]

    fm_keys = Counter()
    notes_with_fm = 0
    for k in note_keys:
        fdict = raw_fm.get(k) or {}
        if fdict:
            notes_with_fm += 1
        for fk in fdict:
            fm_keys[fk] += 1

    orphans = [titles[i] for i in range(n) if undir_deg[i] == 0]
    sinks = [titles[i] for i in range(n) if in_deg[i] > 0 and out_deg[i] == 0]
    sources = [titles[i] for i in range(n) if out_deg[i] > 0 and in_deg[i] == 0]
    unkeyed_notes = [f"{titles[i]} ({files[i]})" for i in range(n) if is_unkeyed[i]]
    ap_names = [titles[i] for i in range(n) if is_ap[i]]
    bridge_names = [[titles[u], titles[v]] for u, v in bridges]
    cycle_sccs = [[titles[u] for u in comp] for comp in sccs if len(comp) > 1]

    node_rows = [
        dict(
            index=i,
            title=titles[i],
            file=files[i],
            sha256=hashes.get(note_keys[i], ""),
            in_deg=in_deg[i],
            out_deg=out_deg[i],
            undir_deg=undir_deg[i],
            pagerank=pr[i],
            betweenness=btw_undir[i],
            directed_betweenness=btw_dir[i],
            clustering=local_c[i],
            is_articulation=is_ap[i],
            unkeyed=is_unkeyed[i],
            scc_size=scc_size[i],
            wcc_id=node_wcc[i],
        )
        for i in range(n)
    ]
    node_rows.sort(key=lambda r: (-r["pagerank"], -r["undir_deg"], r["title"].casefold()))

    return dict(
        fingerprint=fp,
        summary=dict(
            notes=n,
            directed_edges=len(dir_edges),
            undirected_edges=len(undir_edges),
            self_loops=len(self_loops),
            directed_density=dir_density,
            undirected_density=undir_density,
            reciprocity=reciprocity,
            mean_undir_degree=(2 * len(undir_edges) / n) if n else 0.0,
            max_in_degree=max(in_deg, default=0),
            max_out_degree=max(out_deg, default=0),
            wcc_count=len(wccs),
            largest_wcc=len(wccs[0]) if wccs else 0,
            scc_count=len(sccs),
            largest_scc=len(sccs[0]) if sccs else 0,
            cycle_scc_count=len(cycle_sccs),
            articulation_count=len(ap_names),
            bridge_count=len(bridges),
            triangles=triangles,
            transitivity=transitivity,
            mean_clustering=mean_clustering,
            orphan_count=len(orphans),
            sink_count=len(sinks),
            source_count=len(sources),
            unkeyed_count=len(unkeyed_notes),
            notes_with_frontmatter=notes_with_fm,
            dead_link_targets=len(dead_links),
            dead_link_refs=sum(d["count"] for d in dead_links),
            tag_count=len(tag_counts),
            pagerank_meta=pr_meta,
            betweenness_status=btw_status,
        ),
        nodes=node_rows,
        articulation_points=ap_names,
        bridges=bridge_names[:150],
        cycle_sccs=cycle_sccs[:60],
        self_loops=self_loops[:60],
        orphans=orphans[:150],
        sinks=sinks[:150],
        sources=sources[:150],
        unkeyed_notes=unkeyed_notes[:150],
        dead_links=dead_links[:150],
        tags=[dict(tag=k, count=v) for k, v in tag_counts.most_common(50)],
        frontmatter_keys=[dict(key=k, count=v) for k, v in fm_keys.most_common(50)],
    )


def diff_vaults(root_a, root_b, engine):
    """Exact structural, SHA-256 content, and centrality diff between baseline A and snapshot B."""
    diag_a = analyze_vault(root_a, engine)
    diag_b = analyze_vault(root_b, engine)
    cb = vault_blend.load_reader(engine)

    def raw_entries(root):
        nodes, edges, _ = cb.build_vault(str(root))
        note_keys = sorted(k for k, v in nodes.items() if v["kind"] == "note")
        hashes, _ = _scan_raw_notes(root, note_keys)
        return nodes, edges, note_keys, hashes

    nodes_a, edges_a, keys_a, hashes_a = raw_entries(root_a)
    nodes_b, edges_b, keys_b, hashes_b = raw_entries(root_b)

    dup_titles = set()
    for nodes_side, keys_side in ((nodes_a, keys_a), (nodes_b, keys_b)):
        seen = Counter((nodes_side[k].get("title_field") or nodes_side[k]["label"]).casefold() for k in keys_side)
        dup_titles.update(c for c, cnt in seen.items() if cnt > 1)

    def extract(nodes, edges, note_keys, hashes):
        by_title = {}
        key_to_title = {}
        for k in note_keys:
            rel = k[5:]
            t = nodes[k].get("title_field") or nodes[k]["label"]
            canon = t.casefold()
            label = f"{t} ({rel})" if (canon in dup_titles or canon in by_title) else t
            by_title[label.casefold()] = (label, hashes.get(k, ""), rel)
            key_to_title[k] = label
        elinks = sorted(
            {
                (key_to_title[u], key_to_title[v])
                for u, v, kind in edges
                if kind == "links_to" and u in key_to_title and v in key_to_title and u != v
            }
        )
        return by_title, set(elinks)

    na, ea = extract(nodes_a, edges_a, keys_a, hashes_a)
    nb, eb = extract(nodes_b, edges_b, keys_b, hashes_b)

    added_notes = sorted(nb[k][0] for k in nb.keys() - na.keys())
    removed_notes = sorted(na[k][0] for k in na.keys() - nb.keys())
    shared_keys = na.keys() & nb.keys()
    modified_notes = sorted(nb[k][0] for k in shared_keys if na[k][1] != nb[k][1])
    unchanged_notes = sorted(nb[k][0] for k in shared_keys if na[k][1] == nb[k][1])

    added_edges = sorted(eb - ea)
    removed_edges = sorted(ea - eb)
    persisted_edges = len(ea & eb)

    row_a = {r["file"]: r for r in diag_a["nodes"]}
    row_b = {r["file"]: r for r in diag_b["nodes"]}
    movers = []
    for k in shared_keys:
        fa, fb = na[k][2], nb[k][2]
        if fa in row_a and fb in row_b:
            ra, rb = row_a[fa], row_b[fb]
            movers.append(
                dict(
                    title=nb[k][0],
                    pr_a=ra["pagerank"],
                    pr_b=rb["pagerank"],
                    delta=rb["pagerank"] - ra["pagerank"],
                    in_delta=rb["in_deg"] - ra["in_deg"],
                    out_delta=rb["out_deg"] - ra["out_deg"],
                )
            )
    movers.sort(key=lambda m: (-abs(m["delta"]), m["title"].casefold()))

    sa, sb = diag_a["summary"], diag_b["summary"]
    deltas = {
        k: sb[k] - sa[k]
        for k in (
            "notes",
            "directed_edges",
            "undirected_edges",
            "directed_density",
            "reciprocity",
            "wcc_count",
            "scc_count",
            "articulation_count",
            "bridge_count",
            "triangles",
            "orphan_count",
            "dead_link_targets",
        )
    }
    return dict(
        fingerprint_a=diag_a["fingerprint"],
        fingerprint_b=diag_b["fingerprint"],
        baseline=sa,
        updated=sb,
        deltas=deltas,
        counts=dict(
            added_notes=len(added_notes),
            removed_notes=len(removed_notes),
            modified_notes=len(modified_notes),
            unchanged_notes=len(unchanged_notes),
            added_edges=len(added_edges),
            removed_edges=len(removed_edges),
            persisted_edges=persisted_edges,
        ),
        added_notes=added_notes[:250],
        removed_notes=removed_notes[:250],
        modified_notes=modified_notes[:250],
        added_edges=[list(e) for e in added_edges[:250]],
        removed_edges=[list(e) for e in removed_edges[:250]],
        top_pagerank_movers=movers[:30],
    )
