@echo off
REM Class Scheduling System - ASP Solver Batch Runner
REM Runs the scheduling solver and formats output

setlocal enabledelayedexpansion

echo.
echo ========================================
echo ASP CLASS SCHEDULING SYSTEM
echo ========================================
echo.

REM Check if Python is installed
python --version >nul 2>&1
if errorlevel 1 (
    echo Error: Python is not installed or not in PATH
    pause
    exit /b 1
)

REM Check if Clingo is installed (via Python module)
python -m clingo --version >nul 2>&1
if errorlevel 1 (
    echo Error: Clingo is not installed
    echo Please install Clingo using: conda install -c potassco clingo
    echo Or visit: https://potassco.org/clingo/
    pause
    exit /b 1
)

REM Run the main Python script
echo Running scheduler...
python main.py

if errorlevel 1 (
    echo.
    echo Error during scheduling!
    pause
    exit /b 1
)

echo.
echo Scheduling completed successfully!
echo.
pause
