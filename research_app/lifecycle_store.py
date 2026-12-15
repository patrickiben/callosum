"""Browser- and desktop-compatible Stage 2 Tree of Life Cycle provenance engine.

Faithfully implements the core append-only SHA-256 hash-chained research DAG,
per-step 4-stage Reproducibility lifecycle (plan -> retain -> controls -> reconstruct + Evidence Hold),
downstream issue/hold propagation, project anchor & checkpoints, self-contained handoffs,
direct Stage 1 -> Stage 2 handoff with live drift detection, and Stage 3 brief export.
Pure Python standard library; zero project code is ever executed.
"""

import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
import unicodedata

from records import clean, digest, now, uid

KINDS = ("Question", "Source", "Decision", "Task", "Run", "Result", "Check", "Handoff")
STATES = ("Planned", "Active", "Recorded", "Paused")
SCOPES = ("replay", "regenerate", "witness", "implementation", "validity", "replication")
TRACED = ("Issue", "Review", "New decision", "Pending")
PROMORPH_ROLES = {
    "Question": ("Program Lead", "I own the core objective, scope boundaries, and final go/no-go decision."),
    "Source": ("Data Steward", "I own raw input integrity, provenance, and keeping originals untouched."),
    "Decision": ("Scope Architect", "I own design assumptions, definitions, units, and boundary contracts."),
    "Task": ("Workstream Owner", "I own breaking this deliverable down and unblocking dependencies."),
    "Run": ("Execution Engineer", "I own deterministic execution, parameters, seeds, and run logs."),
    "Result": ("Results Analyst", "I own summarizing verified outputs and surfacing exact limits."),
    "Check": ("Red-Team Reviewer", "I own independent verification, negative controls, and sign-off."),
    "Handoff": ("External Specialist", "I own one isolated assignment within frozen targets and acceptance tests."),
}
CONTEXT_MODES = ("isolated", "minimal_anchor", "witness_only", "full_branch")
CONTEXT_MODE_LABELS = {
    "isolated": "Isolated clean-room",
    "minimal_anchor": "Anchored minimal",
    "witness_only": "Witness-only (raw)",
    "full_branch": "Synthesized branch",
}
PROMORPH_CTX_DEFAULTS = {
    "Question": (
        "full_branch",
        "32k",
        "Keep original Stage 1 decisions immutable.",
        "Anchor & scope contract only",
        "Stop and pin a new Anchor revision whenever core scope changes.",
        "Signed project anchor + completion criteria.",
    ),
    "Source": (
        "witness_only",
        "16k",
        "Treat all raw primary files as read-only; never edit originals.",
        "Read-only manifest & SHA-256 inventory",
        "Stop immediately on missing file, schema mismatch, or unverified provenance.",
        "Exact file census + SHA-256 manifest.",
    ),
    "Decision": (
        "minimal_anchor",
        "24k",
        "Preserve pinned anchor and raw input definitions unchanged.",
        "Written contract / estimand spec",
        "Stop if assumptions conflict with upstream inputs or lack a falsification test.",
        "Explicit boundary & unit contract.",
    ),
    "Task": (
        "minimal_anchor",
        "24k",
        "Do not alter upstream checked artifacts.",
        "Scoped subtask plan or patch",
        "Stop after 2 failed attempts or scope creep; save a branch checkpoint.",
        "Concrete definition of done checked against parent.",
    ),
    "Run": (
        "isolated",
        "32k",
        "Read-only upstream inputs; no silent fallback or parameter drift.",
        "Deterministic output artifacts & run log",
        "Stop on first invariant violation, NaN, or unexpected step-count blowup.",
        "Clean reproducible run + deterministic hashes.",
    ),
    "Result": (
        "full_branch",
        "32k",
        "Do not alter primary data or hide failed controls.",
        "Verified summary & exact bounds/limits",
        "Stop if any upstream input is under Review, Issue, or open Evidence Hold.",
        "Every claim traced to checked upstream hashes.",
    ),
    "Check": (
        "isolated",
        "16k",
        "Clean-room verification only; zero shared scratch caches or author bias.",
        "Read-only verification verdict & control log",
        "Stop and flag Issue on first failed positive/negative control or unverified claim.",
        "Independent positive + negative control pass.",
    ),
    "Handoff": (
        "isolated",
        "16k",
        "Keep all shared originals strictly read-only.",
        "Declared relative target paths only (or text-only)",
        "Stop at acceptance test or first blocking conflict; never touch undeclared files.",
        "Acceptance test pass + explicit handoff Release.",
    ),
}
PROMORPH_EXTRA_KEYS = ("context_mode", "token_budget", "read_only", "write_scope", "stop_rule", "verify_gate")
DETAIL_FIELDS = (
    "owner",
    "notes",
    "location",
    "filename",
    "sha256",
    "scope",
    "model",
    "effort",
    "settings",
    "cost",
    "exception",
    "reason",
)
CHECK_FIELDS = ("reviewer", "test", "evidence", "finding", "limitations", "change", "problem", "impact")
MAX_BROWSER_ARCHIVE_BYTES = 10_000_000


def require(cond, msg):
    if not cond:
        raise ValueError(msg)


def fingerprint(value):
    return digest(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))


def field(data, key, required=False, limit=16000):
    text = clean(data.get(key, ""), limit).strip()
    if required and not text:
        raise ValueError(f"Fill in the required field: {key}.")
    return text


def choice(value, allowed):
    if value not in allowed:
        raise ValueError("Choose one of the available options.")
    return value


def relative_path(path):
    require(
        isinstance(path, str)
        and 0 < len(path) <= 750
        and all(c.isprintable() for c in path)
        and "\\" not in path
        and ":" not in path
        and all(p not in ("", ".", "..") and p.strip() == p for p in path.split("/")),
        "Use a clean relative path without traversal or empty segments.",
    )
    return path


def parse_census(text):
    """Parse pre-declared evidence inventory (path | case ID | shared group | pinned SHA-256)."""
    rows, ids, paths, joins = [], set(), set(), {}
    for idx, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        parts = [p.strip() for p in line.split("|")]
        require(len(parts) <= 4, f"Too many columns on census line {idx}.")
        path, ident, join, sha = (parts + ["", "", ""])[:4]
        relative_path(path)
        require(Path(path).name != ".DS_Store", "Finder metadata (.DS_Store) cannot be a research file.")
        ident = ident or path
        key = unicodedata.normalize("NFC", path).casefold()
        require(key not in paths and ident not in ids, f"Duplicate path or ID on census line {idx}.")
        require(not sha or bool(re.fullmatch(r"[0-9a-f]{64}", sha)), f"Invalid SHA-256 on census line {idx}.")
        require(all(c.isprintable() for c in ident + join), "Use printable case IDs and shared labels.")
        paths.add(key)
        ids.add(ident)
        if join:
            joins[join] = joins.get(join, 0) + 1
        rows.append(dict(path=path, id=ident, join=join, pinned=sha))
    require(rows, "Declare at least one expected file before retaining copies.")
    for k in paths:
        bits = k.split("/")
        require(
            not any("/".join(bits[:j]) in paths for j in range(1, len(bits))),
            "One expected file path is also a directory prefix of another.",
        )
    require(
        all(v >= 2 for v in joins.values()),
        "Each shared-input label must appear on at least two separate files.",
    )
    return rows


def check_evidence_dir(manifest, root):
    """Verify every declared file in root matches size and SHA-256 with symlink/escape guards."""
    root = Path(root)
    require(root.is_dir() and not root.is_symlink(), "Missing or linked evidence folder.")
    require(isinstance(manifest, list) and len(manifest) > 0, "Empty or invalid evidence inventory.")
    ids, paths = set(), set()
    for row in manifest:
        require(isinstance(row, dict) and set(row) == {"id", "path", "bytes", "sha256"}, "Bad inventory row schema.")
        name, rel, size, expected = row["id"], row["path"], row["bytes"], row["sha256"]
        require(isinstance(name, str) and name.strip() and name not in ids, "Missing or repeated record ID.")
        require(isinstance(rel, str) and rel not in paths and rel and not Path(rel).is_absolute(), "Invalid relative path.")
        require(type(size) is int and size > 0, "Expected file size must be a positive integer.")
        ids.add(name)
        paths.add(rel)
        p = root
        for part in rel.split("/"):
            require(part not in (".", "..", "") and "\\" not in part, "Path escape detected.")
            p = p / part
            require(not p.is_symlink(), f"{name} symlink rejected")
        require(p.is_file(), f"{name} missing")
        h = hashlib.sha256()
        with p.open("rb") as f:
            before = os.fstat(f.fileno())
            require(before.st_size == size, f"{name} size")
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
            after = p.stat()
        require(
            (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
            == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns),
            f"{name} changed during check",
        )
        require(h.hexdigest() == expected, f"{name} checksum")
    return len(ids)


