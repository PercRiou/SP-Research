# ⚡ Quick Reference: Node.js Installation

## 🎯 Your Goal
Install Node.js so you can run `npm install` and fix all 408 errors

## 📍 Current Status
```
❌ Node.js: NOT installed
❌ npm: NOT installed
⏳ Frontend: Cannot start (waiting for npm)
```

## 🚀 Installation (Pick ONE Method)

### Method 1️⃣ - Download (Easiest)
```
1. Visit: https://nodejs.org/
2. Click "LTS" button
3. Run the .msi installer
4. Click "Next" → "Install" → "Finish"
5. Restart PowerShell completely
6. Verify: node --version
```

### Method 2️⃣ - Windows 11 (Fastest)
```powershell
winget install OpenJS.NodeJS -e
```

### Method 3️⃣ - Chocolatey
```powershell
choco install nodejs -y
```

## ✅ Verify It Worked

```powershell
node --version    # Should show v20.x.x
npm --version     # Should show 10.x.x
```

## 📝 Next: Install Frontend Dependencies

Once Node.js is installed:

```powershell
cd "C:\Users\Admin\Documents\Thesis\SP-Research\frontend"
npm install
```

This will:
- ✅ Download 200+ packages
- ✅ Fix all 408 errors
- ✅ Create node_modules folder
- ✅ Ready for development

## 🚀 Then Start Development

```powershell
npm run dev
```

Opens frontend at: http://localhost:5173

## 🆘 Troubleshooting

| Problem | Solution |
|---------|----------|
| "node not found" | Close ALL PowerShell, open NEW one |
| Installer stuck | Restart computer and try again |
| Port in use | Use: `npm run dev -- --port 5174` |

## 📚 Full Guide

See: [INSTALL_NODEJS.md](INSTALL_NODEJS.md)

---

**Time to complete**: 15 minutes  
**Result**: Fully working React frontend + all errors fixed ✅
