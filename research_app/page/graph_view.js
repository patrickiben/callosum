'use strict';
const label = (n) => n.t || n.l || n.title;
const pairData = () => ({ a: picks[0], b: picks[1], file: result?.file });
const key = (name, c) =>
  `<span class="key ${c}">${typeof shapeGlyphSvg === 'function' ? shapeGlyphSvg(c) : '<i></i>'}${esc(name)}</span>`;

let drawerCollapsed = false;

function traceVertexPath(ctx, x, y, r, shape) {
  ctx.beginPath();
  if (shape === 'square') {
    const s = r * 0.9;
    ctx.rect(x - s, y - s, s * 2, s * 2);
  } else if (shape === 'diamond') {
    const d = r * 1.24;
    ctx.moveTo(x, y - d);
    ctx.lineTo(x + d, y);
    ctx.lineTo(x, y + d);
    ctx.lineTo(x - d, y);
    ctx.closePath();
  } else if (shape === 'triUp') {
    const d = r * 1.24;
    ctx.moveTo(x, y - d);
    ctx.lineTo(x + d * 0.94, y + d * 0.8);
    ctx.lineTo(x - d * 0.94, y + d * 0.8);
    ctx.closePath();
  } else if (shape === 'triDown') {
    const d = r * 1.24;
    ctx.moveTo(x - d * 0.94, y - d * 0.8);
    ctx.lineTo(x + d * 0.94, y - d * 0.8);
    ctx.lineTo(x, y + d);
    ctx.closePath();
  } else {
    ctx.arc(x, y, r, 0, Math.PI * 2);
  }
}

function roundRectPath(ctx, x, y, width, height, radius) {
  const r = Math.min(radius, width / 2, height / 2);
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + width, y, x + width, y + height, r);
  ctx.arcTo(x + width, y + height, x, y + height, r);
  ctx.arcTo(x, y + height, x, y, r);
  ctx.arcTo(x, y, x + width, y, r);
  ctx.closePath();
}

const graphBox = (name, legend, warnHtml = '') =>
  `<div class="plot">
    <div class="stage-hud-left">
      <div class="plothead">${legend}</div>
      ${warnHtml}
    </div>
    <div id="canvas" role="img" aria-label="${esc(name)}."></div>
    <div class="plottools">${ib('Zoom out', 'zoom', 'minus', '0.78')}${ib('Fit graph', 'zoom', 'focus', '0')}${ib('Zoom in', 'zoom', 'plus', '1.28')}</div>
    <div class="hint" id="hover"></div>
  </div>`;

// Procedural domain-warped fBm cosmic nebula textures (baked once offline in ~12ms; zero network calls)
let nebulaCache = null;
function getNebulaTextures() {
  if (nebulaCache) return nebulaCache;
  const makeLayer = (seed, stops) => {
    const N = 160;
    const off = document.createElement('canvas');
    off.width = N;
    off.height = N;
    const c = off.getContext('2d');
    const img = c.createImageData(N, N);
    const d = img.data;
    const hash = (x, y) => {
      const s = Math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123;
      return s - Math.floor(s);
    };
    const vnoise = (x, y) => {
      const ix = Math.floor(x),
        iy = Math.floor(y),
        fx = x - ix,
        fy = y - iy;
      const ux = fx * fx * (3 - 2 * fx),
        uy = fy * fy * (3 - 2 * fy);
      const a = hash(ix, iy),
        b = hash(ix + 1, iy),
        cc = hash(ix, iy + 1),
        dd = hash(ix + 1, iy + 1);
      return a + (b - a) * ux + (cc - a) * uy + (a - b - cc + dd) * ux * uy;
    };
    const fbm = (x, y) => {
      let v = 0,
        amp = 0.52,
        freq = 1;
      for (let o = 0; o < 4; o++) {
        v += amp * vnoise(x * freq, y * freq);
        freq *= 2.02;
        amp *= 0.5;
      }
      return v;
    };
    for (let y = 0; y < N; y++) {
      const ny = (y / N) * 2 - 1;
      for (let x = 0; x < N; x++) {
        const nx = (x / N) * 2 - 1;
        const r2 = nx * nx + ny * ny;
        const radFade = Math.max(0, 1 - r2 * 0.92);
        const px = (x / N) * 3.4,
          py = (y / N) * 3.4;
        // Domain-warped fluid cloud density (Nebula / Chimera Synth feel)
        const wx = fbm(px + 1.3, py + 2.7),
          wy = fbm(px + 5.1, py + 1.9);
        const n = fbm(px + 1.55 * wx, py + 1.55 * wy);
        const wisp = Math.max(0, (n - 0.30) / 0.70);
        const density = Math.pow(wisp, 1.35) * radFade * radFade;
        const mix = Math.max(0, Math.min(1, wx));
        const r = stops[0][0] * (1 - mix) + stops[1][0] * mix;
        const g = stops[0][1] * (1 - mix) + stops[1][1] * mix;
        const b = stops[0][2] * (1 - mix) + stops[1][2] * mix;
        const idx = (y * N + x) * 4;
        d[idx] = r;
        d[idx + 1] = g;
        d[idx + 2] = b;
        d[idx + 3] = Math.round(Math.min(255, density * 225));
      }
    }
    c.putImageData(img, 0, 0);
    return off;
  };
  nebulaCache = {
    violet: makeLayer(1.7, [
      [112, 68, 224],
      [196, 86, 168],
    ]),
    teal: makeLayer(4.3, [
      [26, 146, 184],
      [56, 206, 188],
    ]),
    warm: makeLayer(8.9, [
      [232, 152, 74],
      [198, 96, 164],
    ]),
  };
  return nebulaCache;
}

