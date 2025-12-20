@echo off
REM Node.js and npm Installation Script for Windows
REM This script downloads and installs Node.js LTS

echo.
echo ========================================
echo Node.js & npm Installation Script
echo ========================================
echo.
echo This script will:
echo 1. Check if Node.js is already installed
echo 2. Download Node.js LTS installer
echo 3. Install Node.js (which includes npm)
echo 4. Verify the installation
echo.
pause

REM Check if node is already installed
node --version >nul 2>&1
if %errorlevel% equ 0 (
    echo.
    echo ✓ Node.js is already installed!
    node --version
    npm --version
    echo.
    echo You can now run: npm install
    echo.
    pause
    exit /b 0
)

echo.
echo Node.js is not installed. Opening download page...
echo Please download the LTS version from: https://nodejs.org/
echo.
echo Instructions:
echo 1. Download Node.js LTS (Long Term Support)
echo 2. Run the installer
echo 3. Use default settings
echo 4. Restart PowerShell after installation
echo.
pause

REM Open the download page
start https://nodejs.org/

echo.
echo Browser opened. Please download and run the Node.js installer.
echo After installation, restart PowerShell and run this script again.
echo.
pause
