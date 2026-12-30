import { useQueryClient } from '@tanstack/react-query'
import { ArrowLeftRight, Bell, Building2, Check, ChevronDown, Crown, HelpCircle, LogOut, Menu as MenuIcon, Monitor, Moon, PanelLeftClose, PanelLeftOpen, Search, Sun, UserRound } from 'lucide-react'
import { Suspense, useEffect, useState } from 'react'
import { Link, Navigate, NavLink, Outlet, useLocation, useNavigate, useParams } from 'react-router'
import { CommandMenu } from '@/components/navigation/command-menu'
import { navigation } from '@/components/navigation/items'
import { Button } from '@/components/ui/button'
import { Mark } from '@/components/ui/mark'
import { Dialog, Menu, MenuItem, MenuLabel, MenuSeparator, Tooltip } from '@/components/ui/overlay'
import { ErrorState, LoadingRows } from '@/components/ui/page'
import { byProject, useMe, useProjectId } from '@/hooks/session'
import { api, onSignedOut, unwrap, useAction, useApi } from '@/services/api'
import { useUi } from '@/stores/ui'
import type { Me } from '@/types'
import { cn } from '@/utils/cn'
import { initials, timeAgo, words } from '@/utils/format'

function Logo({ small }: { small?: boolean }) {
  return (
    <Link to="/" className="flex items-center gap-9 text-white" aria-label={small ? 'BuildSure AI home' : undefined}>
      <Mark className={small ? 'h-31 w-28' : 'h-43 w-39'} />
      {!small && <span className="whitespace-nowrap"><span className="block text-[calc(13.5*var(--c))] leading-[1.3] font-bold tracking-tight">BuildSure <span className="text-[#8cc0ff]">AI</span></span><span className="block text-[max(10px,calc(7.2*var(--c)))] leading-[1.3] text-slate-300">Construction Intelligence</span></span>}
    </Link>
  )
}

function SidebarNav({ me, small, onNavigate }: { me: Me; small?: boolean; onNavigate?: () => void }) {
  const queue = useApi('/api/v1/reviews', byProject(useProjectId()))
  return (
    <nav aria-label="Main" className="min-h-0 flex-1 overflow-y-auto px-12 pb-8">
      {navigation.map((group) => (
        <div key={group.title ?? ''}>
          {group.title && !small && <p className="tx-90 px-6 pt-12 pb-3 text-[#a9bbe6]">{group.title}</p>}
          <ul className={cn(small && group.title && 'mt-8 border-t border-white/10 pt-8')}>
            {group.items.filter((i) => !i.permission || me.permissions.includes(i.permission)).map(({ label, to, icon: Icon }) => {
              const count = to === '/queue' ? queue.data?.length ?? 0 : 0
              const shown = count > 99 ? '99+' : count
              const link = (
                <NavLink to={to} end={to === '/'} onClick={onNavigate} aria-label={small ? (count > 0 ? `${label}, ${shown} waiting` : label) : undefined} className={({ isActive }) => cn('tx-98 relative flex items-center gap-12 rounded-[calc(7*var(--c))] px-10 text-slate-100 transition-colors hover:bg-white/10', group.title ? 'h-26' : 'h-29', isActive && 'bg-[#0a55f5] font-medium text-white hover:bg-[#0a55f5]', small && 'justify-center px-0')}>
                  <Icon className="size-16 shrink-0" strokeWidth={1.75} aria-hidden />
                  {!small && <span className="truncate">{label}</span>}
                  {count > 0 && <span className={cn('grid h-15 min-w-15 place-items-center rounded-full bg-[#dc2626] px-3 text-[max(11px,calc(8.5*var(--c)))] font-semibold text-white', small ? 'absolute top-0 right-0' : 'ml-auto')}>{shown}<span className="sr-only"> waiting</span></span>}
                </NavLink>
              )
              return <li key={to}>{small ? <Tooltip label={label}><div>{link}</div></Tooltip> : link}</li>
            })}
          </ul>
        </div>
      ))}
    </nav>
  )
}

/** Shares the live check of the notifications, so the light is never green while the server is down. */
function SystemStatus() {
  const health = useApi('/api/v1/notifications')
  return (
    <span role="status" className="tx-85 flex items-center gap-7 text-slate-100">
      <span className={cn('size-7 rounded-full', health.error ? 'bg-[#ef4444]' : health.data ? 'bg-[#16b364]' : 'bg-slate-400')} aria-hidden />
      {health.error ? 'System Offline' : health.data ? 'System Online' : 'Checking'}
    </span>
  )
}

