import { Pencil, Trash2, UserPlus } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { Page } from '@/app/layouts/app-shell'
import { StatusBar } from '@/components/charts/status-bar'
import { Button } from '@/components/ui/button'
import { Field, Select } from '@/components/ui/field'
import { ConfirmDialog, Dialog } from '@/components/ui/overlay'
import { Card, CardHeader, Details, Loaded, PageHeader, Person } from '@/components/ui/page'
import { useCan, useMe, useProject, useProjectId } from '@/hooks/session'
import { api, unwrap, useAction, useApi } from '@/services/api'
import type { ProjectDetail, Role, UserRef } from '@/types'
import { formatDate, words } from '@/utils/format'
import { ProjectForm } from './project-form'

const roles: Role[] = ['PROJECT_ADMIN', 'PROJECT_MANAGER', 'ENGINEER', 'REVIEWER', 'CONTRACTOR', 'READ_ONLY']

function AddMember({ project, onClose }: { project: ProjectDetail; onClose: () => void }) {
  const people = useApi('/api/v1/people')
  const outside = people.data?.filter((p) => !project.members.some((m) => m.user.id === p.id)) ?? []
  const [user, setUser] = useState('')
  const [role, setRole] = useState<Role>('REVIEWER')
  const add = useAction(() => unwrap(api.PUT('/api/v1/projects/{project_id}/members', { params: { path: { project_id: project.id } }, body: { user_id: user, role } })), { success: 'Added to the project', onSuccess: onClose })
  return (
    <Dialog open onClose={onClose} title="Add to project" footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button disabled={!user} busy={add.isPending} onClick={() => add.mutate(undefined)}>Add</Button></>}>
      <div className="space-y-4">
        <Field label="Person" hint={people.data && !outside.length ? 'Everyone in the organization is already on this project.' : undefined}>{(f) => <Select {...f} value={user} onChange={(e) => setUser(e.target.value)}><option value="">Choose</option>{outside.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select>}</Field>
        <Field label="Role on this project">{(f) => <Select {...f} value={role} onChange={(e) => setRole(e.target.value as Role)}>{roles.map((r) => <option key={r} value={r}>{words(r)}</option>)}</Select>}</Field>
      </div>
    </Dialog>
  )
}

export function ProjectOverview() {
  const { projectId = '' } = useParams()
  const project = useProject(projectId)
  const me = useMe()
  const can = useCan(projectId)
  const [dialog, setDialog] = useState<'edit' | 'add' | UserRef | null>(null)
  const change = useAction((v: { id: string; role: Role }) => unwrap(api.PUT('/api/v1/projects/{project_id}/members', { params: { path: { project_id: projectId } }, body: { user_id: v.id, role: v.role } })), { success: 'Role changed' })
  const remove = useAction((id: string) => unwrap(api.DELETE('/api/v1/projects/{project_id}/members/{user_id}', { params: { path: { project_id: projectId, user_id: id } } })), { success: 'Removed from the project', onSuccess: () => setDialog(null) })
  return (
    <Loaded query={project}>{(p) => (
      <div className="grid gap-6 lg:grid-cols-2 xl:grid-cols-[1fr_1fr_1.3fr]">
        <Card>
          <CardHeader title="Details" actions={can('project.edit') && <Button variant="secondary" onClick={() => setDialog('edit')}><Pencil />Edit</Button>} />
          <div className="p-5"><Details items={[['Type', words(p.type)], ['Location', p.location], ['Manager', <Person key="m" user={p.manager} />], ['Start', formatDate(p.start_date)], ['Completion', formatDate(p.completion_date)], ['Documents', p.document_count], ['Submittals', p.submittal_count], ['Open RFIs', p.open_rfi_count], ['Description', p.description]]} /></div>
        </Card>
        <Card><CardHeader title="Compliance results" description="Software findings, before human decisions." /><div className="p-5"><StatusBar counts={p.finding_counts ?? {}} /></div></Card>
        <Card>
          <CardHeader title="Team" actions={can('project.members') && <Button variant="secondary" onClick={() => setDialog('add')}><UserPlus />Add</Button>} />
          <ul className="divide-y">{p.members.map(({ user, role }) => (
            <li key={user.id} className="flex items-center gap-2 px-5 py-2.5 text-sm">
              <span className="min-w-0 flex-1 overflow-hidden"><Person user={user} /></span>
              {can('project.members') && user.id !== me.data?.id ? <>
                <Select aria-label={`Role for ${user.name}`} className="h-9 w-44 shrink-0 text-sm" value={role} onChange={(e) => change.mutate({ id: user.id, role: e.target.value as Role })}>{roles.map((r) => <option key={r} value={r}>{words(r)}</option>)}</Select>
                <Button variant="ghost" size="icon-sm" aria-label={`Remove ${user.name}`} onClick={() => setDialog(user)}><Trash2 /></Button>
              </> : <span className="text-ink-soft">{words(role)}</span>}
            </li>
          ))}</ul>
        </Card>
        {dialog === 'edit' && <ProjectForm project={p} onClose={() => setDialog(null)} />}
        {dialog === 'add' && <AddMember project={p} onClose={() => setDialog(null)} />}
        {dialog && typeof dialog === 'object' && <ConfirmDialog open onClose={() => setDialog(null)} title={`Remove ${dialog.name}?`} description="They lose access to this project. Their past decisions stay on record." action="Remove" busy={remove.isPending} onConfirm={() => remove.mutate(dialog.id)} />}
      </div>
    )}</Loaded>
  )
}

export function ActivityPage() {
  const projectId = useProjectId()
  const activity = useApi('/api/v1/activity', { params: { query: { project_id: projectId, limit: 200 } } })
  return (
    <Card><CardHeader title="Activity" description="The 200 most recent events." /><Loaded query={activity}>{(items) => (
      <ol className="divide-y">{items.map((a) => <li key={a.id} className="flex flex-wrap justify-between gap-x-6 px-5 py-2.5 text-sm"><span>{a.summary}</span><span className="text-ink-soft">{a.user?.name}, {new Date(a.created_at).toLocaleString()}</span></li>)}</ol>
    )}</Loaded></Card>
  )
}

export const AllActivity = () => <Page><PageHeader title="Recent activity" description="In the projects you can open." actions={<Button asChild variant="secondary"><Link to="/">Back to the dashboard</Link></Button>} /><ActivityPage /></Page>
