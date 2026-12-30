import type { ColumnDef } from '@tanstack/react-table'
import { AlertCircle, CheckCircle2, CircleDashed, Clock, Download, FileUp, Layers, MessageSquareText, RotateCcw, UserCheck } from 'lucide-react'
import { useMemo, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { toast } from 'sonner'
import { DataTable } from '@/components/tables/data-table'
import { Button } from '@/components/ui/button'
import { Field, Select, Textarea } from '@/components/ui/field'
import { Dialog } from '@/components/ui/overlay'
import { Badge, Card, CardHeader, Details, Empty, Loaded, Notice, Person, TabList, TabPanel, Tabs } from '@/components/ui/page'
import { PriorityBadge } from '@/components/ui/status'
import { useCan, useProject } from '@/hooks/session'
import { api, download, LIVE, LIVE_LARGE, unwrap, uploadFile, useAction, useApi } from '@/services/api'
import type { CoordinationIssue, ModelImport } from '@/types'
import { formatDate, plural } from '@/utils/format'
import { Parts } from './parts'

const states = { OPEN: ['danger', AlertCircle, 'Open'], IN_PROGRESS: ['info', Clock, 'In progress'], RESOLVED: ['success', CheckCircle2, 'Resolved'], ACCEPTED: ['success', UserCheck, 'Accepted as is'] } as const
type Status = keyof typeof states
const StateBadge = ({ status }: { status: Status }) => <Badge tone={states[status][0]} icon={states[status][1]}>{states[status][2]}</Badge>
const kinds = { BCF: 'BCF issues', NAVISWORKS: 'Navisworks clash report', IFC: 'IFC model' } as const

const columns: ColumnDef<CoordinationIssue>[] = [
  { accessorKey: 'number', header: 'No.', cell: ({ row: { original: i } }) => <span className="font-mono text-xs">{i.number}</span> },
  { accessorKey: 'title', header: 'Issue', cell: ({ row: { original: i } }) => <div className="min-w-52"><span className="font-medium">{i.title}</span><p className="text-xs text-ink-soft">{i.elements.slice(0, 2).map((e) => e.name || e.guid).join(' and ')}</p></div> },
  { accessorKey: 'location', header: 'Location', cell: ({ row: { original: i } }) => i.location || '—', meta: { className: 'max-md:hidden' } },
  { id: 'assignee', header: 'Assigned to', accessorFn: (i) => i.assignee?.name ?? '', cell: ({ row: { original: i } }) => <Person user={i.assignee} empty="Nobody" />, meta: { className: 'max-lg:hidden' } },
  { accessorKey: 'status', header: 'Status', cell: ({ row: { original: i } }) => <span className="flex flex-wrap gap-1.5"><StateBadge status={i.status} /><PriorityBadge priority={i.priority} />{i.returned && <Badge tone="danger" icon={RotateCcw}>Back again</Badge>}{i.gone && <Badge icon={CircleDashed}>Not in the newest file</Badge>}</span> },
]

function Issue({ issue, projectId, onClose }: { issue: CoordinationIssue; projectId: string; onClose: () => void }) {
  const can = useCan(projectId)
  const project = useProject(projectId)
  const edit = can('coordination.edit')
  const [form, setForm] = useState({ status: issue.status as Status, priority: issue.priority, assignee_id: issue.assignee?.id ?? '', note: issue.note })
  const settled = ['RESOLVED', 'ACCEPTED'].includes(form.status)
  const path = { params: { path: { issue_id: issue.id } } }
  const save = useAction(() => unwrap(api.PATCH('/api/v1/coordination/issues/{issue_id}', { ...path, body: { ...form, assignee_id: form.assignee_id || null } })), { success: 'Issue saved', onSuccess: onClose })
  const rfi = useAction(() => unwrap(api.POST('/api/v1/coordination/issues/{issue_id}/rfi', path)), { success: 'Draft RFI prepared. Review it before sending.' })
  return (
    <Dialog open kind="drawer" title={`Issue ${issue.number}: ${issue.title}`} description={`From ${issue.source_file}`} onClose={onClose} footer={edit && <><Button variant="secondary" onClick={onClose}>Cancel</Button><Button busy={save.isPending} disabled={settled && form.note.trim().length < 3} onClick={() => save.mutate(undefined)}>Save</Button></>}>
      <div className="space-y-5">
        {issue.returned && <Notice tone="danger" icon={RotateCcw}>This was marked as resolved, but the newest file still reports it.</Notice>}
        {issue.gone && <Notice tone="info">The newest file no longer reports this issue. Check whether it can be closed.</Notice>}
        <Details items={[['Location', issue.location], ['Distance', issue.distance_mm === null ? null : `${issue.distance_mm.toLocaleString()} mm`], ['Status in the file', issue.source_status], ['Description', <span key="d" className="whitespace-pre-wrap">{issue.description}</span>], ['Settled by', issue.resolved_by && `${issue.resolved_by.name}, ${formatDate(issue.resolved_at)}`]]} />
        {issue.elements.length > 0 && <section><h3 className="mb-2 text-sm font-semibold">Parts in the model</h3><ul className="divide-y rounded-lg border text-sm">{issue.elements.slice(0, 20).map((e, n) => <li key={n} className="px-3 py-2"><span className="font-medium">{e.name || 'Unnamed part'}</span><p className="text-xs break-all text-ink-soft">{[e.system, e.guid && `ID ${e.guid}`, e.file].filter(Boolean).join(' · ')}</p></li>)}</ul></section>}
        {edit && <div className="grid grid-cols-2 gap-4">
          <Field label="Status">{(f) => <Select {...f} value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value as Status })}>{Object.entries(states).map(([k, s]) => <option key={k} value={k}>{s[2]}</option>)}</Select>}</Field>
          <Field label="Priority">{(f) => <Select {...f} value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value as typeof form.priority })}><option value="LOW">Low</option><option value="NORMAL">Normal</option><option value="HIGH">High</option></Select>}</Field>
          <Field label="Assigned to" className="col-span-2">{(f) => <Select {...f} value={form.assignee_id} onChange={(e) => setForm({ ...form, assignee_id: e.target.value })}><option value="">Nobody</option>{project.data?.members.map((m) => <option key={m.user.id} value={m.user.id}>{m.user.name}</option>)}</Select>}</Field>
          <Field label="Note" required={settled} hint={settled ? 'Say how it was settled.' : undefined} className="col-span-2">{(f) => <Textarea {...f} maxLength={2000} value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} />}</Field>
        </div>}
        {!edit && issue.note && <p className="text-sm">{issue.note}</p>}
        {issue.rfi_id ? <Button variant="secondary" asChild><Link to={`/rfis/${issue.rfi_id}`}><MessageSquareText />Open the RFI</Link></Button> : can('rfi.edit') && <Button variant="secondary" busy={rfi.isPending} onClick={() => rfi.mutate(undefined)}><MessageSquareText />Prepare an RFI</Button>}
      </div>
    </Dialog>
  )
}

