import { BadgeCheck, CheckCircle2, ChevronLeft, ChevronRight, CircleOff, Pencil, XCircle } from 'lucide-react'
import { useState } from 'react'
import { Page } from '@/app/layouts/app-shell'
import { Button } from '@/components/ui/button'
import { Checkbox, Field, Input, Select } from '@/components/ui/field'
import { ConfirmDialog } from '@/components/ui/overlay'
import { Badge, Card, CardHeader, Loaded, Notice, PageHeader, TabList, TabPanel, Tabs } from '@/components/ui/page'
import { useCan } from '@/hooks/session'
import { api, unwrap, useAction, useApi } from '@/services/api'
import type { Rule } from '@/types'
import type { components } from '@/types/api'
import { formatDateTime, plural } from '@/utils/format'
import { Agents } from './agents'
import { listToText, paramLabels, RuleDialog } from './rule-dialog'

type Settings = components['schemas']['SettingsOut']
const Off = ({ manage }: { manage: boolean }) => (manage ? null : <Notice>Only organization administrators can change these settings.</Notice>)

function OrganizationForm({ settings, manage, part }: { settings: Settings; manage: boolean; part: 'organization' | 'ai' }) {
  const [form, setForm] = useState({ organization_name: settings.organization_name, require_admin_mfa: settings.require_admin_mfa, retention_days: settings.retention_days?.toString() ?? '', manual_review_minutes: settings.manual_review_minutes?.toString() ?? '', disabled_skills: settings.skills.filter((s) => !s.enabled).map((s) => s.key) })
  const save = useAction(() => unwrap(api.PUT('/api/v1/settings', { body: { ...form, retention_days: form.retention_days ? Number(form.retention_days) : null, manual_review_minutes: form.manual_review_minutes ? Number(form.manual_review_minutes) : null } })), { success: 'Settings saved' })
  return (
    <form className="max-w-3xl space-y-6 rounded-xl border bg-surface p-6 shadow-card" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined) }}>
      <Off manage={manage} />
      <fieldset disabled={!manage} className="space-y-6">
        {part === 'organization' ? <>
          <Field label="Organization name" required>{(f) => <Input {...f} required value={form.organization_name} onChange={(e) => setForm({ ...form, organization_name: e.target.value })} />}</Field>
          <Checkbox label="Require two-step verification for administrators" hint="Administrators without it cannot manage the team, rules or settings. Turn it on for your own account first." checked={form.require_admin_mfa} onChange={(e) => setForm({ ...form, require_admin_mfa: e.target.checked })} />
          <Field label="Keep documents for (days)" hint="Leave empty for no limit. Documents are never deleted automatically: this counts the ones that are due, and an administrator deletes each one from the document library.">{(f) => <Input {...f} type="number" min={30} max={36500} className="max-w-40" value={form.retention_days} onChange={(e) => setForm({ ...form, retention_days: e.target.value })} />}</Field>
          <Field label="Manual review time (minutes)" hint="How long one submittal takes your reviewers without this software. The pilot report compares measured time with it.">{(f) => <Input {...f} type="number" min={1} max={10000} className="max-w-40" value={form.manual_review_minutes} onChange={(e) => setForm({ ...form, manual_review_minutes: e.target.value })} />}</Field>
          {settings.past_retention > 0 && <Notice tone="warning">{plural(settings.past_retention, 'document')} passed this period.</Notice>}
        </> : <>
          <Card><CardHeader title="Cloud models" /><p className="p-5 text-sm">Off. This installation contains no cloud model connection, so document content is never sent to one. Adding one needs written customer approval and a separate gateway service.</p></Card>
          <fieldset className="space-y-3"><legend className="mb-1 font-medium">Assistant skills</legend><p className="text-sm text-ink-soft">A skill that is off is skipped, and the request becomes a document search.</p>
            {settings.skills.map((s) => <Checkbox key={s.key} label={s.title} hint={s.description} checked={!form.disabled_skills.includes(s.key)} onChange={(e) => setForm({ ...form, disabled_skills: e.target.checked ? form.disabled_skills.filter((k) => k !== s.key) : [...form.disabled_skills, s.key] })} />)}
          </fieldset>
        </>}
        {manage && <Button type="submit" busy={save.isPending}>Save</Button>}
      </fieldset>
    </form>
  )
}

