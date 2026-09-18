// Explorer: file explorer, report building, and file/report export.
//
// The explorer tab lets users browse case files, select evidence for export,
// and commit selections to the exports tab.  Report building and export
// download live here too.

import { state } from './state.js';
import { api, authHeaders } from './session.js';
import { escapeHtml, formatBytes } from './utils.js';

const REPORT_PAYMENT_URL = window.__SHERLOCK_REPORT_PAYMENT_URL__ || '';

// ---- Fetch helpers with per-case caching ----

export async function fetchReport(force = false) {
  const caseId = state.activeCaseId;
  if (!caseId) throw new Error('No active case. Upload evidence first.');
  if (!force && state.reportCache.caseId === caseId && state.reportCache.payload) return state.reportCache.payload;
  const payload = await api(`/api/cases/${encodeURIComponent(caseId)}/report`, { method: 'POST', timeoutMs: 20000 });
  state.reportCache = { caseId, payload };
  return payload;
}

export async function fetchManifest(force = false) {
  if (!state.activeCaseId) throw new Error('No active case. Upload evidence first.');
  if (!force && state.manifestCache.caseId === state.activeCaseId && state.manifestCache.payload) return state.manifestCache.payload;
  const payload = await api(`/api/cases/${encodeURIComponent(state.activeCaseId)}/manifest`, { method: 'GET', timeoutMs: 20000 });
  state.manifestCache = { caseId: state.activeCaseId, payload };
  return payload;
}

export async function fetchCaseFiles(force = false) {
  if (!state.activeCaseId) throw new Error('No active case. Upload evidence first.');
  if (!force && state.fileCache.caseId === state.activeCaseId && state.fileCache.payload) return state.fileCache.payload;
  const payload = await api(`/api/cases/${encodeURIComponent(state.activeCaseId)}/files`, { method: 'GET', timeoutMs: 20000 });
  state.fileCache = { caseId: state.activeCaseId, payload };
  return payload;
}

// ---- Export configuration (judging/demo free export vs payment gate) ----

export async function exportConfig() {
  try {
    const response = await fetch('/api/config', { cache: 'no-store' });
    if (!response.ok) return { export_payment_required: false };
    return await response.json();
  } catch (error) {
    return { export_payment_required: false };
  }
}

// ---- Markdown utilities ----

