import { AlertTriangle, ArrowRight, Check, Columns3, List, type LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import { Person, type Tone } from '@/components/ui/page'
import { cn } from '@/utils/cn'
import { dayLabel, daysUntil, formatDate, plural } from '@/utils/format'

export interface Stage { key: string; label: string; hint: string; icon: LucideIcon; tone: Tone }

const tints: Record<Tone, string> = {
  neutral: 'bg-muted text-ink-soft', info: 'bg-primary-soft text-primary-text', success: 'bg-success-soft text-success-text',
  danger: 'bg-danger-soft text-danger-text', warning: 'bg-warning-soft text-warning-text', ai: 'bg-ai-soft text-ai-text',
}
const bars: Record<Tone, string> = { neutral: 'bg-line-strong', info: 'bg-primary', success: 'bg-success', danger: 'bg-danger', warning: 'bg-warning', ai: 'bg-ai' }

/** What a list shows, kept in the address so that Back and shared links lead to the same list. */
export function useListState() {
  const [params, setParams] = useSearchParams()
  // Several values go in one call: the router does not add up calls made at the same moment.
  const set = (values: Record<string, string>) => setParams((old) => {
    const next = new URLSearchParams(old)
    for (const [key, value] of Object.entries(values)) if (value) next.set(key, value); else next.delete(key)
    return next
  }, { replace: true })
  return { stage: params.get('stage') ?? '', only: params.get('only') ?? '', board: params.get('view') === 'board', set }
}

/** The steps of the work with the number of records in each. Choosing one filters the list. */
export function Stages({ stages, counts, value, onChange }: { stages: Stage[]; counts: Record<string, number>; value: string; onChange: (key: string) => void }) {
  return (
    <div role="group" aria-label="Filter by step" className={cn('grid grid-cols-2 gap-3 sm:grid-cols-3', stages.length > 4 ? 'xl:grid-cols-5' : 'xl:grid-cols-4')}>
      {stages.map(({ key, label, hint, icon: Icon, tone }) => (
        <button key={key} type="button" aria-pressed={value === key} onClick={() => onChange(value === key ? '' : key)}
          className={cn('relative overflow-hidden rounded-xl border bg-surface p-4 text-left shadow-card transition hover:-translate-y-px hover:border-line-strong/60', value === key && 'border-primary ring-1 ring-primary')}>
          <span className={cn('absolute inset-x-0 top-0 h-1', bars[tone])} aria-hidden />
          <span className="flex items-center justify-between gap-2">
            <span className="text-2xl font-semibold tabular-nums">{counts[key] ?? 0}</span>
            <span className={cn('grid size-9 place-items-center rounded-lg', tints[tone])}><Icon className="size-[18px]" aria-hidden /></span>
          </span>
          <span className="mt-1 block font-medium">{label}</span>
          <span className="block text-xs text-ink-soft">{hint}</span>
        </button>
      ))}
    </div>
  )
}

export function Chips({ items, value, onChange }: { items: { key: string; label: string; count: number; urgent?: boolean }[]; value: string; onChange: (key: string) => void }) {
  return (
    <div role="group" aria-label="Quick filters" className="flex flex-wrap gap-2">
      {items.map((i) => (
        <button key={i.key} type="button" aria-pressed={value === i.key} onClick={() => onChange(value === i.key ? '' : i.key)}
          className={cn('inline-flex h-9 items-center gap-2 rounded-full border px-3 text-sm font-medium hover:bg-muted', value === i.key ? 'border-primary bg-primary-soft text-primary-text' : 'bg-surface')}>
          {i.label}
          <span className={cn('rounded-full px-1.5 text-xs tabular-nums', i.urgent && i.count ? tints.danger : tints.neutral)}>{i.count}</span>
        </button>
      ))}
    </div>
  )
}

export function ViewSwitch({ board, onChange }: { board: boolean; onChange: (board: boolean) => void }) {
  return (
    <div role="group" aria-label="View" className="inline-flex rounded-lg border bg-surface p-0.5">
      {([[false, 'List', List], [true, 'Board', Columns3]] as const).map(([on, label, Icon]) => (
        <button key={label} type="button" aria-pressed={board === on} onClick={() => onChange(on)} className={cn('inline-flex h-8 items-center gap-1.5 rounded-md px-2.5 text-sm font-medium text-ink-soft hover:text-ink', board === on && 'bg-primary-soft text-primary-text')}><Icon className="size-4" aria-hidden />{label}</button>
      ))}
    </div>
  )
}

/** One column for each step. Records move by doing the work, not by dragging, because every move is a recorded action. */
export function Board<T>({ stages, items, stageOf, idOf, card, label }: { stages: Stage[]; items: T[]; stageOf: (item: T) => string; idOf: (item: T) => string; card: (item: T) => ReactNode; label: string }) {
  return (
    <div className="overflow-x-auto p-4" tabIndex={0} role="region" aria-label={label}>
      <div className="grid gap-3" style={{ gridTemplateColumns: `repeat(${stages.length}, minmax(12.5rem, 1fr))` }}>
        {stages.map((stage) => {
          const own = items.filter((i) => stageOf(i) === stage.key)
          return (
            <section key={stage.key} aria-label={stage.label} className="rounded-xl bg-muted/70 p-2.5">
              <h2 className="flex items-center gap-2 px-1 pb-2.5 text-sm font-semibold"><span className={cn('size-2.5 rounded-full', bars[stage.tone])} aria-hidden />{stage.label}<span className="ml-auto text-xs font-normal text-ink-soft tabular-nums">{own.length}</span></h2>
              <ul className="space-y-2.5">{own.map((i) => <li key={idOf(i)}>{card(i)}</li>)}</ul>
              {!own.length && <p className="rounded-lg border border-dashed border-line-strong/50 px-3 py-6 text-center text-xs text-ink-soft">Nothing here</p>}
            </section>
          )
        })}
      </div>
    </div>
  )
}

export function BoardCard({ to, number, title, project, badges, children, person, date, late }: { to: string; number: string; title: string; project: string; badges?: ReactNode; children?: ReactNode; person: { name: string } | null; date: string | null; late: boolean }) {
  return (
    <Link to={to} className="block space-y-2.5 rounded-lg border bg-surface p-3 shadow-card hover:border-primary">
      <span className="block"><span className="font-mono text-xs text-ink-soft">{number}</span><span className="block text-sm leading-snug font-medium">{title}</span><span className="block truncate text-xs text-ink-soft">{project}</span></span>
      {badges && <span className="flex flex-wrap gap-1.5">{badges}</span>}
      {children}
      <span className="flex flex-wrap items-center justify-between gap-2 text-xs"><Person user={person} empty="Nobody" /><Due date={date} late={late} /></span>
    </Link>
  )
}

/** A date with how far away it is. `late` comes from the server, which knows whether the work is finished. */
export function Due({ date, late, done }: { date: string | null; late: boolean; done?: boolean }) {
  if (!date) return <span className="text-ink-soft">No date</span>
  const soon = !done && !late && daysUntil(date) <= 3
  return (
    <span className="whitespace-nowrap">
      <span className="block">{formatDate(date)}</span>
      {!done && <span className={cn('flex items-center gap-1 text-xs', late ? 'font-medium text-danger-text' : soon ? 'font-medium text-warning-text' : 'text-ink-soft')}>{late && <AlertTriangle className="size-3" aria-hidden />}{dayLabel(date)}</span>}
    </span>
  )
}

export interface Step { label: string; note?: ReactNode; state: 'done' | 'now' | 'todo' | 'bad' }
const spoken = { done: 'Done', now: 'Current step', todo: 'Not started', bad: 'Sent back' }
export function Steps({ steps }: { steps: Step[] }) {
  return (
    <ol aria-label="Progress" className="grid gap-y-4 sm:auto-cols-fr sm:grid-flow-col">
      {steps.map((s, i) => (
        <li key={s.label} aria-current={s.state === 'now' ? 'step' : undefined} className="relative flex gap-3 sm:flex-col sm:gap-2">
          <span className="flex items-center gap-2">
            <span className={cn('grid size-8 shrink-0 place-items-center rounded-full border-2 text-sm font-semibold', {
              done: 'border-success-text bg-success-text text-surface', now: 'border-primary bg-primary-soft text-primary-text', todo: 'border-line bg-surface text-ink-soft', bad: 'border-danger-text bg-danger-soft text-danger-text',
            }[s.state])}>{s.state === 'done' ? <Check className="size-4" strokeWidth={3} aria-hidden /> : s.state === 'bad' ? <AlertTriangle className="size-4" aria-hidden /> : i + 1}</span>
            {i < steps.length - 1 && <span className={cn('mr-2 h-0.5 flex-1 rounded-full max-sm:hidden', s.state === 'done' ? 'bg-success' : 'bg-line')} aria-hidden />}
          </span>
          <span className="min-w-0 pr-3"><span className="sr-only">{spoken[s.state]}: </span><span className={cn('block text-sm font-medium', s.state === 'todo' && 'text-ink-soft')}>{s.label}</span>{s.note && <span className="block text-xs text-ink-soft">{s.note}</span>}</span>
        </li>
      ))}
    </ol>
  )
}

/** Tells the reader what happens next, whose turn it is, and gives the one button for it. */
export function NextStep({ title, children, person, mine, action, tone = 'info' }: { title: string; children: ReactNode; person?: { name: string } | null; mine?: boolean; action?: ReactNode; tone?: Tone }) {
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-3 border-t bg-muted/50 px-5 py-4">
      <span className={cn('grid size-10 shrink-0 place-items-center rounded-full', tints[tone])}><ArrowRight className="size-5" aria-hidden /></span>
      <div className="min-w-56 flex-1">
        <h2 className="font-semibold">{title}{mine && <span className="ml-2 rounded-full bg-primary-hover px-2 py-0.5 align-middle text-xs font-medium text-white">Your turn</span>}</h2>
        <p className="text-sm text-ink-soft">{children}</p>
      </div>
      {person && !mine && <span className="text-sm"><span className="mb-0.5 block text-xs text-ink-soft">Waiting for</span><Person user={person} /></span>}
      {action && <div className="flex flex-wrap gap-2">{action}</div>}
    </div>
  )
}

export const daysOpen = (days: number | null) => (days === null ? '—' : days === 0 ? 'Less than a day' : plural(days, 'day'))