function UpgradeCard() {
  const [open, setOpen] = useState(false)
  return (
    <div className="mx-12 mb-11 rounded-[calc(8*var(--c))] border border-[#2a4180] bg-[linear-gradient(160deg,#14255c,#0b1a45)] px-10 pt-9 pb-10 text-center text-white [@media(max-height:739px)]:hidden">
      <Crown className="mx-auto size-18 fill-[#ffb020] text-[#ffb020]" aria-hidden />
      <p className="tx-98 mt-3 font-semibold">Upgrade to Pro</p>
      <p className="mt-2 text-[max(11px,calc(8*var(--c)))] leading-[1.4] text-slate-200">Unlock advanced features and enterprise capabilities.</p>
      <button type="button" onClick={() => setOpen(true)} className="tx-88 mt-7 h-23 w-85 rounded-[calc(7*var(--c))] bg-[#0a55f5] font-semibold hover:brightness-110">View Plans</button>
      <Dialog open={open} onClose={() => setOpen(false)} title="Plans">
        <p className="text-sm">Paid plans are not available yet. Your workspace already has every feature in this version.</p>
      </Dialog>
    </div>
  )
}

function ProjectPicker({ me }: { me: Me }) {
  const projects = useApi('/api/v1/projects')
  const current = useProjectId()
  const { projectId: inUrl } = useParams()
  const setProject = useUi((s) => s.setProject)
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const chosen = projects.data?.find((p) => p.id === current)

  // Forget a stored project that this person can no longer open.
  useEffect(() => {
    if (projects.data && current && !inUrl && !chosen) setProject(null)
  }, [projects.data, current, inUrl, chosen, setProject])

  const pick = (id: string | null) => {
    setProject(id)
    if (inUrl) void navigate(id ? pathname.replace(inUrl, id) : '/projects')
  }
  const label = chosen?.name ?? me.organization.name
  return (
    <Menu
      trigger={
        <button type="button" aria-label={`Project: ${chosen?.name ?? 'All projects'}, ${me.organization.name}`} title={me.organization.is_demo ? 'Projects, people and documents are synthetic.' : undefined} className="tx-90 flex h-30 min-w-0 items-center gap-8 rounded-[calc(9*var(--c))] border bg-surface px-10 font-semibold shadow-card hover:bg-muted sm:min-w-169 sm:max-w-240">
          <Building2 className="size-14 shrink-0 text-[#1d3f9c] dark:text-[#9ccaff]" aria-hidden />
          <span className="truncate">{label}</span>
          <ChevronDown className="ml-auto size-12 shrink-0 text-primary-text" aria-hidden />
        </button>
      }
    >
      <MenuItem onSelect={() => pick(null)}><Check className={cn(chosen && 'invisible')} />All projects</MenuItem>
      <MenuSeparator />
      {projects.data?.map((p) => (
        <MenuItem key={p.id} onSelect={() => pick(p.id)}>
          <Check className={cn(p.id !== current && 'invisible')} />
          <span className="font-mono text-xs text-ink-soft">{p.number}</span>{p.name}
        </MenuItem>
      ))}
      <MenuSeparator />
      <MenuItem onSelect={() => void navigate('/select-organization')}><ArrowLeftRight />Change organization</MenuItem>
      {me.organization.is_demo && <MenuLabel>Demo workspace. Projects, people and documents are synthetic.</MenuLabel>}
    </Menu>
  )
}

function Notifications() {
  const list = useApi('/api/v1/notifications')
  const navigate = useNavigate()
  const read = useAction((ids: string[] | null) => unwrap(api.POST('/api/v1/notifications/read', { body: { ids } })), {})
  const unread = list.data?.unread ?? 0
  const shown = unread > 9 ? '9+' : unread
  return (
    <Menu trigger={
      <button type="button" className="relative grid size-30 shrink-0 place-items-center rounded-full border bg-surface text-primary-text shadow-card hover:bg-muted" aria-label={`Notifications, ${shown} unread`}>
        <Bell className="size-15" aria-hidden />
        {unread > 0 && <span className="absolute -top-3 -right-4 grid h-14 min-w-14 place-items-center rounded-full bg-[#dc2626] px-3 text-[max(10px,calc(8*var(--c)))] font-semibold text-white" aria-hidden>{shown}</span>}
      </button>
    }>
      <div className="w-80">
        <MenuLabel>Notifications</MenuLabel>
        {unread > 0 && <MenuItem onSelect={() => read.mutate(null)}><Check />Mark all as read</MenuItem>}
        {list.data?.items.length ? list.data.items.map((n) => (
          <MenuItem key={n.id} className="items-start" onSelect={() => { if (!n.read_at) read.mutate([n.id]); if (n.link) void navigate(n.link) }}>
            <span className={cn('mt-1.5 size-2 shrink-0 rounded-full', n.read_at ? 'bg-transparent' : 'bg-primary')} />
            <span>{n.title}<span className="block text-xs text-ink-soft">{timeAgo(n.created_at)}</span></span>
          </MenuItem>
        )) : <p className="px-2.5 py-6 text-center text-[13px] text-ink-soft">No notifications</p>}
      </div>
    </Menu>
  )
}

