const METER_ID = 'sherlockExplorerActivityMeter';
const STYLE_ID = 'sherlockExplorerActivityMeterStyle';

let fetchPatched = false;
let observerStarted = false;
let pulseTimer = null;
let pulseValue = 0;
let pendingExplorerRequests = 0;
let autoRunToken = 0;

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

function startExplorerWork(detail = 'Building CHRONOS/TEMPUS and loading case files…') {
  stopPulse();
  pulseValue = Math.max(pulseValue, 8);
  setMeter('BUILDING', pulseValue, detail);
  pulseTimer = setInterval(() => {
    pulseValue = Math.min(92, pulseValue + Math.max(1, Math.round((94 - pulseValue) * 0.08)));
    setMeter('BUILDING', pulseValue, detail);
  }, 350);
}

function completeExplorerWork() {
  stopPulse();
  pulseValue = 100;
  setMeter('READY', 100, 'CHRONOS/TEMPUS built. File explorer is ready.');
}

function failExplorerWork(detail) {
  stopPulse();
  pulseValue = 100;
  setMeter('FAILED', 100, detail || 'Explorer build failed.');
}

function isExplorerVisible() {
  return !!document.getElementById('sherlockChronosPanel') && !!document.getElementById('sherlockFileSelectionPanel');
}

function patchFetch() {
  if (fetchPatched || typeof window.fetch !== 'function') return;
  fetchPatched = true;
  const nativeFetch = window.fetch.bind(window);
  window.fetch = async (...args) => {
    const [input, init = {}] = args;
    const url = typeof input === 'string' ? input : (input && input.url) || '';
    const method = String(init.method || (input && input.method) || 'GET').toUpperCase();
    const isExplorerRequest = isExplorerVisible()
      && (/\/api\/cases\/[^/]+\/report(?:$|[?#])/.test(url) || /\/api\/cases\/[^/]+\/files(?:$|[?#])/.test(url))
      && (method === 'GET' || method === 'POST');

    if (!isExplorerRequest) return nativeFetch(...args);

    pendingExplorerRequests += 1;
    startExplorerWork(/\/report(?:$|[?#])/.test(url) ? 'Building CHRONOS/TEMPUS from report service…' : 'Loading case file index…');
    try {
      const response = await nativeFetch(...args);
      if (!response.ok) failExplorerWork(`Explorer request failed with HTTP ${response.status}.`);
      return response;
    } catch (error) {
      failExplorerWork(`Explorer request failed: ${error?.message || error}`);
      throw error;
    } finally {
      pendingExplorerRequests = Math.max(0, pendingExplorerRequests - 1);
      if (pendingExplorerRequests === 0) {
        setTimeout(() => {
          if (pendingExplorerRequests === 0 && isExplorerVisible()) completeExplorerWork();
        }, 200);
      }
    }
  };
}

function wireExplorer() {
  const buildBtn = document.getElementById('sherlockBuildChronosBtn');
  const loadBtn = document.getElementById('sherlockRefreshFilesBtn');
  const panel = document.getElementById('sherlockChronosPanel');
  if (!buildBtn || !loadBtn || !panel) return;
  if (buildBtn.dataset.autoChronosBound === '1') return;
  buildBtn.dataset.autoChronosBound = '1';

  buildBtn.style.display = 'none';
  loadBtn.textContent = 'Refresh Files';
  panel.textContent = 'EXPLORER: Building CHRONOS/TEMPUS automatically…';
  ensureMeter();
  setMeter('QUEUED', 4, 'CHRONOS/TEMPUS build queued.');

  loadBtn.addEventListener('click', () => startExplorerWork('Refreshing CHRONOS/TEMPUS and case files…'), true);

  const token = ++autoRunToken;
  setTimeout(() => {
    if (token !== autoRunToken) return;
    if (!document.body.contains(buildBtn)) return;
    startExplorerWork('Building CHRONOS/TEMPUS and loading case files…');
    buildBtn.click();
  }, 80);
}

function boot() {
  patchFetch();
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
