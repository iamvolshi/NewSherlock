/* Sherlock frontend ΓÇö wired to the Sherlock API.
 *
 * Keeps the existing visual shell (topbar, landing, gate, ingestion terminal,
 * evidence drawer, SHERLOCK terminal) but replaces every simulated data source
 * with calls to the backend. The backend owns all case truth, evidence
 * identity, manifest state, reasoning output, and the report.
 */

const appEl = document.querySelector('#app');

let caseId = null;
let caseName = 'Untitled Case';
let selectedFiles = [];
let manifestCache = null;

const main = () => document.querySelector('#main');

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const escapeHtml = (s) =>
  String(s).replace(/[&<>"']/g, (c) =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])
  );

// Circuit breaker for the primary answer path. When consecutive /ask
// failures trip the breaker, subsequent /ask calls fast-fail to a
// deterministic degraded envelope instead of hitting the backend again.
const circuitBreaker = {
  failures: 0,
  trippedUntil: 0,
  threshold: 3,
  cooldownMs: 30000,
  trip() {
    this.failures = 0;
    this.trippedUntil = Date.now() + this.cooldownMs;
  },
  isTripped() {
    return Date.now() < this.trippedUntil;
  },
};

const degradedEnvelope = (statusText) => ({
  service_status: 'degraded',
  question: '',
  status: 'NO_SUPPORT',
  answer: 'Service temporarily unavailable. The backend is not responding.',
  supporting_refs: [],
  claims: [],
  provenance: { available: false, reason: 'not_created' },
  error: statusText,
});

// Deterministic fallback: network errors, aborts, and non-2xx responses all
// resolve to a degraded envelope (or rethrow for non-ask callers) rather than
// a raw throw that the UI would render verbatim.
const api = async (path, opts = {}) => {
  const deadlineMs = opts.timeoutMs !== undefined ? opts.timeoutMs : 10000;
  const isAsk = path.endsWith('/ask');
  if (isAsk && circuitBreaker.isTripped()) {
    return degradedEnvelope('circuit breaker open');
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), deadlineMs);
  try {
    const res = await fetch(path, { ...opts, signal: controller.signal });
    if (!res.ok) {
      let message = res.statusText;
      let body = null;
      try {
        body = await res.json();
        message = (body && body.error) || message;
      } catch (e) {
        /* keep status text */
      }
      if (isAsk) {
        circuitBreaker.failures += 1;
        if (circuitBreaker.failures >= circuitBreaker.threshold) {
          circuitBreaker.trip();
        }
        return degradedEnvelope(message);
      }
      throw new Error(message);
    }
    if (isAsk && circuitBreaker.failures > 0) {
      // A successful call resets the failure counter.
      circuitBreaker.failures = 0;
    }
    return await res.json();
  } catch (e) {
    const aborted = e.name === 'AbortError';
    if (isAsk) {
      const detail = aborted ? 'request timed out' : (e.message || String(e));
      circuitBreaker.failures += 1;
      if (circuitBreaker.failures >= circuitBreaker.threshold) {
        circuitBreaker.trip();
      }
      return degradedEnvelope(detail);
    }
    throw e;
  } finally {
    clearTimeout(timer);
  }
};

function renderMarkdown(md) {
  if (!md || typeof md !== 'string') { return ''; }
  const lines = md.split('\n');
  let html = '';
  let inUl = false;
  let inOl = false;
  let inBlock = false;
  const closeLists = () => { if (inUl) { html += '</ul>'; inUl = false; } if (inOl) { html += '</ol>'; inOl = false; } };
  const renderInline = (s) => {
    s = escapeHtml(s);
    s = s.replace(/\*\*(.+?)\*\*/g, '<b>$1</b>');
    s = s.replace(/`([^`]+)`/g, '<code>$1</code>');
    return s;
  };
  for (let i = 0; i < lines.length; i++) {
    let line = lines[i];
    if (/^```/.test(line)) {
      if (inBlock) { html += '</code></pre>'; inBlock = false; } else { closeLists(); html += '<pre class="code-block"><code>'; inBlock = true; }
      continue;
    }
    if (inBlock) { html += escapeHtml(line) + '\n'; continue; }
    if (/^---$/.test(line)) { closeLists(); html += '<hr>'; continue; }
    const h = line.match(/^(#{1,3})\s+(.*)/);
    if (h) { closeLists(); const lvl = h[1].length; html += `<h${lvl}>${renderInline(h[2])}</h${lvl}>`; continue; }
    if (/^> /.test(line)) { closeLists(); html += `<blockquote>${renderInline(line.slice(2))}</blockquote>`; continue; }
    const ulItem = line.match(/^[-*]\s+(.*)/);
    const olItem = line.match(/^\d+\.\s+(.*)/);
    if (ulItem) {
      if (!inUl) { closeLists(); html += '<ul>'; inUl = true; }
      html += `<li>${renderInline(ulItem[1])}</li>`; continue;
    }
    if (olItem) {
      if (!inOl) { closeLists(); html += '<ol>'; inOl = true; }
      html += `<li>${renderInline(olItem[1])}</li>`; continue;
    }
    if (line.trim()) { closeLists(); html += `<p>${renderInline(line)}</p>`; continue; }
  }
  if (inBlock) { html += '</code></pre>'; }
  closeLists();
  return html;
}

