const escapeHtml = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const NEUTRAL_STEPS = [
  ['01:00', 'wiggins', 'WIGGINS', 'Gathering provided material — indexing uploaded files', 'What it is: gathering evidence from the current case. What it is for: surfacing relevant artifacts before modeling.'],
  ['02:00', 'erie', 'ERIE', 'Building deterministic semantic model — grounding claims to provided evidence', 'What it is: structuring evidence into a deterministic model. What it is for: anchoring every claim to evidence from this case.'],
  ['03:00', 'watson', 'WATSON', 'Connecting related evidence — mapping references across the case', 'What it is: reasoning across the evidence graph. What it is for: revealing how provided artifacts relate to each other.'],
  ['04:00', 'lestrade', 'LESTRADE', 'Evaluating support — checking claims against available evidence', 'What it is: assessing whether a claim is supported. What it is for: keeping unsupported conclusions out of the answer.'],
  ['05:00', 'mycroft', 'MYCROFT', 'Orchestrating case board — directing attention to the strongest evidence trail', 'What it is: synthesizing the case board. What it is for: focusing the investigation on the highest-value path.'],
  ['06:00', 'sherlock', 'SHERLOCK', 'Investigation ready — ask what you want reconstructed', 'What it is: opening the case-bound question path. What it is for: answering only from current case evidence.']
];

const FAKE_RE = /Spec\s*v3|licensing\s*call|licensing\s*chain|Confidence\s*87|found\s*247\s*emails|Export\.zip|hidden\s*threads|pulling\s*text\s*to\s*find\s*decisions|Found\s*3\s*related\s*threads|Opening\s*Chambers/i;
const STEP_LABEL_RE = /\b(WIGGINS|ERIE|WATSON|LESTRADE|MYCROFT|SHERLOCK)\b/;

function stepForText(text){
  const match = String(text || '').match(STEP_LABEL_RE);
  if(!match) return null;
  return NEUTRAL_STEPS.find(step => step[2] === match[1]) || null;
}

