import { CircleDollarSign, FileDown, Lock, MessageSquare, Pencil, PenLine, RotateCcw, Send, ShieldCheck, UserRoundPen } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { toast } from 'sonner'
import { Page } from '@/app/layouts/app-shell'
import { Button } from '@/components/ui/button'
import { Checkbox, Field, Input, Select, Textarea } from '@/components/ui/field'
import { Dialog } from '@/components/ui/overlay'
import { Badge, Card, CardHeader, Details, Loaded, Notice, PageHeader, Person } from '@/components/ui/page'
import { PriorityBadge, RfiBadge } from '@/components/ui/status'
import { daysOpen, NextStep, Steps, type Step } from '@/components/workflow'
import { useCan, useMe, useProject } from '@/hooks/session'
import { api, download, unwrap, useAction, useApi } from '@/services/api'
import type { RfiDetail } from '@/types'
import { cn } from '@/utils/cn'
import { formatDate, formatDateTime, initials } from '@/utils/format'
import { RfiForm } from './rfi-form'
import { impactText } from './stages'

function SubmitDialog({ rfi, onClose }: { rfi: RfiDetail; onClose: () => void }) {
  const [reviewed, setReviewed] = useState(!rfi.machine_drafted)
  const send = useAction(() => unwrap(api.POST('/api/v1/rfis/{rfi_id}/submit', { params: { path: { rfi_id: rfi.id } }, body: { reviewed } })), { success: `${rfi.number} submitted`, onSuccess: onClose })
  return <Dialog open onClose={onClose} title={`Submit ${rfi.number}?`} description={rfi.assignee ? `${rfi.assignee.name} will be notified. The question can no longer be edited.` : 'Nobody is assigned. The question can no longer be edited, but you can still choose who answers it.'} footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button disabled={!reviewed} busy={send.isPending} onClick={() => send.mutate(undefined)}>Submit</Button></>}>{rfi.machine_drafted && <Checkbox label="I have reviewed this draft and its references" hint="Software prepared the first version. It is submitted under your name." checked={reviewed} onChange={(e) => setReviewed(e.target.checked)} />}</Dialog>
}

function AssignDialog({ rfi, onClose }: { rfi: RfiDetail; onClose: () => void }) {
  const project = useProject(rfi.project_id)
  const [person, setPerson] = useState(rfi.assignee?.id ?? '')
  const [due, setDue] = useState(rfi.due_date ?? '')
  const save = useAction(() => unwrap(api.POST('/api/v1/rfis/{rfi_id}/assign', { params: { path: { rfi_id: rfi.id } }, body: { assignee_id: person, due_date: due || null } })), { success: 'RFI updated', onSuccess: onClose })
  return (
    <Dialog open onClose={onClose} title={`Who answers ${rfi.number}?`} description="A newly chosen person is notified. The question stays as it was sent." footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button disabled={!person} busy={save.isPending} onClick={() => save.mutate(undefined)}>Save</Button></>}>
      <div className="space-y-4">
        <Field label="Person" required>{(f) => <Select {...f} value={person} onChange={(e) => setPerson(e.target.value)}><option value="">Choose a person</option>{project.data?.members.map((m) => <option key={m.user.id} value={m.user.id}>{m.user.name}</option>)}</Select>}</Field>
        <Field label="Answer needed by">{(f) => <Input {...f} type="date" value={due} onChange={(e) => setDue(e.target.value)} />}</Field>
      </div>
    </Dialog>
  )
}

