# 🚀 Node.js & npm Installation Guide

**Status**: Ready to install  
**Time Required**: 10-15 minutes  
**Difficulty**: Very Easy

---

## 📦 What You're Installing

**Node.js**: JavaScript runtime environment  
**npm**: Node Package Manager (comes automatically with Node.js)

Both are required to install and run the React frontend.

---

## 🎯 Installation Methods (Choose One)

### Method 1: Manual Download (Recommended ✓)

**Best for**: Most users  
**Time**: 5 minutes

#### Step 1: Download
1. Go to: https://nodejs.org/
2. Click the large **"LTS"** button (currently v20.x)
3. Run the downloaded installer (.msi file)

#### Step 2: Run Installer
1. Double-click the installer
2. Click "Next" through all prompts
3. Accept default settings (do NOT customize)
4. Click "Install"
5. Wait for installation to complete
6. Click "Finish"

#### Step 3: Restart PowerShell
**IMPORTANT**: Close ALL PowerShell windows completely
- Right-click any open PowerShell window → Close
- Repeat for all PowerShell windows

Then open a NEW PowerShell window (start fresh)

#### Step 4: Verify Installation
```powershell
node --version
npm --version
```

Both should show version numbers (e.g., v20.10.0, 10.5.0)

---

### Method 2: Windows Package Manager (winget)

**Best for**: Windows 11 users  
**Time**: 2 minutes  
**Prerequisites**: Windows 11

```powershell
winget install OpenJS.NodeJS -e
```

Then verify:
```powershell
node --version
npm --version
```

---

### Method 3: Chocolatey

**Best for**: Advanced users who have Chocolatey installed  
**Time**: 2 minutes

```powershell
choco install nodejs -y
```

Then verify:
```powershell
node --version
npm --version
```

---

## ✅ Verification

After installation, run this to confirm everything works:

```powershell
node --version    # Should show v20.x or higher
npm --version     # Should show 10.x or higher
npm list -g       # Shows globally installed packages
```

---

## 🚨 Troubleshooting

### "node: The term 'node' is not recognized"

**Problem**: PowerShell doesn't see Node.js yet  
**Solution**: 
1. Close ALL PowerShell windows completely
2. Open a BRAND NEW PowerShell window
3. Try again

### Installation seems stuck

**Solution**:
1. Close the installer
2. Restart your computer
3. Run the installer again

### Port 5173 conflicts

If port 5173 is in use:
```powershell
npm run dev -- --port 5174
```

### npm install still failing

Try clearing cache:
```powershell
npm cache clean --force
npm install
```

---

## 🔄 Automated Installation (Optional)

We've created two helper scripts:

### Option A: Batch File (Windows)
```powershell
# In project root, run:
.\install-nodejs.bat
```

### Option B: PowerShell Script
```powershell
# In project root, run:
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
.\install-nodejs.ps1
```

---

## 📋 Complete Setup Sequence

Once Node.js is installed:

```powershell
# Step 1: Install frontend dependencies
cd "C:\Users\Admin\Documents\Thesis\SP-Research\frontend"
npm install

# Step 2: Start development server
npm run dev

# Step 3: In another PowerShell window, start backend
cd "C:\Users\Admin\Documents\Thesis\SP-Research\backend"
python -m uvicorn app.main:app --reload

# Step 4: Open in browser
# Frontend: http://localhost:5173
# Backend: http://localhost:8000
# API Docs: http://localhost:8000/docs
```

---

## 🎯 What Happens After npm install

```
✅ All 408 errors disappear
✅ node_modules/ directory created (~400MB)
✅ package-lock.json generated
✅ 200+ npm packages installed
✅ Ready to run: npm run dev
```

---

## 📊 Installation Details

| Component | Download Size | Disk Space | Time |
|-----------|---------------|-----------|------|
| Node.js LTS | ~30 MB | ~150 MB | 1-2 min |
| npm packages | - | ~400 MB | 30-60 sec |
| **Total** | **~30 MB** | **~550 MB** | **2-3 min** |

---

## ✨ After Installation

You'll be able to:
- ✅ Run `npm install` without errors
- ✅ Run `npm run dev` to start frontend
- ✅ Run `npm run build` to create production build
- ✅ Run `npm run lint` for code quality
- ✅ Install any npm package: `npm install package-name`

---

## 🔗 Useful Links

- **Download Node.js**: https://nodejs.org/
- **npm Documentation**: https://docs.npmjs.com/
- **Node.js Documentation**: https://nodejs.org/en/docs/

---

## ⚡ Quick Start (After Node.js Installation)

```bash
# Navigate to frontend
cd frontend

# Install all dependencies (resolves all 408 errors!)
npm install

# Start development server
npm run dev

# Now open in browser:
# http://localhost:5173
```

---

## 📞 Still Need Help?

1. Check: [ERROR_ANALYSIS.md](ERROR_ANALYSIS.md) for error details
2. Check: [DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md) for all guides
3. Verify Python backend: `cd backend && python -m uvicorn app.main:app --reload`

---

**Status**: You're ready to go! Just install Node.js and run `npm install` 🚀

**Estimated time to fully working system**: 15-20 minutes total
