import { auth } from "./firebase.js";

// Keep browser requests aligned with backend contracts without changing the
// application bundle. Firebase owns browser auth state; /api/me verifies the
// current Firebase ID token and does not rely on a server-side session cookie.
const nativeFetch = window.fetch.bind(window);

async function responseError(response) {
  let body = {};
  try { body = await response.clone().json(); } catch (e) {}
  return new Error(body.error || body.detail || `HTTP ${response.status}`);
}

window.fetch = async (input, init = {}) => {
  const url = typeof input === 'string' ? input : (input && input.url) || '';
  const method = String(init.method || (input instanceof Request ? input.method : 'GET')).toUpperCase();
  const isApi = url.startsWith('/api/') || url.includes('/api/');
  const isAsk = /\/api\/cases\/[^/?]+\/ask(?:[?#]|$)/.test(url);
  const isCaseCreate = method === 'POST' && /\/api\/cases(?:[?#]|$)/.test(url);
  const isAuthHandshake = method === 'POST' && /\/api\/auth\/google(?:[?#]|$)/.test(url);

  // Ownership: every case-scoped request carries the verified bearer token
  // when a user is signed in. The backend never trusts a client-supplied id;
  // without a token these endpoints return 401 and the UI asks the user to
  // sign in.
  const isCaseApi = /\/api\/cases(?:[/?#]|$)/.test(url);
  const isMe = url.endsWith('/api/me') || url.includes('/api/me?');

  let requestInit = init;
  if (isCaseApi || isMe) {
    const user = auth.currentUser;
    if (user) {
      const token = await user.getIdToken();
      const headers = new Headers(init.headers || (input instanceof Request ? input.headers : undefined));
      headers.set('Authorization', `Bearer ${token}`);
      requestInit = { ...init, headers };
    }
  }

  const response = await nativeFetch(input, requestInit);

  // The Google sign-in flow treats fetch completion as a successful backend
  // handshake. HTTP failures do not reject fetch by themselves, so surface
  // them here instead of allowing the UI to continue with an unverified
  // backend identity.
  if (isAuthHandshake && !response.ok) {
    throw await responseError(response);
  }

  // Only the evidence-query endpoint has a deliberate degraded-response path.
  // Other API 5xx responses are failures and must not be mistaken for usable
  // payloads by app.js (notably case creation).
  if (isApi && !isAsk && response.status >= 500) {
    throw await responseError(response);
  }

  // A successful case-creation response without a backend-issued case id is
  // not a usable case. Reject it instead of allowing app.js to fabricate one.
  if (isCaseCreate && response.ok) {
    let body = {};
    try { body = await response.clone().json(); } catch (e) {}
    if (!body.case_id && !body.id) {
      throw new Error('Case creation returned no case id');
    }
  }

  return response;
};