function progressSteps(r: RfiDetail): Step[] {
  const at = ['DRAFT', 'OPEN', 'ANSWERED', 'CLOSED'].indexOf(r.status)
  const answer = r.responses.filter((x) => x.official).at(-1)
  const state = (i: number): Step['state'] => (r.status === 'CLOSED' || i < at ? 'done' : i === at ? 'now' : 'todo')
  return [
    { label: 'Written', note: `${r.created_by.name}, ${formatDate(r.created_at)}`, state: state(0) },
    { label: r.status === 'OPEN' ? 'Waiting for an answer' : 'Sent', note: r.submitted_at ? `Sent ${formatDate(r.submitted_at)}` : 'Goes to the person you choose', state: state(1) },
    { label: 'Answered', note: answer && at >= 2 ? `${answer.user.name}, ${formatDate(answer.created_at)}` : 'One official answer', state: state(2) },
    { label: 'Closed', note: r.status === 'CLOSED' ? 'Kept on record' : 'When the answer is accepted', state: state(3) },
  ]
}

function Message({ name, time, tone = 'plain', tag, children }: { name: string; time: string; tone?: 'plain' | 'question' | 'answer'; tag?: React.ReactNode; children: string }) {
  return (
    <li className="flex gap-3">
      <span className="grid size-9 shrink-0 place-items-center rounded-full bg-primary-soft text-xs font-semibold text-primary-text" aria-hidden>{initials(name)}</span>
      <div className={cn('min-w-0 flex-1 rounded-xl border px-4 py-3', { plain: 'bg-surface', question: 'bg-muted/60', answer: 'border-success bg-success-soft' }[tone])}>
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm"><span className="font-medium">{name}</span><span className="text-xs text-ink-soft">{formatDateTime(time)}</span>{tag}</p>
        <p className="mt-1 break-words whitespace-pre-wrap">{children}</p>
      </div>
    </li>
  )
}

function Reply({ rfi, canAnswer }: { rfi: RfiDetail; canAnswer: boolean }) {
  const [body, setBody] = useState('')
  const [chosen, setOfficial] = useState(true)
  const official = canAnswer && chosen
  const respond = useAction(() => unwrap(api.POST('/api/v1/rfis/{rfi_id}/responses', { params: { path: { rfi_id: rfi.id } }, body: { body, official } })), { success: official ? 'Official answer recorded' : 'Message added', onSuccess: () => setBody('') })
  return (
    <form className="space-y-3 border-t p-5" onSubmit={(e) => { e.preventDefault(); if (body.trim()) respond.mutate(undefined) }}>
      {canAnswer && <div role="group" aria-label="Answer or message" className="inline-flex flex-wrap rounded-lg border p-0.5">
        {([[true, 'Official answer', ShieldCheck], [false, 'Discussion', MessageSquare]] as const).map(([on, label, Icon]) => <button key={label} type="button" aria-pressed={official === on} onClick={() => setOfficial(on)} className={cn('inline-flex h-8 items-center gap-1.5 rounded-md px-3 text-sm font-medium text-ink-soft hover:text-ink', official === on && 'bg-primary-soft text-primary-text')}><Icon className="size-4" aria-hidden />{label}</button>)}
      </div>}
      <Textarea aria-label="Response" placeholder={official ? 'Write the official answer' : 'Ask for details or add information'} required value={body} onChange={(e) => setBody(e.target.value)} className="min-h-24" />
      <div className="flex flex-wrap items-center gap-3"><Button type="submit" busy={respond.isPending} disabled={!body.trim()}><Send />{official ? 'Send answer' : 'Send message'}</Button><span className="text-xs text-ink-soft">{official ? 'Recorded under your name. The RFI becomes answered.' : 'The RFI stays open until someone gives the official answer.'}</span></div>
    </form>
  )
}

