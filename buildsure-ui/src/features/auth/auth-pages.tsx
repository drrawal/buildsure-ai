import { useQueryClient } from '@tanstack/react-query'
import { ArrowRight, Building2, ChartNoAxesColumnIncreasing, Check, ChevronDown, ChevronRight, Cloud, Eye, EyeOff, Globe, Loader2, LockKeyhole, Mail, Moon, Play, ShieldCheck, Sun, Zap, type LucideIcon } from 'lucide-react'
import { useEffect, useRef, useState, type ComponentProps, type FormEvent, type KeyboardEvent, type ReactNode } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router'
import { HelpDialog } from '@/app/layouts/app-shell'
import { Button } from '@/components/ui/button'
import { Field, Input } from '@/components/ui/field'
import { Mark } from '@/components/ui/mark'
import { Menu, MenuItem } from '@/components/ui/overlay'
import { Loaded, Notice } from '@/components/ui/page'
import { api, unwrap, useAction, useApi } from '@/services/api'
import { useUi } from '@/stores/ui'
import { cn } from '@/utils/cn'
import { words } from '@/utils/format'
import { callouts, RooftopScene } from './rooftop-scene'

function TopBar() {
  const { theme, setTheme } = useUi()
  const dark = theme === 'dark' || (theme === 'system' && matchMedia('(prefers-color-scheme: dark)').matches)
  return (
    <div className="absolute top-19 right-19 hidden h-38 items-center gap-10 rounded-full bg-white/90 px-13 text-[max(12px,calc(11*var(--c)))] font-semibold text-[#0b1437] shadow-md lg:flex dark:bg-[#0d1838]/95 dark:text-white">
      <Menu trigger={<button type="button" aria-label="Language: English" className="flex items-center gap-7 rounded-md"><Globe className="size-15" aria-hidden />EN<ChevronDown className="size-10" aria-hidden /></button>}>
        <MenuItem><Check />English</MenuItem>
      </Menu>
      <span className="h-15 w-px bg-current opacity-30" aria-hidden />
      <button type="button" role="switch" aria-checked={!dark} aria-label="Light theme" onClick={() => setTheme(dark ? 'light' : 'dark')} className="flex items-center gap-8 rounded-full">
        <Sun className="size-14" aria-hidden />
        <span className="flex h-17 w-27 items-center rounded-full bg-[#0b6bf2] p-3"><span className="size-11 rounded-full bg-white translate-x-10 transition-transform dark:translate-x-0" /></span>
        <Moon className="size-13" aria-hidden />
      </button>
    </div>
  )
}

/** White and blue shapes around the picture. The left group keeps its width; the lower curve follows the width of the window. */
const Shapes = () => (
  <div className="pointer-events-none absolute inset-0 hidden lg:block" aria-hidden>
    <svg viewBox="0 0 470 648" preserveAspectRatio="none" className="absolute inset-y-0 left-0 h-full w-470">
      <defs>
        <linearGradient id="band-1" x1="0" y1="0" x2="0" y2="1"><stop stopColor="#8fc0ff" /><stop offset="1" stopColor="#5fa3fb" /></linearGradient>
        <linearGradient id="band-2" x1="0" y1="0" x2="0" y2="1"><stop stopColor="#5aa5fd" /><stop offset="1" stopColor="#3f8ff8" /></linearGradient>
        <linearGradient id="band-3" x1="0" y1="0" x2="0" y2="1"><stop stopColor="#1f6fd6" /><stop offset="1" stopColor="#5aa7f7" /></linearGradient>
        <linearGradient id="corner" x1="0" y1="0" x2="1" y2="1"><stop stopColor="#e3efff" /><stop offset="0.6" stopColor="#b5d6ff" /></linearGradient>
      </defs>
      <path d="M0 0H378L320 70V648H0z" fill="var(--panel)" />
      <path d="M0 0H87Q48 58 0 102z" fill="url(#corner)" className="dark:opacity-20" />
      <path d="M296 0H330L126 240H92z" fill="url(#band-1)" /><path d="M328 0H377L171 240H122z" fill="url(#band-2)" />
      <path d="M377 0H447L236 240H166z" fill="url(#band-3)" /><path d="M375 0h3L172 240h-3z" fill="#cfe5ff" />
    </svg>
    <svg viewBox="0 0 1155 648" preserveAspectRatio="none" className="absolute inset-0 size-full">
      <defs>
        <linearGradient id="swoosh"><stop stopColor="#5b8fe0" /><stop offset="0.35" stopColor="#0a3fae" /><stop offset="0.6" stopColor="#0a2f8f" /><stop offset="0.75" stopColor="#1677f5" /><stop offset="1" stopColor="#1b86ff" /></linearGradient>
        <linearGradient id="wedge"><stop stopColor="#0a2a7a" /><stop offset="0.5" stopColor="#03113f" /></linearGradient>
      </defs>
      <path d="M400 590C560 632 680 638 790 633C930 624 1050 598 1155 553V648H400z" fill="url(#swoosh)" />
      <path d="M885 648C960 612 1060 588 1155 578V648z" fill="url(#wedge)" />
      <path d="M0 520H250C330 565 420 602 640 648H0z" fill="var(--panel)" />
    </svg>
  </div>
)

