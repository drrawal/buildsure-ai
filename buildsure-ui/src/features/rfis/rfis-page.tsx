import { createColumnHelper } from '@tanstack/react-table'
import { CircleDollarSign, MessageSquareText, PenLine, Plus, X } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { Page } from '@/app/layouts/app-shell'
import { DataTable } from '@/components/tables/data-table'
import { Button } from '@/components/ui/button'
import { Field, Select, Textarea } from '@/components/ui/field'
import { Dialog } from '@/components/ui/overlay'
import { Badge, Card, Empty, Loaded, PageHeader, Person } from '@/components/ui/page'
import { PriorityBadge, RfiBadge } from '@/components/ui/status'
import { Board, BoardCard, Chips, daysOpen, Due, Stages, useListState, ViewSwitch } from '@/components/workflow'
import { byProject, useCan, useMe, useProjectId } from '@/hooks/session'
import { api, unwrap, useAction, useApi } from '@/services/api'
import type { Rfi } from '@/types'
import { RfiForm } from './rfi-form'
import { impactText, matchesOnly, rfiStages } from './stages'

const col = createColumnHelper<Rfi>()
const answered = (r: Rfi) => ['ANSWERED', 'CLOSED'].includes(r.status)
const columns = [
  col.accessor((r) => `${r.number} ${r.subject} ${r.equipment_tags.join(' ')} ${r.project_name}`, { id: 'subject', header: 'RFI', cell: ({ row: { original: r } }) => <Link to={`/rfis/${r.id}`} className="block min-w-64"><span className="font-medium hover:underline">{r.subject}</span><span className="block text-xs text-ink-soft"><span className="font-mono">{r.number}</span> · {r.project_name}</span></Link> }),
  col.accessor('status', { header: 'Status', cell: ({ row: { original: r } }) => <span className="flex flex-wrap gap-1.5"><RfiBadge status={r.status} />{r.machine_drafted && r.status === 'DRAFT' && <Badge tone="ai" icon={PenLine}>Software draft</Badge>}<PriorityBadge priority={r.priority} /></span> }),
  col.accessor((r) => r.waiting_on?.name ?? '', { id: 'waiting', header: 'Waiting for', cell: ({ row: { original: r } }) => <Person user={r.waiting_on} empty={r.status === 'CLOSED' ? 'Finished' : 'Nobody assigned'} /> }),
  col.accessor((r) => r.due_date ?? '9999', { id: 'due', header: 'Answer by', cell: ({ row: { original: r } }) => <Due date={r.due_date} late={r.overdue} done={answered(r)} /> }),
  col.accessor((r) => r.days_open ?? -1, { id: 'open', header: 'Time to answer', cell: ({ row: { original: r } }) => <span className="whitespace-nowrap">{daysOpen(r.days_open)}{r.days_open !== null && !answered(r) && <span className="block text-xs text-ink-soft">so far</span>}</span> }),
  col.accessor((r) => impactText(r), { id: 'impact', header: 'Impact', cell: ({ row: { original: r } }) => (impactText(r) ? <Badge tone="warning" icon={CircleDollarSign}>{impactText(r)}</Badge> : <span className="text-ink-soft">—</span>) }),
]

function DraftDialog({ projectId, onClose }: { projectId: string | undefined; onClose: () => void }) {
  const [question, setQuestion] = useState('')
  const [project, setProject] = useState(projectId ?? '')
  const projects = useApi('/api/v1/projects', undefined, { enabled: !projectId })
  const navigate = useNavigate()
  const draft = useAction(() => unwrap(api.POST('/api/v1/rfis/draft', { body: { project_id: project, question } })), { success: 'Draft RFI saved', onSuccess: (r) => void navigate(`/rfis/${r.id}`) })
  return (
    <Dialog open onClose={onClose} title="Draft from a question" description="Finds related pages in the project documents and prepares a draft with references. You review and edit it before it is sent." footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button disabled={!project || question.trim().length < 5} busy={draft.isPending} onClick={() => draft.mutate(undefined)}>Prepare draft</Button></>}>
      <div className="space-y-4">
        {!projectId && <Field label="Project" required>{(f) => <Select {...f} value={project} onChange={(e) => setProject(e.target.value)}><option value="">Choose a project</option>{projects.data?.map((p) => <option key={p.id} value={p.id}>{p.number} {p.name}</option>)}</Select>}</Field>}
        <Field label="What do you need to ask?">{(f) => <Textarea {...f} autoFocus value={question} placeholder="Which hail guards are required for the rooftop units?" onChange={(e) => setQuestion(e.target.value)} />}</Field>
      </div>
    </Dialog>
  )
}

