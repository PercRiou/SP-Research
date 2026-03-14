import { useEffect, useMemo, useState } from 'react'
import DataTable, { Column } from '../components/DataTable'
import FormModal, { FormField } from '../components/FormModal'
import BulkEditModal from '../components/BulkEditModal'
import { departmentAPI, professorAPI, timeslotAPI } from '../api/endpoints'
import { Department, Professor, Timeslot } from '../api/types'
import { Clock, Grid3X3, Users } from 'lucide-react'

type BrushType = 'preferred' | 'fixed' | 'forbidden' | 'clear'
type ConstraintType = 'fixed' | 'preferred' | 'forbidden'

type ProfessorTimeslotRow = {
  id: number
  professor_id: number
  timeslot_id: number
  constraint_type: ConstraintType
  created_at: string
}

type DayFilter = 'ALL' | 'MW' | 'TTH' | 'FSA' | Timeslot['day_of_week']

const dayFilterToDays = (filter: DayFilter): Array<Timeslot['day_of_week']> | null => {
  if (!filter || filter === 'ALL') return null
  if (filter === 'MW') return ['Monday', 'Wednesday']
  if (filter === 'TTH') return ['Tuesday', 'Thursday']
  if (filter === 'FSA') return ['Friday', 'Saturday']
  return [filter]
}

const pairingCodeFromDayFilter = (filter: DayFilter): 'ALL' | 'MW' | 'TTH' | 'FSA' => {
  if (!filter || filter === 'ALL') return 'ALL'
  if (filter === 'MW' || filter === 'TTH' || filter === 'FSA') return filter
  if (filter === 'Monday' || filter === 'Wednesday') return 'MW'
  if (filter === 'Tuesday' || filter === 'Thursday') return 'TTH'
  if (filter === 'Friday' || filter === 'Saturday') return 'FSA'
  return 'ALL'
}

