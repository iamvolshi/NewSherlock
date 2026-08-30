import { auth, googleProvider } from "./firebase.js";
import { signInWithPopup } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-auth.js";

const API = '';
const REPORT_PAYMENT_URL = window.__SHERLOCK_REPORT_PAYMENT_URL__ || '';
let reportCache = { caseId: '', payload: null };
let manifestCache = { caseId: '', payload: null };
let fileUploadBusy = false;

const escapeHtml = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ({
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;'
}[c]));

function activeCaseId() {
  return localStorage.getItem('activeCaseId') || '';
}

function setActiveCaseId(caseId) {
  if (!caseId) return;
  localStorage.setItem('activeCaseId', caseId);
  const label = document.getElementById('caseLabel');
  if (label) label.textContent = `CASE: ${caseId}`;
}

function makeCaseName() {
  const stamp = new Date().toISOString().replace(/[-:.TZ]/g, '').slice(0, 14);
  const rand = Math.random().toString(36).slice(2, 8);
  return `sherlock-demo-${stamp}-${rand}`;
}

async function json(path, opts = {}) {
  const response = await fetch(`${API}${path}`, {
    ...opts,
    headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) }
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.error || payload.detail || `HTTP ${response.status}`);
  return payload;
}

async function ensureCase() {
  const existing = activeCaseId();
  if (existing) {
    try {
      await json(`/api/cases/${encodeURIComponent(existing)}`);
      return existing;
    } catch (_) {
      localStorage.removeItem('activeCaseId');
    }
  }
  const created = await json('/api/cases', { method: 'POST', body: JSON.stringify({ name: makeCaseName() }) });
  const caseId = created.case_id || created.id;
  setActiveCaseId(caseId);
  return caseId;
}

function line(stamp, agent, message) {
  const cls = String(agent || 'system').toLowerCase();
  return `<div class="investigation-modal__line"><span class="investigation-modal__timestamp">${escapeHtml(stamp)}</span> <span class="agent--${escapeHtml(cls)} investigation-modal__agent-label">${escapeHtml(agent)}</span><span class="investigation-modal__message">${escapeHtml(message)}</span></div>`;
}

function modalHTML() {
  return `
<div class="investigation-modal" id="investigationModal">
  <button id="closeInvestigationModal" class="investigation-modal__close" aria-label="Close">✕</button>
  <div class="investigation-modal__ambient"></div>
  <div class="investigation-modal__content">
    <div class="investigation-nav">
      <div class="investigation-nav__item active" data-nav="mission-control">MISSION CONTROL</div>
      <div class="investigation-nav__item" data-nav="pocket-watch">EXPLORER</div>
      <div class="investigation-nav__item" data-nav="chambers">REPORTS</div>
    </div>
    <div class="investigation-terminal" id="investigationTerminal" style="overflow:hidden;display:flex;flex-direction:column;gap:14px;">
      <div class="investigation-agent-terminal" id="investigationAgentTerminal" style="flex:1 1 auto;min-height:0;overflow-y:auto;padding-right:8px;"></div>
    </div>
  </div>
</div>`;
}

function normalizeNavLabels() {
  document.querySelectorAll('.investigation-nav__item[data-nav="pocket-watch"]').forEach((item) => {
    if (item.textContent !== 'EXPLORER') item.textContent = 'EXPLORER';
  });
  document.querySelectorAll('.investigation-nav__item[data-nav="chambers"]').forEach((item) => {
    if (item.textContent !== 'REPORTS') item.textContent = 'REPORTS';
  });
}

function ensureModal() {
  let modal = document.getElementById('investigationModal');
  if (!modal) {
    document.body.insertAdjacentHTML('beforeend', modalHTML());
    modal = document.getElementById('investigationModal');
  }
  modal.style.display = 'flex';
  document.body.style.overflow = 'hidden';
  normalizeNavLabels();
  bindClose();
  return modal;
}

function closeModal() {
  const modal = document.getElementById('investigationModal');
  if (modal) modal.style.display = 'none';
  document.body.style.overflow = '';
}

function bindClose() {
  const close = document.getElementById('closeInvestigationModal');
  if (close && close.dataset.ctaRescueBound !== '1') {
    close.dataset.ctaRescueBound = '1';
    close.addEventListener('click', closeModal);
  }
}

function terminal() {
  return document.getElementById('investigationTerminal');
}

function agentPane() {
  return document.getElementById('investigationAgentTerminal');
}

