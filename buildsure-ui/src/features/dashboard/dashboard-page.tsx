import {
  ArrowDown, ArrowRight, ArrowUp, ChartNoAxesColumnIncreasing, Check, CircleCheck, CircleX, Clock, CloudUpload, FileCheck2, FileText, Folder, Lightbulb,
  MessageSquareText, Play, Scale, ShieldCheck, Sparkles, TriangleAlert, Zap, type LucideIcon,
} from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router'
import { HelpDialog } from '@/app/layouts/app-shell'
import site from '@/assets/site.webp'
import unit from '@/assets/unit.webp'
import { Ring, Sparkline, TrendChart } from '@/components/charts/trend'
import { Card, Loaded } from '@/components/ui/page'
import { RfiForm } from '@/features/rfis/rfi-form'
import { byProject, useCan, useProjectId } from '@/hooks/session'
import { LIVE, useApi } from '@/services/api'
import type { Activity, Dashboard } from '@/types'
import { cn } from '@/utils/cn'
import { change, plural, shortAgo } from '@/utils/format'

const [blue, violet, green, orange] = ['#0b6bff', '#8b45f5', '#12b76a', '#f79009']
const panel = 'rounded-[calc(10*var(--c))]'
const pill = 'tx-92 inline-flex h-29 items-center gap-7 rounded-full font-semibold'

function Heading({ icon: Icon, tint, children, more }: { icon: LucideIcon; tint?: string; children: string; more?: ReactNode }) {
  return (
    <div className="flex min-h-22 flex-wrap items-center justify-between gap-6">
      <h2 className="flex items-center gap-8 text-[max(15px,calc(13*var(--c)))] leading-[1.3] font-bold tracking-tight"><Icon className={cn('size-16 shrink-0 text-primary', tint)} aria-hidden />{children}</h2>
      {more}
    </div>
  )
}
const More = ({ to, children }: { to: string; children: string }) => <Link to={to} className="tx-88 inline-flex items-center gap-3 font-semibold text-primary-text hover:underline">{children}<ArrowRight className="size-10" aria-hidden /></Link>

function Hero({ canStart, onDemo }: { canStart: boolean; onDemo: () => void }) {
  return (
    <section aria-label="Welcome" className={cn(panel, 'relative isolate overflow-hidden border bg-[linear-gradient(180deg,#a5cbfc,#eaf3ff_65%)] shadow-card dark:bg-[linear-gradient(180deg,#132a63,#0d1a3d)]')}>
      {/* The picture keeps its shape and stays on the right. Its left edge fades into the sky behind the text. */}
      <div className="absolute top-0 right-0 -z-10 h-173 w-587 max-lg:opacity-60 max-md:hidden">
        <img src={site} alt="" className="size-full [mask-image:linear-gradient(90deg,transparent,#000_22%)] dark:brightness-55 dark:saturate-80" />
        <ul className="absolute top-50 right-10 grid h-82 w-max min-w-149 content-center gap-8 rounded-[calc(8*var(--c))] border border-white/60 bg-[#dbe5f5]/80 px-10 text-[max(11px,calc(8.8*var(--c)))] tracking-tight font-semibold whitespace-nowrap text-[#0b1437] backdrop-blur-md dark:border-white/20 dark:bg-[#0d1838]/85 dark:text-white">
          {['AI-Powered Analysis', '100% Traceable Results', 'Enterprise-Grade Security'].map((t) => <li key={t} className="flex items-center gap-7"><span className="grid size-14 place-items-center rounded-[calc(4*var(--c))] bg-[#0f9d6b] text-white"><Check className="size-10" strokeWidth={3.5} aria-hidden /></span>{t}</li>)}
        </ul>
      </div>
      <div className="flex min-h-173 flex-col items-start justify-center px-16 py-12 sm:px-28">
        <p className="tx-92 inline-flex h-19 items-center gap-8 rounded-full border border-[#4d94f7] bg-white/50 px-10 font-semibold dark:bg-white/10">Build Smarter with AI<span aria-hidden>🚀</span></p>
        <p className="mt-4 text-[calc(24*var(--c))] leading-[1.03] font-bold tracking-tight sm:text-[calc(28.5*var(--c))]">Construction decisions,<br /><span className="text-[#0a50ee] dark:text-[#8cc0ff]">backed by evidence.</span></p>
        <p className="tx-106 mt-8 font-medium max-[68rem]:max-w-290">Analyze HVAC submittals, detect conflicts, and get accurate insights instantly.</p>
        <div className="mt-11 flex flex-wrap gap-10">
          {canStart && <Link to="/reviews/new" className={cn(pill, 'bg-[linear-gradient(180deg,#0a5cff,#0a42dc)] px-14 text-white shadow-md hover:brightness-110')}><Zap className="size-11 fill-[#ffd27a] text-[#ffd27a]" aria-hidden />Start a New Review<ArrowRight className="size-11" aria-hidden /></Link>}
          <button type="button" onClick={onDemo} className={cn(pill, 'bg-surface px-13 shadow-md hover:bg-muted')}><span className="grid size-14 place-items-center rounded-[calc(4*var(--c))] bg-[#0b6bff] text-white"><Play className="size-8 fill-current" aria-hidden /></span>Watch Demo</button>
        </div>
      </div>
    </section>
  )
}

