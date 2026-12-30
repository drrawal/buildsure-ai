import { useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, Circle, FileText, Loader2, RotateCcw, UploadCloud, X } from 'lucide-react'
import { useRef, useState, type DragEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { Page } from '@/app/layouts/app-shell'
import { Button } from '@/components/ui/button'
import { Checkbox, Field, Input, Select } from '@/components/ui/field'
import { Card, CardHeader, PageHeader } from '@/components/ui/page'
import { isBusy, ProcessingBadge } from '@/components/ui/status'
import { defaultDocuments, missingFor } from '@/features/submittals/start-review-page'
import { useCan, useMe, useProject, useProjectId } from '@/hooks/session'
import { api, unwrap, uploadFile, LIVE, useApi, type ApiError } from '@/services/api'
import type { Category, Doc, DocDetail } from '@/types'
import { cn } from '@/utils/cn'
import { fileSize, plural } from '@/utils/format'
import { categories } from './categories'
import { matchDocument } from './match-document'
import { NeedsAttention, Retry } from './needs-attention'
import { checkFile, fingerprint, guessCategory } from './upload-dialog'

interface Item {
  key: string; file: File; hash: string; category: Category; label: string; progress: number
  state: 'ready' | 'sending' | 'done' | 'error'
  bad?: boolean // can never be uploaded
  error?: string
  duplicate?: boolean
  again?: boolean // upload it although the project has it
  revisionOf?: string | null // null: the person said it is a new document
  saved?: { documentId: string; revisionId: string }
}
type Role = Exclude<Category, 'OTHER'>

export function UploadPage() {
  const [params, setParams] = useSearchParams()
  const selected = useProjectId()
  const projectId = params.get('project') ?? selected ?? ''
  const preset = params.get('category')
  const category = preset && preset in categories ? (preset as Category) : undefined
  const me = useMe().data?.id
  const projects = useApi('/api/v1/projects')
  const project = useProject(projectId || undefined)
  const can = useCan(projectId || undefined)
  const documents = useApi('/api/v1/documents', { params: { query: { project_id: projectId } } }, { enabled: !!projectId, refetchInterval: (q) => (q.state.data?.some((d) => isBusy(d.latest.status)) ? 1500 : LIVE) })
  const docs = documents.data ?? []
  const [items, setItems] = useState<Item[]>([])
  const [review, setReview] = useState(false)
  const [form, setForm] = useState({ number: '', title: null as string | null })
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  const [over, setOver] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const client = useQueryClient()
  const navigate = useNavigate()

  const patch = (key: string, change: Partial<Item>) => setItems((all) => all.map((i) => (i.key === key ? { ...i, ...change } : i)))
  const add = async (files: File[]) => {
    const next = await Promise.all(files.map(async (file): Promise<Item> => {
      const error = await checkFile(file)
      return { key: crypto.randomUUID(), file, hash: error ? '' : await fingerprint(file), category: category ?? guessCategory(file.name), label: '', progress: 0, state: error ? 'error' : 'ready', bad: !!error, error }
    }))
    setItems((all) => next.reduce((list, i) => (i.hash && list.some((o) => o.hash === i.hash) ? list : [...list, i]), all))
    setErrors({})
  }

  // Worked out again for the chosen project, so changing the project never keeps an answer about another one.
  const rows = items.map((item) => {
    const known = !item.saved && !item.again && item.hash ? docs.find((d) => !d.purged && d.latest.sha256 === item.hash) : undefined
    const guess = item.saved || item.bad || known ? undefined : matchDocument(item.file.name, docs)
    const target = item.revisionOf ? docs.find((d) => d.id === item.revisionOf) : undefined
    const doc = item.saved && docs.find((d) => d.id === item.saved?.documentId)
    return { item, known, guess, target, ask: !!guess && item.revisionOf === undefined, doc: doc?.latest.id === item.saved?.revisionId ? doc : undefined }
  })
  type Row = (typeof rows)[number]
  const waiting = rows.filter((r) => !r.known && !r.item.bad && r.item.state !== 'done')
  const questions = waiting.filter((r) => r.ask).length
  const roleOf = (r: Row): Category => r.known?.category ?? r.target?.category ?? r.item.category

  // For the review: these files, and the project's own requirements where none of the files brings them.
  const used = rows.filter((r) => !r.item.bad)
  const brings = used.map(roleOf)
  const kept: Doc[] = docs.filter((d) => defaultDocuments(docs).includes(d.id) && !used.some((r) => r.known?.id === d.id || r.item.revisionOf === d.id || r.item.saved?.documentId === d.id)
    && !(d.category === 'SPECIFICATION' ? brings.includes('SPECIFICATION') : brings.some((c) => c === 'SCHEDULE' || c === 'DRAWING')))
  const missing = missingFor([...brings, ...kept.map((d) => d.category)])
  const product = used.find((r) => roleOf(r) === 'PRODUCT_DATA')
  const title = form.title ?? product?.item.file.name.replace(/\.pdf$/i, '').replace(/[_-]+/g, ' ') ?? ''

  const send = async ({ item, target }: Row, extra: Partial<Item> = {}): Promise<Item['saved']> => {
    const body = new FormData()
    body.set('file', item.file)
    body.set('project_id', projectId)
    body.set('category', target?.category ?? item.category)
    body.set('title', item.file.name.replace(/\.pdf$/i, ''))
    body.set('revision_label', item.label.trim())
    if (target) body.set('document_id', target.id)
    if (item.again || extra.again) body.set('allow_duplicate', 'true')
    patch(item.key, { ...extra, state: 'sending', error: undefined, duplicate: false, progress: 0 })
    try {
      const doc = await uploadFile<DocDetail>('/api/v1/documents', body, (progress) => patch(item.key, { progress }))
      const saved = { documentId: doc.id, revisionId: doc.latest.id }
      patch(item.key, { state: 'done', progress: 1, saved })
      return saved
    } catch (e) {
      const error = e as ApiError
      patch(item.key, { state: 'error', error: error.message, duplicate: error.code === 'duplicate_file' })
    } finally {
      void client.invalidateQueries()
    }
  }
  const one = async (row: Row, extra?: Partial<Item>) => { setBusy(true); await send(row, extra); setBusy(false) }

  const start = async () => {
    const found: Record<string, string> = {}
    if (review) {
      if (!form.number.trim()) found.number = 'Enter a submittal number.'
      if (!title.trim()) found.title = 'Enter a title.'
      if (missing.schedule || missing.product) found.form = `Add ${[missing.product && 'the product data', missing.schedule && 'an equipment schedule or drawing'].filter(Boolean).join(' and ')} to start the review.`
    }
    setErrors(found)
    if (Object.keys(found).length) return
    setBusy(true)
    let created: string | undefined
    try {
      const attached = new Map<string, Role>()
      const attach = (id: string, role: Category) => { if (role !== 'OTHER') attached.set(id, role) }
      for (const d of kept) attach(d.latest.id, d.category)
      let failed = 0
      for (const row of used) {
        const revision = row.known?.latest.id ?? row.item.saved?.revisionId ?? (await send(row))?.revisionId
        if (revision) attach(revision, roleOf(row))
        else failed++
      }
      if (!review) return
      if (failed) return setErrors({ form: `${plural(failed, 'file')} could not be uploaded. Retry or remove ${failed === 1 ? 'it' : 'them'}, then start again.` })
      const reviewer = project.data?.members.some((m) => m.user.id === me && !['READ_ONLY', 'CONTRACTOR'].includes(m.role)) ? (me ?? null) : null
      const submittal = await unwrap(api.POST('/api/v1/submittals', { body: { project_id: projectId, number: form.number.trim(), title: title.trim(), spec_section: '', manufacturer: '', priority: 'NORMAL', equipment_tags: [], reviewer_id: reviewer, documents: [...attached].map(([revision_id, role]) => ({ revision_id, role })) } }))
      created = submittal.id
      await unwrap(api.POST('/api/v1/submittals/{submittal_id}/submit', { params: { path: { submittal_id: created } } }))
      void navigate(`/submittals/${created}`, { state: { openWhenReady: true } })
    } catch (e) {
      const error = e as ApiError
      // It exists as a draft now, so its own page is the place to fix the problem.
      if (created) void navigate(`/submittals/${created}`)
      setErrors({ [error.code === 'duplicate' ? 'number' : 'form']: error.message })
    } finally {
      setBusy(false)
    }
  }

  const refused = !!project.data && !can('document.upload')
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); if (!busy) void add([...e.dataTransfer.files]) }
  const arrived = rows.filter((r) => r.item.state === 'done').length
  return (
    <Page>
      <PageHeader crumbs={[{ label: 'Documents', to: '/documents' }, { label: 'Upload' }]} title="Upload documents" description="Schedules, specifications, drawings and product data. PDF files up to 100 MB; scanned pages are read too." />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_20rem] 2xl:grid-cols-[minmax(0,1fr)_20rem_22rem]">
        <Card className="overflow-hidden" onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)} onDrop={drop}>
          {items.length > 0 && <div className="flex min-h-13 items-center gap-3 border-b bg-muted/60 px-5 py-2"><h2 className="font-semibold">{plural(items.length, 'file')}</h2><span role="status" className="text-sm text-ink-soft">{arrived > 0 && `${arrived} uploaded`}</span>
            {arrived > 0 && !busy && <Button variant="ghost" className="ml-auto" onClick={() => setItems((all) => all.filter((i) => i.state !== 'done'))}>Clear uploaded</Button>}</div>}
          <ul aria-label="Files" className="divide-y">{rows.map((r) => <FileRow key={r.item.key} row={r} busy={busy} blocked={!projectId || refused} onChange={(change) => patch(r.item.key, change)} onRemove={() => setItems((all) => all.filter((i) => i.key !== r.item.key))} onSend={(extra) => void one(r, extra)} />)}</ul>
          <div className={cn('flex flex-col items-center px-6 text-center', items.length ? 'border-t border-dashed py-7' : 'm-5 rounded-xl border-2 border-dashed py-16', over && 'border-primary bg-primary-soft')}>
            <UploadCloud className="size-9 text-primary-text" strokeWidth={1.5} aria-hidden />
            <p className="mt-3 font-medium">{items.length ? 'Add more documents' : 'Drop your PDF files here'}</p>
            <p className="mt-0.5 text-sm text-ink-soft">{items.length ? 'Drop them here, or choose them.' : 'You can add many files at once.'}</p>
            <Button variant="secondary" className="mt-4" disabled={busy} onClick={() => input.current?.click()}>Choose files</Button>
            <input ref={input} type="file" accept="application/pdf,.pdf" multiple className="sr-only" tabIndex={-1} aria-label="Choose PDF files" onChange={(e) => { void add([...(e.target.files ?? [])]); e.target.value = '' }} />
          </div>
        </Card>

        <Card className="lg:sticky lg:top-6"><CardHeader title="Options" /><form className="space-y-5 p-5 pt-3" onSubmit={(e) => { e.preventDefault(); void start() }}>
          <Field label="Project" required error={refused ? 'Your role on this project cannot upload documents.' : undefined}>{(f) => <Select {...f} value={projectId} disabled={busy || arrived > 0} onChange={(e) => { setParams({ ...(category && { category }), project: e.target.value }, { replace: true }); setItems((all) => all.map((i) => ({ ...i, revisionOf: undefined, again: false }))) }}><option value="">Choose a project</option>{projects.data?.map((p) => <option key={p.id} value={p.id}>{p.number} {p.name}</option>)}</Select>}</Field>
          {(!projectId || can('submittal.edit')) && <div className="space-y-4 border-t pt-5">
            <Checkbox label="Start a review when the files are ready" hint="The software compares the product data with the requirements." checked={review} disabled={busy} onChange={(e) => { setReview(e.target.checked); setErrors({}) }} />
            {review && <>
              <Field label="Submittal number" required error={errors.number}>{(f) => <Input {...f} maxLength={50} placeholder="23-7413-002" disabled={busy} value={form.number} onChange={(e) => setForm({ ...form, number: e.target.value })} />}</Field>
              <Field label="Title" required error={errors.title}>{(f) => <Input {...f} maxLength={300} disabled={busy} value={title} onChange={(e) => setForm({ ...form, title: e.target.value })} />}</Field>
              <ul className="space-y-2 text-sm">{([['Product data', !missing.product], ['Schedule or drawing', !missing.schedule], ['Specification (optional)', !missing.specification]] as const).map(([text, ok]) => <li key={text} className="flex items-center gap-2">{ok ? <CheckCircle2 className="size-[18px] shrink-0 text-success-text" aria-label="Done" /> : <Circle className="size-[18px] shrink-0 text-ink-soft" aria-label="Missing" />}{text}</li>)}</ul>
              {kept.length > 0 && <p className="text-xs text-ink-soft">Also used from this project: {kept.map((d) => `${d.title}, rev ${d.latest.label}`).join('; ')}.</p>}
            </>}
          </div>}
          {errors.form && <p role="alert" className="text-sm text-danger-text">{errors.form}</p>}
          <div className="space-y-2">
            <Button type="submit" size="md" className="w-full" busy={busy} disabled={!projectId || refused || questions > 0 || (review ? !used.length : !waiting.length)}>{busy ? 'Working' : review ? 'Upload and start review' : waiting.length > 1 ? `Upload ${waiting.length} files` : 'Upload'}</Button>
            {questions > 0 && projectId && <p role="status" className="text-xs text-warning-text">Answer the question about {plural(questions, 'file')} first.</p>}
            {!projectId && items.length > 0 && <p className="text-xs text-ink-soft">Choose a project first.</p>}
          </div>
        </form></Card>

        <div className="lg:col-span-2 2xl:col-span-1"><NeedsAttention projectId={projectId || undefined} /></div>
      </div>
    </Page>
  )
}

