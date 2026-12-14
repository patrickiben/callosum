'use strict';
let q = null,
  step = 0,
  edited = false,
  exported = null,
  venueCounts = [];

const studySteps = ['Starting point', 'Audience & outlets', 'Question & estimand', 'Decision & Lean gate'];
const studyPrompts = {
  project: ['Study title', 'Short working title'],
  lead: ['Observation or tension', 'Anomaly or gap motivating inquiry'],
  origin: ['Competing explanation', 'Strongest baseline without new theory'],
  search: ['Prior-literature search', 'Databases, query strings, dates'],
  control: ['Positive controls & gap', 'Must-recover papers and open gap'],
  conflict: ['Overlap check', 'Related manuscripts or embargoes'],
  route: ['Submission route', 'Category, limits, and fallback outlet'],
  release: ['Code & data release', 'Artifacts, traces, and timing'],
  shape: ['Outlet design implications', 'Baselines or checks required by audience'],
  question: ['Research question', 'Units, domain, contrast, and scope'],
  estimand: ['Target estimand', 'Exact quantity or theorem prior to estimator'],
  stakes: ['Decision-maker & stakes', 'Who acts differently and at what threshold'],
  outcomes: ['Outcome reporting', 'How positive, null, and negative results read'],
  done: ['Completion criterion', 'Proof standard, SE, or identification check'],
  dead: ['Stop rule', 'Counterexample or diagnostic that halts work'],
  feasible: ['Resources & timeline', 'Data, compute, permissions, bottlenecks'],
  obligations: ['Verification obligations', 'Venue rules mapped to concrete checks'],
  risk: ['Lowest-cost decisive check', 'Fastest probe able to overturn this plan'],
  author: ['Decision author', 'Name or initials'],
  decision: ['Rationale & data exposure', 'Note any outcome data inspected before lock'],
};

const renderStudyFields = (names) =>
  names
    .split(' ')
    .map((k) => {
      const [name, help] = studyPrompts[k];
      return `<label>${name}<small>${help}</small>${
        ['project', 'author'].includes(k)
          ? `<input data-field="${k}" maxlength="200" value="${esc(q[k])}">`
          : `<textarea data-field="${k}" rows="2" maxlength="32000">${esc(q[k])}</textarea>`
      }</label>`;
    })
    .join('');

function studiesView() {
  q = null;
  edited = false;
  view(
    'studies',
    'Stage 1 Studies',
    head(
      'Stage 1 · Pre-commitment',
      'Studies & Estimands',
      state.questions.length ? btn('New study', 'newQ', 'plus', 'primary') : '',
    ) +
      `<p class="page-sub">Define estimands, outlet rules, and stop criteria before Stage 2.</p>
      <details class="quiet-note">
        <summary>About the Lean 4 readiness gate</summary>
        <p>Emits <code>RESEARCH_PLAN.md</code> and <code>PROCESS_LEDGER.md</code> only when all 8 Boolean readiness invariants hold (verified across all 2⁸ = 256 states in <code>verification/StageOne.lean</code>).</p>
      </details>` +
      (state.questions.length
        ? `<div class="grid">${state.questions
            .map(
              (r) => `<section class="panel card">
                <div class="between">
                  ${key({ start: 'Approved', park: 'Parked', drop: 'Stopped' }[r.choice] || 'Draft', r.choice === 'start' ? 'b' : 'a')}
                  <small class="mono">Rev ${r.version}</small>
                </div>
                <h2>${esc(r.project || 'Untitled study')}</h2>
                <p>${esc(r.question || r.lead || 'Draft in progress.')}</p>
                <div class="row">${btn('Open record', 'openQ', 'studies', 'soft small', r.id)}</div>
              </section>`,
            )
            .join('')}</div>`
        : `<section class="empty">
            <h2>No Stage 1 studies yet</h2>
            <p>Start fresh or promote a saved cross-graph candidate pair.</p>
            <div class="row center">
              ${btn('New Stage 1 study', 'newQ', 'plus', 'primary')}
              ${btn('Saved pairs', 'showSaved', 'saved', 'soft')}
            </div>
          </section>`),
  );
}

