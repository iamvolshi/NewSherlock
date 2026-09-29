// Case management: create, restore, and track the active SHERLOCK case.

import { state } from './state.js';
import { api } from './session.js';

function makeCaseName() {
  const stamp = new Date().toISOString().replace(/[-:.TZ]/g, '').slice(0, 14);
  const rand = Math.random().toString(36).slice(2, 8);
  return `sherlock-demo-${stamp}-${rand}`;
}

export function setActiveCaseId(caseId) {
  if (!caseId) return;
  state.activeCaseId = caseId;
  localStorage.setItem('activeCaseId', state.activeCaseId);
  state.caseState.status = 'ready';
  state.caseState.id = state.activeCaseId;
  state.caseState.error = null;
  updateCaseLabel();
}

export function updateCaseLabel() {
  const el = document.getElementById('caseLabel');
  if (el) el.textContent = state.activeCaseId ? `CASE: ${state.activeCaseId}` : 'CASE: NO ACTIVE CASE';
}

export async function ensureCase() {
  const session = state.clientSession;
  if (state.activeCaseId) {
    try {
      const snap = await api(`/api/cases/${encodeURIComponent(state.activeCaseId)}`);
      if (session !== state.clientSession) return null;
      if (snap && typeof snap.evidence_count === 'number') state.caseEvidenceCount = snap.evidence_count;
      return state.activeCaseId;
    } catch (e) {
      if (session !== state.clientSession) return null;
      state.activeCaseId = '';
      localStorage.removeItem('activeCaseId');
      state.caseEvidenceCount = 0;
      state.caseState = { status: 'idle', id: null, error: null };
    }
  }

  let lastErr;
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const j = await api('/api/cases', { method: 'POST', body: JSON.stringify({ name: makeCaseName() }) });
      if (session !== state.clientSession) return null;
      const createdId = j && (j.case_id || j.id);
      if (!createdId) throw new Error('Case creation returned no case id');
      setActiveCaseId(createdId);
      state.caseEvidenceCount = 0;
      return state.activeCaseId;
    } catch (e) {
      if (session !== state.clientSession) return null;
      lastErr = e;
    }
  }
  throw lastErr;
}

export async function refreshCaseState() {
  if (!state.activeCaseId) { state.caseEvidenceCount = 0; return; }
  const session = state.clientSession;
  try {
    const snap = await api(`/api/cases/${encodeURIComponent(state.activeCaseId)}`);
    if (session !== state.clientSession) return;
    if (snap && typeof snap.evidence_count === 'number') state.caseEvidenceCount = snap.evidence_count;
  } catch (e) { /* keep the last known count; the modal renders from it */ }
}

export function hasCaseEvidence() {
  return state.stagedFiles.length > 0 || state.caseEvidenceCount > 0;
}

// The backend has confirmed registered evidence in a live case. Staged files
// are not evidence: no fact about the case may be asserted until registration
// succeeded, so the investigation sequence is gated on this, not on staging.
export function caseRegistered() {
  return Boolean(state.activeCaseId && state.caseEvidenceCount > 0);
}
