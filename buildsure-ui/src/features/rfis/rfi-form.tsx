import { zodResolver } from '@hookform/resolvers/zod'
import { Search, X } from 'lucide-react'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { Button } from '@/components/ui/button'
import { Field, Input, Select, Textarea } from '@/components/ui/field'
import { Dialog } from '@/components/ui/overlay'
import { useProject, useProjectId } from '@/hooks/session'
import { useDebounced } from '@/hooks/use-debounced'
import { api, unwrap, useAction, useApi } from '@/services/api'
import type { RfiDetail } from '@/types'

const impact = z.enum(['UNKNOWN', 'NONE', 'YES'])
const schema = z.object({ project_id: z.string().min(1, 'Choose a project.'), subject: z.string().trim().min(3, 'Enter a subject.').max(300), question: z.string().trim().min(3, 'Enter the question.').max(10000), priority: z.enum(['LOW', 'NORMAL', 'HIGH']), equipment_tags: z.string(), assignee_id: z.string(), due_date: z.string(), proposed_answer: z.string().max(10000), cost_impact: impact, schedule_impact: impact, schedule_days: z.string().regex(/^([1-9]\d{0,2}|1000)?$/, 'Enter whole days, up to 1000.') })
type Values = z.infer<typeof schema>
export interface Reference { revision_id: string; page_number: number; excerpt: string; bbox: number[] | null; label: string }

export interface RfiStart { projectId: string; subject: string; question: string; references: Reference[] }

const impactOptions = <><option value="UNKNOWN">Not known yet</option><option value="NONE">No</option><option value="YES">Yes</option></>

