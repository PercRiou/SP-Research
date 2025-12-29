# Academic Scheduling System — Developer Tutorial (4 Developers)

An extremely detailed guide to recreating this scheduling system from scratch, organized into **four developer workstreams** (Frontend, Backend, ASP, LP) with a **step-by-step build order**.

---

## Table of Contents

1. [System Overview](#system-overview)
2. [How to Split Work Across 4 Developers](#how-to-split-work-across-4-developers)
3. [Systematic Build Order (Implement This First)](#systematic-build-order-implement-this-first)
4. [Part 1: Backend (FastAPI/Python) — Dev A](#part-1-backend-fastapipython--dev-a)
5. [Part 2: Frontend (React/TypeScript) — Dev B](#part-2-frontend-reacttypescript--dev-b)
6. [Part 3: LP Solver (PuLP/CBC) — Dev D](#part-3-lp-solver-pulpcbc--dev-d)
7. [Part 4: ASP Solver (Clingo) — Dev C](#part-4-asp-solver-clingo--dev-c)

---

## System Overview

### Architecture

```
┌─────────────┐     HTTP/JSON     ┌─────────────┐     MySQL      ┌─────────────┐
│   Frontend  │ ◄──────────────► │   Backend   │ ◄────────────► │   Database  │
│  React/Vite │                   │   FastAPI   │                │   MySQL 8   │
└─────────────┘                   └──────┬──────┘                └─────────────┘
                                         │
                          ┌──────────────┼──────────────┐
                          │              │              │
                     ┌────▼────┐   ┌─────▼────┐   ┌─────▼────┐
                     │   LP    │   │   ASP    │   │ Validator│
                     │  Solver │   │  Solver  │   │          │
                     │ (PuLP)  │   │ (Clingo) │   │          │
                     └─────────┘   └──────────┘   └──────────┘
```

### Technology Stack

| Component | Technology | Version |
|-----------|-----------|---------|
| Backend | FastAPI | 0.104.1 |
| Database | MySQL | 8.0 |
| ORM | SQLAlchemy | 2.0.23 |
| Frontend | React | 18.2.0 |
| Build Tool | Vite | 5.0.0 |
| CSS | TailwindCSS | 3.3.6 |
| LP Solver | PuLP (CBC) | 3.3.0 |
| ASP Solver | Clingo | 5.8.0 |

---

## How to Split Work Across 4 Developers

This project is easiest to build when you treat the solvers as “workers” behind a stable API.

### Developer A — Backend (FastAPI + DB + orchestration)

Owns:

- MySQL schema + SQLAlchemy models + session management
- All CRUD endpoints (departments/professors/rooms/timeslots/courses/offerings/...)
- Validator + violation rule registry
- Scheduler orchestration endpoint (`POST /api/scheduler/runs`) and run tracking
- Persistence of solver outputs (`generated_schedules`, `schedule_violations`)

Deliverables:

- Stable API contracts for Dev B (frontend) and Dev C/D (solvers)
- Seed scripts produce a runnable dataset

### Developer B — Frontend (React + Vite + UI workflows)

Owns:

- API client wrappers
- CRUD pages
- Scheduler page (trigger runs, poll status, display schedules + violations)
- Bulk delete flows that match the currently displayed scope

Deliverables:

- A UI that can fully operate the system without direct DB edits

### Developer C — ASP Solver (clingo)

Owns:

- ASP modeling (facts, constraints, optimization)
- Performance and grounding control
- Clingo execution, JSON output parsing, diagnostics

Deliverables:

- `run_asp_solver_from_db(...)` writes results + violations

### Developer D — LP Solver (PuLP/CBC)

Owns:

- ILP model (decision variables, constraints, objective)
- CBC time limit behavior and feasible-solution handling
- Diagnostics for infeasible models

Deliverables:

- `run_lp_solver_from_db(...)` writes results + violations

---

## Systematic Build Order (Implement This First)

To learn this manually, follow this exact sequence. Each step produces something testable.

### Step 1 — Database schema + seed dataset (Backend)

1. Apply schema: `database/schema.sql`
2. Seed a small dataset (a few rooms, a few timeslots, a few offerings)
3. Verify with SQL: offerings exist for the term you will schedule

Optional but recommended for realistic terms:

- If your `course_timeslots` table is mostly empty for the term, the solvers treat courses as unconstrained and can become very slow. Use the repo helper to add an *allowed* timeslot policy (does not change solver code):
   - Dry-run: `python backend/apply_course_timeslots_policy.py --academic-year 2025 --semester 1`
   - Apply: `python backend/apply_course_timeslots_policy.py --academic-year 2025 --semester 1 --apply`

### Step 2 — CRUD API + validator scaffolding (Backend)

1. Implement DB connection + ORM
2. Implement CRUD endpoints
3. Implement violation rule upsert (HC*/SC* codes)
4. Implement the validator so it can evaluate schedules (even dummy ones)

### Step 3 — Frontend CRUD pages (Frontend)

1. Build pages for departments/professors/rooms/timeslots/courses/offerings
2. Confirm you can create a term’s data entirely from the UI

### Step 4 — Scheduler run orchestration (Backend)

1. Implement `POST /api/scheduler/runs` to create a run record (status=running)
2. Run solver logic in background
3. Implement polling endpoints (`GET /api/scheduler/runs/{id}`, `/schedules`, `/violations`)

### Step 5 — Implement LP solver first (LP)

LP is usually easier to debug than ASP.

1. Implement candidate generation (room/time options per meeting)
2. Implement constraints, then objective
3. Persist results and run validator

### Step 6 — Implement ASP solver (ASP)

1. Implement facts and constraints
2. Add performance pruning
3. Add clingo stats on failure/timeout

### Step 7 — Finish Scheduler UX (Frontend)

1. Add solver type selector (ASP/LP)
2. Add time limit control
3. Add run history, schedule viewer, violation viewer
4. Add bulk delete for run/term/all

---

## Part 1: Backend (FastAPI/Python) — Dev A

### 1.1 Project Structure

```
backend/
├── app/
│   ├── __init__.py
│   ├── main.py           # FastAPI app entry point
│   ├── database.py       # SQLAlchemy connection
│   ├── models.py         # ORM models (18 tables)
│   ├── schemas.py        # Pydantic request/response schemas
│   ├── validators.py     # Schedule validation logic
│   ├── routers/          # API route handlers
│   │   ├── departments.py
│   │   ├── professors.py
│   │   ├── rooms.py
│   │   ├── timeslots.py
│   │   ├── courses.py
│   │   ├── offerings.py
│   │   ├── scheduler.py  # Thin orchestration API (calls app.solvers.*)
│   │   └── ...
│   └── solvers/
│       ├── asp_solver.py # ASP implementation (clingo)
│       ├── lp_solver.py  # LP implementation (PuLP/CBC)
│       └── shared.py     # Shared solver utilities (no FastAPI imports)
├── requirements.txt
├── Dockerfile
└── seed_database.py      # Sample data seeding
```

### 1.2 Database Schema (18 Tables)

**Source of truth:** [database/schema.sql](database/schema.sql)

Do **not** hand-write a different schema from the one in the repo. The schema is a hard contract for:

- SQLAlchemy models ([backend/app/models.py](backend/app/models.py))
- CRUD routers (everything under [backend/app/routers/](backend/app/routers/))
- Both solvers (they query the DB and write results back)
- Validators (they interpret schedules + raise HC*/SC* violations)

**Tables you must understand for scheduling:**

- `course_offerings` (what must be scheduled, and what is locked)
- `timeslots` + `rooms` (+ `course_timeslots` and professor constraints)
- `solver_runs` (run metadata + status)
- `generated_schedules` (solver output)
- `schedule_violations` (validator output)
- `unmatched_solver_entries` (diagnostics: solver emitted an assignment that could not be mapped to a known offering/room/timeslot)

**How to apply the schema**

- **Docker Compose path (recommended):** bring up MySQL via `docker-compose.yml`. On first volume creation, the DB is initialized from [database/schema.sql](database/schema.sql).
- **Direct MySQL path (manual):** create the database (default name is `scheduling_system`) and run the SQL file:

  - Create DB: `CREATE DATABASE scheduling_system CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;`
  - Apply schema: run [database/schema.sql](database/schema.sql) against that DB.

### 1.3 SQLAlchemy Models (Mirror the Schema)

**Source of truth:** [backend/app/models.py](backend/app/models.py)

Implementation rules:

- Every `CREATE TABLE` in the schema must have a matching ORM class.
- Foreign key `ondelete` behaviors should match schema intent (e.g., `RESTRICT`, `CASCADE`, `SET NULL`).
- Relationship names matter because routers/schemas frequently rely on them.

### 1.4 Database Connection (SQLAlchemy Engine + Session)

**Source of truth:** [backend/app/database.py](backend/app/database.py)

Key points you must keep consistent:

- Uses env vars: `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DB_NAME`.
- URL-encodes the password (important if it contains special characters).
- Exposes `get_db()` as a FastAPI dependency.
- Best-effort `Base.metadata.create_all(...)` is used to reduce dev friction, but the authoritative schema is still [database/schema.sql](database/schema.sql).

### 1.5 FastAPI Application + Router Registration

**Source of truth:** [backend/app/main.py](backend/app/main.py)

The API wires up routers under these prefixes (this is what the frontend calls):

- `/api/departments`, `/api/professors`, `/api/custodians`
- `/api/rooms`, `/api/timeslots`, `/api/courses`, `/api/curriculum`, `/api/offerings`
- `/api/violations`
- `/api/scheduler` (run orchestration)
- `/api/manual-upload` (manual schedule CSV/JSON validation)
- `/api/schedules` (schedule listing access)

Startup behavior to preserve:

- Upserts required violation rule codes so validators never break if the DB is empty.
- Applies a small schema patch for backwards-compatible dev DB volumes (notably adding `course_offerings.curriculum_note` if missing).

### 1.6 Router Pattern (Example: Departments)

**Source of truth:** [backend/app/routers/departments.py](backend/app/routers/departments.py)

The pattern used across CRUD routers:

- `GET ""` list with pagination
- `GET "/{id}"` get-by-id
- `POST ""` create (validates duplicates)
- `PUT "/{id}"` update (partial update via `exclude_unset=True`)
- `DELETE "/{id}"` delete (rejects if referenced)

Also note the nested “by department” endpoints (professors/rooms/courses) which the frontend uses for filtered views.

### 1.7 Requirements

Create `requirements.txt`:

```
fastapi==0.104.1
uvicorn[standard]==0.24.0
sqlalchemy==2.0.23
pymysql==1.1.2
cryptography>=42.0.0
pydantic==2.5.0
pydantic-settings==2.1.0
pydantic[email]==2.5.0
python-dotenv==1.0.0
clingo==5.8.0
pulp==3.3.0
pandas==2.1.3
openpyxl==3.1.2
python-multipart==0.0.21
pytest==8.4.2
```

---

## Part 2: Frontend (React/TypeScript) — Dev B

**Goal:** implement the user-facing UI to manage master data and operate solver runs.

**Dependencies:** Backend CRUD endpoints + Scheduler endpoints must exist.

### 2.1 Project Structure

```
frontend/
├── src/
│   ├── main.tsx          # React entry point
│   ├── App.tsx           # Main app with routing
│   ├── index.css         # Global styles + Tailwind
│   ├── api/
│   │   ├── client.ts     # Axios instance
│   │   ├── endpoints.ts  # API functions
│   │   └── types.ts      # TypeScript interfaces
│   ├── components/
│   │   ├── DataTable.tsx # Reusable table component
│   │   ├── FormModal.tsx # Reusable form modal
│   │   └── Navbar.tsx
│   └── pages/
│       ├── Dashboard.tsx
│       ├── Courses.tsx
│       ├── Professors.tsx
│       ├── Rooms.tsx
│       ├── Scheduler.tsx
│       └── ...
├── package.json
├── vite.config.ts
├── tailwind.config.js
└── tsconfig.json
```

### 2.2 Initialize the Frontend (Repo-Accurate)

**Source of truth:**

- Dependencies/scripts: [frontend/package.json](frontend/package.json)
- Vite entry + Tailwind: [frontend/index.html](frontend/index.html), [frontend/src/main.tsx](frontend/src/main.tsx), [frontend/src/index.css](frontend/src/index.css)

If you are recreating this from scratch:

1. Scaffold: `npm create vite@latest frontend -- --template react-ts`
2. Copy Tailwind config files from the repo:
   - [frontend/tailwind.config.js](frontend/tailwind.config.js) (or .ts if you prefer)
   - [frontend/postcss.config.js](frontend/postcss.config.js)
3. Align your `package.json` dependencies with the repo exactly.

**Security note:** the repo uses an `overrides` pin to force a patched `esbuild` version. Keep that field in [frontend/package.json](frontend/package.json).

### 2.3 Routing + Layout

**Source of truth:**

- App routes: [frontend/src/App.tsx](frontend/src/App.tsx)
- Shell layout + sidebar nav: [frontend/src/components/Layout.tsx](frontend/src/components/Layout.tsx)

Recreate the route map as implemented:

- Master data: `/departments`, `/professors`, `/rooms`, `/courses`, `/offerings`, `/timeslots`
- Constraints & scoring: `/custodians`, `/professor-timeslots`, `/course-timeslots`, `/violation-rules`
- Scheduling: `/scheduler`, `/schedules`, `/manual-upload`

### 2.4 API Layer (client + endpoints + types)

**Source of truth:**

- Axios client: [frontend/src/api/client.ts](frontend/src/api/client.ts)
- TypeScript types: [frontend/src/api/types.ts](frontend/src/api/types.ts)
- Backend→frontend mapping layer: [frontend/src/api/endpoints.ts](frontend/src/api/endpoints.ts)

Important implementation details you must preserve:

- `VITE_API_BASE_URL` controls the backend base URL (default `http://localhost:8000/api`).
- The `endpoints.ts` layer intentionally **maps backend snake_case IDs** (e.g., `solver_run_id`) to frontend-friendly `id` fields.
- The Scheduler endpoints are called with **query params** (not JSON body): see `schedulerAPI.triggerRun(...)`.

### 2.5 UI State (Zustand stores)

**Source of truth:** [frontend/src/store/index.ts](frontend/src/store/index.ts)

There are three stores:

- `useSchedulerStore`: run list + current run + schedules + violations
- `useMasterDataStore`: cached lists for master data pages
- `useUIStore`: sidebar state + toast notifications

### 2.6 CRUD Pages (Master Data)

**Source of truth:** pages under [frontend/src/pages/](frontend/src/pages/)

The CRUD pages follow a consistent pattern:

1. Load list using the relevant API wrapper in [frontend/src/api/endpoints.ts](frontend/src/api/endpoints.ts)
2. Render `DataTable` with selection enabled
3. Use `FormModal` for create/edit
4. Use `BulkEditModal` for bulk update/delete

Concrete examples you can follow:

- Departments: [frontend/src/pages/Departments.tsx](frontend/src/pages/Departments.tsx)
- Course offerings (grouped UX + special rules): [frontend/src/pages/CourseOfferings.tsx](frontend/src/pages/CourseOfferings.tsx)
- Professor timeslot constraints: [frontend/src/pages/ProfessorTimeslots.tsx](frontend/src/pages/ProfessorTimeslots.tsx)

### 2.7 Scheduler Page (Run Solvers + Display Output)

**Source of truth:** [frontend/src/pages/Scheduler.tsx](frontend/src/pages/Scheduler.tsx)

The Scheduler UI implements this full flow:

1. **List runs** on mount: `schedulerAPI.listRuns(skip, limit)`
2. **Start a run**: `schedulerAPI.triggerRun(academicYear, semester, solverType, timeLimitSeconds)`
3. **Poll run status** every ~2s while `status === 'running'`: `schedulerAPI.getRun(runId)`
4. **Load run schedules** when a run is selected: `schedulerAPI.getSchedules(runId)`
5. **Load lookup tables** (departments/professors/rooms/courses/curriculum/offerings) so IDs can be rendered as names
6. **Show violations** modal per run: `schedulerAPI.getViolations(runId)`
7. **Delete/cancel** runs using `schedulerAPI.deleteRun(runId)` / `schedulerAPI.cancelRun(runId)`

Design constraint: the backend returns schedule rows as IDs; the frontend enriches those rows by joining against lookup data loaded for the term.

---

## Part 3: LP Solver (PuLP/CBC) — Dev D

**Goal:** implement the ILP model and persist feasible schedules to the database.

**Dependencies:** DB schema + Offerings/Rooms/Timeslots data + violation rules.

### 3.1 Overview

The Linear Programming solver uses PuLP with CBC to solve the scheduling problem as an integer linear program (ILP).

### 3.2 Source of Truth + Contract

**Source of truth:**

- LP implementation: [backend/app/solvers/lp_solver.py](backend/app/solvers/lp_solver.py)
- Shared utilities used by both solvers: [backend/app/solvers/shared.py](backend/app/solvers/shared.py)
- Run orchestration (HTTP API): [backend/app/routers/scheduler.py](backend/app/routers/scheduler.py)

The required public entry point is:

- `run_lp_solver_from_db(db, academic_year, semester, solver_run, time_limit_seconds)`

**Inputs (from DB):** offerings, rooms, timeslots, course_timeslots, professor_timeslots, custodians.

**Outputs (written to DB):**

- `solver_runs`: `status`, `solver_time_seconds`, `total_violations`, `total_penalty_points`, `error_message`
- `generated_schedules`: one row per assigned meeting component (lecture/lab)
- `schedule_violations`: populated by the validator after schedules are written
- `unmatched_solver_entries`: optional diagnostics if mapping fails (more relevant for legacy/non-DB solvers)

### 3.3 Preflight + Auto-Repair Behavior (Must Match Repo)

The repo’s LP solver is intentionally defensive so “bad” master data fails with a clear message instead of producing silent garbage:

1. Load offerings for the term via `_query_offerings_for_term(...)`.
2. If any offering is oversize, automatically split it into additional sections (so capacity constraints can be satisfied).
3. If any offering is unlocked from a professor (`is_professor_locked=false`) and `professor_id` is missing, the LP solver assigns a deterministic eligible professor (department-matching when possible).
4. Timeslots with `is_blocked=true` are excluded.

If you recreate the LP solver, implement these behaviors first so the UI can give users actionable feedback.

### 3.4 Model Structure (High-Level)

The repo uses a classic assignment ILP:

- Decision variables represent choosing a `(room_id, timeslot_id)` for each meeting `(offering_id, meeting_type)`.
- Hard constraints enforce non-overlap for rooms/professors/sections, capacity, room type, locked room/timeslot, and adjacency/consecutive rules.
- Soft constraints add penalties (e.g., professor preferred timeslots and custodian availability) rather than outright rejecting schedules.

**Key helper data structures (generated before solving):**

- Overlapping timeslot pairs: `_build_overlapping_timeslot_pairs(timeslots)`
- Adjacent pairs and 3-slot triplets: `_build_adjacent_timeslot_pairs(...)`, `_build_consecutive_triplets(...)`

### 3.5 Persisting Results + Validation

After the solver finds a feasible/optimal assignment:

1. Insert `generated_schedules` rows with:
   - `solver_run_id = solver_run.solver_run_id`
   - `timeslot_id` and also denormalized `day_of_week/start_time/end_time`
   - `meeting_type` in `{lecture, lab}`
   - `schedule_source = 'automated'`
2. Run `ScheduleValidator(db)` to populate `schedule_violations` and compute totals.
3. Update the `solver_run` record with totals and status.

### 3.6 Infeasibility Diagnostics

The repo includes heuristics to summarize “most constrained meetings” and provide best-effort infeasibility hints. When recreating, keep diagnostics even if your first model is simpler — the UI depends on clear failure messaging.

---

## Part 4: ASP Solver (Clingo) — Dev C

**Goal:** implement the ASP model and persist feasible schedules to the database.

**Dependencies:** Same as LP, plus clingo executable available in the runtime.

### 4.1 Overview

Answer Set Programming (ASP) using Clingo provides a declarative approach where the problem is encoded as logic rules and constraints.

### 4.2 Source of Truth + Contract

**Source of truth:**

- ASP implementation: [backend/app/solvers/asp_solver.py](backend/app/solvers/asp_solver.py)
- Shared utilities: [backend/app/solvers/shared.py](backend/app/solvers/shared.py)
- Orchestration API: [backend/app/routers/scheduler.py](backend/app/routers/scheduler.py)

The required public entry point is:

- `run_asp_solver_from_db(db, academic_year, semester, solver_run, time_limit_seconds)`

This module is designed to run via the **clingo CLI** (not the Python bindings). The solver locates clingo using `shutil.which("clingo")`.

### 4.3 Facts and Predicates (What the Repo Actually Emits)

The repo constructs ASP facts from DB rows. Key predicates include:

- `meeting(offering_id, lecture|lab, professor_key, students, section_key, 0).`
- `lab_slots(offering_id, n).` (lab meetings may consume multiple adjacent slots depending on duration)
- `room(room_id, capacity, is_lab, has_custodian, custodian_start_minutes, custodian_end_minutes).`
- `ts(timeslot_id, "Day", start_minutes, end_minutes, duration_minutes).`
- `overlap(t1, t2).`, `adj(t1, t2).`, `triple(t1, t2, t3).`
- `forbidden(prof_id, ts_id).`, `fixed(prof_id, ts_id).`, `pref(prof_id, ts_id).`
- `allowed_ts(offering_id, meeting_type, ts_id).` (from `course_timeslots` constraints)
- `locked_room(offering_id, meeting_type, room_id).`, `locked_ts(offering_id, meeting_type, ts_id).`

If you recreate the ASP solver, keep predicate naming stable; it’s the internal contract between fact generation and the ASP program string.

### 4.4 Running Clingo + Handling Cancellation

The repo supports cancellation by checking the DB for `solver_run.status != 'running'` while preparing and before/after clingo execution. If you add longer preprocessing, insert additional cancellation checks.

### 4.5 Persisting Results + Validation

The ASP solver mirrors the LP post-processing pipeline:

1. Parse clingo output into chosen assignments.
2. Insert `generated_schedules` rows (with `solver_run_id`, `meeting_type`, `schedule_source='automated'`, and denormalized day/time fields from `timeslots`).
3. Run `ScheduleValidator(db)` to write `schedule_violations` and compute totals.
4. Update `solver_runs` totals + status.

---

## Docker Deployment

**Source of truth:** [docker-compose.yml](docker-compose.yml)

Key details to preserve when recreating:

- DB initialization mounts [database/schema.sql](database/schema.sql) into `/docker-entrypoint-initdb.d/01-schema.sql`.
- Backend uses `UPLOAD_DIRECTORY=/data/uploads` and mounts a named volume for uploads.
- Frontend embeds `VITE_API_BASE_URL` into the built JS.
- There is a `seed` service profile (`--profile seed`) that runs `seed_cpe_ece_sample.py --purge`.

---

## Constraint Reference

**Source of truth:** [backend/ensure_violation_rules.py](backend/ensure_violation_rules.py)

The canonical HC*/SC* list (and legacy HR*/SR* compatibility codes) is maintained in `REQUIRED_RULES`. The backend also upserts these rules automatically on startup so validators can always resolve rule codes.

---

## Summary

This tutorial covered:

1. **Backend**: FastAPI + SQLAlchemy + Pydantic with 18-table schema
2. **Frontend**: React + Vite + TailwindCSS with a mapping layer (`endpoints.ts`) that normalizes backend responses
3. **LP Solver**: PuLP/CBC for integer linear programming approach
4. **ASP Solver**: Clingo for declarative logic programming approach

Both solvers enforce the same hard constraints but use different paradigms. LP is generally faster for moderate problem sizes, while ASP provides more natural constraint expression.
