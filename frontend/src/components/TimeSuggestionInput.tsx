import { useMemo, useState } from 'react'

const buildTimeSuggestions = () => {
  // 07:00 to 21:00 inclusive, every 30 minutes
  const start = 7 * 60
  const end = 21 * 60
  const out: string[] = []
  for (let t = start; t <= end; t += 30) {
    const hh = String(Math.floor(t / 60)).padStart(2, '0')
    const mm = String(t % 60).padStart(2, '0')
    out.push(`${hh}:${mm}`)
  }
  return out
}

const DEFAULT_SUGGESTIONS = buildTimeSuggestions()

export default function TimeSuggestionInput({
  value,
  onChange,
  placeholder,
  disabled = false,
  suggestions = DEFAULT_SUGGESTIONS,
}: {
  value: string
  onChange: (v: string) => void
  placeholder?: string
  disabled?: boolean
  suggestions?: string[]
}) {
  const [open, setOpen] = useState(false)

  const orderedSuggestions = useMemo(() => {
    const q = String(value || '').trim().replace(/\s+/g, '')
    if (!q) return suggestions

    const matches = suggestions.filter((t) => t.startsWith(q))
    if (matches.length === 0) return suggestions

    const matchSet = new Set(matches)
    const rest = suggestions.filter((t) => !matchSet.has(t))
    return matches.concat(rest)
  }, [value, suggestions])

  const normalizedValue = String(value || '').trim().replace(/\s+/g, '')

  const select = (v: string) => {
    onChange(v)
    setOpen(false)
  }

  return (
    <div className="relative">
      <input
        type="text"
        value={value}
        disabled={disabled}
        onChange={(e) => {
          onChange(e.target.value)
          setOpen(true)
        }}
        onFocus={() => {
          if (!disabled) setOpen(true)
        }}
        onBlur={() => {
          window.setTimeout(() => setOpen(false), 120)
        }}
        placeholder={placeholder}
        autoComplete="off"
        className={
          disabled
            ? 'w-full px-3 py-2 border border-gray-300 rounded-lg bg-gray-100 text-gray-600'
            : 'w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500'
        }
      />

      {open && !disabled ? (
        <div className="absolute left-0 right-0 mt-1 bg-white border border-gray-200 rounded-lg shadow-lg max-h-48 overflow-y-auto z-10">
          {orderedSuggestions.length === 0 ? (
            <div className="px-3 py-2 text-sm text-gray-500">No suggestions</div>
          ) : (
            orderedSuggestions.map((t) => {
              const isMatch = normalizedValue ? t.startsWith(normalizedValue) : false
              return (
                <button
                  key={t}
                  type="button"
                  onMouseDown={(e) => {
                    e.preventDefault()
                    select(t)
                  }}
                  className={
                    isMatch
                      ? 'w-full text-left px-3 py-2 text-sm text-gray-900 bg-blue-50 hover:bg-blue-100'
                      : 'w-full text-left px-3 py-2 text-sm text-gray-800 hover:bg-gray-50'
                  }
                >
                  {t}
                </button>
              )
            })
          )}
        </div>
      ) : null}
    </div>
  )
}
