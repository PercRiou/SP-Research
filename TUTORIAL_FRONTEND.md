# Frontend Development Tutorial (React/TypeScript)

A comprehensive step-by-step guide to building the scheduling system frontend from scratch.

**Developer Role:** Dev B — Frontend Developer
**Prerequisites:** Node.js 18+, npm 9+, Backend API must be running

---

## Table of Contents

1. [Prerequisites and Order of Work](#1-prerequisites-and-order-of-work)
2. [Project Setup](#2-project-setup)
3. [Dependencies Installation](#3-dependencies-installation)
4. [Project Structure](#4-project-structure)
5. [API Layer Setup](#5-api-layer-setup)
6. [State Management](#6-state-management)
7. [Components](#7-components)
8. [CRUD Pages](#8-crud-pages)
9. [Scheduler Page](#9-scheduler-page)
10. [Testing and Verification](#10-testing-and-verification)

---

## 1. Prerequisites and Order of Work

### 1.1 Who Does What First

Before starting frontend development, the following must be completed by **Dev A (Backend)**:

| Step | Developer | Task | Status Required |
|------|-----------|------|-----------------|
| 1 | Dev A | Database schema applied | ✅ Complete |
| 2 | Dev A | Basic seed data created | ✅ Complete |
| 3 | Dev A | CRUD endpoints operational | ✅ Complete |
| 4 | Dev A | Backend running on port 8000 | ✅ Running |

### 1.2 Frontend Developer's Build Order

Follow this **exact sequence** to build the frontend:

```
Step 1: Project Initialization
    │
    ├── 1.1 Create Vite React TypeScript project
    ├── 1.2 Install all dependencies
    └── 1.3 Configure Tailwind CSS
    │
Step 2: Core Infrastructure
    │
    ├── 2.1 Set up Axios client (api/client.ts)
    ├── 2.2 Define TypeScript types (api/types.ts)
    └── 2.3 Create API endpoints wrapper (api/endpoints.ts)
    │
Step 3: State Management
    │
    └── 3.1 Create Zustand stores (store/index.ts)
    │
Step 4: Layout Components
    │
    ├── 4.1 Create Layout.tsx (sidebar navigation)
    ├── 4.2 Create Toast.tsx (notifications)
    └── 4.3 Set up React Router in App.tsx
    │
Step 5: CRUD Pages (Build in Order)
    │
    ├── 5.1 Dashboard.tsx
    ├── 5.2 Departments.tsx
    ├── 5.3 Professors.tsx
    ├── 5.4 Rooms.tsx
    ├── 5.5 Timeslots.tsx
    ├── 5.6 Courses.tsx
    ├── 5.7 CourseOfferings.tsx
    ├── 5.8 Custodians.tsx
    └── 5.9 ViolationRules.tsx
    │
Step 6: Scheduler Features
    │
    ├── 6.1 Scheduler.tsx (run solvers, view status)
    ├── 6.2 Schedules.tsx (view generated schedules)
    └── 6.3 ManualUpload.tsx (upload validation)
    │
Step 7: Constraint Pages
    │
    ├── 7.1 ProfessorTimeslots.tsx
    └── 7.2 CourseTimeslots.tsx
```

---

## 2. Project Setup

### 2.1 Create the Project

**Step 1:** Open a terminal in your project root directory.

**Step 2:** Run the Vite scaffolding command:

```powershell
# Navigate to project root
cd C:\Users\xzani\OneDrive\Documents\Thesis\SP-Research

# Create React TypeScript project using Vite
npm create vite@latest frontend -- --template react-ts

# Navigate into the frontend directory
cd frontend
```

**Step 3:** Verify the basic structure was created:

```
frontend/
├── src/
│   ├── App.tsx
│   ├── main.tsx
│   └── ...
├── index.html
├── package.json
├── tsconfig.json
└── vite.config.ts
```

### 2.2 Environment Configuration

**Step 1:** Create the environment file:

```powershell
# In frontend directory
New-Item -Path ".env" -ItemType File
```

**Step 2:** Add the backend API URL:

```env
# .env
VITE_API_BASE_URL=http://localhost:8000/api
```

**Step 3:** Create `.env.example` for documentation:

```env
# .env.example
VITE_API_BASE_URL=http://localhost:8000/api
```

---

## 3. Dependencies Installation

### 3.1 Install All Required Packages

**Step 1:** Install core dependencies:

```powershell
cd frontend
npm install react-router-dom axios zustand
```

**Step 2:** Install Tailwind CSS and PostCSS:

```powershell
npm install -D tailwindcss postcss autoprefixer
npx tailwindcss init -p
```

**Step 3:** Install additional UI dependencies:

```powershell
npm install lucide-react @tanstack/react-table
```

### 3.2 Full package.json Dependencies

Your `package.json` should include these dependencies:

```json
{
  "name": "frontend",
  "private": true,
  "version": "0.0.0",
  "type": "module",
  "scripts": {
    "dev": "vite",
    "build": "tsc && vite build",
    "preview": "vite preview"
  },
  "dependencies": {
    "axios": "^1.6.2",
    "lucide-react": "^0.294.0",
    "react": "^18.2.0",
    "react-dom": "^18.2.0",
    "react-router-dom": "^6.21.0",
    "zustand": "^4.4.7"
  },
  "devDependencies": {
    "@types/react": "^18.2.43",
    "@types/react-dom": "^18.2.17",
    "@vitejs/plugin-react": "^4.2.1",
    "autoprefixer": "^10.4.16",
    "postcss": "^8.4.32",
    "tailwindcss": "^3.3.6",
    "typescript": "^5.2.2",
    "vite": "^5.0.8"
  },
  "overrides": {
    "esbuild": ">=0.21.0"
  }
}
```

**Step 4:** Install all dependencies:

```powershell
npm install
```

### 3.3 Configure Tailwind CSS

**Step 1:** Update `tailwind.config.js`:

```javascript
/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {},
  },
  plugins: [],
}
```

**Step 2:** Update `src/index.css`:

```css
@tailwind base;
@tailwind components;
@tailwind utilities;

/* Custom global styles */
body {
  @apply bg-gray-50 text-gray-900;
}

/* Custom button styles */
.btn-primary {
  @apply px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 
         transition-colors duration-200 font-medium;
}

.btn-secondary {
  @apply px-4 py-2 bg-gray-200 text-gray-700 rounded-lg hover:bg-gray-300 
         transition-colors duration-200 font-medium;
}

.btn-danger {
  @apply px-4 py-2 bg-red-600 text-white rounded-lg hover:bg-red-700 
         transition-colors duration-200 font-medium;
}

/* Table styles */
.table-container {
  @apply overflow-x-auto rounded-lg border border-gray-200 shadow-sm;
}

/* Card styles */
.card {
  @apply bg-white rounded-lg shadow-sm border border-gray-200 p-6;
}

/* Form input styles */
.form-input {
  @apply w-full px-3 py-2 border border-gray-300 rounded-lg 
         focus:ring-2 focus:ring-blue-500 focus:border-transparent;
}

.form-label {
  @apply block text-sm font-medium text-gray-700 mb-1;
}
```

---

## 4. Project Structure

### 4.1 Create the Directory Structure

**Step 1:** Create all required directories:

```powershell
cd frontend/src

# Create directories
New-Item -ItemType Directory -Path "api"
New-Item -ItemType Directory -Path "components"
New-Item -ItemType Directory -Path "pages"
New-Item -ItemType Directory -Path "store"
New-Item -ItemType Directory -Path "hooks"
New-Item -ItemType Directory -Path "utils"
```

### 4.2 Final Directory Structure

```
frontend/
├── src/
│   ├── api/
│   │   ├── client.ts          # Axios instance configuration
│   │   ├── endpoints.ts       # API wrapper functions
│   │   └── types.ts           # TypeScript interface definitions
│   ├── components/
│   │   ├── Layout.tsx         # Main layout with sidebar
│   │   ├── Toast.tsx          # Toast notification component
│   │   ├── DataTable.tsx      # Reusable data table
│   │   ├── FormModal.tsx      # Reusable form modal
│   │   └── ConfirmDialog.tsx  # Confirmation dialog
│   ├── pages/
│   │   ├── Dashboard.tsx
│   │   ├── Departments.tsx
│   │   ├── Professors.tsx
│   │   ├── Rooms.tsx
│   │   ├── Courses.tsx
│   │   ├── CourseOfferings.tsx
│   │   ├── Timeslots.tsx
│   │   ├── Scheduler.tsx
│   │   ├── Schedules.tsx
│   │   ├── ManualUpload.tsx
│   │   ├── Custodians.tsx
│   │   ├── ViolationRules.tsx
│   │   ├── ProfessorTimeslots.tsx
│   │   └── CourseTimeslots.tsx
│   ├── store/
│   │   └── index.ts           # Zustand state stores
│   ├── hooks/
│   │   └── useAsync.ts        # Custom async hook
│   ├── utils/
│   │   └── formatters.ts      # Utility functions
│   ├── App.tsx                # Main app with routing
│   ├── main.tsx               # React entry point
│   └── index.css              # Global styles
├── index.html
├── package.json
├── tailwind.config.js
├── postcss.config.js
├── tsconfig.json
└── vite.config.ts
```

---

## 5. API Layer Setup

### 5.1 Create Type Definitions (types.ts)

**File:** `src/api/types.ts`

**Step 1:** Create the file and add all interface definitions:

```typescript
// ============================================================================
// Entity Types
// ============================================================================

export interface Department {
  id: string
  department_code: string
  department_name: string
  head_professor_id?: number
  created_at?: string
  updated_at?: string
}

export interface Professor {
  id: number
  professor_name: string
  department_id: string
  min_teaching_units?: number
  max_teaching_units?: number
  created_at?: string
  updated_at?: string
}

export interface Room {
  id: number
  room_code: string
  room_name?: string
  capacity: number
  is_lab: boolean
  custodian_id?: number
  created_at?: string
  updated_at?: string
}

export interface Timeslot {
  id: number
  day_of_week: string
  start_time: string
  end_time: string
  duration_hours: number
  is_blocked: boolean
  created_at?: string
  updated_at?: string
}

export interface Course {
  id: number
  course_code: string
  course_name: string
  year_level: number
  is_lab: boolean
  units?: number
  lecture_hours: number
  lab_hours: number
  description?: string
  created_at?: string
  updated_at?: string
}

export interface Curriculum {
  id: number
  curriculum_name: string
  department_id: string
  version_year: number
  active_from?: string
  active_until?: string
  created_at?: string
  updated_at?: string
}

export interface CourseOffering {
  offering_id: number
  course_id: number
  professor_id?: number
  is_professor_locked: boolean
  locked_lecture_room_id?: number
  locked_lecture_timeslot_id?: number
  locked_lab_room_id?: number
  locked_lab_timeslot_id?: number
  lecture_pattern?: string
  lab_pattern?: string
  curriculum_version_id: number
  curriculum_note?: string
  academic_year: number
  semester: number
  section_id: string
  expected_student_count?: number
  notes?: string
  created_at?: string
  updated_at?: string
}

export interface Custodian {
  id: number
  employee_id: string
  first_name: string
  last_name: string
  email?: string
  department_id?: string
  work_start_time: string
  work_end_time: string
  max_daily_hours: number
  notes?: string
  created_at?: string
  updated_at?: string
}

export interface ViolationRule {
  id: number
  rule_code: string
  rule_name: string
  constraint_type: 'hard' | 'soft'
  penalty_points: number
  description?: string
  created_at?: string
  updated_at?: string
}

// ============================================================================
// Scheduler Types
// ============================================================================

export interface SolverRun {
  id: number
  academic_year: number
  semester: number
  solver_type: 'lp' | 'asp'
  status: 'pending' | 'running' | 'completed' | 'failed'
  error_message?: string
  solver_time_seconds?: number
  total_violations: number
  total_penalty_points: number
  run_timestamp?: string
  created_at?: string
  updated_at?: string
}

export interface GeneratedSchedule {
  schedule_id: number
  offering_id: number
  room_id: number
  day_of_week: string
  start_time: string
  end_time: string
  timeslot_id?: number
  meeting_type: 'lecture' | 'lab'
  meeting_pattern?: string
  meeting_instance: number
  schedule_source: 'automated' | 'manual'
  soft_violation_count: number
  solver_run_id?: number
  upload_id?: number
  created_at?: string
  updated_at?: string
}

export interface ScheduleViolation {
  violation_id: number
  schedule_id: number
  rule_id: number
  rule_code?: string
  rule_name?: string
  constraint_type?: 'hard' | 'soft'
  violation_details?: string
  detected_at?: string
  created_at?: string
}

// ============================================================================
// Constraint Types
// ============================================================================

export interface ProfessorTimeslotConstraint {
  id: number
  professor_id: number
  timeslot_id: number
  constraint_type: 'fixed' | 'preferred' | 'forbidden'
  notes?: string
  created_at?: string
}

export interface CourseTimeslotRequirement {
  id: number
  course_id: number
  timeslot_id: number
  meeting_type: 'lecture' | 'lab' | 'seminar' | 'tutorial'
  is_required: boolean
  created_at?: string
}
```

### 5.2 Create Axios Client (client.ts)

**File:** `src/api/client.ts`

**Step 1:** Create the configured Axios instance:

```typescript
import axios from 'axios'

// Get base URL from environment variable
const baseURL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api'

// Create axios instance with default configuration
const axiosInstance = axios.create({
  baseURL,
  timeout: 30000, // 30 second timeout
  headers: {
    'Content-Type': 'application/json',
  },
})

// Request interceptor for logging and auth
axiosInstance.interceptors.request.use(
  (config) => {
    // Log requests in development
    if (import.meta.env.DEV) {
      console.log(`[API] ${config.method?.toUpperCase()} ${config.url}`, config.params || '')
    }
    return config
  },
  (error) => {
    return Promise.reject(error)
  }
)

// Response interceptor for error handling
axiosInstance.interceptors.response.use(
  (response) => {
    return response
  },
  (error) => {
    // Log errors
    if (import.meta.env.DEV) {
      console.error('[API Error]', error.response?.status, error.message)
    }
    
    // Extract error message from response
    const message = error.response?.data?.detail || error.message || 'An error occurred'
    
    return Promise.reject(new Error(message))
  }
)

export default axiosInstance
```

### 5.3 Create API Endpoints (endpoints.ts)

**File:** `src/api/endpoints.ts`

**Step 1:** Create the API wrapper with all endpoint functions. This is a large file - implement section by section:

**Section 1: Departments API**

```typescript
import axiosInstance from './client'
import { Department, Professor, Room, Course, Timeslot, Curriculum, CourseOffering, ViolationRule, Custodian, SolverRun, GeneratedSchedule, ScheduleViolation } from './types'

// ============================================================================
// Departments
// ============================================================================
export const departmentAPI = {
  list: async (skip = 0, limit = 100): Promise<Department[]> => {
    const { data } = await axiosInstance.get('/departments', { params: { skip, limit } })
    return (data || []).map((d: any) => ({
      id: d.department_id,
      department_code: d.department_code,
      department_name: d.department_name,
      created_at: d.created_at,
      updated_at: d.updated_at,
    }))
  },
  
  get: async (id: string): Promise<Department> => {
    const { data } = await axiosInstance.get(`/departments/${id}`)
    return {
      id: data.department_id,
      department_code: data.department_code,
      department_name: data.department_name,
      created_at: data.created_at,
      updated_at: data.updated_at,
    }
  },
  
  create: async (payload: Partial<Department>): Promise<Department> => {
    const backendPayload = {
      department_code: payload.department_code,
      department_name: payload.department_name,
    }
    const { data } = await axiosInstance.post('/departments', backendPayload)
    return {
      id: data.department_id,
      department_code: data.department_code,
      department_name: data.department_name,
      created_at: data.created_at,
      updated_at: data.updated_at,
    }
  },
  
  update: async (id: string, payload: Partial<Department>): Promise<Department> => {
    const backendPayload = {
      department_name: payload.department_name,
    }
    const { data } = await axiosInstance.put(`/departments/${id}`, backendPayload)
    return {
      id: data.department_id,
      department_code: data.department_code,
      department_name: data.department_name,
      created_at: data.created_at,
      updated_at: data.updated_at,
    }
  },
  
  delete: async (id: string): Promise<void> => {
    await axiosInstance.delete(`/departments/${id}`)
  },
  
  getProfessors: async (id: string): Promise<Professor[]> => {
    const { data } = await axiosInstance.get(`/departments/${id}/professors`)
    return data
  },
  
  getCourses: async (id: string): Promise<Course[]> => {
    const { data } = await axiosInstance.get(`/departments/${id}/courses`)
    return data
  },
}
```

**Section 2: Scheduler API (Critical for solver integration)**

```typescript
// ============================================================================
// Scheduler (Solver)
// ============================================================================
export const schedulerAPI = {
  // Trigger a new solver run
  triggerRun: async (
    academicYear: number,
    semester: number,
    solverType: 'lp' | 'asp',
    timeLimitSeconds: number = 300
  ): Promise<SolverRun> => {
    const { data } = await axiosInstance.post('/scheduler/runs', null, {
      params: {
        academic_year: academicYear,
        semester: semester,
        solver_type: solverType,
        time_limit_seconds: timeLimitSeconds,
      },
    })
    return {
      id: data.solver_run_id,
      academic_year: data.academic_year,
      semester: data.semester,
      solver_type: data.solver_type,
      status: data.status,
      error_message: data.error_message,
      solver_time_seconds: data.solver_time_seconds,
      total_violations: data.total_violations || 0,
      total_penalty_points: data.total_penalty_points || 0,
      run_timestamp: data.run_timestamp,
      created_at: data.created_at,
      updated_at: data.updated_at,
    }
  },
  
  // List all solver runs
  listRuns: async (skip = 0, limit = 50): Promise<SolverRun[]> => {
    const { data } = await axiosInstance.get('/scheduler/runs', { params: { skip, limit } })
    return (data || []).map((r: any) => ({
      id: r.solver_run_id,
      academic_year: r.academic_year,
      semester: r.semester,
      solver_type: r.solver_type,
      status: r.status,
      error_message: r.error_message,
      solver_time_seconds: r.solver_time_seconds,
      total_violations: r.total_violations || 0,
      total_penalty_points: r.total_penalty_points || 0,
      run_timestamp: r.run_timestamp,
      created_at: r.created_at,
      updated_at: r.updated_at,
    }))
  },
  
  // Get a specific solver run
  getRun: async (runId: number): Promise<SolverRun> => {
    const { data } = await axiosInstance.get(`/scheduler/runs/${runId}`)
    return {
      id: data.solver_run_id,
      academic_year: data.academic_year,
      semester: data.semester,
      solver_type: data.solver_type,
      status: data.status,
      error_message: data.error_message,
      solver_time_seconds: data.solver_time_seconds,
      total_violations: data.total_violations || 0,
      total_penalty_points: data.total_penalty_points || 0,
      run_timestamp: data.run_timestamp,
      created_at: data.created_at,
      updated_at: data.updated_at,
    }
  },
  
  // Get schedules for a specific run
  getSchedules: async (runId: number): Promise<GeneratedSchedule[]> => {
    const { data } = await axiosInstance.get(`/scheduler/runs/${runId}/schedules`)
    return (data || []).map((s: any) => ({
      schedule_id: s.schedule_id,
      offering_id: s.offering_id,
      room_id: s.room_id,
      day_of_week: s.day_of_week,
      start_time: s.start_time,
      end_time: s.end_time,
      timeslot_id: s.timeslot_id,
      meeting_type: s.meeting_type,
      meeting_pattern: s.meeting_pattern,
      meeting_instance: s.meeting_instance,
      schedule_source: s.schedule_source,
      soft_violation_count: s.soft_violation_count || 0,
      solver_run_id: s.solver_run_id,
      upload_id: s.upload_id,
      created_at: s.created_at,
      updated_at: s.updated_at,
    }))
  },
  
  // Get violations for a specific run
  getViolations: async (runId: number): Promise<ScheduleViolation[]> => {
    const { data } = await axiosInstance.get(`/scheduler/runs/${runId}/violations`)
    return (data || []).map((v: any) => ({
      violation_id: v.violation_id,
      schedule_id: v.schedule_id,
      rule_id: v.rule_id,
      rule_code: v.rule_code,
      rule_name: v.rule_name,
      constraint_type: v.constraint_type,
      violation_details: v.violation_details,
      detected_at: v.detected_at,
      created_at: v.created_at,
    }))
  },
  
  // Cancel a running solver
  cancelRun: async (runId: number): Promise<void> => {
    await axiosInstance.post(`/scheduler/runs/${runId}/cancel`)
  },
  
  // Delete a solver run and its schedules
  deleteRun: async (runId: number): Promise<void> => {
    await axiosInstance.delete(`/scheduler/runs/${runId}`)
  },
}
```

---

## 6. State Management

### 6.1 Create Zustand Stores (store/index.ts)

**File:** `src/store/index.ts`

**Step 1:** Create state stores for the application:

```typescript
import { create } from 'zustand'
import { SolverRun, GeneratedSchedule, ScheduleViolation } from '../api/types'

// ============================================================================
// UI Store - Sidebar, Toasts, Loading States
// ============================================================================
interface Toast {
  id: string
  type: 'success' | 'error' | 'warning' | 'info'
  message: string
}

interface UIStore {
  sidebarOpen: boolean
  toggleSidebar: () => void
  setSidebarOpen: (open: boolean) => void
  
  toasts: Toast[]
  addToast: (type: Toast['type'], message: string) => void
  removeToast: (id: string) => void
}

export const useUIStore = create<UIStore>((set) => ({
  sidebarOpen: true,
  toggleSidebar: () => set((state) => ({ sidebarOpen: !state.sidebarOpen })),
  setSidebarOpen: (open) => set({ sidebarOpen: open }),
  
  toasts: [],
  addToast: (type, message) => {
    const id = Date.now().toString()
    set((state) => ({
      toasts: [...state.toasts, { id, type, message }],
    }))
    // Auto-remove after 5 seconds
    setTimeout(() => {
      set((state) => ({
        toasts: state.toasts.filter((t) => t.id !== id),
      }))
    }, 5000)
  },
  removeToast: (id) =>
    set((state) => ({
      toasts: state.toasts.filter((t) => t.id !== id),
    })),
}))

// ============================================================================
// Scheduler Store - Solver Runs, Schedules, Violations
// ============================================================================
interface SchedulerStore {
  runs: SolverRun[]
  currentRun: SolverRun | null
  schedules: GeneratedSchedule[]
  violations: ScheduleViolation[]
  isPolling: boolean
  
  setRuns: (runs: SolverRun[]) => void
  setCurrentRun: (run: SolverRun | null) => void
  updateRun: (run: SolverRun) => void
  setSchedules: (schedules: GeneratedSchedule[]) => void
  setViolations: (violations: ScheduleViolation[]) => void
  setIsPolling: (polling: boolean) => void
  clearSchedulerData: () => void
}

export const useSchedulerStore = create<SchedulerStore>((set) => ({
  runs: [],
  currentRun: null,
  schedules: [],
  violations: [],
  isPolling: false,
  
  setRuns: (runs) => set({ runs }),
  setCurrentRun: (run) => set({ currentRun: run }),
  updateRun: (run) =>
    set((state) => ({
      runs: state.runs.map((r) => (r.id === run.id ? run : r)),
      currentRun: state.currentRun?.id === run.id ? run : state.currentRun,
    })),
  setSchedules: (schedules) => set({ schedules }),
  setViolations: (violations) => set({ violations }),
  setIsPolling: (polling) => set({ isPolling: polling }),
  clearSchedulerData: () =>
    set({
      runs: [],
      currentRun: null,
      schedules: [],
      violations: [],
      isPolling: false,
    }),
}))
```

---

## 7. Components

### 7.1 Layout Component

**File:** `src/components/Layout.tsx`

**Step 1:** Create the main layout with sidebar navigation:

```typescript
import { Outlet, Link, useLocation } from 'react-router-dom'
import {
  LayoutDashboard,
  Building2,
  Users,
  DoorOpen,
  Clock,
  BookOpen,
  Calendar,
  CalendarDays,
  Upload,
  ShieldAlert,
  UserCog,
  Timer,
  Menu,
} from 'lucide-react'
import { useUIStore } from '../store'

const navItems = [
  { path: '/', label: 'Dashboard', icon: LayoutDashboard },
  { path: '/departments', label: 'Departments', icon: Building2 },
  { path: '/professors', label: 'Professors', icon: Users },
  { path: '/rooms', label: 'Rooms', icon: DoorOpen },
  { path: '/timeslots', label: 'Timeslots', icon: Clock },
  { path: '/courses', label: 'Courses', icon: BookOpen },
  { path: '/offerings', label: 'Course Offerings', icon: Calendar },
  { path: '/scheduler', label: 'Scheduler', icon: CalendarDays },
  { path: '/schedules', label: 'View Schedules', icon: CalendarDays },
  { path: '/manual-upload', label: 'Manual Upload', icon: Upload },
  { path: '/custodians', label: 'Custodians', icon: UserCog },
  { path: '/violation-rules', label: 'Violation Rules', icon: ShieldAlert },
  { path: '/professor-timeslots', label: 'Professor Constraints', icon: Timer },
  { path: '/course-timeslots', label: 'Course Constraints', icon: Timer },
]

export default function Layout() {
  const location = useLocation()
  const { sidebarOpen, toggleSidebar } = useUIStore()

  return (
    <div className="flex h-screen bg-gray-50">
      {/* Sidebar */}
      <aside
        className={`${
          sidebarOpen ? 'w-64' : 'w-20'
        } bg-white border-r border-gray-200 transition-all duration-300 flex flex-col`}
      >
        {/* Logo */}
        <div className="h-16 flex items-center justify-between px-4 border-b border-gray-200">
          {sidebarOpen && (
            <h1 className="text-xl font-bold text-blue-600">Scheduler</h1>
          )}
          <button
            onClick={toggleSidebar}
            className="p-2 rounded-lg hover:bg-gray-100"
          >
            <Menu className="w-5 h-5 text-gray-600" />
          </button>
        </div>

        {/* Navigation */}
        <nav className="flex-1 overflow-y-auto py-4">
          {navItems.map((item) => {
            const Icon = item.icon
            const isActive = location.pathname === item.path
            
            return (
              <Link
                key={item.path}
                to={item.path}
                className={`flex items-center px-4 py-3 mx-2 rounded-lg transition-colors ${
                  isActive
                    ? 'bg-blue-50 text-blue-600'
                    : 'text-gray-600 hover:bg-gray-100'
                }`}
              >
                <Icon className="w-5 h-5 flex-shrink-0" />
                {sidebarOpen && (
                  <span className="ml-3 text-sm font-medium">{item.label}</span>
                )}
              </Link>
            )
          })}
        </nav>
      </aside>

      {/* Main Content */}
      <main className="flex-1 overflow-y-auto">
        <div className="p-6">
          <Outlet />
        </div>
      </main>
    </div>
  )
}
```

### 7.2 Toast Notification Component

**File:** `src/components/Toast.tsx`

```typescript
import { CheckCircle, XCircle, AlertCircle, Info, X } from 'lucide-react'
import { useUIStore } from '../store'

const icons = {
  success: CheckCircle,
  error: XCircle,
  warning: AlertCircle,
  info: Info,
}

const colors = {
  success: 'bg-green-50 border-green-200 text-green-800',
  error: 'bg-red-50 border-red-200 text-red-800',
  warning: 'bg-yellow-50 border-yellow-200 text-yellow-800',
  info: 'bg-blue-50 border-blue-200 text-blue-800',
}

export default function Toast() {
  const { toasts, removeToast } = useUIStore()

  return (
    <div className="fixed top-4 right-4 z-50 space-y-2">
      {toasts.map((toast) => {
        const Icon = icons[toast.type]
        return (
          <div
            key={toast.id}
            className={`flex items-center gap-3 px-4 py-3 rounded-lg border shadow-lg ${colors[toast.type]}`}
          >
            <Icon className="w-5 h-5 flex-shrink-0" />
            <span className="text-sm font-medium">{toast.message}</span>
            <button
              onClick={() => removeToast(toast.id)}
              className="ml-2 p-1 hover:bg-gray-200 rounded"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        )
      })}
    </div>
  )
}
```

---

## 8. CRUD Pages

### 8.1 CRUD Page Pattern

All CRUD pages follow this pattern:

1. **Load data** on component mount using `useEffect`
2. **Display** data in a table with selection
3. **Create/Edit** using modal forms
4. **Delete** with confirmation dialog
5. **Show loading/error states**

### 8.2 Example: Departments Page

**File:** `src/pages/Departments.tsx`

```typescript
import { useState, useEffect } from 'react'
import { Plus, Edit, Trash2, Loader2 } from 'lucide-react'
import { departmentAPI } from '../api/endpoints'
import { Department } from '../api/types'
import { useUIStore } from '../store'

export default function Departments() {
  const [departments, setDepartments] = useState<Department[]>([])
  const [loading, setLoading] = useState(true)
  const [isModalOpen, setIsModalOpen] = useState(false)
  const [editingDepartment, setEditingDepartment] = useState<Department | null>(null)
  
  const { addToast } = useUIStore()

  // Load departments on mount
  useEffect(() => {
    loadDepartments()
  }, [])

  const loadDepartments = async () => {
    try {
      setLoading(true)
      const data = await departmentAPI.list()
      setDepartments(data)
    } catch (error: any) {
      addToast('error', error.message || 'Failed to load departments')
    } finally {
      setLoading(false)
    }
  }

  const handleCreate = async (data: Partial<Department>) => {
    try {
      await departmentAPI.create(data)
      addToast('success', 'Department created successfully')
      setIsModalOpen(false)
      loadDepartments()
    } catch (error: any) {
      addToast('error', error.message || 'Failed to create department')
    }
  }

  const handleUpdate = async (id: string, data: Partial<Department>) => {
    try {
      await departmentAPI.update(id, data)
      addToast('success', 'Department updated successfully')
      setIsModalOpen(false)
      setEditingDepartment(null)
      loadDepartments()
    } catch (error: any) {
      addToast('error', error.message || 'Failed to update department')
    }
  }

  const handleDelete = async (id: string) => {
    if (!confirm('Are you sure you want to delete this department?')) return
    
    try {
      await departmentAPI.delete(id)
      addToast('success', 'Department deleted successfully')
      loadDepartments()
    } catch (error: any) {
      addToast('error', error.message || 'Failed to delete department')
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="w-8 h-8 animate-spin text-blue-600" />
      </div>
    )
  }

  return (
    <div>
      {/* Header */}
      <div className="flex justify-between items-center mb-6">
        <h1 className="text-2xl font-bold text-gray-900">Departments</h1>
        <button
          onClick={() => setIsModalOpen(true)}
          className="btn-primary flex items-center gap-2"
        >
          <Plus className="w-4 h-4" />
          Add Department
        </button>
      </div>

      {/* Table */}
      <div className="table-container">
        <table className="min-w-full divide-y divide-gray-200">
          <thead className="bg-gray-50">
            <tr>
              <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">
                Code
              </th>
              <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">
                Name
              </th>
              <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase">
                Actions
              </th>
            </tr>
          </thead>
          <tbody className="bg-white divide-y divide-gray-200">
            {departments.map((dept) => (
              <tr key={dept.id} className="hover:bg-gray-50">
                <td className="px-6 py-4 whitespace-nowrap text-sm font-medium text-gray-900">
                  {dept.department_code}
                </td>
                <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                  {dept.department_name}
                </td>
                <td className="px-6 py-4 whitespace-nowrap text-right text-sm space-x-2">
                  <button
                    onClick={() => {
                      setEditingDepartment(dept)
                      setIsModalOpen(true)
                    }}
                    className="text-blue-600 hover:text-blue-800"
                  >
                    <Edit className="w-4 h-4" />
                  </button>
                  <button
                    onClick={() => handleDelete(dept.id)}
                    className="text-red-600 hover:text-red-800"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Empty state */}
      {departments.length === 0 && (
        <div className="text-center py-12">
          <p className="text-gray-500">No departments found. Create one to get started.</p>
        </div>
      )}
    </div>
  )
}
```

---

## 9. Scheduler Page

### 9.1 Scheduler Page Overview

The Scheduler page is the most complex page. It implements:

1. **Triggering solver runs** (LP or ASP)
2. **Polling for status updates** while solver is running
3. **Displaying generated schedules** after completion
4. **Showing violations** detected by the validator
5. **Deleting solver runs**

### 9.2 Key Implementation

**File:** `src/pages/Scheduler.tsx` (partial implementation)

```typescript
import { useState, useEffect, useRef } from 'react'
import { Play, Square, Trash2, RefreshCw, Loader2, AlertTriangle, CheckCircle } from 'lucide-react'
import { schedulerAPI, departmentAPI, professorAPI, roomAPI, courseAPI, offeringAPI, curriculumAPI } from '../api/endpoints'
import { useSchedulerStore, useUIStore } from '../store'

export default function Scheduler() {
  const {
    runs,
    currentRun,
    schedules,
    violations,
    isPolling,
    setRuns,
    setCurrentRun,
    updateRun,
    setSchedules,
    setViolations,
    setIsPolling,
  } = useSchedulerStore()
  
  const { addToast } = useUIStore()
  
  const [loading, setLoading] = useState(true)
  const [academicYear, setAcademicYear] = useState(new Date().getFullYear())
  const [semester, setSemester] = useState(1)
  const [solverType, setSolverType] = useState<'lp' | 'asp'>('lp')
  const [timeLimit, setTimeLimit] = useState(300)
  
  const pollingRef = useRef<NodeJS.Timeout | null>(null)

  // Load runs on mount
  useEffect(() => {
    loadRuns()
    return () => {
      if (pollingRef.current) clearInterval(pollingRef.current)
    }
  }, [])

  const loadRuns = async () => {
    try {
      setLoading(true)
      const data = await schedulerAPI.listRuns()
      setRuns(data)
    } catch (error: any) {
      addToast('error', error.message || 'Failed to load solver runs')
    } finally {
      setLoading(false)
    }
  }

  // Start a new solver run
  const handleStartRun = async () => {
    try {
      const run = await schedulerAPI.triggerRun(academicYear, semester, solverType, timeLimit)
      addToast('info', `Solver run started (${solverType.toUpperCase()})`)
      setCurrentRun(run)
      setRuns([run, ...runs])
      startPolling(run.id)
    } catch (error: any) {
      addToast('error', error.message || 'Failed to start solver run')
    }
  }

  // Poll for status updates
  const startPolling = (runId: number) => {
    setIsPolling(true)
    
    pollingRef.current = setInterval(async () => {
      try {
        const run = await schedulerAPI.getRun(runId)
        updateRun(run)
        
        if (run.status !== 'running') {
          stopPolling()
          
          if (run.status === 'completed') {
            addToast('success', 'Solver run completed successfully')
            loadSchedules(runId)
            loadViolations(runId)
          } else if (run.status === 'failed') {
            addToast('error', `Solver run failed: ${run.error_message || 'Unknown error'}`)
          }
        }
      } catch (error: any) {
        stopPolling()
        addToast('error', error.message || 'Failed to poll solver status')
      }
    }, 2000) // Poll every 2 seconds
  }

  const stopPolling = () => {
    if (pollingRef.current) {
      clearInterval(pollingRef.current)
      pollingRef.current = null
    }
    setIsPolling(false)
  }

  // Load schedules for a run
  const loadSchedules = async (runId: number) => {
    try {
      const data = await schedulerAPI.getSchedules(runId)
      setSchedules(data)
    } catch (error: any) {
      addToast('error', error.message || 'Failed to load schedules')
    }
  }

  // Load violations for a run
  const loadViolations = async (runId: number) => {
    try {
      const data = await schedulerAPI.getViolations(runId)
      setViolations(data)
    } catch (error: any) {
      addToast('error', error.message || 'Failed to load violations')
    }
  }

  // Cancel a running solver
  const handleCancelRun = async (runId: number) => {
    try {
      await schedulerAPI.cancelRun(runId)
      stopPolling()
      addToast('info', 'Solver run cancelled')
      loadRuns()
    } catch (error: any) {
      addToast('error', error.message || 'Failed to cancel solver run')
    }
  }

  // Delete a solver run
  const handleDeleteRun = async (runId: number) => {
    if (!confirm('Are you sure you want to delete this solver run?')) return
    
    try {
      await schedulerAPI.deleteRun(runId)
      addToast('success', 'Solver run deleted')
      setCurrentRun(null)
      setSchedules([])
      setViolations([])
      loadRuns()
    } catch (error: any) {
      addToast('error', error.message || 'Failed to delete solver run')
    }
  }

  // ... rest of component (UI rendering)
}
```

---

## 10. Testing and Verification

### 10.1 Verification Checklist

Before deployment, verify each feature works:

| Feature | Test Steps | Expected Result |
|---------|------------|-----------------|
| CRUD Departments | Create, Read, Update, Delete | All operations succeed |
| CRUD Professors | Create with department, edit, delete | Linked to department |
| CRUD Rooms | Create lab/non-lab rooms | Lab flag saved |
| CRUD Timeslots | Create timeslot grid | All days/times work |
| CRUD Courses | Create with hours | Lecture/lab hours saved |
| CRUD Offerings | Create for term | Section created |
| Run LP Solver | Start run, wait for completion | Schedule generated |
| Run ASP Solver | Start run, wait for completion | Schedule generated |
| View Schedules | Select completed run | Schedules displayed |
| View Violations | Select run with violations | Violations listed |

### 10.2 Starting the Development Server

```powershell
cd frontend
npm run dev
```

Open `http://localhost:5173` in your browser.

### 10.3 Building for Production

```powershell
npm run build
npm run preview
```

---

## Summary

This frontend tutorial covered:

1. **Project Setup** - Vite + React + TypeScript scaffolding
2. **Dependencies** - Installing all required packages
3. **API Layer** - Axios client + type definitions + endpoint wrappers
4. **State Management** - Zustand stores for UI and scheduler state
5. **Components** - Layout, navigation, toasts
6. **CRUD Pages** - Standard pattern for all entities
7. **Scheduler Page** - Solver triggering, polling, schedule display
8. **Testing** - Verification checklist

The frontend integrates with the backend API to provide a complete user interface for the scheduling system.