const strengths: [LucideIcon, string, string][] = [
  [Zap, 'Fast Analysis\nin Seconds', 'fill-[#ffb020] text-[#ffb020]'],
  [ChartNoAxesColumnIncreasing, 'Evidence-Based\nResults', '[stroke-linecap:butt] [stroke-width:5] text-[#0b57e3] dark:text-sky-300'],
  [ShieldCheck, 'Trusted & Secure', 'fill-[#0f9d6b] text-white'],
  [Cloud, 'Built for the Future', 'fill-[#7fb2ff] text-[#0b57e3]'],
]

function AuthLayout({ title, intro, children, plain = true }: { title: ReactNode; intro?: ReactNode; children: ReactNode; plain?: boolean }) {
  const [help, setHelp] = useState(false)
  const [step, setStep] = useState(-1)
  // "Watch Demo" goes through the four values, one after another.
  useEffect(() => {
    if (step < 0) return
    const next = setTimeout(() => setStep(step + 1 < callouts.length ? step + 1 : -1), 1800)
    return () => clearTimeout(next)
  }, [step])
  return (
    <div className="auth relative isolate min-h-full overflow-hidden bg-(--panel) lg:h-full">
      <RooftopScene playing={callouts[step]?.label ?? null} />
      <div className="u contents">
        <Shapes />
        <div className="relative flex min-h-screen flex-col items-center justify-center py-16 lg:absolute lg:items-start lg:inset-y-0 lg:left-32 lg:min-h-0 lg:pt-32 lg:pb-10">
          <main className="min-h-0 w-305 overflow-y-auto rounded-[calc(24*var(--c))] bg-surface px-26 pt-24 pb-17 text-[#0b1437] shadow-[0_18px_50px_-14px_rgb(20_60_160/0.4)] dark:text-white">
            <div className="flex h-55 items-center gap-14 pl-7">
              <Mark className="h-55 w-50" />
              <div><p className="text-[calc(28.5*var(--c))] leading-[1.05] font-bold whitespace-nowrap tracking-tight">BuildSure <span className="text-[#0b6bf2] dark:text-[#6fb0ff]">AI</span></p><p className="mt-3 text-[calc(10*var(--c))] leading-none font-medium whitespace-nowrap">Analyze&ensp;•&ensp;Validate&ensp;•&ensp;Build Better</p></div>
            </div>
            <h1 className="mt-28 text-[calc(24.4*var(--c))] leading-[1.2] font-bold tracking-tight">{title}</h1>
            {intro && <div className={cn('mt-6 text-[calc(11.5*var(--c))] leading-[1.4]', !plain && 'text-[calc(10.9*var(--c))] whitespace-nowrap')}>{intro}</div>}
            <div className={cn('mt-20', plain && 'plain')}>{children}</div>
          </main>
          <p className="mt-19 flex shrink-0 items-center gap-10 text-[max(10.5px,calc(9.2*var(--c)))] whitespace-nowrap leading-none font-medium text-[#0b1437] max-lg:rounded-full max-lg:bg-surface max-lg:px-14 max-lg:py-8 lg:self-start lg:pl-26 dark:text-white"><ShieldCheck className="size-20 shrink-0 fill-[#d6e6ff] text-[#0b57e3]" aria-hidden />Enterprise-Grade Security&ensp;•&ensp;Your Data, Your Control</p>
        </div>
        <aside className="hidden text-[#0b1437] lg:block dark:text-white">
          <TopBar />
          <div className="absolute top-99 left-399">
            <p className="flex items-center gap-12 text-[max(11px,calc(10*var(--c)))] leading-[1.4] font-medium tracking-[0.2em] uppercase">Construction Intelligence Platform<span className="h-2 w-57 bg-[linear-gradient(90deg,#0b6bf2_70%,transparent)]" aria-hidden /></p>
            <p className="mt-12 text-[calc(37.5*var(--c))] leading-[1.11] font-bold tracking-tight whitespace-nowrap">Construction decisions,<br /><span className="text-[1.075em] bg-[linear-gradient(90deg,#0b3fa8,#0b5ce8)] bg-clip-text text-transparent dark:bg-[linear-gradient(90deg,#8cc0ff,#5aa5ff)]">backed by evidence.</span></p>
            <p className="mt-9 text-[max(13px,calc(13.5*var(--c)))] leading-[1.48] font-medium whitespace-nowrap">Compare HVAC submittals with project requirements,<br />and get accurate, source-backed insights instantly.</p>
            <div className="mt-16 flex items-center gap-22 text-[max(12px,calc(11.5*var(--c)))] font-semibold">
              <button type="button" onClick={() => setHelp(true)} className="flex h-42 items-center gap-6 rounded-full bg-[linear-gradient(180deg,#0b62ea,#0a35a8)] px-14 text-white shadow-lg hover:brightness-110">Explore Features<ArrowRight className="size-14" aria-hidden /></button>
              <button type="button" onClick={() => setStep(0)} className="group flex items-center gap-8 rounded-full pr-6"><span className="grid size-27 place-items-center rounded-full border border-[#0b57e3]/50 bg-white/80 text-[#0b3fa8] group-hover:bg-white"><Play className="size-11 fill-current" aria-hidden /></span>Watch Demo</button>
            </div>
          </div>
          <ul className="absolute right-112 bottom-[7.8%] left-408 flex h-47 items-center divide-x divide-[#0b57e3]/40 rounded-[calc(14*var(--c))] bg-[#c9d3ec]/80 backdrop-blur-sm dark:divide-white/25 dark:bg-[#0d1838]/80">
            {strengths.map(([Icon, text, tint]) => <li key={text} className="flex h-22 flex-1 items-center justify-center gap-10 px-8 text-[max(11px,calc(10*var(--c)))] leading-[1.2] font-semibold"><Icon className={cn('size-21 shrink-0', tint)} aria-hidden /><span className="whitespace-pre-line">{text}</span></li>)}
          </ul>
        </aside>
      </div>
      <HelpDialog open={help} onClose={() => setHelp(false)} />
    </div>
  )
}

