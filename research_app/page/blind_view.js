'use strict';
let activeBlind = null,
  showBlindExcerpts = true,
  blindFilter = 'all',
  pendingBlindMd = null;

function blindView() {
  if (activeBlind) {
    renderBlindSession();
    return;
  }
  const sessions = state?.blind_sessions || [];
  const hasTwo = (state?.brains || []).filter((b) => b.available).length >= 2;
  const headerBtns = sessions.length
    ? hasTwo
      ? btn('New blind protocol', 'openBlindBuilder', 'plus', 'primary')
      : ''
    : '';
  view(
    'blind',
    'Blinded Evaluation',
    head('Blinded Evaluation', 'Blinded Pair Evaluation', headerBtns) +
      `<p class="page-sub">Judge shuffled discordant pairs with arm labels and scores sealed until unblind.</p>
      <details class="quiet-note">
        <summary>Protocol details (M \\ T, T \\ M, R)</summary>
        <p>At cutoff τ (fixed or Rule B within-vault null), k unglued cross-vault pairs reach τ on TF-IDF cosine. Callosum pools discordant pairs only in the comparator’s top-k (M \\ T), pairs only above the TF-IDF bar (T \\ M), and |M \\ T| deterministic random controls (R) under 8-hex item codes, then runs an exact one-sided Fisher test after locking marks.</p>
      </details>` +
      (sessions.length
        ? `<div class="grid">${sessions
            .map((s) => {
              const p = s.protocol;
              const locked = s.status === 'unblinded';
              return `<section class="panel card">
                <div class="between">
                  ${key(locked ? 'Unblinded' : 'Blinding active', locked ? 'b' : 'a')}
                  <small class="mono">${esc(s.created.slice(0, 10))}</small>
                </div>
                <h2>${esc(s.vaults.a_name)} ↔ ${esc(s.vaults.b_name)}</h2>
                <p>${esc(p.comparator_label)} · bar <span class="mono">${fmt(p.bar_cutoff, 4)}</span></p>
                <div class="telemetry">
                  <span>${s.marked_items} / ${s.total_items} marked</span>
                  <span>α = ${p.alpha}</span>
                  <span>${esc(s.protocol_sha256.slice(0, 8))}</span>
                </div>
                <div class="row">${btn(locked ? 'Open report' : 'Continue marking', 'openBlindSession', locked ? 'file' : 'blind', locked ? 'soft' : 'primary', s.id)}</div>
              </section>`;
            })
            .join('')}</div>`
        : `<section class="empty">
            <h2>No blind sessions yet</h2>
            <p>${
              hasTwo
                ? 'Freeze a protocol, score shuffled pairs blind, and test superiority with an exact Fisher test.'
                : 'Load two vaults or the fictional benchmark to start.'
            }</p>
            <div class="row center">${
              hasTwo
                ? btn('New blind protocol', 'openBlindBuilder', 'plus', 'primary')
                : btn('Try fictional benchmark', 'researchExample', 'play', 'primary')
            }</div>
          </section>`),
  );
}

