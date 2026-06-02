"""
horilla_client.py
─────────────────
Direct read-only access to Horilla's tables in the `hr` PostgreSQL schema.

Since every app shares one database (lof_internal), we query the hr schema
without going through Horilla's HTTP API.  This gives us:
  • Zero extra network hops on login
  • No circular dependency between services
  • Works even if the Horilla container hasn't finished starting yet

Password verification uses Django's PBKDF2-SHA256 algorithm — same hasher
Horilla uses by default — implemented here with Python stdlib (no Django needed).

Horilla's Django ORM naming convention:
  ForeignKey field named `foo_id`  →  DB column `foo_id_id`
  OneToOneField named `bar_id`     →  DB column `bar_id_id`
Tables live in the `hr` schema:
  hr.auth_user
  hr.employee_employee
  hr.employee_employeeworkinformation
  hr.base_department
  hr.base_jobrole
  hr.base_jobposition
"""

import hashlib
import base64
import hmac
from typing import Optional

from sqlalchemy import text
from database import engine


# ── Django PBKDF2-SHA256 password verifier ────────────────────────────────────

def _verify_django_password(plain: str, encoded: str) -> bool:
    """
    Verify `plain` against a Django-style PBKDF2-SHA256 hash.
    Django format:  pbkdf2_sha256$<iterations>$<salt>$<base64-hash>
    """
    try:
        algorithm, iterations_str, salt, hash_b64 = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            plain.encode("utf-8"),
            salt.encode("utf-8"),
            int(iterations_str),
            dklen=32,
        )
        computed = base64.b64encode(dk).decode("ascii")
        return hmac.compare_digest(computed, hash_b64)
    except Exception:
        return False


# ── Role mapper ───────────────────────────────────────────────────────────────

def _map_role(job_role: Optional[str], is_superuser: bool, is_staff: bool) -> str:
    """
    Map Horilla job_role string + Django flags to a LOF platform role.

    Platform roles (smallest → largest privilege):
        employee  →  trainer  →  manager  →  admin  →  super_admin
    """
    if is_superuser:
        return "super_admin"
    if is_staff:
        return "admin"

    r = (job_role or "").lower()

    if any(x in r for x in ["ceo", "director", "head", "chief", "vp", "president"]):
        return "super_admin"
    if any(x in r for x in ["manager", "hod", "lead", "senior manager"]):
        return "manager"
    if any(x in r for x in ["trainer", "instructor", "teacher", "facilitator", "tutor"]):
        return "trainer"
    if any(x in r for x in ["admin", "administrator", "coordinator"]):
        return "admin"
    return "employee"


# ── Main login verifier ───────────────────────────────────────────────────────

_EMPLOYEE_QUERY = text("""
    SELECT
        au.id               AS auth_user_id,
        au.username         AS username,
        au.password         AS password_hash,
        au.is_active        AS auth_is_active,
        au.is_staff         AS is_staff,
        au.is_superuser     AS is_superuser,

        e.id                AS employee_id,
        e.badge_id          AS badge_id,
        e.employee_first_name AS first_name,
        e.employee_last_name  AS last_name,
        e.email             AS employee_email,
        e.is_active         AS emp_is_active,

        d.department        AS department,
        jr.job_role         AS job_role,
        jp.job_position     AS job_position,

        rm.employee_first_name AS manager_first_name,
        rm.employee_last_name  AS manager_last_name,
        rm.email               AS manager_email
    FROM hr.auth_user au

    LEFT JOIN hr.employee_employee e
           ON e.employee_user_id_id = au.id

    LEFT JOIN hr.employee_employeeworkinformation ewi
           ON ewi.employee_id_id = e.id

    LEFT JOIN hr.base_department d
           ON d.id = ewi.department_id_id

    LEFT JOIN hr.base_jobrole jr
           ON jr.id = ewi.job_role_id_id

    LEFT JOIN hr.base_jobposition jp
           ON jp.id = ewi.job_position_id_id

    LEFT JOIN hr.employee_employee rm
           ON rm.id = ewi.reporting_manager_id_id

    WHERE (au.username = :login OR au.email = :login)
    LIMIT 1
""")


def verify_horilla_login(username: str, password: str) -> Optional[dict]:
    """
    Attempt to authenticate `username` (email or username) + `password`
    against Horilla's hr schema.

    Returns a dict with full employee info on success, None on failure.

    Returned dict keys:
        auth_user_id, username, employee_id, badge_id,
        full_name, email, department, job_role, job_position,
        manager_email, platform_role, is_active
    """
    try:
        with engine.connect() as conn:
            row = conn.execute(_EMPLOYEE_QUERY, {"login": username}).mappings().first()
    except Exception as exc:
        # hr schema might not exist yet (first boot, running without Horilla)
        print(f"[horilla_client] DB error: {exc}")
        return None

    if row is None:
        return None

    if not row["auth_is_active"]:
        return None

    if not _verify_django_password(password, row["password_hash"]):
        return None

    # Prefer the employee email; fall back to auth_user username
    email = row["employee_email"] or row["username"]
    full_name = " ".join(filter(None, [row["first_name"], row["last_name"]])) or row["username"]

    platform_role = _map_role(
        row["job_role"],
        bool(row["is_superuser"]),
        bool(row["is_staff"]),
    )

    return {
        "auth_user_id":  str(row["auth_user_id"]),
        "username":      row["username"],
        "email":         email,
        "full_name":     full_name,
        "employee_id":   str(row["employee_id"]) if row["employee_id"] else None,
        "badge_id":      row["badge_id"],
        "department":    row["department"],
        "job_role":      row["job_role"],
        "job_position":  row["job_position"],
        "manager_email": row["manager_email"],
        "platform_role": platform_role,
        "is_active":     bool(row["emp_is_active"] if row["emp_is_active"] is not None else row["auth_is_active"]),
    }
