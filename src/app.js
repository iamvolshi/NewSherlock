/* Sherlock frontend — wired to the Sherlock API.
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

const api = async (path, opts = {}) => {
  const res = await fetch(path, opts);
  if (!res.ok) {
    let message = res.statusText;
    try {
      const body = await res.json();
      message = body.error || message;
    } catch (e) {
      /* keep status text */
    }
    throw new Error(message);
  }
  return res.json();
};

function shell() {
  appEl.innerHTML = `<div class="shell">
    <header class="topbar">
      <div class="brand">SHERLOCK</div>
      <div class="top-actions"><span id="caseLabel">NO ACTIVE CASE</span><button class="ghost">SIGN IN</button></div>
    </header>
    <main id="main"></main>
    <button class="talk hidden" id="talk">TALK TO SHERLOCK</button>
    <section class="chat-drawer" id="chat">
      <div class="chat-head"><b>SHERLOCK TERMINAL</b><button class="x" data-close="chat">×</button></div>
      <div class="tabs"><button data-tab="all" class="active">ALL</button><button data-tab="sherlock">SHERLOCK</button></div>
      <div class="messages" id="messages"></div>
      <form class="composer" id="composer"><input id="question" placeholder="Ask Sherlock about this case…"/><button>ASK</button></form>
    </section>
    <section class="evidence-drawer" id="evidenceDrawer">
      <div class="drawer-top"><div><span class="eyebrow">RECOVERED EVIDENCE</span><h3 id="evidenceTitle">Evidence Room</h3></div><button class="x" data-close="evidenceDrawer">×</button></div>
      <div class="help"><b>SELECT WHAT YOU NEED.</b> Browse recovered evidence here. Search filters by canonical id.</div>
      <div class="file-tools"><input id="evidenceSearch" placeholder="Filter evidence…"></div>
      <div class="file-list" id="fileList"></div>
      <div class="selection-summary"><span id="selectionCount">Nothing selected</span></div>
      <div class="drawer-actions"><button class="ghost" id="backGroups">← TYPES</button><button class="primary no-margin" id="watsonBtn">INVESTIGATE WITH WATSON</button></div>
    </section>
    <footer class="evidence-footer hidden" id="evidenceFooter"><button id="openEvidence"><span class="folder">▱</span><b>EVIDENCE</b></button></footer>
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
  document.querySelector('#watsonBtn').onclick = () => {};
}

function landing() {
  main().innerHTML = `<section class="hero">
    <div class="eyebrow">EVIDENCE-FIRST RECONSTRUCTION</div>
    <h1>Find out what the record actually says.</h1>
    <p>Sherlock turns scattered exports, documents, conversations, media and archives into an evidence record you can investigate.</p>
    <div class="dropzone" id="drop">
      <div class="drop-icon">＋</div>
      <strong>Add evidence</strong>
      <span>Drop files, folders or exports here</span>
      <button class="primary" id="choose">CHOOSE EVIDENCE</button>
      <input id="files" class="hidden" type="file" multiple>
    </div>
    <div class="micro">The source you upload is a container. Every recoverable file and record inside it becomes evidence.</div>
  </section>`;
  const fileInput = document.querySelector('#files');
  const drop = document.querySelector('#drop');
  document.querySelector('#choose').onclick = () => fileInput.click();
  fileInput.onchange = () => authorize(fileInput.files);
  drop.ondragover = (e) => e.preventDefault();
  drop.ondrop = (e) => {
    e.preventDefault();
    authorize(e.dataTransfer.files);
  };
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
  const row = document.createElement('div');
  row.className = 'stage-row';
  row.innerHTML = `<span>${label}</span><div class="bar"><i></i></div><b>${result}</b>`;
  terminal.append(row);
  return row;
}

async function startCase() {
  caseName = (document.querySelector('#caseName').value || '').trim() || 'Untitled Case';
  document.querySelector('#caseLabel').textContent = caseName.toUpperCase();
  main().innerHTML = `<section class="investigation">
    <div class="eyebrow">${caseName} / INGESTION</div>
    <h2 id="phaseTitle">Creating case</h2>
    <div class="terminal" id="terminal"></div>
  </section>`;
  try {
    const created = await api('/api/cases', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: caseName }),
    });
    caseId = created.case_id;
    stage('CASE CREATED', caseId);
    stage('EVIDENCE RECEIVED', `${selectedFiles.length} file(s)`);

    const form = new FormData();
    selectedFiles.forEach((f) => form.append('files', f));
    const uploaded = await api(`/api/cases/${caseId}/evidence`, {
      method: 'POST',
      body: form,
    });
    uploaded.registered.forEach((r) =>
      stage('EVIDENCE REGISTERED', r.filename || r.canonical_id)
    );

    manifestCache = await api(`/api/cases/${caseId}/manifest`);
    stage('MANIFEST BUILT', `${manifestCache.evidence_count} item(s)`);

    document.querySelector('#caseLabel').textContent =
      `${caseName.toUpperCase()} · ${manifestCache.evidence_count} EVIDENCE`;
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
        ` · ${provenance.custody.nodes.length}n / ${provenance.custody.edges.length}e`;
      if (provenance.custody.missing_docket_ids.length) {
        custodyHint += ` · ${provenance.custody.missing_docket_ids.length} missing`;
      }
    }
    return `PROVENANCE <span class="prov-badge prov-ok" data-docket="${escapeHtml(docketId)}" title="${escapeHtml(docketId)}">docket:${escapeHtml(shortId)}</span><span class="prov-hint">${custodyHint}</span>`;
  }
  const reason = provenance.reason || 'unavailable';
  return `PROVENANCE <span class="prov-badge prov-unavailable">unavailable: ${escapeHtml(reason)}</span>`;
}

async function showDocketProvenance(caseId, docketId) {
  try {
    const res = await api(
      `/api/cases/${caseId}/dockets/${docketId}/provenance`
    );
    const prov = res.provenance;
    let detail = `Docket ${prov.docket_id}`;
    if (prov.custody) {
      detail += `\n\ncustody: ${prov.custody.nodes.length} nodes, ${prov.custody.edges.length} edges`;
      if (prov.custody.missing_docket_ids.length) {
        detail += `, ${prov.custody.missing_docket_ids.length} missing`;
        detail += `\nmissing: ${prov.custody.missing_docket_ids.join(', ')}`;
      }
    }
    // Reference-only summary: node/edge ref_ids, not content.
    if (prov.custody && prov.custody.nodes.length) {
      detail += '\n\nnodes:';
      prov.custody.nodes.forEach((n) => {
        detail += `\n  ${n.kind} <- ${n.ref_id}`;
      });
    }
    alert(detail);
  } catch (err) {
    alert(`Provenance error: ${err.message || err}`);
  }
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
        showDocketProvenance(caseId, res.provenance.docket_id)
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
