// Centralized mutable state for the Sherlock frontend.
//
// Ownership rule: one module writes each piece of state; others read via
// the exported object.  The orchestrator (app.js) is the only module that
// resets the full state on sign-out.

export const state = {
  activeCaseId: localStorage.getItem('activeCaseId') || '',
  stagedFiles: [],
  caseState: {
    status: localStorage.getItem('activeCaseId') ? 'ready' : 'idle',
    id: localStorage.getItem('activeCaseId') || null,
    error: null
  },
  clientSession: 0,
  caseEvidenceCount: 0,
  explorerSelection: new Set(),
  investigationRun: 0,
  timelineGeneration: 0,
  boardStarted: false,

  // Caches keyed by case id
  reportCache: { caseId: '', payload: null },
  manifestCache: { caseId: '', payload: null },
  fileCache: { caseId: '', payload: null },

  // Upload meter
  uploadPulseTimer: null,
  uploadPulseValue: 0,
  uploadScrollLocked: false,
  lastFiles: [],

  // Fresh-upload isolation
  freshUploadUntil: 0
};