def _list_evidence_files(root):
    root = Path(root)
    require(root.is_dir() and not root.is_symlink(), "Missing or linked folder.")
    found = set()
    for folder, dirs, files in os.walk(root):
        for name in dirs + files:
            p = Path(folder) / name
            require(not p.is_symlink() and (p.is_file() or p.is_dir()), "Symlinks or special files cannot be retained.")
            if p.is_file() and p.name != ".DS_Store":
                found.add(relative_path(p.relative_to(root).as_posix()))
    return found


def _compare_manifest(rows, manifest):
    require(len(rows) == len(manifest), "Wrong item count.")
    shared = {}
    for r, m in zip(rows, manifest, strict=True):
        require(r["id"] == m["id"] and r["path"] == m["path"], "Identity or order changed.")
        require(not r["pinned"] or m["sha256"] == r["pinned"], f"Input SHA-256 differs for {r['id']}.")
        if r["join"]:
            require(
                shared.setdefault(r["join"], m["sha256"]) == m["sha256"],
                f"Different bytes for shared input {r['join']}.",
            )


def _check_exact_set(want, got):
    want_set = set(want)
    missing = sorted(want_set - got)
    extra = sorted(got - want_set)
    require(
        not missing and not extra,
        f"Evidence set differs. Missing {len(missing)} ({', '.join(missing[:4]) or 'none'}); unexpected {len(extra)}.",
    )


def _copy_stream(stream, dest_path):
    dest_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    h = hashlib.sha256()
    size = 0
    with dest_path.open("xb") as f:
        try:
            os.fchmod(f.fileno(), 0o600)
        except OSError:
            pass
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
            size += len(chunk)
            require(f.write(chunk) == len(chunk), "Incomplete evidence write.")
        f.flush()
        try:
            os.fsync(f.fileno())
        except OSError:
            pass
    require(size > 0, f"Empty file {dest_path.name}; supply nonempty bytes or flag a gap.")
    return dict(bytes=size, sha256=h.hexdigest())


def copy_evidence_set(rows, dest, source=None, files=None):
    """Copy exact declared set from either base64 browser files or a local disk directory."""
    if source is None:
        require(
            isinstance(files, list) and all(isinstance(v, dict) and isinstance(v.get("content"), str) for v in files),
            "Select the declared files to retain.",
        )
        blobs = {relative_path(v.get("path")): v["content"] for v in files}
        require(len(blobs) == len(files), "Duplicate file in selection.")
        seen = set(blobs)
    else:
        src = Path(source)
        seen = _list_evidence_files(src)
        require(not dest.resolve().is_relative_to(src.resolve()), "Keep the new archive outside the source folder.")
    _check_exact_set((r["path"] for r in rows), seen)

    decoded = {}
    if source is None:
        total = 0
        for k, b64 in blobs.items():
            raw = base64.b64decode(b64, validate=True)
            require(len(raw) > 0, f"Empty file {k}; supply nonempty bytes.")
            total += len(raw)
            require(total <= MAX_BROWSER_ARCHIVE_BYTES, "Browser form limit is 10 MB; use the local desktop launcher for larger sets.")
            decoded[k] = raw
        _compare_manifest(rows, [dict(id=r["id"], path=r["path"], sha256=digest(decoded[r["path"]])) for r in rows])

    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    manifest = []
    for r in rows:
        rel = r["path"]
        stream = io.BytesIO(decoded[rel]) if source is None else (Path(source) / rel).open("rb")
        with stream:
            meta = _copy_stream(stream, dest / rel)
        manifest.append(dict(id=r["id"], path=rel, **meta))
    _compare_manifest(rows, manifest)
    verify_evidence_archive(dest, rows, manifest)
    return manifest


def verify_evidence_archive(root, rows, manifest):
    _compare_manifest(rows, manifest)
    _check_exact_set((r["path"] for r in rows), _list_evidence_files(root))
    return check_evidence_dir(manifest, root)


def run_archive_controls(rows, manifest, root):
    """Run fresh copy + missing-file + 1-byte flip negative controls in throwaway temp storage."""
    with tempfile.TemporaryDirectory(prefix="callosum-lc-ctrl-") as td:
        clone = Path(td) / "rebuild"
        actual = copy_evidence_set(rows, clone, source=root)
        require(actual == manifest, "Clean copy differed from recorded inventory.")
        target = clone / manifest[0]["path"]
        moved = Path(td) / "removed"
        target.rename(moved)

        def must_reject(needle):
            try:
                verify_evidence_archive(clone, rows, manifest)
            except ValueError as exc:
                require(needle in str(exc), f"Control rejected for unexpected reason: {exc}")
            else:
                raise ValueError("Deliberately corrupted archive was accepted.")

        must_reject("Missing 1")
        moved.rename(target)
        with target.open("r+b") as f:
            b0 = f.read(1)[0]
            f.seek(0)
            f.write(bytes([b0 ^ 1]))
        must_reject("checksum")
    return ["fresh byte copy matched", "missing file rejected", "1-byte flip rejected"]


def make_event(history, body, project, stamp=None):
    item = dict(
        **body,
        project=project,
        seq=len(history) + 1,
        at=stamp or now(),
        previous=history[-1]["hash"] if history else "",
        schema=1,
    )
    return dict(**item, hash=fingerprint(item))


def verify_chain(events):
    """Verify complete SHA-256 hash chain across every event in history."""
    prev = ""
    for idx, ev in enumerate(events, 1):
        require(ev.get("seq") == idx, f"Sequence gap at event {idx}.")
        require(ev.get("previous") == prev, f"Hash-chain break at event {idx}.")
        body = {k: v for k, v in ev.items() if k != "hash"}
        expected = fingerprint(body)
        require(ev.get("hash") == expected, f"Tampered event hash at event {idx}.")
        prev = expected
    return dict(valid=True, events=len(events), head=prev)


def _reduce_repro(node, ev):
    phase = ev["phase"]
    if phase == "plan":
        if node.get("repro") or node["checked"]:
            node.update(boundary=ev["seq"], checked=False)
        node["repro"] = {"plan": ev, "copy": None, "test": None, "review": None, "failure": ""}
    r = node["repro"]
    if phase == "capture":
        r["copy"] = ev
    elif phase == "test":
        r["test"] = ev
    elif phase == "review":
        r["review"] = ev
    elif phase == "loss":
        r["failure"] = ev["reason"]
        node.update(boundary=ev["seq"], checked=False)
    r["latest"] = ev
    r["label"] = (
        "Evidence hold"
        if r["failure"]
        else "Reconstructed"
        if r["review"]
        else "Controls passed"
        if r["test"]
        else "Files retained"
        if r["copy"]
        else "Plan saved"
    )


