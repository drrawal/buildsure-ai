import { useEffect } from 'react'
import { NavLink, Outlet, useParams } from 'react-router'
import { Page } from '@/app/layouts/app-shell'
import { Breadcrumbs, ErrorState, LoadingRows } from '@/components/ui/page'
import { ProjectBadge } from '@/components/ui/status'
import { useProject } from '@/hooks/session'
import { loadError } from '@/services/api'
import { useUi } from '@/stores/ui'
import { cn } from '@/utils/cn'

const sections = [
  ['', 'Overview'], ['documents', 'Documents'], ['drawings', 'Drawings'], ['specifications', 'Specifications'], ['requirements', 'Requirements'], ['equipment', 'Equipment'],
  ['takeoff', 'Takeoff'], ['estimates', 'Estimates', 'estimate.manage'], ['coordination', 'Coordination'],
  ['submittals', 'Submittals'], ['compliance', 'Compliance'], ['rfis', 'RFIs'], ['revisions', 'Revision Impact'], ['activity', 'Activity'],
] as const satisfies readonly (readonly [string, string, string?])[]

export function ProjectLayout() {
  const { projectId = '' } = useParams()
  const project = useProject(projectId)
  const setProject = useUi((s) => s.setProject)
  useEffect(() => { if (project.data) setProject(project.data.id) }, [project.data, setProject])
  const failure = loadError(project)
  if (failure) return <ErrorState error={failure} />
  if (!project.data) return <LoadingRows />
  return (
    <Page>
      <Breadcrumbs items={[{ label: 'Projects', to: '/projects' }, { label: project.data.name }]} />
      <div className="mt-2 mb-4 flex flex-wrap items-center gap-3"><h1 className="text-2xl font-semibold tracking-tight sm:text-[28px] sm:leading-9">{project.data.name}</h1><span className="font-mono text-sm text-ink-soft">{project.data.number}</span><ProjectBadge status={project.data.status} /></div>
      <nav aria-label="Project" className="mb-6 flex gap-1 overflow-x-auto border-b">
        {sections.filter(([, , permission]) => !permission || project.data.permissions.includes(permission)).map(([to, label]) => (
          <NavLink key={to} to={to ? `/projects/${projectId}/${to}` : `/projects/${projectId}`} end={!to} className={({ isActive }) => cn('-mb-px border-b-2 border-transparent px-3 py-2 text-sm font-medium whitespace-nowrap text-ink-soft hover:text-ink', isActive && 'border-primary text-ink')}>{label}</NavLink>
        ))}
      </nav>
      <Outlet />
    </Page>
  )
}