const stateOf = (item: ModelImport) => (item.summary as { state?: string; error?: string; issues?: number; new?: number; elements?: number })

export function CoordinationPage() {
  const { projectId = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const can = useCan(projectId)
  const query = useApi('/api/v1/coordination', { params: { query: { project_id: projectId } } }, { refetchInterval: (q) => (q.state.data?.imports.some((i) => stateOf(i).state === 'QUEUED') ? LIVE : LIVE_LARGE) })
  const picker = useRef<HTMLInputElement>(null)
  const [progress, setProgress] = useState(0)
  const [busy, setBusy] = useState(false)
  const status = params.get('status') ?? ''
  const change = (key: string, value: string) => setParams((p) => { if (value) p.set(key, value); else p.delete(key); return p }, { replace: true })
  const load = useAction((file: File) => {
    const body = new FormData()
    body.append('project_id', projectId)
    body.append('file', file)
    return uploadFile<{ imports: ModelImport[] }>('/api/v1/coordination/import', body, setProgress)
  }, { success: (r) => { const last = r.imports[0]; const s = last && stateOf(last); return s?.state === 'QUEUED' ? 'The model is being read' : `${plural(s?.issues ?? 0, 'issue')} read, ${s?.new ?? 0} new` } })
  const shown = useMemo(() => query.data?.issues.filter((i) => !status || (status === 'UNSETTLED' ? ['OPEN', 'IN_PROGRESS'].includes(i.status) || i.returned : i.status === status)) ?? [], [query.data, status])
  const save = async () => { setBusy(true); await download(`/api/v1/reports/coordination/export?format=xlsx&project_id=${projectId}`, 'coordination-issues.xlsx').catch((e: Error) => toast.error(e.message)); setBusy(false) }
  const upload = can('coordination.edit') && <><input ref={picker} type="file" accept=".bcf,.bcfzip,.xml,.ifc" className="hidden" aria-label="Model or issue file" onChange={(e) => { const file = e.target.files?.[0]; if (file) { setProgress(0); load.mutate(file) } e.target.value = '' }} /><Button busy={load.isPending} onClick={() => picker.current?.click()}><FileUp />{load.isPending ? `Sending ${Math.round(progress * 100)}%` : 'Import a file'}</Button></>
  return (
    <Tabs value={params.get('view') === 'parts' ? 'parts' : 'issues'} onValueChange={(v) => setParams(v === 'parts' ? { view: v } : {}, { replace: true })}>
      <TabList label="Coordination" items={[{ value: 'issues', label: 'Issues' }, { value: 'parts', label: 'Parts and cut list' }]} />
      <Loaded query={query}>{(c) => {
        const chosen = c.issues.find((i) => i.id === params.get('issue'))
        const failed = c.imports.filter((i) => stateOf(i).state === 'FAILED')
        return (
          <div className="space-y-5">
            {failed.slice(0, 1).map((i) => <Notice key={i.id} tone="danger">{i.filename}: {stateOf(i).error}</Notice>)}
            <TabPanel value="issues" className="space-y-5">
              <Card>
                <CardHeader title="Coordination issues" description="Clashes and issues from Navisworks, Revit and other BIM programs. A new export updates them and keeps your decisions." actions={<div className="flex gap-2">{c.issues.length > 0 && can('report.export') && <Button variant="secondary" busy={busy} onClick={() => void save()}><Download />Excel</Button>}{upload}</div>} />
                {c.issues.length === 0 ? <Empty icon={Layers} title="No issues yet">Import a BCF file, or a clash report that Navisworks has saved as XML.</Empty> : <DataTable data={shown} columns={columns} rowId={(i) => i.id} label="Coordination issues" searchLabel="Search issues" onRowClick={(i) => change('issue', i.id)} empty={<Empty title="No issue matches this filter" />}
                  filters={<Select aria-label="Status" className="w-auto" value={status} onChange={(e) => change('status', e.target.value)}><option value="">All issues</option><option value="UNSETTLED">Not settled</option>{Object.entries(states).map(([k, s]) => <option key={k} value={k}>{s[2]}</option>)}</Select>} />}
              </Card>
              {c.imports.length > 0 && <Card><CardHeader title="Imported files" /><ul className="divide-y">{c.imports.slice(0, 10).map((i) => <li key={i.id} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3 text-sm"><div><span className="font-medium break-all">{i.filename}</span><p className="text-xs text-ink-soft">{kinds[i.kind]}</p></div><span className="text-ink-soft">{stateOf(i).state === 'QUEUED' ? 'Reading…' : stateOf(i).state === 'FAILED' ? 'Could not be read' : i.kind === 'IFC' ? plural(stateOf(i).elements ?? 0, 'part') : `${plural(stateOf(i).issues ?? 0, 'issue')}, ${stateOf(i).new ?? 0} new`} · {formatDate(i.created_at)}, {i.created_by.name}</span></li>)}</ul></Card>}
            </TabPanel>
            <TabPanel value="parts"><Parts imports={c.imports.filter((i) => i.kind === 'IFC')} upload={upload} canExport={can('report.export')} /></TabPanel>
            {chosen && <Issue key={chosen.id} issue={chosen} projectId={projectId} onClose={() => change('issue', '')} />}
          </div>
        )
      }}</Loaded>
    </Tabs>
  )
}
