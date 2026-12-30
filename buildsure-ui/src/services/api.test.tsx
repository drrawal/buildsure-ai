import { expect, test, vi } from 'vitest'
import { stubFetch } from '@/test/render'
import { api, ApiError, loadError, onSignedOut, toApiError, unwrap } from './api'

test('a failed request throws the server message and never yields data', async () => {
  stubFetch(422, { error: { code: 'invalid', message: 'Enter a name.', fields: { name: 'Required.' } } })
  const failure = await unwrap(api.GET('/api/v1/projects')).catch((e: unknown) => e)
  expect(failure).toBeInstanceOf(ApiError)
  expect(failure).toMatchObject({ status: 422, code: 'invalid', message: 'Enter a name.', fields: { name: 'Required.' } })
})
test('an unreachable server is reported as such', async () => {
  vi.stubGlobal('fetch', () => Promise.reject(new TypeError('failed')))
  await expect(unwrap(api.GET('/api/v1/projects'))).rejects.toMatchObject({ status: 0, code: 'offline' })
})
test('an expired session is announced once', async () => {
  const listener = vi.fn()
  const stop = onSignedOut(listener)
  stubFetch(401, { error: { code: 'unauthenticated', message: 'Sign in.' } })
  await expect(unwrap(api.GET('/api/v1/projects'))).rejects.toMatchObject({ status: 401 })
  stop()
  expect(listener).toHaveBeenCalledOnce()
})
test('an answer in an unknown form gets a plain message', () => {
  expect(toApiError(502, '<html>').message).toMatch(/could not complete/)
})
test('a failed refresh keeps the page, unless access is gone', () => {
  const failed = (status: number) => new ApiError(status, 'x', 'x')
  expect(loadError({ data: undefined, error: failed(0) })).not.toBeNull()
  expect(loadError({ data: {}, error: failed(0) })).toBeNull()
  expect(loadError({ data: {}, error: failed(503) })).toBeNull()
  expect(loadError({ data: {}, error: failed(403) })).not.toBeNull()
  expect(loadError({ data: {}, error: null })).toBeNull()
})
