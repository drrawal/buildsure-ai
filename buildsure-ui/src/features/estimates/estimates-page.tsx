import type { ColumnDef } from '@tanstack/react-table'
import { Calculator, FileText, Plus, UserCheck } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { DataTable } from '@/components/tables/data-table'
import { Button } from '@/components/ui/button'
import { Field, Input } from '@/components/ui/field'
import { Dialog } from '@/components/ui/overlay'
import { Badge, Card, CardHeader, Empty, Loaded, TabList, TabPanel, Tabs } from '@/components/ui/page'
import { api, unwrap, useAction, useApi } from '@/services/api'
import type { Estimate } from '@/types'
import { formatDate } from '@/utils/format'
import { money } from './money'
import { PriceLibrary } from './price-library'

type Row = Pick<Estimate, 'id' | 'project_id' | 'name' | 'status' | 'total' | 'created_by' | 'created_at' | 'approved_by' | 'approved_at'>

export const EstimateBadge = ({ status }: { status: Row['status'] }) => status === 'APPROVED' ? <Badge tone="success" icon={UserCheck}>Approved</Badge> : <Badge icon={FileText}>Draft</Badge>

export function NewEstimate({ projectId, copyOf, onClose }: { projectId: string; copyOf?: Row; onClose: () => void }) {
  const navigate = useNavigate()
  const [name, setName] = useState(copyOf ? `${copyOf.name} (copy)` : '')
  const save = useAction(() => unwrap(api.POST('/api/v1/estimates', { body: { project_id: projectId, name: name.trim(), copy_of: copyOf?.id ?? null } })), { success: 'Estimate created', onSuccess: (e) => { onClose(); void navigate(`/projects/${projectId}/estimates/${e.id}`) } })
  return <Dialog open title={copyOf ? 'Copy this estimate' : 'New estimate'} description={copyOf ? 'The copy is a draft. Its quantities follow the counts of today.' : undefined} onClose={onClose} footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button busy={save.isPending} disabled={!name.trim()} onClick={() => save.mutate(undefined)}>Create</Button></>}><Field label="Name" required>{(f) => <Input {...f} autoFocus maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />}</Field></Dialog>
}

export function EstimatesPage() {
  const { projectId = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const [adding, setAdding] = useState(false)
  const query = useApi('/api/v1/estimates', { params: { query: { project_id: projectId } } })
  const columns: ColumnDef<Row>[] = [
    { accessorKey: 'name', header: 'Estimate', cell: ({ row: { original: e } }) => <Link className="font-medium hover:underline" to={`/projects/${projectId}/estimates/${e.id}`}>{e.name}</Link> },
    { accessorKey: 'status', header: 'Status', cell: ({ row: { original: e } }) => <EstimateBadge status={e.status} /> },
    { accessorKey: 'total', header: 'Building total', sortingFn: 'alphanumeric', cell: ({ row: { original: e } }) => money(e.total), meta: { className: 'text-right tabular-nums' } },
    { accessorKey: 'created_at', header: 'Created', cell: ({ row: { original: e } }) => <span className="text-ink-soft">{formatDate(e.created_at)}, {e.created_by.name}</span>, meta: { className: 'max-md:hidden' } },
    { id: 'approved', header: 'Approved', accessorFn: (e) => e.approved_at ?? '', cell: ({ row: { original: e } }) => e.approved_by ? `${formatDate(e.approved_at)}, ${e.approved_by.name}` : '—', meta: { className: 'max-md:hidden' } },
  ]
  return (
    <Tabs value={params.get('view') === 'prices' ? 'prices' : 'estimates'} onValueChange={(v) => setParams(v === 'prices' ? { view: v } : {}, { replace: true })}>
      <TabList label="Estimating" items={[{ value: 'estimates', label: 'Estimates' }, { value: 'prices', label: 'Price library' }]} />
      <TabPanel value="estimates"><Card>
        <CardHeader title="Estimates" description="Quantities come from accepted counts. Prices come from your price library." actions={<Button onClick={() => setAdding(true)}><Plus />New estimate</Button>} />
        <Loaded query={query}>{(rows) => <DataTable data={rows} columns={columns} rowId={(e) => e.id} label="Estimates" empty={<Empty icon={Calculator} title="No estimates yet">Accept counts on the Takeoff page first, then create an estimate.</Empty>} />}</Loaded>
      </Card></TabPanel>
      <TabPanel value="prices"><PriceLibrary /></TabPanel>
      {adding && <NewEstimate projectId={projectId} onClose={() => setAdding(false)} />}
    </Tabs>
  )
}
