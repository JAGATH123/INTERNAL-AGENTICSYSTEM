from typing import Optional
from pydantic import BaseModel


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type:   str = "bearer"
    role:         str
    username:     str
    full_name:    Optional[str] = None
    # ── HR identity fields ────────────────────────────────────────────────────
    email:        Optional[str] = None   # real work email from Horilla
    employee_id:  Optional[str] = None   # Horilla employee table ID
    badge_id:     Optional[str] = None   # LOF badge / employee number
    department:   Optional[str] = None   # department name
    job_role:     Optional[str] = None   # job role name
    job_position: Optional[str] = None   # job position name
    manager_email: Optional[str] = None  # reporting manager's email
    # ── Company context (mirrors Horilla's selected_company) ─────────────────
    company_id:   Optional[str] = None   # active company uuid


class UserOut(BaseModel):
    id:           str
    username:     str
    role:         str
    full_name:    Optional[str] = None
    # ── HR identity fields ────────────────────────────────────────────────────
    email:        Optional[str] = None
    employee_id:  Optional[str] = None
    badge_id:     Optional[str] = None
    department:   Optional[str] = None
    job_role:     Optional[str] = None
    job_position: Optional[str] = None
    manager_email: Optional[str] = None
    company_id:   Optional[str] = None

    class Config:
        from_attributes = True

    # Map the SQLAlchemy column name → schema field name
    @classmethod
    def from_orm(cls, obj):
        data = {
            "id":           obj.id,
            "username":     obj.username,
            "role":         obj.role,
            "full_name":    obj.full_name,
            "email":        obj.email,
            "employee_id":  obj.horilla_employee_id,
            "badge_id":     obj.badge_id,
            "department":   obj.department,
            "job_role":     obj.job_role,
            "job_position": obj.job_position,
            "manager_email": obj.manager_email,
            "company_id":   obj.company_id,
        }
        return cls(**data)


class UserCreate(BaseModel):
    username:  str
    password:  str
    role:      str = "employee"
    full_name: Optional[str] = None
