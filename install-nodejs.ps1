#!/usr/bin/env pwsh

# Node.js and npm Installation Script for Windows PowerShell
# Supports multiple installation methods

Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "Node.js & npm Installation Manager" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# Check if Node.js is already installed
try {
    $nodeVersion = node --version 2>$null
    $npmVersion = npm --version 2>$null
    
    if ($nodeVersion -and $npmVersion) {
        Write-Host "[OK] Node.js is ALREADY INSTALLED!" -ForegroundColor Green
        Write-Host ""
        Write-Host "Installed versions:"
        Write-Host "  Node.js: $nodeVersion"
        Write-Host "  npm: $npmVersion"
        Write-Host ""
        Write-Host "Next step: Run 'npm install' in the frontend directory" -ForegroundColor Yellow
        Write-Host ""
        Read-Host "Press Enter to continue"
        exit 0
    }
} catch {
    # Node.js not installed, continue with installation
}

Write-Host "Node.js is NOT installed. Choose an installation method:" -ForegroundColor Yellow
Write-Host ""
Write-Host "Method 1: Manual Download (Recommended)" -ForegroundColor Cyan
Write-Host "  • Visit: https://nodejs.org/"
Write-Host "  • Download: LTS version (currently 20.x)"
Write-Host "  • Run installer with default settings"
Write-Host "  • Restart PowerShell"
Write-Host ""
Write-Host "Method 2: Windows Package Manager (winget)" -ForegroundColor Cyan
Write-Host "  • Windows 11 users can run:"
Write-Host "  • winget install OpenJS.NodeJS"
Write-Host ""
Write-Host "Method 3: Chocolatey" -ForegroundColor Cyan
Write-Host "  • If Chocolatey is installed:"
Write-Host "  • choco install nodejs"
Write-Host ""

$choice = Read-Host "Enter your choice (1/2/3) or press Enter to open download page"

switch ($choice) {
    "1" {
        Write-Host ""
        Write-Host "Opening download page..." -ForegroundColor Green
        Start-Process "https://nodejs.org/"
        Write-Host ""
        Write-Host "[OK] Browser opened to https://nodejs.org/" -ForegroundColor Green
        Write-Host ""
        Write-Host "Steps:" -ForegroundColor Yellow
        Write-Host "1. Download the LTS version"
        Write-Host "2. Run the installer"
        Write-Host "3. Accept default settings"
        Write-Host "4. Complete installation"
        Write-Host "5. Close ALL PowerShell windows completely"
        Write-Host "6. Open a NEW PowerShell window"
        Write-Host "7. Run this script again to verify"
        Write-Host ""
    }
    "2" {
        Write-Host ""
        Write-Host "Checking for winget..." -ForegroundColor Green
        try {
            winget --version >$null 2>&1
            Write-Host "[OK] winget found. Installing Node.js..." -ForegroundColor Green
            Write-Host ""
            winget install OpenJS.NodeJS -e
            Write-Host ""
            Write-Host "Installation complete. Verifying..." -ForegroundColor Green
            node --version
            npm --version
        } catch {
            Write-Host "✗ winget not found. Please use Method 1 instead." -ForegroundColor Red
        }
    }
    "3" {
        Write-Host ""
        Write-Host "Checking for Chocolatey..." -ForegroundColor Green
        try {
            choco --version >$null 2>&1
            Write-Host "[OK] Chocolatey found. Installing Node.js..." -ForegroundColor Green
            Write-Host ""
            choco install nodejs -y
            Write-Host ""
            Write-Host "Installation complete. Verifying..." -ForegroundColor Green
            node --version
            npm --version
        } catch {
            Write-Host "✗ Chocolatey not found. Please use Method 1 instead." -ForegroundColor Red
        }
    }
    default {
        Write-Host ""
        Write-Host "Opening download page..." -ForegroundColor Green
        Start-Process "https://nodejs.org/"
        Write-Host ""
        Write-Host "[OK] Browser opened to https://nodejs.org/" -ForegroundColor Green
        Write-Host ""
        Write-Host "Steps:" -ForegroundColor Yellow
        Write-Host "1. Download the LTS version"
        Write-Host "2. Run the installer"
        Write-Host "3. Accept default settings"
        Write-Host "4. Complete installation"
        Write-Host "5. Close ALL PowerShell windows completely"
        Write-Host "6. Open a NEW PowerShell window"
        Write-Host "7. Run this script again to verify"
        Write-Host ""
    }
}

Read-Host "Press Enter to exit"
