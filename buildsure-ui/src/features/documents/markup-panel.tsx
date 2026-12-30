import { ArrowUpRight, Check, Circle, CircleCheck, Cloud, Eye, EyeOff, Funnel, Highlighter, Info, MessageSquare, Moon, MousePointer2, Pencil, RotateCcw, Plus, Square, Trash2, Type, type LucideIcon } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Comments } from '@/components/evidence/comments'
import { Button } from '@/components/ui/button'
import { Field, Select, Textarea } from '@/components/ui/field'
import { ConfirmDialog, Menu, MenuItem, Tooltip } from '@/components/ui/overlay'
import { Empty, ErrorState, LoadingRows } from '@/components/ui/page'
import { api, unwrap, useAction, type ApiError } from '@/services/api'
import type { Markup } from '@/types'
import { cn } from '@/utils/cn'
import { plural, shortAgo, timeAgo } from '@/utils/format'
import type { DraftMark, MarkKind } from './markup-shapes'

export const markKinds: Record<MarkKind, { label: string; icon: LucideIcon }> = {
  BOX: { label: 'Box', icon: Square }, ARROW: { label: 'Arrow', icon: ArrowUpRight }, CLOUD: { label: 'Cloud', icon: Cloud }, TEXT: { label: 'Text', icon: Type }, HIGHLIGHT: { label: 'Highlight', icon: Highlighter },
}
const severities = { MUST_RESOLVE: 'Must resolve', ADVISORY: 'Advisory' } as const
type Severity = keyof typeof severities
const filters = { ALL: 'All annotations', OPEN: 'Open', MUST_RESOLVE: 'Open, must resolve', ADVISORY: 'Open, advisory' } as const
export type MarkFilter = 'ALL' | 'OPEN' | Severity
export const showsMark = (m: Pick<Markup, 'severity' | 'resolved_at'>, filter: MarkFilter) => filter === 'ALL' || (!m.resolved_at && (filter === 'OPEN' || m.severity === filter))

export function MarkToolbar({ tool, onTool, visible, onVisible, night, onNight, canDraw }: { night: boolean; onNight: (on: boolean) => void; tool: MarkKind | null; onTool: (tool: MarkKind | null) => void; visible: boolean; onVisible: (on: boolean) => void; canDraw: boolean }) {
  const button = (label: string, Icon: LucideIcon, on: boolean, press: () => void) => (
    <Tooltip key={label} label={label}><Button variant="ghost" size="icon" aria-label={label} aria-pressed={on} onClick={press} className={cn('max-sm:size-8', on && 'bg-primary-hover text-white hover:bg-primary-hover hover:text-white')}><Icon /></Button></Tooltip>
  )
  return (
    <div role="toolbar" aria-label="Markup tools" className="absolute bottom-6 left-1/2 z-30 flex -translate-x-1/2 items-center gap-1 rounded-2xl border bg-surface p-1.5 shadow-xl">
      {canDraw && button('Select', MousePointer2, !tool, () => onTool(null))}
      {button('Dark page', Moon, night, () => onNight(!night))}
      <span className="mx-1 h-6 w-px bg-line" />
      {canDraw && <>
        {(Object.keys(markKinds) as MarkKind[]).map((k) => button(markKinds[k].label, markKinds[k].icon, tool === k, () => onTool(tool === k ? null : k)))}
        <span className="mx-1 h-6 w-px bg-line" />
      </>}
      <Tooltip label={visible ? 'Hide marks' : 'Show marks'}><Button variant="ghost" size="icon" aria-label="Show marks" aria-pressed={visible} onClick={() => onVisible(!visible)}>{visible ? <Eye /> : <EyeOff />}</Button></Tooltip>
    </div>
  )
}

