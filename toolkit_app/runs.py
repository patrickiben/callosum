"""Construct explicit argument lists for traced graph and text comparisons."""
import sys

sys.dont_write_bytecode = True

import datetime
import os
import re
import shlex
import subprocess
import threading
from pathlib import Path

import status

ONE_AT_A_TIME = threading.Lock()


def check_argv(tp):
    result = str(tp)[: -len(status.rt.SUFFIX)]
    return [sys.executable, str(status.TRACE_TOOL.relative_to(status.ROOT)), "check", result, "--by", status.RUNNER]


def check_as_author(home, trace_rel, timeout=900):
    tp = status.trace_in_home(home, trace_rel)              # refuses anything find_traces does not list
    argv = check_argv(tp)
    env = {k: v for k, v in os.environ.items() if k != status.rt.SESSION_VAR}
    if not ONE_AT_A_TIME.acquire(blocking=False):
        raise RuntimeError("Another check is running. Wait for it to finish.")
    try:
        r = subprocess.run(argv, cwd=status.ROOT, env=env, capture_output=True, text=True, timeout=timeout)
    finally:
        ONE_AT_A_TIME.release()
    return dict(command=shlex.join(argv), cwd=str(status.ROOT), exit=r.returncode, stdout=r.stdout, stderr=r.stderr)


# ---------- blend two whole vaults, traced ----------
# The second allowed command:
#
#   python3 result_trace.py run --home <study> --result <counts> --result <private>
#       --by "Callosum" --seed none --code vault_blend.py --code <study>/crossfield_bridge.py
#       --input <vault a> --input <vault b> -- python3 -B vault_blend.py --crossfield <study> --a <vault a> --b <vault b>
#       --out <counts> --private <private>
#
# Each run writes new, time-stamped result files, so no earlier result or trace is touched.

BLEND_TOOL = status.HERE / "vault_blend.py"
SIMILAR_TOOL = status.HERE / "vault_similar.py"
SCORE_TOOL = status.HERE / "link_scores.py"                # the engine's four link scores, restated, with their checks
STAMP = re.compile(r"\d{8}T\d{6}Z")


def slug(p):
    return re.sub(r"[^A-Za-z0-9]+", "-", Path(p).name).strip("-") or "vault"


def new_stamp():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def blend_paths(a, b, stamp):
    base = f"out/vault_blend_{slug(a)}__{slug(b)}_{stamp}"
    return base + "_counts.json", base + "_private.json"


def marks_file(home, a, b):
    """The author's marks for one pair of vaults (the same name lab.marks_path gives)."""
    x, y = sorted([slug(a), slug(b)])
    return Path(home) / "out" / f"vault_marks_{x}__{y}.jsonl"


def engine_script():
    """The consilience-engine's figure script, the source of the link scores (link_scores.ENGINE_SCRIPT)."""
    import link_scores
    return Path(link_scores.ENGINE_SCRIPT)


def blend_argv(home, a, b, stamp, reader_home=None):
    work = Path(home)
    counts, private = blend_paths(a, b, stamp)
    reader, mf, eng = Path(reader_home or home), marks_file(home, a, b), engine_script()
    argv = [sys.executable, str(status.TRACE_TOOL), "run", "--home", str(work), "--result", counts, "--result", private,
            "--by", status.RUNNER, "--seed", "none", "--code", str(BLEND_TOOL), "--code", str(SCORE_TOOL), "--code", str(reader / "crossfield_bridge.py")]
    for extra in ("crossfield_blend.py", "crossfield_baseline.py"):          # the study's own cross-pair function, when it has one
        if (reader / extra).is_file():
            argv += ["--code", str(reader / extra)]
    if (reader / "crossfield_baseline.py").is_file():                          # the plain similarity beside each scored pair
        argv += ["--code", str(SIMILAR_TOOL)]
    if eng.is_file():                                                          # the script the link scores are restated from
        argv += ["--code", str(eng)]
    argv += ["--input", str(a), "--input", str(b)]
    if mf.is_file():                                                           # the author's confirmations are an input of the join
        argv += ["--input", str(mf)]
    if (reader / "crossfield_baseline.py").is_file():
        for r in sorted((reader / "out").glob("baseline_prerun_*.md")):        # the baseline's rules file
            argv += ["--input", str(r)]
    argv += ["--", sys.executable, "-B", str(BLEND_TOOL), "--crossfield", str(reader), "--a", str(a), "--b", str(b), "--engine-script", str(eng)]
    if mf.is_file():
        argv += ["--marks", str(mf)]
    return argv + ["--out", counts, "--private", private]