function renderBlindSession() {
  const s = activeBlind,
    p = s.protocol,
    v = s.vaults;

  if (s.status === 'unblinded') {
    const ev = s.evaluation,
      comp = ev.comparison,
      prob = ev.probability,
      ac = s.arm_counts;
    const armOrder = [
      ['M', 'Comparator only (M \\ T)'],
      ['T', 'TF-IDF bar only (T \\ M)'],
      ['R', 'Random neither (R)'],
    ];
    const beats = comp.p_model_higher != null && comp.p_model_higher <= comp.alpha;
    const curveHtml = prob.curve
      ? `<div class="kpi-grid">
          <div class="kpi"><small>Intercept a</small><strong>${fmt(prob.curve.a, 4)}</strong></div>
          <div class="kpi"><small>Slope b</small><strong>${fmt(prob.curve.b, 4)}</strong></div>
          <div class="kpi"><small>P(yes | cutoff)</small><strong>${fmt(prob.curve.at_cutoff, 4)}</strong></div>
          <div class="kpi"><small>50% score (-a/b)</small><strong>${prob.curve.half_at == null ? '—' : fmt(prob.curve.half_at, 4)}</strong></div>
          <div class="kpi"><small>M ∪ R marked</small><strong>${prob.items} (${prob.yes} yes / ${prob.no} no)</strong></div>
        </div>
        ${
          prob.curve.check_by_thirds?.length
            ? `<div class="tablewrap"><table>
                <caption>Calibration check by score thirds across marked items of M ∪ R</caption>
                <thead><tr><th>Third</th><th>Score range</th><th class="num">Items</th><th class="num">Empirical positive share</th><th class="num">Logistic mean</th></tr></thead>
                <tbody>${prob.curve.check_by_thirds
                  .map(
                    (th, idx) =>
                      `<tr><th>T${idx + 1}</th><td class="mono">[${fmt(th.scores[0], 4)}, ${fmt(th.scores[1], 4)}]</td><td class="num">${th.items}</td><td class="num">${fmt(th.share_yes_marked, 3)}</td><td class="num">${fmt(th.curve_average, 3)}</td></tr>`,
                  )
                  .join('')}</tbody>
              </table></div>`
            : ''
        }`
      : `<p class="smalltxt"><strong>No probability curve reported:</strong> ${esc(prob.why || 'Insufficient or perfectly separated marks.')} (${prob.items} M ∪ R items marked: ${prob.yes} positive, ${prob.no} negative).</p>`;

    view(
      'blind',
      `Unblinded Report · ${v.a_name} ↔ ${v.b_name}`,
      `<div class="between" style="margin-bottom:8px">
        ${btn('All blind sessions', 'closeBlindSession', 'back', 'plain small')}
        <span class="smalltxt mono">Unblinded &amp; locked ${esc(s.unblinded_at)} · ${s.known_answer_tests}/8 selftests verified</span>
      </div>` +
        head(
          `Locked Report · ${p.comparator_label}`,
          `${v.a_name} ↔ ${v.b_name}`,
          btn('Capsule (.repro.json)', 'dlBlindCapsule', 'lock', 'primary small') +
            btn('Export LaTeX (.tex)', 'dlBlindLatex', 'download', 'soft small') +
            btn('COUNTS.json', 'dlBlindCounts', 'download', 'small') +
            btn('KEY.json', 'dlBlindKey', 'download', 'small') +
            btn('EVALUATION.json', 'dlBlindEval', 'download', 'small') +
            btn('BLIND_LIST.md', 'dlBlindMd', 'download', 'plain small'),
        ) +
        `<div class="${beats ? 'tip' : 'warn'}">
          <strong>Verdict: ${esc(comp.verdict)}</strong>
          <p class="smalltxt mono" style="margin-top:4px">One-sided Fisher exact p(M &gt; T) = ${comp.p_model_higher == null ? '—' : fmt(comp.p_model_higher, 5)} · p(T &gt; M) = ${comp.p_bar_higher == null ? '—' : fmt(comp.p_bar_higher, 5)} · α = ${comp.alpha} · List size k = ${ac.k} (${ac.on_both_lists} concordant M ∩ T pairs excluded from discordant test)</p>
        </div>
        <div class="mathbar">
          <span class="mono">Protocol SHA-256: ${esc(s.protocol_sha256.slice(0, 22))}…</span>
          <span class="mono">Population SHA-256: ${esc(s.population_sha256.slice(0, 22))}…</span>
        </div>
        <section class="panel sheet">
          <h2>Arm contingency &amp; positive rates (same + connected)</h2>
          <div class="tablewrap"><table>
            <thead><tr><th>Arm</th><th class="num">Items</th><th class="num">Marked</th><th class="num">Same</th><th class="num">Connected</th><th class="num">Total Yes</th><th class="num">No</th><th class="num">Positive Share</th></tr></thead>
            <tbody>${armOrder
              .map(([ak, labelTxt]) => {
                const ar = comp.arms[ak];
                return `<tr>
                  <th>${esc(labelTxt)}</th>
                  <td class="num">${ar.items}</td>
                  <td class="num">${ar.marked}</td>
                  <td class="num">${ar.same}</td>
                  <td class="num">${ar.connected}</td>
                  <td class="num">${ar.yes}</td>
                  <td class="num">${ar.no}</td>
                  <td class="num">${ar.share_yes == null ? '—' : (100 * ar.share_yes).toFixed(1) + '%'}</td>
                </tr>`;
              })
              .join('')}</tbody>
          </table></div>
          <h3 style="margin-top:16px">Newton–Raphson logistic calibration on M ∪ R</h3>
          ${curveHtml}
        </section>
        <section class="panel sheet">
          <h2>Unblinded item-by-item audit (${s.items.length} items)</h2>
          <div class="tablewrap"><table>
            <thead><tr><th class="num">#</th><th>Code</th><th>Arm</th><th>${esc(v.a_name)}</th><th>${esc(v.b_name)}</th><th>Locked call</th><th class="num">Comparator</th><th class="num">TF-IDF cos</th></tr></thead>
            <tbody>${s.items
              .map(
                (it) => `<tr>
                  <td class="num">${it.pos}</td>
                  <td class="mono">${esc(it.code)}</td>
                  <td class="mono"><strong>${esc(it.arm)}</strong></td>
                  <td>${esc(it.a_title)}<br><small class="mono">${esc(it.a_file)}</small></td>
                  <td>${esc(it.b_title)}<br><small class="mono">${esc(it.b_file)}</small></td>
                  <td class="mono">${esc(it.mark || '—')}</td>
                  <td class="num">${fmt(it.model_score, 4)}</td>
                  <td class="num">${fmt(it.tfidf_score, 4)}</td>
                </tr>`,
              )
              .join('')}</tbody>
          </table></div>
        </section>`,
    );
    return;
  }

  const unmarkedCount = s.total_items - s.marked_items;
  const shownItems = s.items.filter((it) =>
    blindFilter === 'unmarked' ? !it.mark : blindFilter === 'marked' ? !!it.mark : true,
  );

  view(
    'blind',
    `Blinding Active · ${v.a_name} ↔ ${v.b_name}`,
    `<div class="between" style="margin-bottom:8px">
      ${btn('All blind sessions', 'closeBlindSession', 'back', 'plain small')}
      <span class="smalltxt mono">Information barrier active · arm labels &amp; scores withheld</span>
    </div>` +
      head(
        `Blinded Judging · ${s.marked_items} of ${s.total_items} marked`,
        `${v.a_name} ↔ ${v.b_name}`,
        btn('Download BLIND_LIST.md', 'dlBlindMd', 'download', 'soft small') +
          btn('Import marked .md', 'openBlindMdImport', 'upload', 'small') +
          btn('Lock Marks & Unblind', 'confirmUnblind', 'lock', 'primary small'),
      ) +
      `<div class="mathbar">
        <span class="mono">Comparator: ${esc(p.comparator_label)} · TF-IDF bar: ${fmt(p.bar_cutoff, 4)} (${p.bar_mode === 'rule_b' ? `Rule B r=${p.rule_b_rate}` : 'fixed'})</span>
        <span class="mono">Protocol SHA-256: ${esc(s.protocol_sha256.slice(0, 16))}… · α = ${p.alpha} (min ${p.min_marked_per_arm}/arm)</span>
      </div>
      <div class="ablation-bar">
        <div class="pills">
          ${btn(`All (${s.total_items})`, 'setBlindFilter', '', blindFilter === 'all' ? 'active' : '', 'all')}
          ${btn(`Unmarked (${unmarkedCount})`, 'setBlindFilter', '', blindFilter === 'unmarked' ? 'active' : '', 'unmarked')}
          ${btn(`Marked (${s.marked_items})`, 'setBlindFilter', '', blindFilter === 'marked' ? 'active' : '', 'marked')}
        </div>
        <label class="togglechk" style="margin-left:auto"><input type="checkbox" id="blindExcerptsChk" ${showBlindExcerpts ? 'checked' : ''}><span>Show plain note excerpts</span></label>
      </div>
      <div id="blindItemsList">
        ${
          shownItems.length
            ? shownItems
                .map(
                  (it) => `<article class="blind-card" data-code="${esc(it.code)}">
                  <div class="between">
                    <div class="row"><strong>Item ${it.pos}</strong><span class="blind-code">[${esc(it.code)}]</span></div>
                    <div class="row">
                      ${[
                        ['same', 'Same'],
                        ['connected', 'Connected'],
                        ['no', 'No'],
                      ]
                        .map(([mk, lbl]) =>
                          btn(lbl, 'markBlindItem', '', it.mark === mk ? 'active small' : 'small', `${it.code}:${mk}`, `aria-pressed="${it.mark === mk}"`),
                        )
                        .join('')}
                      ${it.mark ? btn('Clear', 'markBlindItem', '', 'plain small', `${it.code}:`) : ''}
                    </div>
                  </div>
                  <div class="pairinfo" style="margin-bottom:0">
                    <div>
                      ${key(v.a_name, 'a')}
                      <h3>${esc(it.a_title)}</h3>
                      <small class="mono">${esc(it.a_file)}</small>
                      ${showBlindExcerpts ? `<p style="margin-top:6px">${esc(it.a_excerpt || 'No body text.')}</p>` : ''}
                    </div>
                    <div>
                      ${key(v.b_name, 'b')}
                      <h3>${esc(it.b_title)}</h3>
                      <small class="mono">${esc(it.b_file)}</small>
                      ${showBlindExcerpts ? `<p style="margin-top:6px">${esc(it.b_excerpt || 'No body text.')}</p>` : ''}
                    </div>
                  </div>
                </article>`,
                )
                .join('')
            : `<div class="panel empty"><p>No items match the “${esc(blindFilter)}” filter.</p></div>`
        }
      </div>`,
  );

  const chk = $('#blindExcerptsChk');
  if (chk) {
    chk.onchange = (e) => {
      showBlindExcerpts = e.target.checked;
      renderBlindSession();
    };
  }
}

