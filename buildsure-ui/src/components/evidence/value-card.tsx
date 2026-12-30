import { ExternalLink, Pencil } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { Button } from '@/components/ui/button'
import { VerificationBadge } from '@/components/ui/status'
import type { Value } from '@/types'
import { cn } from '@/utils/cn'
import { CorrectionDialog } from './correction-dialog'

export const sourceLink = (v: Value) => `/documents/${v.source.document_id}?revision=${v.source.revision_id}&page=${v.source.page_number}&value=${v.id}`
export const sourceLabel = (v: Value) => `${v.source.document_title}, rev ${v.source.revision_label}, p. ${v.source.page_number}`

interface Props { value: Value; title?: string; active?: boolean; onSelect?: () => void; canCorrect?: boolean }

export function ValueCard({ value, title, active, onSelect, canCorrect }: Props) {
  const [editing, setEditing] = useState(false)
  return (
    <div className={cn('rounded-lg border p-3 text-sm', active && 'border-primary bg-primary-soft/50')}>
      <div className="flex items-start justify-between gap-2">
        <button type="button" onClick={onSelect} disabled={!onSelect} className="min-w-0 text-left disabled:cursor-default" aria-pressed={onSelect ? active : undefined}>
          {title && <span className="block text-xs text-ink-soft">{title}</span>}
          <span className="block font-mono font-medium">{value.display}</span>
        </button>
        <div className="flex shrink-0 gap-1">
          {canCorrect && value.correctable && <Button variant="ghost" size="icon-sm" aria-label={`Correct ${value.property_label}`} onClick={() => setEditing(true)}><Pencil /></Button>}
          <Button asChild variant="ghost" size="icon-sm"><Link to={`/evidence/${value.id}`} aria-label={`Evidence for ${value.property_label}`}><ExternalLink /></Link></Button>
        </div>
      </div>
      <p className="mt-1 text-xs text-ink-soft">{sourceLabel(value)}</p>
      <div className="mt-2 flex flex-wrap items-center gap-2"><VerificationBadge status={value.verification} />{value.corrected && value.corrections[0] && value.corrections[0].old_value !== value.value && <span className="text-xs text-ink-soft">was {value.corrections[0].old_value} {value.corrections[0].old_unit}</span>}</div>
      {['DISAGREEMENT', 'UNVERIFIED'].includes(value.verification) && <p className="mt-1.5 text-xs text-warning-text">{value.verification_detail}</p>}
      {editing && <CorrectionDialog value={value} onClose={() => setEditing(false)} />}
    </div>
  )
}
