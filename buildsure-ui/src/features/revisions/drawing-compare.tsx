import { Check, ChevronLeft, ChevronRight, Columns2, Eye, EyeOff, Flag, Layers2, ListChecks, ListFilter, Loader2, Maximize, MessageSquareWarning, PanelLeftClose, PanelLeftOpen, Route, ScanSearch, Undo2, UserRoundPlus, X, ZoomIn, ZoomOut, type LucideIcon } from 'lucide-react'
import type { PageViewport, PDFDocumentProxy } from 'pdfjs-dist'
import { useEffect, useRef, useState, type RefObject } from 'react'
import { useNavigate } from 'react-router'
import { boxToScreen, type Box } from '@/components/pdf/geometry'
import { PageCanvas, READABLE, type Highlight } from '@/components/pdf/pdf-viewer'
import { usePdf } from '@/components/pdf/use-pdf'
import { Button } from '@/components/ui/button'
import { Field, Select, Textarea } from '@/components/ui/field'
import { Dialog, Menu, MenuItem, MenuLabel, MenuSeparator, Tooltip } from '@/components/ui/overlay'
import { Card, Empty, ErrorState, LoadingRows, Notice } from '@/components/ui/page'
import { ProgressBar } from '@/components/ui/progress'
import { useCan, useMe, useProject } from '@/hooks/session'
import { useShortcuts } from '@/hooks/use-shortcuts'
import { api, fetchBytes, unwrap, useAction, useApi } from '@/services/api'
import { RfiForm } from '@/features/rfis/rfi-form'
import type { PageChange, PagePair, Revision } from '@/types'
import { cn } from '@/utils/cn'
import { formatDate, plural, timeAgo, words } from '@/utils/format'
import { changeText, checkProgress, groups, nextUnchecked, stateOf, tally, toCheck, tones, type CheckState } from './changes'

const FIRST = 60 // changes shown per group before "Show all"
const edge = { ADDED: 'border-l-success', REMOVED: 'border-l-danger', CHANGED: 'border-l-primary', MOVED: 'border-l-line-strong' }

const pills = { ADDED: 'bg-success-text', REMOVED: 'bg-danger-text', CHANGED: 'bg-primary-text', MOVED: 'bg-ink-soft' }
const states: Record<CheckState, { label: string; icon: LucideIcon; tint: string }> = {
  OPEN: { label: 'Not checked', icon: ScanSearch, tint: 'text-ink-soft' }, OK: { label: 'Accepted', icon: Check, tint: 'text-success-text' }, REJECTED: { label: 'Rejected', icon: X, tint: 'text-danger-text' }, FOLLOW_UP: { label: 'Follow up', icon: Flag, tint: 'text-warning-text' },
}
type Verdict = 'OK' | 'REJECTED' | 'FOLLOW_UP' | 'OPEN'
type NoteFor = { key: string; verdict: 'REJECTED' | 'FOLLOW_UP' }

interface Props { documentId: string; title: string; projectId: string; old: Revision; latest: Revision }

const nameOf = (pair: PagePair) =>
  pair.old_page && pair.new_page
    ? `Page ${pair.new_page}${pair.old_page === pair.new_page ? '' : ` (was ${pair.old_page})`}${pair.text_changed ? ', text changed' : ''}`
    : pair.new_page ? `Page ${pair.new_page}, new page` : `Earlier page ${pair.old_page}, removed`

