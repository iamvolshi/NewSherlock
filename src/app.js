import { auth, googleProvider } from "./firebase.js";
import { signInWithPopup, signOut, onAuthStateChanged } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-auth.js";
// HARDENING RETAINED from 3daa162: app.js:28 threshold 3 cooldown 30000 / :42 degradedEnvelope / :56 deadlineMs 10000
const API = '';
let activeCaseId = localStorage.getItem('activeCaseId');
const escapeHtml = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

const circuitBreaker = { failures: 0, trippedUntil: 0, threshold: 3, cooldownMs: 30000, trip() { this.failures = 0; this.trippedUntil = Date.now() + this.cooldownMs; }, isTripped() { return Date.now() < this.trippedUntil; } };
// Service failure envelope. `status` stays null because no epistemic verdict
// was reached — never brand a service failure as NO_SUPPORT.
const degradedEnvelope = (statusText, state = 'unavailable') => ({ ok: false, service_state: state, question: '', status: null, answer: '', supporting_refs: [], claims: [], provenance: { available: false, reason: 'service_failure' }, error: statusText });

async function authHeaders(){
  const headers = { 'Content-Type': 'application/json' };
  const user = auth.currentUser;
  if (user) {
    try { headers['Authorization'] = `Bearer ${await user.getIdToken()}`; } catch(e) {}
  }
  return headers;
}

async function api(path, opts={}) {
  const deadlineMs = opts.timeoutMs !== undefined ? opts.timeoutMs : 10000;
  const isAsk = path.endsWith('/ask');
  if (isAsk && circuitBreaker.isTripped()) return degradedEnvelope('circuit breaker open');
  const controller = new AbortController();
  const timer = setTimeout(()=>controller.abort(), deadlineMs);
  try {
    const headers = { ...(await authHeaders()), ...(opts.headers||{}) };
    const r = await fetch(`${API}${path}`, { ...opts, signal: controller.signal, headers });
    let j = {};
    try { j = await r.json(); } catch(e) {}
    if(!r.ok){
      if(r.status >= 500) return { ok:false, service_state:'unavailable', ...j };
      const clientErr = new Error(j.error||j.detail||`HTTP ${r.status}`);
      clientErr.status = r.status;
      throw clientErr;
    }
    if(isAsk && circuitBreaker.failures>0) circuitBreaker.failures=0;
    return j;
  } catch(e){
    const aborted = e.name === 'AbortError';
    if(isAsk){ const detail = aborted ? 'request timed out' : (e.message||String(e)); circuitBreaker.failures+=1; if(circuitBreaker.failures>=circuitBreaker.threshold) circuitBreaker.trip(); return degradedEnvelope(detail, aborted ? 'timed_out' : 'unavailable'); }
    throw e;
  } finally { clearTimeout(timer); }
}
function makeCaseName(){
  const stamp = new Date().toISOString().replace(/[-:.TZ]/g, '').slice(0, 14);
  const rand = Math.random().toString(36).slice(2, 8);
  return `sherlock-demo-${stamp}-${rand}`;
}

async function ensureCase(){
  if(activeCaseId) {
    try { await api(`/api/cases/${activeCaseId}`); return activeCaseId; }
    catch(e){ activeCaseId=null; localStorage.removeItem('activeCaseId'); }
  }
  // OCME-095: unique case name per session; retry once on conflict (backend 409s
  // duplicate names). Fresh unique names avoid a shared global case across users.
  let lastErr;
  for(let attempt = 0; attempt < 2; attempt++){
    try{
      const j = await api('/api/cases', { method:'POST', body: JSON.stringify({ name: makeCaseName() }) });
      const createdId = j.case_id || j.id;
      if (!createdId) throw new Error('Case creation returned no case id'); // never fabricate one
      activeCaseId = createdId;
      localStorage.setItem('activeCaseId', activeCaseId);
      updateCaseLabel();
      return activeCaseId;
    }catch(e){ lastErr = e; }
  }
  throw lastErr;
}

function updateCaseLabel(){
  const el = document.getElementById('caseLabel');
  if(el) el.textContent = activeCaseId ? `CASE: ${activeCaseId}` : 'CASE: NO ACTIVE CASE';
}

function stageTimeline(rows){
  const tl = document.getElementById('timeline');
  if(!tl) return;
  tl.classList.add('show');
  tl.innerHTML = '';
  rows.forEach((r,i)=>{
    setTimeout(()=>{
      const div = document.createElement('div');
      div.className = 'timeline-row fade-in';
      const esc = escapeHtml(r.value);
      const copy = r.label === 'CASE CREATED' ? `<button class="copy-btn" title="Copy case_id" onclick="navigator.clipboard.writeText('${esc}')">⏎</button>` : '';
      div.innerHTML = `<span>${r.label}</span><span>${esc}${copy}</span>`;
      div.setAttribute('data-timeline', r.label);
      tl.appendChild(div);
    }, i*380);
  });
}

