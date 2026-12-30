import { Check, CircleHelp, Clock, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/field'
import { useShortcuts } from '@/hooks/use-shortcuts'
import { api, unwrap, useAction } from '@/services/api'
import type { DecisionAction, Finding } from '@/types'
import { formatDateTime } from '@/utils/format'

export const actionLabels: Record<DecisionAction, string> = { ACCEPT: 'Accepted', REJECT: 'Rejected', CLARIFY: 'Clarification requested', DEFER: 'Deferred' }
const verbs: Record<DecisionAction, string> = { ACCEPT: 'accept', REJECT: 'reject', CLARIFY: 'request clarification on', DEFER: 'defer' }

/** Mirrors the server rule so people see it before they click. */
export const needsReason = (action: DecisionAction, status: Finding['status']) => action === 'REJECT' || action === 'CLARIFY' || (action === 'ACCEPT' && status === 'NEEDS_REVIEW')

/** Drawn by CSS, so the letter is not read as part of the button's name. */
const Key = ({ children }: { children: string }) => <span data-key={children} aria-hidden className="hidden rounded border border-current/30 px-1 font-mono text-[10px] leading-4 opacity-80 before:content-[attr(data-key)] xl:inline" />

/** Give it a `key` of the unit and property: a half-written comment stays when the finding is checked again, and never moves to another one. */
export function DecisionPanel({ finding, canDecide, onDecided }: { finding: Finding; canDecide: boolean; onDecided?: () => void }) {
  const [comment, setComment] = useState('')
  // The decision that is waiting for its explanation.
  const [pending, setPending] = useState<DecisionAction | null>(null)
  const box = useRef<HTMLTextAreaElement>(null)
  const decide = useAction((action: DecisionAction) => unwrap(api.POST('/api/v1/reviews/{finding_id}/decision', { params: { path: { finding_id: finding.id } }, body: { action, comment: comment.trim() } })), { success: (f) => (f.decision ? `${actionLabels[f.decision.action]}: ${finding.property_label}` : 'Decision recorded'), onSuccess: () => { setComment(''); setPending(null); onDecided?.() } })
  const act = (action: DecisionAction) => {
    if (!canDecide || decide.isPending) return
    if (needsReason(action, finding.status) && !comment.trim()) return setPending(action)
    decide.mutate(action)
  }
  useEffect(() => { if (pending) box.current?.focus() }, [pending])
  useShortcuts({ a: () => act('ACCEPT'), r: () => act('REJECT'), c: () => act('CLARIFY'), d: () => act('DEFER') }, canDecide)
  return (
    <div className="space-y-3">
      {finding.decisions.length > 0 && <ol className="space-y-2">{[...finding.decisions].reverse().map((d) => <li key={d.id} className="rounded-lg bg-muted px-3 py-2 text-sm"><span className="font-medium">{actionLabels[d.action]}</span> by {d.user.name} <span className="text-xs text-ink-soft">{formatDateTime(d.created_at)}</span>{d.comment && <p className="mt-0.5 text-ink-soft">{d.comment}</p>}</li>)}</ol>}
      {canDecide ? <>
        <Textarea ref={box} aria-label="Decision comment" aria-invalid={(pending && !comment.trim()) || undefined} placeholder="Comment" className="min-h-14" value={comment} onChange={(e) => setComment(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && pending) act(pending); if (e.key === 'Escape') { setPending(null); e.currentTarget.blur() } }} />
        {pending && <p role="alert" className="text-xs text-danger-text">Explain why you {verbs[pending]} this finding, then press the button again or Ctrl+Enter.</p>}
        <div className="grid grid-cols-2 gap-2">
          <Button className="h-9" aria-label="Accept finding" aria-keyshortcuts="A" busy={decide.isPending} onClick={() => act('ACCEPT')}><Check />Accept<Key>A</Key></Button>
          <Button className="h-9" variant="secondary" aria-label="Reject finding" aria-keyshortcuts="R" disabled={decide.isPending} onClick={() => act('REJECT')}><X />Reject<Key>R</Key></Button>
          <Button variant="secondary" aria-label="Clarify: request clarification" aria-keyshortcuts="C" disabled={decide.isPending} onClick={() => act('CLARIFY')}><CircleHelp />Clarify<Key>C</Key></Button>
          <Button variant="secondary" aria-label="Defer" aria-keyshortcuts="D" disabled={decide.isPending} onClick={() => act('DEFER')}><Clock />Defer<Key>D</Key></Button>
        </div>
        <p className="text-xs text-ink-soft">Accepting means you agree with this finding. It does not approve the submittal.</p>
      </> : !finding.decisions.length && <p className="text-sm text-ink-soft">No decision yet.</p>}
    </div>
  )
}
