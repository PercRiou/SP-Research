import { Outlet, Link, useNavigate, useLocation } from 'react-router-dom'
import { useUIStore } from '../store'
import { Menu, X, LogOut, LayoutDashboard, Building2, Users, BookOpen, Calendar, Clock, FileText, Settings, Shield, AlertTriangle } from 'lucide-react'

export default function Layout() {
  const navigate = useNavigate()
  const location = useLocation()
  const { sidebarOpen, toggleSidebar } = useUIStore()

  const handleLogout = () => {
    localStorage.removeItem('auth_token')
    navigate('/login')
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
          <div className="w-8 h-8 rounded-lg overflow-hidden flex items-center justify-center bg-white shadow-lg shadow-blue-500/30">
            <img src="/adnu-logo.svg" alt="ADNU logo" className="w-full h-full object-contain" />
          </div>
          <div>
            <h1 className="text-lg font-bold leading-none">ADNU Scheduler</h1>
            <p className="text-xs text-gray-500 mt-1">Admin Console</p>
          </div>
        </div>

        <nav className="flex-1 overflow-y-auto py-4 px-3 custom-scrollbar">
          <ul className="space-y-1">
            <NavItem to="/" icon={LayoutDashboard} label="Dashboard" />

            <NavHeader label="Master Data" />
            <NavItem to="/departments" icon={Building2} label="Departments" />
            <NavItem to="/professors" icon={Users} label="Professors" />
            <NavItem to="/rooms" icon={Settings} label="Rooms" />
            <NavItem to="/courses" icon={BookOpen} label="Courses" />
            <NavItem to="/offerings" icon={FileText} label="Course Offerings" />
            <NavItem to="/timeslots" icon={Clock} label="Timeslots" />

            <NavHeader label="Constraints & Scoring" />
            <NavItem to="/custodians" icon={Shield} label="Custodians" />
            <NavItem to="/professor-timeslots" icon={Users} label="Prof. Timeslots" />
            <NavItem to="/course-timeslots" icon={BookOpen} label="Course Timeslots" />
            <NavItem to="/course-rooms" icon={Building2} label="Course Rooms" />
            <NavItem to="/violation-rules" icon={AlertTriangle} label="Violation Rules" />

            <NavHeader label="Scheduling" />
            <NavItem to="/scheduler" icon={Calendar} label="Solver" />
            <NavItem to="/schedules" icon={LayoutDashboard} label="View Schedules" />
            <NavItem to="/manual-upload" icon={FileText} label="Manual Upload" />
          </ul>
        </nav>

        <div className="p-4 border-t border-gray-800">
          <button
            onClick={handleLogout}
            className="flex items-center gap-3 w-full px-4 py-2.5 text-red-400 hover:bg-red-900/20 hover:text-red-300 rounded-lg transition-colors"
          >
            <LogOut size={18} />
            <span className="font-medium">Sign Out</span>
          </button>
        </div>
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
                College of Science, Engineering and Architecture Scheduling System
              </h2>
            </div>

            <div className="flex items-center gap-4">
              <div className="flex items-center gap-2 px-3 py-1.5 bg-blue-50 text-blue-700 rounded-full text-sm font-medium border border-blue-100">
                <span className="w-2 h-2 rounded-full bg-blue-500 animate-pulse"></span>
                v1.0.0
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