async function handleFiles(files){
  const incoming = Array.from(files || []);
  if(!incoming.length) return;

  // Local-first staging: files appear immediately regardless of backend
  for(const f of incoming) stagedFiles.push(f);

  // Update case state to pending if no active case
  if(!activeCaseId){
    caseState.status = 'pending';
    caseState.error = null;
  } else {
    caseState.status = 'ready';
    caseState.id = activeCaseId;
    caseState.error = null;
  }

  // Immediately reflect local staged state in UI
  renderWorkspaceModalState();

  try{
    const caseId = await ensureCase();
    caseState.status = 'ready';
    caseState.id = caseId;
    caseState.error = null;

    const fd = new FormData();
    for(const f of incoming) fd.append('files', f);
    const headers = await authHeaders();
    delete headers['Content-Type']; // FormData sets its own boundary
    const uploadResp = await fetch(`/api/cases/${caseId}/evidence`, { method:'POST', headers, body: fd });
    if(!uploadResp.ok){
      const err = new Error(`HTTP ${uploadResp.status}`);
      err.status = uploadResp.status;
      throw err;
    }

    stageTimeline([
      { label:'CASE CREATED', value: caseId },
      { label:'EVIDENCE RECEIVED', value: `${incoming.length} file(s)` },
      { label:'EVIDENCE REGISTERED', value: incoming[0]?.name || 'file' },
      { label:'MANIFEST BUILT', value: `${incoming.length} item(s)` },
    ]);
  }catch(err){
    caseState.status = 'failed';
    // Auth failure stays auth failure — never an evidence or service message.
    caseState.error = err?.status === 401
      ? 'Sign in with Google to create and work a case.'
      : (err?.message || 'Case creation failed. Files remain staged locally.');
    // Keep staged files; UI will show error state
    renderWorkspaceModalState();
  }
}

// Decorative hero animation for the concepts the product actually has:
// registration, tracing where evidence was supplied from, grounded answers,
// and recovery. No fabricated counts or fake chronology claims.
const PHASES = [
  { at: 600,  cls:'ph-ingest',  label:'EVIDENCE REGISTERED',   stamp:'00:01', line:'<b>evidence registered</b> · supplied by you',      run:()=>setNodes(['a','b','c','d','e','f'],'is-flagged') },
  { at: 2600, cls:'ph-index',   label:'SOURCE RECORDED',       stamp:'00:03', line:'<b>source recorded</b> · origin stored',          run:()=>setNodes(['c'],'is-lit') },
  { at: 5200, cls:'ph-chrono',  label:'CASE HISTORY ORDERED',  stamp:'00:07', line:'<b>case history ordered</b> · operations in sequence', run:()=>setNodes(['a','f'],'is-flagged') },
  { at: 6800, cls:'ph-context', label:'CONTEXT RECOVERED',     stamp:'00:09', line:'<b>grounded answer</b> · cites the evidence',     run:()=>setNodes(['d'],'is-lit') },
  { at: 8000, cls:'ph-connect', label:'RELATED EVIDENCE',      stamp:'00:11', line:'<b>linked evidence</b> · explicit relations',     run:()=>{ setNodes(['c','d'],'is-flagged'); setNodes(['c'],'is-lit'); } },
  { at: 9600, cls:'ph-recover', label:'RECOVERY READY',        stamp:'00:13', line:'<b>recovery ready</b> · case file assembled',     run:()=>setNodes(['a','b','c','d','e','f'],'is-recovered') },
];
const LINKS = [['a','c'],['c','d'],['d','f'],['a','e'],['b','c'],['e','f']];
let boardStarted = false;

function setNodes(ids, cls){ ids.forEach(id=>{ const el=document.getElementById('card-'+id); if(el) el.classList.add(cls); }); }
function center(id, brect){
  const el = document.getElementById('card-'+id);
  const r = el.getBoundingClientRect();
  return { x: r.left - brect.left + r.width/2, y: r.top - brect.top + r.height/2 };
}
function drawLinks(){
  const board = document.getElementById('board'); const ac = document.getElementById('animation'); const svg = document.getElementById('links');
  if(!ac || !svg) return;
  const brect = ac.getBoundingClientRect();
  const w = Math.round(brect.width), h = Math.round(brect.height);
  if(w<=0||h<=0) return;
  svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
  svg.innerHTML = '';
  LINKS.forEach(([a,b])=>{
    const ca = center(a, brect), cb = center(b, brect);
    const mx = (ca.x + cb.x)/2;
    const p = document.createElementNS('http://www.w3.org/2000/svg','path');
    p.setAttribute('d', `M ${ca.x} ${ca.y} C ${mx} ${ca.y}, ${mx} ${cb.y}, ${cb.x} ${cb.y}`);
    p.setAttribute('class','link');
    svg.appendChild(p);
    const len = Math.round(p.getTotalLength());
    p.style.strokeDasharray = `${len}`;
    p.style.strokeDashoffset = `${len}`;
  });
}
function revealLinks(){
  document.querySelectorAll('#links .link').forEach(p=>{ p.style.strokeDashoffset = '0'; });
}
function setBoardPhase(cls, label, stamp, line){
  const board = document.getElementById('board'); if(!board) return;
  board.classList.add(cls);
}
function startBoard(){
  if(boardStarted) return; boardStarted = true;
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  setTimeout(drawLinks, 200);
  if(reduce){
    PHASES.forEach(p=>{ setBoardPhase(p.cls, p.label, p.stamp, p.line); p.run(); });
    revealLinks();
    const sc = document.getElementById('scrubber'); if(sc) sc.style.height='100%';
    return;
  }
  let i = 0;
  const timer = setInterval(()=>{
    if(i >= PHASES.length){ clearInterval(timer); return; }
    const p = PHASES[i];
    setBoardPhase(p.cls, p.label, p.stamp, p.line);
    p.run();
    if(p.cls==='ph-connect' || p.cls==='ph-recover') revealLinks();
    const sc = document.getElementById('scrubber'); if(sc) sc.style.height = `${((i+1)/PHASES.length)*100}%`;
    i++;
  }, 1600);
  setTimeout(drawLinks, 400);
}

