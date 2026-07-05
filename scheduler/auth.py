from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any


try:
    import bcrypt  # type: ignore
except Exception:  # pragma: no cover - exercised only when bcrypt is missing
    bcrypt = None


JWT_SECRET = os.environ.get("SCHEDULER_JWT_SECRET", "dev-only-change-me")
ACCESS_TOKEN_SECONDS = int(os.environ.get("SCHEDULER_ACCESS_TOKEN_SECONDS", "900"))
REFRESH_TOKEN_DAYS = int(os.environ.get("SCHEDULER_REFRESH_TOKEN_DAYS", "14"))


def hash_password(password: str) -> str:
    if bcrypt:
        return "bcrypt$" + bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return "scrypt$16384$8$1$" + base64.b64encode(salt + digest).decode()


def verify_password(password: str, stored: str) -> bool:
    try:
        if stored.startswith("bcrypt$") and bcrypt:
            return bool(bcrypt.checkpw(password.encode(), stored.removeprefix("bcrypt$").encode()))
        if stored.startswith("scrypt$"):
            _, n, r, p, encoded = stored.split("$", 4)
            raw = base64.b64decode(encoded)
            salt, expected = raw[:16], raw[16:]
            actual = hashlib.scrypt(
                password.encode(), salt=salt, n=int(n), r=int(r), p=int(p), dklen=len(expected)
            )
            return hmac.compare_digest(actual, expected)
        if stored.startswith("pbkdf2_sha256$"):
            _, iterations, encoded = stored.split("$", 2)
            raw = base64.b64decode(encoded)
            salt, expected = raw[:16], raw[16:]
            actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, int(iterations))
            return hmac.compare_digest(actual, expected)
    except Exception:
        return False
    return False


def create_user(conn: sqlite3.Connection, email: str, password: str) -> dict:
    user_id = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO users(id, email, password_hash) VALUES (?, ?, ?)",
        (user_id, email.lower().strip(), hash_password(password)),
    )
    return {"id": user_id, "email": email.lower().strip()}


def issue_token_pair(conn: sqlite3.Connection, user_id: str) -> dict:
    access_token = make_access_token(user_id)
    refresh_token = secrets.token_urlsafe(48)
    conn.execute(
        """
        INSERT INTO refresh_tokens(id, user_id, token_hash, expires_at)
        VALUES (?, ?, ?, ?)
        """,
        (
            str(uuid.uuid4()),
            user_id,
            _hash_refresh_token(refresh_token),
            _iso(datetime.now(timezone.utc) + timedelta(days=REFRESH_TOKEN_DAYS)),
        ),
    )
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "Bearer",
        "expires_in": ACCESS_TOKEN_SECONDS,
    }


def refresh_access_token(conn: sqlite3.Connection, refresh_token: str) -> dict | None:
    token_hash = _hash_refresh_token(refresh_token)
    row = conn.execute(
        """
        SELECT *
        FROM refresh_tokens
        WHERE token_hash = ?
          AND revoked_at IS NULL
          AND datetime(expires_at) > datetime('now')
        """,
        (token_hash,),
    ).fetchone()
    if not row:
        return None
    conn.execute("UPDATE refresh_tokens SET revoked_at = datetime('now') WHERE id = ?", (row["id"],))
    return issue_token_pair(conn, row["user_id"])


def revoke_refresh_token(conn: sqlite3.Connection, refresh_token: str) -> None:
    conn.execute(
        "UPDATE refresh_tokens SET revoked_at = datetime('now') WHERE token_hash = ?",
        (_hash_refresh_token(refresh_token),),
    )


def make_access_token(user_id: str) -> str:
    now_ts = int(time.time())
    payload = {
        "sub": user_id,
        "iat": now_ts,
        "exp": now_ts + ACCESS_TOKEN_SECONDS,
        "jti": str(uuid.uuid4()),
        "typ": "access",
    }
    return _encode_jwt(payload)


def user_from_token(conn: sqlite3.Connection, token: str | None) -> dict | None:
    if not token:
        return None
    payload = _decode_jwt(token)
    if not payload or payload.get("typ") != "access":
        return None
    row = conn.execute("SELECT id, email FROM users WHERE id = ?", (payload.get("sub"),)).fetchone()
    return dict(row) if row else None


def _encode_jwt(payload: dict[str, Any]) -> str:
    header = {"alg": "HS256", "typ": "JWT"}
    signing_input = f"{_b64_json(header)}.{_b64_json(payload)}"
    signature = hmac.new(JWT_SECRET.encode(), signing_input.encode(), hashlib.sha256).digest()
    return f"{signing_input}.{_b64(signature)}"


def _decode_jwt(token: str) -> dict[str, Any] | None:
    try:
        header_b64, payload_b64, signature_b64 = token.split(".")
        signing_input = f"{header_b64}.{payload_b64}"
        expected = _b64(hmac.new(JWT_SECRET.encode(), signing_input.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(expected, signature_b64):
            return None
        payload = json.loads(_b64_decode(payload_b64))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def _hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _b64_json(data: dict[str, Any]) -> str:
    return _b64(json.dumps(data, separators=(",", ":"), sort_keys=True).encode())


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + padding).encode())


def _iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat()
