import { FindingBadge } from '@/components/ui/status'
import type { FindingStatus } from '@/types'
import { words } from '@/utils/format'

const colours: Record<FindingStatus, string> = {
  PASS: 'var(--c-success)', FAIL: 'var(--c-danger)', NEEDS_REVIEW: 'var(--c-warning)', NOT_APPLICABLE: 'var(--c-line-strong)',
}
const order: FindingStatus[] = ['FAIL', 'NEEDS_REVIEW', 'PASS', 'NOT_APPLICABLE']

/** Share of each result. Every segment is also named and counted in the list below it. */
export function StatusBar({ counts, compact }: { counts: Record<string, number>; compact?: boolean }) {
  const shown = order.filter((s) => (counts[s] ?? 0) > 0 && s !== 'NOT_APPLICABLE')
  const total = shown.reduce((sum, s) => sum + (counts[s] ?? 0), 0)
  if (!total) return <span className="text-sm text-ink-soft">No results yet</span>
  const summary = shown.map((s) => `${words(s)}: ${counts[s]}`).join(', ')
  return (
    <div className={compact ? 'min-w-28' : ''}>
      <div className={`flex gap-0.5 overflow-hidden rounded-full ${compact ? 'h-2' : 'h-3'}`} role="img" aria-label={summary} title={summary}>
        {shown.map((s) => <div key={s} style={{ flexGrow: counts[s], background: colours[s] }} className="min-w-1" />)}
      </div>
      {!compact && (
        <ul className="mt-4 space-y-2.5">
          {shown.map((s) => (
            <li key={s} className="flex items-center justify-between text-sm">
              <FindingBadge status={s} />
              <span className="tabular-nums">
                <strong className="font-semibold">{counts[s]}</strong>
                <span className="ml-2 inline-block w-10 text-right text-ink-soft">{Math.round(((counts[s] ?? 0) / total) * 100)}%</span>
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
