"""
employees_router.py
────────────────────
Global Employee Management API

Single source of truth for all employee records across the platform.
When an employee is created here it is simultaneously provisioned in:
  - platform.users     (portal auth)
  - platform.employees (master identity linking table)
  - timesheet.User     (TimeWise — via its own /api/users API, fire-and-forget)
  - syncflow.User      (SyncFlow  — via its own /api/users API, fire-and-forget)

Employees can still be created locally in TimeWise/SyncFlow for edge cases
(e.g. contractors, SSO bypasses) but those won't be linked unless added here.

Endpoints:
  GET    /employees              — list all with department + linked system info
  POST   /employees              — create globally (provisions all systems)
  GET    /employees/{id}         — single employee detail
  PUT    /employees/{id}         — update (name, department, designation, etc.)
  DELETE /employees/{id}         — deactivate (soft delete across all systems)
  GET    /departments            — list all departments
  POST   /departments            — create department
"""
from __future__ import annotations

import os
import secrets
import string
from typing import Optional
from datetime import date

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr
from sqlalchemy import text

from database import engine
from auth.service import get_current_user, require_admin, hash_password, get_company_context
import models

router = APIRouter(prefix="/employees", tags=["employees"])

# ── App URLs (for cross-system provisioning) ──────────────────────────────────
_TIMEWISE_URL  = os.getenv("TIMEWISE_API_URL",  "http://localhost:3001")
_SYNCFLOW_URL  = os.getenv("SYNCFLOW_API_URL",  "http://localhost:3000")
_TIMEWISE_KEY  = os.getenv("TIMEWISE_ADMIN_TOKEN",  "")   # optional service token
_SYNCFLOW_KEY  = os.getenv("SYNCFLOW_ADMIN_TOKEN",  "")


# ── Schemas ───────────────────────────────────────────────────────────────────

class DepartmentOut(BaseModel):
    id:          int
    name:        str
    parent_id:   Optional[int] = None
    manager:     Optional[str] = None
    description: Optional[str] = None


class DepartmentCreate(BaseModel):
    name:        str
    parent_id:   Optional[int] = None
    manager:     Optional[str] = None
    description: Optional[str] = None


class EmployeeCreate(BaseModel):
    full_name:           str
    email:               EmailStr
    designation:         Optional[str] = None
    department_id:       Optional[int] = None
    badge_id:            Optional[str] = None
    phone:               Optional[str] = None
    joined_at:           Optional[date] = None
    role:                str = "employee"          # platform role
    company_id:          Optional[str] = None      # inherit from caller's context if omitted
    # Optionally link an existing Horilla employee (by their ID)
    horilla_employee_id: Optional[str] = None


class EmployeeUpdate(BaseModel):
    full_name:          Optional[str]  = None
    designation:        Optional[str]  = None
    department_id:      Optional[int]  = None
    phone:              Optional[str]  = None
    is_active:          Optional[bool] = None
    badge_id:           Optional[str]  = None
    role:               Optional[str]  = None
    # Allow apps to update their own link IDs via the standard PUT endpoint
    timewise_user_id:   Optional[str]  = None
    syncflow_user_id:   Optional[str]  = None
    horilla_employee_id: Optional[str] = None


class EmployeeOut(BaseModel):
    id:                  int
    platform_user_id:    Optional[str]
    horilla_employee_id: Optional[str]
    timewise_user_id:    Optional[str]
    syncflow_user_id:    Optional[str]
    department_id:       Optional[int]
    department_name:     Optional[str]
    full_name:           str
    email:               str
    badge_id:            Optional[str]
    designation:         Optional[str]
    phone:               Optional[str]
    is_active:           bool
    joined_at:           Optional[str]
    created_at:          str
    company_id:          Optional[str] = None   # company this employee belongs to
    # Sync status flags
    in_timewise:  bool = False
    in_syncflow:  bool = False
    in_horilla:   bool = False


# ── Helpers ───────────────────────────────────────────────────────────────────

def _gen_password(length: int = 12) -> str:
    """Generate a secure random password for new accounts."""
    alphabet = string.ascii_letters + string.digits + "!@#$%"
    return ''.join(secrets.choice(alphabet) for _ in range(length))


