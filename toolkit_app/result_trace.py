"""Record and check local input and result fingerprints."""
import argparse
import datetime
import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SUFFIX = ".trace.json"
SUPERSEDED = re.compile(r".*\.trace\.\d+\.json$")
CODE = {".py", ".jl", ".r", ".sh", ".m", ".js", ".ts", ".rs", ".c", ".cc", ".cpp", ".h", ".f90", ".ipynb", ".sage", ".wl", ".lean"}
# Programs asked for "--version": only interpreters and compilers known to print a version and exit.
INTERPRETER = re.compile(r"^(python[\d.]*|pypy[\d.]*|julia|Rscript|R|node|deno|bun|sage|octave|lean|ruby|perl|java|cargo|gcc|g\+\+|clang|clang\+\+|gfortran|bash|zsh|sh)$")
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv"}
SESSION_VAR = "CLAUDE_CODE_SESSION_ID"   # set by Claude Code in each of its sessions; the tool reads it, nobody types it


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha_tree(d):
    rows, total = [], 0
    for root, dirs, files in os.walk(d):
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS)
        for name in sorted(files):
            if name == ".DS_Store":
                continue
            p = Path(root) / name
            rows.append(f"{p.relative_to(d)}\t{sha_file(p)}\n")
            total += p.stat().st_size
    return hashlib.sha256("".join(sorted(rows)).encode()).hexdigest(), len(rows), total


def digest(p):
    return ("tree_sha256", sha_tree(p)[0]) if p.is_dir() else ("sha256", sha_file(p))


def rel(p, home):
    try:
        return str(p.relative_to(home)), False
    except ValueError:
        return str(p), True


def outside(p, home):
    return rel(p, home)[1]


def entry(p, home):
    p = Path(p).resolve()
    path, out = rel(p, home)
    e = {"path": path}
    if p.is_dir():
        e["tree_sha256"], e["files"], e["bytes"] = sha_tree(p)
    else:
        e["sha256"], e["bytes"] = sha_file(p), p.stat().st_size
    if out:
        e["outside_home"] = True
    return e


def git(args, cwd, text=True):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=text)
    return r.returncode, (r.stdout.strip() if text else r.stdout)


def repo_of(p):
    p = Path(p)
    rc, out = git(["rev-parse", "--show-toplevel"], p if p.is_dir() else p.parent)
    return Path(out).resolve() if rc == 0 and out else None


def first_line(argv):
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=15)
        return ((r.stdout or r.stderr).strip().splitlines() or [""])[0]
    except Exception as ex:
        return f"not available: {type(ex).__name__}"


def trace_path(arg):
    p = Path(arg).resolve()
    return p if p.name.endswith(".json") and ".trace." in p.name else Path(str(p) + SUFFIX)


def parse_value(v):
    try:
        return json.loads(v)
    except ValueError:
        return v


def refuse_existing(a):
    out = trace_path(a.result[0])
    if out.exists() and not a.supersede:
        sys.exit(f"a trace already exists and is never edited: {out}\n"
                 "  pass --supersede to keep it under a numbered name and write a new one. Nothing was run or written.")
    return out


