from datetime import date, datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from typing import Optional
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from database import get_db
from models import User, UserSession

COOKIE_NAME = "studioquest_session"
SESSION_TTL_DAYS = 30
TAIPEI_TZ = timezone(timedelta(hours=8))


def get_taipei_today_str() -> str:
    """Return today's YYYY-MM-DD date string in Asia/Taipei (UTC+8)."""
    return datetime.now(TAIPEI_TZ).date().isoformat()


def hash_password(password: str) -> str:
    """Hash a plaintext password using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
    return f"pbkdf2_sha256${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-SHA256 hash."""
    try:
        scheme, salt_hex, hash_hex = stored_hash.split("$", 2)
        if scheme != "pbkdf2_sha256":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
        return hmac.compare_digest(candidate, expected)
    except Exception:
        return False


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_session(db: Session, user_id: str) -> str:
    """Create a persistent server-side session and return the opaque raw cookie token."""
    raw_token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    sess = UserSession(
        token_hash=_hash_token(raw_token),
        user_id=user_id,
        expires_at=now + timedelta(days=SESSION_TTL_DAYS),
        created_at=now,
    )
    db.add(sess)
    db.commit()
    return raw_token


def delete_session(db: Session, raw_token: Optional[str]) -> None:
    """Invalidate a server-side session token if present."""
    if not raw_token:
        return
    token_hash = _hash_token(raw_token)
    db.query(UserSession).filter(UserSession.token_hash == token_hash).delete()
    db.commit()


def set_session_cookie(response: Response, request: Request, raw_token: str) -> None:
    """Attach an HttpOnly, SameSite=Lax cookie carrying the opaque session token."""
    is_https = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").lower() == "https"
    )
    response.set_cookie(
        key=COOKIE_NAME,
        value=raw_token,
        max_age=SESSION_TTL_DAYS * 24 * 3600,
        httponly=True,
        samesite="lax",
        secure=is_https,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    """Expire the session cookie cleanly on logout."""
    response.delete_cookie(key=COOKIE_NAME, path="/", samesite="lax")


def get_effective_streak_from_values(
    streak_count: int | None,
    last_completed_date: str | None,
    today_str: Optional[str] = None,
) -> int:
    """Return active streak count (0 if missed yesterday and not completed today)."""
    today = today_str or get_taipei_today_str()
    yesterday = (date.fromisoformat(today) - timedelta(days=1)).isoformat()
    if last_completed_date in (today, yesterday):
        return max(0, int(streak_count or 0))
    return 0


def compute_next_streak(
    streak_count: int | None,
    last_completed_date: str | None,
    today_str: Optional[str] = None,
) -> tuple[int, str, bool]:
    """Compute next (streak_count, last_completed_date, incremented) capping at +1/day."""
    today = today_str or get_taipei_today_str()
    yesterday = (date.fromisoformat(today) - timedelta(days=1)).isoformat()
    if last_completed_date == today:
        return max(1, int(streak_count or 1)), today, False
    if last_completed_date == yesterday:
        return max(1, int(streak_count or 0) + 1), today, True
    return 1, today, True


def get_effective_streak(user: User, today_str: Optional[str] = None) -> int:
    """Return active personal streak count for a User."""
    return get_effective_streak_from_values(user.streak_count, user.last_completed_date, today_str)


def update_user_streak(user: User, today_str: Optional[str] = None) -> tuple[int, bool]:
    """Enforce server-side Duolingo-style max +1 personal streak per calendar day."""
    next_count, next_date, incremented = compute_next_streak(
        user.streak_count, user.last_completed_date, today_str
    )
    user.streak_count = next_count
    user.last_completed_date = next_date
    return next_count, incremented


def extract_request_token(request: Request) -> Optional[str]:
    """Read Bearer token first (per-tab isolation), falling back to HttpOnly cookie."""
    auth_header = request.headers.get("authorization") or ""
    if auth_header.lower().startswith("bearer "):
        candidate = auth_header[7:].strip()
        if candidate:
            return candidate
    return request.cookies.get(COOKIE_NAME)


def get_optional_user(
    request: Request,
    db: Session = Depends(get_db),
) -> Optional[User]:
    """Resolve authenticated user from Bearer token or HttpOnly cookie, or return None."""
    raw_token = extract_request_token(request)
    if not raw_token:
        return None
    sess = (
        db.query(UserSession)
        .filter(UserSession.token_hash == _hash_token(raw_token))
        .first()
    )
    if not sess:
        return None
    expires_at = sess.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < datetime.now(timezone.utc):
        db.delete(sess)
        db.commit()
        return None
    return db.get(User, sess.user_id)


def require_user(user: Optional[User] = Depends(get_optional_user)) -> User:
    """Require any authenticated user (student or teacher)."""
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required. Please sign in.")
    return user


def require_teacher(user: User = Depends(require_user)) -> User:
    """Require an authenticated instructor account."""
    if user.role != "teacher":
        raise HTTPException(status_code=403, detail="Instructor role required for this action.")
    return user
