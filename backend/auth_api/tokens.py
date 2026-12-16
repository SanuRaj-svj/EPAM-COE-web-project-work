from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import secrets
import uuid

from django.conf import settings
import jwt


class TokenError(Exception):
    pass


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(str(raw_token).encode("utf-8")).hexdigest()


def generate_invite_token() -> str:
    return secrets.token_urlsafe(32)


def create_access_token(reviewer: dict) -> str:
    now = datetime.now(timezone.utc)
    expires = now + timedelta(minutes=settings.AUTH_ACCESS_TOKEN_MINUTES)
    payload = {
        "sub": str(reviewer["reviewer_id"]),
        "email": reviewer["official_email"],
        "role": reviewer.get("role", "REVIEWER"),
        "type": "access",
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int(expires.timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def create_refresh_token(
    reviewer: dict,
    *,
    token_id: str | None = None,
    family_id: str | None = None,
) -> tuple[str, str, str, datetime]:
    now = datetime.now(timezone.utc)
    expires = now + timedelta(days=settings.AUTH_REFRESH_TOKEN_DAYS)
    resolved_token_id = token_id or str(uuid.uuid4())
    resolved_family_id = family_id or str(uuid.uuid4())
    payload = {
        "sub": str(reviewer["reviewer_id"]),
        "type": "refresh",
        "jti": resolved_token_id,
        "family_id": resolved_family_id,
        "iat": int(now.timestamp()),
        "exp": int(expires.timestamp()),
    }
    token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return token, resolved_token_id, resolved_family_id, expires


def decode_jwt_token(token: str, *, expected_type: str) -> dict:
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            options={"require": ["sub", "exp", "iat", "type", "jti"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("Token has expired.") from exc
    except jwt.PyJWTError as exc:
        raise TokenError("Invalid authentication token.") from exc

    if payload.get("type") != expected_type:
        raise TokenError("Invalid token type.")
    return payload


def set_auth_cookies(response, access_token: str, refresh_token: str) -> None:
    response.set_cookie(
        key=settings.AUTH_ACCESS_COOKIE_NAME,
        value=access_token,
        max_age=settings.AUTH_ACCESS_TOKEN_MINUTES * 60,
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite=settings.AUTH_COOKIE_SAMESITE,
        path="/",
    )
    response.set_cookie(
        key=settings.AUTH_REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=settings.AUTH_REFRESH_TOKEN_DAYS * 24 * 60 * 60,
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite=settings.AUTH_COOKIE_SAMESITE,
        path="/api/auth/",
    )


def clear_auth_cookies(response) -> None:
    response.delete_cookie(
        key=settings.AUTH_ACCESS_COOKIE_NAME,
        path="/",
        samesite=settings.AUTH_COOKIE_SAMESITE,
    )
    response.delete_cookie(
        key=settings.AUTH_REFRESH_COOKIE_NAME,
        path="/api/auth/",
        samesite=settings.AUTH_COOKIE_SAMESITE,
    )