def write_trace(a, argv, cwd, ran, exit_code=None, seconds=None, named=(), pre=None):
    pre = pre or {}
    out = refuse_existing(a)
    results = [Path(r).resolve() for r in a.result]
    for r in results:
        if not r.exists():
            sys.exit(f"result not found, nothing to trace: {r}")
    home = Path(a.home).resolve() if a.home else (repo_of(results[0]) or Path.cwd().resolve())
    notes = []
    code = [Path(c).resolve() for c in a.code]
    inputs = [Path(i).resolve() for i in a.input]
    for p, is_program in named:                     # files named on the command line that existed before the run
        if p in code or p in inputs or p in results:
            continue
        if is_program and outside(p, home):          # the interpreter or tool: recorded under environment, not hashed
            continue
        (code if (is_program or p.suffix.lower() in CODE) else inputs).append(p)
    for p in code + inputs:
        if not p.exists():
            sys.exit(f"named file not found: {p}")
    repos = []
    for root in sorted({r for r in (repo_of(c) for c in code) if r}):
        rc, commit = git(["rev-parse", "HEAD"], root)
        _, changed = git(["status", "--porcelain", "--untracked-files=no"], root)
        info = {"root": rel(root, home)[0], "commit": commit if rc == 0 else None, "dirty": bool(changed)}
        if rc != 0:
            notes.append(f"repository has no commit yet: {info['root']}")
        if changed:
            _, diff = git(["diff", "HEAD"], root, text=False)
            dsha = hashlib.sha256(diff).hexdigest()
            dpath = Path(str(results[0]) + f".trace.{dsha[:12]}.diff")   # named by content, so no trace's diff is overwritten
            if not dpath.exists():
                dpath.write_bytes(diff)
            info["diff_file"], info["diff_sha256"] = dpath.name, dsha
            notes.append(f"dirty tree in {info['root']}: its diff is saved as {dpath.name}; commit when the author says so")
        repos.append(info)
    code_entries = []
    for c in code:
        e = entry(c, home)
        root = repo_of(c)
        if root is None:
            e["tracked"] = False
            notes.append(f"code not under version control, no commit covers it: {e['path']}")
        else:
            e["tracked"] = git(["ls-files", "--error-unmatch", str(c.relative_to(root))], root)[0] == 0
            if not e["tracked"]:
                notes.append(f"untracked code file, no commit covers it: {e['path']}")
        code_entries.append(e)
    entries = [entry(i, home) for i in inputs]
    for p, e in zip(code + inputs, code_entries + entries):
        if p in pre:
            k, v = pre[p]
            if e.get(k) != v:
                e[k], e["changed_by_the_run"] = v, True
                notes.append(f"changed during the run: {e['path']}. The trace records it as it was when the run started, "
                             "so the result cannot be reproduced from the file as it is now")
    res_entries = [entry(r, home) for r in results]
    for e in code_entries + entries + res_entries:
        if e.get("outside_home"):
            notes.append(f"outside the study's home: {e['path']}")
    if a.seed is None:
        notes.append("no seed recorded: pass --seed, or --seed none when the result uses no randomness")
    env = {"machine": platform.machine(), "system": platform.platform(), "cores": os.cpu_count(), "trace_tool_python": platform.python_version()}
    if argv:
        prog = shutil.which(argv[0])
        info = {"as_named": argv[0], "path": str(Path(prog).resolve()) if prog else None}
        if ran and prog and INTERPRETER.match(Path(argv[0]).name):
            info["version"] = first_line([prog, "--version"])
        elif ran and prog and outside(Path(prog).resolve(), home):
            notes.append(f"version of {argv[0]} not recorded: pass --tool-version if it prints one")
        env["program"] = info
    py = a.python or (argv[0] if argv and "python" in Path(argv[0]).name else sys.executable)
    if a.lib:
        env["libraries"] = {n: first_line([py, "-c", f"import importlib.metadata as m; print(m.version({n!r}))"]) for n in a.lib}
    if a.tool_version:
        env["tools"] = {t: first_line(shlex.split(t)) for t in a.tool_version}
    if a.env:
        env["variables"] = {v: os.environ.get(v) for v in a.env}
    settings = {}
    for kv in a.set:
        if "=" not in kv:
            sys.exit(f"--set needs key=value, got: {kv}")
        k, v = kv.split("=", 1)
        settings[k] = parse_value(v)
    trace = {
        "trace_version": 1, "written": now(), "by": a.by, "by_session": session_id(), "model": a.model,
        "home": {"path": str(home)},
        "command": {"argv": argv, "cwd": rel(Path(cwd).resolve(), home)[0], "run_by_this_tool": ran, "exit": exit_code, "seconds": seconds},
        "repositories": repos, "code": code_entries, "inputs": entries,
        "settings": settings, "seed": a.seed, "environment": env, "results": res_entries, "notes": notes,
    }
    if a.settings:
        sp = Path(a.settings).resolve()
        trace["settings_file"] = entry(sp, home)
        if sp.stat().st_size <= 20000:
            try:
                trace["settings_file"]["content"] = json.loads(sp.read_text(encoding="utf-8"))
            except ValueError:
                pass
    if out.exists():                                   # --supersede: the old trace is kept, unedited, under a numbered name
        n = 1
        while Path(str(results[0]) + f".trace.{n}.json").exists():
            n += 1
        kept = Path(str(results[0]) + f".trace.{n}.json")
        notes.append(f"supersedes {kept.name}, which is kept unedited")
        out.rename(kept)
    with open(out, "x", encoding="utf-8") as f:
        json.dump(trace, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(f"trace written: {out}")
    print(f"  results {len(res_entries)}, code files {len(code_entries)}, inputs {len(entries)}, settings {len(settings)}, repositories {len(repos)}")
    for n in notes:
        print(f"  NOTE: {n}")
    print(f"  run row: point to {rel(out, home)[0]}")
    return out


def cmd_run(a):
    argv = a.command[1:] if a.command[:1] == ["--"] else list(a.command)
    if not argv:
        sys.exit("run needs a command after --")
    refuse_existing(a)                                 # before running, so a refused trace never costs a run
    cwd = Path.cwd().resolve()
    named = {}
    for i, tok in enumerate(argv):
        if tok.startswith("-"):
            cands = [tok.split("=", 1)[1]] if "=" in tok else []
        else:
            cands = [tok] + ([tok.split("=", 1)[1]] if "=" in tok else [])
        for c in cands:
            try:
                p = (cwd / c).resolve()
                if c and p.is_file():
                    named.setdefault(p, i == 0)
            except (OSError, ValueError):
                pass
    explicit = [Path(x).resolve() for x in a.code + a.input]
    pre = {p: digest(p) for p in list(named) + explicit if p.exists()}
    start = time.time()
    r = subprocess.run(argv, cwd=cwd)
    seconds = round(time.time() - start, 2)
    if r.returncode != 0:
        sys.exit(f"the command exited {r.returncode}; no trace written")
    write_trace(a, argv, cwd, True, r.returncode, seconds, list(named.items()), pre)


def cmd_stamp(a):
    write_trace(a, shlex.split(a.command) if a.command else [], Path.cwd().resolve(), False)


def load(arg):
    tp = trace_path(arg)
    if not tp.exists():
        sys.exit(f"no trace found: {tp}")
    t = json.loads(tp.read_text(encoding="utf-8"))
    first = t["results"][0]
    home = Path(t["home"]["path"])
    if not first.get("outside_home"):                  # the trace sits beside its first result, so the home is found from where the trace is now
        here = tp.parent
        for _ in Path(first["path"]).parent.parts:
            here = here.parent
        home = here
    return tp, t, home


def at(e, home):
    return Path(e["path"]) if e.get("outside_home") else home / e["path"]


def same_as_traced(e, p):
    if "tree_sha256" in e:
        return p.is_dir() and sha_tree(p)[0] == e["tree_sha256"]
    return p.is_file() and sha_file(p) == e.get("sha256")


def findings_of(t, home, tp):
    found, n = [], 0
    for kind, items in (("result", t["results"]), ("code", t["code"]), ("input", t["inputs"]),
                        ("settings file", [t["settings_file"]] if t.get("settings_file") else [])):
        for e in items:
            p = at(e, home)
            if not p.exists():
                found.append(f"MISSING {kind}: {e['path']}")
            elif not same_as_traced(e, p):
                found.append(f"CHANGED {kind}{' folder' if 'tree_sha256' in e else ''}: {e['path']}")
            n += 1
    for r in t["repositories"]:
        root = Path(r["root"]) if Path(r["root"]).is_absolute() else home / r["root"]
        if r.get("commit") and git(["cat-file", "-e", r["commit"] + "^{commit}"], root if root.exists() else home)[0] != 0:
            found.append(f"COMMIT NOT FOUND in {r['root']}: {r['commit'][:12]}")
        if r.get("diff_file"):
            d = tp.parent / r["diff_file"]
            if not d.exists():
                found.append(f"MISSING saved diff: {r['diff_file']}")
            elif sha_file(d) != r["diff_sha256"]:
                found.append(f"CHANGED saved diff: {r['diff_file']}")
    return found, n


def session_id():
    return os.environ.get(SESSION_VAR, "").strip() or None


def words(name):
    return re.findall(r"[^\W_]+", (name or "").casefold())


def name_inside(a, b):
    """True when one name, read as whole words in order, sits inside the other."""
    x, y = sorted((words(a), words(b)), key=len)
    return bool(x) and any(y[i:i + len(x)] == x for i in range(len(y) - len(x) + 1))


def follower(a, t):
    """Who follows the trace, or None for an unrecorded check by the producer (--self).

    When the trace and this run both carry a Claude Code session id, the ids decide,
    whatever names were typed. Otherwise the names decide: refused when one name, read
    as whole words, sits inside the other ("Claude, session 1234" inside
    "Claude, session 1234 (fit)"), or when the two are the same.
    """
    if a.self_check:
        return None
    if not a.by:
        sys.exit("say who is following the trace with --by, or pass --self for an unrecorded check by the producer")
    mine, theirs, producer = session_id(), t.get("by_session"), t.get("by") or ""
    if mine and theirs:
        why = "  same Claude Code session as the producer, whatever name is typed" if mine == theirs else None
    elif a.by.strip().casefold() == producer.strip().casefold() or name_inside(a.by, producer):
        why = f'  one name, read as whole words, sits inside the other: "{a.by}" and "{producer}"'
    else:
        why = None
    if why:
        print("refused: the party that produced a result does not follow its own trace. Pass --self for an unrecorded check.")
        print(why)
        sys.exit(2)
    return a.by


def record(tp, t, who, mode, outcome, found):
    if who is None:
        print("  not recorded: checked by the producer (--self)")
        return
    log = Path(str(tp)[: -len(SUFFIX)] + ".trace.followed.jsonl") if str(tp).endswith(SUFFIX) else Path(str(tp) + ".followed.jsonl")
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"when": now(), "by": who, "by_session": session_id(), "produced_by": t.get("by"), "mode": mode, "outcome": outcome, "findings": found}, ensure_ascii=False) + "\n")
    print(f"  recorded in {log.name}: followed by {who}")