function openNewQuestionModal(sourceId = '') {
  const c = pin(sourceId);
  show(
    'Initialize Stage 1 Study Record',
    `<form>
      ${c ? `<p class="mono smalltxt">Seeded from saved pair: ${esc(pairName(c))}</p>` : ''}
      <label>Working title<input id="project" maxlength="200" value="${esc(c ? pairName(c) : '')}" autofocus></label>
      <label>Initial observation or puzzle<textarea id="lead" rows="4" placeholder="State the structural bridge, null-calibrated lexical anomaly, or theoretical question…">${esc(c?.note || '')}</textarea></label>
      ${formEnd('Create Stage 1 draft', 'createQ', sourceId)}
    </form>`,
  );
}

const outletFormats = [
  'Journal article',
  'Conference paper',
  'Preprint',
  'Report',
  'Other manuscript',
  'Talk or poster',
  'Community brief',
  'Workshop',
  'Code or data',
  'Other outreach',
];
const outletRoles = [
  ['candidate', 'Candidate'],
  ['target', 'Primary manuscript target'],
  ['alternative', 'Fallback manuscript'],
  ['share', 'Companion artifact / release'],
];

function renderVenueComparisonTable() {
  if (!q.venues.length) return '';
  return `<div class="tablewrap" role="region" tabindex="0" aria-label="Outlet matrix"><table>
    <caption>Outlet &amp; dissemination policy matrix</caption>
    <thead><tr><th>Outlet</th><th>Audience &amp; fit</th><th>Policy &amp; constraints</th><th>Design implication</th></tr></thead>
    <tbody>${q.venues
      .map(
        (v, i) => `<tr>
          <td><strong>${esc(v.name || 'Outlet ' + (i + 1))}</strong><br><small>${esc(v.medium || outletFormats[0])} · ${esc(outletRoles.find((x) => x[0] === v.role)?.[1])}</small></td>
          <td>${esc(v.audience || '—')}<br><small>${esc(v.fit)}</small></td>
          <td>${esc(v.access || '—')}<br><small class="mono">${esc(v.barrier ? 'BLOCKED: ' + v.barrier : v.rule && v.date && v.source ? 'Verified ' + v.date : 'Policy incomplete')}</small></td>
          <td>${esc(v.implication || '—')}</td>
        </tr>`,
      )
      .join('')}</tbody>
  </table></div>`;
}

function renderVenueCard(v, i) {
  const item = (k, lbl, type = 'text') =>
    `<label>${lbl}${type === 'area' ? `<textarea rows="2" data-v="${k}">${esc(v[k])}</textarea>` : `<input type="${type}" data-v="${k}" value="${esc(v[k])}">`}</label>`;
  return `<section class="venue" data-venue="${i}">
    <div class="between"><h3>Outlet ${i + 1}</h3>${btn('Remove', 'removeVenue', 'close', 'plain small', i)}</div>
    <div class="stack">${item('name', 'Journal, venue, or repository')}<label>Role<select data-v="role">${options(outletRoles, v.role)}</select></label></div>
    <div class="stack"><label>Artifact format<select data-v="medium">${options(outletFormats.map((s) => [s, s]), v.medium || outletFormats[0])}</select></label>${item('fit', 'Scope fit')}</div>
    ${item('audience', 'Target readership & expectations', 'area')}
    ${item('rule', 'Applicable formatting, preprint, AI, and data/code policies', 'area')}
    <div class="stack">${item('source', 'Official author-guidelines URL', 'url')}${item('date', 'Policy verification date', 'date')}</div>
    <div class="stack">${item('access', 'OA/APC terms, licensing & review timeline', 'area')}${item('barrier', 'Unresolved blocking constraint (leave empty once cleared)', 'area')}</div>
    ${item('implication', 'Concrete methodological or reporting requirement imposed by this outlet', 'area')}
    <details>
      <summary>SHA-256 local guideline snapshot</summary>
      <p>Hash a saved local copy of the venue’s instructions so policy drift can be audited without uploading external files.</p>
      <label>Guideline file<input type="file" data-policy="${i}"></label>
      <p class="mono smalltxt" id="hash${i}">${esc(v.snapshot ? 'SHA-256: ' + v.snapshot : 'No file hashed yet.')}</p>
    </details>
  </section>`;
}