function graph(nodes, edges, click) {
  const box = $('#canvas'),
    canvas = document.createElement('canvas');
  box.append(canvas);
  const ctx = canvas.getContext('2d'),
    split = nodes.some((v) => v.c === 'b' || v.c === 'ab'),
    byid = new Map();
  let k = 1,
    dx = 0,
    dy = 0,
    w = 0,
    h = 0,
    hover = null,
    focus = [],
    drag,
    visible = [],
    shown = [],
    showArrows = true,
    spill = null,
    animTime = 18.4,
    animRaf = 0,
    lastFrame = 0;
  const reducedMotion = typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
  const nebTex = getNebulaTextures();
  // Deterministic soft cosmic stardust field
  const stars = Array.from({ length: 78 }, (_, i) => {
    const h1 = Math.sin(i * 12.9898 + 4.14) * 43758.5453;
    const h2 = Math.sin(i * 78.233 + 1.73) * 28461.9123;
    const h3 = Math.sin(i * 39.425 + 9.21) * 19384.2719;
    return {
      u: h1 - Math.floor(h1),
      v: h2 - Math.floor(h2),
      r: 0.55 + (h3 - Math.floor(h3)) * 1.25,
      phase: i * 1.37,
      speed: 0.45 + (i % 7) * 0.14,
      tint: i % 3 === 0 ? '#a8d4ff' : i % 3 === 1 ? '#e2c2ff' : '#ffd8a8',
    };
  });
  const sectors = { a: [], b: [], ab: [] };
  nodes.forEach((n) => {
    n.degree = 0;
    byid.set(n.id, n);
    n.near = new Set();
  });
  for (const [u, v] of edges) {
    const a = byid.get(u),
      b = byid.get(v);
    if (a && b) {
      a.degree++;
      b.degree++;
      a.near.add(v);
      b.near.add(u);
    }
  }
  let drawnFullLabels = new Set();
  function activeWidth() {
    const hasDrawer = innerWidth > 980 && !drawerCollapsed && !!$('.inspector');
    return hasDrawer ? Math.max(320, w - 416) : w;
  }
  function brainMetrics(aw) {
    const topPad = 56,
      botPad = innerWidth > 980 ? 88 : 56,
      spanY = Math.max(180, h - topPad - botPad),
      cy = topPad + spanY * 0.49,
      ry = Math.min(spanY * 0.46, aw * 0.41),
      rx = Math.min(aw * 0.455, ry * 1.15);
    return { cx: aw * 0.5, cy, rx, ry, topPad, botPad, spanY };
  }
  // Invisible anatomical dorsal cerebral hemisphere layout envelope (zero drawn outline — pure constellation geometry!)
  function hemiEnvelope(ny) {
    const t = Math.max(-0.96, Math.min(0.96, ny));
    const ellipse = Math.sqrt(Math.max(0.02, 1 - t * t));
    const frontTaper = t < 0 ? 0.84 + 0.14 * (1 + t) : 0.98 - 0.07 * t;
    const sylvianDip = -0.055 * Math.exp(-Math.pow((t + 0.36) / 0.18, 2));
    const parietalSwell = 0.055 * Math.exp(-Math.pow((t - 0.16) / 0.34, 2));
    const outer = Math.min(0.97, Math.max(0.24, ellipse * (frontTaper + sylvianDip + parietalSwell)));
    const inner = 0.16 + 0.06 * Math.pow(Math.abs(t), 3.0);
    return { inner, outer };
  }
  // Living volumetric Nebula atmosphere + un-outlined bioluminescent hemisphere clouds & corpus callosum light stream
  function drawNebulaConnectomeField(ctx, bm, pal, dimmed = false) {
    const { cx, cy, rx, ry } = bm;
    const dimScale = dimmed ? 0.52 : 1;
    const t = animTime;

    // 1. Deep swirling procedural Nebula clouds (50% of Nebula / Chimera Synth atmosphere — zero flat wall!)
    if (pal.dark) {
      ctx.save();
      ctx.globalCompositeOperation = 'screen';
      const driftX1 = Math.sin(t * 0.11) * 28,
        driftY1 = Math.cos(t * 0.09) * 22;
      const driftX2 = Math.cos(t * 0.08) * 32,
        driftY2 = Math.sin(t * 0.10) * 24;
      const span = Math.max(w, h) * 0.96;

      ctx.globalAlpha = 0.45 * dimScale;
      ctx.drawImage(nebTex.violet, w * 0.14 - span * 0.42 + driftX1, h * 0.36 - span * 0.42 + driftY1, span * 0.92, span * 0.86);

      ctx.globalAlpha = 0.38 * dimScale;
      ctx.drawImage(nebTex.teal, w * 0.62 - span * 0.40 + driftX2, h * 0.52 - span * 0.44 + driftY2, span * 0.90, span * 0.86);

      ctx.globalAlpha = 0.22 * dimScale;
      ctx.drawImage(nebTex.warm, cx + rx * 0.25 - span * 0.30 - driftX1 * 0.6, cy - span * 0.32 + driftY2 * 0.5, span * 0.68, span * 0.68);
      ctx.restore();

      // Whisper-soft twinkling cosmic stardust across the open stage
      ctx.save();
      for (const st of stars) {
        const sx = ((st.u * w + dx * 0.12) % w + w) % w;
        const sy = ((st.v * h + dy * 0.12) % h + h) % h;
        const tw = 0.35 + 0.65 * Math.pow(0.5 + 0.5 * Math.sin(t * st.speed + st.phase), 2);
        ctx.globalAlpha = (0.14 + 0.36 * tw) * dimScale;
        ctx.fillStyle = st.tint;
        ctx.beginPath();
        ctx.arc(sx, sy, st.r, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    }

    if (!split) return;

    // 2. Un-outlined bioluminescent cortical nebula clouds cradling the two knowledge-graph hemispheres (ZERO outline, ZERO sharp edges!)
    ctx.save();
    ctx.translate(cx + dx, cy + dy);
    ctx.scale(k, k);
    ctx.translate(-cx, -cy);

    const breathe = 1 + 0.025 * Math.sin(t * 0.42);
    const drawSoftCloud = (x0, y0, r0, col, alpha) => {
      const g = ctx.createRadialGradient(x0, y0, 2, x0, y0, r0 * breathe);
      g.addColorStop(0, col);
      g.addColorStop(0.45, col);
      g.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.globalAlpha = alpha * dimScale;
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(x0, y0, r0 * breathe, 0, Math.PI * 2);
      ctx.fill();
    };

    if (pal.dark) ctx.globalCompositeOperation = 'lighter';
    // Organic multi-lobed cloud constellations matching frontal, temporal-parietal, and occipital regions (pure light, zero border!)
    const lobes = [
      { fx: 0.44, fy: -0.52, r: 0.50, a: pal.dark ? 0.095 : 0.065 },
      { fx: 0.56, fy:  0.04, r: 0.58, a: pal.dark ? 0.110 : 0.070 },
      { fx: 0.46, fy:  0.54, r: 0.48, a: pal.dark ? 0.085 : 0.060 },
    ];
    for (const side of [-1, 1]) {
      const col = side < 0 ? pal.a : pal.b;
      const sideGain = pal.dark ? (side < 0 ? 1.0 : 0.88) : 1.0;
      for (const lb of lobes) {
        drawSoftCloud(cx + side * rx * lb.fx, cy + ry * lb.fy, rx * lb.r, col, lb.a * sideGain);
      }
    }

    // 3. Soft shimmering Corpus Callosum river of gossamer energy wisps bridging the midline cleft
    const ccW = Math.max(66, rx * 0.34);
    const ccH = ry * 0.54;
    drawSoftCloud(cx, cy, Math.max(ccW * 1.15, ccH * 0.92), pal.ab, pal.dark ? 0.11 : 0.055);

    const wispGrad = ctx.createLinearGradient(cx - ccW * 1.45, cy, cx + ccW * 1.45, cy);
    wispGrad.addColorStop(0, 'rgba(0,0,0,0)');
    wispGrad.addColorStop(0.22, pal.a);
    wispGrad.addColorStop(0.5, pal.ab);
    wispGrad.addColorStop(0.78, pal.b);
    wispGrad.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.strokeStyle = wispGrad;
    ctx.lineCap = 'round';
    for (let i = -5; i <= 5; i++) {
      const f = i / 5;
      const absF = Math.abs(f);
      const yy = cy + f * ccH * 0.86;
      const wave = Math.sin(t * 0.55 + i * 0.85) * 6;
      const fanY = f * ry * (0.09 + 0.17 * absF * absF);
      const span = ccW * (0.85 + 0.58 * absF * absF);
      ctx.globalAlpha = (pal.dark ? 0.17 - 0.07 * absF : 0.12 - 0.05 * absF) * dimScale;
      ctx.lineWidth = (1.35 - 0.4 * absF) / Math.sqrt(k);
      ctx.beginPath();
      ctx.moveTo(cx - span, yy + fanY);
      ctx.quadraticCurveTo(cx, yy - fanY * 0.32 + wave, cx + span, yy + fanY);
      ctx.stroke();
    }
    ctx.restore();
  }
  function layout() {
    for (const arr of Object.values(sectors)) arr.length = 0;
    const aw = activeWidth();
    const bm = brainMetrics(aw);
    const { cx, cy, rx, ry, topPad, botPad, spanY } = bm;
    const keep = new Set(focus.flatMap((id) => [id, ...(byid.get(id)?.near || [])]));
    const weight = (n) => (focus.includes(n.id) ? 1e7 : keep.has(n.id) ? 1e6 : n.degree + (n.c === 'ab' ? 12 : 0));
    visible = [...nodes].sort((a, b) => weight(b) - weight(a)).slice(0, 180);
    const ids = new Set(visible.map((n) => n.id));
    shown = edges.filter(([u, v]) => ids.has(u) && ids.has(v) && u !== v);
    for (const n of visible) sectors[n.c].push(n);

    // 1. Place Glue (Corpus Callosum) anchors squarely along the midline spine first
    const glueArr = sectors.ab;
    const gluePos = new Map();
    glueArr.forEach((v, i) => {
      const m = Math.max(1, glueArr.length);
      const frac = m === 1 ? 0 : (i + 0.5) / m - 0.5;
      v.ax = cx;
      v.x = cx;
      v.y = cy + frac * ry * 0.96;
      v.ay = v.y;
      gluePos.set(v.id, v.y);
    });

    // 2. Topology-aware cortical seeding inside left & right hemispheres to minimize edge crossings:
    //    Nodes directly linked to Corpus Callosum anchors seed in the medial-associative cortex near their anchor's y;
    //    peripheral notes seed organically along the outer cortical mantle.
    for (const c of ['a', 'b']) {
      const arr = sectors[c];
      const m = Math.max(1, arr.length);
      if (!split) {
        arr.forEach((v, i) => {
          const t = i * 2.39996 + 0.35;
          const r = Math.sqrt((i + 0.35) / m);
          v.ax = cx;
          v.ay = cy;
          v.x = cx + Math.cos(t) * r * aw * 0.34;
          v.y = cy + Math.sin(t) * r * spanY * 0.40;
        });
        continue;
      }
      const side = c === 'a' ? -1 : 1;
      const scored = arr.map((v, idx) => {
        const gYs = [];
        for (const nb of v.near) if (gluePos.has(nb)) gYs.push(gluePos.get(nb));
        const hasGlue = gYs.length > 0;
        const prefY = hasGlue ? gYs.reduce((s, y0) => s + y0, 0) / gYs.length : cy + (((idx + 0.5) / m) - 0.5) * ry * 1.44;
        return { v, hasGlue, prefY };
      });
      scored.sort((p, q) => p.prefY - q.prefY);
      scored.forEach(({ v, hasGlue }, i) => {
        const ny = -0.74 + (1.48 * (i + 0.5)) / m;
        const env = hemiEnvelope(ny);
        const padIn = env.inner + 0.05;
        const padOut = Math.max(padIn + 0.10, env.outer - 0.12);
        // Medial band for callosal neighbors, lateral mantle for deeper cortical notes (staggered to avoid vertical stacks)
        const stagger = ((i % 3) - 1) * 0.08;
        const fracR = hasGlue ? 0.24 + ((i % 2) * 0.18) : 0.62 + stagger;
        const nx = padIn + (padOut - padIn) * Math.max(0.12, Math.min(0.92, fracR));
        v.ax = cx + side * rx * nx;
        v.ay = cy + ry * ny;
        v.x = v.ax;
        v.y = v.ay;
      });
    }

    const ideal = Math.max(58, Math.min(120, Math.sqrt((aw * spanY) / Math.max(1, visible.length)) * 0.78));
    for (let turn = 0; turn < 120; turn++) {
      const heat = 1 - turn / 120;
      for (const a of visible) {
        if (split && a.c === 'ab') {
          a.fx = (cx - a.x) * 0.72;
          a.fy = (a.ay - a.y) * 0.06;
        } else {
          a.fx = (a.ax - a.x) * 0.055;
          a.fy = (a.ay - a.y) * 0.032;
        }
      }
      for (let i = 0; i < visible.length; i++)
        for (let j = 0; j < i; j++) {
          const a = visible[i],
            b = visible[j],
            // Stronger horizontal repulsion keeps horizontal node labels cleanly separated
            x = (a.x - b.x) * 0.56,
            y = a.y - b.y,
            d = Math.sqrt(x * x + y * y) || 1;
          const f = Math.min(0.84, (ideal * ideal * 3.5) / (d * d * d)) + (d < ideal * 0.72 ? 0.12 : 0);
          a.fx += x * f;
          b.fx -= x * f;
          a.fy += y * f;
          b.fy -= y * f;
        }
      for (const [u, v] of shown) {
        const a = byid.get(u),
          b = byid.get(v),
          x = a.x - b.x,
          y = a.y - b.y,
          d = Math.hypot(x, y) || 1;
        const isBridgeEdge = split && (a.c === 'ab' || b.c === 'ab' || a.c !== b.c);
        const targetD = isBridgeEdge ? ideal * 1.25 : ideal;
        const f = ((d - targetD) * (isBridgeEdge ? 0.026 : 0.038)) / d;
        a.fx -= x * f;
        b.fx += x * f;
        a.fy -= y * f;
        b.fy += y * f;
      }
      visible.forEach((v) => {
        v.x += Math.max(-11, Math.min(11, v.fx)) * heat;
        v.y += Math.max(-11, Math.min(11, v.fy)) * heat;
        if (split) {
          const minY = cy - ry * 0.78,
            maxY = cy + ry * 0.78;
          v.y = Math.min(maxY, Math.max(minY, v.y));
          if (v.c === 'ab') {
            // Keep Glue anchors squarely centered on the Corpus Callosum midline spine
            v.x = Math.min(cx + rx * 0.012, Math.max(cx - rx * 0.012, v.x));
            v.y = Math.min(cy + ry * 0.52, Math.max(cy - ry * 0.52, v.y));
          } else {
            const ny = (v.y - cy) / ry;
            const env = hemiEnvelope(ny);
            const padIn = env.inner + 0.05,
              padOut = Math.max(padIn + 0.10, env.outer - 0.12);
            if (v.c === 'a') {
              v.x = Math.min(cx - rx * padIn, Math.max(cx - rx * padOut, v.x));
            } else {
              v.x = Math.max(cx + rx * padIn, Math.min(cx + rx * padOut, v.x));
            }
          }
        } else {
          v.x = Math.min(aw * 0.90, Math.max(aw * 0.10, v.x));
          v.y = Math.min(h - botPad, Math.max(topPad, v.y));
        }
      });
    }
    draw();
  }
  function draw() {
    const pal = typeof getGraphPalette === 'function'
      ? getGraphPalette()
      : {
          a: '#7ab8ee',
          b: '#eba752',
          ab: '#dfa0cc',
          sender: '#eba752',
          neutral: '#8e94ab',
          receiver: '#7ab8ee',
          dark: true,
          ink: '#eef0f8',
          paper: '#0c101d',
          halo: 'rgba(12, 16, 29, 0.86)',
          edge: '#586084',
          unmapped: '#2d334f',
          shapes: true,
          edgePatterns: false,
          quietEdges: false,
          mono: false,
        };
    const colors = { a: pal.a, b: pal.b, ab: pal.ab };
    const ink = pal.ink,
      paper = pal.paper,
      aw = activeWidth(),
      bm = brainMetrics(aw);
    ctx.clearRect(0, 0, w, h);

    const hi = new Set(hover ? [hover, ...byid.get(hover).near] : focus);
    drawNebulaConnectomeField(ctx, bm, pal, hi.size > 0);
    const spillMax = spill ? Math.max(1, ...[...spill.map.values()].map(Math.abs)) : 1;
    const nodeColor = (v) => {
      if (spill) {
        if (!spill.map.has(v.id)) return pal.unmapped;
        const net = spill.map.get(v.id);
        if (net > 0.5) return pal.sender;
        if (net < -0.5) return pal.receiver;
        return pal.neutral;
      }
      return colors[v.c];
    };
    const nodeShape = (v) => {
      if (!pal.shapes) return 'circle';
      if (spill) {
        if (!spill.map.has(v.id)) return 'circle';
        const net = spill.map.get(v.id);
        if (net > 0.5) return 'triUp';
        if (net < -0.5) return 'triDown';
        return 'circle';
      }
      return v.c === 'ab' ? 'diamond' : v.c === 'b' ? 'square' : 'circle';
    };
    for (const n of visible) {
      n.px = bm.cx + (n.x - bm.cx) * k + dx;
      n.py = bm.cy + (n.y - bm.cy) * k + dy;
      const baseR = Math.min(7.2, 3.6 + 1.0 * Math.sqrt(n.degree)) * (nodes.length > 70 ? 0.72 : 1);
      n.radius =
        spill && spill.map.has(n.id)
          ? baseR * (0.85 + 0.55 * Math.min(1, Math.abs(spill.map.get(n.id)) / spillMax))
          : baseR;
    }
    const drawArrows = showArrows || !!spill;
    const baseEdgeAlpha = pal.quietEdges ? 0.14 : pal.dark ? 0.36 : 0.42;
    const dimEdgeAlpha = pal.quietEdges ? 0.05 : 0.11;
    const worldCx = bm.cx + dx,
      worldCy = bm.cy + dy;
    const pulses = [];
    for (let ei = 0; ei < shown.length; ei++) {
      const edge = shown[ei];
      const [rawU, rawV, directed = true, edgeOrigin = 'a'] = edge;
      const u = spill?.reversed && directed ? rawV : rawU;
      const v = spill?.reversed && directed ? rawU : rawV;
      const a = byid.get(u),
        b = byid.get(v),
        on = hi.has(u) && hi.has(v),
        isCallosal = split && (a.c === 'ab' || b.c === 'ab' || a.c !== b.c);

      // Gentle organic Bezier curves (commissural arcs bridge smoothly across the central Corpus Callosum)
      const mx = (a.px + b.px) * 0.5,
        my = (a.py + b.py) * 0.5,
        ex = b.px - a.px,
        ey = b.py - a.py;
      let cpx, cpy;
      if (isCallosal) {
        const archDir = my < worldCy ? -1 : 1;
        const archMag = Math.min(50, Math.hypot(ex, ey) * 0.15);
        cpx = mx + (worldCx - mx) * 0.18;
        cpy = my + archDir * archMag;
      } else {
        const curveSign = a.c === 'a' ? -0.10 : 0.10;
        cpx = mx - ey * curveSign;
        cpy = my + ex * curveSign;
      }

      const useGrad = (on || (isCallosal && !pal.mono)) && (a.px !== b.px || a.py !== b.py);
      let strokeStyle;
      if (useGrad) {
        const lg = ctx.createLinearGradient(a.px, a.py, b.px, b.py);
        lg.addColorStop(0, nodeColor(a));
        lg.addColorStop(1, nodeColor(b));
        strokeStyle = lg;
      } else {
        strokeStyle = pal.dark ? (a.c === 'a' ? pal.a : a.c === 'b' ? pal.b : pal.edge) : pal.edge;
      }

      if (pal.edgePatterns) {
        ctx.setLineDash(!directed || edgeOrigin === 'x' ? [2.2, 3.2] : edgeOrigin === 'b' ? [5.5, 3.5] : []);
      } else if (!directed) {
        ctx.setLineDash([3, 3]);
      } else {
        ctx.setLineDash([]);
      }

      // Delicate gossamer bioluminescent bloom behind active & callosal axonal threads
      if (pal.dark && !pal.quietEdges && (on || (isCallosal && !hi.size))) {
        ctx.save();
        ctx.globalCompositeOperation = 'lighter';
        ctx.strokeStyle = strokeStyle;
        ctx.globalAlpha = on ? 0.24 : 0.12;
        ctx.lineWidth = on ? 3.4 : 2.3;
        ctx.beginPath();
        ctx.moveTo(a.px, a.py);
        ctx.quadraticCurveTo(cpx, cpy, b.px, b.py);
        ctx.stroke();
        ctx.restore();
      }

      // Razor-fine inner axonal filament
      ctx.strokeStyle = strokeStyle;
      ctx.globalAlpha = on ? 0.92 : hi.size ? dimEdgeAlpha : isCallosal ? Math.min(0.68, baseEdgeAlpha + 0.26) : baseEdgeAlpha * 0.74;
      ctx.lineWidth = on ? 1.55 : isCallosal ? 1.05 : 0.78;
      ctx.beginPath();
      ctx.moveTo(a.px, a.py);
      ctx.quadraticCurveTo(cpx, cpy, b.px, b.py);
      ctx.stroke();
      ctx.setLineDash([]);

      if (drawArrows && directed && (on || (!pal.quietEdges && nodes.length < 180))) {
        const ang = Math.atan2(b.py - cpy, b.px - cpx),
          x = b.px - (b.radius + 4.8) * Math.cos(ang),
          y = b.py - (b.radius + 4.8) * Math.sin(ang);
        ctx.beginPath();
        for (const s of [-1, 1]) {
          ctx.moveTo(x, y);
          ctx.lineTo(x - 5.2 * Math.cos(ang + s * 0.50), y - 5.2 * Math.sin(ang + s * 0.50));
        }
        ctx.stroke();
      }

      // Queue synaptic action-potential light pulses gliding along callosal & focused pathways
      if (!pal.quietEdges && (on || (isCallosal && !hi.size) || (!hi.size && ei % 3 === 0 && shown.length <= 120))) {
        pulses.push({ a, b, cpx, cpy, on, isCallosal, ei });
      }
    }

    // Render animated synaptic light pearls & glowing comet tails traveling along the curved pathways
    if (pulses.length) {
      ctx.save();
      if (pal.dark) ctx.globalCompositeOperation = 'lighter';
      for (const p of pulses) {
        const speed = p.on ? 0.34 : p.isCallosal ? 0.19 : 0.13;
        const u = (animTime * speed + p.ei * 0.371) % 1;
        const inv = 1 - u;
        const px = inv * inv * p.a.px + 2 * inv * u * p.cpx + u * u * p.b.px;
        const py = inv * inv * p.a.py + 2 * inv * u * p.cpy + u * u * p.b.py;
        const col = u < 0.5 ? nodeColor(p.a) : nodeColor(p.b);
        const fade = Math.sin(u * Math.PI);
        const pr = p.on ? 2.4 : p.isCallosal ? 1.85 : 1.35;
        if (pal.dark) {
          const g = ctx.createRadialGradient(px, py, 0.2, px, py, pr * 3.4);
          g.addColorStop(0, '#ffffff');
          g.addColorStop(0.35, col);
          g.addColorStop(1, 'rgba(0,0,0,0)');
          ctx.globalAlpha = fade * (p.on ? 0.85 : p.isCallosal ? 0.60 : 0.34);
          ctx.fillStyle = g;
          ctx.beginPath();
          ctx.arc(px, py, pr * 3.4, 0, Math.PI * 2);
          ctx.fill();
        } else {
          ctx.globalAlpha = fade * (p.on ? 0.82 : p.isCallosal ? 0.58 : 0.35);
          ctx.fillStyle = col;
          ctx.beginPath();
          ctx.arc(px, py, pr * 0.95, 0, Math.PI * 2);
          ctx.fill();
        }
      }
      ctx.restore();
    }

    ctx.setLineDash([]);
    ctx.globalAlpha = 1;
    const boxes = [];
    for (let vi = 0; vi < visible.length; vi++) {
      const v = visible[vi];
      const on = hi.has(v.id),
        r = v.radius,
        inSpill = !spill || spill.map.has(v.id),
        col = nodeColor(v),
        shp = nodeShape(v),
        isGlue = v.c === 'ab';
      const dimNode = (hi.size && !on) || !inSpill;
      ctx.globalAlpha = dimNode ? 0.24 : 1;
      const isFocal = on || isGlue || (spill && spill.map.has(v.id) && Math.abs(spill.map.get(v.id)) > spillMax * 0.45);
      const pulseBreath = 1 + 0.06 * Math.sin(animTime * 1.4 + vi * 0.9);

      // Chimera-Synth inspired multi-stage additive bioluminescent node bloom
      if (pal.dark && !dimNode) {
        ctx.save();
        ctx.globalCompositeOperation = 'lighter';
        // Wide soft cosmic halo
        const outerR = (r + (on ? 26 : isFocal ? 20 : 14)) * pulseBreath;
        const gOuter = ctx.createRadialGradient(v.px, v.py, r * 0.2, v.px, v.py, outerR);
        gOuter.addColorStop(0, col);
        gOuter.addColorStop(0.45, col);
        gOuter.addColorStop(1, 'rgba(0, 0, 0, 0)');
        ctx.fillStyle = gOuter;
        ctx.globalAlpha = on ? 0.44 : isFocal ? 0.30 : 0.19;
        ctx.beginPath();
        ctx.arc(v.px, v.py, outerR, 0, Math.PI * 2);
        ctx.fill();

        // Tight luminous corona
        const innerR = r + (on ? 10 : isFocal ? 8 : 5.5);
        const gInner = ctx.createRadialGradient(v.px, v.py, r * 0.1, v.px, v.py, innerR);
        gInner.addColorStop(0, '#ffffff');
        gInner.addColorStop(0.42, col);
        gInner.addColorStop(1, 'rgba(0, 0, 0, 0)');
        ctx.fillStyle = gInner;
        ctx.globalAlpha = on ? 0.62 : isFocal ? 0.42 : 0.26;
        ctx.beginPath();
        ctx.arc(v.px, v.py, innerR, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      } else if (isFocal && !dimNode) {
        ctx.save();
        const glowR = r + (on ? 16 : 12);
        const g = ctx.createRadialGradient(v.px, v.py, r * 0.35, v.px, v.py, glowR);
        g.addColorStop(0, col);
        g.addColorStop(1, 'rgba(0,0,0,0)');
        ctx.fillStyle = g;
        ctx.globalAlpha = on ? 0.28 : 0.16;
        ctx.beginPath();
        ctx.arc(v.px, v.py, glowR, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }

      // Vivid CVD-safe geometric node body (circle = Vault A, diamond = Glue, square = Vault B)
      ctx.fillStyle = col;
      traceVertexPath(ctx, v.px, v.py, r, shp);
      ctx.fill();
      ctx.strokeStyle = pal.dark ? 'rgba(255, 255, 255, 0.42)' : paper;
      ctx.lineWidth = pal.dark ? 1.1 : 1.5;
      ctx.lineJoin = 'round';
      ctx.stroke();

      // Luminous specular starlight core inside each dark-mode orb (Chimera Synth jewel feel)
      if (pal.dark && !dimNode) {
        const coreR = isGlue || on ? r * 0.55 : r * 0.42;
        const cg = ctx.createRadialGradient(v.px - r * 0.16, v.py - r * 0.16, 0.2, v.px, v.py, coreR);
        cg.addColorStop(0, 'rgba(255, 255, 255, 0.92)');
        cg.addColorStop(1, 'rgba(255, 255, 255, 0)');
        ctx.fillStyle = cg;
        ctx.beginPath();
        ctx.arc(v.px, v.py, coreR, 0, Math.PI * 2);
        ctx.fill();
      } else if (isGlue || on) {
        ctx.fillStyle = paper;
        ctx.beginPath();
        ctx.arc(v.px, v.py, 2.0, 0, Math.PI * 2);
        ctx.fill();
      }

      if (pal.mono && v.c === 'b' && !spill) {
        ctx.strokeStyle = paper;
        ctx.lineWidth = 1.4;
        traceVertexPath(ctx, v.px, v.py, Math.max(2, r * 0.52), 'square');
        ctx.stroke();
      }

      // Chimera-style delicate orbital degree pips hugging hub nodes (visual degree encoding + cosmic refinement)
      if (!dimNode && v.degree >= 2 && visible.length <= 80) {
        const pipCount = Math.min(5, v.degree);
        const orbitR = r + (isGlue ? 6.2 : 5.2);
        const baseAngle = v.c === 'a' ? Math.PI * 0.85 : v.c === 'b' ? -Math.PI * 0.15 : -Math.PI * 0.5;
        ctx.save();
        if (pal.dark) ctx.globalCompositeOperation = 'lighter';
        for (let pi = 0; pi < pipCount; pi++) {
          const ang = baseAngle + (pi - (pipCount - 1) / 2) * 0.34;
          const sx = v.px + Math.cos(ang) * orbitR;
          const sy = v.py + Math.sin(ang) * orbitR;
          ctx.globalAlpha = (on ? 0.95 : 0.62) * (0.75 + 0.25 * Math.sin(animTime * 1.8 + vi + pi));
          ctx.fillStyle = pal.dark ? '#eef4ff' : col;
          ctx.beginPath();
          ctx.arc(sx, sy, on ? 1.55 : 1.2, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.restore();
      }

      boxes.push({ owner: v.id, l: v.px - r - 3, t: v.py - r - 3, r: v.px + r + 3, b: v.py + r + 3 });
    }
    // Airy whisper-light floating Avenir Next labels (small, soft shadow glow, generous breathing margin, zero clunky outlines)
    drawnFullLabels = new Set();
    const labelHalo = pal.dark ? 'rgba(13, 18, 36, 0.72)' : 'rgba(250, 250, 252, 0.90)';
    const minYBound = 48;
    const maxYBound = innerWidth > 980 ? h - 88 : h - 24;
    const collides = (owner, l, t0, r0, b0) =>
      boxes.some((bx) => bx.owner !== owner && r0 > bx.l && l < bx.r && b0 > bx.t && t0 < bx.b);
    const labelOrder = [...visible].sort(
      (a, b) =>
        Number(hi.has(b.id)) - Number(hi.has(a.id)) ||
        Number(b.c === 'ab') - Number(a.c === 'ab') ||
        b.degree - a.degree,
    );
    for (const v of labelOrder) {
      const on = hi.has(v.id),
        isGlue = v.c === 'ab',
        prominent = on || isGlue,
        truncated = v.name.length > 28,
        t = truncated ? v.name.slice(0, 27) + '…' : v.name;
      const fontSize = prominent ? 10.0 : 9.2;
      ctx.font = `${prominent ? 400 : 300} ${fontSize}px 'Helvetica Neue','Avenir Next',sans-serif`;
      const tw = ctx.measureText(t).width,
        padX = 8,
        padY = 4,
        halfW = tw / 2 + padX,
        r = v.radius;
      if (v.px < 10 || v.px > aw - 10 || v.py < 24 || v.py > h - 18) continue;

      // Consistent rhythm: primarily tucked cleanly beneath each orb (outward side only if crowded below)
      const outDir = v.c === 'a' ? -1 : v.c === 'b' ? 1 : 0;
      const candidates = [
        { x: Math.max(halfW + 12, Math.min(aw - halfW - 12, v.px)), y: v.py + r + 13.5, align: 'center' },
      ];
      if (outDir !== 0) {
        candidates.push({
          x: v.px + outDir * (r + 10),
          y: v.py + 3.2,
          align: outDir < 0 ? 'right' : 'left',
        });
      }
      candidates.push({
        x: Math.max(halfW + 12, Math.min(aw - halfW - 12, v.px)),
        y: v.py - r - 7.5,
        align: 'center',
      });
      let chosen = null;
      for (const cand of candidates) {
        const l = cand.align === 'center' ? cand.x - halfW : cand.align === 'left' ? cand.x - padX : cand.x - tw - padX;
        const r0 = cand.align === 'center' ? cand.x + halfW : cand.align === 'left' ? cand.x + tw + padX : cand.x + padX;
        const t0 = cand.y - fontSize - padY * 0.5;
        const b0 = cand.y + padY;
        if (l < 10 || r0 > aw - 10 || t0 < minYBound || b0 > maxYBound) continue;
        if (!collides(v.id, l, t0, r0, b0)) {
          chosen = { ...cand, l, t0, r0, b0 };
          break;
        }
      }
      if (!chosen && on) {
        const cx0 = Math.max(halfW + 12, Math.min(aw - halfW - 12, v.px));
        const cy0 = Math.min(maxYBound - 4, Math.max(minYBound + 12, v.py + r + 13.5));
        chosen = { x: cx0, y: cy0, align: 'center', l: cx0 - halfW, t0: cy0 - fontSize - 2, r0: cx0 + halfW, b0: cy0 + 4 };
      }
      if (!chosen) continue;

      boxes.push({ owner: v.id, l: chosen.l, t: chosen.t0, r: chosen.r0, b: chosen.b0 });
      if (!truncated) drawnFullLabels.add(v.id);
      ctx.save();
      ctx.textAlign = chosen.align;
      ctx.globalAlpha = hi.size && !on ? 0.20 : on ? 0.98 : isGlue ? 0.88 : 0.68;
      if (pal.dark) {
        ctx.shadowColor = 'rgba(8, 12, 26, 0.96)';
        ctx.shadowBlur = 5;
      } else {
        ctx.strokeStyle = labelHalo;
        ctx.lineWidth = 2.2;
        ctx.lineJoin = 'round';
        ctx.miterLimit = 2;
        ctx.strokeText(t, chosen.x, chosen.y);
      }
      ctx.fillStyle = ink;
      ctx.fillText(t, chosen.x, chosen.y);
      ctx.restore();
    }
    ctx.textAlign = 'center';
    ctx.globalAlpha = 1;
  }
  function tick(now) {
    animRaf = requestAnimationFrame(tick);
    if (document.hidden || drag) return;
    if (now - lastFrame < 32) return;
    const dt = lastFrame ? Math.min(0.08, (now - lastFrame) / 1000) : 0.032;
    lastFrame = now;
    animTime += dt;
    draw();
  }
  function size() {
    w = Math.max(240, box.clientWidth);
    h = Math.max(240, box.clientHeight);
    const z = Math.min(2, devicePixelRatio || 1);
    canvas.width = w * z;
    canvas.height = h * z;
    ctx.setTransform(z, 0, 0, z, 0, 0);
    layout();
  }
  const hit = (e) => visible.find((v) => Math.hypot(e.offsetX - v.px, e.offsetY - v.py) < v.radius + 10);
  canvas.onpointerdown = (e) => {
    drag = { x: e.offsetX - dx, y: e.offsetY - dy, u: e.offsetX, v: e.offsetY };
    canvas.classList.add('drag');
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove = (e) => {
    if (drag) {
      dx = e.offsetX - drag.x;
      dy = e.offsetY - drag.y;
      draw();
      return;
    }
    const n = hit(e);
    const hEl = $('#hover');
    // Never show a duplicate hover tooltip if the node's full label is already cleanly visible on canvas
    const showHint = Boolean(n && !drawnFullLabels.has(n.id));
    if (showHint && hEl) {
      hEl.style.left = Math.min(w - 220, Math.max(12, e.offsetX + 14)) + 'px';
      hEl.style.top = Math.max(12, e.offsetY - 12) + 'px';
    }
    if (hover === n?.id) return;
    hover = n?.id;
    if (hEl) {
      hEl.textContent = showHint ? n.name : '';
      hEl.classList.toggle('on', showHint);
    }
    draw();
  };
  canvas.onpointerleave = () => {
    hover = null;
    const hEl = $('#hover');
    if (hEl) {
      hEl.textContent = '';
      hEl.classList.remove('on');
    }
    draw();
  };
  canvas.onpointercancel = () => {
    drag = null;
    canvas.classList.remove('drag');
  };
  canvas.onpointerup = (e) => {
    const n = hit(e),
      m = drag;
    drag = null;
    canvas.classList.remove('drag');
    hover = null;
    const hEl = $('#hover');
    if (hEl) hEl.classList.remove('on');
    if (m && n && Math.hypot(e.offsetX - m.u, e.offsetY - m.v) < 7) Promise.resolve(click(n)).catch(fail);
    draw();
  };
  let sizeRaf = 0;
  const ro = new ResizeObserver(() => {
    cancelAnimationFrame(sizeRaf);
    sizeRaf = requestAnimationFrame(size);
  });
  ro.observe(box);
  size();
  if (!reducedMotion) animRaf = requestAnimationFrame(tick);
  return {
    draw,
    relayout: () => {
      dx = dy = 0;
      k = 1;
      layout();
    },
    destroy: () => {
      cancelAnimationFrame(sizeRaf);
      cancelAnimationFrame(animRaf);
      ro.disconnect();
    },
    zoom: (z) => {
      if (!z) {
        dx = dy = 0;
        k = 1;
      } else k = Math.max(0.55, Math.min(k * z, 4));
      draw();
    },
    focus: (ids) => {
      focus = ids;
      hover = null;
      if (ids.some((id) => !visible.find((n) => id === n.id))) layout();
      else draw();
    },
    setArrows: (v) => {
      showArrows = !!v;
      draw();
    },
    setSpill: (s) => {
      spill = s;
      draw();
    },
  };
}

let filter = 'pairs',
  sel = null,
  term = '',
  indexMap,
  limit = 40,
  arrowsOn = true,
  mainSpill = null,
  ruleBData = null,
  ruleBRate = 0.05;

const modes = {
  pairs: 'Bridges',
  ruleb: 'Rule B',
  matches: 'Glue',
  similar: 'Lexical',
  across: 'Model',
  manual: 'Pair',
  decisions: 'Marks',
};

async function analyze(mode = 'compare', restore = false) {
  if (!picks[0] || !picks[1] || picks[0] === picks[1]) throw Error('Select two distinct vaults.');
  await waiting(
    mode === 'connect' ? 'Fitting 5-fold link-held-out ridge logistic model…' : 'Computing pushout join & structural scores…',
    async () => {
      const r = await api('analyze', { ...pairData(), mode });
      result = r;
      ruleBData = null;
      if (!restore) {
        sel = null;
        term = '';
        limit = 40;
        arrowsOn = true;
        mainSpill = null;
        if (typeof resetTopologyState === 'function') resetTopologyState();
        filter =
          mode === 'connect'
            ? 'across'
            : mode === 'similar'
              ? 'similar'
              : entries('pairs').length
                ? 'pairs'
                : entries('matches').length
                  ? 'matches'
                  : 'manual';
      }
      compareView();
    },
  );
}

function entries(k) {
  const r = result;
  if (!r) return [];
  const raw =
    {
      matches: [...r.glue, ...(r.ambiguous || []).map((x) => ({ ...x, uncertain: true }))],
      pairs: r.scored,
      ruleb: ruleBData?.proposals || [],
      similar: r.similar?.candidates,
      across: r.connect?.items,
      decisions: r.decisions,
      manual: [],
    }[k] || [];
  const notesOnly = raw.filter((x) => r.a.nodes[x.a]?.k === 'note' && r.b.nodes[x.b]?.k === 'note');
  if (k !== 'pairs') return notesOnly;
  // Deduplicate symmetric glued pushout vertex pairs (e.g. A:Anchor1<->B:Anchor2 and A:Anchor2<->B:Anchor1)
  const glueA = new Map(r.glue.map((g, gi) => [g.a, 'g' + gi]));
  const glueB = new Map(r.glue.map((g, gi) => [g.b, 'g' + gi]));
  const seen = new Set();
  return notesOnly.filter((x) => {
    const ka = glueA.get(x.a) || 'a' + x.a;
    const kb = glueB.get(x.b) || 'b' + x.b;
    const canon = ka < kb ? ka + '|' + kb : kb + '|' + ka;
    if (seen.has(canon)) return false;
    seen.add(canon);
    return true;
  });
}

function compareView() {
  const nodes = [],
    edges = [];
  indexMap = { a: [], b: [] };
  const overlaps = new Map(result.glue.map((x) => [x.b, x.a]));
  const hasTags = [...result.a.nodes, ...result.b.nodes].some((n) => n.k !== 'note');
  const allowNode = (n) => n.k === 'note' || !!visualPrefs.showTags;
  const keptIds = new Set();

  for (const s of ['a', 'b']) {
    result[s].nodes.forEach((n, i) => {
      if (!allowNode(n)) return;
      if (s === 'b' && overlaps.has(i)) {
        const j = overlaps.get(i);
        const target = nodes.find((nd) => nd.id === 'a' + j);
        if (target) {
          indexMap.b[i] = 'a' + j;
          target.c = 'ab';
          target.b = i;
          return;
        }
      }
      const id = s + i;
      indexMap[s][i] = id;
      keptIds.add(id);
      nodes.push({ id, [s]: i, name: label(n), c: s });
    });
    result[s].edges.forEach(([x, y]) => {
      const ux = indexMap[s][x],
        vy = indexMap[s][y];
      if (ux && vy && keptIds.has(ux) && keptIds.has(vy)) edges.push([ux, vy, true, s]);
    });
  }
  for (const [x, y] of result.links || []) {
    const ux = indexMap.a[x],
      vy = indexMap.b[y];
    if (ux && vy && keptIds.has(ux) && keptIds.has(vy)) edges.push([ux, vy, false, 'x']);
  }

  const headLegend = () =>
    mainSpill
      ? key('Net sender (+)', 'sender') +
        key('Balanced', 'neutral') +
        key('Net receiver (−)', 'receiver') +
        `<span class="smalltxt">${esc(mainSpill.label)}</span>` +
        btn('Clear', 'clearSpill', 'close', 'plain small clearspill')
      : key(bname(picks[0]), 'a') + key(`Glue (${result.glue.length})`, 'ab') + key(bname(picks[1]), 'b');

  const warnHtml = [
    result.stale ? '<p class="warn stage-warn">Vault files or marks changed since this join. Refresh to recompute.</p>' : '',
    ...result.messages.map((m) => `<p class="warn stage-warn">${esc(m)}</p>`),
  ].join('');

  const isExample = picks.some((id) => brain(id)?.kind === 'example');
  const uniqueBridges = entries('pairs').length;

  view(
    'compare',
    `${bname(picks[0])} ⊔ ${bname(picks[1])}`,
    `<div class="stage-canvas-wrap">
      ${graphBox('Pushout comparison between ' + picks.map(bname).join(' and '), headLegend(), warnHtml)}
      <button type="button" class="top-pill drawer-reopen" data-act="toggleDrawer">${ico('panel', 15)}<span>Inspector</span></button>
      <div class="stage-dock-wrap">
        <div class="dock" role="toolbar" aria-label="Graph analysis tools">
          ${btn('Audit A', 'openDiag', 'lab', '', picks[0])}
          ${btn('Audit B', 'openDiag', 'lab', '', picks[1])}
          ${btn('Diff', 'openDiff', 'diff')}
          ${btn('Topology & Spillover', 'math', 'graph', 'primary')}
          <span class="dock-divider" aria-hidden="true"></span>
          ${btn(visualPrefs?.quietEdges ? 'Quiet: on' : 'Quiet edges', 'toggleQuietEdges', '', '', '', `aria-pressed="${!!visualPrefs?.quietEdges}"`)}
          ${btn(arrowsOn ? 'Arrows' : 'Arrows', 'toggleArrows', 'arrow', '', '', `aria-pressed="${arrowsOn}"`)}
          ${hasTags ? btn(visualPrefs?.showTags ? 'Tags: on' : 'Tags', 'toggleTags', '', '', '', `aria-pressed="${!!visualPrefs?.showTags}"`) : ''}
          ${btn('Switch', 'reset', 'swap')}
        </div>
        <p class="truth">${result.a.notes} + ${result.b.notes} → ${joinedNoteCount()} notes · ${uniqueBridges} bridges${isExample ? ' · Fictional benchmark' : ''} · 100% local</p>
      </div>
      <aside class="inspector" aria-label="Candidate analysis">
        <div class="inspector-head">
          <div class="inspector-title">
            <h2 title="${esc(bname(picks[0]) + ' ⊔ ' + bname(picks[1]))}">${esc(bname(picks[0]))} ⊔ ${esc(bname(picks[1]))}</h2>
            <div class="row" style="gap:4px">
              ${ib('Refresh comparison', 'refresh', 'rotate')}
              ${ib('Hide inspector panel', 'toggleDrawer', 'panel')}
            </div>
          </div>
          <div id="controls"></div>
        </div>
        <div class="inspector-body" id="items"></div>
      </aside>
    </div>`,
    `spatial${drawerCollapsed ? ' drawer-collapsed' : ''}`,
  );

  work = graph(nodes, edges, (n) => {
    if (n.a != null && n.b != null && result.a.nodes[n.a].k === 'note' && result.b.nodes[n.b].k === 'note') {
      filter = 'matches';
      sel = entries('matches').find((x) => x.a === n.a && x.b === n.b);
      if (drawerCollapsed) actions.toggleDrawer();
      renderList();
    } else {
      const s = n.a != null ? 'a' : 'b';
      if (result[s].nodes[n[s]].k !== 'note') {
        say(n.name + ' · tag entity');
        return;
      }
      if (drawerCollapsed) actions.toggleDrawer();
      if (filter !== 'manual') setFilterMode('manual');
      $('#pick' + s).value = n[s];
      manualPair();
    }
  });
  work.setArrows(arrowsOn);
  if (mainSpill) work.setSpill(mainSpill);
  renderList();
}

function refreshPlotHead() {
  const el = $('.plothead');
  if (!el) return;
  if (current === 'compare' && result) {
    el.innerHTML = mainSpill
      ? key('Net sender (+)', 'sender') +
        key('Balanced', 'neutral') +
        key('Net receiver (−)', 'receiver') +
        `<span class="smalltxt">${esc(mainSpill.label)}</span>` +
        btn('Clear', 'clearSpill', 'close', 'plain small clearspill')
      : key(bname(picks[0]), 'a') + key(`Glue (${result.glue.length})`, 'ab') + key(bname(picks[1]), 'b');
  } else if (current === 'vaults' && typeof openID !== 'undefined' && openID) {
    el.innerHTML = key(bname(openID), 'a');
  }
}

function setFilterMode(k) {
  filter = k;
  sel = null;
  term = '';
  limit = 40;
  renderList();
}

const titles = (x) => [label(result.a.nodes[x.a]), label(result.b.nodes[x.b])];
function why(x) {
  if (x.uncertain) return 'Ambiguous key · review before gluing';
  if (filter === 'decisions') return { same: 'Glued (same identity)', related: 'Linked (related)', no: 'Kept separate' }[x.mark];
  if (filter === 'matches') return x.confirmed ? 'Author-confirmed identity' : x.kind || 'Exact normalized title match';
  if (filter === 'pairs') return 'via ' + x.through.map((n) => n.l).join(', ');
  if (filter === 'ruleb')
    return `p_null = ${fmt(x.p_null, 4)}${x.words?.length ? ' · ' + x.words.slice(0, 3).join(', ') : ''}`;
  if (filter === 'similar') return x.words.length ? x.words.slice(0, 4).join(', ') : 'TF-IDF cosine ≥ 0.30';
  if (filter === 'across') return '5-fold ridge logit · score ' + x.chance;
  return 'Direct pair inspection';
}

function renderList() {
  const r = result;
  $('#controls').innerHTML = `<div class="tabstrip">${Object.keys(modes)
    .filter((k) => k !== 'decisions' || r.decisions.length)
    .map((k) => {
      const showCount =
        k === 'manual' || (k === 'across' && !r.connect) || (k === 'ruleb' && !ruleBData) ? '' : ' ' + entries(k).length;
      return btn(modes[k] + showCount, 'mode', '', k === filter ? 'active' : '', k, `aria-pressed="${k === filter}"`);
    })
    .join('')}</div>`;
  if (sel && filter !== 'manual') {
    detail();
    return;
  }
  const descriptions = {
    pairs: 'Two-hop unlinked pairs ordered by Resource Allocation.',
    ruleb: 'Within-vault distance ≥ 3 TF-IDF null cutoff.',
    matches: 'Vertices glued in G_A ⊔_S G_B.',
    similar: 'Corpus TF-IDF cosine ≥ 0.30 across cross-vault pairs.',
    across: '5-fold ridge logistic link model.',
    manual: 'Inspect any pair across Vault A and Vault B.',
    decisions: 'Recorded identity and link marks.',
  };
  const list = $('#items');
  list.innerHTML = `<p class="smalltxt" style="margin:0 0 8px">${descriptions[filter]}</p>`;

  if (filter === 'manual') {
    list.innerHTML +=
      ['a', 'b']
        .map(
          (s, idx) =>
            `<label>${key(bname(picks[idx]), s)}<select id="pick${s}">${options(
              [['', 'Select a note'], ...r[s].nodes.flatMap((n, i) => (n.k === 'note' ? [[i, label(n) + (n.file?.includes('/') ? ' · ' + n.file : '')]] : []))],
              sel?.[s],
            )}</select></label>`,
        )
        .join('') + '<div id="chosen"></div>';
    for (const s of ['a', 'b']) $('#pick' + s).onchange = manualPair;
    manualPair();
    return;
  }

  work?.focus([]);

  if (filter === 'ruleb') {
    list.innerHTML += `<div class="ablation-bar">
      <label class="togglechk"><span>Tail r</span>
        <select id="ruleBRateSel" style="width:auto;display:inline-block;margin:0 0 0 6px;padding:4px 8px">
          ${options([['0.1', '0.10'], ['0.05', '0.05'], ['0.02', '0.02'], ['0.01', '0.01']], String(ruleBRate))}
        </select>
      </label>
      ${btn(ruleBData ? 'Recalibrate' : 'Calibrate Rule B', 'runRuleB', 'lab', 'primary small')}
      ${ruleBData ? btn('LaTeX', 'exportRuleBLatex', 'download', 'plain small') + btn('Trace', 'exportRuleBTrace', 'download', 'plain small') + btn('Capsule', 'exportRuleBCapsule', 'lock', 'soft small') : ''}
    </div>`;
    const selEl = $('#ruleBRateSel');
    if (selEl) selEl.onchange = (e) => (ruleBRate = +e.target.value);
    if (!ruleBData) {
      list.innerHTML += `<p class="smalltxt">Calibrates the (1 − r) cutoff from within-vault pairs at distance ≥ 3.</p>`;
      return;
    }
    const nd = ruleBData.null_distribution,
      cv = ruleBData.cross_vault,
      col = cv.if_all_glued;
    list.innerHTML += `<div class="kpi-grid" style="grid-template-columns:1fr 1fr;margin:6px 0 10px">
      <div class="kpi"><small>Cutoff (r=${ruleBData.rate})</small><strong>${fmt(ruleBData.cutoff, 4)}</strong></div>
      <div class="kpi"><small>Far null pairs</small><strong>${nd.far_pairs_total} (${nd.far_pairs_a}+${nd.far_pairs_b})</strong></div>
      <div class="kpi"><small>Cross ≥ bar</small><strong>${cv.passed_cutoff} (${cv.novel_unmatched} new)</strong></div>
      <div class="kpi"><small>1-to-1 / mutual</small><strong>${cv.one_to_one_matching} / ${cv.mutual_best}</strong></div>
    </div>
    <p class="smalltxt" style="margin:0 0 8px">Injectivity: gluing all ${cv.passed_cutoff} proposals collapses ${col.a_notes_merged + col.b_notes_merged} within-vault notes.</p>`;
  }

  if (filter === 'across' && !r.connect) {
    list.innerHTML += `<div class="miniStat"><p class="smalltxt">5-fold held-out ridge logistic model (λ = 1) on within-vault links.</p><div class="row" style="margin-top:8px">${btn('Fit 5-fold link model', 'model', 'graph', 'primary small')}</div></div>`;
    return;
  }
  if (filter === 'similar' && !r.similar) {
    list.innerHTML += btn('Run TF-IDF baseline', 'wording', 'graph', 'soft small');
    return;
  }
  if (filter === 'across' && r.connect) {
    list.innerHTML += `<details><summary>5-fold CV &amp; fitted coefficients</summary><p>${r.connect.proposed.length} temporary mutual-best joins. ${esc(r.connect.folds_higher ?? '—')} folds favored structural+lexical over wording alone.</p><p class="mono">Combined: ${esc(r.connect.heldout.combination.join(', '))}<br>Wording: ${esc(r.connect.heldout.wording_alone.join(', '))}</p><pre>${esc(JSON.stringify({ training: r.connect.inside, coefficients: r.connect.coefficients, heldOut: r.connect.calibration }, null, 2))}</pre></details>`;
  }

  const exportRow =
    filter === 'pairs' && entries('pairs').length
      ? `<div class="row" style="margin:0 0 4px">${btn('CSV', 'exportBridgesCsv', 'download', 'plain small')}${btn('LaTeX', 'exportBridgesLatex', 'download', 'plain small')}</div>`
      : '';
  list.innerHTML += `${exportRow}<input type="search" id="find" placeholder="Filter notes or intermediaries…" aria-label="Filter candidates" value="${esc(term)}"><div id="rows"></div>`;
  $('#find').oninput = (e) => {
    term = e.target.value;
    limit = 40;
    rows();
  };
  rows();
}

function rows() {
  const a = entries(filter)
    .map((x, i) => ({ x, i }))
    .filter(({ x }) => [...titles(x), why(x)].join(' ').toLowerCase().includes(term.toLowerCase()));
  const primaryMetric = (x) => {
    if (filter === 'pairs') return `RA ${fmt(x.ra, 3)}`;
    if (filter === 'ruleb') return `cos ${fmt(x.score, 3)}`;
    if (filter === 'similar') return `cos ${fmt(x.score, 3)}`;
    if (filter === 'across') return `p ${x.chance}`;
    if (filter === 'matches') return 'glued';
    return '';
  };
  const secondaryMetric = (x) => {
    if (filter === 'pairs') return `cos ${fmt(x.sim, 2)} · J ${fmt(x.ja, 2)} · |C| ${x.shared}`;
    if (filter === 'ruleb') return [x.in_one_to_one ? '1-to-1' : '', x.is_mutual_best ? 'mutual' : '', x.already_glued ? 'glued' : ''].filter(Boolean).join(' · ');
    if (filter === 'across') return `cos ${fmt(x.sim, 2)} · |C| ${x.shared}`;
    return '';
  };
  $('#rows').innerHTML =
    a
      .slice(0, limit)
      .map(({ x, i }) => {
        const [u, v] = titles(x);
        const rightMeta = secondaryMetric(x);
        return `<button type="button" class="row-item" data-act="detail" data-id="${i}">
          <div class="row-top">
            <strong>${esc(u)}${u === v ? '' : ' ↔ ' + esc(v)}</strong>
            <span class="row-metric">${esc(primaryMetric(x))}</span>
          </div>
          <div class="row-sub">
            <span>${esc(why(x))}</span>
            ${rightMeta ? `<span class="mono">${esc(rightMeta)}</span>` : ''}
          </div>
        </button>`;
      })
      .join('') +
    (a.length > limit ? btn('Show more', 'more', 'down', 'plain small') : '') +
    (!a.length ? `<div class="empty"><p>${term ? 'No pairs match this filter.' : 'No candidate pairs in this view.'}</p></div>` : '');
}

function manualPair() {
  const a = $('#picka').value,
    b = $('#pickb').value;
  sel = null;
  $('#chosen').innerHTML = '';
  work?.focus([indexMap.a[a], indexMap.b[b]].filter(Boolean));
  if (a !== '' && b !== '') {
    sel = { a: +a, b: +b };
    detail();
  }
}

function selectedCard(x) {
  return state.saved.find((c) =>
    ['a', 'b'].every((s, i) => c.identity.some(([id, k]) => id === picks[i] && k === 'note:' + result[s].nodes[x[s]].file)),
  );
}

function detail() {
  const r = result,
    x = sel,
    card = selectedCard(x),
    decision = r.decisions.find((d) => d.a === x.a && d.b === x.b),
    t = titles(x),
    ids = [indexMap.a[x.a], indexMap.b[x.b], ...(x.through || []).map((n) => indexMap.a[n.a] || indexMap.b[n.b])].filter(Boolean);
  work?.focus(ids);
  const pane = $(filter === 'manual' ? '#chosen' : '#items');
  const calcHtml =
    filter === 'pairs'
      ? `<div class="telemetry"><span>RA ${fmt(x.ra)}</span><span>AA ${fmt(x.aa)}</span><span>J ${fmt(x.ja)}</span><span>|C| ${x.shared}</span><span>cos ${fmt(x.sim)}</span></div>
         <p class="smalltxt" style="margin-top:6px">Intermediaries: ${x.through.map((n) => `${esc(n.l)} (k=${n.links}, 1/k=${(1 / n.links).toFixed(3)})`).join(' · ')}</p>`
      : filter === 'ruleb'
        ? `<div class="telemetry"><span>cos ${fmt(x.score)}</span><span>bar ${fmt(ruleBData?.cutoff)}</span><span>p_null ${fmt(x.p_null)}</span><span>${x.in_one_to_one ? '1-to-1' : 'non-1-to-1'}</span></div>`
        : filter === 'similar'
          ? `<div class="telemetry"><span>TF-IDF cos ${fmt(x.score)}</span><span>bar ${r.similar.threshold}</span></div>`
          : filter === 'across'
            ? `<div class="telemetry"><span>logit ${x.chance}</span><span>cos ${fmt(x.sim)}</span><span>|C| ${x.shared}</span></div>`
            : '';

  const aHasLinks =
    r.a.edges.some(([u, v]) => u === x.a || v === x.a) ||
    (r.links || []).some(([u]) => u === x.a) ||
    r.glue.some((g) => g.a === x.a && r.b.edges.some(([u, v]) => u === g.b || v === g.b));
  const focusTarget = aHasLinks ? 'a:' + x.a : 'b:' + x.b;

  pane.innerHTML = `${filter !== 'manual' ? btn('Back to ' + modes[filter], 'backList', 'back', 'plain small') : ''}
    <div class="pairinfo">${['a', 'b']
      .map((s, i) => {
        const n = r[s].nodes[x[s]];
        const fmEntries = Object.entries(n.fm || {});
        const fmLine = fmEntries.length ? `<p class="mono" style="font-size:0.72rem;margin-top:6px">${fmEntries.map(([fk, fv]) => `${esc(fk)}: ${esc(fv)}`).join(' · ')}</p>` : '';
        return `<div>${key(bname(picks[i]), s)}<h3>${esc(t[i])}</h3><p>${esc(n.x || 'No body text.')}</p>${fmLine}</div>`;
      })
      .join('')}</div>
    <p class="reason">${esc(why(x))}</p>
    ${calcHtml}
    <div class="row pad">
      ${card ? btn('Open saved', 'openSavedPair', 'saved', 'soft small', card.id) : btn('Save pair', 'keep', 'saved', 'primary small')}
      ${btn('2-hop lens', 'mathFocus', 'focus', 'soft small', focusTarget)}
    </div>
    <div class="rule">
      <h4>Pushout mark</h4>
      <div class="row">${[['same', 'Glue'], ['related', 'Link'], ['no', 'Separate'], ...(decision ? [['unmarked', 'Clear']] : [])]
        .map(([k, v]) => btn(v, 'mark', '', decision?.mark === k ? 'active small' : 'small', k))
        .join('')}</div>
      <p class="smalltxt">Saved to <code>vault_marks_*.jsonl</code> and recomputes the pushout join.</p>
    </div>`;
  if (filter !== 'manual') pane.scrollTop = 0;
}

function joinedNoteCount() {
  if (!result) return 0;
  const aNotes = result.a.nodes.filter((n) => n.k === 'note').length;
  const bNotes = result.b.nodes.filter((n) => n.k === 'note').length;
  const matched = result.glue.filter((g) => result.a.nodes[g.a]?.k === 'note' && result.b.nodes[g.b]?.k === 'note').length;
  return aNotes + bNotes - matched;
}

Object.assign(actions, {
  zoom: (id) => work?.zoom(+id),
  toggleDrawer: () => {
    drawerCollapsed = !drawerCollapsed;
    main.classList.toggle('drawer-collapsed', drawerCollapsed);
    work?.relayout();
  },
  toggleTags: () => {
    visualPrefs.showTags = !visualPrefs.showTags;
    savePrefs();
    if (current === 'compare' && result) compareView();
  },
  mode: setFilterMode,
  more: () => {
    limit += 40;
    rows();
  },
  detail: (id) => {
    sel = entries(filter)[+id];
    detail();
  },
  backList: () => {
    sel = null;
    renderList();
  },
  refresh: () => analyze(),
  model: () => analyze('connect'),
  wording: () => analyze('similar'),
  toggleArrows: () => {
    arrowsOn = !arrowsOn;
    work?.setArrows(arrowsOn);
    const b = $('[data-act="toggleArrows"]');
    if (b) {
      b.setAttribute('aria-pressed', String(arrowsOn));
    }
  },
  clearSpill: () => {
    mainSpill = null;
    work?.setSpill(null);
    refreshPlotHead();
  },
  runRuleB: async () => {
    ruleBData = await waiting(`Calibrating within-vault Rule B null (r = ${ruleBRate})…`, () =>
      api('rule-b', {
        ...pairData(),
        rate: ruleBRate,
        strip_links: typeof stripLinks !== 'undefined' ? stripLinks : true,
        strip_code: typeof stripCode !== 'undefined' ? stripCode : true,
        include_frontmatter: typeof includeFrontmatter !== 'undefined' ? includeFrontmatter : false,
        extra_stopwords: typeof extraStopwords !== 'undefined' ? extraStopwords : '',
      }),
    );
    renderList();
  },
  exportRuleBLatex: () => {
    if (!ruleBData?.latex) return;
    download(`${fname(bname(picks[0]) + '-' + bname(picks[1]))}-rule-b.tex`, ruleBData.latex, 'application/x-tex');
  },
  exportRuleBTrace: () => {
    if (!ruleBData?.trace) return;
    download(`${fname(bname(picks[0]) + '-' + bname(picks[1]))}-rule-b.trace.json`, JSON.stringify(ruleBData.trace, null, 2) + '\n', 'application/json');
  },
  exportRuleBCapsule: () => {
    if (!ruleBData) return;
    return exportCapsuleDownload(`${fname(bname(picks[0]) + '-' + bname(picks[1]))}-rule-b.repro.json`, {
      kind: 'rule-b-calibration',
      ...pairData(),
      rate: ruleBData.rate,
      strip_links: ruleBData.ablation?.strip_links ?? true,
      strip_code: ruleBData.ablation?.strip_code ?? true,
      include_frontmatter: ruleBData.ablation?.include_frontmatter ?? false,
      extra_stopwords: (ruleBData.ablation?.extra_stopwords || []).join(','),
    });
  },
  exportBridgesCsv: () => {
    const items = entries('pairs');
    const lines = ['vault_a_note,vault_b_note,ra,adamic_adar,jaccard,common_neighbors,tfidf_cosine,intermediaries'];
    const csvCell = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`;
    for (const x of items) {
      const [u, v] = titles(x);
      lines.push([csvCell(u), csvCell(v), fmt(x.ra, 6), fmt(x.aa, 6), fmt(x.ja, 6), x.shared, fmt(x.sim, 6), csvCell(x.through.map((n) => n.l).join('; '))].join(','));
    }
    download(`${fname(bname(picks[0]) + '-' + bname(picks[1]))}-bridges.csv`, lines.join('\n') + '\n', 'text/csv');
  },
  exportBridgesLatex: () => {
    const items = entries('pairs').slice(0, 25);
    const body = items
      .map((x) => {
        const [u, v] = titles(x);
        return `    ${escTex(u)} & ${escTex(v)} & ${fmt(x.ra, 4)} & ${fmt(x.aa, 4)} & ${fmt(x.ja, 4)} & ${x.shared} & ${fmt(x.sim, 4)} \\\\`;
      })
      .join('\n');
    const tex = `% Requires \\usepackage{booktabs}\n\\begin{table}[htbp]\n  \\centering\n  \\caption{Top two-hop cross-graph bridge candidates (${escTex(bname(picks[0]))} and ${escTex(bname(picks[1]))}).}\n  \\label{tab:bridges}\n  \\begin{tabular}{llrrrrr}\n    \\toprule\n    Vault A & Vault B & RA & AA & Jaccard & $|C|$ & TF-IDF \\\\\n    \\midrule\n${body}\n    \\bottomrule\n  \\end{tabular}\n\\end{table}\n`;
    download(`${fname(bname(picks[0]) + '-' + bname(picks[1]))}-bridges.tex`, tex, 'application/x-tex');
  },
  keep: async () => {
    if (result.stale) throw Error('Refresh the comparison first.');
    const listKey = filter === 'decisions' || filter === 'ruleb' ? 'manual' : filter;
    state.saved = await api('keep', {
      ...pairData(),
      i: sel.a,
      j: sel.b,
      list: listKey,
      why: why(sel),
      score: sel.score ?? sel.ra ?? sel.chance ?? '',
    });
    nav();
    detail();
    say('Candidate pair saved.');
  },
  mark: async (mark) => {
    if (result.stale) throw Error('Refresh the comparison first.');
    await api('mark', { ...pairData(), i: sel.a, j: sel.b, mark });
    result.stale = true;
    await analyze();
    if (mark !== 'unmarked') setFilterMode('decisions');
    say(mark === 'unmarked' ? 'Mark cleared.' : 'Pushout join updated.');
  },
});
