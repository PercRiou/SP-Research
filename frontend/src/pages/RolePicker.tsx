import { useNavigate } from 'react-router-dom'
import { useUIStore } from '../store'
import { ChairMode, CHAIR_MODE_LABELS } from '../utils/chairMode'
import { Shield, Cpu, Building2, FlaskConical, Calculator, ChevronRight } from 'lucide-react'

const ROLES: { mode: ChairMode; icon: typeof Shield; accent: string; iconBg: string; description: string }[] = [
  {
    mode: 'all',
    icon: Shield,
    accent: 'text-indigo-600',
    iconBg: 'bg-indigo-100',
    description: 'Full access to all departments and settings',
  },
  {
    mode: 'ece-cpe',
    icon: Cpu,
    accent: 'text-teal-600',
    iconBg: 'bg-teal-100',
    description: 'Electronics & Computer Engineering programs',
  },
  {
    mode: 'ce-arch',
    icon: Building2,
    accent: 'text-amber-600',
    iconBg: 'bg-amber-100',
    description: 'Civil Engineering & Architecture programs',
  },
  {
    mode: 'bio',
    icon: FlaskConical,
    accent: 'text-green-600',
    iconBg: 'bg-green-100',
    description: 'Natural Sciences program',
  },
  {
    mode: 'math',
    icon: Calculator,
    accent: 'text-blue-600',
    iconBg: 'bg-blue-100',
    description: 'Mathematics program',
  },
]

export default function RolePicker() {
  const navigate = useNavigate()
  const setChairMode = useUIStore((s) => s.setChairMode)

  const pick = (mode: ChairMode) => {
    setChairMode(mode)
    navigate('/dashboard')
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-gray-900 via-gray-800 to-gray-900 flex items-center justify-center p-4">
      <div className="w-full max-w-lg">
        {/* Card container */}
        <div className="bg-white rounded-2xl shadow-2xl shadow-black/20 overflow-hidden">
          {/* Header */}
          <div className="bg-gradient-to-r from-gray-900 to-gray-800 px-8 py-8 text-center">
            <div className="flex justify-center mb-4">
              <div className="w-16 h-16 flex items-center justify-center">
                <img src="/adnu-logo.svg" alt="ADNU" className="w-full h-full object-contain drop-shadow-[0_0_8px_rgba(96,165,250,0.5)]" />
              </div>
            </div>
            <h1 className="text-xl font-bold text-white tracking-tight">CSEA Scheduling System</h1>
            <p className="mt-1.5 text-sm text-gray-400">Select your role to continue</p>
          </div>

          {/* Role list */}
          <div className="p-4 space-y-2">
            {ROLES.map(({ mode, icon: Icon, accent, iconBg, description }) => (
              <button
                key={mode}
                type="button"
                onClick={() => pick(mode)}
                className="w-full flex items-center gap-4 rounded-xl px-4 py-3.5 text-left transition-all duration-150 hover:bg-gray-50 active:bg-gray-100 group cursor-pointer"
              >
                <span className={`shrink-0 flex h-10 w-10 items-center justify-center rounded-lg ${iconBg}`}>
                  <Icon size={20} className={accent} />
                </span>
                <div className="flex-1 min-w-0">
                  <p className="text-sm font-semibold text-gray-900">
                    {mode === 'all' ? 'Administrator' : `${CHAIR_MODE_LABELS[mode]} Department Chair`}
                  </p>
                  <p className="text-xs text-gray-500 truncate">{description}</p>
                </div>
                <ChevronRight size={16} className="shrink-0 text-gray-300 group-hover:text-gray-500 transition-colors" />
              </button>
            ))}
          </div>

          {/* Footer */}
          <div className="px-8 py-4 bg-gray-50 border-t border-gray-100">
            <p className="text-center text-xs text-gray-400">
              College of Science, Engineering &amp; Architecture
            </p>
          </div>
        </div>
      </div>
    </div>
  )
}
