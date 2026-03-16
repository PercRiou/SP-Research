export type ChairMode = 'all' | 'ece-cpe' | 'ce-arch' | 'bio' | 'math'

export const CHAIR_MODE_STORAGE_KEY = 'ui.chairMode'

export const CHAIR_MODE_LABELS: Record<ChairMode, string> = {
  all: 'All Programs',
  'ece-cpe': 'ECE/CPE',
  'ce-arch': 'CE/Archi',
  bio: 'NatSci',
  math: 'Math',
}

export const CHAIR_MODE_OPTIONS = [
  { value: 'all', label: 'All Programs' },
  { value: 'ece-cpe', label: 'ECE/CPE' },
  { value: 'ce-arch', label: 'CE/Archi' },
  { value: 'bio', label: 'NatSci' },
  { value: 'math', label: 'Math' },
] as const

const CHAIR_MODE_DEPARTMENT_IDS: Record<Exclude<ChairMode, 'all'>, string[]> = {
  'ece-cpe': ['ECE', 'CPE'],
  'ce-arch': ['CE', 'ARCH'],
  bio: ['BIO'],
  math: ['MATH'],
}

export function isChairMode(value: string | null | undefined): value is ChairMode {
  return value === 'all' || value === 'ece-cpe' || value === 'ce-arch' || value === 'bio' || value === 'math'
}

export function getStoredChairMode(): ChairMode {
  if (typeof window === 'undefined') return 'all'
  try {
    const stored = window.localStorage.getItem(CHAIR_MODE_STORAGE_KEY)
    return isChairMode(stored) ? stored : 'all'
  } catch {
    return 'all'
  }
}

export function persistChairMode(mode: ChairMode): void {
  if (typeof window === 'undefined') return
  try {
    window.localStorage.setItem(CHAIR_MODE_STORAGE_KEY, mode)
  } catch {
  }
}

export function hasChosenRole(): boolean {
  if (typeof window === 'undefined') return false
  try {
    return window.localStorage.getItem(CHAIR_MODE_STORAGE_KEY) !== null
  } catch {
    return false
  }
}

export function getChairModeDepartmentIds(mode: ChairMode): string[] {
  if (mode === 'all') return []
  return CHAIR_MODE_DEPARTMENT_IDS[mode]
}

export function getChairGroupLabelForDepartmentId(departmentId: string | null | undefined): string | null {
  const normalized = String(departmentId || '').trim().toUpperCase()
  if (!normalized) return null

  const modes = Object.keys(CHAIR_MODE_DEPARTMENT_IDS) as Array<Exclude<ChairMode, 'all'>>
  for (const mode of modes) {
    const ids = CHAIR_MODE_DEPARTMENT_IDS[mode]
    if (ids.includes(normalized)) return CHAIR_MODE_LABELS[mode]
  }
  return null
}

export function isDepartmentAllowedForChairMode(mode: ChairMode, departmentId: string | null | undefined): boolean {
  if (mode === 'all') return true
  const normalized = String(departmentId || '').trim().toUpperCase()
  if (!normalized) return false
  return CHAIR_MODE_DEPARTMENT_IDS[mode].includes(normalized)
}

export function filterDepartmentsForChairMode<T extends { id?: string | number | null }>(
  departments: T[],
  mode: ChairMode,
): T[] {
  if (mode === 'all') return departments
  return departments.filter((department) => isDepartmentAllowedForChairMode(mode, String(department.id || '')))
}

export function getDefaultDepartmentForChairMode(mode: ChairMode): string | null {
  if (mode === 'all') return null
  const ids = CHAIR_MODE_DEPARTMENT_IDS[mode]
  return ids.length === 1 ? ids[0] : null
}