function renderOutletsStep() {
  venueCounts = [];
  return `<h2>Audience, primary manuscript target &amp; venue policies</h2>
    <p>Designate exactly one primary manuscript target (with verified guideline URL, policy summary, check date, and zero active blocking barriers) alongside companion code/data or preprint channels.</p>
    <details ${q.counts.length ? 'open' : ''}>
      <summary>Tally candidate journals from an RIS / CSV / TSV bibliography export</summary>
      <p>Deduplicates records by DOI (or normalized title when DOI is absent) and counts venue occurrences.</p>
      <label>Bibliography export<input type="file" id="litFile" accept=".csv,.tsv,.ris,.txt"></label>
      ${btn('Count venues', 'literature', 'list', 'soft small')}
      ${q.counts
        .map(
          (c) =>
            `<p class="mono smalltxt">${esc(c.date)} · ${c.rows} rows · ${c.duplicates} duplicates · ${c.skipped} skipped</p><div class="checks">${c.journals
              .map((j) => btn(`${j.name} (${j.count})`, 'addVenue', 'plus', 'linebtn', venueCounts.push(j.name) - 1))
              .join('')}</div>`,
        )
        .join('')}
    </details>
    <div id="comparison">${renderVenueComparisonTable()}</div>
    ${q.venues.map(renderVenueCard).join('')}
    <div class="row">${btn('Add manuscript outlet', 'addVenue', 'plus', 'soft small')}${btn('Add code / preprint / dissemination channel', 'addVenue', 'share', 'small', 'share')}</div>
    ${renderStudyFields('route release conflict shape')}`;
}

