import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  departmentAPI,
  professorAPI,
  roomAPI,
  courseAPI,
  schedulerAPI,
} from '../api/endpoints'
import {
  Users,
  Building2,
  BookOpen,
  Calendar,
  Play,
  ArrowRight,
  LayoutDashboard,
} from 'lucide-react'

export default function Dashboard() {
  const [stats, setStats] = useState({
    departments: 0,
    professors: 0,
    rooms: 0,
    courses: 0,
    runs: 0,
  })
  const [isLoading, setIsLoading] = useState(true)

  useEffect(() => {
    loadStats()
  }, [])

  const loadStats = async () => {
    try {
      // Fetch larger samples to get accurate counts
      // Backend returns arrays directly, so we count the items
      const [deps, profs, rooms, courses, runs] = await Promise.all([
        departmentAPI.list(0, 1000),
        professorAPI.list(0, 5000),
        roomAPI.list(0, 1000),
        courseAPI.list(0, 5000),
        schedulerAPI.listRuns(0, 500),
      ])

      // Some APIs return { items: [], total: N } or just []
      const getCount = (res: any): number => {
        if (res?.total !== undefined) return res.total
        if (Array.isArray(res)) return res.length
        if (Array.isArray(res?.items)) return res.items.length
        return 0
      }

      setStats({
        departments: getCount(deps),
        professors: getCount(profs),
        rooms: getCount(rooms),
        courses: getCount(courses),
        runs: getCount(runs),
      })
    } catch (error) {
      console.error('Failed to load stats', error)
    } finally {
      setIsLoading(false)
    }
  }

  const StatCard = ({
    title,
    value,
    icon: Icon,
    colorClass,
    link,
  }: {
    title: string
    value: number | string
    icon: any
    colorClass: string
    link: string
  }) => (
    <Link
      to={link}
      className={`relative overflow-hidden rounded-xl p-6 shadow-sm hover:shadow-md transition-all duration-300 bg-white border border-gray-100 group`}
    >
      <div className={`absolute top-0 right-0 p-4 opacity-10 group-hover:opacity-20 transition-opacity ${colorClass}`}>
        <Icon size={64} />
      </div>
      <div className="relative z-10">
        <div className={`p-3 rounded-lg w-fit mb-4 ${colorClass} bg-opacity-10 text-current`}>
          <Icon size={24} className={colorClass.replace('bg-', 'text-')} />
        </div>
        <p className="text-gray-500 text-sm font-medium mb-1">{title}</p>
        <h3 className="text-3xl font-bold text-gray-800">
          {isLoading ? '-' : value}
        </h3>
      </div>
    </Link>
  )

  return (
    <div className="space-y-8">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold text-gray-900">📊 Dashboard</h1>
          <p className="text-gray-500 mt-1">Overview of your academic scheduling system</p>
        </div>
        <div className="flex gap-3">
          <Link to="/scheduler" className="btn btn-primary flex items-center gap-2 shadow-lg shadow-blue-500/20">
            <Play size={18} />
            Run Solver
          </Link>
        </div>
      </div>

      {/* Stats Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
        <StatCard
          title="Departments"
          value={stats.departments}
          icon={LayoutDashboard}
          colorClass="text-blue-600"
          link="/departments"
        />
        <StatCard
          title="Professors"
          value={stats.professors}
          icon={Users}
          colorClass="text-purple-600"
          link="/professors"
        />
        <StatCard
          title="Rooms"
          value={stats.rooms}
          icon={Building2}
          colorClass="text-orange-600"
          link="/rooms"
        />
        <StatCard
          title="Courses"
          value={stats.courses}
          icon={BookOpen}
          colorClass="text-green-600"
          link="/courses"
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
        {/* Getting Started Guide */}
        <div className="lg:col-span-2 card border-0 shadow-sm">
          <h2 className="text-xl font-bold mb-6 flex items-center gap-2">
            <Calendar className="text-blue-600" />
            Scheduling Workflow
          </h2>
          <div className="relative">
            <div className="absolute left-4 top-0 bottom-0 w-0.5 bg-gray-100"></div>
            <div className="space-y-8 relative">
              {[
                {
                  step: 1,
                  title: 'Master Data Setup',
                  desc: 'Define Departments, Professors, Rooms, and Courses.',
                  link: '/departments',
                },
                {
                  step: 2,
                  title: 'Course Offerings',
                  desc: 'Create course offerings per year level for the semester (optional curriculum note).',
                  link: '/offerings',
                },
                {
                  step: 3,
                  title: 'Constraints',
                  desc: 'Configure timeslot preferences, room custodians, and violation rules.',
                  link: '/violation-rules',
                },
                {
                  step: 4,
                  title: 'Generate Schedule',
                  desc: 'Run the automated solver (LP or ASP) to generate timetables.',
                  link: '/scheduler',
                },
                {
                  step: 5,
                  title: 'Review & Publish',
                  desc: 'Analyze violations, make manual adjustments, and finalize.',
                  link: '/schedules',
                },
              ].map((item) => (
                <div key={item.step} className="flex gap-4 group">
                  <div className="relative z-10 flex-shrink-0 w-8 h-8 rounded-full bg-white border-2 border-blue-100 text-blue-600 font-bold flex items-center justify-center group-hover:border-blue-500 group-hover:bg-blue-50 transition-colors">
                    {item.step}
                  </div>
                  <div className="flex-1 pt-1">
                    <h3 className="font-semibold text-gray-900 mb-1">{item.title}</h3>
                    <p className="text-gray-500 text-sm mb-2">{item.desc}</p>
                    <Link
                      to={item.link}
                      className="inline-flex items-center gap-1 rounded-md border border-blue-200 bg-blue-50 px-3 py-1.5 text-sm font-medium text-blue-700 hover:bg-blue-100 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:ring-offset-2"
                    >
                      Go to {item.title} <ArrowRight size={14} />
                    </Link>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* System Status / Recent Activity */}
        <div className="space-y-6">
          <div className="card bg-gradient-to-br from-gray-900 to-gray-800 text-white border-0">
            <h3 className="font-bold text-lg mb-4">System Status</h3>
            <div className="space-y-4">
              <div className="flex justify-between items-center border-b border-gray-700 pb-3">
                <span className="text-gray-400">Solver Runs</span>
                <span className="font-mono font-bold text-xl">{stats.runs}</span>
              </div>
              <div className="flex justify-between items-center border-b border-gray-700 pb-3">
                <span className="text-gray-400">Backend</span>
                <span className="flex items-center gap-2 text-green-400 text-sm font-medium">
                  <span className="w-2 h-2 rounded-full bg-green-400 animate-pulse"></span>
                  Online
                </span>
              </div>
              <div className="pt-2">
                <Link
                  to="/scheduler"
                  className="w-full btn bg-white/10 hover:bg-white/20 text-white border-0 flex justify-center"
                >
                  View History
                </Link>
              </div>
            </div>
          </div>

          <div className="card border-0 shadow-sm bg-blue-50">
            <h3 className="font-bold text-blue-900 mb-2">Need Help?</h3>
            <p className="text-sm text-blue-700 mb-4">
              Check the documentation for details on constraint types and solver configurations.
            </p>
            <button className="text-sm font-semibold text-blue-600 hover:text-blue-800">
              View Documentation
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
