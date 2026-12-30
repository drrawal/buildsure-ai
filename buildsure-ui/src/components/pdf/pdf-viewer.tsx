import { ChevronLeft, ChevronRight, Files, Hand, Maximize, MoveHorizontal, Search, TextSelect, ZoomIn, ZoomOut } from 'lucide-react'
import { TextLayer, type PageViewport, type PDFDocumentProxy, type PDFPageProxy } from 'pdfjs-dist'
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type FormEvent, type PointerEvent, type ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/field'
import { Tooltip } from '@/components/ui/overlay'
import { ErrorState, LoadingRows, Skeleton } from '@/components/ui/page'
import { cn } from '@/utils/cn'
import { boxToScreen, type Box } from './geometry'
import { usePdf } from './use-pdf'

export interface Highlight {
  id: string
  page: number
  box: Box
  label: string
  tone?: 'info' | 'success' | 'danger' | 'warning'
}

interface Props {
  documentId: string
  revisionId: string
  page: number
  onPage: (page: number) => void
  highlights?: Highlight[]
  activeId?: string | null
  onHighlight?: (id: string) => void
  /** A strip of small pages, open or closed at the start. */
  thumbnails?: 'open' | 'closed'
  /** For small panes: fewer controls, and the page opens large enough to read the evidence. */
  compact?: boolean
  /** Opens with the whole sheet in view and room for a toolbar under it, for drawings. */
  sheet?: boolean
  /** Pixels at the right that a floating panel hides. The page can be scrolled out from under it. */
  covered?: number
  /** Shows the page light on dark, for long sessions with drawings. */
  night?: boolean
  /** Drawn on top of the page, such as markups. */
  layer?: (viewport: PageViewport) => ReactNode
}

const stroke = { info: 'var(--color-blue-600)', success: 'var(--color-green-600)', danger: 'var(--color-red-600)', warning: 'var(--color-amber-600)' }

/** Pixels per PDF point at which small schedule text is easy to read. */
export const READABLE = 1.25

export function PdfViewer(props: Props) {
  const { pdf, error } = usePdf(props.documentId, props.revisionId)
  if (error) return <ErrorState error={error} />
  if (!pdf) return <LoadingRows rows={8} />
  return <Viewer {...props} pdf={pdf} />
}

