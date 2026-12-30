import { QRCodeSVG } from 'qrcode.react'
import { useState } from 'react'
import { Page } from '@/app/layouts/app-shell'
import { Button } from '@/components/ui/button'
import { Checkbox, Field, Input } from '@/components/ui/field'
import { Badge, Card, CardHeader, Loaded, PageHeader } from '@/components/ui/page'
import { useMe } from '@/hooks/session'
import { api, unwrap, useAction } from '@/services/api'
import { AccessTokens } from './access-tokens'
import type { Me } from '@/types'

function Profile({ me }: { me: Me }) {
  const [name, setName] = useState(me.name)
  const [title, setTitle] = useState(me.title)
  const [muted, setMuted] = useState(me.muted_notifications)
  const save = useAction(() => unwrap(api.PATCH('/api/v1/auth/me', { body: { name, title, muted_notifications: muted } })), { success: 'Profile saved' })
  return <Card><CardHeader title="Profile and notifications" /><form className="space-y-4 p-5" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined) }}>
    <Field label="Email" hint="Ask an administrator to change this.">{(f) => <Input {...f} disabled value={me.email} />}</Field>
    <Field label="Name" required>{(f) => <Input {...f} required value={name} onChange={(e) => setName(e.target.value)} />}</Field>
    <Field label="Job title">{(f) => <Input {...f} value={title} onChange={(e) => setTitle(e.target.value)} />}</Field>
    <fieldset className="space-y-2.5"><legend className="mb-2 text-sm font-medium">Notify me when</legend>{Object.entries(me.notification_kinds).map(([k, label]) => <Checkbox key={k} label={label} checked={!muted.includes(k)} onChange={(e) => setMuted(e.target.checked ? muted.filter((m) => m !== k) : [...muted, k])} />)}</fieldset>
    <Button type="submit" busy={save.isPending}>Save</Button>
  </form></Card>
}

function Mfa({ me }: { me: Me }) {
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const setup = useAction(() => unwrap(api.POST('/api/v1/auth/mfa/setup')))
  const enable = useAction(() => unwrap(api.POST('/api/v1/auth/mfa/enable', { body: { code } })), { success: 'Two-step verification is on', onSuccess: () => { setup.reset(); setCode('') } })
  const disable = useAction(() => unwrap(api.POST('/api/v1/auth/mfa/disable', { body: { password } })), { success: 'Two-step verification is off', onSuccess: () => setPassword('') })
  return <Card><CardHeader title="Two-step verification" description="Asks for a code from your phone when you sign in." actions={<Badge tone={me.mfa_enabled ? 'success' : 'neutral'}>{me.mfa_enabled ? 'On' : 'Off'}</Badge>} /><div className="p-5">
    {me.mfa_enabled ? <form className="flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); disable.mutate(undefined) }}><Field label="Enter your password to turn it off" className="flex-1">{(f) => <Input {...f} type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />}</Field><Button type="submit" variant="secondary" className="h-9" busy={disable.isPending}>Turn off</Button></form>
      : setup.data ? <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); enable.mutate(undefined) }}><p className="text-sm">Scan this code with an authenticator app, or enter the key by hand.</p><div className="w-fit rounded-lg bg-white p-3"><QRCodeSVG value={setup.data.uri} size={168} title="Two-step verification setup code" /></div><p className="font-mono text-sm break-all">{setup.data.secret}</p><Field label="6-digit code">{(f) => <Input {...f} inputMode="numeric" autoComplete="one-time-code" pattern="\d{6}" maxLength={6} required className="max-w-40 font-mono" value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} />}</Field><Button type="submit" busy={enable.isPending}>Turn on</Button></form>
        : <Button busy={setup.isPending} onClick={() => setup.mutate(undefined)}>Set up</Button>}
  </div></Card>
}

function Password() {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const save = useAction(() => unwrap(api.POST('/api/v1/auth/change-password', { body: { current_password: current, new_password: next } })), { success: 'Password changed. Other devices were signed out.', onSuccess: () => { setCurrent(''); setNext('') } })
  return <Card><CardHeader title="Password" /><form className="space-y-4 p-5" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined) }}>
    <Field label="Current password" error={save.error?.fields.current_password}>{(f) => <Input {...f} type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} />}</Field>
    <Field label="New password" hint="At least 12 characters.">{(f) => <Input {...f} type="password" autoComplete="new-password" minLength={12} required value={next} onChange={(e) => setNext(e.target.value)} />}</Field>
    <Button type="submit" busy={save.isPending}>Change password</Button>
  </form></Card>
}

export function ProfilePage() {
  const me = useMe()
  return <Page><PageHeader title="Profile and security" /><Loaded query={me}>{(m) => <div className="grid items-start gap-6 lg:grid-cols-2"><Profile me={m} /><div className="space-y-6"><Mfa me={m} /><Password /><AccessTokens /></div></div>}</Loaded></Page>
}
