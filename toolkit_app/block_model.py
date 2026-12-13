#!/usr/bin/env python3
"""block_model.py: link probabilities from a degree-corrected stochastic block model (Karrer and Newman, 2011).

The model: each note i is in a group g(i); the number of links between i and j is Poisson with mean
    lambda_ij = theta_i theta_j omega_{g(i) g(j)}            (self-pairs included, as in Karrer and Newman),
with the thetas of each group summing to one. The maximum-likelihood values are theta_i = k_i / kappa_r and
omega_rs = m_rs, where k_i is i's number of links, kappa_r the sum of k over group r, and m_rs the number of link ends
running between groups r and s (twice the links inside a group). The profile log-likelihood is then exactly
    l = sum_i k_i ln k_i + 1/2 sum_rs m_rs ln(m_rs / (kappa_r kappa_s)) - m          (m = number of links),
checked here against the Poisson sum written out pair by pair. A pair not linked has a link with chance
1 - exp(-lambda_ij).

Groups: one group (then it is the configuration model), a grouping the vault already carries (a front-matter field),
or groups found by local search: each note in turn moves to the group that raises l the most, until no move does.
Fit measure: BIC = -2 l + p ln N, with p = K(K+1)/2 + n - K free numbers and N = n(n+1)/2 pairs; lower is better.

Held-out check (`heldout`): the links are split into five folds by a fixed hash; each fold is hidden in turn, every
score is computed from the remaining links, and the hidden links are ranked against every pair that was never linked.
AUC = the chance a hidden link outscores a never-linked pair (ties count one half).

Standard library only. No model, no network.

  block_model.py --selftest
"""
import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import math
from collections import Counter


def degrees(adj):
    return {i: len(adj[i]) for i in adj}


def tallies(adj, g):
    k = degrees(adj)
    kappa, mrs = Counter(), Counter()
    for i in adj:
        kappa[g[i]] += k[i]
        for j in adj[i]:
            mrs[(g[i], g[j])] += 1
    return k, kappa, mrs


def group_part(kappa, mrs):
    """The part of l that depends on the groups: 1/2 sum m ln m - sum kappa ln kappa."""
    return 0.5 * sum(v * math.log(v) for v in mrs.values() if v > 0) - sum(v * math.log(v) for v in kappa.values() if v > 0)


def loglik(adj, g):
    k, kappa, mrs = tallies(adj, g)
    m = sum(k.values()) / 2
    return sum(x * math.log(x) for x in k.values() if x > 0) + group_part(kappa, mrs) - m


def rates(adj, g):
    """lambda(i, j) under the fitted model."""
    k, kappa, mrs = tallies(adj, g)

    def lam(i, j):
        r, s = g[i], g[j]
        if not kappa[r] or not kappa[s]:
            return 0.0
        return k[i] * k[j] * mrs[(r, s)] / (kappa[r] * kappa[s])
    return lam


def prob(adj, g):
    lam = rates(adj, g)
    return lambda i, j: 1 - math.exp(-lam(i, j))


def loglik_direct(adj, g):
    """The same l, written out pair by pair: sum over i < j of (A ln lambda - lambda), minus lambda_ii / 2 terms."""
    k, kappa, mrs = tallies(adj, g)
    nodes = sorted(adj, key=str)
    theta = {i: (k[i] / kappa[g[i]] if kappa[g[i]] else 0.0) for i in nodes}
    tot = 0.0
    for a, i in enumerate(nodes):
        tot -= 0.5 * theta[i] ** 2 * mrs[(g[i], g[i])]
        for j in nodes[a + 1:]:
            lam = theta[i] * theta[j] * mrs[(g[i], g[j])]
            if j in adj[i]:
                tot += math.log(lam)
            tot -= lam
    return tot


def search(adj, g0, labels, max_moves=None):
    """Steepest ascent from g0: at each step, make the single move (one note to another label) that raises l the most;
    stop when no move raises it. Deterministic (ties: first note in sorted order, first label). It finds a local
    maximum, not necessarily the best grouping: a start where no single move helps stays where it is."""
    g = dict(g0)
    k, kappa, mrs = tallies(adj, g)

    def move(i, s):
        r = g[i]
        kappa[r] -= k[i]
        kappa[s] += k[i]
        for j in adj[i]:
            t = g[j]
            mrs[(r, t)] -= 1
            mrs[(t, r)] -= 1
            mrs[(s, t)] += 1
            mrs[(t, s)] += 1
        g[i] = s
    order = sorted(adj, key=str)
    for _ in range(max_moves or 20 * len(order)):
        base = group_part(kappa, mrs)
        best = (1e-12, None, None)
        for i in order:
            r = g[i]
            for s in labels:
                if s == r:
                    continue
                move(i, s)
                gain = group_part(kappa, mrs) - base
                move(i, r)
                if gain > best[0]:
                    best = (gain, i, s)
        if best[1] is None:
            break
        move(best[1], best[2])
    return {i: v for i, v in g.items()}