function Rules({ manage }: { manage: boolean }) {
  const rules = useApi('/api/v1/rules')
  const [editing, setEditing] = useState<Rule | null>(null)
  const [approving, setApproving] = useState<Rule | null>(null)
  const approve = useAction((v: { id: string; note: string }) => unwrap(api.POST('/api/v1/rules/{rule_id}/approve', { params: { path: { rule_id: v.id } }, body: { note: v.note } })), { success: 'Approval recorded', onSuccess: () => setApproving(null) })
  return <Loaded query={rules}>{(all) => {
    const active = all.filter((r) => r.is_active)
    const waiting = active.filter((r) => !r.approved_at).length
    return <div className="space-y-4">
      {waiting > 0 && <Notice tone="warning">{plural(waiting, 'rule')} not approved by a mechanical domain expert. Findings from them are provisional. In production they never return a pass or fail.</Notice>}
      <Card><ul className="divide-y">{active.map((r) => {
        const older = all.filter((o) => o.rule_id === r.rule_id && !o.is_active)
        return <li key={r.id} className="flex flex-wrap items-start gap-4 px-5 py-4 text-sm">
          <div className="min-w-64 flex-1"><p className="font-medium">{r.title} <span className="ml-1 font-mono text-xs font-normal text-ink-soft">{r.rule_id} v{r.version}</span></p><p className="text-ink-soft">{r.description}</p>
            {Object.entries(r.params).map(([k, v]) => <p key={k} className="mt-1">{paramLabels[k] ?? k}: <span className="font-mono text-xs">{typeof v === 'object' ? listToText(v).replaceAll('\n', '; ') || 'none' : String(v)}</span></p>)}
            {older.length > 0 && <details className="mt-2"><summary className="cursor-pointer text-ink-soft">{plural(older.length, 'earlier version')}</summary><ul className="mt-1 space-y-1">{older.map((o) => <li key={o.id}>v{o.version}, {formatDateTime(o.created_at)}: {o.change_reason}</li>)}</ul></details>}
          </div>
          <div className="flex flex-wrap items-center gap-2">{r.approved_at ? <span title={r.approval_note}><Badge tone="success" icon={BadgeCheck}>Approved by {r.approved_by?.name}</Badge></span> : <Badge tone="warning">Not approved</Badge>}
            {manage && !r.approved_at && <Button variant="secondary" onClick={() => setApproving(r)}>Record approval</Button>}{manage && Object.keys(r.params).length > 0 && <Button variant="ghost" size="icon-sm" aria-label={`Change ${r.title}`} onClick={() => setEditing(r)}><Pencil /></Button>}</div>
        </li>
      })}</ul></Card>
      {editing && <RuleDialog rule={editing} onClose={() => setEditing(null)} />}
      {approving && <ConfirmDialog open danger={false} onClose={() => setApproving(null)} title={`Record approval of ${approving.title}, version ${approving.version}`} description="Record this only after a qualified mechanical expert has checked the rule, its limits and its exceptions." reasonLabel="Who approved it, and on what basis?" action="Record approval" busy={approve.isPending} onConfirm={(note) => approve.mutate({ id: approving.rule_id, note })} />}
    </div>
  }}</Loaded>
}