function openDocketIndexDrawer() {
  if (!caseId) { return; }
  const existing = document.querySelector('#docketIndexDrawer');
  if (existing) { existing.closest('.drawer-backdrop').remove(); }

  const backdrop = document.createElement('div');
  backdrop.className = 'drawer-backdrop';
  const drawer = document.createElement('aside');
  drawer.id = 'docketIndexDrawer';
  drawer.className = 'drawer';
  drawer.innerHTML = `
    <div class="drawer-head">
      <span class="eyebrow">DOCKET INDEX</span>
      <button class="x" data-close="docketIndexDrawer">├ù</button>
    </div>
    <div class="drawer-body">
      <div class="drawer-title">Case: ${escapeHtml(caseName)}</div>
      <div class="docket-index-status">loadingΓÇª</div>
      <table class="docket-index-table">
        <thead><tr><th>ID</th><th>TARGET</th><th>EVIDENCE</th><th>ACTIONS</th></tr></thead>
        <tbody></tbody>
      </table>
    </div>
  `;
  backdrop.append(drawer);
  document.body.append(backdrop);
  document
    .querySelector('#docketIndexDrawer [data-close]')
    .addEventListener('click', () => backdrop.remove());
  backdrop.addEventListener('click', (e) => {
    if (e.target === backdrop) { backdrop.remove(); }
  });

  const statusEl = drawer.querySelector('.docket-index-status');
  const tbody = drawer.querySelector('.docket-index-table tbody');

  api(`/api/cases/${caseId}/dockets`)
    .then((res) => {
      statusEl.textContent = `${res.count} docket(s)`;
      if (!res.dockets || !res.dockets.length) {
        tbody.innerHTML = '<tr><td colspan="4">No Dockets for this case.</td></tr>';
        return;
      }
      tbody.innerHTML = res.dockets.map((d) => `
        <tr>
          <td><code>${escapeHtml(d.docket_id)}</code></td>
          <td>${escapeHtml(d.target)}</td>
          <td>${(d.member_evidence_ids || []).map(escapeHtml).join(', ') || 'ΓÇö'}</td>
          <td><button class="ghost inspect-btn" data-id="${escapeHtml(d.docket_id)}">Inspect</button></td>
        </tr>
      `).join('');
      tbody.querySelectorAll('.inspect-btn').forEach((btn) => {
        btn.addEventListener('click', () => {
          backdrop.remove();
          openDocketDrawer(caseId, btn.dataset.id);
        });
      });
    })
    .catch(() => {
      statusEl.textContent = 'Failed to load Docket index.';
    });
}

