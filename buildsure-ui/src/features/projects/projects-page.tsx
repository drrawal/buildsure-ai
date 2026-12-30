import { createColumnHelper } from '@tanstack/react-table'
import { Plus } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { Page } from '@/app/layouts/app-shell'
import { StatusBar } from '@/components/charts/status-bar'
import { DataTable } from '@/components/tables/data-table'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/field'
import { Card, Empty, Loaded, PageHeader, Person } from '@/components/ui/page'
import { ProjectBadge } from '@/components/ui/status'
import { useCan } from '@/hooks/session'
import { useApi } from '@/services/api'
import type { Project } from '@/types'
import { formatDate, words } from '@/utils/format'
import { ProjectForm } from './project-form'

const col = createColumnHelper<Project>()
const columns = [
  col.accessor((p) => `${p.name} ${p.number}`, { id: 'name', header: 'Project', cell: ({ row: { original: p } }) => <Link to={`/projects/${p.id}`} className="block min-w-48"><span className="font-medium hover:underline">{p.name}</span><span className="block font-mono text-xs text-ink-soft">{p.number}</span></Link> }),
  col.accessor('status', { header: 'Status', cell: (c) => <ProjectBadge status={c.getValue()} /> }),
  col.accessor((p) => words(p.type), { id: 'type', header: 'Type' }),
  col.accessor('location', { header: 'Location' }),
  col.accessor((p) => p.manager?.name ?? '', { id: 'manager', header: 'Manager', cell: ({ row }) => <Person user={row.original.manager} /> }),
  col.accessor((p) => p.completion_date ?? '', { id: 'completion', header: 'Completion', cell: (c) => <span className="whitespace-nowrap">{formatDate(c.getValue())}</span> }),
  col.display({ id: 'results', header: 'Results', cell: ({ row }) => <StatusBar counts={row.original.finding_counts ?? {}} compact /> }),
]

export function ProjectsPage() {
  const projects = useApi('/api/v1/projects')
  const [creating, setCreating] = useState(false)
  const [status, setStatus] = useState('')
  const [type, setType] = useState('')
  const can = useCan()
  const navigate = useNavigate()
  const create = can('project.create') && <Button onClick={() => setCreating(true)}><Plus />New project</Button>
  return (
    <Page>
      <PageHeader title="Projects" actions={create} />
      <Card><Loaded query={projects}>{(all) => (
        <DataTable label="Projects" data={all.filter((p) => (!status || p.status === status) && (!type || p.type === type))} columns={columns as never} rowId={(p) => p.id} searchLabel="Search projects" onRowClick={(p) => void navigate(`/projects/${p.id}`)}
          filters={<>
            <Select aria-label="Status" className="w-auto" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">Any status</option>{[...new Set(all.map((p) => p.status))].map((s) => <option key={s} value={s}>{words(s)}</option>)}</Select>
            <Select aria-label="Type" className="w-auto" value={type} onChange={(e) => setType(e.target.value)}><option value="">Any type</option>{[...new Set(all.map((p) => p.type))].map((s) => <option key={s} value={s}>{words(s)}</option>)}</Select>
          </>}
          empty={all.length ? <Empty title="No projects match these filters" /> : <Empty title="No projects yet" action={create}>Create a project, or ask to be added to one.</Empty>} />
      )}</Loaded></Card>
      {creating && <ProjectForm onClose={() => setCreating(false)} onSaved={(id) => void navigate(`/projects/${id}`)} />}
    </Page>
  )
}
