import { useState, useEffect } from 'react'
import { departmentAPI } from '../api/endpoints'
import { Department } from '../api/types'
import DataTable, { Column } from '../components/DataTable'
import FormModal, { FormField } from '../components/FormModal'

export default function Departments() {
  const [departments, setDepartments] = useState<Department[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState('')
  const [showModal, setShowModal] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [formValues, setFormValues] = useState<Record<string, any>>({})
  const [formError, setFormError] = useState('')

  useEffect(() => {
    loadDepartments()
  }, [])

  const loadDepartments = async () => {
    try {
      setIsLoading(true)
      setError('')
      const response = await departmentAPI.list(0, 100)
      setDepartments(response.items || response || [])
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to load departments'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const handleAdd = () => {
    setEditingId(null)
    setFormValues({
      department_code: '',
      department_name: '',
    })
    setFormError('')
    setShowModal(true)
  }

  const handleEdit = (dept: Department) => {
    setEditingId(dept.id)
    setFormValues({
      department_code: dept.department_code,
      department_name: dept.department_name,
    })
    setFormError('')
    setShowModal(true)
  }

  const handleDelete = async (id: string | number) => {
    try {
      setIsLoading(true)
      await departmentAPI.delete(String(id))
      setDepartments(departments.filter((d) => d.id !== String(id)))
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to delete department'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const handleSubmit = async (values: Record<string, any>) => {
    try {
      setIsLoading(true)
      setFormError('')
      if (editingId) {
        const updated = await departmentAPI.update(editingId, values)
        setDepartments(departments.map((d) => (d.id === editingId ? updated : d)))
      } else {
        const created = await departmentAPI.create(values)
        setDepartments([...departments, created])
      }
      setShowModal(false)
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to save department'
      setFormError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const columns: Column<Department>[] = [
    {
      header: 'Code',
      key: 'department_code',
    },
    {
      header: 'Name',
      key: 'department_name',
    },
    {
      header: 'Created',
      key: 'created_at',
      render: (value) => new Date(value as string).toLocaleDateString(),
    },
  ]

  const fields: FormField[] = [
    {
      name: 'department_code',
      label: 'Department Code',
      type: 'text',
      placeholder: 'e.g., CS',
      required: true,
    },
    {
      name: 'department_name',
      label: 'Department Name',
      type: 'text',
      placeholder: 'e.g., Computer Science',
      required: true,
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
        title="📍 Departments"
        data={departments}
        columns={columns}
        onAdd={handleAdd}
        onEdit={handleEdit}
        onDelete={handleDelete}
        isLoading={isLoading}
      />

      <FormModal
        title={editingId ? 'Edit Department' : 'Add Department'}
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