function runRecoveryTyping(){
  const el = document.getElementById('recoveryQuery'); if(!el) return;
  const txt = 'the conversation, document, decision, file, or idea you can only half remember';
  if(window.matchMedia('(prefers-reduced-motion: reduce)').matches){ el.textContent = txt; return; }
  let n = 0;
  const t = setInterval(()=>{ n++; el.firstChild ? el.firstChild.textContent = txt.slice(0,n) : el.textContent = txt.slice(0,n); if(n>=txt.length) clearInterval(t); }, 26);
}

// No specialist names, no invented work. These lines state system facts that
// are already true by this point: evidence was registered during upload, the
// manifest exists, and the reasoning path is wired.
const INVESTIGATION_STEPS = [
  { message:'Evidence registered in the case.' },
  { message:'Case manifest available.' },
  { message:'Reasoning path ready — answers cite the registered evidence only.' },
];

function delay(ms){ return new Promise(r=>setTimeout(r,ms)); }

function investigationModalHTML(){
  const nav = [
    { id:'mission-control', label:'MISSION CONTROL', section:'summary' },
    { id:'pocket-watch',   label:'POCKET WATCH',     section:'watson' },
    { id:'chambers',       label:'CHAMBERS',         section:'files' },
  ];
  const navHTML = nav.map(n=>`<div class="investigation-nav__item" data-nav="${n.id}">${n.label}</div>`).join('');
  const metricsHTML = `
    <div class="investigation-metrics__card">
      <h4>Evidence Overview</h4>
      <div class="metric-item"><span class="metric-item__label">Evidence Items</span><span class="metric-item__value" id="metric-evidence">0</span></div>
      <div class="metric-item"><span class="metric-item__label">Entities</span><span class="metric-item__value" id="metric-entities">0</span></div>
      <div class="metric-item"><span class="metric-item__label">Claims</span><span class="metric-item__value" id="metric-claims">0</span></div>
      <div class="metric-item"><span class="metric-item__label">Relations</span><span class="metric-item__value" id="metric-relations">0</span></div>
      <div class="metric-item"><span class="metric-item__label">Confidence</span><span class="metric-item__value" id="metric-confidence">0%</span></div>
      <div class="investigation-metrics__evidence-footer">DOCS · EMAIL · IMAGES · AUDIO · ARCHIVES</div>
    </div>
    <div class="investigation-metrics__card">
      <h4>Live Counters</h4>
      <div class="metric-item"><span class="metric-item__label">Documents</span><span class="metric-item__value" id="metric-docs">0</span></div>
      <div class="metric-item"><span class="metric-item__label">Emails</span><span class="metric-item__value" id="metric-email">0</span></div>
      <div class="metric-item"><span class="metric-item__label">Images</span><span class="metric-item__value" id="metric-images">0</span></div>
      <div class="metric-item"><span class="metric-item__label">Audio</span><span class="metric-item__value" id="metric-audio">0</span></div>
      <div class="metric-item"><span class="metric-item__label">Archives</span><span class="metric-item__value" id="metric-archives">0</span></div>
    </div>
  `;
return `
<div class="investigation-modal" id="investigationModal">
  <button id="closeInvestigationModal" class="investigation-modal__close" aria-label="Close">✕</button>
  <div class="investigation-modal__ambient"></div>
  <div class="investigation-modal__content">
    <div class="investigation-nav">
      ${navHTML}
    </div>
    <div class="investigation-terminal" id="investigationTerminal">
      <div class="investigation-modal__line"><span class="investigation-modal__timestamp">00:00</span> <span class="agent--system investigation-modal__agent-label">SYSTEM</span><span class="investigation-modal__message">Drop files to begin, then press Start Investigation.</span></div>
    </div>
  </div>
</div>
  <div class="investigation-popup hidden" id="investigationPopup">
    <button id="closeInvestigationPopup" class="investigation-popup__close" aria-label="Close">✕</button>
    <div class="investigation-popup__title">Report ready to be exported</div>
    <div style="font-size:12px;color:var(--text-2);margin-bottom:16px;font-family:JetBrains Mono">Your investigation is complete. Export the full case file or view it in Chambers.</div>
    <button class="btn btn--primary" id="exportReportBtn">CASE GPT Export</button>
    <div style="margin-top:12px;display:flex;gap:8px;justify-content:center">
      <button class="btn" id="viewChambersBtn">View in Chambers</button>
    </div>
  </div>
`;
}

function openInvestigationModal(){
  let modal = document.getElementById('investigationModal');
  if(!modal){
    document.body.insertAdjacentHTML('beforeend', investigationModalHTML());
    document.body.style.overflow = 'hidden';
    modal = document.getElementById('investigationModal');
    wireInvestigation(modal);
  }
  modal.style.display = 'flex';
  document.body.style.overflow = 'hidden';
  const btn0 = document.getElementById('startInvestigationBtn');
  if(btn0) btn0.style.display = 'none';
  // OCME-094: render body from staged state on every open (empty vs staged)
  renderWorkspaceModalState();
}

