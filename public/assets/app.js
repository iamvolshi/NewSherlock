// App orchestrator: page structure, Firebase auth flow, upload orchestration,
// and event wiring.  All domain logic lives in the imported modules.

import { auth, googleProvider } from "./firebase.js";
import { signInWithPopup, signOut, onAuthStateChanged } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-auth.js";

import { state } from './state.js';
import { authHeaders } from './session.js';
import { escapeHtml, EMAIL_RE, delay } from './utils.js';
import { updateCaseLabel, ensureCase } from './cases.js';
import {
  rememberFiles, startUploadPulse, stopUploadPulse, setUploadMeter,
  isFreshUploadActive
} from './upload-meter.js';
import { ensureChat, removeChat } from './chat.js';
import {
  fetchReport, fetchCaseFiles, clearCommittedExportSelection,
  setActiveNav, showNativeWorkspace, showWorkspaceView, hideWorkspaceView
} from './explorer.js';
import {
  openInvestigationModal, closeInvestigationModal, renderWorkspaceModalState
} from './investigation.js';

// ---- HTML section constants ----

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
  <div class="brand">SHERLOCK <span class="brand__sub">Find Your Work</span></div>    <div class="actions"><button id="signInGoogleBtn" class="btn-dark">G Sign in with Google</button><button id="openWorkspaceBtn" class="btn-cyan">Workspace</button><span id="user-menu" class="user-menu" hidden></span><span id="userMenuHint" class="user-menu__hint" hidden>Sign in to keep your cases</span></div>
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
      <p class="hint hint--sub">No account needed to try it — sign in only to keep your cases.</p>
      <div id="timeline" data-timeline class="timeline"></div>
      <span id="dropHint" class="drop-hint" hidden>Drop anywhere on this panel to add files</span>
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
    <span class="fragment">\u201Cthe conversation where we made the decision\u201D</span>
    <span class="fragment">\u201Cthat doc with the diagram\u201D</span>
    <span class="fragment">\u201Cthe message right after the meeting\u201D</span>
    <span class="fragment">\u201Cwhatever we decided about the launch\u201D</span>
    <span class="fragment">\u201Cthe file someone sent before they left\u201D</span>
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
    <div class="recovery__query" id="recoveryQuery"><span class="caret">\u258D</span></div>
    <div class="recovery__file"><div class="casefile"><div class="casefile__head">CASE FILE \u00B7 <span class="casefile__ref">SHK-0479</span></div><div class="casefile__block"><span class="casefile__label">CASE HISTORY</span><p>Everything Sherlock did with the case, in order.</p></div><div class="casefile__block"><span class="casefile__label">EVIDENCE GROUNDING</span><p>Answers cite the registered evidence they rely on.</p></div><div class="casefile__block"><span class="casefile__label">RELATED EVIDENCE</span><p>Registered artifacts shown with the evidence they support.</p></div></div></div>
  </div>
</section>`;

const CAPABILITIES = `
<section class="section caps" id="capabilities"><h2 class="section__title display">Capabilities</h2><div class="grid"><div class="grid__item"><h4>Ask evidence-bound questions</h4><p>Answers link back to the registered evidence.</p></div><div class="grid__item"><h4>Trace each piece</h4><p>See where each registered artifact was supplied from.</p></div><div class="grid__item"><h4>Inspect case history</h4><p>Review every recorded case operation in order.</p></div><div class="grid__item"><h4>Recover context</h4><p>Get the path back to a decision, not a lone file.</p></div></div></section>`;

const ARCHIVE = `
<section class="section archive" id="archive"><h2 class="section__title display">The archive</h2><p class="section__lead">What counts as evidence:</p><ul class="checklist"><li>Documents \u2014 specs, contracts, notes, drafts</li><li>Email \u2014 threads, forwards, attachments</li><li>Conversations \u2014 chat, calls, meetings</li><li>Images \u2014 whiteboards, screenshots, scans</li><li>Audio \u2014 recordings and transcripts</li><li>Files \u2014 exports, dumps, archives</li></ul></section>`;

const PRINCIPLES = `
<section class="section principles" id="principles"><h2 class="section__title display">Operating principles</h2><ol class="principles__list"><li><strong>Reconstruct, don't guess.</strong> Answers are bound to evidence.</li><li><strong>Verify, don't assert.</strong> A source that can't be traced isn't claimed.</li><li><strong>Connect, don't isolate.</strong> Evidence means more when it's linked.</li><li><strong>Recover, don't just retrieve.</strong> You get the path back, not a lone file.</li></ol></section>`;

