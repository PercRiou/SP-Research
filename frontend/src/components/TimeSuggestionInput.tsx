import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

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
  const rootRef = useRef<HTMLDivElement | null>(null)
  const inputRef = useRef<HTMLInputElement | null>(null)
  const dropdownRef = useRef<HTMLDivElement | null>(null)
  const pointerDownInside = useRef(false)

  const [dropdownStyle, setDropdownStyle] = useState<React.CSSProperties | null>(null)

  const updateDropdownPosition = () => {
    const input = inputRef.current
    if (!input) return

    const rect = input.getBoundingClientRect()
    const viewportW = window.innerWidth
    const viewportH = window.innerHeight

    const gap = 4 // matches mt-1
    const maxHeight = 192 // max-h-48

    const spaceBelow = viewportH - rect.bottom
    const spaceAbove = rect.top
    const openUp = spaceBelow < maxHeight + gap && spaceAbove > spaceBelow

    const width = rect.width
    const left = Math.min(Math.max(8, rect.left), Math.max(8, viewportW - 8 - width))
    const top = openUp
      ? Math.max(8, rect.top - gap - maxHeight)
      : Math.min(Math.max(8, viewportH - 8 - maxHeight), rect.bottom + gap)

    setDropdownStyle({
      position: 'fixed',
      left,
      top,
      width,
      zIndex: 60,
    })
  }

  useEffect(() => {
    if (!open) return

    updateDropdownPosition()

    const onDocMouseDown = (e: MouseEvent) => {
      const root = rootRef.current
      const dropdown = dropdownRef.current
      if (root && root.contains(e.target as Node)) return
      if (dropdown && dropdown.contains(e.target as Node)) return
      setOpen(false)
    }

    const onDocTouchStart = (e: TouchEvent) => {
      const root = rootRef.current
      const dropdown = dropdownRef.current
      if (root && root.contains(e.target as Node)) return
      if (dropdown && dropdown.contains(e.target as Node)) return
      setOpen(false)
    }

    const onDocKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }

    const onDocPointerUp = () => {
      pointerDownInside.current = false
    }

    const onDocScroll = () => {
      updateDropdownPosition()
    }

    const onWindowResize = () => {
      updateDropdownPosition()
    }

    document.addEventListener('mousedown', onDocMouseDown, true)
    document.addEventListener('touchstart', onDocTouchStart, true)
    document.addEventListener('keydown', onDocKeyDown)
    document.addEventListener('mouseup', onDocPointerUp, true)
    document.addEventListener('touchend', onDocPointerUp, true)
    document.addEventListener('scroll', onDocScroll, true)
    window.addEventListener('resize', onWindowResize)

    return () => {
      document.removeEventListener('mousedown', onDocMouseDown, true)
      document.removeEventListener('touchstart', onDocTouchStart, true)
      document.removeEventListener('keydown', onDocKeyDown)
      document.removeEventListener('mouseup', onDocPointerUp, true)
      document.removeEventListener('touchend', onDocPointerUp, true)
      document.removeEventListener('scroll', onDocScroll, true)
      window.removeEventListener('resize', onWindowResize)
    }
  }, [open])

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

  useEffect(() => {
    if (!open) return
    updateDropdownPosition()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, value])

  return (
    <div
      ref={rootRef}
      className="relative"
      onMouseDownCapture={() => {
        pointerDownInside.current = true
      }}
      onTouchStartCapture={() => {
        pointerDownInside.current = true
      }}
    >
      <input
        ref={inputRef}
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
        onBlur={(e) => {
          // Don't close when interacting with the dropdown itself (e.g., dragging its scrollbar).
          // Close when focus moves somewhere else via keyboard/tab.
          const next = e.relatedTarget as Node | null
          if (next && (rootRef.current?.contains(next) || dropdownRef.current?.contains(next))) return
          window.setTimeout(() => {
            if (pointerDownInside.current) return
            setOpen(false)
          }, 0)
        }}
        placeholder={placeholder}
        autoComplete="off"
        className={
          disabled
            ? 'w-full px-3 py-2 border border-gray-300 rounded-lg bg-gray-100 text-gray-600'
            : 'w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500'
        }
      />

      {open && !disabled && dropdownStyle
        ? createPortal(
            <div
              ref={dropdownRef}
              style={dropdownStyle}
              className="bg-white border border-gray-200 rounded-lg shadow-lg max-h-48 overflow-y-auto overscroll-contain"
              onMouseDownCapture={() => {
                pointerDownInside.current = true
              }}
              onTouchStartCapture={() => {
                pointerDownInside.current = true
              }}
            >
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
            </div>,
            document.body
          )
        : null}
    </div>
  )
}