function shell() {
  appEl.innerHTML = `<div class="shell">
    <header class="topbar">
      <div class="brand">SHERLOCK</div>
      <div class="top-actions"><span id="caseLabel">NO ACTIVE CASE</span><button class="ghost" id="signInGoogleBtn"><span class="g-icon">G</span> Sign in with Google</button><button class="ghost" id="signInBtn">SIGN IN</button><button class="primary" id="openWorkspaceBtn">Open workspace →</button></div>
    </header>
    <main id="main"></main>
    <button class="talk hidden" id="talk">TALK TO SHERLOCK</button>
    <section class="chat-drawer" id="chat">
      <div class="chat-head"><b>SHERLOCK TERMINAL</b><button class="x" data-close="chat">├ù</button></div>
      <div class="tabs"><button data-tab="all" class="active">ALL</button><button data-tab="sherlock">SHERLOCK</button></div>
      <div class="messages" id="messages"></div>
      <form class="composer" id="composer"><input id="question" placeholder="Ask Sherlock about this caseΓÇª"/><button>ASK</button></form>
    </div>
    <section class="evidence-drawer" id="evidenceDrawer">
      <div class="drawer-top"><div><span class="eyebrow">RECOVERED EVIDENCE</span><h3 id="evidenceTitle">Evidence Room</h3></div><button class="x" data-close="evidenceDrawer">├ù</button></div>
      <div class="help"><b>SELECT WHAT YOU NEED.</b> Browse recovered evidence here. Search filters by canonical id.</div>
      <div class="file-tools"><input id="evidenceSearch" placeholder="Filter evidenceΓÇª"></div>
      <div class="file-list" id="fileList"></div>
      <div class="selection-summary"><span id="selectionCount">Nothing selected</span></div>
      <div class="drawer-actions"><button class="ghost" id="backGroups">ΓåÉ TYPES</button><button class="primary no-margin" id="watsonBtn">INVESTIGATE WITH WATSON</button></div>
    </section>
    <footer class="evidence-footer hidden" id="evidenceFooter"><button id="openEvidence"><span class="folder">Γû▒</span><b>EVIDENCE</b></button><button id="docketIndexBtn"><span class="folder">≡ƒôï</span><b>DOCKETS</b></button></footer>
  </div>`;
  wireShell();
  landing();
}

function wireShell() {
  document.querySelector('#openEvidence').onclick = () =>
    document.querySelector('#evidenceDrawer').classList.add('open');
  document.querySelector('#talk').onclick = () =>
    document.querySelector('#chat').classList.add('open');
  document.querySelectorAll('[data-close]').forEach((b) => {
    b.onclick = () =>
      document.querySelector('#' + b.dataset.close).classList.remove('open');
  });
  document.querySelectorAll('[data-tab]').forEach((b) => {
    b.onclick = () => {
      document
        .querySelectorAll('[data-tab]')
        .forEach((x) => x.classList.remove('active'));
      b.classList.add('active');
      const tab = b.dataset.tab;
      document.querySelectorAll('.msg').forEach((x) => {
        x.style.display =
          tab === 'all' || x.dataset.kind === tab ? 'block' : 'none';
      });
      document.querySelector('#composer').style.display =
        tab === 'bots' ? 'none' : 'flex';
    };
  });
  document.querySelector('#composer').onsubmit = (e) => {
    e.preventDefault();
    const input = document.querySelector('#question');
    const q = input.value.trim();
    if (!q) return;
    input.value = '';
    askSherlock(q);
  };
  document.querySelector('#evidenceSearch').oninput = (e) => {
    const q = e.target.value.toLowerCase();
    document.querySelectorAll('#fileList .item-row').forEach((r) => {
      r.style.display = r.textContent.toLowerCase().includes(q) ? 'grid' : 'none';
    });
  };
  document.querySelector('#backGroups').onclick = () => {};
  document.querySelector('#watsonBtn').onclick = generateWatsonReport;
  document.querySelector('#docketIndexBtn').onclick = openDocketIndexDrawer;
  const openWorkspaceBtn = document.querySelector('#openWorkspaceBtn');
  if (openWorkspaceBtn) openWorkspaceBtn.onclick = () => { const id = localStorage.getItem('activeCaseId'); if (!id) { const lbl = document.querySelector('#caseLabel'); if (lbl) lbl.textContent = 'NO ACTIVE CASE (sign in first)'; } else { document.querySelector('#evidenceDrawer').classList.add('open'); } };
  // SIGN IN ΓÇö creates active case via POST /api/cases (api() preserves circuitBreaker at :28 and degradedEnvelope at :42)
  const signInBtn = document.querySelector('#signInBtn') || document.querySelector('#signInGoogleBtn');
  const caseLabelEl = document.querySelector('#caseLabel');
  const updateCaseLabel = (id) => {
    if (!caseLabelEl) return;
    if (!id) {
      caseLabelEl.textContent = 'NO ACTIVE CASE';
    } else {
      const short = id.length > 16 ? `${id.slice(0, 16)}...` : id;
      caseLabelEl.textContent = `CASE: ${short}`;
      caseLabelEl.title = id;
    }
  };
  const setSignedIn = (id) => {
    caseId = id;
    caseName = id;
    localStorage.setItem('activeCaseId', id);
    updateCaseLabel(id);
    if (signInBtn) signInBtn.textContent = 'SIGN OUT';
    const chooseBtn = document.querySelector('#choose');
    if (chooseBtn) chooseBtn.disabled = false;
  };
  const clearSignedIn = () => {
    localStorage.removeItem('activeCaseId');
    caseId = null;
    caseName = 'Untitled Case';
    updateCaseLabel(null);
    if (signInBtn) signInBtn.textContent = 'SIGN IN';
    const chooseBtn = document.querySelector('#choose');
    if (chooseBtn) chooseBtn.disabled = false;
  };
  if (signInBtn) {
    signInBtn.addEventListener('click', async () => {
      const existing = localStorage.getItem('activeCaseId');
      if (existing) {
        clearSignedIn();
        return;
      }
      try {
        signInBtn.disabled = true;
        signInBtn.textContent = 'CREATING...';
        const res = await api('/api/cases', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name: 'event-2026-rc1' }),
        });
        const newId = res.case_id || res.id || res.caseId || res.data?.case_id;
        if (!newId) throw new Error(`no case_id in response ${JSON.stringify(res)}`);
        setSignedIn(newId);
        console.log('active case', newId);
      } catch (e) {
        console.error('createActiveCase failed', e);
        updateCaseLabel(null);
        if (signInBtn) signInBtn.textContent = 'SIGN IN';
        // api() for /api/cases throws on failure (not degradedEnvelope), surface via console
      } finally {
        if (signInBtn) signInBtn.disabled = false;
        if (!localStorage.getItem('activeCaseId') && signInBtn) signInBtn.textContent = 'SIGN IN';
      }
    });
    // restore on load
    const saved = localStorage.getItem('activeCaseId');
    if (saved) {
      setSignedIn(saved);
    }
  }
}

