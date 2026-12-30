import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'
import { finding, show, stubFetch } from '@/test/render'
import { DecisionPanel, needsReason } from './decision-panel'

test('which decisions need an explanation', () => {
  expect(needsReason('ACCEPT', 'FAIL')).toBe(false)
  expect(needsReason('ACCEPT', 'NEEDS_REVIEW')).toBe(true)
  expect(needsReason('REJECT', 'FAIL')).toBe(true)
  expect(needsReason('DEFER', 'NEEDS_REVIEW')).toBe(false)
})
test('a rejection without a comment is not sent', async () => {
  const user = userEvent.setup()
  const calls = stubFetch(200, finding())
  show(<DecisionPanel finding={finding()} canDecide />)
  await user.click(screen.getByRole('button', { name: 'Reject finding' }))
  expect(screen.getByRole('alert')).toBeVisible()
  expect(calls).toHaveLength(0)
  await user.type(screen.getByRole('textbox'), 'Wrong model')
  await user.click(screen.getByRole('button', { name: 'Reject finding' }))
  await waitFor(() => expect(calls).toHaveLength(1))
  expect(calls[0]?.body).toEqual({ action: 'REJECT', comment: 'Wrong model' })
})
test('people without the permission see no decision buttons', () => {
  show(<DecisionPanel finding={finding()} canDecide={false} />)
  expect(screen.queryByRole('button')).toBeNull()
})