function closeInvestigationModal(){
  // OCME-082: invalidate all in-flight theater timers immediately
  investigationRun++;
  const modal = document.getElementById('investigationModal');
  if(modal) modal.style.display = 'none';
  document.body.style.overflow = '';
  const btn = document.getElementById('startInvestigationBtn');
  if(btn) btn.style.display = '';
  const popup = document.getElementById('investigationPopup');
  if(popup){ popup.style.left=''; popup.style.top=''; popup.style.transform=''; popup.classList.add('hidden'); }
  // restore modal body to a usable state (empty or staged) so re-open is correct
  renderWorkspaceModalState();
}

function closePopupOnly(){
  const popup = document.getElementById('investigationPopup');
  if(popup) popup.classList.add('hidden');
}

function makePopupDraggable(){
  const popup = document.getElementById('investigationPopup');
  if(!popup || popup.dataset.dragBound) return;
  popup.dataset.dragBound='1';
  let startX=0,startY=0,origX=0,origY=0,dragging=false;
  function onDown(e){
    if(e.target.closest('.investigation-popup__close') || e.target.closest('button')) return;
    dragging=true;popup.classList.add('dragging');
    const rect=popup.getBoundingClientRect();
    popup.style.transform='none';popup.style.left=rect.left+'px';popup.style.top=rect.top+'px';
    startX=(e.touches?e.touches[0].clientX:e.clientX);startY=(e.touches?e.touches[0].clientY:e.clientY);
    origX=rect.left;origY=rect.top;e.preventDefault();
  }
  function onMove(e){
    if(!dragging) return;
    const cx=(e.touches?e.touches[0].clientX:e.clientX),cy=(e.touches?e.touches[0].clientY:e.clientY);
    popup.style.left=(origX+(cx-startX))+'px'; popup.style.top=(origY+(cy-startY))+'px';
  }
  function onUp(){ dragging=false;popup.classList.remove('dragging'); }
  popup.addEventListener('mousedown',onDown);
  popup.addEventListener('touchstart',onDown,{passive:false});
  window.addEventListener('mousemove',onMove);
  window.addEventListener('touchmove',onMove,{passive:false});
  window.addEventListener('mouseup',onUp);
  window.addEventListener('touchend',onUp);
}

async function sendSherlockMessage(){
  const input = document.getElementById('sherlockInput');
  const chat = document.getElementById('sherlockChat');
  if(!input||!chat) return;
  const text=input.value.trim(); if(!text) return;
  const userLine=document.createElement('div'); userLine.className='sherlock-chat__user'; userLine.innerHTML=`<span>${escapeHtml(text)}</span>`; chat.appendChild(userLine);
  input.value='';
  const reply=document.createElement('div'); reply.className='sherlock-chat__msg';
  if(!activeCaseId){
    reply.textContent='SHERLOCK: Add evidence to this case first, then ask me a question.';
    chat.appendChild(reply); chat.scrollTop=chat.scrollHeight;
    return;
  }
  try{
    const j = await api(`/api/cases/${encodeURIComponent(activeCaseId)}/ask`, { method:'POST', body: JSON.stringify({ question: text }), timeoutMs: 20000 });
    // service_state reports completion of the reasoning service; `status` is
    // the epistemic verdict and is only meaningful when the service completed.
    if (j && j.service_state && j.service_state !== 'ok') {
      reply.textContent='SHERLOCK: The evidence query service is temporarily unavailable. Try again in a moment.';
    } else if (j && j.status === 'NO_SUPPORT') {
      reply.textContent='SHERLOCK: I do not have enough evidence in this case to support an answer yet.';
    } else if (j && j.status === 'SUPPORTED' && j.answer) {
      reply.textContent='SHERLOCK: ' + j.answer;
    } else {
      reply.textContent='SHERLOCK: The evidence query service returned an unexpected response.';
    }
  }catch(e){
    reply.textContent = e?.status === 401
      ? 'SHERLOCK: Sign in with Google to ask about this case.'
      : 'SHERLOCK: The evidence query service is temporarily unavailable. Try again in a moment.';
  }
  chat.appendChild(reply); chat.scrollTop=chat.scrollHeight;
}

function wireChat(){
  const input=document.getElementById('sherlockInput'); const sendBtn=document.getElementById('sherlockSendBtn');
  if(!input||input.dataset.bound) return; input.dataset.bound='1';
  input.addEventListener('keydown', e=>{ if(e.key==='Enter'){ e.preventDefault(); sendSherlockMessage(); } });
  if(sendBtn) sendBtn.addEventListener('click', sendSherlockMessage);
}

// OCME-082: run token cancels every pending timer the moment the modal closes
let investigationRun = 0;
let stagedFiles = [];
let caseState = { status: 'idle', id: null, error: null };
const EMPTY_STATE_HTML = '<div class="investigation-modal__line"><span class="investigation-modal__timestamp">00:00</span> <span class="agent--system investigation-modal__agent-label">SYSTEM</span><span class="investigation-modal__message">Add files first to begin reconstruction.</span></div><div class="investigation-modal__hint">Use the drop area on the start page, then return to Workspace.</div><button id="addFilesBtn" class="btn btn--primary" style="margin-top:12px">Add files</button>';
function hasStagedFiles(){ return Array.isArray(stagedFiles) && stagedFiles.length > 0; }

