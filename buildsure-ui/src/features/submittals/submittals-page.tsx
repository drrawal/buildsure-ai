import { createColumnHelper } from '@tanstack/react-table'
import { FileStack, FilePlus2, Truck, X } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { Page } from '@/app/layouts/app-shell'
import { StatusBar } from '@/components/charts/status-bar'
import { DataTable } from '@/components/tables/data-table'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/field'
import { Badge, Card, Empty, Loaded, PageHeader, Person } from '@/components/ui/page'
import { PriorityBadge, SubmittalBadge } from '@/components/ui/status'
import { Board, BoardCard, Chips, Due, Stages, useListState, ViewSwitch } from '@/components/workflow'
import { byProject, useCan, useMe, useProjectId } from '@/hooks/session'
import { LIVE, useApi } from '@/services/api'
import type { Submittal } from '@/types'
import { words } from '@/utils/format'
import { matchesOnly, stageOf, submittalStages } from './stages'
import { SubmittalForm } from './submittal-form'

const col = createColumnHelper<Submittal>()
const finished = (s: Submittal) => ['approved', 'replaced'].includes(stageOf(s))
const makeColumns = (review: boolean) => [
  col.accessor((s) => `${s.number} ${s.title} ${s.manufacturer} ${s.spec_section} ${s.equipment_tags.join(' ')} ${s.project_name}`, { id: 'title', header: 'Submittal', cell: ({ row: { original: s } }) => <Link to={review ? `/submittals/${s.id}/review` : `/submittals/${s.id}`} className="block min-w-56"><span className="font-medium hover:underline">{s.title}</span><span className="block text-xs text-ink-soft"><span className="font-mono">{s.number}</span> · {s.project_name}</span></Link> }),
  col.accessor('status', { header: 'Status', cell: ({ row: { original: s } }) => <span className="flex flex-wrap gap-1.5"><SubmittalBadge status={s.status} />{s.superseded_by_id && <Badge>Replaced</Badge>}<PriorityBadge priority={s.priority} /></span> }),
  col.display({ id: 'results', header: 'Results', cell: ({ row }) => <StatusBar counts={row.original.counts} compact /> }),
  col.accessor((s) => s.waiting_on?.name ?? '', { id: 'waiting', header: 'Waiting for', cell: ({ row: { original: s } }) => <Person user={s.waiting_on} empty={finished(s) ? 'Finished' : s.status === 'PROCESSING' ? 'Software' : 'Nobody assigned'} /> }),
  col.accessor((s) => s.due_date ?? '9999', { id: 'due', header: 'Review due', cell: ({ row: { original: s } }) => <Due date={s.due_date} late={s.overdue} done={finished(s)} /> }),
  col.accessor((s) => s.approve_by ?? '9999', { id: 'approve', header: 'Approve by', cell: ({ row: { original: s } }) => <Due date={s.approve_by} late={s.delivery_at_risk} done={finished(s)} /> }),
]
const listColumns = makeColumns(false)
const reviewColumns = makeColumns(true)

