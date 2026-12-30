import { ArrowRight, CheckCircle2, ChevronLeft, ChevronRight, FlaskConical, Grid3x3, History, Keyboard, List, MessageSquareText, MoreHorizontal, RefreshCw, Stamp } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { Comments } from '@/components/evidence/comments'
import { sourceLabel, ValueCard } from '@/components/evidence/value-card'
import { PdfViewer } from '@/components/pdf/pdf-viewer'
import { Button } from '@/components/ui/button'
import { Checkbox, Input, Select } from '@/components/ui/field'
import { Dialog, Menu, MenuItem } from '@/components/ui/overlay'
import { Badge, Breadcrumbs, Empty, ErrorState, LoadingRows, Loaded } from '@/components/ui/page'
import { ProgressBar } from '@/components/ui/progress'
import { FindingBadge, findingStyle, SubmittalBadge } from '@/components/ui/status'
import { toHighlight } from '@/features/documents/document-page'
import { OfficialDecisionDialog } from '@/features/submittals/submittal-page'
import { useCan } from '@/hooks/session'
import { useShortcuts } from '@/hooks/use-shortcuts'
import { api, loadError, unwrap, useAction, useApi } from '@/services/api'
import { useUi } from '@/stores/ui'
import type { Finding, FindingStatus, SubmittalDetail, Value } from '@/types'
import { cn } from '@/utils/cn'
import { formatDateTime, hasWords, plural, words } from '@/utils/format'
import { actionLabels, DecisionPanel } from './decision-panel'
import { Overview } from './overview'
import { isOpen, nextUndecided, progress, toItems, type ReviewItem } from './review-items'
import { useReviewTime } from './review-time'

type Evidence = Finding['evidence'][number]
const sides: Record<Evidence['side'], string> = {
  REQUIRED: 'Required by schedule', SPECIFICATION: 'Required by specification', SUBMITTED: 'Submitted', REQUIRED_CONDITION: 'Condition in schedule', SUBMITTED_CONDITION: 'Condition in submittal',
}
const tones: Record<FindingStatus, string> = { PASS: 'text-success-text', FAIL: 'text-danger-text', NEEDS_REVIEW: 'text-warning-text', NOT_APPLICABLE: 'text-ink-soft' }
const isSubmitted = (e: Evidence) => e.side.startsWith('SUBMITTED')

function HistoryDialog({ finding, onClose }: { finding: Finding; onClose: () => void }) {
  const history = useApi('/api/v1/compliance/findings/{finding_id}/history', { params: { path: { finding_id: finding.id } } })
  return (
    <Dialog kind="drawer" open onClose={onClose} title={`${finding.equipment_tag ? `${finding.equipment_tag}: ` : ''}${finding.property_label}`} description={`${finding.rule.rule_id}, version ${finding.rule.version}. ${finding.rule.description}`}>
      <h3 className="mb-3 text-sm font-semibold">Every version of this finding</h3>
      <Loaded query={history} rows={2}>{(all) => <ol className="space-y-5">{all.map((f, i) => (
        <li key={f.id} className="border-l-2 pl-4 text-sm">
          <div className="flex items-center gap-2"><FindingBadge status={f.status} />{i === 0 && <Badge>Current</Badge>}<span className="text-xs text-ink-soft">{formatDateTime(f.created_at)}</span></div>
          <p className="mt-1.5">{f.reason}</p>
          <p className="mt-1 font-mono text-xs">Required {f.required_value || 'not stated'} · Submitted {f.submitted_value || 'not stated'}</p>
          {f.decisions.map((d) => <p key={d.id} className="mt-1 text-ink-soft">{actionLabels[d.action]} by {d.user.name}{d.comment && `: ${d.comment}`}</p>)}
        </li>
      ))}</ol>}</Loaded>
      <h3 className="mt-8 mb-3 text-sm font-semibold">Comments</h3>
      <Comments type="FINDING" id={finding.id} canComment />
    </Dialog>
  )
}

