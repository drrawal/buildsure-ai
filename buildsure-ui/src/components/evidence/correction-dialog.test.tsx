import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { show, stubFetch, value } from '@/test/render'
import { CorrectionDialog } from './correction-dialog'

test('sends the corrected value with its reason', async () => {
  const user = userEvent.setup()
  const calls = stubFetch(200, value())
  const close = vi.fn()
  show(<CorrectionDialog value={value()} onClose={close} />)
  expect(screen.getByRole('button', { name: 'Confirm value' })).toBeVisible()
  const input = screen.getByRole('textbox', { name: /^Value/ })
  await user.clear(input)
  await user.type(input, '5000')
  await user.type(screen.getByRole('textbox', { name: /^Reason/ }), 'Misread digit')
  await user.click(screen.getByRole('button', { name: 'Save correction' }))
  await waitFor(() => expect(close).toHaveBeenCalled())
  expect(calls[0]).toMatchObject({ method: 'POST', url: '/api/v1/evidence/v1/corrections', body: { value: '5000', unit: 'cfm', reason: 'Misread digit' } })
})
test('stays open and explains when the server refuses', async () => {
  stubFetch(422, { error: { code: 'invalid', message: 'That is not a number.', fields: {} } })
  const close = vi.fn()
  show(<CorrectionDialog value={value()} onClose={close} />)
  await userEvent.type(screen.getByRole('textbox', { name: /confirm it/ }), 'Checked the page')
  await userEvent.click(screen.getByRole('button', { name: 'Confirm value' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('That is not a number.')
  expect(close).not.toHaveBeenCalled()
})
