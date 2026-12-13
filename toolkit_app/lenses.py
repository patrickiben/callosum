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


def study(home, file, a, b, engine):
    g, _, _ = lab._join_notes(home, file)
    if (g["a"]["root"], g["b"]["root"]) != (str(a), str(b)):
        raise ValueError("Reopen this comparison.")
    match = {
        x["b"]: x["a"] for x in g["matches"] if x["a"].startswith("note:") and x["b"].startswith("note:")
    }
    ids = {}
    names = []
    groups = []
    for side in ("a", "b"):
        for key, node in g[side]["nodes"].items():
            if node["kind"] != "note":
                continue
            if side == "b" and key in match:
                j = ids["a", match[key]]
                ids[side, key] = j
                groups[j] = "shared"
            else:
                ids[side, key] = len(names)
                names.append(node.get("title_field") or node["label"])
                groups.append(side)
    n = len(names)
    if n > 48:
        raise ValueError(
            f"This comparison has {n} joined topics. The full loop and permutation analysis is limited to 48. Share smaller selections and compare their copies to explore them. No topics were silently dropped."
        )
    if n < 2:
        raise ValueError("Add another distinct topic to compare patterns.")
    adj = {i: set() for i in range(n)}
    arrows = set()
    for side in ("a", "b"):
        for u, v, kind in g[side]["edges"]:
            if kind != "links_to" or (side, u) not in ids or (side, v) not in ids:
                continue
            i, j = ids[side, u], ids[side, v]
            if i != j:
                arrows.add((i, j))
    undirected = {(min(i, j), max(i, j)) for i, j in arrows}
    for u, v in g.get("links", []):
        if ("a", u) in ids and ("b", v) in ids:
            i, j = ids["a", u], ids["b", v]
            if i != j:
                undirected.add((min(i, j), max(i, j)))
    for i, j in undirected:
        adj[i].add(j)
        adj[j].add(i)
    cb, bl = vs.load(engine)
    docs, indices = [], []
    for side, root in [("a", a), ("b", b)]:
        keys, _, tokens = vs.note_docs(cb, bl, root)
        indices.extend(ids[side, k] for k in keys)
        docs.extend(tokens)
    vectors = [Counter() for _ in names]
    for i, vec in zip(indices, bl.tfidf(docs)[1]):
        vectors[i].update(vec)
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
