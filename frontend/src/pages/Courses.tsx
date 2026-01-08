import { useState, useEffect, useMemo } from 'react'
import { Plus, ChevronDown, ChevronRight, Building2, GraduationCap } from 'lucide-react'
import { courseAPI, departmentAPI } from '../api/endpoints'
import { Course, Department } from '../api/types'
import DataTable, { Column } from '../components/DataTable'
import FormModal, { FormField } from '../components/FormModal'
import BulkEditModal from '../components/BulkEditModal'

type CourseRow = Course & {
  department_id?: string
  department_label?: string
}

type YearGroup = {
  year_level: number | null
  year_label: string
  courses: CourseRow[]
}

type DepartmentGroup = {
  department: Department | null
  department_label: string
  year_groups: YearGroup[]
  total_courses: number
}

const PREFERRED_DEPARTMENT_ORDER = ['cpe', 'ece', 'cpe/ece', 'ce/archi', 'natschi', 'math']

function normalizeDeptCode(value: string): string {
  return String(value || '').trim().toLowerCase().replace(/\s+/g, '')
}

function departmentOrderIndex(deptCode: string): number {
  const normalized = normalizeDeptCode(deptCode)
  const idx = PREFERRED_DEPARTMENT_ORDER.indexOf(normalized)
  return idx === -1 ? Number.POSITIVE_INFINITY : idx
}

