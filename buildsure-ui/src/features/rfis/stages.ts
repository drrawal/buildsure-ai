import { CheckCheck, CircleHelp, FilePenLine, MessageSquareReply } from 'lucide-react'
import type { Stage } from '@/components/workflow'
import type { Rfi } from '@/types'

export const rfiStages: Stage[] = [
  { key: 'DRAFT', label: 'Draft', hint: 'Not sent yet', icon: FilePenLine, tone: 'neutral' },
  { key: 'OPEN', label: 'Waiting for an answer', hint: 'Sent to the project team', icon: CircleHelp, tone: 'info' },
  { key: 'ANSWERED', label: 'Answered', hint: 'Read the answer and close it', icon: MessageSquareReply, tone: 'warning' },
  { key: 'CLOSED', label: 'Closed', hint: 'Nothing left to do', icon: CheckCheck, tone: 'success' },
]

export function matchesOnly(r: Rfi, only: string, me: string | undefined): boolean {
  if (only === 'mine') return !!me && r.waiting_on?.id === me
  if (only === 'late') return r.overdue
  if (only === 'impact') return r.status !== 'CLOSED' && (r.cost_impact === 'YES' || r.schedule_impact === 'YES')
  return true
}

/** "Cost, 5 days delay", or nothing when neither is expected. */
export function impactText(r: Pick<Rfi, 'cost_impact' | 'schedule_impact' | 'schedule_days'>): string {
  const delay = r.schedule_impact === 'YES' ? (r.schedule_days ? `${r.schedule_days} ${r.schedule_days === 1 ? 'day' : 'days'} delay` : 'Delay') : ''
  return [r.cost_impact === 'YES' ? 'Cost' : '', delay].filter(Boolean).join(', ')
}