/** The button's name is text inside it, so the field keeps "Password" as its only label. */
function PasswordInput({ className, ...props }: ComponentProps<'input'>) {
  const [shown, setShown] = useState(false)
  const [caps, setCaps] = useState(false)
  const checkCaps = (e: KeyboardEvent) => setCaps(e.getModifierState('CapsLock'))
  return (
    <div className="relative">
      <Input {...props} type={shown ? 'text' : 'password'} className={cn('h-11 pr-12 pl-10', className)} onKeyDown={checkCaps} onKeyUp={checkCaps} onBlur={() => setCaps(false)} />
      <LockKeyhole className="pointer-events-none absolute top-1/2 left-[12px] size-[18px] -translate-y-1/2" aria-hidden />
      <button type="button" onClick={() => setShown(!shown)} className="absolute inset-y-[4px] right-[4px] grid w-[40px] place-items-center rounded-md text-ink-soft hover:bg-muted hover:text-ink">
        {shown ? <Eye className="size-[18px]" aria-hidden /> : <EyeOff className="size-[18px]" aria-hidden />}<span className="sr-only">{shown ? 'Hide' : 'Show'} password</span>
      </button>
      {/* Beside the label, so the buttons below never move while someone is clicking them. */}
      <p role="status" className="absolute right-0 bottom-full mb-[1px] text-xs font-medium text-warning-text">{caps && 'Caps Lock is on'}</p>
    </div>
  )
}

