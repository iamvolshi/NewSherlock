const escapeHtml = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

function ensureEvidenceSurfaceStyles(){
  if(document.getElementById('sherlockEvidenceSurfaceStyles')) return;
  const style = document.createElement('style');
  style.id = 'sherlockEvidenceSurfaceStyles';
  style.textContent = `
    .sherlock-evidence-surface{
      border:1px solid rgba(217,164,65,0.22);
      background:rgba(9,12,14,0.72);
      border-radius:12px;
      padding:12px;
      margin:10px 0 0;
      font-family:'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size:12px;
      color:var(--text-2,#a9a49b);
      max-height:180px;
      overflow:auto;
    }
    .sherlock-evidence-surface__head{
      display:flex;
      align-items:center;
      justify-content:space-between;
      gap:12px;
      color:var(--text,#f4efe5);
      font-weight:600;
      letter-spacing:.08em;
      text-transform:uppercase;
      font-size:11px;
      margin-bottom:8px;
    }
    .sherlock-evidence-surface__status{
      color:var(--accent,#d9a441);
      white-space:nowrap;
    }
    .sherlock-evidence-surface__section{margin-top:8px;}
    .sherlock-evidence-surface__label{
      color:var(--text,#f4efe5);
      display:block;
      margin-bottom:4px;
      font-size:10px;
      letter-spacing:.08em;
      text-transform:uppercase;
    }
    .sherlock-evidence-surface__chips{display:flex;flex-wrap:wrap;gap:6px;}
    .sherlock-evidence-surface__chip{
      border:1px solid rgba(217,164,65,0.18);
      border-radius:999px;
      padding:3px 7px;
      background:rgba(217,164,65,0.07);
      color:var(--text,#f4efe5);
      max-width:100%;
      overflow:hidden;
      text-overflow:ellipsis;
    }
    .sherlock-evidence-surface__empty{color:#8f8980;}
    .sherlock-evidence-surface__claim{
      border-left:2px solid rgba(217,164,65,0.28);
      padding-left:8px;
      margin-top:5px;
      color:var(--text-2,#a9a49b);
    }
  `;
  document.head.appendChild(style);
}

function currentCaseId(){
  return localStorage.getItem('activeCaseId') || '';
}

async function askCase(caseId, question){
  const controller = new AbortController();
  const timer = setTimeout(()=>controller.abort(), 20000);
  try{
    const r = await fetch(`/api/cases/${encodeURIComponent(caseId)}/ask`, {
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({ question }),
      signal:controller.signal,
    });
    let j = {};
    try{ j = await r.json(); }catch(e){}
    if(!r.ok) throw new Error(j.detail || j.error || `HTTP ${r.status}`);
    return j;
  } finally {
    clearTimeout(timer);
  }
}

function appendLine(messages, className, text){
  const line = document.createElement('div');
  line.className = className;
  line.textContent = text;
  messages.appendChild(line);
  messages.scrollTop = messages.scrollHeight;
  return line;
}

function renderEvidenceSurface(messages, payload){
  ensureEvidenceSurfaceStyles();
  const refs = Array.isArray(payload?.supporting_refs) ? payload.supporting_refs.filter(Boolean) : [];
  const claims = Array.isArray(payload?.claims) ? payload.claims.filter(Boolean) : [];
  const provenance = payload?.provenance && typeof payload.provenance === 'object' ? payload.provenance : null;
  const provenanceAvailable = provenance && provenance.available !== false;
  const provenanceReason = provenance && provenance.reason ? String(provenance.reason) : '';

  const surface = document.createElement('div');
  surface.className = 'sherlock-evidence-surface';
  surface.innerHTML = `
    <div class="sherlock-evidence-surface__head">
      <span>Evidence Surface</span>
      <span class="sherlock-evidence-surface__status">${escapeHtml(payload?.status || 'UNKNOWN')}</span>
    </div>
    <div class="sherlock-evidence-surface__section">
      <span class="sherlock-evidence-surface__label">Supporting refs</span>
      ${refs.length
        ? `<div class="sherlock-evidence-surface__chips">${refs.map(ref=>`<span class="sherlock-evidence-surface__chip">${escapeHtml(ref)}</span>`).join('')}</div>`
        : '<div class="sherlock-evidence-surface__empty">No supporting refs returned.</div>'}
    </div>
    <div class="sherlock-evidence-surface__section">
      <span class="sherlock-evidence-surface__label">Claims</span>
      ${claims.length
        ? claims.map(claim=>`<div class="sherlock-evidence-surface__claim">${escapeHtml(typeof claim === 'string' ? claim : JSON.stringify(claim))}</div>`).join('')
        : '<div class="sherlock-evidence-surface__empty">No claims returned.</div>'}
    </div>
    <div class="sherlock-evidence-surface__section">
      <span class="sherlock-evidence-surface__label">Provenance</span>
      <div>${provenanceAvailable ? 'available' : 'not available'}${provenanceReason ? ` — ${escapeHtml(provenanceReason)}` : ''}</div>
    </div>
  `;
  messages.appendChild(surface);
  messages.scrollTop = messages.scrollHeight;
}

async function handleSherlockSend(event){
  const sendTarget = event.target?.closest?.('#sherlockSendBtn');
  const enterTarget = event.type === 'keydown' && event.key === 'Enter' && event.target?.id === 'sherlockInput';
  if(!sendTarget && !enterTarget) return;

  event.preventDefault();
  event.stopPropagation();
  if(typeof event.stopImmediatePropagation === 'function') event.stopImmediatePropagation();

  const input = document.getElementById('sherlockInput');
  const messages = document.getElementById('sherlockMessages');
  if(!input || !messages) return;

  const question = input.value.trim();
  if(!question) return;

  appendLine(messages, 'sherlock-chat__user', question);
  input.value = '';

  const caseId = currentCaseId();
  if(!caseId){
    appendLine(messages, 'sherlock-chat__msg', 'SHERLOCK: Add evidence to this case first, then ask me what to reconstruct.');
    return;
  }

  const loading = appendLine(messages, 'sherlock-chat__msg', 'SHERLOCK: Checking the current case evidence…');
  try{
    const payload = await askCase(caseId, question);
    if(loading.parentNode) loading.parentNode.removeChild(loading);

    const backendAnswer = String(payload?.answer || '').trim();
    const supported = payload?.status !== 'NO_SUPPORT';
    const answer = supported && backendAnswer
      ? backendAnswer
      : (backendAnswer || 'I do not have enough evidence in this case to support an answer yet.');

    appendLine(messages, 'sherlock-chat__msg', `SHERLOCK: ${answer}`);
    renderEvidenceSurface(messages, payload);
  }catch(err){
    if(loading.parentNode) loading.parentNode.removeChild(loading);
    const detail = err?.name === 'AbortError' ? 'request timed out' : (err?.message || 'query failed');
    appendLine(messages, 'sherlock-chat__msg', `SHERLOCK: The evidence query service is temporarily unavailable. ${detail}`);
  }
}

document.addEventListener('click', handleSherlockSend, true);
document.addEventListener('keydown', handleSherlockSend, true);