function openBlindBuilderModal() {
  const avail = (state?.brains || []).filter((b) => b.available);
  if (avail.length < 2) throw Error('Load at least two vaults before creating a blind evaluation protocol.');
  const defA = picks[0] && avail.some((b) => b.id === picks[0]) ? picks[0] : avail[0].id;
  const defB =
    picks[1] && picks[1] !== defA && avail.some((b) => b.id === picks[1])
      ? picks[1]
      : avail.find((b) => b.id !== defA).id;
  const vOpts = avail.map((b) => [b.id, `${b.name} (${b.count} notes)`]);

  show(
    'New Blind Evaluation Protocol',
    `<form>
      <p>Seals a shuffled marking sheet of discordant pairs (M \\ T, T \\ M) plus random controls (R).</p>
      <div class="two">
        <label>Vault A<select id="blVaultA">${options(vOpts, defA)}</select></label>
        <label>Vault B<select id="blVaultB">${options(vOpts, defB)}</select></label>
      </div>
      <div class="two">
        <label>Comparator arm (M)<select id="blComp">
          ${options(
            [
              ['ra', 'Resource Allocation (2-hop Σ 1/k_u)'],
              ['aa', 'Adamic–Adar (2-hop Σ 1/ln k_u)'],
              ['ja', 'Neighborhood Jaccard (2-hop)'],
              ['link_model', '5-fold Ridge Logistic Link Model'],
            ],
            'ra',
          )}
        </select></label>
        <label>TF-IDF baseline bar mode (T)<select id="blBarMode">
          ${options(
            [
              ['rule_b', 'Rule B within-vault distance ≥ 3 null (leakage-free)'],
              ['fixed', 'Fixed TF-IDF cosine cutoff'],
            ],
            'rule_b',
          )}
        </select></label>
      </div>
      <div class="two">
        <label id="blRateWrap">Rule B within-vault tail rate r<select id="blRuleBRate">
          ${options(
            [
              ['0.10', '0.10 (90th percentile of far-apart pairs)'],
              ['0.05', '0.05 (95th percentile · default)'],
              ['0.02', '0.02 (98th percentile)'],
              ['0.01', '0.01 (99th percentile)'],
            ],
            '0.05',
          )}
        </select></label>
        <label id="blFixedWrap" hidden>Fixed TF-IDF cosine cutoff<input type="number" id="blFixedCut" min="0.02" max="0.95" step="0.01" value="0.20"></label>
        <label>One-sided Fisher α<select id="blAlpha">
          ${options(
            [
              ['0.05', '0.05 (default)'],
              ['0.025', '0.025'],
              ['0.01', '0.01'],
              ['0.10', '0.10'],
            ],
            '0.05',
          )}
        </select></label>
      </div>
      <details>
        <summary>Pre-registered minimum counts &amp; deterministic seeds</summary>
        <div class="two">
          <label>Min marked per arm (M and T)<input type="number" id="blMinArm" min="1" max="50" value="3"></label>
          <label>Min yes &amp; min no for M ∪ R curve<input type="number" id="blMinCurve" min="1" max="50" value="3"></label>
        </div>
        <div class="two">
          <label>Random control seed (R)<input type="text" id="blRandSeed" maxlength="100" value="callosum-random-v1"></label>
          <label>List shuffle seed<input type="text" id="blShufSeed" maxlength="100" value="callosum-shuffle-v1"></label>
        </div>
      </details>
      ${formEnd('Freeze protocol & build blind list', 'createBlindSession')}
    </form>`,
    true,
  );

  $('#blBarMode').onchange = (e) => {
    const isRb = e.target.value === 'rule_b';
    $('#blRateWrap').hidden = !isRb;
    $('#blFixedWrap').hidden = isRb;
  };
}

