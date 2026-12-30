import { words } from '@/utils/format'

interface Step { agent: string; result: string; seconds: number }
const isStep = (s: unknown): s is Step => typeof s === 'object' && s !== null && 'agent' in s && 'result' in s && 'seconds' in s

export const agentTitle = (name: string) => words(name).replace('Hvac', 'HVAC')

/** What each agent did the last time this document was read. */
export function ReadingSteps({ summary }: { summary?: Record<string, unknown> }) {
  const steps = Array.isArray(summary?.steps) ? summary.steps.filter(isStep) : []
  if (!steps.length) return null
  return (
    <section>
      <h2 className="mb-2 text-sm font-semibold">How it was read</h2>
      <ol className="space-y-2 text-sm">{steps.map((s, i) => <li key={i} className="rounded-lg border px-3 py-2"><span className="flex justify-between gap-3 font-medium">{agentTitle(s.agent)}<span className="text-xs font-normal text-ink-soft tabular-nums">{s.seconds} s</span></span><span className="text-ink-soft">{s.result}</span></li>)}</ol>
    </section>
  )
}
