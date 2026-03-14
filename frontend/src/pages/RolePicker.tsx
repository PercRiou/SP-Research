import { useNavigate } from 'react-router-dom'
import { useUIStore } from '../store'
import { ChairMode, CHAIR_MODE_LABELS } from '../utils/chairMode'
import { Shield, Cpu, Building2, FlaskConical, Calculator, ChevronRight } from 'lucide-react'

const ROLES: { mode: ChairMode; icon: typeof Shield; accent: string; iconBg: string; description: string }[] = [
  {
    mode: 'all',
    icon: Shield,
    accent: 'text-white',
    iconBg: 'bg-indigo-600',
    description: 'Full access to all departments and settings',
  },
  {
    mode: 'ece-cpe',
    icon: Cpu,
    accent: 'text-white',
    iconBg: 'bg-emerald-600',
    description: 'Electronics & Computer Engineering programs',
  },
  {
    mode: 'ce-arch',
    icon: Building2,
    accent: 'text-white',
    iconBg: 'bg-orange-600',
    description: 'Civil Engineering & Architecture programs',
  },
  {
    mode: 'bio',
    icon: FlaskConical,
    accent: 'text-white',
    iconBg: 'bg-teal-600',
    description: 'Natural Sciences program',
  },
  {
    mode: 'math',
    icon: Calculator,
    accent: 'text-white',
    iconBg: 'bg-blue-600',
    description: 'Mathematics program',
  },
]

export default function RolePicker() {
  const navigate = useNavigate()
  const setChairMode = useUIStore((s) => s.setChairMode)

  const roleTitle = (mode: ChairMode): string => {
    if (mode === 'all') return 'Administrator'
    if (mode === 'ece-cpe') return 'ECE/CPE Department'
    if (mode === 'ce-arch') return 'CE Department'
    if (mode === 'bio') return 'Natural Sciences Department'
    if (mode === 'math') return 'Mathematics Department'
    return `${CHAIR_MODE_LABELS[mode]} Department`
  }

  const pick = (mode: ChairMode) => {
    setChairMode(mode)
    navigate('/dashboard')
  }

  return (
    <div className="min-h-screen flex flex-col bg-gradient-to-b from-slate-700 via-slate-800 to-slate-900 text-white">
      <header className="w-full">
        <div className="w-full bg-slate-700/80">
          <div className="mx-auto max-w-6xl px-6 py-3" />
        </div>
        <div className="h-0.5 w-full bg-orange-500" />
      </header>

      <main className="flex flex-1 items-center justify-center p-6">
        <div className="w-full max-w-3xl">
          {/* Title block (above card) */}
          <div className="text-center">
            <div className="flex justify-center">
              <div className="h-14 w-14">
                <img src="/adnu-logo.svg" alt="ADNU" className="h-full w-full object-contain" />
              </div>
            </div>
            <h1 className="mt-5 text-3xl font-bold tracking-tight text-white">CSEA Scheduling System</h1>
            <p className="mt-2 text-sm text-slate-200">Select your department to continue</p>
          </div>

          {/* Role card */}
          <div className="mx-auto mt-10 w-full max-w-xl rounded-2xl border border-white/10 bg-slate-600/25 p-6 shadow-2xl shadow-black/30">
            <div className="space-y-4">
              {ROLES.map(({ mode, icon: Icon, accent, iconBg, description }) => (
                <button
                  key={mode}
                  type="button"
                  onClick={() => pick(mode)}
                  className="w-full flex items-center gap-4 rounded-xl px-5 py-4 text-left transition-colors duration-150 bg-slate-500/30 hover:bg-slate-500/40 active:bg-slate-500/50 border border-white/10 group cursor-pointer"
                >
                  <span className={`shrink-0 flex h-11 w-11 items-center justify-center rounded-lg ${iconBg}`}>
                    <Icon size={20} className={accent} />
                  </span>
                  <div className="flex-1 min-w-0">
                    <p className="text-sm font-semibold text-white">
                      {roleTitle(mode)}
                    </p>
                    <p className="text-xs text-slate-200 truncate">{description}</p>
                  </div>
                  <ChevronRight size={16} className="shrink-0 text-slate-200/60 group-hover:text-slate-100 transition-colors" />
                </button>
              ))}
            </div>
          </div>

          <p className="mt-10 text-center text-xs text-slate-200/80">College of Science, Engineering &amp; Architecture</p>
        </div>
      </main>
    </div>
  )
}