const TERMINAL_IDLE_HTML = '<div class="investigation-modal__line"><span class="investigation-modal__timestamp">00:00</span> <span class="agent--system investigation-modal__agent-label">SYSTEM</span><span class="investigation-modal__message">Drop files to begin, then press Start Investigation.</span></div>';

function installStartButton(terminal){
  if(!terminal || document.getElementById('startInvestigationFlowBtn')) return;
  const startBtn = document.createElement('button');
  startBtn.id = 'startInvestigationFlowBtn';
  startBtn.className = 'btn btn--primary';
  startBtn.textContent = 'Start Investigation';
  startBtn.style.marginTop = '12px';
  terminal.appendChild(startBtn);
  startBtn.addEventListener('click', async ()=>{
    startBtn.disabled = true;
    startBtn.textContent = 'Investigating…';
    await runInvestigationSequence();
  });
}

// OCME-094: render the workspace modal body from current staged state.
// Zero staged files -> stable empty-state with a path back to the lander intake.
// Staged files -> show case/evidence/manifest status + the continue/start control.
function renderWorkspaceModalState(){
  const terminal = document.getElementById('investigationTerminal');
  if(!terminal) return;
  if(!hasStagedFiles()){
    terminal.innerHTML = EMPTY_STATE_HTML;
    const addBtn = document.getElementById('addFilesBtn');
    if(addBtn) addBtn.addEventListener('click', ()=>{
      closeInvestigationModal();
      const intake = document.getElementById('file-intake') || document.getElementById('dropZone') || document.getElementById('top');
      if(intake) intake.scrollIntoView({ behavior:'smooth', block:'center' });
    });
    return;
  }
  const names = stagedFiles.map(f=>escapeHtml(f.name)).join(', ');
  let caseLine = 'CASE: ' + escapeHtml(activeCaseId || 'pending');
  if(caseState.status === 'pending'){
    caseLine += ' <span class="investigation-modal__pending">(creating case…)</span>';
  } else if(caseState.status === 'failed'){
    caseLine += ' <span class="investigation-modal__error">(failed: ' + escapeHtml(caseState.error) + ')</span>';
  }
  terminal.innerHTML =
    '<div class="investigation-modal__line"><span class="investigation-modal__timestamp">00:00</span> <span class="agent--system investigation-modal__agent-label">SYSTEM</span><span class="investigation-modal__message">' + caseLine + '</span></div>' +
    '<div class="investigation-modal__line"><span class="investigation-modal__timestamp">00:00</span> <span class="agent--system investigation-modal__agent-label">SYSTEM</span><span class="investigation-modal__message">EVIDENCE: ' + stagedFiles.length + ' file(s) staged</span></div>' +
    '<div class="investigation-modal__line"><span class="investigation-modal__timestamp">00:00</span> <span class="agent--system investigation-modal__agent-label">SYSTEM</span><span class="investigation-modal__message">FILES: ' + names + '</span></div>' +
    '<div class="investigation-modal__line"><span class="investigation-modal__timestamp">00:00</span> <span class="agent--system investigation-modal__agent-label">SYSTEM</span><span class="investigation-modal__message">MANIFEST: ' + (caseState.status === 'ready' ? stagedFiles.length + ' item(s) built' : 'pending') + '</span></div>';
  installStartButton(terminal);
}

function wireInvestigation(modal){
  if(!modal) return;

  const navItems = modal.querySelectorAll('.investigation-nav__item');
  navItems.forEach(item=>{
    item.addEventListener('click', ()=>{
      navItems.forEach(i=>i.classList.remove('active'));
      item.classList.add('active');
    });
  });
  if(navItems.length) navItems[0].classList.add('active');

  document.getElementById('closeInvestigationModal')?.addEventListener('click', closeInvestigationModal);
  document.getElementById('closeInvestigationPopup')?.addEventListener('click', closePopupOnly);
  document.getElementById('exportReportBtn')?.addEventListener('click', closeInvestigationModal);
  document.getElementById('viewChambersBtn')?.addEventListener('click', closePopupOnly);
  makePopupDraggable();
  wireChat();
  document.addEventListener('keydown', (e)=>{
    if(e.key === 'Escape'){
      const p = document.getElementById('investigationPopup');
      if(p && !p.classList.contains('hidden')) closePopupOnly(); else closeInvestigationModal();
    }
  });
}

