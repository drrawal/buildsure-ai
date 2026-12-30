import { Copy, Download, ListPlus, Plus, Save, Trash2, UserCheck } from 'lucide-react'
import { useState } from 'react'
import { useNavigate, useParams } from 'react-router'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Checkbox, Field, Input, Select, Textarea } from '@/components/ui/field'
import { ConfirmDialog, Dialog } from '@/components/ui/overlay'
import { Card, CardHeader, Empty, ErrorState, LoadingRows, Notice } from '@/components/ui/page'
import { useCan } from '@/hooks/session'
import { api, download, loadError, unwrap, useAction, useApi } from '@/services/api'
import type { Estimate } from '@/types'
import { cn } from '@/utils/cn'
import { formatDate } from '@/utils/format'
import { EstimateBadge, NewEstimate } from './estimates-page'
import { isAmount, money } from './money'

const rateNames = [['labor_rate', 'Labor rate per hour'], ['tax_percent', 'Tax on equipment and material, %'], ['escalation_percent', 'Escalation, %'], ['contingency_percent', 'Contingency, %'], ['markup_percent', 'Markup, %']] as const
const amounts = [['equipment', 'Equipment'], ['material', 'Material'], ['labor_hours', 'Hours'], ['subcontract', 'Subcontract']] as const
const bases = { TAKEOFF: 'Counted on drawings', MEASURED: 'Measured', MODEL: 'From the model', ALLOWANCE: 'Allowance' } as const
type Line = Pick<Estimate['lines'][number], 'description' | 'level' | 'basis' | 'symbol_class' | 'quantity' | 'unit' | 'equipment' | 'material' | 'labor_hours' | 'subcontract' | 'source'> & { key: string; total?: string }

interface Draft { name: string; notes: string; rates: Record<(typeof rateNames)[number][0], string>; lines: Line[] }
const toDraft = (e: Estimate): Draft => ({ name: e.name, notes: e.notes, rates: { ...e.rates }, lines: e.lines.map((x) => ({ ...x, key: x.id })) })

const toInput = (x: Line) => ({
  description: x.description, level: x.level, basis: x.basis, symbol_class: x.symbol_class, unit: x.unit, source: x.source,
  quantity: x.quantity || '0', equipment: x.equipment || '0', material: x.material || '0', labor_hours: x.labor_hours || '0', subcontract: x.subcontract || '0',
})