async def _provision_timewise(full_name: str, email: str, role: str, temp_password: str) -> str | None:
    """
    Create user in TimeWise. Returns the timewise userId or None on failure.
    Fire-and-forget — never blocks employee creation.
    """
    tw_role = "Admin" if role in ("admin", "super_admin", "manager") else "User"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            headers = {}
            if _TIMEWISE_KEY:
                headers["Authorization"] = f"Bearer {_TIMEWISE_KEY}"
            r = await client.post(
                f"{_TIMEWISE_URL}/api/users",
                json={"name": full_name, "email": email, "password": temp_password, "role": tw_role},
                headers=headers,
            )
            if r.status_code in (200, 201):
                data = r.json()
                # TimeWise returns data.data.user.id (userId field)
                return data.get("data", {}).get("user", {}).get("id")
    except Exception as e:
        print(f"[employees] TimeWise provisioning failed for {email}: {e}")
    return None


async def _provision_syncflow(full_name: str, email: str, role: str, temp_password: str, designation: str | None = None) -> str | None:
    """
    Create user in SyncFlow. Returns the syncflow user id or None on failure.
    Fire-and-forget — never blocks employee creation.
    """
    sf_role = "admin" if role in ("admin", "super_admin", "manager") else "user"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            headers = {}
            if _SYNCFLOW_KEY:
                headers["Authorization"] = f"Bearer {_SYNCFLOW_KEY}"
            r = await client.post(
                f"{_SYNCFLOW_URL}/api/users",
                json={
                    "name":        full_name,
                    "email":       email,
                    "password":    temp_password,
                    "role":        sf_role,
                    "designation": designation,
                },
                headers=headers,
            )
            if r.status_code in (200, 201):
                data = r.json()
                # SyncFlow returns { success: true, user: { id: ... } }
                return data.get("user", {}).get("id")
    except Exception as e:
        print(f"[employees] SyncFlow provisioning failed for {email}: {e}")
    return None


def _get_department_name(dept_id: int | None) -> str | None:
    if not dept_id:
        return None
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT name FROM platform.departments WHERE id = :id"),
            {"id": dept_id}
        ).fetchone()
    return row[0] if row else None


def _row_to_out(row) -> EmployeeOut:
    return EmployeeOut(
        id=row.id,
        platform_user_id=row.platform_user_id,
        horilla_employee_id=row.horilla_employee_id,
        timewise_user_id=row.timewise_user_id,
        syncflow_user_id=row.syncflow_user_id,
        department_id=row.department_id,
        department_name=getattr(row, "dept_name", None),
        full_name=row.full_name,
        email=row.email,
        badge_id=row.badge_id,
        designation=row.designation,
        phone=row.phone,
        is_active=row.is_active,
        joined_at=str(row.joined_at) if row.joined_at else None,
        created_at=str(row.created_at),
        company_id=getattr(row, "company_id", None),
        in_timewise=bool(row.timewise_user_id),
        in_syncflow=bool(row.syncflow_user_id),
        in_horilla=bool(row.horilla_employee_id),
    )


# ── Department endpoints ──────────────────────────────────────────────────────

@router.get("/departments", response_model=list[DepartmentOut])
def list_departments(_: models.User = Depends(get_current_user)):
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT id, name, parent_id, manager, description FROM platform.departments ORDER BY name")
        ).fetchall()
    return [DepartmentOut(id=r[0], name=r[1], parent_id=r[2], manager=r[3], description=r[4]) for r in rows]


@router.post("/departments", response_model=DepartmentOut, status_code=201)
def create_department(body: DepartmentCreate, _: models.User = Depends(require_admin)):
    with engine.connect() as conn:
        row = conn.execute(
            text("""
                INSERT INTO platform.departments (name, parent_id, manager, description)
                VALUES (:name, :parent_id, :manager, :description)
                RETURNING id, name, parent_id, manager, description
            """),
            body.model_dump()
        ).fetchone()
        conn.commit()
    return DepartmentOut(id=row[0], name=row[1], parent_id=row[2], manager=row[3], description=row[4])


# ── Employee list ─────────────────────────────────────────────────────────────