const Problem = ({ error }: { error: { message: string } | null }) => (error ? <div role="alert"><Notice tone="danger">{error.message}</Notice></div> : null)

/** Sends the person to the next outstanding step. */
function useContinue() {
  const navigate = useNavigate()
  const client = useQueryClient()
  const from = (useLocation().state as { from?: string } | null)?.from
  return (step: string) => {
    client.clear()
    const target = step === 'MFA' ? '/mfa' : step === 'ORGANIZATION' ? '/select-organization' : from?.startsWith('/') && !from.startsWith('//') ? from : '/'
    void navigate(target, { replace: true, state: { from } })
  }
}

/** Only the address is kept, and only in this browser. The password never is. */
const remembered = {
  read: () => { try { return localStorage.getItem('buildsure-email') ?? '' } catch { return '' } },
  write: (email: string) => { try { if (email) localStorage.setItem('buildsure-email', email); else localStorage.removeItem('buildsure-email') } catch { /* Storage can be unavailable. */ } },
}

const box = 'h-37 rounded-[calc(6*var(--c))] border-line-strong/40 bg-surface pr-[44px] pl-42 text-[max(13px,calc(11.5*var(--c)))]'

export function LoginPage() {
  const go = useContinue()
  const [saved] = useState(remembered.read)
  const [email, setEmail] = useState(saved)
  const [remember, setRemember] = useState(true)
  const [password, setPassword] = useState('')
  const passwordBox = useRef<HTMLInputElement>(null)
  const login = useAction((body: { email: string; password: string }) => unwrap(api.POST('/api/v1/auth/login', { body })), { quiet: true, onSuccess: (s) => go(s.next_step) })
  const openDemo = () => login.mutate({ email: 'admin@demo.buildsure.example', password: 'demo-password-2026' })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    remembered.write(remember ? email.trim() : '')
    // After a refusal the password is selected, so typing replaces it.
    login.mutate({ email: email.trim(), password }, { onError: () => passwordBox.current?.select() })
  }
  return (
    <AuthLayout plain={false} title={<>Welcome Back <span aria-hidden>👋</span></>} intro="Sign in to continue to your construction workspace">
      <form onSubmit={submit}>
        {login.error && <div className="plain mb-12"><Problem error={login.error} /></div>}
        <label className="relative block">
          <span className="sr-only">Work email</span>
          <Input type="email" className={box} autoComplete="username" placeholder="Enter your work email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          <Mail className="pointer-events-none absolute top-1/2 left-[12px] size-[18px] -translate-y-1/2" aria-hidden />
        </label>
        <div className="mt-15">
          <label htmlFor="password" className="sr-only">Password</label>
          <PasswordInput id="password" ref={passwordBox} className={box} autoComplete="current-password" placeholder="Enter your password" required autoFocus={!!saved} value={password} onChange={(e) => setPassword(e.target.value)} />
        </div>
        <div className="mt-12 flex items-center justify-between text-[max(12px,calc(10.5*var(--c)))] leading-[1.5] font-medium">
          <label className="flex items-center gap-7" title="Saves your email address in this browser"><input type="checkbox" className="size-14 shrink-0" checked={remember} onChange={(e) => setRemember(e.target.checked)} />Remember me</label>
          <Link to="/forgot-password" className="text-[#0b57e3] hover:underline dark:text-[#8cc0ff]">Forgot password?</Link>
        </div>
        <button type="submit" disabled={login.isPending} aria-busy={login.isPending || undefined} className="mt-16 flex h-40 w-full items-center justify-center gap-10 rounded-[calc(12*var(--c))] bg-[linear-gradient(180deg,#0a4fd0,#0a2f9e)] text-[calc(12.5*var(--c))] font-semibold text-white shadow-md hover:brightness-115 disabled:opacity-60">
          <span className="grid size-19 place-items-center rounded-full bg-white text-[#0a2f9e]">{login.isPending ? <Loader2 className="size-13 animate-spin" aria-hidden /> : <ArrowRight className="size-13" strokeWidth={2.5} aria-hidden />}</span>Sign In
        </button>
      </form>
      {/* Vite removes this from production builds, together with the demo password. The demo cannot be installed there. */}
      {import.meta.env.DEV && <>
        <p className="mt-8 flex items-center gap-18 text-[calc(11.5*var(--c))] leading-[1.25] font-medium before:h-px before:flex-1 before:bg-line-strong/50 after:h-px after:flex-1 after:bg-line-strong/50">or</p>
        <button type="button" disabled={login.isPending} onClick={openDemo} className="mt-7 flex h-33 w-full items-center justify-center gap-11 rounded-[calc(6*var(--c))] border border-[#3f8ff8] text-[calc(11.5*var(--c))] font-semibold hover:bg-primary-soft"><Play className="size-12 fill-current" aria-hidden />Try Demo Project</button>
        <button type="button" disabled={login.isPending} onClick={openDemo} className="mt-17 flex h-45 w-full items-center gap-17 rounded-[calc(7*var(--c))] border border-[#c4dcfb] bg-[#dbe9fd] px-15 text-left whitespace-nowrap hover:brightness-97 dark:border-[#2a4680] dark:bg-[#16295a]">
          <span className="text-[calc(18*var(--c))] leading-none" aria-hidden>💡</span>
          <span className="flex-1 leading-[1.35]"><span className="block text-[calc(10.5*var(--c))] font-bold text-[#0a3fae] dark:text-[#9ccaff]">Explore with sample data</span><span className="block text-[calc(10*var(--c))] font-medium">No password required for demo.</span></span>
          <ChevronRight className="size-14 text-[#0a3fae] dark:text-[#9ccaff]" strokeWidth={2.5} aria-hidden />
        </button>
      </>}
    </AuthLayout>
  )
}

