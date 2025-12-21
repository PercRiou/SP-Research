import { useEffect, useMemo, useState } from 'react'
import DataTable, { Column } from '../components/DataTable'
import FormModal, { FormField } from '../components/FormModal'
import BulkEditModal from '../components/BulkEditModal'
import { courseAPI, timeslotAPI } from '../api/endpoints'
import { Course, Timeslot } from '../api/types'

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
  const [timeslots, setTimeslots] = useState<Timeslot[]>([])
  const [selectedCourseId, setSelectedCourseId] = useState<number | ''>('')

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
    if (!selectedCourseId) {
      setRows([])
      return
    }
    void loadCourseRequirements(Number(selectedCourseId))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedCourseId])

  const loadLookups = async () => {
    try {
      setIsLoading(true)
      setError('')
      const [cs, tss] = await Promise.all([
        courseAPI.list(0, 5000),
        timeslotAPI.list(0, 5000),
      ])

      setCourses(normalizeList(cs) as Course[])
      setTimeslots(normalizeList(tss) as Timeslot[])
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to load courses/timeslots'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const coursesSorted = useMemo(() => {
    const list = [...(courses || [])]
    list.sort((a, b) => a.course_code.localeCompare(b.course_code))
    return list
  }, [courses])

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
            <label className="block text-sm font-medium text-gray-700 mb-2">Course</label>
            <select
              value={selectedCourseId}
              onChange={(e) => setSelectedCourseId(e.target.value ? Number(e.target.value) : '')}
              className="w-full px-4 py-2 border border-gray-300 rounded-lg"
            >
              <option value="">Select Course</option>
              {coursesSorted.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.course_code} - {c.course_name}
                </option>
              ))}
            </select>
          </div>
        </div>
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