/** Both revisions of a drawing next to each other, with every change listed for a person to check. */
export function DrawingCompare({ documentId, title, projectId, old, latest }: Props) {
  const ids = { old_id: old.id, new_id: latest.id }
  const pairs = useApi('/api/v1/revisions/pages', { params: { query: ids } }, { refetchInterval: false })
  const [chosen, setChosen] = useState<number | null>(null)
  if (pairs.error && !pairs.data) return <Card><ErrorState error={pairs.error} retry={() => void pairs.refetch()} /></Card>
  if (!pairs.data) return <Card><LoadingRows rows={8} /></Card>
  const all = pairs.data
  const index = chosen ?? Math.max(0, all.findIndex((p) => p.text_changed))
  const pair = all[index]
  if (!pair) return <Card><Empty title="These revisions have no pages" /></Card>
  const sheet = (
    <div className="flex items-center gap-1">
      <Button variant="ghost" size="icon-sm" className="text-white/85 hover:bg-white/15 hover:text-white" aria-label="Previous page" disabled={index === 0} onClick={() => setChosen(index - 1)}><ChevronLeft /></Button>
      <Select aria-label="Page to compare" className="h-8 w-52 text-sm" value={index} onChange={(e) => setChosen(Number(e.target.value))}>{all.map((p, i) => <option key={i} value={i}>{nameOf(p)}</option>)}</Select>
      <Button variant="ghost" size="icon-sm" className="text-white/85 hover:bg-white/15 hover:text-white" aria-label="Next page" disabled={index === all.length - 1} onClick={() => setChosen(index + 1)}><ChevronRight /></Button>
    </div>
  )
  return <Workspace key={index} {...{ documentId, title, projectId, old, latest, pair, sheet }} />
}

/** A picture of the changed lines, fetched with the session like any other file. */
function useMarks(query: string | null) {
  const [state, setState] = useState<{ query: string; url: string } | null>(null)
  useEffect(() => {
    if (!query) return
    const abort = new AbortController()
    let url = ''
    fetchBytes(`/api/v1/revisions/page-marks?${query}`, abort.signal).then((blob) => {
      if (abort.signal.aborted) return
      url = URL.createObjectURL(blob)
      setState({ query, url })
    }, () => undefined) // the boxes still show every change
    return () => { abort.abort(); URL.revokeObjectURL(url) }
  }, [query])
  return state && state.query === query ? state.url : null
}

