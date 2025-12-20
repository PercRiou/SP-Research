import { useEffect, useMemo, useState } from 'react'
import DataTable, { Column } from '../components/DataTable'
import FormModal, { FormField } from '../components/FormModal'
import { courseAPI, curriculumAPI, offeringAPI, professorAPI } from '../api/endpoints'
import { Course, Curriculum, Professor } from '../api/types'

type OfferingRow = {
  id: number
  offering_id: number
  course_id: number
  course: string
  professor_id: number | null
  professor: string
  curriculum_version_id: number
  curriculum: string
  academic_year: number
  semester: number
  section_id: string
  expected_student_count: number | null
  is_professor_locked: boolean
  notes?: string | null
  created_at?: string
  updated_at?: string
}

export default function CourseOfferings() {
  const [courses, setCourses] = useState<Course[]>([])
  const [professors, setProfessors] = useState<Professor[]>([])
  const [curricula, setCurricula] = useState<Curriculum[]>([])

  const [rows, setRows] = useState<OfferingRow[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState('')

  const [showModal, setShowModal] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [formValues, setFormValues] = useState<Record<string, any>>({})
  const [formError, setFormError] = useState('')

  const normalizeList = (data: any): any[] => {
    if (!data) return []
    if (Array.isArray(data)) return data
    if (Array.isArray(data.items)) return data.items
    return []
  }

  useEffect(() => {
    void loadAll()
  }, [])

  const loadAll = async () => {
    try {
      setIsLoading(true)
      setError('')

      const [cs, ps, curr, offs] = await Promise.all([
        courseAPI.list(0, 5000),
        professorAPI.list(0, 5000),
        curriculumAPI.list(0, 5000),
        offeringAPI.list(0, 10000),
      ])

      const courseList = normalizeList(cs) as Course[]
      const profList = normalizeList(ps) as Professor[]
      const currList = normalizeList(curr) as Curriculum[]
      const rawOfferings = normalizeList(offs)

      setCourses(courseList)
      setProfessors(profList)
      setCurricula(currList)
      setRows(mapOfferings(rawOfferings, courseList, profList, currList))
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to load course offerings'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const coursesById = useMemo(() => {
    return Object.fromEntries((courses || []).map((c) => [c.id, c])) as Record<number, Course>
  }, [courses])

  const professorsById = useMemo(() => {
    return Object.fromEntries((professors || []).map((p) => [p.id, p])) as Record<number, Professor>
  }, [professors])

  const curriculaById = useMemo(() => {
    return Object.fromEntries((curricula || []).map((c) => [c.id, c])) as Record<number, Curriculum>
  }, [curricula])

  const mapOfferings = (rawOfferings: any[], courseList: Course[], profList: Professor[], currList: Curriculum[]): OfferingRow[] => {
    const courseMap = Object.fromEntries((courseList || []).map((c) => [c.id, c])) as Record<number, Course>
    const profMap = Object.fromEntries((profList || []).map((p) => [p.id, p])) as Record<number, Professor>
    const currMap = Object.fromEntries((currList || []).map((c) => [c.id, c])) as Record<number, Curriculum>

    return (rawOfferings || []).map((o: any) => {
      const offeringId = Number(o.offering_id ?? o.id)
      const courseId = Number(o.course_id)
      const professorId = o.professor_id != null ? Number(o.professor_id) : null
      const curriculumId = Number(o.curriculum_version_id)

      const course = courseMap[courseId]
      const prof = professorId != null ? profMap[professorId] : null
      const curr = currMap[curriculumId]

      const courseLabel = course ? `${course.course_code} - ${course.course_name}` : `Course #${courseId}`
      const profLabel = prof ? prof.professor_name : professorId != null ? `Professor #${professorId}` : 'Unassigned'
      const currLabel = curr ? curr.curriculum_name : `Curriculum #${curriculumId}`

      return {
        id: offeringId,
        offering_id: offeringId,
        course_id: courseId,
        course: courseLabel,
        professor_id: professorId,
        professor: profLabel,
        curriculum_version_id: curriculumId,
        curriculum: currLabel,
        academic_year: Number(o.academic_year),
        semester: Number(o.semester),
        section_id: String(o.section_id ?? ''),
        expected_student_count: o.expected_student_count != null ? Number(o.expected_student_count) : null,
        is_professor_locked: Boolean(o.is_professor_locked ?? true),
        notes: o.notes ?? null,
        created_at: o.created_at,
        updated_at: o.updated_at,
      }
    })
  }

  // Re-decorate labels when lookups load (so labels fill in)
  useEffect(() => {
    if (rows.length === 0) return
    const courseMap = coursesById
    const profMap = professorsById
    const currMap = curriculaById
    setRows((prev) =>
      prev.map((r) => {
        const course = courseMap[r.course_id]
        const prof = r.professor_id != null ? profMap[r.professor_id] : null
        const curr = currMap[r.curriculum_version_id]

        return {
          ...r,
          course: course ? `${course.course_code} - ${course.course_name}` : `Course #${r.course_id}`,
          professor: prof ? prof.professor_name : r.professor_id != null ? `Professor #${r.professor_id}` : 'Unassigned',
          curriculum: curr ? curr.curriculum_name : `Curriculum #${r.curriculum_version_id}`,
        }
      })
    )
  }, [coursesById, professorsById, curriculaById])

  const courseOptions = useMemo(() => {
    const list = [...(courses || [])]
    list.sort((a, b) => a.course_code.localeCompare(b.course_code))
    return list.map((c) => ({ value: c.id, label: `${c.course_code} - ${c.course_name}` }))
  }, [courses])

  const professorOptions = useMemo(() => {
    const list = [...(professors || [])]
    list.sort((a, b) => a.professor_name.localeCompare(b.professor_name))
    return [{ value: '', label: 'Unassigned' } as any].concat(
      list.map((p) => ({ value: p.id, label: p.professor_name }))
    )
  }, [professors])

  const curriculumOptions = useMemo(() => {
    const list = [...(curricula || [])]
    list.sort((a, b) => (b.version_year ?? 0) - (a.version_year ?? 0))
    return list.map((c) => ({ value: c.id, label: `${c.curriculum_name} (${c.department_id})` }))
  }, [curricula])

  const handleAdd = () => {
    setEditingId(null)
    setFormValues({
      course_id: '',
      curriculum_version_id: '',
      academic_year: new Date().getFullYear(),
      semester: 1,
      section_id: 'A',
      expected_student_count: '',
      is_professor_locked: false,
      professor_id: '',
      auto_split: true,
      notes: '',
    })
    setFormError('')
    setShowModal(true)
  }

  const handleEdit = (row: OfferingRow) => {
    setEditingId(row.id)
    setFormValues({
      course_id: row.course_id,
      curriculum_version_id: row.curriculum_version_id,
      academic_year: row.academic_year,
      semester: row.semester,
      section_id: row.section_id,
      expected_student_count: row.expected_student_count ?? '',
      is_professor_locked: row.is_professor_locked,
      professor_id: row.professor_id ?? '',
      notes: row.notes ?? '',
    })
    setFormError('')
    setShowModal(true)
  }

  const handleDelete = async (id: number) => {
    try {
      setIsLoading(true)
      setError('')
      await offeringAPI.delete(id)
      setRows(rows.filter((r) => r.id !== id))
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to delete offering'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const handleSubmit = async (values: Record<string, any>) => {
    try {
      setIsLoading(true)
      setFormError('')

      const isLocked = Boolean(values.is_professor_locked)
      const profIdRaw = values.professor_id
      const professorId = profIdRaw === '' || profIdRaw == null ? null : Number(profIdRaw)

      if (isLocked && !professorId) {
        setFormError('Professor is required when “Professor Locked” is enabled')
        return
      }

      const payload: any = {
        course_id: Number(values.course_id),
        professor_id: professorId,
        is_professor_locked: isLocked,
        curriculum_version_id: Number(values.curriculum_version_id),
        academic_year: Number(values.academic_year),
        semester: Number(values.semester),
        section_id: String(values.section_id || '').trim(),
        expected_student_count:
          values.expected_student_count === '' || values.expected_student_count == null
            ? null
            : Number(values.expected_student_count),
        notes: values.notes ? String(values.notes) : null,
      }

      if (!payload.course_id || !payload.curriculum_version_id || !payload.academic_year || !payload.semester || !payload.section_id) {
        setFormError('Please fill all required fields')
        return
      }

      if (editingId) {
        const updated = await offeringAPI.update(editingId, payload)
        const updatedRow = mapOfferings([updated], courses, professors, curricula)[0]
        setRows(rows.map((r) => (r.id === editingId ? updatedRow : r)))
      } else {
        const autoSplit = Boolean(values.auto_split)
        const created = await offeringAPI.create(payload, { auto_split: autoSplit })
        const createdRow = mapOfferings([created], courses, professors, curricula)[0]
        setRows([createdRow, ...rows])
      }

      setShowModal(false)
    } catch (err: any) {
      const message = err?.response?.data?.detail || err?.message || 'Failed to save offering'
      setFormError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const columns: Column<OfferingRow>[] = [
    { header: 'Course', key: 'course' },
    { header: 'Curriculum', key: 'curriculum', width: '220px' },
    { header: 'AY', key: 'academic_year', width: '80px' },
    { header: 'Sem', key: 'semester', width: '70px' },
    { header: 'Section', key: 'section_id', width: '90px' },
    {
      header: 'Expected',
      key: 'expected_student_count',
      width: '90px',
      render: (v) => (v != null ? String(v) : '-'),
    },
    { header: 'Professor', key: 'professor', width: '180px' },
    {
      header: 'Locked',
      key: 'is_professor_locked',
      width: '90px',
      render: (v) => (v ? 'Yes' : 'No'),
    },
  ]

  const fields: FormField[] = editingId
    ? [
        { name: 'course_id', label: 'Course', type: 'select', required: true, options: courseOptions },
        { name: 'curriculum_version_id', label: 'Curriculum', type: 'select', required: true, options: curriculumOptions },
        { name: 'academic_year', label: 'Academic Year (Start)', type: 'number', required: true },
        {
          name: 'semester',
          label: 'Semester',
          type: 'select',
          required: true,
          options: [
            { value: 1, label: '1' },
            { value: 2, label: '2' },
          ],
        },
        { name: 'section_id', label: 'Section', type: 'text', required: true },
        { name: 'expected_student_count', label: 'Expected Students', type: 'number' },
        { name: 'is_professor_locked', label: 'Professor Locked', type: 'checkbox' },
        { name: 'professor_id', label: 'Professor', type: 'select', options: professorOptions },
        { name: 'notes', label: 'Notes', type: 'textarea' },
      ]
    : [
        { name: 'course_id', label: 'Course', type: 'select', required: true, options: courseOptions },
        { name: 'curriculum_version_id', label: 'Curriculum', type: 'select', required: true, options: curriculumOptions },
        { name: 'academic_year', label: 'Academic Year (Start)', type: 'number', required: true },
        {
          name: 'semester',
          label: 'Semester',
          type: 'select',
          required: true,
          options: [
            { value: 1, label: '1' },
            { value: 2, label: '2' },
          ],
        },
        { name: 'section_id', label: 'Section', type: 'text', required: true },
        { name: 'expected_student_count', label: 'Expected Students', type: 'number' },
        { name: 'is_professor_locked', label: 'Professor Locked', type: 'checkbox' },
        { name: 'professor_id', label: 'Professor', type: 'select', options: professorOptions },
        { name: 'auto_split', label: 'Auto-split if oversized', type: 'checkbox' },
        { name: 'notes', label: 'Notes', type: 'textarea' },
      ]

  return (
    <div className="space-y-6">
      {error && (
        <div className="p-4 bg-red-50 border border-red-200 text-red-700 rounded-lg">{error}</div>
      )}

      <DataTable
        title="📚 Course Offerings"
        data={rows}
        columns={columns}
        onAdd={handleAdd}
        onEdit={handleEdit}
        onDelete={(id) => handleDelete(Number(id))}
        isLoading={isLoading}
      />

      <FormModal
        title={editingId ? 'Edit Course Offering' : 'Add Course Offering'}
        isOpen={showModal}
        fields={fields}
        values={formValues}
        onClose={() => setShowModal(false)}
        onSubmit={handleSubmit}
        isLoading={isLoading}
        error={formError}
        onValueChange={(name, value) => setFormValues({ ...formValues, [name]: value })}
      />
    </div>
  )
}
