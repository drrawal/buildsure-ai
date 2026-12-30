import { Card, CardHeader, Loaded } from '@/components/ui/page'
import { useApi } from '@/services/api'
import { words } from '@/utils/format'

const readable = (text: string) => text.replace(/^# .*\n+/, '').replaceAll('`', '').replace(/^## /gm, '')
const skillTitle = (name: string) => words(name.replaceAll('-', '_')).replace('Hvac', 'HVAC')

/** Who does what in a review, read from the backend's AGENT.md and SKILL.md files. */
export function Agents() {
  const agents = useApi('/api/v1/agents', undefined, { staleTime: Infinity, refetchInterval: false })
  return (
    <Card className="mt-6">
      <CardHeader title="Review agents" description="They always run in this order with fixed, tested code. They propose and check; people decide." />
      <Loaded query={agents}>{(list) => <ol className="divide-y">{list.map((a, i) => (
        <li key={a.name} className="px-5 py-4 text-sm">
          <h3 className="font-semibold">{i + 1}. {a.title}</h3><p className="mt-0.5 text-ink-soft">{a.description}</p>
          <ul className="mt-3 grid gap-2 lg:grid-cols-2">{a.skills.map((s) => <li key={s.name} className="rounded-lg border"><details><summary className="cursor-pointer px-3 py-2"><span className="font-medium">{skillTitle(s.name)}</span><span className="mt-0.5 block text-ink-soft">{s.description}</span></summary><p className="border-t px-3 py-2 whitespace-pre-wrap text-ink-soft">{readable(s.instructions)}</p></details></li>)}</ul>
        </li>
      ))}</ol>}</Loaded>
    </Card>
  )
}
