import { useEffect, useMemo, useState } from 'react'
import DataTable, { Column } from '../components/DataTable'
import {
	courseAPI,
	curriculumAPI,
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
	units: number | null
	section: string
	professor: string
	room: string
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
			const [deps, profs, rooms, courses, curr, offs, runs] = await Promise.all([
				departmentAPI.list(0, 500),
				professorAPI.list(0, 5000),
				roomAPI.list(0, 5000),
				courseAPI.list(0, 5000),
				curriculumAPI.list(0, 5000),
				offeringAPI.list(0, 10000),
				schedulerAPI.listRuns(0, 500),
			])

			const depList = normalizeList(deps)
			const profList = normalizeList(profs)
			const roomList = normalizeList(rooms)
			const courseList = normalizeList(courses)
			const currList = normalizeList(curr)
			const offList = normalizeList(offs)
			const runsList = normalizeList(runs)

			setDepartmentsById(Object.fromEntries(depList.map((d: any) => [d.id, d])))
			setProfessorsById(Object.fromEntries(profList.map((p: any) => [p.id, p])))
			setRoomsById(Object.fromEntries(roomList.map((r: any) => [r.id, r])))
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
			const solverType = solverRun?.solver_type ?? null
			const ay = offering?.academic_year ?? null
			const academicYearPair = ay != null ? `${ay}-${ay + 1}` : '-'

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
				units,
				section,
				professor: profName,
				room: roomCode,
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
	}, [filteredRawSchedules, offeringsById, coursesById, professorsById, curriculaById, departmentsById, roomsById, solverRunsById])

	const columns: Column<ScheduleRow>[] = [
		{ header: 'Course', key: 'course_code', width: '130px' },
		{ header: 'Course Name', key: 'course_name' },
		{ header: 'Units', key: 'units', width: '80px', render: (v) => (v ?? '-') },
		{ header: 'Section', key: 'section', width: '90px', render: (v) => (v ? String(v) : '-') },
		{ header: 'Professor', key: 'professor', width: '180px' },
		{ header: 'Room', key: 'room', width: '90px' },
		{ header: 'Cohort AY', key: 'academic_year_pair', width: '120px' },
		{ header: 'Sem', key: 'semester', width: '70px', render: (v) => (v ?? '-') },
		{ header: 'Day', key: 'day_of_week', width: '110px' },
		{ header: 'Start', key: 'start_time', width: '110px' },
		{ header: 'End', key: 'end_time', width: '110px' },
		{ header: 'Type', key: 'meeting_type', width: '100px' },
		{ header: 'Source', key: 'schedule_source', width: '110px' },
		{ 
			header: 'Solver', 
			key: 'solver_type', 
			width: '90px', 
			render: (v, row) => {
				if (!v) return row.schedule_source === 'manual' ? 'Manual' : '-'
				return v === 'asp' ? 'ASP' : v === 'lp' ? 'LP' : String(v).toUpperCase()
			}
		},
		{ header: 'Run', key: 'solver_run_id', width: '80px', render: (v, row) => (row.schedule_source === 'manual' ? '-' : (v ?? '-')) },
	]

	const grouped = useMemo(() => {
		const map = new Map<string, { department: string; year_level: number | null; items: ScheduleRow[] }>()
		for (const s of schedules) {
			const dept = s.department || 'Unknown Department'
			const year = s.year_level ?? null
			const key = `${dept}||${year ?? 'NA'}`
			if (!map.has(key)) map.set(key, { department: dept, year_level: year, items: [] })
			map.get(key)!.items.push(s)
		}
		const arr = Array.from(map.values())
		arr.sort((a, b) => {
			if (a.department !== b.department) return a.department.localeCompare(b.department)
			return (a.year_level ?? 999) - (b.year_level ?? 999)
		})
		return arr
	}, [schedules])

	return (
		<div className="space-y-6">
			<div className="card">
				<div className="flex flex-col md:flex-row gap-3 md:items-center md:justify-between">
					<div className="font-semibold">📅 View Schedules</div>
					<div className="flex items-center gap-2">
						<label className="text-sm text-gray-700">Filter</label>
						<select
							value={scheduleFilter}
							onChange={(e) => setScheduleFilter(e.target.value)}
							className="px-3 py-2 border border-gray-300 rounded-lg"
						>
							<option value="latest">Latest Run</option>
							<option value="all">All Schedules</option>
							<option value="manual">Manual Only</option>
							{runOptions.map((r: any) => (
								<option key={r.id} value={String(r.id)}>
									Run #{r.id} — {(r.solver_type || '').toUpperCase()} — {r.academic_year ? `${r.academic_year}-${r.academic_year + 1}` : '-'} (Sem {r.semester ?? '-'})
								</option>
							))}
						</select>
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
				<DataTable title="Schedules" data={[]} columns={columns} isLoading={isLoading} />
			) : (
				grouped.map((g) => (
					<DataTable
						key={`${g.department}-${g.year_level ?? 'NA'}`}
						title={`📅 ${g.department} — Year ${g.year_level ?? 'N/A'}`}
						data={g.items}
						columns={columns}
						isLoading={isLoading || !lookupsLoaded}
					/>
				))
			)}
		</div>
	)
}
