'use strict';
let q = null,
  step = 0,
  edited = false,
  exported,
  counts = [];
const steps = ['Starting point', 'Audience & outlets', 'Precise question', 'Decision'];
const prompts = {
  project: ['Study name', 'A working title is fine.'],
  lead: [
    'What might you investigate?',
    'Start with an observation, puzzle or tension. This question can change.',
  ],
  origin: [
    'What prompted this idea?',
    'Include the strongest competing explanation and the source you would check.',
  ],
  search: [
    'Where have you looked?',
    'Record databases, dates, search strings and limits so someone else could repeat the search.',
  ],
  control: [
    'What remains open?',
    'Name known work your search should have found. Did it? What is the closest existing result?',
  ],
  conflict: [
    'Could the work overlap?',
    'Check related manuscripts, prior releases and restrictions on simultaneous submissions.',
  ],
  route: ['How would you submit?', 'Article type, format, submission system, timing, cost and backup route.'],
  release: [
    'How else will people get the answer?',
    'Who will see it, in what form and when? Consider preprints, code, data, community summaries and restrictions.',
  ],
  shape: [
    'How do these choices change the work?',
    'State which comparison, evidence, methods and presentation each audience will need.',
  ],
  question: [
    'What exact question will the study answer?',
    'Specify units, conditions, comparison and time. A theory project can state a precise claim and domain.',
  ],
  estimand: [
    'What exactly is the target?',
    'The estimand is the quantity you want to learn. Specify the population, outcome, contrast, time, summary and treatment of events that change interpretation. For a proof, give the precise proposition and assumptions.',
  ],
  stakes: [
    'Who needs the answer, and why care?',
    'Name the person or group, the decision they face, and what would change their mind.',
  ],
  outcomes: [
    'What changes for each possible answer?',
    'Explain the consequences of a positive, negative or inconclusive finding.',
  ],
  done: ['What would count as done?', 'Set a concrete standard of precision, evidence or proof.'],
  dead: [
    'What would make you stop or rethink?',
    'An impossible data requirement, counterexample or failed test can be decisive.',
  ],
  feasible: ['What does this require?', 'Data or materials, skills, permissions, people, time and cost.'],
  obligations: [
    'What must the methods and manuscript deliver?',
    'Turn each venue rule and target into a design choice, check and place to report it.',
  ],
  risk: ['What could overturn this plan?', 'Choose the least costly check that could change the decision.'],
  author: ['Who made the decision?', 'Name or initials.'],
  decision: [
    'Why this decision and why now?',
    'Record what was known, including whether measurements or results had already been seen.',
  ],
};
const fields = (names) =>
  names
    .split(' ')
    .map((k) => {
      const [name, help] = prompts[k];
      return `<label>${name}<small>${help}</small>${['project', 'author'].includes(k) ? `<input data-field="${k}" maxlength="200" value="${esc(q[k])}">` : `<textarea data-field="${k}" rows="3" maxlength="32000">${esc(q[k])}</textarea>`}</label>`;
    })
    .join('');
