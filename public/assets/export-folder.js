const FOLDER_VERSION = 'export-folder-judging-demo-001';

let renderedExportsRoot = null;

function currentCaseId() {
  return localStorage.getItem('activeCaseId') || '';
}

function selectionKey(caseId = currentCaseId()) {
  return `sherlock_file_export_selection:${caseId || 'none'}`;
}

function pendingKey(caseId = currentCaseId()) {
  return `sherlock_pending_export_folder:${caseId || 'none'}`;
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

async function exportConfig() {
  try {
    const response = await fetch('/api/config', { cache: 'no-store' });
    if (!response.ok) return { export_payment_required: false };
    return await response.json();
  } catch (error) {
    return { export_payment_required: false };
  }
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
        <span>📁 ${escapeHtml(caseId)}-export-folder</span>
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

  localStorage.setItem(pendingKey(caseId), JSON.stringify({
    version: FOLDER_VERSION,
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

function observeExports() {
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
  document.addEventListener('click', exportFolder, true);
  observeExports();
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', boot, { once: true });
} else {
  boot();
}
