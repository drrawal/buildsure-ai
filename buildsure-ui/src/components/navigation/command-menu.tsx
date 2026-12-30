import { Command } from 'cmdk'
import { FileText, MessageSquareText, FileStack, Building2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import { byProject, useCan, useProjectId } from '@/hooks/session'
import { useDebounced } from '@/hooks/use-debounced'
import { useApi } from '@/services/api'
import { useUi } from '@/stores/ui'
import { hasWords } from '@/utils/format'
import { morePages, navigation, startReview } from './items'

const item = 'flex cursor-pointer items-center gap-3 rounded-md px-3 py-2 text-sm data-[selected=true]:bg-muted [&_svg]:size-4 [&_svg]:shrink-0 [&_svg]:text-ink-soft'
const group = '[&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-xs [&_[cmdk-group-heading]]:text-ink-soft'

/** Search and jump anywhere. Opens with Ctrl+K or Cmd+K. */
export function CommandMenu({ open, setOpen }: { open: boolean; setOpen: (open: boolean) => void }) {
  const [query, setQuery] = useState('')
  const text = useDebounced(query.trim())
  const navigate = useNavigate()
  const projectId = useProjectId()
  const setProject = useUi((s) => s.setProject)
  const projects = useApi('/api/v1/projects', undefined, { enabled: open })
  const found = useApi('/api/v1/search', { params: { query: { q: text, ...byProject(projectId).params.query } } }, { enabled: open && text.length >= 2, refetchInterval: false })

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() === 'k' && (event.metaKey || event.ctrlKey)) {
        event.preventDefault()
        setOpen(!open)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, setOpen])

  const go = (to: string) => {
    setOpen(false)
    setQuery('')
    void navigate(to)
  }
  const can = useCan()
  const matches = (label: string) => hasWords(label, query)
  const pages = [startReview, ...navigation.flatMap((g) => g.items), ...morePages].filter((i) => (!i.permission || can(i.permission)) && matches(i.label))
  const shownProjects = (projects.data ?? []).filter((p) => matches(`${p.number} ${p.name}`)).slice(0, 5)

  return (
    <Command.Dialog
      open={open}
      onOpenChange={setOpen}
      label="Search and commands"
      shouldFilter={false}
      overlayClassName="fixed inset-0 z-50 bg-black/45"
      contentClassName="fixed top-[12vh] left-1/2 z-50 w-[calc(100vw-2rem)] max-w-xl -translate-x-1/2 overflow-hidden rounded-xl border bg-surface shadow-2xl"
    >
      <Command.Input value={query} onValueChange={setQuery} placeholder="Search documents, submittals and RFIs, or go to a page" className="h-12 w-full border-b bg-transparent px-4 text-sm outline-none placeholder:text-ink-soft" />
      <Command.List className="max-h-[60vh] overflow-y-auto p-2">
        <Command.Empty className="px-3 py-8 text-center text-sm text-ink-soft">
          {found.isFetching ? 'Searching…' : 'No results'}
        </Command.Empty>
        {pages.length > 0 && (
          <Command.Group heading="Go to" className={group}>
            {pages.map(({ label, to, icon: Icon }) => (
              <Command.Item key={to} value={`n-${to}`} className={item} onSelect={() => go(to)}><Icon aria-hidden />{label}</Command.Item>
            ))}
          </Command.Group>
        )}
        {shownProjects.length > 0 && (
          <Command.Group heading="Projects" className={group}>
            {shownProjects.map((p) => (
              <Command.Item key={p.id} value={`o-${p.id}`} className={item} onSelect={() => { setProject(p.id); go(`/projects/${p.id}`) }}><Building2 aria-hidden />{p.number} {p.name}</Command.Item>
            ))}
          </Command.Group>
        )}
        {found.data && found.data.pages.length > 0 && (
          <Command.Group heading="Document pages" className={group}>
            {found.data.pages.slice(0, 6).map((hit) => (
              <Command.Item key={`${hit.source.revision_id}-${hit.source.page_number}`} value={`p-${hit.source.revision_id}-${hit.source.page_number}`} className={item} onSelect={() => go(`/documents/${hit.source.document_id}?revision=${hit.source.revision_id}&page=${hit.source.page_number}`)}>
                <FileText aria-hidden />
                <span className="min-w-0">
                  <span className="block truncate">{hit.source.document_title}, p. {hit.source.page_number}</span>
                  <span className="block truncate text-xs text-ink-soft">{hit.excerpt}</span>
                </span>
              </Command.Item>
            ))}
          </Command.Group>
        )}
        {found.data && found.data.submittals.length + found.data.rfis.length > 0 && (
          <Command.Group heading="Submittals and RFIs" className={group}>
            {found.data.submittals.slice(0, 4).map((hit) => (
              <Command.Item key={hit.id} value={`s-${hit.id}`} className={item} onSelect={() => go(`/submittals/${hit.id}`)}><FileStack aria-hidden />{hit.title}</Command.Item>
            ))}
            {found.data.rfis.slice(0, 4).map((hit) => (
              <Command.Item key={hit.id} value={`r-${hit.id}`} className={item} onSelect={() => go(`/rfis/${hit.id}`)}><MessageSquareText aria-hidden />{hit.title}</Command.Item>
            ))}
          </Command.Group>
        )}
      </Command.List>
    </Command.Dialog>
  )
}
