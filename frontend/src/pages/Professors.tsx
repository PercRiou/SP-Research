import { useMemo, useState, useEffect } from 'react'
import { Plus, Users } from 'lucide-react'
import { professorAPI, departmentAPI } from '../api/endpoints'
import { Professor, Department } from '../api/types'
import DataTable, { Column } from '../components/DataTable'
import FormModal, { FormField } from '../components/FormModal'
import BulkEditModal from '../components/BulkEditModal'
import { useUIStore } from '../store'
import { CHAIR_MODE_LABELS, getChairModeDepartmentIds, getDefaultDepartmentForChairMode, type ChairMode } from '../utils/chairMode'

export default function Professors() {
  const chairMode = useUIStore((state) => state.chairMode)
  const [professors, setProfessors] = useState<Professor[]>([])
  const [departments, setDepartments] = useState<Department[]>([])
  const [searchQuery, setSearchQuery] = useState('')
  const [programFilter, setProgramFilter] = useState('all')
  const [sortOption, setSortOption] = useState('name_asc')
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState('')
  const [showModal, setShowModal] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [formValues, setFormValues] = useState<Record<string, any>>({})
  const [formError, setFormError] = useState('')

  const [bulkShowModal, setBulkShowModal] = useState(false)
  const [bulkIds, setBulkIds] = useState<number[]>([])
  const [bulkError, setBulkError] = useState('')
  const allowedDepartmentIds = useMemo(() => getChairModeDepartmentIds(chairMode), [chairMode])

  useEffect(() => {
    void loadDepartments()
  }, [])

  useEffect(() => {
    void loadProfessors(programFilter, chairMode)
  }, [programFilter, chairMode])

  useEffect(() => {
    setProgramFilter((previous) => {
      if (chairMode === 'all') return previous
      if (previous !== 'all' && allowedDepartmentIds.includes(previous)) return previous
      const defaultDepartmentId = getDefaultDepartmentForChairMode(chairMode)
      return defaultDepartmentId ?? 'all'
    })
  }, [allowedDepartmentIds, chairMode])

  const loadDepartments = async () => {
    try {
      const deptsRes = await departmentAPI.list(0, 100)
      setDepartments(deptsRes.items || deptsRes || [])
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to load departments'
      setError(message)
    }
  }

  const loadProfessors = async (departmentId: string, activeChairMode: ChairMode) => {
    try {
      setIsLoading(true)
      setError('')
      const profsRes = await professorAPI.list(0, 100, departmentId !== 'all' ? departmentId : undefined)
      const items = profsRes.items || profsRes || []
      const scopedDepartmentIds = getChairModeDepartmentIds(activeChairMode)
      const scopedItems = scopedDepartmentIds.length === 0
        ? items
        : items.filter((professor: Professor) => {
            const professorDepartmentIds = Array.isArray(professor.department_ids) && professor.department_ids.length > 0
              ? professor.department_ids.map((id) => String(id))
              : (professor.department_id ? [String(professor.department_id)] : [])
            return professorDepartmentIds.some((id) => scopedDepartmentIds.includes(id))
          })
      setProfessors(scopedItems)
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to load data'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const departmentsById = useMemo(() => {
    return Object.fromEntries((departments || []).map((d) => [String(d.id), d])) as Record<string, Department>
  }, [departments])

  const visibleDepartments = useMemo(() => {
    if (chairMode === 'all') return departments
    return departments.filter((department) => allowedDepartmentIds.includes(String(department.id)))
  }, [allowedDepartmentIds, chairMode, departments])

  const selectedDepartment = useMemo(() => {
    if (programFilter === 'all') return null
    return visibleDepartments.find((department) => String(department.id) === programFilter) ?? null
  }, [programFilter, visibleDepartments])

  const sortedProfessors = useMemo(() => {
    const normalizedQuery = searchQuery.trim().toLowerCase()

    const filtered = professors.filter((professor) => {
      if (!normalizedQuery) return true

      const employeeId = String(professor.employee_id || '').toLowerCase()
      const professorName = String(professor.professor_name || '').toLowerCase()
      return employeeId.includes(normalizedQuery) || professorName.includes(normalizedQuery)
    })

    const sorted = [...filtered]
    sorted.sort((a, b) => {
      if (sortOption === 'name_desc') {
        return b.professor_name.localeCompare(a.professor_name)
      }
      if (sortOption === 'employee_asc') {
        return String(a.employee_id || '').localeCompare(String(b.employee_id || ''))
      }
      if (sortOption === 'employee_desc') {
        return String(b.employee_id || '').localeCompare(String(a.employee_id || ''))
      }
      return a.professor_name.localeCompare(b.professor_name)
    })

    return sorted
  }, [professors, searchQuery, sortOption])

  const sortLabel = useMemo(() => {
    switch (sortOption) {
      case 'name_desc':
        return 'Name (Z-A)'
      case 'employee_asc':
        return 'Employee ID (Ascending)'
      case 'employee_desc':
        return 'Employee ID (Descending)'
      case 'name_asc':
      default:
        return 'Name (A-Z)'
    }
  }, [sortOption])

  const renderDepartments = (professor: Professor) => {
    const allIds = Array.isArray(professor.department_ids) && professor.department_ids.length > 0
      ? professor.department_ids.map((id) => String(id))
      : (professor.department_id ? [String(professor.department_id)] : [])

    if (allIds.length === 0) return 'N/A'

    return allIds
      .map((id) => departmentsById[id]?.department_code || departmentsById[id]?.department_name || id)
      .join(', ')
  }

  const handleAdd = () => {
    setEditingId(null)
    setFormValues({
      employee_id: '',
      professor_name: '',
      department_ids: programFilter !== 'all' ? [programFilter] : (getDefaultDepartmentForChairMode(chairMode) ? [getDefaultDepartmentForChairMode(chairMode)!] : []),
      min_teaching_units: 1,
      max_teaching_units: 6,
    })
    setFormError('')
    setShowModal(true)
  }

  const handleEdit = (prof: Professor) => {
    setEditingId(prof.id)
    setFormValues({
      employee_id: prof.employee_id || '',
      professor_name: prof.professor_name,
      department_ids: (prof.department_ids && prof.department_ids.length > 0)
        ? prof.department_ids
        : (prof.department_id ? [prof.department_id] : []),
      min_teaching_units: prof.min_teaching_units,
      max_teaching_units: prof.max_teaching_units,
    })
    setFormError('')
    setShowModal(true)
  }

  const handleDelete = async (id: number) => {
    try {
      setIsLoading(true)
      await professorAPI.delete(id)
      await loadProfessors(programFilter, chairMode)
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to delete professor'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const handleSubmit = async (values: Record<string, any>) => {
    try {
      setIsLoading(true)
      setFormError('')
      const selectedDepartmentIds = Array.isArray(values.department_ids)
        ? values.department_ids.map(String).filter((v: string) => v.length > 0)
        : []
      if (selectedDepartmentIds.length === 0) {
        setFormError('Please select at least one Program')
        setIsLoading(false)
        return
      }
      const payload = {
        ...values,
        department_id: selectedDepartmentIds[0],
        department_ids: selectedDepartmentIds,
        min_teaching_units: parseInt(values.min_teaching_units),
        max_teaching_units: parseInt(values.max_teaching_units),
      }
      if (editingId) {
        await professorAPI.update(editingId, payload)
      } else {
        await professorAPI.create(payload)
      }
      await loadProfessors(programFilter, chairMode)
      setShowModal(false)
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to save professor'
      setFormError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const columns: Column<Professor>[] = [
    {
      header: 'Employee ID',
      key: 'employee_id',
      width: '140px',
      render: (v) => (v ? String(v) : '-'),
    },
    {
      header: 'Name',
      key: 'professor_name',
    },
    {
      header: 'Programs',
      key: 'department_id',
      render: (_value, row) => {
        return renderDepartments(row)
      },
    },
    {
      header: 'Min Teaching Pay Units',
      key: 'min_teaching_units',
    },
    {
      header: 'Max Teaching Pay Units',
      key: 'max_teaching_units',
    },
  ]

  const fields: FormField[] = [
    {
      name: 'employee_id',
      label: 'Employee ID',
      type: 'text',
      placeholder: 'e.g., 2025-000123',
      required: true,
      disabled: editingId != null,
    },
    {
      name: 'professor_name',
      label: 'Professor Name',
      type: 'text',
      placeholder: 'e.g., Dr. John Smith',
      required: true,
    },
    {
      name: 'department_ids',
      label: 'Programs',
      type: 'multiselect',
      options: visibleDepartments.map((d) => ({
        value: d.id,
        label: d.department_name,
      })),
      required: true,
    },
    {
      name: 'min_teaching_units',
      label: 'Min Teaching Pay Units',
      type: 'number',
      required: true,
    },
    {
      name: 'max_teaching_units',
      label: 'Max Teaching Pay Units',
      type: 'number',
      required: true,
    },
  ]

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
      await Promise.all(normalized.map((id) => professorAPI.delete(id)))
      await loadProfessors(programFilter, chairMode)
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to delete all professors'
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
        updatedRows.map((r) =>
          professorAPI.update(Number(r.id), {
            professor_name: r.professor_name,
            department_id: Array.isArray(r.department_ids) && r.department_ids.length > 0 ? String(r.department_ids[0]) : undefined,
            department_ids: Array.isArray(r.department_ids) ? r.department_ids.map(String) : undefined,
            min_teaching_units: Number(r.min_teaching_units),
            max_teaching_units: Number(r.max_teaching_units),
          })
        )
      )

      void updated
      await loadProfessors(programFilter, chairMode)
      setBulkShowModal(false)
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to edit all professors'
      setBulkError(message)
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <div className="space-y-6">
      {error && (
        <div className="p-4 bg-red-50 border border-red-200 text-red-700 rounded-lg">
          {error}
        </div>
      )}

      <div className="card">
        <div className="flex items-start justify-between gap-3 mb-1">
          <h2 className="text-2xl font-bold flex items-center gap-2">
            <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-purple-100 bg-purple-50 text-purple-700">
              <Users size={20} />
            </span>
            <span>Professors</span>
          </h2>
          <div className="flex items-center gap-2">
            <button onClick={handleAdd} className="btn btn-primary flex items-center gap-2">
              <Plus size={20} />
              Add New
            </button>
          </div>
        </div>
      </div>

      <div className="bg-gray-50 border border-gray-200 rounded-lg px-4 py-3 flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-4">
          <div className="flex items-center gap-2">
            <label htmlFor="professorsSearch" className="text-sm text-gray-700 select-none font-medium whitespace-nowrap">
              Search
            </label>
            <input
              id="professorsSearch"
              type="text"
              className="w-[260px] max-w-[70vw] px-3 py-2 bg-white border border-gray-200 rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition-all"
              placeholder="Name or employee ID"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
          </div>

          <div className="flex items-center gap-2">
            <label htmlFor="professorsProgram" className="text-sm text-gray-700 select-none font-medium whitespace-nowrap">
              Program
            </label>
            <select
              id="professorsProgram"
              className="px-3 py-2 bg-white border border-gray-200 rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition-all"
              value={programFilter}
              onChange={(e) => setProgramFilter(e.target.value)}
            >
              <option value="all">{chairMode === 'all' ? 'All Programs' : `All Programs in ${CHAIR_MODE_LABELS[chairMode]}`}</option>
              {visibleDepartments.map((department) => (
                <option key={department.id} value={String(department.id)}>
                  {department.department_code} - {department.department_name}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-2">
            <label htmlFor="professorsSort" className="text-sm text-gray-700 select-none font-medium whitespace-nowrap">
              Sort
            </label>
            <select
              id="professorsSort"
              className="px-3 py-2 bg-white border border-gray-200 rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition-all"
              value={sortOption}
              onChange={(e) => setSortOption(e.target.value)}
            >
              <option value="name_asc">Name (A-Z)</option>
              <option value="name_desc">Name (Z-A)</option>
              <option value="employee_asc">Employee ID (Ascending)</option>
              <option value="employee_desc">Employee ID (Descending)</option>
            </select>
          </div>
        </div>

        <div className="text-sm text-gray-600">{sortLabel}</div>
      </div>

      {selectedDepartment && (
        <div className="rounded-lg border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-800">
          Showing professors for {selectedDepartment.department_code} - {selectedDepartment.department_name}. New professors will default to this program.
        </div>
      )}

      {!selectedDepartment && chairMode !== 'all' && (
        <div className="rounded-lg border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-800">
          Showing professors for the {CHAIR_MODE_LABELS[chairMode]} chair view.
        </div>
      )}

      <DataTable
        title={undefined}
        data={sortedProfessors}
        columns={columns}
        onEdit={handleEdit}
        onDelete={handleDelete}
        rowActionsIconOnly
        onBulkEdit={openBulkEdit}
        onBulkDelete={handleBulkDelete}
        isLoading={isLoading}
      />

      <FormModal
        title={editingId ? 'Edit Professor' : 'Add Professor'}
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

      <BulkEditModal
        title={bulkIds.length > 0 ? `Edit All Professors (${bulkIds.length})` : 'Edit All Professors'}
        isOpen={bulkShowModal}
        fields={fields}
        rows={professors.filter((p) => bulkIds.includes(p.id)) as any}
        onClose={() => setBulkShowModal(false)}
        onSubmit={handleBulkSubmit as any}
        isLoading={isLoading}
        error={bulkError}
        rowLabel={(r: any) => r.professor_name || `#${r.id}`}
      />
    </div>
  )
}