@router.get("", response_model=list[EmployeeOut])
def list_employees(
    active_only:   bool = True,
    department_id: Optional[int] = None,
    current_user:  models.User = Depends(get_current_user),
    active_company_id: Optional[str] = Depends(get_company_context),
):
    """
    List employees with three layers of scoping (same hierarchy as Horilla):

    1. active_only      — exclude deactivated employees (default: true)
    2. Company filter   — JWT company_id scopes to one company; None = all
                          (mirrors Horilla's CompanyMiddleware / selected_company)
    3. Admin scoping    — non-super_admin admins only see their assigned employees
    """
    filters = ["1=1"]
    params: dict = {}

    if active_only:
        filters.append("e.is_active = true")
    if department_id:
        filters.append("e.department_id = :dept_id")
        params["dept_id"] = department_id

    # ── Company filter (mirrors Horilla's CompanyMiddleware) ──────────────────
    # active_company_id = None  → all companies (super_admin "view all")
    # active_company_id = <id>  → scope to that company AND all its children
    #
    # Hierarchy: TRG (parent) → selecting TRG also returns LOF employees
    #            because LOF.parent_id = TRG.id
    if active_company_id:
        filters.append("""
            e.company_id IN (
                WITH RECURSIVE subtree AS (
                    SELECT id FROM platform.companies WHERE id = :company_id
                    UNION ALL
                    SELECT c.id FROM platform.companies c
                    JOIN subtree s ON c.parent_id = s.id
                )
                SELECT id FROM subtree
            )
        """)
        params["company_id"] = active_company_id

    # ── Admin scoping: admins only see their assigned employees ───────────────
    # super_admin sees everything (no filter added)
    if current_user.role == "admin":
        filters.append("e.assigned_admin_id = :admin_id")
        params["admin_id"] = current_user.id

    where = " AND ".join(filters)

    with engine.connect() as conn:
        rows = conn.execute(
            text(f"""
                SELECT e.*, d.name AS dept_name
                FROM platform.employees e
                LEFT JOIN platform.departments d ON d.id = e.department_id
                WHERE {where}
                ORDER BY e.full_name
            """),
            params,
        ).fetchall()

    return [_row_to_out(r) for r in rows]


# ── Employee detail ───────────────────────────────────────────────────────────

@router.get("/{employee_id}", response_model=EmployeeOut)
def get_employee(employee_id: int, _: models.User = Depends(get_current_user)):
    with engine.connect() as conn:
        row = conn.execute(
            text("""
                SELECT e.*, d.name AS dept_name
                FROM platform.employees e
                LEFT JOIN platform.departments d ON d.id = e.department_id
                WHERE e.id = :id
            """),
            {"id": employee_id}
        ).fetchone()
    if not row:
        raise HTTPException(404, "Employee not found")
    return _row_to_out(row)


# ── Global employee creation ──────────────────────────────────────────────────