function Total({ label, to, icon: Icon, tint, color, values }: { label: string; to: string; icon: LucideIcon; tint: string; color: string; values: number[] }) {
  const [before, now] = [values[0] ?? 0, values.at(-1) ?? 0]
  const Arrow = now < before ? ArrowDown : ArrowUp
  return (
    <Link to={to} className={cn(panel, 'relative flex h-72 items-start gap-10 overflow-hidden border bg-surface pt-11 pl-10 shadow-card transition-shadow hover:shadow-lg')}>
      <span className={cn('grid size-39 shrink-0 place-items-center rounded-[calc(10*var(--c))]', tint)}><Icon className="size-22" aria-hidden /></span>
      <span className="relative z-10 min-w-0">
        <span className="tx-98 block font-medium whitespace-nowrap">{label}</span>
        <span className="block text-[calc(16.5*var(--c))] leading-[1.25] font-bold tabular-nums">{now.toLocaleString()}</span>
        <span className={cn('tx-85 flex items-center gap-3 font-semibold', now > before ? 'text-success-text' : 'text-ink-soft')} title="Compared with 30 days ago">{now !== before && <Arrow className="size-9" strokeWidth={3} aria-hidden />}{change(before, now)}<span className="sr-only"> in 30 days</span></span>
      </span>
      <Sparkline values={values} color={color} className="absolute right-6 bottom-0 h-38 w-[42%]" />
    </Link>
  )
}

const ranges = [['7D', 7], ['30D', 30], ['90D', 90], ['1Y', 365]] as const
const lines = [{ key: 'projects', label: 'Projects', color: blue }, { key: 'reviews', label: 'Reviews', color: violet }, { key: 'rfis', label: 'RFIs', color: green }] as const

function Analytics({ trend }: { trend: Dashboard['trend'] }) {
  const [days, setDays] = useState(30)
  return (
    <Card className={cn(panel, 'flex flex-col px-9 pt-8 pb-6')}>
      <Heading icon={ChartNoAxesColumnIncreasing} tint="[stroke-linecap:butt] [stroke-width:5]" more={
        <div role="group" aria-label="Period" className="flex gap-3 rounded-full bg-muted">{ranges.map(([label, n]) => <button key={n} type="button" aria-pressed={days === n} onClick={() => setDays(n)} className={cn('tx-85 h-19 min-w-31 rounded-full px-6 font-semibold hover:bg-line', days === n && 'bg-[#0a55f5] text-white hover:bg-[#0a55f5]')}>{label}</button>)}</div>
      }>Project Analytics</Heading>
      <ul className="tx-88 mt-5 flex justify-end gap-12 border-t pt-4 pr-14 font-medium">{lines.map((l) => <li key={l.key} className="flex items-center gap-6"><span className="size-7 rounded-full" style={{ background: l.color }} aria-hidden />{l.label}</li>)}</ul>
      <TrendChart title={`Total projects, reviews and RFIs in the last ${days} days`} rows={trend.slice(-days - 1)} lines={[...lines]} />
    </Card>
  )
}

