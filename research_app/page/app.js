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
  current = 'compare',
  picks = ['', ''],
  result = null,
  work = null,
  ambientStop = null,
  timer,
  busy = false,
  pendingBackup = null,
  pendingTrace = null,
  pendingTraceName = '',
  reproTab = 'verify',
  reproEnv = null,
  reproSelfTests = null,
  reproResult = null,
  reproRunControls = true;

const PALETTES = {
  okabe: {
    label: 'Okabe–Ito (CVD-safe · default)',
    desc: 'Mist Blue · Orchid · Amber — CVD-safe default',
    light: { a: '#005f96', b: '#b84a00', ab: '#842d6e', sender: '#b84a00', neutral: '#6b7285', receiver: '#005f96' },
    dark: { a: '#7ab8ee', b: '#eba752', ab: '#dfa0cc', sender: '#eba752', neutral: '#8e94ab', receiver: '#7ab8ee' },
  },
  ibm: {
    label: 'IBM High-Separation (CVD-safe)',
    desc: 'Periwinkle · Rose · Gold — high contrast on dense graphs',
    light: { a: '#3b4cc0', b: '#b45309', ab: '#b91c5c', sender: '#b45309', neutral: '#6b7285', receiver: '#3b4cc0' },
    dark: { a: '#88aaff', b: '#f4bd4f', ab: '#f487a0', sender: '#f4bd4f', neutral: '#8e94ab', receiver: '#88aaff' },
  },
  mono: {
    label: 'Monochrome Ink & Patterns',
    desc: 'Pure luminance + shapes + dashes — hue-free',
    light: { a: '#12141e', b: '#6b7285', ab: '#3c4254', sender: '#12141e', neutral: '#6b7285', receiver: '#4c5368' },
    dark: { a: '#f2f3f8', b: '#8d93a8', ab: '#c6cbdc', sender: '#f2f3f8', neutral: '#8d93a8', receiver: '#8d93a8' },
  },
  classic: {
    label: 'Classic Slate & Teal',
    desc: 'Navy · Amber · Teal — paired with vertex shapes',
    light: { a: '#1e4b8f', b: '#0b6b5e', ab: '#9a5406', sender: '#c96a08', neutral: '#6b7285', receiver: '#0e7490' },
    dark: { a: '#8ab8ff', b: '#68d8c7', ab: '#f0be6e', sender: '#f0be6e', neutral: '#8e94ab', receiver: '#8ab8ff' },
  },
};

let visualPrefs = {
  palette: 'okabe',
  shapes: true,
  edgePatterns: false,
  quietEdges: false,
  showTags: false,
};

function applyVisualPrefs() {
  if (!PALETTES[visualPrefs.palette]) visualPrefs.palette = 'okabe';
  document.body.dataset.palette = visualPrefs.palette;
  const tc = $('meta[name="theme-color"]');
  if (tc) tc.content = document.body.classList.contains('dark') ? '#101525' : '#fafafa';
}

function getGraphPalette() {
  const dark = document.body.classList.contains('dark');
  const spec = PALETTES[visualPrefs.palette] || PALETTES.okabe;
  const cols = dark ? spec.dark : spec.light;
  return {
    ...cols,
    dark,
    ink: dark ? '#eeedfb' : '#111113',
    paper: dark ? '#101525' : '#fafafa',
    halo: dark ? 'rgba(16, 21, 37, 0.88)' : 'rgba(250, 250, 250, 0.92)',
    edge: dark ? '#586084' : '#8a90a2',
    unmapped: dark ? '#2d334f' : '#cbd5e1',
    shapes: !!visualPrefs.shapes,
    edgePatterns: !!(visualPrefs.edgePatterns || visualPrefs.palette === 'mono'),
    quietEdges: !!visualPrefs.quietEdges,
    mono: visualPrefs.palette === 'mono',
  };
}

function shapeGlyphSvg(role, color = 'currentColor') {
  if (!visualPrefs.shapes) {
    return `<svg class="glyph" width="10" height="10" viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="4.5" fill="${color}"/></svg>`;
  }
  if (role === 'b') {
    return `<svg class="glyph" width="10" height="10" viewBox="0 0 12 12" aria-hidden="true"><rect x="1.8" y="1.8" width="8.4" height="8.4" rx="1.6" fill="${color}"/></svg>`;
  }
  if (role === 'ab') {
    return `<svg class="glyph" width="11" height="11" viewBox="0 0 12 12" aria-hidden="true"><polygon points="6,0.9 11.1,6 6,11.1 0.9,6" fill="${color}"/></svg>`;
  }
  if (role === 'sender') {
    return `<svg class="glyph" width="11" height="11" viewBox="0 0 12 12" aria-hidden="true"><polygon points="6,1.2 11,10.4 1,10.4" fill="${color}"/></svg>`;
  }
  if (role === 'receiver') {
    return `<svg class="glyph" width="11" height="11" viewBox="0 0 12 12" aria-hidden="true"><polygon points="1,1.6 11,1.6 6,10.8" fill="${color}"/></svg>`;
  }
  return `<svg class="glyph" width="10" height="10" viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="4.5" fill="${color}"/></svg>`;
}

const prefKey = 'callosum-research-prefs-v2-' + location.pathname.split('/').slice(0, -1).join('/');
function loadPrefs() {
  try {
    const p = JSON.parse(localStorage.getItem(prefKey) || '{}');
    if (p.dark === false) document.body.classList.remove('dark');
    else document.body.classList.add('dark');
    if (p.palette && PALETTES[p.palette]) visualPrefs.palette = p.palette;
    if (typeof p.shapes === 'boolean') visualPrefs.shapes = p.shapes;
    if (typeof p.edgePatterns === 'boolean') visualPrefs.edgePatterns = p.edgePatterns;
    if (typeof p.quietEdges === 'boolean') visualPrefs.quietEdges = p.quietEdges;
    if (typeof p.showTags === 'boolean') visualPrefs.showTags = p.showTags;
  } catch {}
  applyVisualPrefs();
}
function savePrefs() {
  applyVisualPrefs();
  try {
    localStorage.setItem(
      prefKey,
      JSON.stringify({
        dark: document.body.classList.contains('dark'),
        ...visualPrefs,
      }),
    );
  } catch {}
}

