import { useRef } from 'react'

export function PanelDivider({label, value, min, max, direction, resize}: {
  label: string
  value: number
  min: number
  max: number
  direction: 1 | -1
  resize: (width: number) => void
}) {
  const start = useRef<{x: number; width: number} | null>(null)
  const update = (width: number) => resize(Math.max(min, Math.min(max, width)))
  return <div className="panel-divider" role="separator" tabIndex={0}
    aria-label={label} aria-orientation="vertical" aria-valuemin={min} aria-valuemax={max} aria-valuenow={value}
    title={label + ' · Drag or use arrow keys'}
    onPointerDown={event => {
      if (event.button !== 0) return
      start.current = {x: event.clientX, width: value}
      event.currentTarget.setPointerCapture(event.pointerId)
    }}
    onPointerMove={event => {
      if (start.current) update(start.current.width + direction * (event.clientX - start.current.x))
    }}
    onLostPointerCapture={() => { start.current = null }}
    onKeyDown={event => {
      const offset = event.key === 'ArrowLeft' ? -12 : event.key === 'ArrowRight' ? 12 : 0
      if (!offset) return
      event.preventDefault()
      event.stopPropagation()
      update(value + direction * offset)
    }}/>
}