def blend_vaults(home, a, b, stamp, reader_home=None, timeout=900):
    home, a, b = Path(home).resolve(), Path(a).resolve(), Path(b).resolve()
    reader = Path(reader_home or home)
    if not STAMP.fullmatch(stamp or ""):
        raise ValueError("The blend's time stamp is not valid. Open the blend again.")
    if not (reader / "crossfield_bridge.py").is_file():
        raise ValueError("This study has no vault reader (crossfield_bridge.py), so the page cannot blend vaults for it.")
    for v in (a, b):
        if not v.is_dir():
            raise ValueError(f"Not a folder: {v}")
    if a == b:
        raise ValueError("Pick two different brains.")
    counts, private = blend_paths(a, b, stamp)
    if (home / counts).exists() or (home / private).exists():
        raise ValueError("A result with this time stamp already exists. Open the blend again.")
    (home / "out").mkdir(exist_ok=True)
    argv = blend_argv(home, a, b, stamp, reader_home)
    env = {k: v for k, v in os.environ.items() if k != status.rt.SESSION_VAR}
    if not ONE_AT_A_TIME.acquire(blocking=False):
        raise RuntimeError("Another run is in progress. Wait for it to finish.")
    try:
        r = subprocess.run(argv, cwd=home, env=env, capture_output=True, text=True, timeout=timeout)
    finally:
        ONE_AT_A_TIME.release()
    return dict(command=shlex.join(argv), cwd=str(home), exit=r.returncode, stdout=r.stdout, stderr=r.stderr, result=counts)


# ---------- similar notes across two vaults, traced ----------
# The third allowed command: vault_similar.py through result_trace.py run, in the same shape as the blend.
# Its code is the script, the study's reader, and the study's baseline; its inputs are both vaults whole and
# the baseline's rules file.

def similar_paths(a, b, stamp):
    base = f"out/vault_similar_{slug(a)}__{slug(b)}_{stamp}"
    return base + "_counts.json", base + "_private.json"


def similar_argv(home, a, b, stamp, reader_home=None):
    work = Path(home)
    home = Path(reader_home or home)
    counts, private = similar_paths(a, b, stamp)
    rules = sorted((home / "out").glob("baseline_prerun_*.md"))
    argv = [sys.executable, str(status.TRACE_TOOL), "run", "--home", str(work), "--result", counts, "--result", private,
            "--by", status.RUNNER, "--seed", "none", "--code", str(SIMILAR_TOOL), "--code", str(home / "crossfield_bridge.py"),
            "--code", str(home / "crossfield_baseline.py"), "--input", str(a), "--input", str(b)]
    for r in rules:
        argv += ["--input", str(r)]
    return argv + ["--", sys.executable, "-B", str(SIMILAR_TOOL), "--crossfield", str(home), "--a", str(a), "--b", str(b),
                   "--out", counts, "--private", private]