function Workspace({ documentId, title, projectId, old, latest, pair, sheet }: Props & { pair: PagePair; sheet: React.ReactNode }) {
  const navigate = useNavigate()
  const can = useCan(projectId)('finding.decide')
  const canAsk = useCan(projectId)('rfi.edit')
  const both = pair.old_page !== null && pair.new_page !== null
  const at = { old_id: old.id, new_id: latest.id, old_page: pair.old_page ?? 1, new_page: pair.new_page ?? 1 }
  const result = useApi('/api/v1/revisions/page-changes', { params: { query: at } }, { enabled: both, staleTime: 60_000, retry: false, refetchInterval: false })
  const [activeKey, setActive] = useState<string | null>(null)
  const [zoom, setZoom] = useState(1)
  const [overlay, setOverlay] = useState(false)
  const [marked, setMarked] = useState(true)
  const [noteFor, setNoteFor] = useState<NoteFor | null>(null)
  const [hidden, setHidden] = useState<ReadonlySet<string>>(new Set())
  const [kind, setKind] = useState<PageChange['kind'] | null>(null)
  const [state, setState] = useState<CheckState | null>(null)
  const [listOpen, setListOpen] = useState(true)
  const [asking, setAsking] = useState(false)
  const canComment = useCan(projectId)('comment.create')
  const [rfiFor, setRfiFor] = useState<PageChange | null>(null)
  const before = usePdf(documentId, old.id)
  const after = usePdf(documentId, latest.id)
  const panes = useRef<HTMLDivElement>(null)
  const changes = result.data?.changes ?? []
  const progress = checkProgress(changes)
  const listed = changes.filter((c) => (!kind || c.kind === kind) && (!state || (c.group !== 'MOVED' && stateOf(c) === state)))
  const filtered = !!kind || !!state
  const clear = () => { setKind(null); setState(null); setHidden(new Set()) }
  const showOverlay = overlay && !!result.data?.same_size

  const query = (view: string) => (result.data && marked ? new URLSearchParams({ old_id: at.old_id, new_id: at.new_id, old_page: String(at.old_page), new_page: String(at.new_page), view }).toString() : null)
  const oldMarks = useMarks(showOverlay ? null : query('old'))
  const newMarks = useMarks(query(showOverlay ? 'overlay' : 'new'))

  const save = useAction((input: { key: string; verdict: Verdict; note?: string }) => unwrap(api.POST('/api/v1/revisions/checks', { body: { ...at, note: '', ...input } })))
  const select = (key: string | null) => {
    setActive(key)
    // The first selection zooms in far enough to read; after that the person's own zoom stays.
    const width = panes.current?.querySelector('[data-pdf-area]')?.clientWidth
    const page = panes.current?.querySelector<HTMLElement>('[data-page-width]')?.dataset.pageWidth
    if (key && zoom === 1 && width && page) setZoom(Math.min(5, Math.max(1, (READABLE * Number(page)) / (width - 32))))
  }
  const check = (key: string, verdict: Verdict, note = '') => save.mutate({ key, verdict, note }, { onSuccess: () => {
    setNoteFor(null)
    if (verdict !== 'OPEN') select(nextUnchecked(changes, key) ?? key)
  } })
  const step = (by: number) => {
    const list = toCheck(listed)
    if (!list.length) return
    const next = list[(list.findIndex((c) => c.key === activeKey) + by + list.length) % list.length]
    if (next) select(next.key)
  }
  useShortcuts({ j: () => step(1), k: () => step(activeKey ? -1 : 0), c: () => { if (can && activeKey && !save.isPending && toCheck(changes).some((x) => x.key === activeKey)) check(activeKey, 'OK') } }, both)

  const boxes = (side: 'old_box' | 'new_box', page: number): Highlight[] => marked ? changes.filter((c) => c[side] && !hidden.has(c.key) && (c.group !== 'MOVED' || c.key === activeKey)).map((c) => ({ id: c.key, page, box: c[side] as unknown as Box, label: `${words(c.kind)}: ${changeText(c)}`, tone: c.kind === 'MOVED' ? 'warning' : tones[c.kind] })) : []

  const holes = (side: 'old_box' | 'new_box') => changes.filter((c) => hidden.has(c.key) && c[side]).map((c) => c[side] as unknown as Box)
  const tool = 'text-white/85 hover:bg-white/15 hover:text-white'
  const on = 'bg-white/20 text-white'
  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 bg-navy px-3 py-2.5 text-white [&_select]:text-ink">
        {sheet}
        <span className="hidden h-5 w-px bg-white/25 sm:block" />
        <div className="flex items-center gap-1" role="toolbar" aria-label="Comparison view">
          <Tooltip label="Side by side"><Button variant="ghost" size="icon-sm" aria-label="Side by side" aria-pressed={!showOverlay} className={cn(tool, !showOverlay && on)} onClick={() => setOverlay(false)}><Columns2 /></Button></Tooltip>
          <Tooltip label={result.data && !result.data.same_size ? 'The sheets have different sizes' : 'One on top of the other'}><Button variant="ghost" size="icon-sm" aria-label="One on top of the other" aria-pressed={showOverlay} disabled={!result.data?.same_size} className={cn(tool, showOverlay && on)} onClick={() => setOverlay(true)}><Layers2 /></Button></Tooltip>
          <Tooltip label={marked ? 'Hide the changes' : 'Show the changes'}><Button variant="ghost" size="icon-sm" aria-label="Show the changes" aria-pressed={marked} disabled={!both || showOverlay} className={tool} onClick={() => setMarked(!marked)}>{marked ? <Eye /> : <EyeOff />}</Button></Tooltip>
          <span className="mx-1 h-5 w-px bg-white/25" />
          <Button variant="ghost" size="icon-sm" className={tool} aria-label="Zoom out" disabled={zoom <= 0.5} onClick={() => setZoom(Math.max(0.5, zoom / 1.25))}><ZoomOut /></Button>
          <span className="w-11 text-center text-xs text-white/85 tabular-nums">{Math.round(zoom * 100)}%</span>
          <Button variant="ghost" size="icon-sm" className={tool} aria-label="Zoom in" disabled={zoom >= 5} onClick={() => setZoom(Math.min(5, zoom * 1.25))}><ZoomIn /></Button>
          <Tooltip label="Fit width"><Button variant="ghost" size="icon-sm" className={tool} aria-label="Fit width" onClick={() => setZoom(1)}><Maximize /></Button></Tooltip>
        </div>
        {canComment && <Button variant="secondary" className="ml-auto" onClick={() => setAsking(true)}><UserRoundPlus />Request a review</Button>}
      </div>
      <div className="flex flex-col lg:h-[max(34rem,calc(100vh-11rem))] lg:flex-row">
        {!listOpen && <div className="border-b p-2 lg:border-r lg:border-b-0"><Tooltip label="Show the list"><Button variant="ghost" size="icon-sm" aria-label="Show the changes list" onClick={() => setListOpen(true)}><PanelLeftOpen /></Button></Tooltip></div>}
        <section aria-label="Changes on this page" hidden={!listOpen} className="flex max-h-[28rem] shrink-0 flex-col border-b [&[hidden]]:hidden lg:max-h-none lg:w-[21rem] lg:border-r lg:border-b-0">
          {!both ? <p className="p-4 text-sm text-ink-soft">{pair.new_page ? `This page was added in revision ${latest.label}, so there is nothing to compare it with. Read the whole page.` : `This page is not in revision ${latest.label}.`}</p>
            : result.error ? <ErrorState error={result.error} retry={() => void result.refetch()} />
            : !result.data ? <div role="status" className="flex gap-3 p-4 text-sm"><Loader2 className="size-4 shrink-0 animate-spin text-ink-soft" aria-hidden /><span>Comparing both pages<span className="mt-0.5 block text-ink-soft">Large, detailed drawings can take up to a minute.</span></span></div>
            : <>
              <div className="border-b px-3 pt-3 pb-2">
                <div className="flex items-center gap-2"><ListChecks className="size-5 text-primary-text" aria-hidden /><h2 className="text-base font-semibold">Changes list</h2><span className="rounded-full bg-primary-soft px-2 py-0.5 text-xs font-medium text-primary-text tabular-nums">{filtered ? `${listed.length} of ${changes.length}` : changes.length}</span>
                  <Tooltip label="Hide the list"><Button variant="ghost" size="icon-sm" className="ml-auto" aria-label="Hide the changes list" onClick={() => setListOpen(false)}><PanelLeftClose /></Button></Tooltip></div>
                <div className="mt-1 flex items-center justify-between">
                  <Button variant="ghost" className="h-8 px-2" disabled={!filtered && !hidden.size} onClick={clear}>Clear all</Button>
                  <Menu trigger={<Button variant="ghost" className="h-8 px-2"><ListFilter />Filter{filtered && <span className="size-2 rounded-full bg-primary" aria-label="on" role="img" />}</Button>}>
                    <MenuLabel>Kind of change</MenuLabel>
                    {(['ADDED', 'REMOVED', 'CHANGED', 'MOVED'] as const).map((k) => <MenuItem key={k} onSelect={() => setKind(kind === k ? null : k)}><Check className={cn(kind !== k && 'invisible')} aria-hidden />{words(k)}</MenuItem>)}
                    <MenuSeparator /><MenuLabel>Decision</MenuLabel>
                    {(Object.keys(states) as CheckState[]).map((k) => <MenuItem key={k} onSelect={() => setState(state === k ? null : k)}><Check className={cn(state !== k && 'invisible')} aria-hidden />{states[k].label}</MenuItem>)}
                  </Menu>
                </div>
              </div>
              <div className="min-h-0 flex-1 overflow-y-auto" tabIndex={0} role="region" aria-label="Changes list">
                {!result.data.old_has_text || !result.data.new_has_text ? <div className="p-3 pb-0"><Notice tone="info">This page is a scan. Changed text is listed under lines and symbols.</Notice></div> : null}
                {!changes.length && <p className="p-4 text-sm text-ink-soft">No differences found on this page.</p>}
                {changes.length > 0 && !listed.length && <p className="p-4 text-sm text-ink-soft">No changes match this filter.</p>}
                {(Object.keys(groups) as (keyof typeof groups)[]).map((group) => {
                  const list = listed.filter((c) => c.group === group)
                  return list.length > 0 && <Group key={group} title={groups[group]} open={group !== 'MOVED'} count={list.length} counts={group === 'MOVED' ? null : tally(list)}>{(limit) => list.slice(0, limit).map((c) => (
                    <ChangeCard key={c.key} change={c} number={changes.indexOf(c) + 1} active={c.key === activeKey} can={can && group !== 'MOVED'} busy={save.isPending} noting={noteFor?.key === c.key ? noteFor.verdict : null} hidden={hidden.has(c.key)}
                      onHide={() => setHidden((now) => { const next = new Set(now); if (!next.delete(c.key)) next.add(c.key); return next })}
                      onSelect={() => select(c.key)} onCheck={(verdict, note) => check(c.key, verdict, note)} onNote={(verdict) => { if (verdict) select(c.key); setNoteFor(verdict ? { key: c.key, verdict } : null) }} onAsk={canAsk ? () => setRfiFor(c) : undefined} />
                  ))}</Group>
                })}
                {result.data.left_out > 0 && <p className="p-4 text-sm text-warning-text">{plural(result.data.left_out, 'smaller drawing change')} not listed. These pages differ almost everywhere; check that they are the same sheet.</p>}
              </div>
              {progress.total > 0 && <div className="space-y-2 border-t p-3"><ProgressBar label="Checked on this page" done={progress.done} total={progress.total} /><Tally counts={tally(changes)} /></div>}
            </>}
        </section>
        <div ref={panes} className="flex min-w-0 flex-1 flex-col md:flex-row">
          {pair.old_page && !showOverlay && <Pane state={before} number={pair.old_page} label={`Revision ${old.label}`} note="Earlier" date={old.created_at} holes={holes('old_box')} zoom={zoom} marks={oldMarks} highlights={boxes('old_box', pair.old_page)} activeId={activeKey} onSelect={select} others={panes} />}
          {pair.new_page && <Pane state={after} number={pair.new_page} label={showOverlay ? `Revisions ${old.label} and ${latest.label}` : `Revision ${latest.label}`} note={showOverlay ? 'On top of each other' : 'Later'} date={showOverlay ? undefined : latest.created_at} holes={showOverlay ? [] : holes('new_box')} zoom={zoom} marks={newMarks} highlights={boxes('new_box', pair.new_page)} activeId={activeKey} onSelect={select} others={panes} />}
        </div>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 border-t px-4 py-3">
        <ul className="flex flex-wrap gap-x-5 gap-y-1 text-sm text-ink-soft" aria-label="Colours">
          <li className="flex items-center gap-2"><span className="size-3 rounded-sm bg-danger" aria-hidden />Only in revision {old.label}</li>
          <li className="flex items-center gap-2"><span className="size-3 rounded-sm bg-success" aria-hidden />Only in revision {latest.label}</li>
        </ul>
        {both && result.data && <Stages latest={latest} progress={progress} />}
      </div>
      {asking && <RequestDialog projectId={projectId} title={title} ids={{ old_id: old.id, new_id: latest.id }} onClose={() => setAsking(false)} />}
      {rfiFor && <RfiForm onClose={() => setRfiFor(null)} onSaved={(id) => void navigate(`/rfis/${id}`)} start={{
        projectId, subject: `${title}: change in revision ${latest.label}, page ${at.new_page}`,
        question: `${rfiFor.check?.note ?? ''}\n\n${words(rfiFor.kind)} between revision ${old.label} and revision ${latest.label}: ${changeText(rfiFor)}`.trim(),
        references: rfiFor.new_box ? [{ revision_id: latest.id, page_number: at.new_page, excerpt: rfiFor.new_text || changeText(rfiFor), bbox: rfiFor.new_box, label: `${title}, rev ${latest.label}, p. ${at.new_page}` }] : [{ revision_id: old.id, page_number: at.old_page, excerpt: rfiFor.old_text || changeText(rfiFor), bbox: rfiFor.old_box, label: `${title}, rev ${old.label}, p. ${at.old_page}` }],
      }} />}
    </Card>
  )
}

