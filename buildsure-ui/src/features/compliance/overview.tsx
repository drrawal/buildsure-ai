import { UserCheck } from 'lucide-react'
import { findingStyle } from '@/components/ui/status'
import type { Finding, FindingStatus } from '@/types'
import { cn } from '@/utils/cn'
import { words } from '@/utils/format'
import { actionLabels } from './decision-panel'

const tone: Record<FindingStatus, string> = {
  PASS: 'text-success-text', FAIL: 'bg-danger-soft text-danger-text', NEEDS_REVIEW: 'bg-warning-soft text-warning-text', NOT_APPLICABLE: 'text-ink-soft',
}

/** Every check for every unit on one screen, so a pattern such as one wrong voltage on all units is easy to see. */
export function Overview({ findings, onOpen }: { findings: Finding[]; onOpen: (id: string) => void }) {
  const units = [...new Set(findings.map((f) => f.equipment_tag))].sort((a, b) => Number(a === null) - Number(b === null) || (a ?? '').localeCompare(b ?? '', undefined, { numeric: true }))
  const checks = [...new Set(findings.map((f) => f.property_label))]
  return (
    <div className="min-h-0 flex-1 overflow-auto p-4 sm:p-6" role="region" aria-label="Overview" tabIndex={0}>
      <div className="w-fit min-w-full overflow-hidden rounded-xl border bg-surface">
        <table className="w-full border-collapse text-sm">
          <caption className="sr-only">Result of each check for each unit</caption>
          <thead><tr className="border-b bg-muted"><th scope="col" className="sticky left-0 bg-muted px-4 py-2.5 text-left font-medium">Check</th>{units.map((u) => <th key={u ?? 'all'} scope="col" className="px-2 py-2.5 text-center font-mono text-xs font-semibold whitespace-nowrap">{u ?? 'Whole submittal'}</th>)}</tr></thead>
          <tbody className="divide-y">{checks.map((check) => (
            <tr key={check}>
              <th scope="row" className="sticky left-0 bg-surface px-4 py-1 text-left font-normal sm:whitespace-nowrap">{check}</th>
              {units.map((unit) => <td key={unit ?? 'all'} className="px-1.5 py-1"><span className="flex justify-center gap-1">{findings.filter((f) => f.equipment_tag === unit && f.property_label === check).map((f) => {
                const [, Icon] = findingStyle[f.status]
                const label = `${unit ?? 'Whole submittal'}, ${check}: ${words(f.status)}${f.decision ? `, ${actionLabels[f.decision.action].toLowerCase()}` : ''}`
                return <button key={f.id} type="button" title={label} aria-label={label} onClick={() => onOpen(f.id)} className={cn('inline-flex h-8 min-w-12 items-center justify-center gap-1 rounded-md hover:ring-2 hover:ring-primary', tone[f.status])}><Icon className="size-[18px]" aria-hidden />{f.decision && <UserCheck className="size-3.5" aria-hidden />}</button>
              })}</span></td>)}
            </tr>
          ))}</tbody>
        </table>
      </div>
      <ul className="mt-4 flex flex-wrap gap-x-5 gap-y-2 text-xs text-ink-soft">
        {(['FAIL', 'NEEDS_REVIEW', 'PASS', 'NOT_APPLICABLE'] as const).map((s) => { const [, Icon] = findingStyle[s]; return <li key={s} className="flex items-center gap-1.5"><Icon className="size-4" aria-hidden />{words(s)}</li> })}
        <li className="flex items-center gap-1.5"><UserCheck className="size-4" aria-hidden />A reviewer decided</li>
      </ul>
    </div>
  )
}
