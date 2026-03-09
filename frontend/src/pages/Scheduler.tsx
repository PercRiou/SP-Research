import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { useSchedulerStore, useUIStore } from '../store'
import { courseAPI, departmentAPI, offeringAPI, professorAPI, roomAPI, schedulerAPI, scheduleAPI } from '../api/endpoints'
import { Calendar, Download, Eye, Play, Trash2, TrendingDown } from 'lucide-react'
import SolverProgress from '../components/SolverProgress'
import { formatDayPairing } from '../utils/scheduleDays'
import { formatPhilippineDate } from '../utils/philippineTime'

type RunScheduleRow = {
  schedule_id: number
  offering_id: number
  room_id: number
  day_of_week: string
  start_time: string
  end_time: string
  timeslot_id?: number | null
  meeting_type?: string
  schedule_source?: string
}

type EnrichedRunScheduleRow = RunScheduleRow & {
  department: string
  year_level: number | null
  course_code: string
  course_name: string
  pay_units: number | null
  section: string
  professor: string
  room: string
  academic_year: number | null
  semester: number | null
}

type CollapsedRunScheduleRow = Omit<EnrichedRunScheduleRow, 'day_of_week'> & {
  day_of_week: string
}

export default function Scheduler() {
  const navigate = useNavigate()
  const [academicYear, setAcademicYear] = useState(new Date().getFullYear())
  const [semester, setSemester] = useState(1)
  const [solverType, setSolverType] = useState<'asp' | 'lp'>('lp')
  const [timeLimitSeconds, setTimeLimitSeconds] = useState(600)
  const [selectedRun, setSelectedRun] = useState<number | null>(null)
  const [selectedRunIds, setSelectedRunIds] = useState<Set<number>>(new Set())
  const [runSchedules, setRunSchedules] = useState<RunScheduleRow[]>([])
  const [schedulesLoading, setSchedulesLoading] = useState(false)
  const [schedulesError, setSchedulesError] = useState<string | null>(null)

  // Violations modal state
  const [showViolationsModal, setShowViolationsModal] = useState(false)
  const [violationsModalMode, setViolationsModalMode] = useState<'violations' | 'penalty'>('violations')
  const [violationsData, setViolationsData] = useState<any>(null)
  const [violationsLoading, setViolationsLoading] = useState(false)

  const [lookupLoading, setLookupLoading] = useState(false)
  const [lookupError, setLookupError] = useState<string | null>(null)
  const [departmentsById, setDepartmentsById] = useState<Record<string, any>>({})
  const [professorsById, setProfessorsById] = useState<Record<number, any>>({})
  const [roomsById, setRoomsById] = useState<Record<number, any>>({})
  const [coursesById, setCoursesById] = useState<Record<number, any>>({})
  const [offeringsById, setOfferingsById] = useState<Record<number, any>>({})

  const {
    runs,
    currentRun,
    isLoading,
    error,
    setRuns,
    setCurrentRun,
    setIsLoading,
    setError,
    addRun,
    removeRun,
  } = useSchedulerStore()

  const { addNotification } = useUIStore()

  const toggleRunSelection = (runId: number) => {
    setSelectedRunIds((prev) => {
      const next = new Set(prev)
      if (next.has(runId)) next.delete(runId)
      else next.add(runId)
      return next
    })
  }

  const toggleSelectAllRuns = () => {
    setSelectedRunIds((prev) => {
      const next = new Set(prev)
      const shouldSelectAll = runs.length > 0 && runs.some((r) => !next.has(r.id))
      if (shouldSelectAll) {
        for (const r of runs) next.add(r.id)
      } else {
        next.clear()
      }
      return next
    })
  }

  const bulkDeleteRuns = async () => {
    const ids = Array.from(selectedRunIds)
    if (ids.length === 0) {
      addNotification('error', 'Select runs to delete first.')
      return
    }

    const ok = window.confirm(
      `Delete ${ids.length} selected solver run(s)? This also deletes their generated schedules and violations.`
    )
    if (!ok) return

    try {
      setIsLoading(true)
      const results = await Promise.allSettled(ids.map((id) => schedulerAPI.deleteRun(id)))
      const succeeded: number[] = []
      const failed: number[] = []
      results.forEach((r, i) => {
        if (r.status === 'fulfilled') succeeded.push(ids[i])
        else failed.push(ids[i])
      })

      for (const id of succeeded) {
        removeRun(id)
      }

      if (selectedRun != null && succeeded.includes(selectedRun)) {
        setSelectedRun(null)
        setCurrentRun(null)
      }

      setSelectedRunIds(new Set())

      if (failed.length > 0) {
        addNotification('error', `Deleted ${succeeded.length} run(s), failed to delete ${failed.length}.`)
      } else {
        addNotification('success', `Deleted ${succeeded.length} solver run(s).`)
      }
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to delete all runs'
      addNotification('error', message)
    } finally {
      setIsLoading(false)
    }
  }

  // Fetch runs on mount
  useEffect(() => {
    loadRuns()
  }, [])

  // Poll for updates
  useEffect(() => {
    if (currentRun?.status === 'running') {
      const interval = setInterval(() => {
        loadRunDetails(currentRun.id)
      }, 2000) // Poll every 2 seconds

      return () => clearInterval(interval)
    }
  }, [currentRun])

  // Load schedules when a run is selected
  useEffect(() => {
    if (!selectedRun) {
      setRunSchedules([])
      setSchedulesError(null)
      return
    }
    loadRunSchedules(selectedRun)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedRun])

  const normalizeList = (data: any): any[] => {
    if (!data) return []
    if (Array.isArray(data)) return data
    if (Array.isArray(data.items)) return data.items
    return []
  }

  const loadLookupsForRun = async (academic_year: number, semesterVal: number) => {
    try {
      setLookupLoading(true)
      setLookupError(null)

      const [deps, profs, rooms, courses, offs] = await Promise.all([
        departmentAPI.list(0, 500),
        professorAPI.list(0, 5000),
        roomAPI.list(0, 5000),
        courseAPI.list(0, 5000),
        offeringAPI.list(0, 10000, { academic_year, semester: semesterVal }),
      ])

      const depList = normalizeList(deps)
      const profList = normalizeList(profs)
      const roomList = normalizeList(rooms)
      const courseList = normalizeList(courses)
      const offList = normalizeList(offs)

      setDepartmentsById(Object.fromEntries(depList.map((d: any) => [String(d.id), d])))
      setProfessorsById(Object.fromEntries(profList.map((p: any) => [p.id, p])))
      setRoomsById(Object.fromEntries(roomList.map((r: any) => [r.id, r])))
      setCoursesById(Object.fromEntries(courseList.map((c: any) => [c.id, c])))
      setOfferingsById(Object.fromEntries(offList.map((o: any) => [o.offering_id ?? o.id, o])))
    } catch (e: any) {
      setLookupError(e?.response?.data?.detail || 'Failed to load schedule reference data')
    } finally {
      setLookupLoading(false)
    }
  }

  const loadRuns = async () => {
    try {
      setIsLoading(true)
      const response = await schedulerAPI.listRuns(0, 50)
      setRuns((response as any).items || response || [])
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to load solver runs'
      setError(message)
      addNotification('error', message)
    } finally {
      setIsLoading(false)
    }
  }

  const loadRunDetails = async (runId: number) => {
    try {
      const run = await schedulerAPI.getRun(runId)
      setCurrentRun(run)
      // Update in list
      setRuns(runs.map((r) => (r.id === runId ? run : r)))
    } catch (err: any) {
      console.error('Failed to load run details:', err)
    }
  }

  // Load lookup data for the selected run (used to display names instead of IDs)
  useEffect(() => {
    if (!selectedRun) return
    const run = runs.find((r) => r.id === selectedRun) || currentRun
    if (!run) return
    loadLookupsForRun(run.academic_year, run.semester)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedRun])

  const loadRunSchedules = async (runId: number) => {
    try {
      setSchedulesLoading(true)
      setSchedulesError(null)
      const data = await schedulerAPI.getSchedules(runId)
      const mapped: RunScheduleRow[] = (data || []).map((s: any) => ({
        schedule_id: s.schedule_id,
        offering_id: s.offering_id,
        room_id: s.room_id,
        day_of_week: s.day_of_week,
        start_time: s.start_time,
        end_time: s.end_time,
        timeslot_id: s.timeslot_id,
        meeting_type: s.meeting_type,
        schedule_source: s.schedule_source,
      }))
      setRunSchedules(mapped)
    } catch (err: any) {
      if (err?.response?.status === 404) {
        setRunSchedules([])
        setSchedulesError(null)
        return
      }
      const message = err?.response?.data?.detail || 'Failed to load schedules for selected run'
      setSchedulesError(message)
    } finally {
      setSchedulesLoading(false)
    }
  }

  const handleTriggerSolver = async () => {
    try {
      setIsLoading(true)
      setError(null)
      const safeTimeLimitSeconds = Math.min(7200, Math.max(5, timeLimitSeconds))
      if (safeTimeLimitSeconds !== timeLimitSeconds) setTimeLimitSeconds(safeTimeLimitSeconds)
      const newRun = await schedulerAPI.triggerRun(academicYear, semester, solverType, safeTimeLimitSeconds)
      addRun(newRun)
      setCurrentRun(newRun)
      setSelectedRun(newRun.id)
      const solverName = solverType === 'asp' ? 'ASP' : 'LP'
      if ((newRun as any)?.status === 'failed') {
        const msg = (newRun as any)?.error_message || `${solverName} Solver failed for ${academicYear}-${semester}`
        addNotification('error', msg)
      } else if ((newRun as any)?.status === 'completed') {
        addNotification('success', `${solverName} Solver completed for ${academicYear}-${semester}`)
      } else {
        addNotification('success', `${solverName} Solver started for ${academicYear}-${semester}`)
      }
    } catch (err: any) {
      const message =
        err.response?.data?.detail || 'Failed to trigger solver run'
      setError(message)
      addNotification('error', message)
    } finally {
      setIsLoading(false)
    }
  }

  const handleShowViolations = async (
    runId: number,
    e?: React.MouseEvent,
    mode: 'violations' | 'penalty' = 'violations'
  ) => {
    if (e) e.stopPropagation()
    try {
      setViolationsModalMode(mode)
      setViolationsLoading(true)
      const data = await schedulerAPI.getViolations(runId)
      setViolationsData(data)
      setShowViolationsModal(true)
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to load violations'
      addNotification('error', message)
    } finally {
      setViolationsLoading(false)
    }
  }

  const handleDeleteRun = async (runId: number) => {
    if (!window.confirm('Are you sure you want to delete this run?')) return

    try {
      await schedulerAPI.deleteRun(runId)
      removeRun(runId)
      if (selectedRun === runId) {
        setSelectedRun(null)
        setCurrentRun(null)
      }
      addNotification('success', 'Solver run deleted')
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to delete run'
      addNotification('error', message)
    }
  }

  const downloadExcel = async () => {
    try {
      const params: any = {}

      if (!selectedRun) {
        addNotification('error', 'Select a run first.')
        return
      }

      params.solver_run_id = selectedRun

      setSchedulesLoading(true)
      const { blob, filename } = await scheduleAPI.exportExcel(params)
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = filename || 'schedules.xlsx'
      document.body.appendChild(a)
      a.click()
      a.remove()
      window.URL.revokeObjectURL(url)
      addNotification('success', 'Excel downloaded')
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to download Excel'
      addNotification('error', message)
    } finally {
      setSchedulesLoading(false)
    }
  }

  const handleCancelRun = async () => {
    if (!currentRun?.id) return
    if (!window.confirm('Cancel the running solver?')) return

    try {
      setIsLoading(true)
      const updated = await schedulerAPI.cancelRun(currentRun.id)
      setCurrentRun(updated)
      setRuns(runs.map((r) => (r.id === updated.id ? updated : r)))
      addNotification('success', 'Solver run cancelled')
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to cancel solver run'
      addNotification('error', message)
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <div className="space-y-6">
      <div className="card">
        <h2 className="text-2xl font-bold mb-6 flex items-center gap-2">
          <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-blue-100 bg-blue-50 text-blue-700">
            <Calendar size={20} />
          </span>
          <span>Automated Class Scheduling System</span>
        </h2>

        {/* Trigger Panel */}
        <div className="bg-blue-50 border border-blue-200 rounded-lg p-6 mb-6">
          <h3 className="text-lg font-semibold mb-4">Generate New Schedule</h3>

          <div className="grid grid-cols-1 md:grid-cols-5 gap-4 mb-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">
                {/* Additional comments can be added here */}
                Academic Year (Start Year)
              </label>
              <div className="flex items-center gap-2">
                <input
                  type="number"
                  value={academicYear}
                  onChange={(e) => setAcademicYear(parseInt(e.target.value))}
                  className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
                <span className="text-gray-500 whitespace-nowrap">to {academicYear + 1}</span>
              </div>
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">
                Semester
              </label>
              <select
                value={semester}
                onChange={(e) => setSemester(parseInt(e.target.value))}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
              >
                <option value={1}>First Semester</option>
                <option value={2}>Second Semester</option>
              </select>
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">
                Solver Type
              </label>
              <select
                value={solverType}
                onChange={(e) => setSolverType(e.target.value as 'asp' | 'lp')}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
              >
                <option value="lp">Linear Programming (LP)</option>
                <option value="asp">Answer Set Programming (ASP)</option>
              </select>
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">
                Time Limit (seconds)
              </label>
              <input
                type="number"
                min={0}
                max={7200}
                step={50}
                value={timeLimitSeconds}
                onChange={(e) => {
                  const raw = Number(e.target.value)
                  if (!Number.isFinite(raw)) return
                  const clamped = Math.min(7200, Math.max(5, raw))
                  setTimeLimitSeconds(clamped)
                }}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>

            <div className="flex items-end">
              <button
                onClick={handleTriggerSolver}
                disabled={isLoading || currentRun?.status === 'running'}
                className="w-full btn btn-primary flex items-center justify-center gap-2"
              >
                <Play size={18} />
                {isLoading ? 'Starting...' : 'Generate'}
              </button>
            </div>
          </div>

          {currentRun?.status === 'running' && (
            <div className="flex justify-end">
              <button
                onClick={handleCancelRun}
                disabled={isLoading}
                className="btn btn-secondary"
              >
                Cancel
              </button>
            </div>
          )}

          {error && (
            <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-lg">
              {error}
            </div>
          )}
        </div>

        {/* Current Run Status */}
        {currentRun && <SolverProgress run={currentRun} />}

        {/* Runs History */}
        <div className="mt-8">
          <h3 className="text-lg font-semibold mb-4 flex items-center gap-2">
            <TrendingDown size={20} />
            Generated Schedules History
          </h3>

          {runs.length === 0 ? (
            <p className="text-gray-500 text-center py-8">No solver runs yet</p>
          ) : (
            <>
              <div className="flex items-center justify-between gap-3 mb-3">
                <div className="text-sm text-gray-600">
                  {selectedRunIds.size > 0
                    ? `${selectedRunIds.size} selected`
                    : 'Select runs to delete all'}
                </div>
                <button
                  type="button"
                  onClick={() => void bulkDeleteRuns()}
                  disabled={isLoading || selectedRunIds.size === 0}
                  className="btn btn-sm btn-danger btn-bulk-action flex items-center gap-2"
                  title="Delete All selected solver runs"
                >
                  <Trash2 size={16} />
                  Delete All
                </button>
              </div>

              <div className="overflow-x-auto">
              <table className="w-full">
                <thead className="bg-gray-100">
                  <tr>
                    <th className="px-4 py-2 text-left">
                      <input
                        type="checkbox"
                        checked={runs.length > 0 && runs.every((r) => selectedRunIds.has(r.id))}
                        onChange={toggleSelectAllRuns}
                        aria-label="Select all runs"
                        className="w-4 h-4 border border-gray-300 rounded"
                      />
                    </th>
                    <th className="px-4 py-2 text-left">ID</th>
                    <th className="px-4 py-2 text-left">School Year</th>
                    <th className="px-4 py-2 text-left">Semester</th>
                    <th className="px-4 py-2 text-left">Solver</th>
                    <th className="px-4 py-2 text-left">Status</th>
                    <th className="px-4 py-2 text-left">Violations</th>
                    <th className="px-4 py-2 text-left">Penalty Points</th>
                    <th className="px-4 py-2 text-left">Time (sec)</th>
                    <th className="px-4 py-2 text-left">Created</th>
                    <th className="px-4 py-2 text-right"></th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map((run) => (
                    <tr
                      key={run.id}
                      className={`border-t cursor-pointer transition ${
                        selectedRun === run.id
                          ? 'bg-blue-50'
                          : 'hover:bg-gray-50'
                      }`}
                      onClick={() => {
                        setSelectedRun(run.id)
                        setCurrentRun(run)
                      }}
                    >
                      <td className="px-4 py-2">
                        <input
                          type="checkbox"
                          checked={selectedRunIds.has(run.id)}
                          onClick={(e) => e.stopPropagation()}
                          onChange={() => toggleRunSelection(run.id)}
                          aria-label={`Select run ${run.id}`}
                          className="w-4 h-4 border border-gray-300 rounded"
                        />
                      </td>
                      <td className="px-4 py-2 font-mono text-sm">{run.id}</td>
                      <td className="px-4 py-2">{run.academic_year}-{run.academic_year + 1}</td>
                      <td className="px-4 py-2">{run.semester}</td>
                      <td className="px-4 py-2">
                        <SolverBadge type={run.solver_type} />
                      </td>
                      <td className="px-4 py-2">
                        <StatusBadge status={run.status} />
                      </td>
                      <td className="px-4 py-2">
                        {run.total_violations ? (
                          <button
                            onClick={(e) => handleShowViolations(run.id, e, 'violations')}
                            className="text-blue-600 hover:text-blue-800 hover:underline font-medium"
                            title="Click to view violations"
                          >
                            {run.total_violations}
                          </button>
                        ) : (
                          '-'
                        )}
                      </td>
                      <td className="px-4 py-2">
                        {(() => {
                          const points = Number((run as any)?.total_penalty_points)
                          if (!Number.isFinite(points) || points <= 0) return '-'
                          return (
                            <button
                              onClick={(e) => handleShowViolations(run.id, e, 'penalty')}
                              className="text-blue-600 hover:text-blue-800 hover:underline font-medium"
                              title="Click to view penalty points breakdown"
                            >
                              {points}
                            </button>
                          )
                        })()}
                      </td>
                      <td className="px-4 py-2">
                        {run.solver_time_seconds?.toFixed(2) || '-'}
                      </td>
                      <td className="px-4 py-2 text-sm text-gray-600">
                        {formatPhilippineDate(run.created_at)}
                      </td>
                      <td className="px-4 py-2 text-right">
                        <button
                          onClick={(e) => {
                            e.stopPropagation()
                            handleDeleteRun(run.id)
                          }}
                          className="text-[color:var(--color-error)] hover:opacity-80 transition"
                          title="Delete run"
                        >
                          <Trash2 size={18} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              </div>
            </>
          )}
        </div>

        {/* Selected Run Schedules */}
        {selectedRun && (
          <div className="mt-8">
            <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-3 mb-4">
              <h3 className="text-lg font-semibold">Generated Schedules (Run #{selectedRun})</h3>
              <div className="self-end flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => navigate(`/schedules?runId=${selectedRun}`)}
                  disabled={schedulesLoading}
                  className="btn btn-view-schedule flex items-center gap-2"
                >
                  <Eye size={18} />
                  View Schedule
                </button>
                <button
                  type="button"
                  onClick={() => void downloadExcel()}
                  disabled={schedulesLoading}
                  className="btn btn-primary flex items-center gap-2"
                >
                  <Download size={18} />
                  Download Excel
                </button>
              </div>
            </div>

            {lookupError && (
              <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-lg mb-4">
                {lookupError}
              </div>
            )}

            {schedulesError && (
              <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-lg mb-4">
                {schedulesError}
              </div>
            )}

            {schedulesLoading || lookupLoading ? (
              <p className="text-gray-500">Loading schedules…</p>
            ) : runSchedules.length === 0 ? (
              <p className="text-gray-500">No schedules found for this run.</p>
            ) : (
              (() => {
                const enriched: EnrichedRunScheduleRow[] = runSchedules.map((s) => {
                  const offering = offeringsById[s.offering_id]
                  const course = offering ? coursesById[offering.course_id] : null
                  const professor = offering ? professorsById[offering.professor_id] : null
                  const department = offering?.department_id ? departmentsById[String(offering.department_id)] : null
                  const room = roomsById[s.room_id]

                  const deptLabel = department
                    ? `${department.department_code} - ${department.department_name}`
                    : 'Unknown Program'

                  return {
                    ...s,
                    department: deptLabel,
                    year_level: course?.year_level ?? null,
                    course_code: course?.course_code ?? `COURSE#${offering?.course_id ?? '?'}`,
                    course_name: course?.course_name ?? '',
                    pay_units: (course as any)?.pay_units ?? (course as any)?.units ?? null,
                    section: offering?.section_id ?? '',
                    professor: professor?.professor_name ?? `PROF#${offering?.professor_id ?? '?'}`,
                    room: room?.room_code ?? `ROOM#${s.room_id}`,
                    academic_year: offering?.academic_year ?? null,
                    semester: offering?.semester ?? null,
                  }
                })

                // Collapse duplicates that only differ by day_of_week (e.g., M + W same time)
                const collapsedMap = new Map<string, { base: EnrichedRunScheduleRow; days: string[] }>()
                for (const row of enriched) {
                  // Use offering_id as primary key to avoid collapsing different offerings
                  const key = [
                    row.offering_id,
                    row.room,
                    row.start_time,
                    row.end_time,
                    row.meeting_type ?? '',
                  ].join('||')

                  if (!collapsedMap.has(key)) {
                    collapsedMap.set(key, { base: row, days: [row.day_of_week] })
                  } else {
                    collapsedMap.get(key)!.days.push(row.day_of_week)
                  }
                }

                const collapsed: CollapsedRunScheduleRow[] = Array.from(collapsedMap.values()).map((b) => ({
                  ...b.base,
                  day_of_week: formatDayPairing(b.days),
                }))

                const groups = new Map<string, { department: string; year_level: number | null; items: CollapsedRunScheduleRow[] }>()
                for (const row of collapsed) {
                  const dept = row.department || 'Unknown Program'
                  const year = row.year_level ?? null
                  const key = `${dept}||${year ?? 'NA'}`
                  if (!groups.has(key)) groups.set(key, { department: dept, year_level: year, items: [] })
                  groups.get(key)!.items.push(row)
                }

                const sortedGroups = Array.from(groups.values()).sort((a, b) => {
                  if (a.department !== b.department) return a.department.localeCompare(b.department)
                  return (a.year_level ?? 999) - (b.year_level ?? 999)
                })

                return (
                  <div className="space-y-6">
                    {sortedGroups.map((g) => (
                      <div key={`${g.department}-${g.year_level ?? 'NA'}`} className="overflow-x-auto">
                        <h4 className="text-md font-semibold mb-2">
                          {g.department} — Year {g.year_level ?? 'N/A'}
                        </h4>
                        <table className="w-full">
                          <thead className="bg-gray-100">
                            <tr>
                              <th className="px-4 py-2 text-left">Course</th>
                              <th className="px-4 py-2 text-left">Course Name</th>
                              <th className="px-4 py-2 text-left">Pay Units</th>
                              <th className="px-4 py-2 text-left">Section</th>
                              <th className="px-4 py-2 text-left">Professor</th>
                              <th className="px-4 py-2 text-left">Room</th>
                              <th className="px-4 py-2 text-left">Sem</th>
                              <th className="px-4 py-2 text-left">Day(s)</th>
                              <th className="px-4 py-2 text-left">Start</th>
                              <th className="px-4 py-2 text-left">End</th>
                              <th className="px-4 py-2 text-left">Type</th>
                              <th className="px-4 py-2 text-left">Source</th>
                            </tr>
                          </thead>
                          <tbody>
                            {g.items.map((r) => (
                              <tr key={r.schedule_id} className="border-t">
                                <td className="px-4 py-2 font-mono text-sm">{r.course_code}</td>
                                <td className="px-4 py-2">{r.course_name || '-'}</td>
                                <td className="px-4 py-2">{r.pay_units ?? '-'}</td>
                                <td className="px-4 py-2">{r.section || '-'}</td>
                                <td className="px-4 py-2">{r.professor}</td>
                                <td className="px-4 py-2">{r.room}</td>
                                <td className="px-4 py-2">{r.semester ?? '-'}</td>
                                <td className="px-4 py-2">{r.day_of_week}</td>
                                <td className="px-4 py-2 font-mono text-sm">{r.start_time}</td>
                                <td className="px-4 py-2 font-mono text-sm">{r.end_time}</td>
                                <td className="px-4 py-2">{r.meeting_type || '-'}</td>
                                <td className="px-4 py-2">{r.schedule_source || '-'}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ))}
                  </div>
                )
              })()
            )}
          </div>
        )}
      </div>

      {/* Violations Modal */}
      {showViolationsModal && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
          <div className="bg-white rounded-lg shadow-xl max-w-4xl w-full mx-4 max-h-[80vh] flex flex-col">
            <div className="flex items-center justify-between p-4 border-b">
              <h3 className="text-lg font-semibold">
                {violationsModalMode === 'penalty' ? '📉 Penalty Points' : '🚨 Violations'} for Run #{violationsData?.solver_run_id}
              </h3>
              <button
                onClick={() => setShowViolationsModal(false)}
                className="text-gray-500 hover:text-gray-700"
              >
                ✕
              </button>
            </div>

            <div className="p-4 overflow-y-auto flex-1">
              {violationsLoading ? (
                <div className="text-center py-8 text-gray-500">Loading details...</div>
              ) : (
                <>
                  {(!violationsData || !Array.isArray(violationsData?.violations)) && (
                    <div className="text-center py-8 text-gray-500">No data.</div>
                  )}

                  {violationsModalMode === 'penalty' && (
                    <div className="mb-6">
                      <h4 className="font-semibold mb-3">Overall Points</h4>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                        <div className="p-3 rounded-lg border bg-gray-50 border-gray-200">
                          <div className="text-sm text-gray-700">Maximum Points</div>
                          <div className="text-lg font-bold">
                            {Number(violationsData?.overall_max_penalty_points ?? 0) || 0}
                          </div>
                        </div>
                        <div className="p-3 rounded-lg border bg-gray-50 border-gray-200">
                          <div className="text-sm text-gray-700">Penalty Points</div>
                          <div className="text-lg font-bold">
                            {Number(violationsData?.overall_total_penalty_points ?? 0) || 0}
                          </div>
                        </div>
                      </div>
                    </div>
                  )}

                  {violationsModalMode === 'penalty' && (
                    <div className="mb-6">
                      <div className="flex items-center justify-between mb-3">
                        <h4 className="font-semibold">By Course</h4>
                        <div className="text-xs text-gray-500">
                          {Array.isArray(violationsData?.course_reports)
                            ? `${violationsData.course_reports.length} entries`
                            : 'Not available'}
                        </div>
                      </div>

                      {Array.isArray(violationsData?.course_reports) ? (
                        <div className="overflow-x-auto border rounded-lg">
                          <table className="w-full text-sm">
                            <thead className="bg-gray-100">
                              <tr>
                                <th className="px-3 py-2 text-left">Course</th>
                                <th className="px-3 py-2 text-left">Day</th>
                                <th className="px-3 py-2 text-left">Time</th>
                                <th className="px-3 py-2 text-left">Type</th>
                                <th className="px-3 py-2 text-left">Violated HC</th>
                                <th className="px-3 py-2 text-left">Violated SC</th>
                                <th className="px-3 py-2 text-left">Respected HC</th>
                                <th className="px-3 py-2 text-left">Respected SC</th>
                                <th className="px-3 py-2 text-left">Points</th>
                              </tr>
                            </thead>
                            <tbody>
                              {violationsData.course_reports.map((r: any) => {
                                const vHC = Array.isArray(r?.violated_hc) ? r.violated_hc : []
                                const vSC = Array.isArray(r?.violated_sc) ? r.violated_sc : []
                                const sHC = Array.isArray(r?.respected_hc) ? r.respected_hc : []
                                const sSC = Array.isArray(r?.respected_sc) ? r.respected_sc : []
                                const points = Number(r?.total_penalty_points ?? 0)
                                const maxPoints = Number(r?.max_penalty_points ?? 0)
                                const compliance = Number(r?.compliance_percentage ?? 0)

                                const join = (arr: any[]) => arr.map(String).join(', ')

                                return (
                                  <tr key={String(r?.schedule_id || '')} className="border-t hover:bg-gray-50">
                                    <td className="px-3 py-2 font-mono">{String(r?.course_code || '')}</td>
                                    <td className="px-3 py-2">{String(r?.day_of_week || '')}</td>
                                    <td className="px-3 py-2 font-mono text-xs">
                                      {String(r?.start_time || '').slice(0, 5)} - {String(r?.end_time || '').slice(0, 5)}
                                    </td>
                                    <td className="px-3 py-2">{String(r?.meeting_type || '-')}</td>
                                    <td className="px-3 py-2 font-mono text-xs text-red-700" title={join(vHC)}>
                                      {vHC.length ? join(vHC) : '-'}
                                    </td>
                                    <td className="px-3 py-2 font-mono text-xs text-yellow-800" title={join(vSC)}>
                                      {vSC.length ? join(vSC) : '-'}
                                    </td>
                                    <td className="px-3 py-2 font-mono text-xs text-green-700" title={join(sHC)}>
                                      {sHC.length ? join(sHC) : '-'}
                                    </td>
                                    <td className="px-3 py-2 font-mono text-xs text-green-700" title={join(sSC)}>
                                      {sSC.length ? join(sSC) : '-'}
                                    </td>
                                    <td className="px-3 py-2">
                                      <div className="font-semibold">{isNaN(points) ? 0 : points}</div>
                                      <div className="text-xs text-gray-500">
                                        max {isNaN(maxPoints) ? 0 : maxPoints} • {isNaN(compliance) ? 0 : compliance}%
                                      </div>
                                    </td>
                                  </tr>
                                )
                              })}
                            </tbody>
                          </table>
                        </div>
                      ) : (
                        <div className="text-sm text-gray-500">Backend didn&apos;t return per-course constraint report.</div>
                      )}
                    </div>
                  )}

                  {violationsModalMode === 'violations' && (() => {
                    const allViolations = Array.isArray(violationsData?.violations) ? violationsData.violations : []
                    if (!allViolations.length) {
                      return <div className="text-center py-4 text-gray-500">No violations found.</div>
                    }
                    const allSummary = Array.isArray(violationsData?.summary) ? violationsData.summary : []
                    const isHard = (value: any) => String(value || '').toLowerCase() === 'hard'

                    const hardSummary = allSummary.filter((s: any) => isHard(s.constraint_type))
                    const softSummary = allSummary.filter((s: any) => !isHard(s.constraint_type))
                    const hardViolations = allViolations.filter((v: any) => isHard(v.constraint_type))
                    const softViolations = allViolations.filter((v: any) => !isHard(v.constraint_type))

                    return (
                      <>
                        <div className="mb-6">
                          <div className="flex items-center justify-between mb-3">
                            <h4 className="font-semibold text-red-700">Hard Constraints</h4>
                            <span className="text-xs text-gray-500">{hardViolations.length} violation(s)</span>
                          </div>

                          {hardSummary.length > 0 && (
                            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2 mb-3">
                              {hardSummary.map((s: any) => (
                                <div key={s.rule_code} className="p-3 rounded-lg border bg-red-50 border-red-200">
                                  <div className="font-mono text-sm font-semibold">
                                    {s.rule_code}
                                    <span className="ml-2 px-2 py-0.5 rounded text-xs bg-red-200 text-red-800">hard</span>
                                  </div>
                                  <div className="text-sm text-gray-700">{s.rule_name}</div>
                                  <div className="text-lg font-bold mt-1">{s.count} violation(s)</div>
                                </div>
                              ))}
                            </div>
                          )}

                          {hardViolations.length > 0 ? (
                            <div className="overflow-x-auto border rounded-lg">
                              <table className="w-full text-sm">
                                <thead className="bg-gray-100">
                                  <tr>
                                    <th className="px-3 py-2 text-left">Rule</th>
                                    <th className="px-3 py-2 text-left">Course</th>
                                    <th className="px-3 py-2 text-left">Day</th>
                                    <th className="px-3 py-2 text-left">Time</th>
                                    <th className="px-3 py-2 text-left">Details</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {hardViolations.map((v: any, idx: number) => (
                                    <tr key={`hard-${idx}`} className="border-t hover:bg-gray-50">
                                      <td className="px-3 py-2 font-mono">{v.rule_code}</td>
                                      <td className="px-3 py-2">{v.course_code}</td>
                                      <td className="px-3 py-2">{v.day_of_week}</td>
                                      <td className="px-3 py-2 font-mono text-xs">
                                        {(v.violation_start_time ?? v.start_time)?.slice(0, 5)} - {(v.violation_end_time ?? v.end_time)?.slice(0, 5)}
                                      </td>
                                      <td className="px-3 py-2 text-gray-600 max-w-xs truncate" title={v.violation_details}>
                                        {v.violation_details}
                                      </td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          ) : (
                            <div className="text-sm text-gray-500">No hard-constraint violations.</div>
                          )}
                        </div>

                        <div>
                          <div className="flex items-center justify-between mb-3">
                            <h4 className="font-semibold text-yellow-800">Soft Constraints</h4>
                            <span className="text-xs text-gray-500">{softViolations.length} violation(s)</span>
                          </div>

                          {softSummary.length > 0 && (
                            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2 mb-3">
                              {softSummary.map((s: any) => (
                                <div key={s.rule_code} className="p-3 rounded-lg border bg-yellow-50 border-yellow-200">
                                  <div className="font-mono text-sm font-semibold">
                                    {s.rule_code}
                                    <span className="ml-2 px-2 py-0.5 rounded text-xs bg-yellow-200 text-yellow-800">soft</span>
                                  </div>
                                  <div className="text-sm text-gray-700">{s.rule_name}</div>
                                  <div className="text-lg font-bold mt-1">{s.count} violation(s)</div>
                                </div>
                              ))}
                            </div>
                          )}

                          {softViolations.length > 0 ? (
                            <div className="overflow-x-auto border rounded-lg">
                              <table className="w-full text-sm">
                                <thead className="bg-gray-100">
                                  <tr>
                                    <th className="px-3 py-2 text-left">Rule</th>
                                    <th className="px-3 py-2 text-left">Course</th>
                                    <th className="px-3 py-2 text-left">Day</th>
                                    <th className="px-3 py-2 text-left">Time</th>
                                    <th className="px-3 py-2 text-left">Details</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {softViolations.map((v: any, idx: number) => (
                                    <tr key={`soft-${idx}`} className="border-t hover:bg-gray-50">
                                      <td className="px-3 py-2 font-mono">{v.rule_code}</td>
                                      <td className="px-3 py-2">{v.course_code}</td>
                                      <td className="px-3 py-2">{v.day_of_week}</td>
                                      <td className="px-3 py-2 font-mono text-xs">
                                        {(v.violation_start_time ?? v.start_time)?.slice(0, 5)} - {(v.violation_end_time ?? v.end_time)?.slice(0, 5)}
                                      </td>
                                      <td className="px-3 py-2 text-gray-600 max-w-xs truncate" title={v.violation_details}>
                                        {v.violation_details}
                                      </td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          ) : (
                            <div className="text-sm text-gray-500">No soft-constraint violations.</div>
                          )}
                        </div>
                      </>
                    )
                  })()}
                </>
              )}
            </div>

            <div className="p-4 border-t flex justify-end">
              <button
                onClick={() => setShowViolationsModal(false)}
                className="btn btn-secondary"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

// Helper component for solver type badge
function SolverBadge({ type }: { type?: string }) {
  const typeConfig: Record<string, { bg: string; text: string; label: string }> = {
    asp: { bg: 'bg-purple-100', text: 'text-purple-800', label: 'ASP' },
    lp: { bg: 'bg-green-100', text: 'text-green-800', label: 'LP' },
  }

  const config = typeConfig[type || 'lp'] || typeConfig.lp

  return (
    <span className={`px-3 py-1 rounded-full text-sm font-medium ${config.bg} ${config.text}`}>
      {config.label}
    </span>
  )
}
function StatusBadge({ status }: { status: string }) {
  const statusConfig: Record<string, { bg: string; text: string }> = {
    pending: { bg: 'bg-yellow-100', text: 'text-yellow-800' },
    running: { bg: 'bg-blue-100', text: 'text-blue-800' },
    completed: { bg: 'bg-green-100', text: 'text-green-800' },
    failed: { bg: 'bg-red-100', text: 'text-red-800' },
  }

  const config = statusConfig[status] || statusConfig.pending

  return (
    <span className={`px-3 py-1 rounded-full text-sm font-medium ${config.bg} ${config.text}`}>
      {status.charAt(0).toUpperCase() + status.slice(1)}
    </span>
  )
}