function studies() {
  q = null;
  edited = false;
  view(
    'research',
    'Research',
    head(
      'Research',
      'Research questions',
      state.questions.length ? btn('Start a question', 'newQ', 'plus', 'primary') : '',
    ) +
      (state.questions.length
        ? `<p>Refine the question, decide who needs the answer and choose where to share it.</p>`
        : '') +
      (state.questions.length
        ? `<div class="grid">${state.questions.map((r) => `<section class="panel card"><div class="between">${key({ start: 'Ready to start', park: 'Parked', drop: 'Dropped' }[r.choice] || 'Draft', 'a')}<small>Revision ${r.version}</small></div><h2>${esc(r.project || 'Untitled study')}</h2><p>${esc(r.question || r.lead)}</p><div class="row">${btn('Open draft', 'openQ', 'research', 'soft', r.id)}</div></section>`).join('')}</div>`
        : `<div class="empty panel"><h2>What would you like to find out?</h2><p>Pick a saved idea or begin with a question of your own. Decide who needs the answer and where to share it before you settle on a method.</p>${btn('Start a question', 'newQ', 'plus', 'primary')} ${btn('See saved ideas', 'showSaved', 'saved', 'plain')}</div>`),
  );
}
function newQ(id) {
  const c = pin(id);
  show(
    'Start a research question',
    `<form>${c ? `<p>From your saved idea · ${esc(pairName(c))}</p>` : ''}<label>Working title<input id="project" maxlength="200" value="${esc(c ? pairName(c) : '')}" autofocus></label><label>What might you investigate?<textarea id="lead" rows="4" placeholder="Your first version can be rough.">${esc(c?.note || '')}</textarea></label>${formEnd('Create draft', 'createQ', id)}</form>`,
  );
}
const formats = [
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
const roles = [
  ['candidate', 'Considering'],
  ['target', 'Primary manuscript'],
  ['alternative', 'Alternative'],
  ['share', 'Also share here'],
];
function comparison() {
  if (!q.venues.length) return '';
  return `<div class="tablewrap" role="region" tabindex="0" aria-label="Compare outlets"><table><caption>Audience and publication choices</caption><thead><tr><th>Destination</th><th>Audience and fit</th><th>Access and constraints</th><th>Effect on the work</th></tr></thead><tbody>
 ${q.venues.map((v, i) => `<tr><td><strong>${esc(v.name || 'Outlet ' + (i + 1))}</strong><br>${esc(v.medium || formats[0])}<br>${esc(roles.find((x) => x[0] === v.role)?.[1])}</td><td>${esc(v.audience || 'Open')}<br>${esc(v.fit)}</td><td>${esc(v.access || 'Open')}<br>${esc(v.barrier || (v.rule && v.date && v.source ? 'Policy recorded ' + v.date : 'Policy not recorded'))}</td><td>${esc(v.implication || 'Open')}</td></tr>`).join('')}</tbody></table></div>`;
}
function venue(v, i) {
  const item = (k, label, type = 'text') =>
    `<label>${label}${type === 'area' ? `<textarea rows="2" data-v="${k}">${esc(v[k])}</textarea>` : `<input type="${type}" data-v="${k}" value="${esc(v[k])}">`}</label>`;
  return `<section class="venue" data-venue="${i}"><div class="between"><h3>Outlet ${i + 1}</h3>${btn('Remove', 'removeVenue', 'close', 'plain small', i)}</div><div class="stack">${item('name', 'Outlet or channel')}<label>Role<select data-v="role">${options(roles, v.role)}</select></label></div>
 <div class="stack"><label>What will you share?<select data-v="medium">${options(
   formats.map((s) => [s, s]),
   v.medium || formats[0],
 )}</select></label>${item('fit', 'Why this option?')}</div>
 ${item('audience', 'Who reads it and what fits?', 'area')}${item('rule', 'Which article, preprint or data rules apply?', 'area')}
 <div class="stack">${item('source', 'Official guidance URL', 'url')}${item('date', 'Date checked', 'date')}</div>
 <div class="stack">${item('access', 'Cost, access, rights and timing', 'area')}${item('barrier', 'Blocking issue, if any · clear when resolved', 'area')}</div>
 ${item('implication', 'How does this change the design or reporting?', 'area')}
 <details><summary>Optional policy file fingerprint</summary><p>Choose a saved copy of the instructions. Only the SHA-256 fingerprint is recorded. Keep the file alongside your project.</p><label>Local policy file<input type="file" data-policy="${i}"></label><p class="path" id="hash${i}">${esc(v.snapshot)}</p></details></section>`;
}
function outlets() {
  counts = [];
  return `<h2>Where does the answer belong?</h2><p>Compare journals or other manuscript outlets. Select one primary destination, then consider how to reach people who will never read the paper.</p>
 <details ${q.counts.length ? 'open' : ''}><summary>Find potential journals in your reading list</summary><p>Import an RIS, CSV or TSV search export with a journal column. Counts are per file, deduplicated by DOI or, when absent, title. Frequency alone says little about suitability.</p><label>Search export<input type="file" id="litFile" accept=".csv,.tsv,.ris,.txt"></label>${btn('Count journals', 'literature', 'list', 'soft')}
 ${q.counts.map((c) => `<p>${c.date} · ${c.rows} records · ${c.duplicates} repeats · ${c.skipped} skipped</p><div class="checks">${c.journals.map((j) => btn(j.name + ' (' + j.count + ')', 'addVenue', 'plus', 'linebtn', counts.push(j.name) - 1)).join('')}</div>`).join('')}</details>
 <details><summary>Which formats fit my audience?</summary><p>For a methods audience, consider a paper and a reproducible example. To reach practitioners, compare a full report with a short decision guide. For community partners, plan a plain-language summary or a workshop where people can challenge the interpretation.</p><p>Check the official instructions, recent articles, deadlines, costs, preprint rules and permissions for every route. Record policy dates. The author chooses the outlet.</p></details>
 <div id="comparison">${comparison()}</div>${q.venues.map(venue).join('')}<div class="row">${btn('Add journal or outlet', 'addVenue', 'plus', 'soft')}${btn('Add dissemination channel', 'addVenue', 'share', '', 'share')}</div>
 ${fields('route release conflict shape')}`;
}
function draft() {
  const content = [
    () =>
      `<h2>Start with the puzzle</h2>${q.source ? `<p>From Saved · ${esc(pin(q.source) ? pairName(pin(q.source)) : 'original idea removed')}</p>` : ''}${fields('project lead origin search control')}`,
    outlets,
    () =>
      `<h2>Pin down the target and the stakes</h2><div class="tip"><strong>Design context · ${esc(q.venues.find((v) => v.role === 'target')?.name || 'Choose a primary outlet in Audience & outlets')}</strong><p>${esc(q.shape || 'Agree on the audience and dissemination route before finalizing the question.')}</p>${q.venues
        .filter((v) => ['target', 'share'].includes(v.role))
        .map(
          (v) =>
            `<p><strong>${esc(v.name)}</strong> · ${esc(v.implication || 'Design consequences open')}</p>`,
        )
        .join(
          '',
        )}</div>${fields('question estimand')}<details><summary>Estimand, estimator and estimate</summary><p>Suppose a library is testing longer opening hours. The target might be the difference in average weekly visits per resident over 12 weeks under longer versus usual hours, including nonvisitors. The estimator is how you calculate it from observations. The estimate is the value you obtain.</p></details>${fields('stakes outcomes done dead')}`,
    () => `<h2>Decide what happens next</h2><div class="tip"><strong>${esc(q.question || 'Final question open')}</strong><p>${esc(q.estimand || 'Target open')}</p><p>${esc(q.stakes || 'Reader stakes open')}</p></div>${fields('feasible obligations risk')}<label>Decision<select data-field="choice">${options(
      [
        ['', 'Undecided'],
        ['start', 'Start work on methods'],
        ['park', 'Park for later'],
        ['drop', 'Stop here'],
      ],
      q.choice,
    )}</select></label>${fields('author decision')}
 <p>Save a version after making your choice. If the plan changes later, confirm the decision again. A completed record creates a research plan. The author still reviews scientific fit.</p><div id="gaps"></div>`,
  ];
  view(
    'research',
    q.project || 'Research draft',
    `<div class="between">${btn('All studies', 'allQ', 'back', 'plain')}<span class="smalltxt" id="revision" role="status"></span></div>${head('Question', q.project || 'Untitled study', btn('Save draft', 'saveQ', 'tick') + btn('Export', 'export', 'download', 'soft'))}
 <div class="steps">${steps.map((name, i) => `<button class="${i === step ? 'active' : ''}" data-act="step" data-id="${i}" ${i === step ? 'aria-current="step"' : ''}><span>${i + 1}</span>${name}</button>`).join('')}</div><section class="sheet panel" id="sheet">${content[step]()}</section>
 <div class="between">${step ? btn('Back', 'step', 'back', '', step - 1) : '<span></span>'}${step === 3 ? btn('Save & export', 'export', 'download', 'primary') : btn('Save & continue', 'step', 'arrow', 'primary', step + 1)}</div>`,
    'study',
  );
  $('#sheet').oninput = (e) => {
    const t = e.target;
    if (t.type === 'file') return;
    if (t.dataset.field) q[t.dataset.field] = t.value;
    else if (t.dataset.v) {
      const i = +t.closest('[data-venue]').dataset.venue;
      q.venues[i][t.dataset.v] = t.value;
      if (t.dataset.v === 'role' && t.value === 'target')
        q.venues.forEach((v, j) => {
          if (i !== j && v.role === 'target') {
            v.role = 'alternative';
            $(`[data-venue="${j}"] [data-v="role"]`).value = 'alternative';
          }
        });
    } else return;
    if (t.dataset.v) $('#comparison').innerHTML = comparison();
    edited = true;
    rev();
  };
  $$('[data-policy]').forEach(
    (t) =>
      (t.onchange = async () => {
        try {
          const f = t.files[0];
          if (!f) return;
          const hash = [...new Uint8Array(await crypto.subtle.digest('SHA-256', await f.arrayBuffer()))]
            .map((b) => b.toString(16).padStart(2, '0'))
            .join('');
          if (!t.isConnected) return;
          q.venues[+t.dataset.policy].snapshot = hash;
          $('#hash' + t.dataset.policy).textContent = hash;
          edited = true;
          rev();
        } catch (e) {
          fail(e);
        }
      }),
  );
  rev();
}
function rev() {
  $('#revision').textContent = edited ? 'Unsaved changes' : 'Saved locally · revision ' + q.version;
  if ($('#gaps')) $('#gaps').innerHTML = edited ? '<p>Save to check readiness.</p>' : gaps();
}
function gaps() {
  return q.missing.length
    ? `<div class="warn"><strong>Before you start</strong><p>${esc(q.missing.join(' · '))}</p></div>`
    : '<p class="tip">The research plan is available with this export.</p>';
}
async function saveDraft() {
  if (!edited || !q) return;
  const updated = await waiting('Saving your draft…', () =>
    api('save-question', { id: q.id, version: q.version, fields: q, venues: q.venues }),
  );
  if (!updated) return;
  const reset = q.choice && !updated.choice;
  q = updated;
  edited = false;
  rev();
  if (reset) say('The plan changed. Review the decision again.');
  $('h1').textContent = q.project || 'Untitled study';
}
async function leaveDraft() {
  if (!q) return true;
  await saveDraft();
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
  allQ: () => go('research'),
  newQ: () => newQ(''),
  fromPair: async (id) => {
    if ($('#planText')) await savePlan();
    newQ(id);
  },
  createQ: async (id) => {
    q = await api('new-question', { project: $('#project').value, lead: $('#lead').value, source: id });
    closeBox();
    step = 0;
    edited = false;
    draft();
  },
  openQ: async (id) => {
    q = await api('get-question', { id });
    step = 0;
    edited = false;
    draft();
  },
  saveQ: saveDraft,
  step: async (id) => {
    await saveDraft();
    step = +id;
    draft();
  },
  addVenue: (id) => {
    const name = id === '' || id === 'share' ? '' : counts[+id];
    if (name && q.venues.some((v) => v.name === name)) throw Error('Already on your list.');
    q.venues.push({
      name,
      role: id === 'share' ? 'share' : 'candidate',
      medium: id === 'share' ? 'Community brief' : 'Journal article',
    });
    edited = true;
    draft();
    const el = $$('.venue').at(-1);
    el.scrollIntoView();
    $('input', el).focus();
  },
  removeVenue: (id) => {
    q.venues.splice(+id, 1);
    edited = true;
    draft();
  },
  literature: async () => {
    const f = $('#litFile').files[0];
    if (!f) throw Error('Choose an RIS, CSV or TSV export first.');
    await saveDraft();
    const was = q.choice;
    q = await api('literature', { id: q.id, version: q.version, data: await f.text() });
    draft();
    if (was && !q.choice) say('Reading list changed. Review your decision again.');
  },
  export: async () => {
    await saveDraft();
    exported = await api('export', { id: q.id, version: q.version });
    show(
      'Exported revision ' + q.version,
      `<p>Download the records you want to keep.</p>${gaps()}<div class="stack">${Object.keys(
        exported.docs,
      )
        .map((n) => btn(n, 'getExport', 'download', '', n))
        .join(
          '',
        )}</div>`,
    );
  },
  getExport: (n) => download(n, exported.docs[n], n.endsWith('.json') ? 'application/json' : 'text/markdown'),
});