async function runInvestigationSequence(){
  const terminal = document.getElementById('investigationTerminal');
  if(!terminal) return;
  const runId = investigationRun;
  const alive = ()=> runId === investigationRun;

  const startBtn = document.getElementById('startInvestigationFlowBtn');
  if(startBtn){ startBtn.style.display = 'none'; }

  // OCME-082: reduced-motion path renders everything instantly and RETURNS, so the
  // staged setTimeout chain never runs (it previously ran in parallel -> duplicate lines + flicker)
  const appendState = (message) => {
    if(!alive()) return;
    const line = document.createElement('div');
    line.className = 'investigation-modal__line';
    line.innerHTML = `<span class="investigation-modal__timestamp">00:00</span> <span class="agent--system investigation-modal__agent-label">SYSTEM</span><span class="investigation-modal__message">${escapeHtml(message)}</span>`;
    terminal.appendChild(line);
    terminal.scrollTop = terminal.scrollHeight;
  };

  const showChat = () => {
    if(!alive()) return;
    const chat = document.createElement('div');
    chat.className = 'sherlock-chat show';
    chat.id = 'sherlockChat';
    chat.innerHTML = `
      <div class="sherlock-chat__message">SHERLOCK: Investigation ready. Ask what you want to find in this case's evidence.</div>
      <div class="sherlock-input-row" id="sherlockInputRow">
        <input id="sherlockInput" class="sherlock-input" placeholder="Ask SHERLOCK anything... (Enter to send)" autocomplete="off" />
        <button id="sherlockSendBtn" class="btn btn--primary" style="padding:8px 14px">Send</button>
      </div>
    `;
    terminal.appendChild(chat);
    wireChat();
    const input=document.getElementById('sherlockInput'); if(input) setTimeout(()=>{ if(alive()) input.focus(); },100);
  };

  if(window.matchMedia('(prefers-reduced-motion: reduce)').matches){
    INVESTIGATION_STEPS.forEach((s)=>{ appendState(s.message); });
    showChat();
    return;
  }

  INVESTIGATION_STEPS.forEach((s, idx)=>{
    setTimeout(()=>{
      appendState(s.message);
      if(idx === INVESTIGATION_STEPS.length - 1) showChat();
    }, idx * 400);
  });
}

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
           <div class="drop-inner"><strong>Drop your work here</strong><span>or choose files</span><div class="pills">DOCUMENTS · EMAIL · IMAGES · AUDIO · ARCHIVES</div></div>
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
          <div class="board__axis-wrap">
            <div class="board__axis" id="axis"></div>
            <div class="scrubber" id="scrubber"></div>
          </div>
        </div>
        <div class="board__cards">
          <article class="card" id="card-a" style="--x:5%;--y:5%"><span class="card__tag">CONVERSATION</span><h4>Meeting notes</h4><p>A decision remembered by context.</p></article>
          <article class="card" id="card-b" style="--x:65%;--y:8%"><span class="card__tag">IMAGE</span><h4>Whiteboard photo</h4><p>A visual artifact from the work trail.</p></article>
          <article class="card" id="card-c" style="--x:5%;--y:40%"><span class="card__tag">DOCUMENT</span><h4>Planning draft</h4><p>A document connected to the decision.</p></article>
          <article class="card" id="card-d" style="--x:60%;--y:45%"><span class="card__tag">RESEARCH</span><h4>Thread summary</h4><p>What the archive can support.</p></article>
          <article class="card" id="card-e" style="--x:5%;--y:75%"><span class="card__tag">NOTE</span><h4>Fragment</h4><p>A partial memory to reconstruct from evidence.</p></article>
          <article class="card" id="card-f" style="--x:60%;--y:80%"><span class="card__tag">FILE</span><h4>Workspace export</h4><p>Provided material staged for recovery.</p></article>
        </div>
      </div>
    </div>
  </section>`;

const PROBLEM = `
<section class="section problem" id="problem">
  <h2 class="section__title display">You don't lose the work.<br/>You lose the <em>path back to it.</em></h2>
  <p class="section__lead">What people actually remember:</p>
  <div class="fragments">
    <span class="fragment">“the conversation where we agreed on the price”</span>
    <span class="fragment">“that doc from March, the one with the diagram”</span>
    <span class="fragment">“the email right after the offsite”</span>
    <span class="fragment">“whatever we decided about the launch”</span>
    <span class="fragment">“the file Sarah sent before she left”</span>
  </div>
  <div class="compare">
    <div class="compare__col">
      <h3>Traditional search</h3>
      <p>Finds <em>matching words</em>. You still have to know what you called it, and where you put it.</p>
    </div>
    <div class="compare__col compare__col--accent">
      <h3>SHERLOCK</h3>
      <p><em>Reconstructs context</em>. It finds the conversation, the document, the decision — and shows how they connect.</p>
    </div>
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
    <div class="rail__panel" data-stage="3"><h4>RECONSTRUCT</h4><p>Answers are grounded in the case evidence — not guessed.</p><p class="note">If the evidence does not support an answer, Sherlock says so.</p></div>
    <div class="rail__panel" data-stage="4"><h4>CONNECT</h4><p>Related evidence can be linked explicitly.</p><p class="note">Each link records what it connects.</p></div>
    <div class="rail__panel" data-stage="5"><h4>RECOVER</h4><p>The case file is assembled: registered evidence, case activity, claims, and links in one place.</p><p class="note">Recovery, not retrieval — you get the path back, not just a file.</p></div>
  </div>
</section>`;

const RECOVERY = `
<section class="section recovery" id="recovery">
  <h2 class="section__title display">A recovery, start to finish.</h2>
  <div class="recovery__wrap">
    <div class="recovery__query" id="recoveryQuery"><span class="caret">▍</span></div>
    <div class="recovery__file">
      <div class="casefile">
        <div class="casefile__head">CASE FILE · <span class="casefile__ref">SHK-0479</span></div>
        <div class="casefile__block"><span class="casefile__label">CASE HISTORY</span><p>Everything Sherlock did with the case, in order.</p></div>
        <div class="casefile__block"><span class="casefile__label">EVIDENCE GROUNDING</span><p>Answers cite the registered evidence they rely on.</p></div>
        <div class="casefile__block"><span class="casefile__label">RELATED EVIDENCE</span><p>Registered artifacts shown with the evidence they support.</p></div>
      </div>
    </div>
  </div>
