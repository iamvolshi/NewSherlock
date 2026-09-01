import { auth } from "./firebase.js";

// Keep the backend identity lookup aligned with its documented Bearer-token
// contract. Firebase owns browser auth state; /api/me verifies the current
// Firebase ID token and does not rely on a server-side session cookie.
const nativeFetch = window.fetch.bind(window);

window.fetch = async (input, init = {}) => {
  const url = typeof input === 'string' ? input : (input && input.url) || '';
  if (!url.endsWith('/api/me') && !url.includes('/api/me?')) {
    return nativeFetch(input, init);
  }

  const user = auth.currentUser;
  if (!user) return nativeFetch(input, init);

  const token = await user.getIdToken();
  const headers = new Headers(init.headers || (input instanceof Request ? input.headers : undefined));
  headers.set('Authorization', `Bearer ${token}`);

  return nativeFetch(input, { ...init, headers });
};