const states = { OK: ['success', CheckCircle2, 'Working'], OFF: ['neutral', CircleOff, 'Off'], ERROR: ['danger', XCircle, 'Problem'] } as const
function Services() {
  const services = useApi('/api/v1/services')
  return <Card><Loaded query={services}>{(all) => <ul className="divide-y">{all.map((s) => { const [tone, icon, label] = states[s.state as keyof typeof states]; return <li key={s.key} className="flex items-center justify-between gap-4 px-5 py-3.5 text-sm"><span><span className="font-medium">{s.title}</span><span className="block text-ink-soft">{s.detail}</span></span><Badge tone={tone} icon={icon}>{label}</Badge></li> })}</ul>}</Loaded></Card>
}

const groups = { '': 'All events', 'user.': 'Accounts', 'team.': 'Team', 'project.': 'Projects', 'document.': 'Documents', 'value.': 'Corrections', 'finding.': 'Finding decisions', 'submittal.': 'Submittals', 'rfi.': 'RFIs', 'rule.': 'Rules', 'report.': 'Exports' }
function AuditLog() {
  const [action, setAction] = useState('')
  const [page, setPage] = useState(1)
  const log = useApi('/api/v1/audit', { params: { query: { action, page, page_size: 50 } } }, { placeholderData: (old) => old })
  return <Card><div className="border-b p-4"><Select aria-label="Event type" className="w-56" value={action} onChange={(e) => { setAction(e.target.value); setPage(1) }}>{Object.entries(groups).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></div>
    <Loaded query={log}>{(d) => <><div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Audit log"><table className="w-full text-sm"><thead><tr className="border-b text-left text-xs text-ink-soft">{['Time', 'Person', 'Event', 'Type'].map((h) => <th key={h} scope="col" className="px-5 py-2.5 font-medium">{h}</th>)}</tr></thead><tbody>{d.items.map((e) => <tr key={e.id} className="border-b last:border-0"><td className="px-5 py-2.5 whitespace-nowrap">{formatDateTime(e.created_at)}</td><td className="px-5 whitespace-nowrap">{e.user?.name}</td><td className="px-5">{e.summary}</td><td className="px-5 font-mono text-xs text-ink-soft">{e.action}</td></tr>)}</tbody></table></div>
      <div className="flex items-center justify-between border-t px-5 py-2.5 text-sm text-ink-soft">{plural(d.total, 'event')}<span className="flex items-center gap-2"><Button variant="secondary" size="icon-sm" aria-label="Previous page" disabled={page === 1} onClick={() => setPage(page - 1)}><ChevronLeft /></Button>Page {page} of {Math.max(1, Math.ceil(d.total / 50))}<Button variant="secondary" size="icon-sm" aria-label="Next page" disabled={page * 50 >= d.total} onClick={() => setPage(page + 1)}><ChevronRight /></Button></span></div></>}</Loaded></Card>
}

export function SettingsPage() {
  const can = useCan()
  const manage = can('settings.manage')
  const settings = useApi('/api/v1/settings')
  const tabs = [{ value: 'organization', label: 'Organization' }, { value: 'rules', label: 'Compliance rules' }, { value: 'ai', label: 'AI and skills' }, ...(manage ? [{ value: 'services', label: 'Services and integrations' }] : []), ...(can('audit.view') ? [{ value: 'audit', label: 'Audit log' }] : [])]
  return <Page><PageHeader title="Settings" description="Your own name, notifications and security are under Profile in the account menu. Project details are edited on each project." />
    <Tabs defaultValue="organization"><TabList label="Settings" items={tabs} />
      <TabPanel value="organization"><Loaded query={settings}>{(s) => <OrganizationForm settings={s} manage={manage} part="organization" />}</Loaded></TabPanel>
      <TabPanel value="rules"><Rules manage={can('rules.manage')} /></TabPanel>
      <TabPanel value="ai"><Loaded query={settings}>{(s) => <OrganizationForm settings={s} manage={manage} part="ai" />}</Loaded><Agents /></TabPanel>
      <TabPanel value="services"><Services /></TabPanel>
      <TabPanel value="audit"><AuditLog /></TabPanel>
    </Tabs></Page>
}
