import { GitCompareArrows } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'
import { Page } from '@/app/layouts/app-shell'
import { sourceLink } from '@/components/evidence/value-card'
import { Field, Select } from '@/components/ui/field'
import { Badge, Card, CardHeader, Empty, Loaded, Notice, PageHeader } from '@/components/ui/page'
import { FindingBadge, RfiBadge, SubmittalBadge } from '@/components/ui/status'
import { byProject, useProjectId } from '@/hooks/session'
import { useApi } from '@/services/api'
import type { Value } from '@/types'
import { DrawingCompare } from './drawing-compare'
import { plural, words } from '@/utils/format'

const tone = { ADDED: 'success', REMOVED: 'danger', CHANGED: 'info' } as const
const Side = ({ value }: { value: Value | null }) => (value ? <Link className="font-mono text-primary-text hover:underline" to={sourceLink(value)}>{value.display}</Link> : <span className="text-ink-soft">Not present</span>)

function Comparison({ documentId, picker }: { documentId: string; picker: React.ReactNode }) {
  const [params, setParams] = useSearchParams()
  const document = useApi('/api/v1/documents/{document_id}', { params: { path: { document_id: documentId } } })
  const revisions = document.data?.revisions ?? []
  const newId = params.get('new') ?? revisions[0]?.id ?? ''
  const oldId = params.get('old') ?? revisions[1]?.id ?? ''
  const diff = useApi('/api/v1/revisions/compare', { params: { query: { old_id: oldId, new_id: newId } } }, { enabled: !!oldId && !!newId && oldId !== newId })
  const pick = (key: string, value: string) => setParams({ document: documentId, old: oldId, new: newId, [key]: value })
  const options = revisions.map((r) => <option key={r.id} value={r.id}>Revision {r.label}</option>)
  return (
    <div className="space-y-6">
      <Card className="flex flex-wrap items-end gap-4 px-5 py-4">
        {picker}
        <Field label="Earlier revision" className="w-44">{(f) => <Select {...f} value={oldId} onChange={(e) => pick('old', e.target.value)}>{options}</Select>}</Field>
        <Field label="Later revision" className="w-44">{(f) => <Select {...f} value={newId} onChange={(e) => pick('new', e.target.value)}>{options}</Select>}</Field>
        {diff.data && <p className="pb-2 text-sm text-ink-soft">{plural(diff.data.value_changes.length, 'value change')}, {plural(diff.data.text_changes.length, 'text change')}, {plural(diff.data.affected_submittals.length, 'submittal')} to check</p>}
      </Card>
      {oldId === newId ? <Card><Empty title="Choose two different revisions" /></Card> : <Loaded query={diff}>{(d) => <>
        {(d.equipment_added.length > 0 || d.equipment_removed.length > 0) && <Notice tone="warning">{d.equipment_added.length > 0 && `Equipment added: ${d.equipment_added.join(', ')}. `}{d.equipment_removed.length > 0 && `Equipment removed: ${d.equipment_removed.join(', ')}.`}</Notice>}
        <DrawingCompare key={`${d.old.id}-${d.new.id}`} documentId={d.document_id} title={d.document_title} projectId={d.project_id} old={d.old} latest={d.new} />
        <Card><CardHeader title="Changed values" description={d.equipment_changed.length ? `Equipment affected: ${d.equipment_changed.join(', ')}` : undefined} />
          {d.value_changes.length ? <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Changed values"><table className="w-full text-sm"><thead><tr className="border-b text-left text-xs text-ink-soft">{['Unit', 'Property', `Revision ${d.old.label}`, `Revision ${d.new.label}`, 'Change'].map((h) => <th key={h} scope="col" className="px-5 py-2.5 font-medium">{h}</th>)}</tr></thead><tbody>{d.value_changes.map((c, i) => <tr key={i} className="border-b last:border-0"><td className="px-5 py-2.5 font-mono">{c.equipment_tag ?? 'All'}</td><td className="px-5 py-2.5">{c.property_label}</td><td className="px-5 py-2.5"><Side value={c.old} /></td><td className="px-5 py-2.5"><Side value={c.new} /></td><td className="px-5 py-2.5"><Badge tone={tone[c.kind]}>{words(c.kind)}</Badge></td></tr>)}</tbody></table></div> : <p className="p-5 text-sm text-ink-soft">No extracted values changed. Read the text changes below.</p>}
        </Card>
        <Card><CardHeader title="May be affected" description="Nothing is changed automatically. Earlier results and approvals stay as recorded." />
          {d.affected_submittals.length + d.affected_rfis.length ? <ul className="divide-y">
            {d.affected_submittals.map((a) => <li key={a.submittal.id} className="space-y-2 px-5 py-4 text-sm"><div className="flex flex-wrap items-center gap-3"><Link className="font-medium hover:underline" to={`/submittals/${a.submittal.id}`}>{a.submittal.number} {a.submittal.title}</Link><SubmittalBadge status={a.submittal.status} /></div><p>{a.recommendation}</p>{a.findings.length > 0 && <ul className="flex flex-wrap gap-x-5 gap-y-1.5">{a.findings.map((f) => <li key={f.id} className="flex items-center gap-2"><Link className="hover:underline" to={`/submittals/${a.submittal.id}/review?finding=${f.id}`}>{f.equipment_tag} {f.property_label}</Link><FindingBadge status={f.status} /></li>)}</ul>}</li>)}
            {d.affected_rfis.map((r) => <li key={r.id} className="flex items-center gap-3 px-5 py-3 text-sm"><Link className="font-medium hover:underline" to={`/rfis/${r.id}`}>{r.number} {r.subject}</Link><RfiBadge status={r.status} /><span className="text-ink-soft">refers to revision {d.old.label}</span></li>)}
          </ul> : <p className="p-5 text-sm text-ink-soft">No submittal or RFI uses revision {d.old.label}.</p>}
        </Card>
        <Card><CardHeader title="Text changes" />
          <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Text changes"><div className="grid min-w-[40rem] grid-cols-2 text-xs"><div className="border-r border-b px-5 py-2 text-ink-soft">Revision {d.old.label}</div><div className="border-b px-5 py-2 text-ink-soft">Revision {d.new.label}</div>
            {d.text_changes.map((c, i) => <div key={i} className="contents"><div className="border-r border-b px-5 py-2.5">{c.old_text && <><span className="text-ink-soft">p. {c.old_page}</span><del className="mt-0.5 block rounded bg-danger-soft px-2 py-1 font-mono whitespace-pre-wrap no-underline">{c.old_text}</del></>}</div><div className="border-b px-5 py-2.5">{c.new_text && <><span className="text-ink-soft">p. {c.new_page}</span><ins className="mt-0.5 block rounded bg-success-soft px-2 py-1 font-mono whitespace-pre-wrap no-underline">{c.new_text}</ins></>}</div></div>)}
          </div></div>
          {!d.text_changes.length && <p className="p-5 text-sm text-ink-soft">The text is identical. Changed lines and symbols are listed for each page above.</p>}
        </Card>
      </>}</Loaded>}
    </div>
  )
}

export function RevisionCompare() {
  const projectId = useProjectId()
  const [params, setParams] = useSearchParams()
  const documents = useApi('/api/v1/documents', byProject(projectId))
  const impacts = useApi('/api/v1/revisions/impacts', byProject(projectId))
  return <Loaded query={documents}>{(all) => {
    const revised = all.filter((d) => d.revision_count > 1 && !d.purged)
    const chosen = params.get('document') ?? revised[0]?.id
    if (!chosen) return <Card><Empty icon={GitCompareArrows} title="No document has more than one revision">Upload a new revision from the Documents page, and the changes appear here.</Empty></Card>
    const picker = <Field label="Document" className="min-w-60 flex-1">{(f) => <Select {...f} value={chosen} onChange={(e) => setParams({ document: e.target.value })}>{revised.map((d) => <option key={d.id} value={d.id}>{d.title} ({d.project_name})</option>)}</Select>}</Field>
    return (
      <div className="space-y-6">
        {!!impacts.data?.length && <Notice tone="warning">{plural(impacts.data.length, 'submittal uses', 'submittals use')} an older revision: {impacts.data.map((i) => `${i.submittal.number} uses ${i.document_title} rev ${i.reviewed_revision_label}, latest is ${i.latest_revision_label}`).join('; ')}.</Notice>}
        <Comparison key={chosen} documentId={chosen} picker={picker} />
      </div>
    )
  }}</Loaded>
}
export const RevisionsPage = () => <Page><PageHeader title="Revision intelligence" description="What changed between two revisions, and which reviews may need another look." /><RevisionCompare /></Page>
