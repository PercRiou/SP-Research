# 🔧 Troubleshooting Guide & Common Errors

This guide covers common issues you might encounter when running the Academic Scheduling System and how to resolve them.

---

## 🔌 Backend Startup Issues

### 1. Port Already in Use (`WinError 10048`)

**Error Message:**
```
[Errno 10048] error while attempting to bind on address ('127.0.0.1', 8000): only one usage of each socket address ... is normally permitted
```

**Cause:**
Another instance of the backend (or another application) is already running on port 8000.

**Solution:**
1.  **Find the process ID (PID)**:
    ```powershell
    netstat -ano | findstr ":8000"
    ```
2.  **Kill the process** (replace `<PID>` with the number from the last column):
    ```powershell
    taskkill /PID <PID> /F
    ```
    *Or simply close the other terminal window running the server.*

### 2. Module Not Found (`ModuleNotFoundError: No module named 'app'`)

**Error Message:**
```
ModuleNotFoundError: No module named 'app'
```

**Cause:**
You are running `uvicorn` from the wrong directory or without the correct python path.

**Solution:**
Run the command from the **root** of the repository (`SP-Research/`), pointing to the backend directory:
```powershell
# From SP-Research/ folder:
python -m uvicorn app.main:app --app-dir ".\backend" --host 127.0.0.1 --port 8000
```

---

## 🗄️ Database Connection Issues

### 1. Authentication Failed (`Access denied for user 'root'@'localhost'`)

**Error Message:**
```
sqlalchemy.exc.OperationalError: (pymysql.err.OperationalError) (1045, "Access denied for user 'root'@'localhost' (using password: YES)")
```

**Cause:**
The password in `backend/.env` does not match your local MySQL root password.

**Solution:**
1.  Open `backend/.env`.
2.  Update `DB_PASSWORD` to your actual MySQL password.
    ```dotenv
    DB_PASSWORD=your_actual_password
    ```
3.  Restart the backend.

### 2. Missing Cryptography Package (`RuntimeError: 'cryptography' package is required`)

**Error Message:**
```
RuntimeError: 'cryptography' package is required for sha256_password or caching_sha2_password auth methods
```

**Cause:**
MySQL 8.0+ uses `caching_sha2_password` by default, which requires the `cryptography` Python library.

**Solution:**
Install the package:
```powershell
pip install cryptography
```
*Note: This is already added to `backend/requirements.txt`.*

### 3. Can't connect to MySQL (`ERROR 2003 (HY000)` / `(10061)`)

**Error Message:**
```
ERROR 2003 (HY000): Can't connect to MySQL server on 'localhost:3306' (10061)
```

**Cause (most common):**
- MySQL Server is **not running** (connection refused = nothing is listening on port 3306)
- MySQL is running on a **different port**
- You installed MySQL tools (Workbench/CLI) but **not the server**

**Solution (Windows):**

1) **Confirm the MySQL Windows service is running**
- Open `Services` (`services.msc`)
- Look for **MySQL80** (name can vary)
- Start it (or restart)

2) **Verify something is listening on 3306**
```powershell
netstat -ano | findstr ":3306"
```
If you see no output, MySQL isn’t listening on that port.

3) **Try connecting explicitly to 127.0.0.1** (rules out some localhost resolution issues)
```powershell
mysql -h 127.0.0.1 -P 3306 -u root -p
```

4) **If you use a non-default port**, update `backend/.env`:
```dotenv
DB_HOST=127.0.0.1
DB_PORT=3306
```

5) **If you installed MariaDB/XAMPP instead of MySQL**, ensure its service is running and confirm which port it uses.

### 4. Docker schema mismatch (`Unknown column 'course_offerings.department_id'`)

**Symptoms:**
- Backend returns **HTTP 500** on endpoints like `/api/offerings`.
- Backend logs show:
    ```
    sqlalchemy.exc.OperationalError: (pymysql.err.OperationalError) (1054, "Unknown column 'course_offerings.department_id' in 'field list'")
    ```

**Cause:**
Your MySQL Docker volume (`mysql_data`) was initialized with an older schema. MySQL only runs `docker-entrypoint-initdb.d/*` on the **first** initialization of a fresh data directory, so updates to `database/schema.sql` won't be applied automatically.

**Fix (Option A — destructive, simplest): reset the DB volume**
```powershell
docker compose down -v
docker compose up -d
```
This wipes the DB and recreates it using the latest `database/schema.sql`.

