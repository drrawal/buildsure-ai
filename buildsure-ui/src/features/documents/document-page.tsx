import { ChevronLeft, ChevronRight, Download, Info, ListChecks, MessageSquare, PencilRuler, Pin, PinOff } from 'lucide-react'
import { Tabs as TabsPrimitive } from 'radix-ui'
import { useMemo, useState, useSyncExternalStore } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { toast } from 'sonner'
import { Comments } from '@/components/evidence/comments'
import { ValueCard } from '@/components/evidence/value-card'
import { PdfViewer, type Highlight } from '@/components/pdf/pdf-viewer'
import { Button } from '@/components/ui/button'
import { Checkbox, Input, Select } from '@/components/ui/field'
import { Dialog, Tooltip } from '@/components/ui/overlay'
import { Breadcrumbs, Details, Empty, ErrorState, LoadingRows, Notice, TabPanel, Tabs } from '@/components/ui/page'
import { isBusy, ProcessingBadge } from '@/components/ui/status'
import { useCan } from '@/hooks/session'
import { useUi } from '@/stores/ui'
import { api, loadError, download, filePath, LIVE, LIVE_LARGE, unwrap, useAction, useApi } from '@/services/api'
import type { DocDetail, Extraction, Value } from '@/types'
import { cn } from '@/utils/cn'
import { fileSize, formatDateTime, hasWords, plural, words } from '@/utils/format'
import { categories } from './categories'
import { MarkPanel, MarkToolbar, PanelHead, showsMark, type MarkFilter } from './markup-panel'
import { MarkLayer, type DraftMark, type MarkKind } from './markup-shapes'
import { ReadingSteps } from './reading-steps'

export const toneOf = (v: Value): Highlight['tone'] => (v.verification === 'DISAGREEMENT' ? 'danger' : ['VERIFIED', 'HUMAN_CHECKED'].includes(v.verification) ? 'info' : 'warning')
export const toHighlight = (v: Value): Highlight => ({
  id: v.id, page: v.source.page_number, box: v.bbox as unknown as Highlight['box'], tone: toneOf(v), label: `${v.equipment_tag ?? ''} ${v.property_label}: ${v.display}`.trim(),
})

function PagesDialog({ doc, extraction, onClose }: { doc: DocDetail; extraction: Extraction; onClose: () => void }) {
  const [excluded, setExcluded] = useState(extraction.pages.filter((p) => !p.included).map((p) => p.number))
  const save = useAction(() => unwrap(api.PUT('/api/v1/documents/{document_id}/pages', { params: { path: { document_id: doc.id } }, body: { revision_id: extraction.revision.id, excluded } })), { success: 'Pages saved. The document is being processed again.', onSuccess: onClose })
  return (
    <Dialog open onClose={onClose} title="Pages used for extraction" description="Leave out pages that do not describe this project’s equipment, such as pages for other models." footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button busy={save.isPending} onClick={() => save.mutate(undefined)}>Save and process again</Button></>}>
      <div className="grid gap-2 sm:grid-cols-2">{extraction.pages.map((p) => {
        const count = extraction.values.filter((v) => v.source.page_number === p.number).length
        return <Checkbox key={p.number} label={`Page ${p.number}`} hint={`${plural(count, 'value')}${p.text_source === 'OCR' ? ', scanned' : p.text_source === 'NONE' ? ', no readable text' : ''}`} checked={!excluded.includes(p.number)} onChange={(e) => setExcluded(e.target.checked ? excluded.filter((n) => n !== p.number) : [...excluded, p.number])} />
      })}</div>
    </Dialog>
  )
}

const large = '(min-width: 1024px)'
const useWide = () => useSyncExternalStore((changed) => { const media = matchMedia(large); media.addEventListener('change', changed); return () => media.removeEventListener('change', changed) }, () => matchMedia(large).matches)