def cmd_check(a):
    tp, t, home = load(a.target)
    who = follower(a, t)
    found, n = findings_of(t, home, tp)
    if str(home) != t["home"]["path"]:
        print(f"  note: the home has moved since the trace was written (it was {t['home']['path']})")
    for note in t.get("notes", []):
        print(f"  the trace says: {note}")
    for f in found:
        print(f"  FINDING: {f}")
    print(f"trace checked, not re-run: {n} files match their hashes" if not found else f"trace does NOT hold: {len(found)} finding(s) across {n} named files")
    record(tp, t, who, "checked, not re-run", "holds" if not found else "findings", found)
    sys.exit(1 if found else 0)


def free_name(p):
    q, n = Path(str(p) + ".rerun"), 2
    while q.exists():
        q, n = Path(str(p) + f".rerun.{n}"), n + 1
    return q


def cmd_rerun(a):
    tp, t, home = load(a.target)
    if not t["command"].get("run_by_this_tool"):
        sys.exit("this trace was stamped after the fact, so its command is not re-run here; "
                 "follow it with check, or trace the result again with run --supersede")
    who = follower(a, t)
    argv = t["command"]["argv"]
    c = Path(t["command"]["cwd"])
    cwd = c if c.is_absolute() else home / c
    print("command:", " ".join(shlex.quote(x) for x in argv), "| in", cwd)
    if not a.yes:
        sys.exit("re-running costs what the run cost. Pass --yes to run it.")
    pre, _ = findings_of({**t, "results": []}, home, tp)
    for f in pre:
        print(f"  FINDING before the re-run: {f}")
    res = [(e, at(e, home)) for e in t["results"]]
    diff = []
    with tempfile.TemporaryDirectory() as td:
        saved = set()
        for i, (e, p) in enumerate(res):
            if p.is_dir():
                shutil.copytree(p, Path(td) / str(i)); saved.add(i)
            elif p.is_file():
                shutil.copy2(p, Path(td) / str(i)); saved.add(i)
        r = subprocess.run(argv, cwd=cwd)
        if r.returncode != 0:
            diff.append(f"the command exited {r.returncode}")
        for i, (e, p) in enumerate(res):
            if not same_as_traced(e, p):
                diff.append(f"DIFFERENT result on re-run: {e['path']}")
                if p.exists():
                    shutil.move(str(p), str(free_name(p)))   # the new output is kept beside it, never deleted
                if i in saved:
                    src = Path(td) / str(i)
                    (shutil.copytree if src.is_dir() else shutil.copy2)(src, p)
    for f in diff:
        print(f"  FINDING: {f}")
    if diff:
        msg, outcome = f"re-run does NOT reproduce the result: {len(diff)} finding(s); the traced result is back in place", "different"
    elif pre:
        msg, outcome = f"re-run gave the same result, but the trace does not hold: {len(pre)} named file(s) differ from it", "same result, trace does not hold"
    else:
        msg, outcome = "re-run: same result", "same"
    print(msg)
    record(tp, t, who, "re-run", outcome, pre + diff)
    sys.exit(1 if (diff or pre) else 0)


