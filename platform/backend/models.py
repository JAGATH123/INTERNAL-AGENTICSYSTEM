import uuid
from datetime import datetime
from sqlalchemy import Column, String, Integer, DateTime, Boolean, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from database import Base


def _uuid():
    return str(uuid.uuid4())


class Company(Base):
    """
    Global company / entity registry — single source of truth.
    Examples: TRG, CMIS, TRI, LOF (parent=TRG)
    All modules reference company_id from this table.
    """
    __tablename__  = "companies"
    __table_args__ = {"schema": "platform"}

    id         = Column(String, primary_key=True, default=_uuid)
    name       = Column(String, nullable=False)          # "TRG", "LOF", "CMIS"
    slug       = Column(String, unique=True, nullable=False)  # "trg", "lof", "cmis"
    parent_id  = Column(String, ForeignKey("platform.companies.id", ondelete="SET NULL"), nullable=True)
    logo_url   = Column(String, nullable=True)
    is_active  = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    parent   = relationship("Company", remote_side="Company.id", foreign_keys=[parent_id], overlaps="children")
    children = relationship("Company", foreign_keys=[parent_id], overlaps="parent")


class User(Base):
    __tablename__ = "users"
    __table_args__ = {"schema": "platform"}

    id                  = Column(String, primary_key=True, default=_uuid)
    username            = Column(String, unique=True, nullable=False)
    password_hash       = Column(String, nullable=False)
    role                = Column(String, nullable=False, default="employee")
    full_name           = Column(String, nullable=True)
    created_at          = Column(DateTime, default=datetime.utcnow)

    # ── HR identity fields (populated from Horilla on every login) ────────────
    email               = Column(String, nullable=True)          # real work email from Horilla
    horilla_employee_id = Column(String, nullable=True)          # hr.employee_employee.id
    badge_id            = Column(String, nullable=True)          # Horilla badge_id
    department          = Column(String, nullable=True)          # hr.base_department.department
    job_role            = Column(String, nullable=True)          # hr.base_jobrole.job_role
    job_position        = Column(String, nullable=True)          # hr.base_jobposition.job_position
    manager_email       = Column(String, nullable=True)          # reporting manager's email

    # ── Hierarchy fields ──────────────────────────────────────────────────────
    created_by_id       = Column(String, ForeignKey("platform.users.id", ondelete="SET NULL"), nullable=True)

    # ── Company (which entity this user belongs to) ───────────────────────────
    company_id          = Column(String, ForeignKey("platform.companies.id", ondelete="SET NULL"), nullable=True)

    app_permissions = relationship("AppPermission", back_populates="user", cascade="all, delete")
    company         = relationship("Company", foreign_keys=[company_id])


class AppPermission(Base):
    __tablename__ = "app_permissions"

    id       = Column(Integer, primary_key=True, autoincrement=True)
    user_id  = Column(String, ForeignKey("platform.users.id", ondelete="CASCADE"), nullable=False)
    app_slug = Column(String, nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "app_slug", name="uq_user_app"),
        {"schema": "platform"},
    )

    user = relationship("User", back_populates="app_permissions")
