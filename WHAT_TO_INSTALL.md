# What To Install (Prerequisites)

This repo contains:
- **Frontend**: React + Vite (requires Node.js)
- **Backend**: FastAPI (requires Python)
- **Database**: MySQL (required for real app data)

---

## Required installs

### 1) Node.js (Frontend)
- **Install**: Node.js **18+** (LTS recommended). npm is included.
- **Why**: Needed to run the React UI (`npm install`, `npm run dev`).
- **Docs in this repo**:
  - [INSTALL_NODEJS.md](INSTALL_NODEJS.md)
  - [NODE_JS_SETUP.md](NODE_JS_SETUP.md)
  - Scripts: [install-nodejs.ps1](install-nodejs.ps1) / [install-nodejs.bat](install-nodejs.bat)

Quick check:
```powershell
node -v
npm -v
```

### 2) Python (Backend)
- **Install**: Python **3.10+** (matches the backend quickstart).
- **Why**: Runs FastAPI/Uvicorn + installs backend dependencies.

Quick check:
```powershell
python --version
pip --version
```

Notes:
- If you use Conda, the setup script will prefer the `sp-research` environment (see below).
- Backend dependencies are in [backend/requirements.txt](backend/requirements.txt) and use `pymysql` (no native MySQL build tools required).

### 3) MySQL Server (Database)
- **Install**: MySQL **8.0+** (Server) and make sure the service is running.
- **Why**: The backend reads/writes schedules and master data from MySQL.

You’ll need:
- A MySQL user/password (often `root`)
- Access to the `mysql` CLI (or MySQL Workbench)

Quick check:
```powershell
mysql --version
```

---

## Recommended installs (but optional)

### Conda (Miniconda/Anaconda)
- **Why**: Easiest way to keep a consistent Python environment on Windows.
- The one-script setup tries `conda run -n sp-research ...` and falls back to `.venv` if Conda isn’t available.

### Git
- **Why**: Cloning/updating the repo.

### VS Code
- **Why**: Smoothest dev experience for FastAPI + React.

---

## Fastest path (Windows)

From the repo root:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1
```

If MySQL is installed and running, you can also apply schema + seed:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1 -ApplySchema -Seed
```

More details: [SETUP_WINDOWS_GUIDE.md](SETUP_WINDOWS_GUIDE.md)

---

## After installs: run the app

### Start backend (from repo root)

If using Conda:
```powershell
conda run -n sp-research python -m uvicorn app.main:app --app-dir ".\backend" --host 127.0.0.1 --port 8000
```

Or use the script:
```powershell
powershell -ExecutionPolicy Bypass -File .\backend\run_server.ps1
```

Backend docs:
- http://localhost:8000/docs

### Start frontend

```powershell
cd .\frontend
npm install
npm run dev
```

Frontend:
- http://localhost:5173
