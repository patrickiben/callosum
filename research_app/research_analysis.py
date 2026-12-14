"""Exact cross-graph ablations, Rule B within-vault null calibration, and blinded pair evaluation.

Built directly on Callosum's verified mathematical modules (lenses, match_blind, vault_match,
vault_blend, vault_similar, block_model, graph_burn) with zero external packages.
"""

import bisect
from collections import Counter
import hashlib
from itertools import combinations
import json
import math
import os
from pathlib import Path
import statistics as st

import block_model
import graph_burn
import graph_diagnostics as gd
import lab
import lenses
import match_blind
import records
import research_io as rio
import vault_blend as vblend
import vault_match as vmatch
import vault_similar as vs

# Verify match_blind's 8 hand-worked known-answer invariants at import time (fail-loud).
_MB_FAILS, _MB_COUNT = match_blind.selftest()
if _MB_FAILS:
    raise RuntimeError("match_blind self-test failed: " + "; ".join(_MB_FAILS))

ALPHA_SWEEP_GRID = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)
ALPHA_DEFAULT_GRID = (0.3, 0.6, 0.9)


def parse_extra_stopwords(cb, raw):
    """Normalize comma- or whitespace-separated extra stopwords using baseline rules."""
    if not raw:
        return ()
    if isinstance(raw, (list, tuple, set, frozenset)):
        text = " ".join(str(x) for x in raw)
    else:
        text = str(raw)
    s = cb.strip_accents(text).casefold()
    words = sorted({w for w in vs.importlib.import_module("crossfield_baseline").TOKEN_RE.findall(s) if len(w) >= 2})
    return tuple(words)


def note_docs_ablated(cb, bl, root, strip_links=True, strip_code=True, include_frontmatter=False, extra_stopwords=()):
    """Read each note's id, title, and token list with explicit preprocessing ablation flags.

    When (strip_links=True, strip_code=True, include_frontmatter=False, extra_stopwords=()),
    produces token lists identical to vault_similar.note_docs(cb, bl, root, strip_links=True).
    """
    if strip_code and not include_frontmatter and not extra_stopwords:
        return vs.note_docs(cb, bl, root, strip_links=strip_links)

    root_str = str(root)
    vnodes, _, _ = cb.build_vault(root_str)
    paths = {}
    for dp, dns, fns in os.walk(root_str):
        dns[:] = sorted(d for d in dns if not d.startswith(".") and d != "__pycache__")
        for fn in sorted(fns):
            if fn.lower().endswith(".md"):
                p = os.path.join(dp, fn)
                paths["note:" + cb.nfc(os.path.relpath(p, root_str))] = p
    notes = sorted(k for k, n in vnodes.items() if n["kind"] == "note")
    if sorted(paths) != notes:
        raise ValueError("The notes on disk differ from the vault graph's notes. Refresh first.")
    extra_set = frozenset(extra_stopwords)
    titles, docs = [], []
    for nid in notes:
        with open(paths[nid], encoding="utf-8", errors="replace") as f:
            raw = f.read()
        fm_raw, body = cb.split_frontmatter(raw)
        if strip_code:
            body = cb.FENCE_RE.sub(" ", body)
        if strip_links:
            body = cb.WIKI_RE.sub(" ", body)
        fm_text = (fm_raw or "") if include_frontmatter else ""
        title = vnodes[nid].get("title_field") or vnodes[nid]["label"]
        titles.append(title)
        full_text = "\n".join(part for part in (title, fm_text, body) if part)
        toks = bl.tokens(full_text)
        if extra_set:
            toks = [t for t in toks if t not in extra_set]
        docs.append(toks)
    return notes, titles, docs


