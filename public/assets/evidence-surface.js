const escapeHtml = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const STARTED_FLAG = '__sherlockWorkspaceStarted';
const BAD_TEXT_RE = /Spec\s+v3|licensing\s+call|licensing\s+chain|Confidence\s+87|found\s+247\s+emails|Export\.zip|hidden\s+threads|pulling\s+text\s+to\s+find\s+decisions|found\s+3\s+related\s+threads|Opening\s+Chambers/i;
const START_RE = /^(start|starts)\s+investigation$|^investigating/i;

const AGENT_STEPS = [
  ['01:00', 'wiggins', 'WIGGINS', 'Indexing staged evidence'],
  ['02:00', 'erie', 'ERIE', 'Grounding claims to provided evidence'],
  ['03:00', 'watson', 'WATSON', 'Mapping relationships across the case'],
  ['04:00', 'lestrade', 'LESTRADE', 'Checking support against available evidence'],
  ['05:00', 'mycroft', 'MYCROFT', 'Preparing case-bound question path']
];

function injectStyles(){
  let style = document.getElementById('sherlockWorkspaceFixStyles');
  if(!style){
    style = document.createElement('style');
    style.id = 'sherlockWorkspaceFixStyles';
    document.head.appendChild(style);
  }
  style.textContent = `
    .investigation-terminal{
      display:flex !important;
      flex-direction:column !important;
      height:100% !important;
      min-height:0 !important;
      overflow:hidden !important;
      gap:14px !important;
    }
    #sherlockAgentTerminal{
      flex:0 0 42% !important;
      min-height:120px !important;
      max-height:42% !important;
      overflow-y:auto !important;
      padding-right:8px !important;
      padding-bottom:12px !important;
      border-bottom:1px solid rgba(255,255,255,0.08) !important;
    }
    #sherlockChat.sherlock-chat{
      flex:1 1 auto !important;
      min-height:220px !important;
      max-height:none !important;
      display:flex !important;
      flex-direction:column !important;
      overflow:hidden !important;
      margin-top:0 !important;
    }
    #sherlockMessages.sherlock-chat__messages{
      flex:1 1 auto !important;
      min-height:0 !important;
      max-height:none !important;
      overflow-y:auto !important;
      padding-right:8px !important;
    }
    #sherlockInputRow.sherlock-input-row{
      flex:0 0 auto !important;
      margin-top:10px !important;
      padding-top:10px !important;
      background:rgba(7,8,13,0.98) !important;
      position:relative !important;
      z-index:5 !important;
    }
    #startInvestigationFlowBtn,
    #addFilesBtn,
    #closeInvestigationModal,
    .investigation-modal__close{
      pointer-events:auto !important;
      position:relative !important;
      z-index:50 !important;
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
    .sherlock-evidence-surface__head{display:flex;align-items:center;justify-content:space-between;gap:12px;color:var(--text,#f4efe5);font-weight:600;letter-spacing:.08em;text-transform:uppercase;font-size:11px;margin-bottom:8px;}
    .sherlock-evidence-surface__status{color:var(--accent,#d9a441);white-space:nowrap;}
    .sherlock-evidence-surface__section{margin-top:8px;}
    .sherlock-evidence-surface__label{color:var(--text,#f4efe5);display:block;margin-bottom:4px;font-size:10px;letter-spacing:.08em;text-transform:uppercase;}
    .sherlock-evidence-surface__chips{display:flex;flex-wrap:wrap;gap:6px;}
    .sherlock-evidence-surface__chip{border:1px solid rgba(217,164,65,0.18);border-radius:999px;padding:3px 7px;background:rgba(217,164,65,0.07);color:var(--text,#f4efe5);max-width:100%;overflow:hidden;text-overflow:ellipsis;}
    .sherlock-evidence-surface__empty{color:#8f8980;}
    .sherlock-evidence-surface__claim{border-left:2px solid rgba(217,164,65,0.28);padding-left:8px;margin-top:5px;color:var(--text-2,#a9a49b);}
  `;
}

