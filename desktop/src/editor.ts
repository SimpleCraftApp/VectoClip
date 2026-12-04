export type Cut = {
  id: string
  start_s: number
  end_s: number
  category: string
  relevance?: number
  selected?: boolean
  name?: string
  decision?: 'useful' | 'irrelevant' | 'missed'
  notes?: string
  deleted?: boolean
  origin_id?: string
}
export type EditState = { edits: Cut[]; order: string[]; inPoint: number | null; outPoint: number | null }
export type History = { past: EditState[]; present: EditState; future: EditState[] }
export const blank = (): EditState => ({ edits: [], order: [], inPoint: null, outPoint: null })
export const historyOf = (present: EditState): History => ({ past: [], present, future: [] })
export function record(history: History, value: EditState): History {
  return { past: [...history.past.slice(-79), history.present], present: value, future: [] }
}
export function undo(history: History): History {
  const previous = history.past.at(-1)
  return previous ? { past: history.past.slice(0, -1), present: previous, future: [history.present, ...history.future] } : history
}
export function redo(history: History): History {
  const next = history.future[0]
  return next ? { past: [...history.past, history.present], present: next, future: history.future.slice(1) } : history
}
export const time = (seconds: number) => Math.round(seconds * 1_000_000) / 1_000_000
export const length = (clip: Cut) => clip.end_s - clip.start_s
export function validRange(start: number, end: number, duration: number) {
  return Number.isFinite(start) && Number.isFinite(end) && start >= 0 && time(end) > time(start) && time(end) <= time(duration)
}
export function update(edits: Cut[], cut: Cut, patch: Partial<Cut> = {}): Cut[] {
  const next = { ...cut, ...patch }
  return edits.some(item => item.id === cut.id)
    ? edits.map(item => item.id === cut.id ? next : item)
    : [...edits, next]
}
export function split(cut: Cut, point: number, id: string): [Cut, Cut] | null {
  const at = time(point)
  if (at <= cut.start_s || at >= cut.end_s || !Number.isFinite(at)) return null
  return [{ ...cut, end_s: at }, { ...cut, id, start_s: at, origin_id: cut.origin_id || cut.id,
    name: cut.name ? `${cut.name} (part 2)` : undefined, decision: undefined, notes: undefined }]
}
export function merge(cuts: Cut[], id: string): Cut | null {
  const ordered = [...cuts].sort((a, b) => a.start_s - b.start_s)
  if (ordered.length < 2 || ordered.some(c => c.category !== ordered[0].category)) return null
  let end = ordered[0].end_s
  for (const cut of ordered.slice(1)) {
    if (cut.start_s >= end) return null
    end = Math.max(end, cut.end_s)
  }
  return { id, start_s: ordered[0].start_s, end_s: end, category: ordered[0].category, selected: true, name: 'Merged clip' }
}
export const duplicate = (a: Cut, b: Cut) => {
  const intersection = Math.max(0, Math.min(a.end_s, b.end_s) - Math.max(a.start_s, b.start_s))
  return a.id !== b.id && a.category === b.category && intersection / Math.max(length(a), length(b)) >= .8
}
export function arrange(clips: Cut[], order: string[]) {
  const byId = new Map(clips.map(clip => [clip.id, clip]))
  const result: Cut[] = []
  for (const id of order) {
    const clip = byId.get(id)
    if (clip) { result.push(clip); byId.delete(id) }
  }
  return [...result, ...byId.values()]
}
export function move(order: string[], from: string, to: string) {
  const index = order.indexOf(to)
  if (!order.includes(from) || index < 0 || from === to) return order
  const revised = order.filter(id => id !== from)
  revised.splice(index, 0, from)
  return revised
}
export function ticks(start: number, end: number, pixelsPerSecond: number) {
  if (!(pixelsPerSecond > 0) || end <= start) return []
  const floor = 72 / pixelsPerSecond
  const power = 10 ** Math.floor(Math.log10(floor))
  const step = ([1, 2, 5, 10].find(n => n * power >= floor) || 10) * power
  const first = Math.ceil(start / step)
  return Array.from({ length: Math.min(100, Math.max(0, Math.floor(end / step) - first + 1)) },
    (_, i) => time((first + i) * step))
}
export type Clock = { proxy_first_s: number; source_first_s: number; scale: number }
export const sourceToMedia = (value: number, offset: number, clock?: Clock) =>
  clock ? clock.proxy_first_s + (value - clock.source_first_s) / clock.scale : value + offset
export const mediaToSource = (value: number, offset: number, clock?: Clock) =>
  clock ? clock.source_first_s + (value - clock.proxy_first_s) * clock.scale : value - offset
export function stamp(value: number) {
  const cs = Math.max(0, Math.round((Number.isFinite(value) ? value : 0) * 100))
  const seconds = (cs % 6000 / 100).toFixed(2).padStart(5, '0')
  const minutes = Math.floor(cs / 6000)
  return minutes < 60 ? `${minutes}:${seconds}` : `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, '0')}:${seconds}`
}
