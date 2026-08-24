/* HACKASS centered single source — v1.0.0 @ e215855 — hardening retained: threshold 3 cooldown 30000 degradedEnvelope deadlineMs 10000 */
const API_BASE = '';
const escapeHtml = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// Hardening copy from src/app.js:28/42/56
const circuitBreaker = { failures: 0, trippedUntil: 0, threshold: 3, cooldownMs: 30000, trip() { this.failures = 0; this.trippedUntil = Date.now() + this.cooldownMs; }, isTripped() { return Date.now() < this.trippedUntil; } };
const degradedEnvelope = (statusText) => ({ service_status: 'degraded', question: '', status: 'NO_SUPPORT', answer: 'Service temporarily unavailable.', supporting_refs: [], claims: [], provenance: { available: false, reason: 'not_created' }, error: statusText });
const api = async (path, opts = {}) => {
  const deadlineMs = opts.timeoutMs !== undefined ? opts.timeoutMs : 10000;
  const isAsk = path.endsWith('/ask');
  if (isAsk && circuitBreaker.isTripped()) return degradedEnvelope('circuit breaker open');
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), deadlineMs);
  try {
    const res = await fetch(path, { ...opts, signal: controller.signal });
    if (!res.ok) {
      let message = res.statusText;
      try { const body = await res.json(); message = body.error || message; } catch (e) {}
      if (isAsk) { circuitBreaker.failures += 1; if (circuitBreaker.failures >= circuitBreaker.threshold) circuitBreaker.trip(); return degradedEnvelope(message); }
      throw new Error(message);
    }
    if (isAsk && circuitBreaker.failures > 0) circuitBreaker.failures = 0;
    return await res.json();
  } catch (e) {
    const aborted = e.name === 'AbortError';
    if (isAsk) { const detail = aborted ? 'request timed out' : (e.message || String(e)); circuitBreaker.failures += 1; if (circuitBreaker.failures >= circuitBreaker.threshold) circuitBreaker.trip(); return degradedEnvelope(detail); }
    throw e;
  } finally { clearTimeout(timer); }
};

let activeCaseId = localStorage.getItem('activeCaseId');
let caseName = 'event-2026-rc1';

async function authorizeIfNeeded() {
  if (activeCaseId) {
    try { await api(`/api/cases/${activeCaseId}`); return activeCaseId; } catch (e) { activeCaseId = null; localStorage.removeItem('activeCaseId'); }
  }
  const res = await api('/api/cases', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: caseName }) });
  const newId = res.case_id || res.id || res.caseId;
  if (!newId) throw new Error(`no case_id in ${JSON.stringify(res)}`);
  activeCaseId = newId;
  localStorage.setItem('activeCaseId', newId);
  const lbl = document.getElementById('caseLabel');
  if (lbl) { const short = newId.length > 16 ? `${newId.slice(0, 16)}...` : newId; lbl.textContent = `CASE: ${short}`; lbl.title = newId; }
  return newId;
}

function stage(label, result) {
  const tl = document.getElementById('timeline');
  if (!tl) return;
  const row = document.createElement('div');
  row.className = 'timeline-row fade-in';
  const esc = escapeHtml(result);
  const copy = (label === 'CASE CREATED') ? `<button class="copy-btn" title="Copy case_id" onclick="navigator.clipboard.writeText('${esc}')">⎘</button>` : '';
  row.innerHTML = `<span>${label}</span><span>${esc}</span>${copy}`;
  row.setAttribute('data-timeline', label);
  tl.appendChild(row);
  return row;
}
const stageSleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function handleFiles(files) {
  if (!files || !files.length) return;
  const id = await authorizeIfNeeded();
  const status = document.getElementById('status');
  if (status) status.textContent = `Uploading ${files.length} file(s)...`;
  const form = new FormData();
  Array.from(files).forEach((f) => form.append('files', f));
  const uploaded = await api(`/api/cases/${id}/evidence`, { method: 'POST', body: form });
  // Staged reveal 380ms per line, keep 3s
  const tl = document.getElementById('timeline');
  if (tl) tl.innerHTML = '';
  await new Promise(r => setTimeout(r, 380)); stage('CASE CREATED', id);
  await new Promise(r => setTimeout(r, 380)); stage('EVIDENCE RECEIVED', `${files.length} file(s)`);
  for (const r of uploaded.registered) { await new Promise(r2 => setTimeout(r2, 380)); stage('EVIDENCE REGISTERED', r.filename || r.canonical_id); }
  const manifest = await api(`/api/cases/${id}/manifest`);
  await new Promise(r => setTimeout(r, 380)); stage('MANIFEST BUILT', `${manifest.evidence_count} item(s)`);
  await stageSleep(3000);
  if (status) status.textContent = `Registered ${uploaded.registered.length} file(s) — case ${id.slice(0, 16)}...`;
}

