import { zodResolver } from '@hookform/resolvers/zod'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { Button } from '@/components/ui/button'
import { Field, Input, Select } from '@/components/ui/field'
import { Dialog } from '@/components/ui/overlay'
import { useProject, useProjectId } from '@/hooks/session'
import { api, unwrap, useAction, useApi } from '@/services/api'
import type { Category, SubmittalDetail } from '@/types'
import { approveBy, dayLabel, formatDate } from '@/utils/format'

type Attach = SubmittalDetail['documents'][number]['role']
const roles: Record<Attach, string> = { PRODUCT_DATA: 'Product data', SCHEDULE: 'Schedule', SPECIFICATION: 'Specification', DRAWING: 'Drawing' }
const roleFor = (c: Category): Attach => (c === 'OTHER' ? 'DRAWING' : c)

const schema = z.object({
  project_id: z.string().min(1, 'Choose a project.'),
  number: z.string().trim().min(1, 'Enter a submittal number.').max(50),
  title: z.string().trim().min(1, 'Enter a title.').max(300),
  spec_section: z.string().max(80), manufacturer: z.string().max(120), equipment_tags: z.string(), due_date: z.string(), needed_on_site: z.string(), lead_time_weeks: z.string().regex(/^\d{0,3}$/, 'Enter whole weeks.').refine((v) => Number(v) <= 156, 'Enter at most 156 weeks.'),
  priority: z.enum(['LOW', 'NORMAL', 'HIGH']), reviewer_id: z.string(),
})
type Values = z.infer<typeof schema>

