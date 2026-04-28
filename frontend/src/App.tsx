import { useEffect, useState } from 'react'
import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom'
import Layout from './components/Layout'
import Toast from './components/Toast'
import Dashboard from './pages/Dashboard'
import DepartmentGroups from './pages/DepartmentGroups'
import Departments from './pages/Departments'
import Professors from './pages/Professors'
import Rooms from './pages/Rooms'
import Courses from './pages/Courses'
import CourseOfferings from './pages/CourseOfferings'
import Timeslots from './pages/Timeslots'
import Scheduler from './pages/Scheduler'
import Schedules from './pages/Schedules'
import ManualUpload from './pages/ManualUpload'
import Custodians from './pages/Custodians'
import ViolationRules from './pages/ViolationRules'
import ProfessorTimeslots from './pages/ProfessorTimeslots'
import CourseTimeslots from './pages/CourseTimeslots'
import CourseRooms from './pages/CourseRooms'
import Login from './pages/Login'
import UserAccounts from './pages/UserAccounts'
import { useUIStore } from './store'
import { authAPI } from './api/endpoints'

const wait = (ms: number) => new Promise((resolve) => window.setTimeout(resolve, ms))

function App() {
  const chairMode = useUIStore((s) => s.chairMode)
  const authUser = useUIStore((s) => s.authUser)
  const authToken = useUIStore((s) => s.authToken)
  const setAuth = useUIStore((s) => s.setAuth)
  const clearAuth = useUIStore((s) => s.clearAuth)

  const [authReady, setAuthReady] = useState(() => !authToken)
  const [authBootstrapError, setAuthBootstrapError] = useState<string | null>(null)
  const [retryNonce, setRetryNonce] = useState(0)

  useEffect(() => {
    let cancelled = false

    const bootstrapAuth = async () => {
      if (!authToken) {
        setAuthBootstrapError(null)
        setAuthReady(true)
        return
      }

      setAuthReady(false)
      setAuthBootstrapError(null)

      for (let attempt = 1; attempt <= 30; attempt += 1) {
        try {
          const user = await authAPI.me()
          if (cancelled) return
          setAuth({ user, token: authToken })
          setAuthReady(true)
          return
        } catch (err: any) {
          if (cancelled) return

          const status = Number(err?.response?.status || 0)
          if (status === 401) {
            clearAuth()
            setAuthReady(true)
            return
          }

          if (status === 0) {
            await wait(1000)
            continue
          }

          setAuthBootstrapError(err?.response?.data?.detail || 'Failed to restore your session.')
          setAuthReady(true)
          return
        }
      }

      if (cancelled) return
      setAuthBootstrapError('The backend is still starting. Retry once it finishes loading.')
      setAuthReady(true)
    }

    void bootstrapAuth()

    return () => {
      cancelled = true
    }
  }, [authToken, clearAuth, retryNonce, setAuth])

  if (!authReady && authToken) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-900 px-6 text-white">
        <div className="w-full max-w-md rounded-2xl border border-white/10 bg-slate-800/80 p-6 text-center shadow-2xl">
          <div className="mx-auto h-10 w-10 animate-spin rounded-full border-4 border-slate-600 border-t-orange-400" />
          <h1 className="mt-4 text-lg font-semibold">Reconnecting to the backend</h1>
          <p className="mt-2 text-sm text-slate-300">
            Restoring your session and waiting for the API to become ready.
          </p>
        </div>
      </div>
    )
  }

  if (authBootstrapError && authToken) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-900 px-6 text-white">
        <div className="w-full max-w-md rounded-2xl border border-white/10 bg-slate-800/80 p-6 text-center shadow-2xl">
          <h1 className="text-lg font-semibold">Backend still unavailable</h1>
          <p className="mt-2 text-sm text-slate-300">{authBootstrapError}</p>
          <div className="mt-5 flex gap-3">
            <button
              type="button"
              onClick={() => setRetryNonce((value) => value + 1)}
              className="w-full rounded-xl bg-orange-500 py-3 font-semibold text-slate-950 transition hover:bg-orange-400"
            >
              Retry
            </button>
            <button
              type="button"
              onClick={clearAuth}
              className="w-full rounded-xl border border-white/10 bg-slate-900/70 py-3 font-semibold text-slate-100 transition hover:bg-slate-900"
            >
              Sign out
            </button>
          </div>
        </div>
      </div>
    )
  }

  return (
    <Router>
      <Toast />
      <Routes>
        <Route path="/" element={authUser ? <Navigate to="/dashboard" replace /> : <Login />} />

        <Route path="/dashboard" element={authUser ? <Layout /> : <Navigate to="/" replace />}>
          <Route index element={<Dashboard />} />
          
          {/* Master Data Routes */}
          <Route path="department-groups" element={chairMode === 'all' ? <DepartmentGroups /> : <Navigate to="/dashboard" replace />} />
          <Route path="users" element={chairMode === 'all' ? <UserAccounts /> : <Navigate to="/dashboard" replace />} />
          <Route path="departments" element={<Departments />} />
          <Route path="professors" element={<Professors />} />
          <Route path="rooms" element={<Rooms />} />
          <Route path="courses" element={<Courses />} />
          <Route path="offerings" element={<CourseOfferings />} />
          <Route path="timeslots" element={<Timeslots />} />
          
          {/* Scheduling Routes */}
          <Route path="scheduler" element={<Scheduler />} />
          <Route path="schedules" element={<Schedules />} />
          <Route path="manual-checker" element={chairMode === 'all' ? <ManualUpload /> : <Navigate to="/dashboard" replace />} />
          <Route path="manual-reconstruct" element={<Navigate to={chairMode === 'all' ? "/dashboard/manual-checker" : "/dashboard"} replace />} />
          <Route path="manual-upload" element={<Navigate to={chairMode === 'all' ? "/dashboard/manual-checker" : "/dashboard"} replace />} />

          {/* Constraints & Scoring */}
          <Route path="custodians" element={<Custodians />} />
          <Route path="violation-rules" element={<ViolationRules />} />
          <Route path="professor-timeslots" element={<ProfessorTimeslots />} />
          <Route path="course-timeslots" element={<CourseTimeslots />} />
          <Route path="course-rooms" element={<CourseRooms />} />
          
          {/* Fallback – stay in app */}
          <Route path="*" element={<Navigate to="/dashboard" replace />} />
        </Route>

        <Route path="*" element={<Navigate to={authUser ? '/dashboard' : '/'} replace />} />
      </Routes>
    </Router>
  )
}

export default App