function Viewer({ pdf, page, onPage, highlights = [], activeId, onHighlight, thumbnails, compact, sheet, covered = 0, night, layer }: Props & { pdf: PDFDocumentProxy }) {
  const scroller = useRef<HTMLDivElement>(null)
  const [{ width, height }, setSize] = useState({ width: 0, height: 0 })
  const [chosenZoom, setZoom] = useState<number | null>(null) // 1 fits the page width
  const [pageSize, setPageSize] = useState<{ width: number; height: number } | null>(null)
  const [strip, setStrip] = useState(thumbnails === 'open')
  const anchor = useRef<{ x: number; y: number; left: number; top: number } | null>(null)
  const [pan, setPan] = useState(false)
  const [query, setQuery] = useState('')
  const [found, setFound] = useState<{ text: string; pages: number[] } | null>(null)
  const current = Math.min(Math.max(1, page), pdf.numPages)
  const measured = compact || sheet
  const startZoom = () => {
    if (!pageSize || width <= 32) return 1
    if (sheet) return Math.min(1, Math.max(0.2, ((height - 96) * pageSize.width) / (pageSize.height * (width - 32))))
    return compact ? Math.min(5, Math.max(1, (READABLE * pageSize.width) / (width - 32))) : 1
  }
  const zoom = chosenZoom ?? startZoom()

  /** Zooms around a point of the window, or the middle of the view, so that part stays where it is. */
  const zoomBy = (factor: number, at?: { x: number; y: number }) => {
    const page = scroller.current?.firstElementChild?.getBoundingClientRect()
    const view = scroller.current?.getBoundingClientRect()
    const next = Math.min(5, Math.max(Math.min(0.5, zoom), zoom * factor))
    if (!page || !view || next === zoom) return
    const [left, top] = [at?.x ?? view.x + view.width / 2, at?.y ?? view.y + view.height / 2]
    anchor.current = { x: (left - page.x) / page.width, y: (top - page.y) / page.height, left, top }
    setZoom(next)
  }
  useLayoutEffect(() => {
    const page = scroller.current?.firstElementChild?.getBoundingClientRect()
    if (page && anchor.current) scroller.current?.scrollBy(page.x + anchor.current.x * page.width - anchor.current.left, page.y + anchor.current.y * page.height - anchor.current.top)
    anchor.current = null
  }, [zoom])
  useEffect(() => {
    const element = scroller.current
    if (!element) return
    // Ctrl and the wheel, or a pinch on a touchpad. The browser would otherwise zoom the whole app.
    const wheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return
      e.preventDefault()
      zoomBy(Math.exp(-Math.max(-60, Math.min(60, e.deltaY)) / 250), { x: e.clientX, y: e.clientY })
    }
    element.addEventListener('wheel', wheel, { passive: false })
    return () => element.removeEventListener('wheel', wheel)
  })

  useEffect(() => {
    if (!measured) return
    let live = true
    pdf.getPage(current).then((p) => live && setPageSize(p.getViewport({ scale: 1 })), () => undefined)
    return () => { live = false }
  }, [measured, pdf, current])

  useEffect(() => {
    const element = scroller.current
    if (!element) return
    const observer = new ResizeObserver(() => setSize({ width: element.clientWidth, height: element.clientHeight }))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  const search = async (event: FormEvent) => {
    event.preventDefault()
    const text = query.trim().toLowerCase()
    if (!text) return setFound(null)
    if (found?.text === text && found.pages.length) {
      return onPage(found.pages.find((p) => p > current) ?? found.pages[0] ?? current)
    }
    const pages: number[] = []
    for (let n = 1; n <= pdf.numPages; n++) {
      const content = await (await pdf.getPage(n)).getTextContent()
      if (content.items.map((i) => ('str' in i ? i.str : '')).join(' ').toLowerCase().includes(text)) pages.push(n)
    }
    setFound({ text, pages })
    const next = pages.find((p) => p >= current) ?? pages[0]
    if (next) onPage(next)
  }

  const drag = (event: PointerEvent<HTMLDivElement>) => {
    const element = scroller.current
    if (!pan || !element || event.button !== 0) return
    const start = { x: event.clientX, y: event.clientY, left: element.scrollLeft, top: element.scrollTop }
    const move = (e: globalThis.PointerEvent) => element.scrollTo(start.left - e.clientX + start.x, start.top - e.clientY + start.y)
    const stop = () => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', stop)
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', stop)
  }

  return (
    <div className="flex h-full min-h-0">
      {thumbnails && strip && (
        <nav aria-label="Pages" className="hidden w-32 shrink-0 space-y-3 overflow-y-auto border-r bg-surface p-3 md:block">
          {Array.from({ length: pdf.numPages }, (_, i) => (
            <Thumbnail key={i} pdf={pdf} number={i + 1} active={i + 1 === current} onClick={() => onPage(i + 1)} marks={highlights.filter((h) => h.page === i + 1).length} />
          ))}
        </nav>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex flex-wrap items-center gap-1 border-b bg-surface px-2 py-1.5" role="toolbar" aria-label="Page controls">
          {thumbnails && <Tooltip label={strip ? 'Hide small pages' : 'Show small pages'}><Button variant="ghost" size="icon-sm" className="max-md:hidden" aria-label="Small pages" aria-pressed={strip} onClick={() => setStrip(!strip)}><Files /></Button></Tooltip>}
          <Button variant="ghost" size="icon-sm" aria-label="Previous page" disabled={current <= 1} onClick={() => onPage(current - 1)}><ChevronLeft /></Button>
          <form key={current} onSubmit={(e) => { e.preventDefault(); const n = Number(new FormData(e.currentTarget).get('page')); if (n >= 1 && n <= pdf.numPages) onPage(n) }}>
            <Input name="page" aria-label="Page number" inputMode="numeric" defaultValue={current} className="h-7 w-11 px-1 text-center text-sm" />
          </form>
          <span className="px-1 text-sm text-ink-soft">of {pdf.numPages}</span>
          <Button variant="ghost" size="icon-sm" aria-label="Next page" disabled={current >= pdf.numPages} onClick={() => onPage(current + 1)}><ChevronRight /></Button>
          <span className="mx-1 h-5 w-px bg-line" />
          <Button variant="ghost" size="icon-sm" aria-label="Zoom out" disabled={zoom <= 0.5} onClick={() => zoomBy(1 / 1.25)}><ZoomOut /></Button>
          <Button variant="ghost" size="icon-sm" aria-label="Zoom in" disabled={zoom >= 5} onClick={() => zoomBy(1.25)}><ZoomIn /></Button>
          {sheet && <Tooltip label="Whole page"><Button variant="ghost" size="icon-sm" aria-label="Whole page" onClick={() => setZoom(null)}><Maximize /></Button></Tooltip>}
          <Tooltip label="Fit width"><Button variant="ghost" size="icon-sm" aria-label="Fit width" onClick={() => setZoom(1)}><MoveHorizontal /></Button></Tooltip>
          {!compact && <Tooltip label={pan ? 'Switch to text selection' : 'Switch to drag to move'}>
            <Button variant="ghost" size="icon-sm" aria-label="Drag to move" aria-pressed={pan} onClick={() => setPan(!pan)}>{pan ? <Hand /> : <TextSelect />}</Button>
          </Tooltip>}
          {!compact && <form onSubmit={(e) => void search(e)} className="ml-auto flex items-center gap-2" role="search">
            {found && <span className="text-xs text-ink-soft" role="status">{found.pages.length ? `On ${found.pages.length} page${found.pages.length > 1 ? 's' : ''}` : 'Not found'}</span>}
            <div className="relative">
              <Search className="pointer-events-none absolute top-1.5 left-2 size-4 text-ink-soft" aria-hidden />
              <Input type="search" aria-label="Search in document" placeholder="Find text" value={query} onChange={(e) => { setQuery(e.target.value); if (!e.target.value) setFound(null) }} className="h-7 w-44 pl-8 text-sm" />
            </div>
          </form>}
        </div>
        <div ref={scroller} data-pdf-area onPointerDown={drag} tabIndex={0} aria-label={`Page ${current}`} role="region" style={covered ? { paddingRight: covered + 40 } : undefined} className={cn('min-h-0 flex-1 overflow-auto bg-muted p-4', sheet && 'pb-20', pan && 'cursor-grab select-none active:cursor-grabbing')}>
          {width > 0 && (!measured || pageSize) && (
            <PageCanvas pdf={pdf} number={current} fit={width - 32} zoom={zoom} find={found?.text ?? ''} pan={pan} highlights={highlights.filter((h) => h.page === current)} activeId={activeId} onHighlight={onHighlight} night={night} layer={layer} />
          )}
        </div>
      </div>
    </div>
  )
}

function usePage(pdf: PDFDocumentProxy, number: number, enabled = true) {
  const [page, setPage] = useState<PDFPageProxy | null>(null)
  useEffect(() => {
    if (!enabled) return
    let live = true
    pdf.getPage(number).then((p) => live && setPage(p), () => undefined)
    return () => { live = false }
  }, [pdf, number, enabled])
  return page?.pageNumber === number ? page : null
}

function useCanvas(page: PDFPageProxy | null, viewport: PageViewport | null) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const canvas = ref.current
    if (!page || !viewport || !canvas) return
    const ratio = Math.min(window.devicePixelRatio || 1, 2, 8000 / Math.max(viewport.width, viewport.height))
    canvas.width = Math.floor(viewport.width * ratio)
    canvas.height = Math.floor(viewport.height * ratio)
    const task = page.render({ canvas, viewport, transform: [ratio, 0, 0, ratio, 0, 0] })
    task.promise.catch(() => undefined) // cancelled when zoom or page changes
    return () => task.cancel()
  }, [page, viewport])
  return ref
}