function ShortcutsDialog({ onClose }: { onClose: () => void }) {
  const { shortcuts, setShortcuts } = useUi()
  const rows = [['J or ↓', 'Next finding'], ['K or ↑', 'Previous finding'], ['N', 'Next finding without a decision'], ['A', 'Accept finding'], ['R', 'Reject finding'], ['C', 'Request clarification'], ['D', 'Defer'], ['O', 'Switch between findings and overview'], ['Ctrl+Enter', 'Send the decision while you type its reason'], ['?', 'Show this list']]
  return (
    <Dialog open onClose={onClose} title="Review shortcuts" description="After each decision, the next finding without one opens.">
      <dl className="grid grid-cols-[auto_1fr] items-center gap-x-6 gap-y-2.5 text-sm">{rows.map(([key, text]) => <div key={key} className="contents"><dt><kbd className="rounded border bg-muted px-1.5 py-0.5 font-mono text-xs">{key}</kbd></dt><dd>{text}</dd></div>)}</dl>
      <Checkbox className="mt-6 border-t pt-5" label="Use single-key shortcuts" checked={shortcuts} onChange={(e) => setShortcuts(e.target.checked)} />
      <p className="mt-5 text-xs text-ink-soft">Active time in this workspace is measured for each submittal and shown in the pilot report. Time in other tabs or without activity is not counted.</p>
    </Dialog>
  )
}

function MatchDetail({ submittal, item, canConfirm, onExpand }: { submittal: SubmittalDetail; item: ReviewItem; canConfirm: boolean; onExpand: () => void }) {
  const tag = item.finding.equipment_tag ?? ''
  const match = submittal.matches.find((m) => m.scheduled_tag === tag)
  const [choice, setChoice] = useState(match?.submitted_tag ?? '')
  const confirm = useAction(() => unwrap(api.POST('/api/v1/submittals/{submittal_id}/matches', { params: { path: { submittal_id: submittal.id } }, body: { scheduled_tag: tag, submitted_tag: choice } })), { success: `Match confirmed. ${tag} was checked again.` })
  const waiting = item.match ?? []
  return (
    <div className="space-y-4">
      <div><Badge tone="warning">Equipment match</Badge><h2 className="mt-2 text-base font-semibold">Which submitted unit is {tag}?</h2></div>
      <p className="text-sm">{match?.submitted_tag ? `The submittal calls a unit ${match.submitted_tag}, which looks like ${tag}. Compare the pages before you confirm.` : `No unit in the submittal has the tag ${tag}.`}</p>
      <div className="space-y-1.5"><label htmlFor="match" className="block text-sm font-medium">Unit in the submittal</label>
        <Select id="match" value={choice} disabled={!canConfirm} onChange={(e) => setChoice(e.target.value)}><option value="">Choose a unit</option>{submittal.submitted_tags.map((t) => <option key={t}>{t}</option>)}</Select></div>
      {canConfirm && <Button className="h-9 w-full" disabled={!choice} busy={confirm.isPending} onClick={() => confirm.mutate(undefined)}><CheckCircle2 />Confirm match</Button>}
      <div className="border-t pt-4 text-sm">
        <p className="text-ink-soft">{plural(waiting.length, 'check')} for {tag} {waiting.length === 1 ? 'waits' : 'wait'} for this answer. If the unit is not in the submittal, decide on each check instead.</p>
        <Button variant="link" className="mt-2" onClick={onExpand}><List />Show each check</Button>
      </div>
    </div>
  )
}

