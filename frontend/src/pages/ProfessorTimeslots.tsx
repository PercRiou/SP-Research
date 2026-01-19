import { useEffect, useMemo, useState } from 'react'
import DataTable, { Column } from '../components/DataTable'
import FormModal, { FormField } from '../components/FormModal'
import BulkEditModal from '../components/BulkEditModal'
import { departmentAPI, professorAPI, timeslotAPI } from '../api/endpoints'
import { Department, Professor, Timeslot } from '../api/types'

type ProfessorTimeslotRow = {
  id: number
  professor_id: number
  timeslot_id: number
  constraint_type: 'fixed' | 'preferred' | 'forbidden'
  created_at: string
}

export default function ProfessorTimeslots() {
  const [departments, setDepartments] = useState<Department[]>([])
  const [professors, setProfessors] = useState<Professor[]>([])
  const [timeslots, setTimeslots] = useState<Timeslot[]>([])
  const [selectedProfessorId, setSelectedProfessorId] = useState<number | ''>('')
  const [selectedDepartmentId, setSelectedDepartmentId] = useState<string | ''>('')

  const [rows, setRows] = useState<ProfessorTimeslotRow[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState('')

  const [showModal, setShowModal] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [formValues, setFormValues] = useState<Record<string, any>>({})
  const [formError, setFormError] = useState('')

  const [bulkShowModal, setBulkShowModal] = useState(false)
  const [bulkIds, setBulkIds] = useState<number[]>([])
  const [bulkError, setBulkError] = useState('')

  const normalizeList = (data: any): any[] => {
    if (!data) return []
    if (Array.isArray(data)) return data
    if (Array.isArray(data.items)) return data.items
    return []
  }

  useEffect(() => {
    void loadLookups()
  }, [])

  useEffect(() => {
    if (!selectedProfessorId) {
      setRows([])
      return
    }
    void loadProfessorConstraints(Number(selectedProfessorId))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedProfessorId])

  const loadLookups = async () => {
    try {
      setIsLoading(true)
      setError('')

      const [deps, profs, tss] = await Promise.all([
        departmentAPI.list(0, 5000),
        professorAPI.list(0, 5000),
        timeslotAPI.list(0, 5000),
      ])

      setDepartments(normalizeList(deps) as Department[])
      setProfessors(normalizeList(profs) as Professor[])
      setTimeslots(normalizeList(tss) as Timeslot[])
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to load professors/timeslots'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const timeslotsById = useMemo(() => {
    return Object.fromEntries((timeslots || []).map((t) => [t.id, t])) as Record<number, Timeslot>
  }, [timeslots])

  const durationSortKey = (hours: number | null | undefined): number => {
    if (hours === null || hours === undefined || !Number.isFinite(hours)) return 10_000
    const preferred = [1.5, 3, 2, 1]
    const idx = preferred.findIndex((x) => Math.abs(x - Number(hours)) <= 0.01)
    if (idx >= 0) return idx
    return 100 + Number(hours)
  }

  const pairedTimeslotOptions = useMemo(() => {
    type PairSpec = { a: Timeslot['day_of_week']; b: Timeslot['day_of_week'] }
    const pairSpecs: PairSpec[] = [
      { a: 'Monday', b: 'Wednesday' },
      { a: 'Tuesday', b: 'Thursday' },
      { a: 'Friday', b: 'Saturday' },
    ]

    const byTime = new Map<string, Map<Timeslot['day_of_week'], Timeslot>>()
    for (const ts of timeslots || []) {
      const timeKey = `${ts.start_time}__${ts.end_time}`
      if (!byTime.has(timeKey)) byTime.set(timeKey, new Map())
      byTime.get(timeKey)!.set(ts.day_of_week, ts)
    }

    const options: Array<{ value: string; label: string; timeslotIds: [number, number]; durationHours: number | null }> = []
    for (const [timeKey, byDay] of byTime.entries()) {
      for (const spec of pairSpecs) {
        const a = byDay.get(spec.a)
        const b = byDay.get(spec.b)
        if (!a || !b) continue
        const durA = Number((a as any).duration_hours)
        const value = `${spec.a}__${spec.b}__${timeKey}`
        options.push({
          value,
          label: `${spec.a}/${spec.b} ${a.start_time}-${a.end_time}`,
          timeslotIds: [a.id, b.id],
          durationHours: Number.isFinite(durA) ? durA : null,
        })
      }
    }

    options.sort((x, y) => {
      const kx = durationSortKey(x.durationHours)
      const ky = durationSortKey(y.durationHours)
      if (kx !== ky) return kx - ky
      return x.label.localeCompare(y.label)
    })

    return options.map((o) => {
      const durLabel = o.durationHours !== null ? `${o.durationHours}h ` : ''
      return {
        value: o.value,
        label: `${durLabel}${o.label}`,
        timeslotIds: o.timeslotIds,
      }
    })
  }, [timeslots])

  const pairedTimeslotIdsByKey = useMemo(() => {
    return new Map(pairedTimeslotOptions.map((o) => [o.value, o.timeslotIds] as const))
  }, [pairedTimeslotOptions])

  const professorOptions = useMemo(() => {
    const seen = new Set<string>()
    const list = [...(professors || [])]
      .filter((p) => (selectedDepartmentId ? p.department_id === selectedDepartmentId : true))
      .filter((p) => {
        const name = (p.professor_name || '').trim()
        if (!name) return false
        const key = name.toLowerCase()
        if (seen.has(key)) return false
        seen.add(key)
        return true
      })
    list.sort((a, b) => a.professor_name.localeCompare(b.professor_name))
    return list
  }, [professors, selectedDepartmentId])

  const departmentsSorted = useMemo(() => {
    const list = [...(departments || [])]
    list.sort((a, b) => a.department_code.localeCompare(b.department_code))
    return list
  }, [departments])

  const timeslotOptions = useMemo(() => {
    const list = [...(timeslots || [])]
    list.sort((a, b) => {
      const da = Number((a as any).duration_hours)
      const db = Number((b as any).duration_hours)
      const ka = durationSortKey(Number.isFinite(da) ? da : null)
      const kb = durationSortKey(Number.isFinite(db) ? db : null)
      if (ka !== kb) return ka - kb
      const la = `${a.day_of_week} ${a.start_time}-${a.end_time}`
      const lb = `${b.day_of_week} ${b.start_time}-${b.end_time}`
      return la.localeCompare(lb)
    })

    return list.map((t) => {
      const dur = Number((t as any).duration_hours)
      const durLabel = Number.isFinite(dur) ? `${dur}h ` : ''
      return {
        value: t.id,
        label: `${durLabel}${t.day_of_week} ${t.start_time}-${t.end_time}`,
      }
    })
  }, [timeslots])

  const loadProfessorConstraints = async (professorId: number) => {
    try {
      setIsLoading(true)
      setError('')
      const data = await professorAPI.getTimeslotConstraints(professorId)
      setRows(normalizeList(data) as ProfessorTimeslotRow[])
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to load professor timeslot constraints'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const handleAdd = () => {
    if (!selectedProfessorId) {
      setError('Select a professor first')
      return
    }
    setEditingId(null)
    setFormValues({
      entry_mode: 'single',
      timeslot_id: '',
      paired_timeslot_key: '',
      constraint_type: 'preferred',
    })
    setFormError('')
    setShowModal(true)
  }

  const handleEdit = (row: ProfessorTimeslotRow) => {
    setEditingId(row.id)
    setFormValues({
      timeslot_id: row.timeslot_id,
      constraint_type: row.constraint_type,
    })
    setFormError('')
    setShowModal(true)
  }

  const handleDelete = async (id: number) => {
    if (!selectedProfessorId) return
    const row = rows.find((r) => r.id === id)
    if (!row) return

    try {
      setIsLoading(true)
      setError('')
      await professorAPI.removeTimeslotConstraint(Number(selectedProfessorId), row.timeslot_id)
      setRows(rows.filter((r) => r.id !== id))
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to delete constraint'
      setError(message)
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
    if (!selectedProfessorId) return
    try {
      setIsLoading(true)
      setError('')

      const normalized = ids.map((x) => Number(x)).filter((x) => Number.isFinite(x))
      const targets = rows.filter((r) => normalized.includes(r.id))

      await Promise.all(
        targets.map((r) => professorAPI.removeTimeslotConstraint(Number(selectedProfessorId), r.timeslot_id))
      )
      setRows((prev) => prev.filter((r) => !normalized.includes(r.id)))
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to bulk delete constraints'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const handleBulkSubmit = async (updatedRows: Array<{ id: string | number } & Record<string, any>>) => {
    if (!selectedProfessorId) return
    const professorId = Number(selectedProfessorId)
    try {
      setIsLoading(true)
      setBulkError('')

      await Promise.all(
        updatedRows.map(async (r) => {
          const existing = rows.find((x) => x.id === Number(r.id))
          if (!existing) return

          const nextTimeslotId = Number(r.timeslot_id)
          const nextType = r.constraint_type as 'fixed' | 'preferred' | 'forbidden'

          if (nextTimeslotId !== existing.timeslot_id) {
            await professorAPI.removeTimeslotConstraint(professorId, existing.timeslot_id)
            await professorAPI.addTimeslotConstraint(professorId, {
              timeslot_id: nextTimeslotId,
              constraint_type: nextType,
            })
          } else {
            await professorAPI.updateTimeslotConstraint(professorId, existing.timeslot_id, { constraint_type: nextType })
          }
        })
      )

      await loadProfessorConstraints(professorId)
      setBulkShowModal(false)
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to bulk edit constraints'
      setBulkError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const handleSubmit = async (values: Record<string, any>) => {
    if (!selectedProfessorId) return

    try {
      setIsLoading(true)
      setFormError('')

      const mode = String(values.entry_mode || 'single')

      if (editingId) {
        const existing = rows.find((r) => r.id === editingId)
        if (!existing) throw new Error('Selected row not found')

        const payload = {
          timeslot_id: Number(values.timeslot_id),
          constraint_type: values.constraint_type,
        }

        // Backend identity is (professor_id, timeslot_id). If timeslot changes, recreate.
        if (Number(values.timeslot_id) !== existing.timeslot_id) {
          await professorAPI.removeTimeslotConstraint(Number(selectedProfessorId), existing.timeslot_id)
          const createdRaw = await professorAPI.addTimeslotConstraint(Number(selectedProfessorId), payload)
          const created: ProfessorTimeslotRow = {
            id: createdRaw.professor_timeslot_id,
            professor_id: createdRaw.professor_id,
            timeslot_id: createdRaw.timeslot_id,
            constraint_type: createdRaw.constraint_type,
            created_at: createdRaw.created_at,
          }
          setRows(rows.filter((r) => r.id !== editingId).concat(created))
        } else {
          const updatedRaw = await professorAPI.updateTimeslotConstraint(
            Number(selectedProfessorId),
            existing.timeslot_id,
            { constraint_type: values.constraint_type }
          )
          const updated: ProfessorTimeslotRow = {
            id: updatedRaw.professor_timeslot_id,
            professor_id: updatedRaw.professor_id,
            timeslot_id: updatedRaw.timeslot_id,
            constraint_type: updatedRaw.constraint_type,
            created_at: updatedRaw.created_at,
          }
          setRows(rows.map((r) => (r.id === editingId ? updated : r)))
        }
      } else {
        if (mode === 'paired') {
          const key = String(values.paired_timeslot_key || '')
          const pair = pairedTimeslotIdsByKey.get(key)
          if (!pair) {
            throw new Error('Select a paired days timeslot')
          }

          const createdRaw = await Promise.all(
            pair.map((timeslotId) =>
              professorAPI.addTimeslotConstraint(Number(selectedProfessorId), {
                timeslot_id: timeslotId,
                constraint_type: values.constraint_type,
              })
            )
          )

          const created: ProfessorTimeslotRow[] = createdRaw.map((r: any) => ({
            id: r.professor_timeslot_id,
            professor_id: r.professor_id,
            timeslot_id: r.timeslot_id,
            constraint_type: r.constraint_type,
            created_at: r.created_at,
          }))

          setRows([...rows, ...created])
        } else {
          const payload = {
            timeslot_id: Number(values.timeslot_id),
            constraint_type: values.constraint_type,
          }
          const createdRaw = await professorAPI.addTimeslotConstraint(Number(selectedProfessorId), payload)
          const created: ProfessorTimeslotRow = {
            id: createdRaw.professor_timeslot_id,
            professor_id: createdRaw.professor_id,
            timeslot_id: createdRaw.timeslot_id,
            constraint_type: createdRaw.constraint_type,
            created_at: createdRaw.created_at,
          }
          setRows([...rows, created])
        }
      }

      setShowModal(false)
    } catch (err: any) {
      const message = err.response?.data?.detail || err?.message || 'Failed to save constraint'
      setFormError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const columns: Column<ProfessorTimeslotRow>[] = [
    {
      header: 'Timeslot',
      key: 'timeslot_id',
      render: (v) => {
        const ts = timeslotsById[Number(v)]
        return ts ? `${ts.day_of_week} ${ts.start_time}-${ts.end_time}` : `#${String(v)}`
      },
    },
    {
      header: 'Type',
      key: 'constraint_type',
      width: '130px',
      render: (v) => {
        const s = String(v)
        if (s === 'fixed') return 'Fixed'
        if (s === 'forbidden') return 'Forbidden'
        return 'Preferred'
      },
    },
  ]

  const fields: FormField[] = editingId
    ? [
        { name: 'timeslot_id', label: 'Timeslot', type: 'select', required: true, options: timeslotOptions },
        {
          name: 'constraint_type',
          label: 'Constraint Type',
          type: 'select',
          required: true,
          options: [
            { value: 'fixed', label: 'Fixed' },
            { value: 'preferred', label: 'Preferred' },
            { value: 'forbidden', label: 'Forbidden' },
          ],
        },
      ]
    : [
        {
          name: 'entry_mode',
          label: 'Entry Mode',
          type: 'select',
          required: true,
          options: [
            { value: 'single', label: 'Single Timeslot' },
            { value: 'paired', label: 'Paired Days' },
          ],
        },
        ...(String(formValues.entry_mode || 'single') === 'paired'
          ? [
              {
                name: 'paired_timeslot_key',
                label: 'Paired Days Timeslot',
                type: 'select',
                required: true,
                options: pairedTimeslotOptions.map((o) => ({ value: o.value, label: o.label })),
              } as FormField,
            ]
          : ([
              { name: 'timeslot_id', label: 'Timeslot', type: 'select', required: true, options: timeslotOptions },
            ] as FormField[])),
        {
          name: 'constraint_type',
          label: 'Constraint Type',
          type: 'select',
          required: true,
          options: [
            { value: 'fixed', label: 'Fixed' },
            { value: 'preferred', label: 'Preferred' },
            { value: 'forbidden', label: 'Forbidden' },
          ],
        },
      ]

  const bulkFields: FormField[] = [
    { name: 'timeslot_id', label: 'Timeslot', type: 'select', required: true, options: timeslotOptions },
    {
      name: 'constraint_type',
      label: 'Constraint Type',
      type: 'select',
      required: true,
      options: [
        { value: 'fixed', label: 'Fixed' },
        { value: 'preferred', label: 'Preferred' },
        { value: 'forbidden', label: 'Forbidden' },
      ],
    },
  ]

  return (
    <div className="space-y-6">
      {error && (
        <div className="p-4 bg-red-50 border border-red-200 text-red-700 rounded-lg">{error}</div>
      )}

      <div className="card">
        <h2 className="text-2xl font-bold mb-4">🧑‍🏫 Professor Timeslot Constraints</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">Department</label>
            <select
              value={selectedDepartmentId}
              onChange={(e) => {
                setSelectedDepartmentId(e.target.value || '')
                setSelectedProfessorId('')
              }}
              className="w-full px-4 py-2 border border-gray-300 rounded-lg"
            >
              <option value="">All Departments</option>
              {departmentsSorted.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.department_code} - {d.department_name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">Professor</label>
            <select
              value={selectedProfessorId}
              onChange={(e) => setSelectedProfessorId(e.target.value ? Number(e.target.value) : '')}
              className="w-full px-4 py-2 border border-gray-300 rounded-lg"
            >
              <option value="">Select Professor</option>
              {professorOptions.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.professor_name}
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>

      <DataTable
        title="⏱️ Timeslot Constraints"
        data={rows}
        columns={columns}
        onAdd={handleAdd}
        onEdit={handleEdit}
        onDelete={(id) => handleDelete(Number(id))}
        onBulkEdit={openBulkEdit}
        onBulkDelete={handleBulkDelete}
        isLoading={isLoading}
      />

      <FormModal
        title={editingId ? 'Edit Constraint' : 'Add Constraint'}
        isOpen={showModal}
        fields={fields}
        values={formValues}
        onClose={() => setShowModal(false)}
        onSubmit={handleSubmit}
        isLoading={isLoading}
        error={formError}
        onValueChange={(name, value) => setFormValues({ ...formValues, [name]: value })}
      />

      <BulkEditModal
        title={bulkIds.length > 0 ? `Bulk Edit Constraints (${bulkIds.length})` : 'Bulk Edit Constraints'}
        isOpen={bulkShowModal}
        fields={bulkFields}
        rows={rows.filter((r) => bulkIds.includes(r.id)) as any}
        onClose={() => setBulkShowModal(false)}
        onSubmit={handleBulkSubmit as any}
        isLoading={isLoading}
        error={bulkError}
        rowLabel={(r: any) => `#${r.id}`}
      />
    </div>
  )
}
