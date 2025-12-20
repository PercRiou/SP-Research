# Windows Setup Guide (setup_windows.ps1)

This project includes an automated Windows bootstrap script that:
- Creates missing `.env` files from `.env.example`
- Installs backend Python dependencies
- Installs frontend npm dependencies (if Node.js is available)
- Optionally applies the MySQL schema and seeds sample data

By default it will try to use the Conda environment `sp-research` (and falls back to the local `.venv` if Conda is not available).

---

## 1) Run the setup script

Open PowerShell in the repo root (the folder that contains `setup_windows.ps1`) and run:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1
```

If you use VS Code, you can also open an integrated PowerShell terminal and run the same command.

---

## 2) Start the backend (recommended command)

From the repo root:

```powershell
C:\Users\Admin\.conda\envs\sp-research\python.exe -m uvicorn app.main:app --app-dir ".\backend" --host 127.0.0.1 --port 8000
```

If you want a portable equivalent (no absolute path):

```powershell
conda run -n sp-research python -m uvicorn app.main:app --app-dir ".\backend" --host 127.0.0.1 --port 8000
```

---

## 3) Start the frontend

From the repo root:

```powershell
cd .\frontend
npm run dev
```

---

## 4) Common options (flags)

### Apply schema + seed data (requires MySQL installed and running)

```powershell
powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1 -ApplySchema -Seed
```

### Skip frontend setup

```powershell
powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1 -SkipFrontend
```

### Skip backend dependency install

```powershell
powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1 -SkipBackend
```

### Use a different Conda env name

```powershell
powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1 -CondaEnvName your-env-name
```

### Disable Conda usage (force `.venv`)

```powershell
powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1 -UseConda:$false
```

---

## 5) Quick verification checklist

- Backend docs open: `http://localhost:8000/docs`
- Frontend UI open: `http://localhost:5173`

---

## Troubleshooting

### A) `conda` not found

- The script will automatically fall back to `.venv`.
- If you want Conda, make sure Anaconda/Miniconda is installed and `conda` works in a new PowerShell window:
  - `conda --version`

### B) Frontend step is skipped / npm not found

- Install Node.js (and npm), then rerun:
  - `powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1`

### C) Backend starts but frontend shows “GET error”

- Confirm backend is running and reachable:
  - `http://localhost:8000/docs`
- Confirm the frontend API base URL points to `http://127.0.0.1:8000`.
