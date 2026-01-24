import { useEffect, useMemo, useState } from 'react'
import { X } from 'lucide-react'
import type { FormField } from './FormModal'

export interface BulkEditRow {
  id: string | number
  [key: string]: any
}

interface BulkEditModalProps {
  title: string
  isOpen: boolean
  fields: FormField[]
  rows: BulkEditRow[]
  onClose: () => void
  onSubmit: (rows: BulkEditRow[]) => void
  isLoading?: boolean
  error?: string
  rowLabel?: (row: BulkEditRow) => string
}

export default function BulkEditModal({
  title,
  isOpen,
  fields,
  rows,
  onClose,
  onSubmit,
  isLoading = false,
  error,
  rowLabel,
}: BulkEditModalProps) {
  const initialValuesById = useMemo(() => {
    const init: Record<string | number, Record<string, any>> = {}
    for (const r of rows) {
      const base: Record<string, any> = {}
      for (const f of fields) {
        const current = r[f.name]
        base[f.name] = current ?? f.defaultValue ?? (f.type === 'checkbox' ? false : '')
      }
      init[r.id] = base
    }
    return init
  }, [rows, fields])

  const [valuesById, setValuesById] = useState<Record<string | number, Record<string, any>>>(initialValuesById)

  const [bulkEnabled, setBulkEnabled] = useState<Record<string, boolean>>({})
  const [bulkValues, setBulkValues] = useState<Record<string, any>>({})

  useEffect(() => {
    setValuesById(initialValuesById)
  }, [initialValuesById])

  useEffect(() => {
    if (!isOpen) return
    const enabledInit: Record<string, boolean> = {}
    const valuesInit: Record<string, any> = {}
    for (const f of fields) {
      enabledInit[f.name] = false
      valuesInit[f.name] = f.defaultValue ?? (f.type === 'checkbox' ? false : '')
    }
    setBulkEnabled(enabledInit)
    setBulkValues(valuesInit)
  }, [isOpen, fields])

  if (!isOpen) return null

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    const updated = rows.map((r) => ({ id: r.id, ...valuesById[r.id] }))
    onSubmit(updated)
  }

  const setValue = (id: string | number, name: string, value: any) => {
    setValuesById((prev) => ({
      ...prev,
      [id]: { ...(prev[id] || {}), [name]: value },
    }))
  }

  const anyBulkEnabled = Object.values(bulkEnabled).some(Boolean)

  const applyBulkToAll = () => {
    if (rows.length === 0) return
    const overrides: Record<string, any> = {}
    for (const f of fields) {
      if (!bulkEnabled[f.name]) continue
      overrides[f.name] = bulkValues[f.name]
    }
    setValuesById((prev) => {
      const next: Record<string | number, Record<string, any>> = { ...prev }
      for (const r of rows) {
        next[r.id] = { ...(next[r.id] || {}), ...overrides }
      }
      return next
    })
  }

  return (
    <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
      <div className="bg-white rounded-lg shadow-lg w-full max-w-3xl max-h-[90vh] overflow-y-auto">
        {/* Header */}
        <div className="flex items-center justify-between p-6 border-b border-gray-200 sticky top-0 bg-white">
          <h2 className="text-xl font-bold text-gray-900">{title}</h2>
          <button onClick={onClose} className="p-1 hover:bg-gray-100 rounded-lg transition">
            <X size={24} className="text-gray-500" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-4">
          {error && (
            <div className="p-3 bg-red-50 border border-red-200 text-red-700 rounded-lg text-sm">{error}</div>
          )}

          {rows.length > 0 && fields.length > 0 && (
            <div className="rounded-lg border border-gray-200 bg-gray-50 p-4">
              <div className="flex items-center justify-between gap-3 mb-3">
                <div className="text-sm font-semibold text-gray-700">Apply same values to all selected</div>
                <button
                  type="button"
                  className="btn btn-sm btn-secondary"
                  disabled={isLoading || !anyBulkEnabled}
                  onClick={applyBulkToAll}
                  title="Apply enabled fields to all selected rows"
                >
                  Apply to all
                </button>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {fields.map((field) => {
                  const enabled = Boolean(bulkEnabled[field.name])
                  return (
                    <div key={field.name} className="flex gap-3 items-start">
                      <label className="flex items-center gap-2 pt-7 select-none">
                        <input
                          type="checkbox"
                          checked={enabled}
                          onChange={(e) =>
                            setBulkEnabled((prev) => ({ ...prev, [field.name]: e.target.checked }))
                          }
                          className="w-4 h-4 border border-gray-300 rounded focus:ring-2 focus:ring-blue-500"
                          aria-label={`Enable bulk set for ${field.label}`}
                        />
                        <span className="text-sm text-gray-600">Set</span>
                      </label>

                      <div className={enabled ? 'flex-1' : 'flex-1 opacity-60'}>
                        <FieldControl
                          field={field}
                          value={bulkValues[field.name]}
                          onChange={(v) => setBulkValues((prev) => ({ ...prev, [field.name]: v }))}
                          disabled={!enabled || isLoading}
                        />
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>
          )}

          {rows.length === 0 ? (
            <div className="text-sm text-gray-600">No rows selected.</div>
          ) : (
            <div className="space-y-6">
              {rows.map((row) => (
                <div key={String(row.id)} className="border border-gray-200 rounded-lg">
                  <div className="px-4 py-3 bg-gray-50 border-b border-gray-200 text-sm font-semibold text-gray-700">
                    {rowLabel ? rowLabel(row) : `#${String(row.id)}`}
                  </div>

                  <div className="p-4 grid grid-cols-1 md:grid-cols-2 gap-4">
                    {fields.map((field) => (
                      <FieldControl
                        key={field.name}
                        field={field}
                        value={(valuesById[row.id] ?? {})[field.name]}
                        onChange={(v) => setValue(row.id, field.name, v)}
                        disabled={isLoading}
                      />
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}

          <div className="flex gap-3 mt-6 pt-4 border-t border-gray-200">
            <button type="button" onClick={onClose} className="flex-1 btn btn-secondary" disabled={isLoading}>
              Cancel
            </button>
            <button type="submit" className="flex-1 btn btn-primary" disabled={isLoading || rows.length === 0}>
              {isLoading ? 'Saving...' : 'Save All'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

function FieldControl({
  field,
  value,
  onChange,
  disabled = false,
}: {
  field: FormField
  value: any
  onChange: (v: any) => void
  disabled?: boolean
}) {
  const baseClasses =
    'w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500'

  if (field.type === 'textarea') {
    return (
      <div>
        <label className="block text-sm font-medium text-gray-700 mb-1">
          {field.label}
          {field.required && <span className="text-red-500">*</span>}
        </label>
        <textarea
          name={field.name}
          value={value ?? ''}
          onChange={(e) => onChange(e.target.value)}
          placeholder={field.placeholder}
          required={field.required}
          disabled={disabled}
          className={`${baseClasses} min-h-24 resize-none`}
        />
      </div>
    )
  }

  if (field.type === 'select') {
    return (
      <div>
        <label className="block text-sm font-medium text-gray-700 mb-1">
          {field.label}
          {field.required && <span className="text-red-500">*</span>}
        </label>
        <select
          name={field.name}
          value={value ?? ''}
          onChange={(e) => onChange(e.target.value)}
          required={field.required}
          disabled={disabled}
          className={baseClasses}
        >
          <option value="">Select {field.label}</option>
          {field.options?.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
      </div>
    )
  }

  if (field.type === 'multiselect') {
    return (
      <div>
        <label className="block text-sm font-medium text-gray-700 mb-1">
          {field.label}
          {field.required && <span className="text-red-500">*</span>}
        </label>
        <select
          name={field.name}
          multiple
          value={Array.isArray(value) ? value.map(String) : []}
          onChange={(e) => {
            const selected = Array.from(e.target.selectedOptions).map((o) => o.value)
            onChange(selected)
          }}
          required={field.required}
          disabled={disabled}
          className={baseClasses}
        >
          {field.options?.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
      </div>
    )
  }

  if (field.type === 'checkbox') {
    const inputId = `chk-${field.name}`
    return (
      <div className="flex items-center gap-2">
        <input
          id={inputId}
          type="checkbox"
          checked={Boolean(value)}
          onChange={(e) => onChange(e.target.checked)}
          disabled={disabled}
          className="w-4 h-4 border border-gray-300 rounded focus:ring-2 focus:ring-blue-500"
        />
        <label htmlFor={inputId} className="text-sm font-medium text-gray-700">{field.label}</label>
      </div>
    )
  }

  return (
    <div>
      <label className="block text-sm font-medium text-gray-700 mb-1">
        {field.label}
        {field.required && <span className="text-red-500">*</span>}
      </label>
      <input
        type={field.type}
        name={field.name}
        value={value ?? ''}
        onChange={(e) => onChange(e.target.value)}
        placeholder={field.placeholder}
        required={field.required}
        disabled={disabled}
        min={field.type === 'number' ? field.min : undefined}
        max={field.type === 'number' ? field.max : undefined}
        step={field.type === 'number' ? field.step : undefined}
        className={baseClasses}
      />
    </div>
  )
}
