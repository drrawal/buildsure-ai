import { useQueryClient } from '@tanstack/react-query'
import { FileText, UploadCloud } from 'lucide-react'
import { useRef, useState, type DragEvent } from 'react'
import { Button } from '@/components/ui/button'
import { Field, Input } from '@/components/ui/field'
import { Dialog } from '@/components/ui/overlay'
import { toast } from 'sonner'
import { uploadFile, type ApiError } from '@/services/api'
import type { Category, Doc, DocDetail } from '@/types'
import { cn } from '@/utils/cn'
import { fileSize } from '@/utils/format'

const MAX_MB = 100

/** Quick checks for faster feedback. The server repeats every check on the file's real content. */
export async function checkFile(file: File): Promise<string | undefined> {
  if (file.size > MAX_MB * 1024 * 1024) return `Larger than ${MAX_MB} MB.`
  const head = await file.slice(0, 5).text()
  return head === '%PDF-' ? undefined : 'Not a PDF. Only PDF files are supported now.'
}

/** The same fingerprint the server uses. Empty when the browser cannot compute it; the server still checks. */
export async function fingerprint(file: File): Promise<string> {
  if (!crypto.subtle) return ''
  const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer())
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('')
}

export function guessCategory(name: string): Category {
  // Correspondence about a product is not evidence of what was submitted.
  if (/\brfi\b|invoice|transmittal|clarification|purchase.?order/i.test(name.replaceAll('_', ' '))) return 'OTHER'
  if (/sched|m-?\d{3}/i.test(name)) return 'SCHEDULE'
  if (/spec|\b\d{2}[ _-]?\d{2}[ _-]?\d{2}\b/i.test(name)) return 'SPECIFICATION'
  // Contract documents state what is required, not what was submitted.
  if (/draw|dwg|sheet|contract.?doc/i.test(name)) return 'DRAWING'
  return 'PRODUCT_DATA'
}

/** Adds a new revision to one document. New documents are added on the upload page. */
export function RevisionDialog({ document, onClose }: { document: Doc; onClose: () => void }) {
  const [file, setFile] = useState<File | null>(null)
  const [label, setLabel] = useState('')
  const [progress, setProgress] = useState<number | null>(null)
  const [error, setError] = useState<{ message: string; bad?: boolean; duplicate?: boolean } | null>(null)
  const [over, setOver] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const client = useQueryClient()
  const busy = progress !== null

  const choose = async (chosen: File | undefined) => {
    if (!chosen || busy) return
    const problem = await checkFile(chosen)
    setFile(chosen)
    setError(problem ? { message: problem, bad: true } : null)
  }
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); void choose(e.dataTransfer.files[0]) }
  const send = async () => {
    if (!file) return
    const form = new FormData()
    form.set('file', file)
    form.set('project_id', document.project_id)
    form.set('category', document.category)
    form.set('revision_label', label.trim())
    form.set('document_id', document.id)
    if (error?.duplicate) form.set('allow_duplicate', 'true')
    setError(null)
    setProgress(0)
    try {
      const saved = await uploadFile<DocDetail>('/api/v1/documents', form, setProgress)
      toast.success(`Revision ${saved.latest.label} uploaded. Its pages are being read.`)
      onClose()
    } catch (e) {
      const failure = e as ApiError
      setError({ message: failure.message, duplicate: failure.code === 'duplicate_file' })
    } finally {
      setProgress(null)
      void client.invalidateQueries()
    }
  }
  return (
    <Dialog open onClose={onClose} title={`New revision of ${document.title}`} description="Earlier revisions and their reviews are kept."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button busy={busy} disabled={!file || error?.bad} onClick={() => void send()}>{error?.duplicate ? 'Upload anyway' : error && !error.bad ? 'Retry' : 'Upload'}</Button></>}>
      <div className="space-y-4">
        <div onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)} onDrop={drop} className={cn('flex flex-col items-center rounded-xl border-2 border-dashed px-6 py-8 text-center', over && 'border-primary bg-primary-soft')}>
          {file ? <FileText className="size-7 text-primary-text" strokeWidth={1.5} aria-hidden /> : <UploadCloud className="size-7 text-ink-soft" strokeWidth={1.5} aria-hidden />}
          <p className="mt-2 text-sm break-all">{file ? <><span className="font-medium">{file.name}</span> <span className="text-ink-soft">{fileSize(file.size)}</span></> : 'Drop a PDF here, or'}</p>
          <Button variant="secondary" className="mt-2" disabled={busy} onClick={() => input.current?.click()}>Choose {file ? 'another file' : 'file'}</Button>
          <input ref={input} type="file" accept="application/pdf,.pdf" className="sr-only" tabIndex={-1} aria-label="Choose PDF file" onChange={(e) => { void choose(e.target.files?.[0]); e.target.value = '' }} />
        </div>
        {busy && <progress className="h-1.5 w-full accent-primary" value={progress} aria-label="Upload progress" />}
        {error && <p role="alert" className="text-sm text-danger-text">{error.message}</p>}
        <Field label="Revision label" hint="Leave empty to number revisions 0, 1, 2 and so on.">{(f) => <Input {...f} className="max-w-40" maxLength={40} disabled={busy} value={label} onChange={(e) => setLabel(e.target.value)} />}</Field>
      </div>
    </Dialog>
  )
}
