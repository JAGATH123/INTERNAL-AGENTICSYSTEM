"""
hierarchy_router.py
────────────────────
SuperAdmin ↔ Admin hierarchy management.

Architecture:
  - ONE super_admin  — sees everything, creates/removes admins
  - MANY admins      — each sees ONLY their assigned employees
  - Employees        — assigned to exactly one admin (or unassigned)

Endpoints:
  GET  /hierarchy/admins                        — list all admins + their user counts
  POST /hierarchy/admins                        — create a new admin account
  DELETE /hierarchy/admins/{admin_id}           — demote admin back to employee
  GET  /hierarchy/admins/{admin_id}/employees   — list employees assigned to an admin
  POST /hierarchy/admins/{admin_id}/assign      — assign employees to an admin
  DELETE /hierarchy/admins/{admin_id}/employees/{emp_id} — unassign one employee
  GET  /scope/users                             — get scoped emails for an admin (used by apps)
"""
from __future__ import annotations

import os
import secrets
import string
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr
from sqlalchemy import text
from sqlalchemy.orm import Session as DBSession

from database import engine, SessionLocal
from auth.service import (
    get_current_user,
    require_admin,
    hash_password,
    get_company_context,
    _rank,
)
from typing import Optional as _Opt
import models

router = APIRouter(prefix="/hierarchy", tags=["hierarchy"])
scope_router = APIRouter(prefix="/scope", tags=["scope"])


# ── Guards ────────────────────────────────────────────────────────────────────

def require_super_admin(user: models.User = Depends(get_current_user)) -> models.User:
    if user.role != "super_admin":
        raise HTTPException(403, "Super Admin access required")
    return user


def require_admin_or_super(user: models.User = Depends(get_current_user)) -> models.User:
    if _rank(user.role) < _rank("admin"):
        raise HTTPException(403, "Admin access required")
    return user


# ── Schemas ───────────────────────────────────────────────────────────────────

class CreateAdminRequest(BaseModel):
    full_name:  str
    email:      EmailStr
    username:   Optional[str] = None   # defaults to email prefix
    password:   Optional[str] = None   # auto-generated if omitted


class AssignEmployeesRequest(BaseModel):
    employee_ids: list[int]            # platform.employees.id list


class AdminOut(BaseModel):
    id:             str
    username:       str
    full_name:      Optional[str]
    email:          Optional[str]
    role:           str
    created_by_id:  Optional[str]
    employee_count: int = 0


class EmployeeShort(BaseModel):
    id:          int
    full_name:   str
    email:       str
    designation: Optional[str]
    department_name: Optional[str]
    is_active:   bool


# ── Helper ────────────────────────────────────────────────────────────────────

def _gen_password(length: int = 12) -> str:
    alphabet = string.ascii_letters + string.digits + "!@#$%"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _admin_employee_count(admin_id: str) -> int:
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT COUNT(*) FROM platform.employees WHERE assigned_admin_id = :aid AND is_active = true"),
            {"aid": admin_id},
        ).fetchone()
    return int(row[0]) if row else 0


# ── Admin list ────────────────────────────────────────────────────────────────

@router.get("/admins", response_model=list[AdminOut])
def list_admins(
    _: models.User = Depends(require_super_admin),
    active_company_id: _Opt[str] = Depends(get_company_context),
):
    db = SessionLocal()
    try:
        q = db.query(models.User).filter(models.User.role == "admin")
        # ── Company filter — hierarchy-aware (TRG includes LOF) ──────────────
        if active_company_id:
            from sqlalchemy import text as _text
            with engine.connect() as _conn:
                subtree_rows = _conn.execute(_text("""
                    WITH RECURSIVE subtree AS (
                        SELECT id FROM platform.companies WHERE id = :cid
                        UNION ALL
                        SELECT c.id FROM platform.companies c
                        JOIN subtree s ON c.parent_id = s.id
                    )
                    SELECT id FROM subtree
                """), {"cid": active_company_id}).fetchall()
            subtree_ids = [r[0] for r in subtree_rows]
            q = q.filter(models.User.company_id.in_(subtree_ids))
        admins = q.all()
        return [
            AdminOut(
                id=a.id,
                username=a.username,
                full_name=a.full_name,
                email=a.email,
                role=a.role,
                created_by_id=a.created_by_id,
                employee_count=_admin_employee_count(a.id),
            )
            for a in admins
        ]
    finally:
        db.close()