Object.assign(actions, {
  openBlindBuilder: openBlindBuilderModal,
  startBlindFromCompare: () => openBlindBuilderModal(),
  createBlindSession: async () => {
    const a = $('#blVaultA')?.value,
      b = $('#blVaultB')?.value;
    if (!a || !b || a === b) throw Error('Select two distinct vaults.');
    const comparator = $('#blComp').value;
    const bar_mode = $('#blBarMode').value;
    const rule_b_rate = +($('#blRuleBRate')?.value || 0.05);
    const bar_cutoff = +($('#blFixedCut')?.value || 0.2);
    const alphaVal = +($('#blAlpha')?.value || 0.05);
    const min_marked_per_arm = +($('#blMinArm')?.value || 3);
    const min_yes_and_no_for_curve = +($('#blMinCurve')?.value || 3);
    const random_seed = $('#blRandSeed')?.value || 'callosum-random-v1';
    const shuffle_seed = $('#blShufSeed')?.value || 'callosum-shuffle-v1';

    const session = await waiting(
      comparator === 'link_model'
        ? 'Fitting 5-fold link model & sealing blind evaluation arms…'
        : 'Computing comparator scores, calibrating bar & sealing blind list…',
      async () => {
        const mode = comparator === 'link_model' ? 'connect' : 'compare';
        const analyzed = await api('analyze', { a, b, mode });
        if (picks[0] === a && picks[1] === b) result = analyzed;
        return api('blind-create', {
          a,
          b,
          file: analyzed.file,
          comparator,
          bar_mode,
          rule_b_rate,
          bar_cutoff,
          alpha: alphaVal,
          min_marked_per_arm,
          min_yes_and_no_for_curve,
          random_seed,
          shuffle_seed,
        });
      },
    );
    if (!session) return;
    closeBox();
    activeBlind = session;
    blindFilter = 'all';
    await sync();
    current = 'blind';
    history.replaceState(null, '', '#blind');
    renderBlindSession();
    say(`Blind list sealed (${session.total_items} shuffled items).`);
  },
  openBlindSession: async (sid) => {
    activeBlind = await waiting('Loading blind evaluation session…', () => api('blind-get', { id: sid }));
    blindFilter = 'all';
    renderBlindSession();
  },
  closeBlindSession: async () => {
    activeBlind = null;
    await sync();
    blindView();
  },
  setBlindFilter: (f) => {
    blindFilter = f;
    renderBlindSession();
  },
  markBlindItem: async (raw) => {
    if (!activeBlind) return;
    const [code, mk] = String(raw).split(':');
    const y = window.scrollY;
    activeBlind = await api('blind-mark', { id: activeBlind.id, code, mark: mk || null });
    await sync();
    renderBlindSession();
    window.scrollTo(0, y);
  },
  openBlindMdImport: () => {
    pendingBlindMd = null;
    show(
      'Import Marked BLIND_LIST.md',
      `<p>Upload or paste a <code>BLIND_LIST.md</code> sheet originally exported from this session with <code>same</code>, <code>connected</code>, or <code>no</code> written after <code>Your call:</code>. All 8-hex item headings must match this session’s sealed key.</p>
      <label>Choose marked Markdown file<input type="file" id="blindMdFile" accept=".md,.txt,text/markdown"></label>
      <label>Or paste marked Markdown<textarea id="blindMdText" rows="8" class="mono" placeholder="## Item 1 [a1b2c3d4]&#10;...&#10;- **Your call:** connected"></textarea></label>
      ${formEnd('Verify codes & import marks', 'commitBlindMdImport')}`,
      true,
    );
    $('#blindMdFile').onchange = async (e) => {
      const f = e.target.files?.[0];
      if (f) $('#blindMdText').value = await f.text();
    };
  },
  commitBlindMdImport: async () => {
    const markdown = $('#blindMdText')?.value || '';
    if (!markdown.trim()) throw Error('Choose or paste a marked BLIND_LIST.md file first.');
    activeBlind = await waiting('Validating item codes & importing marks…', () =>
      api('blind-import-md', { id: activeBlind.id, markdown }),
    );
    closeBox();
    await sync();
    renderBlindSession();
    say(`Imported marks (${activeBlind.marked_items} / ${activeBlind.total_items} marked).`);
  },
  confirmUnblind: () => {
    if (!activeBlind) return;
    if (activeBlind.marked_items < 1) {
      throw Error('Mark at least one item before unblinding and locking this session.');
    }
    const p = activeBlind.protocol;
    show(
      'Lock marks and unblind?',
      `<p><strong>${activeBlind.marked_items} of ${activeBlind.total_items}</strong> marked (protocol minimum: ${p.min_marked_per_arm} per discordant arm).</p>
      <div class="warn">Irreversible: unblinding permanently locks marks and reveals arm labels, scores, and Fisher test results.</div>
      ${formEnd('Freeze marks & unblind', 'runUnblindNow')}`,
    );
  },
  runUnblindNow: async () => {
    if (!activeBlind) return;
    activeBlind = await waiting('Unblinding arms, running exact Fisher test & fitting logistic curve…', () =>
      api('blind-unblind', { id: activeBlind.id }),
    );
    closeBox();
    await sync();
    renderBlindSession();
    say('Session unblinded and permanently locked.');
  },
  dlBlindMd: () => {
    if (!activeBlind) return;
    download(`BLIND_LIST-${activeBlind.id.slice(0, 8)}.md`, activeBlind.markdown_list, 'text/markdown');
  },
  dlBlindCounts: () => {
    if (!activeBlind?.counts_export) return;
    download(`COUNTS-${activeBlind.id.slice(0, 8)}.json`, JSON.stringify(activeBlind.counts_export, null, 2) + '\n', 'application/json');
  },
  dlBlindKey: () => {
    if (!activeBlind?.key_export) return;
    download(`KEY-${activeBlind.id.slice(0, 8)}.json`, JSON.stringify(activeBlind.key_export, null, 2) + '\n', 'application/json');
  },
  dlBlindEval: () => {
    if (!activeBlind?.evaluation) return;
    download(`EVALUATION-${activeBlind.id.slice(0, 8)}.json`, JSON.stringify(activeBlind.evaluation, null, 2) + '\n', 'application/json');
  },
  dlBlindLatex: () => {
    if (!activeBlind?.latex_export) return;
    download(`blind-eval-${activeBlind.id.slice(0, 8)}.tex`, activeBlind.latex_export, 'application/x-tex');
  },
  dlBlindCapsule: () => {
    if (!activeBlind) return;
    return exportCapsuleDownload(`blind-eval-${activeBlind.id.slice(0, 8)}.repro.json`, {
      kind: 'blind-eval',
      id: activeBlind.id,
    });
  },
});
