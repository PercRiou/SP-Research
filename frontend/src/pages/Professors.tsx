import { useState, useEffect } from 'react'
import { professorAPI, departmentAPI } from '../api/endpoints'
import { Professor, Department } from '../api/types'
import DataTable, { Column } from '../components/DataTable'
import FormModal, { FormField } from '../components/FormModal'

export default function Professors() {
  const [professors, setProfessors] = useState<Professor[]>([])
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

  const handleAdd = () => {
    setEditingId(null)
    setFormValues({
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
      header: 'Min Teaching Units',
      key: 'min_teaching_units',
    },
    {
      header: 'Max Teaching Units',
      key: 'max_teaching_units',
    },
  ]

  const fields: FormField[] = [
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
      label: 'Min Teaching Units',
      type: 'number',
      required: true,
    },
    {
      name: 'max_teaching_units',
      label: 'Max Teaching Units',
      type: 'number',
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
        title="👨‍🏫 Professors"
        data={professors}
        columns={columns}
        onAdd={handleAdd}
        onEdit={handleEdit}
        onDelete={handleDelete}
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
    </div>
  )
}