function Tally({ counts }: { counts: ReturnType<typeof tally> }) {
  return <span className="flex items-center gap-3 text-xs text-ink-soft tabular-nums">{(['OK', 'REJECTED', 'FOLLOW_UP'] as const).map((k) => { const { icon: Icon, label, tint } = states[k]; return <span key={k} className="flex items-center gap-1" title={label}><Icon className={cn('size-3.5', tint)} aria-hidden /><span className="sr-only">{label}: </span>{counts[k]}</span> })}</span>
}

/** Where this page stands. Every step comes from recorded facts. */
function Stages({ latest, progress }: { latest: Revision; progress: ReturnType<typeof checkProgress> }) {
  const finished = progress.done === progress.total
  const step = (text: string, note: string, state: 'past' | 'now' | 'next') => (
    <li aria-current={state === 'now' ? 'step' : undefined} className="flex items-center after:mx-1.5 after:w-6 after:border-t-2 after:border-dashed after:border-line-strong/60 last:after:hidden">
      <span className={cn('flex items-center gap-2 rounded-full border px-3 py-1.5 text-sm', state === 'now' ? 'border-primary bg-surface font-semibold shadow-card' : 'text-ink-soft')}>
        <span className={cn('grid size-6 place-items-center rounded-full', state === 'past' ? 'bg-success-soft text-success-text' : state === 'now' ? 'bg-primary-soft text-primary-text' : 'bg-muted')}>{state === 'past' ? <Check className="size-3.5" aria-hidden /> : state === 'now' ? <ListChecks className="size-3.5" aria-hidden /> : <Flag className="size-3.5" aria-hidden />}</span>
        <span>{text}<span className="ml-1.5 text-xs font-normal text-ink-soft">{note}</span></span>
      </span>
    </li>
  )
  return <ol aria-label="Progress" className="flex flex-wrap items-center gap-y-2">
    {step(`Revision ${latest.label} uploaded`, latest.uploaded_by.name, 'past')}
    {step('Checking changes', `${progress.done} of ${progress.total}`, finished ? 'past' : 'now')}
    {step('Page checked', progress.rejected || progress.followUp ? `${progress.rejected + progress.followUp} to settle` : '', finished ? 'now' : 'next')}
  </ol>
}

