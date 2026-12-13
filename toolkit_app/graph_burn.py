#!/usr/bin/env python3
"""graph_burn.py: graph burning (Bonato, Janssen and Roshanbin, 2014), exact when the search finishes, with bounds.

The process: in round 1 one vertex is set on fire (a source). In each later round, the fire first spreads from every
burning vertex to all its neighbors, then one new unburned vertex is set on fire. The burning number b(G) is the
fewest rounds after which every vertex burns; the sources in order are a burning sequence.

What is computed, and why it is right:
- Sources x_1..x_k burn G by round k exactly when the balls N_{k-1}[x_1], N_{k-2}[x_2], ..., N_0[x_k] cover every
  vertex (x_i burns for k - i rounds). A cover is enough: if a planned source already burns when its turn comes, its
  ball burns anyway by round k, so any unburned vertex can take the turn. So b(G) is the least k for which the
  vertices are covered by k balls of radii k-1, ..., 0.
- Lower bound: a shortest path of length D holds D + 1 vertices and a ball of radius r holds at most 2r + 1 of them,
  so D + 1 <= 1 + 3 + ... + (2k - 1) = k^2, and b >= ceil(sqrt(D + 1)). Also b >= the number of separate parts.
- Upper bound: greedy, largest ball first, centered where it covers the most unburned vertices.
- Exact: branch and bound. Take the uncovered vertex with the fewest ways to be covered, try every unused ball that
  could cover it; prune when the unused balls cannot cover what is left. It proves "not k" or finds a cover. With a
  step budget: if the budget runs out, only bounds are reported, never an exact number.
- Every sequence returned is replayed round by round by `play`, which is the definition itself.
- Optionally the sources may be limited to a set of vertices (for example one brain of a join).

Standard library only. No model, no network.

  graph_burn.py --selftest
"""
import sys

sys.dont_write_bytecode = True

import argparse
import itertools
import math
from collections import deque


class Budget(Exception):
    """The exact search used up its step budget."""


def parts(adj, nodes):
    seen, out = set(), []
    for s in nodes:
        if s in seen:
            continue
        comp, q = {s}, deque([s])
        seen.add(s)
        while q:
            u = q.popleft()
            for v in adj.get(u, ()):
                if v in nodes and v not in seen:
                    seen.add(v)
                    comp.add(v)
                    q.append(v)
        out.append(comp)
    return out


def dists(adj, s, nodes, cap=None):
    d, q = {s: 0}, deque([s])
    while q:
        u = q.popleft()
        if cap is not None and d[u] >= cap:
            continue
        for v in adj.get(u, ()):
            if v in nodes and v not in d:
                d[v] = d[u] + 1
                q.append(v)
    return d


def shape(adj, nodes):
    """Diameter and radius of each separate part (by eccentricity)."""
    out = []
    for comp in parts(adj, nodes):
        ecc = [max(dists(adj, s, comp).values()) for s in comp]
        out.append(dict(size=len(comp), diameter=max(ecc), radius=min(ecc)))
    return out


def lower_bound(adj, nodes):
    sh = shape(adj, nodes)
    return max(len(sh), max(math.ceil(math.sqrt(p["diameter"] + 1)) for p in sh)), sh


class Balls:
    """Bitsets of closed balls N_r[x] for r up to rmax, over a fixed order of the vertices."""

    def __init__(self, adj, nodes, rmax):
        self.order = sorted(nodes, key=str)
        self.idx = {v: i for i, v in enumerate(self.order)}
        n = len(self.order)
        self.ball = [[0] * n for _ in range(rmax + 1)]
        for i, v in enumerate(self.order):
            for u, d in dists(adj, v, nodes, rmax).items():
                bit = 1 << self.idx[u]
                for r in range(d, rmax + 1):
                    self.ball[r][i] |= bit
        self.full = (1 << n) - 1
        self.n, self.rmax = n, rmax


