import { useState, useEffect } from 'react'
import { courseAPI } from '../api/endpoints'
import { Course } from '../api/types'
import DataTable, { Column } from '../components/DataTable'
import FormModal, { FormField } from '../components/FormModal'

export default function Courses() {
  const [courses, setCourses] = useState<Course[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState('')
  const [showModal, setShowModal] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [formValues, setFormValues] = useState<Record<string, any>>({})
  const [formError, setFormError] = useState('')

  useEffect(() => {
    loadCourses()
  }, [])

  const loadCourses = async () => {
    try {
      setIsLoading(true)
      setError('')
      const response = await courseAPI.list(0, 100)
      setCourses(response.items || response || [])
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to load courses'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const handleAdd = () => {
    setEditingId(null)
    setFormValues({
      course_code: '',
      course_name: '',
      year_level: 1,
      is_lab: false,
      units: 3,
      lecture_hours: 3,
      lab_hours: 0,
    })
    setFormError('')
    setShowModal(true)
  }

  const handleEdit = (course: Course) => {
    setEditingId(course.id)
    setFormValues({
      course_code: course.course_code,
      course_name: course.course_name,
      year_level: course.year_level,
      is_lab: course.is_lab,
      units: (course as any).units ?? 3,
      lecture_hours: course.lecture_hours,
      lab_hours: course.lab_hours,
    })
    setFormError('')
    setShowModal(true)
  }

  const handleDelete = async (id: number) => {
    try {
      setIsLoading(true)
      await courseAPI.delete(id)
      setCourses(courses.filter((c) => c.id !== id))
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to delete course'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const handleSubmit = async (values: Record<string, any>) => {
    try {
      setIsLoading(true)
      setFormError('')
      const payload = {
        ...values,
        year_level: parseInt(values.year_level),
        units: parseInt(values.units),
        lecture_hours: parseInt(values.lecture_hours),
        lab_hours: parseInt(values.lab_hours),
      }
      if (editingId) {
        const updated = await courseAPI.update(editingId, payload)
        setCourses(courses.map((c) => (c.id === editingId ? updated : c)))
      } else {
        const created = await courseAPI.create(payload)
        setCourses([...courses, created])
      }
      setShowModal(false)
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to save course'
      setFormError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const columns: Column<Course>[] = [
    {
      header: 'Code',
      key: 'course_code',
    },
    {
      header: 'Name',
      key: 'course_name',
    },
    {
      header: 'Year',
      key: 'year_level',
    },
    {
      header: 'Units',
      key: 'units' as any,
      render: (value) => (value ?? '—') as any,
    },
    {
      header: 'Lecture Hours',
      key: 'lecture_hours',
    },
    {
      header: 'Lab Hours',
      key: 'lab_hours',
    },
    {
      header: 'Lab',
      key: 'is_lab',
      render: (value) => (value ? 'Yes' : 'No'),
    },
  ]

  const fields: FormField[] = [
    {
      name: 'course_code',
      label: 'Course Code',
      type: 'text',
      placeholder: 'e.g., CS101',
      required: true,
    },
    {
      name: 'course_name',
      label: 'Course Name',
      type: 'text',
      placeholder: 'e.g., Introduction to Programming',
      required: true,
    },
    {
      name: 'year_level',
      label: 'Year Level',
      type: 'number',
      required: true,
    },
    {
      name: 'units',
      label: 'Units',
      type: 'number',
      required: true,
    },
    {
      name: 'lecture_hours',
      label: 'Lecture Hours',
      type: 'number',
      required: true,
    },
    {
      name: 'lab_hours',
      label: 'Lab Hours',
      type: 'number',
      required: true,
    },
    {
      name: 'is_lab',
      label: 'Is Lab Course',
      type: 'checkbox',
    },
  ]

  return (
    <div className="space-y-6">
      {error && (
        <div className="p-4 bg-red-50 border border-red-200 text-red-700 rounded-lg">
          {error}
        </div>
      )}

      <DataTable
        title="📚 Courses"
        data={courses}
        columns={columns}
        onAdd={handleAdd}
        onEdit={handleEdit}
        onDelete={handleDelete}
        isLoading={isLoading}
      />

      <FormModal
        title={editingId ? 'Edit Course' : 'Add Course'}
        isOpen={showModal}
        fields={fields}
        values={formValues}
        onClose={() => setShowModal(false)}
        onSubmit={handleSubmit}
        isLoading={isLoading}
        error={formError}
        onValueChange={(name, value) =>
          setFormValues({ ...formValues, [name]: value })
        }
      />
    </div>
  )
}