const FAQ = `
<section class="section faq" id="faq"><h2 class="section__title display">FAQ</h2><div class="faq__item"><h4>Where does my data go?</h4><p>SHERLOCK works from evidence you provide to the current case.</p></div><div class="faq__item"><h4>What if I only half-remember something?</h4><p>Describe the fragment; SHERLOCK reconstructs only what the evidence can support.</p></div><div class="faq__item"><h4>Is this search?</h4><p>No. Search finds words. SHERLOCK grounds answers in the evidence and shows what supports them.</p></div></section>`;

const ACCESS = `
<section class="section access" id="access"><h2 class="section__title display">Start a recovery.</h2><p class="section__lead">Request access. We'll reach out with your reference.</p><form id="accessForm" class="access__form" novalidate><input type="email" id="accessEmail" class="field" required placeholder="you@work.com" autocomplete="email"/><textarea id="accessRecover" class="field" rows="3" placeholder="What are you trying to find? (optional)"></textarea><button type="submit" class="btn btn--primary">REQUEST ACCESS</button><p id="accessResult" class="access__result" role="status"></p></form></section>`;

const FOOTER = `
<footer class="foot"><div class="foot__row"><span>SHERLOCK</span><span id="caseLabel">${state.activeCaseId ? `CASE: ${state.activeCaseId}` : 'CASE: NO ACTIVE CASE'}</span><span class="foot__links"><a href="#system">How it works</a> <a href="#capabilities">Product</a> <a href="#access">Pricing</a> <a href="#faq">FAQ</a></span></div><div class="foot__meta">ARCHEPERSONA // WORKSPACE RECOVERY SYSTEM \u00B7 Early access \u00B7 Evidence-bound reconstruction \u00B7 \u00A9 ArchePersona</div></footer>`;

function render() {
  return HERO + PROBLEM + SYSTEM + RECOVERY + CAPABILITIES + ARCHIVE + PRINCIPLES + FAQ + ACCESS + FOOTER;
}

// ---- Upload orchestration ----