export interface CanvasProps {
  pdf: PDFDocumentProxy
  number: number
  fit: number
  zoom: number
  find: string
  pan: boolean
  highlights: Highlight[]
  activeId?: string | null
  onHighlight?: (id: string) => void
  night?: boolean
  layer?: (viewport: PageViewport) => ReactNode
  highlightsLabel?: string
}

export function PageCanvas({ pdf, number, fit, zoom, find, pan, highlights, activeId, onHighlight, night, layer, highlightsLabel = 'Evidence highlights' }: CanvasProps) {
  const page = usePage(pdf, number)
  const viewport = useMemo(() => page && page.getViewport({ scale: (Math.max(fit, 200) / page.getViewport({ scale: 1 }).width) * zoom }), [page, fit, zoom])
  const canvas = useCanvas(page, viewport)
  const text = useRef<HTMLDivElement>(null)
  const active = useRef<SVGRectElement>(null)

  useEffect(() => {
    const container = text.current
    if (!page || !viewport || !container) return
    container.replaceChildren()
    const layer = new TextLayer({ textContentSource: page.streamTextContent(), container, viewport })
    layer.render().then(() => {
      if (find) for (const span of layer.textDivs) span.classList.toggle('found', !!span.textContent && span.textContent.toLowerCase().includes(find))
    }, () => undefined)
    return () => layer.cancel()
  }, [page, viewport, find])

  useEffect(() => {
    // Moves only the viewer, never the page around it.
    const area = active.current?.closest('[data-pdf-area]')
    if (!active.current || !area) return
    const [box, view] = [active.current.getBoundingClientRect(), area.getBoundingClientRect()]
    // Sideways only as far as needed, so the row labels on the left stay visible.
    const left = box.x - view.x + area.scrollLeft
    const needed = Math.max(0, left + box.width + 48 - view.width)
    area.scrollBy(Math.min(needed, left) - area.scrollLeft, box.y + box.height / 2 - view.y - view.height / 2)
  }, [activeId, viewport])

  if (!viewport) return <Skeleton className="mx-auto h-[70vh] w-full" />
  const ordered = [...highlights].sort((a, b) => Number(a.id === activeId) - Number(b.id === activeId))
  return (
    <div className="relative mx-auto bg-white shadow-lg" style={{ width: viewport.width, height: viewport.height, ['--total-scale-factor' as string]: viewport.scale }}>
      <canvas ref={canvas} className={cn('block size-full', night && 'hue-rotate-180 invert')} role="img" aria-label={`Image of page ${number}`} />
      <div ref={text} className={cn('textLayer', pan && 'pointer-events-none')} />
      <svg className="pointer-events-none absolute inset-0 z-10 size-full" aria-label={highlightsLabel} role="group">
        {ordered.map((h) => {
          const box = boxToScreen(h.box, viewport)
          const on = h.id === activeId
          return (
            <rect
              key={h.id}
              ref={on ? active : undefined}
              data-highlight={h.id}
              data-active={on || undefined}
              x={box.x - 3} y={box.y - 3} width={box.width + 6} height={box.height + 6} rx={3}
              fill={stroke[h.tone ?? 'info']} fillOpacity={on ? 0.22 : 0.08}
              stroke={stroke[h.tone ?? 'info']} strokeWidth={on ? 2.5 : 1}
              className={cn(onHighlight && !pan && 'pointer-events-auto cursor-pointer')}
              {...(onHighlight ? {
                role: 'button', tabIndex: 0, 'aria-label': h.label, 'aria-pressed': on,
                onClick: () => onHighlight(h.id),
                onKeyDown: (e: React.KeyboardEvent) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onHighlight(h.id) } },
              } : {})}
            >
              <title>{h.label}</title>
            </rect>
          )
        })}
      </svg>
      {layer?.(viewport)}
    </div>
  )
}