function FindingDetail({ finding: f, projectId, can, reviewable, activeIds, onValue, onDecided }: { finding: Finding; projectId: string; can: (p: string) => boolean; reviewable: boolean; activeIds: string[]; onValue: (e: Evidence) => void; onDecided: () => void }) {
  const [history, setHistory] = useState(false)
  const navigate = useNavigate()
  const draft = useAction(() => unwrap(api.POST('/api/v1/rfis/draft', { body: { project_id: projectId, finding_id: f.id, question: '' } })), { success: 'Draft RFI saved', onSuccess: (r) => void navigate(`/rfis/${r.id}`) })
  const conditions = f.conditions as { required?: Record<string, string>; submitted?: Record<string, string> }
  const rated = (c: Record<string, string> | undefined) => Object.entries(c ?? {}).map(([k, v]) => `${k} ${v}`).join(', ')
  return (
    <div className="space-y-4">
      <div>
        <div className="flex flex-wrap items-center gap-2"><FindingBadge status={f.status} />{f.provisional && <Badge tone="ai" icon={FlaskConical}>Provisional rule</Badge>}</div>
        <h2 className="mt-2 text-base font-semibold">{f.equipment_tag && <span className="font-mono">{f.equipment_tag} </span>}{f.property_label}</h2>
      </div>
      {f.status !== 'NOT_APPLICABLE' && <dl className="grid grid-cols-2 divide-x overflow-hidden rounded-lg border">
        <div className="min-w-0 p-3"><dt className="text-xs text-ink-soft">Required</dt><dd className="mt-0.5 font-mono text-[15px] font-semibold break-words">{f.required_value || 'Not stated'}</dd></div>
        <div className="min-w-0 p-3"><dt className="text-xs text-ink-soft">Submitted</dt><dd className={cn('mt-0.5 font-mono text-[15px] font-semibold break-words', tones[f.status])}>{f.submitted_value || 'Not stated'}</dd></div>
      </dl>}
      <p className="text-sm">{f.reason}</p>
      {(rated(conditions.required) || rated(conditions.submitted)) && <p className="text-xs text-ink-soft">Required at: {rated(conditions.required) || 'not stated'}. Submitted at: {rated(conditions.submitted) || 'not stated'}.</p>}
      <DecisionPanel finding={f} canDecide={can('finding.decide') && reviewable && f.status !== 'NOT_APPLICABLE'} onDecided={onDecided} />
      {f.evidence.length > 0 && <section className="border-t pt-4"><h3 className="mb-2 text-sm font-semibold">Evidence</h3><div className="space-y-2">{f.evidence.map((e) => <ValueCard key={e.side + e.value.id} value={e.value} title={e.side.endsWith('CONDITION') ? `${sides[e.side]}: ${e.value.property_label}` : sides[e.side]} active={activeIds.includes(e.value.id)} onSelect={() => onValue(e)} canCorrect={can('value.correct') && reviewable} />)}</div></section>}
      <div className="flex flex-wrap gap-x-5 gap-y-2 border-t pt-4">
        <Button variant="link" onClick={() => setHistory(true)}><History />Rule, history and comments</Button>
        {can('rfi.edit') && f.status !== 'PASS' && <Button variant="link" busy={draft.isPending} onClick={() => draft.mutate(undefined)}><MessageSquareText />Draft RFI</Button>}
      </div>
      {history && <HistoryDialog finding={f} onClose={() => setHistory(false)} />}
    </div>
  )
}

/** One source page. Remounted for each finding, so page turns never carry over. */
function SourcePane({ title, value, all, missing, onPick }: { title: string; value: Value | undefined; all: Value[]; missing: string; onPick: (id: string) => void }) {
  const [page, setPage] = useState<number | null>(null)
  const here = all.filter((v) => v.source.revision_id === value?.source.revision_id)
  return (
    <section aria-label={title} className="flex min-h-80 min-w-0 flex-1 flex-col xl:min-h-0">
      <div className="flex items-baseline gap-2 border-b bg-surface px-4 py-2 text-sm"><h3 className="shrink-0 font-semibold">{title}</h3>{value && <><span className="shrink-0 font-mono">{value.display}</span><span className="min-w-0 truncate text-xs text-ink-soft" title={sourceLabel(value)}>{sourceLabel(value)}</span></>}</div>
      {value ? <div className="min-h-0 flex-1 max-xl:h-96 max-xl:flex-none"><PdfViewer compact documentId={value.source.document_id} revisionId={value.source.revision_id} page={page ?? value.source.page_number} onPage={setPage} highlights={here.map(toHighlight)} activeId={value.id} onHighlight={(id) => { setPage(null); onPick(id) }} /></div>
        : <div className="grid flex-1 place-items-center bg-muted p-6 text-center text-sm text-ink-soft">{missing}</div>}
    </section>
  )
}

const splitSources = (finding: Finding) => ({
  required: finding.evidence.filter((e) => !isSubmitted(e)), submitted: finding.evidence.filter(isSubmitted),
})

const filters: { value: FindingStatus; label: string }[] = [
  { value: 'FAIL', label: 'Fail' }, { value: 'NEEDS_REVIEW', label: 'Needs review' }, { value: 'PASS', label: 'Pass' }, { value: 'NOT_APPLICABLE', label: 'Not applicable' },
]

