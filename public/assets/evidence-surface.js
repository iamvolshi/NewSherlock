const escapeHtml = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const NEUTRAL_STEPS = {
  WIGGINS: {
    stamp: '01:00', agent: 'wiggins', label: 'WIGGINS',
    message: 'Gathering provided material — indexing uploaded files',
    what: 'What it is: gathering evidence from the current case. What it is for: surfacing relevant artifacts before modeling.'
  },
  ERIE: {
    stamp: '02:00', agent: 'erie', label: 'ERIE',
    message: 'Building deterministic semantic model — grounding claims to provided evidence',
    what: 'What it is: structuring evidence into a deterministic model. What it is for: anchoring every claim to evidence from this case.'
  },
  WATSON: {
    stamp: '03:00', agent: 'watson', label: 'WATSON',
    message: 'Connecting related evidence — mapping references across the case',
    what: 'What it is: reasoning across the evidence graph. What it is for: revealing how provided artifacts relate to each other.'
  },
  LESTRADE: {
    stamp: '04:00', agent: 'lestrade', label: 'LESTRADE',
    message: 'Evaluating support — checking claims against available evidence',
    what: 'What it is: assessing whether a claim is supported. What it is for: keeping unsupported conclusions out of the answer.'
  },
  MYCROFT: {
    stamp: '05:00', agent: 'mycroft', label: 'MYCROFT',
    message: 'Orchestrating case board — directing attention to the strongest evidence trail',
    what: 'What it is: synthesizing the case board. What it is for: focusing the investigation on the highest-value path.'
  },
  SHERLOCK: {
    stamp: '06:00', agent: 'sherlock', label: 'SHERLOCK',
    message: 'Investigation ready — ask what you want reconstructed',
    what: 'What it is: opening the case-bound question path. What it is for: answering only from current case evidence.'
  }
};

const FAKE_SEQUENCE_RE = /Spec v3|licensing call|licensing chain|Confidence 87|found 247 emails|Export\.zip|hidden threads|pulling text to find decisions/i;