function landing() {
  main().innerHTML = `<div class="hero-center">
    <div class="eyebrow">SHERLOCK</div>
    <h1>Find Your Work</h1>
    <p>Reconstruct years of work from documents, email, images, audio, and more.</p>
    <div id="dropZone" class="drop-card">
      <div class="drop-icon">∩╝ï</div>
      <strong>Drop your work here</strong>
      <span>or choose files</span>
      <span class="types">DOCUMENTS · EMAIL · IMAGES · AUDIO · ARCHIVES</span>
      <button class="primary" id="choose">CHOOSE EVIDENCE</button>
      <input id="files" class="hidden" type="file" multiple>
    </div>
    <div class="micro">The source you upload is a container. Every recoverable file and record inside it becomes evidence.</div>
  </section>`;
  const fileInput = document.querySelector('#files');
  const drop = document.querySelector('#drop');
  const fileInputLight = document.querySelector('#fileInput');
  const dropZoneLight = document.querySelector('#dropZone');
  const chooseLight = document.querySelector('#chooseFilesBtn');
  if (fileInput && drop) {
    const chooseBtn = document.querySelector('#choose');
    if (chooseBtn) chooseBtn.onclick = () => fileInput.click();
    fileInput.onchange = () => authorize(fileInput.files);
    drop.ondragover = (e) => e.preventDefault();
    drop.ondrop = (e) => {
      e.preventDefault();
      authorize(e.dataTransfer.files);
    };
  }
  if (fileInputLight && dropZoneLight) {
    if (chooseLight) chooseLight.onclick = () => fileInputLight.click();
    fileInputLight.onchange = () => authorize(fileInputLight.files);
    dropZoneLight.ondragover = (e) => e.preventDefault();
    dropZoneLight.ondrop = (e) => {
      e.preventDefault();
      authorize(e.dataTransfer.files);
    };
    dropZoneLight.addEventListener('click', () => fileInputLight.click());
  }
}

