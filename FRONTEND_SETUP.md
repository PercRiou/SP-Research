# Frontend Setup Guide

## Quick Start (5 minutes)

### Prerequisites
- Node.js 16+ and npm
- Backend API running on `http://localhost:8000`
- MySQL database initialized

### Setup Steps

#### 1. Install Dependencies
```bash
cd frontend
npm install
```

#### 2. Configure Environment
```bash
cp .env.example .env
```

Edit `.env`:
```env
VITE_API_BASE_URL=http://localhost:8000/api
VITE_APP_NAME=Academic Scheduling System
VITE_APP_VERSION=1.0.0
```

#### 3. Start Development Server
```bash
npm run dev
```

Access: **`http://localhost:5173`**

#### 4. Stop Server
```bash
Ctrl+C
```

---

## Available Scripts

```bash
# Development with hot reload
npm run dev

# Type checking
npm run type-check

# Build for production
npm run build

# Preview production build
npm run preview

# Linting
npm run lint
```

---

## Project Structure

```
frontend/
├── src/
│   ├── api/                    # API integration
│   │   ├── client.ts          # Axios configuration
│   │   ├── endpoints.ts        # All API endpoints
│   │   └── types.ts            # TypeScript types
│   │
│   ├── pages/                  # Page components
│   │   ├── Dashboard.tsx
│   │   ├── Departments.tsx
│   │   ├── Professors.tsx
│   │   ├── Rooms.tsx
│   │   ├── Courses.tsx
│   │   ├── Timeslots.tsx
│   │   ├── Curriculum.tsx
│   │   ├── Scheduler.tsx       # ⭐ Solver integration
│   │   ├── Schedules.tsx
│   │   └── ManualUpload.tsx
│   │
│   ├── components/             # Reusable components
│   │   ├── Layout.tsx          # Main app layout
│   │   └── SolverProgress.tsx  # Solver status display
│   │
│   ├── store/                  # State management (Zustand)
│   │   └── index.ts
│   │
│   ├── App.tsx                 # Router setup
│   ├── main.tsx                # Entry point
│   └── index.css               # Global styles
│
├── .env.example                # Environment template
├── vite.config.ts              # Vite configuration
├── tailwind.config.js          # Tailwind CSS config
├── postcss.config.js           # PostCSS config
├── tsconfig.json               # TypeScript config
├── package.json                # Dependencies
└── index.html                  # HTML template
```

---

## Key Features

### 1. Dashboard
- Overview of system status
- Quick statistics
- Recent solver runs

### 2. Master Data Management
- **Departments**: Create, edit, delete departments
- **Professors**: Manage professors and timeslot constraints
- **Rooms**: Add rooms and assign to departments
- **Courses**: Define courses and timeslot requirements
- **Timeslots**: Define class meeting times
- **Curriculum**: Create curriculum versions

### 3. Automatic Scheduling (Solver)
- Trigger solver for academic year/semester
- Real-time progress monitoring
- View results and statistics
- History of previous runs

### 4. Schedule Management
- View schedules by professor/room/course
- See violations and penalty points
- Analyze compliance metrics

### 5. Manual Schedule Upload
- Upload CSV/Excel files
- Validate against constraints
- View violations and suggestions

---

## Page Navigation

| Page | Path | Purpose |
|------|------|---------|
| Dashboard | `/` | System overview |
| Departments | `/departments` | Manage departments |
| Professors | `/professors` | Manage professors |
| Rooms | `/rooms` | Manage rooms |
| Courses | `/courses` | Manage courses |
| Timeslots | `/timeslots` | Define timeslots |
| Curriculum | `/curriculum` | Manage curriculum |
| **Scheduler** | **/scheduler** | **Trigger & monitor solver** |
| Schedules | `/schedules` | View & analyze schedules |
| Manual Upload | `/manual-upload` | Upload & validate schedules |

---

## Development Workflow

### Adding a New Page

1. Create file in `src/pages/`:
```typescript
// src/pages/MyPage.tsx
import { useEffect, useState } from 'react'

export default function MyPage() {
  return (
    <div className="space-y-6">
      <div className="card">
        <h1 className="text-2xl font-bold mb-4">My Page</h1>
        {/* Content */}
      </div>
    </div>
  )
}
```

2. Add route in `src/App.tsx`:
```typescript
import MyPage from './pages/MyPage'

// In Router:
<Route path="my-page" element={<MyPage />} />
```

3. Add navigation link in `src/components/Layout.tsx`:
```typescript
<Link to="/my-page" className="block px-4 py-2 rounded hover:bg-gray-800">
  My Page
</Link>
```

### Adding API Calls

1. Add endpoint in `src/api/endpoints.ts`:
```typescript
export const myAPI = {
  list: async () => {
    const { data } = await axiosInstance.get('/my-endpoint')
    return data
  },
}
```

2. Use in component:
```typescript
import { myAPI } from '@/api/endpoints'

useEffect(() => {
  myAPI.list().then(setData)
}, [])
```

### Adding State

1. Add to Zustand store in `src/store/index.ts`:
```typescript
export interface MyStore {
  items: any[]
  setItems: (items: any[]) => void
}

export const useMyStore = create<MyStore>((set) => ({
  items: [],
  setItems: (items) => set({ items }),
}))
```

2. Use in component:
```typescript
const { items, setItems } = useMyStore()
```

---

## Styling

### CSS Classes

The app uses **Tailwind CSS**. Common utilities:

