import { createColumnHelper } from '@tanstack/react-table'
import { Download, FileText, History, MoreHorizontal, RefreshCw, Trash2, Upload } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { toast } from 'sonner'
import { Page } from '@/app/layouts/app-shell'
import { DataTable } from '@/components/tables/data-table'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/field'
import { ConfirmDialog, Dialog, Menu, MenuItem, MenuSeparator } from '@/components/ui/overlay'
import { Badge, Card, Empty, Loaded, PageHeader } from '@/components/ui/page'
import { isBusy, ProcessingBadge } from '@/components/ui/status'
import { useCan, useProjectId } from '@/hooks/session'
import { api, download, filePath, unwrap, useAction, LIVE, useApi } from '@/services/api'
import type { Category, Doc } from '@/types'
import { fileSize, formatDate, formatDateTime, plural, words } from '@/utils/format'
import { categories } from './categories'
import { RevisionDialog } from './upload-dialog'

const save = (d: Doc) => download(filePath(d.id, d.latest.id, true), d.latest.filename).catch((e: Error) => toast.error(e.message))

function HistoryDialog({ doc, onClose }: { doc: Doc; onClose: () => void }) {
  const detail = useApi('/api/v1/documents/{document_id}', { params: { path: { document_id: doc.id } } })
  return (
    <Dialog open onClose={onClose} wide title={`Revisions of ${doc.title}`}>
      <Loaded query={detail} rows={2}>{(d) => (
        <ul className="divide-y">{d.revisions.map((r) => (
          <li key={r.id} className="flex flex-wrap items-center gap-3 py-3 text-sm">
            <span className="min-w-52 flex-1"><Link className="font-medium hover:underline" to={`/documents/${d.id}?revision=${r.id}`}>Revision {r.label}</Link><span className="block text-ink-soft">{r.uploaded_by.name}, {formatDateTime(r.created_at)}, {plural(r.page_count, 'page')}, {fileSize(r.size_bytes)}</span></span>
            <ProcessingBadge status={r.status} />
            <Button variant="ghost" size="icon-sm" aria-label={`Download revision ${r.label}`} disabled={d.purged} onClick={() => void download(filePath(d.id, r.id, true), r.filename).catch((e: Error) => toast.error(e.message))}><Download /></Button>
          </li>
        ))}</ul>
      )}</Loaded>
    </Dialog>
  )
}

function RowMenu({ doc }: { doc: Doc }) {
  const can = useCan(doc.project_id)
  const [open, setOpen] = useState<'history' | 'revision' | 'delete' | null>(null)
  const close = () => setOpen(null)
  const again = useAction(() => unwrap(api.POST('/api/v1/documents/{document_id}/reprocess', { params: { path: { document_id: doc.id } } })), { success: 'Processing started again' })
  const purge = useAction((reason: string) => unwrap(api.POST('/api/v1/documents/{document_id}/purge', { params: { path: { document_id: doc.id } }, body: { reason } })), { success: 'Document content deleted', onSuccess: close })
  return (
    <>
      <Menu trigger={<Button variant="ghost" size="icon-sm" aria-label={`Actions for ${doc.title}`}><MoreHorizontal /></Button>}>
        <MenuItem onSelect={() => setOpen('history')}><History />Revision history</MenuItem>
        <MenuItem disabled={doc.purged} onSelect={() => void save(doc)}><Download />Download</MenuItem>
        {can('document.upload') && !doc.purged && <>
          <MenuItem onSelect={() => setOpen('revision')}><Upload />Upload new revision</MenuItem>
          <MenuItem disabled={isBusy(doc.latest.status)} onSelect={() => again.mutate(undefined)}><RefreshCw />Process again</MenuItem>
        </>}
        {can('document.purge') && !doc.purged && <><MenuSeparator /><MenuItem className="text-danger-text" onSelect={() => setOpen('delete')}><Trash2 />Delete content</MenuItem></>}
      </Menu>
      {open === 'history' && <HistoryDialog doc={doc} onClose={close} />}
      {open === 'revision' && <RevisionDialog document={doc} onClose={close} />}
      {open === 'delete' && <ConfirmDialog open onClose={close} title={`Permanently delete ${doc.title}?`} description="This removes the file, its text and its extracted values from every revision. It cannot be undone. A record that the document existed is kept. Backups must be cleared separately." reasonLabel="Reason for deletion" action="Delete permanently" busy={purge.isPending} onConfirm={(r) => purge.mutate(r)} />}
    </>
  )
}

