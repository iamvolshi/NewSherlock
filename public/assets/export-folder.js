const FOLDER_VERSION = 'export-folder-stripe-001';

function currentCaseId() {
  return localStorage.getItem('activeCaseId') || '';
}

function selectionKey(caseId = currentCaseId()) {
  return `sherlock_file_export_selection:${caseId || 'none'}`;
}

function pendingKey(caseId = currentCaseId()) {
  return `sherlock_pending_export_folder:${caseId || 'none'}`;
}

function unlockedKey(caseId = currentCaseId()) {
  return `sherlock_report_export_unlocked:${caseId || 'none'}`;
}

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

function committedIds(caseId = currentCaseId()) {
  try {
    const parsed = JSON.parse(localStorage.getItem(selectionKey(caseId)) || '[]');
    return Array.isArray(parsed) ? Array.from(new Set(parsed.filter(Boolean))) : [];
  } catch (error) {
    return [];
  }
}

async function caseFiles(caseId) {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/files`, { cache: 'no-store' });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const payload = await response.json();
  return Array.isArray(payload.files) ? payload.files : [];
}

async function checkoutUrl() {
  const globalUrl = window.__SHERLOCK_STRIPE_EXPORT_URL__ || window.__SHERLOCK_REPORT_PAYMENT_URL__ || '';
  if (globalUrl) return String(globalUrl);
  try {
    const response = await fetch('/api/config', { cache: 'no-store' });
    if (!response.ok) return '';
    const payload = await response.json();
    return String(
      payload.stripe_export_checkout_url ||
      payload.report_payment_url ||
      payload.checkout_url ||
      ''
    );
  } catch (error) {
    return '';
  }
}

function markStripeReturn() {
  const params = new URLSearchParams(window.location.search || '');
  const paid = params.get('stripe_export') === 'paid' || params.get('export') === 'paid' || params.get('paid') === '1' || params.get('checkout') === 'success';
  if (!paid) return;
  const caseId = currentCaseId();
  if (!caseId) return;
  localStorage.setItem(unlockedKey(caseId), 'paid');
}

async function renderExportFolder() {
  const root = document.querySelector('.sherlock-chambers');
  if (!root) return;

  const exportButton = document.getElementById('sherlockExportFilesBtn');
  if (exportButton) exportButton.textContent = 'Export Folder';

  const copy = root.querySelector('.sherlock-workspace-view__copy');
  if (copy) copy.textContent = 'Committed selections become an export folder. Folder export opens Stripe checkout before download.';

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
        <span>📁 ${escapeHtml(caseId)}-export-folder</span>
        <em>${chosen.length} file(s) · ${formatBytes(totalBytes)} · Stripe checkout required</em>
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

async function openStripeForFolder(event) {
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

  const url = await checkoutUrl();
  if (!url) {
    if (panel) panel.innerHTML = '<span class="sherlock-report-panel__lock">Stripe checkout is not configured. Set STRIPE_EXPORT_CHECKOUT_URL on the SHERLOCK backend.</span>';
    return;
  }

  localStorage.setItem(pendingKey(caseId), JSON.stringify({
    version: FOLDER_VERSION,
    case_id: caseId,
    selected_evidence_ids: selected,
    created_at: new Date().toISOString()
  }));

  if (panel) panel.textContent = 'EXPORTS: Opening Stripe checkout for this export folder…';
  window.location.assign(url);
}

function observeExports() {
  const observer = new MutationObserver(() => {
    if (document.querySelector('.sherlock-chambers')) renderExportFolder();
  });
  observer.observe(document.body, { childList: true, subtree: true });
  renderExportFolder();
}

function boot() {
  markStripeReturn();
  document.addEventListener('click', openStripeForFolder, true);
  observeExports();
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', boot, { once: true });
} else {
  boot();
}
