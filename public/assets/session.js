// Session module: Firebase bearer auth, API transport, circuit breaker.
//
// Every case-scoped request carries the verified Firebase bearer token when a
// user is signed in. The backend never trusts a client-supplied identity;
// without a token these endpoints return 401 and the UI asks the user to sign
// in.

import { auth } from './firebase.js';

const API = '';

export const circuitBreaker = {
  failures: 0,
  trippedUntil: 0,
  threshold: 3,
  cooldownMs: 30000,
  trip() { this.failures = 0; this.trippedUntil = Date.now() + this.cooldownMs; },
  isTripped() { return Date.now() < this.trippedUntil; }
};

// Service failure envelope. Deliberately NOT an epistemic answer: `status`
// stays null because the evidence was never evaluated — only the service
// state is reported. The UI must never combine this with "not enough
// evidence" wording; those are different states.
export const degradedEnvelope = (detail, state = 'unavailable') => ({
  ok: false,
  service_state: state,
  question: '',
  status: null,
  answer: '',
  supporting_refs: [],
  claims: [],
  provenance: { available: false, reason: 'service_failure' },
  error: detail
});

export async function authHeaders(extra = {}) {
  const headers = { ...extra };
  try {
    const user = auth.currentUser;
    if (user) headers['Authorization'] = `Bearer ${await user.getIdToken()}`;
  } catch (e) { /* proceed unauthenticated; the backend answers 401 */ }
  return headers;
}

export async function api(path, opts = {}) {
  const deadlineMs = opts.timeoutMs !== undefined ? opts.timeoutMs : 10000;
  const isAsk = path.endsWith('/ask');
  if (isAsk && circuitBreaker.isTripped()) return degradedEnvelope('circuit breaker open');

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), deadlineMs);
  try {
    const r = await fetch(`${API}${path}`, {
      ...opts,
      signal: controller.signal,
      headers: await authHeaders({ 'Content-Type': 'application/json', ...(opts.headers || {}) })
    });
    let j = {};
    try { j = await r.json(); } catch (e) {}
    if (!r.ok) {
      if (r.status >= 500) {
        if (isAsk) {
          circuitBreaker.failures += 1;
          if (circuitBreaker.failures >= circuitBreaker.threshold) circuitBreaker.trip();
        }
        return { ok: false, service_state: 'unavailable', ...j };
      }
      const clientErr = new Error(j.error || j.detail || `HTTP ${r.status}`);
      clientErr.status = r.status;
      throw clientErr;
    }
    if (isAsk && circuitBreaker.failures > 0) circuitBreaker.failures = 0;
    return j;
  } catch (e) {
    const aborted = e.name === 'AbortError';
    if (isAsk) {
      if (!aborted && typeof e.status === 'number' && e.status >= 400 && e.status < 500) {
        const detail = e.message || `HTTP ${e.status}`;
        const state = e.status === 401 ? 'auth_required' : 'client_error';
        return { ok: false, service_state: state, status: null, answer: '', supporting_refs: [], claims: [], provenance: { available: false, reason: state }, error: detail };
      }
      const detail = aborted ? 'request timed out' : (e.message || String(e));
      circuitBreaker.failures += 1;
      if (circuitBreaker.failures >= circuitBreaker.threshold) circuitBreaker.trip();
      return degradedEnvelope(detail, aborted ? 'timed_out' : 'unavailable');
    }
    throw e;
  } finally {
    clearTimeout(timer);
  }
}
