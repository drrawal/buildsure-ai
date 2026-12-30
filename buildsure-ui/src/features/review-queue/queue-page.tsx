import { createColumnHelper } from '@tanstack/react-table'
import { BookmarkPlus, ListChecks, X } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { Page } from '@/app/layouts/app-shell'
import { DataTable } from '@/components/tables/data-table'
import { Button } from '@/components/ui/button'
import { Field, Input, Select } from '@/components/ui/field'
import { Dialog } from '@/components/ui/overlay'
import { Badge, Card, Empty, Loaded, PageHeader, Person } from '@/components/ui/page'
import { FindingBadge, PriorityBadge } from '@/components/ui/status'
import { byProject, useMe, useProjectId } from '@/hooks/session'
import { api, unwrap, useAction, useApi } from '@/services/api'
import type { QueueItem } from '@/types'
import { cn } from '@/utils/cn'
import { formatDate, plural } from '@/utils/format'

export const issues: Record<string, string> = { FAILED: 'Failed', MISSING: 'Missing evidence', CONFLICT: 'Conflicting requirements', UNVERIFIED: 'Not verified', MATCH: 'Equipment match', JUDGEMENT: 'Needs judgement' }

export function matchesFilters(q: QueueItem, f: Record<string, string>, me: string | undefined): boolean {
  if (f.issue && q.finding.issue !== f.issue) return false
  if (f.reviewer === 'me' && q.reviewer?.id !== me) return false
  if (f.reviewer === 'none' && q.reviewer) return false
  if (f.reviewer && !['me', 'none'].includes(f.reviewer) && q.reviewer?.id !== f.reviewer) return false
  if (f.when === 'overdue' && !q.overdue) return false
  if (f.priority && q.priority !== f.priority) return false
  if (f.decision === 'open' && q.finding.decision) return false
  if (f.decision && f.decision !== 'open' && q.finding.decision?.action !== f.decision) return false
  return true
}

/** One row for each unit that waits for the same match, because one answer settles all of them. */
export function groupMatches(queue: QueueItem[]): (QueueItem & { waiting?: number })[] {
  const key = (q: QueueItem) => (q.finding.issue === 'MATCH' ? `${q.submittal_id} ${q.finding.equipment_tag}` : q.finding.id)
  const groups = new Map<string, QueueItem[]>()
  for (const q of queue) groups.set(key(q), [...(groups.get(key(q)) ?? []), q])
  return [...groups.values()].flatMap(([first, ...rest]) => (!first ? [] : first.finding.issue !== 'MATCH' ? [first] : [{
    ...first, waiting: rest.length + 1,
    finding: { ...first.finding, property_label: 'Confirm the equipment match', reason: `${plural(rest.length + 1, 'check')} waiting for this answer.` },
  }]))
}

const link = (q: QueueItem) => `/submittals/${q.submittal_id}/review?finding=${q.finding.id}`
const col = createColumnHelper<QueueItem>()
const columns = [
  col.accessor((q) => `${q.finding.equipment_tag ?? ''} ${q.finding.property_label} ${q.finding.reason}`, { id: 'finding', header: 'Finding', cell: ({ row: { original: q } }) => <Link to={link(q)} className="block max-w-md min-w-64"><span className="font-medium hover:underline">{q.finding.equipment_tag ? `${q.finding.equipment_tag}, ` : ''}{q.finding.property_label}</span><span className="block text-xs text-ink-soft">{q.finding.reason}</span></Link> }),
  col.accessor((q) => q.finding.status, { id: 'status', header: 'Result', cell: (c) => <FindingBadge status={c.getValue()} /> }),
  col.accessor((q) => issues[q.finding.issue] ?? '', { id: 'issue', header: 'Reason', cell: (c) => <span className="whitespace-nowrap">{c.getValue()}</span> }),
  col.accessor((q) => `${q.submittal_number} ${q.project_name}`, { id: 'submittal', header: 'Submittal', cell: ({ row: { original: q } }) => <span className="whitespace-nowrap"><span className="font-mono text-xs">{q.submittal_number}</span><span className="block text-xs text-ink-soft">{q.project_name}</span></span> }),
  col.accessor((q) => q.reviewer?.name ?? '', { id: 'reviewer', header: 'Reviewer', cell: ({ row }) => <Person user={row.original.reviewer} /> }),
  col.accessor((q) => q.due_date ?? '9999', { id: 'due', header: 'Due', cell: ({ row: { original: q } }) => <span className="whitespace-nowrap">{formatDate(q.due_date)}{q.overdue && <Badge tone="danger" className="ml-2">Overdue</Badge>}</span> }),
  col.accessor((q) => ({ HIGH: 0, NORMAL: 1, LOW: 2 })[q.priority], { id: 'priority', header: 'Priority', cell: ({ row }) => <PriorityBadge priority={row.original.priority} /> }),
]