# ── Create admin ──────────────────────────────────────────────────────────────

@router.post("/admins", response_model=AdminOut, status_code=201)
def create_admin(body: CreateAdminRequest, current: models.User = Depends(require_super_admin)):
    db = SessionLocal()
    try:
        username = body.username or body.email.lower().split("@")[0]

        # Ensure unique username
        if db.query(models.User).filter(models.User.username == username).first():
            username = f"{username}_{secrets.token_hex(3)}"

        raw_password = body.password or _gen_password()

        new_admin = models.User(
            username=username,
            password_hash=hash_password(raw_password),
            role="admin",
            full_name=body.full_name,
            email=body.email.lower(),
            created_by_id=current.id,
        )
        db.add(new_admin)
        db.commit()
        db.refresh(new_admin)

        # Also create / update in platform.employees so the admin appears in the directory
        with engine.connect() as conn:
            conn.execute(
                text("""
                    INSERT INTO platform.employees (platform_user_id, full_name, email, is_active)
                    VALUES (:uid, :name, :email, true)
                    ON CONFLICT (email) DO UPDATE
                        SET platform_user_id = EXCLUDED.platform_user_id,
                            full_name        = EXCLUDED.full_name
                """),
                {"uid": new_admin.id, "name": body.full_name, "email": body.email.lower()},
            )
            conn.commit()

        print(
            f"[hierarchy] Admin created: {body.full_name} ({body.email})"
            f" | username={username}"
            f" | temp_password={'(custom)' if body.password else raw_password}"
        )

        return AdminOut(
            id=new_admin.id,
            username=new_admin.username,
            full_name=new_admin.full_name,
            email=new_admin.email,
            role=new_admin.role,
            created_by_id=new_admin.created_by_id,
            employee_count=0,
        )
    finally:
        db.close()


# ── Demote admin ──────────────────────────────────────────────────────────────

@router.delete("/admins/{admin_id}", status_code=204)
def demote_admin(admin_id: str, _: models.User = Depends(require_super_admin)):
    db = SessionLocal()
    try:
        user = db.query(models.User).filter(models.User.id == admin_id, models.User.role == "admin").first()
        if not user:
            raise HTTPException(404, "Admin not found")

        # Unassign all their employees first
        with engine.connect() as conn:
            conn.execute(
                text("UPDATE platform.employees SET assigned_admin_id = NULL WHERE assigned_admin_id = :aid"),
                {"aid": admin_id},
            )
            conn.commit()

        user.role = "employee"
        db.commit()
    finally:
        db.close()


# ── List employees under an admin ─────────────────────────────────────────────

@router.get("/admins/{admin_id}/employees", response_model=list[EmployeeShort])
def list_admin_employees(admin_id: str, _: models.User = Depends(require_admin_or_super)):
    with engine.connect() as conn:
        rows = conn.execute(
            text("""
                SELECT e.id, e.full_name, e.email, e.designation, e.is_active,
                       d.name AS department_name
                FROM platform.employees e
                LEFT JOIN platform.departments d ON d.id = e.department_id
                WHERE e.assigned_admin_id = :aid
                ORDER BY e.full_name
            """),
            {"aid": admin_id},
        ).fetchall()
    return [
        EmployeeShort(
            id=r.id,
            full_name=r.full_name,
            email=r.email,
            designation=r.designation,
            department_name=r.department_name,
            is_active=r.is_active,
        )
        for r in rows
    ]


# ── Assign employees to an admin ──────────────────────────────────────────────

