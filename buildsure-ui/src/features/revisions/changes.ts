import type { PageChange } from '@/types'

export const groups = { VALUE: 'Equipment values', TEXT: 'Text and dimensions', DRAWING: 'Lines and symbols', MOVED: 'Moved, text unchanged' } as const
export const tones = { ADDED: 'success', REMOVED: 'danger', CHANGED: 'info', MOVED: 'neutral' } as const

/** What the list shows for one change. */
export function changeText(c: PageChange): string {
  if (c.group === 'DRAWING') return { ADDED: 'New lines or symbols', REMOVED: 'Lines or symbols removed', CHANGED: 'Lines or symbols changed', MOVED: 'Lines or symbols moved' }[c.kind]
  return c.kind === 'CHANGED' ? `${c.old_text} → ${c.new_text}` : c.new_text || c.old_text
}

/** Moved text needs no check of its own, so it does not count. */
export const toCheck = (changes: PageChange[]) => changes.filter((c) => c.group !== 'MOVED')

export function checkProgress(changes: PageChange[]) {
  const all = toCheck(changes)
  return { done: all.filter((c) => c.check).length, total: all.length, followUp: all.filter((c) => c.check?.verdict === 'FOLLOW_UP').length, rejected: all.filter((c) => c.check?.verdict === 'REJECTED').length }
}

/** The next change nobody has checked, after the current one, starting again from the top. */
export function nextUnchecked(changes: PageChange[], current: string | null): string | null {
  const all = toCheck(changes)
  const start = all.findIndex((c) => c.key === current) + 1
  return [...all.slice(start), ...all.slice(0, start)].find((c) => !c.check && c.key !== current)?.key ?? null
}

export type CheckState = 'OPEN' | 'OK' | 'REJECTED' | 'FOLLOW_UP'
export const stateOf = (c: PageChange): CheckState => c.check?.verdict ?? 'OPEN'

/** How many changes were accepted, rejected or set aside. */
export function tally(changes: PageChange[]) {
  const count = (state: CheckState) => toCheck(changes).filter((c) => stateOf(c) === state).length
  return { OK: count('OK'), REJECTED: count('REJECTED'), FOLLOW_UP: count('FOLLOW_UP') }
}
