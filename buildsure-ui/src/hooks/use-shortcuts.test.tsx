import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { useUi } from '@/stores/ui'
import { useShortcuts } from './use-shortcuts'

function Probe({ run }: { run: () => void }) {
  useShortcuts({ a: run })
  return <input aria-label="Text" />
}
test('shortcuts ignore typing and modifier keys, and can be turned off', async () => {
  const user = userEvent.setup()
  const run = vi.fn()
  render(<Probe run={run} />)
  await user.keyboard('a')
  expect(run).toHaveBeenCalledTimes(1)
  await user.keyboard('{Control>}a{/Control}')
  await user.type(screen.getByLabelText('Text'), 'aaa')
  expect(run).toHaveBeenCalledTimes(1)
  await user.click(document.body)
  useUi.getState().setShortcuts(false)
  await user.keyboard('a')
  expect(run).toHaveBeenCalledTimes(1)
})