def find_traces(home):
    cur, old = [], []
    for root, dirs, files in os.walk(home):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in sorted(files):
            if f.endswith(SUFFIX):
                cur.append(Path(root) / f)
            elif SUPERSEDED.match(f):
                old.append(Path(root) / f)
    return cur, old


def cmd_scan(a):
    home = Path(a.home).resolve()
    into = Path(a.into).resolve() if a.into else None
    cur, old = find_traces(home)
    rows, bad = [], 0
    for tp in (cur + old if into is not None else cur):   # a move breaks history too, so superseded traces count here
        tag = " (superseded)" if tp in old else ""
        try:
            _, t, h = load(tp)
        except Exception as ex:
            rows.append((tp, f"UNREADABLE: {type(ex).__name__}")); bad += 1
            continue
        if into is not None:
            hits = [p for p in (at(e, h) for e in t["results"] + t["code"] + t["inputs"]) if p == into or into in p.parents]
            if hits:
                rows.append((tp, f"{len(hits)} of its files are inside{tag}: " + ", ".join(sorted(rel(p, home)[0] for p in hits)[:4])))
            continue
        status = ""
        if a.check:
            found, _ = findings_of(t, h, tp)
            status = "holds" if not found else "; ".join(found[:3])
            bad += bool(found)
        rows.append((tp, f"{t['written']} by {t['by']}" + (f" | {status}" if status else "")))
    for tp, line in rows:
        print(f"{rel(tp, home)[0]}: {line}")
    if into is not None:
        print(f"{len(rows)} trace(s) point into {rel(into, home)[0]}" + (": moving, renaming or deleting it breaks them" if rows else ""))
        sys.exit(1 if rows else 0)
    print(f"{len(rows)} trace(s) under {home}" + (f"; {bad} do not hold" if a.check else ""))
    sys.exit(1 if bad else 0)


