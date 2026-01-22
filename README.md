# Academic Scheduling System - Complete Implementation Guide

**Status**: ✅ Backend & Frontend Complete | ⏳ Solver Implementation Pending

A comprehensive academic course scheduling system with MySQL database, FastAPI backend, React frontend, and automatic constraint solver integration.

---

## 📚 Project Research

**Title**: Design and Implementation of a Class Scheduling System Using Answer Set Programming and Linear Programming

**Authors**:
- Jherald Owen B. Aquino
- Keanu Dave R. Andal
- Gracielle Anthonette B. Bricia
- Pio Niccolo J. Caoili

**Institution**: Ateneo de Naga University - College of Science, Engineering, and Architecture

---

## ⚡ Quick Start (5 minutes)

### Docker (recommended for fresh devices)

From the repo root:

```bash
docker compose up -d --build
```

On first run (empty DB volume), the backend will automatically seed master data from `backend/seed_data/final_seed_snapshot.json`.

### Making your current DB become the seed (so other devices match)

If you changed data in your local DB (via UI, scripts, etc.) and you want those exact changes to be what *everyone* gets after pulling:

- Capture your current DB into the canonical snapshot:
   - PowerShell: `scripts/seed_snapshot.ps1 -Action capture`
   - CMD: `scripts\seed_snapshot.bat capture`
- Commit the updated snapshot file: `backend/seed_data/final_seed_snapshot.json`

On a fresh device/clone, `docker compose up -d --build` will auto-seed from that snapshot.

If someone already has a DB volume and wants to reset to the snapshot, run:
- PowerShell: `scripts/seed_snapshot.ps1 -Action apply -Purge`
- CMD: `scripts\seed_snapshot.bat apply --purge`

To disable or override:

- Disable auto-seed: set `AUTO_SEED_ON_STARTUP=0`
- Force re-seed (purges even if DB has data): set `AUTO_SEED_FORCE=1`
- Override snapshot path: set `AUTO_SEED_SNAPSHOT_PATH=seed_data/final_seed_snapshot.json`

### Windows: One-script setup (recommended for new users)

From the repo root, run:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1
```

By default, the script tries to use the Conda env `sp-research` (and falls back to `.venv` if Conda is not available).

More details: see **[SETUP_WINDOWS_GUIDE.md](SETUP_WINDOWS_GUIDE.md)**.

If you have PowerShell 7 installed, `pwsh` also works.

Optional (requires MySQL installed and running):

```powershell
powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1 -ApplySchema -Seed
```

### Backend
```bash
cd backend
pip install -r requirements.txt
mysql -u root -p < ../database/schema.sql
python seed.py final --purge
python -m uvicorn app.main:app --reload
```
→ API available at `http://localhost:8000/docs`

Recommended start command from the repo root (keeps paths consistent on Windows):

```powershell
conda run -n sp-research python -m uvicorn app.main:app --app-dir ".\backend" --host 127.0.0.1 --port 8000
```

Or use the provided script:

```powershell
powershell -ExecutionPolicy Bypass -File .\backend\run_server.ps1
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```
→ UI available at `http://localhost:5173`

### Repository cleanup performed

To reduce repository size I removed tracked/generated build artifacts and scheduling outputs and added common ignores to `.gitignore`.

- Ignored: `frontend/node_modules/`, `frontend/dist/`, `*.tsbuildinfo`, `codes/*/output/`, `__pycache__/`, and log files.
- Removed from the repo index: `frontend/dist`, `codes/asp/output`, `codes/lp/output`, and several `__pycache__` files.

If you need to restore these locally:

- Recreate frontend build: `cd frontend && npm install && npm run build`.
- Regenerate scheduling outputs: run the scheduling scripts in `codes/` (see `codes/asp/main.py` or `codes/lp/main.py`).

If you'd like me to also delete the local Python virtualenv (`.venv`) to free space, tell me and I'll remove it.

### Backend (Root Folder)
```bash
C:\Users\Admin\.conda\envs\sp-research\python.exe -m uvicorn app.main:app --app-dir ".\backend" --host 127.0.0.1 --port 8000
```

### Start Scheduling
1. Navigate to `http://localhost:5173/scheduler`
2. Select academic year and semester
3. Click "Trigger Solver"
4. Watch real-time progress updates

---