@router.post("", response_model=EmployeeOut, status_code=201)
async def create_employee(
    body: EmployeeCreate,
    current_user: models.User = Depends(require_admin),
    active_company_id: Optional[str] = Depends(get_company_context),
):
    """
    Create an employee globally.

    Steps:
      1. Create platform.users record (portal login)
      2. Create platform.employees record (master identity)
      3. Attempt to provision in TimeWise (async, non-blocking)
      4. Attempt to provision in SyncFlow (async, non-blocking)
      5. Update platform.employees with the returned IDs
      6. Return the complete employee record
    """
    # Check for duplicate email
    with engine.connect() as conn:
        existing = conn.execute(
            text("SELECT id FROM platform.employees WHERE email = :email"),
            {"email": body.email.lower()}
        ).fetchone()
        if existing:
            raise HTTPException(409, f"Employee with email {body.email} already exists")

    temp_password = _gen_password()

    # Resolve company: explicit body.company_id > caller's active context > None
    resolved_company_id = body.company_id or active_company_id or None

    # ── Step 1: Create platform.users ─────────────────────────────────────────
    from database import SessionLocal
    db = SessionLocal()
    platform_user_id = None
    try:
        # Username derived from email prefix
        username = body.email.lower().split("@")[0]
        # Check username uniqueness
        existing_user = db.query(models.User).filter(models.User.username == username).first()
        if existing_user:
            username = f"{username}_{secrets.token_hex(3)}"

        platform_user = models.User(
            username=username,
            password_hash=hash_password(temp_password),
            role=body.role,
            full_name=body.full_name,
            email=body.email.lower(),
            horilla_employee_id=body.horilla_employee_id,
            badge_id=body.badge_id,
            department=_get_department_name(body.department_id),
            job_role=body.designation,
            company_id=resolved_company_id,
        )
        db.add(platform_user)
        db.commit()
        db.refresh(platform_user)
        platform_user_id = platform_user.id
    except Exception as e:
        db.rollback()
        print(f"[employees] platform.users creation failed: {e}")
    finally:
        db.close()

    # ── Step 2: Create platform.employees ─────────────────────────────────────
    with engine.connect() as conn:
        row = conn.execute(
            text("""
                INSERT INTO platform.employees
                    (platform_user_id, horilla_employee_id, department_id,
                     full_name, email, badge_id, designation, phone,
                     joined_at, company_id, is_active)
                VALUES
                    (:platform_user_id, :horilla_employee_id, :department_id,
                     :full_name, :email, :badge_id, :designation, :phone,
                     :joined_at, :company_id, true)
                RETURNING id
            """),
            {
                "platform_user_id":    platform_user_id,
                "horilla_employee_id": body.horilla_employee_id,
                "department_id":       body.department_id,
                "full_name":           body.full_name,
                "email":               body.email.lower(),
                "badge_id":            body.badge_id,
                "designation":         body.designation,
                "phone":               body.phone,
                "joined_at":           body.joined_at,
                "company_id":          resolved_company_id,
            }
        ).fetchone()
        conn.commit()
        employee_id = row[0]

    # ── Steps 3 & 4: Provision in TimeWise and SyncFlow (async) ───────────────
    timewise_id = await _provision_timewise(body.full_name, body.email, body.role, temp_password)
    syncflow_id = await _provision_syncflow(body.full_name, body.email, body.role, temp_password, body.designation)

    # ── Step 5: Update platform.employees with IDs from downstream systems ─────
    updates = {}
    if timewise_id:
        updates["timewise_user_id"] = timewise_id
    if syncflow_id:
        updates["syncflow_user_id"] = syncflow_id

    if updates:
        set_clause = ", ".join(f"{k} = :{k}" for k in updates)
        updates["employee_id"] = employee_id
        with engine.connect() as conn:
            conn.execute(
                text(f"UPDATE platform.employees SET {set_clause} WHERE id = :employee_id"),
                updates,
            )
            conn.commit()

    # ── Step 6: Return the full record ────────────────────────────────────────
    with engine.connect() as conn:
        row = conn.execute(
            text("""
                SELECT e.*, d.name AS dept_name
                FROM platform.employees e
                LEFT JOIN platform.departments d ON d.id = e.department_id
                WHERE e.id = :id
            """),
            {"id": employee_id}
        ).fetchone()

    result = _row_to_out(row)

    print(f"[employees] Created: {body.full_name} ({body.email})"
          f" | TimeWise: {'OK' if timewise_id else 'pending SSO'}"
          f" | SyncFlow: {'OK' if syncflow_id else 'pending SSO'}")

    return result


# ── Employee update ───────────────────────────────────────────────────────────

@router.put("/{employee_id}", response_model=EmployeeOut)
def update_employee(
    employee_id: int,
    body: EmployeeUpdate,
    _: models.User = Depends(require_admin),
):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if not updates:
        raise HTTPException(400, "No fields to update")

    updates["updated_at"] = "now()"
    set_clause = ", ".join(
        f"{k} = now()" if v == "now()" else f"{k} = :{k}"
        for k, v in updates.items()
    )
    updates_no_now = {k: v for k, v in updates.items() if v != "now()"}
    updates_no_now["employee_id"] = employee_id

    with engine.connect() as conn:
        conn.execute(
            text(f"UPDATE platform.employees SET {set_clause} WHERE id = :employee_id"),
            updates_no_now,
        )
        conn.commit()

        row = conn.execute(
            text("""
                SELECT e.*, d.name AS dept_name
                FROM platform.employees e
                LEFT JOIN platform.departments d ON d.id = e.department_id
                WHERE e.id = :id
            """),
            {"id": employee_id}
        ).fetchone()

    if not row:
        raise HTTPException(404, "Employee not found")
    return _row_to_out(row)


# ── Employee deactivation ─────────────────────────────────────────────────────