def selftest():
    """Plant each defect the Provenance gate exists to catch, and require the tool to catch it."""
    cases = []

    def ok(cond, label):
        cases.append(bool(cond))
        print(("  ok    " if cond else "  FAIL  ") + label)

    me = [sys.executable, str(Path(__file__).resolve())]
    with tempfile.TemporaryDirectory() as td:
        home = Path(td).resolve() / "study"
        home.mkdir()
        g = lambda *x: subprocess.run(["git", "-c", "user.name=selftest", "-c", "user.email=selftest@example.invalid",
                                       "-c", "commit.gpgsign=false", *x], cwd=home, capture_output=True, text=True)
        def run(*x, cwd=None, session=None):   # each party's session id is set here, so the result is the same inside or outside Claude Code
            env = {k: v for k, v in os.environ.items() if k != SESSION_VAR}
            if session:
                env[SESSION_VAR] = session
            return subprocess.run([*me, *x], cwd=cwd or home, capture_output=True, text=True, env=env)
        fit = ("import sys, json\nxs = [float(l) for l in open(sys.argv[1].split('=')[-1])]\n"
               "json.dump({'mean': sum(xs) / len(xs), 'n': int(sys.argv[2])}, open('out.json', 'w'))\n")
        (home / "fit.py").write_text(fit)
        (home / "data.txt").write_text("1\n2\n3\n")
        g("init", "-q"); g("add", "."); g("commit", "-q", "-m", "first")
        base = ["run", "--result", "out.json", "--by", "producer", "--set", "n=16", "--seed", "7", "--", sys.executable, "fit.py", "data.txt", "16"]
        r = run(*base)
        tp = home / "out.json.trace.json"
        ok(r.returncode == 0 and tp.exists(), "run writes a trace beside the result")
        t = json.loads(tp.read_text())
        ok([e["path"] for e in t["code"]] == ["fit.py"] and [e["path"] for e in t["inputs"]] == ["data.txt"]
           and t["environment"]["program"].get("version", "").startswith("Python"),
           "files named on the command line are recorded as code and input, and the interpreter as environment")
        ok(t["settings"] == {"n": 16} and t["seed"] == 7 and t["by"] == "producer" and t["command"]["argv"][1:] == ["fit.py", "data.txt", "16"],
           "command, settings, seed and who ran it are recorded")
        ok(len(t["repositories"]) == 1 and len(t["repositories"][0]["commit"] or "") == 40 and not t["repositories"][0]["dirty"],
           "clean tree: the commit is recorded")
        r = run("check", "out.json", "--by", "reader")
        ok(r.returncode == 0 and "trace checked, not re-run" in r.stdout and (home / "out.json.trace.followed.jsonl").exists(),
           "a second party follows the trace, it holds, and who followed it is recorded")
        ok(run("check", "out.json", "--by", "Producer").returncode == 2, "the producer is refused as its own follower")
        ok(run("check", "out.json", "--self").returncode == 0, "the producer may make an unrecorded check")
        # Who may follow, in a folder of its own. The names are synthetic examples of the producer
        # followed its own trace under a shortened name and was recorded as a second party.
        fh = Path(td).resolve() / "follow"
        fh.mkdir()
        prod = "Claude Code side session example-a (example task; started from local_example-b)"
        short, parent = "Claude Code side session example-a", "Claude Code session example-b (example model), parent of the run"
        s1, s2 = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
        logged = lambda res: (fh / f"{res}.trace.followed.jsonl").read_text().splitlines() if (fh / f"{res}.trace.followed.jsonl").exists() else []
        run("run", "--result", "old.txt", "--by", prod, "--seed", "none", "--", sys.executable, "-c", "open('old.txt', 'w').write('1')", cwd=fh)
        ok(run("check", "old.txt", "--by", short, cwd=fh, session=s1).returncode == 2 and not logged("old.txt"),
           "a trace with no session id: a shortened producer name is refused and not recorded, even from a Claude Code session")
        ok(run("check", "old.txt", "--by", prod, cwd=fh).returncode == 2 and not logged("old.txt"),
           "a trace with no session id: the producer's exact name is still refused")
        r = run("check", "old.txt", "--by", parent, cwd=fh, session=s2)
        ok(r.returncode == 0 and [json.loads(x)["by"] for x in logged("old.txt")] == [parent],
           "a trace with no session id: a second party is recorded, though its name shares words with the producer's")
        r = run("run", "--result", "new.txt", "--by", prod, "--seed", "none", "--", sys.executable, "-c", "open('new.txt', 'w').write('2')", cwd=fh, session=s1)
        ok(r.returncode == 0 and json.loads((fh / "new.txt.trace.json").read_text()).get("by_session") == s1,
           "inside Claude Code, the trace records the producer's session id, read from the environment")
        ok(run("check", "new.txt", "--by", "reader", cwd=fh, session=s1).returncode == 2 and not logged("new.txt"),
           "the producer's own session is refused under any name, and nothing is recorded")
        r = run("rerun", "new.txt", "--by", "reader", "--yes", cwd=fh, session=s1)
        ok(r.returncode == 2 and "command:" not in r.stdout and not logged("new.txt"),
           "a re-run from the producer's own session is refused before anything runs")
        ok(run("check", "old.txt", "--self", cwd=fh).returncode == 0 and run("check", "new.txt", "--self", cwd=fh, session=s1).returncode == 0
           and len(logged("old.txt")) == 1 and not logged("new.txt"), "--self still writes nothing, with or without a session id")
        ok(run("check", "new.txt", "--by", short, cwd=fh).returncode == 2 and not logged("new.txt"),
           "a follower with no session id falls back to names: a shortened producer name is refused")
        r = run("check", "new.txt", "--by", "reader", cwd=fh, session=s2)
        e = json.loads(logged("new.txt")[-1]) if logged("new.txt") else {}
        ok(r.returncode == 0 and e.get("by") == "reader" and e.get("by_session") == s2,
           "another session is recorded as a second party, with its own session id")
        r = run("check", "new.txt", "--by", prod, cwd=fh, session=s2)
        ok(r.returncode == 0 and len(logged("new.txt")) == 2,
           "with both session ids known, the ids decide: another session is recorded even under the producer's name")
        old, stamp = tp.read_bytes(), (home / "out.json").stat().st_mtime_ns
        r = run(*base)
        ok(r.returncode != 0 and tp.read_bytes() == old and (home / "out.json").stat().st_mtime_ns == stamp and "Nothing was run" in r.stderr,
           "an existing trace is never overwritten, and the command is not run")
        (home / "data.txt").write_text("1\n2\n4\n")
        r = run("check", "out.json", "--by", "reader")
        ok(r.returncode == 1 and "CHANGED input: data.txt" in r.stdout, "a changed input is caught")
        r = run("rerun", "out.json", "--by", "reader", "--yes")
        ok(r.returncode == 1 and "DIFFERENT result" in r.stdout and sha_file(home / "out.json") == t["results"][0]["sha256"]
           and (home / "out.json.rerun").exists(), "a re-run that differs is caught, and the traced result is put back")
        (home / "data.txt").write_text("3\n2\n1\n")
        r = run("rerun", "out.json", "--by", "reader", "--yes")
        ok(r.returncode == 1 and "same result, but the trace does not hold" in r.stdout,
           "a re-run that matches while a named file changed is still reported")
        (home / "data.txt").write_text("1\n2\n3\n")
        r = run("rerun", "out.json", "--by", "reader", "--yes")
        ok(r.returncode == 0 and "re-run: same result" in r.stdout, "a re-run on unchanged inputs gives the same result")
        ok(run("rerun", "out.json", "--by", "reader").returncode != 0, "a re-run does not start without --yes")
        (home / "fit.py").write_text(fit + "# changed\n")
        r = run("check", "out.json", "--by", "reader")
        ok(r.returncode == 1 and "CHANGED code: fit.py" in r.stdout, "a changed producer is caught")
        r = run(base[0], "--supersede", *base[1:])
        t2 = json.loads(tp.read_text())
        ok(r.returncode == 0 and (home / "out.json.trace.1.json").read_bytes() == old, "a superseded trace is kept, unedited")
        d2 = home / t2["repositories"][0].get("diff_file", "none")
        ok(t2["repositories"][0]["dirty"] and d2.exists() and sha_file(d2) == t2["repositories"][0]["diff_sha256"] and b"# changed" in d2.read_bytes(),
           "dirty tree: the diff is saved and hashed")
        (home / "fit.py").write_text(fit + "# changed again\n")
        r = run(base[0], "--supersede", *base[1:])
        t3 = json.loads(tp.read_text())
        d3 = home / t3["repositories"][0].get("diff_file", "none")
        ok(r.returncode == 0 and d3 != d2 and d2.exists() and sha_file(d2) == t2["repositories"][0]["diff_sha256"],
           "a new trace never overwrites the saved diff of the trace it supersedes")
        d3.write_bytes(b"tampered")
        ok(run("check", "out.json", "--self").returncode == 1, "a changed saved diff is caught")
        g("checkout", "-q", "fit.py")
        (home / "log.txt").write_text("a\n")
        r = run("run", "--result", "out3.txt", "--by", "producer", "--seed", "none", "--input", "log.txt", "--",
                sys.executable, "-c", "open('log.txt','a').write('b\\n'); open('out3.txt','w').write('done')")
        t4 = json.loads((home / "out3.txt.trace.json").read_text()) if (home / "out3.txt.trace.json").exists() else {"inputs": [{}]}
        ok(r.returncode == 0 and "changed during the run: log.txt" in r.stdout and t4["inputs"][0].get("sha256") == hashlib.sha256(b"a\n").hexdigest()
           and run("check", "out3.txt", "--self").returncode == 1, "an input the run itself changes is caught, and recorded as it was before the run")
        (home / "new.py").write_text(fit)
        r = run("run", "--supersede", "--result", "out.json", "--by", "producer", "--seed", "7", "--", sys.executable, "new.py", "--data=data.txt", "16")
        t5 = json.loads(tp.read_text())
        ok("untracked code file" in r.stdout, "an untracked producer is named")
        ok([e["path"] for e in t5["inputs"]] == ["data.txt"], "a file given as --name=path is recorded as an input")
        elsewhere = Path(td).resolve() / "elsewhere.txt"
        elsewhere.write_text("9\n")
        r = run("stamp", "--result", "out.json", "--by", "producer", "--input", str(elsewhere), "--supersede", "--command", "by hand")
        ok("outside the study's home" in r.stdout and "no seed recorded" in r.stdout, "a file outside the home and a missing seed are named")
        r = run("rerun", "out.json", "--by", "reader", "--yes")
        ok(r.returncode != 0 and "stamped" in r.stderr, "a stamped trace's command is not re-run")
        r = run("scan", "--home", ".", "--into", "data.txt")
        ok(r.returncode == 1 and "(superseded)" in r.stdout and "breaks them" in r.stdout,
           "scan counts superseded traces too: a move would break their history")
        (home / "unrelated.txt").write_text("x\n")
        r = run("scan", "--home", ".", "--into", "unrelated.txt")
        ok(r.returncode == 0 and "0 trace(s) point into" in r.stdout, "scan finds no trace into a file nothing names")
        r = run("scan", "--home", ".", "--into", str(home))
        ok(r.returncode == 1 and "breaks them" in r.stdout, "scan lists the traces a move of the whole folder would break")
        (home / "out.json").unlink()
        r = run("scan", "--home", ".", "--check")
        ok(r.returncode == 1 and "MISSING result" in r.stdout, "a deleted result is caught")
        (home / "out.json").write_text("{}")
        ok(run("check", "out.json", "--self").returncode == 1, "a replaced result is caught")
        (home / "mk.py").write_text("import os\nos.makedirs('outdir', exist_ok=True)\nopen('outdir/a.txt', 'w').write('1')\n")
        r = run("run", "--result", "outdir", "--by", "producer", "--seed", "none", "--", sys.executable, "mk.py")
        held = run("check", "outdir", "--self").returncode == 0
        (home / "outdir" / "a.txt").write_text("2")
        r = run("check", "outdir", "--self")
        ok(held and r.returncode == 1 and "CHANGED result folder: outdir" in r.stdout, "a result folder is hashed whole, and a change inside it is caught")
        g("add", "new.py"); g("commit", "-q", "-m", "second")
        run("run", "--supersede", "--result", "out.json", "--by", "producer", "--seed", "7", "--", sys.executable, "new.py", "data.txt", "16")
        moved = Path(td).resolve() / "moved"
        shutil.copytree(home, moved)
        r = run("check", "out.json", "--by", "reader", cwd=moved)
        ok(r.returncode == 0 and "the home has moved" in r.stdout, "a whole home that moves keeps its traces")
    print(f"result_trace selftest {'PASS' if all(cases) else 'FAIL'}: {sum(cases)} of {len(cases)} planted cases behaved as required")
    return 0 if all(cases) else 1


