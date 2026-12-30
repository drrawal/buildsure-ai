import { createColumnHelper } from '@tanstack/react-table'
import { Check, Copy, KeyRound, MoreHorizontal, Trash2, UserPlus } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { Page } from '@/app/layouts/app-shell'
import { DataTable } from '@/components/tables/data-table'
import { Button } from '@/components/ui/button'
import { Field, Input, Select } from '@/components/ui/field'
import { ConfirmDialog, Dialog, Menu, MenuItem } from '@/components/ui/overlay'
import { Badge, Card, Loaded, PageHeader, Person } from '@/components/ui/page'
import { useMe } from '@/hooks/session'
import { api, unwrap, useAction, useApi } from '@/services/api'
import type { Role } from '@/types'
import type { components } from '@/types/api'
import { words } from '@/utils/format'

type Member = components['schemas']['TeamMemberOut']
const roles: Role[] = ['ORG_ADMIN', 'PROJECT_ADMIN', 'PROJECT_MANAGER', 'ENGINEER', 'REVIEWER', 'CONTRACTOR', 'READ_ONLY']
export const roleName = (r: string) => (r === 'ORG_ADMIN' ? 'Organization administrator' : r === 'READ_ONLY' ? 'Read-only user' : r === 'PROJECT_ADMIN' ? 'Project administrator' : words(r))

function LinkDialog({ link, onClose }: { link: string; onClose: () => void }) {
  return <Dialog open onClose={onClose} title="Password link" description="Send this link to the person yourself, through a channel you trust. It works once, for 72 hours, and is not shown again." footer={<Button onClick={onClose}>Done</Button>}><div className="flex gap-2"><Input readOnly aria-label="Password link" className="font-mono text-xs" value={link} onFocus={(e) => e.target.select()} /><Button variant="secondary" onClick={() => void navigator.clipboard.writeText(link).then(() => toast.success('Link copied'), () => toast.error('Copy the link by hand.'))}><Copy />Copy</Button></div></Dialog>
}

function InviteDialog({ onClose, onLink }: { onClose: () => void; onLink: (link: string | null) => void }) {
  const [form, setForm] = useState({ email: '', name: '', title: '', role: 'ENGINEER' as Role })
  const invite = useAction(() => unwrap(api.POST('/api/v1/team', { body: form })), { quiet: true, success: 'Team member added', onSuccess: (r) => onLink(r.link) })
  return <Dialog open onClose={onClose} title="Add team member" description="You also need to add them to each project they work on." footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="invite" busy={invite.isPending}>Add</Button></>}>
    <form id="invite" className="space-y-4" onSubmit={(e) => { e.preventDefault(); invite.mutate(undefined) }}>
      <Field label="Email" required error={invite.error?.fields.email}>{(f) => <Input {...f} type="email" required autoFocus value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />}</Field>
      <Field label="Name" required>{(f) => <Input {...f} required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />}</Field>
      <Field label="Job title">{(f) => <Input {...f} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />}</Field>
      <Field label="Role">{(f) => <Select {...f} value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as Role })}>{roles.map((r) => <option key={r} value={r}>{roleName(r)}</option>)}</Select>}</Field>
      {invite.error && <p role="alert" className="text-sm text-danger-text">{invite.error.message}</p>}
    </form></Dialog>
}