function authorize(files) {
  selectedFiles = Array.from(files);
  main().innerHTML = `<section class="gate">
    <div class="eyebrow">CREATE CASE</div>
    <h2>Evidence needs a case.</h2>
    <p>Name this investigation. You can add more source material before reconstruction begins.</p>
    <label>CASE NAME<input id="caseName" autofocus placeholder="e.g. Project Reconstruction"></label>
    <button class="primary" id="create">CREATE CASE</button>
  </section>`;
  document.querySelector('#create').onclick = startCase;
}

function stage(label, result) {
  const terminal = document.querySelector('#terminal');
  if (!terminal) return null;
  const row = document.createElement('div');
  row.className = 'stage-row fade-in';
  const escResult = escapeHtml(result);
  const copyBtn = (label === 'CASE CREATED' || label === 'CASE REUSED')
    ? `<button class="copy-btn" title="Copy case_id" onclick="navigator.clipboard.writeText('${escResult}')">ΓÄÿ</button>`
    : '';
  row.innerHTML = `<span>${label}</span><div class="bar"><i></i></div><b>${escResult}</b>${copyBtn}`;
  // data-timeline persistent log marker
  row.setAttribute('data-timeline', label);
  terminal.append(row);
  // trigger bar fill
  requestAnimationFrame(() => {
    const bar = row.querySelector('i');
    if (bar) bar.style.width = '100%';
  });
  return row;
}

const stageSleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function startCase() {
  caseName = (document.querySelector('#caseName').value || '').trim() || 'Untitled Case';
  document.querySelector('#caseLabel').textContent = caseName.toUpperCase();
  main().innerHTML = `<section class="investigation">
    <div class="eyebrow">${caseName} / INGESTION</div>
    <h2 id="phaseTitle">Creating case</h2>
    <div class="terminal" id="terminal" data-timeline></div>
  </section>`;
  try {
    // Staged reveal ΓÇö backend stays fast, UI staggers 380ms per line for readability
    const reveal = async (label, value) => {
      await stageSleep(380);
      stage(label, value);
    };
    // Reuse active case from SIGN IN if exists and still valid
    if (caseId) {
      try {
        await api(`/api/cases/${caseId}`);
        await reveal('CASE REUSED', caseId);
      } catch (e) {
        // stale caseId (e.g., Cloud Run /tmp lost), clear and create new
        caseId = null;
        localStorage.removeItem('activeCaseId');
        const created = await api('/api/cases', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name: caseName }),
        });
        caseId = created.case_id;
        localStorage.setItem('activeCaseId', caseId);
        const short = caseId.length > 16 ? `${caseId.slice(0, 16)}...` : caseId;
        const lbl = document.querySelector('#caseLabel');
        if (lbl) { lbl.textContent = `CASE: ${short}`; lbl.title = caseId; }
        await reveal('CASE CREATED', caseId);
      }
    } else {
      const created = await api('/api/cases', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: caseName }),
      });
      caseId = created.case_id;
      localStorage.setItem('activeCaseId', caseId);
      const short = caseId.length > 16 ? `${caseId.slice(0, 16)}...` : caseId;
      const lbl = document.querySelector('#caseLabel');
      if (lbl) { lbl.textContent = `CASE: ${short}`; lbl.title = caseId; }
      await reveal('CASE CREATED', caseId);
    }
    await reveal('EVIDENCE RECEIVED', `${selectedFiles.length} file(s)`);

    const form = new FormData();
    selectedFiles.forEach((f) => form.append('files', f));
    const uploaded = await api(`/api/cases/${caseId}/evidence`, {
      method: 'POST',
      body: form,
    });
    for (const r of uploaded.registered) {
      await reveal('EVIDENCE REGISTERED', r.filename || r.canonical_id);
    }

    manifestCache = await api(`/api/cases/${caseId}/manifest`);
    await reveal('MANIFEST BUILT', `${manifestCache.evidence_count} item(s)`);
    // Keep all 4+ lines visible for 3s before auto-advancing to EVIDENCE/DOCKETS
    await stageSleep(3000);

    document.querySelector('#caseLabel').textContent =
      `${caseName.toUpperCase()} ┬╖ ${manifestCache.evidence_count} EVIDENCE`;
    document.querySelector('#evidenceFooter').classList.remove('hidden');
    document.querySelector('#talk').classList.remove('hidden');
    renderManifest();
  } catch (e) {
    stage('ERROR', String(e.message || e));
  }
}