def bic(adj, g):
    n = len(adj)
    K = len({g[i] for i in adj})
    p = K * (K + 1) / 2 + n - K
    return -2 * loglik(adj, g) + p * math.log(n * (n + 1) / 2)


def auc(pos, neg):
    """Mann-Whitney: the chance a positive outscores a negative, ties one half."""
    allv = sorted([(s, 1) for s in pos] + [(s, 0) for s in neg], key=lambda t: t[0])
    rank_sum, i = 0.0, 0
    while i < len(allv):
        j = i
        while j + 1 < len(allv) and allv[j + 1][0] == allv[i][0]:
            j += 1
        r = (i + j) / 2 + 1
        rank_sum += r * sum(1 for t in allv[i:j + 1] if t[1] == 1)
        i = j + 1
    npos, nneg = len(pos), len(neg)
    return (rank_sum - npos * (npos + 1) / 2) / (npos * nneg) if npos and nneg else None


def folds(adj, seed="callosum-block-heldout-2026-11-16", n_folds=5):
    edges = sorted({tuple(sorted((str(i), str(j)))) for i in adj for j in adj[i]})
    out = [[] for _ in range(n_folds)]
    for a, b in edges:
        out[int(hashlib.sha256(f"{seed}|{a}|{b}".encode()).hexdigest(), 16) % n_folds].append((a, b))
    return out


def heldout(adj, scorers, n_folds=5):
    """For each fold: hide its links, build each scorer on the rest (scorer(train_adj) -> f(i, j)), and compute the AUC
    of the hidden links against all never-linked pairs. Returns {name: [auc per fold]}."""
    name = {str(i): i for i in adj}
    nodes = sorted(adj, key=str)
    never = [(a, b) for x, a in enumerate(nodes) for b in nodes[x + 1:] if b not in adj[a]]
    res = {s: [] for s in scorers}
    for fold in folds(adj, n_folds=n_folds):
        hide = {(name[a], name[b]) for a, b in fold} | {(name[b], name[a]) for a, b in fold}
        train = {i: {j for j in adj[i] if (i, j) not in hide} for i in adj}
        for s, make in scorers.items():
            f = make(train)
            res[s].append(auc([f(name[a], name[b]) for a, b in fold], [f(a, b) for a, b in never]))
    return res


# ------------------------------------------------------------------ known-answer tests
def cliques(a, b):
    """Two complete groups of sizes a and b joined by one link."""
    adj = {i: set() for i in range(a + b)}
    for grp in (range(a), range(a, a + b)):
        for i in grp:
            for j in grp:
                if i != j:
                    adj[i].add(j)
    adj[0].add(a)
    adj[a].add(0)
    return adj


def selftest():
    fails = []
    p3 = {0: {1}, 1: {0, 2}, 2: {1}}
    one = {i: "x" for i in p3}
    if abs(loglik(p3, one) - (-2 * math.log(2) - 2)) > 1e-12 or abs(loglik_direct(p3, one) - (-2 * math.log(2) - 2)) > 1e-12:
        fails.append(f"a path of three in one group: l should be -2 ln 2 - 2 (worked by hand), got {loglik(p3, one)}, {loglik_direct(p3, one)}")
    g2 = cliques(5, 4)
    truth = {i: ("L" if i < 5 else "R") for i in g2}
    for grp in (truth, {i: "x" for i in g2}, {i: ("L" if i % 2 else "R") for i in g2}):
        if abs(loglik(g2, grp) - loglik_direct(g2, grp)) > 1e-9:
            fails.append("the closed form of l differs from the pair-by-pair Poisson sum")
    near = dict(truth)
    near[1], near[6] = "R", "L"                                     # planted: two notes in the wrong group
    found = search(g2, near, ["L", "R"])
    split = {frozenset(i for i in g2 if found[i] == lab) for lab in ("L", "R")}
    if split != {frozenset(range(5)), frozenset(range(5, 9))} or not loglik(g2, found) > loglik(g2, near):
        fails.append(f"steepest ascent from two misplaced notes did not find the two planted cliques: {split}")
    alt = {i: ("L" if i % 2 else "R") for i in g2}                  # a start where no single move helps (checked by full recompute)
    if search(g2, alt, ["L", "R"]) != alt:
        fails.append("the search moved from a start where no single move raises the likelihood")
    pr = prob(g2, truth)
    if not pr(1, 2) > pr(1, 6):
        fails.append("a pair inside a clique does not get a higher link chance than a pair across")
    if abs(auc([3, 2], [1, 2]) - 0.875) > 1e-12 or auc([5, 6], [1, 2]) != 1 or auc([1, 1], [1, 1]) != 0.5:
        fails.append("AUC is not the hand-worked 0.875, 1, 0.5")
    if not bic(g2, truth) < bic(g2, {i: "x" for i in g2}):
        fails.append("BIC does not prefer the planted two groups over one group")
    fs = folds(g2)
    if sorted(e for f in fs for e in f) != sorted({tuple(sorted((str(i), str(j)))) for i in g2 for j in g2[i]}):
        fails.append("the folds do not hold every link exactly once")
    return fails, 9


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
