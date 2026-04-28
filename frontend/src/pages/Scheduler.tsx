import { useMemo, useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { useSchedulerStore, useUIStore } from '../store'
import { courseAPI, departmentAPI, offeringAPI, professorAPI, roomAPI, schedulerAPI, scheduleAPI } from '../api/endpoints'
import {
  AlertTriangle,
  Calendar,
  ChevronDown,
  ChevronRight,
  Download,
  Eye,
  GraduationCap,
  Landmark,
  Play,
  Trash2,
  TrendingDown,
  Award,
  Shapes,
} from 'lucide-react'
import SolverProgress from '../components/SolverProgress'
import { formatDayPairing } from '../utils/scheduleDays'
import { formatPhilippineDate } from '../utils/philippineTime'
import { chooseSaveTarget, saveBlobToTarget } from '../utils/saveAs'
import { CHAIR_MODE_LABELS, getChairModeDepartmentIds, getDefaultDepartmentForChairMode } from '../utils/chairMode'
import {
  type ExplanationMode,
  type UserFacingExplanation,
  buildUserFacingSolverError,
  buildUserFacingViolation,
} from '../utils/solverExplanations'

const CHAIR_SCOPE_VALUE = '__chair_scope__'
const DEFAULT_ACADEMIC_YEAR = 2025
const DEFAULT_TIME_LIMIT_SECONDS = 600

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

type ScheduleIssue = {
  id: string
  kind: 'solver' | 'violation'
  ruleCode: string
  ruleName: string
  constraintType: 'hard' | 'soft'
  penaltyPoints: number | null
  technicalDetails: string
  userFacing: UserFacingExplanation
}

type PreviewSeedRow = EnrichedRunScheduleRow & {
  issues: ScheduleIssue[]
}

type ParsedFailedScheduleIssue = {
  course_code: string
  course_name: string
  section: string
  meeting_type: string
  professor: string
  room: string
  day_of_week: string
  start_time: string
  end_time: string
  issue: ScheduleIssue
}

const normalizeConstraintType = (value: string, ruleCode = ''): 'hard' | 'soft' => {
  const normalized = String(value || '').trim().toLowerCase()
  if (normalized === 'soft') return 'soft'
  if (normalized === 'hard') return 'hard'
  return /^sc\d+$/i.test(String(ruleCode || '').trim()) ? 'soft' : 'hard'
}

const normalizeSolverText = (value: string): string => {
  return String(value || '')
    .replace(/â€¢/g, '•')
    .replace(/â€“/g, '–')
    .trim()
}

const buildScheduleLookupKey = (courseCode: string, section: string) => {
  return `${String(courseCode || '').trim().toUpperCase()}::${String(section || '').trim().toUpperCase()}`
}

const parseFailedRunScheduleIssues = (technicalMessage: string): ParsedFailedScheduleIssue[] => {
  const lines = normalizeSolverText(technicalMessage).split(/\r?\n/)
  const parsed: ParsedFailedScheduleIssue[] = []
  let currentRuleCode = ''
  let currentRuleName = ''

  for (const rawLine of lines) {
    const line = rawLine.trim()
    if (!line) continue

    const ruleMatch = line.match(/^-\s*([A-Z]{1,4}\d+)\s+(.+?)(?::\s*\d+)?$/i)
    if (ruleMatch) {
      currentRuleCode = String(ruleMatch[1] || '').toUpperCase()
      currentRuleName = String(ruleMatch[2] || '').trim()
      continue
    }

    const bulletMatch = line.match(/^(?:•|-)\s*(.+)$/)
    if (!bulletMatch) continue

    const body = bulletMatch[1].trim()
    const scheduleMatch = body.match(
      /^(.*?)\s+[–-]\s+(.*?)\s+\(Section\s+([^)]+)\)\s+\[([^\]]+)\]\s+[–-]\s+(.+?)\s+@\s+(.+?)\s+\/\s+(.+?)\s+(\d{2}:\d{2})-(\d{2}:\d{2})$/,
    )
    if (!scheduleMatch) continue

    const [
      ,
      courseCode,
      courseName,
      section,
      meetingType,
      professor,
      roomSegment,
      dayOfWeek,
      startTime,
      endTime,
    ] = scheduleMatch

    const technicalDetails = currentRuleName
      ? `${currentRuleName}: ${body}`
      : body

    parsed.push({
      course_code: String(courseCode || '').trim(),
      course_name: String(courseName || '').trim(),
      section: String(section || '').trim(),
      meeting_type: String(meetingType || '').trim(),
      professor: String(professor || '').trim(),
      room: String(roomSegment || '').split(',')[0].trim(),
      day_of_week: String(dayOfWeek || '').trim(),
      start_time: String(startTime || '').trim(),
      end_time: String(endTime || '').trim(),
      issue: {
        id: `solver-inline-${parsed.length + 1}`,
        kind: 'solver',
        ruleCode: currentRuleCode || 'SOLVER',
        ruleName: currentRuleName || 'Solver-reported issue',
        constraintType: 'hard',
        penaltyPoints: null,
        technicalDetails,
        userFacing: buildUserFacingViolation(currentRuleCode || 'SOLVER', 'hard', technicalDetails),
      },
    })
  }

  return parsed
}

