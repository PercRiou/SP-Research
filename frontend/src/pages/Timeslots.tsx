import { useEffect, useMemo, useState } from 'react'
import { timeslotAPI } from '../api/endpoints'
import { Timeslot } from '../api/types'
import DataTable, { Column } from '../components/DataTable'
import FormModal, { FormField } from '../components/FormModal'
import BulkEditModal from '../components/BulkEditModal'

export default function Timeslots() {
  const [timeslots, setTimeslots] = useState<Timeslot[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState('')
  const [showModal, setShowModal] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [formValues, setFormValues] = useState<Record<string, any>>({})
  const [formError, setFormError] = useState('')

  const [bulkShowModal, setBulkShowModal] = useState(false)
  const [bulkIds, setBulkIds] = useState<number[]>([])
  const [bulkError, setBulkError] = useState('')

  const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']

  const durationSortKey = (hours: number | null | undefined): number => {
    if (hours === null || hours === undefined || !Number.isFinite(hours)) return 10_000
    const preferred = [1.5, 3, 2, 1]
    const idx = preferred.findIndex((x) => Math.abs(x - Number(hours)) <= 0.01)
    if (idx >= 0) return idx
    return 100 + Number(hours)
  }

  const daySortKey = (day: string): number => {
    const idx = days.indexOf(day)
    return idx >= 0 ? idx : 999
  }

  const groupedTimeslots = useMemo(() => {
    const items = [...(timeslots || [])]

    // Sort within a bucket for stable display.
    items.sort((a, b) => {
      const da = Number(a.duration_hours)
      const db = Number(b.duration_hours)
      const ka = durationSortKey(Number.isFinite(da) ? da : null)
      const kb = durationSortKey(Number.isFinite(db) ? db : null)
      if (ka !== kb) return ka - kb

      const dayA = daySortKey(String(a.day_of_week))
      const dayB = daySortKey(String(b.day_of_week))
      if (dayA !== dayB) return dayA - dayB

      const startCmp = String(a.start_time).localeCompare(String(b.start_time))
      if (startCmp !== 0) return startCmp
      return String(a.end_time).localeCompare(String(b.end_time))
    })

    const byDuration = new Map<string, { durationHours: number | null; label: string; rows: Timeslot[] }>()
    for (const ts of items) {
      const dur = Number(ts.duration_hours)
      const durationHours = Number.isFinite(dur) ? dur : null
      const key = durationHours === null ? 'unknown' : String(durationHours)
      if (!byDuration.has(key)) {
        const label = durationHours === null ? 'Unknown duration' : `${durationHours}h`
        byDuration.set(key, { durationHours, label, rows: [] })
      }
      byDuration.get(key)!.rows.push(ts)
    }

    const buckets = Array.from(byDuration.values())
    buckets.sort((a, b) => {
      const ka = durationSortKey(a.durationHours)
      const kb = durationSortKey(b.durationHours)
      if (ka !== kb) return ka - kb
      const da = a.durationHours
      const db = b.durationHours
      if (da === null && db !== null) return 1
      if (da !== null && db === null) return -1
      if (da !== null && db !== null && Math.abs(da - db) > 0.01) return da - db
      return a.label.localeCompare(b.label)
    })

    return buckets
  }, [timeslots])

  useEffect(() => {
    loadTimeslots()
  }, [])

  const loadTimeslots = async () => {
    try {
      setIsLoading(true)
      setError('')
      // The backend endpoint is paginated (skip/limit). With mixed-duration timeslots,
      // the total count can easily exceed 100, so fetch all pages.
      const pageSize = 250
      let skip = 0
      let rows: Timeslot[] = []

      for (let i = 0; i < 200; i++) {
        const page = await timeslotAPI.list(skip, pageSize)
        const pageRows = (page as any)?.items || page || []
        rows = rows.concat(pageRows)

        if (!Array.isArray(pageRows) || pageRows.length < pageSize) break
        skip += pageSize
      }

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
      await Promise.all(normalized.map((id) => timeslotAPI.delete(id)))
      setTimeslots((prev) => prev.filter((t) => !normalized.includes(t.id)))
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to bulk delete timeslots'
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
          timeslotAPI.update(Number(r.id), {
            day_of_week: r.day_of_week,
            start_time: r.start_time,
            end_time: r.end_time,
            is_blocked: Boolean(r.is_blocked),
          })
        )
      )
      const updatedById = new Map(updated.map((u: any) => [u.id, u]))
      setTimeslots((prev) => prev.map((t) => updatedById.get(t.id) ?? t).filter((t) => !t.is_blocked))
      setBulkShowModal(false)
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to bulk edit timeslots'
      setBulkError(message)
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

      <div className="card">
        <div className="flex items-center justify-between mb-2">
          <h2 className="text-2xl font-bold">⏰ Timeslots</h2>
          <button onClick={handleAdd} className="btn btn-primary">
            Add New
          </button>
        </div>
        <div className="text-sm text-gray-600">Organized by duration (hours)</div>
      </div>

      {groupedTimeslots.map((bucket) => (
        <DataTable
          key={bucket.label}
          title={`🕒 ${bucket.label}`}
          data={bucket.rows}
          columns={columns}
          onEdit={handleEdit}
          onDelete={handleDelete}
          onBulkEdit={openBulkEdit}
          onBulkDelete={handleBulkDelete}
          isLoading={isLoading}
        />
      ))}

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

      <BulkEditModal
        title={bulkIds.length > 0 ? `Bulk Edit Timeslots (${bulkIds.length})` : 'Bulk Edit Timeslots'}
        isOpen={bulkShowModal}
        fields={fields}
        rows={timeslots.filter((t) => bulkIds.includes(t.id)) as any}
        onClose={() => setBulkShowModal(false)}
        onSubmit={handleBulkSubmit as any}
        isLoading={isLoading}
        error={bulkError}
        rowLabel={(r: any) => `${r.day_of_week} ${r.start_time}-${r.end_time}`}
      />
    </div>
  )
}
