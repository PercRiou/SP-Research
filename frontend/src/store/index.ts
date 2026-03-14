import { create } from 'zustand'
import { SolverRun, GeneratedSchedule, ScheduleViolation, Department, Professor, Room, Course, Timeslot, CourseOffering } from '../api/types'
import { ChairMode, getStoredChairMode, persistChairMode } from '../utils/chairMode'

export interface SchedulerStore {
  // State
  runs: SolverRun[]
  currentRun: SolverRun | null
  isLoading: boolean
  error: string | null
  selectedRunId: number | null

  // Schedule data
  schedules: GeneratedSchedule[]
  violations: ScheduleViolation[]

  // Actions
  setRuns: (runs: SolverRun[]) => void
  setCurrentRun: (run: SolverRun | null) => void
  setIsLoading: (loading: boolean) => void
  setError: (error: string | null) => void
  setSelectedRunId: (id: number | null) => void
  setSchedules: (schedules: GeneratedSchedule[]) => void
  setViolations: (violations: ScheduleViolation[]) => void

  // Helpers
  addRun: (run: SolverRun) => void
  updateRun: (run: SolverRun) => void
  removeRun: (id: number) => void
  clearAll: () => void
}

export const useSchedulerStore = create<SchedulerStore>((set: any) => ({
  // Initial state
  runs: [],
  currentRun: null,
  isLoading: false,
  error: null,
  selectedRunId: null,
  schedules: [],
  violations: [],

  // Setters
  setRuns: (runs: SolverRun[]) => set({ runs }),
  setCurrentRun: (run: SolverRun | null) => set({ currentRun: run }),
  setIsLoading: (loading: boolean) => set({ isLoading: loading }),
  setError: (error: string | null) => set({ error }),
  setSelectedRunId: (id: number | null) => set({ selectedRunId: id }),
  setSchedules: (schedules: GeneratedSchedule[]) => set({ schedules }),
  setViolations: (violations: ScheduleViolation[]) => set({ violations }),

  // Helpers
  addRun: (run: SolverRun) => set((state: SchedulerStore) => ({
    runs: [run, ...state.runs],
  })),
  updateRun: (run: SolverRun) => set((state: SchedulerStore) => ({
    runs: state.runs.map((r: SolverRun) => r.id === run.id ? run : r),
  })),
  removeRun: (id: number) => set((state: SchedulerStore) => ({
    runs: state.runs.filter((r: SolverRun) => r.id !== id),
  })),
  clearAll: () => set({
    runs: [],
    currentRun: null,
    isLoading: false,
    error: null,
    selectedRunId: null,
    schedules: [],
    violations: [],
  }),
}))

// ============================================================================
// Master Data Store
// ============================================================================

export interface MasterDataStore {
  // State
  departments: any[]
  professors: any[]
  rooms: any[]
  courses: any[]
  timeslots: any[]
  offerings: any[]
  isLoading: boolean
  error: string | null

  // Actions
  setDepartments: (data: any[]) => void
  setProfessors: (data: any[]) => void
  setRooms: (data: any[]) => void
  setCourses: (data: any[]) => void
  setTimeslots: (data: any[]) => void
  setOfferings: (data: any[]) => void
  setIsLoading: (loading: boolean) => void
  setError: (error: string | null) => void
  clearAll: () => void
}

export const useMasterDataStore = create<MasterDataStore>((set: any) => ({
  departments: [],
  professors: [],
  rooms: [],
  courses: [],
  timeslots: [],
  offerings: [],
  isLoading: false,
  error: null,

  setDepartments: (data: Department[]) => set({ departments: data }),
  setProfessors: (data: Professor[]) => set({ professors: data }),
  setRooms: (data: Room[]) => set({ rooms: data }),
  setCourses: (data: Course[]) => set({ courses: data }),
  setTimeslots: (data: Timeslot[]) => set({ timeslots: data }),
  setOfferings: (data: CourseOffering[]) => set({ offerings: data }),
  setIsLoading: (loading: boolean) => set({ isLoading: loading }),
  setError: (error: string | null) => set({ error }),
  clearAll: () => set({
    departments: [],
    professors: [],
    rooms: [],
    courses: [],
    timeslots: [],
    offerings: [],
    isLoading: false,
    error: null,
  }),
}))

// ============================================================================
// UI Store
// ============================================================================

export interface UIStore {
  sidebarOpen: boolean
  chairMode: ChairMode
  notifications: Array<{
    id: string
    type: 'success' | 'error' | 'warning' | 'info'
    message: string
  }>

  // Actions
  toggleSidebar: () => void
  setChairMode: (mode: ChairMode) => void
  addNotification: (type: string, message: string) => void
  removeNotification: (id: string) => void
}

export const useUIStore = create<UIStore>((set: any) => ({
  sidebarOpen: true,
  chairMode: getStoredChairMode(),
  notifications: [],

  toggleSidebar: () => set((state: UIStore) => ({ sidebarOpen: !state.sidebarOpen })),
  setChairMode: (mode: ChairMode) => {
    persistChairMode(mode)
    set({ chairMode: mode })
  },
  addNotification: (type: string, message: string) => set((state: UIStore) => ({
    notifications: [
      ...state.notifications,
      {
        id: Date.now().toString(),
        type: type as 'success' | 'error' | 'warning' | 'info',
        message,
      },
    ],
  })),
  removeNotification: (id: string) => set((state: UIStore) => ({
    notifications: state.notifications.filter((n: any) => n.id !== id),
  })),
}))
