import { useState, useEffect } from 'react'
import { timeslotAPI } from '../api/endpoints'
import { Timeslot } from '../api/types'
import DataTable, { Column } from '../components/DataTable'
import FormModal, { FormField } from '../components/FormModal'

export default function Timeslots() {
  const [timeslots, setTimeslots] = useState<Timeslot[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState('')
  const [showModal, setShowModal] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [formValues, setFormValues] = useState<Record<string, any>>({})
  const [formError, setFormError] = useState('')

  const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']

  useEffect(() => {
    loadTimeslots()
  }, [])

  const loadTimeslots = async () => {
    try {
      setIsLoading(true)
      setError('')
      const response = await timeslotAPI.list(0, 100)
      const rows = response.items || response || []
      // Timeslots that are "deleted" are soft-deleted by setting is_blocked=true.
      // Hide them from the main table to match user expectations.
      setTimeslots(rows.filter((t: Timeslot) => !t.is_blocked))
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to load timeslots'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const handleAdd = () => {
    setEditingId(null)
    setFormValues({
      day_of_week: 'Monday',
      start_time: '08:00',
      end_time: '09:30',
      is_blocked: false,
    })
    setFormError('')
    setShowModal(true)
  }

  const handleEdit = (timeslot: Timeslot) => {
    setEditingId(timeslot.id)
    setFormValues({
      day_of_week: timeslot.day_of_week,
      start_time: timeslot.start_time,
      end_time: timeslot.end_time,
      is_blocked: timeslot.is_blocked,
    })
    setFormError('')
    setShowModal(true)
  }

  const handleDelete = async (id: number) => {
    try {
      setIsLoading(true)
      await timeslotAPI.delete(id)
      setTimeslots(timeslots.filter((t) => t.id !== id))
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to delete timeslot'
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
        const updated = await timeslotAPI.update(editingId, values)
        setTimeslots(timeslots.map((t) => (t.id === editingId ? updated : t)))
      } else {
        const created = await timeslotAPI.create(values)
        setTimeslots([...timeslots, created])
      }
      setShowModal(false)
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to save timeslot'
      setFormError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const columns: Column<Timeslot>[] = [
    {
      header: 'Day',
      key: 'day_of_week',
    },
    {
      header: 'Start Time',
      key: 'start_time',
    },
    {
      header: 'End Time',
      key: 'end_time',
    },
    {
      header: 'Duration (hours)',
      key: 'duration_hours',
    },
    {
      header: 'Blocked',
      key: 'is_blocked',
      render: (value) => (value ? 'Yes' : 'No'),
    },
  ]

  const fields: FormField[] = [
    {
      name: 'day_of_week',
      label: 'Day of Week',
      type: 'select',
      options: days.map((day) => ({ value: day, label: day })),
      required: true,
    },
    {
      name: 'start_time',
      label: 'Start Time',
      type: 'text',
      placeholder: 'HH:MM',
      required: true,
    },
    {
      name: 'end_time',
      label: 'End Time',
      type: 'text',
      placeholder: 'HH:MM',
      required: true,
    },
    {
      name: 'is_blocked',
      label: 'Blocked',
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
        title="⏰ Timeslots"
        data={timeslots}
        columns={columns}
        onAdd={handleAdd}
        onEdit={handleEdit}
        onDelete={handleDelete}
        isLoading={isLoading}
      />

      <FormModal
        title={editingId ? 'Edit Timeslot' : 'Add Timeslot'}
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
