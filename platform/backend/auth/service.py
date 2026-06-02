import os
import bcrypt
from datetime import datetime, timedelta
from typing import Optional

from jose import jwt, JWTError
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session as DBSession

from database import get_db
import models

_secret = os.getenv("JWT_SECRET")
if not _secret:
    raise RuntimeError(
        "JWT_SECRET environment variable is not set. "
        "Generate with: openssl rand -hex 32"
    )

SECRET_KEY      = _secret
ALGORITHM       = "HS256"
TOKEN_TTL_HOURS = 12

bearer_scheme = HTTPBearer()


# ── Password helpers (used for platform-only seed accounts) ──────────────────

def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))


# ── JWT ───────────────────────────────────────────────────────────────────────

def create_token(
    user_id:        str,
    role:           str,
    username:       str           = "",
    full_name:      Optional[str] = None,
    email:          Optional[str] = None,
    employee_id:    Optional[str] = None,
    badge_id:       Optional[str] = None,
    department:     Optional[str] = None,
    job_role:       Optional[str] = None,
    job_position:   Optional[str] = None,
    manager_email:  Optional[str] = None,
    admin_scope_id: Optional[str] = None,
    company_id:     Optional[str] = None,   # active company context (like Horilla's selected_company)
    company_slug:   Optional[str] = None,   # e.g. "trg", "lof", "cmis"
) -> str:
    """
    Issue a platform JWT carrying full HR identity + active company context.
    Every downstream app (Timesheet, SyncFlow, QC …) reads this token
    via /auth/me — no second lookup into Horilla needed.

    company_id = None means "all companies" (super_admin only).
    company_id = <uuid> means data is scoped to that company.
    This mirrors Horilla's session["selected_company"] concept.
    """
    exp = datetime.utcnow() + timedelta(hours=TOKEN_TTL_HOURS)
    payload = {
        "sub":            user_id,
        "role":           role,
        "username":       username,
        "full_name":      full_name,
        "email":          email,
        "employee_id":    employee_id,
        "badge_id":       badge_id,
        "department":     department,
        "job_role":       job_role,
        "job_position":   job_position,
        "manager_email":  manager_email,
        "admin_scope_id": admin_scope_id,
        # ── Company context (Horilla-style) ───────────────────────────────────
        "company_id":     company_id,
        "company_slug":   company_slug,
        "exp":            exp,
    }
    return jwt.encode(payload, SECRET_KEY, ALGORITHM)


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: DBSession = Depends(get_db),
) -> models.User:
    """
    Decode the JWT, look up the platform shadow user, and return it.
    The shadow user's HR fields are already kept in sync on every login.
    """
    try:
        payload = jwt.decode(
            credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM]
        )
        user_id = payload.get("sub")
    except JWTError:
        raise HTTPException(401, "Invalid or expired token")

    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(401, "User not found")
    return user


def get_company_context(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
) -> Optional[str]:
    """
    Read the ACTIVE company_id from the JWT payload — not from the DB.

    The JWT company_id can differ from the DB user's company_id after a
    POST /companies/switch call (like Horilla's session["selected_company"]).

    Returns:
      - None  → "All companies" (super_admin has no active scope)
      - str   → active company UUID
    """
    try:
        payload = jwt.decode(
            credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM]
        )
        return payload.get("company_id")   # None = all, str = scoped
    except JWTError:
        raise HTTPException(401, "Invalid or expired token")


# ── Role guards ───────────────────────────────────────────────────────────────

_ROLE_RANK = {
    "employee":    0,
    "trainer":     1,
    "manager":     2,
    "admin":       3,
    "super_admin": 4,
}


def _rank(role: str) -> int:
    return _ROLE_RANK.get(role, 0)


def require_admin(user: models.User = Depends(get_current_user)) -> models.User:
    if _rank(user.role) < _rank("admin"):
        raise HTTPException(403, "Admin access required")
    return user


def require_manager(user: models.User = Depends(get_current_user)) -> models.User:
    if _rank(user.role) < _rank("manager"):
        raise HTTPException(403, "Manager access required")
    return user


def require_trainer(user: models.User = Depends(get_current_user)) -> models.User:
    if _rank(user.role) < _rank("trainer"):
        raise HTTPException(403, "Trainer access required")
    return user
