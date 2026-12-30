import { CheckCircle2, FilePenLine, ScanSearch, Undo2, UserCheck } from 'lucide-react'
import type { Stage } from '@/components/workflow'
import type { Submittal, SubmittalStatus } from '@/types'

export const submittalStages: Stage[] = [
  { key: 'draft', label: 'Draft', hint: 'Not sent for review yet', icon: FilePenLine, tone: 'neutral' },
  { key: 'checking', label: 'Being checked', hint: 'Software reads the documents', icon: ScanSearch, tone: 'info' },
  { key: 'review', label: 'Needs a decision', hint: 'A person reviews the results', icon: UserCheck, tone: 'warning' },
  { key: 'back', label: 'Sent back', hint: 'A new revision is needed', icon: Undo2, tone: 'danger' },
  { key: 'approved', label: 'Approved', hint: 'Ready to order', icon: CheckCircle2, tone: 'success' },
]
const stage: Record<SubmittalStatus, string> = {
  DRAFT: 'draft', SUBMITTED: 'draft', PROCESSING: 'checking', AI_REVIEW_COMPLETE: 'review', PENDING_HUMAN_REVIEW: 'review',
  REJECTED: 'back', RESUBMISSION_REQUIRED: 'back', APPROVED: 'approved', APPROVED_AS_NOTED: 'approved',
}
/** A submittal that was replaced by a newer revision needs nothing more, so it belongs to no step. */
export const stageOf = (s: Pick<Submittal, 'status' | 'superseded_by_id'>) => (s.superseded_by_id ? 'replaced' : stage[s.status])

export function matchesOnly(s: Submittal, only: string, me: string | undefined): boolean {
  if (only === 'mine') return !!me && s.waiting_on?.id === me
  if (only === 'late') return s.overdue && !s.superseded_by_id
  if (only === 'delivery') return s.delivery_at_risk
  if (only === 'replaced') return !!s.superseded_by_id
  return true
}