def study_research(
    home,
    file,
    a,
    b,
    engine,
    focus=None,
    hops=2,
    strip_links=True,
    strip_code=True,
    include_frontmatter=False,
    extra_stopwords="",
    alpha_sweep=True,
):
    """Cross-graph structural & lexical topology study with corpus ablations and 9-point alpha sweep."""
    for flag_name, flag_val in (
        ("strip_links", strip_links),
        ("strip_code", strip_code),
        ("include_frontmatter", include_frontmatter),
        ("alpha_sweep", alpha_sweep),
    ):
        if type(flag_val) is not bool:
            raise ValueError(f"Boolean flag required for {flag_name}.")
    if type(hops) is not int or not 1 <= hops <= 3:
        raise ValueError("Choose between 1 and 3 steps out.")

    cb, bl = vs.load(engine)
    extra_sw = parse_extra_stopwords(cb, extra_stopwords)

    # Fast exact path when default preprocessing is active and only alpha_sweep differs
    g, an, bn = lab._join_notes(home, file)
    if (g["a"]["root"], g["b"]["root"]) != (str(a), str(b)):
        raise ValueError("Reopen this comparison.")
    ai = {k: i for i, k in enumerate(an)}
    bi = {k: i for i, k in enumerate(bn)}
    match = {x["b"]: x["a"] for x in g["matches"] if x["a"].startswith("note:") and x["b"].startswith("note:")}

    ids = {}
    names = []
    groups = []
    node_refs = []
    for side in ("a", "b"):
        for key, node in g[side]["nodes"].items():
            if node["kind"] != "note":
                continue
            if side == "b" and key in match:
                j = ids["a", match[key]]
                ids[side, key] = j
                groups[j] = "shared"
                node_refs[j]["b"] = bi[key]
            else:
                ids[side, key] = len(names)
                names.append(node.get("title_field") or node["label"])
                groups.append(side)
                node_refs.append({"a": ai[key] if side == "a" else None, "b": bi[key] if side == "b" else None})

    total_n = len(names)
    full_adj = {i: set() for i in range(total_n)}
    full_arrows = set()
    for side in ("a", "b"):
        for u, v, kind in g[side]["edges"]:
            if kind != "links_to" or (side, u) not in ids or (side, v) not in ids:
                continue
            i, j = ids[side, u], ids[side, v]
            if i != j:
                full_arrows.add((i, j))
    full_undirected = {(min(i, j), max(i, j)) for i, j in full_arrows}
    for u, v in g.get("links", []):
        if ("a", u) in ids and ("b", v) in ids:
            i, j = ids["a", u], ids["b", v]
            if i != j:
                full_undirected.add((min(i, j), max(i, j)))
    for i, j in full_undirected:
        full_adj[i].add(j)
        full_adj[j].add(i)

    if focus is not None:
        if not isinstance(focus, dict) or focus.get("side") not in ("a", "b") or type(focus.get("index")) is not int:
            raise ValueError("Choose a valid topic to focus on.")
        side = focus["side"]
        keys = an if side == "a" else bn
        idx = focus["index"]
        if not 0 <= idx < len(keys) or (side, keys[idx]) not in ids:
            raise ValueError("That topic is not in this comparison.")
        seed = ids[side, keys[idx]]
        selected, reach, truncated = lenses._neighborhood(full_adj, names, seed, hops=hops, limit=48)
        if len(selected) < 2:
            raise ValueError(
                f"Only one topic is within {hops} {'step' if hops == 1 else 'steps'} of “{names[seed]}”. Pick a connected topic."
            )
        remap = {old: new for new, old in enumerate(selected)}
        scope = dict(
            kind="neighborhood",
            seed=names[seed],
            seed_index=remap[seed],
            focus=dict(side=side, index=idx),
            hops=hops,
            included=len(selected),
            total=total_n,
            reachable=reach,
            truncated=truncated,
        )
    else:
        if total_n > 48:
            raise ValueError(
                f"This comparison has {total_n} joined topics. Exact loop filtration and 1,000-draw permutation separation are bounded at 48 topics. Focus on a 1–3 hop neighborhood (up to 48 topics); no topics were silently dropped."
            )
        if total_n < 2:
            raise ValueError("At least two joined topics are required.")
        selected = list(range(total_n))
        remap = {i: i for i in selected}
        scope = dict(kind="full", included=total_n, total=total_n, truncated=False)

    n = len(selected)
    names = [names[i] for i in selected]
    groups = [groups[i] for i in selected]
    node_refs = [node_refs[i] for i in selected]
    arrows = {(remap[i], remap[j]) for i, j in full_arrows if i in remap and j in remap}
    undirected = {(min(remap[i], remap[j]), max(remap[i], remap[j])) for i, j in full_undirected if i in remap and j in remap}
    adj = {i: set() for i in range(n)}
    for i, j in undirected:
        adj[i].add(j)
        adj[j].add(i)

    docs, indices = [], []
    for side, root in [("a", a), ("b", b)]:
        keys, _, tokens = note_docs_ablated(
            cb,
            bl,
            root,
            strip_links=strip_links,
            strip_code=strip_code,
            include_frontmatter=include_frontmatter,
            extra_stopwords=extra_sw,
        )
        indices.extend(ids[side, k] for k in keys)
        docs.extend(tokens)

    full_vectors = [Counter() for _ in range(total_n)]
    for i, vec in zip(indices, bl.tfidf(docs)[1]):
        full_vectors[i].update(vec)
    vectors = [full_vectors[i] for i in selected]
    for vec in vectors:
        norm = math.sqrt(sum(c * c for c in vec.values()))
        if norm:
            for k in vec:
                vec[k] /= norm

    structure, text = {}, {}
    for i, j in combinations(range(n), 2):
        structure[i, j] = len(adj[i] & adj[j]) / max(1, len(adj[i] | adj[j]))
        text[i, j] = min(1.0, bl.cosine(vectors[i], vectors[j]))

    raw = [lenses.topology(n, s) for s in (structure, text)]
    centered = [[(x + d["mean"], y + d["mean"]) for x, y in d["bars"]] for d in raw]
    rows = []
    for side in ("a", "shared", "b"):
        cohort = [i for i, v in enumerate(groups) if v == side]
        rows.append(
            dict(
                group=side,
                count=len(cohort),
                results=[lenses.separation(s, n, cohort) for s in (structure, text)],
            )
        )
    burn = graph_burn.burning_number(adj, set(adj), budget=40000)
    bic = (
        [block_model.bic(adj, gp) for gp in ({i: 0 for i in adj}, dict(enumerate(groups)))]
        if undirected
        else None
    )

    alphas = ALPHA_SWEEP_GRID if alpha_sweep else ALPHA_DEFAULT_GRID
    scenarios = {}
    if arrows:
        for c in alphas:
            fwd = lenses.spill(n, arrows, c, False)
            rev = lenses.spill(n, arrows, c, True)
            if abs(sum(fwd["net"])) > 1e-9 or abs(sum(rev["net"])) > 1e-9:
                raise ArithmeticError("Spillover net conservation invariant violated.")
            scenarios[f"{c:.1f}"] = [fwd, rev]

    return dict(
        schema="callosum-research-math/1",
        names=names,
        groups=groups,
        node_refs=node_refs,
        scope=scope,
        strip_links=strip_links,
        ablation=dict(
            strip_links=strip_links,
            strip_code=strip_code,
            include_frontmatter=include_frontmatter,
            extra_stopwords=list(extra_sw),
            alpha_sweep=alpha_sweep,
        ),
        arrows=sorted(arrows),
        edges=sorted(undirected),
        raw=raw,
        native=lenses.bottleneck(raw[0]["bars"], raw[1]["bars"]),
        centered=lenses.bottleneck(*centered),
        pairs=[[i, j, x, text[i, j]] for (i, j), x in structure.items()],
        examples=[
            sorted(
                vectors[i].keys() & vectors[j].keys(),
                key=lambda term: (-vectors[i][term] * vectors[j][term], term),
            )[:5]
            for i, j in structure
        ],
        rms=math.sqrt(st.fmean((v - text[k]) ** 2 for k, v in structure.items())),
        rho=lenses.concordance(structure, text),
        separation=rows,
        burn=burn,
        bic=bic,
        scenarios=scenarios,
    )