function ItemRow({ item, open, onOpen }: { item: ReviewItem; open: boolean; onOpen: () => void }) {
  const { finding: f, match } = item
  const row = useRef<HTMLButtonElement>(null)
  const [, Icon] = findingStyle[f.status]
  useEffect(() => { if (open) row.current?.scrollIntoView?.({ block: 'nearest' }) }, [open])
  return (
    <li>
      <button ref={row} type="button" aria-current={open || undefined} onClick={onOpen} className={cn('grid w-full grid-cols-[auto_1fr_auto] items-center gap-3 border-l-[3px] border-transparent py-2 pr-3 pl-3 text-left text-sm hover:bg-muted/60', open && 'border-primary bg-primary-soft hover:bg-primary-soft')}>
        <Icon className={cn('size-[18px]', tones[f.status])} aria-label={words(f.status)} />
        <span className="min-w-0">
          <span className="block font-medium">{match ? 'Confirm the equipment match' : f.property_label}</span>
          {match ? <span className="block text-xs text-ink-soft">{plural(match.length, 'check')} waiting</span>
            : f.status !== 'NOT_APPLICABLE' && <span className="block truncate font-mono text-xs text-ink-soft">{f.required_value || 'not stated'} → {f.submitted_value || 'not stated'}</span>}
        </span>
        <span className="text-xs text-ink-soft">{f.decision ? actionLabels[f.decision.action] : ''}</span>
      </button>
    </li>
  )
}

