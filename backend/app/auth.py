"""Google sign-in: verify a Google ID token once, then issue our own signed session token.

The browser gets a Google ID token from Google Identity Services and posts it to /api/auth/google. After that it
sends `Authorization: Bearer <session token>` on every API call. The session token is HMAC-signed with
SESSION_SECRET, so the server needs no session table. Sign-in is on only when GOOGLE_CLIENT_ID is set.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from functools import lru_cache

from app.config import get_settings

log = logging.getLogger("app.auth")


class AuthError(Exception):
    pass


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


@lru_cache
def _dev_secret() -> bytes:
    log.warning("SESSION_SECRET is not set: using a random secret, so sessions end when the server restarts")
    return secrets.token_bytes(32)


def _secret() -> bytes:
    configured = get_settings().session_secret
    return configured.encode() if configured else _dev_secret()


def _sign(payload: str) -> str:
    return _b64(hmac.new(_secret(), payload.encode(), hashlib.sha256).digest())


def issue_session(user: dict) -> str:
    claims = {**user, "exp": int(time.time()) + get_settings().session_days * 86_400}
    payload = _b64(json.dumps(claims, separators=(",", ":")).encode())
    return f"{payload}.{_sign(payload)}"


def read_session(token: str) -> dict | None:
    """The user in a valid, unexpired session token, else None."""
    payload, _, signature = token.partition(".")
    if not payload or not signature or not hmac.compare_digest(signature, _sign(payload)):
        return None
    try:
        claims = json.loads(_unb64(payload))
    except ValueError:
        return None
    if not isinstance(claims, dict) or claims.get("exp", 0) < time.time():
        return None
    return claims


def bearer_user(authorization: str | None) -> dict | None:
    scheme, _, token = (authorization or "").partition(" ")
    return read_session(token.strip()) if scheme.lower() == "bearer" and token.strip() else None


def verify_google_credential(credential: str) -> dict:
    """Check a Google ID token (signature, issuer, audience, expiry) and return the user it names."""
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token

    client_id = get_settings().google_client_id
    if not client_id:
        raise AuthError("Google sign-in is not configured on this server.")
    try:
        info = id_token.verify_oauth2_token(credential, google_requests.Request(), audience=client_id)
    except ValueError as exc:
        raise AuthError("Google did not accept that sign-in. Try again.") from exc
    if not info.get("email_verified"):
        raise AuthError("Your Google account email is not verified.")
    return {"sub": info["sub"], "email": info.get("email", ""), "name": info.get("name") or info.get("email", ""),
            "picture": info.get("picture")}
