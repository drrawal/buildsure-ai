import { useState } from 'react'
import type { PageViewport } from 'pdfjs-dist'
import { boxToScreen, screenToPoint, type Box } from '@/components/pdf/geometry'
import { PdfViewer } from '@/components/pdf/pdf-viewer'
import { Button } from '@/components/ui/button'
import { Field, Input, Select } from '@/components/ui/field'
import { Dialog } from '@/components/ui/overlay'
import { api, unwrap, useAction } from '@/services/api'
import type { Takeoff } from '@/types'

const HALF = 12 // points: the mark is a third of an inch wide on the sheet

function Target({ viewport, box, onPlace }: { viewport: PageViewport; box: Box | null; onPlace: (box: Box) => void }) {
  const place = (x: number, y: number) => {
    const [px, py] = screenToPoint(x, y, viewport)
    const [, , width = 0, height = 0] = viewport.viewBox
    const [cx, cy] = [Math.min(Math.max(px, HALF), width - HALF), Math.min(Math.max(py, HALF), height - HALF)]
    onPlace([cx - HALF, cy - HALF, cx + HALF, cy + HALF])
  }
  const shown = box && boxToScreen(box, viewport)
  return (
    <button type="button" aria-label="Mark the unit on the sheet. Enter marks the middle." className="absolute inset-0 z-20 cursor-crosshair"
      onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); if (e.detail) place(e.clientX - r.x, e.clientY - r.y); else place(r.width / 2, r.height / 2) }}>
      {shown && <span className="absolute border-2 border-green-600 bg-green-600/20" style={{ left: shown.x, top: shown.y, width: shown.width, height: shown.height }} />}
    </button>
  )
}

/** For a unit the software did not find: a person marks it, and it is accepted under their name. */
export function AddUnit({ takeoff, onClose }: { takeoff: Takeoff; onClose: () => void }) {
  const runs = takeoff.runs.filter((r) => r.status === 'DONE' && r.is_latest)
  const [runId, setRun] = useState(runs[0]?.id ?? '')
  const run = runs.find((r) => r.id === runId)
  const [page, setPage] = useState(run?.sheets.find((s) => s.kind === 'PLAN')?.page ?? 1)
  const [mark, setMark] = useState<{ page: number; box: Box } | null>(null)
  const [form, setForm] = useState({ symbol_class: takeoff.classes[0]?.key ?? '', tag: '', level: '', room: '', note: '' })
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value })
  const save = useAction(() => unwrap(api.POST('/api/v1/takeoff/items', { body: { ...form, revision_id: run?.revision_id ?? '', page_number: mark?.page ?? page, bbox: [...(mark?.box ?? [])] } })), { success: (i) => `${i.count_id} added`, onSuccess: onClose })
  if (!run) return null
  return (
    <Dialog open kind="drawer" title="Add a missed unit" description="Click the unit on the sheet. It is accepted under your name." onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button disabled={!mark} busy={save.isPending} onClick={() => save.mutate(undefined)}>Add unit</Button></>}>
      <div className="space-y-4">
        {runs.length > 1 && <Field label="Drawing">{(f) => <Select {...f} value={runId} onChange={(e) => { setRun(e.target.value); setMark(null); setPage(1) }}>{runs.map((r) => <option key={r.id} value={r.id}>{r.document_title}</option>)}</Select>}</Field>}
        <div className="h-[46vh] min-h-72 overflow-hidden rounded-lg border">
          <PdfViewer key={run.revision_id} compact documentId={run.document_id} revisionId={run.revision_id} page={page} onPage={setPage} layer={(viewport) => <Target viewport={viewport} box={mark?.page === page ? mark.box : null} onPlace={(box) => setMark({ page, box })} />} />
        </div>
        <p className="text-sm text-ink-soft" role="status">{mark ? `Marked on page ${mark.page}.` : 'Not marked yet.'}</p>
        <div className="grid grid-cols-2 gap-4">
          <Field label="Equipment" required>{(f) => <Select {...f} value={form.symbol_class} onChange={set('symbol_class')}>{takeoff.classes.map((c) => <option key={c.key} value={c.key}>{c.title}</option>)}</Select>}</Field>
          <Field label="Tag">{(f) => <Input {...f} maxLength={80} value={form.tag} onChange={set('tag')} />}</Field>
          <Field label="Level" hint="Empty: taken from the sheet">{(f) => <Input {...f} maxLength={60} value={form.level} onChange={set('level')} />}</Field>
          <Field label="Room">{(f) => <Input {...f} maxLength={60} value={form.room} onChange={set('room')} />}</Field>
        </div>
        <Field label="Note">{(f) => <Input {...f} maxLength={500} value={form.note} onChange={set('note')} />}</Field>
      </div>
    </Dialog>
  )
}