function terminal(){ return document.getElementById('investigationTerminal'); }
function currentCaseId(){ return localStorage.getItem('activeCaseId') || ''; }

function chatHTML(){
  return `
    <div class="sherlock-chat__messages" id="sherlockMessages">
      <div class="sherlock-chat__message">SHERLOCK: Hello. I'm SHERLOCK. You may know my reputation: I find evidence others miss.<br><br>Tell me what you're trying to recover — a conversation, document, decision, file, or idea — and I'll reconstruct the trail from the evidence you provide.</div>
    </div>
    <div class="sherlock-input-row" id="sherlockInputRow">
      <input id="sherlockInput" class="sherlock-input" placeholder="Ask SHERLOCK anything... (Enter to send)" autocomplete="off" />
      <button id="sherlockSendBtn" class="btn btn--primary" style="padding:8px 14px">Send</button>
    </div>
  `;
}

function lineHTML([stamp, agent, label, message]){
  return `<span class="investigation-modal__timestamp">${escapeHtml(stamp)}</span> <span class="agent--${escapeHtml(agent)} investigation-modal__agent-label">${escapeHtml(label)}</span><span class="investigation-modal__message">${escapeHtml(message)}</span>`;
}

function ensureAgentPane(){
  const t = terminal();
  if(!t) return null;
  let pane = document.getElementById('sherlockAgentTerminal');
  if(!pane){
    pane = document.createElement('div');
    pane.id = 'sherlockAgentTerminal';
    t.insertBefore(pane, t.firstChild);
  }
  return pane;
}

function ensureChatPane(){
  const t = terminal();
  if(!t) return null;
  let chat = document.getElementById('sherlockChat') || t.querySelector('.sherlock-chat');
  if(!chat){
    chat = document.createElement('div');
    chat.id = 'sherlockChat';
    chat.className = 'sherlock-chat show';
    chat.innerHTML = chatHTML();
  } else {
    chat.id = 'sherlockChat';
    chat.classList.add('show');
    if(!chat.querySelector('#sherlockMessages') || !chat.querySelector('#sherlockInputRow')){
      chat.innerHTML = chatHTML();
    }
  }
  t.appendChild(chat);
  return chat;
}

function moveWorkspaceChildren(){
  injectStyles();
  const t = terminal();
  if(!t) return;
  const pane = ensureAgentPane();
  let chat = document.getElementById('sherlockChat') || t.querySelector('.sherlock-chat');

  for(const child of Array.from(t.childNodes)){
    if(child === pane || child === chat) continue;
    if(child.nodeType === 1 && child.classList.contains('sherlock-chat')){
      chat = child;
      chat.id = 'sherlockChat';
      continue;
    }
    pane.appendChild(child);
  }

  if(chat){
    chat.id = 'sherlockChat';
    t.appendChild(chat);
  }
  cleanBadText(t);
}

function cleanBadText(root){
  root.querySelectorAll('.investigation-modal__what').forEach(node => node.remove());
  root.querySelectorAll('.investigation-modal__line').forEach(line => {
    const text = line.textContent || '';
    if(!BAD_TEXT_RE.test(text)) return;
    const label = (line.querySelector('.investigation-modal__agent-label')?.textContent || '').trim();
    const step = AGENT_STEPS.find(item => item[2] === label);
    if(step){
      line.dataset.sherlockClean = '1';
      line.innerHTML = lineHTML(step);
    } else {
      line.remove();
    }
  });
  root.querySelectorAll('.sherlock-chat__msg,.sherlock-chat__message').forEach(node => {
    if(BAD_TEXT_RE.test(node.textContent || '')) node.remove();
  });
}