def calibrate_rule_b(
    home,
    file,
    root_a,
    root_b,
    engine,
    rate=0.05,
    strip_links=True,
    strip_code=True,
    include_frontmatter=False,
    extra_stopwords="",
):
    """Rule B within-vault far-apart (distance >= 3) leakage-free TF-IDF threshold calibration.

    Pools pairs (u, v) inside Vault A and inside Vault B that have no direct link and no common
    neighbor, excluding unkeyed front-page/duplicate names (vault_blend.unkeyed_names).
    Reads ZERO cross-vault scores to determine the cutoff.
    """
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not math.isfinite(float(rate)) or not (0.001 <= float(rate) <= 0.5):
        raise ValueError("Rule B tail rate must be a finite number between 0.001 and 0.50.")
    rate = float(rate)
    cb, bl = vs.load(engine)
    extra_sw = parse_extra_stopwords(cb, extra_stopwords)

    a_ids, a_titles, a_docs = note_docs_ablated(cb, bl, root_a, strip_links, strip_code, include_frontmatter, extra_sw)
    b_ids, b_titles, b_docs = note_docs_ablated(cb, bl, root_b, strip_links, strip_code, include_frontmatter, extra_sw)
    out_a = vmatch.not_keys(cb, root_a, a_ids)
    out_b = vmatch.not_keys(cb, root_b, b_ids)

    _, vecs = bl.tfidf(a_docs + b_docs)
    va, vb = vecs[: len(a_ids)], vecs[len(a_ids) :]

    adj_a = vmatch.note_links(cb, root_a, a_ids)
    adj_b = vmatch.note_links(cb, root_b, b_ids)
    fp_a = [(i, j) for i, j in vmatch.far_pairs(adj_a) if i not in out_a and j not in out_a]
    fp_b = [(i, j) for i, j in vmatch.far_pairs(adj_b) if i not in out_b and j not in out_b]

    null_scores = [bl.cosine(va[i], va[j]) for i, j in fp_a] + [bl.cosine(vb[i], vb[j]) for i, j in fp_b]
    need = math.ceil(1.0 / rate)
    if len(null_scores) < need:
        raise ValueError(
            f"Rule B at tail rate {rate:g} requires at least {need} within-vault far-apart pairs (distance >= 3); "
            f"these vaults contain {len(null_scores)} ({len(fp_a)} in A, {len(fp_b)} in B)."
        )

    null_sorted = sorted(null_scores)
    n_null = len(null_sorted)
    cutoff = vmatch.nearest_rank(null_sorted, 1.0 - rate)

    ref_rates = {}
    for r_ref in (0.10, 0.05, 0.01):
        if n_null >= math.ceil(1.0 / r_ref):
            c_ref = vmatch.nearest_rank(null_sorted, 1.0 - r_ref)
            ref_rates[f"{r_ref:.2f}"] = dict(
                cutoff=round(c_ref, 6),
                null_at_or_above=n_null - bisect.bisect_left(null_sorted, c_ref),
            )

    # Identify already-glued pairs in the current comparison so researchers can distinguish novel proposals
    g, an, bn = lab._join_notes(home, file)
    if (g["a"]["root"], g["b"]["root"]) != (str(root_a), str(root_b)):
        raise ValueError("This comparison file does not match the selected vault order. Refresh first.")
    glued = {(x["a"], x["b"]) for x in g.get("matches", [])}
    ai_map = {k: idx for idx, k in enumerate(an)}
    bi_map = {k: idx for idx, k in enumerate(bn)}
    if any(k not in ai_map for k in a_ids) or any(k not in bi_map for k in b_ids):
        raise ValueError("Vault files changed since this comparison was computed. Refresh first.")

    eligible_cross = []
    passed_tuples = []
    proposals = []
    for i, nid_a in enumerate(a_ids):
        if i in out_a:
            continue
        for j, nid_b in enumerate(b_ids):
            if j in out_b:
                continue
            s = min(1.0, bl.cosine(va[i], vb[j]))
            eligible_cross.append((i, j, s))
            if s >= cutoff:
                passed_tuples.append((i, j, s))
                # Empirical one-sided within-vault tail exceedance (1 + #{null >= s}) / (1 + N_null)
                ge = n_null - bisect.bisect_left(null_sorted, s)
                p_emp = (1 + ge) / (1 + n_null)
                top_words = [t for t, _ in bl.contributions(va[i], vb[j])[:5]]
                proposals.append(
                    dict(
                        a=ai_map[nid_a],
                        b=bi_map[nid_b],
                        a_key=nid_a,
                        b_key=nid_b,
                        a_title=a_titles[i],
                        b_title=b_titles[j],
                        score=round(s, 6),
                        p_null=round(p_emp, 6),
                        already_glued=(nid_a, nid_b) in glued,
                        words=top_words,
                    )
                )

    proposals.sort(key=lambda r: (-r["score"], r["a_title"].casefold(), r["b_title"].casefold()))
    m_1to1 = vmatch.one_to_one(passed_tuples)
    m_mutual = vmatch.mutual_best(passed_tuples)
    collapse = vmatch.merged_if_all_glued(passed_tuples)

    one_to_one_set = {(i, j) for i, j, _ in m_1to1}
    mutual_set = {(i, j) for i, j, _ in m_mutual}
    idx_a_by_key = {k: idx for idx, k in enumerate(a_ids)}
    idx_b_by_key = {k: idx for idx, k in enumerate(b_ids)}
    for prop in proposals:
        ia, ib = idx_a_by_key[prop["a_key"]], idx_b_by_key[prop["b_key"]]
        prop["in_one_to_one"] = (ia, ib) in one_to_one_set
        prop["is_mutual_best"] = (ia, ib) in mutual_set

    return dict(
        rate=rate,
        cutoff=round(cutoff, 6),
        null_distribution=dict(
            far_pairs_a=len(fp_a),
            far_pairs_b=len(fp_b),
            far_pairs_total=n_null,
            unkeyed_excluded_a=len(out_a),
            unkeyed_excluded_b=len(out_b),
            null_min=round(null_sorted[0], 6),
            null_median=round(vmatch.nearest_rank(null_sorted, 0.5), 6),
            null_p90=round(vmatch.nearest_rank(null_sorted, 0.9), 6),
            null_max=round(null_sorted[-1], 6),
            null_at_or_above_cutoff=n_null - bisect.bisect_left(null_sorted, cutoff),
            reference_rates=ref_rates,
        ),
        cross_vault=dict(
            eligible_pairs=len(eligible_cross),
            passed_cutoff=len(proposals),
            novel_unmatched=sum(1 for p in proposals if not p["already_glued"]),
            one_to_one_matching=len(m_1to1),
            mutual_best=len(m_mutual),
            if_all_glued=collapse,
        ),
        proposals=proposals[:120],
        ablation=dict(
            strip_links=strip_links,
            strip_code=strip_code,
            include_frontmatter=include_frontmatter,
            extra_stopwords=list(extra_sw),
        ),
    )


