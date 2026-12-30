import { useParams } from 'react-router'
import { useApi } from '@/services/api'
import { useUi } from '@/stores/ui'

export const useMe = () => useApi('/api/v1/auth/me', undefined, { staleTime: 60_000, retry: false, refetchInterval: 60_000 })

/** The project in the URL, or else the one chosen in the header. Undefined means all projects. */
export function useProjectId(): string | undefined {
  const { projectId } = useParams()
  const selected = useUi((s) => s.projectId)
  return projectId ?? selected ?? undefined
}

export const useProject = (id: string | undefined) =>
  useApi('/api/v1/projects/{project_id}', { params: { path: { project_id: id ?? '' } } }, { enabled: !!id })

/** Hides what the server would refuse. The server makes the real decision. */
export function useCan(projectId?: string) {
  const me = useMe()
  const project = useProject(projectId)
  const granted = projectId ? project.data?.permissions : me.data?.permissions
  return (permission: string) => granted?.includes(permission) ?? false
}

export const byProject = (projectId: string | undefined) => ({ params: { query: { project_id: projectId } } })
