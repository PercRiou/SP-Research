@echo off
REM ============================================================
REM Automatic Scheduling System - Runner Script
REM Generates schedule using Answer Set Programming (ASP)
REM ============================================================

echo.
echo ========================================
echo Automatic Scheduling System
echo ========================================
echo.

REM Check if Python and Clingo module are installed
python -m clingo --version >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo ERROR: Python or Clingo module is not installed
    echo.
    echo Please install Clingo:
    echo   pip install clingo
    echo   or
    echo   conda install -c potassco clingo
    echo.
    pause
    exit /b 1
)

echo [1/3] Checking files...
if not exist "scheduling.lp" (
    echo ERROR: scheduling.lp not found
    pause
    exit /b 1
)
if not exist "constraints\hard_constraints.lp" (
    echo ERROR: hard_constraints.lp not found in constraints folder
    pause
    exit /b 1
)
if not exist "constraints\soft_constraints.lp" (
    echo ERROR: soft_constraints.lp not found in constraints folder
    pause
    exit /b 1
)
echo    All files found!
echo.

echo [2/3] Running ASP solver...
echo    Solving with hard and soft constraints...
echo.

REM Run Clingo with all constraints (JSON output)
python -m clingo scheduling.lp constraints\hard_constraints.lp constraints\soft_constraints.lp 1 --outf=2 > output\schedule_output.json

echo.
echo [3/3] Converting to CSV format...
python format_output.py

echo.
echo ========================================
echo Schedule generation complete!
echo ========================================
echo.
echo Output files:
echo   - output\schedule_output.json (JSON format)
echo   - output\schedule.csv (CSV format)
echo.
echo Done!
echo.
pause