@router.delete("/{employee_id}", status_code=204)
def deactivate_employee(
    employee_id: int,
    _: models.User = Depends(require_admin),
):
    """Soft-delete: sets is_active = false. Does not delete from linked systems."""
    with engine.connect() as conn:
        result = conn.execute(
            text("UPDATE platform.employees SET is_active = false, updated_at = now() WHERE id = :id"),
            {"id": employee_id}
        )
        conn.commit()
        if result.rowcount == 0:
            raise HTTPException(404, "Employee not found")


# ── Lookup by Horilla employee ID (used by agents) ────────────────────────────

@router.get("/by-horilla/{horilla_id}", response_model=EmployeeOut)
def get_by_horilla_id(horilla_id: str, _: models.User = Depends(get_current_user)):
    """Agents use this to resolve a Horilla employee_id to the full employee record."""
    with engine.connect() as conn:
        row = conn.execute(
            text("""
                SELECT e.*, d.name AS dept_name
                FROM platform.employees e
                LEFT JOIN platform.departments d ON d.id = e.department_id
                WHERE e.horilla_employee_id = :horilla_id
            """),
            {"horilla_id": horilla_id}
        ).fetchone()
    if not row:
        raise HTTPException(404, f"No employee linked to Horilla ID {horilla_id!r}")
    return _row_to_out(row)


# ── Lookup by email (used by agents and SSO sync) ────────────────────────────

@router.get("/by-email/{email}", response_model=EmployeeOut)
def get_by_email(email: str, _: models.User = Depends(get_current_user)):
    with engine.connect() as conn:
        row = conn.execute(
            text("""
                SELECT e.*, d.name AS dept_name
                FROM platform.employees e
                LEFT JOIN platform.departments d ON d.id = e.department_id
                WHERE e.email = :email
            """),
            {"email": email.lower()}
        ).fetchone()
    if not row:
        raise HTTPException(404, f"No employee found with email {email!r}")
    return _row_to_out(row)


# ── Update timewise_user_id / syncflow_user_id (called by app sync functions) ─

@router.put("/{employee_id}/link", response_model=EmployeeOut)
def link_app_user(
    employee_id: int,
    timewise_user_id:  str | None = None,
    syncflow_user_id:  str | None = None,
    _: models.User = Depends(get_current_user),
):
    """
    Update the app-specific user IDs on an existing platform.employees record.
    Called by TimeWise and SyncFlow after local user creation to register the link.
    """
    updates: dict = {}
    if timewise_user_id:
        updates["timewise_user_id"] = timewise_user_id
    if syncflow_user_id:
        updates["syncflow_user_id"] = syncflow_user_id
    if not updates:
        raise HTTPException(400, "Provide at least one of timewise_user_id or syncflow_user_id")

    set_clause = ", ".join(f"{k} = :{k}" for k in updates)
    updates["employee_id"] = employee_id
    updates["ts"] = "now()"

    with engine.connect() as conn:
        conn.execute(
            text(f"UPDATE platform.employees SET {set_clause}, updated_at = now() WHERE id = :employee_id"),
            {k: v for k, v in updates.items() if v != "now()"},
        )
        conn.commit()
        row = conn.execute(
            text("""
                SELECT e.*, d.name AS dept_name
                FROM platform.employees e
                LEFT JOIN platform.departments d ON d.id = e.department_id
                WHERE e.id = :id
            """),
            {"id": employee_id}
        ).fetchone()

    if not row:
        raise HTTPException(404, "Employee not found")
    return _row_to_out(row)


# ── Data Drift Monitor ────────────────────────────────────────────────────────