class BlindEvalStore:
    """Versioned, strictly blinded pair-evaluation sessions built on match_blind.py."""

    COMPARATORS = {
        "ra": "Resource Allocation (2-hop)",
        "aa": "Adamic–Adar (2-hop)",
        "ja": "Neighborhood Jaccard (2-hop)",
        "link_model": "Fitted 5-fold Ridge Link Model",
    }

    def __init__(self, workspace_root):
        self.dir = Path(workspace_root) / "blind_eval"
        self.dir.mkdir(parents=True, exist_ok=True)

    def _path(self, sid):
        if not isinstance(sid, str) or not sid.isalnum() or len(sid) > 32:
            raise ValueError("Invalid blind evaluation session identifier.")
        return self.dir / f"{sid}.json"

    def list_sessions(self):
        out = []
        for p in sorted(self.dir.glob("*.json"), reverse=True):
            d = records.read(p, None)
            if not d:
                continue
            marks = d.get("marks", {})
            marked_n = sum(1 for v in marks.values() if v in match_blind.MARKS)
            out.append(
                dict(
                    id=d["id"],
                    created=d["created"],
                    status=d["status"],
                    unblinded_at=d.get("unblinded_at"),
                    vaults=d["vaults"],
                    protocol=d["protocol"],
                    protocol_sha256=d["protocol_sha256"],
                    population_sha256=d["population_sha256"],
                    arm_counts=d["arm_counts"] if d["status"] == "unblinded" else dict(total_items=len(d["items"])),
                    total_items=len(d["items"]),
                    marked_items=marked_n,
                )
            )
        return out

    def create_session(self, home, file, root_a, root_b, names, engine, analyzed_result, params):
        comparator = params.get("comparator", "ra")
        if comparator not in self.COMPARATORS:
            raise ValueError("Choose a valid comparator arm (ra, aa, ja, or link_model).")
        bar_mode = params.get("bar_mode", "fixed")
        if bar_mode not in ("fixed", "rule_b"):
            raise ValueError("Choose either fixed or rule_b for the TF-IDF baseline bar.")
        raw_alpha = params.get("alpha", 0.05)
        if isinstance(raw_alpha, bool):
            raise ValueError("Significance level alpha must be a number between 0.001 and 0.25.")
        try:
            alpha = float(raw_alpha)
        except (TypeError, ValueError):
            raise ValueError("Significance level alpha must be a number between 0.001 and 0.25.") from None
        if not math.isfinite(alpha) or not (0.001 <= alpha <= 0.25):
            raise ValueError("Significance level alpha must lie between 0.001 and 0.25.")
        raw_mm = params.get("min_marked_per_arm", 3)
        raw_mc = params.get("min_yes_and_no_for_curve", 3)
        if isinstance(raw_mm, bool) or isinstance(raw_mc, bool):
            raise ValueError("Minimum mark thresholds must be positive integers.")
        try:
            min_marked = int(raw_mm)
            min_curve = int(raw_mc)
        except (TypeError, ValueError):
            raise ValueError("Minimum mark thresholds must be positive integers.") from None
        if min_marked < 1 or min_curve < 1:
            raise ValueError("Minimum mark thresholds must be positive integers.")
        random_seed = records.clean(str(params.get("random_seed") or "callosum-random-v1"), 120).strip()
        shuffle_seed = records.clean(str(params.get("shuffle_seed") or "callosum-shuffle-v1"), 120).strip()
        if not random_seed or not shuffle_seed:
            raise ValueError("Provide non-empty deterministic random_seed and shuffle_seed strings.")

        cb, bl = vs.load(engine)
        a_ids, a_titles, a_docs = vs.note_docs(cb, bl, root_a, strip_links=True)
        b_ids, b_titles, b_docs = vs.note_docs(cb, bl, root_b, strip_links=True)
        out_a = vmatch.not_keys(cb, root_a, a_ids)
        out_b = vmatch.not_keys(cb, root_b, b_ids)
        _, vecs = bl.tfidf(a_docs + b_docs)
        va, vb = vecs[: len(a_ids)], vecs[len(a_ids) :]

        if bar_mode == "rule_b":
            raw_r = params.get("rule_b_rate", 0.05)
            if isinstance(raw_r, bool):
                raise ValueError("Rule B tail rate must be a finite number between 0.001 and 0.50.")
            try:
                rb_rate = float(raw_r)
            except (TypeError, ValueError):
                raise ValueError("Rule B tail rate must be a finite number between 0.001 and 0.50.") from None
            rb = calibrate_rule_b(home, file, root_a, root_b, engine, rate=rb_rate, strip_links=True)
            bar_cutoff = rb["cutoff"]
        else:
            rb_rate = None
            raw_cut = params.get("bar_cutoff", 0.30)
            if isinstance(raw_cut, bool):
                raise ValueError("Fixed TF-IDF cutoff must lie between 0.01 and 0.99.")
            try:
                bar_cutoff = float(raw_cut)
            except (TypeError, ValueError):
                raise ValueError("Fixed TF-IDF cutoff must lie between 0.01 and 0.99.") from None
            if not math.isfinite(bar_cutoff) or not (0.01 <= bar_cutoff <= 0.99):
                raise ValueError("Fixed TF-IDF cutoff must lie between 0.01 and 0.99.")

        # Map comparator scores across all cross-vault pairs
        g, an, bn = lab._join_notes(home, file)
        if (g["a"]["root"], g["b"]["root"]) != (str(root_a), str(root_b)):
            raise ValueError("This comparison file does not match the selected vault order. Refresh first.")
        glued_keys = {(x["a"], x["b"]) for x in g.get("matches", [])}
        an_idx = {k: idx for idx, k in enumerate(an)}
        bn_idx = {k: idx for idx, k in enumerate(bn)}

        comp_lookup = {}
        if comparator in ("ra", "aa", "ja"):
            for s_item in analyzed_result.get("scored", []):
                ka, kb = an[s_item["a"]], bn[s_item["b"]]
                comp_lookup[ka, kb] = float(s_item[comparator])
        else:
            conn = analyzed_result.get("connect")
            if not conn or not conn.get("items"):
                raise ValueError("Run the 5-fold link model on this comparison before selecting it as comparator.")
            for c_item in conn["items"]:
                ka, kb = an[c_item["a"]], bn[c_item["b"]]
                comp_lookup[ka, kb] = float(c_item["chance"])

        # Build match_blind all_pairs population (excluding unkeyed names and already-glued identical titles)
        pairs = []
        for i, ka in enumerate(a_ids):
            if i in out_a:
                continue
            for j, kb in enumerate(b_ids):
                if j in out_b or (ka, kb) in glued_keys:
                    continue
                m_score = comp_lookup.get((ka, kb), 0.0)
                t_score = min(1.0, bl.cosine(va[i], vb[j]))
                pairs.append([i, j, round(m_score, 8), round(t_score, 8)])

        if not pairs:
            raise ValueError("No eligible cross-vault pairs remain after excluding already-matched identities.")

        k_bar = sum(1 for p in pairs if p[3] >= bar_cutoff)
        if k_bar == 0:
            raise ValueError(
                f"Zero cross-vault pairs reach the TF-IDF bar ({bar_cutoff:.4f}). Lower the bar or increase Rule B tail rate."
            )

        ap = dict(a_ids=a_ids, b_ids=b_ids, a_titles=a_titles, b_titles=b_titles, pairs=pairs)
        items, arm_counts = match_blind.arms(ap, bar_cutoff, random_seed, shuffle_seed)
        if not items:
            raise ValueError(
                f"At k = {k_bar}, the comparator top-k and TF-IDF bar lists are identical (0 discordant pairs), so there are no M-only or T-only items to blind-test."
            )

        # Attach plain reading excerpts from each vault (with zero scores or link hints)
        nodes_a, _, _ = cb.build_vault(str(root_a))
        nodes_b, _, _ = cb.build_vault(str(root_b))
        facts_a = lab.note_facts(root_a, nodes_a)
        facts_b = lab.note_facts(root_b, nodes_b)

        fp_a = gd.vault_fingerprint(root_a)
        fp_b = gd.vault_fingerprint(root_b)
        protocol = dict(
            comparator=comparator,
            comparator_label=self.COMPARATORS[comparator],
            bar_mode=bar_mode,
            bar_cutoff=round(bar_cutoff, 6),
            rule_b_rate=rb_rate,
            random_seed=random_seed,
            shuffle_seed=shuffle_seed,
            alpha=alpha,
            min_marked_per_arm=min_marked,
            min_yes_and_no_for_curve=min_curve,
            exclude_already_glued=True,
        )
        protocol_sha = records.digest(json.dumps(protocol, sort_keys=True, separators=(",", ":")).encode("utf-8"))
        pop_sha = records.digest(
            json.dumps(
                dict(a_tree=fp_a["tree_sha256"], b_tree=fp_b["tree_sha256"], pairs=pairs, bar=round(bar_cutoff, 6)),
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        )

        sid = records.uid()
        public_items = []
        secret_key = {}
        for pos, it in enumerate(items, 1):
            public_items.append(
                dict(
                    pos=pos,
                    code=it["code"],
                    a_key=it["a"],
                    b_key=it["b"],
                    a_file=it["a"][5:],
                    b_file=it["b"][5:],
                    a_title=it["a_title"],
                    b_title=it["b_title"],
                    a_excerpt=facts_a.get(it["a"], {}).get("x", ""),
                    b_excerpt=facts_b.get(it["b"], {}).get("x", ""),
                )
            )
            secret_key[it["code"]] = dict(
                arm=it["arm"],
                a=it["a"],
                b=it["b"],
                model=it["model"],
                tfidf=it["tfidf"],
            )

        md_sheet = match_blind.render(items, names) + "\n"
        doc = dict(
            id=sid,
            created=records.now(),
            status="blinding",
            unblinded_at=None,
            vaults=dict(
                a_id=params["a"],
                b_id=params["b"],
                a_name=names[0],
                b_name=names[1],
                a_fingerprint=fp_a,
                b_fingerprint=fp_b,
            ),
            protocol=protocol,
            protocol_sha256=protocol_sha,
            population_sha256=pop_sha,
            known_answer_tests=_MB_COUNT,
            arm_counts=arm_counts,
            items=public_items,
            marks={it["code"]: None for it in public_items},
            markdown_template=md_sheet,
            secret_key=secret_key,
            evaluation=None,
        )
        records.save(self._path(sid), doc)
        return self.public_view(sid)

    def public_view(self, sid):
        doc = records.read(self._path(sid), None)
        if not doc:
            raise ValueError("Blind evaluation session not found.")
        marks = doc["marks"]
        marked_n = sum(1 for v in marks.values() if v in match_blind.MARKS)
        # Render current BLIND_LIST.md with current marks filled in
        md_lines = [
            f"# Callosum: pairs of notes to judge, one from {doc['vaults']['a_name']} and one from {doc['vaults']['b_name']}",
            "",
            "Each item is a pair of notes. They come from two ways of finding pairs and from a random draw, shuffled. "
            "Nothing here says which way found an item.",
            "",
            'After "Your call:", write **same** (they are the same thing), **connected**, or **no** (not connected). '
            'Leave it blank to skip. Keep each "## Item" heading as it is.',
            "",
        ]
        for it in doc["items"]:
            mk = marks.get(it["code"]) or ""
            md_lines += [
                f"## Item {it['pos']} [{it['code']}]",
                "",
                f"- {doc['vaults']['a_name']}: **{it['a_title']}** (`{it['a_file']}`)",
                f"- {doc['vaults']['b_name']}: **{it['b_title']}** (`{it['b_file']}`)",
                f"- **Your call:** {mk}",
                "",
            ]
        base = dict(
            id=doc["id"],
            created=doc["created"],
            status=doc["status"],
            unblinded_at=doc["unblinded_at"],
            vaults=doc["vaults"],
            protocol=doc["protocol"],
            protocol_sha256=doc["protocol_sha256"],
            population_sha256=doc["population_sha256"],
            known_answer_tests=doc["known_answer_tests"],
            total_items=len(doc["items"]),
            marked_items=marked_n,
            items=[dict(it, mark=marks.get(it["code"])) for it in doc["items"]],
            markdown_list="\n".join(md_lines) + "\n",
        )
        # STRICT BLINDING BARRIER: arm labels, per-item scores, arm sizes, and secret key are withheld until unblinded!
        if doc["status"] == "unblinded":
            key = doc["secret_key"]
            base["arm_counts"] = doc["arm_counts"]
            base["evaluation"] = doc["evaluation"]
            base["items"] = [
                dict(
                    it,
                    mark=marks.get(it["code"]),
                    arm=key[it["code"]]["arm"],
                    model_score=key[it["code"]]["model"],
                    tfidf_score=key[it["code"]]["tfidf"],
                )
                for it in doc["items"]
            ]
            base["counts_export"] = dict(
                protocol_sha256=doc["protocol_sha256"],
                population_sha256=doc["population_sha256"],
                items=len(doc["items"]),
                known_answer_tests=doc["known_answer_tests"],
                cutoff=doc["protocol"]["bar_cutoff"],
                **doc["arm_counts"],
            )
            base["key_export"] = dict(
                protocol_sha256=doc["protocol_sha256"],
                population_sha256=doc["population_sha256"],
                key=key,
            )
            ev = doc["evaluation"]
            arms_res = ev["comparison"]["arms"]
            tex_rows = [
                [
                    {"M": "Comparator only (M \\ T)", "T": "TF-IDF bar only (T \\ M)", "R": "Random neither (R)"}[arm_k],
                    str(arms_res[arm_k]["items"]),
                    str(arms_res[arm_k]["marked"]),
                    str(arms_res[arm_k]["same"]),
                    str(arms_res[arm_k]["connected"]),
                    str(arms_res[arm_k]["no"]),
                    "—" if arms_res[arm_k]["share_yes"] is None else f"{100 * arms_res[arm_k]['share_yes']:.1f}%",
                ]
                for arm_k in ("M", "T", "R")
            ]
            pm = ev["comparison"]["p_model_higher"]
            note = (
                f"k = {doc['arm_counts']['k']} at TF-IDF bar {doc['protocol']['bar_cutoff']:.4f} "
                f"({doc['arm_counts']['on_both_lists']} concordant pairs excluded from discordant arms). "
                f"One-sided Fisher exact p (M > T) = {'—' if pm is None else f'{pm:.4g}'} at alpha = {doc['protocol']['alpha']}. "
                f"Verdict: {ev['comparison']['verdict']}."
            )
            base["latex_export"] = rio.format_latex_table(
                caption=f"Blinded pair evaluation: {doc['protocol']['comparator_label']} vs. TF-IDF baseline ({doc['vaults']['a_name']} and {doc['vaults']['b_name']}).",
                label=f"tab:blind-{doc['id'][:8]}",
                headers=["Arm", "Items", "Marked", "Same", "Connected", "No", "Positive rate"],
                align="lrrrrrr",
                rows=tex_rows,
                note=note,
            )
        return base

    def set_mark(self, sid, code, mark):
        p = self._path(sid)
        doc = records.read(p, None)
        if not doc:
            raise ValueError("Blind evaluation session not found.")
        if doc["status"] != "blinding":
            raise ValueError("This evaluation is already unblinded and locked. Start a new session to re-evaluate.")
        if code not in doc["marks"]:
            raise ValueError("Unknown item code.")
        if mark is not None and mark != "" and mark not in match_blind.MARKS:
            raise ValueError("Mark must be 'same', 'connected', 'no', or empty.")
        doc["marks"][code] = mark or None
        records.save(p, doc)
        return self.public_view(sid)

    def import_markdown_marks(self, sid, md_text):
        p = self._path(sid)
        doc = records.read(p, None)
        if not doc:
            raise ValueError("Blind evaluation session not found.")
        if doc["status"] != "blinding":
            raise ValueError("This evaluation is already unblinded and locked.")
        parsed = match_blind.parse_marks(records.clean(md_text, 2_000_000))
        if set(parsed) != set(doc["secret_key"]):
            raise ValueError("The item codes in this Markdown file do not match this session's blinded list.")
        unclear = [c for c, v in parsed.items() if v == "unclear"]
        if unclear:
            raise ValueError(
                f"Unrecognized call text on item(s) {', '.join(unclear[:5])}. Use 'same', 'connected', 'no', or leave blank."
            )
        doc["marks"] = {c: parsed[c] for c in doc["marks"]}
        records.save(p, doc)
        return self.public_view(sid)

    def unblind(self, sid):
        p = self._path(sid)
        doc = records.read(p, None)
        if not doc:
            raise ValueError("Blind evaluation session not found.")
        if doc["status"] == "unblinded":
            return self.public_view(sid)
        marks = doc["marks"]
        if not any(v in match_blind.MARKS for v in marks.values()):
            raise ValueError("Mark at least one item before unblinding and locking this session.")
        prot = doc["protocol"]
        comp = match_blind.compare(doc["secret_key"], marks, prot["alpha"], prot["min_marked_per_arm"])
        prob = match_blind.curve(doc["secret_key"], marks, prot["min_yes_and_no_for_curve"], prot["bar_cutoff"])
        doc["status"] = "unblinded"
        doc["unblinded_at"] = records.now()
        doc["evaluation"] = dict(
            protocol_sha256=doc["protocol_sha256"],
            population_sha256=doc["population_sha256"],
            known_answer_tests=doc["known_answer_tests"],
            comparison=comp,
            probability=prob,
        )
        records.save(p, doc)
        return self.public_view(sid)
