// Upload meter: progress surface for the landing intake, fresh-upload
// isolation, and pulse timer.

import { state } from './state.js';
import { formatBytes } from './utils.js';

// Fresh landing-page uploads start a new SHERLOCK case: a drop/select re-arms a
// short window during which any pre-existing active case id (for example one
// left in localStorage by a previous visit) is discarded before the upload
// begins, instead of silently appending to it.
const FRESH_UPLOAD_WINDOW_MS = 8000;

export function markFreshUpload() { state.freshUploadUntil = Date.now() + FRESH_UPLOAD_WINDOW_MS; }
export function isFreshUploadActive() { return Date.now() < state.freshUploadUntil; }

// ---- Upload meter DOM ----
const UPLOAD_STYLE_ID = 'sherlockUploadMeterStyle';
const UPLOAD_METER_ID = 'sherlockUploadMeter';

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

export function setUploadMeter(state_, percent, detail) {
  const meter = ensureUploadMeter();
  if (!meter) return;
  const safePercent = Math.max(0, Math.min(100, Math.round(Number(percent || 0))));
  meter.hidden = false;
  meter.classList.toggle('is-complete', state_ === 'REGISTERED');
  meter.classList.toggle('is-failed', state_ === 'FAILED');
  meter.querySelector('[data-upload-state]')?.replaceChildren(document.createTextNode(state_));
  meter.querySelector('[data-upload-percent]')?.replaceChildren(document.createTextNode(`${safePercent}%`));
  const bar = meter.querySelector('[data-upload-bar]');
  if (bar) bar.style.width = `${safePercent}%`;
  meter.querySelector('[data-upload-detail]')?.replaceChildren(document.createTextNode(detail || ''));
}

function scrollToUploadMeter() {
  if (state.uploadScrollLocked) return;
  const meter = ensureUploadMeter();
  if (!meter) return;
  state.uploadScrollLocked = true;
  requestAnimationFrame(() => meter.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' }));
}

export function fileSummary(files) {
  const list = Array.from(files || []);
  if (!list.length) return 'No files selected.';
  const total = list.reduce((sum, file) => sum + Number(file.size || 0), 0);
  const names = list.slice(0, 2).map((file) => file.name).join(', ');
  const extra = list.length > 2 ? ` + ${list.length - 2} more` : '';
  return `${list.length} file(s) · ${formatBytes(total)} · ${names}${extra}`;
}

export function stopUploadPulse() {
  if (state.uploadPulseTimer) clearInterval(state.uploadPulseTimer);
  state.uploadPulseTimer = null;
}

export function startUploadPulse() {
  stopUploadPulse();
  state.uploadScrollLocked = false;
  state.uploadPulseValue = 12;
  const detail = fileSummary(state.lastFiles);
  setUploadMeter('UPLOADING', state.uploadPulseValue, `Sending evidence to SHERLOCK… ${detail}`);
  scrollToUploadMeter();
  state.uploadPulseTimer = setInterval(() => {
    state.uploadPulseValue = Math.min(88, state.uploadPulseValue + Math.max(1, Math.round((90 - state.uploadPulseValue) * 0.08)));
    setUploadMeter('UPLOADING', state.uploadPulseValue, `Sending evidence to SHERLOCK… ${detail}`);
  }, 400);
}

export function rememberFiles(files, source = 'selected') {
  const list = Array.from(files || []);
  if (!list.length) return;
  state.lastFiles = list;
  state.uploadScrollLocked = false;
  markFreshUpload();
  setUploadMeter('QUEUED', 4, `${source.toUpperCase()}: ${fileSummary(list)}`);
  scrollToUploadMeter();
}