export default function Scheduler() {
  const navigate = useNavigate()
  const sidebarOpen = useUIStore((s) => s.sidebarOpen)
  const chairMode = useUIStore((s) => s.chairMode)
  const [academicYear, setAcademicYear] = useState(DEFAULT_ACADEMIC_YEAR)
  const [semester, setSemester] = useState(1)
  const [selectedDepartmentId, setSelectedDepartmentId] = useState<string>('all')
  const [solverType, setSolverType] = useState<'asp' | 'lp'>('lp')
  const [timeLimitSeconds, setTimeLimitSeconds] = useState(DEFAULT_TIME_LIMIT_SECONDS)
  const [timeLimitInput, setTimeLimitInput] = useState(String(DEFAULT_TIME_LIMIT_SECONDS))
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
  const [penaltyProgramFilter, setPenaltyProgramFilter] = useState<string>('all')
  const [penaltyCourseSearch, setPenaltyCourseSearch] = useState<string>('')
  const [penaltyProgramByScheduleId, setPenaltyProgramByScheduleId] = useState<Record<number, string>>({})
  const [previewIssuesByScheduleId, setPreviewIssuesByScheduleId] = useState<Record<number, ScheduleIssue[]>>({})
  const [previewIssuesLoading, setPreviewIssuesLoading] = useState(false)
  const [previewIssuesError, setPreviewIssuesError] = useState<string | null>(null)
  const [solverErrorMode, setSolverErrorMode] = useState<ExplanationMode>('simplified')
  const [violationDetailsMode, setViolationDetailsMode] = useState<ExplanationMode>('simplified')

  const [lookupLoading, setLookupLoading] = useState(false)
  const [lookupError, setLookupError] = useState<string | null>(null)
  const [availableDepartments, setAvailableDepartments] = useState<any[]>([])
  const [departmentsById, setDepartmentsById] = useState<Record<string, any>>({})
  const [professorsById, setProfessorsById] = useState<Record<number, any>>({})
  const [roomsById, setRoomsById] = useState<Record<number, any>>({})
  const [coursesById, setCoursesById] = useState<Record<number, any>>({})
  const [offeringsById, setOfferingsById] = useState<Record<number, any>>({})

  const [expandedPreviewGroups, setExpandedPreviewGroups] = useState<Record<string, boolean>>({})
  const allowedDepartmentIds = useMemo(() => getChairModeDepartmentIds(chairMode), [chairMode])
  const canGenerateChairScope = chairMode !== 'all' && allowedDepartmentIds.length > 1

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

  const selectedRunRecord = useMemo(() => {
    if (!selectedRun) return null
    return runs.find((run) => run.id === selectedRun) || (currentRun?.id === selectedRun ? currentRun : null)
  }, [currentRun, runs, selectedRun])

  const activeSolverError = useMemo(() => {
    const candidateErrors = [
      error,
      currentRun?.status === 'failed' ? currentRun?.error_message : null,
    ]

    for (const candidate of candidateErrors) {
      const text = String(candidate || '').trim()
      if (text) return text
    }

    return ''
  }, [currentRun?.error_message, currentRun?.status, error])

  const userFacingSolverError = useMemo(() => {
    return buildUserFacingSolverError(activeSolverError)
  }, [activeSolverError])

  const visibleDepartments = useMemo(() => {
    if (chairMode === 'all') return availableDepartments
    return availableDepartments.filter((department: any) => allowedDepartmentIds.includes(String(department.id)))
  }, [allowedDepartmentIds, availableDepartments, chairMode])

  useEffect(() => {
    setSelectedDepartmentId((previous) => {
      if (chairMode === 'all') return previous === CHAIR_SCOPE_VALUE ? 'all' : previous
      if (previous === 'all') {
        if (canGenerateChairScope) return CHAIR_SCOPE_VALUE
        return getDefaultDepartmentForChairMode(chairMode) ?? allowedDepartmentIds[0] ?? 'all'
      }
      if (previous === CHAIR_SCOPE_VALUE && canGenerateChairScope) return previous
      if (previous !== 'all' && allowedDepartmentIds.includes(previous)) return previous
      if (canGenerateChairScope) return CHAIR_SCOPE_VALUE
      return getDefaultDepartmentForChairMode(chairMode) ?? allowedDepartmentIds[0] ?? 'all'
    })
  }, [allowedDepartmentIds, canGenerateChairScope, chairMode])

  useEffect(() => {
    setTimeLimitInput(String(timeLimitSeconds))
  }, [timeLimitSeconds])

  const selectedDepartment = useMemo(
    () => visibleDepartments.find((department: any) => String(department.id) === selectedDepartmentId) ?? null,
    [selectedDepartmentId, visibleDepartments]
  )

  const selectedChairDepartments = useMemo(() => {
    return visibleDepartments.filter((department: any) => allowedDepartmentIds.includes(String(department.id)))
  }, [allowedDepartmentIds, visibleDepartments])

  const selectedChairDepartmentLabel = useMemo(() => {
    if (selectedChairDepartments.length === 0) return CHAIR_MODE_LABELS[chairMode]
    return selectedChairDepartments.map((department: any) => department.department_code).join('/')
  }, [chairMode, selectedChairDepartments])

  const formatRunScope = (run: { department_id?: string | null; department_ids?: string[] | null }) => {
    if (Array.isArray(run.department_ids) && run.department_ids.length > 0) {
      const labels = run.department_ids
        .map((departmentId) => availableDepartments.find((item: any) => String(item.id) === String(departmentId)))
        .filter(Boolean)
        .map((department: any) => department.department_code)
      if (labels.length > 0) return labels.join('/')
      return run.department_ids.join('/')
    }
    if (!run.department_id) return 'All Departments'
    const department = availableDepartments.find((item: any) => String(item.id) === String(run.department_id))
    if (!department) return run.department_id
    return `${department.department_code} - ${department.department_name}`
  }

  const visibleRuns = useMemo(() => {
    if (allowedDepartmentIds.length === 0) return runs
    return runs.filter((run: any) => {
      if (Array.isArray(run.department_ids) && run.department_ids.length > 0) {
        return run.department_ids.some((departmentId: string) => allowedDepartmentIds.includes(String(departmentId)))
      }
      return !run.department_id || allowedDepartmentIds.includes(String(run.department_id))
    })
  }, [allowedDepartmentIds, runs])

  const visibleSelectedRunCount = useMemo(
    () => visibleRuns.filter((run) => selectedRunIds.has(run.id)).length,
    [selectedRunIds, visibleRuns]
  )

  useEffect(() => {
    const visibleRunIds = new Set(visibleRuns.map((run) => run.id))
    setSelectedRunIds((previous) => {
      const next = new Set(Array.from(previous).filter((id) => visibleRunIds.has(id)))
      if (next.size === previous.size) return previous
      return next
    })
  }, [visibleRuns])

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
      const shouldSelectAll = visibleRuns.length > 0 && visibleRuns.some((r) => !next.has(r.id))
      if (shouldSelectAll) {
        for (const r of visibleRuns) next.add(r.id)
      } else {
        next.clear()
      }
      return next
    })
  }

  const bulkDeleteRuns = async () => {
    const visibleRunIds = new Set(visibleRuns.map((run) => run.id))
    const ids = Array.from(selectedRunIds).filter((id) => visibleRunIds.has(id))
    if (ids.length === 0) {
      addNotification('error', 'Select schedules to delete first.')
      return
    }

    const ok = window.confirm(
      `Delete ${ids.length} selected schedule(s)? This also deletes their generated schedules and violations.`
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
        addNotification('success', `Deleted ${succeeded.length} schedule(s).`)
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

  useEffect(() => {
    void loadDepartments()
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
      setPreviewIssuesByScheduleId({})
      setPreviewIssuesError(null)
      return
    }
    void loadRunSchedules(selectedRun)
    void loadRunPreviewIssues(selectedRun)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedRun])

  const normalizeList = (data: any): any[] => {
    if (!data) return []
    if (Array.isArray(data)) return data
    if (Array.isArray(data.items)) return data.items
    return []
  }

  const loadLookupsForRun = async (
    academic_year: number,
    semesterVal: number,
    departmentId?: string | null,
    departmentIds?: string[] | null,
  ) => {
    try {
      setLookupLoading(true)
      setLookupError(null)

      const [deps, profs, rooms, courses, offs] = await Promise.all([
        departmentAPI.list(0, 500),
        professorAPI.list(0, 5000),
        roomAPI.list(0, 5000),
        courseAPI.list(0, 5000),
        offeringAPI.list(0, 10000, {
          academic_year,
          semester: semesterVal,
          ...(departmentId ? { department_id: departmentId } : {}),
          ...(departmentIds && departmentIds.length > 0 ? { department_ids: departmentIds } : {}),
        }),
      ])

      const depList = normalizeList(deps)
      const profList = normalizeList(profs)
      const roomList = normalizeList(rooms)
      const courseList = normalizeList(courses)
      const offList = normalizeList(offs).filter((offering: any) => {
        if (Array.isArray(departmentIds) && departmentIds.length > 0) {
          return departmentIds.includes(String(offering.department_id))
        }
        if (departmentId) return String(offering.department_id) === String(departmentId)
        return true
      })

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

  const loadDepartments = async () => {
    try {
      const response = await departmentAPI.list(0, 500)
      setAvailableDepartments(normalizeList(response))
    } catch {
      setAvailableDepartments([])
    }
  }

  const loadPenaltyProgramMapForRun = async (runId: number) => {
    const run = runs.find((r) => r.id === runId) || (currentRun?.id === runId ? currentRun : null)
    if (!run?.academic_year || !run?.semester) {
      setPenaltyProgramByScheduleId({})
      return
    }

    try {
      const [deps, offs, sched] = await Promise.all([
        departmentAPI.list(0, 500),
        offeringAPI.list(0, 10000, {
          academic_year: run.academic_year,
          semester: run.semester,
          ...(run.department_id ? { department_id: run.department_id } : {}),
          ...((run as any).department_ids && (run as any).department_ids.length > 0 ? { department_ids: (run as any).department_ids } : {}),
        }),
        schedulerAPI.getSchedules(runId),
      ])

      const depList = normalizeList(deps)
      const offList = normalizeList(offs)
      const scheduleList = Array.isArray(sched) ? sched : []

      const depsById = Object.fromEntries(depList.map((d: any) => [String(d.id), d])) as Record<string, any>
      const offsById = Object.fromEntries(offList.map((o: any) => [o.offering_id ?? o.id, o])) as Record<number, any>

      const next: Record<number, string> = {}
      for (const s of scheduleList) {
        const sid = Number(s?.schedule_id)
        const oid = Number(s?.offering_id)
        if (!Number.isFinite(sid) || sid <= 0) continue
        if (!Number.isFinite(oid) || oid <= 0) continue

        const offering = offsById[oid]
        const dep = offering?.department_id ? depsById[String(offering.department_id)] : null
        next[sid] = dep
          ? `${dep.department_code} - ${dep.department_name}`
          : 'Unknown Program'
      }
      setPenaltyProgramByScheduleId(next)
    } catch {
      setPenaltyProgramByScheduleId({})
    }
  }

  const loadRuns = async () => {
    try {
      setIsLoading(true)
      const response = await schedulerAPI.listRuns(0, 50)
      setRuns((response as any).items || response || [])
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to load schedules'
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
    loadLookupsForRun(run.academic_year, run.semester, run.department_id, (run as any).department_ids)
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

  const loadRunPreviewIssues = async (runId: number) => {
    try {
      setPreviewIssuesLoading(true)
      setPreviewIssuesError(null)
      const data = await schedulerAPI.getViolations(runId)
      const issuesByScheduleId: Record<number, ScheduleIssue[]> = {}
      const violations = Array.isArray(data?.violations) ? data.violations : []

      for (const violation of violations) {
        const scheduleId = Number(violation?.schedule_id)
        if (!Number.isFinite(scheduleId) || scheduleId <= 0) continue

        const ruleCode = String(violation?.rule_code || '').trim().toUpperCase()
        const constraintType = normalizeConstraintType(
          String(violation?.constraint_type || ''),
          ruleCode,
        )
        const technicalDetails = String(violation?.violation_details || '').trim()

        const issue: ScheduleIssue = {
          id: `violation-${scheduleId}-${violation?.violation_id ?? ruleCode}-${issuesByScheduleId[scheduleId]?.length ?? 0}`,
          kind: 'violation',
          ruleCode,
          ruleName: String(violation?.rule_name || ruleCode || 'Scheduling violation').trim(),
          constraintType,
          penaltyPoints: Number.isFinite(Number(violation?.penalty_points))
            ? Number(violation?.penalty_points)
            : null,
          technicalDetails,
          userFacing: buildUserFacingViolation(ruleCode, constraintType, technicalDetails),
        }

        if (!issuesByScheduleId[scheduleId]) issuesByScheduleId[scheduleId] = []
        issuesByScheduleId[scheduleId].push(issue)
      }

      setPreviewIssuesByScheduleId(issuesByScheduleId)
    } catch (err: any) {
      if (err?.response?.status === 404) {
        setPreviewIssuesByScheduleId({})
        setPreviewIssuesError(null)
        return
      }
      const message = err?.response?.data?.detail || 'Failed to load row-level schedule issues'
      setPreviewIssuesError(message)
    } finally {
      setPreviewIssuesLoading(false)
    }
  }

  const handleTriggerSolver = async () => {
    try {
      setIsLoading(true)
      setError(null)
      const safeTimeLimitSeconds = Math.min(7200, Math.max(5, timeLimitSeconds))
      if (safeTimeLimitSeconds !== timeLimitSeconds) setTimeLimitSeconds(safeTimeLimitSeconds)
      const scope = selectedDepartmentId === CHAIR_SCOPE_VALUE
        ? { department_ids: allowedDepartmentIds }
        : selectedDepartmentId !== 'all'
        ? { department_id: selectedDepartmentId }
        : undefined
      const newRun = await schedulerAPI.triggerRun(
        academicYear,
        semester,
        solverType,
        safeTimeLimitSeconds,
        scope,
      )
      addRun(newRun)
      setCurrentRun(newRun)
      setSelectedRun(newRun.id)
      const solverName = solverType === 'asp' ? 'ASP' : 'LP'
      const scopeLabel = selectedDepartmentId === CHAIR_SCOPE_VALUE
        ? `${CHAIR_MODE_LABELS[chairMode]} department draft`
        : scope?.department_id && selectedDepartment
        ? `${selectedDepartment.department_code} draft`
        : 'all departments'
      if ((newRun as any)?.status === 'failed') {
        const msg = (newRun as any)?.error_message || `${solverName} Solver failed for ${academicYear}-${semester} (${scopeLabel})`
        addNotification('error', msg)
      } else if ((newRun as any)?.status === 'completed') {
        addNotification('success', `${solverName} Solver completed for ${academicYear}-${semester} (${scopeLabel})`)
      } else {
        addNotification('success', `${solverName} Solver started for ${academicYear}-${semester} (${scopeLabel})`)
      }
    } catch (err: any) {
      const message =
        err.response?.data?.detail || 'Failed to generate schedule'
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

  useEffect(() => {
    if (!showViolationsModal) return
    if (violationsModalMode !== 'penalty') return
    setPenaltyProgramFilter('all')
    setPenaltyCourseSearch('')
    setPenaltyProgramByScheduleId({})

    const runId = Number((violationsData as any)?.solver_run_id)
    if (!Number.isFinite(runId) || runId <= 0) return
    void loadPenaltyProgramMapForRun(runId)
  }, [showViolationsModal, violationsModalMode, (violationsData as any)?.solver_run_id])

  useEffect(() => {
    if (!showViolationsModal) return
    if (violationsModalMode !== 'violations') return
    setViolationDetailsMode('simplified')
  }, [showViolationsModal, violationsModalMode, (violationsData as any)?.solver_run_id])

  const handleDeleteRun = async (runId: number) => {
    if (!window.confirm('Are you sure you want to delete this schedule?')) return

    try {
      await schedulerAPI.deleteRun(runId)
      removeRun(runId)
      if (selectedRun === runId) {
        setSelectedRun(null)
        setCurrentRun(null)
      }
      addNotification('success', 'Schedule deleted')
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to delete schedule'
      addNotification('error', message)
    }
  }

  const downloadExcel = async () => {
    try {
      const params: any = {}

      if (!selectedRun) {
        addNotification('error', 'Select a schedule first.')
        return
      }

      const target = await chooseSaveTarget({
        suggestedName: 'schedules.xlsx',
        types: [{ description: 'Excel', accept: { 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': ['.xlsx'] } }],
      })
      if (!target) return

      params.solver_run_id = selectedRun

      setSchedulesLoading(true)
      const { blob } = await scheduleAPI.exportExcel(params)
      await saveBlobToTarget(blob, target)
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
      addNotification('success', 'Schedule generation cancelled')
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to cancel schedule generation'
      addNotification('error', message)
    } finally {
      setIsLoading(false)
    }
  }

  useEffect(() => {
    // Reset preview collapse state when switching selected schedule.
    setExpandedPreviewGroups({})
  }, [selectedRun])

  type PreviewRow = CollapsedRunScheduleRow & {
    schedule_ids: number[]
    issues: ScheduleIssue[]
  }

  type PreviewYearGroup = {
    key: string
    year_level: number | null
    offering_count: number
    items: PreviewRow[]
  }

  type PreviewDepartmentGroup = {
    key: string
    department: string
    offering_count: number
    years: PreviewYearGroup[]
    total_schedules: number
  }

  const offeringLookupByCourseSection = useMemo(() => {
    const lookup = new Map<string, any>()

    Object.values(offeringsById).forEach((offering: any) => {
      const course = coursesById[offering?.course_id]
      const courseCode = String(course?.course_code || '').trim()
      const section = String(offering?.section_id || '').trim()
      if (!courseCode || !section) return

      const key = buildScheduleLookupKey(courseCode, section)
      if (!lookup.has(key)) lookup.set(key, offering)
    })

    return lookup
  }, [coursesById, offeringsById])

  const syntheticFailedPreviewRows = useMemo(() => {
    if (!selectedRunRecord || selectedRunRecord.status !== 'failed') return [] as PreviewSeedRow[]
    if (runSchedules.length > 0) return [] as PreviewSeedRow[]

    const parsed = parseFailedRunScheduleIssues(selectedRunRecord.error_message || '')
    return parsed.map((item, index) => {
      const offering = offeringLookupByCourseSection.get(buildScheduleLookupKey(item.course_code, item.section))
      const course = offering ? coursesById[offering.course_id] : null
      const department = offering?.department_id ? departmentsById[String(offering.department_id)] : null
      const deptLabel = department
        ? `${department.department_code} - ${department.department_name}`
        : 'Solver Error Preview'

      return {
        schedule_id: -(index + 1),
        offering_id: Number(offering?.offering_id ?? offering?.id ?? -(index + 1)),
        room_id: 0,
        day_of_week: item.day_of_week,
        start_time: item.start_time,
        end_time: item.end_time,
        meeting_type: item.meeting_type,
        schedule_source: 'Solver error',
        department: deptLabel,
        year_level: course?.year_level ?? null,
        course_code: item.course_code,
        course_name: item.course_name || course?.course_name || '',
        pay_units: (course as any)?.pay_units ?? (course as any)?.units ?? null,
        section: item.section,
        professor: item.professor,
        room: item.room,
        academic_year: offering?.academic_year ?? selectedRunRecord.academic_year ?? null,
        semester: offering?.semester ?? selectedRunRecord.semester ?? null,
        issues: [item.issue],
      }
    })
  }, [coursesById, departmentsById, offeringLookupByCourseSection, runSchedules.length, selectedRunRecord])

  const previewGrouped = useMemo(() => {
    if (!selectedRun) return [] as PreviewDepartmentGroup[]
    const persistedRows: PreviewSeedRow[] = runSchedules.map((s) => {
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
        issues: previewIssuesByScheduleId[s.schedule_id] ?? [],
      }
    })

    const enriched = persistedRows.length > 0 ? persistedRows : syntheticFailedPreviewRows
    if (enriched.length === 0) return [] as PreviewDepartmentGroup[]

    // Collapse duplicates that only differ by day_of_week (e.g., M + W same time)
    const collapsedMap = new Map<string, { base: PreviewSeedRow; days: string[]; schedule_ids: number[]; issues: ScheduleIssue[] }>()
    for (const row of enriched) {
      const key = [
        row.offering_id,
        row.room,
        row.start_time,
        row.end_time,
        row.meeting_type ?? '',
      ].join('||')

      if (!collapsedMap.has(key)) {
        collapsedMap.set(key, {
          base: row,
          days: [row.day_of_week],
          schedule_ids: [row.schedule_id],
          issues: [...row.issues],
        })
        continue
      }

      const existing = collapsedMap.get(key)!
      existing.days.push(row.day_of_week)
      if (!existing.schedule_ids.includes(row.schedule_id)) {
        existing.schedule_ids.push(row.schedule_id)
      }
      for (const issue of row.issues) {
        if (!existing.issues.some((item) => item.id === issue.id)) {
          existing.issues.push(issue)
        }
      }
    }

    const collapsed: PreviewRow[] = Array.from(collapsedMap.values()).map((b) => ({
      ...b.base,
      day_of_week: formatDayPairing(b.days),
      schedule_ids: b.schedule_ids,
      issues: b.issues,
    }))

    // Group by Department -> Year Level
    const deptMap = new Map<string, Map<string, PreviewRow[]>>()
    for (const row of collapsed) {
      const dept = row.department || 'Unknown Program'
      const year = row.year_level ?? null
      const yearKey = year == null ? 'NA' : String(year)

      if (!deptMap.has(dept)) deptMap.set(dept, new Map())
      const yearMap = deptMap.get(dept)!
      if (!yearMap.has(yearKey)) yearMap.set(yearKey, [])
      yearMap.get(yearKey)!.push(row)
    }

    const departments: PreviewDepartmentGroup[] = []
    for (const [dept, yearMap] of deptMap.entries()) {
      const years: PreviewYearGroup[] = []
      for (const [yearKey, items] of yearMap.entries()) {
        const uniqueOfferings = new Set<number>()
        for (const it of items) {
          const oid = Number((it as any)?.offering_id)
          if (Number.isFinite(oid) && oid > 0) uniqueOfferings.add(oid)
        }
        years.push({
          key: `preview::year::${dept}||${yearKey}`,
          year_level: yearKey === 'NA' ? null : Number(yearKey),
          offering_count: uniqueOfferings.size,
          items,
        })
      }
      years.sort((a, b) => (a.year_level ?? 999) - (b.year_level ?? 999))

      const deptOfferings = new Set<number>()
      let totalSchedules = 0
      for (const yr of years) {
        totalSchedules += yr.items.length
        for (const it of yr.items) {
          const oid = Number((it as any)?.offering_id)
          if (Number.isFinite(oid) && oid > 0) deptOfferings.add(oid)
        }
      }

      departments.push({
        key: `preview::dept::${dept}`,
        department: dept,
        offering_count: deptOfferings.size,
        years,
        total_schedules: totalSchedules,
      })
    }
    departments.sort((a, b) => a.department.localeCompare(b.department))
    return departments
  }, [
    coursesById,
    departmentsById,
    offeringsById,
    previewIssuesByScheduleId,
    professorsById,
    roomsById,
    runSchedules,
    selectedRun,
    syntheticFailedPreviewRows,
  ])

  const previewHasInlineIssues = useMemo(() => {
    return previewGrouped.some((dept) =>
      dept.years.some((yr) => yr.items.some((item) => item.issues.length > 0)),
    )
  }, [previewGrouped])

  const showDetachedSolverError = Boolean(
    activeSolverError &&
    !(currentRun?.id === selectedRun && currentRun?.status === 'failed'),
  )

  const previewLoading = schedulesLoading || lookupLoading || previewIssuesLoading
  const hasPersistedRunSchedules = runSchedules.length > 0
  const isShowingSyntheticFailurePreview = !hasPersistedRunSchedules && syntheticFailedPreviewRows.length > 0

  useEffect(() => {
    if (!selectedRun) return
    if (!previewGrouped || previewGrouped.length === 0) return

    setExpandedPreviewGroups((prev) => {
      let changed = false
      const next: Record<string, boolean> = { ...prev }

      for (const dept of previewGrouped) {
        if (next[dept.key] === undefined) {
          next[dept.key] = true
          changed = true
        }
        for (const yr of dept.years) {
          if (next[yr.key] === undefined) {
            next[yr.key] = true
            changed = true
          }
        }
      }

      return changed ? next : prev
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [previewGrouped, selectedRun])

  const togglePreviewGroup = (key: string, defaultExpanded = false) => {
    setExpandedPreviewGroups((prev) => {
      const current = prev[key] ?? defaultExpanded
      return { ...prev, [key]: !current }
    })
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
        <div className="mb-6 rounded-2xl border border-blue-200 bg-gradient-to-b from-blue-50 to-slate-50 p-6">
          <div className="mb-5 flex flex-col gap-2 md:flex-row md:items-end md:justify-between">
            <div>
              <h3 className="text-lg font-semibold text-gray-900">Generate New Schedule</h3>
              <p className="text-sm text-gray-600">Choose the term, scope, and solver configuration before launching a run.</p>
            </div>
            <div className="rounded-full border border-blue-200 bg-white px-3 py-1 text-xs font-medium text-blue-700">
              Active chair view: {CHAIR_MODE_LABELS[chairMode]}
            </div>
          </div>

          <div className="grid gap-4 lg:grid-cols-[minmax(0,1.6fr)_minmax(280px,0.9fr)]">
            <div className="rounded-2xl border border-white/80 bg-white/90 p-5 shadow-sm">
              <div className="mb-4 flex items-center gap-2">
                <div className="h-2 w-2 rounded-full bg-blue-500" />
                <h4 className="text-sm font-semibold uppercase tracking-[0.16em] text-gray-500">Scheduling Setup</h4>
              </div>

              <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
                <div>
                  <label className="mb-2 block text-sm font-medium text-gray-700">
                    Academic Year
                  </label>
                  <div className="flex items-center gap-2 rounded-xl border border-gray-200 bg-gray-50 px-3 py-2.5">
                    <input
                      type="number"
                      value={academicYear}
                      onChange={(e) => setAcademicYear(parseInt(e.target.value))}
                      className="w-full border-0 bg-transparent p-0 text-sm font-semibold text-gray-900 focus:outline-none focus:ring-0"
                    />
                    <span className="whitespace-nowrap text-sm text-gray-500">to {academicYear + 1}</span>
                  </div>
                </div>

                <div>
                  <label className="mb-2 block text-sm font-medium text-gray-700">
                    Semester
                  </label>
                  <select
                    value={semester}
                    onChange={(e) => setSemester(parseInt(e.target.value))}
                    className="w-full rounded-xl border border-gray-200 bg-gray-50 px-3 py-2.5 text-sm text-gray-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
                  >
                    <option value={1}>First Semester</option>
                    <option value={2}>Second Semester</option>
                  </select>
                </div>

                <div className="xl:col-span-2">
                  <label className="mb-2 block text-sm font-medium text-gray-700">
                    Scheduling Scope
                  </label>
                  <select
                    value={selectedDepartmentId}
                    onChange={(e) => setSelectedDepartmentId(e.target.value)}
                    className="w-full rounded-xl border border-gray-200 bg-gray-50 px-3 py-2.5 text-sm text-gray-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
                  >
                    <option value="all">All Departments</option>
                    {canGenerateChairScope && <option value={CHAIR_SCOPE_VALUE}>Whole {CHAIR_MODE_LABELS[chairMode]} Department</option>}
                    {visibleDepartments.map((department: any) => (
                      <option key={department.id} value={department.id}>
                        {department.department_code} - {department.department_name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            </div>

            <div className="rounded-2xl border border-blue-100 bg-white p-5 shadow-sm">
              <div className="mb-4 flex items-center gap-2">
                <div className="h-2 w-2 rounded-full bg-emerald-500" />
                <h4 className="text-sm font-semibold uppercase tracking-[0.16em] text-gray-500">Execution</h4>
              </div>

              <div className="space-y-4">
                <div>
                  <label className="mb-2 block text-sm font-medium text-gray-700">
                    Solver Type
                  </label>
                  <select
                    value={solverType}
                    onChange={(e) => setSolverType(e.target.value as 'asp' | 'lp')}
                    className="w-full rounded-xl border border-gray-200 bg-gray-50 px-3 py-2.5 text-sm text-gray-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
                  >
                    <option value="lp">Linear Programming (LP)</option>
                    <option value="asp">Answer Set Programming (ASP)</option>
                  </select>
                </div>

                <div>
                  <label className="mb-2 block text-sm font-medium text-gray-700">
                    Time Limit
                  </label>
                  <div className="rounded-xl border border-blue-200 bg-blue-50/70 px-4 py-3">
                    <div className="flex items-baseline gap-2">
                      <input
                        type="number"
                        min={5}
                        max={7200}
                        step={1}
                        value={timeLimitInput}
                        onChange={(e) => {
                          setTimeLimitInput(e.target.value)
                        }}
                        onBlur={() => {
                          const raw = Number(timeLimitInput)
                          if (!Number.isFinite(raw)) {
                            setTimeLimitInput(String(timeLimitSeconds))
                            return
                          }
                          const clamped = Math.min(7200, Math.max(5, Math.round(raw)))
                          setTimeLimitSeconds(clamped)
                          setTimeLimitInput(String(clamped))
                        }}
                        className="w-24 border-0 bg-transparent p-0 text-2xl font-semibold text-gray-900 focus:outline-none focus:ring-0"
                      />
                      <span className="text-sm text-gray-500">seconds</span>
                    </div>
                    <div className="mt-1 text-xs text-gray-500">Allowed range: 5 to 7200</div>
                  </div>
                </div>

                <button
                  onClick={handleTriggerSolver}
                  disabled={isLoading || currentRun?.status === 'running'}
                  className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-blue-600 px-5 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-blue-300"
                >
                  <Play size={18} />
                  {isLoading ? 'Starting...' : selectedDepartmentId === 'all' ? 'Generate All Schedules' : selectedDepartmentId === CHAIR_SCOPE_VALUE ? 'Generate Department Draft' : 'Generate Program Draft'}
                </button>
              </div>
            </div>
          </div>

          <div className="mt-4 space-y-3">
            {selectedDepartmentId === CHAIR_SCOPE_VALUE && canGenerateChairScope && (
              <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
                This run will solve the whole {selectedChairDepartmentLabel} grouping while the current all-departments scheduler remains unchanged.
              </div>
            )}

            {selectedDepartmentId !== 'all' && selectedDepartment && (
              <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
                This run will solve only {selectedDepartment.department_code} while the current all-departments scheduler remains unchanged.
              </div>
            )}

            {selectedDepartmentId === 'all' && chairMode !== 'all' && (
              <div className="rounded-xl border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-900">
                Chair view is set to {CHAIR_MODE_LABELS[chairMode]}. Selecting All Departments will still run the full-school scheduler; the chair view only changes defaults and filtered page views.
              </div>
            )}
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

          {showDetachedSolverError && (
            <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-lg">
              <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
                <div className="font-semibold text-red-800">Solver Error</div>
                <div className="inline-flex rounded-lg border border-red-200 bg-white p-0.5">
                  <button
                    type="button"
                    onClick={() => setSolverErrorMode('simplified')}
                    className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
                      solverErrorMode === 'simplified'
                        ? 'bg-red-100 text-red-800'
                        : 'text-gray-600 hover:bg-gray-100'
                    }`}
                  >
                    Simplified
                  </button>
                  <button
                    type="button"
                    onClick={() => setSolverErrorMode('technical')}
                    className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
                      solverErrorMode === 'technical'
                        ? 'bg-red-100 text-red-800'
                        : 'text-gray-600 hover:bg-gray-100'
                    }`}
                  >
                    Technical
                  </button>
                </div>
              </div>

              {solverErrorMode === 'technical' ? (
                <div className="mt-3 whitespace-pre-wrap break-words text-sm text-red-700">
                  {activeSolverError}
                </div>
              ) : (
                <div className="mt-3 space-y-2 text-sm text-red-800">
                  <div>
                    <span className="font-semibold">What happened: </span>
                    {userFacingSolverError.summary}
                  </div>
                  <div>
                    <span className="font-semibold">Why: </span>
                    {userFacingSolverError.why}
                  </div>
                  <div>
                    <span className="font-semibold">What to change: </span>
                    {userFacingSolverError.whatToChange}
                  </div>
                </div>
              )}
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

          {visibleRuns.length === 0 ? (
            <p className="text-gray-500 text-center py-8">No schedules yet</p>
          ) : (
            <>
              <div className="flex items-center justify-between gap-3 mb-3">
                <div className="text-sm text-gray-600">
                  {visibleSelectedRunCount > 0
                    ? `${visibleSelectedRunCount} selected`
                    : 'Select schedules to delete all'}
                </div>
                <button
                  type="button"
                  onClick={() => void bulkDeleteRuns()}
                  disabled={isLoading || visibleSelectedRunCount === 0}
                  className="btn btn-sm btn-danger btn-bulk-action flex items-center gap-2"
                  title="Delete all selected schedules"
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
                        checked={visibleRuns.length > 0 && visibleRuns.every((run) => selectedRunIds.has(run.id))}
                        onChange={toggleSelectAllRuns}
                        aria-label="Select all runs"
                        className="w-4 h-4 border border-gray-300 rounded"
                      />
                    </th>
                    <th className="px-4 py-2 text-left">Schedule #</th>
                    <th className="px-4 py-2 text-left">School Year</th>
                    <th className="px-4 py-2 text-left">Semester</th>
                    <th className="px-4 py-2 text-left">Scope</th>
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
                  {visibleRuns.map((run) => (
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
                          aria-label={`Select schedule ${run.id}`}
                          className="w-4 h-4 border border-gray-300 rounded"
                        />
                      </td>
                      <td className="px-4 py-2 font-mono text-sm">Schedule #{run.id}</td>
                      <td className="px-4 py-2">{run.academic_year}-{run.academic_year + 1}</td>
                      <td className="px-4 py-2">{run.semester}</td>
                      <td className="px-4 py-2">{formatRunScope(run)}</td>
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
                          title="Delete schedule"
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
              <div className="flex items-center gap-2">
                <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-blue-100 bg-blue-50 text-blue-700">
                  <Eye size={18} />
                </span>
                <h3 className="text-lg font-semibold">Schedule Preview (Schedule #{selectedRun})</h3>
              </div>
              <div className="self-end flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => navigate(`/dashboard/schedules?runId=${selectedRun}`)}
                  disabled={schedulesLoading || !hasPersistedRunSchedules}
                  className="btn btn-view-schedule flex items-center gap-2"
                >
                  <Eye size={18} />
                  View Schedule
                </button>
                <button
                  type="button"
                  onClick={() => void downloadExcel()}
                  disabled={schedulesLoading || !hasPersistedRunSchedules}
                  className="inline-flex h-9 w-9 items-center justify-center rounded-md border border-transparent text-blue-600 transition hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
                  aria-label="Download Excel"
                  title="Download Excel"
                >
                  <Download size={18} />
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

            {previewIssuesError && (
              <div className="bg-amber-50 border border-amber-200 text-amber-800 px-4 py-3 rounded-lg mb-4">
                {previewIssuesError}
              </div>
            )}

            {isShowingSyntheticFailurePreview && (
              <div className="bg-red-50 border border-red-200 text-red-800 px-4 py-3 rounded-lg mb-4">
                This run did not save schedules. The rows below are the exact schedule entries the solver reported as causing the failure.
              </div>
            )}

            {previewHasInlineIssues && (
              <div className="mb-4 flex flex-col gap-3 rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 md:flex-row md:items-center md:justify-between">
                <div className="text-sm text-slate-700">
                  Issue details are attached directly under each affected schedule row.
                </div>
                <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5">
                  <button
                    type="button"
                    onClick={() => setSolverErrorMode('simplified')}
                    className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
                      solverErrorMode === 'simplified'
                        ? 'bg-slate-100 text-slate-900'
                        : 'text-gray-600 hover:bg-gray-100'
                    }`}
                  >
                    Simplified
                  </button>
                  <button
                    type="button"
                    onClick={() => setSolverErrorMode('technical')}
                    className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
                      solverErrorMode === 'technical'
                        ? 'bg-slate-100 text-slate-900'
                        : 'text-gray-600 hover:bg-gray-100'
                    }`}
                  >
                    Technical
                  </button>
                </div>
              </div>
            )}

            {previewLoading ? (
              <p className="text-gray-500">Loading schedules…</p>
            ) : previewGrouped.length === 0 ? (
              <p className="text-gray-500">
                {selectedRunRecord?.status === 'failed'
                  ? 'No schedule rows were saved for this failed run.'
                  : 'No schedules found for this schedule.'}
              </p>
            ) : (
              <div className="space-y-4">
                {previewGrouped.map((dept) => {
                  const deptExpanded = expandedPreviewGroups[dept.key] ?? false
                  return (
                    <div key={dept.key} className="rounded-lg border border-gray-200 bg-white px-4 py-3">
                      <button
                        type="button"
                        onClick={() => togglePreviewGroup(dept.key, false)}
                        className="w-full text-left"
                      >
                        <div className="flex items-center justify-between gap-3">
                          <div className="flex items-center gap-3">
                            {deptExpanded ? (
                              <ChevronDown size={20} className="text-gray-500" />
                            ) : (
                              <ChevronRight size={20} className="text-gray-500" />
                            )}
                            <Landmark size={20} className="text-blue-600" />
                            <div>
                              <div className="text-base font-semibold text-gray-800">{dept.department}</div>
                              <div className="text-xs text-gray-500">
                                {dept.years.length} year level(s) • {dept.offering_count} offering(s) • {dept.total_schedules} schedule(s)
                              </div>
                            </div>
                          </div>
                        </div>
                      </button>

                      {deptExpanded && (
                        <div className="mt-4 ml-6 space-y-4">
                          {dept.years.map((yr) => {
                            const yrExpanded = expandedPreviewGroups[yr.key] ?? false
                            return (
                              <div key={yr.key} className="border-l-2 border-l-purple-300 pl-4">
                                <button
                                  type="button"
                                  onClick={() => togglePreviewGroup(yr.key, false)}
                                  className="w-full text-left mb-3"
                                >
                                  <div className="flex items-center gap-2">
                                    {yrExpanded ? (
                                      <ChevronDown size={16} className="text-gray-400" />
                                    ) : (
                                      <ChevronRight size={16} className="text-gray-400" />
                                    )}
                                    <GraduationCap size={18} className="text-purple-600" />
                                    <span className="font-medium text-gray-700">Year {yr.year_level ?? 'N/A'}</span>
                                    <span className="text-xs text-gray-500">({yr.offering_count} offerings • {yr.items.length} schedules)</span>
                                  </div>
                                </button>

                                {yrExpanded && (
                                  <div className="overflow-x-auto rounded-lg border border-gray-200 bg-gray-50">
                                    <table className="w-full text-sm">
                                      <thead className="bg-gray-100">
                                        <tr>
                                          <th className="px-3 py-2 text-left">Course</th>
                                          <th className="px-3 py-2 text-left">Course Name</th>
                                          <th className="px-3 py-2 text-left">Pay Units</th>
                                          <th className="px-3 py-2 text-left">Section</th>
                                          <th className="px-3 py-2 text-left">Professor</th>
                                          <th className="px-3 py-2 text-left">Room</th>
                                          <th className="px-3 py-2 text-left">Sem</th>
                                          <th className="px-3 py-2 text-left">Day(s)</th>
                                          <th className="px-3 py-2 text-left">Start</th>
                                          <th className="px-3 py-2 text-left">End</th>
                                          <th className="px-3 py-2 text-left">Type</th>
                                          <th className="px-3 py-2 text-left">Source</th>
                                        </tr>
                                      </thead>
                                      <tbody>
                                        {yr.items.map((r) => {
                                          const rowKey = r.schedule_ids.join('-') || String(r.schedule_id)
                                          return [
                                            <tr key={`${rowKey}-main`} className={`border-t ${r.issues.length > 0 ? 'bg-red-50/30' : 'bg-white'}`}>
                                              <td className="px-3 py-2 font-mono text-xs text-slate-900">{r.course_code}</td>
                                              <td className="px-3 py-2">{r.course_name || '-'}</td>
                                              <td className="px-3 py-2">{r.pay_units ?? '-'}</td>
                                              <td className="px-3 py-2">{r.section || '-'}</td>
                                              <td className="px-3 py-2">{r.professor}</td>
                                              <td className="px-3 py-2">{r.room}</td>
                                              <td className="px-3 py-2">{r.semester ?? '-'}</td>
                                              <td className="px-3 py-2">{r.day_of_week}</td>
                                              <td className="px-3 py-2 font-mono text-xs">{r.start_time}</td>
                                              <td className="px-3 py-2 font-mono text-xs">{r.end_time}</td>
                                              <td className="px-3 py-2">{r.meeting_type || '-'}</td>
                                              <td className="px-3 py-2">{r.schedule_source || '-'}</td>
                                            </tr>,
                                            r.issues.length > 0 ? (
                                              <tr key={`${rowKey}-issues`} className="border-t bg-white">
                                                <td colSpan={12} className="px-3 py-3">
                                                  <div className="space-y-2">
                                                    {r.issues.map((issue) => {
                                                      const isHardIssue = issue.kind === 'solver' || issue.constraintType === 'hard'
                                                      return (
                                                        <div
                                                          key={issue.id}
                                                          className={`rounded-lg border px-4 py-3 ${
                                                            isHardIssue
                                                              ? 'border-red-200 bg-red-50 text-red-900'
                                                              : 'border-amber-200 bg-amber-50 text-amber-900'
                                                          }`}
                                                        >
                                                          <div className="flex flex-col gap-2 md:flex-row md:items-start md:justify-between">
                                                            <div className="flex items-start gap-2">
                                                              <AlertTriangle size={16} className={isHardIssue ? 'mt-0.5 text-red-600' : 'mt-0.5 text-amber-600'} />
                                                              <div>
                                                                <div className="font-semibold">
                                                                  {solverErrorMode === 'technical'
                                                                    ? issue.ruleName || issue.ruleCode || 'Schedule issue'
                                                                    : issue.userFacing.summary}
                                                                </div>
                                                                <div className="mt-1 flex flex-wrap items-center gap-2 text-xs">
                                                                  <span className={`rounded-full px-2 py-0.5 font-mono ${
                                                                    isHardIssue
                                                                      ? 'bg-red-100 text-red-800'
                                                                      : 'bg-amber-100 text-amber-800'
                                                                  }`}>
                                                                    {issue.ruleCode || 'ISSUE'}
                                                                  </span>
                                                                  <span className={`rounded-full px-2 py-0.5 ${
                                                                    isHardIssue
                                                                      ? 'bg-red-100 text-red-800'
                                                                      : 'bg-amber-100 text-amber-800'
                                                                  }`}>
                                                                    {issue.kind === 'solver' ? 'solver failure' : `${issue.constraintType} rule`}
                                                                  </span>
                                                                </div>
                                                              </div>
                                                            </div>
                                                            {issue.penaltyPoints != null && issue.penaltyPoints > 0 && (
                                                              <span className={`rounded-full px-2 py-1 text-xs font-semibold ${
                                                                isHardIssue
                                                                  ? 'bg-red-100 text-red-800'
                                                                  : 'bg-amber-100 text-amber-800'
                                                              }`}>
                                                                {issue.penaltyPoints} point{issue.penaltyPoints === 1 ? '' : 's'}
                                                              </span>
                                                            )}
                                                          </div>

                                                          {solverErrorMode === 'technical' ? (
                                                            <div className="mt-3 whitespace-pre-wrap break-words text-sm">
                                                              {issue.technicalDetails}
                                                            </div>
                                                          ) : (
                                                            <div className="mt-3 space-y-1 text-sm">
                                                              <div>
                                                                <span className="font-semibold">Why: </span>
                                                                {issue.userFacing.why}
                                                              </div>
                                                              <div>
                                                                <span className="font-semibold">What to change: </span>
                                                                {issue.userFacing.whatToChange}
                                                              </div>
                                                            </div>
                                                          )}
                                                        </div>
                                                      )
                                                    })}
                                                  </div>
                                                </td>
                                              </tr>
                                            ) : null,
                                          ]
                                        })}
                                      </tbody>
                                    </table>
                                  </div>
                                )}
                              </div>
                            )
                          })}
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Violations Modal */}
      {showViolationsModal && (
        <div className="fixed inset-0 z-50 flex">
          {sidebarOpen ? <div className="hidden md:block w-72" /> : null}
          <div className="flex-1 bg-black/45 backdrop-blur-[2px] flex items-center justify-center">
            <div className="bg-white rounded-lg shadow-xl max-w-4xl w-full mx-4 max-h-[80vh] flex flex-col">
            <div className="flex items-center p-4 border-b">
              <div className="flex items-center gap-2">
                {violationsModalMode === 'penalty' ? (
                  <TrendingDown size={18} className="text-blue-600" aria-hidden="true" />
                ) : (
                  <AlertTriangle size={18} className="text-red-600" aria-hidden="true" />
                )}
                <h3 className="text-lg font-semibold">
                  {violationsModalMode === 'penalty' ? 'Penalty Points' : 'Violations'} for Schedule #{violationsData?.solver_run_id}
                </h3>
              </div>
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
                      <div className="flex items-center gap-2 mb-3">
                        <Award size={16} className="text-amber-700" aria-hidden="true" />
                        <h4 className="font-semibold">Overall Points</h4>
                      </div>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                        <div className="p-3 rounded-lg border border-amber-200 bg-amber-50">
                          <div className="text-sm text-amber-900">Maximum Points</div>
                          <div className="text-lg font-bold text-amber-900">
                            {Number(violationsData?.overall_max_penalty_points ?? 0) || 0}
                          </div>
                        </div>
                        <div className="p-3 rounded-lg border border-red-200 bg-red-50">
                          <div className="text-sm text-red-900">Penalty Points</div>
                          <div className="text-lg font-bold text-red-900">
                            {Number(violationsData?.overall_total_penalty_points ?? 0) || 0}
                          </div>
                        </div>
                      </div>
                    </div>
                  )}

                  {violationsModalMode === 'penalty' && (
                    <div className="mb-6">
                      {Array.isArray(violationsData?.course_reports) ? (() => {
                        const reports: any[] = Array.isArray(violationsData?.course_reports) ? violationsData.course_reports : []
                        const normalizedSearch = penaltyCourseSearch.trim().toLowerCase()

                        const programOptions: string[] = Array.from(
                          new Set<string>(
                            reports
                              .map((r: any) => {
                                const sid = Number(r?.schedule_id)
                                return penaltyProgramByScheduleId[sid] || 'Unknown Program'
                              })
                              .filter((v: string) => Boolean(v))
                          )
                        )
                        programOptions.sort((a, b) => a.localeCompare(b))

                        const filtered = reports.filter((r: any) => {
                          const courseCode = String(r?.course_code || '').trim()
                          const sid = Number(r?.schedule_id)
                          const program = penaltyProgramByScheduleId[sid] || 'Unknown Program'

                          const matchSearch = !normalizedSearch || courseCode.toLowerCase().includes(normalizedSearch)
                          const matchProgram = penaltyProgramFilter === 'all' || program === penaltyProgramFilter
                          return matchSearch && matchProgram
                        })

                        const join = (arr: any[]) => arr.map(String).join(', ')

                        return (
                          <>
                            <div className="mb-3 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                              <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-3">
                                <input
                                  value={penaltyCourseSearch}
                                  onChange={(e) => setPenaltyCourseSearch(e.target.value)}
                                  placeholder="Search course…"
                                  className="w-full sm:w-[220px] px-3 py-2 border border-gray-300 rounded-lg text-sm"
                                />
                                <div className="flex items-center gap-2">
                                  <label className="text-sm text-gray-700 whitespace-nowrap">Program:</label>
                                  <select
                                    value={penaltyProgramFilter}
                                    onChange={(e) => setPenaltyProgramFilter(e.target.value)}
                                    className="px-3 py-2 border border-gray-300 rounded-lg text-sm min-w-[240px]"
                                  >
                                    <option value="all">All programs</option>
                                    {programOptions.map((p) => (
                                      <option key={`penalty-program-${p}`} value={p}>{p}</option>
                                    ))}
                                  </select>
                                </div>
                              </div>
                              <div className="text-xs text-gray-500">
                                {filtered.length} entr{filtered.length === 1 ? 'y' : 'ies'}
                              </div>
                            </div>

                            {filtered.length === 0 ? (
                              <div className="text-sm text-gray-500">No entries for the selected course.</div>
                            ) : (
                              <div className="border rounded-lg overflow-hidden">
                                <div className="overflow-x-auto">
                                  <table className="w-full table-fixed text-sm">
                                    <thead className="bg-gray-100">
                                      <tr>
                                        <th className="px-3 py-2 text-left w-[110px]">Course</th>
                                        <th className="px-3 py-2 text-left w-[120px]">Day</th>
                                        <th className="px-3 py-2 text-left w-[140px]">Time</th>
                                        <th className="px-3 py-2 text-left w-[80px]">Type</th>
                                        <th className="px-3 py-2 text-left w-[180px]">HC Violations</th>
                                        <th className="px-3 py-2 text-left w-[180px]">SC Violations</th>
                                        <th className="px-3 py-2 text-left w-[80px]">Points</th>
                                      </tr>
                                    </thead>
                                    <tbody>
                                      {filtered.map((r: any) => {
                                        const vHC = Array.isArray(r?.violated_hc) ? r.violated_hc : []
                                        const vSC = Array.isArray(r?.violated_sc) ? r.violated_sc : []
                                        const points = Number(r?.total_penalty_points ?? 0)
                                        const hcText = vHC.length ? join(vHC) : '-'
                                        const scText = vSC.length ? join(vSC) : '-'

                                        const hasViolations = (vHC.length + vSC.length) > 0 || (Number.isFinite(points) && points > 0)

                                        const dayText = String(r?.day_of_week || '')
                                        const timeText = `${String(r?.start_time || '').slice(0, 5)} - ${String(r?.end_time || '').slice(0, 5)}`
                                        const typeText = String(r?.meeting_type || '-')

                                        return (
                                          <tr
                                            key={String(r?.schedule_id || '')}
                                            className={
                                              `border-t hover:bg-gray-50 ` +
                                              (hasViolations ? 'bg-red-100 border-l-4 border-l-red-500' : '')
                                            }
                                          >
                                            <td className="px-3 py-2 font-mono text-xs truncate" title={String(r?.course_code || '')}>{String(r?.course_code || '')}</td>
                                            <td className="px-3 py-2 whitespace-nowrap" title={dayText}>{dayText}</td>
                                            <td className="px-3 py-2 font-mono text-xs whitespace-nowrap" title={timeText}>{timeText}</td>
                                            <td className="px-3 py-2 whitespace-nowrap" title={typeText}>{typeText}</td>
                                            <td className="px-3 py-2 font-mono text-xs text-red-700 truncate" title={hcText}>{hcText}</td>
                                            <td className="px-3 py-2 font-mono text-xs text-yellow-800 truncate" title={scText}>{scText}</td>
                                            <td className="px-3 py-2">
                                              <span
                                                className={
                                                  'inline-flex min-w-[3rem] justify-center rounded-md border px-2 py-0.5 text-xs font-semibold ' +
                                                  (Number.isFinite(points) && points > 0
                                                    ? 'border-red-300 bg-red-200 text-red-800'
                                                    : 'border-green-200 bg-green-50 text-green-700')
                                                }
                                              >
                                                {isNaN(points) ? 0 : points}
                                              </span>
                                            </td>
                                          </tr>
                                        )
                                      })}
                                    </tbody>
                                  </table>
                                </div>
                              </div>
                            )}
                          </>
                        )
                      })() : (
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
                    const isHard = (constraintType: any, ruleCode?: any) => {
                      const ct = String(constraintType || '').trim().toLowerCase()
                      if (ct === 'hard') return true
                      if (ct === 'soft') return false
                      // Fallback for legacy/missing constraint_type payloads.
                      return /^hc\d+$/i.test(String(ruleCode || '').trim())
                    }

                    const hardSummary = allSummary.filter((s: any) => isHard(s.constraint_type, s.rule_code))
                    const softSummary = allSummary.filter((s: any) => !isHard(s.constraint_type, s.rule_code))
                    const hardViolations = allViolations.filter((v: any) => isHard(v.constraint_type, v.rule_code))
                    const softViolations = allViolations.filter((v: any) => !isHard(v.constraint_type, v.rule_code))

                    return (
                      <>
                        <div className="mb-4 flex flex-col gap-2 rounded-lg border border-gray-200 bg-gray-50 px-3 py-2 md:flex-row md:items-center md:justify-between">
                          <div className="text-xs text-gray-600">
                            Choose how violation details are shown.
                          </div>
                          <div className="inline-flex rounded-lg border border-gray-300 bg-white p-0.5">
                            <button
                              type="button"
                              onClick={() => setViolationDetailsMode('simplified')}
                              className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
                                violationDetailsMode === 'simplified'
                                  ? 'bg-blue-100 text-blue-800'
                                  : 'text-gray-600 hover:bg-gray-100'
                              }`}
                            >
                              Simplified
                            </button>
                            <button
                              type="button"
                              onClick={() => setViolationDetailsMode('technical')}
                              className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
                                violationDetailsMode === 'technical'
                                  ? 'bg-blue-100 text-blue-800'
                                  : 'text-gray-600 hover:bg-gray-100'
                              }`}
                            >
                              Technical
                            </button>
                          </div>
                        </div>

                        <div className="mb-6">
                          <div className="flex items-center justify-between mb-3">
                            <div className="flex items-center gap-2">
                              <Shapes size={16} className="text-red-700" aria-hidden="true" />
                              <h4 className="font-semibold text-red-700">Hard Constraints</h4>
                            </div>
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
                                      <td className="px-3 py-2 text-gray-600 align-top">
                                        {violationDetailsMode === 'technical' ? (
                                          <div className="max-w-xs truncate" title={v.violation_details}>
                                            {v.violation_details}
                                          </div>
                                        ) : (
                                          (() => {
                                            const simplified = buildUserFacingViolation(
                                              String(v?.rule_code || ''),
                                              String(v?.constraint_type || 'hard'),
                                              String(v?.violation_details || ''),
                                            )
                                            return (
                                              <div className="max-w-md">
                                                <div className="text-gray-700">{simplified.why}</div>
                                                <div className="mt-1 text-xs text-blue-700">
                                                  What to change: {simplified.whatToChange}
                                                </div>
                                              </div>
                                            )
                                          })()
                                        )}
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
                            <div className="flex items-center gap-2">
                              <Shapes size={16} className="text-yellow-800" aria-hidden="true" />
                              <h4 className="font-semibold text-yellow-800">Soft Constraints</h4>
                            </div>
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
                                      <td className="px-3 py-2 text-gray-600 align-top">
                                        {violationDetailsMode === 'technical' ? (
                                          <div className="max-w-xs truncate" title={v.violation_details}>
                                            {v.violation_details}
                                          </div>
                                        ) : (
                                          (() => {
                                            const simplified = buildUserFacingViolation(
                                              String(v?.rule_code || ''),
                                              String(v?.constraint_type || 'soft'),
                                              String(v?.violation_details || ''),
                                            )
                                            return (
                                              <div className="max-w-md">
                                                <div className="text-gray-700">{simplified.why}</div>
                                                <div className="mt-1 text-xs text-blue-700">
                                                  What to change: {simplified.whatToChange}
                                                </div>
                                              </div>
                                            )
                                          })()
                                        )}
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