def replay(events, drift=False):
    """Deterministic reduction of the hash-chained event log into live node statuses."""
    versions = {}
    live = {}
    for ev in events:
        op = ev["op"]
        if op == "record":
            v = dict(
                ev,
                checks=[],
                checkpoints=[],
                boundary=ev["seq"] if ev.get("disputedInputs") else 0,
                issue=False,
                checked=False,
                verifiedAt=0,
            )
            versions[v["id"]] = v
            live[v["family"]] = v["id"]
        elif op == "reproduction":
            target = ev["target"]
            if ev["phase"] == "plan" and any(target in ch["parents"] for ch in versions.values()):
                versions[target]["boundary"] = ev["seq"]
            _reduce_repro(versions[target], ev)
        elif op == "hold":
            versions[ev["target"]]["hold"] = ev
        elif op == "release":
            versions[ev["target"]]["released"] = ev
        elif op == "checkpoint":
            versions[ev["target"]]["checkpoints"].append(ev)
        elif op == "check":
            v = versions[ev["target"]]
            v["checks"].append(ev)
            if ev["outcome"] == "issue":
                v.update(issue=True, boundary=ev["seq"], checked=False)
            elif ev["outcome"] == "verified":
                v.update(issue=False, verifiedAt=ev["seq"], checked=True)

    for key, v in versions.items():
        parents = [versions[k] for k in v["parents"]]
        v["current"] = live[v["family"]]
        v["openEvidence"] = list(dict.fromkeys(k for p in parents for k in p.get("openEvidence", [])))
        if v.get("repro") and (not v["repro"]["review"] or v["repro"]["failure"]):
            v["openEvidence"].append(key)
        v["oldInputs"] = [p["id"] for p in parents if p["id"] != p["current"]]
        v["blocked"] = [p["id"] for p in parents if p["status"] in TRACED or p["status"] == "Replaced"]
        v["boundary"] = max([v["boundary"]] + [p["boundary"] for p in parents])
        if v["current"] != key:
            status = "Replaced"
        elif v["issue"] or (v.get("repro") or {}).get("failure"):
            status = "Issue"
        elif v.get("stage1") and drift:
            status = "New decision"
        elif v["blocked"] or v["boundary"] >= max(v["seq"], v["verifiedAt"]):
            status = "Review"
        elif v.get("dispatch"):
            status = "Released" if v.get("released") else "Stop requested" if v.get("hold") else "Reserved"
        elif v["checked"]:
            status = "Review" if v["openEvidence"] else "Checked"
        elif v.get("replyTo"):
            status = "Pending"
        else:
            status = v["state"]
        v["status"] = status
        pm = v.get("promorph") or {}
        def_role, def_mandate = PROMORPH_ROLES.get(v["kind"], ("Workstream Owner", "I own this deliverable."))
        def_ctx, def_bud, def_ro, def_ws, def_stop, def_gate = PROMORPH_CTX_DEFAULTS.get(
            v["kind"], PROMORPH_CTX_DEFAULTS["Task"]
        )
        role = pm.get("role") or def_role
        mandate = pm.get("mandate") or def_mandate
        deliverable = pm.get("deliverable") or v.get("scope") or v["title"]
        ctx_mode = pm.get("context_mode") if pm.get("context_mode") in CONTEXT_MODES else def_ctx
        token_budget = pm.get("token_budget") or def_bud
        read_only = pm.get("read_only") or def_ro
        write_scope = pm.get("write_scope") or (v.get("location") if v.get("dispatch") else "") or def_ws
        stop_rule = pm.get("stop_rule") or def_stop
        verify_gate = pm.get("verify_gate") or def_gate
        if status == "Issue":
            voice = "Blocked by an active issue or evidence hold — downstream owners must pause."
        elif status == "New decision":
            voice = "Paused: upstream Stage 1 scope changed; waiting for Lead reconciliation."
        elif v["blocked"]:
            voice = f"Waiting on {len(v['blocked'])} upstream owner(s) to clear review or hold."
        elif v["openEvidence"]:
            voice = "Cannot sign off yet — retained evidence reconstruction is still open."
        elif status == "Checked":
            voice = "Deliverable verified and signed off for downstream handoff."
        elif status == "Replaced":
            voice = "Superseded by a newer revision; kept for audit history."
        elif status == "Reserved":
            voice = "Assigned out; waiting for return and explicit release."
        else:
            voice = "In progress — preparing deliverable for independent check."
        v["promorph_view"] = dict(
            role=role,
            mandate=mandate,
            deliverable=deliverable,
            voice=voice,
            context_mode=ctx_mode,
            token_budget=token_budget,
            read_only=read_only,
            write_scope=write_scope,
            stop_rule=stop_rule,
            verify_gate=verify_gate,
        )
    return versions


def compute_anchor(events):
    root = next(e for e in reversed(events) if e.get("kind") == "Question" and e["op"] == "record")
    versions = [e for e in events if e["op"] == "anchor"]
    last = versions[-1] if versions else {}
    s1 = (root.get("stage1") or {}).get("question", {})
    item = dict(
        root=root["id"],
        rootHash=root["hash"],
        version=len(versions),
        statement=last.get("statement") or root["notes"] or root["title"],
        boundaries=last.get("boundaries", ""),
        success=last.get("success", s1.get("done", "")),
        question=root["notes"],
        estimate=root["scope"],
        stakes=s1.get("stakes", ""),
        review=bool(last and last["target"] != root["id"]),
        author=last.get("reviewer") or root["owner"],
        approval=last.get("hash", ""),
    )
    return dict(**item, digest=fingerprint(item))


def trace_upstream(nodes, target_id):
    seen = {target_id}
    for n in reversed(list(nodes.values())):
        if n["id"] in seen:
            seen.update(n["parents"])
    return [k for k in nodes if k in seen]


def trace_downstream(nodes, target_id):
    affected = {target_id}
    for k, n in nodes.items():
        if any(p in affected for p in n["parents"]):
            affected.add(k)
    return [k for k in nodes if k in affected and k != target_id]


def _similar_step(a, b):
    terms = lambda s: set(re.findall(r"\w+", s.casefold()))
    left, right = terms(a["title"]), terms(b["title"])
    return (
        a["kind"] == b["kind"]
        and set(a["parents"]) == set(b["parents"])
        and (
            left == right
            or (a["scope"] and a["scope"].casefold() == b["scope"].casefold())
            or (left and len(left & right) / len(left | right) >= 0.75)
        )
    )


def parse_token_budget(raw):
    """Parse token budget strings like '24k', '1.5K', or '4096' into exact positive token counts."""
    s = str(raw or "").strip().lower()
    if not s:
        return 24000
    m_k = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*k", s)
    if m_k:
        val = round(float(m_k.group(1)) * 1000)
        return max(1, val)
    m_n = re.fullmatch(r"([0-9]+)", s)
    if m_n:
        return max(1, int(m_n.group(1)))
    return 24000


def _extract_write_paths(write_scope):
    """Extract normalized file/directory paths from a write_scope string, ignoring prose defaults."""
    raw = str(write_scope or "").strip()
    if not raw or raw.lower().startswith(("read-only", "text-only", "text only", "none")):
        return []
    out = []
    for part in re.split(r"[,;\n]+", raw):
        tok = part.strip().strip("`\"'")
        if not tok or " " in tok:
            continue
        while tok.startswith("./"):
            tok = tok[2:]
        tok = tok.rstrip("/")
        if not tok:
            continue
        if "/" in tok or re.search(r"\.[A-Za-z0-9]{1,10}$", tok):
            key = tok.casefold()
            if key not in out:
                out.append(key)
    return out


def _paths_overlap(pa, pb):
    return pa == pb or pa.startswith(pb + "/") or pb.startswith(pa + "/")


def _md_cell(text):
    return re.sub(r"\s+", " ", str(text or "")).strip().replace("|", r"\|")


