import type { ColumnDef } from '@tanstack/react-table'
import { AlertCircle, Ban, Boxes, Check, CheckCircle2, CircleDashed, Download, Plus, ScanSearch } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { toast } from 'sonner'
import { SourceDrawer } from '@/components/pdf/source-drawer'
import { DataTable } from '@/components/tables/data-table'
import { Button } from '@/components/ui/button'
import { Field, Input, Select } from '@/components/ui/field'
import { Badge, Card, CardHeader, Empty, Loaded, Notice } from '@/components/ui/page'
import { byProject, useCan } from '@/hooks/session'
import { api, download, LIVE, LIVE_LARGE, unwrap, useAction, useApi } from '@/services/api'
import type { Doc, Takeoff, TakeoffItem } from '@/types'
import { formatDateTime, plural, words } from '@/utils/format'
import { AddUnit } from './add-unit'

const states = { PROPOSED: ['warning', CircleDashed, 'Not reviewed'], ACCEPTED: ['success', CheckCircle2, 'Accepted'], REJECTED: ['neutral', Ban, 'Rejected'] } as const
const StateBadge = ({ state }: { state: TakeoffItem['state'] }) => <Badge tone={states[state][0]} icon={states[state][1]}>{states[state][2]}</Badge>
const reasons = { DUPLICATE: 'Counted twice', WRONG_CLASS: 'Not this kind of equipment', WRONG_LOCATION: 'Wrong level or room', WRONG_REVISION: 'Not on this revision', NOT_IN_SCOPE: 'Not in our scope', OTHER: 'Other' } as const
type Reason = keyof typeof reasons
const shownValue = (key: string, value: unknown) => key === 'state' ? states[value as TakeoffItem['state']][2].toLowerCase() : String(value || 'empty')

const columns: ColumnDef<TakeoffItem>[] = [
  { accessorKey: 'count_id', header: 'Count', cell: ({ row: { original: i } }) => <span className="font-mono text-xs whitespace-nowrap">{i.count_id}</span> },
  { accessorKey: 'tag', header: 'Tag', cell: ({ row: { original: i } }) => <div><span className="font-medium whitespace-nowrap">{i.tag || 'No tag'}</span><p className="text-xs text-ink-soft">{i.class_title}</p></div> },
  { accessorKey: 'level', header: 'Level', cell: ({ row: { original: i } }) => i.level || '—' },
  { accessorKey: 'room', header: 'Room', cell: ({ row: { original: i } }) => i.room || '—', meta: { className: 'max-md:hidden' } },
  { id: 'sheet', header: 'Sheet', accessorFn: (i) => `${i.sheet} ${i.page_number}`, cell: ({ row: { original: i } }) => `${i.sheet || 'Sheet'}, p. ${i.page_number}`, meta: { className: 'max-md:hidden whitespace-nowrap' } },
  { accessorKey: 'state', header: 'State', cell: ({ row: { original: i } }) => <span className="flex items-center gap-2"><StateBadge state={i.state} />{i.doubt && i.state === 'PROPOSED' && <AlertCircle className="size-4 text-warning-text" aria-label="Look closely" />}</span> },
]

function Review({ item, classes, canEdit, onClose }: { item: TakeoffItem; classes: Takeoff['classes']; canEdit: boolean; onClose: () => void }) {
  const [form, setForm] = useState({ symbol_class: item.symbol_class, tag: item.tag, level: item.level, room: item.room })
  const [reason, setReason] = useState<Reason | ''>('')
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value })
  const save = useAction((state: TakeoffItem['state']) => unwrap(api.PATCH('/api/v1/takeoff/items/{item_id}', { params: { path: { item_id: item.id } }, body: { ...form, state, reason: reason || null, note: '' } })), { success: 'Count saved', onSuccess: onClose })
  return (
    <SourceDrawer title={`${item.count_id} ${item.tag}`} description={`${item.document_title} rev ${item.revision_label}, page ${item.page_number}`} onClose={onClose} documentId={item.document_id} revisionId={item.revision_id} page={item.page_number} box={item.bbox} tone={item.state === 'ACCEPTED' ? 'success' : 'warning'}
      footer={canEdit && <><Button variant="secondary" busy={save.isPending} disabled={!reason || item.state === 'REJECTED'} onClick={() => save.mutate('REJECTED')}>Reject</Button>{item.state !== 'PROPOSED' && <Button variant="secondary" busy={save.isPending} onClick={() => save.mutate('PROPOSED')}>Review again</Button>}<Button busy={save.isPending} onClick={() => save.mutate('ACCEPTED')}>{item.state === 'ACCEPTED' ? 'Save' : 'Accept'}</Button></>}>
      <div className="flex flex-wrap items-center gap-2"><StateBadge state={item.state} /><Badge>{item.method === 'MANUAL' ? 'Added by a person' : 'Found by its tag'}</Badge>{item.also_at.length > 0 && <span className="text-xs text-ink-soft">Also on {[...new Set(item.also_at.map((p) => p.sheet || `page ${p.page}`))].join(', ')}</span>}</div>
      {item.doubt && <Notice tone="warning">{item.doubt}</Notice>}
      {canEdit && <div className="grid grid-cols-2 gap-4">
        <Field label="Equipment">{(f) => <Select {...f} value={form.symbol_class} onChange={set('symbol_class')}>{classes.map((c) => <option key={c.key} value={c.key}>{c.title}</option>)}</Select>}</Field>
        <Field label="Tag">{(f) => <Input {...f} maxLength={80} value={form.tag} onChange={set('tag')} />}</Field>
        <Field label="Level">{(f) => <Input {...f} maxLength={60} value={form.level} onChange={set('level')} />}</Field>
        <Field label="Room">{(f) => <Input {...f} maxLength={60} value={form.room} onChange={set('room')} />}</Field>
        <Field label="Reason to reject" className="col-span-2">{(f) => <Select {...f} value={reason} onChange={(e) => setReason(e.target.value as Reason | '')}><option value="">Choose a reason</option>{Object.entries(reasons).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>}</Field>
      </div>}
      {item.changes.length > 0 && <section><h3 className="mb-2 text-sm font-semibold">History</h3><ol className="space-y-1.5 text-sm">{item.changes.map((c) => <li key={c.id}><span className="font-medium">{c.user.name}</span>: {Object.keys(c.after).map((k) => `${words(k === 'symbol_class' ? 'kind' : k)} ${shownValue(k, c.before[k])} to ${shownValue(k, c.after[k])}`).join(', ')}{c.reason && ` (${words(c.reason)})`}{c.note && `: ${c.note}`} <span className="text-xs text-ink-soft">{formatDateTime(c.created_at)}</span></li>)}</ol></section>}
    </SourceDrawer>
  )
}

