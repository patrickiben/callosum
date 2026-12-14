'use strict';
let activeProject = null,
  lcSelectedId = '',
  lcHighlight = 'none', // 'none' | 'trail' | 'impact'
  lcProMorph = false,
  lcPendingFiles = [];

const LC_KINDS = ['Source', 'Decision', 'Task', 'Run', 'Result', 'Check'];

// Tree of Life Cycle luminous willow canopy backdrop (decorative layer only; DAG wires encode data)
const LC_WILLOW_CANOPY = (() => {
  let seed = 412;
  const rnd = () => (seed = (Math.imul(1664525, seed) + 1013904223) >>> 0) / 4294967296;
  const r1 = (x) => Math.round(x * 10) / 10;
  let ink = `<svg aria-hidden="true" viewBox="0 0 1000 600" preserveAspectRatio="none" class="lc-canopy">
    <defs>
      <linearGradient id="lcFiber" x1="0" x2="0" y1="1" y2="0"><stop stop-color="#538ffe"/><stop offset=".45" stop-color="#7ae6ff"/><stop offset="1" stop-color="#d8a6ff"/></linearGradient>
      <linearGradient id="lcVine" x2="0" y2="1"><stop stop-color="#9587ff" stop-opacity=".08"/><stop offset=".45" stop-color="#dd9bff" stop-opacity=".62"/><stop offset="1" stop-color="#ae74fe" stop-opacity="0"/></linearGradient>
      <radialGradient id="lcSoul"><stop stop-color="#bb93ff" stop-opacity=".32"/><stop offset="1" stop-color="#9053f5" stop-opacity="0"/></radialGradient>
      <radialGradient id="lcPool"><stop stop-color="#70edff" stop-opacity=".22"/><stop offset="1" stop-color="#3563ab" stop-opacity="0"/></radialGradient>
    </defs>
    <ellipse cx="495" cy="205" rx="490" ry="285" fill="url(#lcSoul)"/>
    <ellipse cx="500" cy="539" rx="410" ry="68" fill="url(#lcPool)"/>`;
  for (let i = 0; i < 220; i++) {
    ink += `<circle cx="${r1(rnd() * 1000)}" cy="${r1(rnd() * 600)}" r="${r1(rnd() * 1.1 + 0.25)}" fill="${i % 3 ? '#cbcffe' : '#80f2f4'}" opacity="${r1(rnd() * 0.55 + 0.12)}"/>`;
  }
  for (const sign of [-1, 1]) {
    const x = (v) => r1(500 + v * sign);
    for (let i = 0; i < 28; i++) {
      const a = rnd(),
        dx = a * 410 + 30,
        dy = 520 + rnd() * 72,
        mid = 30 + rnd() * 70;
      ink += `<path d="M${x(rnd() * 14)} 422 C${x(-22 + rnd() * 38)} 545 ${x(mid)} 500 ${x(mid + 40)} 538 S${x(dx * 0.85)} ${r1(dy - 22)} ${x(dx)} ${r1(dy)}" fill="none" stroke="${i % 3 ? '#7ce4ff' : '#ab8dfd'}" stroke-width="${r1(0.6 + rnd() * 1.1)}" opacity="${r1(0.14 + rnd() * 0.22)}"/>`;
    }
    for (let i = 0; i < 92; i++) {
      const t = rnd(),
        dx = t * 415 + 35,
        h = 46 + t * t * 140 + rnd() * 76,
        dy = r1(128 + rnd() * 188 - 48 * t * t),
        end = x(dx + rnd() * 16 - 8),
        j = r1(h);
      if (i % 4 === 0) {
        ink += `<path d="M${x(rnd() * 54 - 24)} 514 C${x(62 - rnd() * 94)} 420 ${x(-78 + rnd() * 122)} 340 ${x(56 + rnd() * 38)} 265 S${end} ${r1(j - 112)} ${end} ${j}" fill="none" stroke="url(#lcFiber)" stroke-width="${r1(rnd() * 1.7 + 0.45)}" opacity="${r1(0.11 + rnd() * 0.24)}"/>`;
      }
      const bend = rnd() * 20 - 10;
      ink += `<path d="M${end} ${j - 36} q${r1(bend)} ${r1(dy * 0.43)} 0 ${dy}" fill="none" stroke="url(#lcVine)" stroke-width="${r1(rnd() * 1.25 + 0.45)}" opacity="${r1(0.24 + rnd() * 0.48)}"/>`;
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
      ? '✕'
      : ['Review', 'New decision', 'Pending', 'Stop requested'].includes(st)
        ? '◐'
        : st === 'Replaced'
          ? '┄'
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
  return seen;
}

function lcDownstream(map, id) {
  const seen = new Set([id]);
  for (const n of map.values()) {
    if (n.parents.some((p) => seen.has(p))) seen.add(n.id);
  }
  return seen;
}

function lifecycleView() {
  if (activeProject) {
    renderLifecycleWorkspace();
    return;
  }
  const projects = state?.lifecycle_projects || [];
  const approvedS1 = (state?.questions || []).filter((r) => r.choice === 'start');
  const topBtns = projects.length
    ? btn('ProMorph problem', 'lcOpenProMorph', 'layers', 'primary') +
      btn('New project', 'lcOpenNew', 'plus', 'soft') +
      btn('Fictional walkthrough', 'lcLoadExample', 'play', 'plain')
    : '';
  view(
    'lifecycle',
    'Lifecycle',
    head('Stage 2 · Active Research', 'Research Lifecycle Trees', topBtns) +
      `<p class="page-sub">Hash-chained Stage 2 DAG — ProMorph roles, per-step repro, holds &amp; handoffs.</p>` +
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
                  ${btn('Open tree', 'lcOpen', 'arrow', 'primary small', p.id)}
                  <small class="mono">${esc((p.head || '').slice(0, 10))}</small>
                </div>
              </section>`,
            )
            .join('')}</div>`
        : `<section class="empty">
            <h2>No Stage 2 trees yet</h2>
            <p>Decompose with ProMorph, import Stage 1, or open the walkthrough.</p>
            <div class="row center">
              ${btn('ProMorph a problem', 'lcOpenProMorph', 'layers', 'primary')}
              ${btn('New project', 'lcOpenNew', 'plus', 'soft')}
              ${approvedS1.length ? btn('From Stage 1 study', 'lcOpenNew', 'studies', 'soft', 'stage1') : ''}
              ${btn('Try fictional walkthrough', 'lcLoadExample', 'play')}
            </div>
          </section>`),
  );
}

function renderLifecycleDag(proj, selId) {
  const nodes = proj.nodes || [];
  const map = lcNodeMap();
  const depth = new Map();
  for (const n of nodes) {
    const d = n.parents.length ? Math.max(...n.parents.map((p) => depth.get(p) ?? 0)) + 1 : 0;
    depth.set(n.id, d);
  }
  const byLayer = new Map();
  for (const n of nodes) {
    const d = depth.get(n.id);
    if (!byLayer.has(d)) byLayer.set(d, []);
    byLayer.get(d).push(n);
  }
  const NW = 204,
    NH = 64,
    GX = 26,
    GY = 44;
  const maxCols = Math.max(1, ...[...byLayer.values()].map((a) => a.length));
  const totalW = Math.max(660, maxCols * (NW + GX) + 40);
  const layers = [...byLayer.keys()].sort((a, b) => a - b);
  const totalH = Math.max(380, layers.length * (NH + GY) + 60);
  const pos = new Map();
  for (const d of layers) {
    const arr = byLayer.get(d);
    const rowW = arr.length * NW + (arr.length - 1) * GX;
    const startX = (totalW - rowW) / 2;
    const y = 24 + d * (NH + GY);
    arr.forEach((n, idx) => pos.set(n.id, { x: startX + idx * (NW + GX), y }));
  }

  const hiSet =
    lcHighlight === 'trail' && selId
      ? lcUpstream(map, selId)
      : lcHighlight === 'impact' && selId
        ? lcDownstream(map, selId)
        : null;

  const edgesSvg = [];
  for (const n of nodes) {
    const tp = pos.get(n.id);
    for (const pid of n.parents) {
      const fp = pos.get(pid);
      if (!fp || !tp) continue;
      const x1 = fp.x + NW / 2,
        y1 = fp.y + NH,
        x2 = tp.x + NW / 2,
        y2 = tp.y,
        my = (y1 + y2) / 2;
      const bothHi = hiSet && hiSet.has(pid) && hiSet.has(n.id);
      const cls = hiSet ? (bothHi ? (lcHighlight === 'impact' ? 'impact' : 'hi') : 'dim') : '';
      edgesSvg.push(`<path class="lc-edge ${cls}" d="M${x1} ${y1} C${x1} ${my} ${x2} ${my} ${x2} ${y2}"/>`);
    }
  }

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
      const dimCls = hiSet && !hiSet.has(n.id) ? 'dim' : '';
      const selCls = n.id === selId ? 'sel' : '';
      const shortTitle = n.title.length > 26 ? n.title.slice(0, 25) + '…' : n.title;
      const pm = n.promorph_view || {};
      const topLine = lcProMorph ? `${pm.role || n.kind}${n.owner && n.owner !== pm.role ? ' · ' + n.owner : ''}` : `${n.kind} · v${n.version}`;
      const shortTop = topLine.length > 27 ? topLine.slice(0, 26) + '…' : topLine;
      const reproTag = n.repro ? ` · ${n.repro.label}` : '';
      return `<g class="lc-node ${stCls} ${dimCls} ${selCls}" data-act="lcSelect" data-id="${esc(n.id)}" tabindex="0" role="button" aria-label="${esc(n.title + ' ' + n.status)}">
        <rect x="${p.x}" y="${p.y}" width="${NW}" height="${NH}" rx="8"/>
        <text class="lc-kind" x="${p.x + 12}" y="${p.y + 18}">${esc(shortTop)}</text>
        <text class="lc-title" x="${p.x + 12}" y="${p.y + 37}">${esc(shortTitle)}</text>
        <text class="lc-meta" x="${p.x + 12}" y="${p.y + 53}">${lcStatusGlyph(n.status)} ${esc(n.status + reproTag)}</text>
      </g>`;
    })
    .join('');

  return `<svg class="lc-svg" width="${totalW}" height="${totalH}" viewBox="0 0 ${totalW} ${totalH}" role="img" aria-label="Stage 2 research DAG">${edgesSvg.join('')}${nodesSvg}</svg>`;
}

