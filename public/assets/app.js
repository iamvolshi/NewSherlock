import { auth, googleProvider } from "./firebase.js";
import { signInWithPopup, signOut, onAuthStateChanged } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-auth.js";

const API = '';
const REPORT_PAYMENT_URL = window.__SHERLOCK_REPORT_PAYMENT_URL__ || '';

let activeCaseId = localStorage.getItem('activeCaseId') || '';
let stagedFiles = [];
let caseState = { status: activeCaseId ? 'ready' : 'idle', id: activeCaseId || null, error: null };
let investigationRun = 0;
let boardStarted = false;
let reportCache = { caseId: '', payload: null };
let manifestCache = { caseId: '', payload: null };
let fileCache = { caseId: '', payload: null };
let timelineGeneration = 0;
let clientSession = 0;
let explorerSelection = new Set();

const escapeHtml = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

const circuitBreaker = {
  failures: 0,
  trippedUntil: 0,
  threshold: 3,
  cooldownMs: 30000,
  trip() { this.failures = 0; this.trippedUntil = Date.now() + this.cooldownMs; },
  isTripped() { return Date.now() < this.trippedUntil; }
};

// Service failure envelope. Deliberately NOT an epistemic answer: `status`
// stays null because the evidence was never evaluated — only the service
// state is reported. The UI must never combine this with "not enough
// evidence" wording; those are different states.
const degradedEnvelope = (detail, state = 'unavailable') => ({
  ok: false,
  service_state: state,
  question: '',
  status: null,
  answer: '',
  supporting_refs: [],
  claims: [],
  provenance: { available: false, reason: 'service_failure' },
  error: detail
});

// Every case-scoped request carries the verified Firebase bearer token when a
// user is signed in. The backend never trusts a client-supplied identity;
// without a token these endpoints return 401 and the UI asks the user to sign
// in.
async function authHeaders(extra = {}) {
  const headers = { ...extra };
  try {
    const user = auth.currentUser;
    if (user) headers['Authorization'] = `Bearer ${await user.getIdToken()}`;
  } catch (e) { /* proceed unauthenticated; the backend answers 401 */ }
  return headers;
}

async function api(path, opts = {}) {
  const deadlineMs = opts.timeoutMs !== undefined ? opts.timeoutMs : 10000;
  const isAsk = path.endsWith('/ask');
  if (isAsk && circuitBreaker.isTripped()) return degradedEnvelope('circuit breaker open');

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), deadlineMs);
  try {
    const r = await fetch(`${API}${path}`, {
      ...opts,
      signal: controller.signal,
      headers: await authHeaders({ 'Content-Type': 'application/json', ...(opts.headers || {}) })
    });
    let j = {};
    try { j = await r.json(); } catch (e) {}
    if (!r.ok) {
      if (r.status >= 500) {
        if (isAsk) {
          circuitBreaker.failures += 1;
          if (circuitBreaker.failures >= circuitBreaker.threshold) circuitBreaker.trip();
        }
        return { ok: false, service_state: 'unavailable', ...j };
      }
      const clientErr = new Error(j.error || j.detail || `HTTP ${r.status}`);
      clientErr.status = r.status;
      throw clientErr;
    }
    if (isAsk && circuitBreaker.failures > 0) circuitBreaker.failures = 0;
    return j;
  } catch (e) {
    const aborted = e.name === 'AbortError';
    if (isAsk) {
      if (!aborted && typeof e.status === 'number' && e.status >= 400 && e.status < 500) {
        // A rejected request is a service/client state, never an evidence verdict.
        // 401 is authentication state, which stays its own axis entirely.
        const detail = e.message || `HTTP ${e.status}`;
        const state = e.status === 401 ? 'auth_required' : 'client_error';
        return { ok: false, service_state: state, status: null, answer: '', supporting_refs: [], claims: [], provenance: { available: false, reason: state }, error: detail };
      }
      const detail = aborted ? 'request timed out' : (e.message || String(e));
      circuitBreaker.failures += 1;
      if (circuitBreaker.failures >= circuitBreaker.threshold) circuitBreaker.trip();
      return degradedEnvelope(detail, aborted ? 'timed_out' : 'unavailable');
    }
    throw e;
  } finally {
    clearTimeout(timer);
  }
}

function setActiveCaseId(caseId) {
  if (!caseId) return;
  activeCaseId = caseId;
  localStorage.setItem('activeCaseId', activeCaseId);
  caseState.status = 'ready';
  caseState.id = activeCaseId;
  caseState.error = null;
  updateCaseLabel();
}

function makeCaseName() {
  const stamp = new Date().toISOString().replace(/[-:.TZ]/g, '').slice(0, 14);
  const rand = Math.random().toString(36).slice(2, 8);
  return `sherlock-demo-${stamp}-${rand}`;
}

async function ensureCase() {
  const session = clientSession;
  if (activeCaseId) {
    try {
      const snap = await api(`/api/cases/${encodeURIComponent(activeCaseId)}`);
      if (session !== clientSession) return null;
      if (snap && typeof snap.evidence_count === 'number') caseEvidenceCount = snap.evidence_count;
      return activeCaseId;
    } catch (e) {
      if (session !== clientSession) return null;
      activeCaseId = '';
      localStorage.removeItem('activeCaseId');
      caseEvidenceCount = 0;
      caseState = { status: 'idle', id: null, error: null };
    }
  }

  let lastErr;
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const j = await api('/api/cases', { method: 'POST', body: JSON.stringify({ name: makeCaseName() }) });
      if (session !== clientSession) return null;
      const createdId = j && (j.case_id || j.id);
      if (!createdId) throw new Error('Case creation returned no case id');
      setActiveCaseId(createdId);
      caseEvidenceCount = 0;
      return activeCaseId;
    } catch (e) {
      if (session !== clientSession) return null;
      lastErr = e;
    }
  }
  throw lastErr;
}

function updateCaseLabel() {
  const el = document.getElementById('caseLabel');
  if (el) el.textContent = activeCaseId ? `CASE: ${activeCaseId}` : 'CASE: NO ACTIVE CASE';
}

