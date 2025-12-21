import { useEffect, useMemo, useState } from 'react'
import { Plus, ChevronDown, ChevronRight, Building2, BookOpen, GraduationCap } from 'lucide-react'
import DataTable, { Column } from '../components/DataTable'
import FormModal, { FormField } from '../components/FormModal'
import BulkEditModal from '../components/BulkEditModal'
import { offeringAPI } from '../api/endpoints'
import { useCourseOfferingsCatalog, type OfferingRow } from '../hooks/useCourseOfferingsCatalog'

export default function CourseOfferings() {
  const {
    isLoading,
    error,
    reload,
    courses,
    professors,
    curriculumOptions,
    grouped,
    upsertOffering,
    removeOffering,
  } = useCourseOfferingsCatalog()

  const [isMutating, setIsMutating] = useState(false)
  const [pageError, setPageError] = useState('')

  const [showModal, setShowModal] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [formValues, setFormValues] = useState<Record<string, any>>({})
  const [formError, setFormError] = useState('')

  const [bulkShowModal, setBulkShowModal] = useState(false)
  const [bulkIds, setBulkIds] = useState<number[]>([])
  const [bulkError, setBulkError] = useState('')

  // Collapsible state for departments, curricula, and year levels
  const [expandedDepts, setExpandedDepts] = useState<Record<string, boolean>>({})
  const [expandedCurricula, setExpandedCurricula] = useState<Record<string, boolean>>({})
  const [expandedYears, setExpandedYears] = useState<Record<string, boolean>>({})

  const toggleDept = (key: string) => setExpandedDepts((prev) => ({ ...prev, [key]: !prev[key] }))
  const toggleCurriculum = (key: string) => setExpandedCurricula((prev) => ({ ...prev, [key]: !prev[key] }))
  const toggleYear = (key: string) => setExpandedYears((prev) => ({ ...prev, [key]: !prev[key] }))

  useEffect(() => {
    void reload()
  }, [])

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

  const allOfferings = useMemo(() => {
    return grouped.flatMap((deptGroup) =>
      deptGroup.curricula.flatMap((currGroup) =>
        currGroup.year_groups.flatMap((yearGroup) => yearGroup.offerings)
      )
    )
  }, [grouped])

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
      setIsMutating(true)
      setPageError('')
      await offeringAPI.delete(id)
      removeOffering(id)
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to delete offering'
      setPageError(message)
    } finally {
      setIsMutating(false)
    }
  }

  const openBulkEdit = async (ids: Array<number | string>) => {
    setBulkIds(ids.map((x) => Number(x)).filter((x) => Number.isFinite(x)))
    setBulkError('')
    setBulkShowModal(true)
  }

  const handleBulkDelete = async (ids: Array<number | string>) => {
    try {
      setIsMutating(true)
      setPageError('')
      const normalized = ids.map((x) => Number(x)).filter((x) => Number.isFinite(x))
      await Promise.all(normalized.map((id) => offeringAPI.delete(id)))
      for (const id of normalized) removeOffering(id)
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to bulk delete offerings'
      setPageError(message)
    } finally {
      setIsMutating(false)
    }
  }

  const handleBulkSubmit = async (updatedRows: Array<{ id: string | number } & Record<string, any>>) => {
    try {
      setIsMutating(true)
      setBulkError('')

      const updated = await Promise.all(
        updatedRows.map(async (r) => {
          const isLocked = Boolean(r.is_professor_locked)
          const profRaw = r.professor_id
          const professorId = profRaw === '' || profRaw == null ? null : Number(profRaw)

          if (isLocked && !professorId) {
            throw new Error('Professor is required when “Professor Locked” is enabled')
          }

          const payload: any = {
            course_id: Number(r.course_id),
            professor_id: professorId,
            is_professor_locked: isLocked,
            curriculum_version_id: Number(r.curriculum_version_id),
            academic_year: Number(r.academic_year),
            semester: Number(r.semester),
            section_id: String(r.section_id || '').trim(),
            expected_student_count:
              r.expected_student_count === '' || r.expected_student_count == null ? null : Number(r.expected_student_count),
            notes: r.notes ? String(r.notes) : null,
          }

          return offeringAPI.update(Number(r.id), payload)
        })
      )

      for (const u of updated) upsertOffering(u)
      setBulkShowModal(false)
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to bulk edit offerings'
      setBulkError(message)
    } finally {
      setIsMutating(false)
    }
  }

  const handleSubmit = async (values: Record<string, any>) => {
    try {
      setIsMutating(true)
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
        upsertOffering(updated)
      } else {
        const autoSplit = Boolean(values.auto_split)
        const created = await offeringAPI.create(payload, { auto_split: autoSplit })
        upsertOffering(created)
      }

      setShowModal(false)
    } catch (err: any) {
      const message = err?.response?.data?.detail || err?.message || 'Failed to save offering'
      setFormError(message)
    } finally {
      setIsMutating(false)
    }
  }

  const columns: Column<OfferingRow>[] = [
    { header: 'Course', key: 'course' },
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

  const bulkFields: FormField[] = [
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

  return (
    <div className="space-y-6">
      {(error || pageError) && (
        <div className="p-4 bg-red-50 border border-red-200 text-red-700 rounded-lg">{pageError || error}</div>
      )}

      <div className="flex items-center justify-between">
        <h2 className="text-2xl font-bold">📚 Course Offerings</h2>
        <button onClick={handleAdd} className="btn btn-primary flex items-center gap-2">
          <Plus size={20} />
          Add New
        </button>
      </div>

      <div className="space-y-6">
        {grouped.length === 0 ? (
          <div className="card text-center py-12">
            <div className="text-6xl mb-4">📭</div>
            <h3 className="text-xl font-semibold text-gray-700 mb-2">No Course Offerings Found</h3>
            <p className="text-gray-500">Add course offerings to get started.</p>
          </div>
        ) : (
          grouped.map((deptGroup) => {
            const deptKey = deptGroup.department?.id ?? deptGroup.department_label
            const deptExpanded = expandedDepts[deptKey] ?? true
            const totalOfferings = deptGroup.curricula.reduce((s, c) => s + c.total_offerings, 0)

            return (
              <div key={deptKey} className="card border-l-4 border-l-blue-500">
                {/* Department Header */}
                <button
                  type="button"
                  onClick={() => toggleDept(deptKey)}
                  className="w-full text-left"
                >
                  <div className="flex items-center justify-between gap-3">
                    <div className="flex items-center gap-3">
                      {deptExpanded ? <ChevronDown size={20} className="text-gray-500" /> : <ChevronRight size={20} className="text-gray-500" />}
                      <Building2 size={24} className="text-blue-600" />
                      <div>
                        <div className="text-lg font-bold text-gray-800">{deptGroup.department_label}</div>
                        <div className="text-sm text-gray-500">
                          {deptGroup.curricula.length} curriculum(s) • {totalOfferings} offering(s)
                        </div>
                      </div>
                    </div>
                  </div>
                </button>

                {deptExpanded && (
                  <div className="mt-4 ml-6 space-y-4">
                    {deptGroup.curricula.map((currGroup) => {
                      const currKey = `${deptKey}||${currGroup.curriculum?.id ?? currGroup.curriculum_label}`
                      const currExpanded = expandedCurricula[currKey] ?? true

                      return (
                        <div key={currKey} className="border-l-2 border-l-purple-300 pl-4">
                          {/* Curriculum Header */}
                          <button
                            type="button"
                            onClick={() => toggleCurriculum(currKey)}
                            className="w-full text-left mb-3"
                          >
                            <div className="flex items-center gap-2">
                              {currExpanded ? <ChevronDown size={16} className="text-gray-400" /> : <ChevronRight size={16} className="text-gray-400" />}
                              <BookOpen size={18} className="text-purple-600" />
                              <span className="font-semibold text-gray-700">{currGroup.curriculum_label}</span>
                              <span className="text-sm text-gray-500">({currGroup.total_offerings} offerings)</span>
                            </div>
                          </button>

                          {currExpanded && (
                            <div className="space-y-3 ml-6">
                              {currGroup.year_groups.map((yearGroup) => {
                                const yearKey = `${currKey}||${yearGroup.year_level ?? 'NA'}`
                                const yearExpanded = expandedYears[yearKey] ?? true

                                return (
                                  <div key={yearKey} className="rounded-lg border border-gray-200 bg-gray-50">
                                    {/* Year Level Header */}
                                    <div className="p-3">
                                      <button
                                        type="button"
                                        onClick={() => toggleYear(yearKey)}
                                        className="flex items-center gap-2 text-left"
                                      >
                                        {yearExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                                        <GraduationCap size={16} className="text-green-600" />
                                        <span className="font-medium">{yearGroup.year_label}</span>
                                        <span className="text-sm text-gray-500">({yearGroup.offerings.length} subjects)</span>
                                      </button>
                                    </div>

                                    {yearExpanded && (
                                      <div className="border-t border-gray-200">
                                        <DataTable
                                          title={undefined}
                                          data={yearGroup.offerings}
                                          columns={columns}
                                          onEdit={handleEdit}
                                          onDelete={(id) => handleDelete(Number(id))}
                                          onBulkEdit={openBulkEdit}
                                          onBulkDelete={handleBulkDelete}
                                          isLoading={isLoading || isMutating}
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

      <FormModal
        title={editingId ? 'Edit Course Offering' : 'Add Course Offering'}
        isOpen={showModal}
        fields={fields}
        values={formValues}
        onClose={() => setShowModal(false)}
        onSubmit={handleSubmit}
        isLoading={isLoading || isMutating}
        error={formError}
        onValueChange={(name, value) => setFormValues({ ...formValues, [name]: value })}
      />

      <BulkEditModal
        title={bulkIds.length > 0 ? `Bulk Edit Offerings (${bulkIds.length})` : 'Bulk Edit Offerings'}
        isOpen={bulkShowModal}
        fields={bulkFields}
        rows={allOfferings.filter((o) => bulkIds.includes(o.id)) as any}
        onClose={() => setBulkShowModal(false)}
        onSubmit={handleBulkSubmit as any}
        isLoading={isLoading || isMutating}
        error={bulkError}
        rowLabel={(r: any) => `${r.course} (${r.section_id})`}
      />
    </div>
  )
}