## 📖 Essential Documentation

**Start Here**:
- **[WHAT_TO_INSTALL.md](WHAT_TO_INSTALL.md)** - What you need to install (Node.js, MySQL, Python)
- **[DOCKER.md](DOCKER.md)** - Run everything with Docker (no local installs)
- **[SETUP_WINDOWS_GUIDE.md](SETUP_WINDOWS_GUIDE.md)** - One-script Windows setup (local dev)
- **[TROUBLESHOOTING.md](TROUBLESHOOTING.md)** - Common issues and fixes

**API Reference**:
- **[backend/README.md](backend/README.md)** - Backend API reference (100+ endpoints)

---

## 🏗️ System Architecture

```
┌──────────────────────────────────────────┐
│    React Frontend (Port 5173)            │
│   - Master data CRUD                     │
│   - ⭐ Automatic Scheduler (Solver)      │
│   - Schedule viewing & analysis          │
│   - Manual upload validation             │
└─────────────────┬────────────────────────┘
                  │ HTTP REST (CORS)
┌─────────────────▼────────────────────────┐
│    FastAPI Backend (Port 8000)           │
│   - 100+ REST endpoints                  │
│   - SQLAlchemy ORM                       │
│   - Constraint validation                │
│   - ⭐ Solver integration (TODO)         │
└─────────────────┬────────────────────────┘
                  │ SQL
┌─────────────────▼────────────────────────┐
│    MySQL Database (Port 3306)            │
│   - 17 normalized tables                 │
│   - Referential integrity                │
│   - Schedule storage & queries           │
└──────────────────────────────────────────┘
```

---

## ✅ What's Complete

### Backend (5000+ LOC)

| Component | Status | Details |
|-----------|--------|---------|
| Database Schema | ✅ | 17 normalized tables with constraints |
| ORM Models | ✅ | 17 SQLAlchemy models with relationships |
| API Endpoints | ✅ | 100+ REST endpoints across 11 routers |
| Validation | ✅ | ScheduleValidator, ViolationScorer, ConflictDetector |
| Manual Upload | ✅ | CSV/Excel upload with constraint checking |
| Schedule Queries | ✅ | By professor/room/course/curriculum |
| Configuration | ✅ | Environment variables, CORS setup |

### Frontend (2000+ LOC)

| Component | Status | Details |
|-----------|--------|---------|
| Vite Setup | ✅ | TypeScript, HMR, optimized build |
| React Router | ✅ | All routes configured |
| API Client | ✅ | Axios with Zustand state management |
| Scheduler UI | ✅ | Trigger solver, real-time monitoring |
| Master Data Pages | ✅ | Departments, Professors, Rooms, etc. |
| Styling | ✅ | Tailwind CSS responsive design |
| Type Safety | ✅ | Complete TypeScript definitions |

---

## ⏳ What Needs Implementation

### Solver Integration Functions

**File**: `backend/app/routers/scheduler.py`

```python
# These 3 functions need implementation:

1. generate_solver_input()
   - Convert database entities to ASP/ILP format
   - Input: offerings, rooms, timeslots, constraints
   - Output: Solver program string

2. execute_solver()
   - Execute Clingo, CPLEX, Gurobi, or PuLP
   - Input: Solver program string, timeout
   - Output: Raw solver results

3. parse_solver_output()
   - Extract schedules from solver results
   - Input: Solver output, database session
   - Output: GeneratedSchedule objects + violations
```

### Detailed Implementation Guide

The solver integration is implemented in the backend scheduler router. If you’re extending it, start from the Scheduler UI flow (`/api/scheduler/runs`) and the backend router logic in `backend/app/routers/scheduler.py`.

---

## 📊 Project Statistics

| Metric | Count |
|--------|-------|
| Database Tables | 17 |
| API Endpoints | 100+ |
| React Pages | 9 |
| TypeScript Types | 40+ |
| Pydantic Schemas | 40+ |
| SQLAlchemy Models | 17 |
| Lines of Code | 5000+ |
| Configuration Files | 10+ |
| Documentation Pages | 5 |

---

## 🚀 Technology Stack

### Backend
- FastAPI 0.104
- SQLAlchemy 2.0
- Pydantic 2.5
- MySQL 8.0
- Python 3.10/3.11 recommended (newer versions like 3.13 may require dependency pin updates)