const steps = [
  ['Upload', 'the equipment schedule, specification and manufacturer’s product data as PDFs.'],
  ['Extraction', 'reads each value, then reads it a second time from the page image. If the two readings differ, the value is flagged.'],
  ['Rules', 'compare the values. Missing, conflicting or unverified evidence never passes.'],
  ['You review', 'each finding next to its source, correct any wrong value, and record a decision.'],
  ['An authorised person', 'records the official outcome. The software never approves anything.'],
] as const

/** With `play`, the steps light up one after another. */
export function HelpDialog({ open, onClose, play }: { open: boolean; onClose: () => void; play?: boolean }) {
  const [step, setStep] = useState(0)
  const playing = open && play && step < steps.length
  useEffect(() => {
    if (!playing) return
    const next = setTimeout(() => setStep(step + 1), 2200)
    return () => clearTimeout(next)
  }, [playing, step])
  return (
    <Dialog open={open} onClose={() => { setStep(0); onClose() }} title="How BuildSure AI works">
      <ol className="space-y-1 text-sm">
        {steps.map(([name, text], i) => (
          <li key={name} className={cn('flex gap-3 rounded-lg p-2.5 transition-colors', playing && i === step && 'bg-primary-soft')}>
            <span className="grid size-6 shrink-0 place-items-center rounded-full bg-primary-hover text-xs font-semibold text-white" aria-hidden>{i + 1}</span>
            <span><strong>{name}</strong> {text}</span>
          </li>
        ))}
      </ol>
      {play && !playing && <Button variant="secondary" className="mt-3" onClick={() => setStep(0)}>Play again</Button>}
      <p className="mt-5 text-[13px] text-ink-soft">In a review, press <kbd className="rounded border px-1.5 py-0.5 font-mono text-xs">?</kbd> for its shortcuts. Press <kbd className="rounded border px-1.5 py-0.5 font-mono text-xs">Ctrl K</kbd> to search or go to any page.</p>
    </Dialog>
  )
}

function AccountMenu({ me, onHelp }: { me: Me; onHelp: () => void }) {
  const { theme, setTheme, setProject } = useUi()
  const client = useQueryClient()
  const navigate = useNavigate()
  const signOut = useAction(() => unwrap(api.POST('/api/v1/auth/logout')), {
    onSuccess: () => {
      setProject(null)
      void navigate('/login')
      client.clear()
    },
  })
  return (
    <Menu trigger={
      <button type="button" className="tx-88 flex shrink-0 items-center gap-8 rounded-full pr-2 text-left hover:bg-muted">
        <span className="grid size-31 place-items-center rounded-full bg-[linear-gradient(160deg,#0a4ff0,#0a2f9e)] text-[calc(11*var(--c))] font-semibold text-white" aria-hidden>{initials(me.name)}</span>
        <span className="hidden leading-[1.45] md:block" aria-hidden><span className="block text-ink-soft">Welcome,</span><span className="block max-w-110 truncate font-semibold">{me.name}</span></span>
        <span className="sr-only">Account menu</span>
        <ChevronDown className="hidden size-12 text-ink-soft sm:block" aria-hidden />
      </button>
    }>
      <MenuLabel><span className="block text-[13px] font-medium text-ink">{me.name}</span>{words(me.role)}, {me.organization.name}</MenuLabel>
      <MenuSeparator />
      <MenuItem onSelect={() => void navigate('/profile')}><UserRound />Profile and security</MenuItem>
      <MenuItem onSelect={onHelp}><HelpCircle />Help</MenuItem>
      <MenuSeparator />
      {([['light', Sun], ['dark', Moon], ['system', Monitor]] as const).map(([value, Icon]) => (
        <MenuItem key={value} onSelect={() => setTheme(value)}><Icon />{words(value)} theme{theme === value && <Check className="ml-auto" />}</MenuItem>
      ))}
      <MenuSeparator />
      <MenuItem onSelect={() => signOut.mutate(undefined)}><LogOut />Sign out</MenuItem>
    </Menu>
  )
}

