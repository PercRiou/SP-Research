import { useMemo, useState, useEffect } from 'react'
import { professorAPI, departmentAPI } from '../api/endpoints'
import { Professor, Department } from '../api/types'
import DataTable, { Column } from '../components/DataTable'
import FormModal, { FormField } from '../components/FormModal'
import BulkEditModal from '../components/BulkEditModal'

export default function Professors() {
  const [professors, setProfessors] = useState<Professor[]>([])
  const [departments, setDepartments] = useState<Department[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState('')
  const [showModal, setShowModal] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [formValues, setFormValues] = useState<Record<string, any>>({})
  const [formError, setFormError] = useState('')

  const [bulkShowModal, setBulkShowModal] = useState(false)
  const [bulkIds, setBulkIds] = useState<number[]>([])
  const [bulkError, setBulkError] = useState('')

  const [expandedDepts, setExpandedDepts] = useState<Record<string, boolean>>({})

  useEffect(() => {
    loadData()
  }, [])

  const loadData = async () => {
    try {
      setIsLoading(true)
      setError('')
      const [profsRes, deptsRes] = await Promise.all([
        professorAPI.list(0, 100),
        departmentAPI.list(0, 100),
      ])
      setProfessors(profsRes.items || profsRes || [])
      setDepartments(deptsRes.items || deptsRes || [])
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

  const grouped = useMemo(() => {
    const buckets = new Map<string, Professor[]>()
    const unknownKey = '__unknown__'
    for (const p of professors) {
      const key = p.department_id ? String(p.department_id) : unknownKey
      if (!buckets.has(key)) buckets.set(key, [])
      buckets.get(key)!.push(p)
    }

    const groups = Array.from(buckets.entries()).map(([deptId, items]) => {
      const dept = deptId !== unknownKey ? departmentsById[String(deptId)] : null
      const label = dept ? `${dept.department_code} - ${dept.department_name}` : 'Unassigned / Shared Professors'
      const sorted = [...items].sort((a, b) => a.professor_name.localeCompare(b.professor_name))
      return { deptId, dept, label, items: sorted }
    })

    // Keep preferred order if department codes match earlier convention.
    const preferred = ['cpe/ece', 'ce/archi', 'natschi', 'math']
    const norm = (v: string) => String(v || '').trim().toLowerCase().replace(/\s+/g, '')
    const orderIndex = (code?: string) => {
      const i = preferred.indexOf(norm(code || ''))
      return i === -1 ? Number.POSITIVE_INFINITY : i
    }

    groups.sort((a, b) => {
      const ao = orderIndex(a.dept?.department_code)
      const bo = orderIndex(b.dept?.department_code)
      if (ao !== bo) return ao - bo
      return a.label.localeCompare(b.label)
    })

    return groups
  }, [professors, departmentsById])

  const handleAdd = () => {
    setEditingId(null)
    setFormValues({
      employee_id: '',
      professor_name: '',
      department_id: '',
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
      department_id: prof.department_id,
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
      setProfessors(professors.filter((p) => p.id !== id))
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
      const payload = {
        ...values,
        department_id: values.department_id,
        min_teaching_units: parseInt(values.min_teaching_units),
        max_teaching_units: parseInt(values.max_teaching_units),
      }
      if (editingId) {
        const updated = await professorAPI.update(editingId, payload)
        setProfessors(professors.map((p) => (p.id === editingId ? updated : p)))
      } else {
        const created = await professorAPI.create(payload)
        setProfessors([...professors, created])
      }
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
      header: 'Department',
      key: 'department_id',
      render: (value) => {
        const dept = departments.find((d) => d.id === value)
        return dept?.department_name || 'N/A'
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
      name: 'department_id',
      label: 'Department',
      type: 'select',
      options: departments.map((d) => ({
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
      setProfessors((prev) => prev.filter((p) => !normalized.includes(p.id)))
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to bulk delete professors'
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
            department_id: r.department_id,
            min_teaching_units: Number(r.min_teaching_units),
            max_teaching_units: Number(r.max_teaching_units),
          })
        )
      )

      const updatedById = new Map(updated.map((u: any) => [u.id, u]))
      setProfessors((prev) => prev.map((p) => updatedById.get(p.id) ?? p))
      setBulkShowModal(false)
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to bulk edit professors'
      setBulkError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const toggleDept = (key: string) => setExpandedDepts((prev) => ({ ...prev, [key]: !prev[key] }))

  return (
    <div className="space-y-6">
      {error && (
        <div className="p-4 bg-red-50 border border-red-200 text-red-700 rounded-lg">
          {error}
        </div>
      )}

      <div className="flex items-center justify-between">
        <h2 className="text-2xl font-bold">👨‍🏫 Professors</h2>
        <button onClick={handleAdd} className="btn btn-primary flex items-center gap-2">
          Add New
        </button>
      </div>

      <div className="space-y-4">
        {grouped.map((g) => {
          const deptKey = g.deptId
          const expanded = expandedDepts[deptKey] ?? true
          return (
            <div key={deptKey} className="card border-l-4 border-l-blue-500">
              <button type="button" onClick={() => toggleDept(deptKey)} className="w-full text-left">
                <div className="flex items-center justify-between">
                  <div>
                    <div className="text-lg font-bold text-gray-800">{g.label}</div>
                    <div className="text-sm text-gray-500">{g.items.length} professor(s)</div>
                  </div>
                  <div className="text-sm text-gray-500">{expanded ? '▾' : '▸'}</div>
                </div>
              </button>

              {expanded && (
                <div className="mt-4">
                  <DataTable
                    title={undefined}
                    data={g.items}
                    columns={columns}
                    onEdit={handleEdit}
                    onDelete={handleDelete}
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
        title={bulkIds.length > 0 ? `Bulk Edit Professors (${bulkIds.length})` : 'Bulk Edit Professors'}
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
