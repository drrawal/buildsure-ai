import { AlertCircle, Ban, CheckCircle2, CircleDashed, Clock, Eye, FileText, Loader2, UserCheck, XCircle, type LucideIcon } from 'lucide-react'
import type { FindingStatus, ProcessingStatus, SubmittalStatus, Value } from '@/types'
import { words } from '@/utils/format'
import { Badge, type Tone } from './page'

type Style = [Tone, LucideIcon, string?]

export const findingStyle: Record<FindingStatus, Style> = {
  PASS: ['success', CheckCircle2],
  FAIL: ['danger', XCircle],
  NEEDS_REVIEW: ['warning', AlertCircle],
  NOT_APPLICABLE: ['neutral', Ban],
}
const processing: Record<ProcessingStatus, Style> = {
  UPLOADED: ['neutral', Clock, 'Waiting'],
  VALIDATING: ['info', Loader2],
  PROCESSING: ['info', Loader2],
  EXTRACTING: ['info', Loader2],
  INDEXING: ['info', Loader2],
  READY: ['success', CheckCircle2],
  FAILED: ['danger', XCircle],
  NEEDS_REVIEW: ['warning', AlertCircle, 'Needs a check'],
}
const submittal: Record<SubmittalStatus, Style> = {
  DRAFT: ['neutral', FileText],
  SUBMITTED: ['info', Clock],
  PROCESSING: ['info', Loader2],
  AI_REVIEW_COMPLETE: ['ai', CheckCircle2, 'Software review complete'],
  PENDING_HUMAN_REVIEW: ['warning', Clock, 'Pending human review'],
  APPROVED: ['success', UserCheck],
  APPROVED_AS_NOTED: ['success', UserCheck],
  REJECTED: ['danger', XCircle],
  RESUBMISSION_REQUIRED: ['danger', XCircle],
}
const rfi: Record<string, Style> = {
  DRAFT: ['neutral', FileText],
  OPEN: ['info', Clock],
  ANSWERED: ['warning', AlertCircle],
  CLOSED: ['success', CheckCircle2],
}
const project: Record<string, Style> = {
  PLANNING: ['neutral', CircleDashed],
  ACTIVE: ['success', CheckCircle2],
  ON_HOLD: ['warning', Clock],
  COMPLETED: ['info', CheckCircle2],
}
const verification: Record<Value['verification'], Style> = {
  VERIFIED: ['success', CheckCircle2, 'Verified by two readings'],
  HUMAN_CHECKED: ['success', UserCheck, 'Checked by a person'],
  TEXT_ONLY: ['warning', Eye, 'Text layer only'],
  DISAGREEMENT: ['danger', AlertCircle, 'Readings disagree'],
  UNVERIFIED: ['warning', AlertCircle, 'Not verified'],
}

const make = (map: Record<string, Style>) =>
  function StatusBadge({ status }: { status: string }) {
    const [tone, icon, label] = map[status] ?? ['neutral', CircleDashed]
    return <Badge tone={tone} icon={icon}>{label ?? words(status)}</Badge>
  }

export const FindingBadge = make(findingStyle)
export const ProcessingBadge = make(processing)
export const SubmittalBadge = make(submittal)
export const RfiBadge = make(rfi)
export const ProjectBadge = make(project)
export const VerificationBadge = make(verification)

export const isBusy = (status: string) => ['UPLOADED', 'VALIDATING', 'PROCESSING', 'EXTRACTING', 'INDEXING'].includes(status)
export const PriorityBadge = ({ priority }: { priority: string }) =>
  priority === 'NORMAL' ? null : <Badge tone={priority === 'HIGH' ? 'danger' : 'neutral'}>{words(priority)} priority</Badge>
