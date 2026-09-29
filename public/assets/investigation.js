// Investigation modal: the modal shell, terminal panes, and the staged
// investigation sequence that runs after evidence is uploaded.

import { state } from './state.js';
import { escapeHtml } from './utils.js';
import { refreshCaseState, hasCaseEvidence, caseRegistered } from './cases.js';
import { ensureChat, removeChat } from './chat.js';
import { renderExplorer, renderReports, setActiveNav, showNativeWorkspace, showWorkspaceView, hideWorkspaceView } from './explorer.js';
import { delay } from './utils.js';

// No specialist names here: none of these lines imply execution. They state
// factual system state that is already true by the time the user reaches this
// point (evidence was registered during upload; the manifest exists; the
// reasoning path is wired). Backend proof, not timers, owns the facts.
const INVESTIGATION_STEPS = [
  { message: 'Evidence registered in the case.' },
  { message: 'Case manifest available.' },
  { message: 'Reasoning path ready — answers cite the registered evidence only.' }
];

export function investigationModalHTML() {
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

function lineHTML(stamp, agent, label, message) {
  return `<div class="investigation-modal__line"><span class="investigation-modal__timestamp">${escapeHtml(stamp)}</span> <span class="agent--${escapeHtml(agent)} investigation-modal__agent-label">${escapeHtml(label)}</span><span class="investigation-modal__message">${escapeHtml(message)}</span></div>`;
}

function formatNameList(names) {
  const shown = names.slice(0, 3).join(', ');
  return names.length > 3 ? `${shown} + ${names.length - 3} more` : shown;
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

export function renderWorkspaceModalState() {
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
    agent.innerHTML =
      '<div class="investigation-modal__empty">' +
      '<div class="investigation-modal__empty-icon" aria-hidden="true">\u2395</div>' +
      '<h3>No evidence in this case yet</h3>' +
      '<p>Add documents, email, images, or exports — SHERLOCK reconstructs only from the evidence you provide.</p>' +
      '</div>' +
      '<div class="investigation-modal__hint">Drag files onto the drop panel on the start page, or open it in one click below. Return here and the case is ready to work.</div>' +
      '<button id="addFilesBtn" class="btn btn--primary" style="margin-top:12px">Add files</button>';
    document.getElementById('addFilesBtn')?.addEventListener('click', () => {
      closeInvestigationModal();
      const intake = document.getElementById('file-intake') || document.getElementById('dropZone') || document.getElementById('top');
      if (intake) intake.scrollIntoView({ behavior: 'smooth', block: 'center' });
    });
    return;
  }

  if (!caseRegistered()) {
    // Files are staged but registration failed or is still running. No fact
    // about the case can be asserted yet; offer the concrete next step instead.
    const authRequired = state.caseState.error && /sign in/i.test(state.caseState.error);
    agent.innerHTML =
      lineHTML('00:00', 'system', 'SYSTEM', `FILES STAGED: ${formatNameList(state.stagedFiles.map(f => f.name))}`) +
      (state.caseState.error
        ? lineHTML('00:00', 'system', 'ERROR', state.caseState.error)
        : lineHTML('00:00', 'system', 'SYSTEM', 'Registering evidence…')) +
      `<button id="registerEvidenceBtn" class="btn btn--primary" style="margin-top:12px">${authRequired ? 'Sign in with Google' : 'Retry upload'}</button>`;
    document.getElementById('registerEvidenceBtn')?.addEventListener('click', (event) => {
      event.preventDefault();
      // app.js owns uploads and auth; ask it to register the staged files.
      window.dispatchEvent(new CustomEvent('sherlock:register-evidence', { detail: { mode: authRequired ? 'sign-in' : 'upload' } }));
    });
    return;
  }

  const evidenceLine = state.stagedFiles.length
    ? `EVIDENCE: ${state.stagedFiles.length} file(s) staged`
    : `EVIDENCE: ${state.caseEvidenceCount} registered in case`;
  const stagedNames = state.stagedFiles.map(f => f.name);
  const namesLine = stagedNames.length
    ? lineHTML('00:00', 'system', 'SYSTEM', `FILES: ${formatNameList(stagedNames)}`)
    : '';
  const manifest = state.caseState.status === 'pending'
    ? 'pending'
    : (state.caseEvidenceCount > 0 || state.stagedFiles.length > 0 ? 'available' : 'empty — no evidence registered yet');
  let caseLine = `CASE: ${escapeHtml(state.activeCaseId || 'pending')}`;
  if (state.caseState.status === 'pending') caseLine += ' <span class="investigation-modal__pending">(creating case…)</span>';
  if (state.caseState.status === 'failed') caseLine += ` <span class="investigation-modal__error">(failed: ${escapeHtml(state.caseState.error)})</span>`;

  agent.innerHTML =
    lineHTML('00:00', 'system', 'SYSTEM', caseLine) +
    lineHTML('00:00', 'system', 'SYSTEM', evidenceLine) +
    namesLine +
    lineHTML('00:00', 'system', 'SYSTEM', `MANIFEST: ${manifest}`) +
    '<button id="startInvestigationFlowBtn" class="btn btn--primary" style="margin-top:12px">Start Investigation</button>';

  document.getElementById('startInvestigationFlowBtn')?.addEventListener('click', runInvestigationSequence);
}

export function openInvestigationModal() {
  let modal = document.getElementById('investigationModal');
  if (!modal) {
    document.body.insertAdjacentHTML('beforeend', investigationModalHTML());
    modal = document.getElementById('investigationModal');
    modal.setAttribute('role', 'dialog');
    modal.setAttribute('aria-modal', 'true');
    modal.setAttribute('aria-label', 'SHERLOCK workspace');
    wireInvestigation(modal);
  }
  modal.style.display = 'flex';
  document.body.style.overflow = 'hidden';
  renderWorkspaceModalState();
  document.getElementById('closeInvestigationModal')?.focus();
  refreshCaseState().then(() => {
    const stillOpen = document.getElementById('investigationModal')?.style.display === 'flex';
    const sequenceStarted = !document.getElementById('startInvestigationFlowBtn') && hasCaseEvidence();
    if (stillOpen && !sequenceStarted) renderWorkspaceModalState();
  });
}

export function closeInvestigationModal() {
  state.investigationRun += 1;
  const modal = document.getElementById('investigationModal');
  if (modal) modal.style.display = 'none';
  document.body.style.overflow = '';
  if (window.location.hash === '#workspace=ingestion') {
    history.replaceState('', document.title, window.location.pathname + window.location.search);
  }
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
  if (!caseRegistered()) {
    renderWorkspaceModalState();
    return;
  }
  const agent = getAgentTerminal();
  if (!agent) return;
  const startBtn = document.getElementById('startInvestigationFlowBtn');
  if (startBtn) {
    startBtn.disabled = true;
    startBtn.textContent = 'Opening case…';
  }

  removeChat();
  const runId = ++state.investigationRun;
  const alive = () => runId === state.investigationRun;
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  for (let idx = 0; idx < INVESTIGATION_STEPS.length; idx++) {
    if (!alive()) return;
    agent.insertAdjacentHTML('beforeend', lineHTML('00:00', 'system', 'SYSTEM', INVESTIGATION_STEPS[idx].message));
    agent.scrollTop = agent.scrollHeight;
    if (!reduce) await delay(idx === INVESTIGATION_STEPS.length - 1 ? 220 : 120);
  }

  if (!alive()) return;
  agent.insertAdjacentHTML('beforeend', lineHTML('00:00', 'system', 'SYSTEM', 'Investigation ready — ask what you want to find in this case\'s evidence.'));
  agent.scrollTop = agent.scrollHeight;
  const activeNav = document.querySelector('.investigation-nav__item.active')?.getAttribute('data-nav') || 'mission-control';
  if (activeNav !== 'mission-control') return;
  ensureChat();
}
