const FRESH_UPLOAD_WINDOW_MS = 8000;
const CASE_GET_RE = /\/api\/cases\/investigation_[0-9a-fA-F]{16}(?:$|[?#])/;

let freshUploadUntil = 0;
let fetchPatched = false;

function markFreshUpload() {
  freshUploadUntil = Date.now() + FRESH_UPLOAD_WINDOW_MS;
}

function isFreshUploadActive() {
  return Date.now() < freshUploadUntil;
}

function requestUrl(input) {
  return typeof input === 'string' ? input : (input && input.url) || '';
}

function requestMethod(input, init = {}) {
  return String(init.method || (input && input.method) || 'GET').toUpperCase();
}

function patchFetch() {
  if (fetchPatched || typeof window.fetch !== 'function') return;
  fetchPatched = true;
  const nativeFetch = window.fetch.bind(window);

  window.fetch = async (...args) => {
    const [input, init = {}] = args;
    const url = requestUrl(input);
    const method = requestMethod(input, init);

    if (isFreshUploadActive() && method === 'GET' && CASE_GET_RE.test(url)) {
      return new Response(
        JSON.stringify({ detail: 'Fresh landing-page upload starts a new SHERLOCK case.' }),
        { status: 404, headers: { 'Content-Type': 'application/json' } }
      );
    }

    return nativeFetch(...args);
  };
}

function bindFreshUploadIntent() {
  document.addEventListener('change', (event) => {
    const target = event.target;
    if (target && target.id === 'fileInput') markFreshUpload();
  }, true);

  document.addEventListener('drop', (event) => {
    const target = event.target;
    if (target && typeof target.closest === 'function' && target.closest('#dropZone')) {
      markFreshUpload();
    }
  }, true);
}

function boot() {
  patchFetch();
  bindFreshUploadIntent();
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', boot, { once: true });
} else {
  boot();
}