function workspaceView() {
  const t = terminal();
  if (!t) return null;
  let view = document.getElementById('sherlockWorkspaceView');
  if (!view) {
    view = document.createElement('div');
    view.id = 'sherlockWorkspaceView';
    view.className = 'sherlock-workspace-view';
    view.hidden = true;
    t.appendChild(view);
  }
  return view;
}

function setNativeVisible(visible) {
  const display = visible ? '' : 'none';
  const agent = agentPane();
  const chat = document.getElementById('sherlockChat');
  if (agent) agent.style.display = display;
  if (chat) chat.style.display = display;
}

function showWorkspaceView(html) {
  const view = workspaceView();
  if (!view) return;
  view.innerHTML = html;
  view.hidden = false;
  view.scrollTop = 0;
}

function setActiveNav(mode) {
  document.querySelectorAll('.investigation-nav__item[data-nav]').forEach((item) => {
    item.classList.toggle('active', (item.getAttribute('data-nav') || 'mission-control') === mode);
  });
}

function chatHTML() {
  return `
<div class="sherlock-chat show" id="sherlockChat" style="flex:1 1 42%;min-height:220px;overflow:hidden;display:flex;flex-direction:column;margin-top:0;">
  <div class="sherlock-chat__messages" id="sherlockMessages" style="flex:1 1 auto;min-height:0;overflow-y:auto;padding-right:8px;">
    <div class="sherlock-chat__message">SHERLOCK: Investigation ready. Ask what you want reconstructed from this case.</div>
  </div>
  <div class="sherlock-input-row" id="sherlockInputRow" style="flex:0 0 auto;">
    <input id="sherlockInput" class="sherlock-input" placeholder="Ask SHERLOCK anything... (Enter to send)" autocomplete="off" />
    <button id="sherlockSendBtn" class="btn btn--primary" style="padding:8px 14px">Send</button>
  </div>
</div>`;
}

function ensureChat() {
  const t = terminal();
  if (!t) return;
  let chat = document.getElementById('sherlockChat');
  if (!chat) {
    t.insertAdjacentHTML('beforeend', chatHTML());
    chat = document.getElementById('sherlockChat');
  }
  chat.style.display = '';
  const input = document.getElementById('sherlockInput');
  const send = document.getElementById('sherlockSendBtn');
  if (input && input.dataset.ctaRescueBound !== '1') {
    input.dataset.ctaRescueBound = '1';
    input.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') {
        event.preventDefault();
        sendQuestion();
      }
    });
  }
  if (send && send.dataset.ctaRescueBound !== '1') {
    send.dataset.ctaRescueBound = '1';
    send.addEventListener('click', sendQuestion);
  }
  input?.focus();
}

function appendMessage(html, className = 'sherlock-chat__msg') {
  const messages = document.getElementById('sherlockMessages');
  if (!messages) return null;
  const row = document.createElement('div');
  row.className = className;
  row.innerHTML = html;
  messages.appendChild(row);
  messages.scrollTop = messages.scrollHeight;
  return row;
}

async function sendQuestion() {
  const input = document.getElementById('sherlockInput');
  const messages = document.getElementById('sherlockMessages');
  const caseId = activeCaseId();
  if (!input || !messages) return;
  const question = input.value.trim();
  if (!question) return;

  const user = document.createElement('div');
  user.className = 'sherlock-chat__user';
  user.innerHTML = `<span>${escapeHtml(question)}</span>`;
  messages.appendChild(user);
  input.value = '';

  const loading = appendMessage('SHERLOCK: Checking the current case evidence…');
  if (!caseId) {
    if (loading) loading.textContent = 'SHERLOCK: Add evidence to this case first, then ask me what to reconstruct.';
    return;
  }

  try {
    const result = await json(`/api/cases/${encodeURIComponent(caseId)}/ask`, {
      method: 'POST',
      body: JSON.stringify({ question })
    });
    loading?.remove();
    const answer = result?.answer ? `SHERLOCK: ${escapeHtml(result.answer)}` : 'SHERLOCK: I do not have enough evidence in this case to support an answer yet.';
    const refs = Array.isArray(result?.supporting_refs) && result.supporting_refs.length
      ? `<div class="sherlock-chat__refs">Supporting evidence: ${result.supporting_refs.map(escapeHtml).join(', ')}</div>`
      : '<div class="sherlock-chat__refs">Evidence refs: none returned</div>';
    appendMessage(`${answer}${refs}<div class="sherlock-chat__refs">${result?.provenance ? 'Provenance: available' : 'Provenance: not available'}</div>`);
  } catch (error) {
    loading?.remove();
    appendMessage(`SHERLOCK: The evidence query service is temporarily unavailable. ${escapeHtml(error.message || error)}`);
  }
}