export function RfiForm({ rfi, start, onClose, onSaved }: { rfi?: RfiDetail; start?: RfiStart; onClose: () => void; onSaved?: (id: string) => void }) {
  const selected = useProjectId()
  const projects = useApi('/api/v1/projects')
  const { register, handleSubmit, watch, formState: { errors } } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { project_id: rfi?.project_id ?? start?.projectId ?? selected ?? '', subject: rfi?.subject ?? start?.subject ?? '', question: rfi?.question ?? start?.question ?? '', priority: rfi?.priority ?? 'NORMAL', equipment_tags: rfi?.equipment_tags.join(', ') ?? '', assignee_id: rfi?.assignee?.id ?? '', due_date: rfi?.due_date ?? '', proposed_answer: rfi?.proposed_answer ?? '', cost_impact: rfi?.cost_impact ?? 'UNKNOWN', schedule_impact: rfi?.schedule_impact ?? 'UNKNOWN', schedule_days: rfi?.schedule_days?.toString() ?? '' } })
  // eslint-disable-next-line react-hooks/incompatible-library -- watch() is read during render on purpose
  const projectId = watch('project_id')
  const delays = watch('schedule_impact') === 'YES'
  const project = useProject(projectId)
  const [references, setReferences] = useState<Reference[]>(rfi?.references.map((r) => ({ revision_id: r.source.revision_id, page_number: r.source.page_number, excerpt: r.excerpt, bbox: r.bbox, label: `${r.source.document_title}, rev ${r.source.revision_label}, p. ${r.source.page_number}` })) ?? start?.references ?? [])
  const [query, setQuery] = useState('')
  const text = useDebounced(query.trim())
  const found = useApi('/api/v1/search', { params: { query: { q: text, project_id: projectId } } }, { enabled: !!projectId && text.length >= 2, refetchInterval: false })
  const save = useAction((v: Values) => {
    const { project_id, ...rest } = v
    const body = { ...rest, equipment_tags: v.equipment_tags.split(',').map((t) => t.trim()).filter(Boolean), assignee_id: v.assignee_id || null, due_date: v.due_date || null, schedule_days: v.schedule_impact === 'YES' && v.schedule_days ? Number(v.schedule_days) : null, references: references.map((r) => ({ revision_id: r.revision_id, page_number: r.page_number, excerpt: r.excerpt, bbox: r.bbox })) }
    return unwrap(rfi ? api.PUT('/api/v1/rfis/{rfi_id}', { params: { path: { rfi_id: rfi.id } }, body }) : api.POST('/api/v1/rfis', { body: { ...body, project_id } }))
  }, { success: rfi ? 'RFI saved' : 'Draft RFI created', quiet: true, onSuccess: (r) => { onSaved?.(r.id); onClose() } })
  return (
    <Dialog open onClose={onClose} wide title={rfi ? `Edit ${rfi.number}` : 'New RFI'} footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="rfi" busy={save.isPending}>{rfi ? 'Save' : 'Create draft'}</Button></>}>
      <form id="rfi" noValidate onSubmit={(e) => void handleSubmit((v) => save.mutate(v))(e)} className="grid gap-4 sm:grid-cols-2">
        {!rfi && <Field label="Project" required error={errors.project_id?.message} className="sm:col-span-2">{(f) => <Select {...f} {...register('project_id')} key={projects.data?.length}><option value="">Choose a project</option>{projects.data?.map((p) => <option key={p.id} value={p.id}>{p.number} {p.name}</option>)}</Select>}</Field>}
        <Field label="Subject" required error={errors.subject?.message} className="sm:col-span-2">{(f) => <Input {...f} {...register('subject')} />}</Field>
        <Field label="Question" required error={errors.question?.message} className="sm:col-span-2">{(f) => <Textarea {...f} {...register('question')} className="min-h-40" />}</Field>
        <Field label="Who should answer?">{(f) => <Select {...f} {...register('assignee_id')} key={project.data?.members.length}><option value="">Not assigned</option>{project.data?.members.map((m) => <option key={m.user.id} value={m.user.id}>{m.user.name}</option>)}</Select>}</Field>
        <Field label="Answer needed by">{(f) => <Input {...f} type="date" {...register('due_date')} />}</Field>
        <Field label="Suggested answer" hint="Optional. A clear suggestion often gets a faster answer." className="sm:col-span-2">{(f) => <Textarea {...f} {...register('proposed_answer')} />}</Field>
        <Field label="Does it change the cost?">{(f) => <Select {...f} {...register('cost_impact')}>{impactOptions}</Select>}</Field>
        <Field label="Does it delay the work?">{(f) => <Select {...f} {...register('schedule_impact')}>{impactOptions}</Select>}</Field>
        {delays && <Field label="Expected delay in days" error={errors.schedule_days?.message} className="sm:col-start-2">{(f) => <Input {...f} inputMode="numeric" {...register('schedule_days')} />}</Field>}
        <Field label="Equipment tags" hint="Separate with commas.">{(f) => <Input {...f} {...register('equipment_tags')} />}</Field>
        <Field label="Priority">{(f) => <Select {...f} {...register('priority')}><option value="LOW">Low</option><option value="NORMAL">Normal</option><option value="HIGH">High</option></Select>}</Field>
        <div className="space-y-2 sm:col-span-2">
          <p className="text-sm font-medium">Document references</p>
          <ul className="space-y-2">{references.map((r, i) => <li key={i} className="flex gap-3 rounded-lg border p-3 text-sm"><span className="flex-1"><span className="font-medium">{r.label}</span><span className="block text-ink-soft">{r.excerpt}</span></span><Button variant="ghost" size="icon-sm" aria-label={`Remove reference ${r.label}`} onClick={() => setReferences(references.filter((_, n) => n !== i))}><X /></Button></li>)}</ul>
          {projectId && <div className="relative"><Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-ink-soft" aria-hidden /><Input type="search" className="pl-9" aria-label="Find a page to reference" placeholder="Find a page to reference" value={query} onChange={(e) => setQuery(e.target.value)} /></div>}
          {text.length >= 2 && found.data && <ul className="max-h-48 divide-y overflow-y-auto rounded-lg border">{found.data.pages.map((h) => { const label = `${h.source.document_title}, rev ${h.source.revision_label}, p. ${h.source.page_number}`; return <li key={h.source.revision_id + h.source.page_number}><button type="button" className="w-full px-3 py-2 text-left text-sm hover:bg-muted" onClick={() => { setReferences([...references, { revision_id: h.source.revision_id, page_number: h.source.page_number, excerpt: h.excerpt, bbox: null, label }]); setQuery('') }}><span className="font-medium">{label}</span>{h.superseded && ' (superseded)'}<span className="block truncate text-ink-soft">{h.excerpt}</span></button></li> })}{!found.data.pages.length && <li className="px-3 py-2 text-sm text-ink-soft">No pages match.</li>}</ul>}
        </div>
        {save.error && <p role="alert" className="text-sm text-danger-text sm:col-span-2">{save.error.message}</p>}
      </form>
    </Dialog>
  )
}
