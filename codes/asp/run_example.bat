@echo off
REM ============================================================
REM Automatic Scheduling System - Example Runner
REM Runs the simplified example instance for testing
REM ============================================================

echo.
echo ========================================
echo Scheduling System - Example Test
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

echo Running example instance...
echo.

REM Run with example data
python -m clingo constraints\example_instance.lp constraints\hard_constraints.lp constraints\soft_constraints.lp 1

echo.
echo ========================================
echo Example complete!
echo ========================================
echo.
pause