export default function Courses() {
  const [courses, setCourses] = useState<CourseRow[]>([])
  const [departments, setDepartments] = useState<Department[]>([])
  const [courseDeptMap, setCourseDeptMap] = useState<Record<number, string[]>>({})
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState('')
  const [showModal, setShowModal] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [formValues, setFormValues] = useState<Record<string, any>>({})
  const [formError, setFormError] = useState('')

  const [bulkShowModal, setBulkShowModal] = useState(false)
  const [bulkIds, setBulkIds] = useState<number[]>([])
  const [bulkError, setBulkError] = useState('')

  // Collapsible state
  const [expandedDepts, setExpandedDepts] = useState<Record<string, boolean>>({})
  const [expandedYears, setExpandedYears] = useState<Record<string, boolean>>({})

  const toggleDept = (key: string) => setExpandedDepts((prev) => ({ ...prev, [key]: !prev[key] }))
  const toggleYear = (key: string) => setExpandedYears((prev) => ({ ...prev, [key]: !prev[key] }))

  useEffect(() => {
    loadAll()
  }, [])

  const normalizeList = (data: any): any[] => {
    if (!data) return []
    if (Array.isArray(data)) return data
    if (Array.isArray(data.items)) return data.items
    return []
  }

  const loadAll = async () => {
    try {
      setIsLoading(true)
      setError('')

      // Load departments and courses
      const [deptData, courseData] = await Promise.all([
        departmentAPI.list(0, 500),
        courseAPI.list(0, 5000),
      ])

      const deptList = normalizeList(deptData) as Department[]
      const courseList = normalizeList(courseData) as Course[]

      setDepartments(deptList)

      // For each department, get its courses to build the mapping
      const deptCourseMap: Record<number, string[]> = {}
      await Promise.all(
        deptList.map(async (dept) => {
          try {
            const deptCourses = await departmentAPI.getCourses(dept.id)
            const deptCourseList = normalizeList(deptCourses)

            for (const dc of deptCourseList) {
              const courseId = dc.course_id ?? dc.id
              if (courseId) {
                if (!deptCourseMap[courseId]) {
                  deptCourseMap[courseId] = []
                }
                if (!deptCourseMap[courseId].includes(dept.id)) {
                  deptCourseMap[courseId].push(dept.id)
                }
              }
            }
          } catch (e: any) {
            // Ignore per-department mapping failures; other departments may still load.
          }
        })
      )
      setCourseDeptMap(deptCourseMap)
      setCourses(courseList)
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to load courses'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const departmentsById = useMemo(() => {
    return Object.fromEntries((departments || []).map((d) => [d.id, d])) as Record<string, Department>
  }, [departments])

  const grouped = useMemo((): DepartmentGroup[] => {
    const deptBuckets = new Map<string, Map<number | null, CourseRow[]>>()
    const unknownDeptKey = '__unknown__'

    for (const course of courses) {
      const deptIds = courseDeptMap[course.id] ?? []
      const yearLevel = course.year_level ?? null

      // If course has no departments, put in unknown bucket
      if (deptIds.length === 0) {
        if (!deptBuckets.has(unknownDeptKey)) deptBuckets.set(unknownDeptKey, new Map())
        const yearBuckets = deptBuckets.get(unknownDeptKey)!
        if (!yearBuckets.has(yearLevel)) yearBuckets.set(yearLevel, [])
        yearBuckets.get(yearLevel)!.push(course)
      } else {
        // Add course to each department it belongs to
        for (const deptId of deptIds) {
          if (!deptBuckets.has(deptId)) deptBuckets.set(deptId, new Map())
          const yearBuckets = deptBuckets.get(deptId)!
          if (!yearBuckets.has(yearLevel)) yearBuckets.set(yearLevel, [])
          yearBuckets.get(yearLevel)!.push(course)
        }
      }
    }

    const groups: DepartmentGroup[] = []
    for (const [deptId, yearBuckets] of deptBuckets.entries()) {
      const dept = deptId !== unknownDeptKey ? departmentsById[deptId] ?? null : null
      const departmentLabel = dept
        ? `${dept.department_code} - ${dept.department_name}`
        : 'Unassigned / Shared Courses'

      const yearGroups: YearGroup[] = []
      let totalCourses = 0

      for (const [yearLevel, yearCourses] of yearBuckets.entries()) {
        const sortedCourses = [...yearCourses].sort((a, b) => a.course_code.localeCompare(b.course_code))
        totalCourses += sortedCourses.length

        yearGroups.push({
          year_level: yearLevel,
          year_label: yearLevel != null ? `Year ${yearLevel}` : 'Unspecified Year',
          courses: sortedCourses,
        })
      }

      yearGroups.sort((a, b) => (a.year_level ?? 999) - (b.year_level ?? 999))

      groups.push({
        department: dept,
        department_label: departmentLabel,
        year_groups: yearGroups,
        total_courses: totalCourses,
      })
    }

    groups.sort((a, b) => {
      const ao = departmentOrderIndex(a.department?.department_code ?? '')
      const bo = departmentOrderIndex(b.department?.department_code ?? '')
      if (ao !== bo) return ao - bo
      return a.department_label.localeCompare(b.department_label)
    })

    return groups
  }, [courses, courseDeptMap, departmentsById])

  const departmentOptions = useMemo(() => {
    const list = [...(departments || [])]
    list.sort((a, b) => {
      const ao = departmentOrderIndex(a.department_code)
      const bo = departmentOrderIndex(b.department_code)
      if (ao !== bo) return ao - bo
      return a.department_code.localeCompare(b.department_code)
    })
    return list.map((d) => ({
      value: d.id,
      label: `${d.department_code} - ${d.department_name}`,
    }))
  }, [departments])

  const handleAdd = () => {
    setEditingId(null)
    setFormValues({
      course_code: '',
      course_name: '',
      department_id: '',
      year_level: 1,
      is_lab: false,
      units: 3,
      pay_units: 3,
      lecture_hours: 3,
      lab_hours: 0,
    })
    setFormError('')
    setShowModal(true)
  }

  const handleEdit = (course: CourseRow) => {
    setEditingId(course.id)
    const units = (course as any).units ?? 3
    setFormValues({
      course_code: course.course_code,
      course_name: course.course_name,
      department_id: (courseDeptMap[course.id] ?? [])[0] ?? '',
      year_level: course.year_level,
      is_lab: course.is_lab,
      units,
      pay_units: (course as any).pay_units ?? units,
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

  const openBulkEdit = async (ids: Array<number | string>) => {
    setBulkIds(ids.map((x) => Number(x)).filter((x) => Number.isFinite(x)))
    setBulkError('')
    setBulkShowModal(true)
  }

  const handleBulkDelete = async (ids: Array<number | string>) => {
    try {
      setIsLoading(true)
      setError('')
      const normalized = ids.map((x) => Number(x)).filter((x) => Number.isFinite(x))
      await Promise.all(normalized.map((id) => courseAPI.delete(id)))
      setCourses((prev) => prev.filter((c) => !normalized.includes(c.id)))
      void loadAll()
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to bulk delete courses'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const handleBulkSubmit = async (updatedRows: Array<{ id: string | number } & Record<string, any>>) => {
    try {
      setIsLoading(true)
      setBulkError('')

      const updated = await Promise.all(
        updatedRows.map(async (r) => {
          const courseId = Number(r.id)
          const nextDeptId = String(r.department_id || '')
          const currentDeptId = String((courseDeptMap[courseId] ?? [])[0] || '')

          const res = await courseAPI.update(courseId, {
            course_code: r.course_code,
            course_name: r.course_name,
            year_level: Number(r.year_level),
            units: Number(r.units),
            pay_units: r.pay_units != null ? Number(r.pay_units) : undefined,
            lecture_hours: Number(r.lecture_hours),
            lab_hours: Number(r.lab_hours),
            is_lab: Boolean(r.is_lab),
          } as any)

          if (nextDeptId !== currentDeptId) {
            if (currentDeptId) {
              await courseAPI.unassignFromDepartment(courseId, currentDeptId)
            }
            if (nextDeptId) {
              await courseAPI.assignToDepartment(courseId, nextDeptId, true)
            }
          }

          return res
        })
      )
      const updatedById = new Map(updated.map((u: any) => [u.id, u]))
      setCourses((prev) => prev.map((c) => updatedById.get(c.id) ?? c))
      setBulkShowModal(false)
      void loadAll()
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to bulk edit courses'
      setBulkError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const handleSubmit = async (values: Record<string, any>) => {
    try {
      setIsLoading(true)
      setFormError('')

      const nextDeptId = String(values.department_id || '')
      const payload = {
        ...Object.fromEntries(Object.entries(values).filter(([k]) => k !== 'department_id')),
        year_level: parseInt(values.year_level),
        units: parseInt(values.units),
        pay_units: values.pay_units != null && String(values.pay_units).trim() !== '' ? parseInt(values.pay_units) : undefined,
        lecture_hours: parseInt(values.lecture_hours),
        lab_hours: parseInt(values.lab_hours),
      }
      if (editingId) {
        const updated = await courseAPI.update(editingId, payload)
        setCourses(courses.map((c) => (c.id === editingId ? updated : c)))

        const currentDeptId = String((courseDeptMap[editingId] ?? [])[0] || '')
        if (nextDeptId !== currentDeptId) {
          if (currentDeptId) {
            await courseAPI.unassignFromDepartment(editingId, currentDeptId)
          }
          if (nextDeptId) {
            await courseAPI.assignToDepartment(editingId, nextDeptId, true)
          }
        }
      } else {
        const created = await courseAPI.create(payload)
        setCourses([...courses, created])

        if (nextDeptId) {
          await courseAPI.assignToDepartment(created.id, nextDeptId, true)
        }
      }
      setShowModal(false)
      // Reload to get updated department mappings
      void loadAll()
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to save course'
      setFormError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const columns: Column<CourseRow>[] = [
    { header: 'Code', key: 'course_code', width: '120px' },
    { header: 'Name', key: 'course_name' },
    { header: 'Units', key: 'units' as any, width: '80px', render: (value) => (value ?? '—') as any },
    { header: 'Pay Units', key: 'pay_units' as any, width: '90px', render: (_, row) => ((row as any)?.pay_units ?? (row as any)?.units ?? '—') as any },
    { header: 'Lec Hrs', key: 'lecture_hours', width: '90px' },
    { header: 'Lab Hrs', key: 'lab_hours', width: '90px' },
    { header: 'Lab', key: 'is_lab', width: '70px', render: (value) => (value ? 'Yes' : 'No') },
  ]

  const fields: FormField[] = [
    { name: 'course_code', label: 'Course Code', type: 'text', placeholder: 'e.g., CS101', required: true },
    { name: 'course_name', label: 'Course Name', type: 'text', placeholder: 'e.g., Introduction to Programming', required: true },
    { name: 'department_id', label: 'Department', type: 'select', options: departmentOptions },
    { name: 'year_level', label: 'Year Level', type: 'number', required: true },
    { name: 'units', label: 'Units', type: 'number', required: true },
    { name: 'pay_units', label: 'Pay Units', type: 'number', required: false },
    { name: 'lecture_hours', label: 'Lecture Hours', type: 'number', required: true },
    { name: 'lab_hours', label: 'Lab Hours', type: 'number', required: true },
    { name: 'is_lab', label: 'Is Lab Course', type: 'checkbox' },
  ]

  const bulkRows = useMemo(() => {
    const selected = courses.filter((c) => bulkIds.includes(c.id))
    return selected.map((c) => ({
      ...c,
      department_id: (courseDeptMap[c.id] ?? [])[0] ?? '',
    }))
  }, [bulkIds, courses, courseDeptMap])

  return (
    <div className="space-y-6">
      {error && (
        <div className="p-4 bg-red-50 border border-red-200 text-red-700 rounded-lg">{error}</div>
      )}


      <div className="flex items-center justify-between">
        <h2 className="text-2xl font-bold">📚 Courses</h2>
        <button onClick={handleAdd} className="btn btn-primary flex items-center gap-2">
          <Plus size={20} />
          Add New
        </button>
      </div>

      <div className="space-y-6">
        {grouped.length === 0 ? (
          <div className="card text-center py-12">
            <div className="text-6xl mb-4">📭</div>
            <h3 className="text-xl font-semibold text-gray-700 mb-2">No Courses Found</h3>
            <p className="text-gray-500">Add courses to get started.</p>
          </div>
        ) : (
          grouped.map((deptGroup) => {
            const deptKey = deptGroup.department?.id ?? deptGroup.department_label
            const deptExpanded = expandedDepts[deptKey] ?? true

            return (
              <div key={deptKey} className="card border-l-4 border-l-blue-500">
                {/* Department Header */}
                <button type="button" onClick={() => toggleDept(deptKey)} className="w-full text-left">
                  <div className="flex items-center justify-between gap-3">
                    <div className="flex items-center gap-3">
                      {deptExpanded ? <ChevronDown size={20} className="text-gray-500" /> : <ChevronRight size={20} className="text-gray-500" />}
                      <Building2 size={24} className="text-blue-600" />
                      <div>
                        <div className="text-lg font-bold text-gray-800">{deptGroup.department_label}</div>
                        <div className="text-sm text-gray-500">
                          {deptGroup.year_groups.length} year level(s) • {deptGroup.total_courses} course(s)
                        </div>
                      </div>
                    </div>
                  </div>
                </button>

                {deptExpanded && (
                  <div className="mt-4 ml-6 space-y-3">
                    {deptGroup.year_groups.map((yearGroup) => {
                      const yearKey = `${deptKey}||${yearGroup.year_level ?? 'NA'}`
                      const yearExpanded = expandedYears[yearKey] ?? true

                      return (
                        <div key={yearKey} className="rounded-lg border border-gray-200 bg-gray-50">
                          {/* Year Level Header */}
                          <div className="p-3">
                            <button type="button" onClick={() => toggleYear(yearKey)} className="flex items-center gap-2 text-left">
                              {yearExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                              <GraduationCap size={16} className="text-green-600" />
                              <span className="font-medium">{yearGroup.year_label}</span>
                              <span className="text-sm text-gray-500">({yearGroup.courses.length} courses)</span>
                            </button>
                          </div>

                          {yearExpanded && (
                            <div className="border-t border-gray-200">
                              <DataTable
                                title={undefined}
                                data={yearGroup.courses}
                                columns={columns}
                                onEdit={handleEdit}
                                onDelete={(id) => handleDelete(Number(id))}
                                onBulkEdit={openBulkEdit}
                                onBulkDelete={handleBulkDelete}
                                isLoading={isLoading}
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
          })
        )}
      </div>

      <FormModal
        title={editingId ? 'Edit Course' : 'Add Course'}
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
        title={bulkIds.length > 0 ? `Bulk Edit Courses (${bulkIds.length})` : 'Bulk Edit Courses'}
        isOpen={bulkShowModal}
        fields={fields}
        rows={bulkRows as any}
        onClose={() => setBulkShowModal(false)}
        onSubmit={handleBulkSubmit as any}
        isLoading={isLoading}
        error={bulkError}
        rowLabel={(r: any) => r.course_code || `#${r.id}`}
      />
    </div>
  )
}
