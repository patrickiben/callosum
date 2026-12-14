'use strict';
const $ = (s, base = document) => base.querySelector(s),
  $$ = (s, base = document) => [...base.querySelectorAll(s)];
const esc = (x) =>
  String(x ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const main = $('#main'),
  modal = $('#modal');
let state,
  current = 'explore',
  picks = ['', ''],
  result,
  work = null,
  timer,
  busy = false,
  researchMode = false,
  pendingBackup = null;
const prefKey = 'callosum-prefs-v1-' + location.pathname.split('/').slice(0, -1).join('/');
function loadPrefs() {
  try {
    const p = JSON.parse(localStorage.getItem(prefKey) || '{}');
    researchMode = !!p.researchMode;
  } catch {}
}
function savePrefs() {
  try {
    localStorage.setItem(prefKey, JSON.stringify({ researchMode }));
  } catch {}
}
const researchEnabled = () => researchMode || (state?.questions?.length || 0) > 0;
const actions = {},
  icons = {
    explore: 'M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0 M15.5 8.5l-2 5-5 2 2-5z',
    maps: 'M9 6a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0M3 18a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0M16 18a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0M7 15l3-6m3 0 4 6m-9 3h8',
    research: 'M4 4h5q3 0 3 3 0-3 3-3h5v15h-5q-3 0-3 2 0-2-3-2H4zM12 7v13',
    saved: 'M6 21V5q0-2 2-2h8q2 0 2 2v16l-6-4z',
    plus: 'M12 5v14M5 12h14',
    minus: 'M5 12h14',
    close: 'M6 6l12 12M6 18 18 6',
    arrow: 'M4 12h16m-7-7 7 7-7 7',
    back: 'M20 12H4m7-7-7 7 7 7',
    help: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M9.5 9a2.5 2.5 0 1 1 4 2c-1 .7-1.5 1-1.5 2.2M12 16.7v.1',
    laptop: 'M4 16V5h16v11zM2 19h20',
    tick: 'M4 12l5 5L20 6',
    upload: 'M12 15V3m-5 5 5-5 5 5M4 15v5h16v-5',
    download: 'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
    file: 'M5 3h9l5 5v13H5zM14 3v6h5M9 13h6M9 17h5',
    focus: 'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5M10 12a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
    swap: 'M4 8h16l-4-4M20 16H4l4 4',
    layers: 'M3 8l9-5 9 5-9 5zM3 12l9 5 9-5m-18 4 9 5 9-5',
    folder: 'M3 6q0-2 2-2h5l3 3h8v12H3z',
    edit: 'M5 15 16 4l4 4-11 11-5 1zM13 7l4 4',
    rotate: 'M4 11a8 8 0 1 1 1 5M4 5v6h6',
    play: 'M7 4v16l13-8z',
    down: 'M6 9l6 6 6-6',
    share: 'M6 6H3v15h14v-4M10 4h10v10M20 4 9 15',
    list: 'M4 6h1m4 0h11M4 12h1m4 0h11M4 18h1m4 0h11',
    graph: 'M3 19h18M6 15v-4m6 4V5m6 10V8',
    moon: 'M20 15A9 9 0 0 1 9 3a9 9 0 1 0 11 12z',
  };
const ico = (name, size = 18) =>
  `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[name]}"/></svg>`;
const btn = (label, act, icon = '', cls = '', id = '', more = '') =>
  `<button type="button" class="${cls}" data-act="${act}" data-id="${esc(id)}" ${more}>${icon ? ico(icon) : ''}${esc(label)}</button>`;
const ib = (label, act, icon, id = '') =>
  btn('', act, icon, 'icon', id, `aria-label="${esc(label)}" title="${esc(label)}"`);
const options = (pairs, sel) =>
  pairs
    .map(
      ([k, v]) =>
        `<option value="${esc(k)}" ${String(sel) === String(k) ? 'selected' : ''}>${esc(v)}</option>`,
    )
    .join('');
const brain = (id) => state.brains.find((b) => b.id === id),
  bname = (id) => brain(id)?.name || state.archived.find((b) => b.id === id)?.name || 'Unavailable map';
const kind = (b) => ({ example: 'Example', linked: 'Read-only folder', local: 'My map' })[b.kind];
const fname = (s) => (s || 'Callosum').replace(/[\\/:*?"<>|]/g, '-').slice(0, 80);
function download(name, text, mime = 'text/plain') {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([text], { type: mime + ';charset=utf-8' }));
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}
function say(msg) {
  clearTimeout(timer);
  $('#status').textContent = msg;
  timer = setTimeout(() => ($('#status').textContent = ''), 4300);
}
function fail(e) {
  console.warn(e.message);
  if (modal.open) {
    const el = $('.err', modal);
    el.textContent = e.message;
    el.scrollIntoView({ block: 'nearest' });
    return;
  }
  say(e.message);
}
function show(title, html, wide = false) {
  modal.className = wide ? 'wide' : '';
  modal.innerHTML = `<div class="between"><h2 id="mt" tabindex="-1">${esc(title)}</h2>${ib('Close', 'close', 'close')}</div><div class="err" role="alert"></div>${html}`;
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
  const f = $('[autofocus]', modal) || $('#mt', modal);
  f?.focus({ preventScroll: true });
}
// Keep the dialog’s controls reachable even when the host skips buttons on Tab.
modal.addEventListener('keydown', (e) => {
  if (e.key !== 'Tab' || !modal.open || e.altKey || e.metaKey || e.ctrlKey || e.defaultPrevented) return;
  const focusable = [
    ...modal.querySelectorAll('button,a[href],input,select,textarea,summary,[tabindex]'),
  ].filter(
    (el) =>
      !el.matches(':disabled,[hidden]') &&
      !el.closest('[inert]') &&
      el.tabIndex >= 0 &&
      el.getClientRects().length &&
      getComputedStyle(el).visibility !== 'hidden',
  );
  if (!focusable.length) return;
  const pos = focusable.indexOf(document.activeElement);
  const index =
    pos < 0
      ? e.shiftKey
        ? focusable.length - 1
        : 0
      : (pos + (e.shiftKey ? -1 : 1) + focusable.length) % focusable.length;
  e.preventDefault();
  focusable[index].focus();
});

function closeBox() {
  modal.close();
}
modal.addEventListener('close', () => {
  if (!modal.open) {
    modal.oninput = null;
    modal.replaceChildren();
    importNotes = null;
    suggestions = null;
    editing = null;
    readyNotes = null;
    draftMap = null;
    pendingBackup = null;
  }
});
function api(name, data = {}) {
  return window.callosum.request(name, data);
}
async function waiting(label, fn) {
  if (busy) return;
  busy = true;
  $('#working').textContent = label;
  $('#wait').hidden = false;
  main.inert = true;
  $('header').inert = true;
  if (modal.open) modal.setAttribute('aria-busy', 'true');
  try {
    return await fn();
  } finally {
    $('#wait').hidden = true;
    main.inert = false;
    $('header').inert = false;
    modal.removeAttribute('aria-busy');
    busy = false;
  }
}
function nav() {
  const tabs = [
    ['explore', 'Explore'],
    ['maps', 'My maps'],
    ['saved', 'Saved'],
    ...(researchEnabled() ? [['research', 'Research']] : []),
  ];
  $('#nav').innerHTML = tabs
    .map(
      ([k, l]) =>
        `<a href="#${k}" data-go="${k}" ${k === current ? 'aria-current="page"' : ''}>${ico(k)}${l}${k === 'saved' && state.saved.length ? `<span class="counter">${state.saved.length}</span>` : ''}</a>`,
    )
    .join('');
  $('#tools').innerHTML =
    btn('On this device', 'privacy', 'laptop', 'plain subtle local') +
    ib('Switch light or dark appearance', 'theme', 'moon') +
    ib('Help & how it works', 'help', 'help');
}
function view(screen, title, html, cls = '') {
  current = screen;
  nav();
  if (work) {
    work.destroy();
    work = null;
  }
  document.title = title + ' · Callosum';
  main.className = cls;
  main.innerHTML = html;
  window.scrollTo(0, 0);
}
async function sync() {
  state = await api('state');
  nav();
}
async function go(k) {
  if (!['maps', 'saved', 'research', 'explore'].includes(k)) k = 'explore';
  if (k === 'research' && !researchMode) {
    researchMode = true;
    savePrefs();
  }
  if (!(await leaveDraft())) return;
  closeBox();
  await sync();
  history.replaceState(null, '', '#' + k);
  ({
    maps: library,
    saved: savedView,
    research: studies,
    explore: () => (result ? compareView() : start()),
  })[k]();
  main.focus({ preventScroll: true });
}
function art() {
  const pts = [
    [46, 87],
    [86, 31],
    [129, 76],
    [93, 162],
    [192, 37],
    [220, 127],
    [174, 197],
    [265, 214],
    [313, 150],
    [281, 62],
    [366, 84],
    [397, 189],
    [429, 132],
    [335, 239],
    [366, 289],
    [214, 288],
    [108, 258],
    [60, 331],
    [315, 336],
    [20, 218],
  ];
  const edges = [
    [0, 1],
    [0, 2],
    [0, 3],
    [1, 2],
    [2, 3],
    [2, 4],
    [4, 5],
    [2, 5],
    [3, 5],
    [3, 6],
    [5, 6],
    [5, 7],
    [5, 8],
    [6, 7],
    [7, 8],
    [8, 9],
    [8, 10],
    [8, 11],
    [11, 12],
    [10, 12],
    [7, 13],
    [11, 13],
    [13, 14],
    [7, 15],
    [15, 16],
    [16, 17],
    [15, 18],
    [6, 16],
    [3, 19],
    [19, 16],
    [14, 18],
  ];
  return `<svg class="art" viewBox="0 0 480 370" aria-hidden="true">${edges.map(([a, b]) => `<line x1="${pts[a][0]}" y1="${pts[a][1]}" x2="${pts[b][0]}" y2="${pts[b][1]}"/>`).join('')}${pts.map(([x, y], i) => `<circle cx="${x}" cy="${y}" r="${[2, 5, 6, 8, 13].includes(i) ? 8 : 4}"/>`).join('')}</svg>`;
}
function picker(i) {
  const b = brain(picks[i]),
    label = i ? 'Second map' : 'First map';
  return `<div class="slot s${i}"><div class="row"><span class="dot"></span><strong>${label}</strong></div>${
    b
      ? `<h3>${esc(b.name)}</h3><p>${b.count} topics · ${kind(b)}</p><div class="row">${btn('Change', 'pick', 'swap', 'small', i)}${btn('Open map', 'map', '', 'plain small', b.id)}</div>`
      : `<button class="choose" data-act="pick" data-id="${i}">${ico('plus', 24)} Choose a map</button><span class="subtle">${i ? 'Another person, group or idea' : 'Your interests, notes or skills'}</span>`
  }</div>`;
}
function start() {
  result = null;
  if (typeof study !== 'undefined') {
    study = null;
    mathFocus = null;
  }
  picks = picks.map((id) => (brain(id)?.available ? id : ''));
  if (!picks[0] && !picks[1] && state.last.length === 2 && state.last.every((id) => brain(id)?.available))
    picks = [...state.last];
  const ready = picks.every(Boolean);
  view(
    'explore',
    'Explore',
    `<div class="intro"><div class="over">Explore</div><h1>Find common ground</h1><p>Put two maps side by side to spot shared interests and ideas to try together.</p></div>
 <div class="stage dotted"><div class="leftart">${art()}</div><div class="rightart">${art()}</div><div class="pairpick">${picker(0)}<img width="51" height="51" alt="and" src="/icon.svg">${picker(1)}</div>
 <div class="row center">${ready ? btn('Compare maps', 'run', 'explore', 'primary big') + btn('Swap', 'swap', 'swap', 'plain') : btn('Make a map', 'create', 'plus', 'primary big', picks[0] ? '1' : '0') + btn('Import maps or notes', 'import', 'upload', 'big')}</div></div>
 <div class="try"><div class="badge">${ico('maps', 24)}</div><div><h3>See how it works</h3><p>Explore Maya and Leo’s fictional maps. See how a hike connects to a photo project.</p></div>${btn('Try the example', 'example', 'play', 'soft')}</div>
 <div class="row center">${btn('What is a map?', 'help', 'help', 'plain subtle')}</div>`,
    'welcome',
  );
}
function pickSlot(i) {
  show(
    i ? 'Choose the second map' : 'Choose the first map',
    `<p>Each map belongs to one person, group or project.</p><div class="stack">${state.brains
      .filter((b) => b.available && b.id !== picks[1 - i])
      .map((b) =>
        btn(b.name + ' · ' + b.count + ' topics', 'selectMap', 'maps', 'linebtn', b.id, `data-slot="${i}"`),
      )
      .join(
        '',
      )}${btn('Make a new map', 'create', 'plus', 'soft', i)}${btn('Import a map or notes', 'import', 'upload', '', i)}</div>`,
  );
}
Object.assign(actions, {
  close: closeBox,
  pick: (id) => pickSlot(+id),
  selectMap: (id, b) => {
    picks[+b.dataset.slot] = id;
    closeBox();
    start();
  },
  swap: () => {
    picks.reverse();
    start();
  },
  reset: start,
  theme: () => {
    document.body.classList.toggle('dark');
    work?.draw();
  },
  example: async () => {
    const rows = await api('example');
    picks = rows.map((b) => b.id);
    await sync();
    await analyze();
  },
  run: () => analyze(),
  privacy: () => {
    pendingBackup = null;
    const summary = `${state.brains.length} ${state.brains.length === 1 ? 'map' : 'maps'} · ${state.saved.length} saved · ${state.questions.length} ${state.questions.length === 1 ? 'study' : 'studies'}`;
    show(
      'On this device',
      `<p>Callosum compares your maps in this browser. Importing a file makes a copy. Sharing downloads a file for you to check and send.</p><p>${location.protocol === 'file:' ? 'This browser stores your workspace locally, including older versions. Other people with access to this browser profile may be able to read them. Clearing site data or moving the HTML file can make work unavailable.' : 'This demo keeps changes in memory until you reload or close it. Download the offline app before starting a project.'}</p>
      <div class="prefbox"><h3>Workspace backup &amp; restore</h3><p>Save a backup copy of all maps, saved ideas, forecasts and drafts (${esc(summary)}). Callosum verifies the file before restoring, and restoring replaces this workspace.</p>
      <div class="row">${btn('Download backup', 'backupWorkspace', 'download', 'soft')}</div>
      <label style="margin:12px 0 4px">Restore from backup (.json)<input type="file" id="restoreFile" accept=".json"></label>
      <div id="restorePreview"></div></div>
      <div class="prefbox"><h3>Optional · Research mode</h3><p>Adds the Research tab for planning a study question, comparing outlets and exporting your plan.</p>
      <label class="togglechk"><input type="checkbox" id="researchToggle" ${researchEnabled() ? 'checked' : ''} ${state.questions.length ? 'disabled' : ''}><span>Show Research tab in navigation${state.questions.length ? ' (active while study drafts exist)' : ''}</span></label></div>
      <details><summary>Software licenses</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(document.getElementById('licenses').textContent)}</pre></details>`,
    );
    const rt = $('#researchToggle');
    if (rt) {
      rt.onchange = () => {
        researchMode = rt.checked;
        savePrefs();
        nav();
        if (!researchEnabled() && current === 'research') go('explore');
        else if (current === 'saved') savedView();
        say(researchMode ? 'Research mode enabled' : 'Research tab hidden');
      };
    }
    const rf = $('#restoreFile');
    if (rf) {
      rf.onchange = async (e) => {
        pendingBackup = null;
        $('.err', modal).textContent = '';
        $('#restorePreview').innerHTML = '';
        try {
          const f = e.target.files[0];
          if (!f) return;
          if (f.size > 60000000) throw Error('Choose a backup file under 60 MB.');
          const obj = JSON.parse(await f.text());
          if (!e.target.isConnected) return;
          if (obj.format !== 'callosum-workspace/1' || !obj.entries || typeof obj.entries !== 'object' || !obj.sha256)
            throw Error('Choose a valid Callosum workspace backup file.');
          pendingBackup = obj;
          const s = obj.summary || {};
          const detail =
            s.maps != null
              ? `${s.maps} maps · ${s.saved || 0} saved · ${s.questions || 0} studies`
              : `${Object.keys(obj.entries).length} workspace files`;
          $('#restorePreview').innerHTML =
            `<p class="warn">Ready to restore (${esc(detail)}${obj.exported ? ' · ' + esc(obj.exported.slice(0, 10)) : ''}). This replaces your current browser workspace.</p><div class="row">${btn('Replace workspace with backup', 'confirmRestore', 'upload', 'primary')}</div>`;
        } catch (err) {
          fail(err);
        }
      };
    }
  },
  backupWorkspace: async () => {
    const snap = await waiting('Preparing workspace backup…', () => api('__backup'));
    if (!snap) return;
    const exported = new Date().toISOString();
    const out = { ...snap, exported };
    download(`Callosum-workspace-${exported.slice(0, 10)}.callosum-backup.json`, JSON.stringify(out), 'application/json');
    say('Workspace backup downloaded');
  },
  confirmRestore: async () => {
    if (!pendingBackup) throw Error('Choose a backup file first.');
    const backup = pendingBackup;
    const next = await waiting('Restoring workspace backup…', () => api('__restore', backup));
    if (!next) return;
    state = next;
    if (state.questions.length) {
      researchMode = true;
      savePrefs();
    }
    picks = ['', ''];
    result = null;
    study = null;
    closeBox();
    await go('maps');
    say('Workspace restored from backup');
  },
  enableResearch: async (id) => {
    researchMode = true;
    savePrefs();
    nav();
    if (id) await actions.fromPair(id);
    else await go('research');
  },
  help: () =>
    show(
      'How Callosum works',
      `<div class="guide"><h3>1 &nbsp; Make a map</h3><p>A map is a collection of topics and the links you draw between them. Try three things you care about. Paste a list, indent topics to connect them, or use Hiking → Photography. Guided prompts and spreadsheets work too. Open a topic to add a note. Find links suggests mentions already in your text.</p>
 <h3>2 &nbsp; Compare two perspectives</h3><p>Use two maps of your own or exchange a selection of topic names and links with someone else. Shared names are starting points. You can correct a match, look for common neighbors or choose any pair yourself. On larger maps (over 48 topics), pick any topic to explore its nearby connections.</p>
 <h3>3 &nbsp; Decide what to try</h3><p>Save a pair, plan one small step together and download your plan. Need to plan a formal study? Turn on Research mode under On this device.</p>
 <details><summary>Reading a map</summary><p>Purple and teal distinguish the two maps. Gold marks a match. Lines are links; use Show arrows to display link direction. Distance on screen is only for layout. Use the topic lists for a keyboard alternative to clicking the graph. Drag to move around and use the zoom buttons to change scale.</p></details>
 <details><summary>How it works under the hood</summary><p>The graph join identifies matching nodes across maps. Matches you confirm take precedence. Bridges have a common neighbor. Wording uses shared terms (with link names ignored by default in Explore the math). Suggestions fit a model to the existing link pattern. Each pair has a calculation you can inspect. Explore the math to compare the whole maps or focus on one neighborhood and trace what might spread.</p></details></div>`,
    ),
});
document.addEventListener('click', async (e) => {
  const b = e.target.closest('[data-act],[data-go]');
  if (!b) return;
  e.preventDefault();
  if (busy || b.disabled) return;
  try {
    if (b.dataset.go) await go(b.dataset.go);
    else await actions[b.dataset.act](b.dataset.id, b);
  } catch (err) {
    fail(err);
  }
});
document.addEventListener('submit', async (e) => {
  e.preventDefault();
  if (busy) return;
  const b = $('[data-submit]', e.target);
  if (b) b.click();
});
document.addEventListener('DOMContentLoaded', async () => {
  try {
    loadPrefs();
    const hash = location.hash.slice(1);
    await window.callosum.open();
    await go(hash);
  } catch (e) {
    main.innerHTML = `<h1>Couldn’t open Callosum</h1><p>${esc(e.message)}</p><p>Open the downloaded file in a current browser with site storage enabled.</p>`;
  }
});
