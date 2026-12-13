#!/usr/bin/env python3
"""Known-answer tests for the open-weight matcher across two vaults (vault_match.py), each with a planted case.

Every run here is on two small vaults this file writes in a temporary folder, in a temporary study home that
holds unchanged copies of the study's reader, its baseline, and the baseline's rules file. Nothing is written
to a real study, and no real vault is read.

Most cases talk to a stand-in for Ollama that this file starts on 127.0.0.1 at a free port: it answers the four
calls the script may make, turns a text into a fixed bag-of-words vector, refuses a text of more than 60 words
as too long, and logs every request, so the tests can see exactly what the script sent. The last case runs the
script's own self-test against the real local model, only if Ollama is already running with it; this file
never starts or stops Ollama.

    python3 -B tests/test_match.py
"""
import sys

sys.dont_write_bytecode = True

import hashlib
import http.client
import http.server
import json
import math
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
import vault_match  # noqa: E402

CF = Path(__file__).resolve().parent.parent.parent / "crossfield"
RULES = "baseline_prerun_2026-11-14.md"
SCRIPT = APP / "vault_match.py"
FAKE = "fake-embed:1"
FAKE_DIGEST = "d" * 64
DIM = 1024
CONTEXT_WORDS = 60
STOP = {"the", "and", "for", "with", "each", "their", "into", "from", "that", "this"}
cases = []


def ok(cond, label, detail=""):
    cases.append((bool(cond), label))
    print(("  ok    " if cond else "  FAIL  ") + label + ("" if cond or not detail else f"\n        {detail}"))


TOPICS = (("mitochondri", "atp", "phosphorylation", "electron"), ("tide", "moon", "lunar", "gravity", "sea"),
          ("glutamate", "receptor", "synaptic"), ("bread", "flour", "oven", "sourdough"), ("tax", "payments", "quarterly"))


def fake_vector(text):
    """A planted stand-in for a model that knows topics: each word of three letters or more, not in a short stop
    list, is counted into one of DIM slots, and a word that starts with one of five fixed topic stems adds 3 to
    that topic's own slot. So two planted notes on one topic score high even when their other words differ."""
    v = [0.0] * (DIM + len(TOPICS))
    for w in re.findall(r"[a-z0-9]{3,}", text.lower()):
        if w not in STOP:
            v[int(hashlib.sha256(w.encode()).hexdigest(), 16) % DIM] += 1.0
            for k, stems in enumerate(TOPICS):
                if w.startswith(stems):
                    v[DIM + k] += 3.0
    return v


class Fake:
    def __init__(self):
        self.log, self.accepted = [], []
        fake = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def send(self, code, obj):
                raw = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                fake.log.append(("GET", self.path, None))
                if self.path == "/api/version":
                    return self.send(200, {"version": "0.0.0-fake"})
                if self.path == "/api/tags":
                    return self.send(200, {"models": [{"name": FAKE, "model": FAKE, "size": 12345, "digest": FAKE_DIGEST,
                                                       "modified_at": "2026-11-16T00:00:00Z",
                                                       "details": {"family": "fake", "parameter_size": "0", "quantization_level": "none"}}]})
                return self.send(404, {"error": "not found"})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                fake.log.append(("POST", self.path, body))
                if self.path == "/api/show":
                    if body.get("model") != FAKE:
                        return self.send(404, {"error": "model not found"})
                    return self.send(200, {"capabilities": ["embedding"], "license": "Planted License\nfor tests",
                                           "parameters": "num_ctx 64", "model_info": {"general.architecture": "fake",
                                           "fake.context_length": 64, "fake.embedding_length": DIM + len(TOPICS), "general.parameter_count": 0}})
                if self.path == "/api/embed":
                    text = body.get("input")
                    if body.get("model") != FAKE:
                        return self.send(404, {"error": "model not found"})
                    n = len(text.split())
                    if n > CONTEXT_WORDS:
                        return self.send(400, {"error": "the input length exceeds the context length"})
                    fake.accepted.append(text)
                    return self.send(200, {"model": FAKE, "embeddings": [fake_vector(text)], "prompt_eval_count": n})
                return self.send(404, {"error": "not found"})

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.srv.server_port
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


