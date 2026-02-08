import { useMemo, useState, useEffect } from 'react'
import { custodianAPI, departmentAPI, roomAPI } from '../api/endpoints'
import { Custodian, Department, Room } from '../api/types'
import DataTable, { Column } from '../components/DataTable'
import FormModal, { FormField } from '../components/FormModal'
import BulkEditModal from '../components/BulkEditModal'
import { formatPhilippineDate } from '../utils/philippineTime'

export default function Rooms() {
  const [rooms, setRooms] = useState<Room[]>([])
  const [custodians, setCustodians] = useState<Custodian[]>([])
  const [departments, setDepartments] = useState<Department[]>([])
  const [roomDeptIdsMap, setRoomDeptIdsMap] = useState<Record<number, string[]>>({})
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState('')
  const [showModal, setShowModal] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [formValues, setFormValues] = useState<Record<string, any>>({})
  const [formError, setFormError] = useState('')

  const [bulkShowModal, setBulkShowModal] = useState(false)
  const [bulkIds, setBulkIds] = useState<number[]>([])
  const [bulkError, setBulkError] = useState('')

  const [expandedGroups, setExpandedGroups] = useState<Record<string, boolean>>({})

  useEffect(() => {
    void loadAll()
  }, [])

  const normalizeList = (data: any): any[] => {
    if (!data) return []
    if (Array.isArray(data)) return data
    if (Array.isArray(data.items)) return data.items
    return []
  }

  const loadDepartmentsAndRoomLinks = async (deptList: Department[]) => {
    // Build map room_id -> [department_id, ...]
    const map: Record<number, string[]> = {}

    await Promise.all(
      (deptList || []).map(async (dept) => {
        try {
          const resp = await departmentAPI.getRooms(String(dept.id))
          const rows = normalizeList(resp)
          for (const r of rows) {
            const roomId = Number(r.room_id ?? r.id)
            if (!Number.isFinite(roomId)) continue
            if (!map[roomId]) map[roomId] = []
            if (!map[roomId].includes(String(dept.id))) map[roomId].push(String(dept.id))
          }
        } catch {
          // Non-blocking
        }
      })
    )

    setRoomDeptIdsMap(map)
  }

  const loadAll = async () => {
    try {
      setIsLoading(true)
      setError('')

      const [roomsResp, custResp, deptResp] = await Promise.all([
        roomAPI.list(0, 5000),
        custodianAPI.list(0, 500),
        departmentAPI.list(0, 500),
      ])

      const deptList = normalizeList(deptResp) as Department[]
      setDepartments(deptList)
      await loadDepartmentsAndRoomLinks(deptList)

      const roomRows = (roomsResp as any)?.items || roomsResp || []
      setRooms(roomRows)
      setCustodians(normalizeList(custResp) as Custodian[])
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to load rooms'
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
      sharing_mode: 'single',
      department_id: '',
      department_ids: [],
    })
    setFormError('')
    setShowModal(true)
  }

  const handleEdit = (room: Room) => {
    setEditingId(room.id)
    const deptIds = roomDeptIdsMap[room.id] || []
    const isShared = deptIds.length > 1
    setFormValues({
      room_code: room.room_code,
      capacity: room.capacity,
      is_lab: room.is_lab,
      custodian_id: room.custodian_id ?? '',
      sharing_mode: isShared ? 'shared' : 'single',
      department_id: !isShared && deptIds.length === 1 ? String(deptIds[0]) : '',
      department_ids: deptIds,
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
      await Promise.all(normalized.map((id) => roomAPI.delete(id)))
      setRooms((prev) => prev.filter((r) => !normalized.includes(r.id)))
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to bulk delete rooms'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const handleBulkSubmit = async (updatedRows: Array<{ id: string | number } & Record<string, any>>) => {
    try {
      setIsLoading(true)
      setBulkError('')

      const currentDeptMap = roomDeptIdsMap

      const results = await Promise.all(
        updatedRows.map(async (r) => {
          const id = Number(r.id)

          const updatedRoom = await roomAPI.update(id, {
            capacity: Number(r.capacity),
            is_lab: Boolean(r.is_lab),
            custodian_id: r.custodian_id ? Number(r.custodian_id) : undefined,
          })

          const sharingMode = String(r.sharing_mode || 'single')
          const desiredDeptIds =
            sharingMode === 'shared'
              ? (Array.isArray(r.department_ids) ? (r.department_ids as any[]).map(String).filter(Boolean) : [])
              : (r.department_id ? [String(r.department_id)] : [])

          const currentDeptIds = (currentDeptMap[id] || []).map(String)
          const toAdd = desiredDeptIds.filter((d) => !currentDeptIds.includes(d))
          const toRemove = currentDeptIds.filter((d) => !desiredDeptIds.includes(d))

          await Promise.all([
            ...toRemove.map((deptId) => roomAPI.unassignFromDepartment(id, deptId)),
            ...toAdd.map((deptId, idx) =>
              roomAPI.assignToDepartment(id, deptId, desiredDeptIds.length === 1 || idx === 0)
            ),
          ])

          return { id, updatedRoom, desiredDeptIds }
        })
      )

      const updatedById = new Map(results.map((x) => [x.updatedRoom.id, x.updatedRoom]))
      setRooms((prev) => prev.map((r) => updatedById.get(r.id) ?? r))

      setRoomDeptIdsMap((prev) => {
        const next = { ...prev }
        for (const r of results) next[r.id] = r.desiredDeptIds
        return next
      })
      setBulkShowModal(false)
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to bulk edit rooms'
      setBulkError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const toggleGroup = (key: string) => setExpandedGroups((prev) => ({ ...prev, [key]: !prev[key] }))

  const handleSubmit = async (values: Record<string, any>) => {
    try {
      setIsLoading(true)
      setFormError('')

      const sharingMode = String(values.sharing_mode || 'single')
      const desiredDeptIds =
        sharingMode === 'shared'
          ? (Array.isArray(values.department_ids) ? (values.department_ids as any[]).map(String).filter(Boolean) : [])
          : (values.department_id ? [String(values.department_id)] : [])

      const payload = {
        ...values,
        capacity: parseInt(values.capacity),
        custodian_id: values.custodian_id ? Number(values.custodian_id) : undefined,
      }

      // Departments are managed via room_department endpoints, not the /rooms payload.
      delete (payload as any).department_ids
      delete (payload as any).department_id
      delete (payload as any).sharing_mode

      if (editingId) {
        const updated = await roomAPI.update(editingId, payload)
        setRooms(rooms.map((r) => (r.id === editingId ? updated : r)))

        const currentDeptIds = (roomDeptIdsMap[editingId] || []).map(String)
        const toAdd = desiredDeptIds.filter((d) => !currentDeptIds.includes(d))
        const toRemove = currentDeptIds.filter((d) => !desiredDeptIds.includes(d))

        await Promise.all([
          ...toRemove.map((deptId) => roomAPI.unassignFromDepartment(editingId, deptId)),
          ...toAdd.map((deptId, idx) => roomAPI.assignToDepartment(editingId, deptId, desiredDeptIds.length === 1 || idx === 0)),
        ])

        setRoomDeptIdsMap((prev) => ({
          ...prev,
          [editingId]: desiredDeptIds,
        }))
      } else {
        const created = await roomAPI.create(payload)
        setRooms([...rooms, created])

        if (desiredDeptIds.length > 0) {
          await Promise.all(
            desiredDeptIds.map((deptId, idx) =>
              roomAPI.assignToDepartment(created.id, deptId, desiredDeptIds.length === 1 || idx === 0)
            )
          )
          setRoomDeptIdsMap((prev) => ({
            ...prev,
            [created.id]: desiredDeptIds,
          }))
        }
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
      header: 'Departments',
      key: 'id',
      render: (_value, row) => {
        const deptIds = roomDeptIdsMap[row.id] || []
        if (deptIds.length === 0) return <span className="text-gray-400">Unassigned</span>
        return (
          <div className="flex flex-wrap gap-1">
            {deptIds
              .map(String)
              .map((id) => departmentsById[id])
              .filter(Boolean)
              .map((d) => (
                <span
                  key={d.id}
                  className="px-2 py-0.5 rounded-full text-xs bg-blue-50 text-blue-700 border border-blue-200"
                  title={d.department_name}
                >
                  {d.department_code}
                </span>
              ))}
          </div>
        )
      },
      width: '220px',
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
      render: (value) => formatPhilippineDate(value as string),
    },
  ]

  const custodianOptions = (custodians || []).map((c) => ({
    value: c.id,
    label: `${c.first_name} ${c.last_name}`.trim(),
  }))

  const departmentOptions = useMemo(
    () =>
      (departments || [])
        .map((d) => ({
          value: String(d.id),
          label: `${d.department_code} - ${d.department_name}`,
        }))
        .sort((a, b) => a.label.localeCompare(b.label)),
    [departments]
  )

  const hasCpeEce = useMemo(() => {
    const ids = new Set((departments || []).map((d) => String(d.id)))
    return ids.has('CPE') && ids.has('ECE')
  }, [departments])

  const baseFields: FormField[] = [
    {
      name: 'room_code',
      label: 'Room Code',
      type: 'text',
      placeholder: 'e.g., A101',
      required: true,
    },
    {
      name: 'sharing_mode',
      label: 'Usage',
      type: 'select',
      defaultValue: 'single',
      options: [
        { value: 'single', label: 'Single department' },
        { value: 'shared', label: 'Shared (multiple departments)' },
      ],
    },
    {
      name: 'department_ids',
      label: hasCpeEce ? 'Shared With (Departments) (tip: select CPE + ECE)' : 'Shared With (Departments)',
      type: 'multiselect' as const,
      options: departmentOptions,
      defaultValue: [],
    },
    {
      name: 'department_id',
      label: 'Department',
      type: 'select' as const,
      options: departmentOptions,
      defaultValue: '',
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

  const formMode = String(formValues.sharing_mode || 'single')
  const formFields: FormField[] = baseFields
    .map((f) => (f.name === 'room_code' ? { ...f, disabled: Boolean(editingId) } : f))
    .filter((f) => {
      if (f.name === 'department_ids') return formMode === 'shared'
      if (f.name === 'department_id') return formMode !== 'shared'
      return true
    })

  const bulkFieldsUnordered: FormField[] = baseFields
    // In bulk edit, allow changing fields like `is_lab` without forcing users
    // to fill required identifiers like room code.
    .map((f) => (f.name === 'room_code' ? { ...f, required: false, disabled: false } : f))

  // Arrange fields so the 2-column BulkEditModal grid reads as clear pairs.
  // Row 1: Room Code | Capacity
  // Row 2: Is Lab    | Custodian
  // Row 3: Usage     | Department / Shared With
  const bulkFieldOrder = ['room_code', 'capacity', 'is_lab', 'custodian_id', 'sharing_mode', 'department_id', 'department_ids']
  const bulkFields: FormField[] = [
    ...bulkFieldOrder.map((name) => bulkFieldsUnordered.find((f) => f.name === name)).filter(Boolean),
    ...bulkFieldsUnordered.filter((f) => !bulkFieldOrder.includes(f.name)),
  ] as FormField[]

  const departmentsById = useMemo(() => {
    return Object.fromEntries((departments || []).map((d) => [String(d.id), d])) as Record<string, Department>
  }, [departments])

  const sharedRooms = useMemo(() => {
    return rooms
      .filter((r) => (roomDeptIdsMap[r.id] || []).length > 1)
      .slice()
      .sort((a, b) => a.room_code.localeCompare(b.room_code))
  }, [rooms, roomDeptIdsMap])

  const grouped = useMemo(() => {
    type Group = { key: string; label: string; items: Room[] }

    const preferred = ['cpe/ece', 'ce/archi', 'natschi', 'math']
    const norm = (v: string) => String(v || '').trim().toLowerCase().replace(/\s+/g, '')
    const orderIndex = (code?: string) => {
      const i = preferred.indexOf(norm(code || ''))
      return i === -1 ? Number.POSITIVE_INFINITY : i
    }

    const groupRooms = (subset: Room[]) => {
      const buckets = new Map<string, Room[]>()
      const unassignedKey = '__unassigned__'

      for (const room of subset) {
        const deptIds = roomDeptIdsMap[room.id] || []
        if (deptIds.length === 0) {
          if (!buckets.has(unassignedKey)) buckets.set(unassignedKey, [])
          buckets.get(unassignedKey)!.push(room)
          continue
        }
        // Shared rooms are handled in a single dedicated container above.
        if (deptIds.length > 1) continue

        const deptId = String(deptIds[0])
        if (!buckets.has(deptId)) buckets.set(deptId, [])
        buckets.get(deptId)!.push(room)
      }

      const groups: Group[] = Array.from(buckets.entries()).map(([key, items]) => {
        let label = 'Unassigned Rooms'
        if (key === unassignedKey) label = 'Unassigned Rooms'
        else {
          const dept = departmentsById[key]
          label = dept ? `${dept.department_code} - ${dept.department_name}` : `Department #${key}`
        }
        const sorted = [...items].sort((a, b) => a.room_code.localeCompare(b.room_code))
        return { key, label, items: sorted }
      })

      groups.sort((a, b) => {
        // Put real departments first, then unassigned.
        const aIsSpecial = a.key.startsWith('__')
        const bIsSpecial = b.key.startsWith('__')
        if (aIsSpecial !== bIsSpecial) return aIsSpecial ? 1 : -1
        if (!aIsSpecial && !bIsSpecial) {
          const ao = orderIndex(departmentsById[a.key]?.department_code)
          const bo = orderIndex(departmentsById[b.key]?.department_code)
          if (ao !== bo) return ao - bo
        }
        return a.label.localeCompare(b.label)
      })

      return groups
    }

    const lectureRooms = rooms.filter(r => !r.is_lab)
    const labRooms = rooms.filter(r => r.is_lab)

    return {
      lectureGroups: groupRooms(lectureRooms).map(g => ({ ...g, key: `lecture-${g.key}` })),
      labGroups: groupRooms(labRooms).map(g => ({ ...g, key: `lab-${g.key}` }))
    }
  }, [rooms, roomDeptIdsMap, departmentsById])

  return (
    <div className="space-y-6">
      {error && <div className="p-4 bg-red-50 border border-red-200 text-red-700 rounded-lg">{error}</div>}

      <div className="card">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-2xl font-bold">🏫 Rooms</h2>
          <button onClick={handleAdd} className="btn btn-primary">+ Add Room</button>
        </div>

        {sharedRooms.length > 0 && (
          <div className="mb-8">
            <h3 className="text-xl font-semibold mb-3 text-gray-700">Shared Rooms (Multiple Departments)</h3>
            <DataTable
              title={undefined}
              data={sharedRooms}
              columns={columns}
              onEdit={handleEdit}
              onDelete={handleDelete}
              onBulkEdit={openBulkEdit}
              onBulkDelete={handleBulkDelete}
              isLoading={isLoading}
            />
          </div>
        )}

        {grouped.lectureGroups.length > 0 && (
          <div className="mb-8">
            <h3 className="text-xl font-semibold mb-3 text-gray-700">Lecture Rooms</h3>
            <div className="space-y-3">
              {grouped.lectureGroups.map((g) => {
                const expanded = !!expandedGroups[g.key]
                return (
                  <div key={g.key} className="border border-gray-200 rounded-lg">
                    <button
                      type="button"
                      onClick={() => toggleGroup(g.key)}
                      className="w-full flex items-center justify-between px-4 py-3 text-left"
                    >
                      <span className="font-semibold">{g.label}</span>
                      <span className="text-sm text-gray-500">{expanded ? 'Hide' : 'Show'} ({g.items.length})</span>
                    </button>

                    {expanded && (
                      <div className="px-2 pb-2">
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
          </div>
        )}

        {grouped.labGroups.length > 0 && (
          <div>
            <h3 className="text-xl font-semibold mb-3 text-gray-700">Laboratories</h3>
            <div className="space-y-3">
              {grouped.labGroups.map((g) => {
                const expanded = !!expandedGroups[g.key]
                return (
                  <div key={g.key} className="border border-gray-200 rounded-lg">
                    <button
                      type="button"
                      onClick={() => toggleGroup(g.key)}
                      className="w-full flex items-center justify-between px-4 py-3 text-left"
                    >
                      <span className="font-semibold">{g.label}</span>
                      <span className="text-sm text-gray-500">{expanded ? 'Hide' : 'Show'} ({g.items.length})</span>
                    </button>

                    {expanded && (
                      <div className="px-2 pb-2">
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
          </div>
        )}
      </div>

      <FormModal
        title={editingId ? 'Edit Room' : 'Add Room'}
        isOpen={showModal}
        fields={formFields}
        values={formValues}
        onClose={() => setShowModal(false)}
        onSubmit={handleSubmit}
        isLoading={isLoading}
        error={formError}
        onValueChange={(name, value) => {
          // Help users quickly share rooms across CPE/ECE.
          if (name === 'sharing_mode') {
            const nextMode = String(value || 'single')
            if (nextMode === 'shared' && hasCpeEce) {
              setFormValues({
                ...formValues,
                sharing_mode: nextMode,
                department_id: '',
                department_ids: Array.from(new Set([...(formValues.department_ids || []), 'CPE', 'ECE'])),
              })
              return
            }
            if (nextMode === 'single') {
              const first = Array.isArray(formValues.department_ids) && formValues.department_ids.length > 0 ? String(formValues.department_ids[0]) : ''
              setFormValues({
                ...formValues,
                sharing_mode: nextMode,
                department_id: formValues.department_id || first,
                department_ids: [],
              })
              return
            }
          }

          setFormValues({ ...formValues, [name]: value })
        }}
      />

      <BulkEditModal
        title={bulkIds.length > 0 ? `Bulk Edit Rooms (${bulkIds.length})` : 'Bulk Edit Rooms'}
        isOpen={bulkShowModal}
        fields={bulkFields}
        rows={rooms
          .filter((r) => bulkIds.includes(r.id))
          .map((room) => {
            const deptIds = (roomDeptIdsMap[room.id] || []).map(String)
            const isShared = deptIds.length > 1
            return {
              ...room,
              sharing_mode: isShared ? 'shared' : 'single',
              department_id: !isShared && deptIds.length === 1 ? String(deptIds[0]) : '',
              department_ids: deptIds,
            }
          }) as any}
        onClose={() => setBulkShowModal(false)}
        onSubmit={handleBulkSubmit as any}
        isLoading={isLoading}
        error={bulkError}
        rowLabel={(r: any) => r.room_code || `#${r.id}`}
      />
    </div>
  )
}
