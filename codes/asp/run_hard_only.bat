@echo off
REM ============================================================
REM Automatic Scheduling System - Hard Constraints Only
REM Generates any valid schedule without optimization
REM ============================================================

echo.
echo ========================================
echo Scheduling - Hard Constraints Only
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

echo Running without soft constraint optimization...
echo This will find any valid schedule faster.
echo.

REM Run with only hard constraints
python -m clingo scheduling.lp constraints\hard_constraints.lp 1

echo.
echo ========================================
echo Schedule generation complete!
echo ========================================
echo.
pause
