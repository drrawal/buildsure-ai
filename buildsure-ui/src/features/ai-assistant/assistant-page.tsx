import { ArrowRight, MessagesSquare, Plus, SendHorizontal, Trash2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { Page } from '@/app/layouts/app-shell'
import { CitationLink } from '@/components/evidence/citation'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/field'
import { Badge, Card, Empty, Loaded, PageHeader } from '@/components/ui/page'
import { useProject, useProjectId } from '@/hooks/session'
import { api, unwrap, useAction, useApi } from '@/services/api'
import type { components } from '@/types/api'
import { useUi } from '@/stores/ui'
import { cn } from '@/utils/cn'
import { plural } from '@/utils/format'

type Message = components['schemas']['MessageOut']

function Reply({ message: m }: { message: Message }) {
  const source = m.machine_written ? `Written by ${m.mode} from the sources below. Not verified.` : m.mode === 'SEARCH' ? 'Document search' : 'From project records'
  return (
    <div className="space-y-3">
      <Badge tone={m.machine_written ? 'ai' : 'neutral'}>{source}</Badge>
      <p className="whitespace-pre-wrap">{m.body}</p>
      {m.table && <div className="overflow-x-auto rounded-lg border bg-surface" tabIndex={0} role="region" aria-label="Results"><table className="w-full text-sm"><thead><tr className="border-b text-left text-xs text-ink-soft">{m.table.columns.map((c) => <th key={c} scope="col" className="px-3 py-2 font-medium">{c}</th>)}</tr></thead><tbody>{m.table.rows.map((row, i) => <tr key={i} className="border-b align-top last:border-0">{row.map((cell, j) => <td key={j} className="px-3 py-2">{j === 0 && m.table?.links[i] ? <Link className="font-medium text-primary-text hover:underline" to={m.table.links[i]}>{cell}</Link> : cell}</td>)}</tr>)}</tbody></table></div>}
      {m.citations.length > 0 && <details open={m.mode !== 'RECORDS'}><summary className="cursor-pointer text-sm font-medium">Sources ({m.citations.length})</summary><div className="mt-2 grid gap-2">{m.citations.map((c, i) => <CitationLink key={i} citation={c} index={i + 1} />)}</div></details>}
    </div>
  )
}

/** The assistant works on one project, so the choice is offered here instead of only in the top bar. */
function ChooseProject() {
  const projects = useApi('/api/v1/projects')
  const setProject = useUi((s) => s.setProject)
  return (
    <Page>
      <PageHeader title="AI assistant" description="Answers come from one project’s documents and records, with their sources. Choose a project to start." />
      <Loaded query={projects}>{(all) => all.length ? (
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{all.map((p) => (
          <li key={p.id}><button type="button" onClick={() => setProject(p.id)} className="group flex h-full w-full items-center gap-4 rounded-xl border bg-surface p-5 text-left shadow-card transition-colors hover:border-primary">
            <span className="min-w-0 flex-1"><span className="block text-[15px] font-semibold">{p.name}</span><span className="mt-1 block text-sm text-ink-soft">{p.location}</span><span className="mt-3 block text-sm text-ink-soft">{plural(p.document_count ?? 0, 'document')}, {plural(p.submittal_count ?? 0, 'submittal')}</span></span>
            <ArrowRight className="size-4 shrink-0 text-primary-text" aria-hidden />
          </button></li>
        ))}</ul>
      ) : <Card><Empty icon={MessagesSquare} title="No projects yet">Create a project, or ask to be added to one.</Empty></Card>}</Loaded>
    </Page>
  )
}

export function AssistantPage() {
  const projectId = useProjectId()
  const project = useProject(projectId)
  const [params, setParams] = useSearchParams()
  const id = params.get('c') ?? ''
  const info = useApi('/api/v1/assistant')
  const list = useApi('/api/v1/assistant/conversations', { params: { query: { project_id: projectId ?? '' } } }, { enabled: !!projectId })
  const active = list.data?.some((c) => c.id === id) ? id : ''
  const conversation = useApi('/api/v1/assistant/conversations/{conversation_id}', { params: { path: { conversation_id: active } } }, { enabled: !!active })
  const [text, setText] = useState('')
  const end = useRef<HTMLDivElement>(null)
  const ask = useAction((question: string) => unwrap(api.POST('/api/v1/assistant/ask', { body: { project_id: projectId ?? '', conversation_id: active || null, text: question } })), { onSuccess: (c) => { setText(''); setParams({ c: c.id }, { replace: true }) } })
  const remove = useAction((c: string) => unwrap(api.DELETE('/api/v1/assistant/conversations/{conversation_id}', { params: { path: { conversation_id: c } } })), { success: 'Conversation deleted' })
  const count = conversation.data?.messages.length
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }) }, [count, ask.isPending])

  if (!projectId) return <ChooseProject />
  const send = (question: string) => { if (question.trim().length > 1 && !ask.isPending) ask.mutate(question.trim()) }
  const messages = active ? conversation.data?.messages : []
  return (
    <div className="flex h-full">
      <aside aria-label="Conversations" className="hidden w-64 shrink-0 flex-col border-r bg-surface md:flex">
        <div className="p-3"><Button variant="secondary" className="w-full" onClick={() => setParams({})}><Plus />New conversation</Button></div>
        <ul className="min-h-0 flex-1 overflow-y-auto px-2">{list.data?.map((c) => <li key={c.id} className={cn('group flex items-center rounded-lg hover:bg-muted', c.id === active && 'bg-muted')}><button type="button" className="min-w-0 flex-1 truncate px-3 py-2 text-left text-sm" aria-current={c.id === active || undefined} onClick={() => setParams({ c: c.id })}>{c.title}</button><Button variant="ghost" size="icon-sm" className="opacity-0 group-hover:opacity-100 focus-visible:opacity-100" aria-label={`Delete conversation ${c.title}`} onClick={() => remove.mutate(c.id)}><Trash2 /></Button></li>)}</ul>
      </aside>
      <section aria-label="Conversation" className="flex min-w-0 flex-1 flex-col">
        <header className="border-b bg-surface px-5 py-3"><h1 className="text-base font-semibold">AI assistant</h1><p className="text-sm text-ink-soft">{project.data?.name}. {info.data && (info.data.model ? `Local model: ${info.data.model}.` : 'No language model is connected. Answers list project records and matching pages.')}</p></header>
        <div className="min-h-0 flex-1 overflow-y-auto" aria-live="polite">
          <div className="mx-auto max-w-4xl space-y-6 p-5">
            {active && !conversation.data ? <Loaded query={conversation}>{() => null}</Loaded> : messages?.length ? messages.map((m) => m.role === 'USER' ? <p key={m.id} className="ml-auto w-fit max-w-[80%] rounded-xl bg-primary-soft px-4 py-2.5">{m.body}</p> : <Reply key={m.id} message={m} />) : (
              <div className="pt-8"><h2 className="font-medium">Ask about this project</h2><ul className="mt-3 grid gap-2 sm:grid-cols-2">{info.data?.suggestions.map((s) => <li key={s.title}><button type="button" className="w-full rounded-lg border bg-surface p-3.5 text-left hover:bg-muted" onClick={() => setText(s.prompt)}><span className="block text-sm font-medium">{s.title}</span><span className="block text-sm text-ink-soft">{s.prompt}</span></button></li>)}</ul></div>
            )}
            {ask.isPending && <p role="status" className="text-sm text-ink-soft">Looking through the project…</p>}
            <div ref={end} />
          </div>
        </div>
        <form className="border-t bg-surface p-4" onSubmit={(e) => { e.preventDefault(); send(text) }}><div className="mx-auto flex max-w-4xl items-end gap-2"><Textarea aria-label="Your question" placeholder="Ask about equipment, findings, revisions or document text" className="max-h-40 min-h-10" rows={1} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(text) } }} /><Button type="submit" size="md" busy={ask.isPending} disabled={text.trim().length < 2} aria-label="Send"><SendHorizontal /></Button></div></form>
      </section>
    </div>
  )
}