export function DocumentPage() {
  const { documentId = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const [tool, setTool] = useState<MarkKind | null>(null)
  const [draft, setDraft] = useState<DraftMark | null>(null)
  // Waits while someone is drawing, so a new revision never replaces the page under an unsaved annotation.
  const document = useApi('/api/v1/documents/{document_id}', { params: { path: { document_id: documentId } } }, { refetchInterval: tool || draft ? false : LIVE })
  const revisionId = params.get('revision') ?? document.data?.latest.id
  const extraction = useApi('/api/v1/documents/{document_id}/extraction', { params: { path: { document_id: documentId }, query: { revision_id: revisionId } } }, {
    enabled: !!revisionId, refetchInterval: (q) => (q.state.data && isBusy(q.state.data.revision.status) ? 1500 : LIVE_LARGE),
  })
  const can = useCan(document.data?.project_id)
  const { panelPinned: pinned, togglePin } = useUi()
  const wide = useWide()
  const [panel, setPanel] = useState(true)
  const [search, setSearch] = useState('')
  const [unsure, setUnsure] = useState(params.has('check'))
  const [pagesOpen, setPagesOpen] = useState(false)
  const markId = params.get('mark')
  const [chosenTab, setTab] = useState(markId ? 'marks' : params.has('check') ? 'values' : '')
  // A drawing opens with its annotations, other documents with the values read from them.
  const tab = chosenTab || (document.data?.category === 'DRAWING' ? 'marks' : 'values')
  const [night, setNight] = useState(false)
  const [marksShown, setMarksShown] = useState(true)
  const [markFilter, setMarkFilter] = useState<MarkFilter>('ALL')
  const marks = useApi('/api/v1/markups', { params: { query: { revision_id: revisionId } } }, { enabled: !!revisionId })

  const values = useMemo(() => extraction.data?.values.filter((v) => v.property !== 'DOCUMENT_HEADING') ?? [], [extraction.data])
  const activeId = params.get('value')
  const active = values.find((v) => v.id === activeId)
  const page = Number(params.get('page')) || active?.source.page_number || marks.data?.find((m) => m.id === markId)?.page_number || 1
  const update = (next: Record<string, string | null>) => setParams((old) => {
    const merged = new URLSearchParams(old)
    for (const [k, v] of Object.entries(next)) if (v === null) merged.delete(k); else merged.set(k, v)
    return merged
  }, { replace: true })
  const select = (id: string) => { const v = values.find((x) => x.id === id); if (v) update({ value: id, page: String(v.source.page_number) }) }

  const failure = loadError(document)
  if (failure) return <ErrorState error={failure} />
  if (!document.data || !revisionId) return <LoadingRows />
  const doc = document.data
  const revision = doc.revisions.find((r) => r.id === revisionId) ?? doc.latest
  const shown = values.filter((v) => (!unsure || ['DISAGREEMENT', 'UNVERIFIED', 'TEXT_ONLY'].includes(v.verification)) && hasWords(`${v.equipment_tag ?? ''} ${v.property_label} ${v.display}`, search))
  const tags = [...new Set(shown.map((v) => v.equipment_tag))]
  const run = extraction.data?.run
  const canDraw = can('comment.create') && !doc.purged
  const openMarks = marks.data?.filter((m) => !m.resolved_at).length ?? 0
  const showMarks = () => { setTab('marks'); setPanel(true) }
  const outline = extraction.data?.values.filter((v) => v.property === 'DOCUMENT_HEADING') ?? []

  const drawing = doc.category === 'DRAWING'
  const detail = extraction.data?.revision
  const blocking = !!detail && (detail.status === 'FAILED' || isBusy(detail.status))
  const valueCount = values.filter((v) => v.property !== 'EQUIPMENT_TAG').length
  const choose = (next: MarkKind | null) => { setTool(next); if (next) { setDraft(null); setMarksShown(true) } }
  // A floating panel steps aside while something is drawn, so no part of the sheet is out of reach.
  const open = panel && (pinned || !tool)
  const covered = wide && open && !pinned ? 352 : 0
  const pin = <Tooltip label={pinned ? 'Let the panel float over the page' : 'Keep the panel beside the page'}><Button variant="ghost" size="icon-sm" className="max-lg:hidden" aria-label="Pin the panel" aria-pressed={pinned} onClick={togglePin}>{pinned ? <Pin className="fill-current" /> : <PinOff />}</Button></Tooltip>
  const sections = [
    { value: 'marks', label: 'Annotations', icon: PencilRuler, count: openMarks }, { value: 'values', label: 'Values', icon: ListChecks, count: 0 },
    { value: 'about', label: 'Properties', icon: Info, count: 0 }, { value: 'comments', label: 'Comments', icon: MessageSquare, count: 0 },
  ]

  return (
    <div className="flex h-full flex-col">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b bg-surface px-4 py-2">
        <div className="min-w-0 flex-1 basis-full sm:basis-0">
          <Breadcrumbs items={[{ label: doc.project_name, to: `/projects/${doc.project_id}` }, { label: 'Documents', to: `/projects/${doc.project_id}/documents` }]} />
          <h1 className="truncate text-base font-semibold">{doc.title}</h1>
        </div>
        <Select aria-label="Revision" className="w-auto" value={revision.id} onChange={(e) => { setDraft(null); update({ revision: e.target.value, value: null, page: null, mark: null }) }}>{doc.revisions.map((r, i) => <option key={r.id} value={r.id}>Revision {r.label}{i === 0 ? ' (latest)' : ''}</option>)}</Select>
        <ProcessingBadge status={detail?.status ?? revision.status} />
        <Button variant="secondary" disabled={doc.purged} onClick={() => void download(filePath(doc.id, revision.id, true), revision.filename).catch((e: Error) => toast.error(e.message))}><Download />Download</Button>
      </header>
      {revision.id !== doc.latest.id && <Notice tone="warning" actions={<Button asChild variant="link"><Link to={`/revisions?document=${doc.id}`}>Compare revisions</Link></Button>}>You are viewing revision {revision.label}. Revision {doc.latest.label} is newer.</Notice>}
      {blocking && detail.status_detail && <Notice tone={detail.status === 'FAILED' ? 'danger' : 'info'}>{detail.status_detail}</Notice>}
      <Tabs value={tab} onValueChange={setTab} orientation={wide ? 'vertical' : 'horizontal'} className="relative flex min-h-0 flex-1 flex-col lg:flex-row">
        <div className="relative h-[70vh] min-w-0 shrink-0 lg:h-auto lg:flex-1 lg:shrink">
          {doc.purged ? <Empty title="This document’s content was permanently deleted">The record that it existed is kept.</Empty> : <PdfViewer key={revision.id} documentId={doc.id} revisionId={revision.id} page={page} onPage={(n) => update({ page: String(n), value: null })} thumbnails={drawing ? 'closed' : 'open'} sheet={drawing} covered={covered} night={night} highlights={tab === 'marks' ? [] : values.map(toHighlight)} activeId={activeId} onHighlight={select}
            layer={(viewport) => marksShown && <MarkLayer viewport={viewport} page={page} marks={marks.data?.filter((m) => m.page_number === page && showsMark(m, markFilter)) ?? []} activeId={markId} tool={tool} draft={draft} covered={covered} onDraw={(d) => { setDraft(d); setTool(null); showMarks() }} onSelect={(id) => { update({ mark: id, value: null, page: String(page) }); showMarks() }} />} />}
          {!doc.purged && <MarkToolbar tool={tool} onTool={choose} visible={marksShown} onVisible={(on) => { setMarksShown(on); if (!on) setTool(null) }} canDraw={canDraw} night={night} onNight={setNight} />}
        </div>
        <TabsPrimitive.List aria-label="Details" className="flex shrink-0 justify-around gap-1 border-y bg-surface p-1.5 lg:order-last lg:w-20 lg:flex-col lg:justify-start lg:border-y-0 lg:border-l">
          {sections.map(({ value, label, icon: Icon, count }) => (
            <TabsPrimitive.Trigger key={value} value={value} onClick={() => setPanel(true)} className={cn('relative flex flex-col items-center gap-1 rounded-lg px-1 py-2 text-[11px] font-medium text-ink-soft hover:bg-muted hover:text-ink', (open || !wide) && 'data-[state=active]:bg-primary-soft data-[state=active]:text-primary-text')}>
              <Icon className="size-5" strokeWidth={1.75} aria-hidden />{label}
              {count > 0 && <span className="absolute top-1 right-3 grid h-4 min-w-4 place-items-center rounded-full bg-primary-hover px-1 text-[10px] font-semibold text-white">{count}<span className="sr-only"> open</span></span>}
            </TabsPrimitive.Trigger>
          ))}
        </TabsPrimitive.List>
        <div className={cn('z-40 lg:min-h-0', pinned ? 'lg:relative' : 'lg:absolute lg:inset-y-0 lg:right-20')}>
          <button type="button" aria-label={open ? 'Close the side panel' : 'Open the side panel'} onClick={() => setPanel(!panel)} className="absolute top-1/2 -left-6 z-10 hidden h-14 w-6 -translate-y-1/2 place-items-center rounded-l-lg border border-r-0 bg-surface text-ink-soft shadow-md hover:text-ink lg:grid">{open ? <ChevronRight className="size-4" aria-hidden /> : <ChevronLeft className="size-4" aria-hidden />}</button>
          <aside aria-label="Document details" className={cn('bg-surface lg:h-full lg:overflow-y-auto lg:border-l', pinned ? 'lg:w-72 xl:w-88' : 'lg:w-88 lg:shadow-2xl', !open && 'lg:hidden')}>
            <TabPanel value="values"><PanelHead title="Values" count={valueCount}>{pin}</PanelHead><div className="space-y-4 p-4">
              {detail?.status_detail && !blocking && <Notice tone="warning">{detail.status_detail}</Notice>}
              {extraction.error && !extraction.data ? <ErrorState error={extraction.error} /> : !extraction.data || isBusy(extraction.data.revision.status) ? <><p role="status" className="text-sm text-ink-soft">Processing: {words(extraction.data?.revision.status ?? 'UPLOADED')}</p><LoadingRows /></> : values.length === 0 ? <Empty title="No equipment data found">{categories[doc.category]} pages were read, but nothing matched the supported rooftop unit properties.</Empty> : <>
                <Input type="search" aria-label="Filter values" placeholder="Filter values" value={search} onChange={(e) => setSearch(e.target.value)} />
                <Checkbox label="Only values that need a check" checked={unsure} onChange={(e) => setUnsure(e.target.checked)} />
                {tags.map((tag) => (
                  <section key={tag ?? 'all'} className="space-y-2"><h2 className="text-sm font-semibold">{tag ?? 'Whole document'}</h2>
                    {shown.filter((v) => v.equipment_tag === tag && v.property !== 'EQUIPMENT_TAG').map((v) => <ValueCard key={v.id} value={v} title={v.property_label} active={v.id === activeId} onSelect={() => select(v.id)} canCorrect={can('value.correct')} />)}
                  </section>
                ))}
                {!shown.length && <p className="text-sm text-ink-soft">No values match.</p>}
              </>}
            </div></TabPanel>
            <TabPanel value="marks"><MarkPanel pin={pin} onStart={() => choose('BOX')} pages={revision.page_count ?? 1} query={marks} revisionId={revision.id} canDraw={canDraw} activeId={markId} draft={draft} filter={markFilter} onFilter={setMarkFilter} onDraftDone={() => setDraft(null)} onSelect={(m) => update(m ? { mark: m.id, page: String(m.page_number), value: null } : { mark: null })} /></TabPanel>
            <TabPanel value="about"><PanelHead title="Properties">{pin}</PanelHead><div className="space-y-6 p-4">
              <Details items={[['Category', categories[doc.category]], ['Number', <span key="n" className="font-mono">{doc.number}</span>], ['Revision', revision.label], ['File', revision.filename], ['Pages', revision.page_count], ['Size', fileSize(revision.size_bytes)], ['Uploaded by', revision.uploaded_by.name], ['Uploaded', formatDateTime(revision.created_at)], ['Extraction method', run ? `${run.method}, version ${run.method_version}` : ''], ['Last processed', run ? formatDateTime(run.started_at) : '']]} />
              <ReadingSteps summary={run?.summary} />
              {outline.length > 0 && <section><h2 className="mb-2 text-sm font-semibold">Outline</h2><ul>{outline.map((h) => <li key={h.id}><button type="button" className="flex w-full justify-between gap-3 rounded px-2 py-1.5 text-left text-sm hover:bg-muted" onClick={() => update({ page: String(h.source.page_number), value: null })}><span>{h.value}</span><span className="text-ink-soft">{h.source.page_number}</span></button></li>)}</ul></section>}
              {can('document.upload') && extraction.data && extraction.data.pages.length > 1 && !doc.purged && <Button variant="secondary" disabled={isBusy(extraction.data.revision.status)} onClick={() => setPagesOpen(true)}>Choose pages to use</Button>}
            </div></TabPanel>
            <TabPanel value="comments"><PanelHead title="Comments">{pin}</PanelHead><div className="p-4"><Comments type="DOCUMENT" id={doc.id} canComment={can('comment.create') && !doc.purged} /></div></TabPanel>
          </aside>
        </div>
      </Tabs>
      {pagesOpen && extraction.data && <PagesDialog doc={doc} extraction={extraction.data} onClose={() => setPagesOpen(false)} />}
    </div>
  )
}