function renderAddFiles() {
  ensureModal();
  const view = workspaceView();
  if (view) view.hidden = true;
  setNativeVisible(true);
  const pane = agentPane();
  if (!pane) return;
  pane.innerHTML = line('00:00', 'SYSTEM', 'Add files first to begin reconstruction.') +
    '<div class="investigation-modal__hint">Use the drop area on the start page, then return to Workspace.</div>' +
    '<button id="addFilesBtn" class="btn btn--primary" style="margin-top:12px">Add files</button>';
}

function renderMissionReady(run = false) {
  ensureModal();
  setActiveNav('mission-control');
  const view = workspaceView();
  if (view) view.hidden = true;
  setNativeVisible(true);
  const pane = agentPane();
  if (!pane) return;
  const caseId = activeCaseId();
  if (!caseId) {
    renderAddFiles();
    return;
  }
  pane.innerHTML =
    line('00:00', 'SYSTEM', `CASE: ${caseId}`) +
    line('00:00', 'SYSTEM', 'EVIDENCE: registered case evidence available') +
    line('00:00', 'SYSTEM', 'MANIFEST: case manifest available');
  if (!run) {
    pane.innerHTML += '<button id="startInvestigationFlowBtn" class="btn btn--primary" style="margin-top:12px">Start Investigation</button>';
    return;
  }
  pane.innerHTML +=
    line('01:00', 'WIGGINS', 'Indexed current case evidence') +
    line('02:00', 'ERIE', 'Grounding claims to provided evidence') +
    line('03:00', 'WATSON', 'Mapping relationships across the current case') +
    line('04:00', 'LESTRADE', 'Checking support against available evidence') +
    line('05:00', 'MYCROFT', 'Preparing case-bound reconstruction path') +
    line('06:00', 'SHERLOCK', 'Investigation ready — ask what you want reconstructed');
  document.getElementById('sherlockChat')?.remove();
  ensureChat();
}