function QuickActions({ can }: { can: (permission: string) => boolean }) {
  const [open, setOpen] = useState<'rfi' | null>(null)
  const navigate = useNavigate()
  const actions: [string, LucideIcon, string, string | (() => void), string?][] = [
    ['Upload Drawings', CloudUpload, 'text-[#0b6bff]', '/upload?category=DRAWING', 'document.upload'],
    ['Review Submittal', FileCheck2, 'text-[#12a865]', '/compliance'],
    ['Create RFI', MessageSquareText, 'fill-[#4f46e5] text-[#4f46e5] [&>path:not(:first-child)]:stroke-white', () => setOpen('rfi'), 'rfi.edit'],
    ['Compare Drawings', Scale, 'text-[#0b6bff]', '/revisions'],
    ['Run AI Analysis', Sparkles, 'fill-[#4f46e5] text-[#4f46e5]', '/reviews/new', 'submittal.edit'],
    ['View Reports', ChartNoAxesColumnIncreasing, '[stroke-linecap:butt] [stroke-width:5] text-[#0b6bff]', '/reports'],
  ]
  const tile = 'tx-92 flex min-h-64 flex-col items-center justify-center gap-6 rounded-[calc(8*var(--c))] border bg-surface p-4 text-center leading-[1.3] font-semibold shadow-card transition-colors hover:border-primary hover:bg-primary-soft'
  return (
    <Card className={cn(panel, 'flex flex-col px-10 pt-8 pb-9')}>
      <Heading icon={Zap} tint="fill-current">Quick Actions</Heading>
      <div className="mt-9 grid flex-1 grid-cols-3 gap-7">
        {actions.filter(([, , , , permission]) => !permission || can(permission)).map(([label, Icon, tint, run]) => {
          const body = <><Icon className={cn('size-20 dark:brightness-135', tint)} aria-hidden /><span className="max-w-58">{label}</span></>
          return typeof run === 'string' ? <Link key={label} to={run} className={tile}>{body}</Link> : <button key={label} type="button" onClick={run} className={tile}>{body}</button>
        })}
      </div>
      {open === 'rfi' && <RfiForm onClose={() => setOpen(null)} onSaved={(id) => void navigate(`/rfis/${id}`)} />}
    </Card>
  )
}

/** Whole percentages that add up to 100. Checks that do not apply are left out. */
export function shares(findings: Record<string, number>) {
  const [pass, fail, open] = [findings.PASS ?? 0, findings.FAIL ?? 0, findings.NEEDS_REVIEW ?? 0]
  const total = pass + fail + open
  if (!total) return { compliant: 0, issues: 0, pending: 0, pass, total }
  const [issues, pending] = [Math.round((fail / total) * 100), Math.round((open / total) * 100)]
  return { compliant: 100 - issues - pending, issues, pending, pass, total }
}

function Compliance({ findings }: { findings: Record<string, number> }) {
  const s = shares(findings)
  const rows = [['Compliant', s.compliant, green], ['Issues', s.issues, orange], ['Pending', s.pending, '#98a7c4']] as const
  return (
    <Card className={cn(panel, 'flex flex-col px-9 pt-8 pb-7')}>
      <Heading icon={ShieldCheck} tint="fill-current [&>path:last-child]:stroke-white">Compliance Overview</Heading>
      <div className="flex flex-1 items-center gap-9 pt-4">
        <Ring parts={rows.map(([, share, color]) => ({ share, color }))} className="relative size-61 shrink-0">{s.total ? `${s.compliant}%` : '–'}</Ring>
        <div className="min-w-0 flex-1"><p className="tx-94 font-semibold">Overall Compliance</p><p className="tx-80 mt-3 text-success-text">{s.total ? `(${s.pass} of ${plural(s.total, 'check')})` : '(No checks yet)'}</p></div>
        <dl className="tx-88 grid shrink-0 grid-cols-[auto_auto] gap-x-9 gap-y-7">{rows.map(([label, share, color]) => <div key={label} className="contents"><dt className="flex items-center gap-6"><span className="size-8 rounded-full" style={{ background: color }} aria-hidden />{label}</dt><dd className="text-right font-semibold tabular-nums">{share}%</dd></div>)}</dl>
      </div>
    </Card>
  )
}