def compile_role_context_brief(project_id, events, nodes, target_id, drift=False):
    """Compile a deterministic, policy-pruned, hash-pinned Role Context Brief for target_id."""
    a = compute_anchor(events)
    n = nodes[choice(target_id, nodes)]
    pm = n.get("promorph_view") or {}
    mode = pm.get("context_mode") if pm.get("context_mode") in CONTEXT_MODES else "minimal_anchor"
    up_all = [k for k in trace_upstream(nodes, target_id) if k != target_id]
    if mode in ("isolated", "witness_only"):
        allowed = set(p for p in n["parents"] if p in nodes)
        included_ids = [k for k in nodes if k in allowed]
    elif mode == "minimal_anchor":
        allowed = set(p for p in (a["root"], *n["parents"]) if p and p != target_id and p in nodes)
        included_ids = [k for k in nodes if k in allowed]
    else:
        included_ids = up_all

    budget_str = pm.get("token_budget") or "24k"
    budget_tokens = parse_token_budget(budget_str)
    head_hash = events[-1]["hash"]
    mode_label = CONTEXT_MODE_LABELS.get(mode, mode)

    lines = [
        f"# ROLE CONTEXT BRIEF · {pm.get('role') or n['kind']} — {n['title']}",
        "",
        "## 1. Pinned Identity & Hash Chain",
        f"- Project: `{project_id}` · Chain head: `{head_hash[:16]}` ({len(events)} events)",
        f"- Target step: `{n['id']}` (v{n['version']}, {n['kind']}, status: `{n['status']}`)",
        f"- Project anchor (rev {a['version']}, `{a['digest'][:12]}`): {a['statement']}",
        *([f"- Target estimand / deliverable: {a['estimate']}"] if a["estimate"] else []),
        *([f"- Anchor invariants to preserve: {a['boundaries']}"] if a["boundaries"] else []),
        *([f"- Project completion test: {a['success']}"] if a["success"] else []),
        *(["- **[ANCHOR / STAGE 1 DRIFT]:** Reconcile upstream question/anchor drift before final sign-off."] if (drift or a["review"]) else []),
        "",
        "## 2. Role Mandate & Output Contract",
        f"- **Role:** {pm.get('role') or n['kind']}",
        f"- **Mandate:** {pm.get('mandate') or n.get('notes') or ''}",
        f"- **Deliverable:** {pm.get('deliverable') or n.get('scope') or n['title']}",
        f"- **Context policy:** `{mode}` ({mode_label}) · Target budget: `{budget_str}` ({budget_tokens} tokens)",
        "",
        "## 3. Context Engineering Boundaries",
        f"- **Read-only guardrails:** {pm.get('read_only') or 'Treat all upstream originals as immutable.'}",
        f"- **Authorized write scope:** {pm.get('write_scope') or 'Text-only analysis / no file edits.'}",
        f"- **Stop / compaction trigger:** {pm.get('stop_rule') or 'Stop on first invariant violation or 2nd debug cycle and save a Checkpoint.'}",
        f"- **Decisive verification gate:** {pm.get('verify_gate') or 'Positive + negative control check.'}",
        "",
        f"## 4. Curated Upstream Context ({len(included_ids)} step{'' if len(included_ids) == 1 else 's'} allowed by `{mode}`)",
    ]
    if not included_ids:
        lines.append("- Root step (no upstream dependencies).")
    else:
        for pid in included_ids:
            pn = nodes[pid]
            ppm = pn.get("promorph_view") or {}
            owner_lbl = ppm.get("role") or pn.get("owner") or "—"
            lines.append(f"- **{pn['title']}** (`{pn['id']}` · {pn['kind']} v{pn['version']} · `{pn['status']}` · owner: {owner_lbl})")
            if pn["current"] != pn["id"]:
                cur_n = nodes.get(pn["current"], {})
                lines.append(f"  - **[STALE INPUT]:** Superseded by `{pn['current']}` (v{cur_n.get('version', '?')}) — revise step inputs before sign-off.")
            elif pn["status"] in TRACED or pn.get("openEvidence"):
                lines.append(f"  - **[UNVERIFIED UPSTREAM]:** Step is `{pn['status']}` or has open evidence — do not treat as settled.")
            if mode == "witness_only":
                if pn.get("filename"):
                    lines.append(f"  - Primary file: `{pn['filename']}` (SHA-256: `{pn['sha256']}`)")
                if ((pn.get("repro") or {}).get("copy") or {}).get("manifest"):
                    cp = pn["repro"]["copy"]
                    lines.append(f"  - Retained manifest ({len(cp['manifest'])} files, inventory `{cp['inventory'][:12]}`)")
                if pn.get("scope"):
                    lines.append(f"  - Scope: {pn['scope']}")
            else:
                if pn.get("scope"):
                    lines.append(f"  - Deliverable/scope: {pn['scope']}")
                if pn.get("notes") and mode != "isolated":
                    lines.append(f"  - Summary: {pn['notes']}")
                if pn.get("filename"):
                    lines.append(f"  - Pinned file: `{pn['filename']}` (`{pn['sha256'][:16]}…`)")
                if (pn.get("repro") or {}).get("label"):
                    lines.append(f"  - Reproducibility: {pn['repro']['label']}")
                cps = pn.get("checkpoints") or []
                if cps and mode == "full_branch":
                    last_cp = cps[-1]
                    lines.append(f"  - Latest checkpoint (#{last_cp['seq']}): Done: {last_cp['done']} | Open: {last_cp['open']}")

    lines.extend(
        [
            "",
            "## 5. Return & Non-Overwrite Protocol",
            "- Work strictly within your authorized write scope; never silently edit upstream read-only artifacts.",
            "- Label verified facts separately from unverified assumptions or blockers.",
            "- Return a concise artifact + exact verification evidence so it can be logged cleanly into the Stage 2 tree.",
            "",
        ]
    )
    text = "\n".join(lines)
    tokens = max(1, (len(text) + 2) // 4)
    return dict(
        target=target_id,
        context_mode=mode,
        token_budget=budget_str,
        budget_tokens=budget_tokens,
        tokens=tokens,
        over_budget=tokens > budget_tokens,
        included_ids=included_ids,
        text=text,
        sha256=digest(text.encode("utf-8")),
    )


def analyze_context_hygiene(project_id, events, nodes, drift=False):
    """Audit active tree for parallel write-scope collisions, isolation leaks, budget overruns, and drift."""
    a = compute_anchor(events)
    live_nodes = [n for n in nodes.values() if n["current"] == n["id"]]
    depths = {}
    for n in nodes.values():
        depths[n["id"]] = (max((depths.get(p, 0) for p in n["parents"]), default=-1) + 1) if n["parents"] else 0

    findings = []
    total_tokens = 0
    up_sets = {n["id"]: set(trace_upstream(nodes, n["id"])) for n in live_nodes}
    write_paths = {}

    if drift or a["review"]:
        findings.append(
            dict(
                sev="warn",
                id=a["root"],
                title="Project anchor / Stage 1 drift requires reconciliation",
                detail="Upstream Stage 1 study or root Question changed since the last pinned Anchor.",
            )
        )

    for n in live_nodes:
        pm = n.get("promorph_view") or {}
        brief = compile_role_context_brief(project_id, events, nodes, n["id"], drift=drift)
        total_tokens += brief["tokens"]
        write_paths[n["id"]] = _extract_write_paths(pm.get("write_scope", ""))

        if brief["over_budget"]:
            findings.append(
                dict(
                    sev="warn",
                    id=n["id"],
                    title=f"Context budget overrun on “{n['title']}”",
                    detail=f"Compiled brief (~{brief['tokens']} tok) exceeds declared budget {brief['token_budget']} ({brief['budget_tokens']} tok).",
                )
            )
        if n["kind"] in ("Check", "Handoff") and pm.get("context_mode") == "full_branch":
            findings.append(
                dict(
                    sev="warn",
                    id=n["id"],
                    title=f"Isolation leak on “{n['title']}”",
                    detail=f"{n['kind']} step uses full_branch; switch to isolated clean-room to prevent confirmation bias.",
                )
            )
        d = depths.get(n["id"], 0)
        if d >= 3 and not n.get("checkpoints") and n["status"] != "Checked":
            findings.append(
                dict(
                    sev="info",
                    id=n["id"],
                    title=f"Deep branch without checkpoint · “{n['title']}” (depth {d})",
                    detail="Save a branch checkpoint so downstream roles can resume without carrying raw thread history.",
                )
            )
        if n.get("oldInputs"):
            findings.append(
                dict(
                    sev="bad",
                    id=n["id"],
                    title=f"Stale superseded inputs on “{n['title']}”",
                    detail=f"{len(n['oldInputs'])} upstream input(s) were revised — revise this step onto current versions.",
                )
            )
        elif n.get("blocked"):
            findings.append(
                dict(
                    sev="bad",
                    id=n["id"],
                    title=f"Blocked upstream context on “{n['title']}”",
                    detail=f"{len(n['blocked'])} upstream step(s) are in Review/Issue/Hold — pause before handing off.",
                )
            )

    # All-pairs parallel write-scope overlap check across non-ancestral active steps
    for i in range(len(live_nodes)):
        na = live_nodes[i]
        pa_list = write_paths[na["id"]]
        if not pa_list:
            continue
        for j in range(i + 1, len(live_nodes)):
            nb = live_nodes[j]
            pb_list = write_paths[nb["id"]]
            if not pb_list:
                continue
            if nb["id"] in up_sets[na["id"]] or na["id"] in up_sets[nb["id"]]:
                continue
            overlap = next((pa for pa in pa_list for pb in pb_list if _paths_overlap(pa, pb)), None)
            if overlap:
                findings.append(
                    dict(
                        sev="bad",
                        id=na["id"],
                        title=f"Parallel write-scope collision on “{overlap}”",
                        detail=f"Concurrent steps “{na['title']}” and “{nb['title']}” overlap in authorized write scope.",
                    )
                )

    return dict(
        project=project_id,
        active_count=len(live_nodes),
        total_tokens=total_tokens,
        stage1_drift=bool(drift),
        anchor_review=bool(a["review"]),
        findings=findings,
    )


def build_handoff_prompt(events, nodes, target_id, data):
    """Build a self-contained handoff prompt pinned to anchor, history head, and branch DAG."""
    a = compute_anchor(events)
    require(not a["review"], "Reconcile the project anchor against the revised question before issuing a handoff.")
    n = nodes[choice(target_id, nodes)]
    included = trace_upstream(nodes, target_id)
    recipient = field(data, "recipient", True, 120)
    question = field(data, "question", True, 4000)
    targets = field(data, "targets", False, 2000)
    acceptance = field(data, "acceptance", True, 2000)
    protect = field(data, "protect", False, 2000)
    lines = [
        f"SELF-CONTAINED RESEARCH HANDOFF · {n['title']}",
        f"Recipient: {recipient} · Source step: {n['id']} (v{n['version']}, {n['status']})",
        f"History head SHA-256: {events[-1]['hash']}",
        f"Project anchor SHA-256: {a['digest']}",
        "",
        "PROJECT ANCHOR",
        a["statement"],
        *(["Target / estimand: " + a["estimate"]] if a["estimate"] else []),
        *(["Preserve: " + a["boundaries"]] if a["boundaries"] else []),
        *(["Completion test: " + a["success"]] if a["success"] else []),
        "",
        "ASSIGNED QUESTION (SINGLE TASK ONLY)",
        question,
        "",
        f"Proposed file targets: {targets or 'Text only (no file edits)'}",
        f"Protected context / do not modify: {protect or 'Keep all original inputs read-only'}",
        f"Acceptance test: {acceptance}",
        "",
        "OBLIGATIONS (FOLLOW-RULES & REPRODUCIBLE-RESEARCH)",
        "- Work strictly within this assigned scope; stop at the acceptance test or first blocking conflict.",
        "- State exact inputs, versions, units, normalization, positive control, and negative control.",
        "- Separate what was verified from witnesses, replayed, regenerated, independently implemented, or mathematically proved.",
        "",
        "BRANCH ANCESTRY (step <- inputs)",
        *[f"  {k} ({nodes[k]['kind']}: {nodes[k]['title']} [{nodes[k]['status']}]) <- {', '.join(nodes[k]['parents']) or 'root'}" for k in included],
    ]
    return "\n".join(lines) + "\n"


def build_stage3_brief(project_id, events, nodes, target_id):
    """Build Stage 3 manuscript submission brief carrying exact branch hashes and 6-scope status."""
    a = compute_anchor(events)
    n = nodes[choice(target_id, nodes)]
    trail_ids = trace_upstream(nodes, target_id)
    r = n.get("repro") or {}
    rv = r.get("review") or {}
    payload = dict(
        schema="callosum-stage3-brief/1",
        project=project_id,
        exported=now(),
        history_head=events[-1]["hash"],
        history_events=len(events),
        anchor=a,
        selected_step=dict(
            id=n["id"],
            title=n["title"],
            kind=n["kind"],
            version=n["version"],
            status=n["status"],
            hash=n["hash"],
            owner=n.get("owner", ""),
            scope=n.get("scope", ""),
            open_evidence=n["openEvidence"],
            blocked_inputs=n["blocked"],
        ),
        reproducibility=dict(
            label=r.get("label", "No evidence plan"),
            plan_hash=(r.get("plan") or {}).get("hash", ""),
            inventory_hash=(r.get("copy") or {}).get("inventory", ""),
            controls=(r.get("test") or {}).get("controls", []),
            scopes=rv.get("scopes", {s: "not tested" for s in SCOPES}),
            limits=rv.get("limits", ""),
            hold=r.get("failure", ""),
        ),
        branch=[
            dict(
                id=k,
                title=nodes[k]["title"],
                kind=nodes[k]["kind"],
                version=nodes[k]["version"],
                status=nodes[k]["status"],
                hash=nodes[k]["hash"],
                parents=nodes[k]["parents"],
            )
            for k in trail_ids
        ],
    )
    md = [
        f"# Stage 3 Brief · {n['title']}",
        "",
        f"- Project: `{project_id}` · History head: `{events[-1]['hash']}` ({len(events)} events)",
        f"- Step: `{n['id']}` (v{n['version']}, **{n['status']}**) · Hash: `{n['hash']}`",
        f"- Anchor: {a['statement']} (`{a['digest']}`)",
        *(["- Target / estimand: " + a["estimate"]] if a["estimate"] else []),
        f"- Reproducibility status: **{payload['reproducibility']['label']}**",
        *(["- **EVIDENCE HOLD:** " + r["failure"]] if r.get("failure") else []),
        "",
        "## 6-Scope Epistemic Ledger",
        *[f"- {s}: `{payload['reproducibility']['scopes'].get(s, 'not tested')}`" for s in SCOPES],
        *(["", f"**Declared limits:** {rv['limits']}"] if rv.get("limits") else []),
        "",
        "## Evidence Trail",
        *[
            f"- `{b['id']}` v{b['version']} ({b['kind']}, {b['status']}) — {b['title']} (`{b['hash'][:12]}`)"
            for b in payload["branch"]
        ],
        "",
        "_Review of the original primary evidence remains required before manuscript submission._",
    ]
    return dict(json=payload, markdown="\n".join(md) + "\n")


def fictional_walkthrough_events(project="example"):
    """Fictional Stage 2 walkthrough (zero user files) mirroring Tree of Life Cycle's shade-route demo."""
    events = []

    def add(body):
        events.append(make_event(events, body, project, f"2026-12-01T10:{len(events):02d}:00+00:00"))

    def rec(ident, title, kind, parents, owner, notes, **kw):
        nodes = replay(events)
        info = {k: "" for k in DETAIL_FIELDS}
        info.update({k: v for k, v in kw.items() if k in DETAIL_FIELDS})
        info["owner"] = owner
        info["notes"] = notes
        add(
            dict(
                op="record",
                id=ident,
                family=ident,
                version=1,
                replaces="",
                kind=kind,
                title=title,
                parents=parents,
                disputedInputs=[p for p in parents if nodes[p]["status"] in TRACED],
                stage1=None,
                state=kw.get("state", "Recorded"),
                **info,
            )
        )

    rec(
        "question",
        "Shaded library routes (fictional)",
        "Question",
        [],
        "Research team",
        "Which walking route to the library has more shade at noon?",
        scope="Difference in shaded metres per 100 metres between East and West routes.",
    )
    rec(
        "survey",
        "Block-level shade survey",
        "Source",
        ["question"],
        "Sam",
        "Two volunteers recorded shade lengths on each block (30m + 32m east vs 31m + 27m west).",
        location="Fictional field notebook · pp. 4–7",
    )
    rec(
        "design",
        "Boundary & unit alignment",
        "Decision",
        ["question"],
        "Maya",
        "Verify both routes share identical start/end crossings and measurement units.",
    )
    add(
        dict(
            op="check",
            target="design",
            outcome="verified",
            reviewer="Alex · fictional",
            test="Walked both endpoints independently.",
            evidence="Crossings match on map & field notes.",
            finding="Endpoints and units match.",
            limitations="Fictional walkthrough only.",
            change="Keep this version",
            problem="",
            impact="",
        )
    )
    rec(
        "east_run",
        "East vs West calculation",
        "Run",
        ["survey", "design"],
        "Sam",
        "Sum block shade shares per 100 metres and verify block-level totals independently.",
        model="Exact sum",
        settings="seed=none, units=metres",
    )
    rec(
        "finding",
        "Noon shade contrast",
        "Result",
        ["east_run"],
        "Maya",
        "East route yields +4 m shade per 100 m over West route at solar noon (fictional).",
        state="Active",
    )
    return events


class LifecycleStore:
    """File-backed Stage 2 Tree of Life Cycle store (works in Pyodide /work and desktop disk)."""

    def __init__(self, root, stage1_reader=None):
        self.root = Path(root)
        self.base = self.root / "lifecycle"
        self.evidence_base = self.root / "lifecycle_evidence"
        self.stage1_reader = stage1_reader
        self.base.mkdir(parents=True, exist_ok=True)
        self.evidence_base.mkdir(parents=True, exist_ok=True)

    def _proj_file(self, project_id):
        require(
            isinstance(project_id, str) and bool(re.fullmatch(r"[A-Za-z0-9_-]{3,40}", project_id)),
            "Invalid project identifier.",
        )
        return self.base / f"{project_id}.jsonl"

    def _evidence_dir(self, project_id, run_id):
        require(bool(re.fullmatch(r"[A-Za-z0-9_-]{3,40}", project_id)), "Invalid project ID.")
        require(bool(re.fullmatch(r"[0-9a-f]{16}", run_id)), "Invalid archive run ID.")
        return self.evidence_base / project_id / run_id

    def _read_events(self, project_id):
        path = self._proj_file(project_id)
        require(path.is_file(), "Lifecycle project not found.")
        events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        require(events, "Lifecycle project has no events.")
        verify_chain(events)
        return events

    def _append(self, project_id, ev):
        path = self._proj_file(project_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(ev, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
        with path.open("a", encoding="utf-8") as f:
            f.write(line)
            f.flush()

    def _stage1_drift(self, events):
        if not self.stage1_reader:
            return False
        root = next((e for e in reversed(events) if e.get("op") == "record" and e.get("kind") == "Question"), None)
        s1 = (root or {}).get("stage1")
        if not s1 or not s1.get("id"):
            return False
        try:
            cur = self.stage1_reader(s1["id"])
        except Exception:
            return True
        if not cur:
            return True
        return cur.get("version") != s1.get("version") or cur.get("choice") != "start"

    def _audit_live_archives(self, project_id, events):
        nodes = replay(events)
        for v in nodes.values():
            r = v.get("repro")
            if not r or not r["copy"] or r["failure"] or v["current"] != v["id"]:
                continue
            try:
                verify_evidence_archive(
                    self._evidence_dir(project_id, r["copy"]["run"]),
                    r["plan"]["rows"],
                    r["copy"]["manifest"],
                )
            except (OSError, ValueError) as exc:
                ev = make_event(
                    events,
                    dict(
                        op="reproduction",
                        phase="loss",
                        target=v["id"],
                        subject=v["hash"],
                        plan=r["plan"]["hash"],
                        archive=r["copy"]["hash"],
                        reviewer="Local archive audit",
                        reason=str(exc),
                        kind="evidence",
                        automatic=True,
                    ),
                    project_id,
                )
                self._append(project_id, ev)
                events = [*events, ev]
        return events

    def list_projects(self):
        out = []
        for p in sorted(self.base.glob("*.jsonl")):
            pid = p.stem
            try:
                events = self._read_events(pid)
                drift = self._stage1_drift(events)
                nodes = replay(events, drift=drift)
                a = compute_anchor(events)
                current_nodes = [n for n in nodes.values() if n["current"] == n["id"]]
                out.append(
                    dict(
                        id=pid,
                        title=next(n["title"] for n in nodes.values() if n["id"] == a["root"]),
                        statement=a["statement"],
                        events=len(events),
                        steps=len(current_nodes),
                        checked=sum(1 for n in current_nodes if n["status"] == "Checked"),
                        issues=sum(1 for n in current_nodes if n["status"] in ("Issue", "Review", "New decision")),
                        updated=events[-1]["at"],
                        head=events[-1]["hash"],
                        fictional=pid == "example",
                        stage1_drift=drift,
                    )
                )
            except Exception as exc:
                out.append(dict(id=pid, title=pid, error=str(exc), events=0, steps=0, checked=0, issues=1, updated=""))
        out.sort(key=lambda r: (r["id"] == "example", r.get("updated", "")), reverse=True)
        return out

    def get_project(self, project_id, position=None):
        events = self._read_events(project_id)
        events = self._audit_live_archives(project_id, events)
        total = len(events)
        pos = total if position is None else int(position)
        require(1 <= pos <= total, f"History position must be between 1 and {total}.")
        sliced = events[:pos]
        drift = self._stage1_drift(sliced) if pos == total else False
        nodes = replay(sliced, drift=drift)
        a = compute_anchor(sliced)
        chain = verify_chain(sliced)
        return dict(
            project=project_id,
            position=pos,
            total=total,
            historical=pos < total,
            head=sliced[-1]["hash"],
            chain=chain,
            anchor=a,
            stage1_drift=drift,
            fictional=project_id == "example",
            nodes=list(nodes.values()),
            events=sliced,
        )

    def load_fictional(self):
        pid = "example"
        path = self._proj_file(pid)
        if not path.is_file():
            for ev in fictional_walkthrough_events(pid):
                self._append(pid, ev)
        return self.get_project(pid)

    def create_project(self, data, stage1_record=None):
        pid = uid()
        if stage1_record is not None:
            require(stage1_record.get("choice") == "start" and not stage1_record.get("missing"), "Approve and pass the Stage 1 Lean gate before handing off to Stage 2.")
            title = clean(stage1_record.get("project") or "Stage 1 Study", 220).strip()
            notes = clean(stage1_record.get("question") or stage1_record.get("lead") or title, 16000).strip()
            scope = clean(stage1_record.get("estimand") or "", 16000).strip()
            owner = clean(stage1_record.get("author") or "Author", 180).strip()
            s1_meta = dict(
                id=stage1_record["id"],
                version=stage1_record["version"],
                question=dict(
                    done=stage1_record.get("done", ""),
                    stakes=stage1_record.get("stakes", ""),
                    dead=stage1_record.get("dead", ""),
                ),
            )
        else:
            title = field(data, "title", True, 220)
            notes = field(data, "notes", True, 16000)
            scope = field(data, "scope", False, 16000)
            owner = field(data, "owner", False, 180)
            s1_meta = None

        ident = uid()
        info = {k: "" for k in DETAIL_FIELDS}
        info.update(owner=owner, notes=notes, scope=scope)
        ev = make_event(
            [],
            dict(
                op="record",
                id=ident,
                family=ident,
                version=1,
                replaces="",
                kind="Question",
                title=title,
                parents=[],
                disputedInputs=[],
                stage1=s1_meta,
                state="Active",
                **info,
            ),
            pid,
        )
        self._append(pid, ev)
        return self.get_project(pid)

    def add_or_revise_step(self, project_id, data):
        events = self._read_events(project_id)
        nodes = replay(events)
        old = data.get("replaces", "")
        if old:
            require(old in nodes and nodes[old]["current"] == old, "Revise only the latest version of a step.")
        prior = nodes.get(old, {})
        parents = data.get("parents", [])
        require(
            isinstance(parents, list)
            and all(isinstance(k, str) and k in nodes and nodes[k]["current"] == k for k in parents)
            and len(parents) == len(set(parents)),
            "Select distinct current input steps.",
        )
        if not parents and prior.get("kind") != "Question":
            raise ValueError("Choose at least one input step.")
        kind = prior.get("kind") or choice(data.get("kind"), KINDS[1:])
        if old:
            reached = set(parents)
            for k, v in reversed(list(nodes.items())):
                if k in reached:
                    require(v["family"] != prior["family"], "A step cannot depend on itself or its own descendant.")
                    reached.update(v["parents"])
            field(data, "reason", True, 2000)
        info = {k: field(data, k) for k in DETAIL_FIELDS}
        if info["sha256"]:
            require(bool(re.fullmatch(r"[0-9a-f]{64}", info["sha256"])), "Use a valid 64-hex SHA-256 fingerprint.")
        require(bool(info["sha256"]) == bool(info["filename"]), "Provide both filename and SHA-256, or leave both blank.")

        reply_to = data.get("replyTo", "")
        if reply_to:
            require(reply_to in nodes and nodes[reply_to].get("dispatch"), "Reply must target a reserved handoff.")

        ident = uid()
        pm_raw = data.get("promorph")
        pm_rec = None
        if isinstance(pm_raw, dict):
            pm_all_keys = ("role", "mandate", "deliverable", *PROMORPH_EXTRA_KEYS)
            if any(clean(pm_raw.get(k, ""), 1200).strip() for k in pm_all_keys):
                pm_rec = {
                    "role": clean(pm_raw.get("role", ""), 120).strip(),
                    "mandate": clean(pm_raw.get("mandate", ""), 1200).strip(),
                    "deliverable": clean(pm_raw.get("deliverable", ""), 1200).strip(),
                }
                for ek in PROMORPH_EXTRA_KEYS:
                    val = clean(pm_raw.get(ek, ""), 1200).strip()
                    if ek == "context_mode" and val and val not in CONTEXT_MODES:
                        val = ""
                    if val:
                        pm_rec[ek] = val
        elif pm_raw is None and old:
            pm_rec = prior.get("promorph")
        rec = dict(
            op="record",
            id=ident,
            family=prior.get("family", ident),
            version=prior.get("version", 0) + 1,
            replaces=old,
            kind=kind,
            title=field(data, "title", True, 220),
            parents=parents,
            disputedInputs=[k for k in parents if nodes[k]["status"] in TRACED],
            stage1=prior.get("stage1"),
            state=choice(data.get("state", "Recorded"), STATES),
            **({"replyTo": reply_to} if reply_to else {}),
            **({"promorph": pm_rec} if pm_rec else {}),
            **info,
        )
        for existing in nodes.values():
            if existing["family"] != rec["family"] and _similar_step(rec, existing) and not info["exception"]:
                raise ValueError(
                    f"Possible duplicate of “{existing['title']}” ({existing['status']}). Fill in 'Exception' to justify a parallel branch."
                )
        ev = make_event(events, rec, project_id)
        self._append(project_id, ev)
        return self.get_project(project_id)

    def add_check(self, project_id, data):
        events = self._read_events(project_id)
        nodes = replay(events, drift=self._stage1_drift(events))
        key = choice(data.get("target"), nodes)
        n = nodes[key]
        require(n["current"] == key, "Review only the current version.")
        outcome = choice(data.get("outcome"), ("verified", "issue", "applied"))
        if outcome == "verified":
            require(
                not n["openEvidence"],
                "Complete reproducibility controls & reconstruction on this branch before marking Checked.",
            )
            if n.get("replyTo"):
                require(bool(nodes[n["replyTo"]].get("released")), "Release the handoff reservation before accepting a return.")
            require(
                not n.get("dispatch") and not n["blocked"] and n["status"] != "New decision",
                "Resolve blocked or drifted inputs before independent validation.",
            )
        required = {"reviewer", "change"}
        if outcome == "issue":
            required.update(("problem", "impact"))
        else:
            required.update(("test", "evidence", "finding", "limitations"))
        fields = {k: field(data, k, k in required) for k in CHECK_FIELDS}
        ev = make_event(events, dict(op="check", target=key, outcome=outcome, **fields), project_id)
        self._append(project_id, ev)
        return self.get_project(project_id)

    def repro_action(self, project_id, data, local_source=None):
        events = self._read_events(project_id)
        nodes = replay(events)
        key = choice(data.get("target"), nodes)
        v = nodes[key]
        r = v.get("repro")
        require(v["current"] == key and not v.get("dispatch"), "Select a current work step.")
        phase = choice(data.get("phase"), ("plan", "capture", "test", "review", "loss"))
        base_ev = dict(
            op="reproduction",
            phase=phase,
            target=key,
            subject=v["hash"],
            reviewer=field(data, "reviewer", True, 180),
        )
        if phase == "plan":
            info = {k: field(data, k, True, 4000) for k in ("claim", "contract", "design", "recipe")}
            rows = parse_census(field(data, "census", True, 500000))
            body = dict(
                **base_ev,
                **info,
                storage=field(data, "storage", False, 2000),
                rows=rows,
                anchor=compute_anchor(events)["digest"],
                timing=choice(data.get("timing", "before"), ("before", "existing")),
                reason=field(data, "reason", bool(r), 1800),
                supersedes=r["plan"]["hash"] if r else "",
            )
        else:
            require(r is not None, "Save an evidence plan first.")
            plan, copy = r["plan"], r["copy"]
            base_ev["plan"] = plan["hash"]
            if phase == "loss":
                body = dict(
                    **base_ev,
                    reason=field(data, "reason", True, 3000),
                    kind=choice(data.get("kind", "evidence"), ("evidence", "result", "both")),
                )
            else:
                require(not r["failure"], "Preserve this failed chain and start a new plan version for the repair.")
                if phase == "capture":
                    require(not copy, "Files already retained for this plan; start a new plan version to replace.")
                    require(data.get("authorized") is True, "Confirm permission and privacy check before retaining copies.")
                    run_id = uid()
                    dest = self._evidence_dir(project_id, run_id)
                    manifest = copy_evidence_set(plan["rows"], dest, source=local_source, files=data.get("files"))
                    body = dict(**base_ev, run=run_id, manifest=manifest, inventory=fingerprint(manifest), authorized=True)
                else:
                    require(copy is not None, "Retain declared files first.")
                    base_ev["archive"] = copy["hash"]
                    arch_dir = self._evidence_dir(project_id, copy["run"])
                    try:
                        verify_evidence_archive(arch_dir, plan["rows"], copy["manifest"])
                    except (OSError, ValueError) as exc:
                        body = dict(**base_ev, phase="loss", reason=str(exc), kind="evidence")
                    else:
                        if phase == "test":
                            try:
                                controls = run_archive_controls(plan["rows"], copy["manifest"], arch_dir)
                                body = dict(**base_ev, controls=controls)
                            except (OSError, ValueError) as exc:
                                body = dict(**base_ev, phase="loss", reason="Controls failed: " + str(exc), kind="evidence")
                        else:
                            require(r["test"] is not None, "Run negative-control archive tests first.")
                            require(r["review"] is None, "Assessment already recorded; start a new plan to revise.")
                            scopes = {s: choice(data.get(s, "not tested"), ("not tested", "supported", "limited")) for s in SCOPES}
                            require(
                                any(scopes[k] == "supported" for k in ("regenerate", "witness")),
                                "Mark either 'regenerate' or 'witness' supported, or flag a gap instead.",
                            )
                            fields = {k: field(data, k, True, 4000) for k in ("clean", "positive", "negative", "limits")}
                            require(
                                fields["positive"].casefold() != fields["negative"].casefold(),
                                "Positive and negative controls must describe distinct outcomes.",
                            )
                            require(data.get("isolated") is True, "Confirm clean isolated reconstruction conditions.")
                            body = dict(**base_ev, **fields, scopes=scopes, controls=r["test"]["hash"], isolated=True)
        ev = make_event(events, body, project_id)
        self._append(project_id, ev)
        return self.get_project(project_id)

    def anchor_or_checkpoint(self, project_id, kind, data):
        events = self._read_events(project_id)
        nodes = replay(events, drift=self._stage1_drift(events))
        a = compute_anchor(events)
        if kind == "anchor":
            require(nodes[a["root"]]["status"] != "New decision", "Reconcile the Stage 1 decision before pinning a statement.")
            body = dict(
                op="anchor",
                target=a["root"],
                version=a["version"] + 1,
                previousAnchor=a["digest"],
                reviewer=field(data, "reviewer", True, 160),
                reason=field(data, "reason", True, 1200),
                statement=field(data, "statement", True, 4000),
                boundaries=field(data, "boundaries", False, 4000),
                success=field(data, "success", False, 4000),
            )
        else:
            key = choice(data.get("target"), nodes)
            require(nodes[key]["current"] == key, "Save checkpoints on the current version.")
            body = dict(
                op="checkpoint",
                target=key,
                anchorHash=a["digest"],
                reviewer=field(data, "reviewer", True, 160),
                done=field(data, "done", True, 4000),
                open=field(data, "open", True, 4000),
                next=field(data, "next", True, 4000),
                evidence=field(data, "evidence", False, 2000),
            )
        ev = make_event(events, body, project_id)
        self._append(project_id, ev)
        return self.get_project(project_id)

    def create_handoff(self, project_id, data):
        events = self._read_events(project_id)
        nodes = replay(events)
        parent = choice(data.get("target"), nodes)
        require(nodes[parent]["current"] == parent, "Issue a handoff from the current step version.")
        prompt_text = build_handoff_prompt(events, nodes, parent, data)
        ident = uid()
        info = {k: "" for k in DETAIL_FIELDS}
        info.update(
            owner=field(data, "recipient", True, 120),
            notes=field(data, "question", True, 4000),
            location=field(data, "targets", False, 2000),
            scope=field(data, "acceptance", True, 2000),
        )
        ev = make_event(
            events,
            dict(
                op="record",
                id=ident,
                family=ident,
                version=1,
                replaces="",
                kind="Handoff",
                title=f"Handoff → {info['owner']}: {nodes[parent]['title']}"[:200],
                parents=[parent],
                disputedInputs=[parent] if nodes[parent]["status"] in TRACED else [],
                stage1=None,
                state="Active",
                dispatch=dict(
                    recipient=info["owner"],
                    targets=info["location"],
                    acceptance=info["scope"],
                    prompt=prompt_text,
                    prompt_sha256=digest(prompt_text.encode("utf-8")),
                ),
                **info,
            ),
            project_id,
        )
        self._append(project_id, ev)
        proj = self.get_project(project_id)
        proj["created_handoff"] = dict(id=ident, prompt=prompt_text, prompt_sha256=ev["dispatch"]["prompt_sha256"])
        return proj

    def hold_or_release_handoff(self, project_id, op_kind, data):
        events = self._read_events(project_id)
        nodes = replay(events)
        key = choice(data.get("target"), nodes)
        n = nodes[key]
        require(bool(n.get("dispatch")), "Select a handoff reservation.")
        ev = make_event(
            events,
            dict(
                op=choice(op_kind, ("hold", "release")),
                target=key,
                reviewer=field(data, "reviewer", True, 160),
                reason=field(data, "reason", True, 1200),
            ),
            project_id,
        )
        self._append(project_id, ev)
        return self.get_project(project_id)

    def export_bundle(self, project_id, kind, target_id=None):
        events = self._read_events(project_id)
        nodes = replay(events, drift=self._stage1_drift(events))
        if kind == "stage3":
            return build_stage3_brief(project_id, events, nodes, target_id or events[-1].get("target") or list(nodes)[-1])
        if kind == "structure":
            anon = [
                dict(
                    id=n["id"],
                    kind=n["kind"],
                    version=n["version"],
                    status=n["status"],
                    parents=n["parents"],
                    has_repro=bool(n.get("repro")),
                    repro_label=(n.get("repro") or {}).get("label", ""),
                )
                for n in nodes.values()
            ]
            return dict(schema="callosum-lifecycle-structure/1", project=project_id, head=events[-1]["hash"], nodes=anon)
        if kind == "recovery":
            t = target_id or list(nodes)[-1]
            a = compute_anchor(events)
            n = nodes[choice(t, nodes)]
            cps = n.get("checkpoints", [])
            lines = [
                "CALLOSUM · STAGE 2 RECOVERY PACKET",
                f"Project: {project_id} · Events: {len(events)} · Head: {events[-1]['hash']}",
                f"Focus: {n['id']} ({n['title']} · v{n['version']} · {n['status']})",
                "",
                f"Anchor: {a['statement']} ({a['digest']})",
                *(["Target: " + a["estimate"]] if a["estimate"] else []),
                *(["Preserve: " + a["boundaries"]] if a["boundaries"] else []),
                "",
                "LATEST CHECKPOINT" if cps else "NO CHECKPOINT RECORDED YET",
                *(
                    [
                        f"#{cps[-1]['seq']} by {cps[-1]['reviewer']} at {cps[-1]['at']}",
                        "Established: " + cps[-1]["done"],
                        "Open: " + cps[-1]["open"],
                        "Next: " + cps[-1]["next"],
                    ]
                    if cps
                    else []
                ),
            ]
            return dict(text="\n".join(lines) + "\n")
        return dict(
            schema="callosum-lifecycle-log/1",
            project=project_id,
            chain=verify_chain(events),
            events=events,
        )

    def promorph_decompose(self, data):
        """Turn a complex problem (or an existing step) into an anthropomorphized PM hierarchy.

        Subtask lines accept: Title | Role | Deliverable | Kind | ContextMode | WriteScope | VerifyGate (only Title required).
        Pre-validates every line and target parent atomically before writing any project or event.
        """
        raw_lines = [ln.strip() for ln in field(data, "subtasks", True, 20000).splitlines() if ln.strip()]
        require(1 <= len(raw_lines) <= 24, "Decompose into between 1 and 24 subtasks per pass.")
        project_id = clean(data.get("project", ""), 80).strip()
        parent_id = clean(data.get("parent", ""), 80).strip()

        default_cycle = ("Source", "Decision", "Task", "Run", "Result", "Check")
        def_ctx_override = clean(data.get("default_context_mode", ""), 40).strip()
        if def_ctx_override not in CONTEXT_MODES:
            def_ctx_override = ""
        def_budget_override = clean(data.get("token_budget", ""), 40).strip()
        def_ro_override = clean(data.get("read_only", ""), 1200).strip()
        def_stop_override = clean(data.get("stop_rule", ""), 1200).strip()
        def_gate_override = clean(data.get("verify_gate", ""), 1200).strip()

        # Pre-parse and validate all subtask lines atomically before touching disk
        parsed_specs = []
        for idx, line in enumerate(raw_lines):
            parts = [p.strip() for p in line.split("|")]
            st_title = clean(parts[0], 220).strip()
            require(bool(st_title), f"Empty subtask title on line {idx + 1}.")
            st_role = clean(parts[1], 120).strip() if len(parts) > 1 else ""
            st_deliv = clean(parts[2], 1200).strip() if len(parts) > 2 else ""
            st_kind = parts[3] if len(parts) > 3 and parts[3] in KINDS[1:] else default_cycle[min(idx, len(default_cycle) - 1)]
            st_ctx = parts[4] if len(parts) > 4 and parts[4] in CONTEXT_MODES else def_ctx_override
            st_ws = clean(parts[5], 1200).strip() if len(parts) > 5 else ""
            st_gate = clean(parts[6], 1200).strip() if len(parts) > 6 and parts[6].strip() else def_gate_override
            parsed_specs.append((idx, st_title, st_role, st_deliv, st_kind, st_ctx, st_ws, st_gate))

        if not project_id:
            title = field(data, "problem", True, 220)
            goal = field(data, "goal", False, 4000) or title
            owner = field(data, "owner", False, 120) or "Program Lead"
            deliv_root = field(data, "deliverable", False, 2000)
            proj = self.create_project(dict(title=title, notes=goal, scope=deliv_root, owner=owner))
            project_id = proj["project"]
            parent_id = proj["anchor"]["root"]
        else:
            events = self._read_events(project_id)
            nodes = replay(events)
            if not parent_id:
                parent_id = compute_anchor(events)["root"]
            require(
                parent_id in nodes and nodes[parent_id]["current"] == parent_id,
                "Decompose only the latest current version of a step.",
            )
            require(
                not nodes[parent_id].get("dispatch"),
                "Cannot decompose an external handoff reservation into internal subtasks.",
            )
            proj = self.get_project(project_id)

        created_ids = []
        for idx, st_title, st_role, st_deliv, st_kind, st_ctx, st_ws, st_gate in parsed_specs:
            def_role, _ = PROMORPH_ROLES.get(st_kind, ("Workstream Owner", "I own this deliverable."))
            role_final = st_role or def_role
            mandate = f"As {role_final}, I own “{st_title}” and deliver {st_deliv or 'a verified artifact'} before downstream work proceeds."
            chain_gate = (
                bool(data.get("chain_gate"))
                and idx == len(parsed_specs) - 1
                and len(created_ids) >= 2
                and st_kind in ("Result", "Check")
            )
            parents = list(created_ids) if chain_gate else [parent_id]
            pm_payload = dict(role=role_final, mandate=mandate, deliverable=st_deliv or st_title)
            if st_ctx:
                pm_payload["context_mode"] = st_ctx
            if def_budget_override:
                pm_payload["token_budget"] = def_budget_override
            if def_ro_override:
                pm_payload["read_only"] = def_ro_override
            if st_ws:
                pm_payload["write_scope"] = st_ws
            if def_stop_override:
                pm_payload["stop_rule"] = def_stop_override
            if st_gate:
                pm_payload["verify_gate"] = st_gate
            proj = self.add_or_revise_step(
                project_id,
                dict(
                    title=st_title,
                    kind=st_kind,
                    parents=parents,
                    owner=role_final,
                    scope=st_deliv or st_title,
                    notes=mandate,
                    state="Planned",
                    exception=f"ProMorph subtask #{idx + 1}",
                    promorph=pm_payload,
                ),
            )
            created_ids.append(proj["nodes"][-1]["id"])
        proj["promorph_created"] = created_ids
        return proj

    def get_context_brief(self, project_id, target_id=None):
        events = self._read_events(project_id)
        drift = self._stage1_drift(events)
        nodes = replay(events, drift=drift)
        tid = target_id or list(nodes)[-1]
        return compile_role_context_brief(project_id, events, nodes, tid, drift=drift)

    def get_context_hygiene(self, project_id):
        events = self._read_events(project_id)
        drift = self._stage1_drift(events)
        nodes = replay(events, drift=drift)
        return analyze_context_hygiene(project_id, events, nodes, drift=drift)

    def export_promorph_roster(self, project_id):
        """Export an actionable PM roster & standup brief with roles, mandates, dependencies, and hygiene audit."""
        events = self._read_events(project_id)
        drift = self._stage1_drift(events)
        nodes = replay(events, drift=drift)
        a = compute_anchor(events)
        hygiene = analyze_context_hygiene(project_id, events, nodes, drift=drift)
        current_nodes = [n for n in nodes.values() if n["current"] == n["id"]]
        lines = [
            f"# ProMorph Context & Project Roster · {nodes[a['root']]['title']}",
            "",
            f"- Anchor: {a['statement']} (`{a['digest'][:12]}`)",
            f"- Chain head: `{events[-1]['hash'][:16]}` ({len(events)} events)",
            f"- Context footprint: ~{hygiene['total_tokens']} est. brief tokens across {hygiene['active_count']} active roles · {len(hygiene['findings'])} hygiene alert(s)",
            "",
            "| Role | Context Mode | Budget | Deliverable | Status | Live PM Voice |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for n in current_nodes:
            pm = n["promorph_view"]
            lines.append(
                f"| **{_md_cell(pm['role'])}** (`{_md_cell(n['kind'])}`) | `{_md_cell(pm['context_mode'])}` | `{_md_cell(pm['token_budget'])}` | {_md_cell(n['title'])} | `{_md_cell(n['status'])}` | {_md_cell(pm['voice'])} |"
            )
        lines.extend(["", "## Context Hygiene Audit", ""])
        if not hygiene["findings"]:
            lines.append("- **CLEAN:** Zero parallel write-scope collisions, clean-room isolation held across checks, and all briefs within token budget.")
        else:
            for f in hygiene["findings"]:
                lines.append(f"- **[{f['sev'].upper()}]** {f['title']} — {f['detail']}")
        lines.extend(["", "## Role Mandates & Context Engineering Contracts", ""])
        for n in current_nodes:
            pm = n["promorph_view"]
            deps = ", ".join(nodes[p]["promorph_view"]["role"] + " (" + nodes[p]["title"] + ")" for p in n["parents"]) or "None (Project Root)"
            lines.append(f"### {pm['role']} — {n['title']} (`{n['status']}`)")
            lines.append(f"- **Mandate:** {pm['mandate']}")
            lines.append(f"- **Deliverable:** {pm['deliverable']}")
            lines.append(f"- **Context policy:** `{pm['context_mode']}` · budget `{pm['token_budget']}`")
            lines.append(f"- **Read-only guardrails:** {pm['read_only']}")
            lines.append(f"- **Authorized write scope:** {pm['write_scope']}")
            lines.append(f"- **Stop / compaction rule:** {pm['stop_rule']}")
            lines.append(f"- **Verification gate:** {pm['verify_gate']}")
            lines.append(f"- **Depends on:** {deps}")
            lines.append(f"- **Current status:** {pm['voice']}")
            lines.append("")
        return dict(markdown="\n".join(lines), hygiene=hygiene)

    def restore_evidence_to_disk(self, project_id, target_id, dest_dir):
        """Desktop-only lossless restore of retained archive bytes into a fresh directory."""
        events = self._read_events(project_id)
        nodes = replay(events)
        n = nodes[choice(target_id, nodes)]
        r = n.get("repro")
        require(r and r.get("copy"), "No retained evidence archive on this step.")
        dest = Path(dest_dir).expanduser().resolve()
        require(not dest.exists(), f"Destination already exists; choose a brand-new folder: {dest}")
        src = self._evidence_dir(project_id, r["copy"]["run"])
        manifest = copy_evidence_set(r["plan"]["rows"], dest, source=src)
        return dict(dest=str(dest), files=len(manifest), inventory=fingerprint(manifest))
