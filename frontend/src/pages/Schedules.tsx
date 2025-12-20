import { useEffect, useMemo, useState } from 'react'
import { RefreshCw, ChevronDown, ChevronRight, Trash2, Building2, GraduationCap, FileText } from 'lucide-react'
import DataTable, { Column } from '../components/DataTable'
import {
	courseAPI,
	curriculumAPI,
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

	const [departmentsById, setDepartmentsById] = useState<Record<number, any>>({})
	const [professorsById, setProfessorsById] = useState<Record<number, any>>({})
	const [roomsById, setRoomsById] = useState<Record<number, any>>({})
	const [custodiansById, setCustodiansById] = useState<Record<number, any>>({})
	const [coursesById, setCoursesById] = useState<Record<number, any>>({})
	const [curriculaById, setCurriculaById] = useState<Record<number, any>>({})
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
			const [deps, profs, rooms, custodians, courses, curr, offs, runs] = await Promise.all([
				departmentAPI.list(0, 500),
				professorAPI.list(0, 5000),
				roomAPI.list(0, 5000),
				custodianAPI.list(0, 5000),
				courseAPI.list(0, 5000),
				curriculumAPI.list(0, 5000),
				offeringAPI.list(0, 10000),
				schedulerAPI.listRuns(0, 500),
			])

			const depList = normalizeList(deps)
			const profList = normalizeList(profs)
			const roomList = normalizeList(rooms)
			const custodianList = normalizeList(custodians)
			const courseList = normalizeList(courses)
			const currList = normalizeList(curr)
			const offList = normalizeList(offs)
			const runsList = normalizeList(runs)

			setDepartmentsById(Object.fromEntries(depList.map((d: any) => [d.id, d])))
			setProfessorsById(Object.fromEntries(profList.map((p: any) => [p.id, p])))
			setRoomsById(Object.fromEntries(roomList.map((r: any) => [r.id, r])))
			setCustodiansById(Object.fromEntries(custodianList.map((c: any) => [c.id, c])))
			setCoursesById(Object.fromEntries(courseList.map((c: any) => [c.id, c])))
			setCurriculaById(Object.fromEntries(currList.map((c: any) => [c.id, c])))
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

	useEffect(() => {
		// If we have runs, default to latest to reduce noise.
		if (scheduleFilter === 'latest' && runOptions.length === 0) {
			setScheduleFilter('all')
		}
		// eslint-disable-next-line react-hooks/exhaustive-deps
	}, [runOptions.length])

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
		return (filteredRawSchedules || []).map((s: any) => {
			const offering = offeringsById[s.offering_id]
			const course = offering ? coursesById[offering.course_id] : null
			const professor = offering ? professorsById[offering.professor_id] : null
			const curriculum = offering ? curriculaById[offering.curriculum_version_id] : null
			const department = curriculum ? departmentsById[curriculum.department_id] : null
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
	}, [filteredRawSchedules, offeringsById, coursesById, professorsById, curriculaById, departmentsById, roomsById, custodiansById, solverRunsById])

	const columns: Column<ScheduleRow>[] = [
		{ header: 'Course', key: 'course_code', width: '120px' },
		{ header: 'Course Name', key: 'course_name' },
		{ header: 'Section', key: 'section', width: '80px', render: (v) => (v ? String(v) : '-') },
		{ header: 'Expected', key: 'expected_students', width: '90px', render: (v) => (v != null ? String(v) : '-') },
		{ header: 'Professor', key: 'professor', width: '160px' },
		{ header: 'Room', key: 'room', width: '80px' },
		{ header: 'Custodian', key: 'custodian', width: '160px' },
		{ header: 'Day', key: 'day_of_week', width: '100px' },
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
		// Department first → Year Level → Schedule Version (manual / run)
		const deptMap = new Map<string, Map<string, Map<string, VersionGroup>>>()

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
			versionMap.get(versionKey)!.items.push(s)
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

	const toggleGroup = (key: string) => {
		setExpandedGroups((prev) => ({ ...prev, [key]: !prev[key] }))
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

	return (
		<div className="space-y-6">
			{/* Header Card with Filter and Refresh */}
			<div className="card">
				<div className="flex flex-col md:flex-row gap-3 md:items-center md:justify-between">
					<div className="flex items-center gap-2">
						<span className="text-2xl">📅</span>
						<h2 className="text-xl font-bold">View Schedules</h2>
					</div>
					<div className="flex items-center gap-3">
						<div className="flex items-center gap-2">
							<label className="text-sm text-gray-700">Filter:</label>
							<select
								value={scheduleFilter}
								onChange={(e) => setScheduleFilter(e.target.value)}
								className="px-3 py-2 border border-gray-300 rounded-lg text-sm"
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
					const totalItems = dept.years.reduce((sum, yr) => sum + yr.versions.reduce((s, v) => s + v.items.length, 0), 0)
					return (
						<div key={dept.key} className="card border-l-4 border-l-blue-500">
							{/* Department Header */}
							<button
								type="button"
								onClick={() => toggleGroup(dept.key)}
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
										const yrItems = yr.versions.reduce((s, v) => s + v.items.length, 0)
										return (
											<div key={yr.key} className="border-l-2 border-l-purple-300 pl-4">
												{/* Year Level Header */}
												<button
													type="button"
													onClick={() => toggleGroup(yr.key)}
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
															const verExpanded = !!expandedGroups[ver.key]
															const isManual = ver.solver_run_id == null
															return (
																<div key={ver.key} className={`rounded-lg border ${isManual ? 'border-green-200 bg-green-50' : 'border-gray-200 bg-gray-50'}`}>
																	{/* Version Header */}
																	<div className="p-3 flex items-center justify-between">
																		<button
																			type="button"
																			onClick={() => toggleGroup(ver.key)}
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
																			<DataTable
																				title={undefined}
																				data={ver.items}
																				columns={columns}
																				isLoading={isLoading || !lookupsLoaded}
																			/>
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
