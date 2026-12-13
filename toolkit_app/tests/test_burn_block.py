#!/usr/bin/env python3
"""Known-answer tests for graph burning (graph_burn.py) and the block model (block_model.py), planted graphs only.

    python3 -B tests/test_burn_block.py
"""
import sys

sys.dont_write_bytecode = True

import math
import subprocess
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
import graph_burn as gb   # noqa: E402
import block_model as bm  # noqa: E402

cases = []


def ok(cond, label, detail=""):
    cases.append((bool(cond), label))
    print(("  ok    " if cond else "  FAIL  ") + label + ("" if cond or not detail else f"\n        {detail}"))


def main():
    print("Graph burning")
    for script, n in (("graph_burn.py", 32), ("block_model.py", 9)):
        r = subprocess.run([sys.executable, "-B", str(APP / script), "--selftest"], capture_output=True, text=True, timeout=300)
        ok(r.returncode == 0 and f"all {n} passed" in r.stdout, f"{script}'s own known-answer tests pass", r.stdout + r.stderr)
    grid = {(x, y): {(x + dx, y + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)) if 0 <= x + dx < 2 and 0 <= y + dy < 3}
            for x in range(2) for y in range(3)}
    want = gb.brute(grid, grid)
    got = gb.burning_number(grid, grid)
    # worked by hand: the largest radius-1 ball in a 2x3 grid holds 4 vertices, so two rounds reach at most 4 + 1 = 5 < 6;
    # a radius-2 ball at a middle vertex holds all 6, so three rounds suffice
    ok(got["exact"] and got["b"] == want == 3, "a two-by-three grid burns in three rounds (worked by hand), by brute force and by the search", f"{want}, {got}")
    star = {0: {1, 2, 3, 4}, **{i: {0} for i in range(1, 5)}}
    r = gb.burning_number(star, star, allowed={1, 2, 3, 4})
    ok(r["exact"] and r["b"] == 3 and gb.burning_number(star, star)["b"] == 2,
       "a star whose fires may start only at its tips takes three rounds (worked by hand), two when the center may be lit", str(r))
    ok(gb.play(star, star, [1]) is None and gb.play(star, star, [0, 1]) == 2, "the round-by-round process: one fire at a tip is not enough; the center then a tip is")
    two = {0: {1}, 1: {0}, 2: set()}
    ok(gb.burning_number(two, two)["b"] == 2 and gb.lower_bound(two, two)[0] == 2,
       "a link plus an isolated vertex: two rounds, and the lower bound counts the separate parts")

    print("Block model")
    g = {0: {1, 2}, 1: {0, 2}, 2: {0, 1, 3}, 3: {2, 4}, 4: {3}}
    one = {i: "x" for i in g}
    lam = bm.rates(g, one)
    m2 = sum(len(v) for v in g.values())
    ok(all(abs(lam(i, j) - len(g[i]) * len(g[j]) / m2) < 1e-12 for i in g for j in g),
       "one group is the configuration model: lambda_ij = k_i k_j / 2m")
    n, K = len(g), 1
    ok(abs(bm.bic(g, one) - (-2 * bm.loglik(g, one) + (K * (K + 1) / 2 + n - K) * math.log(n * (n + 1) / 2))) < 1e-12,
       "BIC = -2 l + p ln N with p = K(K+1)/2 + n - K and N = n(n+1)/2")
    two_cl = bm.cliques(6, 6)
    truth = {i: ("L" if i < 6 else "R") for i in two_cl}
    ho = bm.heldout(two_cl, {"truth": lambda tr: bm.prob(tr, truth), "one": lambda tr: bm.prob(tr, one_of(tr))})
    ok(all(0 <= a <= 1 for v in ho.values() for a in v) and len(ho["truth"]) == 5 and
       sum(ho["truth"]) / 5 > sum(ho["one"]) / 5,
       "held out on two planted cliques, the model with the planted groups ranks hidden links above the one-group model", str(ho))

    failed = [l for c, l in cases if not c]
    print(f"burning and block-model tests {'PASS' if not failed else 'FAIL'}: {len(cases) - len(failed)} of {len(cases)} cases behaved as required")
    for l in failed:
        print("  failed: " + l)
    return 1 if failed else 0


def one_of(adj):
    return {i: "x" for i in adj}


if __name__ == "__main__":
    sys.exit(main())