function renderLanding() {
  return `
  <header class="topbar"><div class="brand">SHERLOCK Find Your Work</div><div class="actions"><button id="signInGoogleBtn" class="btn-dark">G Sign in with Google</button><button id="openWorkspaceBtn" class="btn-cyan">Open workspace →</button></div></header>
  <main class="page-center"><div class="hero-center"><span class="eyebrow">SHERLOCK</span><h1>Find Your Work</h1><p class="sub">Reconstruct years of work from documents, email, images, audio, and more.</p></div><div id="dropZone" class="drop-card"><div class="drop-inner"><strong>Drop your work here</strong><span>or choose files</span><div class="pills">DOCUMENTS · EMAIL · IMAGES · AUDIO · ARCHIVES</div></div><input id="fileInput" type="file" multiple hidden /></div><p class="hint"><strong>Upload your files.</strong> SHERLOCK reconstructs what happened.</p><div id="app"></div><div id="timeline" data-timeline class="timeline"></div></main>
  <footer class="foot"><span>SHERLOCK</span><span id="caseLabel">${activeCaseId ? `CASE: ${activeCaseId.slice(0, 16)}...` : 'CASE: NO ACTIVE CASE'}</span><button id="signInGoogleBtn2" class="btn-dark">G Sign in with Google</button><button id="signOutBtn" class="btn-dark">SIGN OUT</button><button id="openWorkspaceBtn2" class="btn-cyan">Open workspace →</button></footer>`;
}

function wire() {
  const root = document.getElementById('root');
  if (!root) return;
  root.innerHTML = renderLanding();
  const dz = document.getElementById('dropZone');
  const fi = document.getElementById('fileInput');
  const handle = async (files) => { await handleFiles(files); };
  if (dz && fi) {
    dz.addEventListener('click', () => fi.click());
    dz.addEventListener('dragover', (e) => { e.preventDefault(); dz.classList.add('dragover'); });
    dz.addEventListener('dragleave', () => dz.classList.remove('dragover'));
    dz.addEventListener('drop', async (e) => { e.preventDefault(); dz.classList.remove('dragover'); if (e.dataTransfer.files.length) await handle(e.dataTransfer.files); });
    fi.addEventListener('change', async () => { if (fi.files.length) await handle(fi.files); });
  }
  const signBtns = [document.getElementById('signInGoogleBtn'), document.getElementById('signInGoogleBtn2')];
  signBtns.forEach((b) => b && b.addEventListener('click', async () => { try { await authorizeIfNeeded(); const lbl = document.getElementById('caseLabel'); if (lbl && activeCaseId) { const short = activeCaseId.length > 16 ? `${activeCaseId.slice(0, 16)}...` : activeCaseId; lbl.textContent = `CASE: ${short}`; } } catch (e) { console.error(e); } }));
  const signOutBtn = document.getElementById('signOutBtn');
  if (signOutBtn) signOutBtn.addEventListener('click', () => { localStorage.removeItem('activeCaseId'); activeCaseId = null; const lbl = document.getElementById('caseLabel'); if (lbl) lbl.textContent = 'CASE: NO ACTIVE CASE'; });
  const openBtns = [document.getElementById('openWorkspaceBtn'), document.getElementById('openWorkspaceBtn2')];
  openBtns.forEach((b) => b && b.addEventListener('click', () => { if (!activeCaseId) { const lbl = document.getElementById('caseLabel'); if (lbl) lbl.textContent = 'NO ACTIVE CASE (sign in first)'; } else { location.hash = '#workspace=ingestion'; } }));
  // Restore case label
  const lbl = document.getElementById('caseLabel');
  if (lbl && activeCaseId) { const short = activeCaseId.length > 16 ? `${activeCaseId.slice(0, 16)}...` : activeCaseId; lbl.textContent = `CASE: ${short}`; lbl.title = activeCaseId; }
}

wire();
