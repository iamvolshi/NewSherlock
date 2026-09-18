// Chat: the SHERLOCK evidence-bound question UI inside the investigation modal.

import { state } from './state.js';
import { api } from './session.js';
import { escapeHtml } from './utils.js';

export function chatHTML() {
  return `
<div class="sherlock-chat show" id="sherlockChat" style="flex:1 1 42%;min-height:220px;overflow:hidden;display:flex;flex-direction:column;margin-top:0;">
  <div class="sherlock-chat__messages" id="sherlockMessages" style="flex:1 1 auto;min-height:0;overflow-y:auto;padding-right:8px;">
    <div class="sherlock-chat__message">SHERLOCK: Investigation ready. Ask what you want reconstructed from this case.</div>
  </div>
  <div class="sherlock-input-row" id="sherlockInputRow" style="flex:0 0 auto;">
    <input id="sherlockInput" class="sherlock-input" placeholder='Try: "the conversation where we decided the launch date"' autocomplete="off" />
    <button id="sherlockSendBtn" class="btn btn--primary" style="padding:8px 14px">Send</button>
  </div>
</div>`;
}

export function removeChat() {
  document.getElementById('sherlockChat')?.remove();
}

export function ensureChat() {
  const terminal = document.getElementById('investigationTerminal');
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

export function wireChat() {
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

function setChatBusy(busy) {
  const input = document.getElementById('sherlockInput');
  const sendBtn = document.getElementById('sherlockSendBtn');
  if (input) input.disabled = busy;
  if (sendBtn) { sendBtn.disabled = busy; sendBtn.textContent = busy ? '…' : 'Send'; }
}

function sendSherlockMessage() {
  const input = document.getElementById('sherlockInput');
  const messages = document.getElementById('sherlockMessages');
  if (!input || !messages || input.disabled) return;
  const text = input.value.trim();
  if (!text) return;

  const userLine = document.createElement('div');
  userLine.className = 'sherlock-chat__user';
  userLine.innerHTML = `<span>${escapeHtml(text)}</span>`;
  messages.appendChild(userLine);
  input.value = '';

  const loading = document.createElement('div');
  loading.className = 'sherlock-chat__msg sherlock-chat__msg--pending';
  loading.textContent = 'SHERLOCK: Checking the current case evidence…';
  messages.appendChild(loading);
  messages.scrollTop = messages.scrollHeight;
  setChatBusy(true);

  if (!state.activeCaseId) {
    setChatBusy(false);
    loading.classList.remove('sherlock-chat__msg--pending');
    loading.textContent = 'SHERLOCK: Add evidence to this case first — use the drop panel on the start page, then ask me again.';
    return;
  }

  api(`/api/cases/${encodeURIComponent(state.activeCaseId)}/ask`, { method: 'POST', body: JSON.stringify({ question: text }), timeoutMs: 20000 })
    .then(j => {
      setChatBusy(false);
      if (loading.parentNode) loading.parentNode.removeChild(loading);
      const serviceState = j && typeof j.service_state === 'string' ? j.service_state : 'unknown';
      const serviceOk = serviceState === 'ok';
      let answer = '';
      if (serviceState === 'auth_required') {
        answer = 'SHERLOCK: Sign in with Google to ask about this case.';
      } else if (!serviceOk) {
        answer = 'SHERLOCK: The evidence query service is temporarily unavailable. Try again in a moment.';
      } else if (j.status === 'NO_SUPPORT') {
        answer = 'SHERLOCK: I do not have enough evidence in this case to support an answer yet. Add the related files to the case and ask again.';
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
      setChatBusy(false);
      if (loading.parentNode) loading.parentNode.removeChild(loading);
      const reply = document.createElement('div');
      reply.className = 'sherlock-chat__msg';
      reply.textContent = 'SHERLOCK: The evidence query service is temporarily unavailable. Try again in a moment.';
      messages.appendChild(reply);
      messages.scrollTop = messages.scrollHeight;
    });
}
