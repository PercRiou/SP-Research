import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  departmentAPI,
  professorAPI,
  roomAPI,
  courseAPI,
  schedulerAPI,
} from '../api/endpoints'
import {
  LayoutDashboard,
  Landmark,
  Users,
  Building2,
  BookOpen,
  Calendar,
  Play,
  ArrowRight,
  History
} from 'lucide-react'
import { useUIStore } from '../store'
import { CHAIR_MODE_LABELS, getChairModeDepartmentIdsFromDepartments } from '../utils/chairMode'

export default function Dashboard() {
  const chairMode = useUIStore((state) => state.chairMode)
  const authUser = useUIStore((state) => state.authUser)
  const [stats, setStats] = useState({
    departments: 0,
    professors: 0,
    rooms: 0,
    courses: 0,
    runs: 0,
  })
  const [isLoading, setIsLoading] = useState(true)

  useEffect(() => {
    void loadStats()
  }, [chairMode])

  const scopeLabel = useMemo(() => {
    return chairMode === 'all' ? 'All Programs' : CHAIR_MODE_LABELS[chairMode]
  }, [chairMode])

  const loadStats = async () => {
    try {
      const [deps, profs, courses, runs] = await Promise.all([
        departmentAPI.list(0, 1000),
        professorAPI.list(0, 5000),
        courseAPI.list(0, 5000),
        schedulerAPI.listRuns(0, 500),
      ])

      const departmentList = Array.isArray(deps) ? deps : (deps?.items || [])
      const professorList = Array.isArray(profs) ? profs : (profs?.items || [])
      const courseList = Array.isArray(courses) ? courses : (courses?.items || [])
      const runList = Array.isArray(runs) ? runs : (runs?.items || [])

      const allowedDepartmentIds = new Set(
        getChairModeDepartmentIdsFromDepartments(chairMode, departmentList).map((id) => String(id))
      )

      if (chairMode === 'all') {
        const [rooms] = await Promise.all([
          roomAPI.list(0, 1000),
        ])
        const roomList = Array.isArray(rooms) ? rooms : (rooms?.items || [])
        setStats({
          departments: departmentList.length,
          professors: professorList.length,
          rooms: roomList.length,
          courses: courseList.length,
          runs: runList.length,
        })
        return
      }

      const scopedDepartments = departmentList.filter((department: any) => allowedDepartmentIds.has(String(department.id)))
      const scopedProfessorCount = professorList.filter((professor: any) => {
        const ids = Array.isArray(professor.department_ids) && professor.department_ids.length > 0
          ? professor.department_ids.map((id: any) => String(id))
          : [String(professor.department_id || '')]
        return ids.some((id: string) => allowedDepartmentIds.has(id))
      }).length

      const [departmentCourses, departmentRooms] = await Promise.all([
        Promise.all(scopedDepartments.map((department: any) => departmentAPI.getCourses(String(department.id)).catch(() => []))),
        Promise.all(scopedDepartments.map((department: any) => departmentAPI.getRooms(String(department.id)).catch(() => []))),
      ])

      const courseIds = new Set<number>()
      for (const result of departmentCourses) {
        const items = Array.isArray(result) ? result : (result?.items || [])
        for (const course of items) {
          const id = Number(course?.course_id ?? course?.id)
          if (Number.isFinite(id)) courseIds.add(id)
        }
      }

      const roomIds = new Set<number>()
      for (const result of departmentRooms) {
        const items = Array.isArray(result) ? result : (result?.items || [])
        for (const room of items) {
          const id = Number(room?.room_id ?? room?.id)
          if (Number.isFinite(id)) roomIds.add(id)
        }
      }

      const scopedRunCount = runList.filter((run: any) => {
        const runDepartmentIds = Array.isArray(run?.department_ids) && run.department_ids.length > 0
          ? run.department_ids.map((id: any) => String(id))
          : (run?.department_id ? [String(run.department_id)] : [])

        // Global/all-department runs are still relevant to the chair dashboard.
        if (runDepartmentIds.length === 0) return true
        return runDepartmentIds.some((id: string) => allowedDepartmentIds.has(id))
      }).length

      setStats({
        departments: scopedDepartments.length,
        professors: scopedProfessorCount,
        rooms: roomIds.size,
        courses: courseIds.size || courseList.filter((course: any) => {
          const departmentId = String((course as any).department_id || '')
          return departmentId ? allowedDepartmentIds.has(departmentId) : false
        }).length,
        runs: scopedRunCount,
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
      <div className="relative z-10">
        <div className="flex items-center gap-3 mb-3">
          <Icon size={36} className={colorClass} />
          <p className="text-gray-500 text-sm font-medium">{title}</p>
        </div>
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
          <h1 className="text-2xl font-bold text-gray-900 flex items-center gap-2">
            <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-blue-100 bg-blue-50 text-blue-700">
              <LayoutDashboard size={20} />
            </span>
            <span>Dashboard</span>
          </h1>
          <p className="mt-2 text-sm text-gray-600">
            {chairMode === 'all'
              ? 'System-wide overview for scheduling and master data.'
              : `Scoped automatically to ${scopeLabel} for ${authUser?.display_name || 'the logged-in chairperson'}.`}
          </p>
        </div>
        <div className="flex gap-3">
          <Link to="/dashboard/scheduler" className="btn btn-secondary flex items-center gap-2">
            <History size={18} />
            View History
          </Link>
          <Link to="/dashboard/scheduler" className="btn btn-primary flex items-center gap-2 shadow-lg shadow-blue-500/20">
            <Play size={18} />
            Generate Schedule
          </Link>
        </div>
      </div>

      {/* Stats Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
        <StatCard
          title={chairMode === 'all' ? 'Programs' : 'Your Programs'}
          value={stats.departments}
          icon={Landmark}
          colorClass="text-blue-600"
          link="/dashboard/departments"
        />
        <StatCard
          title={chairMode === 'all' ? 'Professors' : 'Your Professors'}
          value={stats.professors}
          icon={Users}
          colorClass="text-purple-600"
          link="/dashboard/professors"
        />
        <StatCard
          title={chairMode === 'all' ? 'Rooms' : 'Your Rooms'}
          value={stats.rooms}
          icon={Building2}
          colorClass="text-orange-600"
          link="/dashboard/rooms"
        />
        <StatCard
          title={chairMode === 'all' ? 'Courses' : 'Your Courses'}
          value={stats.courses}
          icon={BookOpen}
          colorClass="text-green-600"
          link="/dashboard/courses"
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
        {/* Getting Started Guide */}
        <div className="lg:col-span-2 card border-0 shadow-sm">
          <h2 className="text-xl font-bold mb-6 flex items-center gap-2">
            <Calendar size={18} className="text-blue-700" />
            Scheduling Workflow
          </h2>
          {chairMode !== 'all' && (
            <div className="mb-5 rounded-lg border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-900">
              This workflow is already filtered to {scopeLabel}, so the dashboard follows the logged-in chair automatically.
            </div>
          )}
          <div className="relative">
            <div className="absolute left-4 top-0 bottom-0 w-0.5 bg-gray-100"></div>
            <div className="space-y-8 relative">
              {[
                {
                  step: 1,
                  title: 'Master Data Setup',
                  desc: chairMode === 'all'
                    ? 'Review Programs, Professors, Rooms, and Courses.'
                    : `Review the programs, professors, rooms, and courses under ${scopeLabel}.`,
                  link: '/dashboard/departments',
                },
                {
                  step: 2,
                  title: 'Course Offerings',
                  desc: chairMode === 'all'
                    ? 'Add course offerings per year level for the semester.'
                    : `Add offerings for the programs under ${scopeLabel}.`,
                  link: '/dashboard/offerings',
                },
                {
                  step: 3,
                  title: 'Constraints',
                  desc: 'Configure timeslot preferences, room custodians, and violation rules.',
                  link: '/dashboard/violation-rules',
                },
                {
                  step: 4,
                  title: 'Generate Schedule',
                  desc: 'Run the automated solver (LP or ASP) to generate schedules.',
                  link: '/dashboard/scheduler',
                },
                {
                  step: 5,
                  title: 'Review & Publish',
                  desc: 'Preview and export the generated schedules.',
                  link: '/dashboard/schedules',
                },
              ].map((item) => (
                <Link
                  key={item.step}
                  to={item.link}
                  className="group flex items-start gap-4 rounded-xl -mx-2 px-2 py-3 hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:ring-offset-2"
                >
                  <div className="relative z-10 flex-shrink-0 w-8 h-8 rounded-full bg-white border-2 border-blue-100 text-blue-600 font-bold flex items-center justify-center group-hover:border-blue-500 group-hover:bg-blue-50 transition-colors">
                    {item.step}
                  </div>
                  <div className="flex-1 pt-1">
                    <h3 className="font-semibold text-gray-900 mb-1">{item.title}</h3>
                    <p className="text-gray-500 text-sm">{item.desc}</p>
                  </div>
                  <div className="pt-1 flex items-center text-gray-300 group-hover:text-blue-600 transition-colors">
                    <ArrowRight size={18} />
                  </div>
                </Link>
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
                <span className="text-gray-400">Scope</span>
                <span className="text-sm font-medium text-white">{scopeLabel}</span>
              </div>
              <div className="flex justify-between items-center border-b border-gray-700 pb-3">
              <span className="text-gray-400">Schedules</span>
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
                  to="/dashboard/scheduler"
                  className="w-full btn bg-white/10 hover:bg-white/20 text-white border-0 flex justify-center"
                >
                  View History
                </Link>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
