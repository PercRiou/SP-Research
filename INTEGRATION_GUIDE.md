# Frontend-Backend Integration Guide

## Overview

This guide covers how the React frontend integrates with the FastAPI backend, with special emphasis on **solver integration** and real-time scheduling.

---

## Table of Contents

1. [Architecture](#architecture)
2. [Frontend Setup](#frontend-setup)
3. [Backend API Communication](#backend-api-communication)
4. [Solver Integration](#solver-integration)
5. [State Management](#state-management)
6. [Deployment](#deployment)
7. [Troubleshooting](#troubleshooting)

---

## Architecture

### System Overview

```
┌─────────────────────────────────────────────────────────┐
│                    React Frontend                        │
│  (React 18, TypeScript, React Router, Zustand, Axios)   │
├─────────────────────────────────────────────────────────┤
│                    HTTP/REST API                         │
│              (CORS Enabled, Port 8000)                   │
├─────────────────────────────────────────────────────────┤
│               FastAPI Backend + Database                 │
│  (FastAPI, SQLAlchemy, MySQL 8.0+, Solver Integration)  │
└─────────────────────────────────────────────────────────┘
```

### Frontend Structure

```
frontend/
├── src/
│   ├── api/
│   │   ├── client.ts          # Axios instance with interceptors
│   │   ├── endpoints.ts        # All API endpoints grouped by module
│   │   └── types.ts            # TypeScript types for all entities
│   ├── pages/
│   │   ├── Dashboard.tsx       # Main dashboard
│   │   ├── Departments.tsx     # Master data CRUD
│   │   ├── Professors.tsx
│   │   ├── Rooms.tsx
│   │   ├── Courses.tsx
│   │   ├── Timeslots.tsx
│   │   ├── Curriculum.tsx
│   │   ├── Scheduler.tsx       # ⭐ SOLVER INTEGRATION
│   │   ├── Schedules.tsx       # View schedules & violations
│   │   └── ManualUpload.tsx    # CSV/Excel upload & validation
│   ├── components/
│   │   ├── Layout.tsx          # Main layout with sidebar
│   │   ├── SolverProgress.tsx  # Real-time solver status
│   │   ├── ScheduleGrid.tsx    # Schedule visualization
│   │   └── [other components]
│   ├── store/
│   │   └── index.ts            # Zustand stores for state
│   ├── App.tsx                 # Router setup
│   ├── main.tsx                # Entry point
│   └── index.css               # Tailwind CSS
├── vite.config.ts
├── tailwind.config.js
├── postcss.config.js
└── package.json
```

---

## Frontend Setup

### Step 1: Install Dependencies

```bash
cd frontend
npm install
```

**Dependencies Installed**:
- `react` & `react-dom` - UI library
- `react-router-dom` - Client-side routing
- `axios` - HTTP client
- `zustand` - State management
- `lucide-react` - Icon library
- `recharts` - Chart visualization
- `tailwindcss` - CSS framework

### Step 2: Configure Environment

Create `.env` file in `frontend/`:

```env
VITE_API_BASE_URL=http://localhost:8000/api
VITE_APP_NAME=Academic Scheduler
VITE_APP_VERSION=1.0.0
```

### Step 3: Start Development Server

```bash
npm run dev
```

Server starts at: `http://localhost:5173`

### Step 4: Build for Production

```bash
npm run build
```

Output: `frontend/dist/`

---

## Backend API Communication

### Axios Client Setup

**File**: `frontend/src/api/client.ts`

```typescript
// Configured with:
// - Base URL from environment
// - Auth token interceptors
// - Error handling
// - Request/response logging
```

### Example: Calling an API Endpoint

```typescript
// In a React component
import { departmentAPI } from '@/api/endpoints'
import { useEffect, useState } from 'react'

export function DepartmentList() {
  const [departments, setDepartments] = useState([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const loadDepartments = async () => {
      try {
        const response = await departmentAPI.list(0, 50)
        setDepartments(response.items)
      } catch (error) {
        console.error('Failed to load departments:', error)
      } finally {
        setLoading(false)
      }
    }
    loadDepartments()
  }, [])

  return (
    <div>
      {loading ? 'Loading...' : departments.map(dept => (
        <div key={dept.id}>{dept.department_name}</div>
      ))}
    </div>
  )
}
```

### API Endpoints Organization

**File**: `frontend/src/api/endpoints.ts`

All endpoints are grouped by module:

```typescript
// Departments
departmentAPI.list()
departmentAPI.get(id)
departmentAPI.create(payload)
departmentAPI.update(id, payload)
departmentAPI.delete(id)

// Professors
professorAPI.list()
professorAPI.get(id)
professorAPI.addTimeslotConstraint()
professorAPI.removeTimeslotConstraint()

// Rooms, Courses, Timeslots, Curriculum, Offerings...

// Scheduler (SOLVER)
schedulerAPI.triggerRun(academicYear, semester)
schedulerAPI.listRuns()
schedulerAPI.getRun(runId)
schedulerAPI.getSchedules(runId)
schedulerAPI.getStatistics(runId)

// Schedules
scheduleAPI.listAll()
scheduleAPI.getByProfessor(professorId)
scheduleAPI.getByRoom(roomId)
scheduleAPI.getViolations()

// Manual Upload
uploadAPI.upload(file)
uploadAPI.listUploads()
uploadAPI.getUploadDetails(uploadId)
```

---

## Solver Integration

### 🤖 How Solver Integration Works

#### Frontend Flow (React)

1. **User Triggers Solver**:
   ```
   Scheduler Page → Input Academic Year & Semester → Click "Trigger Solver"
   ```

2. **API Call**:
   ```typescript
   const newRun = await schedulerAPI.triggerRun(academicYear, semester)
   // Returns: SolverRun { id, status: 'pending', ... }
   ```

3. **Status Polling** (every 2 seconds):
   ```typescript
   useEffect(() => {
     if (currentRun?.status === 'running') {
       const interval = setInterval(() => {
         const updatedRun = await schedulerAPI.getRun(runId)
         setCurrentRun(updatedRun)
       }, 2000)
       return () => clearInterval(interval)
     }
   }, [currentRun])
   ```

4. **Results Display**:
   ```
   Status: "Completed"
   ├── Total Time: 12.34s
   ├── Total Violations: 2
   ├── Penalty Points: 15
   └── Compliance: ✓
   ```

#### Backend Flow (FastAPI + Solver)

1. **Receive Request** (`POST /api/scheduler/runs`):
   ```python
   academic_year: int
   semester: int
   ```

2. **Create Solver Run Record** (status='running'):
   ```python
   solver_run = SolverRun(
       academic_year=academic_year,
       semester=semester,
       status='running',
       started_at=datetime.now()
   )
   db.add(solver_run)
   db.commit()
   ```

3. **Load Data**:
   ```python
   offerings = db.query(CourseOffering).filter(...)
   rooms = db.query(Room).all()
   timeslots = db.query(Timeslot).all()
   # ... load all required entities
   ```

4. **Generate Solver Input** (ASP/ILP format):
   ```python
   solver_input = generate_solver_input(offerings, rooms, timeslots, constraints)
   # Outputs: ASP program or ILP model
   ```

5. **Execute Solver** (Clingo/ILP):
   ```python
   solver_output = execute_solver(solver_input, timeout=300)
   # Returns: schedules and violation info
   ```

6. **Parse Results**:
   ```python
   schedules = parse_solver_output(solver_output)
   violations = detect_violations(schedules)
   ```

7. **Store Results** in Database:
   ```python
   for schedule in schedules:
       db.add(GeneratedSchedule(...))
   for violation in violations:
       db.add(ScheduleViolation(...))
   
   solver_run.status = 'completed'
   solver_run.total_violations = len(violations)
   solver_run.solver_time_seconds = elapsed_time
   db.commit()
   ```

### Implementation Details

#### Backend: Solver Integration Functions

**File**: `backend/app/routers/scheduler.py`

Currently, the functions are **scaffolded** and need implementation:

```python
@router.post("/runs")
def trigger_solver_run(academic_year: int, semester: int, db: Session):
    # 1. Create solver run record
    solver_run = SolverRun(...)
    
    # 2. Load data
    offerings = db.query(CourseOffering)...
    
    # 3. Generate solver input
    solver_input = generate_solver_input(offerings, rooms, timeslots, ...)
    # TODO: IMPLEMENT
    
    # 4. Execute solver
    solver_output = execute_solver(solver_input)
    # TODO: IMPLEMENT (Clingo/ILP)
    
    # 5. Parse results
    schedules = parse_solver_output(solver_output)
    # TODO: IMPLEMENT
    
    # 6. Store results
    store_solver_results(db, solver_run, schedules, violations)
    
    return solver_run
```

#### Key Functions to Implement

```python
def generate_solver_input(
    offerings: List[CourseOffering],
    rooms: List[Room],
    timeslots: List[Timeslot],
    constraints: List[ViolationRule],
    curriculum: List[CurriculumVersion]
) -> str:
    """
    Generates ASP or ILP model input for solver.
    
    Returns:
        String representation of solver input program
    
    Example (ASP format):
    ```
    % Facts
    offering(1, cs101, prof1, 2024, 1).
    room(101, 30).
    timeslot(1, monday, "09:00", "10:30").
    
    % Constraints
    { schedule(O, R, T) } :- offering(O, _, _, _, _).
    :- schedule(O1, R, T), schedule(O2, R, T), O1 != O2.  % No double-booking
    
    % Optimization
    #minimize { V : violation(V) }.
    ```
    """
    pass


def execute_solver(solver_input: str, timeout: int = 300) -> str:
    """
    Executes solver (Clingo or ILP solver).
    
    Supports:
        - Clingo (Answer Set Programming): clingo command
        - CPLEX/Gurobi (Mixed Integer Programming): solver API
    
    Args:
        solver_input: ASP/ILP program as string
        timeout: Max execution time in seconds
    
    Returns:
        Solver output as string (answer sets or solution)
    
    Example:
    ```
    result = subprocess.run(
        ['clingo', '--outf=2'],  # JSON output
        input=solver_input,
        capture_output=True,
        text=True,
        timeout=timeout
    )
    return result.stdout
    ```
    """
    pass


def parse_solver_output(
    solver_output: str,
    db: Session
) -> List[Tuple[GeneratedSchedule, List[ScheduleViolation]]]:
    """
    Parses solver output and extracts schedules.
    
    Processes answer sets or solution to create:
        - GeneratedSchedule objects
        - ScheduleViolation records
    
    Args:
        solver_output: Raw solver output
        db: Database session
    
    Returns:
        List of (schedule, violations) tuples
    
    Example:
    ```
    # Extract from JSON answer set:
    # "schedule(1, 101, 5).schedule(2, 102, 7)."
    
    for line in solver_output.split('\\n'):
        if 'schedule(' in line:
            match = re.search(r'schedule\\((\\d+), (\\d+), (\\d+)\\)', line)
            if match:
                offering_id, room_id, timeslot_id = match.groups()
                schedules.append(GeneratedSchedule(...))
    ```
    """
    pass


def store_solver_results(
    db: Session,
    solver_run: SolverRun,
    schedules: List[GeneratedSchedule],
    violations: List[ScheduleViolation]
):
    """
    Stores parsed results in database.
    """
    for schedule in schedules:
        db.add(schedule)
    for violation in violations:
        db.add(violation)
    
    solver_run.status = 'completed'
    solver_run.total_violations = len(violations)
    solver_run.total_penalty_points = sum(v.penalty_points for v in violations)
    
    db.commit()
```

### Real-Time Updates

The frontend uses **polling** to check solver status:

```typescript
// frontend/src/pages/Scheduler.tsx
useEffect(() => {
  if (currentRun?.status === 'running') {
    const interval = setInterval(() => {
      loadRunDetails(currentRun.id)  // Poll every 2 seconds
    }, 2000)
    return () => clearInterval(interval)
  }
}, [currentRun])
```

**Alternative: WebSocket** (future enhancement):
```typescript
const socket = new WebSocket('ws://localhost:8000/ws/solver/runs/1')
socket.onmessage = (event) => {
  const update = JSON.parse(event.data)
  setCurrentRun(update)
}
```

---

## State Management

### Zustand Stores

**File**: `frontend/src/store/index.ts`

#### 1. Scheduler Store

```typescript
useSchedulerStore()
├── State
│   ├── runs: SolverRun[]
│   ├── currentRun: SolverRun | null
│   ├── schedules: GeneratedSchedule[]
│   ├── violations: ScheduleViolation[]
│   ├── isLoading: boolean
│   └── error: string | null
└── Actions
    ├── setRuns()
    ├── addRun()
    ├── updateRun()
    └── removeRun()
```

#### 2. Master Data Store

```typescript
useMasterDataStore()
├── State
│   ├── departments: Department[]
│   ├── professors: Professor[]
│   ├── rooms: Room[]
│   ├── courses: Course[]
│   └── [other entities]
└── Actions
    ├── setDepartments()
    ├── setProfessors()
    └── [setters for all entities]
```

#### 3. UI Store

```typescript
useUIStore()
├── State
│   ├── sidebarOpen: boolean
│   └── notifications: Notification[]
└── Actions
    ├── toggleSidebar()
    ├── addNotification()
    └── removeNotification()
```

### Usage Example

```typescript
import { useSchedulerStore } from '@/store'

export function Scheduler() {
  const { runs, currentRun, isLoading } = useSchedulerStore()
  
  return (
    <div>
      {runs.map(run => <div key={run.id}>{run.status}</div>)}
    </div>
  )
}
```

---

## Deployment

### Development

```bash
# Terminal 1: Backend
cd backend
python -m uvicorn app.main:app --reload

# Terminal 2: Frontend
cd frontend
npm run dev
```

Access: `http://localhost:5173`

### Production

#### 1. Backend

```bash
cd backend
pip install -r requirements.txt
gunicorn -w 4 -b 0.0.0.0:8000 app.main:app
```

#### 2. Frontend

```bash
cd frontend
npm run build
# Deploy dist/ to static file server (Nginx, Apache, etc)
```

#### 3. CORS Configuration (Critical!)

**Backend** (`backend/app/main.py`):

```python
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",      # Dev
        "https://yourdomain.com",      # Production
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

#### 4. Docker Deployment

Create `docker-compose.yml`:

```yaml
version: '3.8'

services:
  mysql:
    image: mysql:8.0
    environment:
      MYSQL_ROOT_PASSWORD: root
      MYSQL_DATABASE: scheduler_db
    volumes:
      - ./database/schema.sql:/docker-entrypoint-initdb.d/init.sql
    ports:
      - "3306:3306"

  backend:
    build: ./backend
    ports:
      - "8000:8000"
    environment:
      DB_USER: root
      DB_PASSWORD: root
      DB_HOST: mysql
      DB_NAME: scheduler_db
    depends_on:
      - mysql

  frontend:
    build: ./frontend
    ports:
      - "80:80"
    environment:
      VITE_API_BASE_URL: http://localhost:8000/api
    depends_on:
      - backend
```

Run: `docker-compose up`

---

## Troubleshooting

### 1. CORS Errors

**Error**:
```
Access to XMLHttpRequest blocked by CORS policy
```

**Solution**:
- Check backend CORS middleware is configured
- Verify `allow_origins` includes frontend URL
- Check browser console for actual origin being blocked

### 2. API Connection Fails

**Check**:
1. Backend is running: `curl http://localhost:8000/health`
2. Frontend environment: `echo $VITE_API_BASE_URL`
3. Network tab in browser DevTools for actual request URL

### 3. Solver Takes Too Long

**Solutions**:
1. Increase solver timeout: `schedulerAPI.triggerRun()` → adjust backend timeout
2. Check solver process is running: `ps aux | grep clingo`
3. Check system resources: CPU, memory, disk space

### 4. Schedules Not Saving

**Check**:
1. Database is writable: `mysql -u root -p scheduler_db`
2. Foreign key constraints: Verify all references exist
3. Backend logs: Check for constraint violation errors

### 5. State Not Updating

**Debug**:
```typescript
// In browser console
import { useSchedulerStore } from '@/store'
const store = useSchedulerStore()
console.log(store.runs)  // Check state
store.setRuns([...])     // Test setter
```

---

## Performance Tips

### 1. API Caching

```typescript
// frontend/src/api/cache.ts
const cache = new Map()

export async function getCachedData(key, fetcher) {
  if (cache.has(key)) return cache.get(key)
  const data = await fetcher()
  cache.set(key, data)
  return data
}
```

### 2. Pagination

Always use pagination for large datasets:

```typescript
// Load 50 items per page
const { items, total } = await departmentAPI.list(skip, 50)
```

### 3. Lazy Loading

```typescript
import { lazy, Suspense } from 'react'
const Scheduler = lazy(() => import('./pages/Scheduler'))

<Suspense fallback={<Loading />}>
  <Scheduler />
</Suspense>
```

### 4. Debouncing Requests

```typescript
import { useCallback, useRef } from 'react'

function SearchProfessors(query) {
  const timeoutRef = useRef()
  
  const search = useCallback((q) => {
    clearTimeout(timeoutRef.current)
    timeoutRef.current = setTimeout(() => {
      professorAPI.list(0, 50, { search: q })
    }, 300)
  }, [])
  
  return search
}
```

---

## Next Steps

1. **Implement Solver Functions** in `backend/app/routers/scheduler.py`
2. **Add Authentication** (JWT tokens)
3. **Enhance Real-Time** with WebSocket for instant updates
4. **Performance Optimization** for large datasets
5. **Advanced Visualization** (calendar view, conflict highlighting)

---

**Last Updated**: December 2024
**Status**: Frontend complete, Solver integration scaffolded, ready for implementation
