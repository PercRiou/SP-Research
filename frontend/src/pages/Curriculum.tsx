import { useMemo, useState, useEffect } from 'react'
import { curriculumAPI, departmentAPI } from '../api/endpoints'
import type { Curriculum, Department } from '../api/types'
import DataTable, { Column } from '../components/DataTable'
import FormModal, { FormField } from '../components/FormModal'
import BulkEditModal from '../components/BulkEditModal'

export default function Curriculum() {
  const [curricula, setCurricula] = useState<Curriculum[]>([])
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
      const [currRes, deptsRes] = await Promise.all([
        curriculumAPI.list(0, 100),
        departmentAPI.list(0, 100),
      ])
      setCurricula(currRes.items || currRes || [])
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
    const buckets = new Map<string, Curriculum[]>()
    const unknownKey = '__unknown__'

    for (const c of curricula) {
      const key = c.department_id ? String(c.department_id) : unknownKey
      if (!buckets.has(key)) buckets.set(key, [])
      buckets.get(key)!.push(c)
    }

    const groups = Array.from(buckets.entries()).map(([deptId, items]) => {
      const dept = deptId !== unknownKey ? departmentsById[String(deptId)] : null
      const label = dept ? `${dept.department_code} - ${dept.department_name}` : 'Unassigned / Shared Curriculum'
      const sorted = [...items].sort((a, b) => (a.curriculum_name || '').localeCompare(b.curriculum_name || ''))
      return { deptId, dept, label, items: sorted }
    })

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
  }, [curricula, departmentsById])

  const handleAdd = () => {
    setEditingId(null)
    setFormValues({
      curriculum_name: '',
      department_id: '',
      version_year: new Date().getFullYear(),
      active_from: new Date().toISOString().split('T')[0],
    })
    setFormError('')
    setShowModal(true)
  }

  const handleEdit = (curr: Curriculum) => {
    setEditingId(curr.id)
    setFormValues({
      curriculum_name: curr.curriculum_name,
      department_id: curr.department_id,
      version_year: curr.version_year,
      active_from: curr.active_from.split('T')[0],
      active_until: curr.active_until ? curr.active_until.split('T')[0] : '',
    })
    setFormError('')
    setShowModal(true)
  }

  const handleDelete = async (id: number) => {
    try {
      setIsLoading(true)
      await curriculumAPI.delete(id)
      setCurricula(curricula.filter((c) => c.id !== id))
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to delete curriculum'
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
        version_year: parseInt(values.version_year),
        active_until: values.active_until || null,
      }
      if (editingId) {
        const updated = await curriculumAPI.update(editingId, payload)
        setCurricula(curricula.map((c) => (c.id === editingId ? updated : c)))
      } else {
        const created = await curriculumAPI.create(payload)
        setCurricula([...curricula, created])
      }
      setShowModal(false)
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to save curriculum'
      setFormError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const columns: Column<Curriculum>[] = [
    {
      header: 'Name',
      key: 'curriculum_name',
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
      header: 'Version Year',
      key: 'version_year',
    },
    {
      header: 'Active From',
      key: 'active_from',
      render: (value) => new Date(value as string).toLocaleDateString(),
    },
  ]

  const fields: FormField[] = [
    {
      name: 'curriculum_name',
      label: 'Curriculum Name',
      type: 'text',
      placeholder: 'e.g., CS Bachelor 2024',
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
      name: 'version_year',
      label: 'Version Year',
      type: 'number',
      required: true,
    },
    {
      name: 'active_from',
      label: 'Active From',
      type: 'text',
      placeholder: 'YYYY-MM-DD',
      required: true,
    },
    {
      name: 'active_until',
      label: 'Active Until (Optional)',
      type: 'text',
      placeholder: 'YYYY-MM-DD',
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
      await Promise.all(normalized.map((id) => curriculumAPI.delete(id)))
      setCurricula((prev) => prev.filter((c) => !normalized.includes(c.id)))
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to bulk delete curriculum'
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
          curriculumAPI.update(Number(r.id), {
            curriculum_name: r.curriculum_name,
            department_id: r.department_id,
            version_year: Number(r.version_year),
            active_from: r.active_from,
            active_until: r.active_until || null,
          })
        )
      )

      const updatedById = new Map(updated.map((u: any) => [u.id, u]))
      setCurricula((prev) => prev.map((c) => updatedById.get(c.id) ?? c))
      setBulkShowModal(false)
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to bulk edit curriculum'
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
        <h2 className="text-2xl font-bold">🎓 Curriculum</h2>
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
                    <div className="text-sm text-gray-500">{g.items.length} curriculum version(s)</div>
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
        title={editingId ? 'Edit Curriculum' : 'Add Curriculum'}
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
        title={bulkIds.length > 0 ? `Bulk Edit Curriculum (${bulkIds.length})` : 'Bulk Edit Curriculum'}
        isOpen={bulkShowModal}
        fields={fields}
        rows={curricula.filter((c) => bulkIds.includes(c.id)) as any}
        onClose={() => setBulkShowModal(false)}
        onSubmit={handleBulkSubmit as any}
        isLoading={isLoading}
        error={bulkError}
        rowLabel={(r: any) => r.curriculum_name || `#${r.id}`}
      />
    </div>
  )
}