export function MfaPage() {
  const go = useContinue()
  const [code, setCode] = useState('')
  const verify = useAction(() => unwrap(api.POST('/api/v1/auth/mfa/verify', { body: { code } })), { quiet: true, onSuccess: (s) => go(s.next_step) })
  return (
    <AuthLayout title="Two-step verification" intro="Enter the 6-digit code from your authenticator app.">
      <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); verify.mutate(undefined) }}>
        <Problem error={verify.error} />
        <Field label="Verification code">{(f) => <Input {...f} inputMode="numeric" autoComplete="one-time-code" pattern="\d{6}" maxLength={6} required autoFocus className="h-11 font-mono text-lg tracking-[0.3em]" value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} />}</Field>
        <Button type="submit" size="md" className="h-11 w-full" busy={verify.isPending}>Verify</Button>
        <Button asChild variant="link"><Link to="/login">Back to sign in</Link></Button>
      </form>
    </AuthLayout>
  )
}

export function OrganizationPage() {
  const go = useContinue()
  const session = useApi('/api/v1/auth/session', undefined, { retry: false, refetchInterval: false })
  const choose = useAction((id: string) => unwrap(api.POST('/api/v1/auth/organization', { body: { organization_id: id } })), { onSuccess: () => go('READY') })
  if (session.error?.status === 401) return <Navigate to="/login" replace />
  if (session.data?.next_step === 'MFA') return <Navigate to="/mfa" replace />
  return (
    <AuthLayout title="Choose an organization">
      <Loaded query={session} rows={2}>{(s) => s.organizations?.length ? (
        <ul className="space-y-2">{s.organizations.map(({ organization, role }) => (
          <li key={organization.id}>
            <button type="button" disabled={choose.isPending} onClick={() => choose.mutate(organization.id)} className="flex w-full items-center gap-3 rounded-lg border p-3.5 text-left hover:bg-muted">
              <Building2 className="size-5 text-ink-soft" aria-hidden />
              <span className="flex-1"><span className="block text-sm font-medium">{organization.name}</span><span className="block text-xs text-ink-soft">{words(role)}</span></span>
              <ChevronRight className="size-4 text-ink-soft" aria-hidden />
            </button>
          </li>
        ))}</ul>
      ) : <p className="text-sm">You are not a member of any organization. Ask an administrator to add you.</p>}</Loaded>
    </AuthLayout>
  )
}