function RequestDialog({ projectId, title, ids, onClose }: { projectId: string; title: string; ids: { old_id: string; new_id: string }; onClose: () => void }) {
  const project = useProject(projectId)
  const me = useMe().data?.id
  const [person, setPerson] = useState('')
  const [message, setMessage] = useState('')
  const send = useAction(() => unwrap(api.POST('/api/v1/revisions/review-request', { body: { ...ids, reviewer_id: person, message: message.trim() } })), { success: 'Request sent', onSuccess: onClose })
  return (
    <Dialog open onClose={onClose} title="Request a review" description={`The person gets a notification that opens this comparison of ${title}.`} footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button disabled={!person} busy={send.isPending} onClick={() => send.mutate(undefined)}>Send request</Button></>}>
      <div className="space-y-4">
        <Field label="Who should check the changes?" required>{(f) => <Select {...f} value={person} onChange={(e) => setPerson(e.target.value)}><option value="">Choose a person</option>{project.data?.members.filter((m) => m.user.id !== me && !['READ_ONLY', 'CONTRACTOR'].includes(m.role)).map((m) => <option key={m.user.id} value={m.user.id}>{m.user.name}</option>)}</Select>}</Field>
        <Field label="Message" hint="Optional.">{(f) => <Textarea {...f} maxLength={500} value={message} onChange={(e) => setMessage(e.target.value)} />}</Field>
      </div>
    </Dialog>
  )
}

