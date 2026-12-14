"""Small, explicit, matched-support comparisons. No external services or packages."""

from collections import Counter
from itertools import combinations
import math
import random
import statistics as st

import block_model
import graph_burn
import lab
import vault_similar as vs


def topology(n, sim):
    """H0 merge levels and positive H1 intervals of the flag filtration over F2.

    Vertices are present throughout. Insert edges in ascending -similarity order.
    A spanning forest grown in that order gives coordinates on the cycle space.
    The projection onto non-tree edges is an isomorphism, compatible with every
    prefix (a forest has no cycles). Reduce triangle boundaries in this basis.
    """
    order = sorted(combinations(range(n), 2), key=lambda k: (-sim[k], k))
    idx = {edge: i for i, edge in enumerate(order)}
    weights = [-sim[x] for x in order]
    parent = list(range(n))

    def root(x):
        while x != parent[x]:
            x = parent[x]
        return x

    coord = {}
    merges = []
    births = []
    for i, (u, v) in enumerate(order):
        a, b = root(u), root(v)
        if a != b:
            parent[a] = b
            merges.append(weights[i])
        else:
            coord[i] = 1 << len(births)
            births.append(weights[i])
    triangles = [[] for _ in order]
    for i, j, k in combinations(range(n), 3):
        a, b, c = idx[i, j], idx[i, k], idx[j, k]
        triangles[max(a, b, c)].append(coord.get(a, 0) ^ coord.get(b, 0) ^ coord.get(c, 0))
    reduced = {}
    bars = []
    for end, columns in enumerate(triangles):
        for col in columns:
            while col:
                p = col.bit_length() - 1
                if p in reduced:
                    col ^= reduced[p]
                else:
                    reduced[p] = col
                    if births[p] < weights[end]:
                        bars.append((births[p], weights[end]))
                    break
    if len(reduced) != len(births):
        raise ArithmeticError("The final filled graph still has an unpaired loop.")
    return dict(merges=merges, bars=sorted(bars), mean=st.fmean(sim.values()) if sim else 0)


def bottleneck(x, y):
    """Finite persistence diagrams, L-infinity cost with diagonal copies."""
    a, b = len(x), len(y)
    if not a or not b:
        return max(((d - c) / 2 for c, d in x + y), default=0)
    costs = [[max(abs(u - w), abs(v - z)) for w, z in y] + [(v - u) / 2] * a for u, v in x]
    costs += [[(z - w) / 2 for w, z in y] + [0] * a for _ in y]
    values = sorted({c for row in costs for c in row})

    def permits(bound):
        # Augment by alternating paths, using one copy per diagonal slot.
        assigned = {}

        def match(i, seen):
            for j, c in enumerate(costs[i]):
                if c > bound or j in seen:
                    continue
                seen.add(j)
                if j not in assigned or match(assigned[j], seen):
                    assigned[j] = i
                    return True
            return False

        return all(match(i, set()) for i in range(a + b))

    lo, hi = 0, len(values) - 1
    while lo < hi:
        m = (lo + hi) // 2
        if permits(values[m]):
            hi = m
        else:
            lo = m + 1
    return values[lo]


def ranks(vec):
    idx = sorted(range(len(vec)), key=vec.__getitem__)
    result = [0] * len(vec)
    i = 0
    while i < len(idx):
        j = i + 1
        while j < len(idx) and vec[idx[j]] == vec[idx[i]]:
            j += 1
        for k in idx[i:j]:
            result[k] = (i + j - 1) * 0.5
        i = j
    return result


def concordance(a, b):
    keys = sorted(a.keys() & b.keys())
    if len(keys) < 10:
        return None
    x, y = (ranks([lens[k] for k in keys]) for lens in (a, b))
    if min(len(set(x)), len(set(y))) < 2:
        return None
    return st.correlation(x, y)


def separation(sim, n, group, draws=1000):
    if len(group) < 2 or len(group) >= n:
        return None

    # Cache the random sets, not a sample of similarity pairs.
    def score(g):
        other = set(range(n)) - set(g)
        within = math.fsum(sim[min(i, j), max(i, j)] for i, j in combinations(g, 2))
        outside = math.fsum(sim[min(i, j), max(i, j)] for i in g for j in other)
        return within / math.comb(len(g), 2) - outside / (len(g) * len(other))

    obs = score(group)
    rng = random.Random(1)
    ref = [score(rng.sample(range(n), len(group))) for _ in range(draws)]
    sd = st.pstdev(ref)
    return dict(
        observed=obs,
        z=(obs - st.fmean(ref)) / sd if sd else None,
        p=(1 + sum(v >= obs for v in ref)) / (1 + draws),
        mean=st.fmean(ref),
    )