def similar_vaults(home, a, b, stamp, timeout=900, reader_home=None):
    home, a, b = Path(home).resolve(), Path(a).resolve(), Path(b).resolve()
    if not STAMP.fullmatch(stamp or ""):
        raise ValueError("The run's time stamp is not valid. Open it again.")
    for name in ("crossfield_bridge.py", "crossfield_baseline.py"):
        if not (Path(reader_home or home) / name).is_file():
            raise ValueError(f"This study has no {name}, so the page cannot look for similar notes for it.")
    for v in (a, b):
        if not v.is_dir():
            raise ValueError(f"Not a folder: {v}")
    if a == b:
        raise ValueError("Pick two different brains.")
    counts, private = similar_paths(a, b, stamp)
    if (home / counts).exists() or (home / private).exists():
        raise ValueError("A result with this time stamp already exists. Open it again.")
    (home / "out").mkdir(exist_ok=True)
    argv = similar_argv(home, a, b, stamp, reader_home)
    env = {k: v for k, v in os.environ.items() if k != status.rt.SESSION_VAR}
    if not ONE_AT_A_TIME.acquire(blocking=False):
        raise RuntimeError("Another run is in progress. Wait for it to finish.")
    try:
        r = subprocess.run(argv, cwd=home, env=env, capture_output=True, text=True, timeout=timeout)
    finally:
        ONE_AT_A_TIME.release()
    return dict(command=shlex.join(argv), cwd=str(home), exit=r.returncode, stdout=r.stdout, stderr=r.stderr, result=counts)


# ---------- connections across two vaults, traced ----------
# The fourth allowed command: vault_connect.py through result_trace.py run, in the same shape as the two above.
# Its code is the script and every function it calls; its inputs are both vaults whole, the author's marks and the
# baseline's rules file.

CONNECT_TOOL = status.HERE / "vault_connect.py"


def connect_paths(a, b, stamp):
    base = f"out/vault_connect_{slug(a)}__{slug(b)}_{stamp}"
    return base + "_counts.json", base + "_private.json"


def connect_argv(home, a, b, stamp, reader_home=None):
    work = Path(home)
    home = Path(reader_home or home)
    counts, private = connect_paths(a, b, stamp)
    mf = marks_file(work, a, b)
    argv = [sys.executable, str(status.TRACE_TOOL), "run", "--home", str(work), "--result", counts, "--result", private,
            "--by", status.RUNNER, "--seed", "none"]
    for name in ("vault_connect.py", "link_chance.py", "vault_similar.py", "vault_blend.py", "vault_match.py", "link_scores.py", "block_model.py"):
        argv += ["--code", str(status.HERE / name)]
    for name in ("crossfield_bridge.py", "crossfield_baseline.py", "crossfield_blend.py"):
        if (home / name).is_file():
            argv += ["--code", str(home / name)]
    argv += ["--input", str(a), "--input", str(b)]
    if mf.is_file():
        argv += ["--input", str(mf)]
    for r in sorted((home / "out").glob("baseline_prerun_*.md")):
        argv += ["--input", str(r)]
    argv += ["--", sys.executable, "-B", str(CONNECT_TOOL), "--crossfield", str(home), "--a", str(a), "--b", str(b)]
    if mf.is_file():
        argv += ["--marks", str(mf)]
    return argv + ["--out", counts, "--private", private]


def connect_vaults(home, a, b, stamp, timeout=900, reader_home=None):
    home, a, b = Path(home).resolve(), Path(a).resolve(), Path(b).resolve()
    if not STAMP.fullmatch(stamp or ""):
        raise ValueError("The run's time stamp is not valid. Open it again.")
    for name in ("crossfield_bridge.py", "crossfield_baseline.py"):
        if not (Path(reader_home or home) / name).is_file():
            raise ValueError(f"This study has no {name}, so the page cannot look for connections for it.")
    for v in (a, b):
        if not v.is_dir():
            raise ValueError(f"Not a folder: {v}")
    if a == b:
        raise ValueError("Pick two different brains.")
    counts, private = connect_paths(a, b, stamp)
    if (home / counts).exists() or (home / private).exists():
        raise ValueError("A result with this time stamp already exists. Open it again.")
    (home / "out").mkdir(exist_ok=True)
    argv = connect_argv(home, a, b, stamp, reader_home)
    env = {k: v for k, v in os.environ.items() if k != status.rt.SESSION_VAR}
    if not ONE_AT_A_TIME.acquire(blocking=False):
        raise RuntimeError("Another run is in progress. Wait for it to finish.")
    try:
        r = subprocess.run(argv, cwd=home, env=env, capture_output=True, text=True, timeout=timeout)
    finally:
        ONE_AT_A_TIME.release()
    return dict(command=shlex.join(argv), cwd=str(home), exit=r.returncode, stdout=r.stdout, stderr=r.stderr, result=counts)
