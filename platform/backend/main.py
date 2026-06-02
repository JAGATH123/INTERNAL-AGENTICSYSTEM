import os
import sys

# ── Load .env from the same directory as this file ────────────────────────────
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
except ImportError:
    pass  # python-dotenv not installed — rely on environment variables

# Add project root to path so "apps.*" imports work whether running via Docker
# (where apps/ is copied next to main.py) or locally (where project root is two
# levels up from platform/backend/).
_HERE = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.abspath(os.path.join(_HERE, "..", ".."))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from database import engine, Base, SessionLocal
import models                                    # shared: User, AppPermission
import apps.feedback.backend.models              # feedback tables — must import before create_all
from auth.router import router as auth_router
from auth.service import hash_password
from apps.feedback.backend.router import router as feedback_router
try:
    from apps.feedback.backend import fer_model
    _FER_AVAILABLE = True
except Exception as _e:
    print(f"[warn] FER model unavailable (TensorFlow/OpenCV not installed): {_e}")
    fer_model = None  # type: ignore
    _FER_AVAILABLE = False

# ── Register new app routers here as each app is built ──────────────────────
# from apps.timesheet.backend.router import router as timesheet_router
# from apps.syncflow.backend.router  import router as syncflow_router
# from apps.qc.backend.router        import router as qc_router
from apps.claude.backend.router    import router as claude_router
from employees_router              import router as employees_router
from hierarchy_router              import router as hierarchy_router, scope_router
from company_router                import router as company_router, switch_router as company_switch_router

Base.metadata.create_all(bind=engine)

app = FastAPI(title="LOF Internal Platform API")

_CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",")]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)

app.include_router(auth_router)
app.include_router(feedback_router)
app.include_router(claude_router)
app.include_router(employees_router)
app.include_router(hierarchy_router)
app.include_router(scope_router)
app.include_router(company_router)
app.include_router(company_switch_router)
# app.include_router(timesheet_router)
# app.include_router(syncflow_router)
# app.include_router(qc_router)


@app.on_event("startup")
async def _startup():
    _migrate_db()
    if _FER_AVAILABLE and fer_model:
        fer_model.load_model()
    _seed_users()


