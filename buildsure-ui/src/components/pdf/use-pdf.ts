import * as pdfjs from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import { useEffect, useState } from 'react'
import { ApiError, fetchBytes, filePath } from '@/services/api'

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl

export function usePdf(documentId: string, revisionId: string) {
  const key = `${documentId}/${revisionId}`
  const [state, setState] = useState<{ key: string; pdf?: pdfjs.PDFDocumentProxy; error?: ApiError }>({ key: '' })
  useEffect(() => {
    const abort = new AbortController()
    let task: pdfjs.PDFDocumentLoadingTask | undefined
    const load = async () => {
      const blob = await fetchBytes(filePath(documentId, revisionId), abort.signal)
      const data = new Uint8Array(await blob.arrayBuffer())
      if (abort.signal.aborted) return
      // Uploaded files are untrusted: no code generation and no external font or map downloads.
      task = pdfjs.getDocument({ data, isEvalSupported: false })
      const pdf = await task.promise
      if (!abort.signal.aborted) setState({ key, pdf })
    }
    load().catch((error: unknown) => {
      if (abort.signal.aborted) return
      setState({ key, error: error instanceof ApiError ? error : new ApiError(0, 'pdf', 'This PDF could not be displayed.') })
    })
    return () => {
      abort.abort()
      void task?.destroy()
    }
  }, [documentId, revisionId, key])
  return state.key === key ? { pdf: state.pdf, error: state.error } : {}
}