interface RowProps {
  row: { item: Item; known?: Doc; guess?: Doc; target?: Doc; ask: boolean; doc?: Doc }
  busy: boolean; blocked: boolean
  onChange: (change: Partial<Item>) => void; onRemove: () => void; onSend: (extra?: Partial<Item>) => void
}
function FileRow({ row: { item, known, guess, target, ask, doc }, busy, blocked, onChange, onRemove, onSend }: RowProps) {
  const name = item.file.name
  const latest = doc?.latest
  const open = item.state === 'ready' || (item.state === 'error' && !item.bad)
  return (
    <li className="space-y-3 px-5 py-4 text-sm">
      <div className="flex items-start gap-3">
        <span className="grid size-10 shrink-0 place-items-center rounded-lg border bg-muted/60"><FileText className="size-5 text-ink-soft" aria-hidden /></span>
        <div className="min-w-0 flex-1">
          <p className="flex flex-wrap items-baseline gap-x-2"><span className="font-medium break-all">{name}</span><span className="text-xs text-ink-soft">{fileSize(item.file.size)}{latest && `, ${plural(latest.page_count, 'page')}`}</span></p>
          {item.state === 'sending' ? <div className="mt-2 flex items-center gap-3"><progress className="h-1.5 w-full accent-primary" value={item.progress} aria-label={`Upload progress of ${name}`} /><span className="w-9 text-right text-xs text-ink-soft tabular-nums">{Math.round(item.progress * 100)}%</span></div>
            : known ? <p className="mt-0.5 text-ink-soft">Already in this project as <Link className="text-primary-text hover:underline" to={`/documents/${known.id}`}>{known.title}, rev {known.latest.label}</Link>. It will not be uploaded again.</p>
            : item.state === 'done' ? <div className="mt-1 flex flex-wrap items-center gap-2" role="status">{!latest || isBusy(latest.status) ? <span className="flex items-center gap-1.5 text-ink-soft"><Loader2 className="size-3.5 animate-spin" aria-hidden />Uploaded. Reading the pages</span> : <ProcessingBadge status={latest.status} />}{latest && !isBusy(latest.status) && latest.status_detail && <span className="text-xs text-ink-soft">{latest.status_detail}</span>}</div>
            : item.error ? <p role="alert" className="mt-0.5 text-danger-text">{item.error}</p>
            : target && <p className="mt-0.5 text-ink-soft">New revision of {target.title}. The earlier ones are kept.</p>}
        </div>
        {known && <Button variant="ghost" disabled={busy || blocked} onClick={() => onSend({ again: true })}>Upload anyway</Button>}
        {item.state === 'error' && !item.bad && !known && <Button variant="secondary" disabled={busy || blocked} onClick={() => onSend(item.duplicate ? { again: true } : undefined)} aria-label={`${item.duplicate ? 'Upload anyway' : 'Retry'}: ${name}`}><RotateCcw />{item.duplicate ? 'Upload anyway' : 'Retry'}</Button>}
        {doc && !isBusy(doc.latest.status) && (doc.latest.status === 'FAILED' ? <Retry doc={doc} /> : <Button asChild variant="secondary"><Link aria-label={`Open ${name}`} to={`/documents/${doc.id}`}>Open</Link></Button>)}
        {item.state !== 'sending' && item.state !== 'done' && <Button variant="ghost" size="icon-sm" disabled={busy} aria-label={`Remove ${name}`} onClick={onRemove}><X /></Button>}
      </div>
      {ask && guess && <div role="group" aria-label={`Is ${name} a new revision?`} className="rounded-lg bg-warning-soft px-4 py-3 text-warning-text">
        <p>This looks like a new revision of <strong>{guess.title}</strong> (now revision {guess.latest.label}).</p>
        <div className="mt-2.5 flex flex-wrap gap-2"><Button disabled={busy} onClick={() => onChange({ revisionOf: guess.id })}>Add as new revision</Button><Button variant="secondary" disabled={busy} onClick={() => onChange({ revisionOf: null })}>It is a different document</Button></div>
      </div>}
      {open && !known && !ask && <div className="flex flex-wrap items-center gap-2 sm:pl-13">
        {target ? <Button variant="link" disabled={busy} onClick={() => onChange({ revisionOf: undefined })}>Change</Button> : <Select aria-label={`Type of ${name}`} className="h-8 w-44" value={item.category} disabled={busy} onChange={(e) => onChange({ category: e.target.value as Category })}>{Object.entries(categories).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>}
        <Input aria-label={`Revision label of ${name}`} className="h-8 w-40" maxLength={40} placeholder="Revision label" title="Leave empty to number revisions 0, 1, 2 and so on" disabled={busy} value={item.label} onChange={(e) => onChange({ label: e.target.value })} />
      </div>}
    </li>
  )
}
