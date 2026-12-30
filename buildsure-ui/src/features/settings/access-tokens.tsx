import { Copy } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Field, Input, Select } from '@/components/ui/field'
import { ConfirmDialog } from '@/components/ui/overlay'
import { Card, CardHeader, Notice } from '@/components/ui/page'
import { api, unwrap, useAction, useApi } from '@/services/api'
import { formatDate, timeAgo } from '@/utils/format'

function CopyField({ label, value }: { label: string; value: string }) {
  const copy = () => void navigator.clipboard.writeText(value).then(() => toast.success('Copied'), () => toast.error('Copy the text by hand.'))
  return <div className="flex items-end gap-2">
    <Field label={label} className="min-w-0 flex-1">{(f) => <Input {...f} readOnly className="font-mono text-xs" value={value} onFocus={(e) => e.target.select()} />}</Field>
    <Button variant="secondary" className="h-9" aria-label={`Copy ${label.toLowerCase()}`} onClick={copy}><Copy />Copy</Button>
  </div>
}

/** Personal read-only tokens for other AI programs (MCP). Shown only where the installation offers it. */
export function AccessTokens() {
  const query = useApi('/api/v1/auth/tokens')
  const [name, setName] = useState('')
  const [days, setDays] = useState(90)
  const [ending, setEnding] = useState<{ id: string; name: string } | null>(null)
  const create = useAction(() => unwrap(api.POST('/api/v1/auth/tokens', { body: { name: name.trim(), days } })), { onSuccess: () => setName('') })
  const revoke = useAction((token_id: string) => unwrap(api.DELETE('/api/v1/auth/tokens/{token_id}', { params: { path: { token_id } } })), { success: 'Token ended', onSuccess: () => setEnding(null) })
  if (!query.data?.enabled) return null
  return <Card>
    <CardHeader title="Access for other programs" description="Lets an AI program that supports MCP read the projects you can read. It cannot change or approve anything." />
    <div className="space-y-4 p-5">
      <CopyField label="Server address" value={query.data.url} />
      {create.data && <Notice tone="warning"><div className="min-w-0 space-y-3"><p>Copy this token now. It is not shown again.</p><CopyField label="New token" value={create.data.token} /></div></Notice>}
      {query.data.tokens.length > 0 && <ul className="divide-y rounded-lg border">{query.data.tokens.map((t) => <li key={t.id} className="flex items-center gap-3 px-3 py-2.5 text-sm">
        <div className="min-w-0 flex-1"><p className="truncate font-medium">{t.name}</p><p className="text-ink-soft">{t.last_used_at ? `Last used ${timeAgo(t.last_used_at)}` : 'Never used'}, ends {formatDate(t.expires_at)}</p></div>
        <Button size="sm" variant="secondary" aria-label={`End ${t.name}`} onClick={() => setEnding(t)}>End</Button>
      </li>)}</ul>}
      <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); create.mutate(undefined) }}>
        <Field label="Program name" required className="min-w-40 flex-1">{(f) => <Input {...f} required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />}</Field>
        <Field label="Works for" className="w-32">{(f) => <Select {...f} value={days} onChange={(e) => setDays(Number(e.target.value))}>{[7, 30, 90, 365].map((d) => <option key={d} value={d}>{d} days</option>)}</Select>}</Field>
        <Button type="submit" className="h-9" busy={create.isPending}>Create token</Button>
      </form>
    </div>
    {ending && <ConfirmDialog open onClose={() => setEnding(null)} title={`End ${ending.name}?`} description="The program using this token loses access at once." action="End token" busy={revoke.isPending} onConfirm={() => revoke.mutate(ending.id)} />}
  </Card>
}