async function handleFiles(files) {
  const incoming = Array.from(files || []);
  if (!incoming.length) return;
  const session = state.clientSession;

  for (const f of incoming) if (!state.stagedFiles.includes(f)) state.stagedFiles.push(f);
  if (isFreshUploadActive() && state.activeCaseId) {
    state.activeCaseId = '';
    localStorage.removeItem('activeCaseId');
    state.caseEvidenceCount = 0;
    state.caseState = { status: 'idle', id: null, error: null };
  }
  state.caseState.status = state.activeCaseId ? 'ready' : 'pending';
  state.caseState.id = state.activeCaseId || null;
  state.caseState.error = null;
  renderWorkspaceModalState();

  try {
    const caseId = await ensureCase();
    if (session !== state.clientSession || !caseId) return;
    const fd = new FormData();
    for (const f of incoming) fd.append('files', f);
    startUploadPulse();
    const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/evidence`, {
      method: 'POST',
      body: fd,
      headers: await authHeaders()
    });
    stopUploadPulse();
    if (session !== state.clientSession) return;
    if (!response.ok) {
      let body = {};
      try { body = await response.json(); } catch (e) {}
      const uploadErr = new Error(body.error || body.detail || `HTTP ${response.status}`);
      uploadErr.status = response.status;
      throw uploadErr;
    }
    setUploadMeter('REGISTERED', 100, 'Evidence upload complete. SHERLOCK is ready to build the case manifest.');
    let uploadResult = {};
    try { uploadResult = await response.json(); } catch (e) {}
    if (session !== state.clientSession) return;
    if (typeof uploadResult?.manifest?.evidence_count === 'number') state.caseEvidenceCount = uploadResult.manifest.evidence_count;
    const incomingSet = new Set(incoming);
    state.stagedFiles = state.stagedFiles.filter((f) => !incomingSet.has(f));
    state.caseState.status = 'ready';
    state.caseState.id = caseId;
    state.caseState.error = null;
    state.reportCache = { caseId: '', payload: null };
    state.manifestCache = { caseId: '', payload: null };
    state.fileCache = { caseId: '', payload: null };
    clearCommittedExportSelection(caseId);
    renderWorkspaceModalState();
    stageTimeline([
      { label: 'CASE CREATED', value: caseId },
      { label: 'EVIDENCE RECEIVED', value: `${incoming.length} file(s)` },
      { label: 'EVIDENCE REGISTERED', value: incoming[0]?.name || 'file' },
      { label: 'MANIFEST BUILT', value: 'case manifest available' }
    ]);
  } catch (err) {
    if (session !== state.clientSession) return;
    stopUploadPulse();
    const unauthorized = err?.status === 401;
    setUploadMeter('FAILED', 100, unauthorized
      ? 'Sign in with Google to register evidence — your files stay staged.'
      : `Upload failed: ${err?.message || err}`);
    state.caseState.status = 'failed';
    state.caseState.error = unauthorized
      ? 'Sign in with Google to create and work a case.'
      : (err?.message || 'Case creation failed. Files remain staged locally.');
    renderWorkspaceModalState();
  }
}

// ---- Timeline ----

function stageTimeline(rows) {
  const tl = document.getElementById('timeline');
  if (!tl) return;
  const generation = ++state.timelineGeneration;
  tl.classList.add('show');
  tl.innerHTML = '';
  rows.forEach((r, i) => {
    setTimeout(() => {
      if (generation !== state.timelineGeneration || !document.body.contains(tl)) return;
      const div = document.createElement('div');
      div.className = 'timeline-row fade-in';
      const esc = escapeHtml(r.value);
      div.innerHTML = `<span>${escapeHtml(r.label)}</span><span>${esc}</span>`;
      if (r.label === 'CASE CREATED') {
        const copy = document.createElement('button');
        copy.type = 'button';
        copy.className = 'copy-btn';
        copy.title = 'Copy case_id';
        copy.setAttribute('aria-label', 'Copy case id');
        copy.textContent = '\u23CE';
        copy.dataset.copyValue = String(r.value);
        copy.addEventListener('click', () => {
          const done = () => { copy.textContent = '\u2713'; copy.title = 'Copied'; setTimeout(() => { copy.textContent = '\u23CE'; copy.title = 'Copy case_id'; }, 1600); };
          if (navigator.clipboard?.writeText) {
            navigator.clipboard.writeText(copy.dataset.copyValue || '').then(done).catch(() => {});
          } else {
            done();
          }
        });
        div.lastElementChild?.appendChild(copy);
      }
      tl.appendChild(div);
    }, i * 180);
  });
}

// ---- Navigation ----

function showTransientHint(el, timer) {
  if (timer) clearTimeout(timer);
  return setTimeout(() => { el.hidden = true; }, 2000);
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

// ---- Board animation ----

function startBoard() {
  if (state.boardStarted) return;
  state.boardStarted = true;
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

// ---- Upload input binding ----

function bindUploadInputs() {
  const dropZone = document.getElementById('dropZone');
  const fileInput = document.getElementById('fileInput');
  if (!dropZone || !fileInput || dropZone.dataset.uploadBound === '1') return;
  dropZone.dataset.uploadBound = '1';
  dropZone.addEventListener('dragenter', () => setUploadMeter('READY', 0, 'Drop files to begin upload.'), true);
  dropZone.addEventListener('drop', (event) => rememberFiles(event.dataTransfer?.files, 'dropped'), true);
  fileInput.addEventListener('change', () => rememberFiles(fileInput.files, 'selected'), true);
}

// ---- Main wire ----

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

  const dropHint = document.getElementById('dropHint');
  let dropHintTimer = null;
  window.addEventListener('dragover', (e) => { e.preventDefault(); }, true);
  window.addEventListener('drop', (e) => {
    e.preventDefault();
    if (!(e.dataTransfer?.files?.length)) return;
    if (!(e.target instanceof Node) || dz.contains(e.target)) return;
    if (dropHint) { dropHint.hidden = false; dropHintTimer = showTransientHint(dropHint, dropHintTimer); }
  });

  // The investigation modal asks app.js to register staged evidence (upload or
  // sign-in); this keeps upload and auth ownership here instead of importing
  // this module from investigation.js.
  window.addEventListener('sherlock:register-evidence', (e) => {
    if (e.detail?.mode === 'sign-in') { document.getElementById('signInGoogleBtn')?.click(); return; }
    if (state.stagedFiles.length) handleFiles(state.stagedFiles);
  });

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

  function handleSignInError(e) {
    console.error(e);
    const hint = document.getElementById('userMenuHint');
    if (hint) { hint.hidden = false; hint.textContent = "Sign-in didn't complete — try again"; }
    if (e?.code === 'auth/popup-closed-by-user' || e?.code === 'auth/cancelled-popup-request') return;
    if (e?.message) alert(e.message);
  }

  signBtn?.addEventListener('click', async () => {
    try { await completeGoogleSignIn(); } catch (e) { handleSignInError(e); }
  });

  wsBtn?.addEventListener('click', async (event) => {
    event.preventDefault();
    if (!auth.currentUser) {
      try { await completeGoogleSignIn(); } catch (e) { handleSignInError(e); return; }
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
          userMenu.title = 'Signed in — click to sign out';
          userMenu.innerHTML = photoURL
            ? `<span style="display:inline-flex;align-items:center;gap:8px;"><img src="${photoURL}" alt="${escapeHtml(displayName || 'Account')}" style="width:28px;height:28px;border-radius:50%;object-fit:cover;border:1px solid rgba(217,164,65,0.4);" referrerpolicy="no-referrer" /><span>${escapeHtml(displayName)}</span><span aria-hidden="true" style="font-size:10px;color:var(--text-3);">\u25BE</span></span>`
            : `${escapeHtml(displayName)}<span aria-hidden="true" style="font-size:10px;color:var(--text-3);margin-left:6px;">\u25BE</span>`;
          const userMenuHint = document.getElementById('userMenuHint');
          if (userMenuHint) userMenuHint.hidden = true;
        }
        // A sign-in made from the modal's register-evidence CTA completes the
        // interrupted upload instead of leaving the case stuck in failed.
        if (state.caseState.status === 'failed' && state.stagedFiles.length && /sign in/i.test(state.caseState.error || '')) {
          state.caseState = { status: 'pending', id: null, error: null };
          handleFiles(state.stagedFiles);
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
    const previousCaseId = state.activeCaseId;
    state.clientSession += 1;
    state.investigationRun += 1;
    state.timelineGeneration += 1;
    stopUploadPulse();
    state.activeCaseId = '';
    localStorage.removeItem('activeCaseId');
    state.caseEvidenceCount = 0;
    state.caseState = { status: 'idle', id: null, error: null };
    state.stagedFiles = [];
    state.explorerSelection = new Set();
    state.reportCache = { caseId: '', payload: null };
    state.manifestCache = { caseId: '', payload: null };
    state.fileCache = { caseId: '', payload: null };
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
    if (!EMAIL_RE.test(email)) { out.textContent = 'Enter a valid email address \u2014 for example, you@work.com.'; out.classList.add('is-error'); document.getElementById('accessEmail')?.focus(); return; }
    out.textContent = 'Sending request\u2026'; out.classList.remove('is-error');
    try {
      const r = await fetch('/api/access-request', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email, recover }) });
      const j = await r.json();
      if (r.ok && j.ok) { out.textContent = `Request received \u00B7 reference ${j.reference} \u00B7 we'll reach out with next steps`; out.classList.remove('is-error'); form.reset(); }
      else { out.textContent = 'Could not send the request. Check your connection and try again.'; out.classList.add('is-error'); }
    } catch (err) { out.textContent = 'Could not send the request. Check your connection and try again.'; out.classList.add('is-error'); }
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

wire();
bindUploadInputs();