function Editor({ estimate, projectId }: { estimate: Estimate; projectId: string }) {
  const navigate = useNavigate()
  const can = useCan(projectId)
  const locked = estimate.status === 'APPROVED'
  // Unsaved changes live here; until there are some, the page shows what the server has.
  const [edited, setEdited] = useState<Draft | null>(null)
  const [ask, setAsk] = useState<'approve' | 'copy' | 'delete' | null>(null)
  const [read, setRead] = useState(false)
  const [exporting, setExporting] = useState(false)
  const draft = edited ?? toDraft(estimate)
  const path = { params: { path: { estimate_id: estimate.id } } }
  const setLine = (key: string, change: Partial<Line>) => setEdited({ ...draft, lines: draft.lines.map((x) => (x.key === key ? { ...x, ...change } : x)) })
  const save = useAction(() => unwrap(api.PUT('/api/v1/estimates/{estimate_id}', { ...path, body: { name: draft.name.trim(), notes: draft.notes, rates: draft.rates, lines: draft.lines.map(toInput) } })), { success: 'Estimate saved', onSuccess: () => setEdited(null) })
  const fill = useAction(() => unwrap(api.POST('/api/v1/estimates/{estimate_id}/fill', path)), { success: 'Counts and prices filled in' })
  const approve = useAction(() => unwrap(api.POST('/api/v1/estimates/{estimate_id}/approve', { ...path, body: { warnings_read: read } })), { success: 'Estimate approved', onSuccess: () => setAsk(null) })
  const remove = useAction(() => unwrap(api.DELETE('/api/v1/estimates/{estimate_id}', path)), { success: 'Draft deleted', onSuccess: () => void navigate(`/projects/${projectId}/estimates`) })
  const wrong = !draft.name.trim() || rateNames.some(([k]) => !isAmount(draft.rates[k])) || draft.lines.some((x) => !x.description.trim() || !x.unit.trim() || !isAmount(x.quantity) || amounts.some(([k]) => !isAmount(x[k])))
  const saveFile = async () => { setExporting(true); await download(`/api/v1/estimates/${estimate.id}/export`, `${estimate.name}.xlsx`).catch((e: Error) => toast.error(e.message)); setExporting(false) }
  const cell = 'h-8 px-2 text-sm'
  const t = estimate.totals
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3"><h2 className="text-xl font-semibold">{estimate.name}</h2><EstimateBadge status={estimate.status} />{estimate.approved_by && <span className="text-sm text-ink-soft">{estimate.approved_by.name}, {formatDate(estimate.approved_at)}</span>}</div>
        <div className="flex flex-wrap gap-2">
          {can('report.export') && <Button variant="secondary" busy={exporting} disabled={!!edited} onClick={() => void saveFile()}><Download />Excel</Button>}
          <Button variant="secondary" disabled={!!edited} onClick={() => setAsk('copy')}><Copy />Copy</Button>
          {!locked && <><Button variant="secondary" disabled={!!edited} onClick={() => setAsk('delete')}><Trash2 />Delete</Button>{edited ? <><Button variant="secondary" onClick={() => setEdited(null)}>Undo changes</Button><Button busy={save.isPending} disabled={wrong} onClick={() => save.mutate(undefined)}><Save />Save</Button></> : <Button onClick={() => { setRead(false); setAsk('approve') }}><UserCheck />Approve</Button>}</>}
        </div>
      </div>
      {estimate.warnings.length > 0 && <Notice tone="warning"><p className="font-medium">Check before use</p><ul className="list-disc pl-5">{estimate.warnings.map((w) => <li key={w}>{w}</li>)}</ul></Notice>}
      <Card>
        <CardHeader title="Lines" description={locked ? 'Quantities and prices are fixed.' : 'Counted quantities follow the accepted counts until the estimate is approved.'} actions={!locked && <div className="flex gap-2"><Button variant="secondary" busy={fill.isPending} disabled={!!edited} onClick={() => fill.mutate(undefined)}><ListPlus />Fill from counts and prices</Button><Button variant="secondary" onClick={() => setEdited({ ...draft, lines: [...draft.lines, { key: crypto.randomUUID(), description: '', level: '', basis: 'MEASURED', symbol_class: '', quantity: '', unit: 'LF', equipment: '', material: '', labor_hours: '', subcontract: '', source: '' }] })}><Plus />Add a line</Button></div>} />
        {draft.lines.length === 0 ? <Empty title="No lines yet">Fill the lines from accepted counts, or add one by hand.</Empty> : (
          <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Estimate lines"><table className="w-full text-sm">
            <thead><tr className="border-y bg-muted/60 text-left text-xs text-ink-soft">{['Description', 'Level', 'Quantity from', 'Quantity', 'Unit'].map((h) => <th key={h} scope="col" className="px-3 py-2 font-medium">{h}</th>)}{amounts.map(([k, label]) => <th key={k} scope="col" className="px-3 py-2 text-right font-medium">{label} / unit</th>)}<th scope="col" className="px-3 py-2 text-right font-medium">Total</th>{!locked && <th><span className="sr-only">Remove</span></th>}</tr></thead>
            <tbody>{draft.lines.map((x, n) => {
              const name = (what: string) => `${what}, line ${n + 1}`
              const counted = x.basis === 'TAKEOFF'
              return locked ? (
                <tr key={x.key} className="border-b last:border-0"><td className="px-3 py-2.5">{x.description}<p className="text-xs text-ink-soft">{x.source}</p></td><td className="px-3">{x.level || '—'}</td><td className="px-3">{bases[x.basis]}</td><td className="px-3 text-right tabular-nums">{x.quantity}</td><td className="px-3">{x.unit}</td>{amounts.map(([k]) => <td key={k} className="px-3 text-right tabular-nums">{x[k]}</td>)}<td className="px-3 text-right font-medium tabular-nums">{money(x.total ?? '0')}</td></tr>
              ) : (
                <tr key={x.key} className="border-b align-top last:border-0">
                  <td className="min-w-56 px-3 py-2"><Input aria-label={name('Description')} aria-invalid={!x.description.trim() || undefined} className={cell} maxLength={300} value={x.description} onChange={(e) => setLine(x.key, { description: e.target.value })} />{x.source && <p className="mt-1 max-w-64 text-xs text-ink-soft">{x.source}</p>}</td>
                  <td className="min-w-28 px-3 py-2">{counted ? <span className="leading-8">{x.level || '—'}</span> : <Input aria-label={name('Level')} className={cell} maxLength={60} value={x.level} onChange={(e) => setLine(x.key, { level: e.target.value })} />}</td>
                  <td className="min-w-36 px-3 py-2">{counted ? <span className="leading-8 whitespace-nowrap">{bases.TAKEOFF}</span> : <Select aria-label={name('Quantity from')} className={cell} value={x.basis} onChange={(e) => setLine(x.key, { basis: e.target.value as Line['basis'] })}>{(['MEASURED', 'MODEL', 'ALLOWANCE'] as const).map((b) => <option key={b} value={b}>{bases[b]}</option>)}</Select>}</td>
                  <td className="min-w-24 px-3 py-2">{counted ? <span className="block text-right leading-8 tabular-nums">{x.quantity}</span> : <Input aria-label={name('Quantity')} aria-invalid={!isAmount(x.quantity) || undefined} inputMode="decimal" className={cn(cell, 'text-right')} value={x.quantity} onChange={(e) => setLine(x.key, { quantity: e.target.value })} />}</td>
                  <td className="min-w-16 px-3 py-2"><Input aria-label={name('Unit')} className={cell} maxLength={12} value={x.unit} onChange={(e) => setLine(x.key, { unit: e.target.value })} /></td>
                  {amounts.map(([k, label]) => <td key={k} className="min-w-28 px-3 py-2"><Input aria-label={name(`${label} per unit`)} aria-invalid={!isAmount(x[k]) || undefined} inputMode="decimal" className={cn(cell, 'text-right')} value={x[k]} onChange={(e) => setLine(x.key, { [k]: e.target.value, source: x.source.startsWith('Price library') ? 'Entered by hand' : x.source })} /></td>)}
                  <td className="px-3 text-right leading-12 font-medium whitespace-nowrap tabular-nums">{edited ? <span className="font-normal text-ink-soft">Save first</span> : money(x.total ?? '0')}</td>
                  <td className="py-2 pr-3"><Button variant="ghost" size="icon-sm" aria-label={name('Remove')} onClick={() => setEdited({ ...draft, lines: draft.lines.filter((y) => y.key !== x.key) })}><Trash2 /></Button></td>
                </tr>
              )
            })}</tbody></table></div>
        )}
      </Card>
      <div className="grid items-start gap-5 lg:grid-cols-3">
        <Card><CardHeader title="Rates" /><div className="space-y-3 px-5 pb-5">{rateNames.map(([k, label]) => <Field key={k} label={label} error={isAmount(draft.rates[k]) ? undefined : 'Enter a number.'}>{(f) => <Input {...f} inputMode="decimal" disabled={locked} value={draft.rates[k]} onChange={(e) => setEdited({ ...draft, rates: { ...draft.rates, [k]: e.target.value } })} />}</Field>)}</div></Card>
        <Card><CardHeader title="Total" description={edited ? 'Shows the last saved version.' : undefined} />
          <dl className="space-y-1.5 px-5 pb-5 text-sm">{([['Equipment', t.equipment], ['Material', t.material], [`Labor (${t.hours} hours)`, t.labor], ['Subcontract', t.subcontract], ['Direct cost', t.direct], ['Tax', t.tax], ['Escalation', t.escalation], ['Contingency', t.contingency], ['Markup', t.markup], ['Building total', t.total]] as const).map(([label, value]) => <div key={label} className={cn('flex justify-between gap-4', ['Direct cost', 'Building total'].includes(label) && 'border-t pt-1.5 font-semibold')}><dt>{label}</dt><dd className="tabular-nums">{money(value)}</dd></div>)}</dl>
        </Card>
        <div className="space-y-5">
          <Card><CardHeader title="Direct cost by level" /><dl className="space-y-1.5 px-5 pb-5 text-sm">{estimate.levels.map((x) => <div key={x.level} className="flex justify-between gap-4"><dt>{x.level || 'Whole building'}</dt><dd className="tabular-nums">{money(x.total)}</dd></div>)}<div className="flex justify-between gap-4 border-t pt-1.5 font-semibold"><dt>All levels</dt><dd className="tabular-nums">{money(t.direct)}</dd></div></dl></Card>
          <Card><CardHeader title="Assumptions and exclusions" /><div className="px-5 pb-5"><Textarea aria-label="Assumptions and exclusions" disabled={locked} maxLength={5000} value={draft.notes} onChange={(e) => setEdited({ ...draft, notes: e.target.value })} /></div></Card>
        </div>
      </div>
      {ask === 'copy' && <NewEstimate projectId={projectId} copyOf={estimate} onClose={() => setAsk(null)} />}
      {ask === 'delete' && <ConfirmDialog open title={`Delete ${estimate.name}?`} description="Only drafts can be deleted. This cannot be undone." action="Delete" busy={remove.isPending} onClose={() => setAsk(null)} onConfirm={() => remove.mutate(undefined)} />}
      {ask === 'approve' && <Dialog open title={`Approve ${estimate.name}?`} description={`Building total ${money(t.total)}. After approval nothing in it can change, and it is recorded under your name.`} onClose={() => setAsk(null)} footer={<><Button variant="secondary" onClick={() => setAsk(null)}>Cancel</Button><Button busy={approve.isPending} disabled={estimate.warnings.length > 0 && !read} onClick={() => approve.mutate(undefined)}>Approve</Button></>}>{estimate.warnings.length > 0 && <div className="space-y-4"><ul className="list-disc space-y-1 pl-5 text-sm">{estimate.warnings.map((w) => <li key={w}>{w}</li>)}</ul><Checkbox label="I have checked these points" checked={read} onChange={(e) => setRead(e.target.checked)} /></div>}</Dialog>}
    </div>
  )
}

export function EstimatePage() {
  const { projectId = '', estimateId = '' } = useParams()
  const query = useApi('/api/v1/estimates/{estimate_id}', { params: { path: { estimate_id: estimateId } } })
  const failure = loadError(query)
  if (failure) return <ErrorState error={failure} />
  return query.data ? <Editor key={query.data.id} estimate={query.data} projectId={projectId} /> : <LoadingRows />
}