const col = createColumnHelper<Member>()
export function TeamPage() {
  const team = useApi('/api/v1/team')
  const me = useMe()
  const [inviting, setInviting] = useState(false)
  const [link, setLink] = useState<string | null>(null)
  const [removing, setRemoving] = useState<Member | null>(null)
  const change = useAction((v: { id: string; role: Role }) => unwrap(api.PUT('/api/v1/team/{user_id}/role', { params: { path: { user_id: v.id } }, body: { role: v.role } })), { success: 'Role changed' })
  const reset = useAction((id: string) => unwrap(api.POST('/api/v1/team/{user_id}/password-link', { params: { path: { user_id: id } } })), { onSuccess: (r) => setLink(r.link) })
  const remove = useAction((id: string) => unwrap(api.DELETE('/api/v1/team/{user_id}', { params: { path: { user_id: id } } })), { success: 'Removed from the team', onSuccess: () => setRemoving(null) })
  const columns = [
    col.accessor((m) => `${m.name} ${m.email}`, { id: 'name', header: 'Name', cell: ({ row: { original: m } }) => <span className="flex min-w-56 flex-col"><Person user={m} /><span className="ml-8 text-xs text-ink-soft">{m.email}</span></span> }),
    col.accessor('title', { header: 'Job title' }),
    col.accessor('role', { header: 'Role', cell: ({ row: { original: m } }) => <Select aria-label={`Role for ${m.name}`} className="h-8 w-52 text-sm" value={m.role} disabled={m.id === me.data?.id} onChange={(e) => change.mutate({ id: m.id, role: e.target.value as Role })}>{roles.map((r) => <option key={r} value={r}>{roleName(r)}</option>)}</Select> }),
    col.accessor((m) => m.projects.join(', '), { id: 'projects', header: 'Projects', cell: ({ row }) => <span className="font-mono text-xs">{row.original.role === 'ORG_ADMIN' ? 'All' : row.original.projects.join(', ') || 'None'}</span> }),
    col.accessor('mfa_enabled', { header: 'Two-step', cell: ({ row: { original: m } }) => m.mfa_enabled ? <Badge tone="success" icon={Check}>On</Badge> : <Badge>{m.has_password ? 'Off' : 'Not signed in yet'}</Badge> }),
    col.display({ id: 'menu', header: () => <span className="sr-only">Actions</span>, cell: ({ row: { original: m } }) => m.id !== me.data?.id && <Menu trigger={<Button variant="ghost" size="icon-sm" aria-label={`Actions for ${m.name}`}><MoreHorizontal /></Button>}><MenuItem onSelect={() => reset.mutate(m.id)}><KeyRound />Create password link</MenuItem><MenuItem className="text-danger-text" onSelect={() => setRemoving(m)}><Trash2 />Remove from team</MenuItem></Menu> }),
  ]
  return <Page>
    <PageHeader title="Team members" actions={<Button onClick={() => setInviting(true)}><UserPlus />Add team member</Button>} />
    <Card><Loaded query={team}>{(all) => <DataTable label="Team members" data={all} columns={columns as never} rowId={(m) => m.id} searchLabel="Search team" />}</Loaded></Card>
    {inviting && <InviteDialog onClose={() => setInviting(false)} onLink={(l) => { setInviting(false); setLink(l) }} />}
    {link && <LinkDialog link={link} onClose={() => setLink(null)} />}
    {removing && <ConfirmDialog open onClose={() => setRemoving(null)} title={`Remove ${removing.name}?`} description="They are signed out and lose access to every project. Their past decisions stay on record." action="Remove" busy={remove.isPending} onConfirm={() => remove.mutate(removing.id)} />}
  </Page>
}

const permissionNames: Record<string, string> = {
  'project.create': 'Create projects', 'project.edit': 'Edit project details', 'project.members': 'Manage project members', 'document.upload': 'Upload and process documents', 'document.purge': 'Permanently delete document content',
  'submittal.edit': 'Create and edit submittals', 'submittal.decide': 'Record official submittal decisions', 'compliance.run': 'Run compliance rules', 'value.correct': 'Correct values and confirm matches', 'finding.decide': 'Decide on findings',
  'rfi.edit': 'Create and submit RFIs', 'rfi.respond': 'Respond to RFIs', 'comment.create': 'Comment', 'report.export': 'Export reports', 'team.manage': 'Manage the team', 'settings.manage': 'Manage settings', 'rules.manage': 'Change and approve rules', 'audit.view': 'View the audit log',
  'takeoff.edit': 'Count equipment and review requirements', 'estimate.manage': 'See and edit estimates and prices', 'coordination.edit': 'Import models and settle coordination issues',
}
export function PermissionsPage() {
  const query = useApi('/api/v1/permissions')
  return <Page><PageHeader title="Permissions" description="What each role can do. On a project, the person’s role on that project applies. The server enforces these rules on every request." />
    <Card><Loaded query={query}>{(p) => <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Permissions by role"><table className="w-full text-sm"><thead><tr className="border-b text-xs text-ink-soft"><th scope="col" className="px-5 py-3 text-left font-medium">Permission</th>{p.roles.map((r) => <th key={r.role} scope="col" className="px-3 py-3 font-medium">{roleName(r.role)}</th>)}</tr></thead>
      <tbody>{p.permissions.map((x) => <tr key={x} className="border-b last:border-0"><th scope="row" className="px-5 py-2.5 text-left font-normal whitespace-nowrap">{permissionNames[x] ?? x}{p.organization_only.includes(x) && <span className="ml-2 text-xs text-ink-soft">organization role</span>}</th>{p.roles.map((r) => <td key={r.role} className="px-3 text-center">{r.permissions.includes(x) ? <Check className="mx-auto size-4 text-success-text" aria-label="Allowed" /> : <span className="text-ink-soft" aria-label="Not allowed">–</span>}</td>)}</tr>)}</tbody></table></div>}</Loaded></Card></Page>
}