async function handleFiles(files) {
  if (fileUploadBusy) return;
  const incoming = Array.from(files || []);
  if (!incoming.length) return;
  fileUploadBusy = true;
  try {
    const caseId = await ensureCase();
    const fd = new FormData();
    incoming.forEach((file) => fd.append('files', file));
    const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/evidence`, { method: 'POST', body: fd });
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      throw new Error(payload.error || payload.detail || `HTTP ${response.status}`);
    }
    setActiveCaseId(caseId);
    renderMissionReady(false);
    const timeline = document.getElementById('timeline');
    if (timeline) {
      timeline.classList.add('show');
      timeline.innerHTML = [
        ['CASE CREATED', caseId],
        ['EVIDENCE RECEIVED', `${incoming.length} file(s)`],
        ['EVIDENCE REGISTERED', incoming[0]?.name || 'file'],
        ['MANIFEST BUILT', 'case manifest available']
      ].map(([label, value]) => `<div class="timeline-row"><span>${escapeHtml(label)}</span><span>${escapeHtml(value)}</span></div>`).join('');
    }
  } finally {
    fileUploadBusy = false;
  }
}

function renderReports() {
  const caseId = activeCaseId();
  ensureModal();
  setActiveNav('chambers');
  setNativeVisible(false);
  showWorkspaceView(`
    <section class="sherlock-workspace-view__section">
      <div class="sherlock-workspace-view__eyebrow">REPORTS</div>
      <h2 class="sherlock-workspace-view__title">Reports</h2>
      <p class="sherlock-workspace-view__copy">Build and export the case report from the current evidence, agent work ledger, TEMPUS frame, and CHRONOS chronology.</p>
      <div class="sherlock-workspace-actions">
        <button type="button" id="sherlockBuildReportBtn" class="sherlock-report-tools__button">Build Report</button>
        <button type="button" id="sherlockExportReportBtn" class="sherlock-report-tools__button">Export Report</button>
      </div>
      <div id="sherlockReportPanel" class="sherlock-report-panel show">${caseId ? 'Report available for current case. Build Report to preview it.' : 'No active case. Upload evidence first.'}</div>
    </section>`);
}

function renderExplorer() {
  const caseId = activeCaseId();
  ensureModal();
  setActiveNav('pocket-watch');
  setNativeVisible(false);
  showWorkspaceView(`
    <section class="sherlock-workspace-view__section">
      <div class="sherlock-workspace-view__eyebrow">EXPLORER</div>
      <h2 class="sherlock-workspace-view__title">CHRONOS / TEMPUS</h2>
      <p class="sherlock-workspace-view__copy">Chronology, temporal frame, evidence manifest, and file-selection export.</p>
      <div class="sherlock-workspace-actions">
        <button type="button" id="sherlockBuildChronosBtn" class="sherlock-report-tools__button">Build Chronos</button>
        <button type="button" id="sherlockExportSelectedBtn" class="sherlock-report-tools__button">Export Selected Files</button>
      </div>
      <div id="sherlockChronosPanel" class="sherlock-report-panel show">${caseId ? 'Build CHRONOS to load chronology and file export options.' : 'No active case. Upload evidence first.'}</div>
      <div id="sherlockFileSelectionPanel" class="sherlock-file-selection"></div>
    </section>`);
}

function section(markdown, heading) {
  const lines = String(markdown || '').split('\n');
  const start = lines.findIndex((row) => row.trim() === `## ${heading}`);
  if (start < 0) return '';
  let end = lines.length;
  for (let i = start + 1; i < lines.length; i += 1) {
    if (/^##\s+/.test(lines[i])) { end = i; break; }
  }
  return lines.slice(start, end).join('\n').trim();
}

async function buildReport() {
  const caseId = activeCaseId();
  const panel = document.getElementById('sherlockReportPanel');
  if (!caseId) { if (panel) panel.textContent = 'No active case. Upload evidence first.'; return null; }
  if (panel) panel.textContent = 'SHERLOCK: Building report from case evidence…';
  const payload = await json(`/api/cases/${encodeURIComponent(caseId)}/report`, { method: 'POST' });
  reportCache = { caseId, payload };
  if (panel) panel.textContent = (payload.content || '').split('\n').slice(0, 120).join('\n') || 'Report returned no content.';
  return payload;
}

async function exportReport() {
  const caseId = activeCaseId();
  const panel = document.getElementById('sherlockReportPanel');
  if (!caseId) { if (panel) panel.textContent = 'No active case. Upload evidence first.'; return; }
  if (REPORT_PAYMENT_URL && localStorage.getItem(`sherlock_report_export_unlocked:${caseId}`) !== 'paid') {
    window.open(REPORT_PAYMENT_URL, '_blank', 'noopener,noreferrer');
    if (panel) panel.textContent = 'Payment window opened. Return here after payment to export the report.';
    return;
  }
  const payload = reportCache.caseId === caseId && reportCache.payload ? reportCache.payload : await buildReport();
  if (!payload?.content) return;
  downloadText(`${caseId}-sherlock-report.md`, payload.content, 'text/markdown;charset=utf-8');
}

async function buildChronos() {
  const caseId = activeCaseId();
  const chronosPanel = document.getElementById('sherlockChronosPanel');
  const filePanel = document.getElementById('sherlockFileSelectionPanel');
  if (!caseId) { if (chronosPanel) chronosPanel.textContent = 'No active case. Upload evidence first.'; return; }
  if (chronosPanel) chronosPanel.textContent = 'CHRONOS: Building chronology from case evidence…';
  const [report, manifest] = await Promise.all([
    json(`/api/cases/${encodeURIComponent(caseId)}/report`, { method: 'POST' }),
    json(`/api/cases/${encodeURIComponent(caseId)}/manifest`)
  ]);
  reportCache = { caseId, payload: report };
  manifestCache = { caseId, payload: manifest };
  if (chronosPanel) chronosPanel.textContent = [section(report.content, 'TEMPUS'), section(report.content, 'CHRONOS')].filter(Boolean).join('\n\n') || 'No CHRONOS/TEMPUS section returned.';
  if (filePanel) {
    const entries = Array.isArray(manifest.entries) ? manifest.entries : [];
    filePanel.innerHTML = `<div class="sherlock-file-selection__title">File Selection Export</div>${entries.map((entry, i) => `<label class="sherlock-file-option"><input type="checkbox" class="sherlock-file-option__check" data-evidence-id="${escapeHtml(entry.evidence_id)}" checked /><span>${String(i + 1).padStart(2, '0')} · ${escapeHtml(entry.evidence_id)}</span><em>${entry.available ? 'available' : 'missing'} / ${entry.registered ? 'registered' : 'unregistered'}</em></label>`).join('') || '<div class="sherlock-file-option">No manifest entries returned.</div>'}`;
  }
}

function exportSelected() {
  const caseId = activeCaseId();
  const selected = Array.from(document.querySelectorAll('.sherlock-file-option__check'))
    .filter((box) => box.checked)
    .map((box) => box.dataset.evidenceId)
    .filter(Boolean);
  if (!caseId || !selected.length) return;
  downloadText(`${caseId}-selected-evidence.json`, JSON.stringify({ case_id: caseId, exported_at: new Date().toISOString(), selected_evidence_ids: selected }, null, 2), 'application/json;charset=utf-8');
}

function downloadText(filename, content, type = 'text/plain;charset=utf-8') {
  const blob = new Blob([content], { type });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

async function signIn() {
  const cred = await signInWithPopup(auth, googleProvider);
  const idToken = await cred.user.getIdToken();
  try {
    await fetch('/api/auth/google', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ idToken }) });
  } catch (_) {}
  await ensureCase();
}

