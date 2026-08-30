const METER_ID = 'sherlockExplorerActivityMeter';
const STYLE_ID = 'sherlockExplorerActivityMeterStyle';

let observerStarted = false;
let pulseTimer = null;
let pulseValue = 0;
let runToken = 0;

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (char) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;'
  }[char]));
}

function formatBytes(bytes) {
  const n = Number(bytes || 0);
  if (!Number.isFinite(n) || n <= 0) return '0 B';
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

function activeCaseId() {
  return localStorage.getItem('activeCaseId') || '';
}

function exportSelectionKey(caseId = activeCaseId()) {
  return `sherlock_file_export_selection:${caseId || 'none'}`;
}

function getCommittedExportSelection(caseId = activeCaseId()) {
  try {
    const parsed = JSON.parse(localStorage.getItem(exportSelectionKey(caseId)) || '[]');
    return Array.isArray(parsed) ? parsed.filter(Boolean) : [];
  } catch (error) {
    return [];
  }
}

function ensureStyle() {
  if (document.getElementById(STYLE_ID)) return;
  const style = document.createElement('style');
  style.id = STYLE_ID;
  style.textContent = `
    .sherlock-explorer-meter {
      margin: 12px 0 12px;
      border: 1px solid rgba(80, 198, 255, 0.34);
      background: rgba(5, 12, 18, 0.72);
      border-radius: 12px;
      padding: 12px;
      box-shadow: inset 0 0 0 1px rgba(233, 163, 90, 0.06);
    }
    .sherlock-explorer-meter__row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      margin-bottom: 8px;
      font-family: 'JetBrains Mono', monospace;
      font-size: 11px;
      letter-spacing: 0.08em;
      text-transform: uppercase;
    }
    .sherlock-explorer-meter__state { color: #50c6ff; }
    .sherlock-explorer-meter__percent { color: rgba(232, 245, 255, 0.82); }
    .sherlock-explorer-meter__track {
      height: 8px;
      overflow: hidden;
      border-radius: 999px;
      background: rgba(232, 245, 255, 0.10);
    }
    .sherlock-explorer-meter__bar {
      height: 100%;
      width: 0%;
      border-radius: inherit;
      background: linear-gradient(90deg, rgba(80, 198, 255, 0.48), rgba(233, 163, 90, 0.92));
      transition: width 180ms ease;
    }
    .sherlock-explorer-meter__detail {
      margin-top: 8px;
      color: rgba(232, 245, 255, 0.68);
      font-size: 12px;
      line-height: 1.45;
    }
    .sherlock-explorer-meter.is-complete {
      border-color: rgba(80, 198, 255, 0.55);
    }
    .sherlock-explorer-meter.is-failed {
      border-color: rgba(255, 90, 90, 0.5);
    }
  `;
  document.head.appendChild(style);
}

function ensureMeter() {
  ensureStyle();
  const panel = document.getElementById('sherlockChronosPanel');
  if (!panel) return null;
  let meter = document.getElementById(METER_ID);
  if (!meter) {
    meter = document.createElement('div');
    meter.id = METER_ID;
    meter.className = 'sherlock-explorer-meter';
    meter.innerHTML = `
      <div class="sherlock-explorer-meter__row">
        <span class="sherlock-explorer-meter__state" data-explorer-state>READY</span>
        <span class="sherlock-explorer-meter__percent" data-explorer-percent>0%</span>
      </div>
      <div class="sherlock-explorer-meter__track" aria-hidden="true"><div class="sherlock-explorer-meter__bar" data-explorer-bar></div></div>
      <div class="sherlock-explorer-meter__detail" data-explorer-detail>CHRONOS/TEMPUS will build automatically.</div>
    `;
    panel.parentNode?.insertBefore(meter, panel);
  }
  return meter;
}

function setMeter(state, percent, detail) {
  const meter = ensureMeter();
  if (!meter) return;
  const safePercent = Math.max(0, Math.min(100, Math.round(Number(percent || 0))));
  meter.classList.toggle('is-complete', state === 'READY');
  meter.classList.toggle('is-failed', state === 'FAILED');
  const stateEl = meter.querySelector('[data-explorer-state]');
  const pctEl = meter.querySelector('[data-explorer-percent]');
  const barEl = meter.querySelector('[data-explorer-bar]');
  const detailEl = meter.querySelector('[data-explorer-detail]');
  if (stateEl) stateEl.textContent = state;
  if (pctEl) pctEl.textContent = `${safePercent}%`;
  if (barEl) barEl.style.width = `${safePercent}%`;
  if (detailEl) detailEl.textContent = detail || '';
}

function stopPulse() {
  if (pulseTimer) clearInterval(pulseTimer);
  pulseTimer = null;
}

function startPulse(state, detail, startAt = 8, maxAt = 92) {
  stopPulse();
  pulseValue = Math.max(startAt, pulseValue);
  setMeter(state, pulseValue, detail);
  pulseTimer = setInterval(() => {
    pulseValue = Math.min(maxAt, pulseValue + Math.max(1, Math.round((maxAt + 2 - pulseValue) * 0.08)));
    setMeter(state, pulseValue, detail);
  }, 350);
}

function markdownSection(markdown, heading) {
  const lines = String(markdown || '').split('\n');
  const start = lines.findIndex((line) => line.trim() === `## ${heading}`);
  if (start < 0) return '';
  let end = lines.length;
  for (let index = start + 1; index < lines.length; index += 1) {
    if (/^##\s+/.test(lines[index])) {
      end = index;
      break;
    }
  }
  return lines.slice(start, end).join('\n').trim();
}

async function readJson(response) {
  let body = {};
  try { body = await response.json(); } catch (error) {}
  if (!response.ok) {
    throw new Error(body.error || body.detail || `HTTP ${response.status}`);
  }
  return body;
}

async function fetchCaseFiles(caseId) {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/files`, { method: 'GET' });
  return readJson(response);
}

async function fetchCaseReport(caseId) {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/report`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' }
  });
  return readJson(response);
}

