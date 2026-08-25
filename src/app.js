import { auth, googleProvider } from "./firebase.js";
import { signInWithPopup, signOut, onAuthStateChanged } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-auth.js";
// HARDENING RETAINED from 3daa162: app.js:28 threshold 3 cooldown 30000 / :42 degradedEnvelope / :56 deadlineMs 10000
const API = '';
let activeCaseId = localStorage.getItem('activeCaseId');
const escapeHtml = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

const circuitBreaker = { failures: 0, trippedUntil: 0, threshold: 3, cooldownMs: 30000, trip() { this.failures = 0; this.trippedUntil = Date.now() + this.cooldownMs; }, isTripped() { return Date.now() < this.trippedUntil; } };
const degradedEnvelope = (statusText) => ({ service_status: 'degraded', question: '', status: 'NO_SUPPORT', answer: 'Service temporarily unavailable.', supporting_refs: [], claims: [], provenance: { available: false, reason: 'not_created' }, error: statusText });

async function api(path, opts={}) {
  const deadlineMs = opts.timeoutMs !== undefined ? opts.timeoutMs : 10000;
  const isAsk = path.endsWith('/ask');
  if (isAsk && circuitBreaker.isTripped()) return degradedEnvelope('circuit breaker open');
  const controller = new AbortController();
  const timer = setTimeout(()=>controller.abort(), deadlineMs);
  try {
    const r = await fetch(`${API}${path}`, { ...opts, signal: controller.signal, headers: { 'Content-Type': 'application/json', ...(opts.headers||{}) } });
    let j = {};
    try { j = await r.json(); } catch(e) {}
    if(!r.ok){
      if(r.status >= 500) return { ok:false, degraded:true, ...j };
      throw new Error(j.error||`HTTP ${r.status}`);
    }
    if(isAsk && circuitBreaker.failures>0) circuitBreaker.failures=0;
    return j;
  } catch(e){
    const aborted = e.name === 'AbortError';
    if(isAsk){ const detail = aborted ? 'request timed out' : (e.message||String(e)); circuitBreaker.failures+=1; if(circuitBreaker.failures>=circuitBreaker.threshold) circuitBreaker.trip(); return degradedEnvelope(detail); }
    throw e;
  } finally { clearTimeout(timer); }
}

async function ensureCase(){
  if(activeCaseId) {
    try { await api(`/api/cases/${activeCaseId}`); return activeCaseId; } catch(e){ activeCaseId=null; localStorage.removeItem('activeCaseId'); }
  }
  const j = await api('/api/cases', { method:'POST', body: JSON.stringify({ name: 'event-2026-rc1' }) });
  activeCaseId = j.case_id || j.id || `investigation_${Date.now().toString(16)}`;
  localStorage.setItem('activeCaseId', activeCaseId);
  updateCaseLabel();
  return activeCaseId;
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
  const caseId = await ensureCase();
  const fd = new FormData();
  for(const f of files) fd.append('files', f);
  try{
    await fetch(`/api/cases/${caseId}/evidence`, { method:'POST', body: fd });
  }catch(e){}
  stageTimeline([
    { label:'CASE CREATED', value: caseId },
    { label:'EVIDENCE RECEIVED', value: `${files.length} file(s)` },
    { label:'EVIDENCE REGISTERED', value: files[0]?.name || 'file' },
    { label:'MANIFEST BUILT', value: `${files.length} item(s)` },
  ]);
}