def spill(n, arrows, alpha=0.6, reverse=False):
    """Directed scenario. Phi[i,j] moves a signal from j to i. Identity innovations."""
    pairs = sorted({(v, u) if reverse else (u, v) for u, v in arrows if u != v})
    deg = Counter(u for u, v in pairs)
    edges = [(u, v, alpha / deg[u]) for u, v in pairs]
    power = [[int(i == j) for j in range(n)] for i in range(n)]
    energy = [[0.0] * n for _ in range(n)]
    irf = [0.0] * n
    for h in range(16):
        for i, row in enumerate(power):
            for j, value in enumerate(row):
                if h < 10:
                    energy[i][j] += value * value
                if i != j:
                    irf[j] += abs(value)
        if h == 15:
            break
        new = [[0.0] * n for _ in range(n)]
        for u, v, w in edges:
            for j in range(n):
                new[v][j] += w * power[u][j]
        power = new
    theta = [[x / sum(row) for x in row] for row in energy]
    out = [100 * sum(theta[i][j] for i in range(n) if i != j) for j in range(n)]
    inc = [100 * sum(theta[i][j] for j in range(n) if i != j) for i in range(n)]
    return dict(
        total=st.fmean(inc),
        to=out,
        received=inc,
        net=[a - b for a, b in zip(out, inc)],
        irf=irf,
        degree=[deg[i] for i in range(n)],
    )


def _neighborhood(adj, names, seed, hops=2, limit=48):
    """Deterministic BFS neighborhood up to `hops` around `seed`, capped at `limit` topics."""
    visited = {seed}
    selected = [seed]
    frontier = [seed]
    total_reachable = 1
    for _ in range(hops):
        layer = set()
        for u in frontier:
            for v in adj[u]:
                if v not in visited:
                    layer.add(v)
        if not layer:
            break
        ordered = sorted(layer, key=lambda v: (-len(adj[v]), names[v].casefold(), v))
        visited.update(ordered)
        total_reachable += len(ordered)
        if len(selected) < limit:
            selected.extend(ordered[: limit - len(selected)])
        frontier = ordered
    selected_sorted = sorted(selected)
    return selected_sorted, total_reachable, total_reachable > limit


def study(home, file, a, b, engine, focus=None, hops=2, strip_links=True):
    if type(strip_links) is not bool:
        raise ValueError("Choose whether to exclude link names from wording.")
    if type(hops) is not int or not 1 <= hops <= 3:
        raise ValueError("Choose between 1 and 3 steps out.")
    g, an, bn = lab._join_notes(home, file)
    if (g["a"]["root"], g["b"]["root"]) != (str(a), str(b)):
        raise ValueError("Reopen this comparison.")
    ai = {k: i for i, k in enumerate(an)}
    bi = {k: i for i, k in enumerate(bn)}
    match = {
        x["b"]: x["a"] for x in g["matches"] if x["a"].startswith("note:") and x["b"].startswith("note:")
    }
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
        selected, reach, truncated = _neighborhood(full_adj, names, seed, hops=hops, limit=48)
        if len(selected) < 2:
            raise ValueError(
                f"Only one topic is within {hops} {'step' if hops == 1 else 'steps'} of “{names[seed]}”. Pick a connected topic to focus on."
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
                f"This comparison has {total_n} joined topics. The full loop and permutation analysis is limited to 48. Pick a topic to focus on nearby connections (up to 48 topics), or share smaller selections. No topics were silently dropped."
            )
        if total_n < 2:
            raise ValueError("Add another distinct topic to compare patterns.")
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

    cb, bl = vs.load(engine)
    docs, indices = [], []
    for side, root in [("a", a), ("b", b)]:
        keys, _, tokens = vs.note_docs(cb, bl, root, strip_links=strip_links)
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
    raw = [topology(n, s) for s in (structure, text)]
    centered = [[(x + d["mean"], y + d["mean"]) for x, y in d["bars"]] for d in raw]
    rows = []
    for side in ("a", "shared", "b"):
        cohort = [i for i, v in enumerate(groups) if v == side]
        rows.append(
            dict(
                group=side,
                count=len(cohort),
                results=[separation(s, n, cohort) for s in (structure, text)],
            )
        )
    burn = graph_burn.burning_number(adj, set(adj), budget=40000)
    bic = (
        [block_model.bic(adj, gp) for gp in ({i: 0 for i in adj}, dict(enumerate(groups)))]
        if undirected
        else None
    )
    return dict(
        names=names,
        groups=groups,
        node_refs=node_refs,
        scope=scope,
        strip_links=strip_links,
        arrows=sorted(arrows),
        edges=sorted(undirected),
        raw=raw,
        native=bottleneck(raw[0]["bars"], raw[1]["bars"]),
        centered=bottleneck(*centered),
        pairs=[[i, j, x, text[i, j]] for (i, j), x in structure.items()],
        examples=[
            sorted(
                vectors[i].keys() & vectors[j].keys(),
                key=lambda term: (-vectors[i][term] * vectors[j][term], term),
            )[:4]
            for i, j in structure
        ],
        rms=math.sqrt(st.fmean((v - text[k]) ** 2 for k, v in structure.items())),
        rho=concordance(structure, text),
        separation=rows,
        burn=burn,
        bic=bic,
        scenarios={str(c): [spill(n, arrows, c), spill(n, arrows, c, True)] for c in [0.3, 0.6, 0.9]}
        if arrows
        else {},
    )
