import { useEffect, useMemo, useState } from 'react'
import { Shield, UserCog } from 'lucide-react'
import DataTable, { Column } from '../components/DataTable'
import FormModal, { FormField } from '../components/FormModal'
import { authAPI } from '../api/endpoints'
import { AuthUser, ManagedUserCreate, ManagedUserUpdate, UserRole } from '../api/types'
import { useUIStore } from '../store'

type UserRow = AuthUser & {
  id: number
}

const DEPARTMENT_GROUP_OPTIONS = [
  { value: 'ece-cpe', label: 'ECE/CPE Chair' },
  { value: 'ce-arch', label: 'CE/Arch Chair' },
  { value: 'bio', label: 'NatSci Chair' },
  { value: 'math', label: 'Math Chair' },
]

const ROLE_LABELS: Record<UserRole, string> = {
  admin: 'Administrator',
  chair: 'Chair',
}

const formatDepartmentGroup = (value?: string | null) => {
  const normalized = String(value || '').trim().toLowerCase()
  return DEPARTMENT_GROUP_OPTIONS.find((option) => option.value === normalized)?.label || 'Unassigned'
}

const normalizeUser = (user: AuthUser): UserRow => ({
  ...user,
  id: user.user_id,
})

export default function UserAccounts() {
  const authUser = useUIStore((state) => state.authUser)
  const addNotification = useUIStore((state) => state.addNotification)

  const [users, setUsers] = useState<UserRow[]>([])
  const [searchQuery, setSearchQuery] = useState('')
  const [roleFilter, setRoleFilter] = useState<'all' | UserRole>('all')
  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'inactive'>('all')
  const [sortOption, setSortOption] = useState<'username_asc' | 'username_desc' | 'display_name_asc' | 'display_name_desc'>('username_asc')
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState('')
  const [showModal, setShowModal] = useState(false)
  const [editingUser, setEditingUser] = useState<UserRow | null>(null)
  const [formValues, setFormValues] = useState<Record<string, any>>({})
  const [formError, setFormError] = useState('')

  useEffect(() => {
    void loadUsers()
  }, [])

  const loadUsers = async () => {
    try {
      setIsLoading(true)
      setError('')
      const data = await authAPI.listUsers()
      setUsers((data || []).map(normalizeUser))
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to load user accounts'
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const filteredUsers = useMemo(() => {
    const normalizedQuery = searchQuery.trim().toLowerCase()

    const filtered = users.filter((user) => {
      if (roleFilter !== 'all' && user.role !== roleFilter) return false
      if (statusFilter === 'active' && !user.is_active) return false
      if (statusFilter === 'inactive' && user.is_active) return false

      if (!normalizedQuery) return true
      return [user.username, user.display_name, formatDepartmentGroup(user.department_group)]
        .some((value) => String(value || '').toLowerCase().includes(normalizedQuery))
    })

    const sorted = [...filtered]
    sorted.sort((left, right) => {
      if (sortOption === 'username_desc') return right.username.localeCompare(left.username)
      if (sortOption === 'display_name_asc') return left.display_name.localeCompare(right.display_name)
      if (sortOption === 'display_name_desc') return right.display_name.localeCompare(left.display_name)
      return left.username.localeCompare(right.username)
    })
    return sorted
  }, [roleFilter, searchQuery, sortOption, statusFilter, users])

  const sortLabel = useMemo(() => {
    if (sortOption === 'username_desc') return 'Username (Z-A)'
    if (sortOption === 'display_name_asc') return 'Display Name (A-Z)'
    if (sortOption === 'display_name_desc') return 'Display Name (Z-A)'
    return 'Username (A-Z)'
  }, [sortOption])

  const openCreateModal = () => {
    setEditingUser(null)
    setFormError('')
    setFormValues({
      username: '',
      display_name: '',
      role: 'chair',
      department_group: 'ece-cpe',
      is_active: true,
      password: '',
    })
    setShowModal(true)
  }

  const openEditModal = (user: UserRow) => {
    setEditingUser(user)
    setFormError('')
    setFormValues({
      username: user.username,
      display_name: user.display_name,
      role: user.role,
      department_group: user.department_group || '',
      is_active: Boolean(user.is_active),
      password: '',
    })
    setShowModal(true)
  }

  const handleDelete = async (userId: number) => {
    const target = users.find((user) => user.id === userId)
    if (!target) return
    if (authUser && Number(authUser.user_id) === Number(userId)) {
      addNotification('error', 'You cannot deactivate your own account while logged in.')
      return
    }

    const confirmed = window.confirm(`Deactivate ${target.username}?`)
    if (!confirmed) return

    try {
      setIsLoading(true)
      await authAPI.deactivateUser(userId)
      addNotification('success', `${target.username} has been deactivated.`)
      await loadUsers()
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to deactivate user'
      setError(message)
      addNotification('error', message)
    } finally {
      setIsLoading(false)
    }
  }

  const handleSubmit = async (values: Record<string, any>) => {
    const role = String(values.role || 'chair') as UserRole
    const trimmedGroup = String(values.department_group || '').trim() || null
    const department_group = role === 'admin' ? null : trimmedGroup

    try {
      setIsLoading(true)
      setFormError('')

      if (!editingUser) {
        const payload: ManagedUserCreate = {
          username: String(values.username || '').trim(),
          display_name: String(values.display_name || '').trim(),
          role,
          department_group,
          is_active: Boolean(values.is_active),
          password: String(values.password || ''),
        }
        if (!payload.password) {
          setFormError('Password is required for new users.')
          return
        }
        await authAPI.createUser(payload)
        addNotification('success', `${payload.username} has been created.`)
      } else {
        const payload: ManagedUserUpdate = {
          display_name: String(values.display_name || '').trim(),
          role,
          department_group,
          is_active: Boolean(values.is_active),
          ...(String(values.password || '').trim() ? { password: String(values.password).trim() } : {}),
        }
        await authAPI.updateUser(editingUser.id, payload)
        addNotification('success', `${editingUser.username} has been updated.`)
      }

      setShowModal(false)
      await loadUsers()
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to save user'
      setFormError(message)
    } finally {
      setIsLoading(false)
    }
  }

  const fields = useMemo<FormField[]>(() => {
    const role = String(formValues.role || 'chair')
    return [
      {
        name: 'username',
        label: 'Username',
        type: 'text',
        required: true,
        disabled: Boolean(editingUser),
      },
      {
        name: 'display_name',
        label: 'Display Name',
        type: 'text',
        required: true,
      },
      {
        name: 'role',
        label: 'Role',
        type: 'select',
        required: true,
        options: [
          { value: 'admin', label: 'Administrator' },
          { value: 'chair', label: 'Department Chair' },
        ],
      },
      {
        name: 'department_group',
        label: 'Chair Group',
        type: 'select',
        required: role !== 'admin',
        disabled: role === 'admin',
        options: [
          { value: '', label: role === 'admin' ? 'Not required for admins' : 'Select department chair group' },
          ...DEPARTMENT_GROUP_OPTIONS,
        ],
      },
      {
        name: 'password',
        label: editingUser ? 'Reset Password' : 'Password',
        type: 'password',
        required: !editingUser,
        placeholder: editingUser ? 'Leave blank to keep current password' : 'Enter initial password',
      },
      {
        name: 'is_active',
        label: 'Account Active',
        type: 'checkbox',
        inlineLabel: true,
        colSpan: 2,
      },
    ]
  }, [editingUser, formValues.role])

  const columns: Column<UserRow>[] = [
    { header: 'Username', key: 'username' },
    { header: 'Display Name', key: 'display_name' },
    {
      header: 'Role',
      key: 'role',
      render: (value) => ROLE_LABELS[String(value) as UserRole] || String(value),
      width: '150px',
    },
    {
      header: 'Chair Group',
      key: 'department_group',
      render: (value, row) => row.role === 'admin' ? 'All departments' : formatDepartmentGroup(String(value || '')),
    },
    {
      header: 'Status',
      key: 'is_active',
      render: (value) => value ? 'Active' : 'Inactive',
      width: '110px',
    },
  ]

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-gray-900 flex items-center gap-2">
            <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-blue-100 bg-blue-50 text-blue-700">
              <UserCog size={20} />
            </span>
            <span>User Accounts</span>
          </h1>
          <p className="mt-2 text-sm text-gray-600">
            Create administrator and chair accounts, reset passwords, and deactivate access without touching the database directly.
          </p>
        </div>
      </div>

      <div className="rounded-lg border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-900">
        Chair accounts must have a matching chair group so the login page role selection and backend access scope stay aligned.
      </div>

      <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
        Current passwords cannot be shown here. The system stores password hashes, not reversible plain-text passwords. You can only set a new password.
      </div>

      <div className="bg-gray-50 border border-gray-200 rounded-lg px-4 py-3 flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-4">
          <div className="flex items-center gap-2">
            <label htmlFor="userAccountsSearch" className="text-sm text-gray-700 select-none font-medium whitespace-nowrap">
              Search
            </label>
            <input
              id="userAccountsSearch"
              type="text"
              className="w-[260px] max-w-[70vw] px-3 py-2 bg-white border border-gray-200 rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition-all"
              placeholder="Username, display name, or chair group"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
          </div>

          <div className="flex items-center gap-2">
            <label htmlFor="userAccountsRole" className="text-sm text-gray-700 select-none font-medium whitespace-nowrap">
              Role
            </label>
            <select
              id="userAccountsRole"
              className="px-3 py-2 bg-white border border-gray-200 rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition-all"
              value={roleFilter}
              onChange={(e) => setRoleFilter(e.target.value as 'all' | UserRole)}
            >
              <option value="all">All Roles</option>
              <option value="admin">Administrator</option>
              <option value="chair">Department Chair</option>
            </select>
          </div>

          <div className="flex items-center gap-2">
            <label htmlFor="userAccountsStatus" className="text-sm text-gray-700 select-none font-medium whitespace-nowrap">
              Status
            </label>
            <select
              id="userAccountsStatus"
              className="px-3 py-2 bg-white border border-gray-200 rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition-all"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as 'all' | 'active' | 'inactive')}
            >
              <option value="all">All Statuses</option>
              <option value="active">Active</option>
              <option value="inactive">Inactive</option>
            </select>
          </div>

          <div className="flex items-center gap-2">
            <label htmlFor="userAccountsSort" className="text-sm text-gray-700 select-none font-medium whitespace-nowrap">
              Sort
            </label>
            <select
              id="userAccountsSort"
              className="px-3 py-2 bg-white border border-gray-200 rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition-all"
              value={sortOption}
              onChange={(e) => setSortOption(e.target.value as typeof sortOption)}
            >
              <option value="username_asc">Username (A-Z)</option>
              <option value="username_desc">Username (Z-A)</option>
              <option value="display_name_asc">Display Name (A-Z)</option>
              <option value="display_name_desc">Display Name (Z-A)</option>
            </select>
          </div>
        </div>

        <div className="text-sm text-gray-600">{sortLabel}</div>
      </div>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      <DataTable
        title={(
          <span className="inline-flex items-center gap-3">
            <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-blue-100 bg-blue-50 text-blue-700">
              <Shield size={20} />
            </span>
            <span>User Accounts</span>
          </span>
        )}
        data={filteredUsers}
        columns={columns}
        onAdd={openCreateModal}
        onEdit={openEditModal}
        onDelete={(id) => handleDelete(Number(id))}
        confirmDelete={false}
        isLoading={isLoading}
        rowActionsIconOnly
        canDeleteRow={(row) => !authUser || Number(row.id) !== Number(authUser.user_id)}
        getDeleteDisabledReason={(row) => Number(row.id) === Number(authUser?.user_id) ? 'You cannot deactivate your current account.' : null}
      />

      <FormModal
        title={editingUser ? `Edit ${editingUser.username}` : 'Add User Account'}
        isOpen={showModal}
        fields={fields}
        values={formValues}
        onClose={() => setShowModal(false)}
        onSubmit={handleSubmit}
        isLoading={isLoading}
        error={formError}
        onValueChange={(name, value) => setFormValues((prev) => {
          const next = { ...prev, [name]: value }
          if (name === 'role' && value === 'admin') {
            next.department_group = ''
          }
          return next
        })}
        fieldsLayout="grid"
        gridColumns={2}
        maxWidthClassName="max-w-2xl"
      />
    </div>
  )
}