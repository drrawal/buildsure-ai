import { ClipboardCheck, CopyPlus, Download, Loader2, MessageSquareText, Pencil, RefreshCw, Send, Stamp, Truck } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router'
import { toast } from 'sonner'
import { Page } from '@/app/layouts/app-shell'
import { StatusBar } from '@/components/charts/status-bar'
import { Comments } from '@/components/evidence/comments'
import { Button } from '@/components/ui/button'
import { Field, Select, Textarea } from '@/components/ui/field'
import { Dialog } from '@/components/ui/overlay'
import { Badge, Card, CardHeader, Details, Loaded, Notice, PageHeader, Person } from '@/components/ui/page'
import { FindingBadge, isBusy, PriorityBadge, ProcessingBadge, RfiBadge, SubmittalBadge } from '@/components/ui/status'
import { NextStep, Steps, type Step } from '@/components/workflow'
import { useCan, useMe } from '@/hooks/session'
import { api, download, unwrap, useAction, LIVE, useApi } from '@/services/api'
import type { SubmittalDetail } from '@/types'
import { dayLabel, formatDate, formatDateTime, plural, words } from '@/utils/format'
import { stageOf } from './stages'
import { SubmittalForm } from './submittal-form'

type Official = 'APPROVED' | 'APPROVED_AS_NOTED' | 'REJECTED' | 'RESUBMISSION_REQUIRED'

export function OfficialDecisionDialog({ submittal, onClose }: { submittal: SubmittalDetail; onClose: () => void }) {
  const [status, setStatus] = useState<Official | ''>('')
  const [comment, setComment] = useState('')
  const save = useAction((s: Official) => unwrap(api.POST('/api/v1/submittals/{submittal_id}/decision', { params: { path: { submittal_id: submittal.id } }, body: { status: s, comment } })), { success: 'Official decision recorded', quiet: true, onSuccess: onClose })
  return (
    <Dialog open onClose={onClose} title={`Official decision on ${submittal.number}`} description="This is recorded under your name as your professional decision. The software’s findings are kept separately."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button disabled={!status} busy={save.isPending} onClick={() => status && save.mutate(status)}>Record decision</Button></>}>
      <div className="space-y-4">
        {submittal.unresolved_count > 0 && <Notice tone="warning">{plural(submittal.unresolved_count, 'finding')} still need a reviewer’s decision, so approval is not available yet.</Notice>}
        <Field label="Decision" required>{(f) => <Select {...f} value={status} onChange={(e) => setStatus(e.target.value as Official)}><option value="">Choose</option><option value="APPROVED" disabled={submittal.unresolved_count > 0}>Approved</option><option value="APPROVED_AS_NOTED" disabled={submittal.unresolved_count > 0}>Approved as noted</option><option value="REJECTED">Rejected</option><option value="RESUBMISSION_REQUIRED">Resubmission required</option></Select>}</Field>
        <Field label="Comment" required={status !== 'APPROVED'} error={save.error?.fields.comment}>{(f) => <Textarea {...f} value={comment} onChange={(e) => setComment(e.target.value)} />}</Field>
        {save.error && <p role="alert" className="text-sm text-danger-text">{save.error.message}</p>}
      </div>
    </Dialog>
  )
}

function progressSteps(s: SubmittalDetail): Step[] {
  const stage = s.superseded_by_id ? 'back' : stageOf(s)
  const at = ['draft', 'checking', 'review', 'approved'].indexOf(stage === 'back' ? 'review' : stage)
  const decided = s.official_decisions.at(-1)
  const state = (i: number): Step['state'] => (i < at || stage === 'approved' ? 'done' : i > at ? 'todo' : stage === 'back' ? 'bad' : 'now')
  return [
    { label: 'Prepared', note: `${s.created_by.name}, ${formatDate(s.created_at)}`, state: state(0) },
    { label: 'Checked by software', note: s.runs.length ? formatDateTime(s.runs[0]?.created_at ?? '') : 'Compares with the project requirements', state: state(1) },
    { label: stage === 'back' ? 'Sent back' : 'Reviewed by a person', note: stage === 'review' ? (s.unresolved_count ? `${plural(s.unresolved_count, 'finding')} left to decide` : 'All findings decided') : stage === 'back' && decided ? `${decided.user.name}, ${formatDate(decided.created_at)}` : s.reviewer?.name ?? 'No reviewer chosen', state: state(2) },
    { label: 'Approved', note: stage === 'approved' && decided ? `${decided.user.name}, ${formatDate(decided.created_at)}` : 'The equipment can be ordered', state: state(3) },
  ]
}

