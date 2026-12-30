import { Fan } from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router'
import { sourceLabel, sourceLink } from '@/components/evidence/value-card'
import { Card, CardHeader, Empty, Loaded, Notice } from '@/components/ui/page'
import { VerificationBadge } from '@/components/ui/status'
import { byProject } from '@/hooks/session'
import { LIVE_LARGE, useApi } from '@/services/api'
import type { Value } from '@/types'
import { cn } from '@/utils/cn'

function Cell({ values }: { values: Value[] }) {
  if (!values.length) return <span className="text-ink-soft">Not stated</span>
  return <ul className="space-y-1">{values.map((v) => (
    <li key={v.id}><Link to={sourceLink(v)} title={sourceLabel(v)} className="font-mono text-primary-text hover:underline">{v.display}</Link>{!['VERIFIED', 'HUMAN_CHECKED'].includes(v.verification) && <span className="ml-2"><VerificationBadge status={v.verification} /></span>}</li>
  ))}</ul>
}

export function EquipmentPage() {
  const { projectId } = useParams()
  const [params, setParams] = useSearchParams()
  const equipment = useApi('/api/v1/equipment', byProject(projectId), { refetchInterval: LIVE_LARGE })
  const conflicts = useApi('/api/v1/equipment/conflicts', byProject(projectId), { refetchInterval: LIVE_LARGE })
  return (
    <Loaded query={equipment}>{(items) => {
      if (!items.length) return <Card><Empty icon={Fan} title="No equipment yet">Equipment appears here once schedules and product data have been processed.</Empty></Card>
      const chosen = items.find((i) => i.tag === params.get('tag')) ?? items[0]
      if (!chosen) return null
      const labels = [...new Set([...chosen.required, ...chosen.submitted].map((v) => v.property_label))]
      return (
        <div className="space-y-5">
          {!!conflicts.data?.length && <Notice tone="warning">Requirement documents disagree: {conflicts.data.map((c) => `${c.equipment_tag} ${c.property_label.toLowerCase()} (${c.values.map((v) => v.display).join(', ')})`).join('; ')}. Confirm which source governs.</Notice>}
          <div className="grid gap-6 lg:grid-cols-[15rem_1fr]">
            <Card className="self-start p-2"><h2 className="sr-only">Equipment tags</h2><ul>{items.map((i) => (
              <li key={i.tag}><button type="button" aria-pressed={i.tag === chosen.tag} onClick={() => setParams({ tag: i.tag })} className={cn('flex w-full items-center justify-between rounded-lg px-3 py-2 text-left hover:bg-muted', i.tag === chosen.tag && 'bg-primary-soft')}><span className="font-mono text-sm font-medium">{i.tag}</span><span className="text-xs text-ink-soft">{[i.required.length && 'scheduled', i.submitted.length && 'submitted'].filter(Boolean).join(', ')}</span></button></li>
            ))}</ul></Card>
            <Card><CardHeader title={chosen.tag} description="Values in the latest revision of each document. Select a value to open its source." />
              <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Equipment values"><table className="w-full text-sm"><thead><tr className="border-b text-left text-xs text-ink-soft">{['Property', 'Scheduled', 'Submitted'].map((h) => <th key={h} scope="col" className="px-5 py-2.5 font-medium">{h}</th>)}</tr></thead>
                <tbody>{labels.map((l) => <tr key={l} className="border-b align-top last:border-0"><th scope="row" className="px-5 py-2.5 text-left font-normal">{l}</th><td className="px-5 py-2.5"><Cell values={chosen.required.filter((v) => v.property_label === l)} /></td><td className="px-5 py-2.5"><Cell values={chosen.submitted.filter((v) => v.property_label === l)} /></td></tr>)}</tbody></table></div>
            </Card>
          </div>
        </div>
      )
    }}</Loaded>
  )
}
