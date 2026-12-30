import { Search } from 'lucide-react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { Page } from '@/app/layouts/app-shell'
import { CitationLink } from '@/components/evidence/citation'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/field'
import { Card, CardHeader, Empty, Loaded, PageHeader } from '@/components/ui/page'
import { byProject, useProjectId } from '@/hooks/session'
import { useApi } from '@/services/api'

export function SearchPage() {
  const projectId = useProjectId()
  const [params, setParams] = useSearchParams()
  const q = params.get('q') ?? ''
  const [text, setText] = useState(q)
  const results = useApi('/api/v1/search', { params: { query: { q, ...byProject(projectId).params.query } } }, { enabled: q.length >= 2 })
  const submittals = useApi('/api/v1/submittals', byProject(projectId), { enabled: !q })
  // Taken from the submittals people can open: their units first, then makers and specification sections.
  const list = submittals.data ?? []
  const examples = [...new Set([...list.flatMap((s) => s.equipment_tags), ...list.map((s) => s.manufacturer), ...list.map((s) => s.spec_section)])].filter((e) => e.trim().length >= 2).slice(0, 6)
  return (
    <Page>
      <PageHeader title="Search intelligence" description="Finds words in document pages, submittals and RFIs. Older revisions are listed last." />
      <form role="search" className="mb-6 flex max-w-3xl gap-2" onSubmit={(e) => { e.preventDefault(); if (text.trim().length >= 2) setParams({ q: text.trim() }) }}><Input type="search" autoFocus className="h-11" aria-label="Search" placeholder="Search words, part numbers or equipment" value={text} onChange={(e) => setText(e.target.value)} /><Button type="submit" size="md" className="h-11"><Search />Search</Button></form>
      {!q && examples.length > 0 && (
        <section>
          <h2 className="text-sm font-medium">From your submittals</h2>
          <ul className="mt-3 flex flex-wrap gap-2">{examples.map((e) => <li key={e}><Button variant="secondary" onClick={() => { setText(e); setParams({ q: e }) }}><Search />{e}</Button></li>)}</ul>
        </section>
      )}
      {q && <Loaded query={results}>{(r) => r.pages.length + r.submittals.length + r.rfis.length === 0 ? <Card><Empty icon={Search} title={`Nothing found for “${q}”`}>Try fewer or different words.</Empty></Card> : (
        <div className="grid gap-6 lg:grid-cols-3">
          <Card className="lg:col-span-2"><CardHeader title={`Document pages (${r.pages.length})`} /><div className="grid gap-2 p-4">{r.pages.map((c, i) => <CitationLink key={i} citation={c} />)}{!r.pages.length && <p className="text-sm text-ink-soft">No pages match.</p>}</div></Card>
          <div className="space-y-6">{([['Submittals', r.submittals, '/submittals/'], ['RFIs', r.rfis, '/rfis/']] as const).map(([title, hits, to]) => <Card key={title}><CardHeader title={`${title} (${hits.length})`} /><ul className="divide-y">{hits.map((h) => <li key={h.id}><Link to={to + h.id} className="block px-5 py-3 text-sm hover:bg-muted"><span className="font-medium">{h.title}</span><span className="line-clamp-2 text-ink-soft">{h.detail}</span></Link></li>)}{!hits.length && <li className="p-5 text-sm text-ink-soft">None match.</li>}</ul></Card>)}</div>
        </div>
      )}</Loaded>}
    </Page>
  )
}