/** Decisions in the last four weeks against the four before. */
export function pace(weeks: { decisions: number }[]): string {
  const sum = (part: { decisions: number }[]) => part.reduce((n, w) => n + w.decisions, 0)
  const [before, now] = [sum(weeks.slice(0, -4)), sum(weeks.slice(-4))]
  if (!before || before === now) return `${plural(now, 'finding')} decided this month.`
  return `Review decisions are ${Math.abs(Math.round(((now - before) / before) * 100))}% ${now > before ? 'up' : 'down'} this month.`
}

function Insights({ d }: { d: Dashboard }) {
  const failed = d.findings.FAIL ?? 0
  const items: [LucideIcon, string, string, string, string][] = [
    failed ? [CircleX, 'fill-[#e5484d] text-white', 'Conflicts', `${plural(failed, 'conflict')} found in submittals.`, '/queue'] : [CircleCheck, 'fill-[#12a865] text-white', 'Conflicts', 'No major conflicts in latest submissions.', '/compliance'],
    [ChartNoAxesColumnIncreasing, '[stroke-linecap:butt] [stroke-width:5] text-[#0b6bff]', 'Reviews', pace(d.weeks), '/reports'],
    [Clock, 'text-[#7c3aed] dark:text-[#b69cff]', 'RFIs', `${plural(d.open_rfis, 'RFI')} pending for review.`, '/rfis'],
  ]
  return (
    <Card className={cn(panel, 'flex flex-col px-10 pt-8 pb-9')}>
      <Heading icon={Lightbulb} more={<More to="/reports">View Details</More>}>Top Insights</Heading>
      <ul className="mt-7 grid flex-1 gap-8 sm:grid-cols-3">{items.map(([Icon, tint, label, text, to]) => (
        <li key={label}><Link to={to} className="flex h-full min-h-61 flex-col justify-center rounded-[calc(8*var(--c))] bg-muted px-11 py-7 hover:bg-primary-soft">
          <span className="tx-85 flex items-center gap-7 text-ink-soft"><Icon className={cn('size-17', tint)} aria-hidden />{label}</span>
          <span className="tx-96 mt-5 leading-[1.35] font-medium">{text}</span>
        </Link></li>
      ))}</ul>
    </Card>
  )
}

/** Colour and icon say what kind of event it was. */
function look(action: string): [LucideIcon, string] {
  if (/^(finding|submittal)\.decided|approved/.test(action)) return [Check, 'bg-[#0f9d6b]']
  if (/^(submittal|value|match)/.test(action)) return [TriangleAlert, 'bg-[#d97706]']
  if (/^(rfi|document)/.test(action)) return [FileText, 'bg-[#0b6bff]']
  if (/^(compliance|markup|comment|report)/.test(action)) return [Sparkles, 'bg-[#8b45f5]']
  return [Check, 'bg-[#0b6bff]']
}

function Recent({ items }: { items: Activity[] }) {
  return (
    <Card className={cn(panel, 'px-10 pt-8 pb-5')}>
      <Heading icon={Clock} tint="text-[#1d3f9c] dark:text-[#9ccaff]" more={<More to="/activity">View All</More>}>Recent Activity</Heading>
      {items.length ? <ol className="mt-7 border-t">{items.slice(0, 5).map((a, i, all) => {
        const [Icon, tint] = look(a.action)
        return (
          <li key={a.id} className="relative flex gap-11">
            {i < Math.min(all.length, 5) - 1 && <span className="absolute top-20 -bottom-10 left-7 w-px bg-line" aria-hidden />}
            <span className={cn('relative mt-8 grid size-15 shrink-0 place-items-center rounded-full text-white', tint)}><Icon className="size-9" strokeWidth={2.75} aria-hidden /></span>
            <span className={cn('flex min-w-0 flex-1 items-start gap-8 py-4', i > 0 && 'border-t')}>
              <span className="min-w-0 flex-1 leading-[1.4]"><span className="tx-88 block truncate font-semibold" title={a.summary}>{a.summary}</span><span className="tx-83 block truncate text-ink-soft">{a.user?.name ?? 'BuildSure AI'}</span></span>
              <time dateTime={a.created_at} className="tx-83 shrink-0 text-ink-soft">{shortAgo(a.created_at)}</time>
            </span>
          </li>
        )
      })}</ol> : <p className="tx-90 border-t py-14 text-ink-soft">Nothing has happened yet.</p>}
    </Card>
  )
}

