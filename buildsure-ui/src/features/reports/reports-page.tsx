import { Download } from 'lucide-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { toast } from 'sonner'
import { Page } from '@/app/layouts/app-shell'
import { Button } from '@/components/ui/button'
import { Field, Select } from '@/components/ui/field'
import { Card, Empty, Loaded, PageHeader } from '@/components/ui/page'
import { byProject, useCan, useProjectId } from '@/hooks/session'
import { download, LIVE_LARGE, useApi } from '@/services/api'
import { cn } from '@/utils/cn'
import { plural } from '@/utils/format'

const SHOWN = 100

export function ReportsPage() {
  const projectId = useProjectId()
  const [params, setParams] = useSearchParams()
  const types = useApi('/api/v1/reports')
  const submittals = useApi('/api/v1/submittals', byProject(projectId))
  const key = params.get('type') ?? 'project-compliance'
  const type = types.data?.find((t) => t.key === key)
  const reviewed = submittals.data?.filter((s) => s.overall) ?? []
  const submittalId = type?.needs_submittal ? (reviewed.find((s) => s.id === params.get('submittal')) ?? reviewed[0])?.id : undefined
  const ready = !!type && (!type.needs_submittal || !!submittalId)
  const preview = useApi('/api/v1/reports/{key}', { params: { path: { key }, query: { project_id: projectId, submittal_id: submittalId } } }, { enabled: ready, refetchInterval: LIVE_LARGE })
  const can = useCan(projectId)
  const [busy, setBusy] = useState('')
  const save = async (format: string) => {
    setBusy(format)
    const query = new URLSearchParams({ format, ...(projectId && { project_id: projectId }), ...(submittalId && { submittal_id: submittalId }) })
    await download(`/api/v1/reports/${key}/export?${query}`, `${key}.${format}`).catch((e: Error) => toast.error(e.message))
    setBusy('')
  }
  return (
    <Page>
      <PageHeader title="Reports and analytics" description="Software findings and human decisions are always shown in separate columns." actions={ready && can('report.export') && ['pdf', 'xlsx', 'docx', 'csv'].map((f) => <Button key={f} variant={f === 'pdf' ? 'primary' : 'secondary'} busy={busy === f} disabled={!!busy} onClick={() => void save(f)}><Download />{{ pdf: 'PDF', xlsx: 'Excel', docx: 'Word', csv: 'CSV' }[f]}</Button>)} />
      <div className="grid gap-6 lg:grid-cols-[17rem_minmax(0,1fr)]">
        <nav aria-label="Report types"><Loaded query={types}>{(all) => <ul className="space-y-1">{all.map((t) => <li key={t.key}><button type="button" aria-pressed={t.key === key} className={cn('w-full rounded-lg px-3 py-2.5 text-left transition-colors hover:bg-muted', t.key === key && 'bg-primary-soft text-primary-text hover:bg-primary-soft')} onClick={() => setParams({ type: t.key })}><span className="block text-sm font-medium">{t.title}</span><span className="block text-xs text-ink-soft">{t.description}</span></button></li>)}</ul>}</Loaded></nav>
        <Card className="min-w-0">
          {type?.needs_submittal && reviewed.length > 0 && <div className="border-b p-5"><Field label="Submittal" className="max-w-xl">{(f) => <Select {...f} value={submittalId} onChange={(e) => setParams({ type: key, submittal: e.target.value })}>{reviewed.map((s) => <option key={s.id} value={s.id}>{s.number} {s.title} ({s.project_name})</option>)}</Select>}</Field></div>}
          {type && !ready ? <Empty title="No reviewed submittals">Send a submittal for review first.</Empty> : <Loaded query={preview}>{(r) => (
            <div className="space-y-8 p-5"><header><h2 className="text-lg font-semibold">{r.title}</h2><p className="text-sm text-ink-soft">{r.subtitle}</p>{r.notes.map((n) => <p key={n} className="mt-2 max-w-3xl text-xs text-ink-soft">{n}</p>)}</header>
              {r.sections.map((s) => <section key={s.title}><h3 className="mb-2 text-sm font-semibold">{s.title}</h3>{s.rows.length ? <><div className="overflow-x-auto rounded-lg border" tabIndex={0} role="region" aria-label={s.title}><table className="w-full text-xs"><thead><tr className="border-b bg-muted text-left">{s.columns.map((c) => <th key={c} scope="col" className="px-3 py-2 font-medium whitespace-nowrap">{c}</th>)}</tr></thead><tbody>{s.rows.slice(0, SHOWN).map((row, i) => <tr key={i} className="border-b align-top last:border-0">{row.map((c, j) => <td key={j} className="min-w-24 px-3 py-2">{c}</td>)}</tr>)}</tbody></table></div>{s.rows.length > SHOWN && <p className="mt-2 text-xs text-ink-soft">Showing {SHOWN} of {plural(s.rows.length, 'row')}. Exports contain all of them.</p>}</> : <p className="text-sm text-ink-soft">None recorded.</p>}</section>)}
            </div>
          )}</Loaded>}
        </Card>
      </div>
    </Page>
  )
}