export function SubmittalTable() {
  const projectId = useProjectId()
  const me = useMe().data?.id
  const list = useApi('/api/v1/submittals', byProject(projectId), { refetchInterval: (q) => (q.state.data?.some((s) => s.status === 'PROCESSING') ? 1500 : LIVE) })
  const { stage, only, board, set } = useListState()
  const [creating, setCreating] = useState(false)
  const can = useCan(projectId)
  const navigate = useNavigate()
  const create = can('submittal.edit') && <span className="flex flex-wrap gap-2"><Button variant="secondary" onClick={() => setCreating(true)}><FilePlus2 />New submittal</Button><Button asChild><Link to="/reviews/new">Start a review</Link></Button></span>
  return (
    <>
      <Loaded query={list}>{(all) => {
        const counts: Record<string, number> = {}
        for (const s of all) counts[stageOf(s)] = (counts[stageOf(s)] ?? 0) + 1
        const count = (key: string) => all.filter((s) => matchesOnly(s, key, me)).length
        const chips = [{ key: 'mine', label: 'My turn', count: count('mine') }, { key: 'late', label: 'Overdue', count: count('late'), urgent: true }, { key: 'delivery', label: 'Delivery at risk', count: count('delivery'), urgent: true }, ...(count('replaced') ? [{ key: 'replaced', label: 'Replaced', count: count('replaced') }] : [])]
        const shown = all.filter((s) => (!stage || stageOf(s) === stage) && matchesOnly(s, only, me))
        const filtered = !!stage || !!only
        const clear = filtered && <Button variant="ghost" onClick={() => set({ stage: '', only: '' })}><X />Clear filters</Button>
        const empty = all.length ? <Empty title="No submittals match this filter" action={clear} /> : <Empty icon={FileStack} title="No submittals yet" action={create}>Create a submittal and attach its product data, schedule and specification.</Empty>
        return <div className="space-y-5">
          <Stages stages={submittalStages} counts={counts} value={stage} onChange={(v) => set({ stage: v })} />
          <div className="flex flex-wrap items-center gap-3"><Chips items={chips} value={only} onChange={(v) => set({ only: v })} />{clear}<span className="ml-auto flex flex-wrap items-center gap-2"><ViewSwitch board={board} onChange={(on) => set({ view: on ? 'board' : '' })} />{create}</span></div>
          <Card>{board && shown.length > 0
            ? <Board label="Submittals by step" stages={stage ? submittalStages.filter((s) => s.key === stage) : submittalStages} items={shown} stageOf={(s) => (s.superseded_by_id ? stageOf({ ...s, superseded_by_id: null }) : stageOf(s))} idOf={(s) => s.id} card={(s) => <BoardCard to={`/submittals/${s.id}`} number={s.number} title={s.title} project={s.project_name} person={s.waiting_on} date={finished(s) ? null : s.due_date} late={s.overdue}
              badges={(s.priority !== 'NORMAL' || s.delivery_at_risk || s.superseded_by_id) && <><PriorityBadge priority={s.priority} />{s.delivery_at_risk && <Badge tone="danger" icon={Truck}>Delivery at risk</Badge>}{s.superseded_by_id && <Badge>Replaced</Badge>}</>}>{s.overall && <StatusBar counts={s.counts} compact />}</BoardCard>} />
            : <DataTable label="Submittals" data={shown} columns={listColumns as never} rowId={(s) => s.id} searchLabel="Search submittals" onRowClick={(s) => void navigate(`/submittals/${s.id}`)} empty={empty} />}</Card>
        </div>
      }}</Loaded>
      {creating && <SubmittalForm onClose={() => setCreating(false)} onSaved={(id) => void navigate(`/submittals/${id}`)} />}
    </>
  )
}

/** Only submittals that have results; each opens its review workspace. */
function ComplianceTable() {
  const list = useApi('/api/v1/submittals', byProject(useProjectId()), { refetchInterval: (q) => (q.state.data?.some((s) => s.status === 'PROCESSING') ? 1500 : LIVE) })
  const [status, setStatus] = useState('')
  const navigate = useNavigate()
  return (
    <Card><Loaded query={list}>{(all) => {
      const base = all.filter((s) => s.overall)
      return <DataTable label="Compliance reviews" data={base.filter((s) => !status || s.status === status)} columns={reviewColumns as never} rowId={(s) => s.id} searchLabel="Search reviews" onRowClick={(s) => void navigate(`/submittals/${s.id}/review`)}
        filters={<Select aria-label="Status" className="w-auto" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">Any status</option>{[...new Set(base.map((s) => s.status))].map((s) => <option key={s} value={s}>{words(s)}</option>)}</Select>}
        empty={base.length ? <Empty title="No reviews match this filter" /> : <Empty icon={FileStack} title="No compliance reviews yet">Results appear here after a submittal is sent for review.</Empty>} />
    }}</Loaded></Card>
  )
}

export const SubmittalsPage = () => <Page><PageHeader title="Submittals" description="Product data from the contractor, checked against the project requirements and approved before anything is ordered." /><SubmittalTable /></Page>
export const CompliancePage = () => <Page><PageHeader title="Compliance reviews" description="Software findings compared with your project requirements. A reviewer decides on each one." /><ComplianceTable /></Page>
export const ProjectSubmittals = () => <SubmittalTable />
export const ProjectCompliance = () => <ComplianceTable />
