const REPORT_PAYMENT_URL = window.__SHERLOCK_REPORT_PAYMENT_URL__ || '';
let reportCache = { caseId: '', payload: null };
let manifestCache = { caseId: '', payload: null };

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;'
  }[c]));
}

function activeCaseId() {
  return localStorage.getItem('activeCaseId') || '';
}

function terminal() {
  return document.getElementById('investigationTerminal');
}

function agentPane() {
  return document.getElementById('investigationAgentTerminal');
}

function chatPane() {
  return document.getElementById('sherlockChat');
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
  const chat = chatPane();
  if (agent) agent.style.display = display;
  if (chat) chat.style.display = display;
}

function show(html) {
  const view = workspaceView();
  if (!view) return;
  view.innerHTML = html;
  view.hidden = false;
  view.scrollTop = 0;
}

function setWorkspaceMode(mode) {
  const view = workspaceView();
  if (mode === 'mission-control') {
    if (view) view.hidden = true;
    setNativeVisible(true);
    restoreOpenCaseView();
    return;
  }
  setNativeVisible(false);
  if (mode === 'pocket-watch') renderExplorer();
  if (mode === 'chambers') renderReports();
}

async function fetchJson(path, opts = {}) {
  const response = await fetch(path, opts);
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.error || payload.detail || `HTTP ${response.status}`);
  return payload;
}

async function fetchReport(force = false) {
  const caseId = activeCaseId();
  if (!caseId) throw new Error('No active case. Upload evidence first.');
  if (!force && reportCache.caseId === caseId && reportCache.payload) return reportCache.payload;
  const payload = await fetchJson(`/api/cases/${encodeURIComponent(caseId)}/report`, { method: 'POST' });
  reportCache = { caseId, payload };
  return payload;
}

async function fetchManifest(force = false) {
  const caseId = activeCaseId();
  if (!caseId) throw new Error('No active case. Upload evidence first.');
  if (!force && manifestCache.caseId === caseId && manifestCache.payload) return manifestCache.payload;
  const payload = await fetchJson(`/api/cases/${encodeURIComponent(caseId)}/manifest`);
  manifestCache = { caseId, payload };
  return payload;
}

function markdownSection(markdown, heading) {
  const lines = String(markdown || '').split('\n');
  const start = lines.findIndex((line) => line.trim() === `## ${heading}`);
  if (start < 0) return '';
  let end = lines.length;
  for (let i = start + 1; i < lines.length; i += 1) {
    if (/^##\s+/.test(lines[i])) { end = i; break; }
  }
  return lines.slice(start, end).join('\n').trim();
}

function reportFilename(caseId) {
  const safe = String(caseId || 'case').replace(/[^A-Za-z0-9_-]+/g, '_');
  return `${safe}-sherlock-report.md`;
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

function reportUnlocked(caseId) {
  if (!REPORT_PAYMENT_URL) return true;
  return localStorage.getItem(`sherlock_report_export_unlocked:${caseId}`) === 'paid';
}

function paywallMessage() {
  if (REPORT_PAYMENT_URL) {
    window.open(REPORT_PAYMENT_URL, '_blank', 'noopener,noreferrer');
    return 'Payment window opened. Return here after payment to export the report.';
  }
  return 'Export is demo-open. Configure REPORT_PAYMENT_URL to enforce the paywall before export.';
}

function terminalAgentLine(stamp, agent, message) {
  const cls = agent.toLowerCase();
  return `<div class="investigation-modal__line sherlock-report-agent-line"><span class="investigation-modal__timestamp">${escapeHtml(stamp)}</span> <span class="agent--${escapeHtml(cls)} investigation-modal__agent-label">${escapeHtml(agent)}</span><span class="investigation-modal__message">${escapeHtml(message)}</span></div>`;
}

function missionChatHTML() {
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

function appendSherlockMessage(html, className = 'sherlock-chat__msg') {
  const messages = document.getElementById('sherlockMessages');
  if (!messages) return null;
  const row = document.createElement('div');
  row.className = className;
  row.innerHTML = html;
  messages.appendChild(row);
  messages.scrollTop = messages.scrollHeight;
  return row;
}

async function sendMissionQuestion() {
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

  const loading = appendSherlockMessage('SHERLOCK: Checking the current case evidence…');
  if (!caseId) {
    if (loading) loading.textContent = 'SHERLOCK: Add evidence to this case first, then ask me what to reconstruct.';
    return;
  }

  try {
    const result = await fetchJson(`/api/cases/${encodeURIComponent(caseId)}/ask`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question })
    });
    if (loading?.parentNode) loading.parentNode.removeChild(loading);
    let answer = result?.answer ? `SHERLOCK: ${escapeHtml(result.answer)}` : 'SHERLOCK: I do not have enough evidence in this case to support an answer yet.';
    if (result?.status === 'NO_SUPPORT' && result?.answer) answer = `SHERLOCK: I do not have enough evidence in this case to support an answer yet. ${escapeHtml(result.answer)}`;
    const refs = Array.isArray(result?.supporting_refs) && result.supporting_refs.length
      ? `<div class="sherlock-chat__refs">Supporting evidence: ${result.supporting_refs.map(escapeHtml).join(', ')}</div>`
      : '<div class="sherlock-chat__refs">Evidence refs: none returned</div>';
    const prov = result?.provenance ? 'Provenance: available' : 'Provenance: not available';
    appendSherlockMessage(`${answer}${refs}<div class="sherlock-chat__refs">${prov}</div>`);
  } catch (error) {
    if (loading?.parentNode) loading.parentNode.removeChild(loading);
    appendSherlockMessage(`SHERLOCK: The evidence query service is temporarily unavailable. ${escapeHtml(error.message || error)}`);
  }
}