</section>`;

const CAPABILITIES = `
<section class="section caps" id="capabilities">
  <h2 class="section__title display">Capabilities</h2>
  <div class="grid">
    <div class="grid__item"><h4>Ask evidence-bound questions</h4><p>Answers link back to the registered evidence.</p></div>
    <div class="grid__item"><h4>Trace each piece</h4><p>See where each registered artifact was supplied from.</p></div>
    <div class="grid__item"><h4>Inspect case history</h4><p>Review every recorded case operation in order.</p></div>
    <div class="grid__item"><h4>Recover context</h4><p>Get the path back to a decision, not just a file.</p></div>
  </div>
</section>`;

const ARCHIVE = `
<section class="section archive" id="archive">
  <h2 class="section__title display">The archive</h2>
  <p class="section__lead">What counts as evidence:</p>
  <ul class="checklist">
    <li>Documents — specs, contracts, notes, drafts</li>
    <li>Email — threads, forwards, attachments</li>
    <li>Conversations — chat, calls, meetings</li>
    <li>Images — whiteboards, screenshots, scans</li>
    <li>Audio — recordings and transcripts</li>
    <li>Files — exports, dumps, archives</li>
  </ul>
</section>`;

const PRINCIPLES = `
<section class="section principles" id="principles">
  <h2 class="section__title display">Operating principles</h2>
  <ol class="principles__list">
    <li><strong>Reconstruct, don't guess.</strong> Answers are bound to evidence.</li>
    <li><strong>Verify, don't assert.</strong> A source that can't be traced isn't claimed.</li>
    <li><strong>Connect, don't isolate.</strong> Evidence means more when it's linked.</li>
    <li><strong>Recover, don't just retrieve.</strong> You get the path back, not a lone file.</li>
  </ol>
</section>`;

const FAQ = `
<section class="section faq" id="faq">
  <h2 class="section__title display">FAQ</h2>
  <div class="faq__item"><h4>Where does my data go?</h4><p>SHERLOCK works from evidence you provide to the current case.</p></div>
  <div class="faq__item"><h4>What if I only half-remember something?</h4><p>Describe the fragment; SHERLOCK reconstructs only what the evidence can support.</p></div>
  <div class="faq__item"><h4>Is this search?</h4><p>No. Search finds words. SHERLOCK grounds answers in the evidence and shows what supports them.</p></div>
</section>`;

const ACCESS = `
<section class="section access" id="access">
  <h2 class="section__title display">Start a recovery.</h2>
  <p class="section__lead">Request access. We'll reach out with your reference.</p>
  <form id="accessForm" class="access__form" novalidate>
    <input type="email" id="accessEmail" class="field" required placeholder="you@work.com" autocomplete="email"/>
    <textarea id="accessRecover" class="field" rows="3" placeholder="What are you trying to find? (optional)"></textarea>
    <button type="submit" class="btn btn--primary">REQUEST ACCESS</button>
    <p id="accessResult" class="access__result" role="status"></p>
  </form>
</section>`;

const FOOTER = `
<footer class="foot">
  <div class="foot__row"><span>SHERLOCK</span><span id="caseLabel">${activeCaseId?`CASE: ${activeCaseId}`:'CASE: NO ACTIVE CASE'}</span><span class="foot__links"><a href="#system">How it works</a> <a href="#capabilities">Product</a> <a href="#access">Pricing</a> <a href="#faq">FAQ</a></span></div>
  <div class="foot__meta">ARCHEPERSONA // WORKSPACE RECOVERY SYSTEM · Early access · Evidence-bound reconstruction · © ArchePersona</div>