function Thumbnail({ pdf, number, active, onClick, marks }: { pdf: PDFDocumentProxy; number: number; active: boolean; onClick: () => void; marks: number }) {
  const button = useRef<HTMLButtonElement>(null)
  const [visible, setVisible] = useState(false)
  useEffect(() => {
    if (!button.current) return
    // Only pages scrolled into view are drawn, so long documents open quickly.
    const observer = new IntersectionObserver(([entry]) => entry?.isIntersecting && setVisible(true), { rootMargin: '200px' })
    observer.observe(button.current)
    return () => observer.disconnect()
  }, [])
  const page = usePage(pdf, number, visible)
  const viewport = useMemo(() => page && page.getViewport({ scale: 96 / page.getViewport({ scale: 1 }).width }), [page])
  const canvas = useCanvas(page, viewport)
  return (
    <button ref={button} type="button" onClick={onClick} aria-current={active ? 'page' : undefined} className="block w-full text-center text-xs text-ink-soft">
      <span className={cn('block overflow-hidden rounded border-2 bg-white', active ? 'border-primary' : 'border-line')} style={{ minHeight: 60 }}>
        {viewport && <canvas ref={canvas} className="block w-full" />}
      </span>
      <span className={cn('mt-1 block', active && 'font-medium text-ink')}><span className="sr-only">Page </span>{number}{marks > 0 && <span className="font-normal text-ink-soft">, {marks} values</span>}</span>
    </button>
  )
}