function ensureMissionChat() {
  const t = terminal();
  if (!t) return;
  let chat = chatPane();
  if (!chat) {
    t.insertAdjacentHTML('beforeend', missionChatHTML());
    chat = chatPane();
  }
  chat.style.display = '';
  const input = document.getElementById('sherlockInput');
  const send = document.getElementById('sherlockSendBtn');
  if (input && input.dataset.reportToolsBound !== '1') {
    input.dataset.reportToolsBound = '1';
    input.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') {
        event.preventDefault();
        sendMissionQuestion();
      }
    });
  }
  if (send && send.dataset.reportToolsBound !== '1') {
    send.dataset.reportToolsBound = '1';
    send.addEventListener('click', sendMissionQuestion);
  }
  input?.focus();
}

function restoreOpenCaseView() {
  const caseId = activeCaseId();
  const pane = document.getElementById('investigationAgentTerminal');
  if (!caseId || !pane) return;
  const text = pane.textContent || '';
  if (!/Add files first/i.test(text)) return;
  pane.innerHTML =
    terminalAgentLine('00:00', 'SYSTEM', `CASE: ${caseId}`) +
    terminalAgentLine('00:00', 'SYSTEM', 'EVIDENCE: registered case evidence available') +
    terminalAgentLine('00:00', 'SYSTEM', 'MANIFEST: case manifest available') +
    '<button id="startInvestigationFlowBtn" class="btn btn--primary" style="margin-top:12px">Start Investigation</button>';
}

function runMissionInvestigationFallback() {
  const pane = document.getElementById('investigationAgentTerminal');
  const t = terminal();
  if (!pane || !t) return;
  const view = workspaceView();
  if (view) view.hidden = true;
  setNativeVisible(true);
  const caseId = activeCaseId() || 'pending';
  pane.style.display = '';
  pane.innerHTML =
    terminalAgentLine('00:00', 'SYSTEM', `CASE: ${caseId}`) +
    terminalAgentLine('00:00', 'SYSTEM', 'EVIDENCE: registered case evidence available') +
    terminalAgentLine('00:00', 'SYSTEM', 'MANIFEST: case manifest available') +
    terminalAgentLine('01:00', 'WIGGINS', 'Indexed current case evidence') +
    terminalAgentLine('02:00', 'ERIE', 'Grounding claims to provided evidence') +
    terminalAgentLine('03:00', 'WATSON', 'Mapping relationships across the current case') +
    terminalAgentLine('04:00', 'LESTRADE', 'Checking support against available evidence') +
    terminalAgentLine('05:00', 'MYCROFT', 'Preparing case-bound reconstruction path') +
    terminalAgentLine('06:00', 'SHERLOCK', 'Investigation ready — ask what you want reconstructed');
  document.getElementById('sherlockChat')?.remove();
  ensureMissionChat();
}