```typescript
// Layout
className="flex gap-4"          // Flexbox with gap
className="grid grid-cols-3"    // 3-column grid
className="w-full h-screen"     // Full width/height

// Spacing
className="p-4 m-2"             // Padding & margin
className="space-y-4"           // Vertical spacing

// Colors
className="bg-blue-500"         // Background
className="text-gray-700"       // Text color
className="border border-gray-300"  // Border

// Components
className="card"                // Custom card style
className="btn btn-primary"     // Custom button
className="badge badge-success" // Custom badge
```

### Custom Styles

Edit `src/index.css` for global styles:

```css
.card {
  background: white;
  border: 1px solid #e5e7eb;
  border-radius: 0.5rem;
  padding: 1.5rem;
}

.btn {
  padding: 0.5rem 1rem;
  border: none;
  border-radius: 0.375rem;
  cursor: pointer;
  transition: all 0.2s;
}
```

---

## Common Tasks

### Displaying a List of Items

```typescript
const [items, setItems] = useState([])

useEffect(() => {
  myAPI.list().then(response => setItems(response.items))
}, [])

return (
  <table className="w-full">
    <thead>
      <tr>
        <th>Name</th>
        <th>Email</th>
      </tr>
    </thead>
    <tbody>
      {items.map(item => (
        <tr key={item.id}>
          <td>{item.name}</td>
          <td>{item.email}</td>
        </tr>
      ))}
    </tbody>
  </table>
)
```

### Creating a Form

```typescript
const [formData, setFormData] = useState({ name: '', email: '' })

const handleSubmit = async (e) => {
  e.preventDefault()
  await myAPI.create(formData)
  setFormData({ name: '', email: '' })
}

return (
  <form onSubmit={handleSubmit}>
    <input
      name="name"
      value={formData.name}
      onChange={(e) => setFormData({...formData, name: e.target.value})}
      placeholder="Name"
    />
    <input
      name="email"
      value={formData.email}
      onChange={(e) => setFormData({...formData, email: e.target.value})}
      placeholder="Email"
    />
    <button type="submit">Create</button>
  </form>
)
```

### Error Handling

```typescript
const { addNotification } = useUIStore()

try {
  await myAPI.create(data)
  addNotification('success', 'Created successfully')
} catch (error) {
  const message = error.response?.data?.detail || 'Operation failed'
  addNotification('error', message)
}
```

### Loading State

```typescript
const [isLoading, setIsLoading] = useState(false)

const handleClick = async () => {
  setIsLoading(true)
  try {
    await myAPI.doSomething()
  } finally {
    setIsLoading(false)
  }
}

return (
  <button disabled={isLoading}>
    {isLoading ? 'Loading...' : 'Click Me'}
  </button>
)
```

---

## Troubleshooting

### Issue: "Cannot find module 'react'"

**Cause**: Dependencies not installed

**Fix**:
```bash
cd frontend
npm install
npm run dev
```

### Issue: "VITE_API_BASE_URL is undefined"

**Cause**: `.env` file missing or not sourced

**Fix**:
```bash
cp .env.example .env
# Restart dev server
```

### Issue: "Failed to fetch from API"

**Cause**: Backend not running or CORS misconfigured

**Check**:
1. Backend running: `curl http://localhost:8000/health`
2. CORS configured in backend (check `app/main.py`)
3. Correct API URL in `.env`

### Issue: Changes not reflecting

**Cause**: Browser cache or hot reload not triggered

**Fix**:
1. Hard refresh: `Ctrl+Shift+R` (Windows) or `Cmd+Shift+R` (Mac)
2. Clear browser cache
3. Restart dev server

---

## Deployment

### Build

```bash
npm run build
```

Output: `dist/` folder

### Deploy to Vercel

```bash
npm i -g vercel
vercel
```

### Deploy to Netlify

```bash
npm i -g netlify-cli
netlify deploy --prod --dir dist
```

### Deploy to Static Server (Nginx)

```bash
npm run build
# Copy dist/ to /var/www/html or nginx root
```

Configure Nginx for SPA:

```nginx
server {
  listen 80;
  server_name yourdomain.com;
  
  root /var/www/html/dist;
  
  location / {
    try_files $uri $uri/ /index.html;
  }
  
  location /api {
    proxy_pass http://localhost:8000;
  }
}
```

---

## Environment Variables

### Available Variables

```env
# API Configuration
VITE_API_BASE_URL=http://localhost:8000/api

# App Metadata
VITE_APP_NAME=Academic Scheduling System
VITE_APP_VERSION=1.0.0

# Feature Flags
VITE_ENABLE_SOLVER=true
VITE_ENABLE_MANUAL_UPLOAD=true
```

### Using in Code

```typescript
const apiUrl = import.meta.env.VITE_API_BASE_URL
const appName = import.meta.env.VITE_APP_NAME

if (import.meta.env.VITE_ENABLE_SOLVER) {
  // Show solver features
}
```

---

## Performance Optimization

### Code Splitting

```typescript
import { lazy } from 'react'

const Scheduler = lazy(() => import('./pages/Scheduler'))
```

### Image Optimization

Use optimized image formats (WebP, AVIF):

```typescript
<picture>
  <source srcSet="image.webp" type="image/webp" />
  <img src="image.png" alt="description" />
</picture>
```

### Bundle Analysis

```bash
npm install -D vite-plugin-visualizer
```

Then in `vite.config.ts`:

```typescript
import { visualizer } from 'vite-plugin-visualizer'

export default {
  plugins: [visualizer()],
}
```

---

## Resources

- [React Documentation](https://react.dev)
- [Vite Guide](https://vitejs.dev)
- [Tailwind CSS](https://tailwindcss.com)
- [Zustand](https://github.com/pmndrs/zustand)
- [Axios](https://axios-http.com)
- [React Router](https://reactrouter.com)

---

**Status**: ✅ Production Ready
**Last Updated**: December 2024
