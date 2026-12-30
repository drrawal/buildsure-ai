import type { ColumnDef } from '@tanstack/react-table'
import { AlertCircle, Ban, CheckCircle2, ListChecks, RefreshCw } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { SourceDrawer } from '@/components/pdf/source-drawer'
import { DataTable } from '@/components/tables/data-table'
import { Button } from '@/components/ui/button'
import { Field, Select, Textarea } from '@/components/ui/field'
import { Badge, Card, CardHeader, Empty, Loaded } from '@/components/ui/page'
import { byProject, useCan } from '@/hooks/session'
import { api, LIVE_LARGE, unwrap, useAction, useApi } from '@/services/api'
import type { Requirement } from '@/types'
import { formatDate, plural } from '@/utils/format'

const states = { OPEN: ['warning', AlertCircle, 'Not reviewed'], CONFIRMED: ['success', CheckCircle2, 'Confirmed'], NOT_APPLICABLE: ['neutral', Ban, 'Does not apply'] } as const
type Status = keyof typeof states
const StateBadge = ({ status }: { status: Status }) => <Badge tone={states[status][0]} icon={states[status][1]}>{states[status][2]}</Badge>

const columns: ColumnDef<Requirement>[] = [
  { id: 'clause', header: 'Clause', accessorFn: (r) => `${r.section} ${r.clause}`, cell: ({ row: { original: r } }) => <span className="font-mono text-xs whitespace-nowrap">{r.section}<br />{r.clause}</span> },
  { accessorKey: 'text', header: 'Requirement as printed', cell: ({ row: { original: r } }) => <div className="min-w-72"><p className="line-clamp-3">{r.text}</p><p className="mt-0.5 text-xs text-ink-soft">{r.heading}{r.equipment_tags.length > 0 && ` · ${r.equipment_tags.join(', ')}`}</p></div> },
  { accessorKey: 'topic_title', header: 'Topic', meta: { className: 'max-md:hidden' } },
  { id: 'source', header: 'Source', accessorFn: (r) => `${r.document_title} ${r.page_number}`, cell: ({ row: { original: r } }) => <span className="text-xs text-ink-soft">{r.document_title} rev {r.revision_label}, p. {r.page_number}</span>, meta: { className: 'max-lg:hidden' } },
  { accessorKey: 'status', header: 'Review', cell: ({ row: { original: r } }) => <StateBadge status={r.status} /> },
]

function Review({ item, canEdit, onClose }: { item: Requirement; canEdit: boolean; onClose: () => void }) {
  const [note, setNote] = useState(item.note)
  const save = useAction((status: Status) => unwrap(api.PATCH('/api/v1/requirements/{requirement_id}', { params: { path: { requirement_id: item.id } }, body: { status, note } })), { success: 'Review saved', onSuccess: onClose })
  return (
    <SourceDrawer title={`${item.section} ${item.clause}`} description={`${item.document_title} rev ${item.revision_label}, page ${item.page_number}`} onClose={onClose} documentId={item.document_id} revisionId={item.revision_id} page={item.page_number} box={item.bbox}
      footer={canEdit && <>{item.status !== 'OPEN' && <Button variant="secondary" busy={save.isPending} onClick={() => save.mutate('OPEN')}>Review again</Button>}<Button variant="secondary" busy={save.isPending} disabled={note.trim().length < 3} onClick={() => save.mutate('NOT_APPLICABLE')}>Does not apply</Button><Button busy={save.isPending} onClick={() => save.mutate('CONFIRMED')}>Confirm</Button></>}>
      <div className="flex flex-wrap items-center gap-2"><StateBadge status={item.status} /><Badge>{item.topic_title}</Badge>{item.reviewed_by && <span className="text-xs text-ink-soft">{item.reviewed_by.name}, {formatDate(item.reviewed_at)}</span>}</div>
      <blockquote className="border-l-4 border-primary pl-4">{item.text}</blockquote>
      {!item.bbox && <p className="text-sm text-ink-soft">This page is a scan, so the exact place cannot be marked.</p>}
      {canEdit ? <Field label="Note" hint="Needed when the requirement does not apply.">{(f) => <Textarea {...f} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />}</Field> : item.note && <p className="text-sm">{item.note}</p>}
    </SourceDrawer>
  )
}

export function RequirementsPage() {
  const { projectId = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const query = useApi('/api/v1/requirements', byProject(projectId), { refetchInterval: LIVE_LARGE })
  const documents = useApi('/api/v1/documents', byProject(projectId))
  const can = useCan(projectId)
  const topic = params.get('topic') ?? ''
  const status = params.get('status') ?? ''
  const change = (key: string, value: string) => setParams((p) => { if (value) p.set(key, value); else p.delete(key); return p }, { replace: true })
  const read = useAction(async (ids: string[]) => { for (const id of ids) await unwrap(api.POST('/api/v1/requirements/read', { body: { revision_id: id } })) }, { success: 'Specifications read' })
  const shown = useMemo(() => query.data?.filter((r) => (!topic || r.topic === topic) && (!status || r.status === status)) ?? [], [query.data, topic, status])
  const specs = documents.data?.filter((d) => d.category === 'SPECIFICATION' && ['READY', 'NEEDS_REVIEW'].includes(d.latest.status)) ?? []
  return (
    <Loaded query={query}>{(all) => {
      const chosen = all.find((r) => r.id === params.get('item'))
      const topics = [...new Map(all.map((r) => [r.topic, r.topic_title]))].sort((a, b) => a[1].localeCompare(b[1]))
      const open = all.filter((r) => r.status === 'OPEN').length
      const again = can('takeoff.edit') && specs.length > 0 && <Button variant="secondary" busy={read.isPending} onClick={() => read.mutate(specs.map((d) => d.latest.id))}><RefreshCw />Read specifications again</Button>
      return (
        <Card>
          <CardHeader title="Requirement register" description={all.length ? `${plural(all.length, 'clause')} from the latest specifications, ${open} not reviewed. Text is shown exactly as printed.` : 'What the specifications ask for, clause by clause.'} actions={all.length > 0 && again} />
          {all.length === 0 ? <Empty icon={ListChecks} title="No requirements yet" action={again || <Button asChild><Link to={`/projects/${projectId}/specifications`}>Go to specifications</Link></Button>}>Clauses appear here after a specification has been processed.</Empty> : (
            <DataTable data={shown} columns={columns} rowId={(r) => r.id} label="Requirements" searchLabel="Search requirements" onRowClick={(r) => change('item', r.id)} empty={<Empty title="No clause matches these filters" />}
              filters={<><Select aria-label="Topic" className="w-auto" value={topic} onChange={(e) => change('topic', e.target.value)}><option value="">All topics</option>{topics.map(([key, title]) => <option key={key} value={key}>{title}</option>)}</Select><Select aria-label="Review state" className="w-auto" value={status} onChange={(e) => change('status', e.target.value)}><option value="">All states</option>{Object.entries(states).map(([key, s]) => <option key={key} value={key}>{s[2]}</option>)}</Select></>} />
          )}
          {chosen && <Review key={chosen.id} item={chosen} canEdit={can('takeoff.edit')} onClose={() => change('item', '')} />}
        </Card>
      )
    }}</Loaded>
  )
}
