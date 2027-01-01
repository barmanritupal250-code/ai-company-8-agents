"""Server-side authentication & RBAC verification.

Security guarantees:
- Identity ALWAYS derives from a verified token (Google/Firebase ID token in production,
  or HMAC-SHA256 signed local_dev Owner token locally).
- Never trusts uid, role, or owner flags from request bodies or query strings.
- Local dev auth is strictly rejected whenever K_SERVICE is present (Cloud Run).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass

from backend.config import Settings


class AuthError(Exception):
    """Raised when caller authentication or authorization fails."""


@dataclass(frozen=True)
class Principal:
    uid: str
    email: str
    name: str
    role: str  # "owner" | "agent" | "viewer"
    is_owner: bool
    auth_mode: str


class AuthService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.settings.validate()

    def issue_local_owner_token(self, ttl_seconds: int = 86400) -> str:
        """Issue a signed Owner token ONLY in explicit local_dev mode."""
        if self.settings.auth_mode != "local_dev" or self.settings.is_cloud_run:
            raise AuthError("Local dev tokens are disabled outside local_dev mode.")
        payload = {
            "sub": self.settings.owner_uid,
            "email": self.settings.owner_email,
            "name": self.settings.owner_name,
            "role": "owner",
            "owner": True,
            "iat": int(time.time()),
            "exp": int(time.time()) + ttl_seconds,
            "mode": "local_dev",
        }
        body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
        sig = hmac.new(self.settings.local_session_secret.encode(), body.encode(), hashlib.sha256).digest()
        sig_b64 = base64.urlsafe_b64encode(sig).decode().rstrip("=")
        return f"local.{body}.{sig_b64}"

    def issue_agent_token(self, agent_id: str, ttl_seconds: int = 3600) -> str:
        """Internal signed token for tests/agent-caller verification (NEVER owner)."""
        payload = {
            "sub": f"agent:{agent_id}",
            "email": f"{agent_id}@agents.internal",
            "name": agent_id,
            "role": "agent",
            "owner": False,
            "agent_id": agent_id,
            "iat": int(time.time()),
            "exp": int(time.time()) + ttl_seconds,
        }
        body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
        sig = hmac.new(self.settings.local_session_secret.encode(), body.encode(), hashlib.sha256).digest()
        sig_b64 = base64.urlsafe_b64encode(sig).decode().rstrip("=")
        return f"agent.{body}.{sig_b64}"

    def _verify_hmac_token(self, token: str, expected_prefix: str) -> dict:
        parts = token.split(".")
        if len(parts) != 3 or parts[0] != expected_prefix:
            raise AuthError("Invalid token format.")
        _, body, sig_b64 = parts
        expected_sig = hmac.new(self.settings.local_session_secret.encode(), body.encode(), hashlib.sha256).digest()
        expected_b64 = base64.urlsafe_b64encode(expected_sig).decode().rstrip("=")
        if not hmac.compare_digest(sig_b64, expected_b64):
            raise AuthError("Invalid token signature.")
        padded = body + "=" * (-len(body) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode()).decode())
        if int(payload.get("exp", 0)) <= int(time.time()):
            raise AuthError("Token expired.")
        return payload

    def _verify_google_token(self, token: str) -> Principal:
        try:
            from firebase_admin import auth as fb_auth  # type: ignore
        except ImportError as exc:
            raise AuthError("Firebase Admin SDK not installed for Google ID token verification.") from exc
        try:
            decoded = fb_auth.verify_id_token(token, check_revoked=True)
        except Exception as exc:
            raise AuthError(f"Invalid Google ID token: {exc}") from exc

        uid = decoded.get("uid") or decoded.get("sub") or ""
        email = (decoded.get("email") or "").lower()
        email_verified = bool(decoded.get("email_verified"))
        is_owner = bool(
            email_verified
            and (
                decoded.get("owner") is True
                or (self.settings.owner_uid and uid == self.settings.owner_uid)
                or (self.settings.owner_email and email == self.settings.owner_email.lower())
            )
        )
        return Principal(
            uid=uid,
            email=email,
            name=decoded.get("name") or email or uid,
            role="owner" if is_owner else "viewer",
            is_owner=is_owner,
            auth_mode="google",
        )

    def verify_bearer(self, authorization_header: str | None) -> Principal:
        if not authorization_header or not authorization_header.startswith("Bearer "):
            raise AuthError("Missing Bearer token.")
        token = authorization_header[7:].strip()
        if not token:
            raise AuthError("Empty Bearer token.")

        if token.startswith("agent."):
            payload = self._verify_hmac_token(token, "agent")
            return Principal(
                uid=payload["sub"],
                email=payload["email"],
                name=payload["name"],
                role="agent",
                is_owner=False,
                auth_mode="agent_hmac",
            )

        if self.settings.auth_mode == "google":
            return self._verify_google_token(token)

        # local_dev mode
        if self.settings.is_cloud_run:
            raise AuthError("local_dev auth is forbidden in Cloud Run.")
        payload = self._verify_hmac_token(token, "local")
        is_owner = bool(payload.get("owner") is True and payload.get("sub") == self.settings.owner_uid)
        return Principal(
            uid=payload["sub"],
            email=payload.get("email", ""),
            name=payload.get("name", "Owner"),
            role="owner" if is_owner else "viewer",
            is_owner=is_owner,
            auth_mode="local_dev",
        )

    def require_owner(self, principal: Principal) -> None:
        if not principal.is_owner or principal.role != "owner":
            raise AuthError("Forbidden: verified Owner authority required.")
