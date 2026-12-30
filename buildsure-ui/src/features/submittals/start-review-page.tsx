import { useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, Circle, FileText, Plus, UploadCloud, X } from 'lucide-react'
import { useRef, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { Page } from '@/app/layouts/app-shell'
import { Button } from '@/components/ui/button'
import { Field, Input, Select } from '@/components/ui/field'
import { Card, CardHeader, Empty, PageHeader } from '@/components/ui/page'
import { isBusy } from '@/components/ui/status'
import { categories } from '@/features/documents/categories'
import { checkFile, fingerprint, guessCategory } from '@/features/documents/upload-dialog'
import { ProjectForm } from '@/features/projects/project-form'
import { useCan, useMe, useProject, useProjectId } from '@/hooks/session'
import { api, unwrap, uploadFile, useApi, type ApiError } from '@/services/api'
import type { Category, Doc, DocDetail } from '@/types'
import { cn } from '@/utils/cn'
import { fileSize } from '@/utils/format'

type Role = Exclude<Category, 'OTHER'>
interface Item { key: string; file: File; hash: string; category: Category; progress: number; state: 'ready' | 'sending' | 'done' | 'error'; bad?: boolean; duplicate?: boolean; error?: string; revisionId?: string }
interface Attached { revision_id: string; role: Role }

/** The project's requirements are normally uploaded once, so they are chosen already when there is only one candidate. */
export function defaultDocuments(documents: Doc[]): string[] {
  const only = (category: Category) => {
    const usable = documents.filter((d) => d.category === category && !d.purged && d.latest.status !== 'FAILED')
    return { count: usable.length, ids: usable.length === 1 && usable[0] ? [usable[0].id] : [] }
  }
  const schedule = only('SCHEDULE')
  return [...(schedule.count ? schedule.ids : only('DRAWING').ids), ...only('SPECIFICATION').ids]
}

export function missingFor(roles: Category[]): { schedule: boolean; product: boolean; specification: boolean } {
  return { schedule: !roles.some((r) => r === 'SCHEDULE' || r === 'DRAWING'), product: !roles.includes('PRODUCT_DATA'), specification: !roles.includes('SPECIFICATION') }
}

/** Upload, create and send in one step. */
export function StartReviewPage() {
  const me = useMe()
  const selected = useProjectId()
  const [chosenProject, setChosenProject] = useState<string>()
  const projectId = chosenProject ?? selected ?? ''
  const projects = useApi('/api/v1/projects')
  const project = useProject(projectId || undefined)
  const can = useCan(projectId || undefined)
  const canAnywhere = useCan()
  const documents = useApi('/api/v1/documents', { params: { query: { project_id: projectId } } }, { enabled: !!projectId })
  const existing = (documents.data ?? []).filter((d) => !d.purged && d.category !== 'OTHER' && d.latest.status !== 'FAILED')
  const [ticked, setTicked] = useState<{ project: string; ids: string[] } | null>(null)
  const chosenDocs = ticked?.project === projectId ? ticked.ids : defaultDocuments(existing)
  // What a project document is used as here, when that differs from its own type.
  const [roles, setRoles] = useState<Record<string, Role>>({})
  const roleOf = (d: Doc): Role => roles[d.id] ?? (d.category as Role)
  const [items, setItems] = useState<Item[]>([])
  const [reused, setReused] = useState<string[]>([])
  const [form, setForm] = useState({ number: '', title: null as string | null, reviewer: null as string | null, due_date: '', priority: 'NORMAL' as 'LOW' | 'NORMAL' | 'HIGH', manufacturer: '', spec_section: '', equipment_tags: '' })
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  const [over, setOver] = useState(false)
  const [creatingProject, setCreatingProject] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const client = useQueryClient()
  const navigate = useNavigate()

  const usable = items.filter((i) => !i.bad)
  const product = usable.find((i) => i.category === 'PRODUCT_DATA')
  const title = form.title ?? product?.file.name.replace(/\.pdf$/i, '').replace(/[_-]+/g, ' ') ?? ''
  const reviewers = project.data?.members.filter((m) => !['READ_ONLY', 'CONTRACTOR'].includes(m.role)) ?? []
  const reviewer = form.reviewer ?? (reviewers.some((m) => m.user.id === me.data?.id) ? (me.data?.id ?? '') : '')
  const missing = missingFor([...usable.map((i) => i.category), ...existing.filter((d) => chosenDocs.includes(d.id)).map(roleOf)])
  const set = (change: Partial<typeof form>) => setForm((f) => ({ ...f, ...change }))
  const patch = (key: string, change: Partial<Item>) => setItems((all) => all.map((i) => (i.key === key ? { ...i, ...change } : i)))

  const tick = (ids: string[]) => { setTicked({ project: projectId, ids: [...new Set([...chosenDocs, ...ids])] }); setErrors((e) => ({ ...e, files: '' })) }
  // Offered instead of only saying that a schedule is missing.
  const sources = missing.schedule ? existing.filter((d) => ['SCHEDULE', 'DRAWING'].includes(roleOf(d))) : []

  const add = async (files: File[]) => {
    const next = await Promise.all(files.map(async (file): Promise<Item> => {
      const error = await checkFile(file)
      return { key: crypto.randomUUID(), file, hash: error ? '' : await fingerprint(file), category: guessCategory(file.name), progress: 0, state: error ? 'error' : 'ready', bad: !!error, error }
    }))
    // A file the project already has is used from there, so nobody uploads or reads it twice.
    const same = (i: Item) => (i.hash ? existing.find((d) => d.latest.sha256 === i.hash) : undefined)
    const known = next.flatMap((i) => same(i) ?? [])
    if (known.length) tick(known.map((d) => d.id))
    setReused(known.map((d) => d.title))
    setItems((all) => [...all, ...next.filter((i) => !same(i) && !(i.hash && all.some((o) => o.hash === i.hash)))])
    setErrors((e) => ({ ...e, files: '' }))
  }
  /** Files that already arrived are not sent again after an error. */
  const upload = async (item: Item): Promise<Attached | null> => {
    const role = item.category === 'OTHER' ? null : item.category
    if (item.revisionId) return role && { revision_id: item.revisionId, role }
    const body = new FormData()
    body.set('file', item.file)
    body.set('project_id', projectId)
    body.set('category', item.category)
    body.set('title', item.file.name.replace(/\.pdf$/i, ''))
    if (item.duplicate) body.set('allow_duplicate', 'true')
    patch(item.key, { state: 'sending', error: undefined, progress: 0 })
    try {
      const saved = await uploadFile<DocDetail>('/api/v1/documents', body, (progress) => patch(item.key, { progress }))
      patch(item.key, { state: 'done', revisionId: saved.latest.id })
      return role && { revision_id: saved.latest.id, role }
    } catch (e) {
      const error = e as ApiError
      patch(item.key, { state: 'error', duplicate: error.code === 'duplicate_file', error: error.code === 'duplicate_file' ? `${error.message} Remove it and choose the document below, or start again to upload a second copy.` : error.message })
      throw e
    }
  }
  const start = async (event: FormEvent) => {
    event.preventDefault()
    const found: Record<string, string> = {}
    if (!projectId) found.project = 'Choose a project.'
    if (!form.number.trim()) found.number = 'Enter a submittal number.'
    if (!title.trim()) found.title = 'Enter a title.'
    if (missing.schedule || missing.product) found.files = [missing.schedule && 'The review needs a document that states the requirements: an equipment schedule or a drawing.', missing.product && 'The review needs the manufacturer’s product data.'].filter(Boolean).join(' ')
    setErrors(found)
    if (Object.keys(found).length) return
    setBusy(true)
    let created: string | undefined
    try {
      const attached: Attached[] = existing.filter((d) => chosenDocs.includes(d.id)).map((d) => ({ revision_id: d.latest.id, role: roleOf(d) }))
      for (const item of usable) {
        const sent = await upload(item)
        if (sent) attached.push(sent)
      }
      const submittal = await unwrap(api.POST('/api/v1/submittals', { body: {
        project_id: projectId, number: form.number.trim(), title: title.trim(), spec_section: form.spec_section, manufacturer: form.manufacturer, priority: form.priority,
        equipment_tags: form.equipment_tags.split(',').map((t) => t.trim()).filter(Boolean), due_date: form.due_date || null, reviewer_id: reviewer || null, documents: attached,
      } }))
      created = submittal.id
      await unwrap(api.POST('/api/v1/submittals/{submittal_id}/submit', { params: { path: { submittal_id: created } } }))
      void navigate(`/submittals/${created}`, { replace: true, state: { openWhenReady: true } })
    } catch (e) {
      const error = e as ApiError
      // The submittal exists as a draft, so its own page is the place to fix the problem and send it.
      if (created) void navigate(`/submittals/${created}`, { replace: true })
      setErrors({ [error.code === 'duplicate' ? 'number' : 'form']: error.message })
    } finally {
      setBusy(false)
      await client.invalidateQueries()
    }
  }

  if (me.data && !canAnywhere('submittal.edit')) return <Page><PageHeader title="Start a review" /><Card><Empty title="You cannot create submittals">Ask an administrator for a role that can.</Empty></Card></Page>
  const checklist: [string, boolean, boolean][] = [['Equipment schedule or drawing', !missing.schedule, true], ['Product data from the manufacturer', !missing.product, true], ['Specification', !missing.specification, false], ['Submittal number and title', !!form.number.trim() && !!title.trim(), true]]
  return (
    <Page>
      <PageHeader title="Start a review" description="Add the documents once. The software reads them, checks every unit, and opens the findings for you." />
      <form noValidate onSubmit={(e) => void start(e)} className="grid items-start gap-6 lg:grid-cols-[1fr_20rem]">
        <div className="min-w-0 space-y-6">
          <Card><CardHeader title="Project" /><div className="flex flex-wrap items-end gap-3 p-5">
            <Field label="Project" required error={errors.project} className="min-w-60 flex-1">{(f) => <Select {...f} value={projectId} disabled={busy || items.some((i) => i.revisionId)} onChange={(e) => setChosenProject(e.target.value)}><option value="">Choose a project</option>{projects.data?.map((p) => <option key={p.id} value={p.id}>{p.number} {p.name}</option>)}</Select>}</Field>
            {canAnywhere('project.create') && <Button variant="secondary" className="h-9" onClick={() => setCreatingProject(true)}><Plus />New project</Button>}
          </div></Card>
          <Card><CardHeader title="Documents" description="Check the type of each file. The rules depend on it." /><div className="space-y-4 p-5">
            <div onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); void add([...e.dataTransfer.files]) }} className={cn('flex flex-wrap items-center justify-center gap-x-4 gap-y-2 rounded-xl border-2 border-dashed px-6 py-8 text-sm', over && 'border-primary bg-primary-soft', errors.files && 'border-danger')}>
              <UploadCloud className="size-7 text-ink-soft" strokeWidth={1.5} aria-hidden /><span>Drop the submittal, schedule and specification PDFs here</span>
              <Button variant="secondary" disabled={busy} onClick={() => input.current?.click()}>Choose files</Button>
              <input ref={input} type="file" accept="application/pdf,.pdf" multiple className="sr-only" tabIndex={-1} aria-label="Choose PDF files" onChange={(e) => { void add([...(e.target.files ?? [])]); e.target.value = '' }} />
            </div>
            {errors.files && (missing.schedule || missing.product) && <p role="alert" className="text-sm text-danger-text">{errors.files}{sources.length ? '' : ' Add one above, or change the type of a file in the list.'}</p>}
            {sources.length > 0 && <div className="flex flex-wrap items-center gap-2 rounded-lg bg-primary-soft px-4 py-3 text-sm"><span className="flex-1 basis-60">Where are the requirements? This project already has:</span>{sources.map((d) => <Button key={d.id} variant="secondary" className="h-auto min-h-8 py-1 text-left whitespace-normal" onClick={() => tick([d.id])}><Plus />Use {d.title}</Button>)}</div>}
            {reused.length > 0 && <p role="status" className="flex items-start gap-2 text-sm text-ink-soft"><CheckCircle2 className="size-[18px] shrink-0 text-success" aria-hidden />Already in this project, so not uploaded again: {reused.join(', ')}.</p>}
            {items.length > 0 && <ul aria-label="New files" className="divide-y rounded-lg border">{items.map((item) => (
              <li key={item.key} className="px-3 py-2.5 text-sm"><div className="flex flex-wrap items-center gap-3">
                {item.state === 'done' ? <CheckCircle2 className="size-5 shrink-0 text-success" aria-label="Uploaded" /> : <FileText className="size-5 shrink-0 text-ink-soft" aria-hidden />}
                <span className="min-w-32 flex-1 break-words">{item.file.name}<span className="ml-2 text-xs text-ink-soft">{fileSize(item.file.size)}</span></span>
                {!item.bad && <Select aria-label={`Type of ${item.file.name}`} className="h-8 w-44" value={item.category} disabled={busy || item.state === 'done'} onChange={(e) => patch(item.key, { category: e.target.value as Category })}>{Object.entries(categories).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>}
                <Button variant="ghost" size="icon-sm" disabled={busy} aria-label={`Remove ${item.file.name}`} onClick={() => setItems((all) => all.filter((i) => i.key !== item.key))}><X /></Button>
              </div>
                {item.state === 'sending' && <progress className="mt-2 h-1.5 w-full accent-primary" value={item.progress} aria-label={`Upload progress of ${item.file.name}`} />}
                {item.error && <p role="alert" className="mt-1 text-danger-text">{item.error}</p>}
              </li>
            ))}</ul>}
            {existing.length > 0 && <fieldset disabled={busy}><legend className="mb-2 text-sm font-medium">Already in this project</legend>
              <ul className="max-h-64 divide-y overflow-y-auto rounded-lg border">{existing.map((d) => <li key={d.id} className="flex flex-wrap items-center gap-x-3 pr-3 text-sm hover:bg-muted/60"><label className="flex min-w-48 flex-1 items-center gap-3 py-2.5 pl-3"><input type="checkbox" className="size-4 shrink-0 accent-primary" checked={chosenDocs.includes(d.id)} onChange={(e) => setTicked({ project: projectId, ids: e.target.checked ? [...chosenDocs, d.id] : chosenDocs.filter((x) => x !== d.id) })} /><span className="min-w-0 flex-1">{d.title}, rev {d.latest.label}</span>{isBusy(d.latest.status) && <span className="text-xs text-ink-soft">Being read</span>}</label>{chosenDocs.includes(d.id) ? <Select aria-label={`Use ${d.title} as`} className="h-8 w-44 text-sm" value={roleOf(d)} onChange={(e) => setRoles({ ...roles, [d.id]: e.target.value as Role })}>{Object.entries(categories).filter(([k]) => k !== 'OTHER').map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select> : <span className="text-xs text-ink-soft">{categories[d.category]}</span>}</li>)}</ul></fieldset>}
          </div></Card>
          <Card><CardHeader title="Submittal" /><fieldset disabled={busy} className="grid gap-4 p-5 sm:grid-cols-2">
            <Field label="Submittal number" required error={errors.number}>{(f) => <Input {...f} maxLength={50} placeholder="23-7413-002" value={form.number} onChange={(e) => set({ number: e.target.value })} />}</Field>
            <Field label="Title" required error={errors.title}>{(f) => <Input {...f} maxLength={300} value={title} onChange={(e) => set({ title: e.target.value })} />}</Field>
            <Field label="Reviewer">{(f) => <Select {...f} value={reviewer} onChange={(e) => set({ reviewer: e.target.value })}><option value="">Not assigned</option>{reviewers.map((m) => <option key={m.user.id} value={m.user.id}>{m.user.name}</option>)}</Select>}</Field>
            <Field label="Due date">{(f) => <Input {...f} type="date" value={form.due_date} onChange={(e) => set({ due_date: e.target.value })} />}</Field>
            <details className="sm:col-span-2"><summary className="cursor-pointer text-sm font-medium text-primary-text">More details</summary><div className="mt-4 grid gap-4 sm:grid-cols-2">
              <Field label="Equipment tags" hint="Separate with commas. Leave empty to check every scheduled unit.">{(f) => <Input {...f} placeholder="RTU-1, RTU-2" value={form.equipment_tags} onChange={(e) => set({ equipment_tags: e.target.value })} />}</Field>
              <Field label="Priority">{(f) => <Select {...f} value={form.priority} onChange={(e) => set({ priority: e.target.value as typeof form.priority })}><option value="LOW">Low</option><option value="NORMAL">Normal</option><option value="HIGH">High</option></Select>}</Field>
              <Field label="Manufacturer">{(f) => <Input {...f} maxLength={120} value={form.manufacturer} onChange={(e) => set({ manufacturer: e.target.value })} />}</Field>
              <Field label="Specification section">{(f) => <Input {...f} maxLength={80} placeholder="23 74 13" value={form.spec_section} onChange={(e) => set({ spec_section: e.target.value })} />}</Field>
            </div></details>
          </fieldset></Card>
        </div>
        <Card className="lg:sticky lg:top-6"><CardHeader title="Ready to check" /><div className="space-y-5 p-5">
          <ul className="space-y-3">{checklist.map(([label, ok, required]) => <li key={label} className="flex items-start gap-2.5 text-sm">{ok ? <CheckCircle2 className="size-[18px] shrink-0 text-success" aria-label="Done" /> : <Circle className="size-[18px] shrink-0 text-ink-soft" aria-label="Missing" />}<span>{label}{!required && <span className="block text-xs text-ink-soft">Optional. Adds the specification’s own requirements.</span>}</span></li>)}</ul>
          {errors.form && <p role="alert" className="text-sm text-danger-text">{errors.form}</p>}
          {projectId && project.data && !can('submittal.edit') && <p role="alert" className="text-sm text-danger-text">Your role on this project cannot create submittals.</p>}
          <Button type="submit" size="md" className="w-full" busy={busy} disabled={!!project.data && !can('submittal.edit')}>{busy ? 'Starting' : 'Start review'}</Button>
          <p className="text-xs text-ink-soft">The software only proposes findings. You decide on each one.</p>
        </div></Card>
      </form>
      {creatingProject && <ProjectForm onClose={() => setCreatingProject(false)} onSaved={setChosenProject} />}
    </Page>
  )
}