function Drawings({ takeoff, documents, projectId }: { takeoff: Takeoff; documents: Doc[]; projectId: string }) {
  const can = useCan(projectId)
  const count = useAction((id: string) => unwrap(api.POST('/api/v1/takeoff/count', { body: { revision_id: id } })), { success: 'Counting has started' })
  const [busy, setBusy] = useState('')
  const save = async (id: string, name: string) => {
    setBusy(id)
    await download(`/api/v1/takeoff/marked/${id}`, `${name} marked.pdf`).catch((e: Error) => toast.error(e.message))
    setBusy('')
  }
  const drawings = documents.filter((d) => d.category === 'DRAWING')
  return (
    <Card>
      <CardHeader title="Drawings" description="Units are found by the tag printed beside them. Units without a tag must be added by hand." />
      {drawings.length === 0 ? <Empty icon={ScanSearch} title="No drawings in this project" action={<Button asChild><Link to="/upload">Upload a drawing</Link></Button>} /> : <ul className="divide-y">{drawings.map((d) => {
        const run = takeoff.runs.find((r) => r.revision_id === d.latest.id)
        const working = run?.status === 'QUEUED'
        const plans = run?.sheets.filter((s) => ['PLAN', 'ENLARGED'].includes(s.kind)).length ?? 0
        const scans = run?.sheets.filter((s) => s.kind === 'SCAN').length ?? 0
        return (
          <li key={d.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3">
            <div className="min-w-0"><Link to={`/documents/${d.id}`} className="font-medium hover:underline">{d.title}</Link><p className="text-sm text-ink-soft" role={working ? 'status' : undefined}>Revision {d.latest.label}. {working ? 'Counting…' : run?.status === 'FAILED' ? run.error : run ? `${plural(plans, 'plan sheet')} counted.${scans ? ` ${plural(scans, 'scanned sheet')} could not be counted.` : ''}` : takeoff.outdated.includes(d.title) ? 'This newer revision has not been counted.' : 'Not counted yet.'}</p></div>
            <div className="flex gap-2">{run?.status === 'DONE' && can('report.export') && <Button variant="secondary" busy={busy === d.latest.id} onClick={() => void save(d.latest.id, d.title)}><Download />Marked drawing</Button>}{can('takeoff.edit') && <Button variant={run ? 'secondary' : 'primary'} busy={working || (count.isPending && count.variables === d.latest.id)} disabled={!['READY', 'NEEDS_REVIEW'].includes(d.latest.status)} onClick={() => count.mutate(d.latest.id)}><ScanSearch />{run ? 'Count again' : 'Count equipment'}</Button>}</div>
          </li>
        )
      })}</ul>}
    </Card>
  )
}

function Totals({ takeoff }: { takeoff: Takeoff }) {
  return (
    <Card>
      <CardHeader title="Totals" description="Only accepted counts are used in estimates." />
      <div className="overflow-x-auto px-5 pb-4" tabIndex={0} role="region" aria-label="Totals by level"><table className="w-full text-sm"><thead><tr className="border-b text-left text-xs text-ink-soft"><th scope="col" className="py-2 font-medium">Equipment</th><th scope="col" className="px-3 font-medium">Level</th><th scope="col" className="px-3 text-right font-medium">Accepted</th><th scope="col" className="text-right font-medium">Not reviewed</th></tr></thead>
        <tbody>{takeoff.totals.map((t) => <tr key={`${t.symbol_class} ${t.level}`} className="border-b last:border-0"><th scope="row" className="py-2 text-left font-normal">{t.title}</th><td className="px-3">{t.level || 'Not stated'}</td><td className="px-3 text-right font-medium tabular-nums">{t.accepted}</td><td className="text-right text-ink-soft tabular-nums">{t.proposed}</td></tr>)}</tbody></table></div>
    </Card>
  )
}

function Compared({ takeoff }: { takeoff: Takeoff }) {
  return (
    <Card>
      <CardHeader title="Compared with the schedules" description={takeoff.has_schedule ? 'Differences usually mean a missed unit or an outdated schedule.' : undefined} />
      <div className="space-y-4 px-5 pb-5 text-sm">
        {!takeoff.has_schedule ? <p className="text-ink-soft">No schedule with unit tags was found, so the counts cannot be compared.</p> : <>
          <div><h3 className="font-medium">In a schedule, not on a plan</h3>{takeoff.scheduled_not_counted.length ? <ul className="mt-1.5 flex flex-wrap gap-2">{takeoff.scheduled_not_counted.map((s) => <li key={s.tag}><Link className="font-mono text-primary-text hover:underline" to={`/documents/${s.document_id}?revision=${s.revision_id}&page=${s.page_number}`}>{s.tag}</Link></li>)}</ul> : <p className="text-ink-soft">None</p>}</div>
          <div><h3 className="font-medium">On a plan, not in a schedule</h3>{takeoff.counted_not_scheduled.length ? <p className="mt-1.5 font-mono">{takeoff.counted_not_scheduled.join(', ')}</p> : <p className="text-ink-soft">None</p>}</div>
        </>}
      </div>
    </Card>
  )
}

export function TakeoffPage() {
  const { projectId = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const query = useApi('/api/v1/takeoff', { params: { query: { project_id: projectId } } }, { refetchInterval: (q) => (q.state.data?.runs.some((r) => r.status === 'QUEUED') ? LIVE : LIVE_LARGE) })
  const documents = useApi('/api/v1/documents', byProject(projectId))
  const can = useCan(projectId)
  const [adding, setAdding] = useState(false)
  const kind = params.get('class') ?? ''
  const state = params.get('state') ?? ''
  const change = (key: string, value: string) => setParams((p) => { if (value) p.set(key, value); else p.delete(key); return p }, { replace: true })
  const accept = useAction((ids: string[]) => unwrap(api.POST('/api/v1/takeoff/accept', { body: { ids } })), { success: (r) => (r.skipped.length ? `${r.accepted} accepted. Already counted elsewhere: ${r.skipped.join(', ')}` : `${r.accepted} accepted`) })
  const shown = useMemo(() => query.data?.items.filter((i) => (!kind || i.symbol_class === kind) && (!state || i.state === state)) ?? [], [query.data, kind, state])
  return (
    <Loaded query={query}>{(t) => {
      const chosen = t.items.find((i) => i.id === params.get('item'))
      return (
        <div className="space-y-5">
          {t.outdated.length > 0 && <Notice tone="warning">These counts are from an older revision. Count the newest one: {t.outdated.join(', ')}.</Notice>}
          <Drawings takeoff={t} documents={documents.data ?? []} projectId={projectId} />
          {t.items.length > 0 && <>
            <div className="grid items-start gap-5 xl:grid-cols-2"><Totals takeoff={t} /><Compared takeoff={t} /></div>
            <Card>
              <CardHeader title="Counts" description="Open a count to see it on the drawing." actions={can('takeoff.edit') && t.runs.some((r) => r.status === 'DONE' && r.is_latest) && <Button variant="secondary" onClick={() => setAdding(true)}><Plus />Add a missed unit</Button>} />
              <DataTable data={shown} columns={columns} rowId={(i) => i.id} label="Counts" searchLabel="Search counts" onRowClick={(i) => change('item', i.id)} empty={<Empty icon={Boxes} title="No count matches these filters" />}
                bulkActions={can('takeoff.edit') ? (rows, clear) => <Button busy={accept.isPending} onClick={() => accept.mutate(rows.map((r) => r.id), { onSuccess: clear })}><Check />Accept</Button> : undefined}
                filters={<><Select aria-label="Equipment" className="w-auto" value={kind} onChange={(e) => change('class', e.target.value)}><option value="">All equipment</option>{t.classes.filter((c) => t.items.some((i) => i.symbol_class === c.key)).map((c) => <option key={c.key} value={c.key}>{c.title}</option>)}</Select><Select aria-label="State" className="w-auto" value={state} onChange={(e) => change('state', e.target.value)}><option value="">All states</option>{Object.entries(states).map(([k, s]) => <option key={k} value={k}>{s[2]}</option>)}</Select></>} />
            </Card>
          </>}
          {chosen && <Review key={chosen.id} item={chosen} classes={t.classes} canEdit={can('takeoff.edit')} onClose={() => change('item', '')} />}
          {adding && <AddUnit takeoff={t} onClose={() => setAdding(false)} />}
        </div>
      )
    }}</Loaded>
  )
}
