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
  const fg = $('#ideaFireflies');
  const fctx = fg ? fg.getContext('2d') : null;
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
  const motes = Array.from({ length: 30 }, (_, i) => ({
    x: rnd(),
    y: rnd(),
    r: 1.1 + rnd() * 1.6,
    sp: 0.00018 + rnd() * 0.00016,
    ph: rnd() * Math.PI * 2,
    col: ['#f4be4f', '#f08fb3', '#6aaee8', '#9e8cf5', '#58b691'][i % 5],
  }));
  // 9 curated foreground firefly idea-lightbulbs drifting lazily across the meadow pavilion (clear of the headline)
  const fireflies = [
    { cx: 0.14, cy: 0.23, ax: 0.07, ay: 0.055, fx: 0.00024, fy: 0.00031, phx: 0.4, phy: 1.1, psp: 0.00145, pph: 0.3, sc: 1.02, hue: 'gold' },
    { cx: 0.86, cy: 0.22, ax: 0.07, ay: 0.05, fx: 0.00021, fy: 0.00028, phx: 2.2, phy: 0.5, psp: 0.0013, pph: 1.9, sc: 0.96, hue: 'amber' },
    { cx: 0.25, cy: 0.44, ax: 0.075, ay: 0.065, fx: 0.00019, fy: 0.00026, phx: 4.1, phy: 2.4, psp: 0.00155, pph: 3.1, sc: 0.88, hue: 'gold' },
    { cx: 0.75, cy: 0.46, ax: 0.075, ay: 0.065, fx: 0.00023, fy: 0.00022, phx: 1.3, phy: 3.8, psp: 0.00125, pph: 0.9, sc: 0.92, hue: 'honey' },
    { cx: 0.73, cy: 0.15, ax: 0.06, ay: 0.032, fx: 0.00018, fy: 0.0003, phx: 5.0, phy: 0.9, psp: 0.0014, pph: 4.2, sc: 0.8, hue: 'gold' },
    { cx: 0.17, cy: 0.69, ax: 0.07, ay: 0.06, fx: 0.00022, fy: 0.00027, phx: 2.9, phy: 4.5, psp: 0.0016, pph: 2.4, sc: 0.96, hue: 'amber' },
    { cx: 0.83, cy: 0.67, ax: 0.07, ay: 0.06, fx: 0.0002, fy: 0.00029, phx: 0.8, phy: 2.0, psp: 0.00135, pph: 5.1, sc: 1.0, hue: 'gold' },
    { cx: 0.36, cy: 0.83, ax: 0.09, ay: 0.048, fx: 0.00017, fy: 0.00025, phx: 3.6, phy: 1.4, psp: 0.0015, pph: 1.4, sc: 0.88, hue: 'honey' },
    { cx: 0.63, cy: 0.82, ax: 0.09, ay: 0.05, fx: 0.00025, fy: 0.00021, phx: 5.6, phy: 3.2, psp: 0.0012, pph: 3.8, sc: 0.82, hue: 'amber' },
  ];
  function fireflyPos(f, t) {
    const cx = w < 640 && f.cy < 0.3 ? (f.cx < 0.5 ? 0.08 : 0.92) : f.cx;
    const x =
      (cx + Math.sin(t * f.fx + f.phx) * f.ax + Math.sin(t * f.fx * 1.73 + f.phy) * f.ax * 0.34) * w;
    const y =
      (f.cy + Math.cos(t * f.fy + f.phy) * f.ay + Math.sin(t * f.fy * 1.41 + f.phx) * f.ay * 0.36) * h;
    return [x, y];
  }
  function drawIdeaBulb(g, x, y, tilt, sc, pulse, dark, hue) {
    const glowR = (dark ? 16.5 : 13.5) * sc * (0.58 + 0.42 * pulse);
    const coreWarm = hue === 'amber' ? [255, 192, 82] : hue === 'honey' ? [255, 220, 118] : [255, 208, 96];

    // 1. Tight, delicate firefly glow hugging the filament (never washing out surrounding art)
    g.save();
    if (dark) g.globalCompositeOperation = 'lighter';
    const aura = g.createRadialGradient(x, y - 2 * sc, 0.6, x, y - 2 * sc, glowR);
    aura.addColorStop(0, `rgba(255, 244, 196, ${(dark ? 0.12 + 0.22 * pulse : 0.08 + 0.13 * pulse).toFixed(3)})`);
    aura.addColorStop(0.38, `rgba(${coreWarm[0]}, ${coreWarm[1]}, ${coreWarm[2]}, ${(dark ? 0.06 + 0.13 * pulse : 0.04 + 0.08 * pulse).toFixed(3)})`);
    aura.addColorStop(1, `rgba(${coreWarm[0]}, ${coreWarm[1]}, ${coreWarm[2]}, 0)`);
    g.fillStyle = aura;
    g.beginPath();
    g.arc(x, y - 2 * sc, glowR, 0, Math.PI * 2);
    g.fill();
    g.restore();

    // 2. Sheer blown-glass miniature Edison bulb with crisp visible incandescent filament
    g.save();
    g.translate(x, y);
    g.rotate(tilt);
    g.scale(sc * 1.08, sc * 1.08);
    g.globalAlpha = dark ? 0.58 + 0.34 * pulse : 0.54 + 0.34 * pulse;

    // Whisper-fine peak-swell "idea" ticks (only at top of firefly pulse)
    if (pulse > 0.52) {
      const rayA = ((pulse - 0.52) / 0.48) * (dark ? 0.46 : 0.36);
      g.save();
      g.strokeStyle = dark ? `rgba(255, 232, 162, ${rayA.toFixed(3)})` : `rgba(206, 134, 28, ${rayA.toFixed(3)})`;
      g.lineWidth = 0.72;
      g.lineCap = 'round';
      for (let i = -2; i <= 2; i++) {
        const ang = -Math.PI / 2 + i * 0.46;
        const r1 = 8.4;
        const r2 = 10.1 + 1.0 * pulse;
        g.beginPath();
        g.moveTo(Math.cos(ang) * r1, -2.2 + Math.sin(ang) * r1);
        g.lineTo(Math.cos(ang) * r2, -2.2 + Math.sin(ang) * r2);
        g.stroke();
      }
      g.restore();
    }

    // Classic teardrop Edison bulb envelope (sheer translucent glass so filament is unmistakable)
    g.beginPath();
    g.moveTo(0, -8.5);
    g.bezierCurveTo(4.8, -8.5, 6.3, -4.4, 5.2, -1.0);
    g.bezierCurveTo(4.5, 1.4, 2.8, 2.4, 2.45, 4.3);
    g.lineTo(-2.45, 4.3);
    g.bezierCurveTo(-2.8, 2.4, -4.5, 1.4, -5.2, -1.0);
    g.bezierCurveTo(-6.3, -4.4, -4.8, -8.5, 0, -8.5);
    g.closePath();

    const glass = g.createRadialGradient(0, -2.2, 0.5, 0, -2.2, 8.2);
    glass.addColorStop(0, dark ? `rgba(255, 236, 168, ${(0.08 + 0.16 * pulse).toFixed(3)})` : `rgba(255, 242, 186, ${(0.2 + 0.18 * pulse).toFixed(3)})`);
    glass.addColorStop(0.68, `rgba(${coreWarm[0]}, ${coreWarm[1]}, ${coreWarm[2]}, ${(dark ? 0.05 + 0.1 * pulse : 0.1 + 0.12 * pulse).toFixed(3)})`);
    glass.addColorStop(1, dark ? `rgba(255, 238, 190, ${(0.18 + 0.14 * pulse).toFixed(3)})` : `rgba(202, 134, 34, ${(0.16 + 0.12 * pulse).toFixed(3)})`);
    g.fillStyle = glass;
    g.fill();
    g.strokeStyle = dark
      ? `rgba(255, 236, 186, ${(0.34 + 0.24 * pulse).toFixed(3)})`
      : `rgba(176, 114, 26, ${(0.34 + 0.22 * pulse).toFixed(3)})`;
    g.lineWidth = 0.78;
    g.stroke();

    // Crisp glowing incandescent Edison filament (lead wires + coiled warm tungsten arch)
    g.save();
    g.lineCap = 'round';
    g.lineJoin = 'round';
    // Subtle dark lead-in stems from glass base
    g.beginPath();
    g.moveTo(-1.35, 4.1);
    g.lineTo(-1.55, -0.5);
    g.moveTo(1.35, 4.1);
    g.lineTo(1.55, -0.5);
    g.strokeStyle = dark ? 'rgba(210, 178, 128, 0.58)' : 'rgba(138, 92, 34, 0.55)';
    g.lineWidth = 0.62;
    g.stroke();

    // Warm inner tungsten glow pass around coiled filament arch
    g.beginPath();
    g.moveTo(-1.55, -0.5);
    g.quadraticCurveTo(-1.15, -3.5, -0.45, -2.1);
    g.quadraticCurveTo(0, -3.9, 0.45, -2.1);
    g.quadraticCurveTo(1.15, -3.5, 1.55, -0.5);
    g.strokeStyle = dark
      ? `rgba(255, 186, 64, ${(0.34 + 0.44 * pulse).toFixed(3)})`
      : `rgba(242, 148, 22, ${(0.34 + 0.42 * pulse).toFixed(3)})`;
    g.lineWidth = 2.05;
    g.stroke();

    // Razor-crisp bright incandescent filament core
    g.strokeStyle = dark
      ? `rgba(255, 252, 232, ${(0.76 + 0.24 * pulse).toFixed(3)})`
      : `rgba(218, 114, 10, ${(0.78 + 0.22 * pulse).toFixed(3)})`;
    g.lineWidth = 0.92;
    g.stroke();
    g.restore();

    // Subtle curved glass specular highlight on upper-left rim
    g.beginPath();
    g.ellipse(-2.6, -4.6, 0.72, 1.85, -0.46, 0, Math.PI * 2);
    g.fillStyle = dark ? 'rgba(255, 255, 255, 0.32)' : 'rgba(255, 255, 255, 0.52)';
    g.fill();

    // Warm brushed-brass screw cap & base threads
    g.fillStyle = dark ? 'rgba(190, 152, 88, 0.82)' : 'rgba(166, 122, 58, 0.84)';
    g.beginPath();
    g.roundRect(-2.25, 4.3, 4.5, 2.75, [0.5, 0.5, 1.25, 1.25]);
    g.fill();
    g.strokeStyle = dark ? 'rgba(36, 26, 12, 0.55)' : 'rgba(84, 56, 18, 0.48)';
    g.lineWidth = 0.55;
    g.beginPath();
    g.moveTo(-2.0, 5.25);
    g.lineTo(2.0, 5.25);
    g.moveTo(-1.8, 6.2);
    g.lineTo(1.8, 6.2);
    g.stroke();
    g.fillStyle = dark ? 'rgba(126, 98, 50, 0.85)' : 'rgba(114, 82, 36, 0.85)';
    g.beginPath();
    g.arc(0, 7.4, 0.9, 0, Math.PI * 2);
    g.fill();

    g.restore();
  }
  function resize() {
    const dpr = Math.min(2, devicePixelRatio || 1);
    w = innerWidth;
    h = innerHeight;
    c.width = w * dpr;
    c.height = h * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (fg && fctx) {
      fg.width = w * dpr;
      fg.height = h * dpr;
      fctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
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

    // Foreground firefly idea-lightbulbs with subtle organic pulsing glow & wake sparkles
    if (fctx) {
      fctx.clearRect(0, 0, w, h);
      const count = w < 640 ? 5 : fireflies.length;
      for (let i = 0; i < count; i++) {
        const f = fireflies[i];
        const [fx, fy] = fireflyPos(f, t);
        const [px, py] = fireflyPos(f, t - 260);
        const vx = fx - px;
        const tilt = Math.max(-0.26, Math.min(0.26, vx * 0.022 + Math.sin(t * 0.0009 + f.phx) * 0.08));
        // Natural firefly swell curve: soft ember rest -> warm luminous pulse
        const wave = 0.5 + 0.5 * Math.sin(t * f.psp + f.pph);
        const pulse = Math.pow(wave, 2.2);

        // Whisper-soft fading golden wake dust behind moving bulb
        for (let k = 1; k <= 2; k++) {
          const [tx, ty] = fireflyPos(f, t - k * 340);
          fctx.globalAlpha = (dark ? 0.16 : 0.12) * (1 - k * 0.34) * (0.25 + 0.75 * pulse);
          fctx.fillStyle = dark ? '#ffe694' : '#e09a2b';
          fctx.beginPath();
          fctx.arc(tx, ty + 2, (1.15 - k * 0.25) * f.sc, 0, Math.PI * 2);
          fctx.fill();
        }
        fctx.globalAlpha = 1;
        drawIdeaBulb(fctx, fx, fy, tilt, f.sc, pulse, dark, f.hue);
      }
    }

    if (!reduced) raf = requestAnimationFrame(frame);
  }
  resize();
  frame(reduced ? 3400 : 0);
  const onResize = () => {
    resize();
    if (reduced) frame(3400);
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
  const petalBloom = (cx, cy, r, n, gId, core = '#f8cb5e', inner = '#fff4c8') => {
    let out = '';
    // Back translucent halo petals for soft watercolor depth
    for (let i = 0; i < n; i++) {
      const a = (i * 360) / n + 180 / n;
      out += `<path d="M${cx} ${cy} C${(cx - r * 0.44).toFixed(1)} ${(cy - r * 0.48).toFixed(1)} ${(cx - r * 0.40).toFixed(1)} ${(cy - r * 1.38).toFixed(1)} ${cx} ${(cy - r * 1.48).toFixed(1)} C${(cx + r * 0.40).toFixed(1)} ${(cy - r * 1.38).toFixed(1)} ${(cx + r * 0.44).toFixed(1)} ${(cy - r * 0.48).toFixed(1)} ${cx} ${cy}Z" fill="url(#${gId})" opacity="0.46" transform="rotate(${a.toFixed(1)} ${cx} ${cy})"/>`;
    }
    // Primary sculpted tapered watercolor petals
    for (let i = 0; i < n; i++) {
      const a = (i * 360) / n;
      out += `<path d="M${cx} ${cy} C${(cx - r * 0.52).toFixed(1)} ${(cy - r * 0.52).toFixed(1)} ${(cx - r * 0.46).toFixed(1)} ${(cy - r * 1.46).toFixed(1)} ${cx} ${(cy - r * 1.56).toFixed(1)} C${(cx + r * 0.46).toFixed(1)} ${(cy - r * 1.46).toFixed(1)} ${(cx + r * 0.52).toFixed(1)} ${(cy - r * 0.52).toFixed(1)} ${cx} ${cy}Z" fill="url(#${gId})" opacity="0.90" transform="rotate(${a.toFixed(1)} ${cx} ${cy})"/>`;
    }
    // Warm sunlit stamen crown & delicate pollen specks
    out += `<circle cx="${cx}" cy="${cy}" r="${(r * 0.44).toFixed(1)}" fill="${core}"/>`;
    out += `<circle cx="${(cx - r * 0.1).toFixed(1)}" cy="${(cy - r * 0.1).toFixed(1)}" r="${(r * 0.22).toFixed(1)}" fill="${inner}" opacity="0.88"/>`;
    for (let i = 0; i < 6; i++) {
      const th = (i * Math.PI) / 3 + 0.3;
      out += `<circle cx="${(cx + Math.cos(th) * r * 0.52).toFixed(1)}" cy="${(cy + Math.sin(th) * r * 0.52).toFixed(1)}" r="${(r * 0.075).toFixed(1)}" fill="${inner}" opacity="0.92"/>`;
    }
    return out;
  };
  const leaf = (x1, y1, cx1, cy1, tipX, tipY, cx2, cy2, gId = 'gLeaf') =>
    `<g><path d="M${x1} ${y1} Q${cx1} ${cy1} ${tipX} ${tipY} Q${cx2} ${cy2} ${x1} ${y1}Z" fill="url(#${gId})" opacity="0.86"/><path d="M${x1} ${y1} Q${((cx1 + cx2) * 0.5).toFixed(1)} ${((cy1 + cy2) * 0.5).toFixed(1)} ${tipX} ${tipY}" fill="none" stroke="rgba(255,255,255,0.34)" stroke-width="0.9" stroke-linecap="round"/></g>`;

  if (side === 'right') {
    return `<svg class="art" viewBox="0 0 380 360" aria-hidden="true">
      <defs>
        <linearGradient id="gRose" x1="0" y1="1" x2="0" y2="0"><stop offset="0%" stop-color="#d96490"/><stop offset="55%" stop-color="#f39ab9"/><stop offset="100%" stop-color="#ffd2e1"/></linearGradient>
        <linearGradient id="gMarigold" x1="0" y1="1" x2="0" y2="0"><stop offset="0%" stop-color="#d98126"/><stop offset="55%" stop-color="#f5b254"/><stop offset="100%" stop-color="#ffe09e"/></linearGradient>
        <linearGradient id="gForget" x1="0" y1="1" x2="0" y2="0"><stop offset="0%" stop-color="#4e8cd6"/><stop offset="60%" stop-color="#85c1f5"/><stop offset="100%" stop-color="#cde7ff"/></linearGradient>
        <linearGradient id="gLav" x1="0" y1="1" x2="0" y2="0"><stop offset="0%" stop-color="#7c63d6"/><stop offset="100%" stop-color="#c9bcff"/></linearGradient>
        <linearGradient id="gLeafR" x1="0" y1="1" x2="1" y2="0"><stop offset="0%" stop-color="#3c967c"/><stop offset="100%" stop-color="#7ad1b3"/></linearGradient>
        <radialGradient id="gBee" cx="38%" cy="35%" r="65%"><stop offset="0%" stop-color="#ffe78f"/><stop offset="65%" stop-color="#f5be3e"/><stop offset="100%" stop-color="#d6911e"/></radialGradient>
        <radialGradient id="gShell" cx="38%" cy="35%" r="68%"><stop offset="0%" stop-color="#f6c494"/><stop offset="65%" stop-color="#de8b54"/><stop offset="100%" stop-color="#b46334"/></radialGradient>
        <linearGradient id="gDragWing" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#c4f7fb" stop-opacity="0.88"/><stop offset="100%" stop-color="#62cdd4" stop-opacity="0.34"/></linearGradient>
      </defs>
      <!-- Whispering organic grass blades anchoring right meadow -->
      <g fill="none" stroke="url(#gLeafR)" stroke-linecap="round" opacity="0.44">
        <path d="M180 360 Q176 322 162 296" stroke-width="1.4"/>
        <path d="M236 360 Q244 318 260 288" stroke-width="1.5"/>
        <path d="M306 360 Q314 312 332 284" stroke-width="1.4"/>
        <path d="M350 360 Q346 326 359 300" stroke-width="1.2"/>
      </g>
      <!-- Rose peony wildflower stem -->
      <g class="meadow-stem">
        <path d="M292 360 Q278 256 248 164" fill="none" stroke="#479e84" stroke-width="2.1" stroke-linecap="round"/>
        ${leaf(274, 286, 240, 264, 224, 280, 248, 298, 'gLeafR')}
        ${leaf(266, 240, 302, 218, 320, 232, 294, 252, 'gLeafR')}
        ${petalBloom(248, 164, 15.5, 6, 'gRose', '#f5c34d', '#fff3c4')}
      </g>
      <!-- Botanical lavender spike -->
      <g class="meadow-stem alt">
        <path d="M332 360 Q334 268 316 186" fill="none" stroke="#53a88a" stroke-width="1.8" stroke-linecap="round"/>
        ${leaf(326, 282, 356, 262, 366, 276, 344, 292, 'gLeafR')}
        <g opacity="0.92">
          <ellipse cx="313" cy="224" rx="4.4" ry="7.4" fill="url(#gLav)" transform="rotate(-22 313 224)"/>
          <ellipse cx="324" cy="220" rx="4.2" ry="7.0" fill="url(#gLav)" transform="rotate(20 324 220)"/>
          <ellipse cx="312" cy="208" rx="4.4" ry="7.4" fill="url(#gLav)" transform="rotate(-18 312 208)"/>
          <ellipse cx="323" cy="204" rx="4.0" ry="6.8" fill="url(#gLav)" transform="rotate(18 323 204)"/>
          <ellipse cx="314" cy="193" rx="3.9" ry="6.6" fill="url(#gLav)" transform="rotate(-12 314 193)"/>
          <ellipse cx="321" cy="190" rx="3.6" ry="6.0" fill="url(#gLav)" transform="rotate(14 321 190)"/>
          <ellipse cx="317" cy="179" rx="3.4" ry="6.2" fill="url(#gLav)"/>
        </g>
      </g>
      <!-- Warm sunlit calendula / marigold -->
      <g class="meadow-stem">
        <path d="M212 360 Q208 296 194 242" fill="none" stroke="#4da385" stroke-width="1.8" stroke-linecap="round"/>
        ${leaf(205, 312, 174, 298, 166, 312, 188, 324, 'gLeafR')}
        ${petalBloom(194, 242, 13, 7, 'gMarigold', '#e38b2c', '#fff0b8')}
      </g>
      <!-- Tiny forget-me-not sprig -->
      <g class="meadow-stem alt">
        <path d="M344 360 Q347 310 338 268" fill="none" stroke="#53a88a" stroke-width="1.5" stroke-linecap="round"/>
        ${petalBloom(338, 268, 8.8, 5, 'gForget', '#f4c84c', '#fff6cc')}
      </g>
      <!-- Shaded golden bumblebee + gossamer pollen arc -->
      <path d="M188 124 Q232 98 268 134 Q290 156 312 164" fill="none" stroke="#e8b243" stroke-width="1.15" stroke-dasharray="2.5 4.5" opacity="0.58"/>
      <g transform="translate(276 124) rotate(-14)"><g class="meadow-critter">
        <ellipse cx="-2" cy="-10" rx="7.8" ry="4.2" fill="url(#gDragWing)" transform="rotate(-26 -2 -10)"/>
        <ellipse cx="5" cy="-9.5" rx="6.6" ry="3.8" fill="url(#gDragWing)" transform="rotate(20 5 -9.5)"/>
        <ellipse cx="0" cy="0" rx="11.5" ry="8.0" fill="url(#gBee)"/>
        <path d="M-3.5 -7.5 Q-1.5 0 -3.5 7.5 M2.2 -7.8 Q4.2 0 2.2 7.8" stroke="#2f2a42" stroke-width="2.4" fill="none" stroke-linecap="round"/>
        <circle cx="-8.0" cy="-1.4" r="1.3" fill="#2f2a42"/>
        <circle cx="-8.5" cy="-1.9" r="0.45" fill="#ffffff"/>
        <path d="M-9.2 1.8 Q-7.2 3.4 -5.4 1.9" stroke="#2f2a42" stroke-width="1" fill="none" stroke-linecap="round"/>
        <path d="M-9.6 -5.5 Q-12.5 -10.5 -14.8 -9.5 M-6.8 -6.5 Q-8.8 -11.5 -10.8 -11.4" stroke="#2f2a42" stroke-width="1" fill="none" stroke-linecap="round"/>
      </g></g>
      <!-- Anatomically graceful iridescent dragonfly (swept translucent veined wings, slender segmented tail) -->
      <g transform="translate(174 102) rotate(-26)"><g class="meadow-critter alt">
        <!-- Upper & lower swept translucent wings -->
        <path d="M-1 -2 C-12 -14 -28 -16 -30 -8 C-30 -2 -14 0 -1 -1Z" fill="url(#gDragWing)" stroke="#62cdd4" stroke-width="0.6" stroke-opacity="0.55"/>
        <path d="M1 -2 C12 -14 28 -16 30 -8 C30 -2 14 0 1 -1Z" fill="url(#gDragWing)" stroke="#62cdd4" stroke-width="0.6" stroke-opacity="0.55"/>
        <path d="M-1 2 C-10 2 -23 5 -22 10 C-20 14 -9 8 -1 3Z" fill="url(#gDragWing)" stroke="#62cdd4" stroke-width="0.55" stroke-opacity="0.45"/>
        <path d="M1 2 C10 2 23 5 22 10 C20 14 9 8 1 3Z" fill="url(#gDragWing)" stroke="#62cdd4" stroke-width="0.55" stroke-opacity="0.45"/>
        <!-- Fine wing venation -->
        <path d="M-3 -3 L-22 -8 M3 -3 L22 -8 M-3 3 L-16 8 M3 3 L16 8" stroke="#ffffff" stroke-width="0.55" stroke-opacity="0.55"/>
        <!-- Slender iridescent segmented abdomen & thorax -->
        <path d="M0 -6 L0 24" stroke="#299e97" stroke-width="2.2" stroke-linecap="round"/>
        <ellipse cx="0" cy="-2" rx="2.4" ry="4.2" fill="#32b8ae"/>
        <circle cx="0" cy="-7.2" r="2.7" fill="#218c86"/>
        <circle cx="-1.3" cy="-8.0" r="0.8" fill="#a8f5f0"/>
        <circle cx="1.3" cy="-8.0" r="0.8" fill="#a8f5f0"/>
      </g></g>
      <!-- Cozy terracotta-shell garden snail -->
      <g transform="translate(248 349)">
        <path d="M-18 8 Q0 11.5 22 7.5 Q26 2 18 0 Q6 2.5 -14 2.5 Q-20 4.5 -18 8Z" fill="#7fc6a7"/>
        <circle cx="1.5" cy="-2.5" r="10.8" fill="url(#gShell)"/>
        <path d="M1.5 -2.5 m-5.8 0 a5.8 5.8 0 1 1 10.6 1.8 a3.8 3.8 0 1 1 -6.8 -0.8 a1.8 1.8 0 1 1 2.8 0" fill="none" stroke="#8a4b24" stroke-width="1.35" stroke-linecap="round" opacity="0.82"/>
        <path d="M18 1 L22 -6.5 M15 1 L17 -6.8" stroke="#5aa183" stroke-width="1.2" stroke-linecap="round"/>
        <circle cx="22" cy="-6.8" r="1.25" fill="#2c2942"/>
        <circle cx="17" cy="-7.0" r="1.25" fill="#2c2942"/>
      </g>
    </svg>`;
  }
  return `<svg class="art" viewBox="0 0 380 360" aria-hidden="true">
    <defs>
      <linearGradient id="gPoppy" x1="0" y1="1" x2="0" y2="0"><stop offset="0%" stop-color="#d85c4f"/><stop offset="55%" stop-color="#f28d7f"/><stop offset="100%" stop-color="#ffc9be"/></linearGradient>
      <linearGradient id="gWist" x1="0" y1="1" x2="0" y2="0"><stop offset="0%" stop-color="#7660d6"/><stop offset="55%" stop-color="#b19ef8"/><stop offset="100%" stop-color="#dfd6ff"/></linearGradient>
      <linearGradient id="gBluebell" x1="0" y1="1" x2="0" y2="0"><stop offset="0%" stop-color="#4e8cd6"/><stop offset="60%" stop-color="#84c1f4"/><stop offset="100%" stop-color="#cbe7ff"/></linearGradient>
      <linearGradient id="gButter" x1="0" y1="1" x2="0" y2="0"><stop offset="0%" stop-color="#dea12c"/><stop offset="60%" stop-color="#f7cf62"/><stop offset="100%" stop-color="#fff0b8"/></linearGradient>
      <linearGradient id="gLeafL" x1="0" y1="1" x2="1" y2="0"><stop offset="0%" stop-color="#3c967c"/><stop offset="100%" stop-color="#7ad1b3"/></linearGradient>
      <linearGradient id="gMonarch" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#ffbe6b"/><stop offset="55%" stop-color="#f28344"/><stop offset="100%" stop-color="#d65836"/></linearGradient>
      <radialGradient id="gLady" cx="35%" cy="32%" r="65%"><stop offset="0%" stop-color="#ff867e"/><stop offset="55%" stop-color="#e34d4d"/><stop offset="100%" stop-color="#ab2a2e"/></radialGradient>
    </defs>
    <!-- Whispering organic grass blades anchoring left meadow -->
    <g fill="none" stroke="url(#gLeafL)" stroke-linecap="round" opacity="0.44">
      <path d="M32 360 Q36 320 22 294" stroke-width="1.3"/>
      <path d="M74 360 Q64 316 50 286" stroke-width="1.5"/>
      <path d="M148 360 Q158 318 176 290" stroke-width="1.4"/>
      <path d="M204 360 Q208 328 220 304" stroke-width="1.2"/>
    </g>
    <!-- Coral poppy wildflower -->
    <g class="meadow-stem">
      <path d="M84 360 Q96 254 128 160" fill="none" stroke="#479e84" stroke-width="2.1" stroke-linecap="round"/>
      ${leaf(104, 284, 138, 264, 156, 278, 130, 296, 'gLeafL')}
      ${leaf(110, 232, 74, 212, 58, 226, 82, 244, 'gLeafL')}
      ${petalBloom(128, 160, 16, 5, 'gPoppy', '#f5c34d', '#fff4c8')}
    </g>
    <!-- Periwinkle wisteria blossom -->
    <g class="meadow-stem alt">
      <path d="M46 360 Q48 274 66 204" fill="none" stroke="#53a88a" stroke-width="1.8" stroke-linecap="round"/>
      ${leaf(56, 280, 24, 264, 16, 278, 38, 292, 'gLeafL')}
      ${petalBloom(66, 204, 14.5, 6, 'gWist', '#f7cf62', '#fff6d1')}
    </g>
    <!-- Sky bluebell pair -->
    <g class="meadow-stem">
      <path d="M168 360 Q174 294 188 242" fill="none" stroke="#4da385" stroke-width="1.7" stroke-linecap="round"/>
      ${leaf(174, 304, 204, 288, 214, 302, 194, 316, 'gLeafL')}
      ${petalBloom(188, 242, 10.8, 5, 'gBluebell', '#f5c954', '#fff5cc')}
      ${petalBloom(208, 260, 7.6, 5, 'gBluebell', '#f5c954', '#fff5cc')}
    </g>
    <!-- Buttercup sprig -->
    <g class="meadow-stem alt">
      <path d="M126 360 Q130 310 140 278" fill="none" stroke="#53a88a" stroke-width="1.5" stroke-linecap="round"/>
      ${petalBloom(140, 278, 8.8, 5, 'gButter', '#e09826', '#fff6d1')}
    </g>
    <!-- Sculpted monarch butterfly with shaded wings & delicate veins -->
    <path d="M138 148 Q162 126 184 108 Q214 86 244 96" fill="none" stroke="#b09bf0" stroke-width="1.05" stroke-dasharray="2.5 4.5" opacity="0.45"/>
    <g transform="translate(184 106) rotate(14)"><g class="meadow-critter">
      <path d="M-2 -2 C-24 -24 -36 -2 -18 9 C-27 19 -11 27 -2 10Z" fill="url(#gMonarch)" stroke="#4a2634" stroke-width="0.9" stroke-opacity="0.45"/>
      <path d="M2 -2 C24 -24 36 -2 18 9 C27 19 11 27 2 10Z" fill="url(#gMonarch)" stroke="#4a2634" stroke-width="0.9" stroke-opacity="0.45"/>
      <path d="M-3 0 C-15 -11 -23 -2 -13 5Z M3 0 C15 -11 23 -2 13 5Z" fill="#ffe28a" opacity="0.72"/>
      <path d="M-3 1 L-20 -7 M-3 4 L-16 14 M3 1 L20 -7 M3 4 L16 14" stroke="#5c2d3a" stroke-width="0.65" stroke-opacity="0.48"/>
      <circle cx="-22" cy="-6" r="1.2" fill="#fff7e6"/><circle cx="-25" cy="-1" r="1.0" fill="#fff7e6"/>
      <circle cx="22" cy="-6" r="1.2" fill="#fff7e6"/><circle cx="25" cy="-1" r="1.0" fill="#fff7e6"/>
      <ellipse cx="0" cy="4" rx="2.1" ry="10.2" fill="#2c2440"/>
      <path d="M-1 -6 Q-6 -14 -10 -12 M1 -6 Q6 -14 10 -12" stroke="#2c2440" stroke-width="1.05" fill="none" stroke-linecap="round"/>
    </g></g>
    <!-- Glossy dewdrop ladybug perched on leaf -->
    <g transform="translate(128 278) rotate(-18)">
      <ellipse cx="0" cy="0" rx="8.2" ry="6.6" fill="url(#gLady)"/>
      <circle cx="7.2" cy="0" r="3.2" fill="#26283d"/>
      <line x1="-7.8" y1="0" x2="4.8" y2="0" stroke="#26283d" stroke-width="1.0"/>
      <circle cx="-2.4" cy="-2.8" r="1.25" fill="#26283d"/><circle cx="1.8" cy="-2.4" r="1.15" fill="#26283d"/>
      <circle cx="-2.4" cy="2.8" r="1.25" fill="#26283d"/><circle cx="1.8" cy="2.4" r="1.15" fill="#26283d"/>
      <ellipse cx="-2.5" cy="-2.2" rx="2.2" ry="1.0" fill="#ffffff" opacity="0.34" transform="rotate(-18 -2.5 -2.2)"/>
      <path d="M9.6 -1.8 L12.5 -3.6 M9.6 1.8 L12.5 3.6" stroke="#26283d" stroke-width="0.95" stroke-linecap="round"/>
    </g>
    <!-- Friendly shaded green caterpillar -->
    <g transform="translate(86 351)">
      <circle cx="-15.5" cy="3.8" r="4.3" fill="#77cf8e"/>
      <circle cx="-8.8" cy="1.2" r="4.8" fill="#63c27f"/>
      <circle cx="-1.2" cy="2.0" r="5.0" fill="#77cf8e"/>
      <circle cx="6.8" cy="0" r="5.5" fill="#59b475"/>
      <circle cx="5.2" cy="-2.2" r="1.6" fill="#ffffff" opacity="0.28"/>
      <circle cx="9.0" cy="-1.2" r="1.15" fill="#23263a"/>
      <circle cx="9.3" cy="-1.5" r="0.35" fill="#ffffff"/>
      <path d="M7.5 1.8 Q9.3 3.1 11.0 1.7" stroke="#23263a" stroke-width="0.95" fill="none" stroke-linecap="round"/>
      <path d="M7.8 -5 L9.8 -9.5 M5.2 -5 L5.0 -9.5" stroke="#4ea068" stroke-width="1.0" stroke-linecap="round"/>
    </g>
  </svg>`;
}
function rootSystem() {
  // Smooth Catmull-Rom sampler -> variable-width tapered botanical root polygon
  const sampleSpline = (pts, perSeg = 10) => {
    const out = [];
    const n = pts.length;
    for (let i = 0; i < n - 1; i++) {
      const p0 = pts[Math.max(0, i - 1)];
      const p1 = pts[i];
      const p2 = pts[i + 1];
      const p3 = pts[Math.min(n - 1, i + 2)];
      const steps = i === n - 2 ? perSeg : perSeg;
      for (let s = 0; s < steps; s++) {
        const t = s / steps;
        const t2 = t * t;
        const t3 = t2 * t;
        const x =
          0.5 *
          (2 * p1[0] +
            (-p0[0] + p2[0]) * t +
            (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 +
            (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3);
        const y =
          0.5 *
          (2 * p1[1] +
            (-p0[1] + p2[1]) * t +
            (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 +
            (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3);
        out.push([x, y]);
      }
    }
    out.push(pts[n - 1]);
    return out;
  };
  const taperRoot = (pts, w0, w1, fill, op = 0.88, collar = false) => {
    const sp = sampleSpline(pts, 10);
    const lens = [0];
    for (let i = 1; i < sp.length; i++) {
      lens.push(lens[i - 1] + Math.hypot(sp[i][0] - sp[i - 1][0], sp[i][1] - sp[i - 1][1]));
    }
    const total = lens[lens.length - 1] || 1;
    const left = [];
    const right = [];
    for (let i = 0; i < sp.length; i++) {
      const prev = sp[Math.max(0, i - 1)];
      const next = sp[Math.min(sp.length - 1, i + 1)];
      let dx = next[0] - prev[0];
      let dy = next[1] - prev[1];
      const mag = Math.hypot(dx, dy) || 1;
      dx /= mag;
      dy /= mag;
      const nx = -dy;
      const ny = dx;
      const u = lens[i] / total;
      let hw = 0.5 * (w0 * Math.pow(1 - u, 1.18) + w1 * u);
      if (collar && u < 0.085) hw *= 1 + 0.34 * Math.pow(1 - u / 0.085, 2);
      left.push(`${(sp[i][0] + nx * hw).toFixed(1)},${(sp[i][1] + ny * hw).toFixed(1)}`);
      right.push(`${(sp[i][0] - nx * hw).toFixed(1)},${(sp[i][1] - ny * hw).toFixed(1)}`);
    }
    right.reverse();
    return `<path d="M${left[0]} L${left.slice(1).join(' L')} L${right.join(' L')} Z" fill="${fill}" opacity="${op}"/>`;
  };
  const hair = (d, cls, w = 0.72, op = 0.52) =>
    `<path d="${d}" fill="none" class="${cls}" stroke-width="${w}" stroke-linecap="round" opacity="${op}"/>`;

  // Exact linear alignment with .leftart (0..33% -> 0..396) and .rightart (67..100% -> 804..1200)
  // Left stems: grass 33.3, wisteria 47.9, grass 77.1, poppy 87.5, buttercup 131.3, grass 154.2, bluebell 175.1, grass 212.6
  // Right stems: grass 991.6, marigold 1024.9, grass 1049.9, peony 1108.3, grass 1122.9, lavender 1150.0, forget-me-not 1162.5, grass 1168.7
  const leftMain = [
    // Coral poppy hero root + organic taproot forks + counter-braiding runners
    taperRoot([[87.5, 0], [89, 21], [116, 46], [190, 58], [302, 42], [426, 60], [540, 44], [648, 59], [738, 47]], 3.0, 0.3, 'url(#gRootL)', 0.9, true),
    taperRoot([[114, 44], [100, 78], [118, 108], [156, 130], [206, 136]], 1.75, 0.22, 'url(#gRootL)', 0.78),
    taperRoot([[110, 74], [86, 98], [74, 122]], 0.95, 0.18, 'url(#gRootL)', 0.58),
    taperRoot([[298, 43], [376, 30], [478, 43], [582, 30], [674, 41]], 1.38, 0.22, 'url(#gRootL)', 0.76),
    taperRoot([[424, 59], [506, 80], [602, 88], [696, 74]], 1.18, 0.2, 'url(#gRootL)', 0.7),
    // Organic downward anchoring forks along left runners
    taperRoot([[256, 52], [272, 76], [262, 102]], 0.95, 0.18, 'url(#gRootL)', 0.56),
    taperRoot([[466, 42], [486, 68], [504, 96]], 0.9, 0.16, 'url(#gRootL)', 0.54),
    // Wisteria sweeping anchor & long lower runner
    taperRoot([[47.9, 0], [50, 24], [72, 54], [138, 78], [248, 88], [382, 73], [516, 61], [634, 75]], 2.45, 0.28, 'url(#gRootL)', 0.86, true),
    taperRoot([[51, 24], [38, 56], [24, 84], [18, 108]], 1.35, 0.2, 'url(#gRootL)', 0.7),
    taperRoot([[138, 78], [202, 102], [286, 114], [372, 107], [446, 115]], 1.12, 0.2, 'url(#gRootL)', 0.62),
    // Buttercup branching runner
    taperRoot([[131.3, 0], [137, 23], [174, 37], [254, 30], [354, 47], [464, 34], [568, 53], [648, 45]], 2.0, 0.26, 'url(#gRootL)', 0.82, true),
    taperRoot([[137, 23], [150, 56], [182, 82], [224, 96]], 1.08, 0.18, 'url(#gRootL)', 0.64),
    // Sky bluebell upper reach + diving lateral
    taperRoot([[175.1, 0], [185, 16], [232, 25], [326, 20], [434, 31], [546, 22], [632, 35]], 2.15, 0.26, 'url(#gRootL)', 0.84, true),
    taperRoot([[185, 16], [206, 44], [258, 70], [344, 86], [440, 96], [534, 99]], 1.32, 0.2, 'url(#gRootL)', 0.66),
    // Left grass fibrous rootlets
    taperRoot([[33.3, 0], [32, 17], [24, 38], [16, 56]], 1.1, 0.18, 'url(#gRootL)', 0.6, true),
    taperRoot([[33.3, 0], [38, 15], [46, 33], [52, 49]], 0.82, 0.16, 'url(#gRootL)', 0.5),
    taperRoot([[77.1, 0], [74, 18], [64, 40], [54, 58]], 1.12, 0.18, 'url(#gRootL)', 0.58, true),
    taperRoot([[154.2, 0], [156, 17], [165, 38], [184, 54]], 1.08, 0.18, 'url(#gRootL)', 0.58, true),
    taperRoot([[212.6, 0], [218, 16], [236, 34], [264, 46]], 1.02, 0.18, 'url(#gRootL)', 0.56, true),
  ].join('');

  const rightMain = [
    // Rose peony hero root + asymmetric taproot depth + counter-braiding runners
    taperRoot([[1108.3, 0], [1106, 19], [1078, 44], [998, 56], [886, 46], [762, 59], [646, 42], [538, 57], [448, 49]], 3.0, 0.3, 'url(#gRootR)', 0.9, true),
    taperRoot([[1080, 44], [1095, 74], [1076, 102], [1038, 120], [988, 126]], 1.72, 0.22, 'url(#gRootR)', 0.78),
    taperRoot([[1088, 72], [1114, 96], [1124, 118]], 0.95, 0.18, 'url(#gRootR)', 0.58),
    taperRoot([[890, 46], [812, 35], [710, 48], [604, 34], [510, 45]], 1.38, 0.22, 'url(#gRootR)', 0.76),
    taperRoot([[766, 58], [682, 80], [586, 84], [490, 72]], 1.18, 0.2, 'url(#gRootR)', 0.7),
    // Organic downward anchoring forks along right runners
    taperRoot([[932, 50], [916, 78], [930, 104]], 0.95, 0.18, 'url(#gRootR)', 0.56),
    taperRoot([[726, 47], [708, 72], [686, 98]], 0.9, 0.16, 'url(#gRootR)', 0.54),
    // Lavender sweeping anchor & long lower runner
    taperRoot([[1150.0, 0], [1148, 22], [1124, 52], [1058, 76], [948, 84], [816, 71], [682, 64], [562, 74]], 2.45, 0.28, 'url(#gRootR)', 0.86, true),
    taperRoot([[1148, 22], [1162, 52], [1174, 80], [1180, 102]], 1.35, 0.2, 'url(#gRootR)', 0.7),
    taperRoot([[1058, 76], [996, 100], [912, 112], [828, 106], [748, 113]], 1.12, 0.2, 'url(#gRootR)', 0.62),
    // Marigold upper reach + diving lateral
    taperRoot([[1024.9, 0], [1015, 16], [968, 26], [874, 21], [766, 33], [656, 24], [566, 36]], 2.15, 0.26, 'url(#gRootR)', 0.84, true),
    taperRoot([[1015, 16], [994, 44], [940, 70], [854, 86], [758, 94], [666, 98]], 1.32, 0.2, 'url(#gRootR)', 0.66),
    // Forget-me-not delicate inward sweep
    taperRoot([[1162.5, 0], [1158, 20], [1132, 43], [1078, 62], [1002, 70]], 1.65, 0.22, 'url(#gRootR)', 0.78, true),
    // Right grass fibrous rootlets
    taperRoot([[991.6, 0], [986, 16], [968, 34], [938, 46]], 1.02, 0.18, 'url(#gRootR)', 0.56, true),
    taperRoot([[1049.9, 0], [1046, 18], [1034, 39], [1014, 54]], 1.08, 0.18, 'url(#gRootR)', 0.58, true),
    taperRoot([[1122.9, 0], [1126, 18], [1136, 40], [1146, 58]], 1.12, 0.18, 'url(#gRootR)', 0.58, true),
    taperRoot([[1168.7, 0], [1170, 16], [1177, 36], [1184, 53]], 1.08, 0.18, 'url(#gRootR)', 0.58, true),
  ].join('');

  // Gossamer tertiary root hairs & mycorrhizal fibrils bridging left and right runners
  const hairs = [
    hair('M82 32 Q66 48 56 68', 'root-hair-l', 0.75, 0.54),
    hair('M146 54 Q138 72 146 90', 'root-hair-l', 0.72, 0.5),
    hair('M226 52 Q218 72 232 88', 'root-hair-l', 0.7, 0.48),
    hair('M272 24 Q292 38 308 36', 'root-hair-l', 0.68, 0.46),
    hair('M338 46 Q356 62 378 60', 'root-hair-l', 0.68, 0.48),
    hair('M386 76 Q408 94 434 88', 'root-hair-l', 0.66, 0.44),
    hair('M466 38 Q484 52 504 48', 'root-hair-c', 0.72, 0.52),
    hair('M512 64 Q534 78 558 70', 'root-hair-c', 0.7, 0.52),
    hair('M554 28 Q574 42 598 34', 'root-hair-c', 0.72, 0.56),
    hair('M574 86 Q600 100 628 88', 'root-hair-c', 0.7, 0.5),
    hair('M602 48 Q624 60 644 52', 'root-hair-c', 0.74, 0.58),
    hair('M644 30 Q624 44 602 36', 'root-hair-c', 0.72, 0.56),
    hair('M686 64 Q664 78 640 70', 'root-hair-c', 0.7, 0.52),
    hair('M732 39 Q714 54 692 50', 'root-hair-c', 0.72, 0.52),
    hair('M814 76 Q790 94 766 88', 'root-hair-r', 0.66, 0.44),
    hair('M860 46 Q842 62 820 60', 'root-hair-r', 0.68, 0.48),
    hair('M928 24 Q908 38 890 36', 'root-hair-r', 0.68, 0.46),
    hair('M972 52 Q980 72 966 88', 'root-hair-r', 0.7, 0.48),
    hair('M1054 54 Q1062 72 1054 90', 'root-hair-r', 0.72, 0.5),
    hair('M1118 32 Q1134 48 1144 68', 'root-hair-r', 0.75, 0.54),
    // Organic curling lower tail fibrils beneath center weave
    hair('M482 96 Q518 112 558 104', 'root-hair-c', 0.62, 0.42),
    hair('M714 96 Q678 111 638 105', 'root-hair-c', 0.62, 0.42),
    hair('M558 104 Q598 116 638 105', 'root-hair-c', 0.6, 0.42),
  ].join('');

  // Subtle asymmetric mycorrhizal nexus pearls where left & right root runners actually cross
  const nexusPts = [
    [594, 31, 1.8, 0],
    [548, 47, 1.55, 1],
    [652, 45, 1.65, 2],
    [612, 68, 1.85, 3],
    [504, 62, 1.35, 4],
    [688, 63, 1.4, 5],
    [588, 86, 1.45, 6],
  ];
  const nexus = nexusPts
    .map(
      ([x, y, r, i]) =>
        `<g class="root-nexus n${i % 3}"><circle cx="${x}" cy="${y}" r="${(r * 4.4).toFixed(1)}" fill="url(#gRootBead)" opacity="0.45"/><circle cx="${x}" cy="${y}" r="${r}" class="root-bead"/></g>`,
    )
    .join('');

  return `<svg class="roots-svg" viewBox="0 0 1200 148" aria-hidden="true">
    <defs>
      <linearGradient id="gRootL" gradientUnits="userSpaceOnUse" x1="36" y1="0" x2="640" y2="54">
        <stop offset="0%" class="rs-collar"/>
        <stop offset="18%" class="rs-l1"/>
        <stop offset="68%" class="rs-l2"/>
        <stop offset="100%" class="rs-core"/>
      </linearGradient>
      <linearGradient id="gRootR" gradientUnits="userSpaceOnUse" x1="1164" y1="0" x2="560" y2="54">
        <stop offset="0%" class="rs-collar"/>
        <stop offset="18%" class="rs-r1"/>
        <stop offset="68%" class="rs-r2"/>
        <stop offset="100%" class="rs-core"/>
      </linearGradient>
      <radialGradient id="gRootMist" cx="50%" cy="32%" r="50%">
        <stop offset="0%" class="rs-mist"/>
        <stop offset="100%" stop-color="transparent"/>
      </radialGradient>
      <radialGradient id="gRootBead" cx="50%" cy="50%" r="50%">
        <stop offset="0%" class="rs-bead"/>
        <stop offset="100%" stop-color="transparent"/>
      </radialGradient>
    </defs>
    <ellipse cx="600" cy="48" rx="340" ry="52" fill="url(#gRootMist)"/>
    <g class="roots-hairs">${hairs}</g>
    <g class="roots-right">${rightMain}</g>
    <g class="roots-left">${leftMain}</g>
    <g class="roots-nexus-layer">${nexus}</g>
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
    <div class="tutorial-links" role="group" aria-label="Callosum resources (open in a new tab)">
      <a href="https://youtu.be/MnJPQFhY2jk" target="_blank" rel="noopener noreferrer">Watch on YouTube</a>
      <a href="https://github.com/patrickiben/callosum/blob/main/education/Callosum_Transcript.md" target="_blank" rel="noopener noreferrer">Transcript</a>
      <a href="https://github.com/patrickiben/callosum#personal-maps" target="_blank" rel="noopener noreferrer">GitHub</a>
    </div>
    <p class="truth">100% private in your browser · Maya &amp; Leo’s example is fictional</p></div>
    <div class="rootwork" aria-hidden="true">${rootSystem()}</div>
    <canvas id="ideaFireflies" aria-hidden="true"></canvas>`,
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
      `<div class="guide">
 <div class="tutorial-links" role="group" aria-label="Callosum resources (open in a new tab)">
   <a href="https://youtu.be/MnJPQFhY2jk" target="_blank" rel="noopener noreferrer">Watch on YouTube</a>
   <a href="https://github.com/patrickiben/callosum/blob/main/education/Callosum_Transcript.md" target="_blank" rel="noopener noreferrer">Transcript</a>
   <a href="https://github.com/patrickiben/callosum#personal-maps" target="_blank" rel="noopener noreferrer">GitHub</a>
 </div>
 <h3>1 &nbsp; Make a map</h3><p>A map is a collection of topics and the links you draw between them. Try three things you care about. Paste a list, indent topics to connect them, or use Hiking → Photography. Guided prompts and spreadsheets work too. Open a topic to add a note. Find links suggests mentions already in your text.</p>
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