function ensureStyles(){
  if(document.getElementById('sherlockEvidenceSurfaceStyles')) return;
  const style = document.createElement('style');
  style.id = 'sherlockEvidenceSurfaceStyles';
  style.textContent = `
    .investigation-terminal{display:flex!important;flex-direction:column!important;overflow:hidden!important;min-height:0!important;height:100%!important;}
    #sherlockAgentTerminal{flex:1 1 46%!important;min-height:140px!important;overflow-y:auto!important;padding-right:8px!important;border-bottom:1px solid rgba(255,255,255,.08)!important;margin-bottom:14px!important;padding-bottom:12px!important;}
    #sherlockChat{flex:1 1 54%!important;min-height:180px!important;display:flex!important;flex-direction:column!important;overflow:hidden!important;margin-top:0!important;}
    #sherlockMessages{flex:1 1 auto!important;min-height:0!important;overflow-y:auto!important;padding-right:8px!important;}
    #sherlockInputRow{flex:0 0 auto!important;position:relative!important;z-index:3!important;background:rgba(7,8,13,.98)!important;padding-top:10px!important;margin-top:10px!important;}
    .sherlock-evidence-surface{border:1px solid rgba(217,164,65,.22);background:rgba(9,12,14,.72);border-radius:12px;padding:12px;margin:10px 0 0;font-family:'JetBrains Mono',ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;color:var(--text-2,#a9a49b);max-height:180px;overflow:auto;}
    .sherlock-evidence-surface__head{display:flex;align-items:center;justify-content:space-between;gap:12px;color:var(--text,#f4efe5);font-weight:600;letter-spacing:.08em;text-transform:uppercase;font-size:11px;margin-bottom:8px;}
    .sherlock-evidence-surface__status{color:var(--accent,#d9a441);white-space:nowrap;}
    .sherlock-evidence-surface__section{margin-top:8px;}
    .sherlock-evidence-surface__label{color:var(--text,#f4efe5);display:block;margin-bottom:4px;font-size:10px;letter-spacing:.08em;text-transform:uppercase;}
    .sherlock-evidence-surface__chips{display:flex;flex-wrap:wrap;gap:6px;}
    .sherlock-evidence-surface__chip{border:1px solid rgba(217,164,65,.18);border-radius:999px;padding:3px 7px;background:rgba(217,164,65,.07);color:var(--text,#f4efe5);max-width:100%;overflow:hidden;text-overflow:ellipsis;}
    .sherlock-evidence-surface__empty{color:#8f8980;}
    .sherlock-evidence-surface__claim{border-left:2px solid rgba(217,164,65,.28);padding-left:8px;margin-top:5px;color:var(--text-2,#a9a49b);}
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

function appendLine(parent, className, text){
  const line = document.createElement('div');
  line.className = className;
  line.textContent = text;
  parent.appendChild(line);
  parent.scrollTop = parent.scrollHeight;
  return line;
}

function renderEvidenceSurface(messages, payload){
  ensureStyles();
  const refs = Array.isArray(payload?.supporting_refs) ? payload.supporting_refs.filter(Boolean) : [];
  const claims = Array.isArray(payload?.claims) ? payload.claims.filter(Boolean) : [];
  const provenance = payload?.provenance && typeof payload.provenance === 'object' ? payload.provenance : null;
  const provenanceAvailable = provenance && provenance.available !== false;
  const provenanceReason = provenance && provenance.reason ? String(provenance.reason) : '';
  const surface = document.createElement('div');
  surface.className = 'sherlock-evidence-surface';
  surface.innerHTML = `
    <div class="sherlock-evidence-surface__head"><span>Evidence Surface</span><span class="sherlock-evidence-surface__status">${escapeHtml(payload?.status || 'UNKNOWN')}</span></div>
    <div class="sherlock-evidence-surface__section"><span class="sherlock-evidence-surface__label">Supporting refs</span>${refs.length ? `<div class="sherlock-evidence-surface__chips">${refs.map(ref=>`<span class="sherlock-evidence-surface__chip">${escapeHtml(ref)}</span>`).join('')}</div>` : '<div class="sherlock-evidence-surface__empty">No supporting refs returned.</div>'}</div>
    <div class="sherlock-evidence-surface__section"><span class="sherlock-evidence-surface__label">Claims</span>${claims.length ? claims.map(claim=>`<div class="sherlock-evidence-surface__claim">${escapeHtml(typeof claim === 'string' ? claim : JSON.stringify(claim))}</div>`).join('') : '<div class="sherlock-evidence-surface__empty">No claims returned.</div>'}</div>
    <div class="sherlock-evidence-surface__section"><span class="sherlock-evidence-surface__label">Provenance</span><div>${provenanceAvailable ? 'available' : 'not available'}${provenanceReason ? ` — ${escapeHtml(provenanceReason)}` : ''}</div></div>
  `;
  messages.appendChild(surface);
  messages.scrollTop = messages.scrollHeight;
}

function neutralLineHTML(step){
  const [stamp, agent, label, message, what] = step;
  return `<span class="investigation-modal__timestamp">${escapeHtml(stamp)}</span> <span class="agent--${escapeHtml(agent)} investigation-modal__agent-label">${escapeHtml(label)}</span><span class="investigation-modal__message">${escapeHtml(message)}</span><span class="investigation-modal__what" style="display:block;margin-top:4px;color:#a9a49b;font-size:11px;">${escapeHtml(what)}</span>`;
}

function appendInvestigationLine(parent, step){
  const line = document.createElement('div');
  line.className = 'investigation-modal__line';
  line.dataset.sherlockNeutralized = '1';
  line.innerHTML = neutralLineHTML(step);
  parent.appendChild(line);
  parent.scrollTop = parent.scrollHeight;
}

function cleanAgentPane(agentPane){
  const seen = new Set();
  for(const node of Array.from(agentPane.querySelectorAll('.investigation-modal__line'))){
    const text = node.textContent || '';
    if(FAKE_RE.test(text)){
      const step = stepForText(text);
      if(step){
        node.innerHTML = neutralLineHTML(step);
        node.dataset.sherlockNeutralized = '1';
      } else {
        node.remove();
        continue;
      }
    }
    const labelMatch = (node.textContent || '').match(STEP_LABEL_RE);
    if(labelMatch){
      if(seen.has(labelMatch[1])) node.remove();
      else seen.add(labelMatch[1]);
    }
  }
}

function removeFakeChat(chat){
  if(!chat) return;
  chat.querySelectorAll('.sherlock-chat__msg, .sherlock-chat__message').forEach(node=>{
    if(FAKE_RE.test(node.textContent || '')) node.remove();
  });
}

function ensureSplitPanes(){
  ensureStyles();
  const terminal = document.getElementById('investigationTerminal');
  if(!terminal) return null;

  let agentPane = document.getElementById('sherlockAgentTerminal');
  if(!agentPane){
    agentPane = document.createElement('div');
    agentPane.id = 'sherlockAgentTerminal';
    terminal.insertBefore(agentPane, terminal.firstChild);
  }

  let chat = document.getElementById('sherlockChat') || terminal.querySelector('.sherlock-chat');
  if(chat){
    chat.id = 'sherlockChat';
    terminal.appendChild(chat);
  }

  for(const child of Array.from(terminal.childNodes)){
    if(child === agentPane || child === chat) continue;
    if(child.nodeType === 1 && child.classList.contains('sherlock-chat')){
      chat = child;
      chat.id = 'sherlockChat';
      terminal.appendChild(chat);
      continue;
    }
    agentPane.appendChild(child);
  }

  if(chat && chat !== terminal.lastElementChild) terminal.appendChild(chat);
  cleanAgentPane(agentPane);
  removeFakeChat(chat);
  return { terminal, agentPane, chat };
}

function ensureChat(){
  const parts = ensureSplitPanes();
  if(!parts) return null;
  let { terminal, chat } = parts;
  if(!chat){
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
  }
  ensureSplitPanes();
  const input = document.getElementById('sherlockInput');
  if(input) setTimeout(()=>input.focus(), 30);
  return chat;
}

async function handleNeutralStart(event){
  const start = event.target?.closest?.('#startInvestigationFlowBtn');
  if(!start) return;
  event.preventDefault();
  event.stopPropagation();
  if(typeof event.stopImmediatePropagation === 'function') event.stopImmediatePropagation();

  const parts = ensureSplitPanes();
  if(!parts) return;
  const { agentPane } = parts;
  start.disabled = true;
  start.textContent = 'Investigating…';
  start.style.display = 'none';

  agentPane.querySelectorAll('.investigation-modal__line').forEach(node=>{
    const text = node.textContent || '';
    if(STEP_LABEL_RE.test(text) || FAKE_RE.test(text)) node.remove();
  });

  for(const step of NEUTRAL_STEPS){
    appendInvestigationLine(agentPane, step);
    await new Promise(resolve=>setTimeout(resolve, window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 180));
  }
  ensureChat();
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
    const answer = supported && backendAnswer ? backendAnswer : (backendAnswer || 'I do not have enough evidence in this case to support an answer yet.');
    appendLine(messages, 'sherlock-chat__msg', `SHERLOCK: ${answer}`);
    renderEvidenceSurface(messages, payload);
  }catch(err){
    if(loading.parentNode) loading.parentNode.removeChild(loading);
    const detail = err?.name === 'AbortError' ? 'request timed out' : (err?.message || 'query failed');
    appendLine(messages, 'sherlock-chat__msg', `SHERLOCK: The evidence query service is temporarily unavailable. ${detail}`);
  }
}

function watchWorkspace(){
  ensureSplitPanes();
  const terminal = document.getElementById('investigationTerminal');
  if(!terminal || terminal.dataset.sherlockWatcherBound === '1') return;
  terminal.dataset.sherlockWatcherBound = '1';
  const observer = new MutationObserver(()=>{
    ensureSplitPanes();
  });
  observer.observe(terminal, { childList:true, subtree:true, characterData:true });
}

document.addEventListener('click', handleNeutralStart, true);
document.addEventListener('click', handleSherlockSend, true);
document.addEventListener('keydown', handleSherlockSend, true);
setInterval(watchWorkspace, 250);
watchWorkspace();