def _migrate_db():
    migrations = [
        "ALTER TABLE feedback.captures ADD COLUMN face_count INTEGER DEFAULT 1",
        "ALTER TABLE feedback.captures ADD COLUMN star_rating INTEGER",
        # HR identity columns on platform.users
        "ALTER TABLE platform.users ADD COLUMN email VARCHAR",
        "ALTER TABLE platform.users ADD COLUMN horilla_employee_id VARCHAR",
        "ALTER TABLE platform.users ADD COLUMN badge_id VARCHAR",
        "ALTER TABLE platform.users ADD COLUMN department VARCHAR",
        "ALTER TABLE platform.users ADD COLUMN job_role VARCHAR",
        "ALTER TABLE platform.users ADD COLUMN job_position VARCHAR",
        "ALTER TABLE platform.users ADD COLUMN manager_email VARCHAR",
        """CREATE TABLE IF NOT EXISTS app_permissions (
               id       SERIAL PRIMARY KEY,
               user_id  VARCHAR REFERENCES users(id) ON DELETE CASCADE,
               app_slug VARCHAR NOT NULL,
               UNIQUE(user_id, app_slug)
           )""",

        # ── Agents schema ──────────────────────────────────────────────────────
        "CREATE SCHEMA IF NOT EXISTS agents",

        """CREATE TABLE IF NOT EXISTS agents.agent_runs (
               run_id        VARCHAR PRIMARY KEY,
               agent_type    VARCHAR NOT NULL,
               module        VARCHAR NOT NULL DEFAULT 'travel',
               triggered_by  VARCHAR,
               parent_run_id VARCHAR REFERENCES agents.agent_runs(run_id),
               status        VARCHAR NOT NULL DEFAULT 'running',
               metadata      JSONB    DEFAULT '{}',
               result        JSONB    DEFAULT '{}',
               created_at    TIMESTAMPTZ DEFAULT now(),
               completed_at  TIMESTAMPTZ
           )""",

        # Inter-agent tracking columns (safe to run on existing table)
        "ALTER TABLE agents.agent_runs ADD COLUMN IF NOT EXISTS parent_run_id VARCHAR",
        "ALTER TABLE agents.agent_runs ADD COLUMN IF NOT EXISTS result JSONB DEFAULT '{}'",

        """CREATE TABLE IF NOT EXISTS agents.human_approvals (
               id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
               run_id         VARCHAR REFERENCES agents.agent_runs(run_id) ON DELETE CASCADE,
               approval_type  VARCHAR NOT NULL,
               requested_from VARCHAR NOT NULL,
               assigned_to    VARCHAR,
               context        JSONB DEFAULT '{}',
               decision       VARCHAR NOT NULL DEFAULT 'pending',
               decision_by    VARCHAR,
               decision_note  TEXT,
               requested_at   TIMESTAMPTZ DEFAULT now(),
               decided_at     TIMESTAMPTZ,
               deadline       TIMESTAMPTZ
           )""",

        """CREATE TABLE IF NOT EXISTS agents.budget_config (
               id               SERIAL PRIMARY KEY,
               fiscal_year      INTEGER NOT NULL,
               month            INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12),
               travel_type      VARCHAR NOT NULL,
               travel_class     VARCHAR NOT NULL,
               per_person_limit NUMERIC(12,2) NOT NULL,
               department_id    VARCHAR,
               created_at       TIMESTAMPTZ DEFAULT now(),
               UNIQUE (fiscal_year, month, travel_type, travel_class, department_id)
           )""",

        """CREATE TABLE IF NOT EXISTS agents.travel_agencies (
               id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
               name           VARCHAR NOT NULL UNIQUE,
               contact_person VARCHAR,
               contact_email  VARCHAR NOT NULL,
               phone          VARCHAR,
               specialization VARCHAR[] DEFAULT ARRAY['domestic','international'],
               credit_days    INTEGER DEFAULT 30,
               rating         NUMERIC(3,1),
               is_active      BOOLEAN DEFAULT true,
               created_at     TIMESTAMPTZ DEFAULT now()
           )""",

        """CREATE TABLE IF NOT EXISTS agents.agency_quotes (
               id             SERIAL PRIMARY KEY,
               run_id         VARCHAR REFERENCES agents.agent_runs(run_id) ON DELETE CASCADE,
               agency_id      UUID REFERENCES agents.travel_agencies(id),
               rfq_sent_at    TIMESTAMPTZ DEFAULT now(),
               rfq_deadline   TIMESTAMPTZ,
               quote_received BOOLEAN DEFAULT false,
               quote_amount   NUMERIC(12,2),
               quote_details  JSONB DEFAULT '{}',
               received_at    TIMESTAMPTZ,
               UNIQUE (run_id, agency_id)
           )""",

        """CREATE TABLE IF NOT EXISTS agents.travel_register (
               id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
               run_id         VARCHAR REFERENCES agents.agent_runs(run_id),
               employee_id    VARCHAR,
               employee_name  VARCHAR,
               department     VARCHAR,
               travel_type    VARCHAR,
               route          VARCHAR,
               departure_date DATE,
               return_date    DATE,
               booked_via     VARCHAR DEFAULT 'online',
               agency_id      UUID REFERENCES agents.travel_agencies(id),
               total_cost     NUMERIC(12,2),
               pnr            VARCHAR,
               status         VARCHAR DEFAULT 'booked',
               created_at     TIMESTAMPTZ DEFAULT now()
           )""",

        """CREATE TABLE IF NOT EXISTS agents.invoice_tracker (
               id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
               register_id    UUID REFERENCES agents.travel_register(id),
               agency_id      UUID REFERENCES agents.travel_agencies(id),
               amount         NUMERIC(12,2),
               credit_days    INTEGER DEFAULT 30,
               invoice_date   DATE,
               due_date       DATE,
               paid           BOOLEAN DEFAULT false,
               paid_at        TIMESTAMPTZ,
               created_at     TIMESTAMPTZ DEFAULT now()
           )""",

        # Seed default budget limits (2026, all months)
        # domestic economy ₹30,000 | domestic business ₹60,000
        # international economy ₹80,000 | international business ₹1,80,000
        *[
            f"""INSERT INTO agents.budget_config
                    (fiscal_year, month, travel_type, travel_class, per_person_limit)
                VALUES (2026, {m}, 'domestic',      'economy',  30000)
                ON CONFLICT DO NOTHING"""
            for m in range(1, 13)
        ],
        *[
            f"""INSERT INTO agents.budget_config
                    (fiscal_year, month, travel_type, travel_class, per_person_limit)
                VALUES (2026, {m}, 'domestic',      'business', 60000)
                ON CONFLICT DO NOTHING"""
            for m in range(1, 13)
        ],
        *[
            f"""INSERT INTO agents.budget_config
                    (fiscal_year, month, travel_type, travel_class, per_person_limit)
                VALUES (2026, {m}, 'international', 'economy',  80000)
                ON CONFLICT DO NOTHING"""
            for m in range(1, 13)
        ],
        *[
            f"""INSERT INTO agents.budget_config
                    (fiscal_year, month, travel_type, travel_class, per_person_limit)
                VALUES (2026, {m}, 'international', 'business', 180000)
                ON CONFLICT DO NOTHING"""
            for m in range(1, 13)
        ],

        # Seed two sample travel agencies (ON CONFLICT (name) prevents duplicate inserts on restart)
        """INSERT INTO agents.travel_agencies
               (name, contact_person, contact_email, specialization, credit_days, rating)
           VALUES
               ('MakeMyTrip Corporate', 'Rahul Sharma', 'corporate@makemytrip.com',
                ARRAY['domestic','international'], 30, 4.5),
               ('Thomas Cook India',    'Priya Nair',   'corporate@thomascook.in',
                ARRAY['domestic','international'], 45, 4.2)
           ON CONFLICT (name) DO NOTHING""",

        # ── Global employee directory ──────────────────────────────────────────

        """CREATE TABLE IF NOT EXISTS platform.departments (
               id          SERIAL PRIMARY KEY,
               name        VARCHAR NOT NULL UNIQUE,
               parent_id   INTEGER REFERENCES platform.departments(id),
               manager     VARCHAR,
               description VARCHAR,
               created_at  TIMESTAMPTZ DEFAULT now()
           )""",

        # Seed departments from org chart
        "INSERT INTO platform.departments (name, description) VALUES ('R&D', 'Research and Development') ON CONFLICT (name) DO NOTHING",
        "INSERT INTO platform.departments (name, description) VALUES ('Finance', 'Finance and Accounts') ON CONFLICT (name) DO NOTHING",
        "INSERT INTO platform.departments (name, description) VALUES ('HR', 'Human Resources') ON CONFLICT (name) DO NOTHING",
        "INSERT INTO platform.departments (name, description) VALUES ('Estimation', 'Project Estimation') ON CONFLICT (name) DO NOTHING",
        "INSERT INTO platform.departments (name, description) VALUES ('Creative', 'Creative and Design') ON CONFLICT (name) DO NOTHING",

        """CREATE TABLE IF NOT EXISTS platform.employees (
               id                   SERIAL PRIMARY KEY,
               platform_user_id     VARCHAR REFERENCES platform.users(id) ON DELETE SET NULL,
               horilla_employee_id  VARCHAR UNIQUE,
               timewise_user_id     VARCHAR,
               syncflow_user_id     VARCHAR,
               department_id        INTEGER REFERENCES platform.departments(id),
               full_name            VARCHAR NOT NULL,
               email                VARCHAR NOT NULL UNIQUE,
               badge_id             VARCHAR,
               designation          VARCHAR,
               phone                VARCHAR,
               is_active            BOOLEAN DEFAULT true,
               joined_at            DATE,
               created_at           TIMESTAMPTZ DEFAULT now(),
               updated_at           TIMESTAMPTZ DEFAULT now()
           )""",

        # Index for fast lookups by agents
        "CREATE INDEX IF NOT EXISTS idx_employees_horilla ON platform.employees (horilla_employee_id)",
        "CREATE INDEX IF NOT EXISTS idx_employees_email   ON platform.employees (email)",
        "CREATE INDEX IF NOT EXISTS idx_employees_dept    ON platform.employees (department_id)",

        # ── SuperAdmin / Admin hierarchy ───────────────────────────────────────
        # Each employee is assigned to one admin. NULL = unassigned (super_admin sees all).
        "ALTER TABLE platform.employees ADD COLUMN IF NOT EXISTS assigned_admin_id VARCHAR REFERENCES platform.users(id) ON DELETE SET NULL",
        "CREATE INDEX IF NOT EXISTS idx_employees_admin ON platform.employees (assigned_admin_id)",

        # Track which super_admin created each admin account
        "ALTER TABLE platform.users ADD COLUMN IF NOT EXISTS created_by_id VARCHAR REFERENCES platform.users(id) ON DELETE SET NULL",

        # ── Company / Entity Registry (mirrors Horilla's Company concept) ─────
        """CREATE TABLE IF NOT EXISTS platform.companies (
               id         VARCHAR PRIMARY KEY DEFAULT gen_random_uuid()::text,
               name       VARCHAR NOT NULL,
               slug       VARCHAR NOT NULL UNIQUE,
               parent_id  VARCHAR REFERENCES platform.companies(id) ON DELETE SET NULL,
               logo_url   VARCHAR,
               is_active  BOOLEAN DEFAULT true,
               created_at TIMESTAMPTZ DEFAULT now()
           )""",
        "CREATE INDEX IF NOT EXISTS idx_companies_slug   ON platform.companies (slug)",
        "CREATE INDEX IF NOT EXISTS idx_companies_parent ON platform.companies (parent_id)",

        # Link users and employees to a company
        "ALTER TABLE platform.users     ADD COLUMN IF NOT EXISTS company_id VARCHAR REFERENCES platform.companies(id) ON DELETE SET NULL",
        "ALTER TABLE platform.employees ADD COLUMN IF NOT EXISTS company_id VARCHAR REFERENCES platform.companies(id) ON DELETE SET NULL",
        "CREATE INDEX IF NOT EXISTS idx_users_company     ON platform.users     (company_id)",
        "CREATE INDEX IF NOT EXISTS idx_employees_company ON platform.employees (company_id)",
    ]
    with engine.connect() as conn:
        for sql in migrations:
            try:
                conn.execute(text(sql))
                conn.commit()
            except Exception:
                pass


def _seed_users():
    super_admin_pw = os.getenv("SUPER_ADMIN_PASSWORD", "superadmin123")
    admin_pw       = os.getenv("ADMIN_PASSWORD",        "admin123")
    trainer_pw     = os.getenv("TRAINER_PASSWORD",      "trainer123")
    db = SessionLocal()
    try:
        # Seed super_admin if not exists
        if not db.query(models.User).filter(models.User.role == "super_admin").first():
            db.add(models.User(
                username="superadmin",
                password_hash=hash_password(super_admin_pw),
                role="super_admin",
                full_name="Super Administrator",
            ))
            db.commit()
            print(f"[seed] super_admin seeded — username: superadmin | password: {super_admin_pw}")

        # Seed fallback admin and trainer if no users at all
        if not db.query(models.User).filter(models.User.username == "admin").first():
            db.add(models.User(username="admin",    password_hash=hash_password(admin_pw),   role="admin",   full_name="Administrator"))
        if not db.query(models.User).filter(models.User.username == "trainer1").first():
            db.add(models.User(username="trainer1", password_hash=hash_password(trainer_pw), role="trainer", full_name="Trainer One"))
        db.commit()
    finally:
        db.close()


@app.get("/health")
def health():
    return {"status": "ok"}