function renderReports() {
  const caseId = activeCaseId();
  show(`
    <section class="sherlock-workspace-view__section sherlock-chambers">
      <div class="sherlock-workspace-view__eyebrow">REPORTS</div>
      <h2 class="sherlock-workspace-view__title">Reports</h2>
      <p class="sherlock-workspace-view__copy">Build the case report from the current evidence, agent work ledger, TEMPUS frame, and CHRONOS chronology.</p>
      <div class="sherlock-workspace-actions">
        <button type="button" id="sherlockBuildReportBtn" class="sherlock-report-tools__button">Build Report</button>
        <button type="button" id="sherlockExportReportBtn" class="sherlock-report-tools__button">Export Report</button>
      </div>
      <div id="sherlockReportPanel" class="sherlock-report-panel show" aria-live="polite">${caseId ? 'Report available for current case. Build Report to preview it.' : 'No active case. Upload evidence first.'}</div>
    </section>`);
  document.getElementById('sherlockBuildReportBtn')?.addEventListener('click', buildReportForReports);
  document.getElementById('sherlockExportReportBtn')?.addEventListener('click', exportReportFromReports);
}

async function buildReportForReports() {
  const panel = document.getElementById('sherlockReportPanel');
  if (panel) panel.textContent = 'SHERLOCK: Building report from case evidence…';
  try {
    const payload = await fetchReport(true);
    const content = payload.content || '';
    if (panel) panel.textContent = content.split('\n').slice(0, 120).join('\n') || 'Report returned no content.';
  } catch (error) {
    if (panel) panel.innerHTML = `<span class="sherlock-report-panel__lock">Report failed: ${escapeHtml(error.message || error)}</span>`;
  }
}

async function exportReportFromReports() {
  const caseId = activeCaseId();
  const panel = document.getElementById('sherlockReportPanel');
  if (!caseId) {
    if (panel) panel.innerHTML = '<span class="sherlock-report-panel__lock">No active case. Upload evidence first.</span>';
    return;
  }
  if (!reportUnlocked(caseId)) {
    if (panel) panel.innerHTML = `<span class="sherlock-report-panel__lock">${escapeHtml(paywallMessage())}</span>`;
    return;
  }
  try {
    const payload = await fetchReport();
    downloadText(reportFilename(caseId), payload.content || '', 'text/markdown;charset=utf-8');
  } catch (error) {
    if (panel) panel.innerHTML = `<span class="sherlock-report-panel__lock">Export failed: ${escapeHtml(error.message || error)}</span>`;
  }
}

function renderExplorer() {
  const caseId = activeCaseId();
  show(`
    <section class="sherlock-workspace-view__section sherlock-pocket-watch">
      <div class="sherlock-workspace-view__eyebrow">EXPLORER</div>
      <h2 class="sherlock-workspace-view__title">CHRONOS / TEMPUS</h2>
      <p class="sherlock-workspace-view__copy">Chronology, temporal frame, evidence manifest, and file-selection export live here.</p>
      <div class="sherlock-workspace-actions">
        <button type="button" id="sherlockBuildChronosBtn" class="sherlock-report-tools__button">Build Chronos</button>
        <button type="button" id="sherlockExportSelectedBtn" class="sherlock-report-tools__button">Export Selected Files</button>
      </div>
      <div id="sherlockChronosPanel" class="sherlock-report-panel show" aria-live="polite">${caseId ? 'Build CHRONOS to load chronology and file export options.' : 'No active case. Upload evidence first.'}</div>
      <div id="sherlockFileSelectionPanel" class="sherlock-file-selection"></div>
    </section>`);
  document.getElementById('sherlockBuildChronosBtn')?.addEventListener('click', buildExplorer);
  document.getElementById('sherlockExportSelectedBtn')?.addEventListener('click', exportSelectedFiles);
}

