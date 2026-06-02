"""
auth/router.py
──────────────
Login flow:

  1. Try Horilla HR (hr schema) first — validates against the real employee DB.
     On success, upsert a platform shadow user so /auth/me is a fast local
     lookup (no Horilla DB join on every request).

  2. Fall back to platform.users for seed / service accounts that don't exist
     in Horilla (e.g. the seeded "admin" account used during initial setup).

All downstream apps (Timesheet, SyncFlow, QC, Feedback) authenticate by
calling GET /auth/me with the LOF token — they receive full HR identity
(employee_id, department, job_role, manager_email …) without talking to
Horilla themselves.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session as DBSession

from database import get_db
import models
import schemas
from sqlalchemy.orm import Session as DBSession
from auth.service import (
    hash_password,
    verify_password,
    create_token,
    get_current_user,
    require_admin,
    get_company_context,
)
from typing import Optional as _Opt
from horilla_client import verify_horilla_login

router = APIRouter(prefix="/auth", tags=["auth"])

_ALL_APP_SLUGS = ["feedback", "qc", "timesheet", "hr", "syncflow"]


# ── helpers ───────────────────────────────────────────────────────────────────

def _upsert_shadow_user(hr: dict, db: DBSession) -> models.User:
    """
    Create or update the platform shadow user from Horilla HR data.
    The shadow user is the local record that /auth/me returns instantly.
    Password is set to a dummy value — Horilla owns the real credential.
    """
    user = (
        db.query(models.User)
        .filter(models.User.username == hr["username"])
        .first()
    )
    if not user:
        user = models.User(
            username=hr["username"],
            password_hash=hash_password("__horilla_sso__"),  # unusable
        )
        db.add(user)

    # Always sync HR fields so they stay current
    user.full_name           = hr["full_name"]
    user.role                = hr["platform_role"]
    user.email               = hr["email"]
    user.horilla_employee_id = hr["employee_id"]
    user.badge_id            = hr["badge_id"]
    user.department          = hr["department"]
    user.job_role            = hr["job_role"]
    user.job_position        = hr["job_position"]
    user.manager_email       = hr["manager_email"]

    db.commit()
    db.refresh(user)
    return user


def _build_token(user: models.User, db: DBSession = None) -> str:
    admin_scope_id = user.id if user.role == "admin" else None
    # Resolve company slug if user has a company assigned
    company_slug = None
    if user.company_id and db:
        co = db.query(models.Company).filter(models.Company.id == user.company_id).first()
        company_slug = co.slug if co else None
    return create_token(
        user_id=user.id,
        role=user.role,
        username=user.username,
        full_name=user.full_name,
        email=user.email,
        employee_id=user.horilla_employee_id,
        badge_id=user.badge_id,
        department=user.department,
        job_role=user.job_role,
        job_position=user.job_position,
        manager_email=user.manager_email,
        admin_scope_id=admin_scope_id,
        company_id=user.company_id,
        company_slug=company_slug,
    )


def _token_out(user: models.User, db: DBSession = None) -> schemas.TokenOut:
    return schemas.TokenOut(
        access_token=_build_token(user, db),
        role=user.role,
        username=user.username,
        full_name=user.full_name,
        email=user.email,
        employee_id=user.horilla_employee_id,
        badge_id=user.badge_id,
        department=user.department,
        job_role=user.job_role,
        job_position=user.job_position,
        manager_email=user.manager_email,
        company_id=user.company_id,
    )


# ── endpoints ─────────────────────────────────────────────────────────────────

@router.post("/login", response_model=schemas.TokenOut)
def login(body: schemas.LoginRequest, db: DBSession = Depends(get_db)):
    # ── Step 1: try Horilla HR ────────────────────────────────────────────────
    hr = verify_horilla_login(body.username, body.password)
    if hr:
        user = _upsert_shadow_user(hr, db)
        return _token_out(user, db)

    # ── Step 2: fall back to platform-only accounts (seed admin etc.) ─────────
    user = (
        db.query(models.User)
        .filter(models.User.username == body.username)
        .first()
    )
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Invalid username or password")

    return _token_out(user, db)


@router.get("/me", response_model=schemas.UserOut)
def me(user: models.User = Depends(get_current_user)):
    return schemas.UserOut.from_orm(user)


# ── user management (platform seed accounts / service accounts) ───────────────

@router.post("/users", response_model=schemas.UserOut)
def create_user(
    body: schemas.UserCreate,
    _: models.User = Depends(require_admin),
    db: DBSession = Depends(get_db),
):
    if db.query(models.User).filter(models.User.username == body.username).first():
        raise HTTPException(400, "Username already exists")
    u = models.User(
        username=body.username,
        password_hash=hash_password(body.password),
        role=body.role,
        full_name=body.full_name,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return schemas.UserOut.from_orm(u)


@router.get("/users", response_model=list[schemas.UserOut])
def list_users(
    _: models.User = Depends(require_admin),
    active_company_id: _Opt[str] = Depends(get_company_context),
    db: DBSession = Depends(get_db),
):
    # ── Company filter — includes children (hierarchy-aware) ─────────────────
    # active_company_id = None → all companies (super_admin "view all")
    # active_company_id = <id> → this company AND all its children
    #   e.g. selecting TRG also returns LOF users (LOF.parent_id = TRG.id)
    if active_company_id:
        from sqlalchemy import text as _text
        with db.connection() as conn:
            subtree_rows = conn.execute(_text("""
                WITH RECURSIVE subtree AS (
                    SELECT id FROM platform.companies WHERE id = :cid
                    UNION ALL
                    SELECT c.id FROM platform.companies c
                    JOIN subtree s ON c.parent_id = s.id
                )
                SELECT id FROM subtree
            """), {"cid": active_company_id}).fetchall()
        subtree_ids = [r[0] for r in subtree_rows]
        q = db.query(models.User).filter(models.User.company_id.in_(subtree_ids))
    else:
        q = db.query(models.User)
    return [schemas.UserOut.from_orm(u) for u in q.all()]


@router.delete("/users/{user_id}", status_code=204)
def delete_user(
    user_id: str,
    current: models.User = Depends(require_admin),
    db: DBSession = Depends(get_db),
):
    if user_id == current.id:
        raise HTTPException(400, "Cannot delete yourself")
    u = db.query(models.User).filter(models.User.id == user_id).first()
    if not u:
        raise HTTPException(404, "User not found")
    db.delete(u)
    db.commit()


# ── app-level access permissions ──────────────────────────────────────────────

@router.get("/me/apps")
def get_my_apps(
    user: models.User = Depends(get_current_user),
    db: DBSession = Depends(get_db),
):
    # super_admin sees every app with no restrictions
    if user.role == "super_admin":
        return {"apps": _ALL_APP_SLUGS, "scope": "all"}
    # admin sees every app (but scoped data within each app)
    if user.role == "admin":
        return {"apps": _ALL_APP_SLUGS, "scope": "admin"}
    perms = (
        db.query(models.AppPermission)
        .filter(models.AppPermission.user_id == user.id)
        .all()
    )
    return {"apps": [p.app_slug for p in perms]}


@router.post("/users/{user_id}/apps/{app_slug}", status_code=204)
def grant_app(
    user_id: str,
    app_slug: str,
    _: models.User = Depends(require_admin),
    db: DBSession = Depends(get_db),
):
    if app_slug not in _ALL_APP_SLUGS:
        raise HTTPException(400, f"Unknown app: {app_slug}")
    if not db.query(models.User).filter(models.User.id == user_id).first():
        raise HTTPException(404, "User not found")
    if not db.query(models.AppPermission).filter_by(user_id=user_id, app_slug=app_slug).first():
        db.add(models.AppPermission(user_id=user_id, app_slug=app_slug))
        db.commit()


@router.delete("/users/{user_id}/apps/{app_slug}", status_code=204)
def revoke_app(
    user_id: str,
    app_slug: str,
    _: models.User = Depends(require_admin),
    db: DBSession = Depends(get_db),
):
    perm = db.query(models.AppPermission).filter_by(user_id=user_id, app_slug=app_slug).first()
    if perm:
        db.delete(perm)
        db.commit()


@router.get("/users/{user_id}/apps")
def list_user_apps(
    user_id: str,
    _: models.User = Depends(require_admin),
    db: DBSession = Depends(get_db),
):
    perms = (
        db.query(models.AppPermission)
        .filter(models.AppPermission.user_id == user_id)
        .all()
    )
    return {"apps": [p.app_slug for p in perms]}