export function ReviewPage() {
  const { submittalId = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const results = useApi('/api/v1/compliance/results', { params: { query: { submittal_id: submittalId } } })
  const detail = useApi('/api/v1/submittals/{submittal_id}', { params: { path: { submittal_id: submittalId } } })
  const can = useCan(detail.data?.project_id)
  const [chosenResults, setShown] = useState<FindingStatus[] | null>(null)
  const [search, setSearch] = useState('')
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(new Set())
  const [picked, setPicked] = useState<string[]>([])
  const [dialog, setDialog] = useState<'decide' | 'keys' | null>(null)
  const pane = useRef<HTMLDivElement>(null)
  const rerun = useAction(() => unwrap(api.POST('/api/v1/compliance/evaluate', { body: { submittal_id: submittalId } })), { success: 'Rules ran again. Unchanged findings were kept.' })

  const findings = useMemo(() => results.data?.findings ?? [], [results.data])
  const items = useMemo(() => toItems(findings, expanded), [findings, expanded])
  // Starts with the findings that need a person. Passed checks are one click away, and always in the overview.
  const shown = chosenResults ?? (findings.some((f) => f.status === 'FAIL' || f.status === 'NEEDS_REVIEW') ? ['FAIL', 'NEEDS_REVIEW'] : ['PASS'])
  const wanted = params.get('finding')
  const overview = params.get('view') === 'overview'
  // Opens the first finding without a decision. It is kept by its id, so a correction that reorders the list does not switch to another one.
  const firstId = (nextUndecided(items, undefined) ?? items[0])?.finding.id
  useEffect(() => {
    if (firstId && wanted === null && !overview) setParams({ finding: firstId }, { replace: true })
  }, [firstId, wanted, overview, setParams])
  // A correction replaces a finding with a new version, so an older link is followed to the current one.
  const replaced = !!wanted && results.isSuccess && !findings.some((f) => f.id === wanted)
  const versions = useApi('/api/v1/compliance/findings/{finding_id}/history', { params: { path: { finding_id: wanted ?? '' } } }, { enabled: replaced })
  const target = findings.find((f) => f.id === wanted || (replaced && f.previous_id === wanted) || (replaced && versions.data?.some((v) => v.id === f.id)))
  const open = target && items.find((i) => i.finding.id === target.id || i.match?.some((m) => m.id === target.id))
  const visible = items.filter((i) => i === open || (shown.includes(i.finding.status) && hasWords(`${i.finding.equipment_tag ?? ''} ${i.finding.property_label} ${i.finding.reason}`, search)))
  // Units keep the order of their most serious finding.
  const units = [...new Set(visible.map((i) => i.finding.equipment_tag))]
  const ordered = units.flatMap((unit) => visible.filter((i) => i.finding.equipment_tag === unit))
  const at = open ? ordered.indexOf(open) : -1

  const status = detail.data?.status ?? ''
  const reviewable = ['AI_REVIEW_COMPLETE', 'PENDING_HUMAN_REVIEW'].includes(status)
  const canDecide = can('finding.decide') && reviewable
  useReviewTime(submittalId, canDecide)

  const pick = (id: string | undefined) => { setParams({ finding: id ?? '' }, { replace: true }); setPicked([]); pane.current?.scrollTo({ top: 0 }) }
  const move = (step: number) => { const next = ordered[at + step]; if (next) pick(next.finding.id) }
  const next = nextUndecided(ordered, open?.finding.id) ?? nextUndecided(items, open?.finding.id)
  const jump = () => { if (next) pick(next.finding.id) }
  const setView = (to: 'list' | 'overview') => setParams(to === 'overview' ? { view: 'overview' } : {}, { replace: true })
  useShortcuts({ j: () => move(1), arrowdown: () => move(1), k: () => move(-1), arrowup: () => move(-1), n: jump, o: () => setView(overview ? 'list' : 'overview'), '?': () => setDialog('keys') }, findings.length > 0)

  const failure = loadError(results) ?? loadError(detail)
  if (failure) return <ErrorState error={failure} />
  if (!results.data || !detail.data) return <LoadingRows />
  const s = detail.data
  if (!findings.length) return <Empty title="This submittal has not been reviewed yet" action={<Button asChild><Link to={`/submittals/${s.id}`}>Open submittal</Link></Button>}>Attach its documents and send it for review.</Empty>

  const { total, done } = progress(findings)
  const finished = done === total
  const source = open && splitSources(open.finding)
  const chosen = (list: Evidence[], main: Evidence['side'][]) => (list.find((e) => picked.includes(e.value.id)) ?? list.find((e) => main.includes(e.side)) ?? list[0])?.value
  const required = source && chosen(source.required, ['REQUIRED', 'SPECIFICATION'])
  const submitted = source && chosen(source.submitted, ['SUBMITTED'])
  // One choice for each side: picking a submitted condition must not move the required page.
  const choose = (id: string) => {
    if (!source) return
    const side = source.submitted.some((e) => e.value.id === id) ? source.submitted : source.required
    setPicked([...picked.filter((p) => !side.some((e) => e.value.id === p)), id])
  }
  const decideButton = can('submittal.decide') && reviewable && <Button variant={finished ? 'primary' : 'secondary'} onClick={() => setDialog('decide')}><Stamp />Official decision</Button>

  return (
    <div className="flex h-full flex-col">
      <header className="flex flex-wrap items-center gap-x-5 gap-y-2 border-b bg-surface px-4 py-2.5">
        <div className="min-w-0 flex-1 basis-full xl:basis-0">
          <Breadcrumbs items={[{ label: s.project_name, to: `/projects/${s.project_id}` }, { label: s.number, to: `/submittals/${s.id}` }, { label: 'Review' }]} />
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1"><h1 className="text-base font-semibold">{s.title}</h1><SubmittalBadge status={s.status} /></div>
        </div>
        <div className="w-44"><ProgressBar label="Findings decided" done={done} total={total} /></div>
        <div className="flex rounded-lg border p-0.5" role="group" aria-label="View">{([['list', 'Findings', List], ['overview', 'Overview', Grid3x3]] as const).map(([value, label, Icon]) => {
          const on = overview === (value === 'overview')
          return <button key={value} type="button" aria-pressed={on} onClick={() => setView(value)} className={cn('flex h-7 items-center gap-1.5 rounded-md px-2.5 text-sm', on ? 'bg-primary-soft font-medium text-primary-text' : 'text-ink-soft hover:text-ink')}><Icon className="size-4" aria-hidden />{label}</button>
        })}</div>
        {decideButton}
        <Menu trigger={<Button variant="ghost" size="icon-sm" aria-label="More review actions"><MoreHorizontal /></Button>}>
          {can('compliance.run') && reviewable && <MenuItem onSelect={() => rerun.mutate(undefined)}><RefreshCw />Run rules again</MenuItem>}
          <MenuItem onSelect={() => setDialog('keys')}><Keyboard />Shortcuts</MenuItem>
        </Menu>
      </header>
      {findings.some((f) => f.provisional) && <p className="flex items-center gap-2 border-b bg-ai-soft px-4 py-1.5 text-xs text-ai-text"><FlaskConical className="size-3.5 shrink-0" aria-hidden />Provisional results: a domain expert has not approved these rules yet. Check every result yourself.</p>}
      {finished && reviewable && total > 0 && <p role="status" className="flex items-center gap-2 border-b bg-success-soft px-4 py-2 text-sm text-success-text"><CheckCircle2 className="size-4 shrink-0" aria-hidden />Every finding has a decision. {can('submittal.decide') ? 'Record the official decision when you are ready.' : 'An authorised person can now record the official decision.'}</p>}
      {overview ? <Overview findings={findings} onOpen={pick} /> : (
        <div className="flex min-h-0 flex-1">
          <section aria-label="Findings" className={cn('w-full shrink-0 flex-col border-r bg-surface xl:flex xl:w-72 2xl:w-80', open ? 'hidden' : 'flex')}>
            <div className="space-y-2 border-b p-3">
              <Input type="search" aria-label="Search findings" placeholder="Search findings" value={search} onChange={(e) => setSearch(e.target.value)} />
              <div className="flex flex-wrap gap-1" role="group" aria-label="Filter by result">{filters.map(({ value: result, label }) => {
                const on = shown.includes(result)
                return <button key={result} type="button" aria-pressed={on} onClick={() => setShown(on ? shown.filter((x) => x !== result) : [...shown, result])} className={cn('rounded-full border px-2.5 py-1 text-xs font-medium', on ? 'border-primary bg-primary-soft text-primary-text' : 'text-ink-soft hover:bg-muted')}>{label} {s.counts[result] ?? 0}</button>
              })}</div>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto">
              {units.map((unit) => {
                const mine = ordered.filter((i) => i.finding.equipment_tag === unit)
                const left = findings.filter((f) => f.equipment_tag === unit && isOpen(f)).length
                return (
                  <section key={unit ?? 'general'}>
                    <h2 className="sticky top-0 z-10 flex justify-between border-b bg-muted px-4 py-1.5 text-xs"><span className="font-mono font-semibold">{unit ?? 'Whole submittal'}</span><span className="text-ink-soft">{left ? `${left} to decide` : 'Done'}</span></h2>
                    <ul className="divide-y border-b">{mine.map((i) => <ItemRow key={i.finding.id} item={i} open={i === open} onOpen={() => pick(i.finding.id)} />)}</ul>
                  </section>
                )
              })}
              {!visible.length && <Empty title="No findings match" />}
            </div>
          </section>
          {open ? (
            <div ref={pane} className="flex min-w-0 flex-1 flex-col max-xl:overflow-y-auto xl:flex-row-reverse">
              <section aria-label="Finding" className="flex w-full shrink-0 flex-col border-l bg-surface xl:w-[22rem] 2xl:w-96">
                <div className="flex items-center gap-1 border-b px-3 py-1.5 text-sm">
                  <Button variant="ghost" className="xl:hidden" onClick={() => pick(undefined)}><List />All findings</Button>
                  <span className="px-1 whitespace-nowrap text-ink-soft tabular-nums max-sm:sr-only">{at + 1} of {ordered.length}</span>
                  <Button variant="ghost" size="icon-sm" className="ml-auto" aria-label="Previous finding" disabled={at <= 0} onClick={() => move(-1)}><ChevronLeft /></Button>
                  <Button variant="ghost" size="icon-sm" aria-label="Next finding" disabled={at >= ordered.length - 1} onClick={() => move(1)}><ChevronRight /></Button>
                  <Button variant="secondary" disabled={!next || next === open} onClick={jump}>Next to decide<ArrowRight /></Button>
                </div>
                <div className="p-4 xl:min-h-0 xl:flex-1 xl:overflow-y-auto">
                  {open.match ? <MatchDetail key={open.finding.id} submittal={s} item={open} canConfirm={can('value.correct') && reviewable} onExpand={() => setExpanded(new Set([...expanded, open.finding.equipment_tag ?? '']))} />
                    : <FindingDetail key={`${open.finding.equipment_tag} ${open.finding.property_label}`} finding={open.finding} projectId={s.project_id} can={can} reviewable={reviewable} activeIds={[required?.id ?? '', submitted?.id ?? '']} onValue={(e) => choose(e.value.id)} onDecided={jump} />}
                </div>
              </section>
              <section aria-label="Source documents" className="flex min-w-0 flex-1 flex-col divide-y max-xl:flex-none">
                {open.finding.evidence.length ? <>
                  <SourcePane key={`r-${required?.id}`} title="Required" value={required} all={source?.required.map((e) => e.value) ?? []} missing="No requirement was found in the schedule or specification." onPick={choose} />
                  <SourcePane key={`s-${submitted?.id}`} title="Submitted" value={submitted} all={source?.submitted.map((e) => e.value) ?? []} missing="The submittal does not state this value." onPick={choose} />
                </> : <Empty title="No source to show">Neither document states this value.</Empty>}
              </section>
            </div>
          ) : <div className="hidden flex-1 place-items-center xl:grid"><Empty title="Select a finding to see its sources" /></div>}
        </div>
      )}
      {dialog === 'decide' && <OfficialDecisionDialog submittal={s} onClose={() => setDialog(null)} />}
      {dialog === 'keys' && <ShortcutsDialog onClose={() => setDialog(null)} />}
    </div>
  )
}