const actions = {},
  icons = {
    compare: 'M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0 M15.5 8.5l-2 5-5 2 2-5z',
    vaults: 'M9 6a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0M3 18a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0M16 18a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0M7 15l3-6m3 0 4 6m-9 3h8',
    blind: 'M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z',
    studies: 'M4 4h5q3 0 3 3 0-3 3-3h5v15h-5q-3 0-3 2 0-2-3-2H4zM12 7v13',
    saved: 'M6 21V5q0-2 2-2h8q2 0 2 2v16l-6-4z',
    lab: 'M9 3h6m-5 0v5l-5 9a2 2 0 0 0 1.7 3h10.6a2 2 0 0 0 1.7-3l-5-9V3',
    diff: 'M6 4v16M6 8h5M18 20V4m0 12h-5',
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
    sun: 'M12 3v2m0 14v2m9-9h-2M5 12H3m15.4-6.4-1.4 1.4M7 17l-1.4 1.4m12.8 0L17 17M7 7 5.6 5.6M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0',
    lock: 'M7 11V8a5 5 0 0 1 10 0v3M5 11h14v10H5z',
    panel: 'M3 5h18v14H3zM15 5v14',
    palette: 'M12 3a9 9 0 1 0 0 18c1.4 0 2.5-1.1 2.5-2.5 0-.6-.2-1.2-.6-1.6-.4-.4-.6-.9-.6-1.4 0-1.4 1.1-2.5 2.5-2.5H17a4 4 0 0 0 4-4c0-3.3-4-6-9-6zM7.5 10.5h.01M10.5 7.5h.01M14.5 7.5h.01M6.5 14.5h.01',
  };

const ico = (name, size = 16) =>
  `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[name] || icons.compare}"/></svg>`;
const btn = (label, act, icon = '', cls = '', id = '', more = '') =>
  `<button type="button" class="${cls}" data-act="${act}" data-id="${esc(id)}" ${more}>${icon ? ico(icon) : ''}${label ? `<span>${esc(label)}</span>` : ''}</button>`;
const ib = (label, act, icon, id = '') =>
  `<button type="button" class="icon" data-act="${act}" data-id="${esc(id)}" aria-label="${esc(label)}" title="${esc(label)}">${ico(icon)}</button>`;
const options = (pairs, sel) =>
  pairs
    .map(([k, v]) => `<option value="${esc(k)}" ${String(sel) === String(k) ? 'selected' : ''}>${esc(v)}</option>`)
    .join('');
const brain = (id) => state?.brains?.find((b) => b.id === id),
  bname = (id) => brain(id)?.name || state?.archived?.find((b) => b.id === id)?.name || 'Unavailable vault';
const kind = (b) =>
  ({ example: 'Fictional benchmark', linked: 'Read-only folder', local: 'Local vault', imported: 'Imported graph' })[b.kind] ||
  'Vault';
const fname = (s) => (s || 'Callosum-Research').replace(/[\\/:*?"<>|]/g, '-').slice(0, 80);
const fmt = (x, d = 4) => (x == null ? '—' : Number(x).toFixed(d));

const escTex = (s) =>
  String(s ?? '—')
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/[\\&%$#_{}~^]/g, (c) => ({
      '\\': '\\textbackslash{}',
      '&': '\\&',
      '%': '\\%',
      $: '\\$',
      '#': '\\#',
      _: '\\_',
      '{': '\\{',
      '}': '\\}',
      '~': '\\textasciitilde{}',
      '^': '\\textasciicircum{}',
    })[c]);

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
  timer = setTimeout(() => ($('#status').textContent = ''), 3200);
}

function fail(e) {
  console.warn(e.message || e);
  const msg = e.message || String(e);
  if (modal.open) {
    const el = $('.err', modal);
    if (el) {
      el.textContent = msg;
      el.scrollIntoView({ block: 'nearest' });
      return;
    }
  }
  say(msg);
}

function show(title, html, wide = false) {
  modal.className = wide ? 'sheet wide' : 'sheet';
  modal.innerHTML = `<div class="between" style="margin-bottom:8px"><h2 id="mt" tabindex="-1">${esc(title)}</h2>${ib('Close', 'close', 'close')}</div><div class="err" role="alert"></div>${html}`;
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
  const f = $('[autofocus]', modal) || $('#mt', modal);
  f?.focus({ preventScroll: true });
}

