"""Regression tests on invented inputs only. Optional Lean and the compiled truth table."""

import argparse, ast, copy, itertools, random, subprocess, sys, tempfile
from pathlib import Path

sys.dont_write_bytecode = True
here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "toolkit_app"))
import lenses as m, link_scores, records, studio


def rejects(fn, s=""):
    try:
        fn()
    except (ValueError, LookupError) as e:
        assert s in str(e), str(e)
        return
    raise AssertionError("Unexpected success " + s)


def release(lean):
    truth = []
    if lean:
        proc = subprocess.run(
            [lean, str(here / "StageOne.lean")], capture_output=True, text=True, check=True
        )
        print(proc.stdout.strip())
        assert "sorry" not in proc.stdout + proc.stderr
        truth = ast.literal_eval(proc.stdout.strip().splitlines()[-1])
        assert truth == [255]
    got = []
    with tempfile.TemporaryDirectory() as folder:
        r = records.Records(Path(folder))
        q = r.create("Demo", "Prompt", "")
        v = dict(
            name="Example",
            audience="Neighbors",
            rule="Give details",
            source="https://example.org",
            date="2026-01-01",
            implication="Provide code",
            role="target",
        )
        data = {k: k + " example" for k in records.FIELDS}
        data["choice"] = "start"

        def put(q, fields, v):
            return r.update(dict(id=q["id"], version=q["version"], fields=fields, venues=v))

        full = put(q, data, [v])
        assert not full["missing"]
        for ix in range(256):
            # Use a fresh stored draft and actual export path for each Boolean state.
            t = r.create("Study", "Example", "")
            fields = dict(data)
            for bit, key in [
                (1, "question"),
                (2, "estimand"),
                (3, "stakes"),
                (5, "release"),
                (6, "obligations"),
            ]:
                if not ix & (1 << bit):
                    fields[key] = "TBD"
            if not ix & 128:
                fields["choice"] = "park"
            t = put(t, fields, [v] if ix & 16 else [])
            candidate = {"id": t["id"], "version": t["version"] - (1 - ix % 2)}
            if not ix & 1:
                rejects(lambda: r.export(candidate), "different tab")
                assert not (r.path(t["id"]) / "exports").exists()
            else:
                exp = r.export(candidate)
                dest = Path(exp["directory"]) / "PROCESS_LEDGER.md"
                assert dest.exists() == ("PROCESS_LEDGER.md" in exp["docs"])
                if dest.exists():
                    got.append(ix)
                    for k in [
                        "question",
                        "estimand",
                        "stakes",
                        "obligations",
                        "release",
                        "route",
                        "shape",
                    ]:
                        assert data[k] in dest.read_text()
        assert got == [255] and (not lean or got == truth)
        print("Stage 1 exporter admitted", got, "from 256 Boolean combinations")
        for field in records.REQUIRED:
            clone = dict(full)
            clone[field] = " pending "
            assert "PROCESS_LEDGER.md" not in records.documents(clone)
        for key in set(records.VFIELDS) - {"snapshot"}:
            clone = copy.deepcopy(full)
            clone["venues"][0][key] = "?"
            assert "PROCESS_LEDGER.md" not in records.documents(clone)
        rejects(lambda: put(full, data, [v, v]), "one target")
        held = put(full, data, [dict(v, barrier="No sharing permitted")])
        held = put(held, data, [dict(v, barrier="No sharing permitted")])
        assert "PROCESS_LEDGER.md" not in records.documents(held)
        assert not records.make_plan(held)["plan"]["choice"]
        full = put(held, data, [v])
        full = put(full, data, [v])
        for k in (
            "estimand",
            "stakes",
            "shape",
            "release",
            "question",
            "route",
            "control",
            "obligations",
        ):
            t = put(full, dict(data, **{k: "New text"}), [v])
            assert t["choice"] == "" and t["missing"] and not t["decided"]
            full = put(t, data, [v])
            assert not full["missing"]
        t = put(full, data, [dict(v, rule="Changed")])
        assert not t["choice"]
        exp = r.export(dict(id=t["id"], version=t["version"]))
        f = Path(exp["directory"]) / "QUESTION_RECORD.md"
        f.write_text("External change")
        rejects(lambda: r.export(dict(id=t["id"], version=t["version"])), "preserved")
        assert f.read_text() == "External change"
        c = records.literature(
            "TY  - JOUR\nJO  - J\nDO  - 10.1/a\nER  - \nTY  - JOUR\nJF  - J\nDO  - https://doi.org/10.1/A\nER  - "
        )
        assert c["duplicates"] == 1 and c["journals"] == [dict(name="J", count=1)]
    print("Field omissions, policy changes, stale copies, RIS and overwrite protection pass")


def rank(vs):
    pivots = {}
    for v in vs:
        v = set(v)
        while v:
            k = min(v)
            if k not in pivots:
                pivots[k] = v
                break
            v = v ^ pivots[k]
    return len(pivots)


def betti(n, edges):
    # Direct kernel/image dimensions in the full edge basis.
    one = rank(edges)
    two = rank(
        [
            cs
            for t in itertools.combinations(range(n), 3)
            if (cs := list(itertools.combinations(t, 2))) and all(x in edges for x in cs)
        ]
    )
    return n - one, len(edges) - one - two


