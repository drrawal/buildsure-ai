import type { ReactNode } from 'react'
import { Dialog } from '@/components/ui/overlay'
import type { Box } from './geometry'
import { PdfViewer, type Highlight } from './pdf-viewer'

interface Props {
  title: string
  description?: ReactNode
  onClose: () => void
  documentId: string
  revisionId: string
  page: number
  /** Empty for scanned pages, where only the page is known. */
  box?: number[] | null
  tone?: Highlight['tone']
  footer?: ReactNode
  children: ReactNode
}

/** One record beside the place in the document that it comes from. */
export function SourceDrawer({ title, description, onClose, documentId, revisionId, page, box, tone, footer, children }: Props) {
  const highlights: Highlight[] = box ? [{ id: 'source', page, box: box as unknown as Box, label: title, tone }] : []
  return (
    <Dialog open kind="drawer" title={title} description={description} onClose={onClose} footer={footer}>
      <div className="space-y-5">
        {children}
        <div className="h-[46vh] min-h-72 overflow-hidden rounded-lg border">
          <PdfViewer key={`${revisionId}-${page}`} compact documentId={documentId} revisionId={revisionId} page={page} onPage={() => undefined} highlights={highlights} activeId="source" />
        </div>
      </div>
    </Dialog>
  )
}
