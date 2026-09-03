"""Firebase Auth adapter for the Sherlock API.

Google sign-in for the NewSherlock frontend. The real credential check lives in
Firebase Auth (``firebase_admin.auth.verify_id_token``); this module only
*verifies* the token the browser obtained via ``signInWithPopup`` and returns
the derived user record. It does not create or persist sessions.

``firebase-admin`` is imported lazily inside ``_verify`` so that importing this
module (and therefore `sherlock.api`, the test suite, and local dev) does not
fail when the package is absent — e.g. before the backend image is rebuilt with
``identitytoolkit.googleapis.com`` enabled. If the dependency or Firebase app
initialization is unavailable the endpoints return 503 (auth not configured)
instead of misreporting an infrastructure failure as invalid credentials.
"""
from __future__ import annotations

from typing import Any, cast

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel


class AuthPayload(BaseModel):
    idToken: str


def _verify(id_token: str) -> dict[str, Any]:
    try:
        import firebase_admin  # type: ignore
    except Exception as exc:  # noqa: BLE001 - firebase-admin not installed in dev
        raise RuntimeError("firebase-admin not installed") from exc

    try:
        firebase_admin.get_app()
    except ValueError:
        try:
            firebase_admin.initialize_app()
        except Exception as exc:  # noqa: BLE001 - runtime auth configuration boundary
            raise RuntimeError("firebase-admin initialization failed") from exc

    from firebase_admin import auth

    return cast(dict[str, Any], auth.verify_id_token(id_token))


def get_current_user(request: Request) -> dict[str, Any]:
    """FastAPI dependency: server-verified Firebase user, or raise.

    The returned dict is the decoded Firebase token payload. ``uid`` is the
    stable manufacturer of identity for NewSherlock ownership checks — never
    email, never any client-supplied value.

    - no/blank bearer token   -> 401
    - invalid/expired token   -> 401
    - auth backend not ready   -> 503 (infrastructure, not a credential fault)
    """
    header = request.headers.get("Authorization", "")
    token = header.replace("Bearer ", "").strip()
    if not token:
        raise HTTPException(status_code=401, detail="missing bearer token")
    try:
        decoded = _verify(token)
    except RuntimeError:
        raise HTTPException(status_code=503, detail="auth not configured") from None
    except Exception:  # noqa: BLE001 - invalid/expired token
        raise HTTPException(status_code=401, detail="invalid or expired token") from None
    return decoded


def add_auth_routes(app: FastAPI) -> None:
    @app.post("/api/auth/google")
    async def auth_google(payload: AuthPayload) -> JSONResponse:
        if not payload.idToken:
            raise HTTPException(status_code=400, detail="missing idToken")
        try:
            decoded = _verify(payload.idToken)
        except RuntimeError:
            raise HTTPException(status_code=503, detail="auth not configured")
        except Exception:  # noqa: BLE001 - invalid/expired token
            raise HTTPException(status_code=401, detail="invalid or expired token")
        return JSONResponse(
            {
                "ok": True,
                "user": {
                    "uid": decoded.get("uid"),
                    "email": decoded.get("email"),
                    "name": decoded.get("name") or decoded.get("email"),
                    "picture": decoded.get("picture"),
                },
            }
        )

    @app.get("/api/me")
    async def me(request: Request) -> JSONResponse:
        header = request.headers.get("Authorization", "")
        token = header.replace("Bearer ", "").strip()
        if not token:
            raise HTTPException(status_code=401, detail="missing token")
        try:
            decoded = _verify(token)
        except RuntimeError:
            raise HTTPException(status_code=503, detail="auth not configured")
        except Exception:  # noqa: BLE001 - invalid/expired token
            raise HTTPException(status_code=401, detail="invalid or expired token")
        return JSONResponse({"ok": True, "user": decoded})

    @app.post("/api/auth/logout")
    async def logout() -> JSONResponse:
        return JSONResponse({"ok": True})