const pairingGroupLabel = (daysKey: string): string => {
  // daysKey format: "Monday__Wednesday"
  const [a, b] = String(daysKey || '').split('__')
  if (!a || !b) return 'Other'
  const short = (d: string) => String(d).slice(0, 3)
  return `${short(a)}/${short(b)}`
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

  const [brush, setBrush] = useState<BrushType>('preferred')
  const [isPainting, setIsPainting] = useState(false)
  const [pendingByTimeslotId, setPendingByTimeslotId] = useState<Record<number, ConstraintType | null>>({})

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
      setPendingByTimeslotId({})
      void loadAllConstraints(selectedDepartmentId ? String(selectedDepartmentId) : undefined)
      return
    }
    void loadProfessorConstraints(Number(selectedProfessorId))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedProfessorId])

  useEffect(() => {
    // Keep the summary table in sync when filtering by department and no professor is selected.
    if (selectedProfessorId) return
    void loadAllConstraints(selectedDepartmentId ? String(selectedDepartmentId) : undefined)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedDepartmentId])

  useEffect(() => {
    const handleMouseUp = () => {
      if (!isPainting) return
      setIsPainting(false)
      void commitPendingChanges()
    }

    window.addEventListener('mouseup', handleMouseUp)
    return () => window.removeEventListener('mouseup', handleMouseUp)
  }, [isPainting])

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

  const rowByTimeslotId = useMemo(() => {
    const map = new Map<number, ProfessorTimeslotRow>()
    for (const r of rows || []) {
      map.set(Number(r.timeslot_id), r)
    }
    return map
  }, [rows])

  const durationSortKey = (hours: number | null | undefined): number => {
    if (hours === null || hours === undefined || !Number.isFinite(hours)) return 10_000
    const preferred = [1.5, 3, 2, 1]
    const idx = preferred.findIndex((x) => Math.abs(x - Number(hours)) <= 0.01)
    if (idx >= 0) return idx
    return 100 + Number(hours)
  }

  const days = useMemo(() => ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'] as const, [])

  const dayFilterOptions: Array<{ value: DayFilter; label: string }> = useMemo(
    () => [
      { value: 'ALL', label: 'All days' },
      { value: 'Monday', label: 'Monday' },
      { value: 'Tuesday', label: 'Tuesday' },
      { value: 'Wednesday', label: 'Wednesday' },
      { value: 'Thursday', label: 'Thursday' },
      { value: 'Friday', label: 'Friday' },
      { value: 'Saturday', label: 'Saturday' },
      { value: 'MW', label: 'MW (Mon/Wed)' },
      { value: 'TTH', label: 'TTH (Tue/Thu)' },
      { value: 'FSA', label: 'FSA (Fri/Sat)' },
    ],
    []
  )

  const gridRows = useMemo(() => {
    type GridRow = {
      key: string
      label: string
      start_time: string
      end_time: string
      durationHours: number | null
      byDay: Partial<Record<(typeof days)[number], Timeslot>>
    }

    const byKey = new Map<string, GridRow>()
    for (const ts of timeslots || []) {
      if ((ts as any).is_blocked) continue
      const timeKey = `${ts.start_time}__${ts.end_time}`

      if (!byKey.has(timeKey)) {
        // Calculate standard duration instead of relying on dirty duration_hours
        const [sH, sM] = String(ts.start_time).split(':').map(Number)
        const [eH, eM] = String(ts.end_time).split(':').map(Number)
        const diffHours = (eH + (eM || 0)/60) - (sH + (sM || 0)/60)
        const durationHours = Number.isFinite(diffHours) ? Number(diffHours.toFixed(2)) : null

        const durLabel = durationHours === null ? '' : `${durationHours}h `
        byKey.set(timeKey, {
          key: timeKey,
          label: `${durLabel}${ts.start_time}-${ts.end_time}`,
          start_time: ts.start_time,
          end_time: ts.end_time,
          durationHours,
          byDay: {},
        })
      }
      const row = byKey.get(timeKey)!
      const day = ts.day_of_week as (typeof days)[number]
      if ((days as readonly string[]).includes(day)) {
        row.byDay[day] = ts
      }
    }

    const list = Array.from(byKey.values())
    list.sort((a, b) => {
      const ka = durationSortKey(a.durationHours)
      const kb = durationSortKey(b.durationHours)
      if (ka !== kb) return ka - kb

      const sa = String(a.start_time)
      const sb = String(b.start_time)
      const sc = sa.localeCompare(sb)
      if (sc !== 0) return sc
      return String(a.end_time).localeCompare(String(b.end_time))
    })

    return list
  }, [timeslots, days])

  const parseStartMinutes = (t: string): number => {
    const raw = String(t || '').trim()
    // Accept HH:MM or HH:MM:SS
    const [hhRaw, mmRaw] = raw.split(':')
    const hh = Number(hhRaw)
    const mm = Number(mmRaw)
    if (!Number.isFinite(hh) || !Number.isFinite(mm)) return 0
    return hh * 60 + mm
  }

  const groupedGridRows = useMemo(() => {
    const am: typeof gridRows = []
    const pm: typeof gridRows = []

    for (const r of gridRows) {
      const minutes = parseStartMinutes(r.start_time)
      if (minutes < 12 * 60) am.push(r)
      else pm.push(r)
    }

    return { am, pm }
  }, [gridRows])

  const effectiveConstraintForTimeslotId = (timeslotId: number): ConstraintType | null => {
    const pending = pendingByTimeslotId[timeslotId]
    if (pending !== undefined) return pending
    const existing = rowByTimeslotId.get(timeslotId)
    return existing ? existing.constraint_type : null
  }

  const paintClassFor = (t: ConstraintType | null): string => {
    if (t === 'forbidden') return 'bg-red-100 border-red-300 text-red-800'
    if (t === 'fixed') return 'bg-blue-100 border-blue-300 text-blue-800'
    if (t === 'preferred') return 'bg-green-100 border-green-300 text-green-800'
    return 'bg-white border-gray-200 text-gray-700'
  }

  const brushLabel = (b: BrushType): string => {
    if (b === 'clear') return 'Clear Selection'
    if (b === 'fixed') return 'Required'
    if (b === 'forbidden') return 'Unavailable'
    return 'Preferred'
  }

  const brushButtonClass = (b: BrushType): string => {
    const base =
      'px-3 py-1.5 rounded-lg border text-sm font-semibold transition-colors transition-opacity disabled:opacity-50 disabled:cursor-not-allowed'
    const isActive = brush === b
    const opacity = isActive ? ' opacity-100' : ' opacity-60 hover:opacity-100'

    // Keep fills light/pastel but still solid.
    if (b === 'preferred') {
      return (
        base +
        opacity +
        (isActive
          ? ' bg-green-300 border-green-400 text-green-900 hover:bg-green-400'
          : ' bg-green-200 border-green-300 text-green-900 hover:bg-green-300')
      )
    }
    if (b === 'fixed') {
      return (
        base +
        opacity +
        (isActive
          ? ' bg-blue-300 border-blue-400 text-blue-900 hover:bg-blue-400'
          : ' bg-blue-200 border-blue-300 text-blue-900 hover:bg-blue-300')
      )
    }
    if (b === 'forbidden') {
      return (
        base +
        opacity +
        (isActive
          ? ' bg-red-300 border-red-400 text-red-900 hover:bg-red-400'
          : ' bg-red-200 border-red-300 text-red-900 hover:bg-red-300')
      )
    }
    // clear
    return (
      base +
      opacity +
      (isActive
        ? ' bg-gray-300 border-gray-400 text-gray-900 hover:bg-gray-400'
        : ' bg-gray-200 border-gray-300 text-gray-900 hover:bg-gray-300')
    )
  }

  const commonActionButtonClass = (variant: 'neutral' | 'danger'): string => {
    const base =
      'px-2.5 py-1.5 rounded-md border text-xs font-semibold transition-colors disabled:opacity-50 disabled:cursor-not-allowed'
    if (variant === 'danger') {
      return base + ' bg-red-50 text-red-700 border-red-200 hover:bg-red-100'
    }
    return base + ' bg-white text-gray-700 border-gray-300 hover:bg-gray-50'
  }

  const nextTypeFromBrush = (b: BrushType): ConstraintType | null => {
    if (b === 'clear') return null
    return b
  }

  const queuePaint = (timeslotId: number) => {
    if (!selectedProfessorId) return
    const desired = nextTypeFromBrush(brush)
    setPendingByTimeslotId((prev) => ({ ...prev, [timeslotId]: desired }))
  }

  const clearTimeslot = async (timeslotId: number) => {
    if (!selectedProfessorId) return

    // If the user is in the middle of a paint gesture, cancel it.
    setIsPainting(false)

    // Remove any pending paint for this cell so it doesn't get committed later.
    setPendingByTimeslotId((prev) => {
      if (!(timeslotId in prev)) return prev
      const next = { ...prev }
      delete next[timeslotId]
      return next
    })

    await commitChanges({ [timeslotId]: null })
  }

  const commitChanges = async (desiredByTimeslotId: Record<number, ConstraintType | null>) => {
    if (!selectedProfessorId) return
    const professorId = Number(selectedProfessorId)
    const entries = Object.entries(desiredByTimeslotId)
      .map(([k, v]) => [Number(k), v] as const)
      .filter(([k]) => Number.isFinite(k))

    if (entries.length === 0) return

    try {
      setIsLoading(true)
      setError('')

      await Promise.all(
        entries.map(async ([timeslotId, desiredType]) => {
          const existing = rowByTimeslotId.get(timeslotId)

          if (desiredType === null) {
            if (!existing) return
            await professorAPI.removeTimeslotConstraint(professorId, timeslotId)
            return
          }

          if (!existing) {
            await professorAPI.addTimeslotConstraint(professorId, {
              timeslot_id: timeslotId,
              constraint_type: desiredType,
            })
            return
          }

          if (existing.constraint_type === desiredType) return
          await professorAPI.updateTimeslotConstraint(professorId, timeslotId, { constraint_type: desiredType })
        })
      )

      await loadProfessorConstraints(professorId)
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to save timeslot preferences'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const commitPendingChanges = async () => {
    const snapshot = pendingByTimeslotId
    if (!snapshot || Object.keys(snapshot).length === 0) return
    setPendingByTimeslotId({})
    await commitChanges(snapshot)
  }

  const applyQuickAction = async (action: 'clear_all' | 'forbid_friday' | 'forbid_saturday') => {
    if (!selectedProfessorId) {
      setError('Select a professor first')
      return
    }

    if (action === 'clear_all') {
      const desired: Record<number, ConstraintType | null> = {}
      for (const r of rows || []) desired[Number(r.timeslot_id)] = null
      await commitChanges(desired)
      return
    }

    const day = action === 'forbid_friday' ? 'Friday' : 'Saturday'
    const desired: Record<number, ConstraintType | null> = {}
    for (const ts of timeslots || []) {
      if ((ts as any).is_blocked) continue
      if (ts.day_of_week !== day) continue
      desired[Number(ts.id)] = 'forbidden'
    }
    await commitChanges(desired)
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

    const options: Array<{
      value: string
      label: string
      timeslotIds: [number, number]
      durationHours: number | null
      daysKey: string
      group: string
    }> = []
    for (const [timeKey, byDay] of byTime.entries()) {
      for (const spec of pairSpecs) {
        const a = byDay.get(spec.a)
        const b = byDay.get(spec.b)
        if (!a || !b) continue
        const durA = Number((a as any).duration_hours)
        const value = `${spec.a}__${spec.b}__${timeKey}`
        const daysKey = `${spec.a}__${spec.b}`
        const group = pairingGroupLabel(daysKey)
        options.push({
          value,
          label: `${spec.a}/${spec.b} ${a.start_time}-${a.end_time}`,
          timeslotIds: [a.id, b.id],
          durationHours: Number.isFinite(durA) ? durA : null,
          daysKey,
          group,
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
        durationHours: o.durationHours,
        daysKey: o.daysKey,
        group: o.group,
      }
    })
  }, [timeslots])

  const paired15hOptions = useMemo(() => {
    // Match CourseTimeslots behavior: paired-days dropdown only shows 1.5h pairings.
    return pairedTimeslotOptions.filter((o) => o.durationHours !== null && Math.abs(o.durationHours - 1.5) <= 0.01)
  }, [pairedTimeslotOptions])

  const filteredPaired15hOptions = useMemo(() => {
    const filter = (String(formValues.day_filter || 'ALL') as DayFilter) || 'ALL'
    const pairingFilter = pairingCodeFromDayFilter(filter)
    if (pairingFilter === 'ALL') return paired15hOptions

    return paired15hOptions.filter((o: any) => {
      const daysKey = String((o as any).daysKey || '')
      if (pairingFilter === 'MW') return daysKey === 'Monday__Wednesday'
      if (pairingFilter === 'TTH') return daysKey === 'Tuesday__Thursday'
      if (pairingFilter === 'FSA') return daysKey === 'Friday__Saturday'
      return true
    })
  }, [paired15hOptions, formValues.day_filter])

  const pairedTimeslotIdsByKey = useMemo(() => {
    return new Map(paired15hOptions.map((o) => [o.value, o.timeslotIds] as const))
  }, [paired15hOptions])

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
        group: String(t.day_of_week || '').trim() || 'Other',
      }
    })
  }, [timeslots])

  const filteredTimeslotOptions = useMemo(() => {
    const filter = (String(formValues.day_filter || 'ALL') as DayFilter) || 'ALL'
    const allowedDays = dayFilterToDays(filter)
    if (!allowedDays) return timeslotOptions

    const allowed = new Set(allowedDays)
    return timeslotOptions.filter((o) => {
      const ts = timeslotsById[Number(o.value)]
      if (!ts) return false
      return allowed.has(ts.day_of_week)
    })
  }, [timeslotOptions, formValues.day_filter, timeslotsById])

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

  const loadAllConstraints = async (departmentId?: string) => {
    try {
      setIsLoading(true)
      setError('')
      const data = await professorAPI.listTimeslotConstraints(departmentId)
      setRows(normalizeList(data) as ProfessorTimeslotRow[])
    } catch (err: any) {
      const message = err.response?.data?.detail || 'Failed to load professor timeslot constraints'
      setError(message)
      setRows([])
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
      day_filter: 'ALL',
      timeslot_id: '',
      paired_timeslot_key: '',
      constraint_type: 'preferred',
    })
    setFormError('')
    setShowModal(true)
  }

  const handleEdit = (row: ProfessorTimeslotRow) => {
    setEditingId(row.id)
    const ts = timeslotsById[Number(row.timeslot_id)]
    setFormValues({
      day_filter: (ts?.day_of_week as DayFilter) || 'ALL',
      timeslot_id: row.timeslot_id,
      constraint_type: row.constraint_type,
    })
    setFormError('')
    setShowModal(true)
  }

  const handleDelete = async (id: number) => {
    const row = rows.find((r) => r.id === id)
    if (!row) return

    const professorId = selectedProfessorId ? Number(selectedProfessorId) : Number(row.professor_id)
    if (!Number.isFinite(professorId)) return

    try {
      setIsLoading(true)
      setError('')
      await professorAPI.removeTimeslotConstraint(professorId, row.timeslot_id)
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
    try {
      setIsLoading(true)
      setError('')

      const normalized = ids.map((x) => Number(x)).filter((x) => Number.isFinite(x))
      const targets = rows.filter((r) => normalized.includes(r.id))

      const selectedPid = selectedProfessorId ? Number(selectedProfessorId) : null
      await Promise.all(
        targets.map((r) => {
          const professorId = selectedPid ?? Number(r.professor_id)
          return professorAPI.removeTimeslotConstraint(professorId, r.timeslot_id)
        })
      )
      setRows((prev) => prev.filter((r) => !normalized.includes(r.id)))
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to delete all constraints'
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
          const nextType = r.constraint_type as ConstraintType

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
      const message = err?.response?.data?.detail || 'Failed to edit all constraints'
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
            throw new Error('Select a paired-days 1.5h timeslot')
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

  const profNameById = useMemo(() => {
    const map = new Map<number, string>()
    for (const p of professors || []) {
      map.set(Number(p.id), String(p.professor_name || '').trim() || `#${String(p.id)}`)
    }
    return map
  }, [professors])

  const columns: Column<ProfessorTimeslotRow>[] = [
    {
      header: 'Professor',
      key: 'professor_id',
      width: '260px',
      render: (v) => profNameById.get(Number(v)) ?? `#${String(v)}`,
    },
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
        if (s === 'fixed') return 'Required'
        if (s === 'forbidden') return 'Unavailable'
        return 'Preferred'
      },
    },
  ]

  const fields: FormField[] = editingId
    ? [
        { name: 'day_filter', label: 'Day', type: 'select', options: dayFilterOptions },
        { name: 'timeslot_id', label: 'Timeslot', type: 'select', required: true, options: filteredTimeslotOptions },
        {
          name: 'constraint_type',
          label: 'Constraint Type',
          type: 'select',
          required: true,
          options: [
            { value: 'fixed', label: 'Required' },
            { value: 'preferred', label: 'Preferred' },
            { value: 'forbidden', label: 'Unavailable' },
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
        { name: 'day_filter', label: 'Day', type: 'select', options: dayFilterOptions },
        ...(String(formValues.entry_mode || 'single') === 'paired'
          ? [
              {
                name: 'paired_timeslot_key',
                label: 'Paired Days Timeslot (1.5h)',
                type: 'select',
                required: true,
                options: filteredPaired15hOptions.map((o: any) => ({
                  value: o.value,
                  label: o.label,
                  group: pairingGroupLabel((o as any).daysKey),
                })),
              } as FormField,
            ]
          : ([
              { name: 'timeslot_id', label: 'Timeslot', type: 'select', required: true, options: filteredTimeslotOptions },
            ] as FormField[])),
        {
          name: 'constraint_type',
          label: 'Constraint Type',
          type: 'select',
          required: true,
          options: [
            { value: 'fixed', label: 'Required' },
            { value: 'preferred', label: 'Preferred' },
            { value: 'forbidden', label: 'Unavailable' },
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
        { value: 'fixed', label: 'Required' },
        { value: 'preferred', label: 'Preferred' },
        { value: 'forbidden', label: 'Unavailable' },
      ],
    },
  ]

  return (
    <div className="space-y-6">
      {error && (
        <div className="p-4 bg-red-50 border border-red-200 text-red-700 rounded-lg">{error}</div>
      )}

      <div className="card">
        <h2 className="text-2xl font-bold mb-4 flex items-center gap-2">
          <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-purple-100 bg-purple-50 text-purple-700">
            <Users size={20} />
          </span>
          <span>Professor Timeslot Constraints</span>
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="grid grid-cols-[auto,1fr] items-center gap-3">
            <label className="text-sm font-medium text-gray-700 whitespace-nowrap">Program</label>
            <select
              value={selectedDepartmentId}
              onChange={(e) => {
                setSelectedDepartmentId(e.target.value || '')
                setSelectedProfessorId('')
              }}
              className="w-full px-4 py-2 border border-gray-300 rounded-lg"
            >
              <option value="">All Programs</option>
              {departmentsSorted.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.department_code} - {d.department_name}
                </option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-[auto,1fr] items-center gap-3">
            <label className="text-sm font-medium text-gray-700 whitespace-nowrap">Professor</label>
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

      {/* DataTable marker */}

      <div className="card">
        <div className="space-y-4">
          <div>
            <h3 className="text-xl font-semibold text-gray-700 flex items-center gap-2">
              <Grid3X3 size={18} className="text-blue-700" />
              <span>Time Preferences</span>
            </h3>
            <div className="mt-1 text-sm text-gray-600">Choose a professor to set their schedule preferences.</div>
          </div>

          <div className="space-y-3">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <div className="text-sm font-semibold text-gray-700 sm:w-32">Mark Time As:</div>
              <div className="flex flex-wrap gap-2">
                {(['preferred', 'fixed', 'forbidden', 'clear'] as const).map((b) => (
                  <button
                    key={b}
                    type="button"
                    disabled={!selectedProfessorId || isLoading}
                    onClick={() => setBrush(b)}
                    className={brushButtonClass(b)}
                  >
                    {brushLabel(b)}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <div className="text-sm font-semibold text-gray-700 sm:w-32">Common Actions:</div>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={!selectedProfessorId || isLoading}
                  onClick={() => void applyQuickAction('clear_all')}
                  className={commonActionButtonClass('neutral')}
                >
                  Clear All
                </button>
                <button
                  type="button"
                  disabled={!selectedProfessorId || isLoading}
                  onClick={() => void applyQuickAction('forbid_friday')}
                  className={commonActionButtonClass('danger')}
                >
                  Block Friday
                </button>
                <button
                  type="button"
                  disabled={!selectedProfessorId || isLoading}
                  onClick={() => void applyQuickAction('forbid_saturday')}
                  className={commonActionButtonClass('danger')}
                >
                  Block Saturday
                </button>
              </div>
            </div>
          </div>
        </div>

        {!selectedProfessorId ? (
          <div className="mt-4 text-sm text-gray-600">Choose a professor to set their schedule preferences.</div>
        ) : (
          <div className="mt-4 overflow-auto border border-gray-200 rounded-lg">
            <table className="min-w-full text-sm">
              <thead className="bg-gray-50">
                <tr>
                  <th className="sticky left-0 z-10 bg-gray-50 text-left px-3 py-2 border-b border-gray-200 whitespace-nowrap">
                    Time
                  </th>
                  {days.map((d) => (
                    <th key={d} className="text-center px-2 py-2 border-b border-gray-200 whitespace-nowrap">
                      {d}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {([
                  { key: 'am', label: 'AM', rows: groupedGridRows.am },
                  { key: 'pm', label: 'PM', rows: groupedGridRows.pm },
                ] as const).map((section) => (
                  <>
                    <tr key={`hdr_${section.key}`} className="bg-gray-50">
                      <td
                        colSpan={1 + days.length}
                        className="sticky left-0 z-10 bg-gray-50 px-3 py-2 border-y border-gray-200 text-gray-800 font-semibold"
                      >
                        {section.label}
                      </td>
                    </tr>
                    {section.rows.map((gr) => (
                      <tr key={gr.key} className="border-b border-gray-100">
                        <td className="sticky left-0 z-10 bg-white px-3 py-2 border-r border-gray-200 whitespace-nowrap text-gray-700">
                          {gr.label}
                        </td>
                        {days.map((d) => {
                          const ts = gr.byDay[d]
                          if (!ts) {
                            return (
                              <td key={d} className="px-2 py-2 text-center">
                                <div className="h-10" />
                              </td>
                            )
                          }

                          const current = effectiveConstraintForTimeslotId(ts.id)
                          const cls = paintClassFor(current)

                          return (
                            <td key={d} className="px-2 py-2 text-center">
                              <button
                                type="button"
                                disabled={isLoading}
                                onMouseDown={(e) => {
                                  // If this is part of a double-click, let onDoubleClick handle it.
                                  if (e.detail > 1) return
                                  setIsPainting(true)
                                  queuePaint(ts.id)
                                }}
                                onMouseEnter={() => {
                                  if (!isPainting) return
                                  queuePaint(ts.id)
                                }}
                                onDoubleClick={(e) => {
                                  e.preventDefault()
                                  e.stopPropagation()
                                  void clearTimeslot(ts.id)
                                }}
                                className={
                                  'w-full h-10 rounded-md border font-medium select-none ' +
                                  cls +
                                  ' ' +
                                  (isPainting ? '' : 'hover:brightness-95')
                                }
                                aria-label={`${d} ${gr.label} ${current ?? 'unset'}`}
                              >
                                {current ? brushLabel(current) : ''}
                              </button>
                            </td>
                          )
                        })}
                      </tr>
                    ))}
                  </>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="mt-3 flex flex-wrap gap-2 text-xs text-gray-700">
          <div className="flex items-center gap-2">
            <span className="inline-block w-4 h-4 rounded border border-gray-200 bg-white" />
            Unset
          </div>
          <div className="flex items-center gap-2">
            <span className="inline-block w-4 h-4 rounded border border-green-300 bg-green-100" />
            Preferred
          </div>
          <div className="flex items-center gap-2">
            <span className="inline-block w-4 h-4 rounded border border-blue-300 bg-blue-100" />
            Required
          </div>
          <div className="flex items-center gap-2">
            <span className="inline-block w-4 h-4 rounded border border-red-300 bg-red-100" />
            Unavailable
          </div>
        </div>
      </div>

      <DataTable
        title={(
          <span className="text-xl font-semibold text-gray-700 flex items-center gap-2">
            <Clock size={18} className="text-indigo-700" />
            <span>Timeslot Constraints</span>
          </span>
        )}
        data={rows}
        columns={columns}
        onAdd={handleAdd}
        onEdit={handleEdit}
        onDelete={(id) => handleDelete(Number(id))}
        rowActionsIconOnly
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
        title={bulkIds.length > 0 ? `Edit All Constraints (${bulkIds.length})` : 'Edit All Constraints'}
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