function renderManifest() {
  document.querySelector('#evidenceTitle').textContent =
    `Evidence Room (${manifestCache.evidence_count})`;
  const list = document.querySelector('#fileList');
  if (!manifestCache.entries.length) {
    list.innerHTML = `<div class="item-row"><span>No evidence registered yet.</span></div>`;
    return;
  }
  list.innerHTML = manifestCache.entries
    .map(
      (entry) => `<label class="item-row">
        <input type="checkbox" data-id="${entry.evidence_id}">
        <span>ERIE</span>
        <b>${entry.evidence_id}</b>
        <small>${entry.available ? 'available' : 'missing'}</small>
        <em>${entry.source_ids.length} src</em>
      </label>`
    )
    .join('');
}

function renderProvenance(provenance) {
  if (!provenance) return '';
  if (provenance.available) {
    const docketId = provenance.docket_id;
    const shortId = docketId.replace(/^docket_/, '');
    let custodyHint = '';
    if (provenance.custody) {
      custodyHint =
        ` ┬╖ ${provenance.custody.nodes.length}n / ${provenance.custody.edges.length}e`;
      if (provenance.custody.missing_docket_ids.length) {
        custodyHint += ` ┬╖ <b>[MISSING]</b> ${provenance.custody.missing_docket_ids.length}`;
      }
    }
    return `PROVENANCE <span class="prov-badge prov-ok" data-docket="${escapeHtml(docketId)}" title="${escapeHtml(docketId)}">docket:${escapeHtml(shortId)}</span><span class="prov-hint">${custodyHint}</span>`;
  }
  const reason = provenance.reason || 'unavailable';
  return `PROVENANCE <span class="prov-badge prov-unavailable">unavailable: ${escapeHtml(reason)}</span>`;
}

async function openDocketDrawer(caseId, docketId) {
  const existing = document.querySelector('#docketDrawer');
  if (existing) existing.remove();
  const backdrop = document.createElement('div');
  backdrop.className = 'drawer-backdrop';
  const drawer = document.createElement('aside');
  drawer.id = 'docketDrawer';
  drawer.className = 'drawer';
  drawer.innerHTML = `
    <div class="drawer-head">
      <span class="eyebrow">DOCKET PROVENANCE</span>
      <button class="x" data-close="docketDrawer">├ù</button>
    </div>
    <div class="drawer-body">
      <div class="drawer-title">${escapeHtml(docketId)}</div>
      <div class="drawer-status">loadingΓÇª</div>
      <div class="drawer-custody"></div>
    </div>
  `;
  backdrop.append(drawer);
  document.body.append(backdrop);
  document
    .querySelector('#docketDrawer [data-close]')
    .addEventListener('click', () => backdrop.remove());
  backdrop.addEventListener('click', (e) => {
    if (e.target === backdrop) backdrop.remove();
  });
  const statusEl = drawer.querySelector('.drawer-status');
  const custodyEl = drawer.querySelector('.drawer-custody');
  try {
    const res = await api(
      `/api/cases/${caseId}/dockets/${docketId}/provenance`
    );
    const prov = res.provenance;
    if (prov.available) {
      const custody = prov.custody || { nodes: [], edges: [], missing_docket_ids: [] };
      const missing = custody.missing_docket_ids;
      let html = `
        <div class="custody-summary">
          <span>${custody.nodes.length} nodes</span>
          <span>${custody.edges.length} edges</span>
        </div>
      `;
      if (missing.length) {
        html += `<div class="custody-missing"><b>[MISSING]</b> ${missing.map((m) => `<code>${escapeHtml(m)}</code>`).join(', ')}</div>`;
      }
      if (custody.nodes.length) {
        html += '<div class="custody-section"><b>nodes</b><ul>' +
          custody.nodes.map((n) => `<li><b>[${escapeHtml(n.kind)}]</b> {ref: <code>${escapeHtml(n.ref_id)}</code>}</li>`).join('') +
          '</ul></div>';
      }
      if (custody.edges.length) {
        html += '<div class="custody-section"><b>edges</b><ul>' +
          custody.edges.map((e) => `<li><b>[${escapeHtml(e.kind)}]</b> {from: <code>${escapeHtml(e.from.ref_id)}</code> ΓåÆ to: <code>${escapeHtml(e.to.ref_id)}</code>}</li>`).join('') +
          '</ul></div>';
      }
      if (!custody.nodes.length && !custody.edges.length && !missing.length) {
        html += '<div class="custody-empty">root docket, no custody links</div>';
      }
      statusEl.textContent = 'available';
      custodyEl.innerHTML = html;
    } else {
      statusEl.innerHTML = `unavailable: ${escapeHtml(prov.reason || 'unknown')}`;
      custodyEl.innerHTML = '';
    }
  } catch (err) {
    statusEl.textContent = 'error loading provenance';
    custodyEl.innerHTML = `<div class="custody-error">${escapeHtml(String(err.message || err))}</div>`;
  }
}

