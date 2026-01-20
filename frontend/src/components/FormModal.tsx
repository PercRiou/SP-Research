import type { FormEvent } from 'react'
import { X } from 'lucide-react'

export interface FormField {
  name: string
  label: string
  type: 'text' | 'email' | 'number' | 'select' | 'multiselect' | 'checkbox' | 'textarea'
  placeholder?: string
  required?: boolean
  disabled?: boolean
  options?: { value: string | number; label: string }[]
  defaultValue?: any
  min?: number
  max?: number
  step?: number
}

interface FormModalProps {
  title: string
  isOpen: boolean
  fields: FormField[]
  values: Record<string, any>
  onClose: () => void
  onSubmit: (values: Record<string, any>) => void
  isLoading?: boolean
  error?: string
  onValueChange: (name: string, value: any) => void
}

export default function FormModal({
  title,
  isOpen,
  fields,
  values,
  onClose,
  onSubmit,
  isLoading = false,
  error,
  onValueChange,
}: FormModalProps) {
  if (!isOpen) return null

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault()
    onSubmit(values)
  }

  return (
    <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
      <div className="bg-white rounded-lg shadow-lg w-full max-w-md max-h-[90vh] overflow-y-auto">
        {/* Header */}
        <div className="flex items-center justify-between p-6 border-b border-gray-200 sticky top-0 bg-white">
          <h2 className="text-xl font-bold text-gray-900">{title}</h2>
          <button
            onClick={onClose}
            className="p-1 hover:bg-gray-100 rounded-lg transition"
          >
            <X size={24} className="text-gray-500" />
          </button>
        </div>
        {/* Content */}
        <form onSubmit={handleSubmit} className="p-6 space-y-4">
          {error && (
            <div className="p-3 bg-red-50 border border-red-200 text-red-700 rounded-lg text-sm">{error}</div>
          )}

          {fields.map((field) => (
            <FormField
              key={field.name}
              field={field}
              value={values[field.name] ?? field.defaultValue ?? ''}
              onChange={(value) => onValueChange(field.name, value)}
            />
          ))}

          {/* Buttons */}
          <div className="flex gap-3 mt-6 pt-4 border-t border-gray-200">
            <button
              type="button"
              onClick={onClose}
              className="flex-1 btn btn-secondary"
              disabled={isLoading}
            >
              Cancel
            </button>
            <button
              type="submit"
              className="flex-1 btn btn-primary"
              disabled={isLoading}
            >
              {isLoading ? 'Saving...' : 'Save'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

interface FormFieldProps {
  field: FormField
  value: any
  onChange: (value: any) => void
}

function FormField({ field, value, onChange }: FormFieldProps) {
  const baseClasses =
    'w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500'

  return (
    <div>
      <label className="block text-sm font-medium text-gray-700 mb-1">
        {field.label}
        {field.required && <span className="text-red-500">*</span>}
      </label>

      {field.type === 'textarea' ? (
        <textarea
          name={field.name}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={field.placeholder}
          required={field.required}
          disabled={field.disabled}
          className={`${baseClasses} min-h-24 resize-none`}
        />
      ) : field.type === 'select' ? (
        <select
          name={field.name}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          required={field.required}
          disabled={field.disabled}
          className={baseClasses}
        >
          <option value="">Select {field.label}</option>
          {field.options?.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
      ) : field.type === 'multiselect' ? (
        <select
          name={field.name}
          multiple
          value={Array.isArray(value) ? value.map(String) : []}
          onChange={(e) => {
            const selected = Array.from(e.target.selectedOptions).map((o) => o.value)
            onChange(selected)
          }}
          required={field.required}
          disabled={field.disabled}
          className={baseClasses}
        >
          {field.options?.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
      ) : field.type === 'checkbox' ? (
        <input
          type="checkbox"
          name={field.name}
          checked={value}
          onChange={(e) => onChange(e.target.checked)}
          disabled={field.disabled}
          className="w-4 h-4 border border-gray-300 rounded focus:ring-2 focus:ring-blue-500"
        />
      ) : (
        <input
          type={field.type}
          name={field.name}
          value={value}
          onChange={(e) => {
            if (field.type !== 'number') {
              onChange(e.target.value)
              return
            }

            if (e.target.value === '') {
              onChange('')
              return
            }

            const parsed = Number(e.target.value)
            if (!Number.isFinite(parsed)) {
              onChange(e.target.value)
              return
            }

            const min = typeof field.min === 'number' ? field.min : undefined
            onChange(typeof min === 'number' ? Math.max(min, parsed) : parsed)
          }}
          placeholder={field.placeholder}
          required={field.required}
          disabled={field.disabled}
          min={field.type === 'number' ? field.min : undefined}
          max={field.type === 'number' ? field.max : undefined}
          step={field.type === 'number' ? field.step : undefined}
          className={baseClasses}
        />
      )}
    </div>
  )
}
