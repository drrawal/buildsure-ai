const day = new Intl.DateTimeFormat(undefined, { year: 'numeric', month: 'short', day: 'numeric' })
const dayUtc = new Intl.DateTimeFormat(undefined, { year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC' })
const moment = new Intl.DateTimeFormat(undefined, { year: 'numeric', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })
const relative = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' })

/** Calendar dates such as "2026-05-01" have no time zone, so they are never shifted. */
export function formatDate(value: string | null | undefined): string {
  if (!value) return '—'
  return /^\d{4}-\d{2}-\d{2}$/.test(value) ? dayUtc.format(new Date(`${value}T00:00:00Z`)) : day.format(new Date(value))
}

export const formatDateTime = (value: string) => moment.format(new Date(value))

export function timeAgo(value: string, now = Date.now()): string {
  const seconds = Math.round((new Date(value).getTime() - now) / 1000)
  for (const [unit, size] of [['day', 86400], ['hour', 3600], ['minute', 60]] as const) {
    if (Math.abs(seconds) >= size) return relative.format(Math.trunc(seconds / size), unit)
  }
  return 'just now'
}

/** "2m ago", for narrow lists. */
export function shortAgo(value: string, now = Date.now()): string {
  const seconds = Math.max(0, Math.round((now - new Date(value).getTime()) / 1000))
  for (const [unit, size] of [['d', 86400], ['h', 3600], ['m', 60]] as const) if (seconds >= size) return `${Math.trunc(seconds / size)}${unit} ago`
  return 'just now'
}

/** How a total changed: a percentage, or the plain number when it grew from zero. */
export function change(before: number, now: number): string {
  if (before === now) return 'No change'
  const text = before ? `${Math.round(((now - before) / before) * 100)}%` : `${now - before}`
  return now > before ? `+${text}` : text
}

export function fileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 ** 2) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / 1024 ** 2).toFixed(1)} MB`
}

/** "PENDING_HUMAN_REVIEW" becomes "Pending human review". */
export function words(value: string): string {
  const text = value.replaceAll('_', ' ').toLowerCase()
  return text.charAt(0).toUpperCase() + text.slice(1)
}

/** True when every word of the query appears somewhere in the text, in any order. */
export const hasWords = (text: string, query: string) =>
  query.toLowerCase().split(/\s+/).every((word) => text.toLowerCase().includes(word))

export const plural = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString()} ${n === 1 ? one : many}`

export const initials = (name: string) =>
  name.split(/\s+/).filter(Boolean).map((p) => p.charAt(0)).slice(0, 2).join('').toUpperCase()

/** Whole days from today to a calendar date; negative when it has passed. */
export function daysUntil(date: string, now = new Date()): number {
  return Math.round((Date.parse(`${date}T00:00:00Z`) - Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())) / 86_400_000)
}

export function dayLabel(date: string, now = new Date()): string {
  const days = daysUntil(date, now)
  if (days === 0) return 'Today'
  if (days < 0) return `${plural(-days, 'day')} late`
  return days === 1 ? 'Tomorrow' : `In ${plural(days, 'day')}`
}

/** The last day an approval still allows delivery: the date on site minus the lead time. */
export function approveBy(needed: string, weeks: string | number): string | null {
  if (!needed || Number.isNaN(Date.parse(needed))) return null
  return new Date(Date.parse(`${needed}T00:00:00Z`) - Number(weeks || 0) * 7 * 86_400_000).toISOString().slice(0, 10)
}