export function RfiTable() {
  const projectId = useProjectId()
  const me = useMe().data?.id
  const rfis = useApi('/api/v1/rfis', byProject(projectId))
  const { stage, only, board, set } = useListState()
  const [dialog, setDialog] = useState<'new' | 'draft' | null>(null)
  const can = useCan(projectId)
  const navigate = useNavigate()
  const actions = can('rfi.edit') && <span className="flex flex-wrap gap-2"><Button variant="secondary" onClick={() => setDialog('draft')}><PenLine />Draft from a question</Button><Button onClick={() => setDialog('new')}><Plus />New RFI</Button></span>
  return (
    <>
      <Loaded query={rfis}>{(all) => {
        const counts: Record<string, number> = {}
        for (const r of all) counts[r.status] = (counts[r.status] ?? 0) + 1
        const count = (key: string) => all.filter((r) => matchesOnly(r, key, me)).length
        const shown = all.filter((r) => (!stage || r.status === stage) && matchesOnly(r, only, me))
        const clear = (stage || only) && <Button variant="ghost" onClick={() => set({ stage: '', only: '' })}><X />Clear filters</Button>
        const empty = all.length ? <Empty title="No RFIs match this filter" action={clear} /> : <Empty icon={MessageSquareText} title="No RFIs yet" action={actions}>Start one here, or draft it from a finding in a compliance review.</Empty>
        return <div className="space-y-5">
          <Stages stages={rfiStages} counts={counts} value={stage} onChange={(v) => set({ stage: v })} />
          <div className="flex flex-wrap items-center gap-3"><Chips items={[{ key: 'mine', label: 'My turn', count: count('mine') }, { key: 'late', label: 'Overdue', count: count('late'), urgent: true }, { key: 'impact', label: 'Cost or delay', count: count('impact') }]} value={only} onChange={(v) => set({ only: v })} />{clear}<span className="ml-auto flex flex-wrap items-center gap-2"><ViewSwitch board={board} onChange={(on) => set({ view: on ? 'board' : '' })} />{actions}</span></div>
          <Card>{board && shown.length > 0
            ? <Board label="RFIs by step" stages={stage ? rfiStages.filter((s) => s.key === stage) : rfiStages} items={shown} stageOf={(r) => r.status} idOf={(r) => r.id} card={(r) => <BoardCard to={`/rfis/${r.id}`} number={r.number} title={r.subject} project={r.project_name} person={r.waiting_on} date={answered(r) ? null : r.due_date} late={r.overdue}
              badges={(r.priority !== 'NORMAL' || impactText(r) || (r.machine_drafted && r.status === 'DRAFT')) && <><PriorityBadge priority={r.priority} />{impactText(r) && <Badge tone="warning" icon={CircleDollarSign}>{impactText(r)}</Badge>}{r.machine_drafted && r.status === 'DRAFT' && <Badge tone="ai" icon={PenLine}>Software draft</Badge>}</>} />} />
            : <DataTable label="RFIs" data={shown} columns={columns as never} rowId={(r) => r.id} searchLabel="Search RFIs" onRowClick={(r) => void navigate(`/rfis/${r.id}`)} empty={empty} />}</Card>
        </div>
      }}</Loaded>
      {dialog === 'new' && <RfiForm onClose={() => setDialog(null)} onSaved={(id) => void navigate(`/rfis/${id}`)} />}
      {dialog === 'draft' && <DraftDialog projectId={projectId} onClose={() => setDialog(null)} />}
    </>
  )
}
export const RfisPage = () => <Page><PageHeader title="RFI Management" description="Requests for information: questions to the design team when the drawings or specifications are unclear, with one official answer on record." /><RfiTable /></Page>
export const ProjectRfis = () => <RfiTable />
