import { useMutation, useQuery, useQueryClient, type UseQueryOptions } from '@tanstack/react-query'
import createClient, { type FetchResponse, type MaybeOptionalInit } from 'openapi-fetch'
import type { PathsWithMethod } from 'openapi-typescript-helpers'
import { toast } from 'sonner'
import type { paths } from '@/types/api'

/** Empty means the same origin as the UI. Set VITE_API_BASE_URL when the API is hosted elsewhere. */
export const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly fields: Record<string, string> = {},
  ) {
    super(message)
  }
}

export function toApiError(status: number, body: unknown): ApiError {
  const error = (body as { error?: { code: string; message: string; fields?: Record<string, string> } } | undefined)?.error
  if (error?.message) return new ApiError(status, error.code, error.message, error.fields)
  return new ApiError(status, 'unavailable', 'The server could not complete the request. Try again.')
}

export const api = createClient<paths>({ baseUrl: API_BASE, credentials: 'include', fetch: (request) => fetch(request) })

const SIGNED_OUT = 'buildsure:signed-out'
/** Lets the router react when any request finds that the session has ended. */
export function onSignedOut(listener: () => void): () => void {
  window.addEventListener(SIGNED_OUT, listener)
  return () => window.removeEventListener(SIGNED_OUT, listener)
}
export function reportStatus(error: ApiError) {
  if (error.status === 401) window.dispatchEvent(new Event(SIGNED_OUT))
}

/** Resolves to the data, or throws ApiError. A failed request never falls back to sample data. */
export async function unwrap<R extends Record<string | number, unknown>, O, M extends `${string}/${string}`>(
  request: Promise<FetchResponse<R, O, M>>,
) {
  let result: FetchResponse<R, O, M>
  try {
    result = await request
  } catch {
    throw new ApiError(0, 'offline', 'The server cannot be reached. Check your connection and try again.')
  }
  if (!result.response.ok) {
    const error = toApiError(result.response.status, result.error)
    reportStatus(error)
    throw error
  }
  return result.data as NonNullable<typeof result.data>
}

type GetPath = PathsWithMethod<paths, 'get'>
type Init<P extends GetPath> = MaybeOptionalInit<paths[P], 'get'>
type Json<P extends GetPath> = paths[P]['get'] extends {
  responses: { 200: { content: { 'application/json': infer T } } }
}
  ? T
  : never
type Options<T> = Omit<UseQueryOptions<T, ApiError>, 'queryKey' | 'queryFn'>

/** Everything on screen is read again this often, so other people's work and background jobs appear without a reload. Hidden tabs wait. */
export const LIVE = 5_000
/** For answers that are large, such as every value of a long document. */
export const LIVE_LARGE = 15_000

/** The error to show instead of the page. A refresh that fails keeps the data already on screen, unless access is gone. */
export const loadError = (query: { data?: unknown; error: ApiError | null }) =>
  query.error && (query.data === undefined || [403, 404].includes(query.error.status)) ? query.error : null

/** A typed GET: path, parameters and response all come from the API contract. */
export function useApi<P extends GetPath>(path: P, init?: Init<P>, options?: Options<Json<P>>) {
  return useQuery<Json<P>, ApiError>({
    queryKey: [path, init ?? null],
    queryFn: ({ signal }) =>
      unwrap(api.GET(path, { ...(init as object), signal } as never) as never) as Promise<Json<P>>,
    refetchInterval: LIVE,
    ...options,
  })
}

/** A write. Refreshes what is on screen and reports failures. */
export function useAction<Input, Output>(
  run: (input: Input) => Promise<Output>,
  options: { success?: string | ((output: Output) => string); onSuccess?: (output: Output) => void; quiet?: boolean } = {},
) {
  const client = useQueryClient()
  return useMutation<Output, ApiError, Input>({
    mutationFn: run,
    onSuccess: async (output) => {
      const { success } = options
      if (success) toast.success(typeof success === 'string' ? success : success(output))
      options.onSuccess?.(output)
      await client.invalidateQueries()
    },
    onError: (error) => {
      if (!options.quiet) toast.error(error.message)
      // Someone else changed the record first, so what is on screen is out of date.
      if (error.status === 409) void client.invalidateQueries()
    },
  })
}

/** Uploads use XMLHttpRequest because fetch cannot report upload progress. */
export function uploadFile<T>(path: string, form: FormData, onProgress: (fraction: number) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest()
    request.open('POST', `${API_BASE}${path}`)
    request.withCredentials = true
    request.responseType = 'json'
    request.upload.onprogress = (event) => event.lengthComputable && onProgress(event.loaded / event.total)
    request.onload = () => {
      if (request.status >= 200 && request.status < 300) return resolve(request.response as T)
      const error = toApiError(request.status, request.response)
      reportStatus(error)
      reject(error)
    }
    request.onerror = () => reject(new ApiError(0, 'offline', 'The upload was interrupted. Try again.'))
    request.send(form)
  })
}

export async function fetchBytes(path: string, signal?: AbortSignal): Promise<Blob> {
  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, { credentials: 'include', signal })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new ApiError(0, 'offline', 'The server cannot be reached. Check your connection and try again.')
  }
  if (!response.ok) {
    const error = toApiError(response.status, await response.json().catch(() => undefined))
    reportStatus(error)
    throw error
  }
  return response.blob()
}

export async function download(path: string, filename: string) {
  const url = URL.createObjectURL(await fetchBytes(path))
  const link = Object.assign(document.createElement('a'), { href: url, download: filename })
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
}

export const filePath = (documentId: string, revisionId: string, asDownload = false) =>
  `/api/v1/documents/${documentId}/file?revision_id=${revisionId}${asDownload ? '&download=true' : ''}`