function renderStudyDraft() {
  const panes = [
    () =>
      `<h2>1. Problem origin &amp; prior-literature audit</h2>${
        q.source ? `<p class="mono smalltxt">Linked saved pair: ${esc(pin(q.source) ? pairName(pin(q.source)) : 'removed from Saved')}</p>` : ''
      }${renderStudyFields('project lead origin search control')}`,
    renderOutletsStep,
    () =>
      `<h2>3. Exact research question, estimand &amp; stopping rules</h2>
      <div class="miniStat">
        <strong>Active primary target: ${esc(q.venues.find((v) => v.role === 'target')?.name || 'None selected yet in Step 2')}</strong>
        <p class="smalltxt">${esc(q.shape || 'Record how outlet constraints shape your study design in Step 2.')}</p>
      </div>
      ${renderStudyFields('question estimand stakes outcomes done dead')}`,
    () =>
      `<h2>4. Feasibility, risk probe &amp; Stage 1 Lean readiness gate</h2>
      <div class="miniStat">
        <strong>${esc(q.question || 'Exact question not yet specified')}</strong>
        <p class="smalltxt" style="margin-top:4px">${esc(q.estimand || 'Target estimand / proposition not yet specified')}</p>
      </div>
      ${renderStudyFields('feasible obligations risk')}
      <label>Stage 1 decision<select data-field="choice">${options(
        [
          ['', 'Undecided (draft)'],
          ['start', 'Approve Stage 1 & emit RESEARCH_PLAN.md'],
          ['park', 'Park for later'],
          ['drop', 'Stop here (falsified or infeasible)'],
        ],
        q.choice,
      )}</select></label>
      ${renderStudyFields('author decision')}
      <p class="smalltxt">Modifying substantive upstream fields after signing a decision automatically clears the decision until re-confirmed.</p>
      <div id="gaps"></div>`,
  ];

  view(
    'studies',
    q.project || 'Stage 1 Draft',
    `<div class="between" style="margin-bottom:8px">
      ${btn('All Stage 1 studies', 'allQ', 'back', 'plain small')}
      <span class="smalltxt mono" id="revision" role="status"></span>
    </div>` +
      head(
        'Stage 1 Study Record',
        q.project || 'Untitled study',
        btn('Save revision', 'saveQ', 'tick', 'small') + btn('Export artifacts', 'export', 'download', 'soft small'),
      ) +
      `<div class="steps">${studySteps
        .map(
          (name, i) =>
            `<button type="button" class="${i === step ? 'active' : ''}" data-act="step" data-id="${i}" ${i === step ? 'aria-current="step"' : ''}><span>${i + 1}</span>${esc(name)}</button>`,
        )
        .join('')}</div>
      <section class="study-doc" id="sheet">${panes[step]()}</section>
      <div class="between study-doc-foot">${step ? btn('Previous', 'step', 'back', 'plain', step - 1) : '<span></span>'}${
        step === 3 ? btn('Save & export', 'export', 'download', 'primary') : btn('Save & continue', 'step', 'arrow', 'primary', step + 1)
      }</div>`,
  );

  $('#sheet').oninput = (e) => {
    const t = e.target;
    if (t.type === 'file') return;
    if (t.dataset.field) q[t.dataset.field] = t.value;
    else if (t.dataset.v) {
      const idx = +t.closest('[data-venue]').dataset.venue;
      q.venues[idx][t.dataset.v] = t.value;
      if (t.dataset.v === 'role' && t.value === 'target') {
        q.venues.forEach((v, j) => {
          if (idx !== j && v.role === 'target') {
            v.role = 'alternative';
            const selEl = $(`[data-venue="${j}"] [data-v="role"]`);
            if (selEl) selEl.value = 'alternative';
          }
        });
      }
    } else return;
    if (t.dataset.v && $('#comparison')) $('#comparison').innerHTML = renderVenueComparisonTable();
    edited = true;
    updateRevisionBanner();
  };

  $$('[data-policy]').forEach((t) => {
    t.onchange = async () => {
      try {
        const f = t.files?.[0];
        if (!f) return;
        const hash = [...new Uint8Array(await crypto.subtle.digest('SHA-256', await f.arrayBuffer()))]
          .map((b) => b.toString(16).padStart(2, '0'))
          .join('');
        if (!t.isConnected) return;
        q.venues[+t.dataset.policy].snapshot = hash;
        $('#hash' + t.dataset.policy).textContent = 'SHA-256: ' + hash;
        edited = true;
        updateRevisionBanner();
      } catch (err) {
        fail(err);
      }
    };
  });
  updateRevisionBanner();
}

function renderGapsBox() {
  return q.missing.length
    ? `<div class="warn"><strong>Stage 1 Lean readiness gate: ${q.missing.length} unresolved requirement${q.missing.length === 1 ? '' : 's'}</strong><p>${esc(q.missing.join(' · '))}</p></div>`
    : `<div class="tip"><div class="between"><span><strong>Stage 1 readiness holds</strong> — <code>RESEARCH_PLAN.md</code> and <code>PROCESS_LEDGER.md</code> unlocked.</span>${btn('Start Stage 2 tree', 'lcStartFromStage1', 'arrow', 'primary small', q.id)}</div></div>`;
}

function updateRevisionBanner() {
  const revEl = $('#revision');
  if (revEl) revEl.textContent = edited ? 'Unsaved edits' : `Saved locally · revision ${q.version}`;
  if ($('#gaps')) $('#gaps').innerHTML = edited ? '<p class="smalltxt">Save revision to evaluate Stage 1 readiness gate.</p>' : renderGapsBox();
}