def study(td, name):
    home = td / name
    (home / "out").mkdir(parents=True)
    for f in ("crossfield_bridge.py", "crossfield_baseline.py"):
        shutil.copy2(CF / f, home / f)
    shutil.copy2(CF / "out" / RULES, home / "out" / RULES)
    return home


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def run(*args):
    return subprocess.run([sys.executable, "-B", str(SCRIPT), *map(str, args)], capture_output=True, text=True, timeout=300)


def cos(u, v):
    nu, nv = math.sqrt(sum(x * x for x in u)), math.sqrt(sum(x * x for x in v))
    return sum(a * b for a, b in zip(u, v)) / (nu * nv)


X_NOTES = {
    "Mitochondria.md": "Mitochondria make most cell energy by oxidative phosphorylation along the inner membrane.",
    "Receptors.md": "Metabotropic glutamate receptor signaling shapes synaptic plasticity during learning.",
    "Bread.md": "Sourdough bread needs flour, water, salt, a lively starter and a very hot oven.",
    "Tides long.md": " ".join(["Ocean tides rise twice daily because lunar gravity pulls seawater toward the moon."] * 30),
}
Y_NOTES = {
    "Cell power.md": "Inner membrane proteins of mitochondria drive cell energy production through the electron transport chain.",
    "Receptors.md": "Metabotropic glutamate receptor signaling shapes synaptic plasticity during learning.",
    "Moon and sea.md": "Lunar gravity pulls seawater, so ocean tides rise twice daily along every coast.",
    "Taxes.md": "Quarterly estimated payments are due in April, June, September and January.",
}
TITLE_WORDS = ("Mitochondria", "Receptors", "Bread", "Tides", "Cell power", "Moon and sea", "Taxes")


