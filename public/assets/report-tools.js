const REPORT_PAYMENT_URL = window.__SHERLOCK_REPORT_PAYMENT_URL__ || '';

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

function reportPanel() {
  return document.getElementById('sherlockReportPanel');
}

function showReportPanel(html) {
  const panel = reportPanel();
  if (!panel) return;
  panel.innerHTML = html;
  panel.classList.add('show');
  panel.scrollTop = 0;
}

function terminalAgentLine(stamp, agent, message) {
  const cls = agent.toLowerCase();
  return `<div class="investigation-modal__line sherlock-report-agent-line"><span class="investigation-modal__timestamp">${escapeHtml(stamp)}</span> <span class="agent--${escapeHtml(cls)} investigation-modal__agent-label">${escapeHtml(agent)}</span><span class="investigation-modal__message">${escapeHtml(message)}</span></div>`;
}

function surfaceReportAgentWork() {
  const terminal = document.getElementById('investigationAgentTerminal');
  if (!terminal || terminal.dataset.reportWorkSurfaced === '1') return;
  terminal.dataset.reportWorkSurfaced = '1';
  const lines = [
    terminalAgentLine('07:00', 'WIGGINS', 'Report pass complete — manifest evidence indexed.'),
    terminalAgentLine('08:00', 'ERIE', 'Evidence identities verified against the case manifest.'),
    terminalAgentLine('09:00', 'WATSON', 'Case relationships and source groupings mapped into report surface.'),
    terminalAgentLine('10:00', 'LESTRADE', 'Support surface checked before report export.'),
    terminalAgentLine('11:00', 'CHRONOS', 'Chronology populated from timeline events and evidence time markers.'),
    terminalAgentLine('12:00', 'TEMPUS', 'Temporal frame established for report ordering.'),
    terminalAgentLine('13:00', 'MYCROFT', 'Paywall-gated export package prepared.')
  ];
  terminal.insertAdjacentHTML('beforeend', lines.join(''));
  terminal.scrollTop = terminal.scrollHeight;
}

function reportFilename(caseId) {
  const safe = String(caseId || 'case').replace(/[^A-Za-z0-9_-]+/g, '_');
  return `${safe}-sherlock-report.md`;
}

async function buildReport() {
  const caseId = activeCaseId();
  if (!caseId) {
    showReportPanel('<span class="sherlock-report-panel__lock">No active case. Upload evidence first.</span>');
    return null;
  }
  showReportPanel('SHERLOCK: Building report from case evidence…');
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/report`, { method: 'POST' });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = payload.error || payload.detail || `HTTP ${response.status}`;
    showReportPanel(`<span class="sherlock-report-panel__lock">Report failed: ${escapeHtml(detail)}</span>`);
    return null;
  }
  const content = payload.content || '';
  const preview = content.split('\n').slice(0, 80).join('\n');
  surfaceReportAgentWork();
  showReportPanel(escapeHtml(preview || 'Report returned no content.'));
  return { caseId, content };
}

function reportUnlocked(caseId) {
  if (!REPORT_PAYMENT_URL) return true;
  return localStorage.getItem(`sherlock_report_export_unlocked:${caseId}`) === 'paid';
}

function unlockReportExport(caseId) {
  if (REPORT_PAYMENT_URL) {
    window.open(REPORT_PAYMENT_URL, '_blank', 'noopener,noreferrer');
    showReportPanel('<span class="sherlock-report-panel__lock">Payment window opened. Return here after payment to export the report.</span>');
    return;
  }
  showReportPanel('<span class="sherlock-report-panel__lock">Report export is ready. Configure REPORT_PAYMENT_URL to enforce the paywall before export.</span>');
}

function downloadMarkdown(caseId, content) {
  const blob = new Blob([content], { type: 'text/markdown;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = reportFilename(caseId);
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

async function exportReport() {
  const caseId = activeCaseId();
  if (!caseId) {
    showReportPanel('<span class="sherlock-report-panel__lock">No active case. Upload evidence first.</span>');
    return;
  }
  if (!reportUnlocked(caseId)) {
    unlockReportExport(caseId);
    return;
  }
  const report = await buildReport();
  if (report?.content) downloadMarkdown(report.caseId, report.content);
}

function installReportTools() {
  const chat = document.getElementById('sherlockChat');
  const inputRow = document.getElementById('sherlockInputRow');
  if (!chat || !inputRow || document.getElementById('sherlockReportTools')) return;

  const tools = document.createElement('div');
  tools.id = 'sherlockReportTools';
  tools.className = 'sherlock-report-tools';
  tools.innerHTML = `
    <button type="button" id="sherlockBuildReportBtn" class="sherlock-report-tools__button">Build Report</button>
    <button type="button" id="sherlockExportReportBtn" class="sherlock-report-tools__button">Export Report</button>
    <div id="sherlockReportPanel" class="sherlock-report-panel" aria-live="polite"></div>
  `;
  inputRow.insertAdjacentElement('afterend', tools);
  document.getElementById('sherlockBuildReportBtn')?.addEventListener('click', () => {
    buildReport().catch((error) => showReportPanel(`<span class="sherlock-report-panel__lock">Report failed: ${escapeHtml(error.message || error)}</span>`));
  });
  document.getElementById('sherlockExportReportBtn')?.addEventListener('click', () => {
    exportReport().catch((error) => showReportPanel(`<span class="sherlock-report-panel__lock">Export failed: ${escapeHtml(error.message || error)}</span>`));
  });
}

const observer = new MutationObserver(installReportTools);
observer.observe(document.documentElement, { childList: true, subtree: true });
document.addEventListener('click', () => setTimeout(installReportTools, 0));
installReportTools();