function renderChronosContent(content) {
  const panel = document.getElementById('sherlockChronosPanel');
  if (!panel) return;
  const tempus = markdownSection(content, 'TEMPUS');
  const chronos = markdownSection(content, 'CHRONOS');
  panel.textContent = [tempus, chronos].filter(Boolean).join('\n\n') || 'No CHRONOS/TEMPUS section returned.';
}

function renderFileExplorer(files, types = []) {
  const panel = document.getElementById('sherlockFileSelectionPanel');
  if (!panel) return;
  const committed = new Set(getCommittedExportSelection());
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

  function paint() {
    const q = String(search?.value || '').trim().toLowerCase();
    const type = String(typeFilter?.value || '').trim().toLowerCase();
    const visible = files.filter((file) => {
      const haystack = [
        file.name,
        file.evidence_id,
        file.file_type,
        file.media_type,
        file.archive,
        file.archive_entry,
        file.source_type
      ].join(' ').toLowerCase();
      return (!q || haystack.includes(q)) && (!type || String(file.file_type || '').toLowerCase() === type);
    });
    if (!rows) return;
    rows.innerHTML = visible.map((file, index) => `
      <label class="sherlock-file-option" data-visible-file="1">
        <input type="checkbox" class="sherlock-file-option__check" data-evidence-id="${escapeHtml(file.evidence_id)}" ${committed.has(file.evidence_id) ? 'checked' : ''} />
        <span>${String(index + 1).padStart(2, '0')} · ${escapeHtml(file.name || file.evidence_id)}</span>
        <em>${escapeHtml(file.file_type || 'file')} · ${formatBytes(file.size_bytes)} · ${escapeHtml(file.source_type || 'file')}</em>
      </label>
    `).join('') || '<div class="sherlock-file-option">No files match that filter.</div>';
  }

  search?.addEventListener('input', paint);
  typeFilter?.addEventListener('change', paint);
  document.getElementById('sherlockSelectAllVisibleBtn')?.addEventListener('click', () => {
    document.querySelectorAll('#sherlockFileRows .sherlock-file-option__check').forEach((check) => { check.checked = true; });
  });
  document.getElementById('sherlockClearVisibleBtn')?.addEventListener('click', () => {
    document.querySelectorAll('#sherlockFileRows .sherlock-file-option__check').forEach((check) => { check.checked = false; });
  });
  paint();
}