function generateWatsonReport() {
  if (!caseId) return;
  const existing = document.querySelector('#watsonDrawer');
  if (existing) existing.remove();
  const backdrop = document.createElement('div');
  backdrop.className = 'drawer-backdrop';
  const drawer = document.createElement('aside');
  drawer.id = 'watsonDrawer';
  drawer.className = 'drawer';
  drawer.innerHTML = `
    <div class="drawer-head">
      <span class="eyebrow">WATSON CASE REPORT</span>
      <button class="x" data-close="watsonDrawer">├ù</button>
    </div>
       <div class="drawer-body">
      <div class="drawer-title">${escapeHtml(caseName)}</div>
      <div class="report-content">generatingΓÇª</div>
    </div>
  `;
  backdrop.append(drawer);
  document.body.append(backdrop);
  document
    .querySelector('#watsonDrawer [data-close]')
    .addEventListener('click', () => backdrop.remove());
  backdrop.addEventListener('click', (e) => {
    if (e.target === backdrop) backdrop.remove();
  });
  api(`/api/cases/${caseId}/report`, { method: 'POST' })
    .then((res) => {
      const pre = drawer.querySelector('.report-content');
      if (res.format === 'markdown' && res.content) {
        pre.innerHTML = renderMarkdown(res.content);
      } else {
        pre.innerHTML = `<pre>${escapeHtml(JSON.stringify(res))}</pre>`;
      }
    })
    .catch((err) => {
      drawer.querySelector('.report-content').innerHTML =
        `<div class="report-error">Report error: ${escapeHtml(err.message || err)}</div>`;
    });
}

async function askSherlock(question) {
  const messages = document.querySelector('#messages');
  messages.insertAdjacentHTML(
    'beforeend',
    `<div class="msg user" data-kind="sherlock"><p>${escapeHtml(question)}</p></div>`
  );
  messages.scrollTop = messages.scrollHeight;
  try {
    const res = await api(`/api/cases/${caseId}/ask`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question }),
    });
    if (res.service_status === 'degraded') {
      messages.insertAdjacentHTML(
        'beforeend',
        `<div class="msg bot" data-kind="sherlock">
          <b>SHERLOCK [DEGRADED]</b>
          <p>${escapeHtml(res.answer)}</p>
          <small>${escapeHtml(res.error || 'service unavailable')}</small>
          <div class="prov-row">${renderProvenance(res.provenance)}</div>
        </div>`
      );
      messages.scrollTop = messages.scrollHeight;
      return;
    }
    const refs = res.supporting_refs.length
      ? `Supporting: ${res.supporting_refs.join(', ')}`
      : 'No supporting evidence in this investigation.';
    const answer =
      res.answer || (res.status === 'NO_SUPPORT' ? 'No supporting evidence.' : '');
    messages.insertAdjacentHTML(
      'beforeend',
      `<div class="msg bot" data-kind="sherlock">
        <b>SHERLOCK [${res.status}]</b>
        <p>${escapeHtml(answer)}</p>
        <small>${escapeHtml(refs)}</small>
        <div class="prov-row">${renderProvenance(res.provenance)}</div>
      </div>`
    );
    messages
      .querySelector('.prov-row .prov-badge[data-docket]:last-of-type')
      .addEventListener('click', () =>
        openDocketDrawer(caseId, res.provenance.docket_id)
      );
    messages.scrollTop = messages.scrollHeight;
  } catch (e) {
    messages.insertAdjacentHTML(
      'beforeend',
      `<div class="msg bot" data-kind="sherlock">
        <b>SHERLOCK [ERROR]</b>
        <p>${escapeHtml(String(e.message || e))}</p>
      </div>`
    );
  }
}

shell();