function MarkForm({ title, body: start = '', severity: chosen = 'MUST_RESOLVE', busy, onSave, onCancel }: { title: string; body?: string; severity?: Severity; busy: boolean; onSave: (body: string, severity: Severity) => void; onCancel: () => void }) {
  const [body, setBody] = useState(start)
  const [severity, setSeverity] = useState<Severity>(chosen)
  return (
    <form aria-label={title} className="space-y-3 rounded-lg border-2 border-primary p-3" onSubmit={(e) => { e.preventDefault(); if (body.trim()) onSave(body.trim(), severity) }}>
      <h3 className="text-sm font-semibold">{title}</h3>
      <Field label="Note" required>{(f) => <Textarea {...f} autoFocus maxLength={2000} placeholder="What should change, or what is unclear?" value={body} onChange={(e) => setBody(e.target.value)} />}</Field>
      <Field label="Importance">{(f) => <Select {...f} value={severity} onChange={(e) => setSeverity(e.target.value as Severity)}>{Object.entries(severities).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>}</Field>
      <div className="flex gap-2"><Button type="submit" busy={busy} disabled={!body.trim()}>Save</Button><Button variant="secondary" onClick={onCancel}>Cancel</Button></div>
    </form>
  )
}

/** The top line of the panel beside a document. */
export function PanelHead({ title, count, children }: { title: string; count?: ReactNode; children?: ReactNode }) {
  return (
    <div className="sticky top-0 z-10 flex h-14 items-center gap-2 border-b bg-surface px-4">
      <h2 className="text-base font-semibold text-primary-text">{title}</h2>
      {count !== undefined && <span className="rounded-full bg-primary-soft px-2 py-0.5 text-xs font-medium text-primary-text tabular-nums">{count}</span>}
      <span className="ml-auto flex items-center gap-1">{children}</span>
    </div>
  )
}

interface PanelProps {
  pin: ReactNode
  onStart: () => void
  query: { data?: Markup[]; error: ApiError | null }
  revisionId: string
  pages: number
  canDraw: boolean
  activeId: string | null
  draft: DraftMark | null
  filter: MarkFilter
  onFilter: (filter: MarkFilter) => void
  onSelect: (mark: Markup | null) => void
  onDraftDone: () => void
}
export function MarkPanel({ pin, onStart, query, revisionId, pages, canDraw, activeId, draft, filter, onFilter, onSelect, onDraftDone }: PanelProps) {
  const add = useAction((input: { body: string; severity: Severity }) => {
    if (!draft) throw new Error('Nothing is drawn')
    return unwrap(api.POST('/api/v1/markups', { body: { ...input, revision_id: revisionId, page_number: draft.page, kind: draft.kind, points: [...draft.points] } }))
  }, { success: (m) => `Mark ${m.number} saved`, onSuccess: (m) => { onDraftDone(); onSelect(m) } })
  if (query.error && !query.data) return <ErrorState error={query.error} />
  if (!query.data) return <LoadingRows />
  const all = query.data
  const shown = all.filter((m) => showsMark(m, filter))
  const open = all.filter((m) => !m.resolved_at).length
  const must = all.filter((m) => showsMark(m, 'MUST_RESOLVE')).length
  return (
    <>
      <PanelHead title="Annotations" count={<><span className="sr-only">Showing </span>{shown.length}/{all.length}</>}>
        <Menu trigger={<Button variant="secondary" size="icon-sm" className={cn('border-transparent bg-primary-soft text-primary-text', filter !== 'ALL' && 'border-primary')} aria-label={filter === 'ALL' ? 'Filter annotations' : `Filter annotations, now: ${filters[filter]}`} disabled={!all.length}><Funnel className={cn(filter !== 'ALL' && 'fill-current')} /></Button>}>
          {(Object.keys(filters) as MarkFilter[]).map((k) => <MenuItem key={k} onSelect={() => onFilter(k)}><Check className={cn(filter !== k && 'invisible')} aria-hidden />{filters[k]}</MenuItem>)}
        </Menu>
        {pin}
      </PanelHead>
      <div className="space-y-2.5 p-3">
      {!canDraw && <div className="flex gap-3 rounded-lg border border-l-4 border-l-primary p-3 text-sm"><Info className="mt-0.5 size-4 shrink-0 text-primary-text" aria-hidden /><p><span className="block font-semibold">View only</span><span className="text-ink-soft">You can read the annotations, but not add or resolve them.</span></p></div>}
      {canDraw && all.length > 0 && <div className={cn('flex gap-3 rounded-lg border border-l-4 p-3 text-sm', open ? 'border-l-primary' : 'border-l-success')}>
        {open ? <Info className="mt-0.5 size-4 shrink-0 text-primary-text" aria-hidden /> : <CircleCheck className="mt-0.5 size-4 shrink-0 text-success-text" aria-hidden />}
        <p><span className="block font-semibold">{must ? `${plural(must, 'annotation')} must be resolved` : open ? `${plural(open, 'suggestion')} open` : 'Everything is resolved'}</span><span className="text-ink-soft">{must ? 'Settle these before the drawing is approved.' : open ? 'None of them has to be resolved.' : 'No open annotations on this revision.'}</span></p>
      </div>}
      {draft && <MarkForm title={`New ${markKinds[draft.kind].label.toLowerCase()} on page ${draft.page}`} busy={add.isPending} onSave={(body, severity) => add.mutate({ body, severity })} onCancel={onDraftDone} />}
      <ul className="space-y-2.5">{shown.map((m) => <MarkCard key={m.id} mark={m} pages={pages} active={m.id === activeId} canReply={canDraw} onSelect={() => onSelect(m.id === activeId ? null : m)} />)}</ul>
      {!all.length && !draft && <Empty title="No annotations on this revision">{canDraw ? 'Mark the part of the drawing that must change, and write what is wrong. The team can reply and resolve it.' : 'Reviewers’ annotations appear here.'}</Empty>}
      {!all.length && !draft && canDraw && <p className="-mt-6 pb-6 text-center"><Button onClick={onStart}><Plus />Add annotation</Button></p>}
      {all.length > 0 && !shown.length && <p className="text-sm text-ink-soft">No annotations match this filter.</p>}
      </div>
    </>
  )
}

function MarkCard({ mark: m, pages, active, canReply, onSelect }: { mark: Markup; pages: number; active: boolean; canReply: boolean; onSelect: () => void }) {
  const card = useRef<HTMLLIElement>(null)
  const [mode, setMode] = useState<'edit' | 'remove' | null>(null)
  useEffect(() => { if (active && matchMedia('(min-width: 1024px)').matches) card.current?.scrollIntoView?.({ block: 'nearest' }) }, [active])
  const path = { params: { path: { markup_id: m.id } } }
  const change = useAction((body: { body?: string; severity?: Severity; resolved?: boolean }) => unwrap(api.PATCH('/api/v1/markups/{markup_id}', { ...path, body })), { onSuccess: () => setMode(null) })
  const remove = useAction(() => unwrap(api.DELETE('/api/v1/markups/{markup_id}', path)), { success: `Mark ${m.number} removed` })
  const Icon = markKinds[m.kind].icon
  if (mode === 'edit') return <li><MarkForm title={`Change mark ${m.number}`} body={m.body} severity={m.severity} busy={change.isPending} onSave={(body, severity) => change.mutate({ body, severity })} onCancel={() => setMode(null)} /></li>
  return (
    <li ref={card} className={cn('rounded-lg border border-l-4 bg-surface shadow-card', m.resolved_at ? 'border-l-success' : m.severity === 'MUST_RESOLVE' ? 'border-l-danger' : 'border-l-warning', active && 'ring-2 ring-primary')}>
      <button type="button" aria-expanded={active} onClick={onSelect} className="block w-full rounded-lg px-3 py-2.5 text-left text-sm hover:bg-muted/60">
        <span className="flex items-center gap-2"><span className="rounded-full bg-muted px-2 py-0.5 text-xs font-semibold">A{m.number}</span><Icon className="size-4 text-ink-soft" aria-label={markKinds[m.kind].label} />{pages > 1 && <span className="text-xs text-ink-soft">Page {m.page_number}</span>}<span className={cn('ml-auto flex items-center gap-1 rounded-full px-2 py-0.5 text-xs', m.replies ? 'bg-primary-soft font-medium text-primary-text' : 'bg-muted text-ink-soft')}><MessageSquare className="size-3.5" aria-hidden />{m.replies}<span className="sr-only"> replies</span></span>{m.resolved_at ? <CircleCheck className="size-6 rounded-full bg-success-soft p-1 text-success-text" aria-label="Resolved" /> : <Circle className={cn('size-6 rounded-full p-1.5', m.severity === 'MUST_RESOLVE' ? 'bg-danger-soft text-danger-text' : 'bg-warning-soft text-warning-text')} strokeWidth={4} aria-label="Open" />}</span>
        <span className={cn('mt-2 block break-words whitespace-pre-wrap', 'font-medium', !active && 'line-clamp-1 whitespace-normal')}>{m.body}</span>
        <span className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-ink-soft"><span className={cn('font-semibold', m.resolved_at ? 'text-success-text' : m.severity === 'MUST_RESOLVE' ? 'text-danger-text' : 'text-warning-text')}>{m.resolved_at ? 'Resolved' : severities[m.severity]}</span><span>{shortAgo(m.created_at)}</span></span>
      </button>
      {active && <div className="space-y-3 border-t p-3">
        <p className="text-xs text-ink-soft">Added by {m.created_by.name}, {timeAgo(m.created_at)}{m.resolved_at && <span className="block">Resolved by {m.resolved_by?.name}, {timeAgo(m.resolved_at)}</span>}</p>
        {(m.can_resolve || m.can_edit) && <div className="flex flex-wrap gap-2">
          {m.can_resolve && <Button variant="secondary" busy={change.isPending} onClick={() => change.mutate({ resolved: !m.resolved_at })}>{m.resolved_at ? <><RotateCcw />Reopen</> : <><Check />Resolve</>}</Button>}
          {m.can_edit && !m.resolved_at && <Button variant="ghost" onClick={() => setMode('edit')}><Pencil />Edit</Button>}
          {m.can_edit && <Button variant="ghost" onClick={() => setMode('remove')}><Trash2 />Remove</Button>}
        </div>}
        <Comments type="MARKUP" id={m.id} canComment={canReply} />
      </div>}
      <ConfirmDialog open={mode === 'remove'} onClose={() => setMode(null)} onConfirm={() => remove.mutate(undefined)} busy={remove.isPending} title={`Remove mark ${m.number}?`} description="The mark and its replies disappear from the drawing. The audit log keeps a record that it was removed." action="Remove" />
    </li>
  )
}
