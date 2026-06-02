-- init-schemas.sql
-- ─────────────────
-- Runs once on first PostgreSQL boot (docker-entrypoint-initdb.d).
-- Creates all schemas so every app can run its own migrations without
-- stepping on each other, all inside the single lof_internal database.
--
-- Schema ownership:
--   hr         → Horilla Django app   (manages its own migrations)
--   platform   → FastAPI backend      (SQLAlchemy create_all)
--   feedback   → FastAPI backend      (SQLAlchemy create_all)
--   timesheet  → Next.js / Prisma     (prisma migrate deploy)
--   syncflow   → Next.js / Prisma     (prisma migrate deploy)
--   qc         → (to be built)

CREATE SCHEMA IF NOT EXISTS hr;
CREATE SCHEMA IF NOT EXISTS platform;
CREATE SCHEMA IF NOT EXISTS feedback;
CREATE SCHEMA IF NOT EXISTS timesheet;
CREATE SCHEMA IF NOT EXISTS syncflow;
CREATE SCHEMA IF NOT EXISTS qc;
CREATE SCHEMA IF NOT EXISTS agents;

-- Grant the shared app user full access to every schema
GRANT ALL ON SCHEMA hr        TO CURRENT_USER;
GRANT ALL ON SCHEMA platform  TO CURRENT_USER;
GRANT ALL ON SCHEMA feedback  TO CURRENT_USER;
GRANT ALL ON SCHEMA timesheet TO CURRENT_USER;
GRANT ALL ON SCHEMA syncflow  TO CURRENT_USER;
GRANT ALL ON SCHEMA qc        TO CURRENT_USER;
GRANT ALL ON SCHEMA agents    TO CURRENT_USER;