export function ForgotPasswordPage() {
  const [email, setEmail] = useState('')
  const send = useAction(() => unwrap(api.POST('/api/v1/auth/forgot-password', { body: { email } })), { quiet: true })
  return (
    <AuthLayout title="Reset your password" intro={send.data ? undefined : 'Enter the email address you sign in with.'}>
      {send.data ? (
        <div className="space-y-4 text-sm">
          <p>{send.data.email_configured ? 'If that address has an account, a reset link is on its way. It works for one hour.' : 'This installation does not send email. Ask your administrator for a password link.'}</p>
          <Button asChild variant="link"><Link to="/login">Back to sign in</Link></Button>
        </div>
      ) : (
        <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); send.mutate(undefined) }}>
          <Problem error={send.error} />
          <Field label="Email">{(f) => <Input {...f} type="email" className="h-11" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />}</Field>
          <Button type="submit" size="md" className="h-11 w-full" busy={send.isPending}>Continue</Button>
          <Button asChild variant="link"><Link to="/login">Back to sign in</Link></Button>
        </form>
      )}
    </AuthLayout>
  )
}

export function ResetPasswordPage() {
  // The token is in the URL fragment, which browsers never send to a server.
  const token = useLocation().hash.slice(1)
  const [password, setPassword] = useState('')
  const [repeat, setRepeat] = useState('')
  const reset = useAction(() => unwrap(api.POST('/api/v1/auth/reset-password', { body: { token, password } })), { quiet: true })
  const mismatch = repeat !== '' && repeat !== password
  if (!token) return <AuthLayout title="This link is incomplete" intro="Open the full link again, or request a new one."><Button asChild><Link to="/forgot-password">Request a new link</Link></Button></AuthLayout>
  if (reset.data) return <AuthLayout title="Password saved" intro="Sign in with your new password."><Button asChild size="md"><Link to="/login">Sign in</Link></Button></AuthLayout>
  return (
    <AuthLayout title="Choose a new password">
      <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); if (password === repeat) reset.mutate(undefined) }}>
        <Problem error={reset.error} />
        <Field label="New password" hint="At least 12 characters.">{(f) => <PasswordInput {...f} autoComplete="new-password" minLength={12} required autoFocus value={password} onChange={(e) => setPassword(e.target.value)} />}</Field>
        <Field label="Repeat new password" error={mismatch ? 'The passwords do not match.' : undefined}>{(f) => <PasswordInput {...f} autoComplete="new-password" required value={repeat} onChange={(e) => setRepeat(e.target.value)} />}</Field>
        <Button type="submit" size="md" className="h-11 w-full" busy={reset.isPending}>Save password</Button>
      </form>
    </AuthLayout>
  )
}
