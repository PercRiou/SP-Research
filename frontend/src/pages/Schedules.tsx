import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
	RefreshCw,
	ChevronDown,
	ChevronRight,
	Building2,
	GraduationCap,
	Download,
	Trash2,
	Maximize2,
	Minimize2,
} from 'lucide-react'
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
	pay_units: number | null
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
	// Snapshot fields (historical display)
	professor_id_snapshot?: number | null
	professor_name_snapshot?: string | null
	course_code_snapshot?: string | null
	course_name_snapshot?: string | null
	section_id_snapshot?: string | null
	day_of_week: string
	start_time: string
	end_time: string
	meeting_type: string
	schedule_source: string
	solver_run_id?: number | null
	created_at?: string
}

export default function Schedules() {
	const [searchParams] = useSearchParams()
	const [rawSchedules, setRawSchedules] = useState<RawSchedule[]>([])
	const [isLoading, setIsLoading] = useState(false)
	const [error, setError] = useState('')
	const [lookupsLoaded, setLookupsLoaded] = useState(false)
	const [lookupsError, setLookupsError] = useState<string>('')
	// Selected run to display. Defaulted once solver runs are loaded.
	const [selectedRunId, setSelectedRunId] = useState<string>('')
	const [viewMode, setViewMode] = useState<'table' | 'calendar'>('table')
	const [deleteScope, setDeleteScope] = useState<string>('run:latest')
	const [exportScope, setExportScope] = useState<string>('run:latest')
	const [exportProfessorId, setExportProfessorId] = useState<string>('')

	const handleRunChange = (nextRunId: string) => {
		setSelectedRunId(nextRunId)
		const runId = Number(nextRunId)
		if (Number.isFinite(runId) && runId > 0) {
			setExportScope(`run:${runId}`)
			setDeleteScope(`run:${runId}`)
		}
	}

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
		if (Array.isArray(data.value)) return data.value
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

	const runIdsWithSchedules = useMemo(() => {
		const ids = new Set<number>()
		for (const s of rawSchedules || []) {
			const id = Number((s as any)?.solver_run_id)
			if (Number.isFinite(id) && id > 0) ids.add(id)
		}
		return ids
	}, [rawSchedules])

	const runOptions = useMemo(() => {
		const runs = Object.values(solverRunsById || {}) as any[]
		// Allow viewing runs that have schedules saved, even if their status isn't "completed".
		// This prevents the Schedules page from looking "broken" when a run is marked failed
		// but still persisted schedules (e.g., crash-after-persist or timeout paths).
		const eligible = (runs || []).filter((r: any) => {
			const id = Number(r?.id)
			if (!Number.isFinite(id) || id <= 0) return false
			return String(r?.status) === 'completed' || runIdsWithSchedules.has(id)
		})
		eligible.sort((a, b) => (b?.id ?? 0) - (a?.id ?? 0))
		return eligible
	}, [solverRunsById, runIdsWithSchedules])

	const latestRunnableRun = useMemo(() => {
		return (runOptions || [])[0] || null
	}, [runOptions])

	const runIdFromUrl = useMemo(() => {
		const raw = searchParams.get('runId')
		if (!raw) return null
		const n = Number(raw)
		if (!Number.isFinite(n) || n <= 0) return null
		return n
	}, [searchParams])

	useEffect(() => {
		// If the user navigates here from Solver preview, prefer that runId.
		// Only apply it once and only if it's a valid option in this page.
		if (selectedRunId) return
		if (!runIdFromUrl) return
		if (!runOptions || runOptions.length === 0) return
		const exists = runOptions.some((r: any) => Number(r?.id) === runIdFromUrl)
		if (!exists) return
		setSelectedRunId(String(runIdFromUrl))
		setDeleteScope(`run:${runIdFromUrl}`)
		setExportScope(`run:${runIdFromUrl}`)
	}, [runIdFromUrl, runOptions, selectedRunId])

	const exportFilteredRawSchedules = useMemo(() => {
		if (exportScope === 'all') return rawSchedules
		if (exportScope === 'manual') {
			return (rawSchedules || []).filter((s) => s.schedule_source === 'manual' || !s.solver_run_id)
		}
		if (exportScope === 'generated') {
			return (rawSchedules || []).filter((s) => s.schedule_source === 'automated' || !!s.solver_run_id)
		}
		if (exportScope === 'run:latest') {
			const latest = latestRunnableRun || runOptions[0]
			if (!latest?.id) return rawSchedules
			return (rawSchedules || []).filter((s) => s.solver_run_id === latest.id)
		}
		if (exportScope.startsWith('run:')) {
			const runId = Number(exportScope.slice('run:'.length))
			if (!Number.isFinite(runId)) return rawSchedules
			return (rawSchedules || []).filter((s) => s.solver_run_id === runId)
		}
		return rawSchedules
	}, [exportScope, rawSchedules, runOptions, latestRunnableRun])

	// Keep the memoized list “used” (TypeScript noUnusedLocals) even when export actions
	// are conditionally wired below in the file.
	void exportFilteredRawSchedules

	const exportableProfessors = useMemo(() => {
		// Show all instructors (not just those present in the current schedule scope).
		// Dedupe by employee_id (same instructor can exist as multiple Professor rows across departments).
		const byKey = new Map<string, { id: number; label: string }>()
		for (const pAny of Object.values(professorsById || {}) as any[]) {
			if (!pAny) continue
			// professorAPI maps backend professor_id -> id
			const id = Number(pAny.id)
			if (!Number.isFinite(id)) continue
			const employeeId = pAny?.employee_id ? String(pAny.employee_id) : ''
			const key = employeeId ? `emp:${employeeId}` : `id:${id}`
			const baseLabel = pAny?.professor_name || `PROF#${id}`
			const label = employeeId ? `${baseLabel} (${employeeId})` : baseLabel
			const existing = byKey.get(key)
			if (!existing || id < existing.id) {
				byKey.set(key, { id, label })
			}
		}

		return Array.from(byKey.values()).sort((a, b) => a.label.localeCompare(b.label))
	}, [professorsById])

	useEffect(() => {
		// Default to the latest run that is viewable in this page.
		if (selectedRunId) return
		if (!latestRunnableRun?.id) return
		setSelectedRunId(String(latestRunnableRun.id))
		setDeleteScope(`run:${latestRunnableRun.id}`)
		setExportScope(`run:${latestRunnableRun.id}`)
	}, [latestRunnableRun?.id, selectedRunId])

	const filteredRawSchedules = useMemo(() => {
		const runId = Number(selectedRunId)
		if (!Number.isFinite(runId) || runId <= 0) return []
		return (rawSchedules || []).filter((s) => s.solver_run_id === runId)
	}, [rawSchedules, selectedRunId])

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
				: 'Unknown Program'

			const yearLevel = course?.year_level ?? null
			// Prefer snapshot fields so historical runs don't change when offerings/courses are edited.
			const courseCode = s.course_code_snapshot || course?.course_code || `COURSE#${offering?.course_id ?? '?'}`
			const courseName = s.course_name_snapshot || course?.course_name || ''
			const units = (course as any)?.units ?? null
			const payUnits = (course as any)?.pay_units ?? units
			const section = s.section_id_snapshot || offering?.section_id || ''
			const profName = s.professor_name_snapshot || professor?.professor_name || `PROF#${offering?.professor_id ?? s.professor_id_snapshot ?? '?'}`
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
				pay_units: payUnits != null ? Number(payUnits) : null,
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

		// 30-minute calendar grid with overlap rendering.
		const GRID_MINUTES = 30
		const ROW_HEIGHT_PX = 28
		const PX_PER_MINUTE = ROW_HEIGHT_PX / GRID_MINUTES

		const normalizeTime = (value: string) => {
			const s = String(value || '')
			// API returns HH:MM:SS; show/compare using HH:MM.
			return s.length >= 5 ? s.slice(0, 5) : s
		}

		const toMinutes = (hhmm: string) => {
			const [h, m] = String(hhmm || '').split(':')
			const hh = Number(h || 0)
			const mm = Number(m || 0)
			return hh * 60 + mm
		}

		const formatHHMM = (mins: number) => {
			const h = Math.floor(Math.max(0, mins) / 60)
			const m = Math.floor(Math.max(0, mins) % 60)
			return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`
		}

		const floorToGrid = (mins: number) => Math.floor(mins / GRID_MINUTES) * GRID_MINUTES
		const ceilToGrid = (mins: number) => Math.ceil(mins / GRID_MINUTES) * GRID_MINUTES

		type DayEvent = {
			id: string
			day: string
			startMin: number
			endMin: number
			item: ScheduleRow
			col: number
			cols: number
		}

		const allDayEvents = useMemo(() => {
			const list: DayEvent[] = []
			for (const it of items || []) {
				const st = normalizeTime(it.start_time)
				const et = normalizeTime(it.end_time)
				if (!st || !et) continue
				const startMin = toMinutes(st)
				const endMin = toMinutes(et)
				if (!Number.isFinite(startMin) || !Number.isFinite(endMin) || endMin <= startMin) continue
				const itDays = it.days_list && it.days_list.length > 0 ? it.days_list : [it.day_of_week]
				for (const d of itDays || []) {
					const day = String(d)
					if (!day) continue
					list.push({
						id: `${it.offering_id}||${day}||${st}||${et}||${it.room}||${it.meeting_type}`,
						day,
						startMin,
						endMin,
						item: it,
						col: 0,
						cols: 1,
					})
				}
			}
			return list
		}, [items])

		const timeBounds = useMemo(() => {
			let minStart = Infinity
			let maxEnd = -Infinity
			for (const ev of allDayEvents) {
				minStart = Math.min(minStart, ev.startMin)
				maxEnd = Math.max(maxEnd, ev.endMin)
			}

			// Fallback range if nothing is scheduled.
			if (!Number.isFinite(minStart) || !Number.isFinite(maxEnd)) {
				minStart = toMinutes('07:00')
				maxEnd = toMinutes('21:00')
			}

			// Round to the 30-min grid.
			const start = floorToGrid(minStart)
			const end = ceilToGrid(maxEnd)
			// Keep a minimum visible window.
			return {
				startMin: start,
				endMin: Math.max(end, start + 6 * 60),
			}
		}, [allDayEvents])

		const timeSlots = useMemo(() => {
			const list: number[] = []
			for (let t = timeBounds.startMin; t <= timeBounds.endMin; t += GRID_MINUTES) {
				list.push(t)
			}
			return list
		}, [timeBounds])

		const overlaps = (a: DayEvent, b: DayEvent) => a.startMin < b.endMin && b.startMin < a.endMin

		const layoutByDay = useMemo(() => {
			const dayMap = new Map<string, DayEvent[]>()
			for (const d of days) dayMap.set(d, [])
			for (const ev of allDayEvents) {
				const canonicalDay = days.find((d) => d.toLowerCase() === ev.day.toLowerCase())
				if (!canonicalDay) continue
				dayMap.get(canonicalDay)!.push({ ...ev })
			}

			const assignLayout = (events: DayEvent[]) => {
				if (events.length === 0) return []
				// Build overlap-connected components.
				const n = events.length
				const adj: number[][] = Array.from({ length: n }, () => [])
				for (let i = 0; i < n; i++) {
					for (let j = i + 1; j < n; j++) {
						if (overlaps(events[i], events[j])) {
							adj[i].push(j)
							adj[j].push(i)
						}
					}
				}

				const seen = new Array(n).fill(false)
				for (let i = 0; i < n; i++) {
					if (seen[i]) continue
					// Collect component
					const stack = [i]
					seen[i] = true
					const idxs: number[] = []
					while (stack.length) {
						const cur = stack.pop()!
						idxs.push(cur)
						for (const nb of adj[cur]) {
							if (seen[nb]) continue
							seen[nb] = true
							stack.push(nb)
						}
					}

					const component = idxs.map((k) => events[k])
					component.sort((a, b) => a.startMin - b.startMin || b.endMin - a.endMin)
					const colEnd: number[] = []
					let colsUsed = 0
					for (const ev of component) {
						let col = 0
						for (; col < colEnd.length; col++) {
							if (colEnd[col] <= ev.startMin) break
						}
						if (col === colEnd.length) colEnd.push(ev.endMin)
						else colEnd[col] = ev.endMin
						ev.col = col
						colsUsed = Math.max(colsUsed, col + 1)
					}
					for (const ev of component) ev.cols = colsUsed
				}

				return events
			}

			const out: Record<string, DayEvent[]> = {}
			for (const d of days) {
				const evs = dayMap.get(d) || []
				evs.sort((a, b) => a.startMin - b.startMin || b.endMin - a.endMin)
				out[d] = assignLayout(evs)
			}
			return out
		}, [allDayEvents, days])

		const totalHeight = Math.max(0, (timeBounds.endMin - timeBounds.startMin) * PX_PER_MINUTE)

		return (
			<div className="p-3">
				<div className="overflow-auto max-h-[70vh]">
					<div className="min-w-[980px] border border-gray-200 rounded-lg bg-white">
						<div className="grid grid-cols-7 bg-gray-50 border-b border-gray-200 sticky top-0 z-10">
							<div className="p-2 text-sm font-semibold text-gray-800 sticky left-0 z-20 bg-gray-50 border-r border-gray-200">Time</div>
							{days.map((d) => (
								<div key={d} className="p-2 text-sm font-semibold text-gray-800 border-l border-gray-200">
									{d}
								</div>
							))}
						</div>

						<div className="grid grid-cols-7">
							{/* Time column */}
							<div className="bg-gray-50 sticky left-0 z-10 border-r border-gray-200">
								{timeSlots.map((t, idx) => {
									const isHour = t % 60 === 0
									return (
										<div
											key={`t-${t}`}
											className={`px-2 text-xs font-mono border-b ${isHour ? 'border-gray-300 text-gray-800 font-semibold' : 'border-gray-200 text-gray-600'} ${idx % 2 === 1 ? 'bg-gray-50/30' : ''}`}
											style={{ height: ROW_HEIGHT_PX }}
										>
											{formatHHMM(t)}
										</div>
									)
								})}
							</div>

							{/* Day columns */}
							{days.map((day) => {
								const dayEvents = layoutByDay[day] || []
								return (
									<div key={day} className="relative border-l border-gray-200" style={{ height: totalHeight }}>
										{/* Background grid lines */}
										<div className="absolute inset-0 pointer-events-none">
											{timeSlots.map((t, idx) => {
												const isHour = t % 60 === 0
												return (
													<div
														key={`g-${day}-${t}`}
														className={`border-b ${isHour ? 'border-gray-300' : 'border-gray-200'} ${idx % 2 === 1 ? 'bg-gray-50/30' : ''}`}
														style={{ height: ROW_HEIGHT_PX }}
													/>
												)
											})}
										</div>

										{dayEvents.length === 0 ? (
											<div className="absolute inset-0 flex items-center justify-center text-xs text-gray-300">—</div>
										) : (
											dayEvents.map((ev) => {
												const top = (ev.startMin - timeBounds.startMin) * PX_PER_MINUTE
												const height = Math.max(18, (ev.endMin - ev.startMin) * PX_PER_MINUTE - 2)
												const showSectionLine = height >= 62
												const showRoomAndTypeLine = height >= 34
												const showProfessorOwnLine = height >= 48
												const cols = Math.max(1, ev.cols || 1)
												const col = Math.max(0, ev.col || 0)
												const widthPct = 100 / cols
												const leftPct = col * widthPct
												const gapPx = 4
												const isLab = String(ev.item.meeting_type || '').toLowerCase() === 'lab'
												const accentClass = isLab ? 'border-l-gray-500' : 'border-l-gray-800'
												const roomAndType = `${ev.item.room} • ${String(ev.item.meeting_type || '').toLowerCase()}`
												const compactLine = ev.item.professor ? `${roomAndType} • ${ev.item.professor}` : roomAndType
												return (
													<div
														key={ev.id}
														className={`absolute rounded-md border border-gray-200 bg-white px-2 py-1 overflow-hidden border-l-4 ${accentClass} hover:border-gray-300`}
														style={{
															top,
															height,
															left: `calc(${leftPct}% + ${col * gapPx}px)`,
															width: `calc(${widthPct}% - ${gapPx}px)`,
													}}
													>
														<div className="flex items-start justify-between gap-2">
															<div className="text-xs font-semibold text-gray-800 truncate" title={ev.item.course_code}>
																{ev.item.course_code}
															</div>
															<div className="text-[11px] text-gray-500 whitespace-nowrap" title={`${normalizeTime(ev.item.start_time)} - ${normalizeTime(ev.item.end_time)}`}>
																{normalizeTime(ev.item.start_time)}-{normalizeTime(ev.item.end_time)}
															</div>
														</div>
														{showSectionLine && ev.item.section ? (
															<div className="text-[11px] text-gray-700 truncate leading-tight" title={`Section ${ev.item.section}`}>
																Section {ev.item.section}
															</div>
														) : null}
														{showRoomAndTypeLine ? (
															<div className="text-[11px] text-gray-700 truncate leading-tight" title={roomAndType}>
																<span className="font-medium">{ev.item.room}</span>
																<span className="text-gray-400"> • </span>
																<span className="capitalize">{ev.item.meeting_type}</span>
															</div>
														) : (
															<div className="text-[11px] text-gray-700 truncate leading-tight" title={compactLine}>
																{compactLine}
															</div>
														)}
														{showProfessorOwnLine ? (
															<div className="text-[11px] text-gray-600 truncate leading-tight" title={ev.item.professor}>
																{ev.item.professor}
															</div>
														) : null}
													</div>
												)
											})
										)}
									</div>
								)
							})}
						</div>
					</div>
				</div>
			</div>
		)
	}

	const columns: Column<ScheduleRow>[] = [
		{ header: 'Course', key: 'course_code', width: '120px' },
		{ header: 'Course Name', key: 'course_name' },
		{ header: 'Pay Units', key: 'pay_units', width: '90px', render: (v) => (v != null ? String(v) : '-') },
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

	type YearGroup = {
		key: string
		year_level: number | null
		offering_count: number
		items: ScheduleRow[]
	}
	type DepartmentGroup = {
		key: string
		department: string
		offering_count: number
		years: YearGroup[]
	}

	const grouped = useMemo(() => {
		// Department → Year Level (selected run only)
		const deptMap = new Map<string, Map<string, ScheduleRow[]>>()

		const normalizeSection = (value: any) => String(value || '').trim()

		for (const s of schedules) {
			const dept = s.department || 'Unknown Department'
			const year = s.year_level ?? null
			const yearKey = year == null ? 'NA' : String(year)

			if (!deptMap.has(dept)) deptMap.set(dept, new Map())
			const yearMap = deptMap.get(dept)!
			if (!yearMap.has(yearKey)) yearMap.set(yearKey, [])
			yearMap.get(yearKey)!.push({
				...s,
				section: normalizeSection(s.section),
			})
		}

		const departments: DepartmentGroup[] = []
		for (const [dept, yearMap] of deptMap.entries()) {
			const years: YearGroup[] = []
			for (const [yearKey, items] of yearMap.entries()) {
				const uniqueOfferings = new Set<number>()
				for (const it of items) {
					const oid = Number((it as any)?.offering_id)
					if (Number.isFinite(oid) && oid > 0) uniqueOfferings.add(oid)
				}
				years.push({
					key: `year::${dept}||${yearKey}`,
					year_level: yearKey === 'NA' ? null : Number(yearKey),
					offering_count: uniqueOfferings.size,
					items,
				})
			}
			years.sort((a, b) => (a.year_level ?? 999) - (b.year_level ?? 999))

			const deptOfferings = new Set<number>()
			for (const yr of years) {
				for (const it of yr.items) {
					const oid = Number((it as any)?.offering_id)
					if (Number.isFinite(oid) && oid > 0) deptOfferings.add(oid)
				}
			}

			departments.push({ key: `dept::${dept}`, department: dept, offering_count: deptOfferings.size, years })
		}
		departments.sort((a, b) => a.department.localeCompare(b.department))
		return departments
	}, [schedules])

	const setAllGroupsExpanded = (expanded: boolean) => {
		const next: Record<string, boolean> = {}
		for (const dept of grouped) {
			next[dept.key] = expanded
			for (const yr of dept.years) {
				next[yr.key] = expanded
			}
		}
		setExpandedGroups(next)
	}

	useEffect(() => {
		// Default to a manageable view: expand only the first dept/year/version.
		// Users can expand more via headers or Expand All.
		if (Object.keys(expandedGroups).length > 0) return
		if (!grouped || grouped.length === 0) return

		const firstDept = grouped[0]
		const firstYear = firstDept?.years?.[0]
		if (!firstDept) return

		setExpandedGroups({
			[firstDept.key]: true,
			...(firstYear ? { [firstYear.key]: true } : {}),
		})
		// eslint-disable-next-line react-hooks/exhaustive-deps
	}, [grouped])

	const toggleGroup = (key: string, defaultExpanded = false) => {
		setExpandedGroups((prev) => {
			const current = prev[key] ?? defaultExpanded
			return { ...prev, [key]: !current }
		})
	}

	const bulkDeleteGenerated = async () => {
		try {
			setError('')

			const params: any = {}
			let label = 'all generated schedules'

			if (deleteScope === 'all_generated') {
				// no filters
			} else if (deleteScope === 'run:latest') {
				const latest = latestRunnableRun || runOptions[0]
				if (!latest?.id) {
					setError('No solver runs available to target latest run.')
					return
				}
				params.solver_run_id = latest.id
				label = `generated schedules from latest run (#${latest.id})`
			} else if (deleteScope.startsWith('run:')) {
				const runId = Number(deleteScope.slice('run:'.length))
				if (!Number.isFinite(runId)) {
					setError('Invalid run selected for delete all.')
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
			const message = err?.response?.data?.detail || 'Failed to delete all generated schedules'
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
				const latest = latestRunnableRun || runOptions[0]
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
				const latest = latestRunnableRun || runOptions[0]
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

						{/* Run picker */}
						<div className="flex items-center gap-2">
							<label className="text-sm text-gray-700 whitespace-nowrap">Run:</label>
							<select
								value={selectedRunId}
								onChange={(e) => handleRunChange(e.target.value)}
								className="px-3 py-2 border border-gray-300 rounded-lg text-sm min-w-[180px]"
							>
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
							className="btn btn-sm btn-refresh flex items-center gap-2"
						>
							<RefreshCw size={14} className={isLoading ? 'animate-spin' : ''} />
							Refresh
						</button>

						{/* Expand/collapse helpers (applies to the sections below) */}
						<div className="flex items-center gap-2 ml-auto">
							<button
								type="button"
								onClick={() => setAllGroupsExpanded(true)}
								disabled={isLoading || grouped.length === 0}
								className="btn btn-sm bg-gray-100 text-gray-700 hover:bg-gray-200 disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-2"
								title="Expand all groups"
							>
								<Maximize2 size={14} className="text-gray-600" aria-hidden="true" />
								Expand All
							</button>
							<button
								type="button"
								onClick={() => setAllGroupsExpanded(false)}
								disabled={isLoading || grouped.length === 0}
								className="btn btn-sm bg-gray-100 text-gray-700 hover:bg-gray-200 disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-2"
								title="Collapse all groups"
							>
								<Minimize2 size={14} className="text-gray-600" aria-hidden="true" />
								Collapse All
							</button>
						</div>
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
								className="btn btn-sm btn-primary flex items-center gap-2"
							>
								<Download size={14} />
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
								className="btn btn-sm btn-primary flex items-center gap-2"
							>
								<Download size={14} />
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
								className="btn btn-sm btn-danger btn-bulk-action flex items-center gap-2"
								title="Delete All generated (automated) schedules"
							>
								<Trash2 size={14} />
								Delete All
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
						{runOptions.length === 0
							? 'No solver runs with schedules are available yet. Run the solver first on the Scheduler page.'
							: 'No schedules found for the selected run.'}
					</p>
				</div>
			) : (
				grouped.map((dept) => {
					const deptExpanded = expandedGroups[dept.key] ?? false
					const totalItems = dept.years.reduce((sum, yr) => sum + yr.items.length, 0)
					return (
						<div key={dept.key} className="card border-l-4 border-l-blue-500">
							{/* Department Header */}
							<button
								type="button"
								onClick={() => toggleGroup(dept.key, false)}
								className="w-full text-left"
							>
								<div className="flex items-center justify-between gap-3">
									<div className="flex items-center gap-3">
										{deptExpanded ? <ChevronDown size={20} className="text-gray-500" /> : <ChevronRight size={20} className="text-gray-500" />}
										<Building2 size={24} className="text-blue-600" />
										<div>
											<div className="text-lg font-bold text-gray-800">{dept.department}</div>
											<div className="text-sm text-gray-500">
												{dept.years.length} year level(s) • {dept.offering_count} offering(s) • {totalItems} schedule(s)
											</div>
										</div>
									</div>
								</div>
							</button>

							{deptExpanded && (
								<div className="mt-4 ml-6 space-y-4">
									{dept.years.map((yr) => {
										const yrExpanded = expandedGroups[yr.key] ?? false
										const yrItems = yr.items.length
										return (
											<div key={yr.key} className="border-l-2 border-l-purple-300 pl-4">
												{/* Year Level Header */}
												<button
													type="button"
													onClick={() => toggleGroup(yr.key, false)}
													className="w-full text-left mb-3"
												>
													<div className="flex items-center gap-2">
														{yrExpanded ? <ChevronDown size={16} className="text-gray-400" /> : <ChevronRight size={16} className="text-gray-400" />}
														<GraduationCap size={18} className="text-purple-600" />
														<span className="font-semibold text-gray-700">
															Year {yr.year_level ?? 'N/A'}
														</span>
														<span className="text-sm text-gray-500">({yr.offering_count} offerings • {yrItems} schedules)</span>
													</div>
												</button>

												{yrExpanded && (
													<div className="rounded-lg border border-gray-200 bg-gray-50">
														{viewMode === 'table' ? (
															<DataTable
																title={undefined}
																data={yr.items}
																columns={columns}
																isLoading={isLoading || !lookupsLoaded}
															/>
														) : (
															<CalendarView items={yr.items} />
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
				})
			)}
		</div>
	)
}