const col = createColumnHelper<Doc>()
const columns = [
  col.accessor((d) => `${d.title} ${d.number}`, { id: 'title', header: 'Document', cell: ({ row: { original: d } }) => <Link to={`/documents/${d.id}`} className="block min-w-56"><span className="font-medium hover:underline">{d.title}</span><span className="block font-mono text-xs text-ink-soft">{d.number}</span></Link> }),
  col.accessor((d) => categories[d.category], { id: 'category', header: 'Category', cell: (c) => <span className="whitespace-nowrap">{c.getValue()}</span> }),
  col.accessor('project_name', { header: 'Project', cell: (c) => <span className="block min-w-36">{c.getValue()}</span> }),
  col.accessor((d) => d.latest.label, { id: 'revision', header: 'Revision', cell: ({ row: { original: d } }) => <span className="font-mono">{d.latest.label}{d.revision_count > 1 && <span className="ml-1.5 font-sans text-xs text-ink-soft">of {d.revision_count}</span>}</span> }),
  col.accessor((d) => d.latest.status, { id: 'status', header: 'Status', cell: ({ row: { original: d } }) => d.purged ? <Badge>Content deleted</Badge> : <span title={d.latest.status_detail}><ProcessingBadge status={d.latest.status} /></span> }),
  col.accessor((d) => d.latest.created_at, { id: 'uploaded', header: 'Uploaded', cell: ({ row: { original: d } }) => <span className="whitespace-nowrap">{formatDate(d.latest.created_at)}<span className="block text-xs text-ink-soft">{d.latest.uploaded_by.name}</span></span> }),
  col.display({ id: 'menu', header: () => <span className="sr-only">Actions</span>, meta: { className: 'w-12' }, cell: ({ row }) => <RowMenu doc={row.original} /> }),
]

/** The whole library, or one category inside a project. */
export function DocumentTable({ category }: { category?: Category }) {
  const projectId = useProjectId()
  const [chosen, setChosen] = useState('')
  const [status, setStatus] = useState('')
  const [since, setSince] = useState(0) // days; 0 is any time
  const [now] = useState(() => Date.now())
  const can = useCan(projectId)
  const navigate = useNavigate()
  const documents = useApi('/api/v1/documents', { params: { query: { project_id: projectId, category } } }, {
    refetchInterval: (q) => (q.state.data?.some((d) => isBusy(d.latest.status)) ? 1500 : LIVE),
  })
  const reprocess = useAction(async (docs: Doc[]) => {
    for (const d of docs) await unwrap(api.POST('/api/v1/documents/{document_id}/reprocess', { params: { path: { document_id: d.id } } }))
  }, { success: 'Processing started again' })
  const upload = can('document.upload') || !projectId ? <Button asChild><Link to={`/upload?${new URLSearchParams({ ...(projectId && { project: projectId }), ...(category && { category }) }).toString()}`}><Upload />Upload</Link></Button> : null
  return (
    <Card>
      <Loaded query={documents}>{(all) => (
        <DataTable label="Documents" data={all.filter((d) => (!chosen || d.category === chosen) && (!status || d.latest.status === status) && (!since || now - Date.parse(d.latest.created_at) < since * 86_400_000))} columns={(projectId ? columns.filter((c) => !('accessorKey' in c && c.accessorKey === 'project_name')) : columns) as never} rowId={(d) => d.id} searchLabel="Search documents" onRowClick={(d) => void navigate(`/documents/${d.id}`)}
          filters={<>
            {!category && <Select aria-label="Category" className="w-auto" value={chosen} onChange={(e) => setChosen(e.target.value)}><option value="">Any category</option>{Object.entries(categories).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>}
            <Select aria-label="Status" className="w-auto" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">Any status</option>{[...new Set(all.map((d) => d.latest.status))].map((s) => <option key={s} value={s}>{words(s)}</option>)}</Select>
            <Select aria-label="Uploaded" className="w-auto" value={since} onChange={(e) => setSince(Number(e.target.value))}><option value={0}>Any time</option><option value={1}>Last 24 hours</option><option value={7}>Last 7 days</option><option value={30}>Last 30 days</option></Select>
            <span className="ml-auto">{upload}</span>
          </>}
          bulkActions={(rows, clear) => { const usable = rows.filter((d) => !d.purged); return <>
            <Button variant="secondary" disabled={!usable.length} onClick={() => void (async () => { for (const d of usable) await save(d) })()}><Download />Download</Button>
            {can('document.upload') && <Button variant="secondary" busy={reprocess.isPending} disabled={!usable.length} onClick={() => reprocess.mutate(usable, { onSuccess: clear })}><RefreshCw />Process again</Button>}
          </> }}
          empty={all.length ? <Empty title="No documents match these filters" /> : <Empty icon={FileText} title="No documents yet" action={upload}>Upload the equipment schedule, specification and product data to start a review.</Empty>} />
      )}</Loaded>
    </Card>
  )
}

export const DocumentsPage = () => <Page><PageHeader title="Documents" description="Every uploaded document and its processing status." /><DocumentTable /></Page>

export const DrawingsPage = () => <Page><PageHeader title="Drawings" description="Drawing sets and their processing status." actions={<Button asChild variant="secondary"><Link to="/documents">All documents</Link></Button>} /><DocumentTable category="DRAWING" /></Page>

export const AllDocuments = () => <DocumentTable />
export const Drawings = () => <DocumentTable category="DRAWING" />
export const Specifications = () => <DocumentTable category="SPECIFICATION" />