### Frontend
- React 18
- TypeScript 5
- React Router 6
- Axios 1.6
- Zustand 4.4
- Tailwind CSS 3.3
- Vite 5.0

### Solver (To Be Integrated)
- Clingo 5.6 (ASP)
- OR CPLEX (MIP)
- OR Gurobi (MIP)
- OR PuLP (LP/MIP)

---

## 📁 Project Structure

```
SP-Research/
├── README.md                  ← You are here
├── DOCKER.md                  # Run everything with Docker
├── WHAT_TO_INSTALL.md         # Local prerequisites (if not using Docker)
├── SETUP_WINDOWS_GUIDE.md     # Windows bootstrap script
├── TROUBLESHOOTING.md         # Common issues
│
├── database/
│   └── schema.sql             # 17-table schema
│
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI app
│   │   ├── models.py          # ORM models
│   │   ├── schemas.py         # Pydantic schemas
│   │   └── routers/           # API endpoints
│   ├── requirements.txt       # Dependencies
│   └── README.md              # API reference
│
├── frontend/
│   ├── src/
│   │   ├── api/               # HTTP client & types
│   │   ├── pages/             # 9 page components
│   │   ├── components/        # Layout, SolverProgress
│   │   ├── store/             # Zustand stores
│   │   └── App.tsx            # Router
│   ├── package.json           # NPM dependencies
│   └── vite.config.ts         # Build config
│
└── codes/                     # Original research code
```

---

## 🔄 Development Workflow

### Setup (20 minutes)
```bash
# Terminal 1: Backend
cd backend && pip install -r requirements.txt
cp .env.example .env
mysql -u root -p < ../database/schema.sql
python seed.py final --purge
python -m uvicorn app.main:app --reload

# Terminal 2: Frontend
cd frontend && npm install
npm run dev
```

### Solver Implementation (2-5 days)
1. Choose solver (Clingo recommended)
2. Implement `generate_solver_input()`
3. Implement `execute_solver()`
4. Implement `parse_solver_output()`
5. Test end-to-end from Scheduler UI

---

## 💡 Key Features

### Master Data Management
- ✅ Create/Read/Update/Delete for all entities
- ✅ Constraint management
- ✅ Relationship mapping
- ✅ Bulk operations

### Automatic Scheduling
- ✅ Trigger solver from UI
- ✅ Real-time progress monitoring (polling every 2s)
- ✅ Run history with filtering
- ✅ Violation detection and scoring
- ⏳ Actual solver execution (3 functions to implement)

### Schedule Analysis
- ✅ View by professor/room/course/curriculum
- ✅ Violation highlighting
- ✅ Penalty calculation
- ✅ Compliance reports

---

## 🎯 Solver Integration Flow

### Frontend (Scheduler.tsx)
```
User clicks "Trigger Solver"
         ↓
POST /api/scheduler/runs (year, semester)
         ↓
Real-time polling every 2 seconds
         ↓
status = 'completed'?
         ↓
Display results + violations
```

### Backend (scheduler.py)
```
Receive POST /scheduler/runs
         ↓
Load offerings, rooms, timeslots
         ↓
generate_solver_input() → ASP/ILP program
         ↓
execute_solver() → Run Clingo/CPLEX/PuLP
         ↓
parse_solver_output() → Extract schedules
         ↓
Detect violations + Store results
```

---

## 📝 Next Steps

1. ✅ Read this README
2. If using Docker, follow [DOCKER.md](DOCKER.md)
3. If running locally on Windows, follow [SETUP_WINDOWS_GUIDE.md](SETUP_WINDOWS_GUIDE.md)
4. Review the API in [backend/README.md](backend/README.md) (or open `/docs` when backend is running)
5. Test end-to-end from Scheduler UI
6. Deploy to production

---

## 🔧 Support

- **Setup Issues**: See [DOCKER.md](DOCKER.md), [SETUP_WINDOWS_GUIDE.md](SETUP_WINDOWS_GUIDE.md)
- **API Questions**: See [backend/README.md](backend/README.md) or `/docs` endpoint
- **Common Errors**: See [TROUBLESHOOTING.md](TROUBLESHOOTING.md)

---

**Version**: 1.0.0 | **Status**: ✅ Ready for Solver Implementation | **Updated**: December 2024