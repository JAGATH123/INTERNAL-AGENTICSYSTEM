"""
company_router.py
─────────────────
Global Company / Entity Registry

Horilla HR has the same concept internally.
Here it is centralized so every module (TimeWise, SyncFlow, Portal)
shares ONE company list and ONE company context.

Structure supported:
    TRG  (parent=None)
     └── LOF  (parent=TRG)
    CMIS (parent=None)
    TRI  (parent=None)

Flow:
  1. SuperAdmin creates companies here.
  2. Employees are assigned a company_id in platform.employees.
  3. JWT carries company_id of the user's company.
  4. POST /companies/switch → issues a new JWT scoped to chosen company.
  5. Every module filters its data by company_id from the JWT.
"""

from __future__ import annotations

from typing import Optional, List
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session as DBSession

from database import get_db
import models
from auth.service import get_current_user, require_admin, create_token, _ROLE_RANK

router       = APIRouter(prefix="/companies", tags=["companies"])
switch_router = APIRouter(tags=["companies"])


# ── Schemas ───────────────────────────────────────────────────────────────────

class CompanyCreate(BaseModel):
    name:      str
    slug:      str
    parent_id: Optional[str] = None
    logo_url:  Optional[str] = None

class CompanyUpdate(BaseModel):
    name:      Optional[str] = None
    slug:      Optional[str] = None
    parent_id: Optional[str] = None
    logo_url:  Optional[str] = None
    is_active: Optional[bool] = None

class CompanyOut(BaseModel):
    id:        str
    name:      str
    slug:      str
    parent_id: Optional[str] = None
    logo_url:  Optional[str] = None
    is_active: bool
    created_at: datetime
    children:  List["CompanyOut"] = []

    class Config:
        from_attributes = True

CompanyOut.model_rebuild()

class SwitchCompanyRequest(BaseModel):
    company_id: Optional[str] = None   # None = "all companies" (super_admin only)

class SwitchCompanyOut(BaseModel):
    access_token: str
    token_type:   str = "bearer"
    company_id:   Optional[str]
    company_name: Optional[str]
    company_slug: Optional[str]


# ── Helpers ───────────────────────────────────────────────────────────────────

def _require_super_admin(user: models.User = Depends(get_current_user)) -> models.User:
    if _ROLE_RANK.get(user.role, 0) < _ROLE_RANK["super_admin"]:
        raise HTTPException(403, "Super-admin access required")
    return user


def _company_out(c: models.Company) -> dict:
    return {
        "id":         c.id,
        "name":       c.name,
        "slug":       c.slug,
        "parent_id":  c.parent_id,
        "logo_url":   c.logo_url,
        "is_active":  c.is_active,
        "created_at": c.created_at,
        "children":   [_company_out(ch) for ch in (c.children or []) if ch.is_active],
    }


# ── Company CRUD ──────────────────────────────────────────────────────────────

@router.get("", response_model=List[CompanyOut])
def list_companies(
    flat: bool = False,
    _: models.User = Depends(get_current_user),
    db: DBSession = Depends(get_db),
):
    """
    flat=false (default) → returns tree structure (parents with children nested)
    flat=true            → returns all companies as a flat list
    """
    if flat:
        companies = db.query(models.Company).filter(models.Company.is_active == True).all()
        return [_company_out(c) for c in companies]

    # tree: only top-level (no parent)
    roots = (
        db.query(models.Company)
        .filter(models.Company.parent_id == None, models.Company.is_active == True)
        .all()
    )
    return [_company_out(c) for c in roots]


@router.get("/{company_id}", response_model=CompanyOut)
def get_company(
    company_id: str,
    _: models.User = Depends(get_current_user),
    db: DBSession = Depends(get_db),
):
    c = db.query(models.Company).filter(models.Company.id == company_id).first()
    if not c:
        raise HTTPException(404, "Company not found")
    return _company_out(c)


@router.post("", response_model=CompanyOut, status_code=201)
def create_company(
    body: CompanyCreate,
    _: models.User = Depends(_require_super_admin),
    db: DBSession = Depends(get_db),
):
    if db.query(models.Company).filter(models.Company.slug == body.slug).first():
        raise HTTPException(409, f"Company with slug '{body.slug}' already exists")
    if body.parent_id:
        parent = db.query(models.Company).filter(models.Company.id == body.parent_id).first()
        if not parent:
            raise HTTPException(404, "Parent company not found")

    c = models.Company(
        name=body.name,
        slug=body.slug,
        parent_id=body.parent_id,
        logo_url=body.logo_url,
    )
    db.add(c)
    db.commit()
    db.refresh(c)
    return _company_out(c)


@router.put("/{company_id}", response_model=CompanyOut)
def update_company(
    company_id: str,
    body: CompanyUpdate,
    _: models.User = Depends(_require_super_admin),
    db: DBSession = Depends(get_db),
):
    c = db.query(models.Company).filter(models.Company.id == company_id).first()
    if not c:
        raise HTTPException(404, "Company not found")
    if body.slug and body.slug != c.slug:
        if db.query(models.Company).filter(models.Company.slug == body.slug).first():
            raise HTTPException(409, f"Slug '{body.slug}' already taken")
    for field, val in body.model_dump(exclude_none=True).items():
        setattr(c, field, val)
    db.commit()
    db.refresh(c)
    return _company_out(c)


@router.delete("/{company_id}", status_code=204)
def delete_company(
    company_id: str,
    _: models.User = Depends(_require_super_admin),
    db: DBSession = Depends(get_db),
):
    c = db.query(models.Company).filter(models.Company.id == company_id).first()
    if not c:
        raise HTTPException(404, "Company not found")
    # Soft-delete: mark inactive rather than hard delete
    c.is_active = False
    db.commit()


# ── Switch Company ────────────────────────────────────────────────────────────

@switch_router.post("/companies/switch", response_model=SwitchCompanyOut)
def switch_company(
    body: SwitchCompanyRequest,
    user: models.User = Depends(get_current_user),
    db: DBSession = Depends(get_db),
):
    """
    Issue a new JWT scoped to a different company.
    - super_admin can switch to ANY company or None (all).
    - admin/employee can only switch to their own company or companies
      they are linked to (via platform.employees.company_id).
    - None company_id → "view all" mode (super_admin only).
    """
    company = None
    if body.company_id:
        company = db.query(models.Company).filter(
            models.Company.id == body.company_id,
            models.Company.is_active == True,
        ).first()
        if not company:
            raise HTTPException(404, "Company not found or inactive")

        # Non-super_admin can only switch to their own company
        if _ROLE_RANK.get(user.role, 0) < _ROLE_RANK["super_admin"]:
            if user.company_id != body.company_id:
                raise HTTPException(403, "You can only switch to your own company")
    else:
        # Switching to "all" is super_admin only
        if _ROLE_RANK.get(user.role, 0) < _ROLE_RANK["super_admin"]:
            raise HTTPException(403, "Only super-admin can view all companies")

    from auth.service import create_token
    admin_scope_id = user.id if user.role == "admin" else None

    token = create_token(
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
        company_id=body.company_id,
        company_slug=company.slug if company else None,
    )

    return SwitchCompanyOut(
        access_token=token,
        company_id=body.company_id,
        company_name=company.name if company else None,
        company_slug=company.slug if company else None,
    )
