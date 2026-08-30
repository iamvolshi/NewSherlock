const METER_ID = 'sherlockUploadMeter';
const STYLE_ID = 'sherlockUploadMeterStyle';

let fetchPatched = false;
let bound = false;
let pulseTimer = null;
let pulseValue = 0;
let lastFiles = [];
let scrollLockedForUpload = false;

function formatBytes(bytes) {
  const n = Number(bytes || 0);
  if (!Number.isFinite(n) || n <= 0) return '0 B';
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

function ensureStyle() {
  if (document.getElementById(STYLE_ID)) return;
  const style = document.createElement('style');
  style.id = STYLE_ID;
  style.textContent = `
    .sherlock-upload-meter {
      margin-top: 14px;
      border: 1px solid rgba(217, 164, 65, 0.28);
      background: rgba(5, 12, 18, 0.74);
      border-radius: 14px;
      padding: 12px;
      box-shadow: inset 0 0 0 1px rgba(130, 210, 255, 0.06);
      scroll-margin-top: 120px;
      scroll-margin-bottom: 160px;
    }
    .sherlock-upload-meter[hidden] { display: none; }
    .sherlock-upload-meter__row {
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
    .sherlock-upload-meter__state { color: #e9a35a; }
    .sherlock-upload-meter__percent { color: rgba(232, 245, 255, 0.82); }
    .sherlock-upload-meter__track {
      height: 8px;
      overflow: hidden;
      border-radius: 999px;
      background: rgba(232, 245, 255, 0.10);
    }
    .sherlock-upload-meter__bar {
      height: 100%;
      width: 0%;
      border-radius: inherit;
      background: linear-gradient(90deg, rgba(80, 198, 255, 0.55), rgba(233, 163, 90, 0.95));
      transition: width 180ms ease;
    }
    .sherlock-upload-meter__detail {
      margin-top: 8px;
      color: rgba(232, 245, 255, 0.68);
      font-size: 12px;
      line-height: 1.45;
    }
    .sherlock-upload-meter.is-failed {
      border-color: rgba(255, 90, 90, 0.5);
    }
    .sherlock-upload-meter.is-complete {
      border-color: rgba(80, 198, 255, 0.44);
    }
  `;
  document.head.appendChild(style);
}

function ensureMeter() {
  ensureStyle();
  const dropZone = document.getElementById('dropZone');
  if (!dropZone) return null;
  let meter = document.getElementById(METER_ID);
  if (!meter) {
    meter = document.createElement('div');
    meter.id = METER_ID;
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

function scrollToUploadMeter() {
  if (scrollLockedForUpload) return;
  const meter = ensureMeter();
  if (!meter) return;
  scrollLockedForUpload = true;
  requestAnimationFrame(() => {
    meter.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
  });
}

function fileSummary(files) {
  const list = Array.from(files || []);
  if (!list.length) return 'No files selected.';
  const total = list.reduce((sum, file) => sum + Number(file.size || 0), 0);
  const names = list.slice(0, 2).map((file) => file.name).join(', ');
  const extra = list.length > 2 ? ` + ${list.length - 2} more` : '';
  return `${list.length} file(s) · ${formatBytes(total)} · ${names}${extra}`;
}

function setMeter(state, percent, detail) {
  const meter = ensureMeter();
  if (!meter) return;
  const safePercent = Math.max(0, Math.min(100, Math.round(Number(percent || 0))));
  meter.hidden = false;
  meter.classList.toggle('is-complete', state === 'REGISTERED');
  meter.classList.toggle('is-failed', state === 'FAILED');
  const stateEl = meter.querySelector('[data-upload-state]');
  const pctEl = meter.querySelector('[data-upload-percent]');
  const barEl = meter.querySelector('[data-upload-bar]');
  const detailEl = meter.querySelector('[data-upload-detail]');
  if (stateEl) stateEl.textContent = state;
  if (pctEl) pctEl.textContent = `${safePercent}%`;
  if (barEl) barEl.style.width = `${safePercent}%`;
  if (detailEl) detailEl.textContent = detail || '';
}

function stopPulse() {
  if (pulseTimer) clearInterval(pulseTimer);
  pulseTimer = null;
}

function startPulse(files) {
  stopPulse();
  scrollLockedForUpload = false;
  pulseValue = 12;
  const detail = fileSummary(files && files.length ? files : lastFiles);
  setMeter('UPLOADING', pulseValue, `Sending evidence to SHERLOCK… ${detail}`);
  scrollToUploadMeter();
  pulseTimer = setInterval(() => {
    pulseValue = Math.min(88, pulseValue + Math.max(1, Math.round((90 - pulseValue) * 0.08)));
    setMeter('UPLOADING', pulseValue, `Sending evidence to SHERLOCK… ${detail}`);
  }, 400);
}

function rememberFiles(files, source = 'selected') {
  const list = Array.from(files || []);
  if (!list.length) return;
  lastFiles = list;
  scrollLockedForUpload = false;
  setMeter('QUEUED', 4, `${source.toUpperCase()}: ${fileSummary(list)}`);
  scrollToUploadMeter();
}

function patchFetch() {
  if (fetchPatched || typeof window.fetch !== 'function') return;
  fetchPatched = true;
  const nativeFetch = window.fetch.bind(window);
  window.fetch = async (...args) => {
    const [input, init = {}] = args;
    const url = typeof input === 'string' ? input : (input && input.url) || '';
    const method = String(init.method || (input && input.method) || 'GET').toUpperCase();
    const isEvidenceUpload = method === 'POST' && /\/api\/cases\/[^/]+\/evidence(?:$|[?#])/.test(url);
    if (!isEvidenceUpload) return nativeFetch(...args);

    startPulse(lastFiles);
    try {
      const response = await nativeFetch(...args);
      stopPulse();
      if (response.ok) {
        setMeter('REGISTERED', 100, 'Evidence upload complete. SHERLOCK is ready to build the case manifest.');
      } else {
        setMeter('FAILED', 100, `Upload failed with HTTP ${response.status}.`);
      }
      return response;
    } catch (error) {
      stopPulse();
      setMeter('FAILED', 100, `Upload failed: ${error?.message || error}`);
      throw error;
    }
  };
}

function bindInputs() {
  if (bound) return;
  const dropZone = document.getElementById('dropZone');
  const fileInput = document.getElementById('fileInput');
  if (!dropZone || !fileInput) return;
  bound = true;
  ensureMeter();

  dropZone.addEventListener('dragenter', () => setMeter('READY', 0, 'Drop files to begin upload.'), true);
  dropZone.addEventListener('drop', (event) => {
    const files = event.dataTransfer?.files;
    rememberFiles(files, 'dropped');
  }, true);
  fileInput.addEventListener('change', () => {
    rememberFiles(fileInput.files, 'selected');
  }, true);
}

function boot() {
  patchFetch();
  bindInputs();
  const observer = new MutationObserver(() => bindInputs());
  observer.observe(document.documentElement, { childList: true, subtree: true });
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', boot, { once: true });
} else {
  boot();
}
