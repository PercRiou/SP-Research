import { useCallback, useEffect, useLayoutEffect, useRef, type UIEventHandler } from 'react'
import { Outlet, Link, useLocation } from 'react-router-dom'
import { useUIStore } from '../store'
import { Menu, X, LayoutDashboard, Landmark, BookCheck, Eye, Building2, Users, BookOpen, Calendar, Clock, FileText, Shield, AlertTriangle } from 'lucide-react'
import { CHAIR_MODE_LABELS, CHAIR_MODE_OPTIONS } from '../utils/chairMode'

export default function Layout() {
  const location = useLocation()
  const { sidebarOpen, chairMode, toggleSidebar, setChairMode } = useUIStore()

  const sidebarScrollStorageKey = 'ui.sidebarNav.scrollTop'
  const navRef = useRef<HTMLElement | null>(null)
  const pendingSaveRafId = useRef<number | null>(null)
  const lastSavedScrollTop = useRef<number | null>(null)

  const restoreNavScrollTop = useCallback(() => {
    const nav = navRef.current
    if (!nav) return

    const raw = sessionStorage.getItem(sidebarScrollStorageKey)
    if (!raw) return
    const parsed = Number.parseInt(raw, 10)
    if (!Number.isFinite(parsed) || parsed < 0) return

    nav.scrollTop = parsed
  }, [sidebarScrollStorageKey])

  useLayoutEffect(() => {
    restoreNavScrollTop()
  }, [restoreNavScrollTop])

  useEffect(() => {
    restoreNavScrollTop()
  }, [location.pathname, restoreNavScrollTop])

  useEffect(() => {
    return () => {
      if (pendingSaveRafId.current != null) {
        cancelAnimationFrame(pendingSaveRafId.current)
        pendingSaveRafId.current = null
      }
    }
  }, [])

  const handleNavScroll: UIEventHandler<HTMLElement> = (e) => {
    const nextScrollTop = e.currentTarget.scrollTop
    if (lastSavedScrollTop.current === nextScrollTop) return
    lastSavedScrollTop.current = nextScrollTop

    if (pendingSaveRafId.current != null) return
    pendingSaveRafId.current = requestAnimationFrame(() => {
      pendingSaveRafId.current = null
      try {
        sessionStorage.setItem(sidebarScrollStorageKey, String(lastSavedScrollTop.current ?? 0))
      } catch {
      }
    })
  }

  const NavItem = ({ to, icon: Icon, label }: { to: string; icon: any; label: string }) => {
    const isActive = location.pathname === to
    return (
      <li>
        <Link
          to={to}
          className={`flex items-center gap-3 px-4 py-2.5 rounded-lg transition-all duration-200 ${
            isActive
              ? 'bg-blue-600 text-white shadow-md shadow-blue-900/20'
              : 'text-gray-300 hover:bg-gray-800 hover:text-white'
          }`}
        >
          <Icon size={18} />
          <span className="font-medium">{label}</span>
        </Link>
      </li>
    )
  }

  const NavHeader = ({ label }: { label: string }) => (
    <li className="px-4 mt-6 mb-2">
      <span className="text-xs font-bold text-gray-500 uppercase tracking-wider">
        {label}
      </span>
    </li>
  )

  return (
    <div className="flex h-screen bg-gray-50">
      {/* Sidebar */}
      <aside
        className={`${
          sidebarOpen ? 'w-72' : 'w-0'
        } bg-gray-900 text-white transition-all duration-300 overflow-hidden flex flex-col shadow-xl z-20`}
      >
        <div className="p-6 border-b border-gray-800 flex items-center gap-3">
          <div className="w-10 h-10 flex items-center justify-center">
            <img src="/adnu-logo.svg" alt="ADNU logo" className="w-full h-full object-contain drop-shadow-[0_0_6px_rgba(59,130,246,0.4)]" />
          </div>
          <div>
            <h1 className="text-lg font-bold leading-none">ADNU Scheduler</h1>
            <p className="text-xs text-gray-500 mt-1">Admin</p>
          </div>
        </div>

        <div className="px-4 py-4 border-b border-gray-800 space-y-2">
          <label htmlFor="chairMode" className="block text-xs font-bold text-gray-500 uppercase tracking-wider">
            Chair View
          </label>
          <select
            id="chairMode"
            value={chairMode}
            onChange={(e) => setChairMode(e.target.value as any)}
            className="w-full rounded-lg border border-gray-700 bg-gray-800 px-3 py-2 text-sm text-white outline-none transition-colors focus:border-blue-500"
          >
            {CHAIR_MODE_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
          <p className="text-xs text-gray-400">Viewing as {CHAIR_MODE_LABELS[chairMode]}.</p>
        </div>

        <nav ref={navRef} onScroll={handleNavScroll} className="flex-1 overflow-y-auto py-4 px-3 custom-scrollbar-dark">
          <ul className="space-y-1">
            <NavItem to="/" icon={LayoutDashboard} label="Dashboard" />

            <NavHeader label="Master Data" />
            <NavItem to="/departments" icon={Landmark} label="Programs" />
            <NavItem to="/professors" icon={Users} label="Professors" />
            <NavItem to="/rooms" icon={Building2} label="Rooms" />
            <NavItem to="/courses" icon={BookOpen} label="Courses" />
            <NavItem to="/offerings" icon={FileText} label="Course Offerings" />
            <NavItem to="/timeslots" icon={Clock} label="Timeslots" />

            <NavHeader label="Constraints & Scoring" />
            <NavItem to="/custodians" icon={Shield} label="Custodian Timeslots" />
            <NavItem to="/professor-timeslots" icon={Users} label="Professor Timeslots" />
            <NavItem to="/course-timeslots" icon={BookOpen} label="Course Timeslots" />
            <NavItem to="/course-rooms" icon={Building2} label="Course Rooms" />
            <NavItem to="/violation-rules" icon={AlertTriangle} label="Violation Rules" />

            <NavHeader label="Scheduling Tools" />
            <NavItem to="/scheduler" icon={Calendar} label="Scheduler" />
            <NavItem to="/schedules" icon={Eye} label="View Schedules" />
            <NavItem to="/manual-checker" icon={BookCheck} label="Manual Checker" />
          </ul>
        </nav>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
        {/* Header */}
        <header className="bg-white border-b border-gray-200 shadow-sm z-10">
          <div className="px-6 py-3 flex items-center justify-between h-16">
            <div className="flex items-center gap-4">
              <button
                onClick={toggleSidebar}
                className="p-2 hover:bg-gray-100 rounded-lg transition-colors text-gray-600"
              >
                {sidebarOpen ? <X size={20} /> : <Menu size={20} />}
              </button>
              <h2 className="text-xl font-semibold text-gray-800 hidden sm:block">
                College of Science, Engineering, and Architecture
              </h2>
            </div>

            <div className="flex items-center gap-4">
              <div className="hidden md:flex items-center rounded-full border border-blue-200 bg-blue-50 px-3 py-1 text-xs font-medium text-blue-700">
                Chair View: {CHAIR_MODE_LABELS[chairMode]}
              </div>
              <div className="w-8 h-8 rounded-full bg-gray-200 flex items-center justify-center text-gray-600 font-bold border border-gray-300">
                A
              </div>
            </div>
          </div>
        </header>

        {/* Page Content */}
        <main className="flex-1 overflow-auto bg-gray-50 p-6 md:p-8">
          <div className="max-w-7xl mx-auto">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  )
}