**Fix (Option B — preserves data): run the migration**
From the repo root:
```bash
docker compose exec -T db mysql -uroot -ppassword < database/migrations/001_curriculum_versions_to_department_id.sql
```

PowerShell alternative:
```powershell
Get-Content -Raw .\database\migrations\001_curriculum_versions_to_department_id.sql |
    docker compose exec -T db mysql -uroot -ppassword
```
Then restart the backend:
```powershell
docker restart sp-research-backend
```

---

## 🧩 Solver (Clingo) Issues

### 1. Clingo Not Found / Installation Failed

**Error Message:**
```
ModuleNotFoundError: No module named 'clingo'
# OR
CMake Error ... could not find any instance of Visual Studio
```

**Cause:**
- `clingo` is not installed.
- `pip install clingo` fails on Windows with Python 3.12+ (or 3.14) because pre-built wheels are missing, and building from source requires C++ compilers.

**Solution:**
Use **Conda** to install `clingo` (easiest method for Windows).

1.  **Install Miniconda** if you haven't.
2.  **Create a compatible environment** (Python 3.11 is recommended):
    ```powershell
    conda create -n sp-research python=3.11 -y
    conda activate sp-research
    ```
3.  **Install Clingo from the Potassco channel**:
    ```powershell
    conda install -c potassco clingo -y
    ```
4.  **Install other dependencies**:
    ```powershell
    pip install -r backend/requirements.txt
    ```
5.  **Run the backend using this environment**:
    ```powershell
    python -m uvicorn app.main:app --app-dir ".\backend" --host 127.0.0.1 --port 8000
    ```

---

## 🌐 Frontend Issues

### 1. API Connection Refused

**Symptoms:**
- Frontend loads but shows "Network Error" or "500 Internal Server Error" when fetching data.
- Browser console shows `ERR_CONNECTION_REFUSED`.

**Cause:**
The backend is not running, or the frontend is trying to connect to the wrong port.

**Solution:**
1.  Ensure the backend is running on port **8000**.
    - Check `http://localhost:8000/docs` in your browser.
2.  Check `frontend/.env` (or `.env.local`) to ensure `VITE_API_URL` points to the correct address:
    ```dotenv
    VITE_API_URL=http://localhost:8000/api
    ```

---

## 🐍 Python Environment

### `pip install -r requirements.txt` fails on Python 3.13 (pandas/numpy build error)

**Common error symptoms:**
- `Installing build dependencies ... error`
- `pandas==2.1.3` downloads a `.tar.gz` and tries to compile
- `numpy` tries to build with Meson / C compilers

**Cause:**
This project pins `pandas==2.1.3` (see `backend/requirements.txt`). That version does **not** provide prebuilt wheels for **Python 3.13**, so `pip` falls back to building `pandas` (and `numpy`) from source on Windows, which usually fails unless you have full C/C++ build tooling set up.

**Fix (recommended): use Python 3.10 or 3.11 for this project**

Option A — Conda (easiest on Windows):
```powershell
conda create -n sp-research python=3.11 -y
conda activate sp-research
python -m pip install -U pip
pip install -r backend/requirements.txt
```

Option B — venv (no Conda):
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -U pip
pip install -r backend/requirements.txt
```

If `conda` is "not recognized", use the venv option above (or install Miniconda).

**Alternative (not recommended): compile from source**
You can install Visual Studio Build Tools and try again, but it’s slower and more error-prone than using Python 3.10/3.11.

**If you must stay on Python 3.13:**
You’ll need to update version pins in `backend/requirements.txt` to versions that publish wheels for 3.13 (especially `pandas` / `numpy`). That’s possible, but it may require code validation to ensure nothing breaks.

### Python 3.14 Warning
If you are using Python 3.14 (Preview), many scientific packages (pandas, numpy, clingo) may not have pre-built binaries (wheels) available yet.

**Recommendation:**
Switch to **Python 3.10** or **3.11** for this project to ensure maximum compatibility with libraries like `clingo` and `pandas`.

---

## 🆘 Still Stuck?

1.  **Check the Logs**: Look at the terminal output where you ran `uvicorn`.
2.  **Check Database**: Ensure MySQL service is running (`Services.msc` -> MySQL80).
3.  **Reset Database**: If data is corrupted, you can re-seed:
    ```powershell
    cd backend
    python seed.py final --purge
    ```