export function markdownSection(markdown, heading) {
  const lines = String(markdown || '').split('\n');
  const start = lines.findIndex((line) => line.trim() === `## ${heading}`);
  if (start < 0) return '';
  let end = lines.length;
  for (let i = start + 1; i < lines.length; i += 1) {
    if (/^##\s+/.test(lines[i])) { end = i; break; }
  }
  return lines.slice(start, end).join('\n').trim();
}

// ---- Download helpers ----

export function downloadText(filename, content, type = 'text/plain;charset=utf-8') {
  const blob = new Blob([content], { type });
  downloadBlob(filename, blob);
}

export function downloadBlob(filename, blob) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

// ---- Export selection persistence ----

export function reportFilename(caseId) {
  const safe = String(caseId || 'case').replace(/[^A-Za-z0-9_-]+/g, '_');
  return `${safe}-sherlock-report.md`;
}

export function exportSelectionKey(caseId = state.activeCaseId) {
  return `sherlock_file_export_selection:${caseId || 'none'}`;
}

export function getCommittedExportSelection(caseId = state.activeCaseId) {
  try {
    const parsed = JSON.parse(localStorage.getItem(exportSelectionKey(caseId)) || '[]');
    return Array.isArray(parsed) ? parsed.filter(Boolean) : [];
  } catch (e) {
    return [];
  }
}

export function setCommittedExportSelection(ids, caseId = state.activeCaseId) {
  localStorage.setItem(exportSelectionKey(caseId), JSON.stringify(Array.from(new Set(ids || []))));
}

export function clearCommittedExportSelection(caseId = state.activeCaseId) {
  if (caseId) localStorage.removeItem(exportSelectionKey(caseId));
}

function fileExportUnlocked(caseId) {
  if (!REPORT_PAYMENT_URL) return true;
  return localStorage.getItem(`sherlock_report_export_unlocked:${caseId}`) === 'paid';
}

function reportUnlocked(caseId) {
  if (!REPORT_PAYMENT_URL) return true;
  return localStorage.getItem(`sherlock_report_export_unlocked:${caseId}`) === 'paid';
}

function paywallMessage() {
  if (REPORT_PAYMENT_URL) {
    window.open(REPORT_PAYMENT_URL, '_blank', 'noopener,noreferrer');
    return 'Payment window opened. Return here after payment to export.';
  }
  return 'Actual file export is paywalled. Configure REPORT_PAYMENT_URL to enable checkout.';
}

function pendingExportKey(caseId = state.activeCaseId) {
  return `sherlock_pending_export_folder:${caseId || 'none'}`;
}

// ---- Nav + workspace view helpers (shared with investigation.js) ----

export function setActiveNav(mode) {
  const modal = document.getElementById('investigationModal');
  if (!modal) return;
  modal.querySelectorAll('.investigation-nav__item').forEach(item => {
    item.classList.toggle('active', (item.getAttribute('data-nav') || 'mission-control') === mode);
  });
}

export function showNativeWorkspace(visible) {
  const display = visible ? '' : 'none';
  const agent = document.getElementById('investigationAgentTerminal');
  const chat = document.getElementById('sherlockChat');
  if (agent) agent.style.display = display;
  if (chat) chat.style.display = display;
}

export function showWorkspaceView(html) {
  const view = workspaceView();
  if (!view) return;
  view.innerHTML = html;
  view.hidden = false;
  view.scrollTop = 0;
}

export function hideWorkspaceView() {
  const view = workspaceView();
  if (view) view.hidden = true;
}

function workspaceView() {
  const terminal = document.getElementById('investigationTerminal');
  if (!terminal) return null;
  let view = document.getElementById('sherlockWorkspaceView');
  if (!view) {
    view = document.createElement('div');
    view.id = 'sherlockWorkspaceView';
    view.className = 'sherlock-workspace-view';
    view.hidden = true;
    terminal.appendChild(view);
  }
  return view;
}

// ---- Explorer tab ----

export function renderExplorer() {
  setActiveNav('pocket-watch');
  showNativeWorkspace(false);
  showWorkspaceView(`
    <section class="sherlock-workspace-view__section sherlock-pocket-watch">
      <div class="sherlock-workspace-view__eyebrow">EXPLORER</div>
      <h2 class="sherlock-workspace-view__title">File Explorer</h2>
      <p class="sherlock-workspace-view__copy">Search by file name, evidence id, archive entry, or file type. Select files here; commit the selection to Exports before export. The panel below shows the case's recorded activity and any date-like strings found in evidence — mentions only, not reconstructed events.</p>
      <div class="sherlock-workspace-actions">
        <button type="button" id="sherlockBuildChronosBtn" class="sherlock-report-tools__button">Load Case Activity</button>
        <button type="button" id="sherlockRefreshFilesBtn" class="sherlock-report-tools__button">Load Files</button>
        <button type="button" id="sherlockCommitSelectionBtn" class="sherlock-report-tools__button">Commit Selection</button>
      </div>
      <div id="sherlockChronosPanel" class="sherlock-report-panel show" aria-live="polite">${state.activeCaseId ? 'Load files to explore evidence and build an export selection.' : 'No active case. Upload evidence first.'}</div>
      <div id="sherlockFileSelectionPanel" class="sherlock-file-selection"></div>
    </section>`);
  document.getElementById('sherlockBuildChronosBtn')?.addEventListener('click', buildExplorer);
  document.getElementById('sherlockRefreshFilesBtn')?.addEventListener('click', () => buildExplorer(true));
  document.getElementById('sherlockCommitSelectionBtn')?.addEventListener('click', commitSelectedFilesToExports);
}

function selectedExplorerIds() {
  return Array.from(state.explorerSelection);
}

async function buildExplorer(force = false) {
  const chronosPanel = document.getElementById('sherlockChronosPanel');
  const filesPanel = document.getElementById('sherlockFileSelectionPanel');
  if (chronosPanel) chronosPanel.textContent = 'EXPLORER: Loading case files and case activity…';
  try {
    const [report, files] = await Promise.all([fetchReport(true), fetchCaseFiles(force)]);
    const content = report.content || '';
    const activity = markdownSection(content, 'Investigation Timeline');
    const mentions = markdownSection(content, 'Date Mentions in Evidence');
    if (chronosPanel) chronosPanel.textContent = [activity, mentions].filter(Boolean).join('\n\n') || 'No case activity or date mentions returned.';
    renderFileExplorer(Array.isArray(files.files) ? files.files : [], files.types || []);
  } catch (error) {
    if (chronosPanel) chronosPanel.innerHTML = `<span class="sherlock-report-panel__lock">EXPLORER failed: ${escapeHtml(error.message || error)}</span>`;
    if (filesPanel) filesPanel.innerHTML = '';
  }
}

function renderFileExplorer(files, types = []) {
  const panel = document.getElementById('sherlockFileSelectionPanel');
  if (!panel) return;
  const selection = new Set(getCommittedExportSelection());
  state.explorerSelection = selection;
  panel.innerHTML = `
    <div class="sherlock-file-selection__title">File Explorer</div>
    <div class="sherlock-workspace-actions" style="margin:8px 0 12px;align-items:center;gap:8px;flex-wrap:wrap;">
      <input id="sherlockFileSearch" class="sherlock-input" placeholder="Search files, ids, types…" style="max-width:320px;" />
      <select id="sherlockFileTypeFilter" class="sherlock-input" style="max-width:180px;">
        <option value="">All types</option>
        ${types.map((type) => `<option value="${escapeHtml(type)}">${escapeHtml(type)}</option>`).join('')}
      </select>
      <button type="button" id="sherlockSelectAllVisibleBtn" class="sherlock-report-tools__button">Select Visible</button>
      <button type="button" id="sherlockClearVisibleBtn" class="sherlock-report-tools__button">Clear Visible</button>
    </div>
    <div id="sherlockFileRows"></div>
  `;

  const rows = document.getElementById('sherlockFileRows');
  const search = document.getElementById('sherlockFileSearch');
  const typeFilter = document.getElementById('sherlockFileTypeFilter');

  const matchesFilter = (file) => {
    const q = String(search?.value || '').trim().toLowerCase();
    const type = String(typeFilter?.value || '').trim().toLowerCase();
    const haystack = [file.name, file.evidence_id, file.file_type, file.media_type, file.archive, file.archive_entry, file.source_type].join(' ').toLowerCase();
    return (!q || haystack.includes(q)) && (!type || String(file.file_type || '').toLowerCase() === type);
  };
  const visibleIds = () => files.filter(matchesFilter).map((file) => file.evidence_id).filter(Boolean);

  function paint() {
    const visible = files.filter(matchesFilter);
    if (!rows) return;
    rows.innerHTML = visible.map((file, index) => `
      <label class="sherlock-file-option" data-visible-file="1">
        <input type="checkbox" class="sherlock-file-option__check" data-evidence-id="${escapeHtml(file.evidence_id)}" ${selection.has(file.evidence_id) ? 'checked' : ''} />
        <span>${String(index + 1).padStart(2, '0')} · ${escapeHtml(file.name || file.evidence_id)}</span>
        <em>${escapeHtml(file.file_type || 'file')} · ${formatBytes(file.size_bytes)} · ${escapeHtml(file.source_type || 'file')}</em>
      </label>
    `).join('') || '<div class="sherlock-file-option">No files match that filter.</div>';
    rows.querySelectorAll('.sherlock-file-option__check').forEach((check) => {
      check.addEventListener('change', () => {
        const id = check.dataset.evidenceId;
        if (!id) return;
        if (check.checked) selection.add(id); else selection.delete(id);
      });
    });
  }

  search?.addEventListener('input', paint);
  typeFilter?.addEventListener('change', paint);
  document.getElementById('sherlockSelectAllVisibleBtn')?.addEventListener('click', () => {
    visibleIds().forEach((id) => selection.add(id));
    paint();
  });
  document.getElementById('sherlockClearVisibleBtn')?.addEventListener('click', () => {
    visibleIds().forEach((id) => selection.delete(id));
    paint();
  });
  paint();
}

function commitSelectedFilesToExports() {
  const panel = document.getElementById('sherlockChronosPanel');
  const selected = selectedExplorerIds();
  if (!state.activeCaseId) {
    if (panel) panel.innerHTML = '<span class="sherlock-report-panel__lock">No active case. Upload evidence first.</span>';
    return;
  }
  if (!selected.length) {
    if (panel) panel.innerHTML = '<span class="sherlock-report-panel__lock">No files selected.</span>';
    return;
  }
  setCommittedExportSelection(selected);
  renderReports();
}

// ---- Exports tab ----

export function renderReports() {
  setActiveNav('chambers');
  showNativeWorkspace(false);
  const selected = getCommittedExportSelection();
  const selectedCount = selected.length;
  showWorkspaceView(`
    <section class="sherlock-workspace-view__section sherlock-chambers">
      <div class="sherlock-workspace-view__eyebrow">EXPORTS</div>
      <h2 class="sherlock-workspace-view__title">Exports</h2>
      <p class="sherlock-workspace-view__copy">Committed file selections land here. The actual selected files export as a ZIP after the paywall unlock.</p>
      <div class="sherlock-workspace-actions">
        <button type="button" id="sherlockBuildReportBtn" class="sherlock-report-tools__button">Build Report</button>
        <button type="button" id="sherlockExportReportBtn" class="sherlock-report-tools__button">Export Report</button>
        <button type="button" id="sherlockExportFilesBtn" class="sherlock-report-tools__button">Export Selected Files</button>
      </div>
      <div id="sherlockReportPanel" class="sherlock-report-panel show" aria-live="polite">${state.activeCaseId ? `${selectedCount} selected file(s) committed for export.` : 'No active case. Upload evidence first.'}</div>
      <div id="sherlockCommittedFilesPanel" class="sherlock-file-selection"></div>
    </section>`);
  document.getElementById('sherlockBuildReportBtn')?.addEventListener('click', buildReportForReports);
  document.getElementById('sherlockExportReportBtn')?.addEventListener('click', exportReportFromReports);
  document.getElementById('sherlockExportFilesBtn')?.addEventListener('click', exportCommittedFiles);
  renderCommittedFiles();
}

async function renderCommittedFiles() {
  const panel = document.getElementById('sherlockCommittedFilesPanel');
  if (!panel || !state.activeCaseId) return;
  const selected = new Set(getCommittedExportSelection());
  if (!selected.size) {
    panel.innerHTML = '<div class="sherlock-file-option">No files committed yet. Use Explorer to select files and commit them to Exports.</div>';
    return;
  }
  try {
    const payload = await fetchCaseFiles();
    const files = Array.isArray(payload.files) ? payload.files : [];
    const chosen = files.filter((file) => selected.has(file.evidence_id));
    panel.innerHTML = `
      <div class="sherlock-file-selection__title">Committed Export Selection</div>
      ${chosen.map((file, index) => `
        <div class="sherlock-file-option">
          <span>${String(index + 1).padStart(2, '0')} · ${escapeHtml(file.name || file.evidence_id)}</span>
          <em>${escapeHtml(file.file_type || 'file')} · ${formatBytes(file.size_bytes)}</em>
        </div>
      `).join('') || '<div class="sherlock-file-option">Selected files are no longer available in the case.</div>'}
    `;
  } catch (error) {
    panel.innerHTML = `<span class="sherlock-report-panel__lock">Selection load failed: ${escapeHtml(error.message || error)}</span>`;
  }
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
  const panel = document.getElementById('sherlockReportPanel');
  if (!state.activeCaseId) {
    if (panel) panel.innerHTML = '<span class="sherlock-report-panel__lock">No active case. Upload evidence first.</span>';
    return;
  }
  if (!reportUnlocked(state.activeCaseId)) {
    if (panel) panel.innerHTML = `<span class="sherlock-report-panel__lock">${escapeHtml(paywallMessage())}</span>`;
    return;
  }
  try {
    const payload = await fetchReport();
    downloadText(reportFilename(state.activeCaseId), payload.content || '', 'text/markdown;charset=utf-8');
  } catch (error) {
    if (panel) panel.innerHTML = `<span class="sherlock-report-panel__lock">Export failed: ${escapeHtml(error.message || error)}</span>`;
  }
}

async function exportCommittedFiles() {
  const panel = document.getElementById('sherlockReportPanel');
  const selected = getCommittedExportSelection();
  if (!state.activeCaseId) {
    if (panel) panel.innerHTML = '<span class="sherlock-report-panel__lock">No active case. Upload evidence first.</span>';
    return;
  }
  if (!selected.length) {
    if (panel) panel.innerHTML = '<span class="sherlock-report-panel__lock">No committed file selection. Use Explorer first.</span>';
    return;
  }
  try {
    if (panel) panel.textContent = 'EXPORTS: Building export folder…';
    const config = await exportConfig();
    if (config.export_payment_required === true) {
      const url = String(config.stripe_export_checkout_url || config.report_payment_url || REPORT_PAYMENT_URL || '');
      if (!url) {
        if (panel) panel.innerHTML = '<span class="sherlock-report-panel__lock">Stripe checkout is not configured. Leave payment disabled for judging/demo export.</span>';
        return;
      }
      localStorage.setItem(pendingExportKey(state.activeCaseId), JSON.stringify({
        case_id: state.activeCaseId,
        selected_evidence_ids: selected,
        created_at: new Date().toISOString()
      }));
      window.location.assign(url);
      return;
    }
    const response = await fetch(`/api/cases/${encodeURIComponent(state.activeCaseId)}/exports/files`, {
      method: 'POST',
      headers: await authHeaders({
        'Content-Type': 'application/json',
        'X-Sherlock-Export-Unlocked': 'paid'
      }),
      body: JSON.stringify({ selected_evidence_ids: selected })
    });
    if (!response.ok) {
      let detail = `HTTP ${response.status}`;
      try { const body = await response.json(); detail = body.detail || body.error || detail; } catch (e) {}
      throw new Error(detail);
    }
    const blob = await response.blob();
    downloadBlob(`${state.activeCaseId}-selected-files.zip`, blob);
    if (panel) panel.textContent = `EXPORTS: ${selected.length} selected file(s) exported.`;
  } catch (error) {
    if (panel) panel.innerHTML = `<span class="sherlock-report-panel__lock">File export failed: ${escapeHtml(error.message || error)}</span>`;
  }
}