const presets: { label: string; filters: Record<string, string> }[] = [
  { label: 'All', filters: {} }, { label: 'Assigned to me', filters: { reviewer: 'me' } }, { label: 'Failed', filters: { issue: 'FAILED' } }, { label: 'Missing evidence', filters: { issue: 'MISSING' } },
  { label: 'Conflicting requirements', filters: { issue: 'CONFLICT' } }, { label: 'Overdue', filters: { when: 'overdue' } }, { label: 'High priority', filters: { priority: 'HIGH' } },
]
const same = (a: Record<string, string>, b: Record<string, string>) => JSON.stringify(Object.entries(a).sort()) === JSON.stringify(Object.entries(b).sort())

export function QueuePage() {
  const projectId = useProjectId()
  const me = useMe()
  const navigate = useNavigate()
  const queue = useApi('/api/v1/reviews', byProject(projectId))
  const saved = useApi('/api/v1/saved-filters', { params: { query: { scope: 'REVIEW_QUEUE' } } })
  const [params, setParams] = useSearchParams()
  const filters = Object.fromEntries(params)
  const [naming, setNaming] = useState(false)
  const [name, setName] = useState('')
  const set = (key: string, value: string) => setParams(value ? { ...filters, [key]: value } : Object.fromEntries(Object.entries(filters).filter(([k]) => k !== key)))
  const create = useAction(() => unwrap(api.POST('/api/v1/saved-filters', { body: { scope: 'REVIEW_QUEUE', name: name.trim(), filters } })), { success: 'Filter saved', onSuccess: () => { setNaming(false); setName('') } })
  const remove = useAction((id: string) => unwrap(api.DELETE('/api/v1/saved-filters/{filter_id}', { params: { path: { filter_id: id } } })))
  const chip = (on: boolean) => cn('rounded-full border px-3 py-1 text-xs font-medium whitespace-nowrap', on ? 'border-primary bg-primary-soft text-primary-text' : 'bg-surface text-ink-soft hover:bg-muted')
  const isPreset = presets.some((p) => same(p.filters, filters)) || saved.data?.some((s) => same(s.filters, filters))
  return (
    <Page>
      <PageHeader title="Review queue" description="Failed and uncertain findings that nobody has accepted or rejected yet." actions={!isPreset && <Button variant="secondary" onClick={() => setNaming(true)}><BookmarkPlus />Save this filter</Button>} />
      <div className="mb-4 flex flex-wrap gap-1.5" role="group" aria-label="Quick filters">
        {presets.map((p) => <button key={p.label} type="button" aria-pressed={same(p.filters, filters)} className={chip(same(p.filters, filters))} onClick={() => setParams(p.filters)}>{p.label}</button>)}
        {saved.data?.map((s) => <span key={s.id} className={cn(chip(same(s.filters, filters)), 'inline-flex items-center gap-1.5')}><button type="button" aria-pressed={same(s.filters, filters)} onClick={() => setParams(s.filters)}>{s.name}</button><button type="button" aria-label={`Delete saved filter ${s.name}`} onClick={() => remove.mutate(s.id)}><X className="size-3" /></button></span>)}
      </div>
      <Card><Loaded query={queue}>{(all) => {
        const reviewers = [...new Map(all.flatMap((q) => (q.reviewer ? [[q.reviewer.id, q.reviewer.name] as const] : [])))]
        return <DataTable label="Review queue" data={groupMatches(all.filter((q) => matchesFilters(q, filters, me.data?.id)))} columns={columns as never} rowId={(q) => q.finding.id} searchLabel="Search findings" onRowClick={(q) => void navigate(link(q))}
          filters={<>
            <Select aria-label="Reason" className="w-auto" value={filters.issue ?? ''} onChange={(e) => set('issue', e.target.value)}><option value="">Any reason</option>{Object.entries(issues).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>
            <Select aria-label="Reviewer" className="w-auto" value={filters.reviewer ?? ''} onChange={(e) => set('reviewer', e.target.value)}><option value="">Any reviewer</option><option value="me">Assigned to me</option><option value="none">Unassigned</option>{reviewers.map(([id, n]) => <option key={id} value={id}>{n}</option>)}</Select>
            <Select aria-label="Decision" className="w-auto" value={filters.decision ?? ''} onChange={(e) => set('decision', e.target.value)}><option value="">Any decision state</option><option value="open">No decision yet</option><option value="CLARIFY">Clarification requested</option><option value="DEFER">Deferred</option></Select>
          </>}
          empty={<Empty icon={ListChecks} title={all.length ? 'No findings match these filters' : 'The queue is empty'}>{all.length ? 'Choose another filter above.' : 'New findings appear here after a submittal is reviewed.'}</Empty>} />
      }}</Loaded></Card>
      {naming && <Dialog open onClose={() => setNaming(false)} title="Save filter" footer={<><Button variant="secondary" onClick={() => setNaming(false)}>Cancel</Button><Button disabled={!name.trim()} busy={create.isPending} onClick={() => create.mutate(undefined)}>Save</Button></>}><Field label="Name">{(f) => <Input {...f} autoFocus maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />}</Field></Dialog>}
    </Page>
  )
}
