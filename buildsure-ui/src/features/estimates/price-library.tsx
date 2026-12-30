import type { ColumnDef } from '@tanstack/react-table'
import { FileUp, Pencil, Plus, Tag, Trash2 } from 'lucide-react'
import { useRef, useState } from 'react'
import { DataTable } from '@/components/tables/data-table'
import { Button } from '@/components/ui/button'
import { Field, Input } from '@/components/ui/field'
import { ConfirmDialog, Dialog } from '@/components/ui/overlay'
import { Card, CardHeader, Empty, Loaded, Notice } from '@/components/ui/page'
import { api, unwrap, uploadFile, useAction, useApi } from '@/services/api'
import type { Price } from '@/types'
import { formatDate, plural } from '@/utils/format'
import { isAmount, money } from './money'

type Form = Omit<Price, 'updated_by' | 'updated_at'>
const blank: Form = { code: '', description: '', unit: 'EA', equipment: '', material: '', labor_hours: '', subcontract: '', source: '' }
const amounts = [['equipment', 'Equipment'], ['material', 'Material'], ['labor_hours', 'Labor hours'], ['subcontract', 'Subcontract']] as const

function PriceDialog({ price, onClose }: { price?: Price; onClose: () => void }) {
  const [form, setForm] = useState<Form>(price ? { ...price } : blank)
  const set = (key: keyof Form) => (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value })
  const save = useAction(() => {
    const { description, unit, source } = form
    const value = (key: 'equipment' | 'material' | 'labor_hours' | 'subcontract') => form[key] || '0'
    return unwrap(api.PUT('/api/v1/prices/{code}', { params: { path: { code: form.code.trim() } }, body: { description, unit, source, equipment: value('equipment'), material: value('material'), labor_hours: value('labor_hours'), subcontract: value('subcontract') } }))
  }, { success: 'Price saved', onSuccess: onClose })
  const wrong = amounts.some(([key]) => !isAmount(form[key]))
  return (
    <Dialog open title={price ? `Price of ${price.code}` : 'Add a price'} description="Approved estimates keep the price they were approved with." onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button busy={save.isPending} disabled={wrong || !form.code.trim() || form.code.includes('/') || !form.description.trim() || !form.unit.trim()} onClick={() => save.mutate(undefined)}>Save</Button></>}>
      <div className="grid grid-cols-2 gap-4">
        <Field label="Code" required hint="Use VAV, FCU, AHU… to fill counted lines">{(f) => <Input {...f} disabled={!!price} maxLength={40} value={form.code} onChange={set('code')} />}</Field>
        <Field label="Unit" required>{(f) => <Input {...f} maxLength={12} value={form.unit} onChange={set('unit')} />}</Field>
        <Field label="Description" required className="col-span-2">{(f) => <Input {...f} maxLength={300} value={form.description} onChange={set('description')} />}</Field>
        {amounts.map(([key, label]) => <Field key={key} label={`${label} per unit`} error={isAmount(form[key]) ? undefined : 'Enter a number, up to 4 decimals.'}>{(f) => <Input {...f} inputMode="decimal" value={form[key]} onChange={set(key)} />}</Field>)}
        <Field label="Source" hint="Such as a quote number and its date" className="col-span-2">{(f) => <Input {...f} maxLength={300} value={form.source} onChange={set('source')} />}</Field>
      </div>
    </Dialog>
  )
}

export function PriceLibrary() {
  const query = useApi('/api/v1/prices')
  const [editing, setEditing] = useState<Price | 'new' | null>(null)
  const [removing, setRemoving] = useState<Price | null>(null)
  const [problems, setProblems] = useState<string[]>([])
  const picker = useRef<HTMLInputElement>(null)
  const remove = useAction((code: string) => unwrap(api.DELETE('/api/v1/prices/{code}', { params: { path: { code } } })), { success: 'Price deleted', onSuccess: () => setRemoving(null) })
  const load = useAction((file: File) => { const body = new FormData(); body.append('file', file); return uploadFile<{ saved: number; problems: string[] }>('/api/v1/prices/import', body, () => undefined) }, { success: (r) => `${plural(r.saved, 'price')} saved`, onSuccess: (r) => setProblems(r.problems) })
  const columns: ColumnDef<Price>[] = [
    { accessorKey: 'code', header: 'Code', cell: ({ row: { original: p } }) => <span className="font-mono text-xs">{p.code}</span> },
    { accessorKey: 'description', header: 'Description', cell: ({ row: { original: p } }) => <div className="min-w-40">{p.description}<p className="text-xs text-ink-soft">{p.source}</p></div> },
    ...amounts.map(([key, label]): ColumnDef<Price> => ({ accessorKey: key, header: label, sortingFn: 'alphanumeric', cell: ({ row: { original: p } }) => (key === 'labor_hours' ? p[key] : money(p[key])), meta: { className: 'text-right tabular-nums' } })),
    { accessorKey: 'unit', header: 'Unit' },
    { accessorKey: 'updated_at', header: 'Changed', cell: ({ row: { original: p } }) => <span className="text-xs whitespace-nowrap text-ink-soft">{formatDate(p.updated_at)}, {p.updated_by.name}</span>, meta: { className: 'max-lg:hidden' } },
    { id: 'actions', header: () => <span className="sr-only">Actions</span>, enableSorting: false, cell: ({ row: { original: p } }) => <span className="flex justify-end"><Button variant="ghost" size="icon-sm" aria-label={`Edit ${p.code}`} onClick={() => setEditing(p)}><Pencil /></Button><Button variant="ghost" size="icon-sm" aria-label={`Delete ${p.code}`} onClick={() => setRemoving(p)}><Trash2 /></Button></span> },
  ]
  return (
    <Card>
      <CardHeader title="Price library" description="Your company’s own prices, shared by all projects. The software never invents a price." actions={<div className="flex gap-2"><input ref={picker} type="file" accept=".xlsx,.csv" className="hidden" aria-label="Price list" onChange={(e) => { const file = e.target.files?.[0]; if (file) load.mutate(file); e.target.value = '' }} /><Button variant="secondary" busy={load.isPending} onClick={() => picker.current?.click()}><FileUp />Import a list</Button><Button onClick={() => setEditing('new')}><Plus />Add a price</Button></div>} />
      {problems.length > 0 && <div className="px-5 pb-3"><Notice tone="warning" actions={<Button variant="secondary" onClick={() => setProblems([])}>Close</Button>}><p className="font-medium">These rows were not saved</p><ul>{problems.slice(0, 10).map((p) => <li key={p}>{p}</li>)}</ul>{problems.length > 10 && <p>And {problems.length - 10} more.</p>}</Notice></div>}
      <Loaded query={query}>{(prices) => <DataTable data={prices} columns={columns} rowId={(p) => p.code} label="Prices" searchLabel="Search prices" empty={<Empty icon={Tag} title="No prices yet">Add prices, or import an Excel or CSV list with the columns Code, Description, Unit, Equipment, Material, Labor hours, Subcontract and Source.</Empty>} />}</Loaded>
      {editing && <PriceDialog price={editing === 'new' ? undefined : editing} onClose={() => setEditing(null)} />}
      {removing && <ConfirmDialog open onClose={() => setRemoving(null)} title={`Delete the price of ${removing.code}?`} description="Estimates that already use it keep their amounts." action="Delete" busy={remove.isPending} onConfirm={() => remove.mutate(removing.code)} />}
    </Card>
  )
}