export function SubmittalForm({ submittal, onClose, onSaved }: { submittal?: SubmittalDetail; onClose: () => void; onSaved?: (id: string) => void }) {
  const selected = useProjectId()
  const projects = useApi('/api/v1/projects')
  const { register, handleSubmit, watch, setError, formState: { errors } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      project_id: submittal?.project_id ?? selected ?? '', number: submittal?.number ?? '', title: submittal?.title ?? '', spec_section: submittal?.spec_section ?? '', manufacturer: submittal?.manufacturer ?? '',
      equipment_tags: submittal?.equipment_tags.join(', ') ?? '', due_date: submittal?.due_date ?? '', needed_on_site: submittal?.needed_on_site ?? '', lead_time_weeks: submittal?.lead_time_weeks?.toString() ?? '', priority: submittal?.priority ?? 'NORMAL', reviewer_id: submittal?.reviewer?.id ?? '',
    },
  })
  // eslint-disable-next-line react-hooks/incompatible-library -- watch() is read during render on purpose
  const projectId = watch('project_id')
  const limit = approveBy(watch('needed_on_site'), watch('lead_time_weeks'))
  const project = useProject(projectId)
  const documents = useApi('/api/v1/documents', { params: { query: { project_id: projectId } } }, { enabled: !!projectId })
  const [attached, setAttached] = useState<Record<string, Attach>>(Object.fromEntries(submittal?.documents.map((d) => [d.revision_id, d.role]) ?? []))
  const usable = documents.data?.filter((d) => !d.purged) ?? []
  const options = usable.map((d) => ({ id: d.latest.id, label: `${d.title}, rev ${d.latest.label}`, category: d.category }))
  for (const d of submittal?.documents ?? []) {
    const old = d.revision_id !== d.latest_revision_id
    // Until the project's list has loaded, the attached documents stand in for it, so saving early never detaches them.
    if (old || !documents.data) options.push({ id: d.revision_id, label: `${d.document_title}, rev ${d.revision_label}${old ? ' (superseded)' : ''}`, category: d.role })
  }

  const save = useAction((v: Values) => {
    const { project_id, ...rest } = v
    const body = {
      ...rest, equipment_tags: v.equipment_tags.split(',').map((t) => t.trim()).filter(Boolean), due_date: v.due_date || null, needed_on_site: v.needed_on_site || null, lead_time_weeks: v.lead_time_weeks ? Number(v.lead_time_weeks) : null, reviewer_id: v.reviewer_id || null,
      documents: Object.entries(attached).filter(([id]) => options.some((o) => o.id === id)).map(([revision_id, role]) => ({ revision_id, role })),
    }
    return unwrap(submittal ? api.PUT('/api/v1/submittals/{submittal_id}', { params: { path: { submittal_id: submittal.id } }, body }) : api.POST('/api/v1/submittals', { body: { ...body, project_id } }))
  }, { success: submittal ? 'Submittal saved' : 'Submittal created', quiet: true, onSuccess: (s) => { onSaved?.(s.id); onClose() } })
  const submit = handleSubmit((v) => save.mutate(v, { onError: (e) => { if (e.code === 'duplicate') setError('number', { message: e.message }) } }))

  return (
    <Dialog open onClose={onClose} wide title={submittal ? 'Edit submittal' : 'New submittal'} footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="submittal" busy={save.isPending}>{submittal ? 'Save' : 'Create draft'}</Button></>}>
      <form id="submittal" noValidate onSubmit={(e) => void submit(e)} className="grid gap-4 sm:grid-cols-2">
        {!submittal && <Field label="Project" required error={errors.project_id?.message} className="sm:col-span-2">{(f) => <Select {...f} {...register('project_id')} key={projects.data?.length}><option value="">Choose a project</option>{projects.data?.map((p) => <option key={p.id} value={p.id}>{p.number} {p.name}</option>)}</Select>}</Field>}
        <Field label="Submittal number" required error={errors.number?.message}>{(f) => <Input {...f} {...register('number')} placeholder="23-7413-002" />}</Field>
        <Field label="Title" required error={errors.title?.message}>{(f) => <Input {...f} {...register('title')} />}</Field>
        <Field label="Specification section">{(f) => <Input {...f} {...register('spec_section')} placeholder="23 74 13" />}</Field>
        <Field label="Manufacturer">{(f) => <Input {...f} {...register('manufacturer')} />}</Field>
        <Field label="Equipment tags" hint="Separate with commas. Leave empty to check every scheduled unit.">{(f) => <Input {...f} {...register('equipment_tags')} placeholder="RTU-1, RTU-2" />}</Field>
        <Field label="Reviewer">{(f) => <Select {...f} {...register('reviewer_id')} key={project.data?.members.length}><option value="">Not assigned</option>{project.data?.members.filter((m) => !['READ_ONLY', 'CONTRACTOR'].includes(m.role)).map((m) => <option key={m.user.id} value={m.user.id}>{m.user.name}</option>)}</Select>}</Field>
        <Field label="Review due date">{(f) => <Input {...f} type="date" {...register('due_date')} />}</Field>
        <Field label="Priority">{(f) => <Select {...f} {...register('priority')}><option value="LOW">Low</option><option value="NORMAL">Normal</option><option value="HIGH">High</option></Select>}</Field>
        <Field label="Needed on site">{(f) => <Input {...f} type="date" {...register('needed_on_site')} />}</Field>
        <Field label="Lead time in weeks" error={errors.lead_time_weeks?.message} hint="From approval to delivery.">{(f) => <Input {...f} inputMode="numeric" placeholder="16" {...register('lead_time_weeks')} />}</Field>
        {limit && <p role="status" className="rounded-lg bg-primary-soft px-3 py-2 text-sm text-primary-text sm:col-span-2">Approve it by <strong>{formatDate(limit)}</strong> ({dayLabel(limit).toLowerCase()}) so that it arrives in time.</p>}
        <fieldset className="sm:col-span-2">
          <legend className="text-sm font-medium">Documents</legend>
          <p className="mb-2 text-xs text-ink-soft">A review needs product data and a schedule or drawing. Add the specification to check its requirements too.</p>
          {!projectId ? <p className="text-sm text-ink-soft">Choose a project first.</p> : options.length === 0 ? <p className="text-sm text-ink-soft">This project has no documents. Upload them from the Documents page.</p> : (
            <ul className="divide-y rounded-lg border">{options.map((o) => (
              <li key={o.id} className="flex items-center gap-3 px-3 py-2 text-sm">
                <input type="checkbox" id={`doc-${o.id}`} className="size-4 accent-primary" checked={o.id in attached} onChange={(e) => setAttached((a) => e.target.checked ? { ...a, [o.id]: roleFor(o.category) } : Object.fromEntries(Object.entries(a).filter(([k]) => k !== o.id)))} />
                <label htmlFor={`doc-${o.id}`} className="flex-1">{o.label}</label>
                {o.id in attached && <Select aria-label={`Use ${o.label} as`} className="h-8 w-36" value={attached[o.id]} onChange={(e) => setAttached((a) => ({ ...a, [o.id]: e.target.value as Attach }))}>{Object.entries(roles).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>}
              </li>
            ))}</ul>
          )}
        </fieldset>
        {save.error && save.error.code !== 'duplicate' && <p role="alert" className="text-sm text-danger-text sm:col-span-2">{save.error.message}</p>}
      </form>
    </Dialog>
  )
}
