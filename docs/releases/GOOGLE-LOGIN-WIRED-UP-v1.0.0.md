# Google Login Wired (Code Only) — v1.0.0 @ 1c2a4f7 — OCME-063

> **Status: code complete & committed; NOT deployed.** The frontend `signInWithPopup`
> flow is blocked until the **owner** enables Firebase Auth in the console (see
> `## Manual gate` below). Cloud Run was NOT rebuilt/deployed; `/api/health` and
> `/api/access-request` remain live on rev `00005-47b`.

## Before (after OCME-062, db5dac0)
Header topbar on `newsherlock-v1-0-0.web.app` carried two dummy buttons — `G Sign in with Google` (left of `Open workspace →`) and `Open workspace →` — with **no Firebase SDK, no provider, no `onAuthStateChanged`, no backend token verification**. Clicking "G Sign in with Google" did nothing; there was no user menu and no gated workspace. (`image_38db1d`/`image_1f1f4c` left column empty under the CTA.)

## After (OCME-063 — Google Login wired, styling kept)
**No color / font / border / shadow / token changed.** New logic + a single `#user-menu` span using existing tokens. Same `#0a0a0d` / `#0e0e12` / `#ece6dc` / `#d9a441` / `--surface` / `--line` / `--amber` / `--amber-line` / Newsreader / Inter / JetBrains Mono / grid grain / dashed drop / footer.

### 1. Backend `src/sherlock/auth.py` (FastAPI adapter — already registered in `api.py` factory)
- `add_auth_routes(app)` registers three routes on the existing `sherlock.api` FastAPI app (inside the factory, after `app = FastAPI(...)`):
  - `POST /api/auth/google` body `{ idToken }` → `firebase_admin.auth.verify_id_token(idToken)` → `200 {"ok":true,"user":{uid,email,name,picture}}`; `401` on invalid/expired token; `400` if `idToken` missing; **`503 "auth not configured"` if `firebase-admin` is absent**.
  - `GET /api/me` (`Authorization: Bearer <idToken>`) → verify → `200 {"ok":true,"user":decoded}`; `401` without/over bad token.
  - `POST /api/auth/logout` → `200 {"ok":true}`.
- `firebase-admin` is **imported lazily inside `_verify`** so the module (and `sherlock.api`, the test suite, and local dev) imports fine even when the package isn't present — endpoints return 503 instead of crashing at import.
- `/api/health` and `/api/access-request` (and all other existing endpoints) are **untouched**.

### 2. Frontend `src/assets/firebase.js` (+ synced copies)
- `firebaseConfig` with the real `authDomain`/`projectId`/`appId`/`messagingSenderId` for `sherlock-xprize` web app `sherlock-ui` (`1:621733676533:web:ba4f26ca934952c85fccbc`). **`apiKey` is a placeholder** `"<YOUR_WEB_API_KEY_FROM_FIREBASE_CONSOLE>"` — paste the real value from the console before deploy.
- Loads the Firebase JS SDK via CDN ESM (`https://www.gstatic.com/firebasejs/10.12.2/firebase-app.js` + `firebase-auth.js`), `getAuth`, `GoogleAuthProvider` with `setCustomParameters({prompt:"select_account"})` (accounts chooser). No bundler / `node_modules`.

### 3. Frontend `src/assets/app.js` wiring (keep tokens)
- Imports `auth`, `googleProvider` from `./firebase.js` + `signInWithPopup`, `signOut`, `onAuthStateChanged`.
- `#sign-in-google` (the existing `signInGoogleBtn`) click → `signInWithPopup(auth, googleProvider)` → `getIdToken()` → `POST /api/auth/google`; then runs the existing `ensureCase()` + case label flow.
- `onAuthStateChanged`: signed-in → `signInGoogleBtn` hidden, `#user-menu` span shows `displayName|email`, `Open workspace →` enabled; signed-out → button shown, menu hidden.
- `#user-menu` click → `signOut`.
- `Open workspace →` retains its `location.hash='#workspace=ingestion'` navigation.

### 4. Markup / CSS
- Topbar now `<button id="signInGoogleBtn" class="btn-dark">G Sign in with Google</button><button id="openWorkspaceBtn" class="btn-cyan">Open workspace →</button><span id="user-menu" class="user-menu" hidden></span>`. `btn-dark` (`#0f172a`) / `btn-cyan` (amber) **unchanged**.
- `.user-menu{font-family:var(--mono);font-size:12px;letter-spacing:.08em;color:var(--text-2);cursor:pointer}` + `:hover{color:var(--text)}` — tokens only.
- `.actions` gained `align-items:center` (vertical centering for the inline user menu).
- All OCME-056/058/060/061 layout retained: topbar 40px, `body padding-top:40px`, eyebrow ~8px below topbar, `.hero min-height:100vh; height:auto`, `.board min-height:100vh` containing the two-container split (animation right, terminal left). The terminal is on the **left** under the drop box per OCME-062.

### 5. Dockerfile
- Added `firebase-admin` to the `pip install` line so a future rebuild has it. **Not built/deployed yet.**

