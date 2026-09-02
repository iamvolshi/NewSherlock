const FRESH_UPLOAD_WINDOW_MS = 8000;
const UPLOAD_METER_ID = 'sherlockUploadMeter';
const UPLOAD_STYLE_ID = 'sherlockUploadMeterStyle';
const EXPLORER_METER_ID = 'sherlockExplorerActivityMeter';
const EXPLORER_STYLE_ID = 'sherlockExplorerActivityMeterStyle';
const EXPORT_FOLDER_VERSION = 'export-folder-hardening-001';

const CASE_GET_RE = /\/api\/cases\/([^/?#]+)(?:$|[?#])/;
const EVIDENCE_UPLOAD_RE = /\/api\/cases\/[^/]+\/evidence(?:$|[?#])/;

let fetchPatched = false;
let inputBound = false;
let explorerObserverStarted = false;
let exportObserverStarted = false;
let freshUploadUntil = 0;
let lastFiles = [];
let uploadPulseTimer = null;
let uploadPulseValue = 0;
let uploadScrollLocked = false;
let explorerPulseTimer = null;
let explorerPulseValue = 0;
let explorerRunToken = 0;
let renderedExportsRoot = null;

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

function currentCaseId() {
  return localStorage.getItem('activeCaseId') || '';
}

function exportSelectionKey(caseId = currentCaseId()) {
  return `sherlock_file_export_selection:${caseId || 'none'}`;
}

function pendingExportKey(caseId = currentCaseId()) {
  return `sherlock_pending_export_folder:${caseId || 'none'}`;
}

function committedIds(caseId = currentCaseId()) {
  try {
    const parsed = JSON.parse(localStorage.getItem(exportSelectionKey(caseId)) || '[]');
    return Array.isArray(parsed) ? Array.from(new Set(parsed.filter(Boolean))) : [];
  } catch (error) {
    return [];
  }
}

function markFreshUpload() {
  freshUploadUntil = Date.now() + FRESH_UPLOAD_WINDOW_MS;
}

function isFreshUploadActive() {
  return Date.now() < freshUploadUntil;
}

function requestUrl(input) {
  return typeof input === 'string' ? input : (input && input.url) || '';
}

function requestMethod(input, init = {}) {
  return String(init.method || (input && input.method) || 'GET').toUpperCase();
}

function caseIdFromMatch(match) {
  if (!match || !match[1]) return '';
  try {
    return decodeURIComponent(match[1]);
  } catch (error) {
    return match[1];
  }
}

async function openPersistedCase(nativeFetch, caseId) {
  if (!caseId) return;
  try {
    await nativeFetch(`/api/cases/${encodeURIComponent(caseId)}/open`, { method: 'POST' });
  } catch (error) {
    // The normal request path will surface the failure. This is a compatibility
    // bridge for deployments that have not yet picked up backend auto-reopen.
  }
}

function ensureUploadStyle() {
  if (document.getElementById(UPLOAD_STYLE_ID)) return;
  const style = document.createElement('style');
  style.id = UPLOAD_STYLE_ID;
  style.textContent = `
    .sherlock-upload-meter{margin-top:14px;border:1px solid rgba(217,164,65,.28);background:rgba(5,12,18,.74);border-radius:14px;padding:12px;box-shadow:inset 0 0 0 1px rgba(130,210,255,.06);scroll-margin-top:120px;scroll-margin-bottom:160px}.sherlock-upload-meter[hidden]{display:none}.sherlock-upload-meter__row{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:8px;font-family:'JetBrains Mono',monospace;font-size:11px;letter-spacing:.08em;text-transform:uppercase}.sherlock-upload-meter__state{color:#e9a35a}.sherlock-upload-meter__percent{color:rgba(232,245,255,.82)}.sherlock-upload-meter__track{height:8px;overflow:hidden;border-radius:999px;background:rgba(232,245,255,.10)}.sherlock-upload-meter__bar{height:100%;width:0%;border-radius:inherit;background:linear-gradient(90deg,rgba(80,198,255,.55),rgba(233,163,90,.95));transition:width 180ms ease}.sherlock-upload-meter__detail{margin-top:8px;color:rgba(232,245,255,.68);font-size:12px;line-height:1.45}.sherlock-upload-meter.is-failed{border-color:rgba(255,90,90,.5)}.sherlock-upload-meter.is-complete{border-color:rgba(80,198,255,.44)}
  `;
  document.head.appendChild(style);
}

function ensureUploadMeter() {
  ensureUploadStyle();
  const dropZone = document.getElementById('dropZone');
  if (!dropZone) return null;
  let meter = document.getElementById(UPLOAD_METER_ID);
  if (!meter) {
    meter = document.createElement('div');
    meter.id = UPLOAD_METER_ID;
    meter.className = 'sherlock-upload-meter';
    meter.hidden = true;
    meter.innerHTML = `
      <div class="sherlock-upload-meter__row">
        <span class="sherlock-upload-meter__state" data-upload-state>READY</span>
        <span class="sherlock-upload-meter__percent" data-upload-percent>0%</span>
      </div>
      <div class="sherlock-upload-meter__track" aria-hidden="true"><div class="sherlock-upload-meter__bar" data-upload-bar></div></div>
      <div class="sherlock-upload-meter__detail" data-upload-detail>Drop files to begin.</div>
    `;
    dropZone.appendChild(meter);
  }
  return meter;
}

function setUploadMeter(state, percent, detail) {
  const meter = ensureUploadMeter();
  if (!meter) return;
  const safePercent = Math.max(0, Math.min(100, Math.round(Number(percent || 0))));
  meter.hidden = false;
  meter.classList.toggle('is-complete', state === 'REGISTERED');
  meter.classList.toggle('is-failed', state === 'FAILED');
  meter.querySelector('[data-upload-state]')?.replaceChildren(document.createTextNode(state));
  meter.querySelector('[data-upload-percent]')?.replaceChildren(document.createTextNode(`${safePercent}%`));
  const bar = meter.querySelector('[data-upload-bar]');
  if (bar) bar.style.width = `${safePercent}%`;
  meter.querySelector('[data-upload-detail]')?.replaceChildren(document.createTextNode(detail || ''));
}

function scrollToUploadMeter() {
  if (uploadScrollLocked) return;
  const meter = ensureUploadMeter();
  if (!meter) return;
  uploadScrollLocked = true;
  requestAnimationFrame(() => meter.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' }));
}

function fileSummary(files) {
  const list = Array.from(files || []);
  if (!list.length) return 'No files selected.';
  const total = list.reduce((sum, file) => sum + Number(file.size || 0), 0);
  const names = list.slice(0, 2).map((file) => file.name).join(', ');
  const extra = list.length > 2 ? ` + ${list.length - 2} more` : '';
  return `${list.length} file(s) · ${formatBytes(total)} · ${names}${extra}`;
}

function stopUploadPulse() {
  if (uploadPulseTimer) clearInterval(uploadPulseTimer);
  uploadPulseTimer = null;
}

function startUploadPulse(files) {
  stopUploadPulse();
  uploadScrollLocked = false;
  uploadPulseValue = 12;
  const detail = fileSummary(files && files.length ? files : lastFiles);
  setUploadMeter('UPLOADING', uploadPulseValue, `Sending evidence to SHERLOCK… ${detail}`);
  scrollToUploadMeter();
  uploadPulseTimer = setInterval(() => {
    uploadPulseValue = Math.min(88, uploadPulseValue + Math.max(1, Math.round((90 - uploadPulseValue) * 0.08)));
    setUploadMeter('UPLOADING', uploadPulseValue, `Sending evidence to SHERLOCK… ${detail}`);
  }, 400);
}

function rememberFiles(files, source = 'selected') {
  const list = Array.from(files || []);
  if (!list.length) return;
  lastFiles = list;
  uploadScrollLocked = false;
  markFreshUpload();
  setUploadMeter('QUEUED', 4, `${source.toUpperCase()}: ${fileSummary(list)}`);
  scrollToUploadMeter();
}

function patchFetch() {
  if (fetchPatched || typeof window.fetch !== 'function') return;
  fetchPatched = true;
  const nativeFetch = window.fetch.bind(window);

  window.fetch = async (...args) => {
    const [input, init = {}] = args;
    const url = requestUrl(input);
    const method = requestMethod(input, init);
    const caseGetMatch = method === 'GET' ? CASE_GET_RE.exec(url) : null;
    const isEvidenceUpload = method === 'POST' && EVIDENCE_UPLOAD_RE.test(url);

    if (isFreshUploadActive() && caseGetMatch) {
      return new Response(
        JSON.stringify({ detail: 'Fresh landing-page upload starts a new SHERLOCK case.' }),
        { status: 404, headers: { 'Content-Type': 'application/json' } }
      );
    }

    if (isEvidenceUpload) startUploadPulse(lastFiles);
    try {
      const response = await nativeFetch(...args);
      if (caseGetMatch && response.ok) await openPersistedCase(nativeFetch, caseIdFromMatch(caseGetMatch));
      if (isEvidenceUpload) {
        stopUploadPulse();
        if (response.ok) {
          setUploadMeter('REGISTERED', 100, 'Evidence upload complete. SHERLOCK is ready to build the case manifest.');
        } else {
          setUploadMeter('FAILED', 100, `Upload failed with HTTP ${response.status}.`);
        }
      }
      return response;
    } catch (error) {
      if (isEvidenceUpload) {
        stopUploadPulse();
        setUploadMeter('FAILED', 100, `Upload failed: ${error?.message || error}`);
      }
      throw error;
    }
  };
}

function bindUploadInputs() {
  if (inputBound) return;
  const dropZone = document.getElementById('dropZone');
  const fileInput = document.getElementById('fileInput');
  if (!dropZone || !fileInput) return;
  inputBound = true;
  ensureUploadMeter();

  dropZone.addEventListener('dragenter', () => setUploadMeter('READY', 0, 'Drop files to begin upload.'), true);
  dropZone.addEventListener('drop', (event) => rememberFiles(event.dataTransfer?.files, 'dropped'), true);
  fileInput.addEventListener('change', () => rememberFiles(fileInput.files, 'selected'), true);
}

function ensureExplorerStyle() {
  if (document.getElementById(EXPLORER_STYLE_ID)) return;
  const style = document.createElement('style');
  style.id = EXPLORER_STYLE_ID;
  style.textContent = `
    .sherlock-explorer-meter{margin:12px 0;border:1px solid rgba(80,198,255,.34);background:rgba(5,12,18,.72);border-radius:12px;padding:12px;box-shadow:inset 0 0 0 1px rgba(233,163,90,.06)}.sherlock-explorer-meter__row{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:8px;font-family:'JetBrains Mono',monospace;font-size:11px;letter-spacing:.08em;text-transform:uppercase}.sherlock-explorer-meter__state{color:#50c6ff}.sherlock-explorer-meter__percent{color:rgba(232,245,255,.82)}.sherlock-explorer-meter__track{height:8px;overflow:hidden;border-radius:999px;background:rgba(232,245,255,.10)}.sherlock-explorer-meter__bar{height:100%;width:0%;border-radius:inherit;background:linear-gradient(90deg,rgba(80,198,255,.48),rgba(233,163,90,.92));transition:width 180ms ease}.sherlock-explorer-meter__detail{margin-top:8px;color:rgba(232,245,255,.68);font-size:12px;line-height:1.45}.sherlock-explorer-meter.is-complete{border-color:rgba(80,198,255,.55)}.sherlock-explorer-meter.is-failed{border-color:rgba(255,90,90,.5)}
  `;
  document.head.appendChild(style);
}

function ensureExplorerMeter() {
  ensureExplorerStyle();
  const panel = document.getElementById('sherlockChronosPanel');
  if (!panel) return null;
  let meter = document.getElementById(EXPLORER_METER_ID);
  if (!meter) {
    meter = document.createElement('div');
    meter.id = EXPLORER_METER_ID;
    meter.className = 'sherlock-explorer-meter';
    meter.innerHTML = `
      <div class="sherlock-explorer-meter__row">
        <span class="sherlock-explorer-meter__state" data-explorer-state>READY</span>
        <span class="sherlock-explorer-meter__percent" data-explorer-percent>0%</span>
      </div>
      <div class="sherlock-explorer-meter__track" aria-hidden="true"><div class="sherlock-explorer-meter__bar" data-explorer-bar></div></div>
      <div class="sherlock-explorer-meter__detail" data-explorer-detail>Case activity and date mentions load automatically.</div>
    `;
    panel.parentNode?.insertBefore(meter, panel);
  }
  return meter;
}

function setExplorerMeter(state, percent, detail) {
  const meter = ensureExplorerMeter();
  if (!meter) return;
  const safePercent = Math.max(0, Math.min(100, Math.round(Number(percent || 0))));
  meter.classList.toggle('is-complete', state === 'READY');
  meter.classList.toggle('is-failed', state === 'FAILED');
  meter.querySelector('[data-explorer-state]')?.replaceChildren(document.createTextNode(state));
  meter.querySelector('[data-explorer-percent]')?.replaceChildren(document.createTextNode(`${safePercent}%`));
  const bar = meter.querySelector('[data-explorer-bar]');
  if (bar) bar.style.width = `${safePercent}%`;
  meter.querySelector('[data-explorer-detail]')?.replaceChildren(document.createTextNode(detail || ''));
}

function stopExplorerPulse() {
  if (explorerPulseTimer) clearInterval(explorerPulseTimer);
  explorerPulseTimer = null;
}

function startExplorerPulse(state, detail, startAt = 8, maxAt = 92) {
  stopExplorerPulse();
  explorerPulseValue = Math.max(startAt, explorerPulseValue);
  setExplorerMeter(state, explorerPulseValue, detail);
  explorerPulseTimer = setInterval(() => {
    explorerPulseValue = Math.min(maxAt, explorerPulseValue + Math.max(1, Math.round((maxAt + 2 - explorerPulseValue) * 0.08)));
    setExplorerMeter(state, explorerPulseValue, detail);
  }, 350);
}

function markdownSection(markdown, heading) {
  const lines = String(markdown || '').split('\n');
  const start = lines.findIndex((line) => line.trim() === `## ${heading}`);
  if (start < 0) return '';
  let end = lines.length;
  for (let index = start + 1; index < lines.length; index += 1) {
    if (/^##\s+/.test(lines[index])) { end = index; break; }
  }
  return lines.slice(start, end).join('\n').trim();
}

async function readJson(response) {
  let body = {};
  try { body = await response.json(); } catch (error) {}
  if (!response.ok) throw new Error(body.error || body.detail || `HTTP ${response.status}`);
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
  const activity = markdownSection(content, 'Investigation Timeline');
  const mentions = markdownSection(content, 'Date Mentions in Evidence');
  panel.textContent = [activity, mentions].filter(Boolean).join('\n\n') || 'No case activity or date mentions returned.';
}

function renderFileExplorer(files, types = []) {
  const panel = document.getElementById('sherlockFileSelectionPanel');
  if (!panel) return;
  const committed = new Set(committedIds());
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
      const haystack = [file.name, file.evidence_id, file.file_type, file.media_type, file.archive, file.archive_entry, file.source_type].join(' ').toLowerCase();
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
  const token = ++explorerRunToken;
  const caseId = currentCaseId();
  const chronosPanel = document.getElementById('sherlockChronosPanel');
  const filesPanel = document.getElementById('sherlockFileSelectionPanel');
  if (!chronosPanel || !filesPanel) return;
  if (!caseId) {
    stopExplorerPulse();
    setExplorerMeter('FAILED', 100, 'No active case. Upload evidence first.');
    chronosPanel.textContent = 'No active case. Upload evidence first.';
    filesPanel.innerHTML = '';
    return;
  }

  explorerPulseValue = force ? 5 : explorerPulseValue;
  chronosPanel.textContent = force
    ? 'EXPLORER: Refreshing case files and case activity…'
    : 'EXPLORER: Loading case activity…';
  filesPanel.innerHTML = '';

  try {
    startExplorerPulse('LOADING FILES', 'Loading case file index…', 8, 45);
    const filesPayload = await fetchCaseFiles(caseId);
    if (token !== explorerRunToken) return;
    const files = Array.isArray(filesPayload.files) ? filesPayload.files : [];
    renderFileExplorer(files, filesPayload.types || []);
    setExplorerMeter('FILES READY', 48, `${files.length} case file(s) registered. Loading case activity…`);

    startExplorerPulse('BUILDING', 'Loading case activity from the report service…', 52, 94);
    try {
      const reportPayload = await fetchCaseReport(caseId);
      if (token !== explorerRunToken) return;
      renderChronosContent(reportPayload.content || '');
      stopExplorerPulse();
      setExplorerMeter('READY', 100, `Case activity loaded. ${files.length} case file(s) ready.`);
    } catch (reportError) {
      if (token !== explorerRunToken) return;
      stopExplorerPulse();
      setExplorerMeter('FILES READY', 82, `Files loaded. Case activity failed: ${reportError?.message || reportError}`);
      chronosPanel.innerHTML = `<span class="sherlock-report-panel__lock">Case activity failed, but the file explorer is usable: ${escapeHtml(reportError?.message || reportError)}</span>`;
    }
  } catch (filesError) {
    if (token !== explorerRunToken) return;
    stopExplorerPulse();
    setExplorerMeter('FAILED', 100, `File index failed: ${filesError?.message || filesError}`);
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
  if (panel.dataset.explorerOwner === 'hardening') return;
  panel.dataset.explorerOwner = 'hardening';

  buildBtn.style.display = 'none';
  loadBtn.textContent = 'Refresh Files';
  ensureExplorerMeter();
  setExplorerMeter('QUEUED', 4, 'Case activity load queued.');

  loadBtn.addEventListener('click', (event) => {
    event.preventDefault();
    event.stopPropagation();
    event.stopImmediatePropagation();
    loadExplorer(true);
  }, true);

  setTimeout(() => loadExplorer(false), 80);
}

async function exportConfig() {
  try {
    const response = await fetch('/api/config', { cache: 'no-store' });
    if (!response.ok) return { export_payment_required: false };
    return await response.json();
  } catch (error) {
    return { export_payment_required: false };
  }
}

async function caseFiles(caseId) {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/files`, { cache: 'no-store' });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const payload = await response.json();
  return Array.isArray(payload.files) ? payload.files : [];
}

function downloadBlob(filename, blob) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

async function renderExportFolder() {
  const root = document.querySelector('.sherlock-chambers');
  if (!root) return;

  const exportButton = document.getElementById('sherlockExportFilesBtn');
  if (exportButton) exportButton.textContent = 'Export Folder';

  const copy = root.querySelector('.sherlock-workspace-view__copy');
  if (copy) copy.textContent = 'Committed selections become an export folder. For judging/demo, folder export downloads directly.';

  const panel = document.getElementById('sherlockCommittedFilesPanel');
  if (!panel) return;

  const caseId = currentCaseId();
  const selected = committedIds(caseId);
  if (!caseId) {
    panel.innerHTML = '<div class="sherlock-file-option">No active case. Upload evidence first.</div>';
    return;
  }
  if (!selected.length) {
    panel.innerHTML = '<div class="sherlock-file-option">No export folder yet. Use Explorer to select files and commit them to Exports.</div>';
    return;
  }

  try {
    const files = await caseFiles(caseId);
    const chosen = files.filter((file) => selected.includes(file.evidence_id));
    const totalBytes = chosen.reduce((sum, file) => sum + Number(file.size_bytes || 0), 0);
    panel.innerHTML = `
      <div class="sherlock-file-selection__title">Export Folder</div>
      <div class="sherlock-file-option" style="align-items:flex-start;">
        <span>${escapeHtml(caseId)}-export-folder</span>
        <em>${chosen.length} file(s) · ${formatBytes(totalBytes)} · ready to download</em>
      </div>
      ${chosen.map((file, index) => `
        <div class="sherlock-file-option">
          <span>${String(index + 1).padStart(2, '0')} · ${escapeHtml(file.name || file.evidence_id)}</span>
          <em>${escapeHtml(file.file_type || 'file')} · ${formatBytes(file.size_bytes)} · ${escapeHtml(file.source_type || 'file')}</em>
        </div>
      `).join('') || '<div class="sherlock-file-option">Selected files are no longer available in the case.</div>'}
    `;
  } catch (error) {
    panel.innerHTML = `<span class="sherlock-report-panel__lock">Export folder load failed: ${escapeHtml(error.message || error)}</span>`;
  }
}

async function openStripeIfPaymentRequired(config, caseId, selected, panel) {
  const url = String(
    config.stripe_export_checkout_url ||
    config.report_payment_url ||
    config.checkout_url ||
    window.__SHERLOCK_STRIPE_EXPORT_URL__ ||
    window.__SHERLOCK_REPORT_PAYMENT_URL__ ||
    ''
  );
  if (!url) {
    if (panel) panel.innerHTML = '<span class="sherlock-report-panel__lock">Stripe checkout is not configured. Leave payment disabled for judging/demo export.</span>';
    return true;
  }

  localStorage.setItem(pendingExportKey(caseId), JSON.stringify({
    version: EXPORT_FOLDER_VERSION,
    case_id: caseId,
    selected_evidence_ids: selected,
    created_at: new Date().toISOString()
  }));

  if (panel) panel.textContent = 'EXPORTS: Opening Stripe checkout for this export folder…';
  window.location.assign(url);
  return true;
}

async function downloadExportFolder(caseId, selected, panel) {
  if (panel) panel.textContent = 'EXPORTS: Building export folder ZIP…';
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/exports/files`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Sherlock-Export-Unlocked': 'paid'
    },
    body: JSON.stringify({ selected_evidence_ids: selected })
  });
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = await response.json();
      detail = body.detail || body.error || detail;
    } catch (error) {}
    throw new Error(detail);
  }
  const blob = await response.blob();
  downloadBlob(`${caseId}-export-folder.zip`, blob);
  if (panel) panel.textContent = `EXPORTS: Export folder downloaded with ${selected.length} selected file(s).`;
}

async function exportFolder(event) {
  const button = event.target && event.target.closest ? event.target.closest('#sherlockExportFilesBtn') : null;
  if (!button) return;

  event.preventDefault();
  event.stopPropagation();
  event.stopImmediatePropagation();

  const panel = document.getElementById('sherlockReportPanel');
  const caseId = currentCaseId();
  const selected = committedIds(caseId);

  if (!caseId) {
    if (panel) panel.innerHTML = '<span class="sherlock-report-panel__lock">No active case. Upload evidence first.</span>';
    return;
  }
  if (!selected.length) {
    if (panel) panel.innerHTML = '<span class="sherlock-report-panel__lock">No export folder. Select files in Explorer and commit them first.</span>';
    return;
  }

  try {
    const config = await exportConfig();
    if (config.export_payment_required === true) {
      const opened = await openStripeIfPaymentRequired(config, caseId, selected, panel);
      if (opened) return;
    }
    await downloadExportFolder(caseId, selected, panel);
  } catch (error) {
    if (panel) panel.innerHTML = `<span class="sherlock-report-panel__lock">Folder export failed: ${escapeHtml(error.message || error)}</span>`;
  }
}

function observeExplorer() {
  wireExplorer();
  if (explorerObserverStarted) return;
  explorerObserverStarted = true;
  const observer = new MutationObserver(() => wireExplorer());
  observer.observe(document.documentElement, { childList: true, subtree: true });
}

function observeExports() {
  if (exportObserverStarted) return;
  exportObserverStarted = true;
  const observer = new MutationObserver(() => {
    const root = document.querySelector('.sherlock-chambers');
    if (!root) {
      renderedExportsRoot = null;
      return;
    }
    if (root === renderedExportsRoot) return;
    renderedExportsRoot = root;
    renderExportFolder();
  });
  observer.observe(document.body, { childList: true, subtree: true });
  const root = document.querySelector('.sherlock-chambers');
  if (root) {
    renderedExportsRoot = root;
    renderExportFolder();
  }
}

function boot() {
  patchFetch();
  bindUploadInputs();
  observeExplorer();
  observeExports();
  document.addEventListener('click', exportFolder, true);

  const bindObserver = new MutationObserver(() => {
    bindUploadInputs();
    wireExplorer();
  });
  bindObserver.observe(document.documentElement, { childList: true, subtree: true });
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', boot, { once: true });
} else {
  boot();
}