function scrollToId(id) {
  const target = document.getElementById(id);
  if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function routeClick(event) {
  const el = event.target instanceof Element ? event.target : null;
  if (!el) return;

  const start = el.closest('#startInvestigationBtn, #startInvestigationFlowBtn');
  const workspace = el.closest('#openWorkspaceBtn');
  const nav = el.closest('.investigation-nav__item[data-nav]');
  const drop = el.closest('#dropZone');
  const addFiles = el.closest('#addFilesBtn');
  const signInButton = el.closest('#signInGoogleBtn');
  const buildReportButton = el.closest('#sherlockBuildReportBtn');
  const exportReportButton = el.closest('#sherlockExportReportBtn');
  const buildChronosButton = el.closest('#sherlockBuildChronosBtn');
  const exportSelectedButton = el.closest('#sherlockExportSelectedBtn');
  const anchor = el.closest('a[href^="#"]');

  if (start) {
    event.preventDefault();
    event.stopImmediatePropagation();
    renderMissionReady(true);
    return;
  }
  if (workspace) {
    event.preventDefault();
    event.stopImmediatePropagation();
    renderMissionReady(false);
    return;
  }
  if (nav) {
    event.preventDefault();
    event.stopImmediatePropagation();
    const mode = nav.getAttribute('data-nav') || 'mission-control';
    if (mode === 'mission-control') renderMissionReady(false);
    if (mode === 'pocket-watch') renderExplorer();
    if (mode === 'chambers') renderReports();
    return;
  }
  if (drop && el.tagName !== 'INPUT') {
    event.preventDefault();
    event.stopImmediatePropagation();
    document.getElementById('fileInput')?.click();
    return;
  }
  if (addFiles) {
    event.preventDefault();
    event.stopImmediatePropagation();
    closeModal();
    scrollToId('file-intake');
    return;
  }
  if (signInButton) {
    event.preventDefault();
    event.stopImmediatePropagation();
    signIn().catch((error) => alert(error.message || String(error)));
    return;
  }
  if (buildReportButton) {
    event.preventDefault();
    event.stopImmediatePropagation();
    buildReport().catch((error) => { const panel = document.getElementById('sherlockReportPanel'); if (panel) panel.textContent = `Report failed: ${error.message || error}`; });
    return;
  }
  if (exportReportButton) {
    event.preventDefault();
    event.stopImmediatePropagation();
    exportReport().catch((error) => { const panel = document.getElementById('sherlockReportPanel'); if (panel) panel.textContent = `Export failed: ${error.message || error}`; });
    return;
  }
  if (buildChronosButton) {
    event.preventDefault();
    event.stopImmediatePropagation();
    buildChronos().catch((error) => { const panel = document.getElementById('sherlockChronosPanel'); if (panel) panel.textContent = `CHRONOS failed: ${error.message || error}`; });
    return;
  }
  if (exportSelectedButton) {
    event.preventDefault();
    event.stopImmediatePropagation();
    exportSelected();
    return;
  }
  if (anchor) {
    const href = anchor.getAttribute('href') || '';
    if (href === '#workspace=ingestion') {
      event.preventDefault();
      event.stopImmediatePropagation();
      renderMissionReady(false);
      return;
    }
    const id = href.slice(1);
    if (id) {
      event.preventDefault();
      event.stopImmediatePropagation();
      scrollToId(id);
    }
  }
}

function routeChange(event) {
  const input = event.target instanceof HTMLInputElement ? event.target : null;
  if (!input || input.id !== 'fileInput') return;
  if (!input.files?.length) return;
  event.stopImmediatePropagation();
  handleFiles(input.files).catch((error) => alert(error.message || String(error)));
}

function routeHash() {
  if (window.location.hash === '#workspace=ingestion') renderMissionReady(false);
}

function install() {
  normalizeNavLabels();
  bindClose();
}

document.addEventListener('click', routeClick, true);
document.addEventListener('change', routeChange, true);
document.addEventListener('DOMContentLoaded', () => {
  install();
  routeHash();
});
window.addEventListener('hashchange', routeHash);
install();
setTimeout(routeHash, 0);