export function AppShell() {
  const me = useMe()
  const { sidebarCollapsed: small, toggleSidebar } = useUi()
  const [mobileOpen, setMobileOpen] = useState(false)
  const [commandOpen, setCommandOpen] = useState(false)
  const [helpOpen, setHelpOpen] = useState(false)
  const client = useQueryClient()
  const navigate = useNavigate()
  const { pathname, search } = useLocation()

  useEffect(() => onSignedOut(() => {
    client.clear()
    void navigate('/login', { replace: true, state: { from: pathname + search } })
  }), [client, navigate, pathname, search])

  if (me.error?.code === 'organization_required') return <Navigate to="/select-organization" replace />
  if (me.error && !me.data && me.error.status !== 401) return <ErrorState error={me.error} retry={() => void me.refetch()} />
  if (!me.data) return <LoadingRows />
  const user = me.data

  return (
    <div className="shell flex h-full bg-canvas">
      <a href="#main" className="sr-only z-[70] rounded bg-surface p-3 focus:not-sr-only focus:fixed focus:top-2 focus:left-2">Skip to content</a>
      <aside className={cn('u hidden shrink-0 flex-col bg-navy lg:flex', small ? 'w-52' : 'w-[max(196px,calc(169*var(--c)))]')}>
        <div className={cn('flex h-80 shrink-0 items-center pb-4', small ? 'justify-center' : 'px-14')}><Logo small={small} /></div>
        <SidebarNav me={user} small={small} />
        {!small && <UpgradeCard />}
        <div className={cn('flex h-39 shrink-0 items-center border-t border-white/10 px-12', small ? 'justify-center' : 'justify-between')}>
          {!small && <SystemStatus />}
          <button type="button" onClick={toggleSidebar} className="grid size-24 place-items-center rounded-md text-slate-300 hover:bg-white/10 hover:text-white" aria-label={small ? 'Expand sidebar' : 'Collapse sidebar'}>
            {small ? <PanelLeftOpen className="size-14" /> : <PanelLeftClose className="size-14" />}
          </button>
        </div>
      </aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button type="button" className="absolute inset-0 bg-black/50" aria-label="Close menu" onClick={() => setMobileOpen(false)} />
          <aside className="u relative flex h-full w-210 flex-col bg-navy" onKeyDown={(e) => e.key === 'Escape' && setMobileOpen(false)}>
            <div className="flex h-72 shrink-0 items-center px-20"><Logo /></div>
            <SidebarNav me={user} onNavigate={() => setMobileOpen(false)} />
            <div className="flex h-39 shrink-0 items-center border-t border-white/10 px-16"><SystemStatus /></div>
          </aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="u flex h-59 shrink-0 items-center gap-8 px-12 sm:gap-14 lg:pr-14 lg:pl-17">
          <button type="button" className="grid size-30 shrink-0 place-items-center rounded-md hover:bg-muted lg:hidden" aria-label="Open menu" onClick={() => setMobileOpen(true)}><MenuIcon className="size-18" /></button>
          <button type="button" onClick={() => setCommandOpen(true)} aria-keyshortcuts="Control+K" className="tx-92 flex h-30 min-w-0 shrink-0 items-center gap-8 rounded-[calc(10*var(--c))] bg-[#dfe7f7] px-11 text-left text-[#3f5078] hover:brightness-97 md:shrink md:basis-387 dark:bg-surface dark:text-ink-soft">
            <Search className="size-14 shrink-0" aria-hidden /><span className="sr-only md:not-sr-only md:truncate">Search projects, drawings, or RFIs... <span className="ml-3">(Ctrl + K)</span></span>
          </button>
          <span className="ml-auto" />
          <ProjectPicker me={user} />
          <Notifications />
          <AccountMenu me={user} onHelp={() => setHelpOpen(true)} />
        </header>
        <main id="main" tabIndex={-1} className="relative min-h-0 flex-1 overflow-y-auto outline-none">
          <Suspense fallback={<LoadingRows />}><Outlet /></Suspense>
        </main>
      </div>
      <CommandMenu open={commandOpen} setOpen={setCommandOpen} />
      <HelpDialog open={helpOpen} onClose={() => setHelpOpen(false)} />
    </div>
  )
}

/** Standard page width and padding. Full-height workspaces do not use it. */
export const Page = ({ children }: { children: React.ReactNode }) => <div className="mx-auto max-w-[1400px] p-4 sm:p-6 lg:p-8 3xl:max-w-[1840px] 3xl:px-8">{children}</div>
