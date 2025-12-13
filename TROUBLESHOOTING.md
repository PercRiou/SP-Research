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
    python seed_database.py
    ```
