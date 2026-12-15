'use strict';
if (typeof icons !== 'undefined') {
  Object.assign(icons, {
    tree: 'M12 22V11m0 6-6-5m6 2 6-5M9 6a3 3 0 1 1 6 0 3 3 0 1 1-6 0M2 10a2 2 0 1 1 4 0 2 2 0 1 1-4 0M18 7a2 2 0 1 1 4 0 2 2 0 1 1-4 0',
    shield: 'M12 2 4 5v6q0 7 8 11 8-4 8-11V5zM8 11l3 3 5-5',
    clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2',
    search: 'M16 10a6 6 0 1 1-12 0 6 6 0 1 1 12 0m-2 5 6 6',
  });
}

let activeProject = null,
  lcSelectedId = '',
  lcHighlight = 'none', // 'none' | 'trail' | 'impact'
  lcProMorph = false,
  lcMode = 'tree', // 'tree' | 'context' | 'outline'
  lcDaylight = false,
  lcZoom = 1,
  lcFilter = '',
  lcAllVersions = false,
  lcPendingFiles = [];

const LC_KINDS = ['Source', 'Decision', 'Task', 'Run', 'Result', 'Check'];
const LC_KIND_ICON = {
  Question: 'tree',
  Source: 'file',
  Decision: 'focus',
  Task: 'list',
  Run: 'play',
  Result: 'graph',
  Check: 'shield',
  Handoff: 'share',
};
const LC_CTX_MODES = [
  ['isolated', 'Isolated clean-room', 'Only pinned anchor + direct parent deliverables + file hashes (prevents context pollution & bias).'],
  ['minimal_anchor', 'Anchored minimal', 'Pinned anchor + direct upstream summaries + explicit target boundaries.'],
  ['witness_only', 'Witness-only (raw)', 'Raw primary input paths, census manifest, and SHA-256 digests with zero interpretive commentary.'],
  ['full_branch', 'Synthesized branch', 'Compacted upstream checkpoints + verified deliverables along the active evidence trail.'],
];
const LC_CTX_MAP = Object.fromEntries(LC_CTX_MODES.map(([k, lbl, desc]) => [k, { label: lbl, desc }]));
const LC_BUDGETS = ['16k', '24k', '32k', '64k', '128k'];
const LC_PLAYBOOKS = {
  study: {
    name: 'Cross-vault study',
    problem: 'Cross-vault replication study',
    goal: 'Independently verified bridge claim ready for Stage 3 brief',
    budget: '24k',
    readOnly: 'Keep raw vault Markdown, BibTeX, and benchmark inputs strictly read-only.',
    stopRule: 'Stop on first failed negative control, missing hash, or Rule B leakage.',
    verifyGate: 'Clean-sandbox .repro.json replay + 3/3 negative controls caught.',
    lines:
      'Freeze primary vaults & hashes | Data Steward | Immutable SHA-256 vault snapshot | Source | witness_only | manifests/vault_census.json\n' +
      'Fix estimand & null cutoff | Scope Architect | Pre-registered Rule B contract | Decision | minimal_anchor | specs/estimand_contract.md\n' +
      'Execute pushout & spillover sweep | Execution Engineer | Canonical calculations JSON | Run | isolated | outputs/pushout_results.json\n' +
      'Challenge with negative controls | Red-Team Reviewer | Clean-sandbox verification sign-off | Check | isolated | Read-only audit verdict',
  },
  proof: {
    name: 'Certified proof / math',
    problem: 'Certified spectral lower bound verification',
    goal: 'Machine-checked enclosure with zero float shortcuts across 100% of domain',
    budget: '32k',
    readOnly: 'Upstream theorem statements, boundary data, and proof harness stay immutable.',
    stopRule: 'Stop immediately on pole cancellation failure, empty interval, or 2nd debug cycle.',
    verifyGate: 'Exact rational / outward-rounded MPFR check across 100% of domain boxes.',
    lines:
      'Lock axioms & domain corners | Axiom Steward | Exact rational parameter box | Source | witness_only | certs/domain_spec.json\n' +
      'Verify pole cancellation algebra | Analytical Reformulator | Hand-checked smooth reformulation | Decision | minimal_anchor | notes/smooth_form.md\n' +
      'Run outward-rounded MPFR cert | Interval Certifier | Verified box enclosure JSON | Run | isolated | certs/mpfr_enclosure.json\n' +
      'Adversarial corner & edge audit | Clean-Room Referee | Independent rational cross-check | Check | isolated | Read-only referee report',
  },
  code: {
    name: 'Scoped codebase refactor',
    problem: 'Modular architecture refactor with zero regressions',
    goal: 'Narrow-interface module extraction verified by fast unit + E2E suite',
    budget: '24k',
    readOnly: 'Keep public API contract, test fixtures, and upstream data files immutable.',
    stopRule: 'Stop if diff exceeds declared write scope or introduces new compiler warnings.',
    verifyGate: 'Zero-warning build + unit + cross-browser E2E test pass.',
    lines:
      'Map callers & invariants | Context Cartographer | Exact interface & caller inventory | Source | witness_only | docs/interface_map.md\n' +
      'Freeze module boundary spec | Interface Architect | Typed contract & failure modes | Decision | minimal_anchor | docs/module_spec.md\n' +
      'Implement scoped module edit | Scoped Implementer | Clean modular patch (<800 lines) | Run | isolated | src/module_core/\n' +
      'Clean-room regression sweep | Clean-Room Auditor | Zero-warning build + full E2E pass | Check | isolated | Read-only QA report',
  },
  hygiene: {
    name: 'Drift & compaction audit',
    problem: 'Long-horizon research context compaction & drift audit',
    goal: 'Clean compacted anchor, reconciled branches, and zero stale assumptions',
    budget: '16k',
    readOnly: 'Never delete historical event chain or unverified branch logs.',
    stopRule: 'Stop and surface conflict whenever branch outputs contradict the pinned anchor.',
    verifyGate: 'Cold-start clean-context reconstruction matches pinned anchor.',
    lines:
      'Audit anchor vs live branches | Anchor Auditor | Explicit drift & conflict ledger | Decision | minimal_anchor | audit/drift_report.md\n' +
      'Compact verified branch state | State Compactor | Minimal high-signal recovery brief | Task | full_branch | audit/compacted_brief.md\n' +
      'Verify from cold-start prompt | Cold-Start Verifier | Clean-context reproducibility check | Check | isolated | Read-only cold-start check',
  },
};

// Full Tree of Life Cycle bioluminescent willow canopy (430 stars, 48 roots, 170 vines, 7 glowing blossoms/auras per vine, 86 water ripples)
const LC_WILLOW_CANOPY = (() => {
  let seed = 412;
  const rnd = () => (seed = (Math.imul(1664525, seed) + 1013904223) >>> 0) / 4294967296;
  const r1 = (x) => Math.round(x * 10) / 10;
  let ink = `<svg aria-hidden="true" viewBox="0 0 1000 600" preserveAspectRatio="xMidYMid slice" class="lc-canopy">
    <defs>
      <linearGradient id="lcFiber" x1="0" x2="0" y1="1" y2="0"><stop stop-color="#538ffe"/><stop offset=".45" stop-color="#7ae6ff"/><stop offset="1" stop-color="#d8a6ff"/></linearGradient>
      <linearGradient id="lcVine" x2="0" y2="1"><stop stop-color="#9587ff" stop-opacity=".08"/><stop offset=".42" stop-color="#dd9bff" stop-opacity=".70"/><stop offset="1" stop-color="#ae74fe" stop-opacity="0"/></linearGradient>
      <radialGradient id="lcSoul"><stop stop-color="#bb93ff" stop-opacity=".36"/><stop offset="1" stop-color="#9053f5" stop-opacity="0"/></radialGradient>
      <radialGradient id="lcPool"><stop stop-color="#70edff" stop-opacity=".28"/><stop offset="1" stop-color="#3563ab" stop-opacity="0"/></radialGradient>
      <radialGradient id="lcAura"><stop stop-color="#efdaff"/><stop offset=".22" stop-color="#d586ff" stop-opacity=".68"/><stop offset="1" stop-color="#ab6efe" stop-opacity="0"/></radialGradient>
    </defs>
    <ellipse cx="495" cy="205" rx="502" ry="295" fill="url(#lcSoul)"/>
    <ellipse cx="500" cy="539" rx="420" ry="70" fill="url(#lcPool)"/>`;
  const dot = (x, y, r, fill, op) => {
    ink += `<circle cx="${r1(x)}" cy="${r1(y)}" r="${r1(r)}" fill="${fill}" opacity="${r1(op)}"/>`;
  };
  const line = (d, stroke, sw, op) => {
    ink += `<path d="${d}" fill="none" stroke="${stroke}" stroke-width="${r1(sw)}" opacity="${r1(op)}"/>`;
  };
  for (let i = 0; i < 430; i++) {
    dot(rnd() * 1000, rnd() * 600, rnd() * 1.15 + 0.25, i % 3 ? '#cbcffe' : '#80f2f4', rnd() * 0.6 + 0.12);
  }
  for (const sign of [-1, 1]) {
    const x = (v) => r1(500 + v * sign);
    for (let i = 0; i < 48; i++) {
      const a = rnd(),
        dx = a * 420 + 30,
        dy = 520 + rnd() * 76,
        mid = 30 + rnd() * 70;
      line(
        `M${x(rnd() * 14)} 418 C${x(-25 + rnd() * 41)} 545 ${x(mid)} 499 ${x(mid + 40)} 538 S${x(dx * 0.85)} ${r1(dy - 24)} ${x(dx)} ${r1(dy)}`,
        i % 3 ? '#7ce4ff' : '#ab8dfd',
        0.6 + rnd() * 1.35,
        0.14 + rnd() * 0.26,
      );
    }
    for (let i = 0; i < 170; i++) {
      const t = rnd(),
        dx = t * 419 + 35,
        h = 45 + t * t * 142 + rnd() * 78,
        dy = r1(134 + rnd() * 198 - 52 * t * t),
        end = x(dx + rnd() * 16 - 8),
        j = r1(h);
      if (i % 4 === 0) {
        line(
          `M${x(rnd() * 58 - 26)} 514 C${x(66 - rnd() * 99)} 420 ${x(-82 + rnd() * 127)} 339 ${x(58 + rnd() * 40)} 265 S${end} ${r1(j - 116)} ${end} ${j}`,
          'url(#lcFiber)',
          rnd() * 2 + 0.45,
          0.11 + rnd() * 0.28,
        );
      }
      const bend = rnd() * 22 - 11;
      line(`M${end} ${j - 38} q${r1(bend)} ${r1(dy * 0.43)} 0 ${dy}`, 'url(#lcVine)', rnd() * 1.45 + 0.5, 0.26 + rnd() * 0.56);
      for (let b = 0; b < 7; b++) {
        const z = rnd(),
          cx = end + 2 * bend * (1 - z) * z,
          cy = j - 38 + dy * (0.86 * z + 0.14 * z * z);
        if (rnd() < 0.1) dot(cx, cy, rnd() * 7 + 3, 'url(#lcAura)', 0.78);
        dot(cx, cy, rnd() * 1.35 + 0.27, i % 4 ? '#e3b6ff' : '#a69fff', 0.18 + rnd() * 0.66);
      }
    }
    for (let i = 0; i < 86; i++) {
      const y = rnd() * 49;
      line(`M${x(rnd() * 474)} ${r1(536 + y)}h${r1(rnd() * 40 + 3)}`, '#b9f3ff', 0.55 + rnd() * 0.85, 0.12 + rnd() * 0.30);
    }
  }
  return ink + '</svg>';
})();

const LC_SCOPES = [
  ['replay', 'Replayed derived results'],
  ['regenerate', 'Regenerated from primary inputs'],
  ['witness', 'Verified from retained witnesses'],
  ['implementation', 'Independent implementation'],
  ['validity', 'Mathematical validity'],
  ['replication', 'Third-party replication'],
];

const lcStatusCls = (st) =>
  st === 'Checked'
    ? 'ok'
    : st === 'Issue'
      ? 'bad'
      : ['Review', 'New decision', 'Pending', 'Stop requested'].includes(st)
        ? 'warn'
        : '';

const lcStatusGlyph = (st) =>
  st === 'Checked'
    ? '✓'
    : st === 'Issue'
      ? '!'
      : ['Review', 'New decision', 'Pending', 'Stop requested'].includes(st)
        ? '↻'
        : st === 'Replaced'
          ? '↗'
          : st === 'Active'
            ? '◉'
            : st === 'Planned'
              ? '○'
              : '●';

function lcNodeMap() {
  return new Map((activeProject?.nodes || []).map((n) => [n.id, n]));
}

function lcUpstream(map, id) {
  const seen = new Set([id]);
  const arr = [...map.values()];
  for (let i = arr.length - 1; i >= 0; i--) {
    if (seen.has(arr[i].id)) arr[i].parents.forEach((p) => seen.add(p));
  }
  // Return in forward topological order (root -> intermediate ancestors -> target) matching Python & Rust
  const ordered = new Set();
  for (const n of arr) {
    if (seen.has(n.id)) ordered.add(n.id);
  }
  return ordered;
}