def main():
    if "--selftest" in sys.argv[1:]:
        sys.exit(selftest())
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)

    def common(p):
        p.add_argument("--result", action="append", required=True, help="a result file or folder; repeat for several. The trace sits beside the first")
        p.add_argument("--by", required=True, help="who or what ran it")
        p.add_argument("--model", help="model or tool and its version, when one produced the result")
        p.add_argument("--input", action="append", default=[], help="an input file or folder; repeat")
        p.add_argument("--code", action="append", default=[], help="a file of the code that produced it; repeat")
        p.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="a setting the result depends on, defaults included; repeat")
        p.add_argument("--settings", help="a settings file; hashed, and embedded when it is small JSON")
        p.add_argument("--seed", type=parse_value, help="the seed, or none when the result uses no randomness")
        p.add_argument("--lib", action="append", default=[], help="a Python library whose version to record; repeat")
        p.add_argument("--python", help="the interpreter to ask for library versions")
        p.add_argument("--tool-version", action="append", default=[], metavar="CMD", help="a command whose first output line is recorded, e.g. 'julia --version'")
        p.add_argument("--env", action="append", default=[], metavar="NAME", help="an environment variable the result depends on; repeat")
        p.add_argument("--home", help="the study's one home; default: the result's repository, else the current folder")
        p.add_argument("--supersede", action="store_true", help="keep an existing trace under a numbered name and write a new one")

    p = sub.add_parser("run", help="run a command, then write the trace of its result")
    common(p)
    p.add_argument("command", nargs=argparse.REMAINDER)
    p.set_defaults(fn=cmd_run)
    p = sub.add_parser("stamp", help="write the trace of a result that already exists")
    common(p)
    p.add_argument("--command", help="the command as it was run")
    p.set_defaults(fn=cmd_stamp)
    for name, fn, text in (("check", cmd_check, "follow a trace without re-running"), ("rerun", cmd_rerun, "follow a trace by re-running its command")):
        p = sub.add_parser(name, help=text)
        p.add_argument("target", help="the result or its trace")
        p.add_argument("--by", help="who is following the trace; must not be the producer")
        p.add_argument("--self", dest="self_check", action="store_true", help="an unrecorded check by the producer")
        if name == "rerun":
            p.add_argument("--yes", action="store_true", help="really run the command")
        p.set_defaults(fn=fn)
    p = sub.add_parser("scan", help="list traces under a home, or those a move or deletion would break")
    p.add_argument("--home", required=True)
    p.add_argument("--into", help="a file or folder about to be moved, renamed or deleted")
    p.add_argument("--check", action="store_true", help="also check every current trace")
    p.set_defaults(fn=cmd_scan)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
