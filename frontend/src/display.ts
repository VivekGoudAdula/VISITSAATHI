import type { Visit } from './api'

export const pretty = (word: string) => word.replaceAll('_', ' ').replace(/^./, c => c.toUpperCase())
export const visitCode = (id: number) => 'VS-' + String(id).padStart(3, '0')
export function timeRange(value: string) {
  const hour = Number(value.slice(0, 2))
  const start = hour % 12 || 12
  const end = (hour + 2) % 12 || 12
  const suffix = hour + 2 < 12 ? 'AM' : 'PM'
  return start + (hour < 12 && suffix === 'PM' ? ' AM' : '') + ' – ' + end + ' ' + suffix
}

export function dayLabel(value?: string) {
  if (!value) return 'Visit date'
  const date = new Date(value + 'T00:00:00Z')
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Kolkata', year: 'numeric', month: '2-digit', day: '2-digit',
  }).formatToParts(new Date())
  const get = (type: string) => Number(parts.find(p => p.type === type)?.value)
  const tomorrow = Date.UTC(get('year'), get('month') - 1, get('day') + 1)
  const label = date.toLocaleDateString('en-GB', {
    weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC',
  })
  return (date.getTime() === tomorrow ? 'Tomorrow, ' : '') + label
}

export function status(visit: Visit) {
  if (visit.active) return 'In progress'
  const labels: Record<string, string> = {
    scheduled: 'Confirmed', needs_review: 'Needs review', opt_out: 'Opted out',
  }
  return labels[visit.status] ?? pretty(visit.status)
}

export const canStart = (v: Visit) => !v.do_not_call && (
  v.active || ['pending', 'no_answer', 'confirmed', 'reschedule'].includes(v.status)
)