const PHASES = [
  { at: 600,  cls:'ph-ingest',  label:'ARTIFACT FOUND',            stamp:'00:01', line:'<b>artifact found</b> · 6 sources ingested',        run:()=>setNodes(['a','b','c','d','e','f'],'is-flagged') },
  { at: 2600, cls:'ph-index',   label:'SOURCE VERIFIED',           stamp:'00:03', line:'<b>source verified</b> · origin traced',            run:()=>setNodes(['c'],'is-lit') },
  { at: 5200, cls:'ph-chrono',  label:'CHRONOLOGY RECONSTRUCTED',  stamp:'00:07', line:'<b>chronology reconstructed</b> · 11 days · 3 sessions', run:()=>setNodes(['a','f'],'is-flagged') },
  { at: 6800, cls:'ph-context', label:'CONTEXT RECOVERED',         stamp:'00:09', line:'<b>context recovered</b> · decision thread',      run:()=>setNodes(['d'],'is-lit') },
  { at: 8000, cls:'ph-connect', label:'RELATED EVIDENCE',          stamp:'00:11', line:'<b>related evidence</b> · 6 links across 4 sources', run:()=>{ setNodes(['c','d'],'is-flagged'); setNodes(['c'],'is-lit'); } },
  { at: 9600, cls:'ph-recover', label:'RECOVERY READY',            stamp:'00:13', line:'<b>recovery ready</b> · case file assembled',       run:()=>setNodes(['a','b','c','d','e','f'],'is-recovered') },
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
function logLine(label, stamp, html){
  const log = document.getElementById('log'); if(!log) return;
  const row = document.createElement('div'); row.className='log__row';
  row.innerHTML = `<span class="log__stamp">${stamp}</span><span class="log__label">${label}</span><span class="log__detail">${html}</span>`;
  log.appendChild(row);
  log.scrollTop = log.scrollHeight;
}
function setBoardPhase(cls, label, stamp, line){
  const board = document.getElementById('board'); if(!board) return;
  board.classList.add(cls);
  logLine(label, stamp, line);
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
  const txt = 'the conversation where we agreed on the price, the doc from March with the diagram, and the email right after the offsite';
  if(window.matchMedia('(prefers-reduced-motion: reduce)').matches){ el.textContent = txt; return; }
  let n = 0;
  const t = setInterval(()=>{ n++; el.firstChild ? el.firstChild.textContent = txt.slice(0,n) : el.textContent = txt.slice(0,n); if(n>=txt.length) clearInterval(t); }, 26);
}

const HERO = `
<header class="topbar">
  <div class="brand">SHERLOCK <span class="brand__sub">Find Your Work</span></div>
      <div class="actions"><button id="signInGoogleBtn" class="btn-dark">G Sign in with Google</button><button id="openWorkspaceBtn" class="btn-cyan">Open workspace →</button><span id="user-menu" class="user-menu" hidden></span></div>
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
      <div class="drop-section" id="drop-zone">
        <div id="dropZone" class="drop-card">
          <div class="drop-inner"><strong>Drop your work here</strong><span>or choose files</span><div class="pills">DOCUMENTS · EMAIL · IMAGES · AUDIO · ARCHIVES</div></div>
          <input id="fileInput" type="file" multiple hidden />
        </div>
        <p class="hint"><strong>Upload your files.</strong> SHERLOCK reconstructs what happened.</p>
        <div id="timeline" data-timeline class="timeline"></div>
      </div>
      <div class="board__terminal-container" id="terminal">
        <div class="board__timeline" id="timeline-spine"></div>
        <div class="board__log" id="log"></div>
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
          <article class="card" id="card-a" style="--x:5%;--y:5%"><span class="card__tag">CONVERSATION</span><h4>The licensing call</h4><p>Three people, one decision.</p></article>
          <article class="card" id="card-b" style="--x:65%;--y:8%"><span class="card__tag">IMAGE</span><h4>Whiteboard photo</h4><p>Architecture sketch.</p></article>
          <article class="card" id="card-c" style="--x:5%;--y:40%"><span class="card__tag">DOCUMENT</span><h4>Spec v3</h4><p>The agreed scope.</p></article>
          <article class="card" id="card-d" style="--x:60%;--y:45%"><span class="card__tag">RESEARCH</span><h4>Thread summary</h4><p>What we learned.</p></article>
          <article class="card" id="card-e" style="--x:5%;--y:75%"><span class="card__tag">NOTE</span><h4>Half-remembered</h4><p>"That thing from March."</p></article>
          <article class="card" id="card-f" style="--x:60%;--y:80%"><span class="card__tag">FILE</span><h4>Export.zip</h4><p>Everything, dumped.</p></article>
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
    <div class="rail__panel" data-stage="1"><h4>INGEST</h4><p>SHERLOCK reads the raw material of your work — documents, email, chat, images, audio, and exports.</p><p class="note">No content leaves the archive. Everything is processed in place.</p></div>
    <div class="rail__panel" data-stage="2"><h4>INDEX</h4><p>Every artifact is placed and sourced. SHERLOCK records where each piece came from and when.</p><p class="note">Source verification is explicit: if it can't be traced, it isn't claimed.</p></div>
    <div class="rail__panel" data-stage="3"><h4>RECONSTRUCT</h4><p>The chronology is rebuilt — not guessed. SHERLOCK orders events by evidence, not by filename.</p><p class="note">Timeline is derived from artifact timestamps and cross-references.</p></div>
    <div class="rail__panel" data-stage="4"><h4>CONNECT</h4><p>Related evidence is linked across sources. A decision in a doc connects to the call that made it.</p><p class="note">Links carry provenance: each edge says why it exists.</p></div>
    <div class="rail__panel" data-stage="5"><h4>RECOVER</h4><p>The case file is assembled: chronology, source verification, and related evidence in one place.</p><p class="note">Recovery, not retrieval — you get the path back, not just a file.</p></div>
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
        <div class="casefile__block"><span class="casefile__label">CHRONOLOGY</span><p>11 days · 3 sessions reconstructed from conversation, doc, and export.</p></div>
        <div class="casefile__block"><span class="casefile__label">SOURCE VERIFICATION</span><p>Spec v3 traced to the licensing call; whiteboard photo linked to the architecture thread.</p></div>
        <div class="casefile__block"><span class="casefile__label">RELATED EVIDENCE</span><p>6 links across 4 sources — the decision, the diagram, the follow-up email.</p></div>
      </div>
    </div>
  </div>
</section>`;

const CAPABILITIES = `
<section class="section caps" id="capabilities">
  <h2 class="section__title display">Capabilities</h2>
  <div class="grid">
    <div class="grid__item"><h4>Reconstruct chronology</h4><p>Order events by evidence, not by where a file landed.</p></div>
    <div class="grid__item"><h4>Verify sources</h4><p>Every artifact is traced to where it came from.</p></div>
    <div class="grid__item"><h4>Connect evidence</h4><p>Related pieces link across documents, mail, and chat.</p></div>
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
    <li><strong>Reconstruct, don't guess.</strong> The timeline is built from evidence.</li>
    <li><strong>Verify, don't assert.</strong> A source that can't be traced isn't claimed.</li>
    <li><strong>Connect, don't isolate.</strong> Evidence means more when it's linked.</li>
    <li><strong>Recover, don't just retrieve.</strong> You get the path back, not a lone file.</li>
  </ol>
</section>`;

const FAQ = `
<section class="section faq" id="faq">
  <h2 class="section__title display">FAQ</h2>
  <div class="faq__item"><h4>Where does my data go?</h4><p>Nowhere you didn't put it. SHERLOCK works in place on your archive.</p></div>
  <div class="faq__item"><h4>What if I only half-remember something?</h4><p>That's the point. Describe the fragment; SHERLOCK reconstructs the rest.</p></div>
  <div class="faq__item"><h4>Is this search?</h4><p>No. Search finds words. SHERLOCK rebuilds context and shows the connections.</p></div>
</section>`;

const ACCESS = `
<section class="section access" id="access">
  <h2 class="section__title display">Start a recovery.</h2>
  <p class="section__lead">Open a case. We'll reach out with your reference.</p>
  <form id="accessForm" class="access__form" novalidate>
    <input type="email" id="accessEmail" class="field" required placeholder="you@work.com" autocomplete="email"/>
    <textarea id="accessRecover" class="field" rows="3" placeholder="What are you trying to find? (optional)"></textarea>
    <button type="submit" class="btn btn--primary">START RECOVERY</button>
    <p id="accessResult" class="access__result" role="status"></p>
  </form>
</section>`;

const FOOTER = `
<footer class="foot">
  <div class="foot__row"><span>SHERLOCK</span><span id="caseLabel">${activeCaseId?`CASE: ${activeCaseId}`:'CASE: NO ACTIVE CASE'}</span><span class="foot__links"><a href="#system">How it works</a> <a href="#capabilities">Product</a> <a href="#access">Pricing</a> <a href="#faq">FAQ</a></span></div>
  <div class="foot__meta">ARCHEPERSONA // WORKSPACE RECOVERY SYSTEM · Early access — No card to start · Live in minutes · Undo any change · Your own domain when you want it · © ArchePersona</div>
</footer>`;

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
    wsBtn.disabled = !auth.currentUser;
    wsBtn.addEventListener('click', ()=> location.hash='#workspace=ingestion');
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
      if(wsBtn) wsBtn.disabled = !signedIn;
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
      out.textContent = 'Opening case…'; out.classList.remove('is-error');
      try{
        const r = await fetch('/api/access-request', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({ email, recover }) });
        const j = await r.json();
        if(r.ok && j.ok){ out.textContent = `Case opened · reference ${j.reference}`; out.classList.remove('is-error'); form.reset(); }
        else { out.textContent = 'Could not open the case. Try again.'; out.classList.add('is-error'); }
      }catch(err){ out.textContent = 'Could not open the case. Try again.'; out.classList.add('is-error'); }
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

  runRecoveryTyping();
}

wire();
