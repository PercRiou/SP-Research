# Backend GET Error Fix Guide (and other common issues)

This document consolidates the practical fixes for the most common **backend GET failures** (and a few related “it looks broken” problems) in this workspace.

> If you’re seeing the frontend show “GET error”, “Network Error”, `ERR_CONNECTION_REFUSED`, or lots of `500 Internal Server Error`, start here.

---

## 1) Confirm what kind of “GET error” you have

### A. Browser says `ERR_CONNECTION_REFUSED` / frontend says Network Error
That usually means the **backend isn’t running** or **crashed during startup**.

### B. You get `404 Not Found` on `/api/...`
That usually means the backend is running, but you’re hitting the **wrong URL/prefix**.

### C. You get `500 Internal Server Error` on `/api/...`
That usually means the backend is running but **MySQL is down**, credentials are wrong, or schema/data isn’t present.

---

## 2) Fix: backend startup crash (most common root cause of “GET error”)

### Symptom
- Frontend shows GET/network errors.
- `http://localhost:8000/docs` does not load.
- The terminal running uvicorn exits with DB-related errors.

### Root cause
The backend can fail at startup if it tries to run DB work while MySQL is unavailable.

### Fix (already applied in code)
- [backend/app/main.py](backend/app/main.py) now:
  - Loads `backend/.env` reliably even when starting from repo root with `--app-dir`.
  - Does **not crash the entire API** if the startup “ensure violation rules” step can’t reach the DB.

If you still see crashes, proceed to the MySQL checks below.

---

## 3) Fix: running uvicorn from the wrong folder (ModuleNotFoundError / 404 confusion)

### Symptom
- `ModuleNotFoundError: No module named 'app'`
- You can’t import `app.main`

### Correct commands

#### Option A: Run from `backend/`
```powershell
cd backend
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

#### Option B: Run from repo root (recommended if you want a single root command)
```powershell
# From SP-Research/
python -m uvicorn app.main:app --app-dir ".\backend" --host 127.0.0.1 --port 8000
```

Verification:
- Open `http://localhost:8000/health` → should return `{ "status": "ok" }`
- Open `http://localhost:8000/docs`

---

## 4) Fix: MySQL connection problems (typical cause of 500s)

### 4.1 Access denied (wrong password)
**Symptom**: endpoints return 500; terminal shows something like:
```
sqlalchemy.exc.OperationalError: (pymysql.err.OperationalError) (1045, "Access denied for user ...")
```

**Fix**:
- Edit `backend/.env` and set the correct credentials.

### 4.2 Special characters in `DB_PASSWORD` (e.g. `@`, `:`)
**Symptom**: authentication fails even with a correct-looking password.

**Fix (already applied)**:
- [backend/app/database.py](backend/app/database.py) URL-encodes the password before building the SQLAlchemy connection URL.

### 4.3 MySQL service remember-check
**Symptom**: connection refused / can’t connect.

**Fix**:
- Ensure MySQL is running (Windows: `Services.msc` → `MySQL80`).

### 4.4 MySQL 8 auth method requires cryptography
**Symptom**:
```
RuntimeError: 'cryptography' package is required for sha256_password or caching_sha2_password
```

**Fix**:
```powershell
cd backend
pip install cryptography
```
(Also noted in [TROUBLESHOOTING.md](TROUBLESHOOTING.md).)

---

## 5) Fix: schema / tables missing (500s like “table doesn’t exist”)

### Symptom
- `500` errors on basic GET endpoints (departments, rooms, etc.)
- Terminal shows errors like “Table … doesn’t exist”.

### Fix
Apply schema:
```powershell
mysql -u root -p < database/schema.sql
```

Then seed data:
```powershell
cd backend
python seed_database.py
```

Alternative (if you’re using the helper CLI mentioned in prior fixes):
```powershell
cd backend
python -m app.manage_db --apply-schema --path ../../database/schema.sql
```

---

## 6) Fix: frontend calls the wrong backend URL (looks like GET error)

### Symptom
- Backend works in browser (`/docs` loads), but frontend still errors.

### Fix
Ensure `frontend/.env` uses the correct base:
```env
VITE_API_BASE_URL=http://localhost:8000/api
```

If your frontend expects `VITE_API_URL` instead, follow the variable name used by the frontend client.

---

## 7) Other common problems (quick fixes)

### 7.1 Frontend dependency errors (hundreds of TS/TSX errors)
**Fix**:
```powershell
cd frontend
npm install
```
See: [ERROR_ANALYSIS.md](ERROR_ANALYSIS.md)

### 7.2 Clingo install on Windows
If `pip install clingo` fails, use Conda (recommended):
- See: [TROUBLESHOOTING.md](TROUBLESHOOTING.md)

---

## 8) Quick verification checklist

Run these in order:

1. Backend health:
```powershell
curl http://localhost:8000/health
```

2. Basic master-data GET:
```powershell
curl http://localhost:8000/api/departments
```

3. Frontend can reach backend:
- Open DevTools Network tab
- Confirm requests go to `http://localhost:8000/api/...`

---

## Related docs

- [QUICKSTART.md](QUICKSTART.md)
- [TROUBLESHOOTING.md](TROUBLESHOOTING.md)
- [ERROR_FIX_SUMMARY.md](ERROR_FIX_SUMMARY.md)
- [BUG_FIXES.md](BUG_FIXES.md)
