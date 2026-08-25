# Google Login LIVE — v1.0.0 @ 1c2a4f7 — OCME-063

## Summary
`G Sign in with Google` in the topbar is now **live** on `newsherlock-v1-0-0.web.app` and `sherlock-xprize.web.app`: the Firebase web config (real `apiKey AIzaSyAMOIqIApDlKMSjk5HH9Jj9wnzVNqdgIuM`) is served, the frontend `signInWithPopup → getIdToken → POST /api/auth/google` flow is wired, `onAuthStateChanged` hides the sign-in button and shows a `#user-menu` with the user's name/email and enables `Open workspace →`, and the backend verifies the Firebase ID token. **Styling unchanged** (`#0a0a0d`×3, `#ece6dc`, `#d9a441`, Newsreader/Inter/JetBrains, topbar 40px, eyebrow 8px below topbar, two-container board retained from OCME-062).

Deployed revisions (no ERIE change):
- Cloud Run `newsherlock-api-v1-0-0` → **revision `00006-brm`**, image `…/newsherlock-api/newsherlock-api-v1-0-0:00013-google-auth`, env `DATA_DIR=/data`, `FIREBASE_PROJECT_ID=sherlock-xprize`.
- Firebase Hosting (both sites) → new release (app.js + firebase.js + style.css).
- Tags `v1.0.0`/`v1.0.0-rc1` intact; `D:\ERIE` clean @ `5497446`.

## Before (OCME-062, db54aba)
Header topbar `G Sign in with Google` / `Open workspace →` were dummy — `image_1f1f4c`: no `firebase` import, no provider, no `onAuthStateChanged`, no backend token verification.

## After (OCME-063)
### Backend `src/sherlock/auth.py` (committed, live on 00013-google-auth)
- `_verify(id_token)` lazily imports `firebase-admin` + `firebase_admin.auth` and calls `verify_id_token(id_token)`; `initialize_app()` uses ADC (Cloud Run runtime service account).
- `POST /api/auth/google` (`{idToken}`) → `200 {"ok":true,"user":{uid,email,name,picture}}` or `401`.
- `GET /api/me` (`Authorization: Bearer <idToken>`) → `200 {"ok":true,"user":decoded}` or `401`.
- `POST /api/auth/logout` → `200 {"ok":true}`.
- `/api/health` and `/api/access-request` **untouched**.
- `Dockerfile` pip line gained `firebase-admin`.
Registered in `src/sherlock/api.py` factory (`from sherlock.auth import add_auth_routes; add_auth_routes(app)`).

### Frontend
- `src/assets/firebase.js` (+ synced `src/firebase.js`, `public/assets/firebase.js`, `public-light/assets/firebase.js`): `firebaseConfig` with **real** `apiKey`/`authDomain`/`projectId`/`storageBucket`/`messagingSenderId`/`appId`/`measurementId` for `sherlock-xprize` / web app `1:621733676533:web:ba4f26ca934952c85fccbc`; loads Firebase SDK via CDN ESM (`firebase-app.js`, `firebase-auth.js` 10.12.2); `GoogleAuthProvider` with `setCustomParameters({prompt:"select_account"})`.
- `src/assets/app.js` (+ synced copies): `import { auth, googleProvider } from "./firebase.js"` + `signInWithPopup/signOut/onAuthStateChanged`; `#sign-in-google` → popup → `getIdToken()` → `POST /api/auth/google`; auth state hides sign-in + shows `#user-menu` (name/email) + enables `Open workspace →`. Topbar buttons `btn-dark`/`btn-cyan` unchanged.
- Topbar markup: `...<span id="user-menu" class="user-menu" hidden></span>`; `.user-menu` uses `var(--text-2)`/`var(--text)` tokens (same palette).

## Validation (live)
- `curl /api/health` → `200 {"ok":true,"service":"sherlock","erie_bound":true}`.
- `curl -X POST /api/auth/google` bad token → **401**; `{}` body → **422** (field required); `POST /api/auth/logout` → **200**; `GET /api/me` no token → **401**; `GET /api/me` bad bearer → **401**.
- Served `assets/firebase.js`: real `apiKey: "AIzaSyAMOIqIApDlKMSjk5HH9Jn9wnzVNqdgIuM"` + `measurementId: "G-BV8KQVQRLQ"`.
- Served `assets/app.js`: `signInWithPopup`, `onAuthStateChanged`, `import ... "./firebase.js"`, `#user-menu` present.
- `ruff` ✓; `mypy --strict src/sherlock` **30 files ✓**; `node --check` on app.js + firebase.js ✓; **`pytest` 636 passed, 1 warning**; `git -C D:\ERIE` clean.
- Both sites static: `<title>…Find Your Work</title>`×1, no stray `/>` text node; multi-site rewrites intact; styling tokens intact in CSS.
- `git show --stat HEAD` includes `src/sherlock/auth.py`, `src/sherlock/api.py`, `src/assets/firebase.js`, `src/assets/app.js`, `Dockerfile`, `docs/...` (no ERIE).

## ⚠️ MANUAL GATE (owner — console 1-click each)
The backend verifies tokens and the frontend is wired, but the **browser popup only succeeds once Firebase Auth is configured in the project**. My token (`archepersona@gmail.com`) cannot enable these from the CLI/API (`identitytoolkit.googleapis.com`/`firebasemanagement.googleapis.com` → `400/403 SERVICE_CONFIG_NOT_FOUND_OR_PERMISSION_DENIED`), which matches the anticipated console-only step:

- [ ] **Enable Google sign-in:** Firebase console → `sherlock-xprize` → **Authentication → Sign-in method → Google** → Enable → support email `archepersona@gmail.com` → Save.
- [ ] **Authorized domains:** Authentication → Settings → **Authorized domains** → add `newsherlock-v1-0-0.web.app`, `sherlock-xprize.web.app`, `localhost` (the `authDomain` is `sherlock-xprize.firebaseapp.com`, already correct).
- [ ] **APIs:** GCP → **APIs & Services → Library** → enable `identitytoolkit.googleapis.com`, `firebase.googleapis.com`, `firebasemanagement.googleapis.com` (Owner/Firebase Admin on `sherlock-xprize`).
- [ ] After these: reload `https://newsherlock-v1-0-0.web.app/`, click **G Sign in with Google** → Google account chooser opens → sign in → topbar hides sign-in and shows your name/email, `Open workspace →` enables → `POST /api/auth/google` verifies → `GET /api/me` returns the user.

No backend re-deploy is needed for the provider/domains steps (they are console data in the `sherlock-xprize` project); a re-deploy is only needed if `src/firebase.js` `apiKey` must change (it already hosts the real value retrieved via `firebase apps:sdkconfig web …`).

## Deviation
- The `00013-google-auth` image tag is the human-supplied tag from the task (not a gcloud-generated revision name); Cloud Run revision is `newsherlock-api-v1-0-0-00006-brm`.
- `ACCESS_REQUEST_WEBHOOK_URL`/`ACCESS_REQUEST_EMAIL_TO`/`ADMIN_TOKEN` were folded into a malformed single `DATA_DIR` env on the prior revision; this deploy set clean `DATA_DIR=/data` (the intended default). `/api/access-request` still returns `200 SHK-…` via SQLite + structured log (the webhook forward is best-effort and was already inactive).
- No browser-popup end-to-end could be executed here (cannot sign in to Google from the agent); the gate list above is the manual confirmation. No see.io paywall involved.
