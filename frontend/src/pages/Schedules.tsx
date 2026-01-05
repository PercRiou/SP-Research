import { useEffect, useMemo, useState } from 'react'
import { RefreshCw, ChevronDown, ChevronRight, Trash2, Building2, GraduationCap, FileText } from 'lucide-react'
import DataTable, { Column } from '../components/DataTable'
import { useUIStore } from '../store'
import { formatDayPairing } from '../utils/scheduleDays'
import {
	courseAPI,
	custodianAPI,
	departmentAPI,
	offeringAPI,
	professorAPI,
	roomAPI,
	scheduleAPI,
	schedulerAPI,
} from '../api/endpoints'

type ScheduleRow = {
	id: number
	schedule_id: number
	offering_id: number
	days_list?: string[]
	department: string
	year_level: number | null
	academic_year: number | null
	semester: number | null
	academic_year_pair: string
	course_code: string
	course_name: string
	expected_students: number | null
	units: number | null
	section: string
	professor: string
	room: string
	custodian: string
	day_of_week: string
	start_time: string
	end_time: string
	meeting_type: string
	schedule_source: string
	solver_type: string | null
	solver_run_id: number | null
	created_at?: string
}

type RawSchedule = {
	schedule_id: number
	offering_id: number
	room_id: number
	day_of_week: string
	start_time: string
	end_time: string
	meeting_type: string
	schedule_source: string
	solver_run_id?: number | null
	created_at?: string
}