modal.addEventListener('keydown', (e) => {
  if (e.key !== 'Tab' || !modal.open || e.altKey || e.metaKey || e.ctrlKey || e.defaultPrevented) return;
  const focusable = [...modal.querySelectorAll('button,a[href],input,select,textarea,summary,[tabindex]')].filter(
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
  if (modal.open) modal.close();
}

modal.addEventListener('close', () => {
  if (!modal.open) {
    modal.oninput = null;
    modal.replaceChildren();
    pendingBackup = null;
    pendingTrace = null;
    pendingTraceName = '';
    reproResult = null;
    if (typeof resetVaultTemp === 'function') resetVaultTemp();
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
  const blindOpen = (state?.blind_sessions || []).filter((s) => s.status === 'blinding').length;
  const isDark = document.body.classList.contains('dark');
  const tabs = [
    ['compare', 'Compare', 0],
    ['vaults', 'Vaults', state?.brains?.length || 0],
    ['blind', 'Blind Eval', blindOpen],
    ['saved', 'Saved', state?.saved?.length || 0],
    ['studies', 'Studies', state?.questions?.length || 0],
    ['lifecycle', 'Lifecycle', state?.lifecycle_projects?.length || 0],
  ];
  $('#nav').innerHTML = tabs
    .map(
      ([k, l, cnt]) =>
        `<a href="#${k}" data-go="${k}" ${k === current ? 'aria-current="page"' : ''}>${l}${cnt ? `<span class="counter">${cnt}</span>` : ''}</a>`,
    )
    .join('');
  $('#tools').innerHTML =
    btn('Reproducibility', 'privacy', 'lock', 'top-pill') +
    ib('Graph palette & colorblind options', 'openPalette', 'palette') +
    ib(isDark ? 'Switch to light mode' : 'Switch to dark obsidian mode', 'theme', isDark ? 'sun' : 'moon') +
    ib('Methods & identification limits', 'help', 'help');
}

function stopAmbient() {
  if (ambientStop) {
    ambientStop();
    ambientStop = null;
  }
}

function mountAmbientStage() {
  stopAmbient();
  const c = $('#ambientCanvas');
  if (!c) return;
  const ctx = c.getContext('2d');
  const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let raf = 0,
    w = 0,
    h = 0;

  // Deterministic 50%-intensity Nebula + Chimera Synth atmospheric veil:
  // layered violet/indigo/teal cosmic mist + faint orbital filament ring + soft luminous stars
  let seed = 104729;
  const rnd = () => (seed = (Math.imul(1664525, seed) + 1013904223) >>> 0) / 4294967296;
  const clouds = [
    { bx: 0.34, by: 0.36, rx: 0.42, col: [112, 74, 214], a: 0.22, sp: 0.00009, ph: 0.4 },
    { bx: 0.66, by: 0.40, rx: 0.38, col: [48, 146, 178], a: 0.17, sp: 0.00011, ph: 2.1 },
    { bx: 0.48, by: 0.64, rx: 0.40, col: [148, 74, 152], a: 0.16, sp: 0.00008, ph: 4.0 },
    { bx: 0.52, by: 0.48, rx: 0.30, col: [154, 142, 248], a: 0.14, sp: 0.00013, ph: 5.3 },
  ];
  const stars = Array.from({ length: 110 }, (_, i) => ({
    x: rnd(),
    y: rnd(),
    r: 0.55 + rnd() * 1.15,
    a: 0.18 + rnd() * 0.42,
    ph: rnd() * Math.PI * 2,
    tint: i % 5 === 0 ? '#9be8f7' : i % 3 === 0 ? '#d8caff' : '#eeedfb',
  }));
  const ringPts = Array.from({ length: 180 }, (_, i) => {
    const theta = (i / 180) * Math.PI * 2;
    return { theta, jit: (rnd() - 0.5) * 0.045, len: 6 + rnd() * 14, a: 0.1 + rnd() * 0.18 };
  });
  const motes = Array.from({ length: 14 }, (_, i) => ({
    theta: (i / 14) * Math.PI * 2 + 0.2,
    rad: 0.24 + (i % 3) * 0.075,
    sp: (i % 2 ? 1 : -1) * (0.000028 + (i % 4) * 0.000008),
    role: i % 3 === 0 ? 'ab' : i % 2 === 0 ? 'a' : 'b',
    r: 2.2 + (i % 3) * 0.7,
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
    const pal = getGraphPalette();
    ctx.clearRect(0, 0, w, h);
    const cx = w * 0.5,
      cy = h * 0.49,
      span = Math.min(w, h);

    if (pal.dark) {
      // 1. Soft painterly Nebula mist clouds (~50% intensity)
      for (const cl of clouds) {
        const x = (cl.bx + Math.sin(t * cl.sp + cl.ph) * 0.035) * w;
        const y = (cl.by + Math.cos(t * cl.sp * 0.8 + cl.ph) * 0.03) * h;
        const rad = cl.rx * Math.max(w, h);
        const g = ctx.createRadialGradient(x, y, 0, x, y, rad);
        const [r, gr, b] = cl.col;
        g.addColorStop(0, `rgba(${r},${gr},${b},${cl.a})`);
        g.addColorStop(0.55, `rgba(${r},${gr},${b},${(cl.a * 0.38).toFixed(3)})`);
        g.addColorStop(1, 'rgba(16,21,37,0)');
        ctx.fillStyle = g;
        ctx.fillRect(0, 0, w, h);
      }

      // 2. Delicate Nebula orbital filament ring
      const ringR = span * 0.37;
      ctx.save();
      ctx.strokeStyle = 'rgba(204, 206, 250, 0.22)';
      ctx.lineWidth = 0.8;
      for (const rp of ringPts) {
        const ang = rp.theta + t * 0.000018;
        const rr = ringR * (1 + rp.jit);
        const px = cx + Math.cos(ang) * rr * 1.12;
        const py = cy + Math.sin(ang) * rr * 0.94;
        ctx.globalAlpha = rp.a * (0.65 + 0.35 * Math.sin(ang * 2 + t * 0.0003));
        ctx.beginPath();
        ctx.moveTo(px - Math.sin(ang) * rp.len * 0.5, py + Math.cos(ang) * rp.len * 0.5);
        ctx.lineTo(px + Math.sin(ang) * rp.len * 0.5, py - Math.cos(ang) * rp.len * 0.5);
        ctx.stroke();
      }
      ctx.restore();

      // 3. Pinpoint starlight dust
      for (const s of stars) {
        ctx.globalAlpha = s.a * (0.72 + 0.28 * Math.sin(t * 0.0007 + s.ph));
        ctx.fillStyle = s.tint;
        ctx.beginPath();
        ctx.arc(s.x * w, s.y * h, s.r, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // 4. Calm Chimera-inspired glowing constellation motes & hair-thin links
    const cols = { a: pal.a, b: pal.b, ab: pal.ab };
    const pts = motes.map((m) => {
      const ang = m.theta + t * m.sp;
      return {
        x: cx + Math.cos(ang) * span * m.rad * 1.45,
        y: cy + Math.sin(ang) * span * m.rad * 0.96,
        col: cols[m.role],
        r: m.r,
      };
    });
    ctx.lineWidth = 0.75;
    for (let i = 0; i < pts.length; i++) {
      const a = pts[i],
        b = pts[(i + 1) % pts.length];
      ctx.strokeStyle = pal.dark ? 'rgba(184, 183, 255, 0.16)' : 'rgba(60, 68, 110, 0.09)';
      ctx.globalAlpha = 0.6;
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.quadraticCurveTo(cx, cy, b.x, b.y);
      ctx.stroke();
    }
    for (const p of pts) {
      if (pal.dark) {
        const g = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, p.r * 7.5);
        g.addColorStop(0, p.col);
        g.addColorStop(1, 'rgba(16,21,37,0)');
        ctx.globalAlpha = 0.26;
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r * 7.5, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = pal.dark ? 0.68 : 0.28;
      ctx.fillStyle = p.col;
      ctx.beginPath();
      ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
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
  ambientStop = () => {
    cancelAnimationFrame(raf);
    window.removeEventListener('resize', onResize);
  };
}

function view(screen, title, html, cls = '') {
  current = screen;
  nav();
  stopAmbient();
  if (work) {
    work.destroy();
    work = null;
  }
  document.title = title + ' · Callosum Research';
  main.className = cls;
  main.innerHTML = html;
  window.scrollTo(0, 0);
}

async function sync() {
  state = await api('state');
  nav();
}

async function go(k) {
  if (!['compare', 'vaults', 'blind', 'saved', 'studies', 'lifecycle'].includes(k)) k = 'compare';
  if (typeof leaveDraft === 'function' && !(await leaveDraft())) return;
  closeBox();
  await sync();
  history.replaceState(null, '', '#' + k);
  ({
    compare: () => (result ? compareView() : startCompare()),
    vaults: vaultsLibrary,
    blind: blindView,
    saved: savedView,
    studies: studiesView,
    lifecycle: lifecycleView,
  })[k]();
  main.focus({ preventScroll: true });
}

function pickerSlot(i) {
  const b = brain(picks[i]);
  const role = i ? 'b' : 'a';
  const labelTxt = i ? 'Vault B' : 'Vault A';
  return `<div class="slot s${i}">
    <div class="slot-head">${shapeGlyphSvg(role, `var(--${i ? 'b' : 'p'})`)}<span>${labelTxt}</span></div>
    ${
      b
        ? `<h3>${esc(b.name)}</h3>
           <small>${b.count} ${b.count === 1 ? 'note' : 'notes'} · ${kind(b)}</small>
           <div class="row" style="margin-top:auto">
             ${btn('Change', 'pick', 'swap', 'small', i)}
             ${btn('Audit', 'openDiag', 'lab', 'plain small', b.id)}
             ${btn('Open', 'map', '', 'plain small', b.id)}
           </div>`
        : `<button type="button" class="choose" data-act="pick" data-id="${i}">${ico('plus', 15)}<span>Choose a vault</span></button>
           <small>${i ? 'Second vault or snapshot' : 'Markdown, BibTeX, RIS, or GraphML'}</small>`
    }
  </div>`;
}

function startCompare() {
  result = null;
  if (typeof resetTopologyState === 'function') resetTopologyState();
  picks = picks.map((id) => (brain(id)?.available ? id : ''));
  if (!picks[0] && !picks[1] && state.last.length === 2 && state.last.every((id) => brain(id)?.available)) {
    picks = [...state.last];
  }
  const ready = picks.every(Boolean);
  const dockHtml = ready
    ? `${btn('Compare graphs', 'run', 'compare', 'primary')}
       ${btn('Diff', 'openDiff', 'diff')}
       ${btn('Swap', 'swap', 'swap')}
       <span class="dock-divider" aria-hidden="true"></span>
       ${btn('Import', 'openResearchImport', 'upload')}
       ${btn('Benchmark', 'researchExample', 'play')}`
    : `${btn('Import folder', 'import', 'folder', 'primary')}
       ${btn('BibTeX / RIS / GraphML', 'openResearchImport', 'upload')}
       ${btn('New vault', 'create', 'plus', '', picks[0] ? '1' : '0')}
       <span class="dock-divider" aria-hidden="true"></span>
       ${btn('Try fictional benchmark', 'researchExample', 'play')}`;

  view(
    'compare',
    'Home',
    `<canvas id="ambientCanvas" aria-hidden="true"></canvas>
    <div class="home-stage">
      <div class="intro">
        <div class="hero-brand" aria-hidden="true">
          <img src="/icon.svg" width="30" height="30" alt="" />
          <span class="brand-name">Callosum</span>
          <span class="edition">Research</span>
        </div>
        <h1>Compare two knowledge graphs.</h1>
        <p>Local Markdown, BibTeX, RIS, or GraphML — offline in WebAssembly.</p>
      </div>
      <div class="pairpick">
        ${pickerSlot(0)}
        <div class="pair-mid" aria-hidden="true">⊔</div>
        ${pickerSlot(1)}
      </div>
      <div class="dock" role="toolbar" aria-label="Workspace actions">${dockHtml}</div>
      <div class="tutorial-links" role="group" aria-label="Callosum Research resources (open in a new tab)">
        <a href="https://youtu.be/Dy8dLrSTCYA" target="_blank" rel="noopener noreferrer">Watch on YouTube</a>
        <a href="https://github.com/patrickiben/callosum/blob/main/education/Callosum_Research_Transcript.md" target="_blank" rel="noopener noreferrer">Transcript</a>
        <a href="https://github.com/patrickiben/callosum#callosum-research" target="_blank" rel="noopener noreferrer">GitHub</a>
      </div>
      <p class="truth">100% local · zero network calls · built-in benchmark is fictional</p>
    </div>`,
    'welcome',
  );
  mountAmbientStage();
}

function pickSlotModal(i) {
  const other = picks[1 - i];
  const avail = state.brains.filter((b) => b.available && b.id !== other);
  show(
    i ? 'Select Vault B' : 'Select Vault A',
    avail.length
      ? `<div class="stack">${avail
          .map(
            (b) =>
              `<button type="button" class="row-item" data-act="chooseVault" data-id="${i}:${b.id}">
                <div class="row-top"><strong>${esc(b.name)}</strong><span class="row-metric">${b.count} notes</span></div>
                <div class="row-sub"><span>${esc(kind(b))}</span></div>
              </button>`,
          )
          .join('')}</div>
         <div class="row pad">${btn('Import BibTeX / RIS / GraphML', 'openResearchImport', 'upload', 'soft small')}${btn('Import Markdown folder', 'import', 'folder', 'plain small', i)}${btn('New vault', 'create', 'plus', 'plain small', i)}</div>`
      : `<p>No other vaults are loaded in this workspace yet.</p>
         <div class="row pad">${btn('Try fictional benchmark', 'researchExample', 'play', 'primary')}${btn('Import BibTeX / RIS / GraphML', 'openResearchImport', 'upload', 'soft')}${btn('Import Markdown folder', 'import', 'folder', '', i)}</div>`,
  );
}

function renderPaletteModal() {
  const dark = document.body.classList.contains('dark');
  const cards = Object.entries(PALETTES)
    .map(([pid, spec]) => {
      const cols = dark ? spec.dark : spec.light;
      const isOn = visualPrefs.palette === pid;
      return `<button type="button" class="swatch-btn ${isOn ? 'active' : ''}" data-act="setPalette" data-id="${pid}" aria-pressed="${isOn}">
        <div class="between" style="width:100%">
          <strong>${esc(spec.label)}</strong>
          <span class="swatch-dots">
            ${shapeGlyphSvg('a', cols.a)}
            ${shapeGlyphSvg('ab', cols.ab)}
            ${shapeGlyphSvg('b', cols.b)}
          </span>
        </div>
        <small>${esc(spec.desc)}</small>
      </button>`;
    })
    .join('');

  show(
    'Palette & Perceptual Encoding',
    `<p class="one-line">Colorblind-safe palettes with geometric shapes and edge patterns.</p>
    <div class="swatch-grid">${cards}</div>
    <div class="miniStat">
      <strong>Non-color encodings</strong>
      <label class="togglechk" style="display:flex;margin-top:8px">
        <input type="checkbox" id="prefShapes" ${visualPrefs.shapes ? 'checked' : ''}>
        <span><strong>Geometric shapes</strong> — ● Vault A · ◆ Glued · ■ Vault B · ▲▼ Spillover</span>
      </label>
      <label class="togglechk" style="display:flex;margin-top:8px">
        <input type="checkbox" id="prefEdgePatterns" ${visualPrefs.edgePatterns || visualPrefs.palette === 'mono' ? 'checked' : ''} ${visualPrefs.palette === 'mono' ? 'disabled' : ''}>
        <span><strong>Edge patterns</strong> — Solid A · dashed B · dotted cross-vault${visualPrefs.palette === 'mono' ? ' (locked on)' : ''}</span>
      </label>
      <label class="togglechk" style="display:flex;margin-top:8px">
        <input type="checkbox" id="prefQuietEdges" ${visualPrefs.quietEdges ? 'checked' : ''}>
        <span><strong>Quiet edges</strong> — Dim non-hovered edges on large graphs</span>
      </label>
    </div>
    <div class="row end pad">${btn(dark ? 'Switch to light paper' : 'Switch to nebula dark', 'theme', dark ? 'sun' : 'moon', 'soft small')}${btn('Done', 'close', 'tick', 'primary small')}</div>`,
    true,
  );

  $('#prefShapes').onchange = (e) => {
    visualPrefs.shapes = e.target.checked;
    savePrefs();
    if (typeof refreshPlotHead === 'function') refreshPlotHead();
    work?.draw();
    renderPaletteModal();
  };
  const ep = $('#prefEdgePatterns');
  if (ep && !ep.disabled) {
    ep.onchange = (e) => {
      visualPrefs.edgePatterns = e.target.checked;
      savePrefs();
      work?.draw();
    };
  }
  $('#prefQuietEdges').onchange = (e) => {
    visualPrefs.quietEdges = e.target.checked;
    savePrefs();
    work?.draw();
    const qb = $('[data-act="toggleQuietEdges"]');
    if (qb) {
      qb.setAttribute('aria-pressed', String(visualPrefs.quietEdges));
      qb.innerHTML = `<span>${visualPrefs.quietEdges ? 'Quiet: on' : 'Quiet edges'}</span>`;
    }
  };
}

async function exportCapsuleDownload(filename, payload) {
  const cap = await waiting('Packaging self-contained .repro.json capsule…', () => api('export-capsule', payload));
  if (!cap) return;
  download(filename, JSON.stringify(cap, null, 2) + '\n', 'application/json');
  say('Capsule (.repro.json) downloaded — contains full note text; keep private if notes are confidential.');
}

function renderReproScopeTable(res) {
  const statusTag = (st) => {
    const labels = {
      established: '✓ ESTABLISHED',
      failed: '✕ FAILED',
      drifted: '✕ CODE DRIFTED',
      out_of_scope: '— OUT OF SCOPE',
    };
    const cls = st === 'established' ? 'delta-pos' : st === 'failed' || st === 'drifted' ? 'delta-neg' : 'subtle';
    return `<span class="mono ${cls}" style="white-space:nowrap">${labels[st] || esc(st).toUpperCase()}</span>`;
  };
  const rows = (res.scope_table || [])
    .map((r) => `<tr><th>${esc(r.scope)}</th><td>${statusTag(r.status)}</td><td>${esc(r.meaning)}</td></tr>`)
    .join('');
  const nc = res.negative_controls;
  const ncHtml = nc
    ? `<details><summary>Negative-control challenge details (${nc.caught}/${nc.total} corruptions caught)</summary>
        <ul>${nc.checks
          .map(
            (c) =>
              `<li><strong>${esc(c.label)}</strong>: <span class="mono ${c.caught ? 'delta-pos' : 'delta-neg'}">${c.caught ? '✓ CAUGHT' : '✕ MISSED'}</span> — ${esc(c.detail)}</li>`,
          )
          .join('')}</ul>
      </details>`
    : '';
  const isCap = res.mode === 'capsule';
  const headline = res.fully_reproduced
    ? isCap
      ? 'REPRODUCED FROM SCRATCH — clean-sandbox re-execution matched recorded output bit-for-bit'
      : 'WORKSPACE TRACE REPRODUCED — inputs, pair marks, code lock & re-executed output match'
    : 'EVIDENCE HOLD — reproduction incomplete or failed; preserve original files for investigation';
  return `<div class="rp-next ${res.fully_reproduced ? '' : 'rp-hold'}" style="margin-top:12px">
      <h3>${headline}</h3>
      <p class="smalltxt mono">Mode: ${esc(res.mode)} · Kind: ${esc(res.kind)} · Written: ${esc(res.written || '—')}</p>
      <p class="smalltxt mono">Recorded result SHA-256: ${esc((res.recorded_result_sha256 || res.result_sha256 || '—').slice(0, 24))}… · Recomputed: ${esc((res.recomputed_result_sha256 || 'not computed').slice(0, 24))}${res.recomputed_result_sha256 ? '…' : ''}</p>
      <div class="tablewrap"><table>
        <thead><tr><th>Scope (Tree of Life standard)</th><th>Verdict</th><th>Exact boundary</th></tr></thead>
        <tbody>${rows}</tbody>
      </table></div>
      ${res.findings?.length ? `<ul style="margin:6px 0 0">${res.findings.map((f) => `<li>${esc(f)}</li>`).join('')}</ul>` : ''}
      ${ncHtml}
      ${
        isCap && res.inputs_hold
          ? `<div class="row" style="margin-top:10px">
              ${btn('Import capsule vaults into workspace', 'importCapsuleVaults', 'upload', 'soft small')}
              ${btn('Download PLAN.json inventory', 'downloadCapsulePlan', 'download', 'small')}
            </div>`
          : ''
      }
      ${
        isCap
          ? `<p class="smalltxt mono" style="margin-top:8px">Offline CLI: python3 -IB verification/reproduce_capsule.py "${esc(pendingTraceName || 'study.repro.json')}" --extract-clean ./clean-inputs</p>`
          : ''
      }
    </div>`;
}

async function renderReproModal() {
  const hosted = location.protocol !== 'file:';
  const summary = `${state.brains.length} ${state.brains.length === 1 ? 'vault' : 'vaults'} · ${state.saved.length} saved · ${(state.blind_sessions || []).length} blind · ${state.questions.length} ${state.questions.length === 1 ? 'study' : 'studies'}`;
  if (reproTab === 'env' && !reproEnv) {
    reproEnv = await api('repro-env');
  }

  // Tree of Life Cycle 4-step progress state
  const held = Boolean(reproResult && !reproResult.fully_reproduced);
  const phase = reproResult?.fully_reproduced ? 4 : pendingTrace ? 2 : reproSelfTests?.all_passed ? 1 : 0;
  const stepper = `<ol class="rp-steps">${['Plan & Lock', 'Retain', 'Controls', 'Reconstruct']
    .map(
      (lbl, i) =>
        `<li class="${held ? '' : i < phase ? 'done' : i === phase ? 'here' : ''}"><span>${!held && i < phase ? '✓' : i + 1}</span>${lbl}</li>`,
    )
    .join('')}</ol>`;

  let body = '';
  if (reproTab === 'verify') {
    body = `${stepper}
      <section class="rp-next ${held ? 'rp-hold' : ''}">
        <h3>${
          held
            ? 'Evidence hold · preserve this version'
            : reproResult?.fully_reproduced
              ? 'Clean-sandbox reconstruction confirmed'
              : 'Can someone reconstruct your result from scratch?'
        }</h3>
        <p>${
          held
            ? 'A digest, code lock, or clean re-run failed — inspect the ledger below.'
            : 'Unpack primary inputs in a clean sandbox and verify outputs bit-for-bit.'
        }</p>
        <label>Select capsule (<code>.repro.json</code>) or hash-only trace (<code>.trace.json</code>)
          <input type="file" id="traceVerifyFile" accept=".json,application/json">
        </label>
        ${pendingTraceName ? `<p class="smalltxt mono">Loaded: ${esc(pendingTraceName)}</p>` : ''}
        <label class="togglechk" style="display:flex;margin:6px 0 10px">
          <input type="checkbox" id="reproControlsChk" ${reproRunControls ? 'checked' : ''}>
          <span>Challenge with 3 negative controls (missing, flipped, tampered)</span>
        </label>
        <div class="row">${btn('Re-execute from scratch & verify', 'runTraceCheck', 'tick', 'primary small')}</div>
      </section>
      <div id="traceCheckOut">${reproResult ? renderReproScopeTable(reproResult) : ''}</div>
      <details>
        <summary>Privacy: what goes inside .repro.json vs .trace.json?</summary>
        <p><strong>.repro.json capsule (private archive):</strong> embeds the complete raw Markdown bytes of the selected vaults so any clean browser or offline CLI can re-run from scratch. <strong>Do not share or publish a capsule built from private research notes.</strong></p>
        <p><strong>.trace.json manifest (hash-only):</strong> stores filenames, SHA-256 digests, code lock, and result hash — <strong>zero note text</strong>.</p>
      </details>
      <details>
        <summary>Why original files matter (Tree of Life witness example)</summary>
        <p>Imagine two blocks with 30 and 32 metres of shade. Another file lists 31 and 31. Checking only the total misses the changed records.</p>
        <div id="rpToy"></div>
        ${btn('Try a changed input', 'rpToy', 'swap', 'soft small')}
      </details>`;
  } else if (reproTab === 'env') {
    const env = reproEnv;
    const mods = env ? Object.entries(env.modules || {}) : [];
    const stHtml = reproSelfTests
      ? `<div class="tip" style="margin-top:12px">
          <strong>Live deterministic self-tests: ${reproSelfTests.passed_count} / ${reproSelfTests.total_count} suites passed (${esc(reproSelfTests.checked_at)})</strong>
          <div class="tablewrap"><table>
            <thead><tr><th>Suite</th><th>Result</th><th>Exact invariants verified</th></tr></thead>
            <tbody>${reproSelfTests.checks
              .map(
                (c) =>
                  `<tr><th>${esc(c.name)}</th><td class="mono ${c.passed ? 'delta-pos' : 'delta-neg'}" style="white-space:nowrap">${c.passed ? '✓ PASS' : '✕ FAIL'}</td><td>${esc(c.detail)}</td></tr>`,
              )
              .join('')}</tbody>
          </table></div>
        </div>`
      : '';
    body = `<div class="kpi-grid" style="grid-template-columns:repeat(auto-fit,minmax(165px,1fr))">
        <div class="kpi"><small>Runtime</small><strong>${esc(env?.runtime || '—')}</strong></div>
        <div class="kpi"><small>Python</small><strong>${esc(env?.python_version || '—')}</strong></div>
        <div class="kpi"><small>Locked modules</small><strong>${env?.module_count ?? '—'}</strong></div>
        <div class="kpi"><small>Code bundle SHA-256</small><strong title="${esc(env?.code_bundle_sha256 || '')}">${esc((env?.code_bundle_sha256 || '').slice(0, 12))}…</strong></div>
      </div>
      <div class="row">
        ${btn('Run live deterministic self-tests', 'runLiveSelfTests', 'lab', 'primary small')}
        ${btn('Download ENVIRONMENT.json lockfile', 'downloadEnvLock', 'download', 'soft small')}
      </div>
      ${stHtml}
      <details>
        <summary>Executable code &amp; pre-run rules lock (${mods.length} SHA-256 digests)</summary>
        <div class="tablewrap"><table>
          <thead><tr><th>Embedded source file</th><th>SHA-256 digest</th></tr></thead>
          <tbody>${mods.map(([k, v]) => `<tr><th class="mono">${esc(k)}</th><td class="mono">${esc(v)}</td></tr>`).join('')}</tbody>
        </table></div>
      </details>`;
  } else {
    body = `<div class="reading">
        <strong>Local storage &amp; privacy</strong>
        <p>${
          hosted
            ? 'Hosted demo · in-memory only · download standalone file for offline use.'
            : 'Offline WebAssembly · 100% local IndexedDB · export backups separately.'
        }</p>
      </div>
      <div class="miniStat">
        <strong>SHA-256 verified workspace backup (${esc(summary)})</strong>
        <p class="smalltxt">Vaults, marks, blind sessions, studies &amp; lifecycle trees (keep private).</p>
        <div class="row" style="margin-top:8px">${btn('Download backup', 'backupWorkspace', 'download', 'soft small')}</div>
        <label style="margin-top:10px">Restore from backup (.json)<input type="file" id="restoreFile" accept=".json,application/json"></label>
        <div class="row">${btn('Verify & restore backup', 'confirmRestore', 'upload', 'small')}</div>
      </div>`;
  }

  show(
    'Reproducibility',
    `<div class="pills">
      ${btn('Verify & Reproduce', 'setReproTab', '', reproTab === 'verify' ? 'active' : '', 'verify', `aria-pressed="${reproTab === 'verify'}"`)}
      ${btn('Code Lock & Self-Tests', 'setReproTab', '', reproTab === 'env' ? 'active' : '', 'env', `aria-pressed="${reproTab === 'env'}"`)}
      ${btn('Privacy & Backup', 'setReproTab', '', reproTab === 'backup' ? 'active' : '', 'backup', `aria-pressed="${reproTab === 'backup'}"`)}
    </div>
    <div style="margin-top:10px">${body}</div>
    <div class="row end pad">${btn('Software notices', 'licenses', 'file', 'plain small')}${btn('Close', 'close', '', 'primary small')}</div>`,
    true,
  );

  const rf = $('#restoreFile');
  if (rf) {
    rf.onchange = async (e) => {
      const f = e.target.files?.[0];
      pendingBackup = f ? await f.text() : null;
    };
  }
  const tf = $('#traceVerifyFile');
  if (tf) {
    tf.onchange = async (e) => {
      const f = e.target.files?.[0];
      pendingTrace = f ? await f.text() : null;
      pendingTraceName = f ? f.name : '';
      reproResult = null;
    };
  }
  const rc = $('#reproControlsChk');
  if (rc) {
    rc.onchange = (e) => (reproRunControls = e.target.checked);
  }
}

Object.assign(actions, {
  close: closeBox,
  goHome: async () => {
    if (typeof leaveDraft === 'function' && !(await leaveDraft())) return;
    closeBox();
    result = null;
    if (typeof resetTopologyState === 'function') resetTopologyState();
    if (typeof activeBlind !== 'undefined') activeBlind = null;
    if (typeof openID !== 'undefined') {
      openID = '';
      activeMap = null;
    }
    if (typeof q !== 'undefined') {
      q = null;
      edited = false;
    }
    if (typeof activeProject !== 'undefined') activeProject = null;
    await sync();
    history.replaceState(null, '', '#compare');
    startCompare();
    main.focus({ preventScroll: true });
  },
  reset: startCompare,
  pick: (id) => pickSlotModal(+id),
  chooseVault: (raw) => {
    const [slotIdx, bid] = String(raw).split(':');
    picks[+slotIdx] = bid;
    closeBox();
    startCompare();
  },
  swap: () => {
    picks.reverse();
    startCompare();
  },
  theme: () => {
    document.body.classList.toggle('dark');
    savePrefs();
    nav();
    if (typeof refreshPlotHead === 'function') refreshPlotHead();
    if ($('#ambientCanvas')) mountAmbientStage();
    work?.draw();
  },
  openPalette: () => renderPaletteModal(),
  setPalette: (pid) => {
    if (!PALETTES[pid]) return;
    visualPrefs.palette = pid;
    savePrefs();
    if (typeof refreshPlotHead === 'function') refreshPlotHead();
    if ($('#ambientCanvas')) mountAmbientStage();
    work?.draw();
    renderPaletteModal();
  },
  toggleQuietEdges: () => {
    visualPrefs.quietEdges = !visualPrefs.quietEdges;
    savePrefs();
    work?.draw();
    const b = $('[data-act="toggleQuietEdges"]');
    if (b) {
      b.setAttribute('aria-pressed', String(visualPrefs.quietEdges));
      b.innerHTML = `<span>${visualPrefs.quietEdges ? 'Quiet: on' : 'Quiet edges'}</span>`;
    }
  },
  researchExample: async () => {
    closeBox();
    const rows = await waiting('Building fictional benchmark vaults…', () => api('research-example'));
    if (!rows) return;
    picks = rows.slice(0, 2).map((b) => b.id);
    await sync();
    await analyze();
  },
  run: () => analyze(),
  privacy: async () => {
    pendingBackup = null;
    pendingTrace = null;
    pendingTraceName = '';
    reproResult = null;
    reproTab = 'verify';
    await renderReproModal();
  },
  setReproTab: async (tab) => {
    reproTab = tab;
    await renderReproModal();
  },
  rpToy: () => {
    const el = $('#rpToy');
    if (el) {
      el.innerHTML = `<p class="mono smalltxt">Original · 30 + 32 = ${30 + 32}<br>Changed · 31 + 31 = ${31 + 31}</p><p class="smalltxt"><strong>Same total, different records.</strong> Verify each primary file and re-run from scratch.</p>`;
    }
  },
  runLiveSelfTests: async () => {
    reproSelfTests = await waiting('Running 6 deterministic known-answer test suites in runtime…', () =>
      api('repro-selftests'),
    );
    if (reproSelfTests?.environment) reproEnv = reproSelfTests.environment;
    await renderReproModal();
  },
  downloadEnvLock: async () => {
    const env = reproEnv || (await api('repro-env'));
    reproEnv = env;
    download(`ENVIRONMENT-${state.today}.json`, JSON.stringify(env, null, 2) + '\n', 'application/json');
    say('ENVIRONMENT.json code lockfile downloaded.');
  },
  backupWorkspace: async () => {
    const data = await waiting('Creating SHA-256 verified workspace backup…', () => api('__backup'));
    if (!data) return;
    download(`Callosum-Research-backup-${state.today}.json`, JSON.stringify(data, null, 2) + '\n', 'application/json');
    say('Workspace backup downloaded.');
  },
  confirmRestore: async () => {
    if (!pendingBackup) throw Error('Choose a Callosum backup .json file first.');
    let parsed;
    try {
      parsed = JSON.parse(pendingBackup);
    } catch {
      throw Error('Selected file is not valid JSON.');
    }
    state = await waiting('Verifying SHA-256 digest and restoring workspace…', () => api('__restore', parsed));
    result = null;
    picks = ['', ''];
    if (typeof resetTopologyState === 'function') resetTopologyState();
    if (typeof resetVaultTemp === 'function') resetVaultTemp();
    if (typeof activeBlind !== 'undefined') activeBlind = null;
    if (typeof diagData !== 'undefined') diagData = null;
    if (typeof diffData !== 'undefined') diffData = null;
    if (typeof openID !== 'undefined') {
      openID = '';
      activeMap = null;
    }
    if (typeof q !== 'undefined') {
      q = null;
      edited = false;
    }
    if (typeof activeProject !== 'undefined') activeProject = null;
    closeBox();
    await go('vaults');
    say('Workspace verified and restored.');
  },
  runTraceCheck: async () => {
    if (!pendingTrace) throw Error('Choose a .repro.json capsule or .trace.json manifest first.');
    reproResult = await waiting('Unpacking primary inputs into clean sandbox & re-executing from scratch…', () =>
      api('verify-repro', { doc: pendingTrace, run_controls: reproRunControls, reexecute: true }),
    );
    if (!reproResult) return;
    await renderReproModal();
  },
  importCapsuleVaults: async () => {
    if (!pendingTrace) throw Error('Load a .repro.json capsule first.');
    const res = await waiting('Verifying vault trees & importing into workspace…', () =>
      api('import-capsule-vaults', { doc: pendingTrace }),
    );
    if (!res) return;
    state = res.state;
    closeBox();
    await go('vaults');
    say(`Imported ${res.imported.length} exact primary vault(s) from capsule.`);
  },
  downloadCapsulePlan: () => {
    if (!pendingTrace) throw Error('Load a .repro.json capsule first.');
    const parsed = JSON.parse(pendingTrace);
    const inv = parsed.evidence_inventory || [];
    download(`PLAN-${fname(parsed.kind || 'capsule')}.json`, JSON.stringify(inv, null, 2) + '\n', 'application/json');
    say('PLAN.json file inventory downloaded.');
  },
  licenses: () => show('Third-party software & notices', `<pre>${esc($('#licenses')?.textContent || '')}</pre>`, true),
  help: () =>
    show(
      'Methods & identification limits',
      `<div class="tutorial-links" role="group" aria-label="Callosum Research resources (open in a new tab)">
        <a href="https://youtu.be/Dy8dLrSTCYA" target="_blank" rel="noopener noreferrer">Watch on YouTube</a>
        <a href="https://github.com/patrickiben/callosum/blob/main/education/Callosum_Research_Transcript.md" target="_blank" rel="noopener noreferrer">Transcript</a>
        <a href="https://github.com/patrickiben/callosum#callosum-research" target="_blank" rel="noopener noreferrer">GitHub</a>
      </div>
      <div class="reading"><strong>Scope &amp; identification limits</strong><p>Metrics summarize static graphs locally — none establishes causality.</p></div>
      <div class="tablewrap"><table>
        <thead><tr><th>Module</th><th>Exact computation</th><th>Identification limit</th></tr></thead>
        <tbody>
          <tr><th>Pushout join</th><td>Union–find colimit G_A ⊔_S G_B over exact keys and reviewed marks; generic front pages and duplicate basenames excluded.</td><td>Title agreement does not establish semantic equivalence across fields.</td></tr>
          <tr><th>2-hop LBD scores</th><td>Common neighbors |C|, Jaccard |C|/|N_i ∪ N_j|, Resource Allocation Σ 1/k_u, Adamic–Adar Σ 1/ln(k_u + 10⁻⁹).</td><td>Reflects local two-step paths only; sensitive to hub completeness.</td></tr>
          <tr><th>Rule B null bar</th><td>Nearest-rank (1 − r) quantile of TF-IDF cosine over within-vault pairs at link distance ≥ 3, excluding unkeyed notes.</td><td>Calibrates against within-vault non-local lexical overlap without reading cross-vault scores; assumes comparable writing style.</td></tr>
          <tr><th>Blinded evaluation</th><td>Shuffled M\\T, T\\M, and random R arms with 8-hex codes; one-sided Fisher exact test and M∪R Newton logistic fit after unblinding.</td><td>Tests human judge preference on discordant proposals at cutoff k; unblinding freezes marks permanently.</td></tr>
          <tr><th>H₁ persistence</th><td>Flag-complex filtration by −similarity; spanning forest H₀ and 𝔽₂ triangle-boundary reduction for H₁; exact ℓ∞ bottleneck distance.</td><td>Sensitive to baseline similarity scale; inspect both native and mean-centered distances.</td></tr>
          <tr><th>Directed spillover</th><td>Φ_ij = α / k_j^out; H=10 forecast-error variance shares θ_ij (Σ NET = 0) and H=15 cumulative absolute impulse responses.</td><td>Static graph scenario with unit identity innovations; no time series is fitted.</td></tr>
          <tr><th>Stage 1 ledger</th><td>8-Boolean readiness check verified against verification/StageOne.lean before emitting PROCESS_LEDGER.md.</td><td>Certifies logical completeness of recorded plan fields, not scientific validity.</td></tr>
          <tr><th>Stage 2 Lifecycle &amp; ProMorph</th><td>Append-only SHA-256 hash-chained research DAG, 4-stage step archive controls (plan, retain, negative-control byte flip, 6-scope assessment), policy-pruned Role Context Briefs (isolated, minimal_anchor, witness_only, full_branch), and all-pairs write-scope hygiene audit.</td><td>Verifies byte integrity, lineage, and context-window isolation; does not execute project code or prove domain truth.</td></tr>
        </tbody>
      </table></div>`,
      true,
    ),
});

document.addEventListener('click', (e) => {
  const goEl = e.target.closest('[data-go]');
  if (goEl) {
    e.preventDefault();
    go(goEl.dataset.go).catch(fail);
    return;
  }
  const b = e.target.closest('[data-act]');
  if (!b || b.disabled) return;
  const fn = actions[b.dataset.act];
  if (fn) Promise.resolve(fn(b.dataset.id, b)).catch(fail);
});

document.addEventListener('keydown', (e) => {
  if (e.defaultPrevented || (e.key !== 'Enter' && e.key !== ' ')) return;
  const t = e.target;
  if (!t || typeof t.closest !== 'function') return;
  if (t.matches('button,a[href],input,select,textarea,summary')) return;
  const b = t.closest('[data-act][role="button"]');
  if (!b || b.disabled) return;
  e.preventDefault();
  const fn = actions[b.dataset.act];
  if (fn) Promise.resolve(fn(b.dataset.id, b)).catch(fail);
});

document.addEventListener('submit', (e) => {
  e.preventDefault();
  const sub = $('[data-submit]', e.target);
  if (sub && !sub.disabled) sub.click();
});

loadPrefs();
window.addEventListener('DOMContentLoaded', async () => {
  try {
    await window.callosum.open();
    await sync();
    const h = location.hash.replace('#', '');
    await go(['compare', 'vaults', 'blind', 'saved', 'studies', 'lifecycle'].includes(h) ? h : 'compare');
  } catch (e) {
    main.innerHTML = `<section class="panel empty"><h2>Could not initialize embedded runtime</h2><p>${esc(e.message || e)}</p></section>`;
  }
});
