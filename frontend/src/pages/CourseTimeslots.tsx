import { useEffect, useMemo, useState } from 'react'
import DataTable, { Column } from '../components/DataTable'
import FormModal, { FormField } from '../components/FormModal'
import BulkEditModal from '../components/BulkEditModal'
import { courseAPI, departmentAPI, offeringAPI, professorAPI, timeslotAPI } from '../api/endpoints'
import { Course, Department, Professor, Timeslot } from '../api/types'

type CourseTimeslotRow = {
  id: number
  course_id: number
  timeslot_id: number
  meeting_type: 'lecture' | 'lab'
  is_required: boolean
  created_at: string
}

export default function CourseTimeslots() {
  const [courses, setCourses] = useState<Course[]>([])
  const [departments, setDepartments] = useState<Department[]>([])
  const [professors, setProfessors] = useState<Professor[]>([])
  const [timeslots, setTimeslots] = useState<Timeslot[]>([])
  const [selectedCourseId, setSelectedCourseId] = useState<number | ''>('')
  const [selectedDepartmentId, setSelectedDepartmentId] = useState<string | ''>('')
  const [selectedYearLevel, setSelectedYearLevel] = useState<number | ''>('')

  const [academicYear, setAcademicYear] = useState(new Date().getFullYear())
  const [semester, setSemester] = useState(1)
  const [teachingProfessorNames, setTeachingProfessorNames] = useState<string[]>([])
  const [departmentCourseIds, setDepartmentCourseIds] = useState<Set<number> | null>(null)

  const [rows, setRows] = useState<CourseTimeslotRow[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState('')

  const [showModal, setShowModal] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [formValues, setFormValues] = useState<Record<string, any>>({})
  const [formError, setFormError] = useState('')

  const [bulkShowModal, setBulkShowModal] = useState(false)
  const [bulkIds, setBulkIds] = useState<number[]>([])
  const [bulkError, setBulkError] = useState('')

  const normalizeList = (data: any): any[] => {
    if (!data) return []
    if (Array.isArray(data)) return data
    if (Array.isArray(data.items)) return data.items
    return []
  }

  useEffect(() => {
    void loadLookups()
  }, [])

  useEffect(() => {
    void loadDepartmentCourseIds(selectedDepartmentId)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedDepartmentId])

  useEffect(() => {
    if (!selectedCourseId) {
      setRows([])
      setTeachingProfessorNames([])
      return
    }
    void loadCourseRequirements(Number(selectedCourseId))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedCourseId])

  useEffect(() => {
    if (!selectedCourseId) {
      setTeachingProfessorNames([])
      return
    }
    void loadTeachingProfessors(Number(selectedCourseId), academicYear, semester)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedCourseId, academicYear, semester, professors])

  const loadLookups = async () => {
    try {
      setIsLoading(true)
      setError('')
      const [cs, tss] = await Promise.all([
        courseAPI.list(0, 5000),
        timeslotAPI.list(0, 5000),
      ])

      const [deps, profs] = await Promise.all([
        departmentAPI.list(0, 5000),
        professorAPI.list(0, 5000),
      ])

      setCourses(normalizeList(cs) as Course[])
      setTimeslots(normalizeList(tss) as Timeslot[])
      setDepartments(normalizeList(deps) as Department[])
      setProfessors(normalizeList(profs) as Professor[])
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to load courses/timeslots'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const loadDepartmentCourseIds = async (departmentId: string | '') => {
    if (!departmentId) {
      setDepartmentCourseIds(null)
      return
    }
    try {
      setIsLoading(true)
      setError('')
      const data = await departmentAPI.getCourses(departmentId)
      const items = normalizeList(data)
      const ids = new Set<number>()
      for (const c of items) {
        const id = Number((c as any).course_id ?? (c as any).id)
        if (Number.isFinite(id)) ids.add(id)
      }
      setDepartmentCourseIds(ids)
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to load department courses'
      setError(message)
      setDepartmentCourseIds(null)
    } finally {
      setIsLoading(false)
    }
  }

  const loadTeachingProfessors = async (courseId: number, ay: number, sem: number) => {
    try {
      const data = await offeringAPI.list(0, 10000, { academic_year: ay, semester: sem, course_id: courseId })
      const offerings = normalizeList(data)
      const ids = Array.from(
        new Set(
          offerings
            .map((o: any) => (o?.professor_id === null || o?.professor_id === undefined ? null : Number(o.professor_id)))
            .filter((x: any) => Number.isFinite(x))
        )
      ) as number[]

      if (ids.length === 0) {
        setTeachingProfessorNames([])
        return
      }

      const profById = new Map<number, string>((professors || []).map((p) => [p.id, p.professor_name]))
      setTeachingProfessorNames(ids.map((id) => profById.get(id) || `Professor #${id}`))
    } catch {
      // Keep UI resilient: instructor display is contextual and should not block timeslot CRUD.
      setTeachingProfessorNames([])
    }
  }

  const departmentsSorted = useMemo(() => {
    const list = [...(departments || [])]
    list.sort((a, b) => a.department_code.localeCompare(b.department_code))
    return list
  }, [departments])

  const filteredCourses = useMemo(() => {
    const list = [...(courses || [])]
      .filter((c) => {
        if (departmentCourseIds && !departmentCourseIds.has(c.id)) return false
        if (selectedYearLevel && c.year_level !== Number(selectedYearLevel)) return false
        return true
      })

    list.sort((a, b) => a.course_code.localeCompare(b.course_code))
    return list
  }, [courses, departmentCourseIds, selectedYearLevel])

  const coursesByYearLevel = useMemo(() => {
    const groups = new Map<number, Course[]>()
    for (const c of filteredCourses) {
      const y = Number(c.year_level || 0)
      if (!groups.has(y)) groups.set(y, [])
      groups.get(y)!.push(c)
    }
    return Array.from(groups.entries()).sort((a, b) => a[0] - b[0])
  }, [filteredCourses])

  const timeslotsById = useMemo(() => {
    return Object.fromEntries((timeslots || []).map((t) => [t.id, t])) as Record<number, Timeslot>
  }, [timeslots])

  const timeslotOptions = (timeslots || []).map((t) => ({
    value: t.id,
    label: `${t.day_of_week} ${t.start_time}-${t.end_time}`,
  }))

  const loadCourseRequirements = async (courseId: number) => {
    try {
      setIsLoading(true)
      setError('')
      const data = await courseAPI.getTimeslotRequirements(courseId)
      setRows(normalizeList(data) as CourseTimeslotRow[])
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to load course timeslot requirements'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const handleAdd = () => {
    if (!selectedCourseId) {
      setError('Select a course first')
      return
    }
    setEditingId(null)
    setFormValues({
      timeslot_id: '',
      meeting_type: 'lecture',
      is_required: true,
    })
    setFormError('')
    setShowModal(true)
  }

  const handleEdit = (row: CourseTimeslotRow) => {
    setEditingId(row.id)
    setFormValues({
      is_required: row.is_required,
    })
    setFormError('')
    setShowModal(true)
  }

  const handleDelete = async (id: number) => {
    if (!selectedCourseId) return
    const row = rows.find((r) => r.id === id)
    if (!row) return

    try {
      setIsLoading(true)
      setError('')
      await courseAPI.removeTimeslotRequirement(Number(selectedCourseId), row.timeslot_id, row.meeting_type)
      setRows(rows.filter((r) => r.id !== id))
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to delete requirement'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const openBulkEdit = async (ids: Array<number | string>) => {
    setBulkIds(ids.map((x) => Number(x)).filter((x) => Number.isFinite(x)))
    setBulkError('')
    setBulkShowModal(true)
  }

  const handleBulkDelete = async (ids: Array<number | string>) => {
    if (!selectedCourseId) return
    try {
      setIsLoading(true)
      setError('')

      const normalized = ids.map((x) => Number(x)).filter((x) => Number.isFinite(x))
      const targets = rows.filter((r) => normalized.includes(r.id))

      await Promise.all(
        targets.map((r) => courseAPI.removeTimeslotRequirement(Number(selectedCourseId), r.timeslot_id, r.meeting_type))
      )
      setRows((prev) => prev.filter((r) => !normalized.includes(r.id)))
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to bulk delete requirements'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const handleBulkSubmit = async (updatedRows: Array<{ id: string | number } & Record<string, any>>) => {
    if (!selectedCourseId) return
    const courseId = Number(selectedCourseId)
    try {
      setIsLoading(true)
      setBulkError('')

      await Promise.all(
        updatedRows.map(async (r) => {
          const existing = rows.find((x) => x.id === Number(r.id))
          if (!existing) return

          const nextTimeslotId = Number(r.timeslot_id)
          const nextMeetingType = r.meeting_type as 'lecture' | 'lab'
          const nextRequired = Boolean(r.is_required)

          if (nextTimeslotId !== existing.timeslot_id || nextMeetingType !== existing.meeting_type) {
            await courseAPI.removeTimeslotRequirement(courseId, existing.timeslot_id, existing.meeting_type)
            await courseAPI.addTimeslotRequirement(courseId, {
              course_id: courseId,
              timeslot_id: nextTimeslotId,
              meeting_type: nextMeetingType,
              is_required: nextRequired,
            })
          } else {
            await courseAPI.updateTimeslotRequirement(courseId, existing.timeslot_id, existing.meeting_type, {
              is_required: nextRequired,
            })
          }
        })
      )

      await loadCourseRequirements(courseId)
      setBulkShowModal(false)
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to bulk edit requirements'
      setBulkError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const handleSubmit = async (values: Record<string, any>) => {
    if (!selectedCourseId) return

    try {
      setIsLoading(true)
      setFormError('')

      if (editingId) {
        const existing = rows.find((r) => r.id === editingId)
        if (!existing) throw new Error('Selected row not found')

        const updated = await courseAPI.updateTimeslotRequirement(
          Number(selectedCourseId),
          existing.timeslot_id,
          existing.meeting_type,
          { is_required: Boolean(values.is_required) }
        )
        setRows(rows.map((r) => (r.id === editingId ? (updated as any) : r)))
      } else {
        const payload = {
          course_id: Number(selectedCourseId),
          timeslot_id: Number(values.timeslot_id),
          meeting_type: values.meeting_type,
          is_required: Boolean(values.is_required),
        }
        const created = await courseAPI.addTimeslotRequirement(Number(selectedCourseId), payload)
        setRows([...rows, created as any])
      }

      setShowModal(false)
    } catch (err: any) {
      const message = err.response?.data?.detail || err?.message || 'Failed to save requirement'
      setFormError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const columns: Column<CourseTimeslotRow>[] = [
    {
      header: 'Timeslot',
      key: 'timeslot_id',
      render: (v) => {
        const ts = timeslotsById[Number(v)]
        return ts ? `${ts.day_of_week} ${ts.start_time}-${ts.end_time}` : `#${String(v)}`
      },
    },
    {
      header: 'Meeting',
      key: 'meeting_type',
      width: '110px',
      render: (v) => (String(v) === 'lab' ? 'Lab' : 'Lecture'),
    },
    {
      header: 'Required',
      key: 'is_required',
      width: '110px',
      render: (v) => (v ? 'Yes' : 'No'),
    },
  ]

  const fields: FormField[] = editingId
    ? [{ name: 'is_required', label: 'Required', type: 'checkbox' }]
    : [
        { name: 'timeslot_id', label: 'Timeslot', type: 'select', required: true, options: timeslotOptions },
        {
          name: 'meeting_type',
          label: 'Meeting Type',
          type: 'select',
          required: true,
          options: [
            { value: 'lecture', label: 'Lecture' },
            { value: 'lab', label: 'Lab' },
          ],
        },
        { name: 'is_required', label: 'Required', type: 'checkbox' },
      ]

  const bulkFields: FormField[] = [
    { name: 'timeslot_id', label: 'Timeslot', type: 'select', required: true, options: timeslotOptions },
    {
      name: 'meeting_type',
      label: 'Meeting Type',
      type: 'select',
      required: true,
      options: [
        { value: 'lecture', label: 'Lecture' },
        { value: 'lab', label: 'Lab' },
      ],
    },
    { name: 'is_required', label: 'Required', type: 'checkbox' },
  ]

  return (
    <div className="space-y-6">
      {error && (
        <div className="p-4 bg-red-50 border border-red-200 text-red-700 rounded-lg">{error}</div>
      )}

      <div className="card">
        <h2 className="text-2xl font-bold mb-4">📌 Course Timeslot Requirements</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">Department</label>
            <select
              value={selectedDepartmentId}
              onChange={(e) => {
                setSelectedDepartmentId(e.target.value || '')
                // Clear course selection if it no longer matches the filter.
                setSelectedCourseId('')
              }}
              className="w-full px-4 py-2 border border-gray-300 rounded-lg"
            >
              <option value="">All Departments</option>
              {departmentsSorted.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.department_code} - {d.department_name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">Year Level</label>
            <select
              value={selectedYearLevel}
              onChange={(e) => {
                setSelectedYearLevel(e.target.value ? Number(e.target.value) : '')
                setSelectedCourseId('')
              }}
              className="w-full px-4 py-2 border border-gray-300 rounded-lg"
            >
              <option value="">All Year Levels</option>
              {[1, 2, 3, 4, 5].map((y) => (
                <option key={y} value={y}>
                  Year {y}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">Course</label>
            <select
              value={selectedCourseId}
              onChange={(e) => setSelectedCourseId(e.target.value ? Number(e.target.value) : '')}
              className="w-full px-4 py-2 border border-gray-300 rounded-lg"
            >
              <option value="">Select Course</option>
              {selectedYearLevel
                ? filteredCourses.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.course_code} - {c.course_name}
                    </option>
                  ))
                : coursesByYearLevel.map(([y, list]) => (
                    <optgroup key={y} label={`Year ${y || '-'}`}>
                      {list.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.course_code} - {c.course_name}
                        </option>
                      ))}
                    </optgroup>
                  ))}
            </select>
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">School Year (Start Year)</label>
            <div className="flex items-center gap-2">
              <input
                type="number"
                value={academicYear}
                onChange={(e) => setAcademicYear(parseInt(e.target.value))}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg"
              />
              <span className="text-gray-500 whitespace-nowrap">to {academicYear + 1}</span>
            </div>
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">Semester</label>
            <select
              value={semester}
              onChange={(e) => setSemester(parseInt(e.target.value))}
              className="w-full px-4 py-2 border border-gray-300 rounded-lg"
            >
              <option value={1}>First Semester</option>
              <option value={2}>Second Semester</option>
            </select>
          </div>
        </div>

        {selectedCourseId && (
          <div className="mt-4 text-sm text-gray-700">
            <div className="font-medium mb-1">
              Teaching Professors (AY {academicYear}-{academicYear + 1} / Sem {semester})
            </div>
            <div>
              {teachingProfessorNames.length > 0
                ? teachingProfessorNames.join(', ')
                : 'None (no offerings or no assigned professor)'}
            </div>
          </div>
        )}
      </div>

      <DataTable
        title="⏱️ Timeslot Requirements"
        data={rows}
        columns={columns}
        onAdd={handleAdd}
        onEdit={handleEdit}
        onDelete={(id) => handleDelete(Number(id))}
        onBulkEdit={openBulkEdit}
        onBulkDelete={handleBulkDelete}
        isLoading={isLoading}
      />

      <FormModal
        title={editingId ? 'Edit Requirement' : 'Add Requirement'}
        isOpen={showModal}
        fields={fields}
        values={formValues}
        onClose={() => setShowModal(false)}
        onSubmit={handleSubmit}
        isLoading={isLoading}
        error={formError}
        onValueChange={(name, value) => setFormValues({ ...formValues, [name]: value })}
      />

      <BulkEditModal
        title={bulkIds.length > 0 ? `Bulk Edit Requirements (${bulkIds.length})` : 'Bulk Edit Requirements'}
        isOpen={bulkShowModal}
        fields={bulkFields}
        rows={rows.filter((r) => bulkIds.includes(r.id)) as any}
        onClose={() => setBulkShowModal(false)}
        onSubmit={handleBulkSubmit as any}
        isLoading={isLoading}
        error={bulkError}
        rowLabel={(r: any) => `#${r.id}`}
      />
    </div>
  )
}