function renderLifecycleWorkspace() {
  const proj = activeProject;
  const map = lcNodeMap();
  if (!lcSelectedId || !map.has(lcSelectedId)) {
    lcSelectedId = proj.nodes.at(-1)?.id || proj.anchor.root;
  }
  const n = map.get(lcSelectedId);
  const editable = !proj.historical && n && n.current === n.id;
  const downstream = [...lcDownstream(map, n.id)].filter((k) => k !== n.id);
  const upstream = [...lcUpstream(map, n.id)].filter((k) => k !== n.id);

  const legend =
    `${btn('Projects', 'lcCloseProject', 'back', 'plain small')}<span class="dock-divider" aria-hidden="true"></span>` +
    `<span class="lc-badge ok">✓ Checked</span>` +
    `<span class="lc-badge warn">◐ Review</span>` +
    `<span class="lc-badge bad">✕ Issue/Hold</span>` +
    `<span class="smalltxt mono">Head ${esc(proj.head.slice(0, 10))} · ${proj.chain.events} events</span>`;

  const warnHtml = [
    proj.historical ? `<p class="warn stage-warn">Historical view (event ${proj.position}/${proj.total}) — read-only.</p>` : '',
    proj.stage1_drift ? `<p class="warn stage-warn">Linked Stage 1 decision changed; review affected steps.</p>` : '',
  ].join('');

  const checksHtml = (n.checks || []).length
    ? `<details open><summary>Checks &amp; issues (${n.checks.length})</summary>${n.checks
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

  view(
    'lifecycle',
    `${proj.nodes[0]?.title || 'Lifecycle'} · Stage 2`,
    `<div class="stage-canvas-wrap lc-wrap">
      ${LC_WILLOW_CANOPY}
      <div class="stage-hud-left">
        <div class="plothead">${legend}</div>
        ${warnHtml}
      </div>
      <div class="lc-stage">${renderLifecycleDag(proj, n.id)}</div>
      <button type="button" class="top-pill drawer-reopen" data-act="toggleDrawer">${ico('panel', 15)}<span>Step</span></button>
      <div class="stage-dock-wrap">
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
          ${btn('Anchor', 'lcOpenAnchor', 'list')}
          ${btn('Export', 'lcOpenExport', 'download')}
          <span class="lc-slider" title="Scrub event history">
            <span>${proj.position}/${proj.total}</span>
            <input type="range" id="lcTimeSlider" min="1" max="${proj.total}" value="${proj.position}" aria-label="History event slider">
          </span>
        </div>
        <p class="truth">${proj.fictional ? 'Fictional walkthrough · ' : ''}SHA-256 hash chain intact (${proj.total} events) · 100% local</p>
      </div>
      <aside class="inspector" aria-label="Selected step">
        <div class="inspector-head">
          <div class="inspector-title">
            <h2 title="${esc(n.title)}">${esc(n.title)}</h2>
            <div class="row" style="gap:4px">
              ${ib('Hide panel', 'toggleDrawer', 'panel')}
            </div>
          </div>
          <div class="row" style="padding-bottom:10px">
            <span class="lc-badge ${lcStatusCls(n.status)}">${lcStatusGlyph(n.status)} ${esc(n.status)}</span>
            <span class="smalltxt mono">${esc(n.kind)} · v${n.version} · ${esc(n.hash.slice(0, 10))}</span>
          </div>
        </div>
        <div class="inspector-body">
          ${
            n.promorph_view
              ? `<div class="miniStat" style="margin-top:0">
                  <div class="between"><strong>${esc(n.promorph_view.role)}</strong>${editable ? btn('Decompose', 'lcOpenProMorph', 'layers', 'plain small', n.id) : ''}</div>
                  <p class="smalltxt" style="margin:4px 0">${esc(n.promorph_view.mandate)}</p>
                  <p class="smalltxt mono" style="margin:0">${esc(n.promorph_view.voice)}</p>
                </div>`
              : ''
          }
          ${n.notes && n.notes !== n.promorph_view?.mandate ? `<p style="margin-top:6px">${esc(n.notes)}</p>` : ''}
          ${n.scope ? `<p class="smalltxt"><strong>Scope:</strong> ${esc(n.scope)}</p>` : ''}
          ${n.owner || n.model || n.location ? `<p class="smalltxt mono">${[n.owner, n.model, n.effort, n.location].filter(Boolean).map(esc).join(' · ')}</p>` : ''}
          ${n.filename ? `<p class="smalltxt mono">File: ${esc(n.filename)} (${esc(n.sha256.slice(0, 14))}…)</p>` : ''}
          ${n.blocked?.length ? `<p class="warn">Blocked by upstream step(s): ${n.blocked.map((k) => esc(map.get(k)?.title || k)).join(', ')}</p>` : ''}
          ${n.openEvidence?.length ? `<p class="warn">Open reproducibility evidence on branch (${n.openEvidence.length}) — complete reconstruction before marking Checked.</p>` : ''}
          ${
            !n.dispatch
              ? `<div class="lc-strip">
                  <div><strong>Reproducibility</strong><br><small>${esc(n.repro?.label || 'No evidence plan yet')}</small></div>
                  ${btn('Open', 'lcOpenRepro', 'lock', 'soft small', n.id)}
                </div>`
              : ''
          }
          ${dispatchHtml}
          <div class="row" style="margin-top:8px">
            ${editable ? btn('Checkpoint', 'lcOpenCheckpoint', 'saved', 'plain small', n.id) : ''}
            ${btn('Stage 3 brief', 'lcExportNow', 'download', 'plain small', 'stage3')}
          </div>
          <p class="smalltxt mono" style="margin-top:10px">Upstream: ${upstream.length} · Downstream: ${downstream.length}</p>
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
      <details>
        <summary>ProMorph role persona (optional)</summary>
        <div class="two">
          <label>Role title<input id="lcPmRole" maxlength="120" value="${esc(prior?.promorph?.role || '')}" placeholder="e.g. Boundary Analyst"></label>
          <label>Deliverable<input id="lcPmDeliv" maxlength="400" value="${esc(prior?.promorph?.deliverable || '')}" placeholder="Concrete definition of done"></label>
        </div>
        <label>First-person mandate<input id="lcPmMandate" maxlength="400" value="${esc(prior?.promorph?.mandate || '')}" placeholder="I own verifying X before Y proceeds."></label>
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
    renderLifecycleWorkspace();
  },
  lcCloseProject: async () => {
    activeProject = null;
    lcSelectedId = '';
    await sync();
    lifecycleView();
  },
  lcLoadExample: async () => {
    activeProject = await waiting('Loading fictional walkthrough…', () => api('lc-example'));
    lcSelectedId = '';
    lcHighlight = 'none';
    await sync();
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
  lcToggleHi: (mode) => {
    lcHighlight = lcHighlight === mode ? 'none' : mode;
    renderLifecycleWorkspace();
  },
  lcToggleProMorph: () => {
    lcProMorph = !lcProMorph;
    renderLifecycleWorkspace();
  },
  lcOpenProMorph: (parentId = '') => {
    const isSub = Boolean(parentId && activeProject);
    const parentNode = isSub ? lcNodeMap().get(parentId) : null;
    show(
      isSub ? `ProMorph · Decompose “${parentNode?.title}”` : 'ProMorph · Problem → Project Management Tree',
      `<form>
        <p>${
          isSub
            ? 'Break this task into anthropomorphized subtask owners with explicit roles, mandates, and deliverables.'
            : 'Turn any complex problem into a hash-chained hierarchy of specialized role owners.'
        }</p>
        ${
          !isSub
            ? `<label>Complex problem / initiative *<input id="pmProblem" maxlength="200" required autofocus placeholder="e.g. Prove 7D spectral lower bound"></label>
               <label>Target deliverable / goal<input id="pmGoal" maxlength="400" placeholder="What counts as finished?"></label>`
            : ''
        }
        <label>Subtasks — one per line (<code>Title | Role | Deliverable | Kind</code>; only Title required) *
          <textarea id="pmLines" rows="6" class="mono" required placeholder="Audit raw inputs | Data Steward | Verified SHA-256 dataset | Source&#10;Lock mathematical contract | Scope Architect | Written boundary lemma | Decision&#10;Run deterministic solver | Execution Engineer | Reproducible output JSON | Run&#10;Adversarial sign-off | Red-Team Reviewer | Independent verification pass | Check"></textarea>
        </label>
        <label class="togglechk"><input type="checkbox" id="pmGate" checked><span>Wire final Check/Result owner to depend on all preceding sibling subtasks</span></label>
        <div class="row between pad">
          ${btn('Insert PM template', 'lcFillProMorph', 'layers', 'plain small')}
          <div class="row">${btn('Cancel', 'close', '', 'plain')}${btn(isSub ? 'Spawn subtask roles' : 'Build ProMorph tree', 'lcRunProMorph', 'tick', 'primary', parentId || '', 'data-submit')}</div>
        </div>
      </form>`,
      true,
    );
  },
  lcFillProMorph: () => {
    if ($('#pmProblem') && !$('#pmProblem').value) $('#pmProblem').value = 'Cross-vault replication study';
    if ($('#pmGoal') && !$('#pmGoal').value) $('#pmGoal').value = 'Independently verified bridge claim ready for Stage 3 brief';
    if ($('#pmLines')) {
      $('#pmLines').value =
        'Freeze primary vaults & hashes | Data Steward | Immutable SHA-256 vault snapshot | Source\n' +
        'Fix estimand & null cutoff | Scope Architect | Pre-registered Rule B contract | Decision\n' +
        'Execute pushout & spillover sweep | Execution Engineer | Canonical calculations JSON | Run\n' +
        'Challenge with negative controls | Red-Team Reviewer | Clean-sandbox verification sign-off | Check';
    }
  },
  lcRunProMorph: async (parentId = '') => {
    const isSub = Boolean(parentId && activeProject);
    const payload = {
      subtasks: $('#pmLines').value,
      chain_gate: $('#pmGate')?.checked ?? true,
    };
    if (isSub) {
      payload.project = activeProject.project;
      payload.parent = parentId;
    } else {
      payload.problem = $('#pmProblem').value;
      payload.goal = $('#pmGoal').value;
      payload.deliverable = $('#pmGoal').value;
    }
    activeProject = await waiting('Morphing problem into PM role hierarchy…', () => api('lc-promorph', payload));
    lcProMorph = true;
    lcSelectedId = activeProject.promorph_created?.at(-1) || activeProject.nodes.at(-1)?.id || lcSelectedId;
    closeBox();
    await sync();
    renderLifecycleWorkspace();
    say(`ProMorph created ${activeProject.promorph_created?.length || 0} role-owned subtasks.`);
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
    show(
      'Self-Contained Research Handoff',
      `<form>
        <label>Recipient / model *<input id="hfRecip" required placeholder="e.g. Independent reviewer / Claude Code / Codex"></label>
        <label>Single assigned question *<textarea id="hfQ" rows="3" required></textarea></label>
        <label>Proposed file targets (blank = text only)<input id="hfTgt" placeholder="relative/path.py"></label>
        <label>Protected context (do not modify)<input id="hfProt" placeholder="Original inputs read-only"></label>
        <label>Acceptance test *<input id="hfAcc" required placeholder="Concrete check proving done"></label>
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
        ${btn('ProMorph PM Roster & Standup (.md)', 'lcExportNow', 'layers', 'primary', 'promorph')}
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
      say('ProMorph PM roster downloaded.');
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