export default function Schedules() {
	const [rawSchedules, setRawSchedules] = useState<RawSchedule[]>([])
	const [isLoading, setIsLoading] = useState(false)
	const [error, setError] = useState('')
	const [lookupsLoaded, setLookupsLoaded] = useState(false)
	const [lookupsError, setLookupsError] = useState<string>('')
	const [scheduleFilter, setScheduleFilter] = useState<string>('latest')
	const [viewMode, setViewMode] = useState<'table' | 'calendar'>('table')
	const [deleteScope, setDeleteScope] = useState<string>('run:latest')
	const [exportScope, setExportScope] = useState<string>('run:latest')
	const [exportProfessorId, setExportProfessorId] = useState<string>('')

	const [departmentsById, setDepartmentsById] = useState<Record<string, any>>({})
	const [professorsById, setProfessorsById] = useState<Record<number, any>>({})
	const [roomsById, setRoomsById] = useState<Record<number, any>>({})
	const [custodiansById, setCustodiansById] = useState<Record<number, any>>({})
	const [coursesById, setCoursesById] = useState<Record<number, any>>({})
	const [offeringsById, setOfferingsById] = useState<Record<number, any>>({})
	const [solverRunsById, setSolverRunsById] = useState<Record<number, any>>({})

	useEffect(() => {
		loadAll()
	}, [])

	const normalizeList = (data: any): any[] => {
		if (!data) return []
		if (Array.isArray(data)) return data
		if (Array.isArray(data.items)) return data.items
		return []
	}

	const loadLookups = async () => {
		try {
			setLookupsError('')
			setLookupsLoaded(false)
			const [deps, profs, rooms, custodians, courses, offs, runs] = await Promise.all([
				departmentAPI.list(0, 500),
				professorAPI.list(0, 5000),
				roomAPI.list(0, 5000),
				custodianAPI.list(0, 5000),
				courseAPI.list(0, 5000),
				offeringAPI.list(0, 10000),
				schedulerAPI.listRuns(0, 500),
			])

			const depList = normalizeList(deps)
			const profList = normalizeList(profs)
			const roomList = normalizeList(rooms)
			const custodianList = normalizeList(custodians)
			const courseList = normalizeList(courses)
			const offList = normalizeList(offs)
			const runsList = normalizeList(runs)

			setDepartmentsById(Object.fromEntries(depList.map((d: any) => [String(d.id), d])))
			setProfessorsById(Object.fromEntries(profList.map((p: any) => [p.id, p])))
			setRoomsById(Object.fromEntries(roomList.map((r: any) => [r.id, r])))
			setCustodiansById(Object.fromEntries(custodianList.map((c: any) => [c.id, c])))
			setCoursesById(Object.fromEntries(courseList.map((c: any) => [c.id, c])))
			// Offerings are not mapped in endpoints.ts, so support both offering_id and id
			setOfferingsById(Object.fromEntries(offList.map((o: any) => [o.offering_id ?? o.id, o])))
			// Solver runs - map by id
			setSolverRunsById(Object.fromEntries(runsList.map((r: any) => [r.id, r])))

			setLookupsLoaded(true)
		} catch (e: any) {
			setLookupsError(e?.response?.data?.detail || 'Failed to load schedule reference data')
			setLookupsLoaded(false)
		}
	}

	const loadSchedules = async () => {
		try {
			setError('')
			const raw: RawSchedule[] = await scheduleAPI.listAll(0, 5000)
			setRawSchedules(raw || [])
		} catch (err: any) {
			const message = err?.response?.data?.detail || 'Failed to load schedules'
			setError(message)
		}
	}

	const loadAll = async () => {
		setIsLoading(true)
		try {
			await loadLookups()
			await loadSchedules()
		} finally {
			setIsLoading(false)
		}
	}

	const runOptions = useMemo(() => {
		const runs = Object.values(solverRunsById || {}) as any[]
		runs.sort((a, b) => (b?.id ?? 0) - (a?.id ?? 0))
		return runs
	}, [solverRunsById])

	const exportFilteredRawSchedules = useMemo(() => {
		if (exportScope === 'all') return rawSchedules
		if (exportScope === 'manual') {
			return (rawSchedules || []).filter((s) => s.schedule_source === 'manual' || !s.solver_run_id)
		}
		if (exportScope === 'generated') {
			return (rawSchedules || []).filter((s) => s.schedule_source === 'automated' || !!s.solver_run_id)
		}
		if (exportScope === 'run:latest') {
			const latest = runOptions[0]
			if (!latest?.id) return rawSchedules
			return (rawSchedules || []).filter((s) => s.solver_run_id === latest.id)
		}
		if (exportScope.startsWith('run:')) {
			const runId = Number(exportScope.slice('run:'.length))
			if (!Number.isFinite(runId)) return rawSchedules
			return (rawSchedules || []).filter((s) => s.solver_run_id === runId)
		}
		return rawSchedules
	}, [exportScope, rawSchedules, runOptions])

	const exportableProfessors = useMemo(() => {
		const ids = new Set<number>()
		for (const s of exportFilteredRawSchedules || []) {
			const offering = offeringsById[(s as any).offering_id]
			const pid = offering?.professor_id
			if (pid != null) ids.add(Number(pid))
		}

		const list = Array.from(ids)
			.map((id) => {
				const p = professorsById[id]
				return {
					id,
					label: p?.professor_name || `PROF#${id}`,
				}
			})
			.sort((a, b) => a.label.localeCompare(b.label))

		return list
	}, [exportFilteredRawSchedules, offeringsById, professorsById])

	useEffect(() => {
		// Keep instructor selection valid for the selected export scope.
		if (!exportProfessorId) return
		const current = Number(exportProfessorId)
		if (!Number.isFinite(current)) {
			setExportProfessorId('')
			return
		}
		if (!exportableProfessors.some((p) => p.id === current)) {
			setExportProfessorId('')
		}
	}, [exportProfessorId, exportableProfessors])

	useEffect(() => {
		// If we have runs, default to latest to reduce noise.
		if (scheduleFilter === 'latest' && runOptions.length === 0) {
			setScheduleFilter('all')
		}
		// eslint-disable-next-line react-hooks/exhaustive-deps
	}, [runOptions.length])

	useEffect(() => {
		// Keep the delete dropdown aligned with what the user is viewing.
		// This fixes cases where "Bulk Delete" targets a different run than the current filter.
		if (scheduleFilter === 'latest') {
			setDeleteScope('run:latest')
			return
		}
		if (scheduleFilter === 'all') {
			setDeleteScope('all_generated')
			return
		}
		const runId = Number(scheduleFilter)
		if (Number.isFinite(runId)) {
			setDeleteScope(`run:${runId}`)
		}
	}, [scheduleFilter])

	const filteredRawSchedules = useMemo(() => {
		if (scheduleFilter === 'all') return rawSchedules
		if (scheduleFilter === 'manual') {
			return (rawSchedules || []).filter((s) => s.schedule_source === 'manual' || !s.solver_run_id)
		}
		if (scheduleFilter === 'latest') {
			const latest = runOptions[0]
			if (!latest?.id) return rawSchedules
			return (rawSchedules || []).filter((s) => s.solver_run_id === latest.id)
		}
		const runId = Number(scheduleFilter)
		if (!Number.isFinite(runId)) return rawSchedules
		return (rawSchedules || []).filter((s) => s.solver_run_id === runId)
	}, [rawSchedules, runOptions, scheduleFilter])

	const schedules: ScheduleRow[] = useMemo(() => {
		const expanded = (filteredRawSchedules || []).map((s: any) => {
			const offering = offeringsById[s.offering_id]
			const course = offering ? coursesById[offering.course_id] : null
			const professor = offering ? professorsById[offering.professor_id] : null
			const department = offering?.department_id ? departmentsById[String(offering.department_id)] : null
			const room = roomsById[s.room_id]
			const custodian = room?.custodian_id ? custodiansById[room.custodian_id] : null
			const solverRun = s.solver_run_id ? solverRunsById[s.solver_run_id] : null

			const deptLabel = department
				? `${department.department_code} - ${department.department_name}`
				: 'Unknown Department'

			const yearLevel = course?.year_level ?? null
			const courseCode = course?.course_code ?? `COURSE#${offering?.course_id ?? '?'}`
			const courseName = course?.course_name ?? ''
			const units = (course as any)?.units ?? null
			const section = offering?.section_id ?? ''
			const profName = professor?.professor_name ?? `PROF#${offering?.professor_id ?? '?'}`
			const roomCode = room?.room_code ?? `ROOM#${s.room_id}`
			const custodianName = custodian
				? `${custodian.first_name ?? ''} ${custodian.last_name ?? ''}`.trim() || `CUST#${room?.custodian_id}`
				: 'Unassigned'
			const solverType = solverRun?.solver_type ?? null
			const ay = offering?.academic_year ?? null
			const academicYearPair = ay != null ? `${ay}-${ay + 1}` : '-'
			const expectedStudents = (offering as any)?.expected_student_count ?? null

			return {
				id: s.schedule_id,
				schedule_id: s.schedule_id,
				offering_id: Number(s.offering_id),
				department: deptLabel,
				year_level: yearLevel,
				academic_year: ay,
				semester: offering?.semester ?? null,
				academic_year_pair: academicYearPair,
				course_code: courseCode,
				course_name: courseName,
				expected_students: expectedStudents != null ? Number(expectedStudents) : null,
				units,
				section,
				professor: profName,
				room: roomCode,
				custodian: custodianName,
				day_of_week: s.day_of_week,
				start_time: s.start_time,
				end_time: s.end_time,
				meeting_type: s.meeting_type,
				schedule_source: s.schedule_source,
				solver_type: solverType,
				solver_run_id: s.solver_run_id ?? null,
				created_at: s.created_at,
			}
		})

		// Collapse duplicate rows that differ only by day_of_week (e.g., Monday+Wednesday at same time)
		type Bucket = {
			base: ScheduleRow
			days: string[]
		}
		const buckets = new Map<string, Bucket>()
		for (const row of expanded) {
			// Use offering_id as the primary key to avoid collapsing different offerings
			const key = [
				row.offering_id,
				row.room,
				row.start_time,
				row.end_time,
				row.meeting_type,
				row.solver_run_id ?? 'NA',
			].join('||')

			if (!buckets.has(key)) {
				buckets.set(key, { base: row, days: [row.day_of_week] })
				continue
			}
			buckets.get(key)!.days.push(row.day_of_week)
		}

		return Array.from(buckets.values()).map((b) => ({
			...b.base,
			days_list: b.days,
			day_of_week: formatDayPairing(b.days),
		}))
	}, [filteredRawSchedules, offeringsById, coursesById, professorsById, departmentsById, roomsById, custodiansById, solverRunsById])

	const CalendarView = ({ items }: { items: ScheduleRow[] }) => {
		const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
		const slots: Array<{ start: string; end: string; label: string }> = [
			{ start: '07:30', end: '09:00', label: '07:30 - 09:00' },
			{ start: '09:00', end: '10:30', label: '09:00 - 10:30' },
			{ start: '10:30', end: '12:00', label: '10:30 - 12:00' },
			{ start: '12:00', end: '13:30', label: '12:00 - 13:30' },
			{ start: '13:30', end: '15:00', label: '13:30 - 15:00' },
			{ start: '15:00', end: '16:30', label: '15:00 - 16:30' },
			{ start: '16:30', end: '18:00', label: '16:30 - 18:00' },
			{ start: '18:00', end: '19:30', label: '18:00 - 19:30' },
			{ start: '19:30', end: '21:00', label: '19:30 - 21:00' },
		]

		const normalizeTime = (value: string) => {
			const s = String(value || '')
			// API returns HH:MM:SS; show/compare using HH:MM.
			return s.length >= 5 ? s.slice(0, 5) : s
		}

		const eventsFor = (day: string, slotStart: string) => {
			return (items || []).filter((it) => {
				const itDays = it.days_list && it.days_list.length > 0 ? it.days_list : [it.day_of_week]
				const matchesDay = (itDays || []).some((d) => String(d).toLowerCase() === day.toLowerCase())
				return matchesDay && normalizeTime(it.start_time) === slotStart
			})
		}

		return (
			<div className="p-3">
				<div className="overflow-x-auto">
					<div className="min-w-[900px] border border-gray-200 rounded-lg">
						<div className="grid grid-cols-7 bg-gray-50 border-b border-gray-200">
							<div className="p-2 text-sm font-semibold text-gray-700">Time</div>
							{days.map((d) => (
								<div key={d} className="p-2 text-sm font-semibold text-gray-700 border-l border-gray-200">
									{d}
								</div>
							))}
						</div>

						{slots.map((slot) => (
							<div key={slot.start} className="grid grid-cols-7 border-b border-gray-200 last:border-b-0">
								<div className="p-2 text-xs text-gray-600 bg-gray-50">{slot.label}</div>
								{days.map((day) => {
									const dayEvents = eventsFor(day, slot.start)
									return (
										<div key={day} className="p-2 border-l border-gray-200">
											{dayEvents.length === 0 ? (
												<div className="text-xs text-gray-300">—</div>
											) : (
												<div className="space-y-1">
													{dayEvents.map((ev) => (
														<div
															key={`${ev.offering_id}||${day}||${slot.start}||${ev.room}||${ev.meeting_type}`}
															className="rounded border border-gray-200 bg-white px-2 py-1"
														>
															<div className="flex items-start justify-between gap-2">
																		<div className="text-xs font-semibold text-gray-800 truncate" title={ev.course_code}>
																			{ev.course_code}
																		</div>
																<div className="text-[11px] text-gray-500 whitespace-nowrap" title={`${normalizeTime(ev.start_time)} - ${normalizeTime(ev.end_time)}`}>
																	{normalizeTime(ev.start_time)}-{normalizeTime(ev.end_time)}
																</div>
															</div>
																	{ev.section ? (
																		<div className="text-[11px] text-gray-700" title={`Section ${ev.section}`}>Section {ev.section}</div>
																	) : null}
															{ev.course_name ? (
																<div className="text-[11px] text-gray-700 truncate" title={ev.course_name}>
																	{ev.course_name}
																</div>
															) : null}
															<div className="text-[11px] text-gray-600 truncate" title={ev.professor}>
																{ev.professor}
															</div>
															<div className="text-[11px] text-gray-600">
																<span className="font-medium" title={ev.room}>{ev.room}</span>
																<span className="text-gray-400"> • </span>
																<span className="capitalize" title={ev.meeting_type}>{ev.meeting_type}</span>
															</div>
														</div>
													))}
												</div>
											)}
										</div>
									)
								})}
							</div>
						))}
					</div>
				</div>
			</div>
		)
	}

	const columns: Column<ScheduleRow>[] = [
		{ header: 'Course', key: 'course_code', width: '120px' },
		{ header: 'Course Name', key: 'course_name' },
		{ header: 'Section', key: 'section', width: '80px', render: (v) => (v ? String(v) : '-') },
		{ header: 'Expected', key: 'expected_students', width: '90px', render: (v) => (v != null ? String(v) : '-') },
		{ header: 'Professor', key: 'professor', width: '160px' },
		{ header: 'Room', key: 'room', width: '80px' },
		{ header: 'Custodian', key: 'custodian', width: '160px' },
		{ header: 'Day(s)', key: 'day_of_week', width: '100px' },
		{ header: 'Time', key: 'start_time', width: '140px', render: (_, row) => `${row.start_time} - ${row.end_time}` },
		{ header: 'Type', key: 'meeting_type', width: '90px', render: (v) => v === 'lecture' ? 'Lec' : v === 'lab' ? 'Lab' : String(v) },
	]

	const [expandedGroups, setExpandedGroups] = useState<Record<string, boolean>>({})

	type VersionGroup = {
		key: string
		version_label: string
		solver_run_id: number | null
		items: ScheduleRow[]
	}
	type YearGroup = {
		key: string
		year_level: number | null
		versions: VersionGroup[]
	}
	type DepartmentGroup = {
		key: string
		department: string
		years: YearGroup[]
	}

	const grouped = useMemo(() => {
		// Department → Year Level → Schedule Version (manual / run)
		const deptMap = new Map<string, Map<string, Map<string, VersionGroup>>>()

		const normalizeSection = (value: any) => String(value || '').trim()

		for (const s of schedules) {
			const dept = s.department || 'Unknown Department'
			const year = s.year_level ?? null
			const yearKey = year == null ? 'NA' : String(year)
			const versionLabel = s.schedule_source === 'manual' || !s.solver_run_id ? 'Manual' : `Run #${s.solver_run_id}`
			const versionKey = versionLabel

			if (!deptMap.has(dept)) deptMap.set(dept, new Map())
			const yearMap = deptMap.get(dept)!
			if (!yearMap.has(yearKey)) yearMap.set(yearKey, new Map())
			const versionMap = yearMap.get(yearKey)!
			if (!versionMap.has(versionKey)) {
				versionMap.set(versionKey, {
					key: `ver::${dept}||${yearKey}||${versionKey}`,
					version_label: versionLabel,
					solver_run_id: s.solver_run_id ?? null,
					items: [],
				})
			}
			versionMap.get(versionKey)!.items.push({
				...s,
				section: normalizeSection(s.section),
			})
		}

		const departments: DepartmentGroup[] = []
		for (const [dept, yearMap] of deptMap.entries()) {
			const years: YearGroup[] = []
			for (const [yearKey, versionMap] of yearMap.entries()) {
				const versions = Array.from(versionMap.values())
				versions.sort((a, b) => {
					// Solver runs first (higher id first), manual last
					const aRun = a.solver_run_id ?? -1
					const bRun = b.solver_run_id ?? -1
					if (aRun !== bRun) return bRun - aRun
					return a.version_label.localeCompare(b.version_label)
				})

				years.push({
					key: `year::${dept}||${yearKey}`,
					year_level: yearKey === 'NA' ? null : Number(yearKey),
					versions,
				})
			}
			years.sort((a, b) => (a.year_level ?? 999) - (b.year_level ?? 999))
			departments.push({ key: `dept::${dept}`, department: dept, years })
		}
		departments.sort((a, b) => a.department.localeCompare(b.department))
		return departments
	}, [schedules])

	const toggleGroup = (key: string, defaultExpanded = true) => {
		setExpandedGroups((prev) => {
			const current = prev[key] ?? defaultExpanded
			return { ...prev, [key]: !current }
		})
	}

	const deleteVersion = async (runId: number) => {
		if (!window.confirm(`Delete solver run #${runId} and all its generated schedules?`)) return
		try {
			setIsLoading(true)
			await schedulerAPI.deleteRun(runId)
			// If the user was filtering by this run, fall back.
			if (String(runId) === String(scheduleFilter)) {
				setScheduleFilter('latest')
			}
			await loadAll()
		} catch (err: any) {
			const message = err?.response?.data?.detail || 'Failed to delete solver run'
			setError(message)
		} finally {
			setIsLoading(false)
		}
	}

	const bulkDeleteGenerated = async () => {
		try {
			setError('')

			const params: any = {}
			let label = 'all generated schedules'

			if (deleteScope === 'all_generated') {
				// no filters
			} else if (deleteScope === 'run:latest') {
				const latest = runOptions[0]
				if (!latest?.id) {
					setError('No solver runs available to target latest run.')
					return
				}
				params.solver_run_id = latest.id
				label = `generated schedules from latest run (#${latest.id})`
			} else if (deleteScope.startsWith('run:')) {
				const runId = Number(deleteScope.slice('run:'.length))
				if (!Number.isFinite(runId)) {
					setError('Invalid run selected for bulk delete.')
					return
				}
				params.solver_run_id = runId
				label = `generated schedules from run #${runId}`
			}

			if (!window.confirm(`Delete ${label}? This will not delete manual schedules.`)) return
			setIsLoading(true)
			const res = await scheduleAPI.deleteGenerated(params)
			await loadSchedules()
			addNotification('success', `Deleted ${res?.deleted ?? 0} schedule(s).`)
		} catch (err: any) {
			const message = err?.response?.data?.detail || 'Failed to bulk delete generated schedules'
			setError(message)
		} finally {
			setIsLoading(false)
		}
	}

	const { addNotification } = useUIStore()

	const downloadExcel = async () => {
		try {
			setError('')
			setIsLoading(true)

			const params: any = {}
			let label = 'all'

			if (exportScope === 'all') {
				// no filters – export everything
			} else if (exportScope === 'manual') {
				params.schedule_source = 'manual'
				label = 'manual'
			} else if (exportScope === 'generated') {
				params.schedule_source = 'automated'
				label = 'generated'
			} else if (exportScope === 'run:latest') {
				const latest = runOptions[0]
				if (!latest?.id) {
					setError('No solver runs available to export.')
					setIsLoading(false)
					return
				}
				params.solver_run_id = latest.id
				label = `run-${latest.id}`
			} else if (exportScope.startsWith('run:')) {
				const runId = Number(exportScope.slice('run:'.length))
				if (!Number.isFinite(runId)) {
					setError('Invalid run selected for export.')
					setIsLoading(false)
					return
				}
				params.solver_run_id = runId
				label = `run-${runId}`
			}

			const { blob, filename } = await scheduleAPI.exportExcel(params)
			const url = window.URL.createObjectURL(blob)
			const a = document.createElement('a')
			a.href = url
			a.download = filename || `schedules_${label}.xlsx`
			document.body.appendChild(a)
			a.click()
			a.remove()
			window.URL.revokeObjectURL(url)
		} catch (err: any) {
			const message = err?.response?.data?.detail || 'Failed to download Excel'
			setError(message)
		} finally {
			setIsLoading(false)
		}
	}

	const downloadInstructorExcel = async () => {
		try {
			setError('')
			const profIdNum = Number(exportProfessorId)
			if (!Number.isFinite(profIdNum) || profIdNum <= 0) {
				setError('Select an instructor to export.')
				return
			}

			setIsLoading(true)

			const params: any = {}
			let label = 'all'

			if (exportScope === 'all') {
				// no filters
			} else if (exportScope === 'manual') {
				params.schedule_source = 'manual'
				label = 'manual'
			} else if (exportScope === 'generated') {
				params.schedule_source = 'automated'
				label = 'generated'
			} else if (exportScope === 'run:latest') {
				const latest = runOptions[0]
				if (!latest?.id) {
					setError('No solver runs available to export.')
					setIsLoading(false)
					return
				}
				params.solver_run_id = latest.id
				label = `run-${latest.id}`
			} else if (exportScope.startsWith('run:')) {
				const runId = Number(exportScope.slice('run:'.length))
				if (!Number.isFinite(runId)) {
					setError('Invalid run selected for export.')
					setIsLoading(false)
					return
				}
				params.solver_run_id = runId
				label = `run-${runId}`
			}

			const { blob, filename } = await scheduleAPI.exportInstructorExcel(profIdNum, params)
			const url = window.URL.createObjectURL(blob)
			const a = document.createElement('a')
			a.href = url
			a.download = filename || `instructor_schedule_prof-${profIdNum}_${label}.xlsx`
			document.body.appendChild(a)
			a.click()
			a.remove()
			window.URL.revokeObjectURL(url)
			addNotification('success', 'Instructor schedule downloaded')
		} catch (err: any) {
			const message = err?.response?.data?.detail || 'Failed to download instructor schedule'
			setError(message)
		} finally {
			setIsLoading(false)
		}
	}

	return (
		<div className="space-y-6">
			{/* Header Card with Filter and Refresh */}
			<div className="card">
				<div className="flex flex-col gap-4">
					{/* Title row */}
					<div className="flex items-center gap-2">
						<span className="text-2xl">📅</span>
						<h2 className="text-xl font-bold">View Schedules</h2>
					</div>

					{/* Controls – wrap nicely */}
					<div className="flex flex-wrap items-center gap-3">
						{/* View toggle */}
						<div className="inline-flex rounded-lg border border-gray-300 overflow-hidden">
							<button
								type="button"
								onClick={() => setViewMode('table')}
								className={`px-3 py-2 text-sm ${viewMode === 'table' ? 'bg-gray-100 font-semibold' : 'bg-white'}`}
							>
								Table
							</button>
							<button
								type="button"
								onClick={() => setViewMode('calendar')}
								className={`px-3 py-2 text-sm border-l border-gray-300 ${viewMode === 'calendar' ? 'bg-gray-100 font-semibold' : 'bg-white'}`}
							>
								Calendar
							</button>
						</div>

						{/* Filter dropdown */}
						<div className="flex items-center gap-2">
							<label className="text-sm text-gray-700 whitespace-nowrap">Filter:</label>
							<select
								value={scheduleFilter}
								onChange={(e) => setScheduleFilter(e.target.value)}
								className="px-3 py-2 border border-gray-300 rounded-lg text-sm min-w-[180px]"
							>
								<option value="latest">Latest Run</option>
								<option value="all">All Schedules</option>
								<option value="manual">Manual Only</option>
								{runOptions.map((r: any) => (
									<option key={r.id} value={String(r.id)}>
										Run #{r.id} — {(r.solver_type || '').toUpperCase()} — SY {r.academic_year ? `${r.academic_year}-${r.academic_year + 1}` : '-'}
									</option>
								))}
							</select>
						</div>

						{/* Refresh button */}
						<button
							type="button"
							onClick={() => void loadAll()}
							disabled={isLoading}
							className="btn btn-secondary flex items-center gap-2"
						>
							<RefreshCw size={16} className={isLoading ? 'animate-spin' : ''} />
							Refresh
						</button>
					</div>

					{/* Export & Delete row */}
					<div className="flex flex-wrap items-center gap-3 pt-3 border-t border-gray-200">
						{/* Export scope dropdown + button */}
						<div className="flex items-center gap-2">
							<label className="text-sm text-gray-700 whitespace-nowrap">Export:</label>
							<select
								value={exportScope}
								onChange={(e) => setExportScope(e.target.value)}
								className="px-3 py-2 border border-gray-300 rounded-lg text-sm min-w-[180px]"
							>
								<option value="run:latest">Latest Run</option>
								{runOptions.map((r: any) => (
									<option key={`exp-${r.id}`} value={`run:${r.id}`}>
										Run #{r.id}
									</option>
								))}
								<option value="generated">Generated (All)</option>
								<option value="manual">Manual (All)</option>
								<option value="all">All Schedules</option>
							</select>
							<button
								type="button"
								onClick={() => void downloadExcel()}
								disabled={isLoading}
								className="btn btn-secondary"
							>
								Download Excel
							</button>
						</div>

						{/* Instructor export */}
						<div className="flex items-center gap-2">
							<label className="text-sm text-gray-700 whitespace-nowrap">Instructor:</label>
							<select
								value={exportProfessorId}
								onChange={(e) => setExportProfessorId(e.target.value)}
								className="px-3 py-2 border border-gray-300 rounded-lg text-sm min-w-[220px]"
							>
								<option value="">Select instructor…</option>
								{exportableProfessors.map((p) => (
									<option key={`prof-exp-${p.id}`} value={String(p.id)}>
										{p.label}
									</option>
								))}
							</select>
							<button
								type="button"
								onClick={() => void downloadInstructorExcel()}
								disabled={isLoading || !exportProfessorId}
								className="btn btn-secondary"
							>
								Download Instructor Excel
							</button>
						</div>

						{/* Delete scope dropdown + button */}
						<div className="flex items-center gap-2">
							<label className="text-sm text-gray-700 whitespace-nowrap">Delete:</label>
							<select
								value={deleteScope}
								onChange={(e) => setDeleteScope(e.target.value)}
								className="px-3 py-2 border border-gray-300 rounded-lg text-sm min-w-[180px]"
							>
								<option value="run:latest">Generated (Latest Run)</option>
								{runOptions.map((r: any) => (
									<option key={`del-${r.id}`} value={`run:${r.id}`}>
										Generated (Run #{r.id})
									</option>
								))}
								<option value="all_generated">Generated (All)</option>
							</select>
							<button
								type="button"
								onClick={() => void bulkDeleteGenerated()}
								disabled={isLoading}
								className="btn btn-secondary text-red-600 hover:bg-red-50"
								title="Bulk delete generated (automated) schedules"
							>
								Bulk Delete
							</button>
						</div>
					</div>
				</div>
			</div>

			{error && (
				<div className="p-4 bg-red-50 border border-red-200 text-red-700 rounded-lg">
					{error}
				</div>
			)}
			{lookupsError && (
				<div className="p-4 bg-red-50 border border-red-200 text-red-700 rounded-lg">
					{lookupsError}
				</div>
			)}

			{grouped.length === 0 ? (
				<div className="card text-center py-12">
					<div className="text-6xl mb-4">📭</div>
					<h3 className="text-xl font-semibold text-gray-700 mb-2">No Schedules Found</h3>
					<p className="text-gray-500">
						{scheduleFilter === 'latest' && runOptions.length === 0
							? 'No solver runs have been executed yet. Go to the Scheduler page to generate schedules.'
							: scheduleFilter === 'manual'
							? 'No manual schedules have been uploaded yet.'
							: 'No schedules match the current filter.'}
					</p>
				</div>
			) : (
				grouped.map((dept) => {
					const deptExpanded = expandedGroups[dept.key] ?? true
					const totalItems = dept.years.reduce(
						(sum, yr) =>
							sum + yr.versions.reduce((sv, v) => sv + v.items.length, 0),
						0,
					)
					return (
						<div key={dept.key} className="card border-l-4 border-l-blue-500">
							{/* Department Header */}
							<button
								type="button"
								onClick={() => toggleGroup(dept.key, true)}
								className="w-full text-left"
							>
								<div className="flex items-center justify-between gap-3">
									<div className="flex items-center gap-3">
										{deptExpanded ? <ChevronDown size={20} className="text-gray-500" /> : <ChevronRight size={20} className="text-gray-500" />}
										<Building2 size={24} className="text-blue-600" />
										<div>
											<div className="text-lg font-bold text-gray-800">{dept.department}</div>
											<div className="text-sm text-gray-500">
												{dept.years.length} year level(s) • {totalItems} schedule(s)
											</div>
										</div>
									</div>
								</div>
							</button>

							{deptExpanded && (
								<div className="mt-4 ml-6 space-y-4">
									{dept.years.map((yr) => {
										const yrExpanded = expandedGroups[yr.key] ?? true
										const yrItems = yr.versions.reduce((sv, v) => sv + v.items.length, 0)
										return (
											<div key={yr.key} className="border-l-2 border-l-purple-300 pl-4">
												{/* Year Level Header */}
												<button
													type="button"
													onClick={() => toggleGroup(yr.key, true)}
													className="w-full text-left mb-3"
												>
													<div className="flex items-center gap-2">
														{yrExpanded ? <ChevronDown size={16} className="text-gray-400" /> : <ChevronRight size={16} className="text-gray-400" />}
														<GraduationCap size={18} className="text-purple-600" />
														<span className="font-semibold text-gray-700">
															Year {yr.year_level ?? 'N/A'}
														</span>
														<span className="text-sm text-gray-500">({yrItems} schedules)</span>
													</div>
												</button>

												{yrExpanded && (
													<div className="space-y-3">
															{yr.versions.map((ver) => {
																const verExpanded = expandedGroups[ver.key] ?? true
																const isManual = ver.solver_run_id == null
																return (
																	<div key={ver.key} className={`rounded-lg border ${isManual ? 'border-green-200 bg-green-50' : 'border-gray-200 bg-gray-50'}`}>
																		{/* Version Header */}
																		<div className="p-3 flex items-center justify-between">
																			<button
																				type="button"
																				onClick={() => toggleGroup(ver.key, true)}
																				className="flex items-center gap-2 text-left"
																			>
																				{verExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
																				<FileText size={16} className={isManual ? 'text-green-600' : 'text-gray-600'} />
																				<span className="font-medium">{ver.version_label}</span>
																				<span className="text-sm text-gray-500">({ver.items.length} items)</span>
																			</button>
																			<div className="flex items-center gap-2">
																				{!isManual && (
																					<button
																						type="button"
																						className="btn btn-sm text-red-600 hover:bg-red-100 flex items-center gap-1 px-2 py-1 rounded"
																						onClick={() => void deleteVersion(ver.solver_run_id as number)}
																					>
																						<Trash2 size={14} />
																						Delete
																					</button>
																				)}
																			</div>
																		</div>

																	{verExpanded && (
																			<div className="border-t border-gray-200">
																				{viewMode === 'table' ? (
																					<DataTable
																						title={undefined}
																						data={ver.items}
																						columns={columns}
																						isLoading={isLoading || !lookupsLoaded}
																					/>
																				) : (
																					<CalendarView items={ver.items} />
																				)}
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
					)
				})
			)}
		</div>
	)
}