def verify_bars():
    rng = random.Random(41)
    count = 0
    for n in range(4, 9):
        pairs = list(itertools.combinations(range(n), 2))
        for iteration in range(64):
            sim = {
                edge: float((iteration >> i) & 1) if n == 4 else rng.randrange(6) / 5
                for i, edge in enumerate(pairs)
            }
            d = m.topology(n, sim)
            for threshold in sorted(set(sim.values()) | {0.0, 0.5, 1.0}):
                truth = betti(n, {k for k, v in sim.items() if v >= threshold})
                calc = (
                    n - sum(-threshold >= t for t in d["merges"]),
                    sum(b <= -threshold < e for b, e in d["bars"]),
                )
                assert calc == truth, (truth, calc)
                count += 1
    cycle = {edge: float(edge not in [(0, 2), (1, 3)]) for edge in itertools.combinations(range(4), 2)}
    assert m.topology(4, cycle)["bars"] == [(-1.0, 0.0)]
    assert not m.topology(3, {(0, 1): 1, (1, 2): 1, (0, 2): 1})["bars"]

    def brute(x, y):
        if not x:
            return max([(d - c) / 2 for c, d in y] + [0])
        a, b = x[0]
        return min(
            [max((b - a) / 2, brute(x[1:], y))]
            + [
                max(abs(a - c), abs(b - d), brute(x[1:], y[:i] + y[i + 1 :]))
                for i, (c, d) in enumerate(y)
            ]
        )

    for i in range(100):
        x, y = (
            [tuple(sorted([rng.random(), rng.random()])) for _ in range(rng.randrange(5))]
            for _ in range(2)
        )
        assert m.bottleneck(x, y) == brute(x, y)
    assert m.bottleneck([(-1.0, 0.0)], [(-0.875, 0.125)]) == 0.125
    print(
        "Topology matches full boundary ranks at",
        count,
        "thresholds and 100 exhaustive small diagram matchings",
    )


def workspace():
    with tempfile.TemporaryDirectory() as tmp:
        s = studio.Studio(tmp)

        def act(op, **kw):
            return s.action(op, kw, None)

        a = act(
            "create", name="Map A", notes=[dict(title="One", body="---\ntitle: Two\n---\nLocal note.")]
        )
        b = act("create", name="Map B", notes=[dict(title="One"), dict(title="Two")])
        p = dict(a=a["id"], b=b["id"])
        r = act("analyze", **p)
        assert len(r["ambiguous"]) == 2 and not r["glue"]
        g = dict(p, file=r["file"], i=0, j=0)
        act("mark", **g, mark="same")
        rejects(lambda: act("methods", **g), "changed")
        r = act("analyze", **p)
        assert len(r["glue"]) == 1 and r["glue"][0]["confirmed"]
        rejects(lambda: act("mark", **dict(g, file=r["file"], j=1), mark="same"), "confirmed")
        old = act("note", id=a["id"], file="One.md")
        act("edit-note", id=a["id"], **dict(old, body="Changed"))
        rejects(lambda: act("edit-note", id=a["id"], **old), "changed")
        rejects(lambda: act("methods", **dict(g, file=r["file"])), "changed")
        rejects(lambda: act("note", id=a["id"], file="../One.md"))
        rejects(lambda: act("edit-note", id=a["id"], file="", title="../Other", body=""))
        x, y = act("example")
        p = dict(a=x["id"], b=y["id"])
        r = act("analyze", **p)
        assert (len(r["glue"]), len(r["scored"]), len(r["similar"]["candidates"])) == (3, 29, 4)
        d = act("methods", **p, file=r["file"])
        assert (
            len(d["names"]) == 21
            and len(d["pairs"]) == 210
            and len(d["arrows"]) == 27
            and len(d["edges"]) == 25
        )
        assert abs(sum(d["scenarios"]["0.6"][0]["net"])) < 1e-10
        assert not r["stale"]
        z = r["scored"][0]
        assert z["ra"] == sum(1 / t["links"] for t in z["through"]) and abs(z["ra"] - 5 / 6) < 1.0e-12
        card = act("keep", **p, file=r["file"], i=z["a"], j=z["b"], list="pairs", why="Bridge")[0]
        act("annotate", id=card["id"], note="Visit the park")
        act("forecast", id=card["id"], percent=70)
        rejects(lambda: act("forecast", id=card["id"], percent=20))
        rejects(lambda: act("outcome", id=card["id"], outcome="no"))
        act("annotate", id=card["id"], note="New plan")
        hist = act("outcome", id=card["id"], outcome="unknown")["forecasts"][0]
        assert hist["plan"] == "Visit the park" and hist["example"]
        rejects(lambda: act("outcome", id=card["id"], outcome="yes"))
        assert act("unkeep", id=card["id"]) == []
        assert len(act("analyze", **p, mode="connect")["connect"]["items"]) == 49
    print(
        "Ambiguous and confirmed joins, source drift, private notes, coverage, decisions, forecasts and model pass"
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--lean")
    args = ap.parse_args()
    release(args.lean)
    verify_bars()
    workspace()
    fail, n = link_scores.selftest()
    assert not fail and n == 13
    print("13 checks including pinned engine source and planted records passed")
