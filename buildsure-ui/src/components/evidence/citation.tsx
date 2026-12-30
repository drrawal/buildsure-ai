import { FileText } from 'lucide-react'
import { Link } from 'react-router'
import { Badge } from '@/components/ui/page'
import type { Citation } from '@/types'

export function CitationLink({ citation: c, index }: { citation: Citation; index?: number }) {
  return (
    <Link to={`/documents/${c.source.document_id}?revision=${c.source.revision_id}&page=${c.source.page_number}`} className="flex gap-3 rounded-lg border bg-surface p-3 text-sm hover:bg-muted">
      {index ? <span className="font-mono text-xs text-ink-soft">{index}</span> : <FileText className="size-4 shrink-0 text-ink-soft" aria-hidden />}
      <span className="min-w-0"><span className="font-medium">{c.source.document_title}, rev {c.source.revision_label}, p. {c.source.page_number}</span>{c.superseded && <Badge tone="warning" className="ml-2">Superseded</Badge>}<span className="mt-0.5 block text-ink-soft">{c.excerpt}</span></span>
    </Link>
  )
}