@router.post("/admins/{admin_id}/assign", status_code=204)
def assign_employees(
    admin_id: str,
    body: AssignEmployeesRequest,
    _: models.User = Depends(require_super_admin),
):
    # Verify admin exists
    db = SessionLocal()
    try:
        admin = db.query(models.User).filter(models.User.id == admin_id, models.User.role == "admin").first()
        if not admin:
            raise HTTPException(404, "Admin not found")
    finally:
        db.close()

    if not body.employee_ids:
        return

    with engine.connect() as conn:
        for emp_id in body.employee_ids:
            conn.execute(
                text("UPDATE platform.employees SET assigned_admin_id = :aid WHERE id = :eid"),
                {"aid": admin_id, "eid": emp_id},
            )
        conn.commit()


# ── Unassign a single employee ────────────────────────────────────────────────

@router.delete("/admins/{admin_id}/employees/{emp_id}", status_code=204)
def unassign_employee(
    admin_id: str,
    emp_id: int,
    _: models.User = Depends(require_super_admin),
):
    with engine.connect() as conn:
        conn.execute(
            text("""
                UPDATE platform.employees
                SET assigned_admin_id = NULL
                WHERE id = :eid AND assigned_admin_id = :aid
            """),
            {"eid": emp_id, "aid": admin_id},
        )
        conn.commit()


# ── List unassigned employees ─────────────────────────────────────────────────

@router.get("/unassigned", response_model=list[EmployeeShort])
def list_unassigned(
    _: models.User = Depends(require_super_admin),
    active_company_id: _Opt[str] = Depends(get_company_context),
):
    # ── Company filter — hierarchy-aware (TRG includes LOF children) ─────────
    if active_company_id:
        company_clause = """
            AND e.company_id IN (
                WITH RECURSIVE subtree AS (
                    SELECT id FROM platform.companies WHERE id = :cid
                    UNION ALL
                    SELECT c.id FROM platform.companies c
                    JOIN subtree s ON c.parent_id = s.id
                )
                SELECT id FROM subtree
            )
        """
        params: dict = {"cid": active_company_id}
    else:
        company_clause = ""
        params = {}
    with engine.connect() as conn:
        rows = conn.execute(
            text(f"""
                SELECT e.id, e.full_name, e.email, e.designation, e.is_active,
                       d.name AS department_name
                FROM platform.employees e
                LEFT JOIN platform.departments d ON d.id = e.department_id
                WHERE e.assigned_admin_id IS NULL AND e.is_active = true
                  {company_clause}
                ORDER BY e.full_name
            """),
            params,
        ).fetchall()
    return [
        EmployeeShort(
            id=r.id,
            full_name=r.full_name,
            email=r.email,
            designation=r.designation,
            department_name=r.department_name,
            is_active=r.is_active,
        )
        for r in rows
    ]


# ── Scope endpoint (used by TimeWise, SyncFlow to filter by admin) ────────────

@scope_router.get("/users")
def get_scope(
    admin_email: Optional[str] = None,
    admin_id:    Optional[str] = None,
    current: models.User = Depends(get_current_user),
):
    """
    Returns the list of employee emails that an admin is allowed to see.

    Called by TimeWise and SyncFlow when an admin-role user fetches the user list.
    They pass the admin's email or platform user_id.

    Super admin → returns empty list (signal for "see all").
    Admin       → returns their assigned employees' emails.
    """
    db = SessionLocal()
    try:
        # Resolve which admin we're scoping for
        if admin_id:
            target = db.query(models.User).filter(models.User.id == admin_id).first()
        elif admin_email:
            target = db.query(models.User).filter(models.User.email == admin_email.lower()).first()
        else:
            target = current

        if not target:
            raise HTTPException(404, "Admin not found")

        # super_admin → no restriction
        if target.role == "super_admin":
            return {"emails": [], "scope": "all", "admin_id": target.id}

        if target.role != "admin":
            raise HTTPException(403, "Target user is not an admin")
    finally:
        db.close()

    # Return emails of assigned employees
    with engine.connect() as conn:
        rows = conn.execute(
            text("""
                SELECT e.email
                FROM platform.employees e
                WHERE e.assigned_admin_id = :aid AND e.is_active = true
            """),
            {"aid": target.id},
        ).fetchall()

    emails = [r[0] for r in rows]
    return {"emails": emails, "scope": "scoped", "admin_id": target.id}
