import { Boxes, Download } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Field, Select } from '@/components/ui/field'
import { Card, CardHeader, Empty, Loaded, Notice } from '@/components/ui/page'
import { download, LIVE_LARGE, useApi } from '@/services/api'
import type { ModelImport } from '@/types'
import { formatDateTime, plural } from '@/utils/format'

const SHOWN = 200
const signed = (n: number) => (n > 0 ? `+${n}` : `${n}`)

function Table({ label, head, rows }: { label: string; head: string[]; rows: ReactNode[][] }) {
  return (
    <div className="max-h-[60vh] overflow-auto" tabIndex={0} role="region" aria-label={label}>
      <table className="w-full text-sm"><thead className="sticky top-0 bg-surface"><tr className="border-y text-left text-xs text-ink-soft">{head.map((h) => <th key={h} scope="col" className="px-4 py-2 font-medium whitespace-nowrap">{h}</th>)}</tr></thead>
        <tbody>{rows.slice(0, SHOWN).map((row, i) => <tr key={i} className="border-b last:border-0">{row.map((c, j) => <td key={j} className="px-4 py-2">{c}</td>)}</tr>)}</tbody></table>
      {rows.length > SHOWN && <p className="px-4 py-2 text-xs text-ink-soft">Showing {SHOWN} of {plural(rows.length, 'row')}. The Excel file holds all of them.</p>}
    </div>
  )
}

/** A read-only list for the shop. Nothing is sent to a machine or changed in a model. */
export function Parts({ imports, upload, canExport }: { imports: ModelImport[]; upload: ReactNode; canExport: boolean }) {
  const ready = imports.filter((i) => (i.summary as { state?: string }).state === 'DONE')
  const waiting = imports.some((i) => (i.summary as { state?: string }).state === 'QUEUED')
  const [pick, setPick] = useState('')
  const [older, setOlder] = useState('')
  const [busy, setBusy] = useState(false)
  const chosen = ready.find((i) => i.id === pick) ?? ready[0]
  const before = ready.find((i) => i.id === older && i.id !== chosen?.id)
  const query = useApi('/api/v1/coordination/models/{import_id}/parts', { params: { path: { import_id: chosen?.id ?? '' }, query: { compare_to: before?.id } } }, { enabled: !!chosen, refetchInterval: LIVE_LARGE })
  if (!chosen) return <Card>{waiting ? <Empty icon={Boxes} title="The model is being read">Large models take a few minutes.</Empty> : <Empty icon={Boxes} title="No model yet" action={upload}>Import an IFC file, which Revit and other BIM programs can save, to list its ducts, pipes, fittings and units.</Empty>}</Card>
  const save = async () => { setBusy(true); await download(`/api/v1/coordination/models/${chosen.id}/parts/export${before ? `?compare_to=${before.id}` : ''}`, 'parts-list.xlsx').catch((e: Error) => toast.error(e.message)); setBusy(false) }
  const name = (i: ModelImport) => `${i.filename}, ${formatDateTime(i.created_at)}`
  return (
    <div className="space-y-5">
      <Notice tone="warning">Preview for shop review. Lengths are as written in the model, without joint allowances. Not approved for fabrication.</Notice>
      <Card>
        <CardHeader title="Parts" actions={<div className="flex gap-2">{canExport && <Button variant="secondary" busy={busy} onClick={() => void save()}><Download />Excel</Button>}{upload}</div>} />
        <div className="grid gap-4 px-5 pb-4 sm:grid-cols-2">
          <Field label="Model">{(f) => <Select {...f} value={chosen.id} onChange={(e) => setPick(e.target.value)}>{ready.map((i) => <option key={i.id} value={i.id}>{name(i)}</option>)}</Select>}</Field>
          <Field label="Compare with">{(f) => <Select {...f} value={before?.id ?? ''} onChange={(e) => setOlder(e.target.value)}><option value="">No comparison</option>{ready.filter((i) => i.id !== chosen.id).map((i) => <option key={i.id} value={i.id}>{name(i)}</option>)}</Select>}</Field>
        </div>
        <Loaded query={query}>{(p) => <Table label="Parts" head={['Kind', 'Type', 'Size', 'System', 'Level', 'Count', ...(before ? ['Before', 'Change'] : []), 'Length (m)']} rows={p.parts.map((x) => [x.kind, x.description, x.size, x.system, x.level, x.count, ...(before ? [x.count_before, signed(x.count - (x.count_before ?? 0))] : []), x.length_m ?? '—'])} />}</Loaded>
      </Card>
      <Loaded query={query}>{(p) => <Card><CardHeader title="Cut list" description={`${plural(p.cut_count, 'straight piece')} with a length in the model`} />{p.cuts.length ? <Table label="Cut list" head={['Type', 'Size', 'System', 'Level', 'Length (mm)', 'Model ID']} rows={p.cuts.map((x) => [x.description, x.size, x.system, x.level, x.length_mm.toLocaleString(), <span key="id" className="font-mono text-xs">{x.guid}</span>])} /> : <Empty title="The model states no lengths" />}</Card>}</Loaded>
    </div>
  )
}
