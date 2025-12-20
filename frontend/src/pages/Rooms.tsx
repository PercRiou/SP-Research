import { useState, useEffect } from 'react'
import { custodianAPI, roomAPI } from '../api/endpoints'
import { Custodian, Room } from '../api/types'
import DataTable, { Column } from '../components/DataTable'
import FormModal, { FormField } from '../components/FormModal'

export default function Rooms() {
  const [rooms, setRooms] = useState<Room[]>([])
  const [custodians, setCustodians] = useState<Custodian[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState('')
  const [showModal, setShowModal] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [formValues, setFormValues] = useState<Record<string, any>>({})
  const [formError, setFormError] = useState('')

  useEffect(() => {
    loadRooms()
  }, [])

  useEffect(() => {
    void loadCustodians()
  }, [])

  const normalizeList = (data: any): any[] => {
    if (!data) return []
    if (Array.isArray(data)) return data
    if (Array.isArray(data.items)) return data.items
    return []
  }

  const loadCustodians = async () => {
    try {
      const resp = await custodianAPI.list(0, 500)
      setCustodians(normalizeList(resp) as Custodian[])
    } catch {
      // Non-blocking: rooms can still be managed without custodians.
      setCustodians([])
    }
  }

  const loadRooms = async () => {
    try {
      setIsLoading(true)
      setError('')
      const response = await roomAPI.list(0, 100)
      setRooms(response.items || response || [])
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to load rooms'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const handleAdd = () => {
    setEditingId(null)
    setFormValues({
      room_code: '',
      capacity: 30,
      is_lab: false,
      custodian_id: '',
    })
    setFormError('')
    setShowModal(true)
  }

  const handleEdit = (room: Room) => {
    setEditingId(room.id)
    setFormValues({
      room_code: room.room_code,
      capacity: room.capacity,
      is_lab: room.is_lab,
      custodian_id: room.custodian_id ?? '',
    })
    setFormError('')
    setShowModal(true)
  }

  const handleDelete = async (id: number) => {
    try {
      setIsLoading(true)
      await roomAPI.delete(id)
      setRooms(rooms.filter((r) => r.id !== id))
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to delete room'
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
        capacity: parseInt(values.capacity),
        custodian_id: values.custodian_id ? Number(values.custodian_id) : undefined,
      }
      if (editingId) {
        const updated = await roomAPI.update(editingId, payload)
        setRooms(rooms.map((r) => (r.id === editingId ? updated : r)))
      } else {
        const created = await roomAPI.create(payload)
        setRooms([...rooms, created])
      }
      setShowModal(false)
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to save room'
      setFormError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const columns: Column<Room>[] = [
    {
      header: 'Room Code',
      key: 'room_code',
    },
    {
      header: 'Capacity',
      key: 'capacity',
    },
    {
      header: 'Lab',
      key: 'is_lab',
      render: (value) => (value ? 'Yes' : 'No'),
    },
    {
      header: 'Custodian',
      key: 'custodian_id',
      render: (value) => {
        const id = value as any
        if (!id) return '-'
        const c = custodians.find((x) => x.id === Number(id))
        return c ? `${c.first_name} ${c.last_name}`.trim() : String(id)
      },
    },
    {
      header: 'Created',
      key: 'created_at',
      render: (value) => new Date(value as string).toLocaleDateString(),
    },
  ]

  const custodianOptions = (custodians || []).map((c) => ({
    value: c.id,
    label: `${c.first_name} ${c.last_name}`.trim(),
  }))

  const fields: FormField[] = [
    {
      name: 'room_code',
      label: 'Room Code',
      type: 'text',
      placeholder: 'e.g., A101',
      required: true,
    },
    {
      name: 'capacity',
      label: 'Capacity',
      type: 'number',
      required: true,
    },
    {
      name: 'is_lab',
      label: 'Is Lab',
      type: 'checkbox',
    },
    {
      name: 'custodian_id',
      label: 'Custodian',
      type: 'select',
      options: custodianOptions,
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
        title="🏫 Rooms"
        data={rooms}
        columns={columns}
        onAdd={handleAdd}
        onEdit={handleEdit}
        onDelete={handleDelete}
        isLoading={isLoading}
      />

      <FormModal
        title={editingId ? 'Edit Room' : 'Add Room'}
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