async function saveStudyDraft() {
  if (!edited || !q) return;
  const updated = await waiting('Saving Stage 1 revision…', () =>
    api('save-question', { id: q.id, version: q.version, fields: q, venues: q.venues }),
  );
  if (!updated) return;
  const wasCleared = q.choice && !updated.choice;
  q = updated;
  edited = false;
  updateRevisionBanner();
  if (wasCleared) say('Upstream fields changed; re-confirm Stage 1 decision.');
  const h1 = $('h1');
  if (h1) h1.textContent = q.project || 'Untitled study';
}

async function leaveDraft() {
  if (!q) return true;
  await saveStudyDraft();
  if (edited) return false;
  q = null;
  return true;
}

window.addEventListener('beforeunload', (e) => {
  if (edited) {
    e.preventDefault();
    e.returnValue = '';
  }
});

Object.assign(actions, {
  showSaved: () => go('saved'),
  allQ: () => go('studies'),
  newQ: () => openNewQuestionModal(''),
  fromPair: async (id) => {
    if ($('#planText') && typeof persistSavedNote === 'function') await persistSavedNote();
    openNewQuestionModal(id);
  },
  createQ: async (id) => {
    q = await waiting('Creating Stage 1 record…', () =>
      api('new-question', { project: $('#project').value, lead: $('#lead').value, source: id }),
    );
    closeBox();
    await sync();
    current = 'studies';
    history.replaceState(null, '', '#studies');
    step = 0;
    edited = false;
    renderStudyDraft();
  },
  openQ: async (id) => {
    q = await waiting('Opening Stage 1 record…', () => api('get-question', { id }));
    step = 0;
    edited = false;
    renderStudyDraft();
  },
  saveQ: saveStudyDraft,
  step: async (id) => {
    await saveStudyDraft();
    step = +id;
    renderStudyDraft();
  },
  addVenue: (id) => {
    const name = id === '' || id === 'share' ? '' : venueCounts[+id];
    if (name && q.venues.some((v) => v.name === name)) throw Error('That venue is already listed.');
    q.venues.push({
      name,
      role: id === 'share' ? 'share' : 'candidate',
      medium: id === 'share' ? 'Code or data' : 'Journal article',
    });
    edited = true;
    renderStudyDraft();
    const el = $$('.venue').at(-1);
    el?.scrollIntoView({ block: 'nearest' });
    $('input', el)?.focus();
  },
  removeVenue: (id) => {
    q.venues.splice(+id, 1);
    edited = true;
    renderStudyDraft();
  },
  literature: async () => {
    const f = $('#litFile')?.files?.[0];
    if (!f) throw Error('Select an RIS, CSV, or TSV export first.');
    await saveStudyDraft();
    const prevChoice = q.choice;
    const text = await f.text();
    q = await waiting('Deduplicating & tallying venues…', () =>
      api('literature', { id: q.id, version: q.version, data: text }),
    );
    renderStudyDraft();
    if (prevChoice && !q.choice) say('Bibliography counts updated; re-confirm Stage 1 decision.');
  },
  export: async () => {
    await saveStudyDraft();
    exported = await waiting('Verifying Stage 1 readiness & formatting Markdown artifacts…', () =>
      api('export', { id: q.id, version: q.version }),
    );
    show(
      `Stage 1 Export Bundle · Revision ${q.version}`,
      `<p>Download the verified Stage 1 study artifacts below.</p>${renderGapsBox()}<div class="stack">${Object.keys(
        exported.docs,
      )
        .map((n) => btn(n, 'getExport', 'download', 'soft', n))
        .join('')}</div>`,
      true,
    );
  },
  getExport: (n) => download(n, exported.docs[n], n.endsWith('.json') ? 'application/json' : 'text/markdown'),
});
