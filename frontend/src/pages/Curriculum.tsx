import { useState, useEffect } from 'react'
import { curriculumAPI, departmentAPI } from '../api/endpoints'
import type { Curriculum, Department } from '../api/types'
import DataTable, { Column } from '../components/DataTable'
import FormModal, { FormField } from '../components/FormModal'

export default function Curriculum() {
  const [curricula, setCurricula] = useState<Curriculum[]>([])
  const [departments, setDepartments] = useState<Department[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState('')
  const [showModal, setShowModal] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [formValues, setFormValues] = useState<Record<string, any>>({})
  const [formError, setFormError] = useState('')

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

  return (
    <div className="space-y-6">
      {error && (
        <div className="p-4 bg-red-50 border border-red-200 text-red-700 rounded-lg">
          {error}
        </div>
      )}

      <DataTable
        title="🎓 Curriculum"
        data={curricula}
        columns={columns}
        onAdd={handleAdd}
        onEdit={handleEdit}
        onDelete={handleDelete}
        isLoading={isLoading}
      />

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
    </div>
  )
}