async function buildExplorer() {
  const chronosPanel = document.getElementById('sherlockChronosPanel');
  const filesPanel = document.getElementById('sherlockFileSelectionPanel');
  if (chronosPanel) chronosPanel.textContent = 'CHRONOS: Building chronology from case evidence…';
  try {
    const [report, manifest] = await Promise.all([fetchReport(true), fetchManifest(true)]);
    const content = report.content || '';
    const tempus = markdownSection(content, 'TEMPUS');
    const chronos = markdownSection(content, 'CHRONOS');
    if (chronosPanel) chronosPanel.textContent = [tempus, chronos].filter(Boolean).join('\n\n') || 'No CHRONOS/TEMPUS section returned.';
    if (filesPanel) {
      const entries = Array.isArray(manifest.entries) ? manifest.entries : [];
      filesPanel.innerHTML = `
        <div class="sherlock-file-selection__title">File Selection Export</div>
        ${entries.map((entry, index) => `
          <label class="sherlock-file-option">
            <input type="checkbox" class="sherlock-file-option__check" data-evidence-id="${escapeHtml(entry.evidence_id)}" checked />
            <span>${String(index + 1).padStart(2, '0')} · ${escapeHtml(entry.evidence_id)}</span>
            <em>${entry.available ? 'available' : 'missing'} / ${entry.registered ? 'registered' : 'unregistered'}</em>
          </label>
        `).join('') || '<div class="sherlock-file-option">No manifest entries returned.</div>'}
      `;
    }
  } catch (error) {
    if (chronosPanel) chronosPanel.innerHTML = `<span class="sherlock-report-panel__lock">CHRONOS failed: ${escapeHtml(error.message || error)}</span>`;
  }
}

function exportSelectedFiles() {
  const caseId = activeCaseId();
  const checks = Array.from(document.querySelectorAll('.sherlock-file-option__check'));
  const selected = checks.filter((check) => check.checked).map((check) => check.dataset.evidenceId).filter(Boolean);
  if (!caseId || !selected.length) return;
  const content = {
    case_id: caseId,
    exported_at: new Date().toISOString(),
    selected_evidence_ids: selected
  };
  downloadText(`${caseId}-selected-evidence.json`, JSON.stringify(content, null, 2), 'application/json;charset=utf-8');
}

function normalizeNavLabels() {
  document.querySelectorAll('.investigation-nav__item[data-nav="pocket-watch"]').forEach((item) => { item.textContent = 'EXPLORER'; });
  document.querySelectorAll('.investigation-nav__item[data-nav="chambers"]').forEach((item) => { item.textContent = 'REPORTS'; });
}

function installNavRouting() {
  normalizeNavLabels();
  restoreOpenCaseView();
  document.querySelectorAll('.investigation-nav__item[data-nav]').forEach((item) => {
    if (item.dataset.reportToolsBound === '1') return;
    item.dataset.reportToolsBound = '1';
    item.addEventListener('click', () => {
      const mode = item.getAttribute('data-nav') || 'mission-control';
      setTimeout(() => setWorkspaceMode(mode), 0);
    });
  });
}

document.addEventListener('click', (event) => {
  const target = event.target instanceof Element ? event.target.closest('#startInvestigationFlowBtn') : null;
  if (!target) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  runMissionInvestigationFallback();
}, true);

const observer = new MutationObserver(installNavRouting);
observer.observe(document.documentElement, { childList: true, subtree: true });
document.addEventListener('click', () => setTimeout(installNavRouting, 0));
installNavRouting();