export function RfiPage() {
  const { rfiId = '' } = useParams()
  const path = { params: { path: { rfi_id: rfiId } } }
  const query = useApi('/api/v1/rfis/{rfi_id}', path)
  const can = useCan(query.data?.project_id)
  const me = useMe().data?.id
  const [dialog, setDialog] = useState<'edit' | 'submit' | 'assign' | null>(null)
  const status = useAction((next: 'OPEN' | 'CLOSED') => unwrap(api.POST('/api/v1/rfis/{rfi_id}/status', { ...path, body: { status: next } })), { success: 'RFI updated' })
  return (
    <Page><Loaded query={query}>{(r) => {
      const edit = can('rfi.edit')
      const mine = !!me && r.waiting_on?.id === me
      const live = r.status === 'OPEN' || r.status === 'ANSWERED'
      const reopen = <Button variant="secondary" busy={status.isPending} onClick={() => status.mutate('OPEN')}><RotateCcw />Reopen</Button>
      const last = r.responses.findLast((x) => x.official)
      const next = {
        DRAFT: <NextStep title="Check the question and send it" mine={mine} person={r.waiting_on} action={edit && <Button onClick={() => setDialog('submit')}><Send />Submit</Button>}>{r.assignee ? `${r.assignee.name} will be asked to answer.` : 'Nobody is chosen to answer yet. Use Edit to choose someone.'}</NextStep>,
        OPEN: r.assignee
          ? <NextStep title="Waiting for the official answer" mine={mine} person={r.waiting_on}>{mine ? 'Write your answer below.' : `Sent ${r.submitted_at ? formatDate(r.submitted_at) : ''}. The sender is notified when the answer arrives.`}</NextStep>
          : <NextStep title="Choose who answers" tone="warning" action={edit && <Button onClick={() => setDialog('assign')}><UserRoundPen />Choose a person</Button>}>This RFI was sent, but nobody is responsible for answering it.</NextStep>,
        ANSWERED: <NextStep title="Read the answer, then close the RFI" tone="warning" mine={mine} person={r.waiting_on} action={edit && <>{reopen}<Button busy={status.isPending} onClick={() => status.mutate('CLOSED')}><Lock />Close</Button></>}>Reopen it if the answer does not settle the question.</NextStep>,
        CLOSED: <NextStep title="Finished" tone="success" action={edit && reopen}>The question and its answer are kept on record.</NextStep>,
      }[r.status]
      return <>
        <PageHeader crumbs={[{ label: r.project_name, to: `/projects/${r.project_id}` }, { label: 'RFIs', to: `/projects/${r.project_id}/rfis` }, { label: r.number }]} title={r.subject} description={<span className="flex flex-wrap gap-2"><RfiBadge status={r.status} /><PriorityBadge priority={r.priority} />{r.overdue && <Badge tone="danger">Overdue</Badge>}{impactText(r) && <Badge tone="warning" icon={CircleDollarSign}>{impactText(r)}</Badge>}</span>}
          actions={<>
            {can('report.export') && <Button variant="secondary" onClick={() => void download(`/api/v1/rfis/${r.id}/export`, `${r.number}.docx`).catch((e: Error) => toast.error(e.message))}><FileDown />Word</Button>}
            {edit && r.status === 'DRAFT' && <Button variant="secondary" onClick={() => setDialog('edit')}><Pencil />Edit</Button>}
            {edit && r.status === 'OPEN' && <>{r.assignee && <Button variant="secondary" onClick={() => setDialog('assign')}><UserRoundPen />Pass to someone else</Button>}<Button variant="secondary" busy={status.isPending} onClick={() => status.mutate('CLOSED')}><Lock />Close</Button></>}
          </>} />
        <div className="space-y-6">
          <Card className="overflow-hidden"><div className="p-5"><Steps steps={progressSteps(r)} /></div>{next}</Card>
          <div className="grid gap-6 lg:grid-cols-3">
            <div className="space-y-6 lg:col-span-2">
              {r.machine_drafted && <Notice tone="ai" icon={PenLine}>{r.draft_source === 'TEMPLATE' ? 'Software prepared the first version of this RFI from project records.' : `The local model ${r.draft_source} wrote the first version of this RFI.`} {r.reviewed_by ? `Reviewed by ${r.reviewed_by.name} before it was submitted.` : 'A person must review it before it can be submitted.'}</Notice>}
              <Card><CardHeader title="Conversation" />
                <ul className="space-y-4 p-5 pt-2">
                  <Message name={r.created_by.name} time={r.submitted_at ?? r.created_at} tone="question" tag={<Badge tone="info">Question</Badge>}>{r.question}</Message>
                  {r.proposed_answer && <Message name={r.created_by.name} time={r.submitted_at ?? r.created_at} tag={<Badge>Suggested answer</Badge>}>{r.proposed_answer}</Message>}
                  {r.responses.map((x) => <Message key={x.id} name={x.user.name} time={x.created_at} tone={x.official ? 'answer' : 'plain'} tag={x.official && (x === last ? <Badge tone="success" icon={ShieldCheck}>Official answer</Badge> : <Badge>Earlier answer</Badge>)}>{x.body}</Message>)}
                </ul>
                {!r.responses.length && <p className="px-5 pb-5 text-sm text-ink-soft">{r.status === 'DRAFT' ? 'Responses can be added after the RFI is submitted.' : 'No responses yet.'}</p>}
                {live && (can('rfi.respond') || can('comment.create')) && <Reply rfi={r} canAnswer={can('rfi.respond')} />}
              </Card>
            </div>
            <div className="space-y-6">
              <Card><CardHeader title="Details" /><div className="p-5"><Details items={[['Answers', <Person key="a" user={r.assignee} />], ['Answer by', formatDate(r.due_date)], ['Time to answer', r.days_open === null ? '' : daysOpen(r.days_open)], ['Cost change', { UNKNOWN: 'Not known yet', NONE: 'No', YES: 'Yes' }[r.cost_impact]], ['Delay', r.schedule_impact === 'YES' && r.schedule_days ? `${r.schedule_days} days` : { UNKNOWN: 'Not known yet', NONE: 'No', YES: 'Yes' }[r.schedule_impact]], ['Equipment', r.equipment_tags.join(', ')], ['Created by', r.created_by.name], ['Created', formatDateTime(r.created_at)], ['Submitted', r.submitted_at ? formatDateTime(r.submitted_at) : ''], ['Finding', r.submittal_id && r.finding_id ? <Link key="f" className="text-primary-text hover:underline" to={`/submittals/${r.submittal_id}/review?finding=${r.finding_id}`}>Open finding</Link> : '']]} /></div></Card>
              <Card><CardHeader title="References" />{r.references.length ? <ul className="divide-y">{r.references.map((x) => <li key={x.id}><Link className="block px-5 py-3 text-sm hover:bg-muted" to={`/documents/${x.source.document_id}?revision=${x.source.revision_id}&page=${x.source.page_number}`}><span className="font-medium">{x.source.document_title}, rev {x.source.revision_label}, p. {x.source.page_number}</span>{x.superseded && <Badge tone="warning" className="ml-2">Superseded</Badge>}<span className="mt-0.5 block text-ink-soft">{x.excerpt}</span></Link></li>)}</ul> : <p className="p-5 text-sm text-ink-soft">No references.</p>}</Card>
              <Card><CardHeader title="Similar RFIs" />{r.similar.length ? <ul className="divide-y">{r.similar.map((x) => <li key={x.id}><Link className="flex items-center justify-between gap-3 px-5 py-3 text-sm hover:bg-muted" to={`/rfis/${x.id}`}><span><span className="font-mono text-xs">{x.number}</span> {x.subject}</span><RfiBadge status={x.status} /></Link></li>)}</ul> : <p className="p-5 text-sm text-ink-soft">No similar RFIs on this project.</p>}</Card>
            </div>
          </div>
        </div>
        {dialog === 'edit' && <RfiForm rfi={r} onClose={() => setDialog(null)} />}
        {dialog === 'submit' && <SubmitDialog rfi={r} onClose={() => setDialog(null)} />}
        {dialog === 'assign' && <AssignDialog rfi={r} onClose={() => setDialog(null)} />}
      </>
    }}</Loaded></Page>
  )
}