def greedy(B, k, allowed):
    unc, seq = B.full, []
    for r in range(k - 1, -1, -1):
        if not unc:
            break
        best = max(allowed, key=lambda i: ((B.ball[r][i] & unc).bit_count(), -i))
        unc &= ~B.ball[r][best]
        seq.append(best)
    return seq if not unc else None


def exact(B, k, allowed, budget):
    """A cover by balls of radii k-1..0 with centers in `allowed` (as a list of (radius, center)), or None when there
    is none. Raises Budget when the step budget runs out."""
    steps = [0]
    allowed = sorted(allowed)
    aset = set(allowed)

    def near(r, u):
        b = B.ball[r][u]                                   # balls are symmetric: x in N_r[u] iff u in N_r[x]
        return [x for x in allowed if (b >> x) & 1]

    def rec(unc, avail):
        if not unc:
            return []
        if not avail:
            return None
        steps[0] += 1
        if steps[0] > budget:
            raise Budget()
        left = unc.bit_count()
        if sum(max((B.ball[r][x] & unc).bit_count() for x in allowed) for r in avail) < left:
            return None
        best_u, best_opts = None, None
        u_bits = unc
        while u_bits:
            low = u_bits & -u_bits
            u = low.bit_length() - 1
            u_bits ^= low
            opts = sum(B.ball[r][u].bit_count() if len(aset) == B.n else len(near(r, u)) for r in avail)
            if best_opts is None or opts < best_opts:
                best_u, best_opts = u, opts
                if opts <= 1:
                    break
        for r in sorted(avail, reverse=True):
            for x in sorted(near(r, best_u), key=lambda x: -(B.ball[r][x] & unc).bit_count()):
                got = rec(unc & ~B.ball[r][x], avail - {r})
                if got is not None:
                    return [(r, x)] + got
        return None

    got = rec(B.full, frozenset(range(k)))
    return got, steps[0]


def play(adj, nodes, seq, allowed=None):
    """The burning process itself, round by round: spread, then light the next source; a planned source that already
    burns is replaced by the first unburned allowed vertex (or none). Returns the rounds after which all burn, or None."""
    burned = set()
    order = sorted(nodes, key=str)
    allow = set(order if allowed is None else allowed)
    for t, x in enumerate(seq, 1):
        burned |= {v for u in burned for v in adj.get(u, ()) if v in nodes}
        if x in burned:
            x = next((v for v in order if v in allow and v not in burned), None)
        if x is not None:
            burned.add(x)
        if burned >= set(nodes):
            return t
    return None


def burning_number(adj, nodes, allowed=None, budget=2_000_000):
    """b(G) on the given vertices, with sources limited to `allowed` if given. Returns the bounds, whether the number
    is exact, a burning sequence (vertex ids, in order) that `play` confirms, and the search steps."""
    nodes = set(nodes)
    lb, sh = lower_bound(adj, nodes)
    rmax = max(lb, sum(p["radius"] + 1 for p in sh)) + 1
    if allowed is not None:                                # limited sources may need balls as wide as each part
        rmax = max(rmax, sum(p["diameter"] + 1 for p in sh) + 1)
    B = Balls(adj, nodes, rmax)
    allow = list(range(B.n)) if allowed is None else sorted(B.idx[v] for v in allowed if v in B.idx)
    ub, seq = None, None
    for k in range(lb, rmax + 1):
        s = greedy(B, k, allow)
        if s is not None:
            ub, seq = k, s
            break
    out = dict(lower_bound=lb, parts=sh, upper_bound=ub, exact=False, steps=0)
    if ub is None:
        out["note"] = "no cover found with the allowed sources"
        return out
    proved = lb
    for k in range(lb, ub):
        try:
            got, st = exact(B, k, allow, budget - out["steps"])
        except Budget:
            out["steps"] = budget
            break
        out["steps"] += st
        if got is not None:
            ub, seq = k, [x for _, x in sorted(got, key=lambda p: -p[0])]
            break
        proved = k + 1
    else:
        proved = ub
    if proved == ub:
        out["exact"] = True
    out.update(upper_bound=ub, lower_bound_proved=proved, b=ub if out["exact"] else None)
    names = [B.order[i] for i in seq]
    names += [None] * (ub - len(names))                    # rounds with nothing new to light
    rounds = play(adj, nodes, [n for n in names], None if allowed is None else allowed)
    if rounds is None or rounds > ub:
        raise AssertionError("a burning sequence failed when played round by round")
    out["sequence"] = [n for n in names if n is not None]
    return out


