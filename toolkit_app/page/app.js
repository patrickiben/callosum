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
  meadowStop = null,
  timer,
  busy = false,
  researchMode = false,
  pendingBackup = null;
const prefKey = 'callosum-prefs-v1-' + location.pathname.split('/').slice(0, -1).join('/');
function loadPrefs() {
  try {
    const p = JSON.parse(localStorage.getItem(prefKey) || '{}');
    researchMode = !!p.researchMode;
    if (p.dark === true) document.body.classList.add('dark');
  } catch {}
}
function savePrefs() {
  try {
    localStorage.setItem(prefKey, JSON.stringify({ researchMode, dark: document.body.classList.contains('dark') }));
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
    sun: 'M12 4V2m0 20v-2m8-8h2M2 12h2m13.7-5.7 1.4-1.4M4.9 19.1l1.4-1.4m11.4 1.4 1.4 1.4M4.9 4.9l1.4 1.4M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0',
  };
const ico = (name, size = 16) =>
  `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[name]}"/></svg>`;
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
    ib('Switch light or dark appearance', 'theme', document.body.classList.contains('dark') ? 'sun' : 'moon') +
    ib('Help & how it works', 'help', 'help');
}
function stopMeadowAmbient() {
  if (meadowStop) {
    meadowStop();
    meadowStop = null;
  }
}
function mountMeadowAmbient() {
  stopMeadowAmbient();
  const c = $('#meadowAmbient');
  if (!c) return;
  const ctx = c.getContext('2d');
  const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let raf = 0,
    w = 0,
    h = 0;
  let seed = 7331;
  const rnd = () => (seed = (Math.imul(1664525, seed) + 1013904223) >>> 0) / 4294967296;
  const clouds = [
    { bx: 0.24, by: 0.34, rx: 0.38, light: [164, 140, 244], dark: [112, 74, 210], la: 0.09, da: 0.12, sp: 0.00007, ph: 0.5 },
    { bx: 0.76, by: 0.36, rx: 0.36, light: [72, 192, 164], dark: [44, 138, 170], la: 0.08, da: 0.1, sp: 0.00008, ph: 2.3 },
    { bx: 0.5, by: 0.72, rx: 0.36, light: [244, 178, 128], dark: [148, 76, 144], la: 0.08, da: 0.08, sp: 0.00006, ph: 4.1 },
  ];
  const motes = Array.from({ length: 34 }, (_, i) => ({
    x: rnd(),
    y: rnd(),
    r: 1.2 + rnd() * 1.9,
    sp: 0.00018 + rnd() * 0.00018,
    ph: rnd() * Math.PI * 2,
    col: ['#f4be4f', '#f08fb3', '#6aaee8', '#9e8cf5', '#58b691'][i % 5],
  }));
  function resize() {
    const dpr = Math.min(2, devicePixelRatio || 1);
    w = innerWidth;
    h = innerHeight;
    c.width = w * dpr;
    c.height = h * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  function frame(t) {
    const dark = document.body.classList.contains('dark');
    ctx.clearRect(0, 0, w, h);
    for (const cl of clouds) {
      const x = (cl.bx + Math.sin(t * cl.sp + cl.ph) * 0.03) * w;
      const y = (cl.by + Math.cos(t * cl.sp * 0.8 + cl.ph) * 0.025) * h;
      const rad = cl.rx * Math.max(w, h);
      const [r, g, b] = dark ? cl.dark : cl.light;
      const a = dark ? cl.da : cl.la;
      const grad = ctx.createRadialGradient(x, y, 0, x, y, rad);
      grad.addColorStop(0, `rgba(${r},${g},${b},${a})`);
      grad.addColorStop(1, `rgba(${r},${g},${b},0)`);
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, w, h);
    }
    for (const m of motes) {
      const mx = (m.x + Math.sin(t * m.sp + m.ph) * 0.014) * w;
      const my = (m.y + Math.cos(t * m.sp * 0.8 + m.ph) * 0.018) * h;
      const pulse = 0.55 + 0.45 * Math.sin(t * 0.001 + m.ph);
      if (dark) {
        const gg = ctx.createRadialGradient(mx, my, 0, mx, my, m.r * 5.2);
        gg.addColorStop(0, m.col);
        gg.addColorStop(1, 'rgba(18,23,40,0)');
        ctx.globalAlpha = 0.2 * pulse;
        ctx.fillStyle = gg;
        ctx.beginPath();
        ctx.arc(mx, my, m.r * 5.2, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = (dark ? 0.5 : 0.34) * pulse;
      ctx.fillStyle = m.col;
      ctx.beginPath();
      ctx.arc(mx, my, m.r, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
    if (!reduced) raf = requestAnimationFrame(frame);
  }
  resize();
  frame(0);
  const onResize = () => {
    resize();
    if (reduced) frame(0);
  };
  window.addEventListener('resize', onResize);
  meadowStop = () => {
    cancelAnimationFrame(raf);
    window.removeEventListener('resize', onResize);
  };
}
function view(screen, title, html, cls = '') {
  current = screen;
  nav();
  stopMeadowAmbient();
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
function art(side = 'left') {
  const petalBloom = (cx, cy, r, n, fill, core = '#ffd166') => {
    let out = '';
    for (let i = 0; i < n; i++) {
      const a = (i * 360) / n;
      out += `<ellipse cx="${cx}" cy="${cy - r * 0.82}" rx="${(r * 0.46).toFixed(1)}" ry="${(r * 0.84).toFixed(1)}" fill="${fill}" opacity="0.92" transform="rotate(${a} ${cx} ${cy})"/>`;
    }
    return out + `<circle cx="${cx}" cy="${cy}" r="${(r * 0.42).toFixed(1)}" fill="${core}"/>`;
  };
  if (side === 'right') {
    return `<svg class="art" viewBox="0 0 380 360" aria-hidden="true">
      <g opacity="0.22" stroke="#63bfa8" stroke-width="1" fill="none">
        <path d="M128 118 Q196 154 252 132 T344 196"/>
        <circle cx="128" cy="118" r="2.5" fill="#63bfa8"/>
        <circle cx="252" cy="132" r="2.5" fill="#b098f5"/>
      </g>
      <!-- Graceful stems, leaves & colorful wildflowers -->
      <g class="meadow-stem">
        <path d="M294 358 Q282 252 252 162" fill="none" stroke="#4ca88e" stroke-width="2.2" stroke-linecap="round"/>
        <path d="M276 286 Q244 268 232 282 Q252 296 276 286Z" fill="#5ec2a4" opacity="0.82"/>
        <path d="M268 242 Q302 222 316 236 Q292 252 268 242Z" fill="#4ca88e" opacity="0.82"/>
        ${petalBloom(252, 162, 17, 7, '#f18cb2', '#ffd166')}
      </g>
      <g class="meadow-stem alt">
        <path d="M332 358 Q336 268 318 196" fill="none" stroke="#58b691" stroke-width="2" stroke-linecap="round"/>
        <path d="M326 276 Q356 262 362 276 Q344 288 326 276Z" fill="#70c9a8" opacity="0.8"/>
        <!-- Lavender bud spike -->
        <ellipse cx="316" cy="196" rx="5.5" ry="8.5" fill="#a894f6" transform="rotate(-14 316 196)"/>
        <ellipse cx="324" cy="206" rx="5.2" ry="8" fill="#b9a7fa" transform="rotate(16 324 206)"/>
        <ellipse cx="315" cy="216" rx="5.5" ry="8" fill="#9c86f2" transform="rotate(-18 315 216)"/>
        <ellipse cx="326" cy="224" rx="5" ry="7.5" fill="#c2b2fc" transform="rotate(18 326 224)"/>
        <ellipse cx="319" cy="184" rx="4.5" ry="7" fill="#c2b2fc"/>
      </g>
      <g class="meadow-stem">
        <path d="M214 358 Q210 296 196 244" fill="none" stroke="#53ad8c" stroke-width="1.9" stroke-linecap="round"/>
        <path d="M208 312 Q180 300 174 312 Q192 324 208 312Z" fill="#68c29f" opacity="0.82"/>
        ${petalBloom(196, 244, 14, 8, '#f5ad4e', '#fff0b3')}
      </g>
      <g class="meadow-stem alt">
        <path d="M356 358 Q358 308 348 268" fill="none" stroke="#58b691" stroke-width="1.7" stroke-linecap="round"/>
        ${petalBloom(348, 268, 10, 5, '#76b9f0', '#ffe38a')}
      </g>
      <!-- Friendly golden bumblebee with dotted flight trail -->
      <path d="M188 122 Q232 100 264 136 Q284 158 304 168" fill="none" stroke="#f4be4f" stroke-width="1.3" stroke-dasharray="3 4" opacity="0.65"/>
      <g transform="translate(274 126) rotate(-14)"><g class="meadow-critter">
        <ellipse cx="-2" cy="-10" rx="7.5" ry="4.5" fill="#d8f2ff" opacity="0.82" transform="rotate(-24 -2 -10)"/>
        <ellipse cx="5" cy="-10" rx="6.5" ry="4" fill="#eef9ff" opacity="0.78" transform="rotate(18 5 -10)"/>
        <ellipse cx="0" cy="0" rx="12" ry="8.5" fill="#f7c948"/>
        <path d="M-4 -8 Q-2 0 -4 8 M2 -8.2 Q4 0 2 8.2" stroke="#2c2942" stroke-width="2.7" fill="none" stroke-linecap="round"/>
        <circle cx="-8.5" cy="-1.5" r="1.4" fill="#2c2942"/>
        <path d="M-9.5 2 Q-7.5 3.8 -5.5 2.2" stroke="#2c2942" stroke-width="1.1" fill="none" stroke-linecap="round"/>
        <path d="M-10 -6 Q-13 -11 -15 -10 M-7 -7 Q-9 -12 -11 -12" stroke="#2c2942" stroke-width="1.1" fill="none" stroke-linecap="round"/>
      </g></g>
      <!-- Delicate teal dragonfly hovering near top -->
      <g transform="translate(174 96) rotate(12)"><g class="meadow-critter alt">
        <ellipse cx="-11" cy="-5" rx="14" ry="3.4" fill="#89e5ec" opacity="0.76" transform="rotate(-18 -11 -5)"/>
        <ellipse cx="11" cy="-5" rx="14" ry="3.4" fill="#89e5ec" opacity="0.76" transform="rotate(18 11 -5)"/>
        <ellipse cx="-9" cy="1" rx="11" ry="2.6" fill="#b4f0f5" opacity="0.64" transform="rotate(10 -9 1)"/>
        <ellipse cx="9" cy="1" rx="11" ry="2.6" fill="#b4f0f5" opacity="0.64" transform="rotate(-10 9 1)"/>
        <line x1="0" y1="-6" x2="0" y2="20" stroke="#36b9af" stroke-width="2.6" stroke-linecap="round"/>
        <circle cx="0" cy="-7" r="3.4" fill="#2aa89f"/>
      </g></g>
      <!-- Cozy smiling garden snail on lower clover leaf -->
      <g transform="translate(248 334)">
        <path d="M-18 8 Q0 12 22 8 Q26 2 18 0 Q6 2 -14 2 Q-20 4 -18 8Z" fill="#7ec4a5"/>
        <circle cx="2" cy="-2" r="11" fill="#e59a64"/>
        <path d="M2 -2 m-6 0 a6 6 0 1 1 11 2 a4 4 0 1 1 -7 -1 a2 2 0 1 1 3 0" fill="none" stroke="#9e592d" stroke-width="1.5" stroke-linecap="round"/>
        <path d="M18 1 L22 -7 M15 1 L17 -7" stroke="#5ba385" stroke-width="1.3" stroke-linecap="round"/>
        <circle cx="22" cy="-7" r="1.4" fill="#2c2942"/>
        <circle cx="17" cy="-7" r="1.4" fill="#2c2942"/>
      </g>
    </svg>`;
  }
  return `<svg class="art" viewBox="0 0 380 360" aria-hidden="true">
    <g opacity="0.22" stroke="#8f80e6" stroke-width="1" fill="none">
      <path d="M36 178 Q112 126 174 152 T262 114"/>
      <circle cx="174" cy="152" r="2.5" fill="#8f80e6"/>
      <circle cx="262" cy="114" r="2.5" fill="#f07c6e"/>
    </g>
    <!-- Left meadow wildflowers -->
    <g class="meadow-stem">
      <path d="M84 358 Q96 254 128 158" fill="none" stroke="#4ca88e" stroke-width="2.2" stroke-linecap="round"/>
      <path d="M104 282 Q138 264 152 278 Q128 294 104 282Z" fill="#5ec2a4" opacity="0.82"/>
      <path d="M110 232 Q74 214 62 228 Q84 244 110 232Z" fill="#4ca88e" opacity="0.82"/>
      ${petalBloom(128, 158, 18, 5, '#ef7a6d', '#ffd166')}
    </g>
    <g class="meadow-stem alt">
      <path d="M46 358 Q48 274 66 204" fill="none" stroke="#58b691" stroke-width="2" stroke-linecap="round"/>
      <path d="M56 278 Q24 266 20 280 Q38 290 56 278Z" fill="#70c9a8" opacity="0.8"/>
      ${petalBloom(66, 204, 16, 6, '#a995f5', '#ffe082')}
    </g>
    <g class="meadow-stem">
      <path d="M168 358 Q174 294 188 242" fill="none" stroke="#53ad8c" stroke-width="1.9" stroke-linecap="round"/>
      <path d="M174 304 Q204 290 210 304 Q192 316 174 304Z" fill="#68c29f" opacity="0.82"/>
      ${petalBloom(188, 242, 12, 5, '#6cb4ee', '#ffe38a')}
      ${petalBloom(208, 260, 8.5, 5, '#8ac6f5', '#ffe38a')}
    </g>
    <g class="meadow-stem alt">
      <path d="M126 358 Q130 310 140 278" fill="none" stroke="#58b691" stroke-width="1.7" stroke-linecap="round"/>
      ${petalBloom(140, 278, 10, 5, '#f5c14e', '#fff3c4')}
    </g>
    <!-- Friendly monarch butterfly fluttering gently -->
    <g transform="translate(182 106) rotate(14)"><g class="meadow-critter">
      <path d="M-2 -2 C-24 -22 -34 -2 -18 8 C-26 18 -10 26 -2 10Z" fill="#f28b50"/>
      <path d="M2 -2 C24 -22 34 -2 18 8 C26 18 10 26 2 10Z" fill="#f59f5b"/>
      <path d="M-4 0 C-16 -12 -22 -1 -12 5Z M4 0 C16 -12 22 -1 12 5Z" fill="#ffd166" opacity="0.88"/>
      <circle cx="-18" cy="-4" r="1.5" fill="#fff7e6"/>
      <circle cx="18" cy="-4" r="1.5" fill="#fff7e6"/>
      <ellipse cx="0" cy="4" rx="2.3" ry="10.5" fill="#2c2440"/>
      <path d="M-1 -6 Q-6 -14 -10 -12 M1 -6 Q6 -14 10 -12" stroke="#2c2440" stroke-width="1.2" fill="none" stroke-linecap="round"/>
    </g></g>
    <!-- Cheerful spotted ladybug resting on leaf -->
    <g transform="translate(128 278) rotate(-18)">
      <ellipse cx="0" cy="0" rx="8.5" ry="7" fill="#e65757"/>
      <circle cx="7.5" cy="0" r="3.4" fill="#26283d"/>
      <line x1="-8" y1="0" x2="5" y2="0" stroke="#26283d" stroke-width="1.1"/>
      <circle cx="-2.5" cy="-3" r="1.4" fill="#26283d"/>
      <circle cx="2" cy="-2.6" r="1.3" fill="#26283d"/>
      <circle cx="-2.5" cy="3" r="1.4" fill="#26283d"/>
      <circle cx="2" cy="2.6" r="1.3" fill="#26283d"/>
      <path d="M10 -2 L13 -4 M10 2 L13 4" stroke="#26283d" stroke-width="1" stroke-linecap="round"/>
    </g>
    <!-- Friendly little green caterpillar peeking on lower left -->
    <g transform="translate(86 336)">
      <circle cx="-16" cy="4" r="4.5" fill="#77cf8e"/>
      <circle cx="-9" cy="1" r="5" fill="#63c27f"/>
      <circle cx="-1" cy="2" r="5.2" fill="#77cf8e"/>
      <circle cx="7" cy="0" r="5.6" fill="#5cb878"/>
      <circle cx="9.2" cy="-1.2" r="1.2" fill="#23263a"/>
      <path d="M7.5 1.8 Q9.5 3.3 11.2 1.8" stroke="#23263a" stroke-width="1" fill="none" stroke-linecap="round"/>
      <path d="M8 -5 L10 -10 M5 -5 L5 -10" stroke="#4ea068" stroke-width="1.1" stroke-linecap="round"/>
    </g>
  </svg>`;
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
  const dockHtml = ready
    ? `${btn('Compare maps', 'run', 'explore', 'primary')}
       ${btn('Swap', 'swap', 'swap')}
       <span class="dock-divider" aria-hidden="true"></span>
       ${btn('Make a map', 'create', 'plus', '', picks[0] ? '1' : '0')}
       ${btn('Import', 'import', 'upload')}
       ${btn('Try the example', 'example', 'play')}`
    : `${btn('Make a map', 'create', 'plus', 'primary', picks[0] ? '1' : '0')}
       ${btn('Import maps or notes', 'import', 'upload')}
       <span class="dock-divider" aria-hidden="true"></span>
       ${btn('Try the example', 'example', 'play')}
       ${btn('What is a map?', 'help', 'help')}`;
  view(
    'explore',
    'Explore',
    `<canvas id="meadowAmbient" aria-hidden="true"></canvas>
    <div class="intro"><div class="over">Explore</div><h1>Find common ground</h1><p>Put two maps side by side to spot shared interests and new ideas.</p></div>
    <div class="stage dotted"><div class="leftart">${art('left')}</div><div class="rightart">${art('right')}</div><div class="pairpick">${picker(0)}<img width="44" height="44" alt="and" src="/icon.svg">${picker(1)}</div>
    <div class="row center"><div class="dock" role="toolbar" aria-label="Workspace actions">${dockHtml}</div></div>
    <p class="truth">100% private in your browser · Maya &amp; Leo’s example is fictional</p></div>`,
    'welcome',
  );
  mountMeadowAmbient();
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
    savePrefs();
    nav();
    if ($('#meadowAmbient')) mountMeadowAmbient();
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
      `<p>Everything stays right in your browser — nothing is uploaded anywhere.</p><p>${location.protocol === 'file:' ? 'Stored locally in this browser profile — export a backup to keep an extra copy.' : 'Demo mode resets on reload — download the offline file to keep your maps.'}</p>
      <div class="prefbox"><h3>Workspace backup &amp; restore</h3><p>Verified backup of your maps, saved ideas, and drafts (${esc(summary)}).</p>
      <div class="row">${btn('Download backup', 'backupWorkspace', 'download', 'soft')}</div>
      <label style="margin:12px 0 4px">Restore from backup (.json)<input type="file" id="restoreFile" accept=".json"></label>
      <div id="restorePreview"></div></div>
      <div class="prefbox"><h3>Optional · Research mode</h3><p>Shows the Research tab for planning a formal study and checking venues.</p>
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
    if (b.dataset.go) {
      if (b.classList.contains('brand') && result) {
        if (!(await leaveDraft())) return;
        closeBox();
        result = null;
        if (typeof study !== 'undefined') {
          study = null;
          mathFocus = null;
        }
        history.replaceState(null, '', '#explore');
        start();
        main.focus({ preventScroll: true });
      } else {
        await go(b.dataset.go);
      }
    } else await actions[b.dataset.act](b.dataset.id, b);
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