function ensureEvidenceSurfaceStyles(){
  if(document.getElementById('sherlockEvidenceSurfaceStyles')) return;
  const style = document.createElement('style');
  style.id = 'sherlockEvidenceSurfaceStyles';
  style.textContent = `
    .investigation-terminal{
      display:flex !important;
      flex-direction:column !important;
      overflow:hidden !important;
      min-height:0 !important;
    }
    #sherlockInvestigationLog{
      flex:1 1 auto;
      min-height:0;
      overflow-y:auto;
      padding-right:8px;
    }
    .sherlock-chat{
      flex:0 0 auto !important;
      margin-top:14px !important;
      max-height:42vh;
    }
    .sherlock-chat__messages{
      max-height:28vh;
      overflow-y:auto;
      min-height:86px;
    }
    .sherlock-input-row{
      flex:0 0 auto !important;
      position:relative;
      z-index:2;
      background:rgba(7,8,13,0.98);
      padding-top:10px;
    }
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
    .sherlock-evidence-surface__status{color:var(--accent,#d9a441);white-space:nowrap;}
    .sherlock-evidence-surface__section{margin-top:8px;}
    .sherlock-evidence-surface__label{color:var(--text,#f4efe5);display:block;margin-bottom:4px;font-size:10px;letter-spacing:.08em;text-transform:uppercase;}
    .sherlock-evidence-surface__chips{display:flex;flex-wrap:wrap;gap:6px;}
    .sherlock-evidence-surface__chip{border:1px solid rgba(217,164,65,0.18);border-radius:999px;padding:3px 7px;background:rgba(217,164,65,0.07);color:var(--text,#f4efe5);max-width:100%;overflow:hidden;text-overflow:ellipsis;}
    .sherlock-evidence-surface__empty{color:#8f8980;}
    .sherlock-evidence-surface__claim{border-left:2px solid rgba(217,164,65,0.28);padding-left:8px;margin-top:5px;color:var(--text-2,#a9a49b);}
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

function appendInvestigationLine(container, stamp, agent, label, message, what){
  const line = document.createElement('div');
  line.className = 'investigation-modal__line';
  line.dataset.sherlockNeutralized = '1';
  line.innerHTML = `<span class="investigation-modal__timestamp">${escapeHtml(stamp)}</span> <span class="agent--${escapeHtml(agent)} investigation-modal__agent-label">${escapeHtml(label)}</span><span class="investigation-modal__message">${escapeHtml(message)}</span>${what ? ` <span class="investigation-modal__what" style="display:block;margin-top:4px;color:#a9a49b;font-size:11px;">${escapeHtml(what)}</span>` : ''}`;
  container.appendChild(line);
  container.scrollTop = container.scrollHeight;
}

function getStepForLine(line){
  const text = line.textContent || '';
  for(const key of Object.keys(NEUTRAL_STEPS)){
    if(text.includes(key)) return NEUTRAL_STEPS[key];
  }
  return null;
}

function neutralizeFakeLine(line){
  if(!line || line.dataset.sherlockNeutralized === '1') return;
  const text = line.textContent || '';
  if(!FAKE_SEQUENCE_RE.test(text)) return;
  const step = getStepForLine(line);
  if(!step){ line.remove(); return; }
  line.dataset.sherlockNeutralized = '1';
  line.innerHTML = `<span class="investigation-modal__timestamp">${escapeHtml(step.stamp)}</span> <span class="agent--${escapeHtml(step.agent)} investigation-modal__agent-label">${escapeHtml(step.label)}</span><span class="investigation-modal__message">${escapeHtml(step.message)}</span><span class="investigation-modal__what" style="display:block;margin-top:4px;color:#a9a49b;font-size:11px;">${escapeHtml(step.what)}</span>`;
}

function ensureStaticChatLayout(){
  ensureEvidenceSurfaceStyles();
  const terminal = document.getElementById('investigationTerminal');
  if(!terminal) return;

  let log = document.getElementById('sherlockInvestigationLog');
  if(!log){
    log = document.createElement('div');
    log.id = 'sherlockInvestigationLog';
    const children = Array.from(terminal.childNodes);
    for(const child of children){
      if(child.nodeType === 1 && child.id === 'sherlockChat') continue;
      log.appendChild(child);
    }
    terminal.insertBefore(log, terminal.firstChild);
  }

  const chat = document.getElementById('sherlockChat') || terminal.querySelector('.sherlock-chat');
  if(chat && chat.parentElement !== terminal){
    terminal.appendChild(chat);
  }
  if(chat && chat.previousElementSibling !== log){
    terminal.appendChild(chat);
  }

  for(const node of Array.from(terminal.childNodes)){
    if(node === log || node === chat) continue;
    log.appendChild(node);
  }

  log.querySelectorAll('.investigation-modal__line').forEach(neutralizeFakeLine);
}

function ensureChat(terminal){
  let chat = document.getElementById('sherlockChat') || document.querySelector('.sherlock-chat');
  if(chat){
    chat.id = 'sherlockChat';
    terminal.appendChild(chat);
    ensureStaticChatLayout();
    const input = document.getElementById('sherlockInput');
    if(input) input.focus();
    return chat;
  }
  chat = document.createElement('div');
  chat.className = 'sherlock-chat show';
  chat.id = 'sherlockChat';
  chat.innerHTML = `
    <div class="sherlock-chat__messages" id="sherlockMessages">
      <div class="sherlock-chat__message">SHERLOCK: Hello. I'm SHERLOCK. You may know my reputation: I find evidence others miss.<br><br>Tell me what you're trying to recover — a conversation, document, decision, file, or idea — and I'll reconstruct the trail from the evidence you provide.</div>
    </div>
    <div class="sherlock-input-row" id="sherlockInputRow">
      <input id="sherlockInput" class="sherlock-input" placeholder="Ask SHERLOCK anything... (Enter to send)" autocomplete="off" />
      <button id="sherlockSendBtn" class="btn btn--primary" style="padding:8px 14px">Send</button>
    </div>
  `;
  terminal.appendChild(chat);
  ensureStaticChatLayout();
  const input = document.getElementById('sherlockInput');
  if(input) setTimeout(()=>input.focus(), 50);
  return chat;
}

async function handleNeutralInvestigationStart(event){
  const startTarget = event.target?.closest?.('#startInvestigationFlowBtn');
  if(!startTarget) return;

  event.preventDefault();
  event.stopPropagation();
  if(typeof event.stopImmediatePropagation === 'function') event.stopImmediatePropagation();

  const terminal = document.getElementById('investigationTerminal');
  if(!terminal) return;
  ensureStaticChatLayout();
  const log = document.getElementById('sherlockInvestigationLog') || terminal;

  startTarget.disabled = true;
  startTarget.textContent = 'Investigating…';
  startTarget.style.display = 'none';

  for(const step of Object.values(NEUTRAL_STEPS)){
    if(step.label === 'SHERLOCK') continue;
    appendInvestigationLine(log, step.stamp, step.agent, step.label, step.message, step.what);
    await new Promise(resolve=>setTimeout(resolve, window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 250));
  }
  const sherlock = NEUTRAL_STEPS.SHERLOCK;
  appendInvestigationLine(log, sherlock.stamp, sherlock.agent, sherlock.label, sherlock.message, sherlock.what);
  ensureChat(terminal);
}

function scrubWorkspace(){
  ensureStaticChatLayout();
  document.querySelectorAll('.investigation-modal__line').forEach(neutralizeFakeLine);
  document.querySelectorAll('[id^="metric-"]').forEach(el=>{
    if(el.id === 'metric-confidence' && el.textContent === '87%') el.textContent = '0%';
  });
}

let observerStarted = false;
function startWorkspaceObserver(){
  if(observerStarted) return;
  observerStarted = true;
  const observer = new MutationObserver(()=>scrubWorkspace());
  observer.observe(document.documentElement, { childList:true, subtree:true, characterData:true });
  setInterval(scrubWorkspace, 350);
  scrubWorkspace();
}

document.addEventListener('click', handleNeutralInvestigationStart, true);
document.addEventListener('click', handleSherlockSend, true);
document.addEventListener('keydown', handleSherlockSend, true);
startWorkspaceObserver();