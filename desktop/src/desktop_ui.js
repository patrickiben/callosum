(() => {
  'use strict';
  if (!window.callosum?.desktop) return;

  // WKWebView blocks new windows and off-site navigation. Keep normal links in --serve.
  if (window.__CALLOSUM_NATIVE_WINDOW__) {
    function showAddresses(root) {
      const links = $('.tutorial-links', root);
      if (!links) return;
      const details = document.createElement('details');
      details.style.cssText = 'width:min(100%, 42rem);margin:0;padding:0;border:0';
      const title = document.createElement('summary');
      title.textContent = 'YouTube tutorial, transcript and GitHub';
      title.style.cssText = 'text-align:center;line-height:2';
      const note = document.createElement('p');
      note.className = 'smalltxt';
      note.textContent = 'Select an address, press ⌘C, then paste it into your browser with ⌘V.';
      details.append(title, note);
      for (const link of $$('a[href]', links)) {
        const label = document.createElement('label');
        label.textContent = link.textContent;
        label.style.cssText = 'display:block;margin-top:10px';
        const field = document.createElement('input');
        field.type = 'url';
        field.readOnly = true;
        field.value = link.href;
        field.addEventListener('focus', () => field.select());
        field.addEventListener('click', () => field.select());
        label.append(field);
        details.append(label);
      }
      links.replaceWith(details);
    }

    // Render through the shared view hook so reset and direct returns both use the same controls.
    const renderView = view;
    view = (...args) => {
      renderView(...args);
      if (main.classList.contains('welcome')) showAddresses(main);
    };
    const renderHelp = actions.help;
    actions.help = () => {
      renderHelp();
      showAddresses(modal);
    };
  }

  let cachedSystem = null;
  let systemPolicy = 'balanced';

  const fmtMib = (m) => {
    const n = Number(m || 0);
    return n >= 1024 ? `${(n / 1024).toFixed(1)} GiB` : `${n} MiB`;
  };

  async function ensureSystemSnapshot(force = false) {
    if (!cachedSystem || force) {
      cachedSystem = await api('desktop-system', { policy: systemPolicy, force });
    }
    return cachedSystem;
  }

  const modelLabel = (m) =>
    typeof m === 'string' ? m : String(m?.slug || m?.name || '').trim();

  function modelOptionsHtml() {
    const provs = cachedSystem?.catalog?.providers || [];
    const seen = new Set();
    const items = [];
    for (const p of provs) {
      for (const m of p.models || []) {
        const slug = modelLabel(m);
        if (!slug || seen.has(slug)) continue;
        seen.add(slug);
        const disp = typeof m === 'object' && m?.name && m.name !== slug ? `${m.name} · ${p.provider}` : `${slug} (${p.provider})`;
        items.push(`<option value="${esc(slug)}">${esc(disp)}</option>`);
      }
    }
    return items.join('');
  }

  function ensureModelDatalist(inputEl) {
    if (!inputEl) return;
    let dl = $('#desktopModelCatalog');
    if (!dl) {
      dl = document.createElement('datalist');
      dl.id = 'desktopModelCatalog';
      document.body.append(dl);
    }
    dl.innerHTML = modelOptionsHtml();
    inputEl.setAttribute('list', 'desktopModelCatalog');
  }

  // 1. Native macOS Finder Save sheet when running inside Callosum Research.app WKWebView
  const browserDownload = download;
  download = function (name, text, mime = 'text/plain') {
    if (window.__CALLOSUM_NATIVE_WINDOW__ && typeof window.callosum?.saveExport === 'function') {
      window.callosum
        .saveExport(name, text)
        .then((res) => {
          if (res && !res.cancelled && res.path) {
            say(`Saved ${res.path}`);
          }
        })
        .catch(fail);
      return;
    }
    browserDownload(name, text, mime);
  };

  // 2. Topbar minimalist System pill (Mac capacity, guardrails & local model catalog)
  const origNav = nav;
  nav = function () {
    origNav();
    const tools = $('#tools');
    if (tools && !$('[data-act="openDesktopSystem"]', tools)) {
      tools.insertAdjacentHTML(
        'afterbegin',
        `<button type="button" class="top-pill" data-act="openDesktopSystem" title="Mac capacity, thread guardrails &amp; local model catalog">${ico('lab', 15)}<span>System</span></button>`,
      );
    }
  };

  async function renderDesktopSystemModal(force = false) {
    const snap = await waiting('Sampling macOS Mach CPU, VM pressure & local model catalog…', () =>
      ensureSystemSnapshot(force),
    );
    if (!snap) return;
    const live = snap.live || {};
    const bud = snap.budget || {};
    const cat = snap.catalog || {};
    const provs = cat.providers || [];
    const busyPct = ((Number(live.busy_permille || 0)) / 10).toFixed(1);

    const warnHtml = (bud.warnings || []).length
      ? `<div class="rp-next rp-hold" style="margin-bottom:10px"><p class="smalltxt">${bud.warnings.map(esc).join(' · ')}</p></div>`
      : '';

    const provRows = provs.length
      ? provs
          .map((p) => {
            const names = (p.models || []).map(modelLabel).filter(Boolean);
            return `<tr><th>${esc(p.provider)}</th><td class="mono">${p.count}</td><td class="mono smalltxt">${esc(names.slice(0, 6).join(', '))}${names.length > 6 ? ` (+${names.length - 6})` : ''}</td><td class="smalltxt subtle">${esc(p.source)}</td></tr>`;
          })
          .join('')
      : `<tr><td colspan="4" class="subtle smalltxt">No local CLI model caches detected in ~/.codex, ~/.claude, ~/.qwen, or ~/.ollama.</td></tr>`;

    show(
      'Mac System · Guardrails & Local Agents',
      `<div class="between" style="margin-bottom:10px;gap:8px;flex-wrap:wrap">
        <div class="pill-tabs" role="tablist" aria-label="Compute guardrail policy">
          ${[
            ['responsive', 'Responsive'],
            ['balanced', 'Balanced'],
            ['focused', 'Focused'],
          ]
            .map(
              ([k, lbl]) =>
                `<button type="button" data-act="setDesktopPolicy" data-id="${k}" class="${systemPolicy === k ? 'active' : ''}" aria-pressed="${systemPolicy === k}">${lbl}</button>`,
            )
            .join('')}
        </div>
        ${btn('Refresh', 'refreshDesktopSystem', 'rotate', 'plain small')}
      </div>
      ${warnHtml}
      <div class="tablewrap"><table>
        <thead><tr><th>Resource</th><th>Live macOS status</th><th>Guardrail reserve</th><th>Available budget</th></tr></thead>
        <tbody>
          <tr><th>CPU</th><td class="mono">${live.physical || '—'}P / ${live.logical || '—'}L cores · ${busyPct}% busy</td><td class="mono">${bud.reserve_cores ?? '—'} core(s)</td><td class="mono">${bud.recommended_threads ?? '—'} Rayon threads</td></tr>
          <tr><th>Memory</th><td class="mono">${fmtMib(live.room_mib)} room / ${fmtMib(live.total_mib)} · VM ${esc(live.pressure || 'normal')}</td><td class="mono">${fmtMib(bud.reserve_ram_mib)}</td><td class="mono">${fmtMib(bud.available_ram_mib)}</td></tr>
          <tr><th>Swap &amp; Disk</th><td class="mono">Swap ${fmtMib(Math.round((live.swap_bytes || 0) / 1048576))} · Disk ${fmtMib(live.disk_free_mib)} free</td><td class="mono">5.0 GiB</td><td class="mono">${fmtMib(bud.available_disk_mib)}</td></tr>
          <tr><th>Exact Brandes cap</th><td class="mono" colspan="3">n ≤ ${(snap.betweenness_cap || 5000).toLocaleString()} notes (Rayon multi-core exact shortest-path centrality)</td></tr>
        </tbody>
      </table></div>
      <div class="between" style="margin:10px 0 6px;gap:8px;flex-wrap:wrap">
        <code class="smalltxt" id="sysEnvExports">${esc(bud.env_exports || '')}</code>
        ${btn('Copy env flags', 'copyDesktopEnv', 'copy', 'soft small')}
      </div>
      <h3 style="margin:14px 0 6px;font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--ink-3)">Local Model &amp; Agent Catalog</h3>
      <div class="tablewrap"><table>
        <thead><tr><th>Provider</th><th>Count</th><th>Models</th><th>Source</th></tr></thead>
        <tbody>${provRows}</tbody>
      </table></div>
      <p class="smalltxt mono subtle" style="margin-top:10px">Private 0700 workspace: ${esc(snap.workspace || '')}</p>
      <div class="row end pad">${btn('Done', 'close', 'tick', 'primary small')}</div>`,
      true,
    );
  }

  // 2b. Desktop-accurate wording in Reproducibility modal (Engine version + 0700 disk workspace)
  const origRenderReproModal = renderReproModal;
  renderReproModal = async function () {
    await origRenderReproModal();
    if (reproTab === 'backup') {
      const p = $('.reading p', modal);
      if (p) {
        p.textContent = 'Native macOS desktop mode · 100% local Rust · 0700 private disk workspace.';
        if (state?.location && !$('.reading .mono', modal)) {
          p.insertAdjacentHTML('afterend', `<p class="smalltxt mono one-line" style="margin-top:4px">${esc(state.location)}</p>`);
        }
      }
    } else if (reproTab === 'env' && reproEnv?.rust_pkg_version) {
      const kpis = $$('.kpi-grid .kpi', modal);
      if (kpis[1]) {
        const sm = $('small', kpis[1]);
        const st = $('strong', kpis[1]);
        if (sm) sm.textContent = 'Engine';
        if (st) st.textContent = `Rust v${reproEnv.rust_pkg_version}`;
      }
    }
  };

  // 3. Direct read-only local disk folder linking + 1-click editable copy
  function openLinkFolderModal(slotIdx = '') {
    if (typeof slot !== 'undefined') slot = slotIdx;
    show(
      'Link Local Disk Vault (Read-Only)',
      `<form>
        <p class="smalltxt one-line">Read-only link to an Obsidian or Markdown folder on disk.</p>
        <label>Folder path on this Mac *
          <div class="row" style="margin-top:4px">
            <input id="linkFolderPath" class="mono" style="flex:1" required placeholder="/Users/…/Vault or ~/Documents/Vault" autofocus>
            ${btn('Choose in Finder…', 'browseLinkFolder', 'folder', 'soft small')}
          </div>
        </label>
        <label>Display name (optional)<input id="linkFolderName" maxlength="120" placeholder="Defaults to folder name"></label>
        ${formEnd('Link read-only folder', 'confirmLinkFolder', slotIdx)}
      </form>`,
    );
  }

  const origStartCompare = startCompare;
  startCompare = function () {
    origStartCompare();
    const sub = $('.home-stage .intro p', main);
    if (sub) {
      sub.textContent = 'Local Markdown, BibTeX, RIS, or GraphML — native multi-core Rust on macOS.';
    }
    const dock = $('.home-stage .dock', main);
    if (dock && !$('[data-act="openLinkFolder"]', dock)) {
      const slotTarget = picks[0] ? '1' : '0';
      dock.insertAdjacentHTML('afterbegin', btn('Link folder', 'openLinkFolder', 'folder', '', slotTarget));
    }
    const truth = $('.home-stage .truth', main);
    if (truth) {
      truth.textContent = '100% local · native Rust + Rayon · 0700 private disk workspace · zero outbound network';
    }
  };

  const origPickSlotModal = pickSlotModal;
  pickSlotModal = function (i) {
    origPickSlotModal(i);
    const row = $('.row.pad', modal);
    if (row && !$('[data-act="openLinkFolder"]', row)) {
      row.insertAdjacentHTML('afterbegin', btn('Link disk folder', 'openLinkFolder', 'folder', 'soft small', String(i)));
    }
  };

  const origVaultsLibrary = vaultsLibrary;
  vaultsLibrary = function () {
    origVaultsLibrary();
    const headRow = $('.between.title .row', main);
    if (headRow && !$('[data-act="openLinkFolder"]', headRow)) {
      headRow.insertAdjacentHTML('afterbegin', btn('Link disk folder', 'openLinkFolder', 'folder', 'soft'));
    }
    const emptyRow = $('.empty .row', main);
    if (emptyRow && !$('[data-act="openLinkFolder"]', emptyRow)) {
      emptyRow.insertAdjacentHTML('beforeend', btn('Link disk folder', 'openLinkFolder', 'folder'));
    }
    // Enhance linked vault cards with live disk path & 1-click editable copy button
    const cards = $$('.grid .card', main);
    cards.forEach((card, idx) => {
      const b = state?.brains?.[idx];
      if (!b || b.kind !== 'linked') return;
      const p = $('p', card);
      if (p && b.root) {
        p.insertAdjacentHTML('afterend', `<p class="smalltxt mono subtle" style="margin:2px 0 8px;word-break:break-all">${esc(b.root)}</p>`);
      }
      const actRow = $('.row', card);
      if (actRow && !$('[data-act="copyLinkedVault"]', actRow)) {
        const archBtn = $('[data-act="archive"]', actRow);
        if (archBtn) {
          archBtn.insertAdjacentHTML('beforebegin', btn('Editable copy', 'copyLinkedVault', 'copy', 'small', b.id));
        } else {
          actRow.insertAdjacentHTML('beforeend', btn('Editable copy', 'copyLinkedVault', 'copy', 'small', b.id));
        }
      }
    });
  };

  const origOpenMap = openMap;
  openMap = async function (id, find = '') {
    await origOpenMap(id, find);
    const b = brain(id);
    if (b?.kind === 'linked') {
      const dock = $('.stage-dock-wrap .dock', main);
      if (dock && !$('[data-act="copyLinkedVault"]', dock)) {
        dock.insertAdjacentHTML('afterbegin', btn('Make editable copy', 'copyLinkedVault', 'copy', 'primary', id));
      }
    }
  };

  // 4. Stage 2 Lifecycle: direct local disk folder retention (lifts 10 MB browser cap) + restore to disk
  const origLcReproCapture = actions.lcReproCapture;
  actions.lcReproCapture = (targetId) => {
    origLcReproCapture(targetId);
    const fileInput = $('#rpCapFiles', modal);
    const fileLabel = fileInput?.closest('label');
    if (fileLabel && !$('#rpSourceDir', modal)) {
      fileLabel.insertAdjacentHTML(
        'beforebegin',
        `<label>Retain directly from local disk folder (no 10 MB browser limit)
          <div class="row" style="margin-top:4px">
            <input id="rpSourceDir" class="mono" style="flex:1" placeholder="/Users/…/run_outputs (leave blank to pick browser files below)">
            ${btn('Browse Finder…', 'lcBrowseSourceDir', 'folder', 'soft small')}
          </div>
        </label>`,
      );
    }
  };

  const origLcSaveReproCapture = actions.lcSaveReproCapture;
  actions.lcSaveReproCapture = async (targetId) => {
    const srcDir = ($('#rpSourceDir', modal)?.value || '').trim();
    if (!srcDir) {
      return origLcSaveReproCapture(targetId);
    }
    if (!$('#rpAuth')?.checked) throw Error('Confirm permission and privacy check first.');
    activeProject = await waiting('Copying declared files from local disk into 0600 archive & verifying SHA-256…', () =>
      api('lc-repro', {
        project: activeProject.project,
        target: targetId,
        phase: 'capture',
        reviewer: $('#rpRev').value,
        authorized: true,
        source_dir: srcDir,
      }),
    );
    openStepReproModal(targetId);
  };

  const origOpenStepReproModal = openStepReproModal;
  openStepReproModal = function (targetId) {
    origOpenStepReproModal(targetId);
    const n = typeof lcNodeMap === 'function' ? lcNodeMap().get(targetId) : null;
    if (n?.repro?.copy) {
      const row = $('.rp-next .row', modal);
      if (row && !$('[data-act="lcOpenRestoreArchive"]', row)) {
        row.insertAdjacentHTML(
          'beforeend',
          btn('Restore archive to disk', 'lcOpenRestoreArchive', 'folder', 'soft small', targetId),
        );
      }
    }
  };

  // 5. Local model catalog autocomplete on Lifecycle Step & Handoff forms
  const origOpenStepModal = openStepModal;
  openStepModal = function (replacesId = '', replyToId = '') {
    origOpenStepModal(replacesId, replyToId);
    ensureSystemSnapshot(false)
      .then(() => ensureModelDatalist($('#lcSModel', modal)))
      .catch(() => {});
  };

  const origLcOpenHandoff = actions.lcOpenHandoff;
  actions.lcOpenHandoff = (targetId) => {
    origLcOpenHandoff(targetId);
    ensureSystemSnapshot(false)
      .then(() => ensureModelDatalist($('#hfRecip', modal)))
      .catch(() => {});
  };

  Object.assign(actions, {
    openDesktopSystem: () => renderDesktopSystemModal(false),
    refreshDesktopSystem: () => renderDesktopSystemModal(true),
    setDesktopPolicy: async (pol) => {
      systemPolicy = pol;
      cachedSystem = null;
      await renderDesktopSystemModal(false);
    },
    copyDesktopEnv: () => {
      const txt = $('#sysEnvExports', modal)?.textContent || '';
      if (txt && navigator.clipboard?.writeText) {
        navigator.clipboard.writeText(txt).catch(() => {});
      }
      say('Rayon / BLAS thread guardrail flags copied.');
    },
    openLinkFolder: (slotIdx = '') => openLinkFolderModal(slotIdx),
    browseLinkFolder: async () => {
      const res = await api('pick-folder', { prompt: 'Select a Markdown vault folder to link (read-only)' });
      if (res && !res.cancelled && res.path) {
        const inp = $('#linkFolderPath', modal);
        if (inp) inp.value = res.path;
      }
    },
    confirmLinkFolder: async (slotIdx = '') => {
      const p = ($('#linkFolderPath', modal)?.value || '').trim();
      if (!p) throw Error('Enter or choose a folder path on disk.');
      const n = ($('#linkFolderName', modal)?.value || '').trim();
      const res = await waiting('Scanning Markdown folder in place (read-only)…', () =>
        api('link-folder', { path: p, name: n }),
      );
      if (!res || res.cancelled) return;
      if (typeof slot !== 'undefined') slot = slotIdx;
      await createdVault(res.linked, current === 'vaults');
      say(`Linked read-only folder “${res.linked.name}”.`);
    },
    copyLinkedVault: async (id) => {
      const res = await waiting('Copying Markdown notes into private editable vault…', () =>
        api('copy-linked-vault', { id }),
      );
      if (!res?.created) return;
      state = res.state;
      nav();
      if (current === 'vaults') {
        await openMap(res.created.id);
      }
      say(`Created editable copy “${res.created.name}”.`);
    },
    lcBrowseSourceDir: async () => {
      const res = await api('pick-folder', { prompt: 'Choose folder containing declared primary evidence files' });
      if (res && !res.cancelled && res.path) {
        const inp = $('#rpSourceDir', modal);
        if (inp) inp.value = res.path;
      }
    },
    lcOpenRestoreArchive: (targetId) => {
      show(
        'Restore Retained Evidence Archive to Disk',
        `<form>
          <p class="smalltxt one-line">Verify SHA-256 digests and restore declared files to a fresh folder.</p>
          <label>Destination folder path (leave blank to choose parent folder in Finder)
            <div class="row" style="margin-top:4px">
              <input id="lcRestoreDest" class="mono" style="flex:1" placeholder="/Users/…/restored-evidence">
              ${btn('Choose parent…', 'lcBrowseRestoreParent', 'folder', 'soft small')}
            </div>
          </label>
          ${formEnd('Verify & restore to disk', 'lcDoRestoreArchive', targetId)}
        </form>`,
      );
    },
    lcBrowseRestoreParent: async () => {
      const res = await api('pick-folder', { prompt: 'Choose parent directory for restored archive' });
      if (res && !res.cancelled && res.path) {
        const inp = $('#lcRestoreDest', modal);
        if (inp) inp.value = `${res.path.replace(/\/$/, '')}/restored-${activeProject?.project || 'evidence'}`;
      }
    },
    lcDoRestoreArchive: async (targetId) => {
      const dest = ($('#lcRestoreDest', modal)?.value || '').trim();
      const res = await waiting('Verifying archive SHA-256 digests & restoring files to disk…', () =>
        api('lc-restore-evidence', {
          project: activeProject.project,
          target: targetId,
          dest,
        }),
      );
      if (!res || res.cancelled) return;
      openStepReproModal(targetId);
      say(`Restored ${res.files || ''} verified file(s) to ${res.dest || dest}.`);
    },
  });

  // Prime local system snapshot quietly in the background after initial state loads
  window.addEventListener('DOMContentLoaded', () => {
    setTimeout(() => {
      ensureSystemSnapshot(false).catch(() => {});
    }, 400);
  });
})();
