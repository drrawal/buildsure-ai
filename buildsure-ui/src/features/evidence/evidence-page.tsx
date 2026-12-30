import { ArrowUpRight, Pencil } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { CorrectionDialog } from '@/components/evidence/correction-dialog'
import { sourceLink } from '@/components/evidence/value-card'
import { PdfViewer } from '@/components/pdf/pdf-viewer'
import { Button } from '@/components/ui/button'
import { Breadcrumbs, Details, Loaded } from '@/components/ui/page'
import { FindingBadge, VerificationBadge } from '@/components/ui/status'
import { toHighlight } from '@/features/documents/document-page'
import { useCan } from '@/hooks/session'
import { useApi } from '@/services/api'
import { formatDateTime } from '@/utils/format'

const readers: Record<string, string> = { pdfplumber: 'PDF text and tables', rapidocr: 'OCR of a scanned page' }

export function EvidencePage() {
  const { valueId = '' } = useParams()
  const query = useApi('/api/v1/evidence/{value_id}', { params: { path: { value_id: valueId } } })
  const can = useCan(query.data?.project_id)
  const [editing, setEditing] = useState(false)
  const [page, setPage] = useState<number | null>(null)
  return (
    <Loaded query={query}>{({ value: v, findings }) => (
      <div className="flex h-full flex-col lg:flex-row">
        <section aria-label="Evidence" className="w-full shrink-0 space-y-6 overflow-y-auto border-r bg-surface p-5 lg:w-[26rem]">
          <div>
            <Breadcrumbs items={[{ label: v.source.document_title, to: sourceLink(v) }, { label: 'Evidence' }]} />
            <h1 className="mt-2 text-sm text-ink-soft">{v.equipment_tag && `${v.equipment_tag}, `}{v.property_label}</h1>
            <p className="font-mono text-2xl font-semibold">{v.display}</p>
            <div className="mt-3 flex flex-wrap gap-2">
              {can('value.correct') && v.correctable && <Button onClick={() => setEditing(true)}><Pencil />Correct or confirm</Button>}
              <Button asChild variant="secondary"><Link to={sourceLink(v)}><ArrowUpRight />Open in document</Link></Button>
            </div>
          </div>
          <div><h2 className="mb-2 text-sm font-semibold">Verification</h2><VerificationBadge status={v.verification} /><p className="mt-2 text-sm">{v.corrected ? 'A person checked this value against the source.' : v.verification_detail}</p>
            <p className="mt-2 text-xs text-ink-soft">{v.model_confidence === null ? 'No model was used to read this value, so there is no model confidence.' : `Reader confidence for the page: ${Math.round(v.model_confidence * 100)}%. Confidence is the reader’s own estimate and is not verification.`}</p></div>
          <Details items={[
            ['Extracted text', <q key="t" className="font-mono">{v.raw_text}</q>], ['Value', <span key="v" className="font-mono">{v.value}</span>], ['Unit', v.unit], ['Conditions', Object.entries(v.conditions).map(([k, x]) => `${k.replaceAll('_', ' ')}: ${x}`).join(', ')],
            ['Document', v.source.document_title], ['Revision', v.source.revision_label], ['Page', v.source.page_number], ['Region', <span key="b" className="font-mono text-xs">{v.bbox.map((n) => n.toFixed(1)).join(', ')}</span>], ['Read by', readers[v.method] ?? v.method], ['Checked by', v.verification_method],
          ]} />
          <div><h2 className="mb-2 text-sm font-semibold">Used in</h2>{findings.length ? <ul className="space-y-2">{findings.map((f) => <li key={f.id}><Link to={`/submittals/${f.submittal_id}/review?finding=${f.id}`} className="flex items-center justify-between gap-3 rounded-lg border p-3 text-sm hover:bg-muted"><span>{f.property_label}<span className="block font-mono text-xs text-ink-soft">{f.rule.rule_id} v{f.rule.version}</span></span><FindingBadge status={f.status} /></Link></li>)}</ul> : <p className="text-sm text-ink-soft">No current finding uses this value.</p>}</div>
          {v.corrections.length > 0 && <div><h2 className="mb-2 text-sm font-semibold">Corrections</h2><ol className="space-y-3">{[...v.corrections].reverse().map((c) => <li key={c.id} className="text-sm"><span className="font-mono">{c.old_value} {c.old_unit} → {c.new_value} {c.new_unit}</span><p>{c.reason}</p><p className="text-xs text-ink-soft">{c.user.name}, {formatDateTime(c.created_at)}</p></li>)}</ol></div>}
          {editing && <CorrectionDialog value={v} onClose={() => setEditing(false)} />}
        </section>
        <section aria-label="Source document" className="min-h-[70vh] min-w-0 flex-1 lg:min-h-0"><PdfViewer documentId={v.source.document_id} revisionId={v.source.revision_id} page={page ?? v.source.page_number} onPage={setPage} highlights={[toHighlight(v)]} activeId={v.id} /></section>
      </div>
    )}</Loaded>
  )
}
