import type { PageViewport } from 'pdfjs-dist'
import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import { boxToScreen, cloudPath, pointToScreen, screenToPoint, type Box } from '@/components/pdf/geometry'
import type { Markup } from '@/types'
import { cn } from '@/utils/cn'

export type MarkKind = Markup['kind']
export interface DraftMark { kind: MarkKind; page: number; points: Box }

const colour = (m: Pick<Markup, 'severity' | 'resolved_at'>) => (m.resolved_at ? 'var(--color-green-700)' : m.severity === 'MUST_RESOLVE' ? 'var(--color-red-600)' : 'var(--color-amber-700)')

function Shape({ kind, points, viewport, color, body = '', active }: { kind: MarkKind; points: Box; viewport: PageViewport; color: string; body?: string; active?: boolean }) {
  const line = { stroke: color, strokeWidth: active ? 3.5 : 2, fill: 'none' }
  if (kind === 'ARROW') {
    const [from, to] = [pointToScreen(points[0], points[1], viewport), pointToScreen(points[2], points[3], viewport)]
    const angle = Math.atan2(to.y - from.y, to.x - from.x)
    const wing = (turn: number) => `${to.x - 13 * Math.cos(angle + turn)},${to.y - 13 * Math.sin(angle + turn)}`
    return <><line x1={from.x} y1={from.y} x2={to.x} y2={to.y} stroke="transparent" strokeWidth={14} /><line x1={from.x} y1={from.y} x2={to.x} y2={to.y} {...line} /><polygon points={`${to.x},${to.y} ${wing(0.42)} ${wing(-0.42)}`} fill={color} /></>
  }
  const box = boxToScreen(points, viewport)
  if (kind === 'CLOUD') return <path d={cloudPath(box)} {...line} fill={color} fillOpacity={active ? 0.1 : 0.03} />
  if (kind === 'HIGHLIGHT') return <rect {...box} fill={color} fillOpacity={0.25} stroke={color} strokeWidth={active ? 3 : 0} />
  // Grows with its text up to three lines, so a note is not cut off when the page is small.
  if (kind === 'TEXT') return (
    <foreignObject {...box} width={Math.max(box.width, 110)} className="overflow-visible">
      <div className="rounded p-1.5 leading-snug text-white select-none" style={{ fontSize: Math.min(28, Math.max(9, 9 * viewport.scale)), minHeight: box.height, background: color, outline: active ? '3px solid var(--color-blue-600)' : undefined }}><span className="line-clamp-3">{body}</span></div>
    </foreignObject>
  )
  return <rect {...box} rx={2} {...line} fill={color} fillOpacity={active ? 0.1 : 0.03} />
}

interface Props {
  viewport: PageViewport
  page: number
  marks: Markup[]
  activeId: string | null
  tool: MarkKind | null
  draft: DraftMark | null
  covered?: number
  onSelect: (id: string) => void
  onDraw: (draft: DraftMark) => void
}

/** The marks on one page. While a tool is chosen, dragging draws a new one. */
export function MarkLayer({ viewport, page, marks, activeId, tool, draft, covered = 0, onSelect, onDraw }: Props) {
  const [drag, setDrag] = useState<Box | null>(null)
  const layer = useRef<SVGSVGElement>(null)
  const here = marks.some((m) => m.id === activeId)
  useEffect(() => {
    const [mark, area] = [layer.current?.querySelector('[data-active-mark]'), layer.current?.closest('[data-pdf-area]')]
    if (!here || !mark || !area) return
    const [box, view] = [mark.getBoundingClientRect(), area.getBoundingClientRect()]
    if (box.left < view.left || box.right > view.right - covered || box.top < view.top || box.bottom > view.bottom - 72) area.scrollBy(box.x + box.width / 2 - view.x - (view.width - covered) / 2, box.y + box.height / 2 - view.y - view.height / 2)
  }, [activeId, here, covered])
  const place = (e: PointerEvent<SVGSVGElement>) => {
    const area = e.currentTarget.getBoundingClientRect()
    return screenToPoint(e.clientX - area.x, e.clientY - area.y, viewport)
  }
  // Text needs room to be read, also after a plain click.
  const finish = (kind: MarkKind, [x0, y0, x1, y1]: Box) => {
    const small = Math.hypot(x1 - x0, y1 - y0) < 6
    if (small && kind !== 'TEXT') return
    onDraw({ kind, page, points: small ? [x0, y0, x0 + 180, y0 + 40] : [x0, y0, x1, y1] })
  }
  const drawing = tool ? {
    onPointerDown: (e: PointerEvent<SVGSVGElement>) => { if (e.button !== 0) return; e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId); const [x, y] = place(e); setDrag([x, y, x, y]) },
    onPointerMove: (e: PointerEvent<SVGSVGElement>) => { if (drag) { const [x, y] = place(e); setDrag([drag[0], drag[1], x, y]) } },
    onPointerUp: () => { if (drag) finish(tool, drag); setDrag(null) },
    onPointerCancel: () => setDrag(null),
    // Without a mouse: Enter puts the mark in the middle of the page.
    tabIndex: 0,
    onKeyDown: (e: KeyboardEvent<SVGSVGElement>) => {
      if (e.key !== 'Enter' || e.target !== e.currentTarget) return
      e.preventDefault()
      const [a, b] = [screenToPoint(viewport.width * 0.4, viewport.height * 0.45, viewport), screenToPoint(viewport.width * 0.6, viewport.height * 0.55, viewport)]
      finish(tool, [a[0], a[1], b[0], b[1]])
    },
  } : {}
  const preview = drag && tool ? { kind: tool, points: drag } : draft?.page === page ? draft : null
  return (
    <svg ref={layer} role="group" aria-label={tool ? 'Drag to draw, or press Enter to place the mark in the middle' : 'Marks on the page'} className={cn('absolute inset-0 z-20 size-full', tool ? 'cursor-crosshair touch-none' : 'pointer-events-none')} {...drawing}>
      {marks.map((m) => {
        const points = m.points as unknown as Box
        const at = m.kind === 'ARROW' ? pointToScreen(points[0], points[1], viewport) : boxToScreen(points, viewport)
        const active = m.id === activeId
        return (
          <g key={m.id} opacity={m.resolved_at && !active ? 0.55 : 1} className={cn(!tool && 'pointer-events-auto cursor-pointer')} role="button" tabIndex={tool ? -1 : 0} aria-pressed={active} aria-label={`Mark A${m.number}: ${m.body}`} data-active-mark={active || undefined}
            onClick={() => { if (!tool) onSelect(m.id) }} onKeyDown={(e) => { if (!tool && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); onSelect(m.id) } }}>
            <Shape kind={m.kind} points={points} viewport={viewport} color={colour(m)} body={m.body} active={active} />
            <text x={at.x} y={at.y - 9} fill={colour(m)} stroke="#fff" strokeWidth={4} paintOrder="stroke" className="text-sm font-bold">A{m.number}</text>
          </g>
        )
      })}
      {preview && <g className="pointer-events-none" strokeDasharray="6 4"><Shape kind={preview.kind} points={preview.points} viewport={viewport} color="var(--color-blue-600)" /></g>}
    </svg>
  )
}