function Group({ title, count, counts, open, children }: { title: string; count: number; counts: ReturnType<typeof tally> | null; open: boolean; children: (limit: number) => React.ReactNode }) {
  const [all, setAll] = useState(false)
  return (
    <details open={open} className="group border-b last:border-0">
      <summary className="flex cursor-pointer list-none items-center gap-2 px-3 py-2.5 text-sm font-semibold hover:bg-muted">
        <ChevronRight className="size-4 text-ink-soft transition-transform group-open:rotate-90" aria-hidden /><span className="min-w-0 flex-1">{title}<span className="block text-xs font-normal text-ink-soft tabular-nums">{counts ? `${counts.OK + counts.REJECTED + counts.FOLLOW_UP} of ${count} checked` : plural(count, 'item')}</span></span>
        {counts && <Tally counts={counts} />}
      </summary>
      <ul className="space-y-2 px-3 pb-3">{children(all ? count : FIRST)}</ul>
      {!all && count > FIRST && <Button variant="link" className="mb-3 ml-3 text-sm" onClick={() => setAll(true)}>Show all {count}</Button>}
    </details>
  )
}

interface CardProps { change: PageChange; number: number; active: boolean; can: boolean; busy: boolean; noting: NoteFor['verdict'] | null; hidden: boolean; onHide: () => void; onSelect: () => void; onCheck: (verdict: Verdict, note?: string) => void; onNote: (verdict: NoteFor['verdict'] | null) => void; onAsk?: () => void }
function ChangeCard({ change: c, number, active, can, busy, noting, hidden, onHide, onSelect, onCheck, onNote, onAsk }: CardProps) {
  const card = useRef<HTMLLIElement>(null)
  const [note, setNote] = useState('')
  useEffect(() => { if (active) card.current?.scrollIntoView?.({ block: 'nearest' }) }, [active])
  const text = changeText(c)
  const act = (label: string, name: string, Icon: LucideIcon, press: () => void, tint?: string, pressed?: boolean) => <Tooltip label={label}><Button variant="ghost" size="icon-sm" disabled={busy} aria-label={name} aria-pressed={pressed} className={tint} onClick={press}><Icon /></Button></Tooltip>
  return (
    <li ref={card} className={cn('rounded-lg border border-l-4 bg-surface shadow-card', edge[c.kind], hidden && 'opacity-70', active && 'ring-2 ring-primary')}>
      <button type="button" aria-pressed={active} onClick={onSelect} className="block w-full rounded-t-lg px-3 pt-2 pb-1.5 text-left text-sm hover:bg-muted/60">
        <span className="flex items-start gap-2"><span className="min-w-0 flex-1 break-words"><span className="mr-1 font-semibold">#{number}</span> <span className={cn('font-medium', c.group !== 'DRAWING' && 'font-mono')}>{text.length > 160 ? `${text.slice(0, 160)}…` : text}</span></span><ScanSearch className="mt-0.5 size-4 shrink-0 text-ink-soft" aria-hidden /></span>
        {c.label && <span className="mt-0.5 block text-xs text-ink-soft">{c.label}</span>}
      </button>
      {c.check && <p className="px-3 pb-1.5 text-xs text-ink-soft"><span className={cn('font-medium', states[c.check.verdict].tint)}>{c.check.verdict === 'OK' ? 'Checked' : states[c.check.verdict].label}</span> by {c.check.user.name}, {timeAgo(c.check.created_at)}{c.check.note && <span className="mt-0.5 block text-ink">{c.check.note}</span>}</p>}
      {!noting && <div className="flex items-center gap-0.5 px-2 pb-1.5">
        {can && (!c.check ? <>
          {act('Accept', `Mark change ${number} as checked`, Check, () => onCheck('OK'), 'hover:text-success-text')}
          {act('Reject', `Reject change ${number}`, X, () => onNote('REJECTED'), 'hover:text-danger-text')}
          {act('Follow up', `Follow up change ${number}`, Flag, () => onNote('FOLLOW_UP'), 'hover:text-warning-text')}
        </> : act('Reopen', `Reopen change ${number}`, Undo2, () => onCheck('OPEN')))}
        {act(hidden ? 'Show on the sheets' : 'Hide on the sheets', `Hide change ${number}`, hidden ? EyeOff : Eye, onHide, undefined, hidden)}
        <span className={cn('ml-auto rounded-full px-2.5 py-0.5 text-xs font-medium text-surface', pills[c.kind])}>{words(c.kind)}</span>
      </div>}
      {can && !noting && c.check && c.check.verdict !== 'OK' && onAsk && <Button variant="link" className="mb-2.5 ml-3 text-sm" onClick={onAsk}><MessageSquareWarning />Write an RFI</Button>}
      {noting && <form className="space-y-2 px-3 pb-3" onSubmit={(e) => { e.preventDefault(); if (note.trim()) onCheck(noting, note.trim()) }}>
        <Field label={noting === 'REJECTED' ? 'Why is it rejected?' : 'What needs a follow-up?'} required>{(f) => <Textarea {...f} autoFocus className="min-h-16" value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
        <div className="flex gap-2"><Button type="submit" busy={busy} disabled={!note.trim()}>Save</Button><Button variant="secondary" onClick={() => onNote(null)}>Cancel</Button></div>
      </form>}
    </li>
  )
}

interface PaneProps { state: ReturnType<typeof usePdf>; number: number; label: string; note: string; date?: string; holes: Box[]; zoom: number; marks: string | null; highlights: Highlight[]; activeId: string | null; onSelect: (id: string) => void; others: RefObject<HTMLDivElement | null> }
function Pane({ state, number, label, note, date, holes, zoom, marks, highlights, activeId, onSelect, others }: PaneProps) {
  const area = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    if (!area.current) return
    const observer = new ResizeObserver(([entry]) => entry && setWidth(entry.target.clientWidth))
    observer.observe(area.current)
    return () => observer.disconnect()
  }, [])
  // Both sheets move together, so the same place stays in view.
  const follow = () => {
    const from = area.current
    if (!from?.matches(':hover, :focus-within') && !from?.querySelector('[data-active]')) return
    others.current?.querySelectorAll<HTMLElement>('[data-pdf-area]').forEach((to) => {
      if (to !== from && (Math.abs(to.scrollLeft - from.scrollLeft) > 1 || Math.abs(to.scrollTop - from.scrollTop) > 1)) to.scrollTo(from.scrollLeft, from.scrollTop)
    })
  }
  return (
    <section aria-label={label} className="flex min-w-0 flex-1 flex-col not-first:border-t md:not-first:border-t-0 md:not-first:border-l">
      <h3 className="flex items-center gap-2 border-b px-4 py-3 text-base font-semibold"><Route className="size-4 text-ink-soft" aria-hidden />{label}<span className="border-l pl-2 font-normal text-ink-soft">{note}</span>{date && <span className="ml-auto text-xs font-normal text-ink-soft">{formatDate(date)}</span>}</h3>
      <div ref={area} data-pdf-area tabIndex={0} role="region" aria-label={`${label}, page ${number}`} onScroll={follow} className="h-[55vh] overflow-auto bg-muted p-4 lg:h-auto lg:min-h-0 lg:flex-1">
        {state.error ? <ErrorState error={state.error} /> : !state.pdf ? <LoadingRows rows={6} /> : width > 0 && <Sheet pdf={state.pdf} {...{ number, width, zoom, marks, holes, highlights, activeId, onSelect }} />}
      </div>
    </section>
  )
}

function Sheet({ pdf, number, width, zoom, marks, holes, highlights, activeId, onSelect }: { pdf: PDFDocumentProxy; number: number; width: number } & Pick<PaneProps, 'zoom' | 'marks' | 'holes' | 'highlights' | 'activeId' | 'onSelect'>) {
  // Hidden changes are cut out of the coloured picture.
  const cut = (viewport: PageViewport) => holes.length ? { clipPath: `path(evenodd, "M0 0H${viewport.width}V${viewport.height}H0Z${holes.map((h) => { const b = boxToScreen(h, viewport); return `M${b.x - 3} ${b.y - 3}h${b.width + 6}v${b.height + 6}h${-b.width - 6}Z` }).join('')}")` } : undefined
  const layer = (viewport: PageViewport) => <>
    <span data-page-width={viewport.width / viewport.scale} hidden />
    {marks && <img src={marks} alt="" style={cut(viewport)} className="pointer-events-none absolute inset-0 size-full" />}
  </>
  return <PageCanvas pdf={pdf} number={number} fit={width - 32} zoom={zoom} find="" pan={false} highlights={highlights} highlightsLabel="Changes on the page" activeId={activeId} onHighlight={onSelect} layer={layer} />
}
