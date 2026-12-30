import { CircleCheck, FileWarning, FileX2, GitCompareArrows, RefreshCw } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { Button } from '@/components/ui/button'
import { Card, CardHeader, Loaded } from '@/components/ui/page'
import { useCan } from '@/hooks/session'
import { api, unwrap, useAction, useApi } from '@/services/api'
import type { Doc } from '@/types'

const FIRST = 5

export function Retry({ doc }: { doc: Doc }) {
  const can = useCan(doc.project_id)
  const again = useAction(() => unwrap(api.POST('/api/v1/documents/{document_id}/reprocess', { params: { path: { document_id: doc.id } } })), { success: 'Reading started again' })
  return can('document.upload') ? <Button variant="link" busy={again.isPending} aria-label={`Retry ${doc.title}`} onClick={() => again.mutate(undefined)}><RefreshCw />Retry</Button> : null
}

function Item({ icon: Icon, tint, title, children, action }: { icon: typeof FileX2; tint: string; title: string; children: ReactNode; action: ReactNode }) {
  return (
    <li className="flex items-start gap-3 px-5 py-3.5 text-sm">
      <Icon className={`mt-0.5 size-[18px] shrink-0 ${tint}`} aria-hidden />
      <span className="min-w-0 flex-1"><span className="block font-medium break-words">{title}</span><span className="block text-ink-soft">{children}</span></span>
      {action}
    </li>
  )
}

/** Everything about documents that a person has to look at, worst first, each with the button that deals with it. */
export function NeedsAttention({ projectId }: { projectId: string | undefined }) {
  const params = { params: { query: { project_id: projectId } } }
  const documents = useApi('/api/v1/documents', params)
  const impacts = useApi('/api/v1/revisions/impacts', params)
  const [all, setAll] = useState(false)
  return (
    <Card>
      <CardHeader title="Needs attention" description={projectId ? 'In this project.' : 'In all your projects.'} />
      <Loaded query={documents} rows={3}>{(docs) => <Loaded query={impacts} rows={1}>{(old) => {
        const live = docs.filter((d) => !d.purged)
        // An approval stands and a replaced submittal is closed, so neither asks for anything.
        const outdated = old.filter((i) => !i.submittal.status.startsWith('APPROVED') && !i.submittal.superseded_by_id)
        const items = [
          ...live.filter((d) => d.latest.status === 'FAILED').map((d) => <Item key={d.id} icon={FileX2} tint="text-danger-text" title={`Could not read ${d.title}`} action={<Retry doc={d} />}>{d.latest.status_detail || 'Try again, or upload the file again.'}</Item>),
          ...outdated.map((i) => <Item key={i.submittal.id + i.document_id} icon={GitCompareArrows} tint="text-warning-text" title={`${i.submittal.number} uses an old revision`} action={<Button asChild variant="link"><Link aria-label={`Compare the revisions of ${i.document_title}`} to={`/revisions?document=${i.document_id}&old=${i.reviewed_revision_id}&new=${i.latest_revision_id}`}>Compare</Link></Button>}>{i.document_title}: reviewed with {i.reviewed_revision_label}, latest is {i.latest_revision_label}.</Item>),
          ...live.filter((d) => d.latest.status === 'NEEDS_REVIEW').map((d) => <Item key={d.id} icon={FileWarning} tint="text-warning-text" title={d.title} action={<Button asChild variant="link"><Link aria-label={`Check ${d.title}`} to={`/documents/${d.id}?check=1`}>Check</Link></Button>}>{d.latest.status_detail || 'Some values need a check.'}</Item>),
        ]
        if (!items.length) return <p className="flex items-center gap-2.5 p-5 text-sm text-ink-soft"><CircleCheck className="size-[18px] text-success-text" aria-hidden />Nothing needs your attention.</p>
        return <><ul aria-label="Needs attention" className="divide-y">{all ? items : items.slice(0, FIRST)}</ul>{!all && items.length > FIRST && <div className="border-t px-5 py-3"><Button variant="link" onClick={() => setAll(true)}>Show all {items.length}</Button></div>}</>
      }}</Loaded>}</Loaded>
    </Card>
  )
}