</footer>`;

// OCME-083: explicit hash-route reconciliation. Scrolls only; never re-renders the app.
function routeFromHash(options = {}){
  const raw = window.location.hash || '';
  const hash = raw.replace(/^#/, '');
  const behavior = options.behavior || 'smooth';

  if(!hash || hash === 'top'){
    window.scrollTo({ top: 0, behavior });
    return;
  }

  if(hash === 'workspace=ingestion'){
    openInvestigationModal();
    return;
  }

  const target = document.getElementById(hash);
  if(target) target.scrollIntoView({ behavior, block: 'start' });
}

function render(){
  return HERO + PROBLEM + SYSTEM + RECOVERY + CAPABILITIES + ARCHIVE + PRINCIPLES + FAQ + ACCESS + FOOTER;
}

function wire(){
  const root = document.getElementById('root');
  if(!root) return;
  root.innerHTML = render();
  updateCaseLabel();
  const dz = document.getElementById('dropZone');
  const fi = document.getElementById('fileInput');
  if(dz && fi){
    dz.addEventListener('click', ()=> fi.click());
    dz.addEventListener('dragover', e=>{e.preventDefault(); dz.classList.add('dragover');});
    dz.addEventListener('dragleave', ()=> dz.classList.remove('dragover'));
    dz.addEventListener('drop', async e=>{e.preventDefault(); dz.classList.remove('dragover'); if(e.dataTransfer.files.length) await handleFiles(e.dataTransfer.files);});
    fi.addEventListener('change', async ()=>{ if(fi.files.length) await handleFiles(fi.files);});
  }
  const startBtn = document.getElementById('startInvestigationBtn');
  if(startBtn){
    startBtn.addEventListener('click', (e)=>{
      e.preventDefault();
      openInvestigationModal();
    });
  }
  const signBtn = document.getElementById('signInGoogleBtn');
  const wsBtn = document.getElementById('openWorkspaceBtn');
  const userMenu = document.getElementById('user-menu');
  if(signBtn){
    signBtn.addEventListener('click', async ()=>{
      try{
        const cred = await signInWithPopup(auth, googleProvider);
        const idToken = await cred.user.getIdToken();
        try{ await fetch('/api/auth/google', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({ idToken }) }); }catch(e){ console.error('auth session',e); }
        try{ await ensureCase(); const lbl=document.getElementById('caseLabel'); if(lbl&&activeCaseId) lbl.textContent=`CASE: ${activeCaseId}`; }catch(e){ console.error(e); }
      }catch(e){ console.error(e); if(e?.message) alert(e.message); }
    });
  }
  if(wsBtn){
    wsBtn.addEventListener('click', (event)=>{
      event.preventDefault();
      openInvestigationModal();
      if(window.location.hash !== '#workspace=ingestion'){
        history.pushState('', document.title, '#workspace=ingestion');
      }
    });
  }
  if(typeof onAuthStateChanged === 'function' && auth){
    onAuthStateChanged(auth, async (user)=>{
      const signedIn = !!user;
      if(signBtn) signBtn.style.display = signedIn ? 'none' : '';
      if(auth.currentUser){
        let backendUser = null;
        try{ const r = await fetch('/api/me', { credentials:'include' }); if(r.ok){ backendUser = await r.json(); } }catch(e){}
        const displayName = (backendUser && (backendUser.name || backendUser.email))
          || user.displayName || user.email || '';
        const photoURL = auth.currentUser.photoURL
          || (backendUser && backendUser.picture)
          || '';
        if(userMenu){
          userMenu.hidden = false;
          if(photoURL){
            userMenu.innerHTML = `
              <span style="display:inline-flex;align-items:center;gap:8px;">
                <img src="${photoURL}" alt="${displayName || 'Account'}"
                     style="width:28px;height:28px;border-radius:50%;object-fit:cover;border:1px solid rgba(217,164,65,0.4);"
                     referrerpolicy="no-referrer" />
                <span>${displayName}</span>
              </span>`;
          } else {
            userMenu.textContent = displayName;
          }
          userMenu.style.display = 'inline-flex';
        }
      } else if(userMenu){
        userMenu.hidden = true;
        userMenu.innerHTML = '';
      }
    });
  }
  if(userMenu){
    userMenu.addEventListener('click', async ()=>{
      try{ await signOut(auth); }catch(e){ console.error(e); }
      try{ await fetch('/api/auth/logout', { method:'POST' }); }catch(e){}
      userMenu.innerHTML = '';
    });
  }

  const form = document.getElementById('accessForm');
  if(form){
    form.addEventListener('submit', async (e)=>{
      e.preventDefault();
      const email = document.getElementById('accessEmail').value.trim();
      const recover = document.getElementById('accessRecover').value.trim();
      const out = document.getElementById('accessResult');
      if(!EMAIL_RE.test(email)){ out.textContent = 'A working email address is required.'; out.classList.add('is-error'); return; }
      out.textContent = 'Sending request…'; out.classList.remove('is-error');
      try{
        const r = await fetch('/api/access-request', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({ email, recover }) });
        const j = await r.json();
        if(r.ok && j.ok){ out.textContent = `Request received · reference ${j.reference}`; out.classList.remove('is-error'); form.reset(); }
        else { out.textContent = 'Could not send the request. Try again.'; out.classList.add('is-error'); }
      }catch(err){ out.textContent = 'Could not send the request. Try again.'; out.classList.add('is-error'); }
    });
  }

  const board = document.getElementById('board');
  if(board && 'IntersectionObserver' in window){
    const io = new IntersectionObserver((entries)=>{ entries.forEach(en=>{ if(en.isIntersecting) startBoard(); }); }, { threshold: 0.3 });
    io.observe(board);
  } else if(board){ startBoard(); }

  document.querySelectorAll('.rail input[name="stage"]').forEach(radio=>{
    radio.addEventListener('change', ()=>{
      const n = radio.id.replace('stage-','');
      document.querySelectorAll('.rail__panel').forEach(p=>{ p.style.display = p.getAttribute('data-stage')===n ? 'block' : 'none'; });
    });
  });
  const firstPanel = document.querySelector('.rail__panel[data-stage="1"]'); if(firstPanel) firstPanel.style.display='block';

  // OCME-083: honor the URL hash after the rendered targets exist
  requestAnimationFrame(() => routeFromHash({ behavior: 'auto' }));

  // Guard against duplicate listeners if wire() ever runs more than once
  if(!window.__ocme083HashBound){
    window.addEventListener('hashchange', () => routeFromHash({ behavior: 'smooth' }));
    window.__ocme083HashBound = true;
  }

  // Same-hash CTA clicks must not no-op
  document.querySelectorAll('a[href^="#"]').forEach(anchor => {
    anchor.addEventListener('click', (event)=>{
      const href = anchor.getAttribute('href');
      if(!href || href === '#') return;
      if(window.location.hash === href){
        event.preventDefault();
        routeFromHash({ behavior: 'smooth' });
      }
    });
  });

  runRecoveryTyping();
}

wire();