function renderNeutralSequence(){
  moveWorkspaceChildren();
  const pane = ensureAgentPane();
  if(!pane) return;
  window[STARTED_FLAG] = true;
  pane.querySelectorAll('#startInvestigationFlowBtn, button').forEach(btn => {
    if(isStartButton(btn)) btn.remove();
  });
  cleanBadText(pane);
  if(!pane.dataset.neutralSequenceComplete){
    pane.dataset.neutralSequenceComplete = '1';
    for(const step of AGENT_STEPS){
      const line = document.createElement('div');
      line.className = 'investigation-modal__line';
      line.dataset.sherlockClean = '1';
      line.innerHTML = lineHTML(step);
      pane.appendChild(line);
    }
    pane.scrollTop = pane.scrollHeight;
  }
  ensureChatPane();
  moveWorkspaceChildren();
  const input = document.getElementById('sherlockInput');
  if(input) setTimeout(() => input.focus(), 50);
}

function closeWorkspace(){
  const modal = document.getElementById('investigationModal');
  if(modal) modal.style.display = 'none';
  document.body.style.overflow = '';
  const startBtn = document.getElementById('startInvestigationBtn');
  if(startBtn) startBtn.style.display = '';
  const popup = document.getElementById('investigationPopup');
  if(popup) popup.classList.add('hidden');
  if(window.location.hash === '#workspace=ingestion'){
    history.pushState('', document.title, window.location.pathname + window.location.search);
  }
}

function goToFileIntake(){
  closeWorkspace();
  const target = document.getElementById('file-intake') || document.getElementById('dropZone') || document.getElementById('top');
  if(target) target.scrollIntoView({ behavior:'smooth', block:'center' });
  const input = document.getElementById('fileInput');
  if(input) setTimeout(() => input.click(), 250);
}

function isStartButton(node){
  if(!node || node.nodeType !== 1) return false;
  const el = node.closest?.('button, a, [role="button"]');
  if(!el) return false;
  if(el.id === 'startInvestigationFlowBtn') return true;
  if(el.closest('#investigationModal')){
    const text = (el.textContent || '').trim().replace(/\s+/g, ' ');
    return START_RE.test(text);
  }
  return false;
}

function isAddFilesButton(node){
  const el = node?.closest?.('#addFilesBtn, button, a, [role="button"]');
  if(!el || !el.closest('#investigationModal')) return false;
  return el.id === 'addFilesBtn' || /^add\s+files$/i.test((el.textContent || '').trim().replace(/\s+/g, ' '));
}

function isCloseButton(node){
  const el = node?.closest?.('#closeInvestigationModal, .investigation-modal__close, button, [role="button"]');
  if(!el || !el.closest('#investigationModal')) return false;
  return el.id === 'closeInvestigationModal' || el.classList.contains('investigation-modal__close') || (el.getAttribute('aria-label') || '').toLowerCase() === 'close' || (el.textContent || '').trim() === '✕';
}

async function askCase(caseId, question){
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 20000);
  try{
    const r = await fetch(`/api/cases/${encodeURIComponent(caseId)}/ask`, {
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({ question }),
      signal:controller.signal,
    });
    let payload = {};
    try{ payload = await r.json(); }catch(e){}
    if(!r.ok) throw new Error(payload.detail || payload.error || `HTTP ${r.status}`);
    return payload;
  } finally {
    clearTimeout(timer);
  }
}

function appendChatLine(messages, className, text){
  const line = document.createElement('div');
  line.className = className;
  line.textContent = text;
  messages.appendChild(line);
  messages.scrollTop = messages.scrollHeight;
  return line;
}

