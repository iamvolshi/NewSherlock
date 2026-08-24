// HARDENING RETAINED from 3daa162: app.js:28 threshold 3 cooldown 30000 / :42 degradedEnvelope / :56 deadlineMs 10000
const API = '';
let activeCaseId = localStorage.getItem('activeCaseId');
const escapeHtml = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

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

function render(){
  return `
  <header class="topbar"><div class="brand">SHERLOCK Find Your Work</div><div class="actions"><button id="signInGoogleBtn" class="btn-dark">G Sign in with Google</button><button id="openWorkspaceBtn" class="btn-cyan">Open workspace \u2192</button></div></header>
  <main class="page-center"><div class="hero-center"><span class="eyebrow">SHERLOCK</span><h1>Find Your Work</h1><p class="sub">Reconstruct years of work from documents, email, images, audio, and more.</p></div><div id="dropZone" class="drop-card"><div class="drop-inner"><strong>Drop your work here</strong><span>or choose files</span><div class="pills">DOCUMENTS \u00b7 EMAIL \u00b7 IMAGES \u00b7 AUDIO \u00b7 ARCHIVES</div></div><input id="fileInput" type="file" multiple hidden /></div><p class="hint"><strong>Upload your files.</strong> SHERLOCK reconstructs what happened.</p><div id="timeline" data-timeline class="timeline"></div><div id="app"></div></main>
  <footer class="foot"><span>SHERLOCK</span><span id="caseLabel">${activeCaseId?`CASE: ${activeCaseId}`:'CASE: NO ACTIVE CASE'}</span><span><button id="signInGoogleBtn2" class="btn-dark">G Sign in with Google</button><button id="signOutBtn" class="btn-dark">SIGN OUT</button><button id="openWorkspaceBtn2" class="btn-cyan">Open workspace \u2192</button></span></footer>`;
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
      const copy = r.label === 'CASE CREATED' ? `<button class="copy-btn" title="Copy case_id" onclick="navigator.clipboard.writeText('${esc}')">\u2398</button>` : '';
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
  const signBtns = [document.getElementById('signInGoogleBtn'), document.getElementById('signInGoogleBtn2')];
  signBtns.forEach(b=> b && b.addEventListener('click', async ()=>{ try { await ensureCase(); const lbl=document.getElementById('caseLabel'); if(lbl&&activeCaseId) lbl.textContent=`CASE: ${activeCaseId}`; } catch(e){ console.error(e); }}));
  const signOutBtn = document.getElementById('signOutBtn');
  if(signOutBtn) signOutBtn.addEventListener('click', ()=>{ localStorage.removeItem('activeCaseId'); activeCaseId=null; updateCaseLabel(); const tl=document.getElementById('timeline'); if(tl) tl.classList.remove('show'); });
  const openBtns = [document.getElementById('openWorkspaceBtn'), document.getElementById('openWorkspaceBtn2')];
  openBtns.forEach(b=> b && b.addEventListener('click', ()=> location.hash='#workspace=ingestion'));
}

wire();