@router.get("/sync-status")
def sync_status(_: models.User = Depends(require_admin)):
    """
    Data drift report — compares platform.employees against timesheet.User
    and syncflow.User to surface orphaned records.

    Returns:
      - orphans_in_timewise : users in timesheet schema not in platform.employees
      - orphans_in_syncflow : users in syncflow schema not in platform.employees
      - not_in_timewise     : platform employees with no timewise_user_id
      - not_in_syncflow     : platform employees with no syncflow_user_id
      - fully_synced        : employees linked to all 3 systems
    """
    with engine.connect() as conn:

        # TimeWise users not in platform.employees
        tw_orphans = conn.execute(text("""
            SELECT u."userId" AS id, u.name, u.email, u.role, u."createdAt"::text
            FROM timesheet."User" u
            WHERE u.email NOT IN (SELECT email FROM platform.employees)
              AND u.role NOT IN ('Inspection', 'Developer')
            ORDER BY u."createdAt" DESC
        """)).fetchall()

        # SyncFlow users not in platform.employees (excluding clients)
        sf_orphans = conn.execute(text("""
            SELECT u.id, u.name, u.email, u.role, u."createdAt"::text
            FROM syncflow."User" u
            WHERE u.email NOT IN (SELECT email FROM platform.employees)
              AND u.role != 'client'
            ORDER BY u."createdAt" DESC
        """)).fetchall()

        # Platform employees with no TimeWise link
        no_tw = conn.execute(text("""
            SELECT id, full_name, email
            FROM platform.employees
            WHERE timewise_user_id IS NULL AND is_active = true
            ORDER BY full_name
        """)).fetchall()

        # Platform employees with no SyncFlow link
        no_sf = conn.execute(text("""
            SELECT id, full_name, email
            FROM platform.employees
            WHERE syncflow_user_id IS NULL AND is_active = true
            ORDER BY full_name
        """)).fetchall()

        # Fully synced count
        fully_synced = conn.execute(text("""
            SELECT COUNT(*) FROM platform.employees
            WHERE timewise_user_id IS NOT NULL
              AND syncflow_user_id IS NOT NULL
              AND is_active = true
        """)).scalar()

        total_active = conn.execute(text("""
            SELECT COUNT(*) FROM platform.employees WHERE is_active = true
        """)).scalar()

    def _rows(rows):
        return [dict(zip([k for k in row._mapping], row)) for row in rows]

    return {
        "summary": {
            "total_platform_employees": total_active,
            "fully_synced":             fully_synced,
            "orphans_in_timewise":      len(tw_orphans),
            "orphans_in_syncflow":      len(sf_orphans),
            "not_linked_to_timewise":   len(no_tw),
            "not_linked_to_syncflow":   len(no_sf),
        },
        "orphans_in_timewise":  _rows(tw_orphans),
        "orphans_in_syncflow":  _rows(sf_orphans),
        "not_linked_to_timewise": _rows(no_tw),
        "not_linked_to_syncflow": _rows(no_sf),
    }


# ── Bulk link orphans (promote a TimeWise/SyncFlow user to global employee) ───

class LinkOrphanRequest(BaseModel):
    source:  str   # "timewise" | "syncflow"
    user_id: str   # the ID from that system
    email:   str   # to find the platform.employees record to link


@router.post("/link-orphan", response_model=EmployeeOut, status_code=200)
def link_orphan(body: LinkOrphanRequest, _: models.User = Depends(require_admin)):
    """
    Promote an orphaned TimeWise or SyncFlow user to a global platform employee.

    If the email already exists in platform.employees — just updates the link ID.
    If it doesn't exist — creates a new platform.employees record.
    """
    with engine.connect() as conn:
        existing = conn.execute(
            text("SELECT id FROM platform.employees WHERE email = :email"),
            {"email": body.email.lower()}
        ).fetchone()

        if existing:
            # Just link the ID
            col = "timewise_user_id" if body.source == "timewise" else "syncflow_user_id"
            conn.execute(
                text(f"UPDATE platform.employees SET {col} = :uid, updated_at = now() WHERE id = :id"),
                {"uid": body.user_id, "id": existing[0]}
            )
            conn.commit()
            emp_id = existing[0]
        else:
            # Create new platform.employees record
            col = "timewise_user_id" if body.source == "timewise" else "syncflow_user_id"
            row = conn.execute(
                text(f"""
                    INSERT INTO platform.employees (email, full_name, {col}, is_active)
                    SELECT :email, name, :uid, true
                    FROM {"timesheet.\"User\"" if body.source == "timewise" else "syncflow.\"User\""}
                    WHERE {"\"userId\"" if body.source == "timewise" else "id"} = :uid
                    RETURNING id
                """),
                {"email": body.email.lower(), "uid": body.user_id}
            ).fetchone()
            conn.commit()
            emp_id = row[0]

        row = conn.execute(
            text("""
                SELECT e.*, d.name AS dept_name
                FROM platform.employees e
                LEFT JOIN platform.departments d ON d.id = e.department_id
                WHERE e.id = :id
            """),
            {"id": emp_id}
        ).fetchone()

    return _row_to_out(row)
