import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { Button } from '@/components/ui/button'
import { Field, Input, Select, Textarea } from '@/components/ui/field'
import { Dialog } from '@/components/ui/overlay'
import { api, unwrap, useAction, useApi } from '@/services/api'
import type { Project } from '@/types'
import { words } from '@/utils/format'

const types = ['COMMERCIAL', 'HEALTHCARE', 'INDUSTRIAL', 'EDUCATION', 'RESIDENTIAL', 'GOVERNMENT', 'OTHER'] as const
const statuses = ['PLANNING', 'ACTIVE', 'ON_HOLD', 'COMPLETED'] as const

const schema = z.object({
  number: z.string().trim().min(1, 'Enter a project number.').max(50),
  name: z.string().trim().min(1, 'Enter a name.').max(200),
  type: z.enum(types),
  status: z.enum(statuses),
  location: z.string().max(200),
  description: z.string().max(5000),
  manager_id: z.string(),
  start_date: z.string(),
  completion_date: z.string(),
}).refine((v) => !v.start_date || !v.completion_date || v.completion_date >= v.start_date, { path: ['completion_date'], message: 'Choose a date after the start date.' })
type Values = z.infer<typeof schema>

export function ProjectForm({ project, onClose, onSaved }: { project?: Project; onClose: () => void; onSaved?: (id: string) => void }) {
  const people = useApi('/api/v1/people')
  const { register, handleSubmit, setError, formState: { errors } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      number: project?.number ?? '', name: project?.name ?? '', type: project?.type ?? 'COMMERCIAL', status: project?.status ?? 'ACTIVE', location: project?.location ?? '',
      description: project?.description ?? '', manager_id: project?.manager?.id ?? '', start_date: project?.start_date ?? '', completion_date: project?.completion_date ?? '',
    },
  })
  const save = useAction((v: Values) => {
    const body = { ...v, manager_id: v.manager_id || null, start_date: v.start_date || null, completion_date: v.completion_date || null }
    return unwrap(project ? api.PUT('/api/v1/projects/{project_id}', { params: { path: { project_id: project.id } }, body }) : api.POST('/api/v1/projects', { body }))
  }, { success: project ? 'Project saved' : 'Project created', quiet: true, onSuccess: (p) => { onSaved?.(p.id); onClose() } })
  const submit = handleSubmit((v) => save.mutate(v, { onError: (e) => { if (e.code === 'duplicate') setError('number', { message: e.message }) } }))
  return (
    <Dialog open onClose={onClose} title={project ? 'Edit project' : 'New project'} wide footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="project" busy={save.isPending}>{project ? 'Save' : 'Create project'}</Button></>}>
      <form id="project" onSubmit={(e) => void submit(e)} noValidate className="grid gap-4 sm:grid-cols-2">
        <Field label="Project number" required error={errors.number?.message}>{(f) => <Input {...f} {...register('number')} />}</Field>
        <Field label="Name" required error={errors.name?.message}>{(f) => <Input {...f} {...register('name')} />}</Field>
        <Field label="Type">{(f) => <Select {...f} {...register('type')}>{types.map((t) => <option key={t} value={t}>{words(t)}</option>)}</Select>}</Field>
        <Field label="Status">{(f) => <Select {...f} {...register('status')}>{statuses.map((s) => <option key={s} value={s}>{words(s)}</option>)}</Select>}</Field>
        <Field label="Location">{(f) => <Input {...f} {...register('location')} />}</Field>
        <Field label="Project manager">{(f) => <Select {...f} {...register('manager_id')} key={people.data?.length}><option value="">Not assigned</option>{people.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select>}</Field>
        <Field label="Start date">{(f) => <Input {...f} type="date" {...register('start_date')} />}</Field>
        <Field label="Completion date" error={errors.completion_date?.message}>{(f) => <Input {...f} type="date" {...register('completion_date')} />}</Field>
        <Field label="Description" className="sm:col-span-2">{(f) => <Textarea {...f} {...register('description')} />}</Field>
        {save.error && save.error.code !== 'duplicate' && <p role="alert" className="text-sm text-danger-text sm:col-span-2">{save.error.message}</p>}
      </form>
    </Dialog>
  )
}