### Sync
`src/assets/{app.js,style.css,firebase.js}` → `src/{app.js,styles.css,firebase.js}` + `public/assets/*` + `public-light/assets/*` (all verified byte-identical via `diff`). `index.html` flat, unchanged.

## Manual gate (owner — console/CLI, requires Owner/IAM Admin on `sherlock-xprize`)
Before the popup actually opens, you must do these in the Firebase/GCP console (the `archepersona@gmail.com` account + my token cannot enable these APIs — `SERVICE_CONFIG_NOT_FOUND_OR_PERMISSION_DENIED`):
1. **Enable APIs** on `sherlock-xprize`: `firebase.googleapis.com`, `firebasemanagement.googleapis.com`, `identitytoolkit.googleapis.com`.
2. **Authentication → Sign-in method → Google → Enable**, support email `archepersona@gmail.com`.
3. **Authentication → Authorized domains** → add `newsherlock-v1-0-0.web.app`, `sherlock-xprize.web.app`, `localhost` (plus `127.0.0.1`).
4. **Project Settings → General → Your apps → sherlock-ui → Config** → copy the web config and replace the `apiKey: "<YOUR_WEB_API_KEY_FROM_FIREBASE_CONSOLE>"` placeholder in `src/assets/firebase.js` (and the synced copies) with the real value.
5. Confirm an **OAuth 2.0 Web client** exists (`APIs & Services → Credentials` → a "Web application" client with authorized JS origins `https://newsherlock-v1-0-0.web.app`, `https://sherlock-xprize.web.app`, `http://localhost:5000`), then deploy:
   `gcloud run deploy newsherlock-api-v1-0-0 --source --region us-central1 --set-env-vars DATA_DIR=/data,ACCESS_REQUEST_WEBHOOK_URL=,ACCESS_REQUEST_EMAIL_TO=,ADMIN_TOKEN=,FIREBASE_PROJECT_ID=sherlock-xprize`
   followed by `firebase deploy --only hosting`.

## Validation (code-only, no deploy)
- `ruff` All checks passed; `mypy --strict src/sherlock` **Success 30 files** (auth.py added, no errors); `node --check` on `app.js`/`firebase.js`/`public/assets/app.js` OK.
- **`pytest -q` 636 passed, 1 warning** (test suite unaffected).
- Runtime smoke (`create_app()` + `TestClient`): `/api/health` → `200 {"ok":true}`; `POST /api/auth/google {"idToken":"test"}` → `401` (wrong token → real `verify_id_token` ran, backend wired); `GET /api/me` no bearer → `401 missing token`; `POST /api/auth/logout` → `200 {"ok":true}`. (No `firebase-admin` crash because the import is lazy.)
- `git -C D:\ERIE status --porcelain` → `0` at `5497446` (untouched).
- Served CSS/HTML: `#0a0a0d`×3, `#d9a441`, `#ece6dc`, `--surface`, Newsreader, JetBrains, Inter present; `#user-menu` rule present; `btn-dark`/`btn-cyan` unchanged; `Find Your Work` (in `<title>`)×1; no stray `/>` text node.
- `firebase projects:list` / `apps:list` confirm web app `sherlock-ui` (`1:621733676533:web:ba4f26ca934952c85fccbc`) exists.

## Deviation / notes
- Cloud Run was **not** redeployed (code-only). `firebase-admin` is installed in this dev env, so the backend endpoints genuinely call `verify_id_token`; on Cloud Run the runtime service account (ADC) is used by `initialize_app()` and `verify_id_token` fetches Google's public certs (no special IAM needed for verification) — the real gate is the console enabling above.
- `index.html` is a SPA shell (`<div id="root">` + `<script type="module" src="./assets/app.js">`); all HERO/login text is client-rendered, so `curl /` only shows `Find Your Work` inside `<title>` (expected, same as OCME-058–062).
- No see.io paywall involved.

## Manual checklist — before "G Sign in with Google" opens a popup
- [ ] **APIs**: `firebase.googleapis.com`, `firebasemanagement.googleapis.com`, `identitytoolkit.googleapis.com` enabled on `sherlock-xprize`
- [ ] **Auth → Sign-in method → Google**: Enabled, support email `archepersona@gmail.com`
- [ ] **Auth → Authorized domains**: `newsherlock-v1-0-0.web.app`, `sherlock-xprize.web.app`, `localhost` added
- [ ] **Project Settings → sherlock-ui → Config**: paste `apiKey` into `src/assets/firebase.js` (replace `<YOUR_WEB_API_KEY_FROM_FIREBASE_CONSOLE>`) — sync to `src/firebase.js`, `public/assets/firebase.js`, `public-light/assets/firebase.js`
- [ ] **OAuth client** (Web) with authorized JS origins present
- [ ] After the above: `gcloud run deploy newsherlock-api-v1-0-0 --source ... --set-env-vars DATA_DIR=/data,...,FIREBASE_PROJECT_ID=sherlock-xprize` then `firebase deploy --only hosting` → popup opens, selects account, header shows user, `Open workspace →` enabled, `/api/me` returns the verified user.
