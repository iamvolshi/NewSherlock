/* Light UI for sherlock-xprize primary — Find Your Work — wired to v1.0.0 Cloud Run via Hosting rewrites /api/** */
let caseId = localStorage.getItem('activeCaseId') || null;

const escapeHtml = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// Hardening copy from src/app.js:28/42/56 — threshold 3, cooldown 30000, deadline 10000, degradedEnvelope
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

const statusEl = document.getElementById('status');
const signInBtn = document.getElementById('signInGoogleBtn');
const openBtn = document.getElementById('openWorkspaceBtn');
const dropZone = document.getElementById('dropZone');
const fileInput = document.getElementById('fileInput');

const setStatus = (msg) => { if (statusEl) statusEl.textContent = msg; };

const updateSignIn = () => {
  if (!signInBtn) return;
  if (caseId) {
    const short = caseId.length > 16 ? `${caseId.slice(0, 16)}...` : caseId;
    signInBtn.innerHTML = `<span class="g-icon">✓</span> CASE: ${escapeHtml(short)}`;
    signInBtn.title = caseId;
  } else {
    signInBtn.innerHTML = `<span class="g-icon">G</span> Sign in with Google`;
    signInBtn.title = '';
  }
};

async function createActiveCase() {
  const res = await api('/api/cases', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: 'event-2026-rc1' }) });
  const newId = res.case_id || res.id || res.caseId;
  if (!newId) throw new Error(`no case_id in ${JSON.stringify(res)}`);
  caseId = newId;
  localStorage.setItem('activeCaseId', newId);
  updateSignIn();
  setStatus(`Active case ${newId}`);
  console.log('active case', newId);
  return newId;
}

async function ensureCase() {
  if (caseId) {
    try { await api(`/api/cases/${caseId}`); return caseId; } catch (e) { caseId = null; localStorage.removeItem('activeCaseId'); }
  }
  return await createActiveCase();
}

if (signInBtn) {
  signInBtn.addEventListener('click', async () => {
    if (caseId) {
      // Sign out
      localStorage.removeItem('activeCaseId');
      caseId = null;
      updateSignIn();
      setStatus('Signed out — NO ACTIVE CASE');
      return;
    }
    try {
      signInBtn.disabled = true;
      signInBtn.textContent = 'CREATING...';
      await createActiveCase();
    } catch (e) {
      console.error(e);
      setStatus(`Sign-in failed: ${e.message}`);
      signInBtn.innerHTML = `<span class="g-icon">G</span> Sign in with Google`;
    } finally { signInBtn.disabled = false; }
  });
  updateSignIn();
}

if (openBtn) {
  openBtn.addEventListener('click', () => {
    if (!caseId) setStatus('Sign in first to open workspace');
    else setStatus(`Workspace ${caseId} ready — drop files above`);
  });
}

async function uploadFiles(files) {
  if (!files || !files.length) return;
  try {
    const id = await ensureCase();
    setStatus(`Uploading ${files.length} file(s) to ${id.slice(0, 16)}...`);
    const form = new FormData();
    Array.from(files).forEach((f) => form.append('files', f));
    const res = await api(`/api/cases/${id}/evidence`, { method: 'POST', body: form });
    const count = res.registered ? res.registered.length : files.length;
    setStatus(`Registered ${count} file(s) — case ${id.slice(0, 16)}...`);
  } catch (e) {
    setStatus(`Upload failed: ${e.message}`);
    console.error(e);
  }
}

if (dropZone && fileInput) {
  dropZone.addEventListener('click', () => fileInput.click());
  dropZone.addEventListener('dragover', (e) => e.preventDefault());
  dropZone.addEventListener('drop', (e) => { e.preventDefault(); uploadFiles(e.dataTransfer.files); });
  fileInput.addEventListener('change', () => uploadFiles(fileInput.files));
}

// Restore on load
if (caseId) setStatus(`Restored CASE: ${caseId.slice(0, 16)}...`);
