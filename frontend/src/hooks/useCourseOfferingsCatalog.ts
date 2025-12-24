import { useMemo, useState } from 'react'
import { courseAPI, curriculumAPI, departmentAPI, offeringAPI, professorAPI } from '../api/endpoints'
import type { Course, Department, Professor } from '../api/types'

export type OfferingRow = {
  id: number
  course_id: number
  course: string
  professor_id: number | null
  professor: string
  is_professor_locked: boolean
  curriculum_version_id?: number | null
  academic_year: number
  semester: number
  section_id: string
  expected_student_count?: number | null
  curriculum_note?: string | null
  notes?: string | null
}

type YearGroup = {
  year_level: number | null
  year_label: string
  offerings: OfferingRow[]
}

type DepartmentGroup = {
  department: Department | null
  department_label: string
  year_groups: YearGroup[]
  total_offerings: number
}

const normalizeList = (data: any): any[] => {
  if (!data) return []
  if (Array.isArray(data)) return data
  if (Array.isArray(data.items)) return data.items
  return []
}

export function useCourseOfferingsCatalog() {
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState('')

  const [courses, setCourses] = useState<Course[]>([])
  const [professors, setProfessors] = useState<Professor[]>([])
  const [departments, setDepartments] = useState<Department[]>([])
  const [curricula, setCurricula] = useState<any[]>([])

  const [rawOfferings, setRawOfferings] = useState<any[]>([])

  const coursesById = useMemo(() => Object.fromEntries((courses || []).map((c) => [c.id, c])) as Record<number, Course>, [courses])
  const professorsById = useMemo(() => Object.fromEntries((professors || []).map((p) => [p.id, p])) as Record<number, Professor>, [professors])

  const departmentsById = useMemo(
    () => Object.fromEntries((departments || []).map((d) => [String(d.id), d])) as Record<string, Department>,
    [departments]
  )

  const curriculaById = useMemo(() => Object.fromEntries((curricula || []).map((c: any) => [c.id ?? c.curriculum_version_id, c])) as Record<number, any>, [curricula])

  const offeringRows: OfferingRow[] = useMemo(() => {
    const list = normalizeList(rawOfferings)

    return list
      .map((o: any) => {
        const id = Number(o.id ?? o.offering_id)
        const courseId = Number(o.course_id)
        const course = coursesById[courseId]

        const professorId = o.professor_id == null ? null : Number(o.professor_id)
        const professor = professorId != null ? professorsById[professorId] : null

        const courseLabel = course ? `${course.course_code} - ${course.course_name}` : `COURSE#${String(courseId || '?')}`
        const professorLabel = professor ? professor.professor_name : 'Unassigned'

        return {
          id,
          course_id: courseId,
          course: courseLabel,
          professor_id: professorId,
          professor: professorLabel,
          is_professor_locked: Boolean(o.is_professor_locked),
          curriculum_version_id: o.curriculum_version_id ?? null,
          academic_year: Number(o.academic_year),
          semester: Number(o.semester),
          section_id: String(o.section_id ?? ''),
          expected_student_count: o.expected_student_count ?? null,
          curriculum_note: o.curriculum_note ?? null,
          notes: o.notes ?? null,
        } satisfies OfferingRow
      })
      .filter((r) => Number.isFinite(r.id))
  }, [rawOfferings, coursesById, professorsById])

  const grouped: DepartmentGroup[] = useMemo(() => {
    const map = new Map<string, { department: Department | null; department_label: string; yearMap: Map<string, YearGroup> }>()

    for (const row of offeringRows) {
      const course = coursesById[row.course_id]
      const yearLevel = course?.year_level ?? null
      const yearLabel = yearLevel != null ? `Year ${yearLevel}` : 'Year N/A'

      const curriculumId = row.curriculum_version_id != null ? Number(row.curriculum_version_id) : null
      const curriculum = curriculumId != null ? curriculaById[curriculumId] : null
      const deptId = curriculum?.department_id != null ? String(curriculum.department_id) : ''
      const dept = deptId ? departmentsById[deptId] : null
      const deptLabel = dept ? `${dept.department_code} - ${dept.department_name}` : 'Unknown Department'
      const deptKey = dept?.id ? String(dept.id) : deptLabel

      if (!map.has(deptKey)) {
        map.set(deptKey, { department: dept, department_label: deptLabel, yearMap: new Map() })
      }

      const entry = map.get(deptKey)!
      const yearKey = String(yearLevel ?? 'NA')
      if (!entry.yearMap.has(yearKey)) {
        entry.yearMap.set(yearKey, { year_level: yearLevel, year_label: yearLabel, offerings: [] })
      }
      entry.yearMap.get(yearKey)!.offerings.push(row)
    }

    const groups: DepartmentGroup[] = Array.from(map.values()).map((g) => {
      const yearGroups = Array.from(g.yearMap.values())
      yearGroups.sort((a, b) => (a.year_level ?? 999) - (b.year_level ?? 999))

      // Sort offerings for stable display
      for (const yg of yearGroups) {
        yg.offerings.sort((a, b) => {
          if (a.course !== b.course) return a.course.localeCompare(b.course)
          if (a.section_id !== b.section_id) return a.section_id.localeCompare(b.section_id)
          return a.id - b.id
        })
      }

      return {
        department: g.department,
        department_label: g.department_label,
        year_groups: yearGroups,
        total_offerings: yearGroups.reduce((acc, y) => acc + (y.offerings?.length ?? 0), 0),
      }
    })

    groups.sort((a, b) => a.department_label.localeCompare(b.department_label))
    return groups
  }, [offeringRows, coursesById, curriculaById, departmentsById])

  const reload = async () => {
    try {
      setIsLoading(true)
      setError('')

      const [cs, ps, ds, curr, offs] = await Promise.all([
        courseAPI.list(0, 5000),
        professorAPI.list(0, 5000),
        departmentAPI.list(0, 500),
        curriculumAPI.list(0, 5000),
        offeringAPI.list(0, 20000),
      ])

      setCourses(normalizeList(cs) as Course[])
      setProfessors(normalizeList(ps) as Professor[])
      setDepartments(normalizeList(ds) as Department[])
      setCurricula(normalizeList(curr) as any[])
      setRawOfferings(normalizeList(offs))
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Failed to load course offerings catalog')
    } finally {
      setIsLoading(false)
    }
  }

  const upsertOffering = (offering: any) => {
    const id = Number(offering?.id ?? offering?.offering_id)
    if (!Number.isFinite(id)) return
    setRawOfferings((prev) => {
      const list = normalizeList(prev)
      const idx = list.findIndex((o: any) => Number(o?.id ?? o?.offering_id) === id)
      if (idx >= 0) {
        const next = [...list]
        next[idx] = offering
        return next
      }
      return [offering, ...list]
    })
  }

  const removeOffering = (id: number) => {
    setRawOfferings((prev) => normalizeList(prev).filter((o: any) => Number(o?.id ?? o?.offering_id) !== Number(id)))
  }

  return {
    isLoading,
    error,
    reload,
    courses,
    professors,
    grouped,
    upsertOffering,
    removeOffering,
  }
}