function parseTokenBudget(raw) {
  const s = String(raw || '').trim().toLowerCase();
  if (!s) return 24000;
  const mk = s.match(/^([0-9]+(?:\.[0-9]+)?)\s*k$/);
  if (mk) return Math.max(1, Math.round(parseFloat(mk[1]) * 1000));
  const mn = s.match(/^([0-9]+)$/);
  if (mn) return Math.max(1, parseInt(mn[1], 10));
  return 24000;
}

function extractWritePaths(writeScope) {
  const raw = String(writeScope || '').trim();
  const low = raw.toLowerCase();
  if (!raw || low.startsWith('read-only') || low.startsWith('text-only') || low.startsWith('text only') || low.startsWith('none')) {
    return [];
  }
  const out = [];
  for (const part of raw.split(/[,;\n]+/)) {
    let tok = part.trim().replace(/^[`"']+|[`"']+$/g, '');
    if (!tok || tok.includes(' ')) continue;
    while (tok.startsWith('./')) tok = tok.slice(2);
    tok = tok.replace(/\/+$/, '');
    if (!tok) continue;
    if (tok.includes('/') || /\.[a-z0-9]{1,10}$/i.test(tok)) {
      const key = tok.toLowerCase();
      if (!out.includes(key)) out.push(key);
    }
  }
  return out;
}

function pathsOverlap(pa, pb) {
  return pa === pb || pa.startsWith(pb + '/') || pb.startsWith(pa + '/');
}

function lcDownstream(map, id) {
  const seen = new Set([id]);
  for (const n of map.values()) {
    if (n.parents.some((p) => seen.has(p))) seen.add(n.id);
  }
  return seen;
}

function lcNodeDepths(nodes) {
  const depth = new Map();
  for (const n of nodes) {
    const d = n.parents.length ? Math.max(...n.parents.map((p) => depth.get(p) ?? 0)) + 1 : 0;
    depth.set(n.id, d);
  }
  return depth;
}

function lcSearchMatches(nodes, query) {
  const s = (query || '').trim().toLowerCase();
  if (!s) return null;
  const hit = new Set();
  for (const n of nodes) {
    const pm = n.promorph_view || {};
    const hay = [
      n.title,
      n.notes,
      n.kind,
      n.status,
      n.scope,
      n.owner,
      n.model,
      n.filename,
      n.location,
      n.id,
      pm.role,
      pm.mandate,
      pm.deliverable,
      pm.context_mode,
      pm.write_scope,
      pm.read_only,
      pm.stop_rule,
      pm.verify_gate,
    ]
      .join(' ')
      .toLowerCase();
    if (hay.includes(s)) hit.add(n.id);
  }
  return hit;
}

// Compile a policy-filtered, hash-pinned, zero-bloat Context Engineering Brief for any step/role (parity with Python & Rust)
function buildRoleContextBrief(proj, nodeId) {
  const nodesArr = proj?.nodes || [];
  const map = new Map(nodesArr.map((nd) => [nd.id, nd]));
  const n = map.get(nodeId);
  if (!n) return { text: '', tokens: 0, budgetTokens: 24000, overBudget: false, includedIds: [] };
  const pm = n.promorph_view || {};
  const mode = LC_CTX_MAP[pm.context_mode] ? pm.context_mode : 'minimal_anchor';
  const anchor = proj.anchor || {};
  const upAll = [...lcUpstream(map, nodeId)].filter((k) => k !== nodeId);
  let includedIds;
  if (mode === 'isolated' || mode === 'witness_only') {
    const allowed = new Set((n.parents || []).filter((p) => map.has(p)));
    includedIds = nodesArr.filter((nd) => allowed.has(nd.id)).map((nd) => nd.id);
  } else if (mode === 'minimal_anchor') {
    const allowed = new Set([anchor.root, ...(n.parents || [])].filter((p) => p && p !== nodeId && map.has(p)));
    includedIds = nodesArr.filter((nd) => allowed.has(nd.id)).map((nd) => nd.id);
  } else {
    includedIds = upAll;
  }

  const budgetStr = pm.token_budget || '24k';
  const budgetTokens = parseTokenBudget(budgetStr);
  const evCount = proj.events?.length || proj.chain?.events || proj.total || 0;
  const hasDrift = Boolean(proj.stage1_drift || anchor.review);

  const lines = [
    `# ROLE CONTEXT BRIEF · ${pm.role || n.kind} — ${n.title}`,
    '',
    '## 1. Pinned Identity & Hash Chain',
    `- Project: \`${proj.project}\` · Chain head: \`${(proj.head || '').slice(0, 16)}\` (${evCount} events)`,
    `- Target step: \`${n.id}\` (v${n.version}, ${n.kind}, status: \`${n.status}\`)`,
    `- Project anchor (rev ${anchor.version ?? 0}, \`${(anchor.digest || '').slice(0, 12)}\`): ${anchor.statement || nodesArr[0]?.title || ''}`,
    ...(anchor.estimate ? [`- Target estimand / deliverable: ${anchor.estimate}`] : []),
    ...(anchor.boundaries ? [`- Anchor invariants to preserve: ${anchor.boundaries}`] : []),
    ...(anchor.success ? [`- Project completion test: ${anchor.success}`] : []),
    ...(hasDrift ? ['- **[ANCHOR / STAGE 1 DRIFT]:** Reconcile upstream question/anchor drift before final sign-off.'] : []),
    '',
    '## 2. Role Mandate & Output Contract',
    `- **Role:** ${pm.role || n.kind}`,
    `- **Mandate:** ${pm.mandate || n.notes || ''}`,
    `- **Deliverable:** ${pm.deliverable || n.scope || n.title}`,
    `- **Context policy:** \`${mode}\` (${LC_CTX_MAP[mode]?.label || mode}) · Target budget: \`${budgetStr}\` (${budgetTokens} tokens)`,
    '',
    '## 3. Context Engineering Boundaries',
    `- **Read-only guardrails:** ${pm.read_only || 'Treat all upstream originals as immutable.'}`,
    `- **Authorized write scope:** ${pm.write_scope || 'Text-only analysis / no file edits.'}`,
    `- **Stop / compaction trigger:** ${pm.stop_rule || 'Stop on first invariant violation or 2nd debug cycle and save a Checkpoint.'}`,
    `- **Decisive verification gate:** ${pm.verify_gate || 'Positive + negative control check.'}`,
    '',
    `## 4. Curated Upstream Context (${includedIds.length} step${includedIds.length === 1 ? '' : 's'} allowed by \`${mode}\`)`,
  ];

  if (!includedIds.length) {
    lines.push('- Root step (no upstream dependencies).');
  } else {
    for (const pid of includedIds) {
      const pn = map.get(pid);
      const ppm = pn.promorph_view || {};
      lines.push(`- **${pn.title}** (\`${pn.id}\` · ${pn.kind} v${pn.version} · \`${pn.status}\` · owner: ${ppm.role || pn.owner || '—'})`);
      if (pn.current !== pn.id) {
        const curN = map.get(pn.current);
        lines.push(`  - **[STALE INPUT]:** Superseded by \`${pn.current}\` (v${curN?.version ?? '?'}) — revise step inputs before sign-off.`);
      } else if (['Issue', 'Review', 'New decision', 'Pending'].includes(pn.status) || pn.openEvidence?.length) {
        lines.push(`  - **[UNVERIFIED UPSTREAM]:** Step is \`${pn.status}\` or has open evidence — do not treat as settled.`);
      }
      if (mode === 'witness_only') {
        if (pn.filename) lines.push(`  - Primary file: \`${pn.filename}\` (SHA-256: \`${pn.sha256}\`)`);
        if (pn.repro?.copy?.manifest?.length) {
          lines.push(`  - Retained manifest (${pn.repro.copy.manifest.length} files, inventory \`${pn.repro.copy.inventory.slice(0, 12)}\`)`);
        }
        if (pn.scope) lines.push(`  - Scope: ${pn.scope}`);
      } else {
        if (pn.scope) lines.push(`  - Deliverable/scope: ${pn.scope}`);
        if (pn.notes && mode !== 'isolated') lines.push(`  - Summary: ${pn.notes}`);
        if (pn.filename) lines.push(`  - Pinned file: \`${pn.filename}\` (\`${pn.sha256.slice(0, 16)}…\`)`);
        if (pn.repro?.label) lines.push(`  - Reproducibility: ${pn.repro.label}`);
        const lastCp = pn.checkpoints?.at(-1);
        if (lastCp && mode === 'full_branch') {
          lines.push(`  - Latest checkpoint (#${lastCp.seq}): Done: ${lastCp.done} | Open: ${lastCp.open}`);
        }
      }
    }
  }

  lines.push(
    '',
    '## 5. Return & Non-Overwrite Protocol',
    '- Work strictly within your authorized write scope; never silently edit upstream read-only artifacts.',
    '- Label verified facts separately from unverified assumptions or blockers.',
    '- Return a concise artifact + exact verification evidence so it can be logged cleanly into the Stage 2 tree.',
    '',
  );

  const text = lines.join('\n');
  const tokens = Math.max(1, Math.floor(([...text].length + 2) / 4));
  return { text, tokens, budgetTokens, overBudget: tokens > budgetTokens, includedIds };
}

// Automated Context Hygiene Analyzer across the active tree (parity with Python & Rust)
function analyzeContextHygiene(proj) {
  const allNodes = proj?.nodes || [];
  const nodes = allNodes.filter((n) => n.current === n.id);
  const depths = lcNodeDepths(allNodes);
  const map = new Map(allNodes.map((nd) => [nd.id, nd]));
  const findings = [];
  let totalTokens = 0;

  if (proj?.stage1_drift || proj?.anchor?.review) {
    findings.push({
      sev: 'warn',
      id: proj.anchor?.root || nodes[0]?.id || '',
      title: 'Project anchor / Stage 1 drift requires reconciliation',
      detail: 'Upstream Stage 1 study or root Question changed since the last pinned Anchor.',
    });
  }

  const upSets = new Map();
  const writePaths = new Map();
  for (const n of nodes) {
    const pm = n.promorph_view || {};
    const brief = buildRoleContextBrief(proj, n.id);
    totalTokens += brief.tokens;
    upSets.set(n.id, lcUpstream(map, n.id));
    writePaths.set(n.id, extractWritePaths(pm.write_scope || ''));

    if (brief.overBudget) {
      findings.push({
        sev: 'warn',
        id: n.id,
        title: `Context budget overrun on “${n.title}”`,
        detail: `Compiled brief (~${brief.tokens} tok) exceeds declared budget ${pm.token_budget || '24k'} (${brief.budgetTokens} tok).`,
      });
    }
    if ((n.kind === 'Check' || n.kind === 'Handoff') && pm.context_mode === 'full_branch') {
      findings.push({
        sev: 'warn',
        id: n.id,
        title: `Isolation leak on “${n.title}”`,
        detail: `${n.kind} step uses full_branch; switch to isolated clean-room to prevent confirmation bias.`,
      });
    }
    const d = depths.get(n.id) || 0;
    if (d >= 3 && !(n.checkpoints || []).length && n.status !== 'Checked') {
      findings.push({
        sev: 'info',
        id: n.id,
        title: `Deep branch without checkpoint · “${n.title}” (depth ${d})`,
        detail: 'Save a branch checkpoint so downstream roles can resume without carrying raw thread history.',
      });
    }
    if (n.oldInputs?.length) {
      findings.push({
        sev: 'bad',
        id: n.id,
        title: `Stale superseded inputs on “${n.title}”`,
        detail: `${n.oldInputs.length} upstream input(s) were revised — revise this step onto current versions.`,
      });
    } else if (n.blocked?.length) {
      findings.push({
        sev: 'bad',
        id: n.id,
        title: `Blocked upstream context on “${n.title}”`,
        detail: `${n.blocked.length} upstream step(s) are in Review/Issue/Hold — pause before handing off.`,
      });
    }
  }

  // All-pairs parallel write-scope overlap check across non-ancestral active steps
  for (let i = 0; i < nodes.length; i++) {
    const na = nodes[i];
    const paList = writePaths.get(na.id) || [];
    if (!paList.length) continue;
    for (let j = i + 1; j < nodes.length; j++) {
      const nb = nodes[j];
      const pbList = writePaths.get(nb.id) || [];
      if (!pbList.length) continue;
      if (upSets.get(na.id)?.has(nb.id) || upSets.get(nb.id)?.has(na.id)) continue;
      let overlap = '';
      for (const pa of paList) {
        if (pbList.some((pb) => pathsOverlap(pa, pb))) {
          overlap = pa;
          break;
        }
      }
      if (overlap) {
        findings.push({
          sev: 'bad',
          id: na.id,
          title: `Parallel write-scope collision on “${overlap}”`,
          detail: `Concurrent steps “${na.title}” and “${nb.title}” overlap in authorized write scope.`,
        });
      }
    }
  }
  return { findings, totalTokens, activeCount: nodes.length };
}

function lifecycleView() {
  if (activeProject) {
    renderLifecycleWorkspace();
    return;
  }
  const projects = state?.lifecycle_projects || [];
  const approvedS1 = (state?.questions || []).filter((r) => r.choice === 'start');
  const topBtns = projects.length
    ? btn('ProMorph Studio', 'lcOpenProMorph', 'layers', 'primary') +
      btn('New project', 'lcOpenNew', 'plus', 'soft') +
      btn('Fictional walkthrough', 'lcLoadExample', 'play', 'plain')
    : '';
  view(
    'lifecycle',
    'Lifecycle',
    head('Stage 2 · Tree of Life Cycle', 'Research Lifecycle Trees & ProMorph', topBtns) +
      `<p class="page-sub">Hash-chained Stage 2 DAG growing from roots to canopy — with ProMorph context engineering, 4-stage step reproducibility, holds &amp; Stage 3 briefs.</p>` +
      (projects.length
        ? `<div class="grid">${projects
            .map(
              (p) => `<section class="panel card">
                <div class="between">
                  <span class="lc-badge ${p.issues ? 'warn' : p.checked ? 'ok' : ''}">${p.fictional ? 'Fictional' : p.issues ? `${p.issues} review/hold` : `${p.checked}/${p.steps} checked`}</span>
                  <small class="mono">${p.events} events</small>
                </div>
                <h2>${esc(p.title)}</h2>
                <p>${esc((p.statement || '').slice(0, 130))}</p>
                <div class="row">
                  ${btn('Open tree', 'lcOpen', 'tree', 'primary small', p.id)}
                  <small class="mono">${esc((p.head || '').slice(0, 10))}</small>
                </div>
              </section>`,
            )
            .join('')}</div>`
        : `<section class="empty">
            <h2>No Stage 2 trees yet</h2>
            <p>Morph any complex problem into a role-owned context-engineered tree, import a Stage 1 study, or explore the willow-tree walkthrough.</p>
            <div class="row center">
              ${btn('ProMorph Studio', 'lcOpenProMorph', 'layers', 'primary')}
              ${btn('New project', 'lcOpenNew', 'plus', 'soft')}
              ${approvedS1.length ? btn('From Stage 1 study', 'lcOpenNew', 'studies', 'soft', 'stage1') : ''}
              ${btn('Try fictional walkthrough', 'lcLoadExample', 'play')}
            </div>
          </section>`),
  );
}

// Render the REAL bottom-up Tree of Life Cycle SVG sitting directly ON the luminous willow canopy
function renderLifecycleDag(proj, selId, matchSet) {
  const allNodes = proj.nodes || [];
  const referencedByLive = new Set(
    allNodes.filter((x) => x.current === x.id).flatMap((x) => x.parents || []),
  );
  const nodes = allNodes.filter(
    (n) => lcAllVersions || n.current === n.id || n.id === selId || referencedByLive.has(n.id),
  );
  const map = lcNodeMap();
  const depth = lcNodeDepths(allNodes);
  const byLayer = new Map();
  nodes.forEach((n, orderIdx) => {
    const d = depth.get(n.id) || 0;
    if (!byLayer.has(d)) byLayer.set(d, []);
    byLayer.get(d).push({ n, orderIdx });
  });
  const NW = 248,
    NH = 64,
    GX = 34,
    GY = 62;
  const layers = [...byLayer.keys()].sort((a, b) => a - b);
  const maxCols = Math.max(1, ...layers.map((d) => byLayer.get(d).length));
  const totalW = Math.max(820, maxCols * (NW + GX) + 120);
  const totalH = Math.max(540, layers.length * (NH + GY) + 110);

  // TRUE BOTTOM-UP TREE LAYOUT with barycentric parent-X ordering to minimize wire crossings
  const pos = new Map();
  const bottomY = totalH - 94;
  const topY = 58;
  const layerSpan = layers.length > 1 ? (bottomY - topY) / (layers.length - 1) : 0;
  for (let li = 0; li < layers.length; li++) {
    const d = layers[li];
    const items = byLayer.get(d);
    if (li > 0 && items.length > 1) {
      items.sort((a, b) => {
        const pxA = a.n.parents.map((p) => pos.get(p)?.cx).filter((x) => x != null);
        const pxB = b.n.parents.map((p) => pos.get(p)?.cx).filter((x) => x != null);
        const meanA = pxA.length ? pxA.reduce((s, x) => s + x, 0) / pxA.length : totalW / 2;
        const meanB = pxB.length ? pxB.reduce((s, x) => s + x, 0) / pxB.length : totalW / 2;
        return Math.abs(meanA - meanB) > 0.5 ? meanA - meanB : a.orderIdx - b.orderIdx;
      });
    }
    const arr = items.map((it) => it.n);
    const spread = arr.length === 1 ? 0 : Math.min((totalW - NW - 72) / (arr.length - 1), Math.max(NW + GX, totalW * 0.34));
    const y = Math.round(bottomY - li * layerSpan);
    arr.forEach((n, idx) => {
      const cx = totalW / 2 + (idx - (arr.length - 1) / 2) * spread;
      pos.set(n.id, { x: Math.round(cx - NW / 2), y: Math.round(y - NH / 2), cx: Math.round(cx), cy: y });
    });
  }

  const upSet = selId ? lcUpstream(map, selId) : new Set();
  const downSet = selId ? lcDownstream(map, selId) : new Set();
  const hiSet = lcHighlight === 'trail' && selId ? upSet : lcHighlight === 'impact' && selId ? downSet : null;

  // Sweeping root-to-canopy luminous wires with dark contrast halos & attachment pearls (matching original Tree of Life Cycle)
  const edgesSvg = [];
  for (const n of nodes) {
    const tp = pos.get(n.id);
    if (!tp) continue;
    n.parents.forEach((pid, pIdx) => {
      const fp = pos.get(pid);
      if (!fp) return;
      const pNode = map.get(pid);
      const x1 = fp.cx,
        y1 = fp.y + 4, // exits top of parent card (growing upward!)
        spreadOffset = (pIdx - (n.parents.length - 1) / 2) * Math.min(44, (NW * 0.56) / Math.max(1, n.parents.length)),
        x2 = Math.round(tp.cx + spreadOffset),
        y2 = tp.y + NH; // enters bottom of child card
      const dy = (y1 - y2) * 0.52;
      let dPath;
      if ((depth.get(n.id) || 0) - (depth.get(pid) || 0) > 1) {
        // Long skip-layer branch sweeps gracefully around the outer willow canopy
        const dir = fp.cx >= totalW / 2 ? 1 : -1;
        const sideX = dir > 0 ? totalW - 32 : 32;
        dPath = `M${x1} ${fp.cy} C${sideX} ${fp.cy} ${sideX} ${y2 + 46} ${x2} ${y2}`;
      } else {
        dPath = `M${x1} ${y1} C${x1} ${Math.round(y1 - dy)} ${x2} ${Math.round(y2 + dy)} ${x2} ${y2}`;
      }
      const isStale = pNode && pNode.current !== pid;
      const isForward = pid === selId || (downSet.has(pid) && downSet.has(n.id));
      const isBefore = n.id === selId || (upSet.has(pid) && upSet.has(n.id));
      let cls = isStale ? 'stale' : isForward ? 'forward' : isBefore ? 'before' : 'other';
      if (hiSet) {
        const bothHi = hiSet.has(pid) && hiSet.has(n.id);
        cls = bothHi ? (lcHighlight === 'impact' ? 'forward' : 'before') : 'dim';
      }
      edgesSvg.push(
        `<path class="lc-edge-halo ${cls === 'dim' ? 'dim' : ''}" d="${dPath}"/>` +
          `<path class="lc-edge ${cls}" d="${dPath}"/>` +
          `<circle class="lc-dot ${cls}" cx="${x2}" cy="${y2}" r="3.6"/>`,
      );
    });
  }

  // Refined glowing rounded tree cards with circular kind icon medallions (ZERO ALL-CAPS clutter!)
  const nodesSvg = nodes
    .map((n) => {
      const p = pos.get(n.id);
      const stCls =
        n.status === 'Checked'
          ? 'st-checked'
          : n.status === 'Issue'
            ? 'st-issue'
            : ['Review', 'New decision', 'Pending', 'Stop requested'].includes(n.status)
              ? 'st-review'
              : n.status === 'Replaced'
                ? 'st-replaced'
                : '';
      const dimByHi = hiSet && !hiSet.has(n.id);
      const dimBySearch = matchSet && !matchSet.has(n.id);
      const dimCls = dimByHi || dimBySearch ? 'dim' : '';
      const selCls = n.id === selId ? 'sel' : '';
      const pm = n.promorph_view || {};
      const titleRaw = lcProMorph ? pm.role || n.title : n.title;
      const shortTitle = titleRaw.length > 29 ? titleRaw.slice(0, 28) + '…' : titleRaw;
      const subText = lcProMorph
        ? `${n.title.slice(0, 22)}${n.title.length > 22 ? '…' : ''} · ${pm.context_mode || 'minimal'}`
        : `${lcStatusGlyph(n.status)} ${n.status}${n.repro ? ' · ' + n.repro.label : ''}`;
      const shortSub = subText.length > 32 ? subText.slice(0, 31) + '…' : subText;
      const iconPath = (typeof icons !== 'undefined' && icons[LC_KIND_ICON[n.kind] || 'list']) || '';
      const statusTone =
        n.status === 'Checked'
          ? 'mint'
          : n.status === 'Issue'
            ? 'bad'
            : ['Review', 'New decision', 'Pending', 'Stop requested'].includes(n.status)
              ? 'warn'
              : n.status === 'Active'
                ? 'active'
                : '';
      return `<g class="lc-node ${stCls} ${dimCls} ${selCls}" data-act="lcSelect" data-id="${esc(n.id)}" tabindex="0" role="button" aria-label="${esc(n.title + ' ' + n.status)}">
        <rect class="lc-card-bg" x="${p.x}" y="${p.y}" width="${NW}" height="${NH}" rx="15"/>
        <circle class="lc-medallion" cx="${p.x + 27}" cy="${p.y + NH / 2}" r="15"/>
        <g transform="translate(${p.x + 19}, ${p.y + NH / 2 - 8}) scale(0.67)">
          <path class="lc-glyph-path" d="${iconPath}"/>
        </g>
        <text class="lc-title" x="${p.x + 51}" y="${p.y + 28}">${esc(shortTitle)}</text>
        <text class="lc-meta ${statusTone}" x="${p.x + 51}" y="${p.y + 46}">${esc(shortSub)}</text>
      </g>`;
    })
    .join('');

  const scaledW = Math.round(totalW * lcZoom);
  const scaledH = Math.round(totalH * lcZoom);
  return `<div class="lc-scene" style="width:${Math.max(100, Math.round(lcZoom * 100))}%;min-width:${scaledW}px;min-height:${scaledH}px">
    ${LC_WILLOW_CANOPY}
    <svg class="lc-svg" width="${scaledW}" height="${scaledH}" viewBox="0 0 ${totalW} ${totalH}" role="img" aria-label="Stage 2 research tree growing from roots to canopy">
      ${edgesSvg.join('')}
      ${nodesSvg}
    </svg>
  </div>`;
}

// Dedicated ProMorph Context Engineering Strategy Board (Context Map mode)
function renderContextMap(proj, selId, matchSet) {
  const hygiene = analyzeContextHygiene(proj);
  const depths = lcNodeDepths(proj.nodes || []);
  const liveNodes = (proj.nodes || []).filter((n) => n.current === n.id && (!matchSet || matchSet.has(n.id)));
  const grouped = new Map();
  for (const n of liveNodes) {
    const d = depths.get(n.id) || 0;
    if (!grouped.has(d)) grouped.set(d, []);
    grouped.get(d).push(n);
  }
  const layerKeys = [...grouped.keys()].sort((a, b) => a - b);

  const hygieneHtml = hygiene.findings.length
    ? hygiene.findings
        .map(
          (f) => `<div class="ctx-flag ${f.sev}">
            <div><strong>${esc(f.title)}</strong><span>${esc(f.detail)}</span></div>
            ${btn('Inspect', 'lcSelectFromList', 'arrow', 'plain small', f.id)}
          </div>`,
        )
        .join('')
    : `<div class="ctx-flag ok"><div><strong>Context hygiene clean</strong><span>Zero write-scope collisions, clean-room isolation intact across checks, ~${hygiene.totalTokens.toLocaleString()} est. brief tokens across ${hygiene.activeCount} active roles.</span></div></div>`;

  return `<div class="lc-ctx-board">
    <div class="ctx-summary">
      <div class="ctx-kpis">
        <div class="ctx-kpi"><small>Active roles</small><strong>${hygiene.activeCount}</strong></div>
        <div class="ctx-kpi"><small>Est. total brief footprint</small><strong>~${hygiene.totalTokens.toLocaleString()} tok</strong></div>
        <div class="ctx-kpi"><small>Hygiene alerts</small><strong class="${hygiene.findings.some((x) => x.sev === 'bad') ? 'danger' : ''}">${hygiene.findings.length}</strong></div>
      </div>
      <div class="ctx-flags">${hygieneHtml}</div>
    </div>
    <div class="ctx-layers">
      ${layerKeys
        .map((d) => {
          const arr = grouped.get(d);
          const stageLbl = d === 0 ? 'Root · Project Anchor' : `Tier ${d} · ${arr.map((x) => x.kind).filter((v, i, a) => a.indexOf(v) === i).join(' / ')}`;
          return `<section class="ctx-tier">
            <h3 class="ctx-tier-head">${esc(stageLbl)}</h3>
            <div class="ctx-cards">
              ${arr
                .map((n) => {
                  const pm = n.promorph_view || {};
                  const brief = buildRoleContextBrief(proj, n.id);
                  const modeInfo = LC_CTX_MAP[pm.context_mode] || { label: pm.context_mode || 'minimal_anchor' };
                  return `<article class="ctx-card ${n.id === selId ? 'sel' : ''}">
                    <div class="between">
                      <span class="ctx-role-tag">${ico(LC_KIND_ICON[n.kind] || 'list', 14)}<strong>${esc(pm.role || n.kind)}</strong></span>
                      <span class="lc-badge ${lcStatusCls(n.status)}">${lcStatusGlyph(n.status)} ${esc(n.status)}</span>
                    </div>
                    <h4>${esc(n.title)}</h4>
                    <div class="ctx-pills">
                      <span class="ctx-pill mode-${esc(pm.context_mode || 'minimal_anchor')}">${esc(modeInfo.label)}</span>
                      <span class="ctx-pill mono">budget ${esc(pm.token_budget || '24k')} · ~${brief.tokens} tok</span>
                    </div>
                    <dl class="ctx-spec">
                      <div><dt>Read-only</dt><dd>${esc(pm.read_only || '—')}</dd></div>
                      <div><dt>Write scope</dt><dd class="mono">${esc(pm.write_scope || '—')}</dd></div>
                      <div><dt>Stop rule</dt><dd>${esc(pm.stop_rule || '—')}</dd></div>
                      <div><dt>Verify gate</dt><dd>${esc(pm.verify_gate || '—')}</dd></div>
                    </dl>
                    <div class="row ctx-actions">
                      ${btn('Context Brief', 'lcOpenContextBrief', 'file', 'primary small', n.id)}
                      ${btn('Copy prompt', 'lcCopyContextBrief', 'share', 'soft small', n.id)}
                      ${btn('Decompose', 'lcOpenProMorph', 'layers', 'plain small', n.id)}
                      ${btn('On tree', 'lcJumpTree', 'tree', 'plain small', n.id)}
                    </div>
                  </article>`;
                })
                .join('')}
            </div>
          </section>`;
        })
        .join('')}
    </div>
  </div>`;
}

// Structured Outline table (matching original Tree of Life Cycle Outline view + Context Strategy columns)
function renderLifecycleOutline(proj, selId, matchSet) {
  const rows = (proj.nodes || []).filter((n) => (lcAllVersions || n.current === n.id) && (!matchSet || matchSet.has(n.id)));
  const map = lcNodeMap();
  return `<div class="lc-outline-wrap">
    <div class="tablewrap">
      <table>
        <thead>
          <tr>
            <th>Step</th>
            <th>Kind</th>
            <th>ProMorph Role</th>
            <th>Context Policy</th>
            <th>Write Scope</th>
            <th>Status</th>
            <th>Inputs</th>
          </tr>
        </thead>
        <tbody>
          ${rows
            .map((n) => {
              const pm = n.promorph_view || {};
              const parentsTxt = n.parents.map((p) => map.get(p)?.title || p).join(', ') || 'Root';
              return `<tr class="${n.id === selId ? 'lc-row-sel' : ''}" data-act="lcSelect" data-id="${esc(n.id)}" tabindex="0" role="button" aria-label="${esc(n.title + ' ' + n.status)}" style="cursor:pointer">
                <td><strong>${esc(n.title)}</strong> <span class="mono smalltxt">v${n.version}</span></td>
                <td>${esc(n.kind)}</td>
                <td>${esc(pm.role || '—')}</td>
                <td class="mono">${esc(pm.context_mode || 'minimal_anchor')} (${esc(pm.token_budget || '24k')})</td>
                <td class="mono">${esc(pm.write_scope || '—')}</td>
                <td><span class="lc-badge ${lcStatusCls(n.status)}">${lcStatusGlyph(n.status)} ${esc(n.status)}</span></td>
                <td class="smalltxt">${esc(parentsTxt)}</td>
              </tr>`;
            })
            .join('')}
        </tbody>
      </table>
    </div>
  </div>`;
}

function renderLifecycleWorkspace() {
  const proj = activeProject;
  const map = lcNodeMap();
  if (!lcSelectedId || !map.has(lcSelectedId)) {
    lcSelectedId = proj.nodes.at(-1)?.id || proj.anchor.root;
  }
  const n = map.get(lcSelectedId);
  const pm = n.promorph_view || {};
  const editable = !proj.historical && n && n.current === n.id;
  const upIds = [...lcUpstream(map, n.id)].filter((k) => k !== n.id);
  const downIds = [...lcDownstream(map, n.id)].filter((k) => k !== n.id);
  const directInputs = (n.parents || []).map((id) => map.get(id)).filter(Boolean);
  const directChildren = (proj.nodes || []).filter((x) => x.current === x.id && x.parents.includes(n.id));
  const matchSet = lcSearchMatches(proj.nodes || [], lcFilter);
  const briefInfo = buildRoleContextBrief(proj, n.id);
  const projects = state?.lifecycle_projects || [];
  const projOpts = projects.map((p) => [p.id, (p.fictional ? 'Example · ' : '') + p.title]);
  if (!projOpts.some(([id]) => id === proj.project)) {
    projOpts.unshift([proj.project, (proj.fictional ? 'Example · ' : '') + (proj.nodes[0]?.title || proj.project)]);
  }
  const liveNodes = (proj.nodes || []).filter((x) => x.current === x.id);
  const nextStep =
    liveNodes.find((x) => ['Issue', 'Review', 'New decision', 'Pending'].includes(x.status) && !x.blocked?.length) ||
    liveNodes.find((x) => x.status === 'Active') ||
    liveNodes.at(-1);
  const lastChecked = liveNodes.filter((x) => x.status === 'Checked').at(-1);

  const warnHtml = [
    proj.historical ? `<p class="warn lc-banner">Earlier history view (event ${proj.position}/${proj.total}) — read-only. ${btn('Return to now', 'lcNow', 'clock', 'plain small')}</p>` : '',
    proj.stage1_drift ? `<p class="warn lc-banner">Linked Stage 1 decision changed; reconcile affected steps before resuming.</p>` : '',
  ].join('');

  const checksHtml = (n.checks || []).length
    ? `<details open><summary>Research checks (${n.checks.length})</summary>${n.checks
        .slice()
        .reverse()
        .map(
          (c) =>
            `<div class="row-item" style="cursor:default"><div class="row-top"><strong>${esc(c.outcome.toUpperCase())}</strong><span class="mono">${esc(c.reviewer)}</span></div><div class="row-sub"><span>${esc(c.finding || c.problem || c.change)}</span></div></div>`,
        )
        .join('')}</details>`
    : '';

  const dispatchHtml = n.dispatch
    ? `<div class="miniStat">
        <strong>Handoff · ${esc(n.dispatch.recipient)}</strong>
        <p class="smalltxt">Targets: ${esc(n.dispatch.targets || 'Text only')}</p>
        <div class="row" style="margin-top:8px">
          ${btn('Copy prompt', 'lcCopyPrompt', 'file', 'soft small', n.id)}
          ${editable ? btn('Log return', 'lcOpenReturn', 'plus', 'small', n.id) : ''}
          ${editable && !n.hold && !n.released ? btn('Stop', 'lcHoldModal', '', 'plain small', n.id) : ''}
          ${editable && !n.released ? btn('Release', 'lcReleaseModal', 'tick', 'primary small', n.id) : ''}
        </div>
      </div>`
    : '';

  const stageBody =
    lcMode === 'context'
      ? renderContextMap(proj, n.id, matchSet)
      : lcMode === 'outline'
        ? renderLifecycleOutline(proj, n.id, matchSet)
        : renderLifecycleDag(proj, n.id, matchSet);

  view(
    'lifecycle',
    `${proj.nodes[0]?.title || 'Lifecycle'} · Stage 2`,
    `<div class="stage-canvas-wrap lc-wrap ${lcDaylight ? 'lc-daylight' : ''}">
      <div class="lc-shell">
        <div class="lc-anchor-strip">
          <div class="lc-tool-left">
            ${btn('', 'lcCloseProject', 'back', 'icon', '', 'aria-label="All projects" title="All projects"')}
            <select id="lcProjSwitch" class="lc-proj-select" aria-label="Switch Stage 2 project">${options(projOpts, proj.project)}</select>
            ${proj.fictional ? btn('Try copy', 'lcCloneExample', 'edit', 'soft small') : ''}
            ${btn('New', 'lcOpenNew', 'plus', 'plain small')}
          </div>
          <div class="lc-anchor-text">
            <span class="lc-anchor-pill">Anchor</span>
            <span class="one-line" title="${esc(proj.anchor?.statement || '')}">${esc(proj.anchor?.statement || proj.nodes[0]?.title || '')}</span>
          </div>
          <div class="lc-anchor-acts">
            ${btn('Pin', 'lcOpenAnchor', 'edit', 'plain small')}
            ${btn('Hygiene', 'lcOpenHygiene', 'shield', 'plain small')}
          </div>
        </div>
        <div class="lc-toolbar">
          <div class="lc-seg" role="group" aria-label="Lifecycle view mode">
            ${btn('Tree', 'lcSetMode', 'tree', '', 'tree', `aria-pressed="${lcMode === 'tree'}"`)}
            ${btn('Context Map', 'lcSetMode', 'layers', '', 'context', `aria-pressed="${lcMode === 'context'}"`)}
            ${btn('Outline', 'lcSetMode', 'list', '', 'outline', `aria-pressed="${lcMode === 'outline'}"`)}
          </div>
          <label class="lc-search-box">
            ${ico('search', 14)}
            <input type="search" id="lcSearch" placeholder="Find step, role, or target…" value="${esc(lcFilter)}" aria-label="Find step, role, or target">
            ${matchSet ? `<span class="mono lc-match-cnt">${matchSet.size}</span>` : ''}
          </label>
          <div class="lc-tool-right">
            ${
              lcMode === 'tree'
                ? ((proj.nodes || []).some((x) => x.current !== x.id)
                    ? btn(lcAllVersions ? 'All versions' : 'Current only', 'lcToggleVersions', 'layers', 'plain small')
                    : '') +
                  ib(lcDaylight ? 'Night willow view' : 'High-contrast daylight view', 'lcToggleDaylight', lcDaylight ? 'moon' : 'sun') +
                  ib('Zoom out', 'lcZoom', 'minus', 'out') +
                  ib('Reset zoom', 'lcZoom', 'focus', 'reset') +
                  ib('Zoom in', 'lcZoom', 'plus', 'in')
                : lcMode === 'outline'
                  ? btn(lcAllVersions ? 'All versions' : 'Current only', 'lcToggleVersions', 'layers', 'small')
                  : btn('ProMorph Studio', 'lcOpenProMorph', 'layers', 'soft small')
            }
          </div>
        </div>
        ${warnHtml}
        <div class="lc-viewport lc-mode-${lcMode}" id="lcViewport" tabindex="0">
          ${stageBody}
        </div>
        <div class="stage-dock-wrap lc-dock-bar">
          <div class="dock" role="toolbar" aria-label="Lifecycle actions">
            ${btn('Add step', 'lcOpenAddStep', 'plus', 'primary', '', editable ? '' : 'disabled')}
            ${btn('Revise', 'lcOpenRevise', 'edit', '', n.id, editable ? '' : 'disabled')}
            ${btn('Review', 'lcOpenCheck', 'tick', '', n.id, editable && !n.dispatch ? '' : 'disabled')}
            ${btn('Repro', 'lcOpenRepro', 'lock', '', n.id, !n.dispatch ? '' : 'disabled')}
            ${btn('Handoff', 'lcOpenHandoff', 'share', '', n.id, editable && !n.dispatch ? '' : 'disabled')}
            <span class="dock-divider" aria-hidden="true"></span>
            ${btn('ProMorph', 'lcToggleProMorph', 'layers', '', '', `aria-pressed="${lcProMorph}"`)}
            ${btn('Trail', 'lcToggleHi', '', '', 'trail', `aria-pressed="${lcHighlight === 'trail'}"`)}
            ${btn('Impact', 'lcToggleHi', '', '', 'impact', `aria-pressed="${lcHighlight === 'impact'}"`)}
            ${btn('Export', 'lcOpenExport', 'download')}
            <span class="lc-slider" title="Scrub immutable event history">
              <span>${proj.position}/${proj.total}</span>
              <input type="range" id="lcTimeSlider" min="1" max="${proj.total}" value="${proj.position}" aria-label="History event slider">
            </span>
          </div>
          <div class="lc-foot-meta">
            <span class="truth">${proj.fictional ? 'Fictional walkthrough · ' : ''}SHA-256 hash chain intact (${proj.total} events) · 100% local</span>
            <div class="lc-shortcuts">
              ${nextStep ? btn('Next · ' + nextStep.title.slice(0, 22), 'lcSelect', 'arrow', 'plain small', nextStep.id) : ''}
              ${lastChecked ? btn('Checked · ' + lastChecked.title.slice(0, 20), 'lcSelect', 'tick', 'plain small', lastChecked.id) : ''}
            </div>
          </div>
        </div>
      </div>
      <button type="button" class="top-pill drawer-reopen" data-act="toggleDrawer">${ico('panel', 15)}<span>Step</span></button>
      <aside class="inspector" aria-label="Selected step">
        <div class="inspector-head">
          <div class="inspector-title">
            <span class="smalltxt mono">${esc(n.kind.toUpperCase())} · v${n.version} · ${esc(n.hash.slice(0, 8))}</span>
            <div class="row" style="gap:6px">
              <span class="lc-badge ${lcStatusCls(n.status)}">${lcStatusGlyph(n.status)} ${esc(n.status)}</span>
              ${ib('Hide panel', 'toggleDrawer', 'panel')}
            </div>
          </div>
          <h2 class="lc-insp-h2" title="${esc(n.title)}">${esc(n.title)}</h2>
          ${n.owner || n.model ? `<p class="smalltxt" style="margin:2px 0 10px">${[n.owner, n.model, n.effort].filter(Boolean).map(esc).join(' · ')}</p>` : '<div style="height:8px"></div>'}
        </div>
        <div class="inspector-body">
          ${n.notes && n.notes !== pm.mandate ? `<p style="margin-top:0">${esc(n.notes)}</p>` : ''}
          ${n.scope ? `<p class="smalltxt"><strong>Deliverable / scope:</strong> ${esc(n.scope)}</p>` : ''}
          ${n.filename ? `<p class="smalltxt mono">Pinned file: ${esc(n.filename)} (${esc(n.sha256.slice(0, 14))}…)</p>` : ''}
          ${n.blocked?.length ? `<p class="warn">Blocked by ${n.blocked.length} upstream step(s): ${n.blocked.map((k) => esc(map.get(k)?.title || k)).join(', ')}</p>` : ''}
          ${n.openEvidence?.length ? `<p class="warn">Open reproducibility evidence on branch (${n.openEvidence.length}) — complete reconstruction before marking Checked.</p>` : ''}

          <section class="lc-ctx-card">
            <div class="between">
              <span class="ctx-role-tag">${ico('layers', 14)}<strong>${esc(pm.role || n.kind)}</strong></span>
              <span class="ctx-pill mode-${esc(pm.context_mode || 'minimal_anchor')}">${esc(LC_CTX_MAP[pm.context_mode]?.label || pm.context_mode || 'Anchored minimal')}</span>
            </div>
            <p class="smalltxt" style="margin:5px 0 6px">${esc(pm.mandate || '')}</p>
            <div class="lc-ctx-kv">
              <span><strong>Budget:</strong> <code class="mono">${esc(pm.token_budget || '24k')}</code> (~${briefInfo.tokens} tok brief)</span>
              <span><strong>Write:</strong> <code class="mono">${esc(pm.write_scope || 'Read-only')}</code></span>
              <span><strong>Read-only:</strong> ${esc(pm.read_only || 'Upstream immutable')}</span>
              <span><strong>Stop rule:</strong> ${esc(pm.stop_rule || '—')}</span>
              <span><strong>Gate:</strong> ${esc(pm.verify_gate || '—')}</span>
            </div>
            <div class="row" style="margin-top:9px;gap:6px">
              ${btn('Context Brief', 'lcOpenContextBrief', 'file', 'primary small', n.id)}
              ${btn('Copy prompt', 'lcCopyContextBrief', 'share', 'soft small', n.id)}
              ${editable ? btn('Decompose', 'lcOpenProMorph', 'layers', 'plain small', n.id) : ''}
            </div>
          </section>

          ${
            !n.dispatch
              ? `<div class="lc-strip">
                  <div><strong>Reproducibility</strong><br><small>${esc(n.repro?.label || 'No evidence plan yet')}</small></div>
                  ${btn('Reproducibility', 'lcOpenRepro', 'lock', 'soft small', n.id)}
                </div>`
              : ''
          }
          ${dispatchHtml}

          <div class="row" style="margin:8px 0;gap:6px">
            ${btn('Evidence trail (' + upIds.length + ')', 'lcToggleHi', 'layers', lcHighlight === 'trail' ? 'active small' : 'soft small', 'trail')}
            ${btn('Trace path (' + downIds.length + ')', 'lcToggleHi', 'tree', lcHighlight === 'impact' ? 'active small' : 'soft small', 'impact')}
          </div>

          ${
            directInputs.length
              ? `<div class="lc-rel-group"><h4>Inputs · ${directInputs.length}</h4>${directInputs
                  .map((inp) => btn(`${inp.title} · v${inp.version}`, 'lcSelect', LC_KIND_ICON[inp.kind] || 'list', 'lc-jump-link', inp.id))
                  .join('')}</div>`
              : ''
          }
          ${
            directChildren.length
              ? `<div class="lc-rel-group"><h4>Used by · ${directChildren.length}</h4>${directChildren
                  .map((ch) => btn(`${ch.title} · v${ch.version}`, 'lcSelect', LC_KIND_ICON[ch.kind] || 'list', 'lc-jump-link', ch.id))
                  .join('')}</div>`
              : ''
          }

          <div class="row" style="margin-top:10px;gap:6px">
            ${editable ? btn('Checkpoint', 'lcOpenCheckpoint', 'saved', 'plain small', n.id) : ''}
            ${btn('Stage 3 brief', 'lcExportNow', 'download', 'plain small', 'stage3')}
          </div>
          ${checksHtml}
          ${
            (n.checkpoints || []).length
              ? `<details><summary>Checkpoints (${n.checkpoints.length})</summary>${n.checkpoints
                  .slice()
                  .reverse()
                  .map((cp) => `<div class="miniStat"><strong>#${cp.seq} · ${esc(cp.reviewer)}</strong><p class="smalltxt">Done: ${esc(cp.done)}<br>Next: ${esc(cp.next)}</p></div>`)
                  .join('')}</details>`
              : ''
          }
        </div>
      </aside>
    </div>`,
    `spatial${drawerCollapsed ? ' drawer-collapsed' : ''}`,
  );

  const sl = $('#lcTimeSlider');
  if (sl) {
    sl.onchange = async (e) => {
      activeProject = await api('lc-get', { project: proj.project, position: +e.target.value });
      renderLifecycleWorkspace();
    };
  }
  const sw = $('#lcProjSwitch');
  if (sw) {
    sw.onchange = async (e) => {
      activeProject = await waiting('Loading tree…', () => api('lc-get', { project: e.target.value }));
      lcSelectedId = '';
      lcHighlight = 'none';
      lcFilter = '';
      renderLifecycleWorkspace();
    };
  }
  const srch = $('#lcSearch');
  if (srch) {
    srch.oninput = (e) => {
      const pos = e.target.selectionStart;
      lcFilter = e.target.value;
      renderLifecycleWorkspace();
      const el = $('#lcSearch');
      if (el) {
        el.focus({ preventScroll: true });
        if (pos != null) el.setSelectionRange(pos, pos);
      }
    };
  }
}

function openNewLifecycleModal(mode = '') {
  const approved = (state?.questions || []).filter((r) => r.choice === 'start');
  const s1Opts = [['', 'Start manual Stage 2 project'], ...approved.map((r) => [r.id, `Stage 1: ${r.project} (rev ${r.version})`])];
  show(
    'New Stage 2 Research Tree',
    `<form>
      ${approved.length ? `<label>Import approved Stage 1 study<select id="lcS1Sel">${options(s1Opts, mode === 'stage1' ? approved[0].id : '')}</select></label>` : ''}
      <div id="lcManualFields">
        <label>Project title<input id="lcTitle" maxlength="200" placeholder="e.g. Spectral gap verification"></label>
        <label>Core question<textarea id="lcNotes" rows="2" placeholder="Exact question driving this research tree…"></textarea></label>
        <label>Target estimand / quantity<input id="lcScope" maxlength="400" placeholder="Units, contrast, or theorem target"></label>
        <label>Owner<input id="lcOwner" maxlength="120" value="Researcher"></label>
      </div>
      ${formEnd('Create tree', 'lcCreateNow')}
    </form>`,
  );
  const sel = $('#lcS1Sel');
  if (sel) {
    const syncVis = () => ($('#lcManualFields').hidden = !!sel.value);
    sel.onchange = syncVis;
    syncVis();
  }
}

function openStepModal(replacesId = '', replyToId = '') {
  const proj = activeProject;
  const map = lcNodeMap();
  const prior = replacesId ? map.get(replacesId) : null;
  const curNodes = proj.nodes.filter((x) => x.current === x.id && (!prior || x.family !== prior.family));
  const defaultParents = prior ? prior.parents : replyToId ? [replyToId] : [lcSelectedId];
  const pmPrior = prior?.promorph || {};
  const pmHint = prior?.promorph_view || {};
  show(
    prior ? `Revise · ${prior.title}` : replyToId ? 'Log Handoff Return' : 'Add Step or Merge',
    `<form>
      ${!prior ? `<label>Step kind<select id="lcKind">${options(LC_KINDS.map((k) => [k, k]), replyToId ? 'Result' : 'Run')}</select></label>` : ''}
      <label>Title<input id="lcSTitle" maxlength="200" value="${esc(prior?.title || '')}" required autofocus></label>
      <label>Notes &amp; method<textarea id="lcSNotes" rows="2">${esc(prior?.notes || '')}</textarea></label>
      <div class="two">
        <label>Owner<input id="lcSOwner" maxlength="120" value="${esc(prior?.owner || '')}"></label>
        <label>Model / tool<input id="lcSModel" maxlength="120" value="${esc(prior?.model || '')}"></label>
      </div>
      <div class="two">
        <label>Scope / estimand<input id="lcSScope" maxlength="400" value="${esc(prior?.scope || '')}"></label>
        <label>Settings / seed<input id="lcSSettings" maxlength="400" value="${esc(prior?.settings || '')}"></label>
      </div>
      ${prior ? `<label>Why revise? *<input id="lcSReason" maxlength="400" required placeholder="What changed from v${prior.version}?"></label>` : ''}
      <label>Inputs (select one or multiple to merge)<div class="checks">${curNodes
        .map(
          (x) =>
            `<label class="togglechk" style="display:flex;margin:3px 0"><input type="checkbox" name="lcParent" value="${esc(x.id)}" ${defaultParents.includes(x.id) ? 'checked' : ''}><span>${esc(x.title)} (${esc(x.kind)} · ${esc(x.status)})</span></label>`,
        )
        .join('')}</div></label>
      <details>
        <summary>Optional file SHA-256 fingerprint or parallel exception</summary>
        <label>Hash a local file (stays on device)<input type="file" id="lcHashFile"></label>
        <p class="smalltxt mono" id="lcHashOut">${prior?.filename ? `${esc(prior.filename)} · ${esc(prior.sha256)}` : 'No file hashed.'}</p>
        <input type="hidden" id="lcFileName" value="${esc(prior?.filename || '')}">
        <input type="hidden" id="lcFileSha" value="${esc(prior?.sha256 || '')}">
        <label>Parallel-branch exception (if similar step exists)<input id="lcSExc" maxlength="400" value="${esc(prior?.exception || '')}"></label>
      </details>
      <details open>
        <summary>ProMorph role &amp; context engineering contract</summary>
        <div class="two">
          <label>Role title<input id="lcPmRole" maxlength="120" value="${esc(pmPrior.role || '')}" placeholder="${esc(pmHint.role || 'e.g. Boundary Analyst')}"></label>
          <label>Deliverable<input id="lcPmDeliv" maxlength="400" value="${esc(pmPrior.deliverable || '')}" placeholder="${esc(pmHint.deliverable || 'Concrete definition of done')}"></label>
        </div>
        <label>First-person mandate<input id="lcPmMandate" maxlength="400" value="${esc(pmPrior.mandate || '')}" placeholder="${esc(pmHint.mandate || 'I own verifying X before Y proceeds.')}"></label>
        <div class="two">
          <label>Context window policy<select id="lcPmCtx">${options([['', 'Kind default'], ...LC_CTX_MODES.map(([k, l]) => [k, l])], pmPrior.context_mode || '')}</select></label>
          <label>Token budget<select id="lcPmBudget">${options([['', 'Kind default'], ...LC_BUDGETS.map((b) => [b, b])], pmPrior.token_budget || '')}</select></label>
        </div>
        <div class="two">
          <label>Read-only guardrails<input id="lcPmRO" maxlength="400" value="${esc(pmPrior.read_only || '')}" placeholder="${esc(pmHint.read_only || 'Files/invariants that stay untouched')}"></label>
          <label>Authorized write scope<input id="lcPmWS" maxlength="400" value="${esc(pmPrior.write_scope || '')}" placeholder="${esc(pmHint.write_scope || 'relative/output/path or Read-only')}"></label>
        </div>
        <div class="two">
          <label>Stop / compaction rule<input id="lcPmStop" maxlength="400" value="${esc(pmPrior.stop_rule || '')}" placeholder="${esc(pmHint.stop_rule || 'When to halt & checkpoint')}"></label>
          <label>Verification gate<input id="lcPmGate" maxlength="400" value="${esc(pmPrior.verify_gate || '')}" placeholder="${esc(pmHint.verify_gate || 'Decisive test proving done')}"></label>
        </div>
      </details>
      <input type="hidden" id="lcReplaces" value="${esc(replacesId)}">
      <input type="hidden" id="lcReplyTo" value="${esc(replyToId)}">
      ${formEnd(prior ? 'Save revision' : 'Add step', 'lcSaveStep')}
    </form>`,
    true,
  );
  $('#lcHashFile').onchange = async (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    const h = [...new Uint8Array(await crypto.subtle.digest('SHA-256', await f.arrayBuffer()))]
      .map((b) => b.toString(16).padStart(2, '0'))
      .join('');
    $('#lcFileName').value = f.name;
    $('#lcFileSha').value = h;
    $('#lcHashOut').textContent = `${f.name} · ${h}`;
  };
}

function openStepCheckModal(targetId) {
  const n = lcNodeMap().get(targetId);
  show(
    `Review · ${n.title}`,
    `<form>
      <label>Outcome<select id="lcCOut">${options(
        [
          ['verified', 'Verified (independent check passed -> Checked)'],
          ['issue', 'Flag issue (places branch & downstream under Review)'],
          ['applied', 'Note recorded (keep current status)'],
        ],
        'verified',
      )}</select></label>
      <label>Reviewer *<input id="lcCRev" maxlength="120" required value="Reviewer"></label>
      <div id="lcVerFields">
        <label>Independent test run *<textarea id="lcCTest" rows="2"></textarea></label>
        <label>Evidence inspected *<input id="lcCEvid" maxlength="400"></label>
        <label>Finding *<input id="lcCFind" maxlength="400"></label>
        <label>Limitations *<input id="lcCLim" maxlength="400"></label>
      </div>
      <div id="lcIssFields" hidden>
        <label>What failed? *<textarea id="lcCProb" rows="2"></textarea></label>
        <label>Affected downstream claims *<input id="lcCImp" maxlength="400"></label>
      </div>
      <label>Decision / change *<input id="lcCChg" maxlength="400" required value="Keep this version"></label>
      ${formEnd('Record review', 'lcSaveCheck', targetId)}
    </form>`,
  );
  $('#lcCOut').onchange = (e) => {
    const isIss = e.target.value === 'issue';
    $('#lcVerFields').hidden = isIss;
    $('#lcIssFields').hidden = !isIss;
  };
}

function openStepReproModal(targetId) {
  const proj = activeProject;
  const n = lcNodeMap().get(targetId);
  const r = n.repro;
  const can = !proj.historical && n.current === n.id && !n.dispatch;
  const phase = !r ? 0 : !r.copy ? 1 : !r.test ? 2 : !r.review ? 3 : 4;
  const held = Boolean(r?.failure);
  const nextSteps = [
    ['1. Plan expected evidence', 'Declare expected files and falsification criteria before retaining.', 'Plan evidence', 'lcReproPlan'],
    ['2. Retain declared files', 'Copy exact primary files into the isolated archive.', 'Retain files', 'lcReproCapture'],
    ['3. Test negative controls', 'Verify clean copy + missing-file + 1-byte flip rejection.', 'Run archive controls', 'lcReproTest'],
    ['4. Record reconstruction', 'Document clean rebuild, controls, and 6-scope epistemic limits.', 'Record reconstruction', 'lcReproReview'],
    ['Reconstruction recorded', 'Review limits and open downstream steps before any cleanup.', 'Before cleanup', 'lcReproCleanup'],
  ][phase];
  const [titleTxt, descTxt, actLbl, actName] = held
    ? ['Evidence hold · preserve this version', r.failure, 'Start new repair plan', 'lcReproPlan']
    : nextSteps;

  show(
    `Step Reproducibility · ${n.title}`,
    `<ol class="rp-steps">${['Plan', 'Retain', 'Controls', 'Reconstruct']
      .map((x, i) => `<li class="${held ? '' : i < phase ? 'done' : i === phase ? 'here' : ''}"><span>${!held && i < phase ? '✓' : i + 1}</span>${x}</li>`)
      .join('')}</ol>
    <section class="rp-next ${held ? 'rp-hold' : ''}">
      <h3>${esc(titleTxt)}</h3>
      <p>${esc(descTxt)}</p>
      <div class="row">
        ${can ? btn(actLbl, actName, 'arrow', 'primary small', targetId) : ''}
        ${r?.copy ? btn('Download PLAN.json', 'lcDownloadPlan', 'download', 'soft small', targetId) : ''}
        ${can && r && !held ? btn('Flag a gap', 'lcReproLoss', 'close', 'plain small', targetId) : ''}
      </div>
    </section>
    ${
      r?.review
        ? `<div class="tablewrap"><table>
            <thead><tr><th>Scope</th><th>Status</th></tr></thead>
            <tbody>${LC_SCOPES.map(([k, l]) => `<tr><th>${esc(l)}</th><td class="mono ${r.review.scopes[k] === 'supported' ? 'delta-pos' : 'subtle'}">${esc(r.review.scopes[k])}</td></tr>`).join('')}</tbody>
          </table></div>`
        : ''
    }
    ${
      r?.copy
        ? `<details><summary>Retained files (${r.copy.manifest.length}) · inventory ${esc(r.copy.inventory.slice(0, 12))}</summary>
            <ul>${r.copy.manifest.map((m) => `<li class="mono smalltxt">${esc(m.path)} (${m.bytes} B · ${esc(m.sha256.slice(0, 14))}…)</li>`).join('')}</ul>
          </details>`
        : ''
    }
    ${r?.test ? `<p class="smalltxt mono">Controls passed: ${esc(r.test.controls.join(' · '))}</p>` : ''}`,
    true,
  );
}

Object.assign(actions, {
  lcOpen: async (pid) => {
    activeProject = await waiting('Verifying hash chain & loading tree…', () => api('lc-get', { project: pid }));
    lcSelectedId = '';
    lcHighlight = 'none';
    lcFilter = '';
    lcZoom = 1;
    renderLifecycleWorkspace();
  },
  lcCloseProject: async () => {
    activeProject = null;
    lcSelectedId = '';
    lcFilter = '';
    await sync();
    lifecycleView();
  },
  lcLoadExample: async () => {
    activeProject = await waiting('Loading fictional walkthrough…', () => api('lc-example'));
    lcSelectedId = '';
    lcHighlight = 'none';
    lcFilter = '';
    lcZoom = 1;
    await sync();
    renderLifecycleWorkspace();
  },
  lcCloneExample: async () => {
    const src = activeProject;
    if (!src) return;
    activeProject = await waiting('Creating editable practice copy…', async () => {
      const live = (src.nodes || []).filter((x) => x.current === x.id && !x.dispatch);
      const root = live.find((x) => x.id === src.anchor?.root) || live[0];
      let nextProj = await api('lc-create', {
        title: (root?.title || 'Practice tree').replace(/\s*\(fictional\)\s*/i, '') + ' (copy)',
        notes: src.anchor?.statement || root?.notes || root?.title || 'Practice tree',
        scope: root?.scope || src.anchor?.estimate || '',
        owner: root?.owner || 'Researcher',
      });
      const idMap = new Map([[root?.id, nextProj.anchor.root]]);
      for (const x of live) {
        if (!x || x.id === root?.id) continue;
        const mappedParents = (x.parents || []).map((p) => idMap.get(p)).filter(Boolean);
        nextProj = await api('lc-record', {
          project: nextProj.project,
          kind: x.kind,
          title: x.title,
          notes: x.notes || '',
          owner: x.owner || '',
          model: x.model || '',
          scope: x.scope || '',
          settings: x.settings || '',
          location: x.location || '',
          state: x.state || 'Recorded',
          exception: x.exception || 'Cloned practice step',
          ...(x.promorph ? { promorph: x.promorph } : {}),
          parents: mappedParents.length ? mappedParents : [nextProj.anchor.root],
        });
        idMap.set(x.id, nextProj.nodes.at(-1)?.id);
      }
      return nextProj;
    });
    lcSelectedId = activeProject.nodes.at(-1)?.id || '';
    await sync();
    renderLifecycleWorkspace();
    say('Created editable practice copy with exact DAG topology.');
  },
  lcSetMode: (mode) => {
    lcMode = mode || 'tree';
    renderLifecycleWorkspace();
  },
  lcToggleDaylight: () => {
    lcDaylight = !lcDaylight;
    renderLifecycleWorkspace();
  },
  lcToggleVersions: () => {
    lcAllVersions = !lcAllVersions;
    renderLifecycleWorkspace();
  },
  lcZoom: (dir) => {
    if (dir === 'reset') lcZoom = 1;
    else if (dir === 'in') lcZoom = Math.min(1.8, +(lcZoom * 1.18).toFixed(2));
    else if (dir === 'out') lcZoom = Math.max(0.65, +(lcZoom / 1.18).toFixed(2));
    renderLifecycleWorkspace();
  },
  lcNow: async () => {
    if (!activeProject) return;
    activeProject = await api('lc-get', { project: activeProject.project });
    renderLifecycleWorkspace();
  },
  lcOpenNew: (mode) => openNewLifecycleModal(mode),
  lcStartFromStage1: async (qid) => {
    activeProject = await waiting('Creating Stage 2 tree from approved Stage 1 study…', () =>
      api('lc-create', { stage1_id: qid }),
    );
    lcSelectedId = '';
    await sync();
    current = 'lifecycle';
    history.replaceState(null, '', '#lifecycle');
    renderLifecycleWorkspace();
    say('Stage 2 tree initialized from approved Stage 1 study.');
  },
  lcCreateNow: async () => {
    const s1 = $('#lcS1Sel')?.value || '';
    const payload = s1
      ? { stage1_id: s1 }
      : { title: $('#lcTitle').value, notes: $('#lcNotes').value, scope: $('#lcScope').value, owner: $('#lcOwner').value };
    activeProject = await waiting('Creating hash-chained tree…', () => api('lc-create', payload));
    lcSelectedId = '';
    closeBox();
    await sync();
    renderLifecycleWorkspace();
  },
  lcSelect: (id) => {
    lcSelectedId = id;
    renderLifecycleWorkspace();
  },
  lcSelectFromList: (id) => {
    lcSelectedId = id;
    renderLifecycleWorkspace();
  },
  lcJumpTree: (id) => {
    lcSelectedId = id;
    lcMode = 'tree';
    renderLifecycleWorkspace();
  },
  lcToggleHi: (mode) => {
    lcHighlight = lcHighlight === mode ? 'none' : mode;
    renderLifecycleWorkspace();
  },
  lcToggleProMorph: () => {
    lcProMorph = !lcProMorph;
    renderLifecycleWorkspace();
  },
  lcOpenContextBrief: (id) => {
    const targetId = id || lcSelectedId;
    const n = lcNodeMap().get(targetId);
    if (!n) return;
    const pm = n.promorph_view || {};
    const brief = buildRoleContextBrief(activeProject, targetId);
    const pct = Math.max(1, Math.round((brief.tokens / brief.budgetTokens) * 100));
    show(
      `Context Brief · ${pm.role || n.kind}`,
      `<div class="between" style="margin-bottom:10px">
        <span class="ctx-pill mode-${esc(pm.context_mode || 'minimal_anchor')}">${esc(LC_CTX_MAP[pm.context_mode]?.label || pm.context_mode)}</span>
        <span class="smalltxt mono ${brief.overBudget ? 'delta-neg' : ''}">~${brief.tokens.toLocaleString()} tokens (${pct}% of ${esc(pm.token_budget || '24k')} budget${brief.overBudget ? ' · OVER BUDGET' : ''} · ${brief.includedIds.length} pruned upstream inputs)</span>
      </div>
      <p class="smalltxt">${esc(LC_CTX_MAP[pm.context_mode]?.desc || '')}</p>
      <pre style="max-height:52vh">${esc(brief.text)}</pre>
      <div class="row end pad">
        ${btn('Copy prompt', 'lcCopyContextBrief', 'share', 'primary small', targetId)}
        ${btn('Download .md', 'lcDownloadContextBrief', 'download', 'soft small', targetId)}
        ${btn('Close', 'close', '', 'plain small')}
      </div>`,
      true,
    );
  },
  lcCopyContextBrief: (id) => {
    const targetId = id || lcSelectedId;
    const brief = buildRoleContextBrief(activeProject, targetId);
    if (!brief.text) return;
    if (navigator.clipboard?.writeText) navigator.clipboard.writeText(brief.text).catch(() => {});
    say(`Copied role Context Brief (~${brief.tokens} tokens).`);
  },
  lcDownloadContextBrief: (id) => {
    const targetId = id || lcSelectedId;
    const n = lcNodeMap().get(targetId);
    const brief = buildRoleContextBrief(activeProject, targetId);
    if (!brief.text || !n) return;
    download(`${fname(n.title)}-context-brief.md`, brief.text, 'text/markdown');
    say('Role Context Brief downloaded.');
  },
  lcOpenHygiene: () => {
    const h = analyzeContextHygiene(activeProject);
    show(
      'Context Hygiene & Drift Audit',
      `<div class="kpi-grid">
        <div class="kpi"><small>Active roles</small><strong>${h.activeCount}</strong></div>
        <div class="kpi"><small>Est. brief tokens</small><strong>~${h.totalTokens.toLocaleString()}</strong></div>
        <div class="kpi"><small>Stage 1 drift</small><strong>${activeProject.stage1_drift ? 'Changed' : 'Aligned'}</strong></div>
        <div class="kpi"><small>Hygiene alerts</small><strong>${h.findings.length}</strong></div>
      </div>
      ${
        h.findings.length
          ? h.findings
              .map(
                (f) => `<div class="ctx-flag ${f.sev}" style="margin:8px 0">
                  <div><strong>${esc(f.title)}</strong><span>${esc(f.detail)}</span></div>
                  ${btn('Select', 'lcSelectClose', 'arrow', 'soft small', f.id)}
                </div>`,
              )
              .join('')
          : '<p class="reading">All context boundaries are clean: zero parallel write-scope collisions, clean-room isolation held on checks, and no blocked upstream dependencies.</p>'
      }
      <div class="row end pad">
        ${btn('Open Context Map', 'lcGoContextMap', 'layers', 'primary small')}
        ${btn('Close', 'close', '', 'plain small')}
      </div>`,
      true,
    );
  },
  lcSelectClose: (id) => {
    lcSelectedId = id;
    closeBox();
    renderLifecycleWorkspace();
  },
  lcGoContextMap: () => {
    lcMode = 'context';
    closeBox();
    renderLifecycleWorkspace();
  },
  lcOpenProMorph: (parentId = '') => {
    const isSub = Boolean(parentId && activeProject);
    const parentNode = isSub ? lcNodeMap().get(parentId) : null;
    show(
      isSub ? `ProMorph Studio · Decompose “${parentNode?.title}”` : 'ProMorph Studio · Problem → Context-Engineered Tree',
      `<form>
        <p>${
          isSub
            ? 'Morph this step into role-owned subtasks with explicit context window policies, read/write boundaries, and stop rules.'
            : 'Turn any complex research or engineering problem into a hash-chained hierarchy of specialized role owners with disciplined context boundaries.'
        }</p>
        <div class="row" style="gap:6px;margin-bottom:10px">
          <span class="smalltxt">Playbooks:</span>
          ${btn('Cross-vault study', 'lcFillProMorph', 'layers', 'soft small', 'study')}
          ${btn('Certified proof', 'lcFillProMorph', 'shield', 'plain small', 'proof')}
          ${btn('Codebase refactor', 'lcFillProMorph', 'edit', 'plain small', 'code')}
          ${btn('Drift & compaction', 'lcFillProMorph', 'clock', 'plain small', 'hygiene')}
        </div>
        ${
          !isSub
            ? `<div class="two">
                 <label>Complex problem / initiative *<input id="pmProblem" maxlength="200" required autofocus placeholder="e.g. Prove 7D spectral lower bound"></label>
                 <label>Target deliverable / goal<input id="pmGoal" maxlength="400" placeholder="What counts as finished?"></label>
               </div>`
            : ''
        }
        <div class="two">
          <label>Default context policy<select id="pmDefCtx">${options([['', 'Kind-recommended (isolated checks/runs)'], ...LC_CTX_MODES.map(([k, l]) => [k, l])], '')}</select></label>
          <label>Default token budget<select id="pmBudget">${options([['', 'Kind default (16k–32k)'], ...LC_BUDGETS.map((b) => [b, b + ' tokens'])], '')}</select></label>
        </div>
        <div class="two">
          <label>Shared read-only guardrail<input id="pmReadOnly" maxlength="400" placeholder="e.g. Keep raw upstream data immutable"></label>
          <label>Global stop / compaction rule<input id="pmStopRule" maxlength="400" placeholder="e.g. Stop on 1st failed control or 2nd debug cycle"></label>
        </div>
        <label>Default verification gate<input id="pmVerifyGate" maxlength="400" placeholder="e.g. Positive + negative control pass before downstream handoff"></label>
        <label>Subtasks — one per line (<code>Title | Role | Deliverable | Kind | ContextMode | WriteScope | VerifyGate</code>; only Title required) *
          <textarea id="pmLines" rows="6" class="mono" required placeholder="Audit raw inputs | Data Steward | Verified SHA-256 dataset | Source | witness_only | manifests/census.json&#10;Lock mathematical contract | Scope Architect | Written boundary lemma | Decision | minimal_anchor | specs/contract.md&#10;Run deterministic solver | Execution Engineer | Reproducible output JSON | Run | isolated | outputs/run.json&#10;Adversarial sign-off | Red-Team Reviewer | Independent verification pass | Check | isolated | Read-only audit"></textarea>
        </label>
        <label class="togglechk"><input type="checkbox" id="pmGate" checked><span>Wire final Check/Result owner to depend on all preceding sibling subtasks (clean-room merge gate)</span></label>
        <div class="row between pad">
          <span class="smalltxt mono">Modes: isolated · minimal_anchor · witness_only · full_branch</span>
          <div class="row">${btn('Cancel', 'close', '', 'plain')}${btn(isSub ? 'Spawn subtask roles' : 'Build ProMorph tree', 'lcRunProMorph', 'tick', 'primary', parentId || '', 'data-submit')}</div>
        </div>
      </form>`,
      true,
    );
  },
  lcFillProMorph: (presetKey = 'study') => {
    const pb = LC_PLAYBOOKS[presetKey] || LC_PLAYBOOKS.study;
    if ($('#pmProblem')) $('#pmProblem').value = pb.problem;
    if ($('#pmGoal')) $('#pmGoal').value = pb.goal;
    if ($('#pmBudget')) $('#pmBudget').value = pb.budget;
    if ($('#pmReadOnly')) $('#pmReadOnly').value = pb.readOnly;
    if ($('#pmStopRule')) $('#pmStopRule').value = pb.stopRule;
    if ($('#pmVerifyGate')) $('#pmVerifyGate').value = pb.verifyGate || '';
    if ($('#pmLines')) $('#pmLines').value = pb.lines;
  },
  lcRunProMorph: async (parentId = '') => {
    const isSub = Boolean(parentId && activeProject);
    const payload = {
      subtasks: $('#pmLines').value,
      chain_gate: $('#pmGate')?.checked ?? true,
      default_context_mode: $('#pmDefCtx')?.value || '',
      token_budget: $('#pmBudget')?.value || '',
      read_only: $('#pmReadOnly')?.value || '',
      stop_rule: $('#pmStopRule')?.value || '',
      verify_gate: $('#pmVerifyGate')?.value || '',
    };
    if (isSub) {
      payload.project = activeProject.project;
      payload.parent = parentId;
    } else {
      payload.problem = $('#pmProblem').value;
      payload.goal = $('#pmGoal').value;
      payload.deliverable = $('#pmGoal').value;
    }
    activeProject = await waiting('Morphing problem into context-engineered role tree…', () => api('lc-promorph', payload));
    lcProMorph = true;
    lcMode = 'tree';
    lcSelectedId = activeProject.promorph_created?.at(-1) || activeProject.nodes.at(-1)?.id || lcSelectedId;
    closeBox();
    await sync();
    renderLifecycleWorkspace();
    say(`ProMorph created ${activeProject.promorph_created?.length || 0} context-engineered role subtasks.`);
  },
  lcOpenAddStep: () => openStepModal('', ''),
  lcOpenRevise: (id) => openStepModal(id || lcSelectedId, ''),
  lcOpenReturn: (id) => openStepModal('', id || lcSelectedId),
  lcSaveStep: async () => {
    const parents = $$('input[name="lcParent"]:checked').map((x) => x.value);
    const payload = {
      project: activeProject.project,
      replaces: $('#lcReplaces').value,
      replyTo: $('#lcReplyTo').value,
      kind: $('#lcKind')?.value,
      title: $('#lcSTitle').value,
      notes: $('#lcSNotes').value,
      owner: $('#lcSOwner').value,
      model: $('#lcSModel').value,
      scope: $('#lcSScope').value,
      settings: $('#lcSSettings').value,
      reason: $('#lcSReason')?.value || '',
      filename: $('#lcFileName').value,
      sha256: $('#lcFileSha').value,
      exception: $('#lcSExc').value,
      promorph: {
        role: $('#lcPmRole')?.value || '',
        deliverable: $('#lcPmDeliv')?.value || '',
        mandate: $('#lcPmMandate')?.value || '',
        context_mode: $('#lcPmCtx')?.value || '',
        token_budget: $('#lcPmBudget')?.value || '',
        read_only: $('#lcPmRO')?.value || '',
        write_scope: $('#lcPmWS')?.value || '',
        stop_rule: $('#lcPmStop')?.value || '',
        verify_gate: $('#lcPmGate')?.value || '',
      },
      parents,
    };
    activeProject = await waiting('Appending signed event to chain…', () => api('lc-record', payload));
    lcSelectedId = activeProject.nodes.at(-1)?.id || lcSelectedId;
    closeBox();
    await sync();
    renderLifecycleWorkspace();
  },
  lcOpenCheck: (id) => openStepCheckModal(id || lcSelectedId),
  lcSaveCheck: async (targetId) => {
    const outcome = $('#lcCOut').value;
    activeProject = await waiting('Recording review event…', () =>
      api('lc-check', {
        project: activeProject.project,
        target: targetId,
        outcome,
        reviewer: $('#lcCRev').value,
        test: $('#lcCTest')?.value || '',
        evidence: $('#lcCEvid')?.value || '',
        finding: $('#lcCFind')?.value || '',
        limitations: $('#lcCLim')?.value || '',
        problem: $('#lcCProb')?.value || '',
        impact: $('#lcCImp')?.value || '',
        change: $('#lcCChg').value,
      }),
    );
    closeBox();
    await sync();
    renderLifecycleWorkspace();
  },
  lcOpenRepro: (id) => openStepReproModal(id || lcSelectedId),
  lcReproPlan: (targetId) => {
    const n = lcNodeMap().get(targetId);
    const prior = n.repro?.plan;
    show(
      'Plan Evidence',
      `<form>
        <div class="two">
          <label>Timing<select id="rpTiming">${options([['before', 'Before this run'], ['existing', 'Existing work']], prior?.timing || 'before')}</select></label>
          <label>Reviewer *<input id="rpRev" required value="${esc(prior?.reviewer || 'Researcher')}"></label>
        </div>
        <label>Claim to confirm *<input id="rpClaim" required value="${esc(prior?.claim || n.title)}"></label>
        <label>Falsification criteria *<input id="rpContract" required value="${esc(prior?.contract || '')}" placeholder="Units, domain, threshold, or failure condition"></label>
        <label>Expected cases *<input id="rpDesign" required value="${esc(prior?.design || '')}" placeholder="Counts, boundaries, tails"></label>
        <label>Rebuild recipe *<input id="rpRecipe" required value="${esc(prior?.recipe || n.settings || '')}" placeholder="Command, seed, environment"></label>
        <label>Expected files (one relative path per line: path | ID | shared | sha256) *<textarea id="rpCensus" rows="4" class="mono" required>${esc(prior ? prior.rows.map((r) => [r.path, r.id === r.path ? '' : r.id, r.join, r.pinned].join(' | ').replace(/(?: \| )+$/, '')).join('\n') : '')}</textarea></label>
        ${prior ? `<label>Why revise plan? *<input id="rpReason" required></label>` : ''}
        ${formEnd('Save plan', 'lcSaveReproPlan', targetId)}
      </form>`,
      true,
    );
  },
  lcSaveReproPlan: async (targetId) => {
    activeProject = await waiting('Saving evidence plan…', () =>
      api('lc-repro', {
        project: activeProject.project,
        target: targetId,
        phase: 'plan',
        timing: $('#rpTiming').value,
        reviewer: $('#rpRev').value,
        claim: $('#rpClaim').value,
        contract: $('#rpContract').value,
        design: $('#rpDesign').value,
        recipe: $('#rpRecipe').value,
        census: $('#rpCensus').value,
        reason: $('#rpReason')?.value || '',
      }),
    );
    openStepReproModal(targetId);
  },
  lcReproCapture: (targetId) => {
    const n = lcNodeMap().get(targetId);
    lcPendingFiles = [];
    show(
      'Retain Declared Files',
      `<form>
        <p class="smalltxt">Expected: ${n.repro.plan.rows.map((r) => `<code>${esc(r.path)}</code>`).join(' · ')}</p>
        <label>Select files (≤ 10 MB total)<input type="file" id="rpCapFiles" multiple></label>
        <label>Reviewer *<input id="rpRev" required value="${esc(n.repro.plan.reviewer)}"></label>
        <label class="togglechk"><input type="checkbox" id="rpAuth" required><span>I checked these files for credentials/restricted data and have permission to keep a private copy here.</span></label>
        ${formEnd('Retain & verify SHA-256', 'lcSaveReproCapture', targetId)}
      </form>`,
    );
    $('#rpCapFiles').onchange = async (e) => {
      lcPendingFiles = await Promise.all(
        [...e.target.files].map(
          (f) =>
            new Promise((resolve, reject) => {
              const rd = new FileReader();
              rd.onload = () => resolve({ path: f.name, content: rd.result.split(',')[1] });
              rd.onerror = () => reject(Error('Cannot read file.'));
              rd.readAsDataURL(f);
            }),
        ),
      );
    };
  },
  lcSaveReproCapture: async (targetId) => {
    if (!$('#rpAuth')?.checked) throw Error('Confirm permission and privacy check first.');
    activeProject = await waiting('Retaining lossless copies & verifying SHA-256…', () =>
      api('lc-repro', {
        project: activeProject.project,
        target: targetId,
        phase: 'capture',
        reviewer: $('#rpRev').value,
        authorized: true,
        files: lcPendingFiles,
      }),
    );
    openStepReproModal(targetId);
  },
  lcReproTest: async (targetId) => {
    const n = lcNodeMap().get(targetId);
    activeProject = await waiting('Running clean copy + missing-file + 1-byte flip controls…', () =>
      api('lc-repro', {
        project: activeProject.project,
        target: targetId,
        phase: 'test',
        reviewer: n.repro.plan.reviewer,
      }),
    );
    openStepReproModal(targetId);
  },
  lcReproReview: (targetId) => {
    const n = lcNodeMap().get(targetId);
    show(
      'Record Clean Reconstruction',
      `<form>
        <label>Clean rebuild record *<textarea id="rpClean" rows="2" required placeholder="Environment, exact command, hashes, exit code"></textarea></label>
        <div class="two">
          <label>Positive control *<input id="rpPos" required></label>
          <label>Negative (wrong) control *<input id="rpNeg" required></label>
        </div>
        <div class="two">${LC_SCOPES.map(
          ([k, l]) =>
            `<label>${esc(l)}<select data-scope="${k}">${options([['not tested', 'Not tested'], ['limited', 'Limited'], ['supported', 'Supported']], 'not tested')}</select></label>`,
        ).join('')}</div>
        <label>Remaining limits *<input id="rpLim" required></label>
        <label>Reviewer *<input id="rpRev" required value="${esc(n.repro.plan.reviewer)}"></label>
        <label class="togglechk"><input type="checkbox" id="rpIso" required><span>Rebuilt in a fresh workspace with zero original caches exposed.</span></label>
        ${formEnd('Record assessment', 'lcSaveReproReview', targetId)}
      </form>`,
      true,
    );
  },
  lcSaveReproReview: async (targetId) => {
    if (!$('#rpIso')?.checked) throw Error('Confirm isolated reconstruction conditions.');
    const scopes = {};
    $$('[data-scope]').forEach((s) => (scopes[s.dataset.scope] = s.value));
    activeProject = await waiting('Recording 6-scope reconstruction assessment…', () =>
      api('lc-repro', {
        project: activeProject.project,
        target: targetId,
        phase: 'review',
        reviewer: $('#rpRev').value,
        clean: $('#rpClean').value,
        positive: $('#rpPos').value,
        negative: $('#rpNeg').value,
        limits: $('#rpLim').value,
        isolated: true,
        ...scopes,
      }),
    );
    openStepReproModal(targetId);
  },
  lcReproLoss: (targetId) =>
    show(
      'Flag Evidence Gap',
      `<form>
        <label>What failed &amp; what survives? *<textarea id="rpLossWhy" rows="3" required></textarea></label>
        <label>Reviewer *<input id="rpRev" required value="Researcher"></label>
        ${formEnd('Place Evidence Hold', 'lcSaveReproLoss', targetId)}
      </form>`,
    ),
  lcSaveReproLoss: async (targetId) => {
    activeProject = await waiting('Recording Evidence Hold…', () =>
      api('lc-repro', {
        project: activeProject.project,
        target: targetId,
        phase: 'loss',
        reviewer: $('#rpRev').value,
        reason: $('#rpLossWhy').value,
        kind: 'both',
      }),
    );
    openStepReproModal(targetId);
  },
  lcReproCleanup: (targetId) => {
    const n = lcNodeMap().get(targetId);
    const down = [...lcDownstream(lcNodeMap(), targetId)].filter((k) => k !== targetId);
    show(
      'Before Removing Scratch Files',
      `<p>Verify retained archive, ${down.length} downstream review(s), and backup before cleanup.</p>
      <p class="smalltxt mono">Archive inventory: ${esc(n.repro?.copy?.inventory || 'none')} · Step status: ${esc(n.status)}</p>
      <div class="row end pad">${btn('Back', 'lcOpenRepro', 'back', 'soft small', targetId)}</div>`,
    );
  },
  lcDownloadPlan: (targetId) => {
    const n = lcNodeMap().get(targetId);
    if (!n?.repro?.copy) return;
    download(`PLAN-${n.repro.copy.run}.json`, JSON.stringify(n.repro.copy.manifest, null, 2) + '\n', 'application/json');
  },
  lcOpenHandoff: (targetId) => {
    const id = targetId || lcSelectedId;
    const n = lcNodeMap().get(id);
    const pm = n?.promorph_view || {};
    show(
      'Self-Contained Research Handoff',
      `<form>
        <label>Recipient / model *<input id="hfRecip" required placeholder="e.g. Independent reviewer / Claude Code / Codex"></label>
        <label>Single assigned question *<textarea id="hfQ" rows="3" required>${esc(pm.mandate || '')}</textarea></label>
        <label>Proposed file targets (blank = text only)<input id="hfTgt" value="${esc(pm.write_scope && !/^read-only/i.test(pm.write_scope) ? pm.write_scope : '')}" placeholder="relative/path.py"></label>
        <label>Protected context (do not modify)<input id="hfProt" value="${esc(pm.read_only || 'Keep all original inputs read-only')}"></label>
        <label>Acceptance test *<input id="hfAcc" required value="${esc(pm.verify_gate || '')}" placeholder="Concrete check proving done"></label>
        ${formEnd('Reserve & generate prompt', 'lcSaveHandoff', id)}
      </form>`,
      true,
    );
  },
  lcSaveHandoff: async (targetId) => {
    const res = await waiting('Generating pinned self-contained handoff…', () =>
      api('lc-handoff', {
        project: activeProject.project,
        target: targetId,
        recipient: $('#hfRecip').value,
        question: $('#hfQ').value,
        targets: $('#hfTgt').value,
        protect: $('#hfProt').value,
        acceptance: $('#hfAcc').value,
      }),
    );
    activeProject = res;
    lcSelectedId = res.created_handoff.id;
    renderLifecycleWorkspace();
    show(
      'Handoff Prompt Ready',
      `<p class="smalltxt mono">Prompt SHA-256: ${esc(res.created_handoff.prompt_sha256)}</p>
      <pre>${esc(res.created_handoff.prompt)}</pre>
      <div class="row end pad">${btn('Download .txt', 'lcCopyPrompt', 'download', 'primary small', res.created_handoff.id)}${btn('Close', 'close', '', 'plain small')}</div>`,
      true,
    );
  },
  lcCopyPrompt: (id) => {
    const n = lcNodeMap().get(id);
    if (!n?.dispatch?.prompt) return;
    if (navigator.clipboard?.writeText) navigator.clipboard.writeText(n.dispatch.prompt).catch(() => {});
    download(`handoff-${n.id.slice(0, 8)}.txt`, n.dispatch.prompt, 'text/plain');
    say('Handoff prompt copied & downloaded.');
  },
  lcHoldModal: (id) =>
    show(
      'Request Stop on Handoff',
      `<form>
        <label>Reason *<input id="hfWhy" required></label>
        <label>Reviewer *<input id="hfRev" required value="Researcher"></label>
        ${formEnd('Record stop request', 'lcDoHold', id)}
      </form>`,
    ),
  lcDoHold: async (id) => {
    activeProject = await api('lc-hold', { project: activeProject.project, target: id, reason: $('#hfWhy').value, reviewer: $('#hfRev').value });
    closeBox();
    renderLifecycleWorkspace();
  },
  lcReleaseModal: (id) =>
    show(
      'Release Handoff Reservation',
      `<form>
        <label>Confirmation note *<input id="hfWhy" required value="Owner stopped; output inspected"></label>
        <label>Reviewer *<input id="hfRev" required value="Researcher"></label>
        ${formEnd('Release reservation', 'lcDoRelease', id)}
      </form>`,
    ),
  lcDoRelease: async (id) => {
    activeProject = await api('lc-release', { project: activeProject.project, target: id, reason: $('#hfWhy').value, reviewer: $('#hfRev').value });
    closeBox();
    renderLifecycleWorkspace();
  },
  lcOpenAnchor: () => {
    const a = activeProject.anchor;
    show(
      'Project Anchor & Continuity',
      `<p class="smalltxt mono">Anchor rev ${a.version} · SHA-256: ${esc(a.digest.slice(0, 20))}…</p>
      <form>
        <label>Pinned statement *<textarea id="ancStmt" rows="2" required>${esc(a.statement)}</textarea></label>
        <label>Boundaries to preserve<input id="ancBnd" value="${esc(a.boundaries)}"></label>
        <label>Completion test<input id="ancSucc" value="${esc(a.success)}"></label>
        <div class="two">
          <label>Reviewer *<input id="ancRev" required value="${esc(a.author || 'Researcher')}"></label>
          <label>Reason for update *<input id="ancWhy" required placeholder="Clarified scope"></label>
        </div>
        ${formEnd('Pin anchor revision', 'lcSaveAnchor')}
      </form>`,
      true,
    );
  },
  lcSaveAnchor: async () => {
    activeProject = await api('lc-anchor', {
      project: activeProject.project,
      statement: $('#ancStmt').value,
      boundaries: $('#ancBnd').value,
      success: $('#ancSucc').value,
      reviewer: $('#ancRev').value,
      reason: $('#ancWhy').value,
    });
    closeBox();
    renderLifecycleWorkspace();
    say('Project anchor updated.');
  },
  lcOpenCheckpoint: (id) =>
    show(
      'Save Branch Checkpoint',
      `<form>
        <label>Established *<textarea id="cpDone" rows="2" required></textarea></label>
        <label>Open / unresolved *<textarea id="cpOpen" rows="2" required></textarea></label>
        <label>Resume next with *<input id="cpNext" required></label>
        <label>Reviewer *<input id="cpRev" required value="Researcher"></label>
        ${formEnd('Save checkpoint', 'lcSaveCheckpoint', id)}
      </form>`,
    ),
  lcSaveCheckpoint: async (id) => {
    activeProject = await api('lc-checkpoint', {
      project: activeProject.project,
      target: id,
      done: $('#cpDone').value,
      open: $('#cpOpen').value,
      next: $('#cpNext').value,
      reviewer: $('#cpRev').value,
    });
    closeBox();
    renderLifecycleWorkspace();
    say('Checkpoint saved.');
  },
  lcOpenExport: () =>
    show(
      'Export Stage 2 Artifacts',
      `<p class="smalltxt mono">Chain verified (${activeProject.chain.events} events · head ${esc(activeProject.head.slice(0, 14))}…)</p>
      <div class="stack">
        ${btn('ProMorph Context & PM Roster (.md)', 'lcExportNow', 'layers', 'primary', 'promorph')}
        ${btn('Selected Role Context Brief (.md)', 'lcDownloadContextBrief', 'file', 'soft', lcSelectedId)}
        ${btn('Stage 3 Brief (.md)', 'lcExportNow', 'download', 'soft', 'stage3')}
        ${btn('Stage 3 Brief (.json)', 'lcExportNow', 'download', '', 'stage3-json')}
        ${btn('Branch Recovery Packet (.txt)', 'lcExportNow', 'download', '', 'recovery')}
        ${btn('Full Hash-Chained Event Log (.json · private)', 'lcExportNow', 'download', '', 'log')}
        ${btn('Structure-Only Graph (.json · anonymized)', 'lcExportNow', 'download', 'plain', 'structure')}
      </div>`,
    ),
  lcExportNow: async (kind) => {
    const base = fname(activeProject.nodes[0]?.title || activeProject.project);
    if (kind === 'promorph') {
      const res = await api('lc-promorph-roster', { project: activeProject.project });
      download(`${base}-promorph-roster.md`, res.markdown, 'text/markdown');
      say('ProMorph context & PM roster downloaded.');
      return;
    }
    const apiKind = kind === 'stage3-json' ? 'stage3' : kind;
    const res = await api('lc-export', { project: activeProject.project, kind: apiKind, target: lcSelectedId });
    if (kind === 'stage3') download(`${base}-stage3-brief.md`, res.markdown, 'text/markdown');
    else if (kind === 'stage3-json') download(`${base}-stage3-brief.json`, JSON.stringify(res.json, null, 2) + '\n', 'application/json');
    else if (kind === 'recovery') download(`${base}-recovery.txt`, res.text, 'text/plain');
    else download(`${base}-${kind}.json`, JSON.stringify(res, null, 2) + '\n', 'application/json');
    say('Stage 2 export downloaded.');
  },
});
