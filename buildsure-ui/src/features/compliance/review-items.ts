import type { Finding } from '@/types'

/** One thing to work on: a finding, or a unit whose match must be confirmed before its findings mean anything. */
export interface ReviewItem { finding: Finding; match: Finding[] | null }

const unsettled = (f: Finding) => f.status === 'FAIL' || f.status === 'NEEDS_REVIEW'
/** Settled means accepted or rejected, the same rule the server uses before an official decision. */
export const isOpen = (f: Finding) => unsettled(f) && !['ACCEPT', 'REJECT'].includes(f.decision?.action ?? '')

export function progress(findings: Finding[]) {
  const total = findings.filter(unsettled).length
  return { total, done: total - findings.filter(isOpen).length }
}

/** Shows one item instead of a dozen for each unit that waits for the same match, unless that unit is expanded. */
export function toItems(findings: Finding[], expanded: ReadonlySet<string>): ReviewItem[] {
  const seen = new Set<string>()
  const items: ReviewItem[] = []
  for (const finding of findings) {
    const tag = finding.equipment_tag
    if (finding.issue !== 'MATCH' || !tag || expanded.has(tag)) items.push({ finding, match: null })
    else if (!seen.has(tag)) {
      seen.add(tag)
      items.push({ finding, match: findings.filter((f) => f.issue === 'MATCH' && f.equipment_tag === tag) })
    }
  }
  return items
}

/** The next item nobody has touched, starting after the current one and going round once. */
export function nextUndecided(items: ReviewItem[], currentId: string | undefined): ReviewItem | undefined {
  const at = items.findIndex((i) => i.finding.id === currentId)
  return [...items.slice(at + 1), ...items.slice(0, Math.max(at, 0))].find((i) => isOpen(i.finding) && !i.finding.decision)
}