function delay(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

// Fresh landing-page uploads start a new SHERLOCK case: a drop/select re-arms a
// short window during which any pre-existing active case id (for example one
// left in localStorage by a previous visit) is discarded before the upload
// begins, instead of silently appending to it.
const FRESH_UPLOAD_WINDOW_MS = 8000;
let freshUploadUntil = 0;
function markFreshUpload() { freshUploadUntil = Date.now() + FRESH_UPLOAD_WINDOW_MS; }
function isFreshUploadActive() { return Date.now() < freshUploadUntil; }

// ---- Upload meter (progress surface for the landing intake) ----
const UPLOAD_STYLE_ID = 'sherlockUploadMeterStyle';
const UPLOAD_METER_ID = 'sherlockUploadMeter';
let uploadPulseTimer = null;
let uploadPulseValue = 0;
let uploadScrollLocked = false;
let lastFiles = [];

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

function startUploadPulse() {
  stopUploadPulse();
  uploadScrollLocked = false;
  uploadPulseValue = 12;
  const detail = fileSummary(lastFiles);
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

async function handleFiles(files) {
  const incoming = Array.from(files || []);
  if (!incoming.length) return;
  const session = clientSession;

  for (const f of incoming) stagedFiles.push(f);
  if (isFreshUploadActive() && activeCaseId) {
    // A fresh landing upload never appends to a case left over from an
    // earlier visit; it starts a new case.
    activeCaseId = '';
    localStorage.removeItem('activeCaseId');
    caseEvidenceCount = 0;
    caseState = { status: 'idle', id: null, error: null };
  }
  caseState.status = activeCaseId ? 'ready' : 'pending';
  caseState.id = activeCaseId || null;
  caseState.error = null;
  renderWorkspaceModalState();

  try {
    const caseId = await ensureCase();
    if (session !== clientSession || !caseId) return;
    const fd = new FormData();
    for (const f of incoming) fd.append('files', f);
    startUploadPulse();
    const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/evidence`, {
      method: 'POST',
      body: fd,
      headers: await authHeaders()
    });
    stopUploadPulse();
    if (!response.ok) {
      setUploadMeter('FAILED', 100, `Upload failed with HTTP ${response.status}.`);
      let body = {};
      try { body = await response.json(); } catch (e) {}
      throw new Error(body.error || body.detail || `HTTP ${response.status}`);
    }
    setUploadMeter('REGISTERED', 100, 'Evidence upload complete. SHERLOCK is ready to build the case manifest.');
    let uploadResult = {};
    try { uploadResult = await response.json(); } catch (e) {}
    if (session !== clientSession) return;
    if (typeof uploadResult?.manifest?.evidence_count === 'number') caseEvidenceCount = uploadResult.manifest.evidence_count;
    const incomingSet = new Set(incoming);
    stagedFiles = stagedFiles.filter((f) => !incomingSet.has(f));
    caseState.status = 'ready';
    caseState.id = caseId;
    caseState.error = null;
    reportCache = { caseId: '', payload: null };
    manifestCache = { caseId: '', payload: null };
    fileCache = { caseId: '', payload: null };
    clearCommittedExportSelection(caseId);
    renderWorkspaceModalState();
    stageTimeline([
      { label: 'CASE CREATED', value: caseId },
      { label: 'EVIDENCE RECEIVED', value: `${incoming.length} file(s)` },
      { label: 'EVIDENCE REGISTERED', value: incoming[0]?.name || 'file' },
      { label: 'MANIFEST BUILT', value: 'case manifest available' }
    ]);
    } catch (err) {
    if (session !== clientSession) return;
    stopUploadPulse();
    setUploadMeter('FAILED', 100, `Upload failed: ${err?.message || err}`);
    caseState.status = 'failed';
    // Auth failure stays auth failure — never an evidence or service message.
    caseState.error = err?.status === 401
      ? 'Sign in with Google to create and work a case.'
      : (err?.message || 'Case creation failed. Files remain staged locally.');
    renderWorkspaceModalState();
  }
}

function stageTimeline(rows) {
  const tl = document.getElementById('timeline');
  if (!tl) return;
  const generation = ++timelineGeneration;
  tl.classList.add('show');
  tl.innerHTML = '';
  rows.forEach((r, i) => {
    setTimeout(() => {
      if (generation !== timelineGeneration || !document.body.contains(tl)) return;
      const div = document.createElement('div');
      div.className = 'timeline-row fade-in';
      const esc = escapeHtml(r.value);
      div.innerHTML = `<span>${escapeHtml(r.label)}</span><span>${esc}</span>`;
      if (r.label === 'CASE CREATED') {
        // The case id is stored as element data, never interpolated into an
        // inline handler: evidence-derived values must not become executable
        // JavaScript source.
        const copy = document.createElement('button');
        copy.type = 'button';
        copy.className = 'copy-btn';
        copy.title = 'Copy case_id';
        copy.textContent = '⏎';
        copy.dataset.copyValue = String(r.value);
        copy.addEventListener('click', () => navigator.clipboard.writeText(copy.dataset.copyValue || ''));
        div.lastElementChild?.appendChild(copy);
      }
      tl.appendChild(div);
    }, i * 180);
  });
}

const BOARD_CARDS = [
  ['CONVERSATION', 'Meeting notes', 'A decision remembered by context.'],
  ['IMAGE', 'Whiteboard photo', 'A visual artifact from the work trail.'],
  ['DOCUMENT', 'Planning draft', 'A document connected to the decision.'],
  ['RESEARCH', 'Thread summary', 'What the archive can support.'],
  ['NOTE', 'Fragment', 'A partial memory to reconstruct from evidence.'],
  ['FILE', 'Workspace export', 'Provided material staged for recovery.']
];

const HERO = `
<header class="topbar">
  <div class="brand">SHERLOCK <span class="brand__sub">Find Your Work</span></div>
  <div class="actions"><button id="signInGoogleBtn" class="btn-dark">G Sign in with Google</button><button id="openWorkspaceBtn" class="btn-cyan">Workspace</button><span id="user-menu" class="user-menu" hidden></span></div>
</header>
<section class="hero" id="top">
  <div class="hero__left">
    <p class="eyebrow"><span class="eyebrow__dot"></span>ARCHEPERSONA &nbsp;//&nbsp; WORKSPACE RECOVERY SYSTEM</p>
    <h1 class="display hero__title">Find Your&nbsp;Work.</h1>
    <p class="lede">SHERLOCK reconstructs the history of your digital work so you can find the conversation, document, decision, idea, or piece of evidence you thought was gone.</p>
    <div class="hero__cta">
      <a class="btn btn--primary" href="#access">START RECOVERY</a>
      <a class="btn btn--ghost" href="#system">SEE HOW IT WORKS</a>
    </div>
    <div class="drop-section" id="file-intake">
      <div id="dropZone" class="drop-card">
        <div class="drop-inner"><strong>Drop your work here</strong><button type="button" id="dropZoneTrigger" class="drop-card__trigger" style="background:none;border:0;padding:0;color:inherit;font:inherit;cursor:pointer;text-decoration:underline;">or choose files</button><div class="pills">DOCUMENTS · EMAIL · IMAGES · AUDIO · ARCHIVES</div></div>
        <input id="fileInput" type="file" multiple hidden />
      </div>
      <button id="startInvestigationBtn" class="btn btn--primary" style="margin: 8px 0">Start Investigation</button>
      <p class="hint"><strong>Upload your files.</strong> SHERLOCK answers only from the evidence you provide.</p>
      <div id="timeline" data-timeline class="timeline"></div>
    </div>
  </div>
  <div class="board" id="board" aria-hidden="true">
    <div class="board__animation-container" id="animation">
      <div class="board__links-wrap">
        <svg class="board__links" id="links" preserveAspectRatio="none"></svg>
        <div class="board__axis-wrap"><div class="board__axis" id="axis"></div><div class="scrubber" id="scrubber"></div></div>
      </div>
      <div class="board__cards">
        ${BOARD_CARDS.map((card, i) => `<article class="card" id="card-${String.fromCharCode(97 + i)}" style="--x:${i % 2 ? 60 : 5}%;--y:${5 + i * 14}%"><span class="card__tag">${card[0]}</span><h4>${card[1]}</h4><p>${card[2]}</p></article>`).join('')}
      </div>
    </div>
  </div>
</section>`;

const PROBLEM = `
<section class="section problem" id="problem">
  <h2 class="section__title display">You don't lose the work.<br/>You lose the <em>path back to it.</em></h2>
  <p class="section__lead">What people actually remember:</p>
  <div class="fragments">
    <span class="fragment">“the conversation where we made the decision”</span>
    <span class="fragment">“that doc with the diagram”</span>
    <span class="fragment">“the message right after the meeting”</span>
    <span class="fragment">“whatever we decided about the launch”</span>
    <span class="fragment">“the file someone sent before they left”</span>
  </div>
  <div class="compare">
    <div class="compare__col"><h3>Traditional search</h3><p>Finds <em>matching words</em>. You still have to know what you called it, and where you put it.</p></div>
    <div class="compare__col compare__col--accent"><h3>SHERLOCK</h3><p><em>Reconstructs context</em>. It finds the conversation, the document, the decision — and shows how they connect.</p></div>
  </div>
</section>`;

const SYSTEM = `
<section class="section system" id="system">
  <h2 class="section__title display">SHERLOCK investigates your archive.</h2>
  <div class="rail">
    <div class="rail__labels">
      <input type="radio" name="stage" id="stage-1" checked/><label for="stage-1">INGEST</label>
      <input type="radio" name="stage" id="stage-2"/><label for="stage-2">INDEX</label>
      <input type="radio" name="stage" id="stage-3"/><label for="stage-3">RECONSTRUCT</label>
      <input type="radio" name="stage" id="stage-4"/><label for="stage-4">CONNECT</label>
      <input type="radio" name="stage" id="stage-5"/><label for="stage-5">RECOVER</label>
    </div>
    <div class="rail__panel" data-stage="1"><h4>INGEST</h4><p>SHERLOCK reads the raw material of your work — documents, email, chat, images, audio, and exports.</p><p class="note">The current case starts with evidence you provide.</p></div>
    <div class="rail__panel" data-stage="2"><h4>INDEX</h4><p>Every artifact is registered and referenceable. Sherlock records where each piece was supplied from.</p><p class="note">Evidence that cannot be referenced is not cited.</p></div>
    <div class="rail__panel" data-stage="3"><h4>RECONSTRUCT</h4><p>Answers are grounded in the case evidence, not guessed.</p><p class="note">If the evidence does not support an answer, Sherlock says so.</p></div>
    <div class="rail__panel" data-stage="4"><h4>CONNECT</h4><p>Related evidence can be linked explicitly.</p><p class="note">Each link records what it connects.</p></div>
    <div class="rail__panel" data-stage="5"><h4>RECOVER</h4><p>The case file is assembled from registered material.</p><p class="note">Recovery means getting the path back.</p></div>
  </div>
</section>`;

const RECOVERY = `
<section class="section recovery" id="recovery">
  <h2 class="section__title display">A recovery, start to finish.</h2>
  <div class="recovery__wrap">
    <div class="recovery__query" id="recoveryQuery"><span class="caret">▍</span></div>
    <div class="recovery__file"><div class="casefile"><div class="casefile__head">CASE FILE · <span class="casefile__ref">SHK-0479</span></div><div class="casefile__block"><span class="casefile__label">CASE HISTORY</span><p>Everything Sherlock did with the case, in order.</p></div><div class="casefile__block"><span class="casefile__label">EVIDENCE GROUNDING</span><p>Answers cite the registered evidence they rely on.</p></div><div class="casefile__block"><span class="casefile__label">RELATED EVIDENCE</span><p>Registered artifacts shown with the evidence they support.</p></div></div></div>
  </div>
</section>`;

const CAPABILITIES = `
<section class="section caps" id="capabilities"><h2 class="section__title display">Capabilities</h2><div class="grid"><div class="grid__item"><h4>Ask evidence-bound questions</h4><p>Answers link back to the registered evidence.</p></div><div class="grid__item"><h4>Trace each piece</h4><p>See where each registered artifact was supplied from.</p></div><div class="grid__item"><h4>Inspect case history</h4><p>Review every recorded case operation in order.</p></div><div class="grid__item"><h4>Recover context</h4><p>Get the path back to a decision, not just a file.</p></div></div></section>`;

const ARCHIVE = `
<section class="section archive" id="archive"><h2 class="section__title display">The archive</h2><p class="section__lead">What counts as evidence:</p><ul class="checklist"><li>Documents — specs, contracts, notes, drafts</li><li>Email — threads, forwards, attachments</li><li>Conversations — chat, calls, meetings</li><li>Images — whiteboards, screenshots, scans</li><li>Audio — recordings and transcripts</li><li>Files — exports, dumps, archives</li></ul></section>`;

const PRINCIPLES = `
<section class="section principles" id="principles"><h2 class="section__title display">Operating principles</h2><ol class="principles__list"><li><strong>Reconstruct, don't guess.</strong> Answers are bound to evidence.</li><li><strong>Verify, don't assert.</strong> A source that can't be traced isn't claimed.</li><li><strong>Connect, don't isolate.</strong> Evidence means more when it's linked.</li><li><strong>Recover, don't just retrieve.</strong> You get the path back, not a lone file.</li></ol></section>`;

const FAQ = `
<section class="section faq" id="faq"><h2 class="section__title display">FAQ</h2><div class="faq__item"><h4>Where does my data go?</h4><p>SHERLOCK works from evidence you provide to the current case.</p></div><div class="faq__item"><h4>What if I only half-remember something?</h4><p>Describe the fragment; SHERLOCK reconstructs only what the evidence can support.</p></div><div class="faq__item"><h4>Is this search?</h4><p>No. Search finds words. SHERLOCK grounds answers in the evidence and shows what supports them.</p></div></section>`;

const ACCESS = `
<section class="section access" id="access"><h2 class="section__title display">Start a recovery.</h2><p class="section__lead">Request access. We'll reach out with your reference.</p><form id="accessForm" class="access__form" novalidate><input type="email" id="accessEmail" class="field" required placeholder="you@work.com" autocomplete="email"/><textarea id="accessRecover" class="field" rows="3" placeholder="What are you trying to find? (optional)"></textarea><button type="submit" class="btn btn--primary">REQUEST ACCESS</button><p id="accessResult" class="access__result" role="status"></p></form></section>`;

const FOOTER = `
<footer class="foot"><div class="foot__row"><span>SHERLOCK</span><span id="caseLabel">${activeCaseId ? `CASE: ${activeCaseId}` : 'CASE: NO ACTIVE CASE'}</span><span class="foot__links"><a href="#system">How it works</a> <a href="#capabilities">Product</a> <a href="#access">Pricing</a> <a href="#faq">FAQ</a></span></div><div class="foot__meta">ARCHEPERSONA // WORKSPACE RECOVERY SYSTEM · Early access · Evidence-bound reconstruction · © ArchePersona</div></footer>`;

// No specialist names here: none of these lines imply execution. They state
// factual system state that is already true by the time the user reaches this
// point (evidence was registered during upload; the manifest exists; the
// reasoning path is wired). Backend proof, not timers, owns the facts.
const INVESTIGATION_STEPS = [
  { message: 'Evidence registered in the case.' },
  { message: 'Case manifest available.' },
  { message: 'Reasoning path ready — answers cite the registered evidence only.' }
];

function investigationModalHTML() {
  const nav = [
    { id: 'mission-control', label: 'MISSION CONTROL' },
    { id: 'pocket-watch', label: 'EXPLORER' },
    { id: 'chambers', label: 'EXPORTS' }
  ];
  const navHTML = nav.map(n => `<button type="button" class="investigation-nav__item" data-nav="${n.id}">${n.label}</button>`).join('');
  return `
<div class="investigation-modal" id="investigationModal">
  <button id="closeInvestigationModal" class="investigation-modal__close" aria-label="Close">✕</button>
  <div class="investigation-modal__ambient"></div>
  <div class="investigation-modal__content">
    <div class="investigation-nav">${navHTML}</div>
    <div class="investigation-terminal" id="investigationTerminal" style="overflow:hidden;display:flex;flex-direction:column;gap:14px;">
      <div class="investigation-agent-terminal" id="investigationAgentTerminal" style="flex:1 1 auto;min-height:0;overflow-y:auto;padding-right:8px;"></div>
    </div>
  </div>
</div>`;
}

function getTerminal() { return document.getElementById('investigationTerminal'); }
function getAgentTerminal() { return document.getElementById('investigationAgentTerminal') || getTerminal(); }

// Evidence state comes from actual case contents, never from the mere
// existence of a case id: Google sign-in may create or restore a case with
// zero evidence in it. An empty case must display as empty.
let caseEvidenceCount = 0;
function hasCaseEvidence() { return stagedFiles.length > 0 || caseEvidenceCount > 0; }

async function refreshCaseState() {
  if (!activeCaseId) { caseEvidenceCount = 0; return; }
  const session = clientSession;
  try {
    const snap = await api(`/api/cases/${encodeURIComponent(activeCaseId)}`);
    if (session !== clientSession) return;
    if (snap && typeof snap.evidence_count === 'number') caseEvidenceCount = snap.evidence_count;
  } catch (e) { /* keep the last known count; the modal renders from it */ }
}

function lineHTML(stamp, agent, label, message) {
  return `<div class="investigation-modal__line"><span class="investigation-modal__timestamp">${escapeHtml(stamp)}</span> <span class="agent--${escapeHtml(agent)} investigation-modal__agent-label">${escapeHtml(label)}</span><span class="investigation-modal__message">${escapeHtml(message)}</span></div>`;
}

function chatHTML() {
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

function ensureAgentPane() {
  const terminal = getTerminal();
  if (!terminal) return null;
  let agent = document.getElementById('investigationAgentTerminal');
  if (!agent) {
    agent = document.createElement('div');
    agent.className = 'investigation-agent-terminal';
    agent.id = 'investigationAgentTerminal';
    agent.style.cssText = 'flex:1 1 auto;min-height:0;overflow-y:auto;padding-right:8px;';
    terminal.prepend(agent);
  }
  return agent;
}

function workspaceView() {
  const terminal = getTerminal();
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

function showNativeWorkspace(visible) {
  const display = visible ? '' : 'none';
  const agent = document.getElementById('investigationAgentTerminal');
  const chat = document.getElementById('sherlockChat');
  if (agent) agent.style.display = display;
  if (chat) chat.style.display = display;
}

function showWorkspaceView(html) {
  const view = workspaceView();
  if (!view) return;
  view.innerHTML = html;
  view.hidden = false;
  view.scrollTop = 0;
}

function hideWorkspaceView() {
  const view = workspaceView();
  if (view) view.hidden = true;
}

function removeChat() {
  document.getElementById('sherlockChat')?.remove();
}

function ensureChat() {
  const terminal = getTerminal();
  if (!terminal) return null;
  let chat = document.getElementById('sherlockChat');
  if (!chat) {
    terminal.insertAdjacentHTML('beforeend', chatHTML());
    chat = document.getElementById('sherlockChat');
  }
  chat.style.display = '';
  wireChat();
  document.getElementById('sherlockInput')?.focus();
  return chat;
}

function renderWorkspaceModalState() {
  const terminal = getTerminal();
  if (!terminal) return;
  terminal.style.overflow = 'hidden';
  terminal.style.display = 'flex';
  terminal.style.flexDirection = 'column';
  terminal.style.gap = '14px';

  hideWorkspaceView();
  showNativeWorkspace(true);
  removeChat();
  const agent = ensureAgentPane();
  if (!agent) return;

  if (!hasCaseEvidence()) {
    agent.innerHTML = lineHTML('00:00', 'system', 'SYSTEM', 'Add files first to begin reconstruction.') +
      '<div class="investigation-modal__hint">Use the drop area on the start page, then return to Workspace.</div>' +
      '<button id="addFilesBtn" class="btn btn--primary" style="margin-top:12px">Add files</button>';
    document.getElementById('addFilesBtn')?.addEventListener('click', () => {
      closeInvestigationModal();
      const intake = document.getElementById('file-intake') || document.getElementById('dropZone') || document.getElementById('top');
      if (intake) intake.scrollIntoView({ behavior: 'smooth', block: 'center' });
    });
    return;
  }

  const evidenceLine = stagedFiles.length
    ? `EVIDENCE: ${stagedFiles.length} file(s) staged`
    : `EVIDENCE: ${caseEvidenceCount} registered in case`;
  const namesLine = stagedFiles.length
    ? lineHTML('00:00', 'system', 'SYSTEM', `FILES: ${stagedFiles.map(f => escapeHtml(f.name)).join(', ')}`)
    : '';
  const manifest = caseState.status === 'pending'
    ? 'pending'
    : (caseEvidenceCount > 0 || stagedFiles.length > 0 ? 'available' : 'empty — no evidence registered yet');
  let caseLine = `CASE: ${escapeHtml(activeCaseId || 'pending')}`;
  if (caseState.status === 'pending') caseLine += ' <span class="investigation-modal__pending">(creating case…)</span>';
  if (caseState.status === 'failed') caseLine += ` <span class="investigation-modal__error">(failed: ${escapeHtml(caseState.error)})</span>`;

  agent.innerHTML =
    lineHTML('00:00', 'system', 'SYSTEM', caseLine) +
    lineHTML('00:00', 'system', 'SYSTEM', evidenceLine) +
    namesLine +
    lineHTML('00:00', 'system', 'SYSTEM', `MANIFEST: ${manifest}`) +
    '<button id="startInvestigationFlowBtn" class="btn btn--primary" style="margin-top:12px">Start Investigation</button>';

  document.getElementById('startInvestigationFlowBtn')?.addEventListener('click', runInvestigationSequence);
}

function openInvestigationModal() {
  let modal = document.getElementById('investigationModal');
  if (!modal) {
    document.body.insertAdjacentHTML('beforeend', investigationModalHTML());
    modal = document.getElementById('investigationModal');
    wireInvestigation(modal);
  }
  modal.style.display = 'flex';
  document.body.style.overflow = 'hidden';
  renderWorkspaceModalState();
  // Evidence counts come from the case endpoint, not from local guesses.
  refreshCaseState().then(() => {
    const stillOpen = document.getElementById('investigationModal')?.style.display === 'flex';
    const sequenceStarted = !document.getElementById('startInvestigationFlowBtn') && hasCaseEvidence();
    if (stillOpen && !sequenceStarted) renderWorkspaceModalState();
  });
}

function closeInvestigationModal() {
  investigationRun += 1;
  const modal = document.getElementById('investigationModal');
  if (modal) modal.style.display = 'none';
  document.body.style.overflow = '';
  if (window.location.hash === '#workspace=ingestion') {
    history.replaceState('', document.title, window.location.pathname + window.location.search);
  }
}

function setActiveNav(mode) {
  const modal = document.getElementById('investigationModal');
  if (!modal) return;
  modal.querySelectorAll('.investigation-nav__item').forEach(item => {
    item.classList.toggle('active', (item.getAttribute('data-nav') || 'mission-control') === mode);
  });
}

function wireInvestigation(modal) {
  if (!modal || modal.dataset.bound === '1') return;
  modal.dataset.bound = '1';
  modal.querySelectorAll('.investigation-nav__item').forEach(item => item.addEventListener('click', () => {
    const mode = item.getAttribute('data-nav') || 'mission-control';
    setActiveNav(mode);
    if (mode === 'mission-control') renderWorkspaceModalState();
    if (mode === 'pocket-watch') renderExplorer();
    if (mode === 'chambers') renderReports();
  }));
  setActiveNav('mission-control');
  document.getElementById('closeInvestigationModal')?.addEventListener('click', closeInvestigationModal);
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closeInvestigationModal();
  });
}

async function runInvestigationSequence() {
  if (!hasCaseEvidence()) {
    renderWorkspaceModalState();
    return;
  }
  const agent = getAgentTerminal();
  if (!agent) return;
  const startBtn = document.getElementById('startInvestigationFlowBtn');
  if (startBtn) {
    startBtn.disabled = true;
    startBtn.style.display = 'none';
  }

  removeChat();
  const runId = ++investigationRun;
  const alive = () => runId === investigationRun;
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  for (let idx = 0; idx < INVESTIGATION_STEPS.length; idx++) {
    if (!alive()) return;
    agent.insertAdjacentHTML('beforeend', lineHTML('00:00', 'system', 'SYSTEM', INVESTIGATION_STEPS[idx].message));
    agent.scrollTop = agent.scrollHeight;
    if (!reduce) await delay(120);
  }

  if (!alive()) return;
  agent.insertAdjacentHTML('beforeend', lineHTML('00:00', 'system', 'SYSTEM', 'Investigation ready — ask what you want to find in this case\'s evidence.'));
  agent.scrollTop = agent.scrollHeight;
  const activeNav = document.querySelector('.investigation-nav__item.active')?.getAttribute('data-nav') || 'mission-control';
  if (activeNav !== 'mission-control') return;
  ensureChat();
}

function sendSherlockMessage() {
  const input = document.getElementById('sherlockInput');
  const messages = document.getElementById('sherlockMessages');
  if (!input || !messages) return;
  const text = input.value.trim();
  if (!text) return;

  const userLine = document.createElement('div');
  userLine.className = 'sherlock-chat__user';
  userLine.innerHTML = `<span>${escapeHtml(text)}</span>`;
  messages.appendChild(userLine);
  input.value = '';

  const loading = document.createElement('div');
  loading.className = 'sherlock-chat__msg';
  loading.textContent = 'SHERLOCK: Checking the current case evidence…';
  messages.appendChild(loading);
  messages.scrollTop = messages.scrollHeight;

  if (!activeCaseId) {
    loading.textContent = 'SHERLOCK: Add evidence to this case first, then ask me what to reconstruct.';
    return;
  }

  api(`/api/cases/${encodeURIComponent(activeCaseId)}/ask`, { method: 'POST', body: JSON.stringify({ question: text }), timeoutMs: 20000 })
    .then(j => {
      if (loading.parentNode) loading.parentNode.removeChild(loading);
      // Contract: service_state tells whether the reasoning service completed;
      // status (only meaningful when service_state === 'ok') is the epistemic
      // verdict — SUPPORTED, or NO_SUPPORT when the case evidence does not
      // support an answer. The two never collapse into each other.
      const serviceState = j && typeof j.service_state === 'string' ? j.service_state : 'unknown';
      const serviceOk = serviceState === 'ok';
      let answer = '';
      if (serviceState === 'auth_required') {
        answer = 'SHERLOCK: Sign in with Google to ask about this case.';
      } else if (!serviceOk) {
        answer = 'SHERLOCK: The evidence query service is temporarily unavailable. Try again in a moment.';
      } else if (j.status === 'NO_SUPPORT') {
        answer = 'SHERLOCK: I do not have enough evidence in this case to support an answer yet.';
      } else if (j.status === 'SUPPORTED' && j.answer) {
        answer = 'SHERLOCK: ' + j.answer;
      } else {
        answer = 'SHERLOCK: The evidence query service returned an unexpected response.';
      }

      const reply = document.createElement('div');
      reply.className = 'sherlock-chat__msg';
      let html = escapeHtml(answer);
      if (serviceOk) {
        const refs = (Array.isArray(j?.supporting_refs) && j.supporting_refs.length) ? j.supporting_refs : null;
        const prov = j?.provenance;
        html += refs
          ? '<div class="sherlock-chat__refs">Supporting evidence: ' + refs.map(escapeHtml).join(', ') + '</div>'
          : '<div class="sherlock-chat__refs">Evidence refs: none returned</div>';
        html += '<div class="sherlock-chat__refs">' + (prov && typeof prov === 'object' && prov.available === false ? 'Provenance: not available' : (prov ? 'Provenance: available' : 'Provenance: not available')) + '</div>';
      }
      reply.innerHTML = html;
      messages.appendChild(reply);
      messages.scrollTop = messages.scrollHeight;
    })
    .catch(() => {
      if (loading.parentNode) loading.parentNode.removeChild(loading);
      const reply = document.createElement('div');
      reply.className = 'sherlock-chat__msg';
      reply.textContent = 'SHERLOCK: The evidence query service is temporarily unavailable. Try again in a moment.';
      messages.appendChild(reply);
      messages.scrollTop = messages.scrollHeight;
    });
}

function wireChat() {
  const input = document.getElementById('sherlockInput');
  const sendBtn = document.getElementById('sherlockSendBtn');
  if (!input || input.dataset.bound) return;
  input.dataset.bound = '1';
  input.addEventListener('keydown', e => {
    if (e.key === 'Enter') {
      e.preventDefault();
      sendSherlockMessage();
    }
  });
  if (sendBtn) sendBtn.addEventListener('click', sendSherlockMessage);
}

async function fetchReport(force = false) {
  const caseId = activeCaseId;
  if (!caseId) throw new Error('No active case. Upload evidence first.');
  if (!force && reportCache.caseId === caseId && reportCache.payload) return reportCache.payload;
  const payload = await api(`/api/cases/${encodeURIComponent(caseId)}/report`, { method: 'POST', timeoutMs: 20000 });
  reportCache = { caseId, payload };
  return payload;
}

async function fetchManifest(force = false) {
  if (!activeCaseId) throw new Error('No active case. Upload evidence first.');
  if (!force && manifestCache.caseId === activeCaseId && manifestCache.payload) return manifestCache.payload;
  const payload = await api(`/api/cases/${encodeURIComponent(activeCaseId)}/manifest`, { method: 'GET', timeoutMs: 20000 });
  manifestCache = { caseId: activeCaseId, payload };
  return payload;
}

async function fetchCaseFiles(force = false) {
  if (!activeCaseId) throw new Error('No active case. Upload evidence first.');
  if (!force && fileCache.caseId === activeCaseId && fileCache.payload) return fileCache.payload;
  const payload = await api(`/api/cases/${encodeURIComponent(activeCaseId)}/files`, { method: 'GET', timeoutMs: 20000 });
  fileCache = { caseId: activeCaseId, payload };
  return payload;
}

// ---- Export configuration (judging/demo free export vs payment gate) ----
async function exportConfig() {
  try {
    const response = await fetch('/api/config', { cache: 'no-store' });
    if (!response.ok) return { export_payment_required: false };
    return await response.json();
  } catch (error) {
    return { export_payment_required: false };
  }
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

function downloadText(filename, content, type = 'text/plain;charset=utf-8') {
  const blob = new Blob([content], { type });
  downloadBlob(filename, blob);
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

function formatBytes(bytes) {
  const n = Number(bytes || 0);
  if (!Number.isFinite(n) || n <= 0) return '0 B';
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

function reportFilename(caseId) {
  const safe = String(caseId || 'case').replace(/[^A-Za-z0-9_-]+/g, '_');
  return `${safe}-sherlock-report.md`;
}

function exportSelectionKey(caseId = activeCaseId) {
  return `sherlock_file_export_selection:${caseId || 'none'}`;
}

function getCommittedExportSelection(caseId = activeCaseId) {
  try {
    const parsed = JSON.parse(localStorage.getItem(exportSelectionKey(caseId)) || '[]');
    return Array.isArray(parsed) ? parsed.filter(Boolean) : [];
  } catch (e) {
    return [];
  }
}

function setCommittedExportSelection(ids, caseId = activeCaseId) {
  localStorage.setItem(exportSelectionKey(caseId), JSON.stringify(Array.from(new Set(ids || []))));
}

function clearCommittedExportSelection(caseId = activeCaseId) {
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

function pendingExportKey(caseId = activeCaseId) {
  return `sherlock_pending_export_folder:${caseId || 'none'}`;
}

function renderReports() {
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
      <div id="sherlockReportPanel" class="sherlock-report-panel show" aria-live="polite">${activeCaseId ? `${selectedCount} selected file(s) committed for export.` : 'No active case. Upload evidence first.'}</div>
      <div id="sherlockCommittedFilesPanel" class="sherlock-file-selection"></div>
    </section>`);
  document.getElementById('sherlockBuildReportBtn')?.addEventListener('click', buildReportForReports);
  document.getElementById('sherlockExportReportBtn')?.addEventListener('click', exportReportFromReports);
  document.getElementById('sherlockExportFilesBtn')?.addEventListener('click', exportCommittedFiles);
  renderCommittedFiles();
}

async function renderCommittedFiles() {
  const panel = document.getElementById('sherlockCommittedFilesPanel');
  if (!panel || !activeCaseId) return;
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
  if (!activeCaseId) {
    if (panel) panel.innerHTML = '<span class="sherlock-report-panel__lock">No active case. Upload evidence first.</span>';
    return;
  }
  if (!reportUnlocked(activeCaseId)) {
    if (panel) panel.innerHTML = `<span class="sherlock-report-panel__lock">${escapeHtml(paywallMessage())}</span>`;
    return;
  }
  try {
    const payload = await fetchReport();
    downloadText(reportFilename(activeCaseId), payload.content || '', 'text/markdown;charset=utf-8');
  } catch (error) {
    if (panel) panel.innerHTML = `<span class="sherlock-report-panel__lock">Export failed: ${escapeHtml(error.message || error)}</span>`;
  }
}

async function exportCommittedFiles() {
  const panel = document.getElementById('sherlockReportPanel');
  const selected = getCommittedExportSelection();
  if (!activeCaseId) {
    if (panel) panel.innerHTML = '<span class="sherlock-report-panel__lock">No active case. Upload evidence first.</span>';
    return;
  }
  if (!selected.length) {
    if (panel) panel.innerHTML = '<span class="sherlock-report-panel__lock">No committed file selection. Use Explorer first.</span>';
    return;
  }
  try {
    if (panel) panel.textContent = 'EXPORTS: Building export folder…';
    // Judging/demo mode exports directly; when payment enforcement is on, the
    // backend /api/config says so and the browser hands off to checkout first.
    const config = await exportConfig();
    if (config.export_payment_required === true) {
      const url = String(config.stripe_export_checkout_url || config.report_payment_url || REPORT_PAYMENT_URL || '');
      if (!url) {
        if (panel) panel.innerHTML = '<span class="sherlock-report-panel__lock">Stripe checkout is not configured. Leave payment disabled for judging/demo export.</span>';
        return;
      }
      localStorage.setItem(pendingExportKey(activeCaseId), JSON.stringify({
        case_id: activeCaseId,
        selected_evidence_ids: selected,
        created_at: new Date().toISOString()
      }));
      if (panel) panel.textContent = 'EXPORTS: Opening Stripe checkout for this export folder…';
      window.location.assign(url);
      return;
    }
    const response = await fetch(`/api/cases/${encodeURIComponent(activeCaseId)}/exports/files`, {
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
    downloadBlob(`${activeCaseId}-selected-files.zip`, blob);
    if (panel) panel.textContent = `EXPORTS: ${selected.length} selected file(s) exported.`;
  } catch (error) {
    if (panel) panel.innerHTML = `<span class="sherlock-report-panel__lock">File export failed: ${escapeHtml(error.message || error)}</span>`;
  }
}

function renderExplorer() {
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
      <div id="sherlockChronosPanel" class="sherlock-report-panel show" aria-live="polite">${activeCaseId ? 'Load files to explore evidence and build an export selection.' : 'No active case. Upload evidence first.'}</div>
      <div id="sherlockFileSelectionPanel" class="sherlock-file-selection"></div>
    </section>`);
  document.getElementById('sherlockBuildChronosBtn')?.addEventListener('click', buildExplorer);
  document.getElementById('sherlockRefreshFilesBtn')?.addEventListener('click', () => buildExplorer(true));
  document.getElementById('sherlockCommitSelectionBtn')?.addEventListener('click', commitSelectedFilesToExports);
}

function selectedExplorerIds() {
  return Array.from(explorerSelection);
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

// A persisted case must be reopened server-side after a page reload so it can
// serve case-scoped requests; the backend auto-reopens, but keep the explicit
// compatibility bridge for deployments without it.
async function openPersistedCase(caseId) {
  if (!caseId) return;
  try {
    await fetch(`/api/cases/${encodeURIComponent(caseId)}/open`, { method: 'POST', headers: await authHeaders() });
  } catch (error) {
    // the normal request path will surface the failure
  }
}

function renderFileExplorer(files, types = []) {
  const panel = document.getElementById('sherlockFileSelectionPanel');
  if (!panel) return;
  const selection = new Set(getCommittedExportSelection());
  explorerSelection = selection;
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
  if (!activeCaseId) {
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

function exportSelectedFiles() {
  commitSelectedFilesToExports();
}

function render() {
  return HERO + PROBLEM + SYSTEM + RECOVERY + CAPABILITIES + ARCHIVE + PRINCIPLES + FAQ + ACCESS + FOOTER;
}

function routeFromHash(options = {}) {
  const raw = window.location.hash || '';
  const hash = raw.replace(/^#/, '');
  const behavior = options.behavior || 'smooth';
  if (!hash || hash === 'top') {
    window.scrollTo({ top: 0, behavior });
    return;
  }
  if (hash === 'workspace=ingestion') {
    openInvestigationModal();
    return;
  }
  const target = document.getElementById(hash);
  if (target) target.scrollIntoView({ behavior, block: 'start' });
}

function startBoard() {
  if (boardStarted) return;
  boardStarted = true;
  ['a', 'b', 'c', 'd', 'e', 'f'].forEach(id => document.getElementById(`card-${id}`)?.classList.add('is-recovered'));
  const sc = document.getElementById('scrubber');
  if (sc) sc.style.height = '100%';
}

function runRecoveryTyping() {
  const el = document.getElementById('recoveryQuery');
  if (!el) return;
  const txt = 'the conversation, document, decision, file, or idea you can only half remember';
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) { el.textContent = txt; return; }
  let n = 0;
  const t = setInterval(() => {
    n += 1;
    el.firstChild ? el.firstChild.textContent = txt.slice(0, n) : el.textContent = txt.slice(0, n);
    if (n >= txt.length) clearInterval(t);
  }, 26);
}

function wire() {
  const root = document.getElementById('root');
  if (!root) return;
  root.innerHTML = render();
  updateCaseLabel();

  const dz = document.getElementById('dropZone');
  const fi = document.getElementById('fileInput');
  const dzTrigger = document.getElementById('dropZoneTrigger');
  if (dz && fi) {
    if (dzTrigger) dzTrigger.addEventListener('click', () => fi.click());
    dz.addEventListener('dragover', e => { e.preventDefault(); dz.classList.add('dragover'); });
    dz.addEventListener('dragleave', () => dz.classList.remove('dragover'));
    dz.addEventListener('drop', async e => { e.preventDefault(); dz.classList.remove('dragover'); if (e.dataTransfer.files.length) await handleFiles(e.dataTransfer.files); });
    fi.addEventListener('change', async () => { if (fi.files.length) await handleFiles(fi.files); });
  }

  document.getElementById('startInvestigationBtn')?.addEventListener('click', e => {
    e.preventDefault();
    openInvestigationModal();
  });

  const signBtn = document.getElementById('signInGoogleBtn');
  const wsBtn = document.getElementById('openWorkspaceBtn');
  const userMenu = document.getElementById('user-menu');

  async function completeGoogleSignIn() {
    const cred = await signInWithPopup(auth, googleProvider);
    const idToken = await cred.user.getIdToken();
    try { await fetch('/api/auth/google', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ idToken }) }); } catch (e) { console.error('auth session', e); }
    try { await ensureCase(); } catch (e) { console.error(e); }
  }

  signBtn?.addEventListener('click', async () => {
    try { await completeGoogleSignIn(); } catch (e) { console.error(e); if (e?.message) alert(e.message); }
  });

  wsBtn?.addEventListener('click', async (event) => {
    event.preventDefault();
    if (!auth.currentUser) {
      try { await completeGoogleSignIn(); } catch (e) { console.error(e); if (e?.message) alert(e.message); return; }
    }
    openInvestigationModal();
    if (window.location.hash !== '#workspace=ingestion') history.pushState('', document.title, '#workspace=ingestion');
  });

  if (typeof onAuthStateChanged === 'function' && auth) {
    onAuthStateChanged(auth, async (user) => {
      const signedIn = !!user;
      if (signBtn) signBtn.style.display = signedIn ? 'none' : '';
      if (auth.currentUser) {
        let backendUser = null;
        try { const token = await user.getIdToken(); const r = await fetch('/api/me', { credentials: 'include', headers: { Authorization: `Bearer ${token}` } }); if (r.ok) backendUser = await r.json(); } catch (e) {}
        const displayName = (backendUser && (backendUser.name || backendUser.email)) || user.displayName || user.email || '';
        const photoURL = auth.currentUser.photoURL || (backendUser && backendUser.picture) || '';
        if (userMenu) {
          userMenu.hidden = false;
          userMenu.style.display = 'inline-flex';
          userMenu.innerHTML = photoURL
            ? `<span style="display:inline-flex;align-items:center;gap:8px;"><img src="${photoURL}" alt="${escapeHtml(displayName || 'Account')}" style="width:28px;height:28px;border-radius:50%;object-fit:cover;border:1px solid rgba(217,164,65,0.4);" referrerpolicy="no-referrer" /><span>${escapeHtml(displayName)}</span></span>`
            : escapeHtml(displayName);
        }
      } else if (userMenu) {
        userMenu.hidden = true;
        userMenu.innerHTML = '';
      }
    });
  }

  userMenu?.addEventListener('click', async () => {
    try { await signOut(auth); } catch (e) { console.error(e); }
    try { await fetch('/api/auth/logout', { method: 'POST' }); } catch (e) {}
    const previousCaseId = activeCaseId;
    clientSession += 1;
    investigationRun += 1;
    timelineGeneration += 1;
    activeCaseId = '';
    localStorage.removeItem('activeCaseId');
    caseEvidenceCount = 0;
    caseState = { status: 'idle', id: null, error: null };
    stagedFiles = [];
    explorerSelection = new Set();
    reportCache = { caseId: '', payload: null };
    manifestCache = { caseId: '', payload: null };
    fileCache = { caseId: '', payload: null };
    if (previousCaseId) clearCommittedExportSelection(previousCaseId);
    updateCaseLabel();
    if (document.getElementById('investigationModal')?.style.display === 'flex') renderWorkspaceModalState();
    userMenu.innerHTML = '';
  });

  const form = document.getElementById('accessForm');
  form?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const email = document.getElementById('accessEmail').value.trim();
    const recover = document.getElementById('accessRecover').value.trim();
    const out = document.getElementById('accessResult');
    if (!EMAIL_RE.test(email)) { out.textContent = 'A working email address is required.'; out.classList.add('is-error'); return; }
      out.textContent = 'Sending request…'; out.classList.remove('is-error');
    try {
      const r = await fetch('/api/access-request', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email, recover }) });
      const j = await r.json();
      if (r.ok && j.ok) { out.textContent = `Request received · reference ${j.reference}`; out.classList.remove('is-error'); form.reset(); }
      else { out.textContent = 'Could not send the request. Try again.'; out.classList.add('is-error'); }
    } catch (err) { out.textContent = 'Could not send the request. Try again.'; out.classList.add('is-error'); }
  });

  const board = document.getElementById('board');
  if (board && 'IntersectionObserver' in window) {
    const io = new IntersectionObserver(entries => { entries.forEach(en => { if (en.isIntersecting) startBoard(); }); }, { threshold: 0.3 });
    io.observe(board);
  } else if (board) startBoard();

  document.querySelectorAll('.rail input[name="stage"]').forEach(radio => {
    radio.addEventListener('change', () => {
      const n = radio.id.replace('stage-', '');
      document.querySelectorAll('.rail__panel').forEach(p => { p.style.display = p.getAttribute('data-stage') === n ? 'block' : 'none'; });
    });
  });
  const firstPanel = document.querySelector('.rail__panel[data-stage="1"]');
  if (firstPanel) firstPanel.style.display = 'block';

  requestAnimationFrame(() => routeFromHash({ behavior: 'auto' }));
  if (!window.__sherlockHashBound) {
    window.addEventListener('hashchange', () => routeFromHash({ behavior: 'smooth' }));
    window.__sherlockHashBound = true;
  }

  document.querySelectorAll('a[href^="#"]').forEach(anchor => {
    anchor.addEventListener('click', (event) => {
      const href = anchor.getAttribute('href');
      if (!href || href === '#') return;
      if (href === '#workspace=ingestion') {
        event.preventDefault();
        openInvestigationModal();
        return;
      }
      if (window.location.hash === href) {
        event.preventDefault();
        routeFromHash({ behavior: 'smooth' });
      }
    });
  });

  runRecoveryTyping();
}

// ---- Upload input binding (meter + fresh-upload bookkeeping) ----
function bindUploadInputs() {
  const dropZone = document.getElementById('dropZone');
  const fileInput = document.getElementById('fileInput');
  if (!dropZone || !fileInput || dropZone.dataset.uploadBound === '1') return;
  dropZone.dataset.uploadBound = '1';
  ensureUploadMeter();
  dropZone.addEventListener('dragenter', () => setUploadMeter('READY', 0, 'Drop files to begin upload.'), true);
  dropZone.addEventListener('drop', (event) => rememberFiles(event.dataTransfer?.files, 'dropped'), true);
  fileInput.addEventListener('change', () => rememberFiles(fileInput.files, 'selected'), true);
}

function boot() {
  bindUploadInputs();
  // A case id restored from localStorage must be reopened server-side after a
  // page reload; the backend auto-reopens, but keep the explicit bridge for
  // deployments that have not yet picked it up.
  if (activeCaseId) openPersistedCase(activeCaseId);
}

wire();
boot();