# ------------------------------------------------------------------ known-answer tests
def path(n):
    return {i: {j for j in (i - 1, i + 1) if 0 <= j < n} for i in range(n)}


def cycle(n):
    return {i: {(i - 1) % n, (i + 1) % n} for i in range(n)}


def brute(adj, nodes):
    """b(G) by trying every sequence of distinct sources under the strict rule: each round the fire spreads; if all
    burn, the process ends that round; otherwise the round's source must be unburned when lit."""
    nodes = sorted(nodes)
    for k in range(1, len(nodes) + 1):
        for seq in itertools.permutations(nodes, k):
            burned = set()
            for t, x in enumerate(seq, 1):
                burned |= {v for u in burned for v in adj.get(u, ())}
                if burned >= set(nodes):
                    return t
                if x in burned:
                    break
                burned.add(x)
                if burned >= set(nodes):
                    return t
    return None


def selftest():
    fails = []
    small = [("path %d" % n, path(n)) for n in range(1, 8)] + [("cycle %d" % n, cycle(n)) for n in range(3, 8)] + [
        ("complete 4", {i: {j for j in range(4) if j != i} for i in range(4)}),
        ("star 1+5", {0: {1, 2, 3, 4, 5}, **{i: {0} for i in range(1, 6)}}),
        ("three isolated", {0: set(), 1: set(), 2: set()}),
        ("path 3 and path 2", {0: {1}, 1: {0, 2}, 2: {1}, 3: {4}, 4: {3}}),
        ("spider", {0: {1, 3, 5}, 1: {0, 2}, 2: {1}, 3: {0, 4}, 4: {3}, 5: {0, 6}, 6: {5}})]
    for name, g in small:
        want = brute(g, g)
        got = burning_number(g, g)
        if not got["exact"] or got["b"] != want:
            fails.append(f"{name}: brute force gives {want}, the search gives {got.get('b')} (exact {got['exact']})")
    for n in (9, 10, 16, 17, 25, 30):                       # the known values b(P_n) = b(C_n) = ceil(sqrt(n))
        for name, g in (("path", path(n)), ("cycle", cycle(n))):
            got = burning_number(g, g)
            if not got["exact"] or got["b"] != math.ceil(math.sqrt(n)):
                fails.append(f"{name} {n}: got {got.get('b')}, known {math.ceil(math.sqrt(n))}")
    if lower_bound(path(10), path(10))[0] != 4:
        fails.append("the lower bound on a path of 10 is not ceil(sqrt(10)) = 4")
    g = path(5)                    # worked by hand: sources only in {0, 1}; with k = 3 the farthest reach is 1 + 2 = 3 < 4;
    r = burning_number(g, g, allowed={0, 1})        # with k = 4 the radius-3 ball at 1 covers 0..4. So exactly 4 (free sources: 3)
    if not r["exact"] or r["b"] != 4 or any(x not in (0, 1) for x in r["sequence"]):
        fails.append(f"sources limited to one end of a path of five: got {r.get('b')}, worked by hand 4")
    if play(path(4), path(4), [1, 3]) != 2 or play(path(4), path(4), [0, 3]) is not None:
        fails.append("the round-by-round process gives a wrong answer on a path of four")
    return fails, len(small) + 12 + 3


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--selftest", action="store_true")
    ap.parse_args()
    fails, n = selftest()
    if fails:
        print("KNOWN-ANSWER TEST FAILED:")
        print("\n".join("  " + f for f in fails))
        return 1
    print(f"known-answer tests: all {n} passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