async function loadExplorer(force = false) {
  const token = ++runToken;
  const caseId = activeCaseId();
  const chronosPanel = document.getElementById('sherlockChronosPanel');
  const filesPanel = document.getElementById('sherlockFileSelectionPanel');
  if (!chronosPanel || !filesPanel) return;
  if (!caseId) {
    stopPulse();
    setMeter('FAILED', 100, 'No active case. Upload evidence first.');
    chronosPanel.textContent = 'No active case. Upload evidence first.';
    filesPanel.innerHTML = '';
    return;
  }

  pulseValue = force ? 5 : pulseValue;
  chronosPanel.textContent = force
    ? 'EXPLORER: Refreshing case files and CHRONOS/TEMPUS…'
    : 'EXPLORER: Building CHRONOS/TEMPUS automatically…';
  filesPanel.innerHTML = '';

  try {
    startPulse('LOADING FILES', 'Loading case file index…', 8, 45);
    const filesPayload = await fetchCaseFiles(caseId);
    if (token !== runToken) return;
    const files = Array.isArray(filesPayload.files) ? filesPayload.files : [];
    renderFileExplorer(files, filesPayload.types || []);
    setMeter('FILES READY', 48, `${files.length} case file(s) indexed. Building CHRONOS/TEMPUS…`);

    startPulse('BUILDING', 'Building CHRONOS/TEMPUS from report service…', 52, 94);
    try {
      const reportPayload = await fetchCaseReport(caseId);
      if (token !== runToken) return;
      renderChronosContent(reportPayload.content || '');
      stopPulse();
      setMeter('READY', 100, `CHRONOS/TEMPUS built. ${files.length} case file(s) ready.`);
    } catch (reportError) {
      if (token !== runToken) return;
      stopPulse();
      setMeter('FILES READY', 82, `Files loaded. CHRONOS/TEMPUS failed: ${reportError?.message || reportError}`);
      chronosPanel.innerHTML = `<span class="sherlock-report-panel__lock">CHRONOS/TEMPUS failed, but the file explorer is usable: ${escapeHtml(reportError?.message || reportError)}</span>`;
    }
  } catch (filesError) {
    if (token !== runToken) return;
    stopPulse();
    setMeter('FAILED', 100, `File index failed: ${filesError?.message || filesError}`);
    chronosPanel.innerHTML = `<span class="sherlock-report-panel__lock">EXPLORER failed: ${escapeHtml(filesError?.message || filesError)}</span>`;
    filesPanel.innerHTML = '';
  }
}

function wireExplorer() {
  const buildBtn = document.getElementById('sherlockBuildChronosBtn');
  const loadBtn = document.getElementById('sherlockRefreshFilesBtn');
  const panel = document.getElementById('sherlockChronosPanel');
  const filesPanel = document.getElementById('sherlockFileSelectionPanel');
  if (!buildBtn || !loadBtn || !panel || !filesPanel) return;
  if (panel.dataset.explorerOwner === 'robust-auto') return;
  panel.dataset.explorerOwner = 'robust-auto';

  buildBtn.style.display = 'none';
  loadBtn.textContent = 'Refresh Files';
  ensureMeter();
  setMeter('QUEUED', 4, 'CHRONOS/TEMPUS build queued.');

  loadBtn.addEventListener('click', (event) => {
    event.preventDefault();
    event.stopImmediatePropagation();
    loadExplorer(true);
  }, true);

  setTimeout(() => loadExplorer(false), 80);
}

function boot() {
  wireExplorer();
  if (observerStarted) return;
  observerStarted = true;
  const observer = new MutationObserver(() => wireExplorer());
  observer.observe(document.documentElement, { childList: true, subtree: true });
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', boot, { once: true });
} else {
  boot();
}