function Promo({ onOpen }: { onOpen: () => void }) {
  return (
    <section aria-label="About BuildSure AI" className={cn(panel, 'relative isolate flex min-h-89 items-center justify-end overflow-hidden bg-[linear-gradient(120deg,#8fbcfa,#c3dcfd)] shadow-card dark:bg-[linear-gradient(120deg,#16306e,#0f1f4b)]')}>
      <img src={unit} alt="" className="absolute bottom-0 left-0 -z-10 h-86 w-97 [mask-image:linear-gradient(90deg,#000_80%,transparent)] dark:brightness-60" />
      <div className="w-131 py-7 pr-5">
        <h2 className="text-[max(13px,calc(10*var(--c)))] leading-[1.3] font-bold tracking-tight">Smarter Construction with BuildSure AI</h2>
        <p className="tx-85 mt-2 leading-[1.35]">Turn complex documents into clear decisions.</p>
        <button type="button" onClick={onOpen} className="tx-80 mt-5 inline-flex h-17 items-center gap-4 rounded-full bg-[#0a50ee] px-9 font-semibold text-white hover:brightness-110">Explore Features<ArrowRight className="size-9" aria-hidden /></button>
      </div>
    </section>
  )
}

export function DashboardPage() {
  const projectId = useProjectId()
  const can = useCan(projectId)
  const [help, setHelp] = useState<'read' | 'play' | null>(null)
  const dashboard = useApi('/api/v1/dashboard', byProject(projectId), { refetchInterval: (q) => (q.state.data?.runs.some((r) => r.status === 'RUNNING') ? 3000 : LIVE) })
  return (
    <div className="u flex min-h-full flex-col gap-11 px-12 pt-1 pb-11 lg:pr-14 lg:pl-17">
      <h1 className="sr-only">Dashboard</h1>
      <Hero canStart={can('submittal.edit')} onDemo={() => setHelp('play')} />
      <Loaded query={dashboard}>{(d) => {
        const month = (key: 'projects' | 'documents' | 'pending_submittals' | 'open_rfis') => d.trend.slice(-31).map((t) => t[key])
        return <>
          <div className="grid gap-10 sm:grid-cols-2 min-[68rem]:grid-cols-4">
            <Total label="Total Projects" to="/projects" icon={Folder} tint="bg-[#dcebfe] text-[#0b6bff] dark:bg-[#17346f] [&>svg]:fill-current" color={blue} values={month('projects')} />
            <Total label="Total Documents" to="/documents" icon={FileText} tint="bg-[#ece2fd] text-[#8b45f5] dark:bg-[#33236b] [&_path:first-child]:fill-current [&_path:not(:first-child)]:stroke-white" color={violet} values={month('documents')} />
            <Total label="Pending Submittals" to="/submittals" icon={FileCheck2} tint="bg-[#d6f5e6] text-[#12a865] dark:bg-[#123f35]" color={green} values={month('pending_submittals')} />
            <Total label="Open RFIs" to="/rfis" icon={TriangleAlert} tint="bg-[#fdebd3] text-[#f08c00] dark:bg-[#4a3213] [&_path:first-child]:fill-current [&_path:not(:first-child)]:stroke-white" color={orange} values={month('open_rfis')} />
          </div>
          <div className="grid flex-1 gap-10 min-[68rem]:grid-cols-[minmax(0,713fr)_minmax(0,231fr)]">
            <div className="flex flex-col gap-10">
              <div className="grid flex-1 gap-10 lg:grid-cols-[minmax(0,464fr)_minmax(0,239fr)]"><Analytics trend={d.trend} /><QuickActions can={can} /></div>
              <div className="grid gap-9 lg:grid-cols-[minmax(0,285fr)_minmax(0,419fr)]"><Compliance findings={d.findings} /><Insights d={d} /></div>
            </div>
            <div className="flex flex-col gap-10 [&>:first-child]:flex-1"><Recent items={d.activity} /><Promo onOpen={() => setHelp('read')} /></div>
          </div>
        </>
      }}</Loaded>
      <HelpDialog open={!!help} play={help === 'play'} onClose={() => setHelp(null)} />
    </div>
  )
}