def main():
    if not (CF / "crossfield_baseline.py").is_file() or not (CF / "out" / RULES).is_file():
        ok(False, "the study's baseline and its rules file are on this Mac")
        return 1
    before = sorted(os.listdir(CF / "out"))
    fake = Fake()
    try:
        with tempfile.TemporaryDirectory(prefix="toolkit_match_") as td:
            td = Path(td).resolve()
            home = study(td, "study")
            x, y = td / "Vault_X", td / "Vault_Y"
            x.mkdir()
            y.mkdir()
            for n, t in X_NOTES.items():
                (x / n).write_text(t)
            for n, t in Y_NOTES.items():
                (y / n).write_text(t)
            (x / "README.md").write_text(Y_NOTES["Receptors.md"])     # planted: a front page with the same text as a note in Y; never proposed
            base = ["--crossfield", home, "--model", FAKE, "--port", fake.port]

            print("Checks that need no model")
            fails, n = vault_match.selftest_math()
            ok(not fails and n == 11, "the script's own checks of its guards, ranks, long-text split, far-apart pairs, nearest rank and one-to-one matching pass", str(fails))

            print("The script, against the stand-in")
            r = run(*base, "--selftest")
            ok(r.returncode == 0 and "all 20 passed" in r.stdout, "its own planted-note self-test passes", r.stdout + r.stderr)
            fake.log.clear()
            fake.accepted.clear()
            r = run(*base, "--a", x, "--b", y)
            ok(r.returncode == 0 and "counts only; nothing written" in r.stdout and sorted(os.listdir(home / "out")) == [RULES],
               "with no result paths it prints counts and writes nothing", r.stdout + r.stderr)
            ok(not any(w in r.stdout for w in TITLE_WORDS), "its printed output holds no note name", r.stdout)
            ok("notes split to fit the model: 1 and 0" in r.stdout, "the one planted note longer than the model's context is split, and only it", r.stdout)
            ok("front pages and shared names: 1 and 0" in r.stdout and "pairs scored: 16;" in r.stdout,
               "the planted front page is left out: 16 pairs scored, not 20", r.stdout)
            calls = {(m, p) for m, p, _ in fake.log}
            ok(calls <= set(vault_match.ENDPOINTS) and ("POST", "/api/embed") in calls, "it makes only the four allowed calls", str(calls))
            embeds = [b for m, p, b in fake.log if p == "/api/embed"]
            ok(all(b["truncate"] is False and b["model"] == FAKE and isinstance(b["input"], str) for b in embeds),
               "every embedding request is one text, for the named model, with truncation off")
            sent = {b["input"] for b in embeds}
            want = {"clustering: " + Path(n).stem + "\n" + t for n, t in list(X_NOTES.items()) + list(Y_NOTES.items()) if not n.startswith("Tides")}
            ok(want <= sent, "each short note is sent as the prefix, then its title, then its body: the TF-IDF text", str(sorted(want - sent))[:300])
            long_text = "Tides long\n" + X_NOTES["Tides long.md"]
            first = ["clustering:", "Tides", "long", "Ocean", "tides"]                          # not the self-test's own long note
            k = next((i for i, s in enumerate(fake.accepted) if s.split()[:5] == first), None)
            pieces = []
            if k is not None:
                for s in fake.accepted[k:]:
                    pieces.append(s)
                    if sum(len(p.split()) - 1 for p in pieces) >= len(long_text.split()):
                        break
            joined = " ".join(" ".join(p.split()[1:]) for p in pieces)
            ok(len(pieces) >= 2 and all(p.startswith("clustering: ") and len(p.split()) <= CONTEXT_WORDS for p in pieces)
               and joined.split() == long_text.split(),
               "the long note is sent in pieces that each carry the prefix and fit the context, and together hold the whole note, in order",
               f"{len(pieces)} pieces")

            print("A run that writes, with a rules file fixed beforehand")
            rules = td / "match_rules.md"
            rules.write_text(f'Planted rules.\n\nmodel: {FAKE}\nprefix: "clustering: "\ncutoff: 0.5\n')
            counts, private = home / "out" / "m_counts.json", home / "out" / "m_private.json"
            r = run(*base, "--a", x, "--b", y, "--out", counts)
            ok(r.returncode != 0 and not counts.exists(), "an output path without a rules file is refused", r.stdout + r.stderr)
            r = run(*base, "--a", x, "--b", y, "--rules", rules, "--out", counts, "--private", private)
            ok(r.returncode == 0 and counts.is_file() and private.is_file(), "with a rules file it writes both result files", r.stdout + r.stderr)
            if not (counts.is_file() and private.is_file()):
                raise SystemExit("matcher tests FAIL: no result files to check; the remaining cases were not run")
            c = json.loads(counts.read_text())
            ok(c["model"]["name"] == FAKE and c["model"]["digest"] == FAKE_DIGEST and c["model"]["size"] == 12345 and c["prefix"] == "clustering: ",
               "the counts file records the model's name, digest and size as Ollama reports them, and the prefix")
            ok(c["rules_sha256"] == hashlib.sha256(rules.read_bytes()).hexdigest() and c["at_cutoffs"][0]["cutoff"] == 0.5,
               "the counts file records the rules file's hash and its cutoff")
            ctext = counts.read_text()
            ok(not any(w in ctext for w in TITLE_WORDS) and '"score"' not in ctext, "the counts file holds no note name and no pair's score")
            p = json.loads(private.read_text())
            prop = p["proposed"]
            ok(prop and all(q["score"] >= 0.5 for q in prop) and [q["score"] for q in prop] == sorted((q["score"] for q in prop), reverse=True),
               "the private file lists the proposed pairs, all at or above the cutoff, highest first")
            ok(len(prop) == c["at_cutoffs"][0]["pairs_passed"], "the private file's count equals the counts file's")
            ap = p["all_pairs"]
            ok(ap["left_out_a"] == ["note:README.md"] and not any("README" in q["a"] for q in prop),
               "the front page is never proposed, though its text equals a note on the other side")
            ok(len(ap["pairs"]) == c["pairs"] == (len(ap["a_ids"]) - 1) * len(ap["b_ids"])
               and all(abs(s - q["score"]) < 1e-15 for q in prop for i, j, s, _ in ap["pairs"] if (ap["a_ids"][i], ap["b_ids"][j]) == (q["a"], q["b"])),
               "the private file keeps every pair's two scores, and they agree with the proposed pairs")
            ok(all("tfidf" in q and "tfidf_at_or_above_bar" in q for q in prop), "each proposed pair carries its plain TF-IDF score beside it")
            short = {(q["a"], q["b"]): q["score"] for q in prop if "Tides" not in q["a"]}
            exp = {}
            for na, ta in X_NOTES.items():
                for nb, tb in Y_NOTES.items():
                    if na.startswith("Tides"):
                        continue
                    s = cos(fake_vector("clustering: " + Path(na).stem + "\n" + ta), fake_vector("clustering: " + Path(nb).stem + "\n" + tb))
                    if s >= 0.5:
                        exp[("note:" + na, "note:" + nb)] = s
            ok(set(short) == set(exp) and all(abs(short[k] - exp[k]) < 1e-9 for k in exp),
               "the scores equal cosines worked out here, apart from the script, from the same vectors", f"{short} vs {exp}")
            ok(("note:Receptors.md", "note:Receptors.md") in short and abs(short[("note:Receptors.md", "note:Receptors.md")] - 1) < 1e-12,
               "the two identical notes are proposed, at a score of 1")
            r = run(*base, "--a", x, "--b", y, "--rules", rules, "--out", counts, "--private", private)
            ok(r.returncode != 0 and "refusing to overwrite" in r.stdout + r.stderr, "an earlier result is never overwritten")

            print("Vault order")
            r1, r2 = run(*base, "--a", x, "--b", y), run(*base, "--a", y, "--b", x)
            pick = lambda s: [ln for ln in s.splitlines() if ln.startswith(("model cosine", "pairs at or above"))]
            ok(r1.returncode == 0 and pick(r1.stdout) == pick(r2.stdout) and pick(r1.stdout), "the counts do not depend on which vault is named first",
               "\n".join(pick(r1.stdout) + pick(r2.stdout)))

            print("Refusals")
            fake.log.clear()
            for h in ("localhost", "10.0.0.1", "0.0.0.0"):
                r = run(*base, "--host", h, "--a", x, "--b", y)
                ok(r.returncode != 0 and "refusing host" in r.stdout + r.stderr, f"host {h} is refused", r.stdout + r.stderr)
            ok(fake.log == [], "a refused host makes no call at all")
            bad = td / "bad_rules.md"
            bad.write_text(f'model: {FAKE}\nprefix: "search_document: "\ncutoff: 0.5\n')
            r = run(*base, "--a", x, "--b", y, "--rules", bad, "--out", td / "c2.json", "--private", td / "p2.json")
            ok(r.returncode != 0 and "STOP" in r.stdout + r.stderr and not (td / "c2.json").exists(), "a rules file whose prefix differs from the run's stops it")
            bad.write_text(f'model: {FAKE}\nprefix: "clustering: "\n')
            r = run(*base, "--a", x, "--b", y, "--rules", bad, "--out", td / "c2.json", "--private", td / "p2.json")
            ok(r.returncode != 0 and "cutoff" in r.stdout + r.stderr and not (td / "c2.json").exists(), "a rules file with no cutoff stops it")
            fake.log.clear()
            r = run("--crossfield", home, "--model", "absent:1", "--port", fake.port, "--a", x, "--b", y)
            ok(r.returncode != 0 and "never downloads" in r.stdout + r.stderr, "a model Ollama does not have stops the run", r.stdout + r.stderr)
            ok(not any(p == "/api/pull" for _, p, _ in fake.log), "no download is ever asked for")
            r = run("--crossfield", home, "--model", FAKE, "--port", free_port(), "--a", x, "--b", y)
            ok(r.returncode == 3 and "Ollama is not running" in r.stdout and "Nothing written" in r.stdout, "with nothing listening it says Ollama is not running and exits", r.stdout + r.stderr)
            r = run(*base, "--a", x, "--b", x)
            ok(r.returncode != 0 and "same folder" in r.stdout + r.stderr, "one folder named twice is refused")
            src = SCRIPT.read_text()
            ok(not re.search(r"^\s*(import|from)\s+(urllib|requests|socket|subprocess|httpx|aiohttp)\b", src, re.M) and "/api/pull" not in src.replace('"/api/pull", {"model": "x"}', ""),
               "the script uses no other network library and names no download call outside its own refusal check")
            ok(sorted(os.listdir(home / "out")) == sorted([RULES, "m_counts.json", "m_private.json"]), "the planted study's out folder holds only what the tests wrote")

            print("Rule B: the cutoff from inside each vault")
            pv, qv = td / "Vault_P", td / "Vault_Q"
            pv.mkdir()
            qv.mkdir()
            pool = [f"term{m:02d}" for m in range(60)]
            chain = {(0, 1), (1, 2), (0, 2)}                     # planted: P00 links to P01, P01 to P02, so these three are near
            texts = {}
            for side, folder, off in (("P", pv, 0), ("Q", qv, 7)):
                for k in range(50):
                    words = " ".join(pool[(k * s + off) % 60] for s in (1, 2, 3, 5, 8, 13))
                    link = {0: " [[P01]]", 1: " [[P02]]"}.get(k, "") if side == "P" else ""
                    texts[(side, k)] = f"{side}{k:02d}\n{words}{link}"
                    (folder / f"{side}{k:02d}.md").write_text(words + link)
            (pv / "index.md").write_text(" ".join(pool))               # planted: a front page with no links and every word; left out of rule B and of proposals
            vec = {key: fake_vector("clustering: " + t) for key, t in texts.items()}
            far = sorted(cos(vec[(s, i)], vec[(s, j)]) for s in "PQ" for i in range(50) for j in range(i + 1, 50)
                         if not (s == "P" and (i, j) in chain))
            want_cut = far[math.ceil(0.999 * len(far)) - 1]
            rb_rules = td / "rule_b.md"
            rb_rules.write_text(f'Planted rules.\n\nmodel: {FAKE}\nprefix: "clustering: "\ncutoff_rule: far-apart 0.001\n')
            bc, bp = td / "b_counts.json", td / "b_private.json"
            r = run(*base, "--a", pv, "--b", qv, "--rules", rb_rules, "--out", bc, "--private", bp)
            ok(r.returncode == 0 and bc.is_file() and bp.is_file(), "a run under rule B writes both result files", r.stdout + r.stderr)
            if bc.is_file() and bp.is_file():
                c = json.loads(bc.read_text())
                prop = {(q["a"], q["b"]) for q in json.loads(bp.read_text())["proposed"]}
                ok(c["rule_b"]["far_pairs_a"] == 1222 and c["rule_b"]["far_pairs_b"] == 1225 and len(far) == 2447,
                   "far-apart pairs are every pair inside each vault except the three a planted chain of links joins (1,222 and 1,225)", str(c["rule_b"]))
                ok(abs(c["cutoff"] - want_cut) < 1e-9, "the cutoff equals the nearest-rank value worked out here, apart from the script, from the same vectors",
                   f"{c['cutoff']} vs {want_cut}")
                cross = {(f"note:P{i:02d}.md", f"note:Q{j:02d}.md"): cos(vec[("P", i)], vec[("Q", j)]) for i in range(50) for j in range(50)}
                surely = {k for k, s in cross.items() if s >= want_cut + 1e-9}
                edge = {k for k, s in cross.items() if abs(s - want_cut) <= 1e-9}
                ok(surely and surely <= prop <= surely | edge, "the proposed pairs are the pairs across at or above that cutoff, and no others",
                   f"{len(prop)} proposed; {len(surely)} clearly above, {len(edge)} on the cutoff")
                ok("rule B" in c["rule"] and c["rule_b"]["rate"] == 0.001, "the counts file says the cutoff came from rule B, with its rate")
                r2 = run(*base, "--a", qv, "--b", pv, "--rules", rb_rules)
                ok(r2.returncode == 0 and f"{c['cutoff']:.6f}" in r2.stdout and "(1225 and 1222)" in r2.stdout and "nothing written" in r2.stdout,
                   "named the other way round, rule B gives the same cutoff, and --rules alone writes nothing", r2.stdout + r2.stderr)
                good = td / "rule_b_expected.md"
                good.write_text(rb_rules.read_text() + f"cutoff_expected: {c['cutoff']:.6f}\n")
                r3 = run(*base, "--a", pv, "--b", qv, "--rules", good)
                ok(r3.returncode == 0, "a cutoff that comes out as the rules file expects lets the run go on", r3.stdout + r3.stderr)
            bad_b = td / "rule_b_bad.md"
            bad_b.write_text(rb_rules.read_text() + "cutoff_expected: 0.123\n")
            r = run(*base, "--a", pv, "--b", qv, "--rules", bad_b, "--out", td / "bb_c.json", "--private", td / "bb_p.json")
            ok(r.returncode != 0 and "STOP" in r.stdout and not (td / "bb_c.json").exists() and not (td / "bb_p.json").exists(),
               "a cutoff that does not come out as the rules file expects stops the run, and nothing is written", r.stdout + r.stderr)
            r = run(*base, "--a", x, "--b", y, "--rules", rb_rules)
            ok(r.returncode != 0 and "needs at least 1000" in r.stdout + r.stderr, "rule B on vaults with too few far-apart pairs stops", r.stdout + r.stderr)
            both = td / "both.md"
            both.write_text(f'model: {FAKE}\nprefix: "clustering: "\ncutoff: 0.5\ncutoff_rule: far-apart 0.001\n')
            r = run(*base, "--a", pv, "--b", qv, "--rules", both)
            ok(r.returncode != 0 and "exactly one of" in r.stdout + r.stderr, "a rules file with both a number and rule B stops")

        if os.environ.get("CALLOSUM_TEST_LOCAL_MODEL") == "1":
            print("The real local model, on planted notes (only if Ollama is already running with it)")
            real = None
            try:
                cl = vault_match.Ollama()
                names = {m.get("name") for m in cl.call("GET", "/api/tags").get("models", [])}
                real = vault_match.MODEL in names
            except vault_match.OllamaDown:
                real = None
            if real:
                r = subprocess.run([sys.executable, "-B", str(SCRIPT), "--crossfield", str(CF), "--selftest"], capture_output=True, text=True, timeout=300)
                ok(r.returncode == 0 and "all 20 passed" in r.stdout, "the script's self-test passes with the real model", r.stdout + r.stderr)
            else:
                print("  skipped: Ollama is not running with " + vault_match.MODEL + " (not counted)")
    finally:
        fake.close()

    ok(sorted(os.listdir(CF / "out")) == before, "Crossfield's real out folder has the same files as before these tests")
    failed = [l for g, l in cases if not g]
    print(f"matcher tests {'PASS' if not failed else 'FAIL'}: {len(cases) - len(failed)} of {len(cases)} cases behaved as required")
    for l in failed:
        print("  failed: " + l)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