export function SubmittalPage() {
  const { submittalId = '' } = useParams()
  const path = { params: { path: { submittal_id: submittalId } } }
  const marks = useApi('/api/v1/markups', { params: { query: { submittal_id: submittalId } } })
  const openMarks = marks.data?.filter((m) => !m.resolved_at && m.severity === 'MUST_RESOLVE') ?? []
  const query = useApi('/api/v1/submittals/{submittal_id}', path, { refetchInterval: (q) => (q.state.data?.status === 'PROCESSING' ? 1500 : LIVE) })
  const can = useCan(query.data?.project_id)
  // Someone who just started this review goes straight to its findings when they are ready.
  const navigate = useNavigate()
  const starting = (useLocation().state as { openWhenReady?: boolean } | null)?.openWhenReady === true
  const ready = !!query.data?.overall && query.data.status !== 'PROCESSING'
  useEffect(() => { if (starting && ready) void navigate(`/submittals/${submittalId}/review`, { replace: true }) }, [starting, ready, navigate, submittalId])
  const me = useMe().data?.id
  const [dialog, setDialog] = useState<'edit' | 'decide' | null>(null)
  const send = useAction(() => unwrap(api.POST('/api/v1/submittals/{submittal_id}/submit', path)), { success: (s) => (s.status === 'PROCESSING' ? 'Sent. The review starts when its documents are ready.' : 'Review complete') })
  const resubmit = useAction(() => unwrap(api.POST('/api/v1/submittals/{submittal_id}/resubmit', path)), { success: (s) => `${s.number} created. Attach the corrected documents, then send it for review.`, onSuccess: (s) => void navigate(`/submittals/${s.id}`) })
  const rfis = useApi('/api/v1/rfis', { params: { query: { project_id: query.data?.project_id, submittal_id: submittalId } } }, { enabled: !!query.data })
  return (
    <Page><Loaded query={query}>{(s) => {
      const approved = s.status.startsWith('APPROVED')
      const outdated = s.documents.filter((d) => d.revision_id !== d.latest_revision_id)
      const stage = stageOf(s)
      const inReview = stage === 'review'
      const mine = !!me && s.waiting_on?.id === me
      const decide = inReview && can('submittal.decide') && <Button variant={s.unresolved_count ? 'secondary' : 'primary'} onClick={() => setDialog('decide')}><Stamp />Official decision</Button>
      const openReview = s.overall && <Button asChild variant={inReview && s.unresolved_count ? 'primary' : 'secondary'}><Link to={`/submittals/${s.id}/review`}><ClipboardCheck />Open review</Link></Button>
      const next = {
        draft: s.documents.length
          ? <NextStep title={s.status === 'DRAFT' ? 'Send this submittal for review' : 'Run the review again'} person={s.waiting_on} mine={mine} action={can('submittal.edit') && <Button busy={send.isPending} onClick={() => send.mutate(undefined)}>{s.status === 'DRAFT' ? <Send /> : <RefreshCw />}{s.status === 'DRAFT' ? 'Send for review' : 'Run review'}</Button>}>{s.status === 'DRAFT' ? `${plural(s.documents.length, 'document is', 'documents are')} attached. The software compares the product data with the project requirements.` : 'Its documents or equipment changed after the last review.'}</NextStep>
          : <NextStep title="Attach the documents" person={s.waiting_on} mine={mine} action={can('submittal.edit') && <Button onClick={() => setDialog('edit')}><Pencil />Attach documents</Button>}>A review needs the product data and an equipment schedule or drawing.</NextStep>,
        checking: <NextStep title="The software is checking it">The results appear here by themselves. You will also get a notification.</NextStep>,
        review: s.unresolved_count
          ? <NextStep title={`Decide on ${plural(s.unresolved_count, 'finding')}`} tone="warning" person={s.reviewer} mine={mine} action={<>{decide}{openReview}</>}>{s.reviewer ? 'Each failed or uncertain result needs a person’s decision before this can be approved.' : 'Nobody is assigned as reviewer. Choose one with Edit.'}</NextStep>
          : <NextStep title="Record the official decision" tone="warning" person={s.reviewer} mine={mine} action={<>{openReview}{decide}</>}>Every finding has a decision. An authorised person can approve it or send it back.</NextStep>,
        back: <NextStep title="Prepare a new revision" tone="danger" person={s.waiting_on} mine={mine} action={<>{openReview}{can('submittal.edit') && <Button busy={resubmit.isPending} onClick={() => resubmit.mutate(undefined)}><CopyPlus />Create new revision</Button>}</>}>{s.official_decisions.at(-1)?.comment || 'It was sent back.'} The new revision copies these details and uses the latest documents. This record stays as it is.</NextStep>,
        approved: <NextStep title="Finished" tone="success" action={openReview}>{s.needed_on_site ? `Approved. It is needed on site on ${formatDate(s.needed_on_site)}.` : 'Approved. The equipment can be ordered.'}</NextStep>,
        replaced: <NextStep title="Replaced by a newer revision" action={<>{openReview}<Button asChild><Link to={`/submittals/${s.superseded_by_id}`}>Open the newer revision</Link></Button></>}>This record is kept for reference and can no longer be changed.</NextStep>,
      }[stage]
      return <>
        <PageHeader crumbs={[{ label: s.project_name, to: `/projects/${s.project_id}` }, { label: 'Submittals', to: `/projects/${s.project_id}/submittals` }, { label: s.number }]} title={s.title}
          description={<span className="flex flex-wrap items-center gap-2"><SubmittalBadge status={s.status} />{s.superseded_by_id && <Badge>Replaced</Badge>}{s.overdue && !s.superseded_by_id && <Badge tone="danger">Overdue</Badge>}{s.delivery_at_risk && <Badge tone="danger" icon={Truck}>Delivery at risk</Badge>}<PriorityBadge priority={s.priority} />{s.supersedes_id && <Link className="text-sm text-primary-text hover:underline" to={`/submittals/${s.supersedes_id}`}>Revision {s.revision}, see the earlier one</Link>}</span>}
          actions={<>
            {can('submittal.edit') && !approved && !s.superseded_by_id && <Button variant="secondary" onClick={() => setDialog('edit')}><Pencil />Edit</Button>}
            {s.overall && can('report.export') && <Button variant="secondary" onClick={() => void download(`/api/v1/reports/submittal-compliance/export?format=pdf&submittal_id=${s.id}`, `${s.number}-compliance.pdf`).catch((e: Error) => toast.error(e.message))}><Download />Report</Button>}
          </>} />
        <div className="space-y-6">
          <Card className="overflow-hidden"><div className="p-5"><Steps steps={progressSteps(s)} /></div>{next}</Card>
          {s.status === 'PROCESSING' && <Notice icon={Loader2}><span role="status">Reading {s.documents.filter((d) => isBusy(d.status)).length || 'the'} of {plural(s.documents.length, 'document')}. {starting ? 'The review opens here when the results are ready.' : 'The rules run when every document is ready.'} You can leave this page; you will get a notification.</span></Notice>}
          {openMarks.length > 0 && <Notice tone="warning" actions={<Button asChild variant="link"><Link to={`/documents/${openMarks[0]?.document_id}?revision=${openMarks[0]?.revision_id}&mark=${openMarks[0]?.id}`}>Show the first mark</Link></Button>}>{plural(openMarks.length, 'mark')} on this submittal’s documents must be resolved: {[...new Set(openMarks.map((m) => m.document_title))].join(', ')}.</Notice>}
          {outdated.length > 0 && <Notice tone="warning" actions={<Button asChild variant="link"><Link to={`/revisions?document=${outdated[0]?.document_id}`}>See what changed</Link></Button>}>{outdated.map((d) => `${d.document_title} has revision ${d.latest_revision_label}; this submittal uses ${d.revision_label}`).join('. ')}. Nothing was changed automatically.</Notice>}
          <div className="grid gap-6 lg:grid-cols-3">
            <Card><CardHeader title="Details" /><div className="p-5"><Details items={[['Number', <span key="n" className="font-mono">{s.number}</span>], ['Manufacturer', s.manufacturer], ['Specification', s.spec_section], ['Equipment', s.equipment_tags.join(', ') || 'All scheduled units'], ['Reviewer', <Person key="r" user={s.reviewer} />], ['Review due', formatDate(s.due_date)], ['Needed on site', formatDate(s.needed_on_site)], ['Lead time', s.lead_time_weeks === null ? '' : plural(s.lead_time_weeks, 'week')], ['Approve by', s.approve_by ? <span key="b" className={s.delivery_at_risk ? 'font-medium text-danger-text' : undefined}>{formatDate(s.approve_by)}{!approved && !s.superseded_by_id && ` (${dayLabel(s.approve_by).toLowerCase()})`}</span> : ''], ['Created by', s.created_by.name], ['Created', formatDateTime(s.created_at)]]} /></div></Card>
            <Card><CardHeader title="Software result" description="Not an engineering approval." /><div className="space-y-4 p-5">{s.overall && <div className="flex items-center gap-2 text-sm">Overall <FindingBadge status={s.overall} /></div>}<StatusBar counts={s.counts} /></div></Card>
            <Card><CardHeader title="Official decisions" description="Recorded by an authorised person." />{s.official_decisions.length ? <ul className="divide-y">{[...s.official_decisions].reverse().map((d) => <li key={d.id} className="px-5 py-3 text-sm"><SubmittalBadge status={d.status} /><p className="mt-1.5">{d.comment}</p><p className="text-xs text-ink-soft">{d.user.name}, {formatDateTime(d.created_at)}</p></li>)}</ul> : <p className="p-5 text-sm text-ink-soft">No official decision yet.</p>}</Card>
          </div>
          <div className="grid gap-6 lg:grid-cols-3">
            <Card className="lg:col-span-2"><CardHeader title="Documents" />{s.documents.length ? <ul className="divide-y">{s.documents.map((d) => <li key={d.revision_id} className="flex flex-wrap items-center gap-3 px-5 py-3 text-sm"><span className="w-28 text-ink-soft">{words(d.role)}</span><Link className="flex-1 font-medium hover:underline" to={`/documents/${d.document_id}?revision=${d.revision_id}`}>{d.document_title}, rev {d.revision_label}</Link>{(isBusy(d.status) || d.status !== 'READY') && <ProcessingBadge status={d.status} />}{d.revision_id !== d.latest_revision_id && <Badge tone="warning">Superseded</Badge>}</li>)}</ul> : <p className="p-5 text-sm text-ink-soft">Attach the product data and equipment schedule, then send for review.</p>}</Card>
            <Card><CardHeader title="Review history" /><ul className="divide-y">{s.runs.map((r) => <li key={r.id} className="flex items-center justify-between gap-3 px-5 py-2.5 text-sm"><span>{{ EVALUATE: 'Rules run', VALUE_CORRECTED: 'Value corrected', MATCH_CONFIRMED: 'Equipment match confirmed' }[r.trigger] ?? words(r.trigger)}<span className="block text-xs text-ink-soft">{r.created_by.name}, {formatDateTime(r.created_at)}</span></span><FindingBadge status={r.overall} /></li>)}{!s.runs.length && <li className="p-5 text-sm text-ink-soft">The rules have not run yet.</li>}</ul></Card>
          </div>
          {!!rfis.data?.length && <Card><CardHeader title="Questions about this submittal" description="RFIs written from its findings." /><ul className="divide-y">{rfis.data.map((r) => <li key={r.id}><Link to={`/rfis/${r.id}`} className="flex flex-wrap items-center gap-3 px-5 py-3 text-sm hover:bg-muted"><MessageSquareText className="size-4 text-ink-soft" aria-hidden /><span className="flex-1"><span className="font-mono text-xs text-ink-soft">{r.number}</span> <span className="font-medium">{r.subject}</span></span><RfiBadge status={r.status} /></Link></li>)}</ul></Card>}
          <Card><CardHeader title="Comments" /><div className="p-5"><Comments type="SUBMITTAL" id={s.id} canComment={can('comment.create')} /></div></Card>
        </div>
        {dialog === 'edit' && <SubmittalForm submittal={s} onClose={() => setDialog(null)} />}
        {dialog === 'decide' && <OfficialDecisionDialog submittal={s} onClose={() => setDialog(null)} />}
      </>
    }}</Loaded></Page>
  )
}
