# Node.js Installation & Frontend Setup Guide

## 🔧 Current Status

**Problem**: Node.js/npm is not installed on your system  
**Solution**: Install Node.js, then run `npm install`

---

## 📥 Step 1: Install Node.js

### Option A: Download & Install (Recommended)
1. Go to https://nodejs.org/
2. Download **LTS version** (currently 20.x)
3. Run the installer
4. Follow the setup wizard (use default settings)
5. Restart PowerShell after installation

### Option B: Windows Package Manager
```powershell
# If you have Chocolatey installed:
choco install nodejs

# If you have WinGet installed (Windows 11):
winget install OpenJS.NodeJS
```

### Verify Installation
After restarting PowerShell:
```powershell
node --version
npm --version
```

---

## 🚀 Step 2: Install Frontend Dependencies

Once Node.js is installed:

```powershell
# Navigate to frontend directory
cd "C:\Users\Admin\Documents\Thesis\SP-Research\frontend"

# Install all dependencies
npm install
```

**Expected output**:
```
added 200+ packages in 30-60 seconds
```

---

## ✅ Step 3: Verify Everything Works

```powershell
# Check if all dependencies installed correctly
npm list

# Build the frontend
npm run build
```

---

## 🎯 Step 4: Start Development Server

```powershell
cd "C:\Users\Admin\Documents\Thesis\SP-Research\frontend"
npm run dev
```

Then open: http://localhost:5173

---

## 🐛 What npm install Will Fix

After running `npm install`, these 408 errors will disappear:
- ❌ Cannot find module 'react'
- ❌ Cannot find module 'vite'
- ❌ Cannot find module 'axios'
- ❌ Cannot find module 'zustand'
- ❌ Unknown at rule @tailwind
- ❌ JSX requires react/jsx-runtime
- (and 400+ more dependency errors)

---

## 📋 Next: Run Both Servers

**Terminal 1 - Backend**:
```powershell
cd "C:\Users\Admin\Documents\Thesis\SP-Research\backend"
python -m uvicorn app.main:app --reload
```
→ http://localhost:8000

**Terminal 2 - Frontend**:
```powershell
cd "C:\Users\Admin\Documents\Thesis\SP-Research\frontend"
npm run dev
```
→ http://localhost:5173

---

## ❓ Troubleshooting

**npm command not found after installing Node.js**:
- Restart PowerShell completely
- Or open a new PowerShell window

**npm install very slow or failing**:
```powershell
# Clear npm cache
npm cache clean --force

# Try installing again
npm install
```

**Port 5173 already in use**:
```powershell
npm run dev -- --port 5174
```

---

**Once Node.js is installed, all 408 errors will be automatically resolved!** 🎉