function renderEvidenceSurface(messages, payload){
  const refs = Array.isArray(payload?.supporting_refs) ? payload.supporting_refs.filter(Boolean) : [];
  const claims = Array.isArray(payload?.claims) ? payload.claims.filter(Boolean) : [];
  const provenance = payload?.provenance && typeof payload.provenance === 'object' ? payload.provenance : null;
  const provenanceAvailable = provenance && provenance.available !== false;
  const provenanceReason = provenance && provenance.reason ? String(provenance.reason) : '';
  const surface = document.createElement('div');
  surface.className = 'sherlock-evidence-surface';
  surface.innerHTML = `
    <div class="sherlock-evidence-surface__head"><span>Evidence Surface</span><span class="sherlock-evidence-surface__status">${escapeHtml(payload?.status || 'UNKNOWN')}</span></div>
    <div class="sherlock-evidence-surface__section"><span class="sherlock-evidence-surface__label">Supporting refs</span>${refs.length ? `<div class="sherlock-evidence-surface__chips">${refs.map(ref => `<span class="sherlock-evidence-surface__chip">${escapeHtml(ref)}</span>`).join('')}</div>` : '<div class="sherlock-evidence-surface__empty">No supporting refs returned.</div>'}</div>
    <div class="sherlock-evidence-surface__section"><span class="sherlock-evidence-surface__label">Claims</span>${claims.length ? claims.map(claim => `<div class="sherlock-evidence-surface__claim">${escapeHtml(typeof claim === 'string' ? claim : JSON.stringify(claim))}</div>`).join('') : '<div class="sherlock-evidence-surface__empty">No claims returned.</div>'}</div>
    <div class="sherlock-evidence-surface__section"><span class="sherlock-evidence-surface__label">Provenance</span><div>${provenanceAvailable ? 'available' : 'not available'}${provenanceReason ? ` — ${escapeHtml(provenanceReason)}` : ''}</div></div>
  `;
  messages.appendChild(surface);
  messages.scrollTop = messages.scrollHeight;
}

async function sendSherlockQuestion(event){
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

  appendChatLine(messages, 'sherlock-chat__user', question);
  input.value = '';

  const caseId = currentCaseId();
  if(!caseId){
    appendChatLine(messages, 'sherlock-chat__msg', 'SHERLOCK: Add evidence to this case first, then ask me what to reconstruct.');
    return;
  }

  const loading = appendChatLine(messages, 'sherlock-chat__msg', 'SHERLOCK: Checking the current case evidence…');
  try{
    const payload = await askCase(caseId, question);
    if(loading.parentNode) loading.parentNode.removeChild(loading);
    const backendAnswer = String(payload?.answer || '').trim();
    const supported = payload?.status !== 'NO_SUPPORT';
    const answer = supported && backendAnswer ? backendAnswer : (backendAnswer || 'I do not have enough evidence in this case to support an answer yet.');
    appendChatLine(messages, 'sherlock-chat__msg', `SHERLOCK: ${answer}`);
    renderEvidenceSurface(messages, payload);
  }catch(err){
    if(loading.parentNode) loading.parentNode.removeChild(loading);
    const detail = err?.name === 'AbortError' ? 'request timed out' : (err?.message || 'query failed');
    appendChatLine(messages, 'sherlock-chat__msg', `SHERLOCK: The evidence query service is temporarily unavailable. ${detail}`);
  }
}

function handleWorkspaceClick(event){
  if(isCloseButton(event.target)){
    event.preventDefault();
    event.stopPropagation();
    if(typeof event.stopImmediatePropagation === 'function') event.stopImmediatePropagation();
    closeWorkspace();
    return;
  }
  if(isAddFilesButton(event.target)){
    event.preventDefault();
    event.stopPropagation();
    if(typeof event.stopImmediatePropagation === 'function') event.stopImmediatePropagation();
    goToFileIntake();
    return;
  }
  if(isStartButton(event.target)){
    event.preventDefault();
    event.stopPropagation();
    if(typeof event.stopImmediatePropagation === 'function') event.stopImmediatePropagation();
    renderNeutralSequence();
  }
}

function repairWorkspace(){
  const t = terminal();
  if(!t) return;
  moveWorkspaceChildren();
  cleanBadText(t);
  if(window[STARTED_FLAG] || /Ready for reconstruction questions|Investigation ready/i.test(t.textContent || '')){
    ensureChatPane();
  }
}

document.addEventListener('click', handleWorkspaceClick, true);
document.addEventListener('click', sendSherlockQuestion, true);
document.addEventListener('keydown', sendSherlockQuestion, true);

const observer = new MutationObserver(repairWorkspace);
observer.observe(document.documentElement, { childList:true, subtree:true });
setInterval(repairWorkspace, 500);
repairWorkspace();